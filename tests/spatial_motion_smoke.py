#!/usr/bin/env python3
"""Independent real MCP spatial-motion test using only generated geometry/PNG and decoded H.264."""
import argparse, copy, hashlib, json, math, subprocess, tempfile
from pathlib import Path
import numpy as np
from PIL import Image
from protocol_smoke import Wire

W,H,FPS=320,240,30
SHAPE={'kind':'circle','color':'#ffffff','width':24,'height':24}
IMAGE={'kind':'image','image_path':'square.png','fit':'contain','width':24,'height':24}
KEYS=[
    {'time_ms':100,'x':20,'y':170},
    {'time_ms':700,'x':220,'y':170,'easing':'cubic_in_out','spatial_bezier':[40,20,180,20]},
    {'time_ms':900,'x':260,'y':100},
]
def plan(which='shape',keys=KEYS):
    return {'width':W,'height':H,'fps':FPS,'duration_ms':1000,'background':'#000000',
        'layers':[{**(SHAPE if which=='shape' else IMAGE),'keyframes':copy.deepcopy(keys)}]}
def tool(w,name,args,error=False):
    r=w.request('tools/call',{'name':name,'arguments':args})['result']
    assert bool(r.get('isError'))==error,(name,args,r)
    return json.loads(r['content'][0]['text']) if not error else r
def render(w,root,p,name):
    r=tool(w,'render_tween',{'plan':p,'output':name})
    assert r['probe']['audio'] is None and r['render']['frames']==30
    raw=subprocess.check_output(['ffmpeg','-v','error','-i',str(root/name),'-map','0:v:0','-f','rawvideo','-pix_fmt','rgb24','-'],timeout=30)
    a=np.frombuffer(raw,dtype=np.uint8).reshape(-1,H,W,3)
    assert a.shape==(30,H,W,3)
    return a
def independent_bezier(a,b,c,d,p):
    return (1-p)**3*a+3*(1-p)**2*p*b+3*(1-p)*p*p*c+p**3*d
def cubic_in_out(t):
    return 4*t**3 if t<.5 else 1-4*(1-t)**3
def expected(ms):
    if ms<=100:return np.array([20,170])
    if ms>=900:return np.array([260,100])
    if ms>=700:
        p=(ms-700)/200
        return np.array([220+40*p,170-70*p])
    u=cubic_in_out((ms-100)/600)
    return np.array([independent_bezier(20.,40.,180.,220.,u),independent_bezier(170.,20.,20.,170.,u)])
def check_centroids(a,label):
    err=[];observed=[]
    for i,f in enumerate(a):
        ms=i*1000/FPS
        ideal=expected(ms)+11.5 # integer pixel grid centers located x+0.5
        yy,xx=np.where(f.mean(axis=2)>128)
        ox,oy=float(xx.mean()),float(yy.mean())
        assert len(xx)>100,(i,len(xx))
        e=float(np.linalg.norm(np.array([ox,oy])-ideal))
        assert e<=1.4,(label,i,(ox,oy),ideal,e)
        err.append(e);observed.append((i,round(ox,3),round(oy,3)))
    # Intentional path moves more than 100px away from straight endpoint chord.
    assert observed[12][2]<80,(label,observed)
    print(f'PASS {label}: 30/30 encoded-decoded native centroids, max Euclidean error {max(err):.4f}px; exact boundary holds; no path inheritance on segment 2.')
def approximation_bound():
    # 12 evenly spaced position keys as previous workaround. Approximate the full eased
    # curve using a maximal permitted number of sampled keys; tangent remains discontinuous.
    knots=np.linspace(100,700,12)
    target=np.array([expected(t) for t in np.linspace(100,700,6001)])
    poses=np.array([expected(t) for t in knots])
    samples=np.linspace(100,700,6001)
    interp=np.column_stack([np.interp(samples,knots,poses[:,axis]) for axis in (0,1)])
    err=np.linalg.norm(target-interp,axis=1)
    two=np.column_stack([np.interp(samples,[100,700],[20,220]),np.full(len(samples),170.)])
    print(f'Comparison: straight two-key position error max {np.linalg.norm(target-two,axis=1).max():.2f}px; 12 evenly timed sampled keys with linear easing max {err.max():.2f}px, piecewise tangent changes. Exact cubic is two keys, temporal-easing parameter preserved, not constant arc-length.')
def main():
    arg=argparse.ArgumentParser();arg.add_argument('binary',type=Path);arg.add_argument('--baseline',type=Path);a=arg.parse_args()
    with tempfile.TemporaryDirectory(prefix='motion-spatial-') as name:
        root=Path(name)
        # Original symmetric PNG; center of solid region same as layer center.
        pixels=np.zeros((24,24,4),dtype=np.uint8);pixels[4:20,4:20]=255
        Image.fromarray(pixels).save(root/'square.png')
        w=Wire(a.binary.resolve(),root,'legacy');w.initialize()
        old=Wire(a.baseline.resolve(),root,'legacy') if a.baseline else None
        if old:old.initialize()
        try:
            t=w.request('tools/list',{})['result']['tools']
            item=next(z for z in t if z['name']=='validate_tween_plan')['inputSchema']['properties']['plan']['properties']['layers']['items']
            for branch in item['oneOf']:
                s=branch['properties']['keyframes']['items']['properties']['spatial_bezier']
                assert s['minItems']==4 and s['maxItems']==4
            for kind in ('shape','image'):
                p=plan(kind)
                tool(w,'validate_tween_plan',{'plan':p})
                raw=render(w,root,p,kind+'.mp4')
                check_centroids(raw,kind)
                original=(root/(kind+'.mp4')).read_bytes()
                tool(w,'render_tween',{'plan':p,'output':kind+'.mp4'},True)
                assert (root/(kind+'.mp4')).read_bytes()==original
                if old:
                    # Same old plan on pinned old binary and new binary: compare full decoded frames.
                    no_path=copy.deepcopy(p)
                    del no_path['layers'][0]['keyframes'][1]['spatial_bezier']
                    a0=render(old,root,no_path,'old-key-'+kind+'.mp4')
                    a1=render(w,root,no_path,'new-key-'+kind+'.mp4')
                    assert np.array_equal(a0,a1),kind
                    legacy=copy.deepcopy(p);legacy['layers'][0].pop('keyframes')
                    legacy['layers'][0].update(dict(x0=20,y0=170,x1=260,y1=100,start_ms=100,end_ms=900,easing='cubic_in_out'))
                    b0=render(old,root,legacy,'old-two-'+kind+'.mp4')
                    b1=render(w,root,legacy,'new-two-'+kind+'.mp4')
                    assert np.array_equal(b0,b1),kind
                    print(f'PASS {kind}: no overwrite; 30/30 identical old/new legacy decoded frames plus 30/30 old/new no-path keyframes.')
                else:
                    print(f"PASS {kind}: no overwrite; old binary parity skipped (provide --baseline).")
            bad=[]
            for i,v in [(0,[1,2,3,4]),(1,[1,2,3]),(1,[1,2,3,4,5]),(1,[-641,0,0,0]),(1,[0,-481,0,0]),(1,[0,0,961,0]),(1,[0,0,0,721]),(1,[0,"0",0,0]),(1,None),(1,{}),(1,[True,0,0,0])]:
                p=plan();p['layers'][0]['keyframes'][i]['spatial_bezier']=v;bad.append(p)
            p=plan('image');p['layers'][0]['keyframes'][1]['spatial_bezier']=[0,0,999,1];bad.append(p)
            p=plan();p['layers'][0]['spatial_bezier']=[0,0,1,1];bad.append(p)
            p=plan();q=p['layers'][0];q.pop('keyframes');q.update(dict(x0=0,y0=0,x1=1,y1=1,start_ms=0,end_ms=1000,easing='linear',spatial_bezier=[0,0,1,1]));bad.append(p)
            p={'width':1920,'height':1080,'fps':30,'duration_ms':10000,'background':'#000000','layers':[{'kind':'rect','color':'#ffffff','width':1000,'height':700,'keyframes':[{'time_ms':0,'x':0,'y':0,'scale':1},{'time_ms':5000,'x':0,'y':0,'scale':3,'spatial_bezier':[10,20,30,40]},{'time_ms':10000,'x':0,'y':0,'scale':1}]}]}
            bad.append(p)
            for i,p in enumerate(bad):
                tool(w,'validate_tween_plan',{'plan':p},True)
                out=f'bad-{i}.mp4'
                tool(w,'render_tween',{'plan':p,'output':out},True)
                assert not (root/out).exists()
            edge=plan();edge['layers'][0]['keyframes'][1]['spatial_bezier']=[-640,-480,960,720]
            tool(w,'validate_tween_plan',{'plan':edge})
            print(f'PASS {len(bad)}/{len(bad)} invalid bounds/legacy first-field/shape+image/budget cases rejected by validate + render, no partial files. Valid extrema accepted.')
            approximation_bound()
        finally:
            w.close()
            if old:old.close()
if __name__=='__main__':main()
