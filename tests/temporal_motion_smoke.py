#!/usr/bin/env python3
"""Actual MCP temporal exposure test. Generated geometry and transparent PNG only."""
import argparse, copy, json, shutil, subprocess, tempfile, time
from pathlib import Path
import numpy as np
from PIL import Image
from protocol_smoke import Wire

W,H=320,120

def rect(x,y,w,h,end_x=None, end_ms=500, color="#ffffff", opacity=1):
    return dict(kind="rect",color=color,width=w,height=h,x0=x,y0=y,x1=x if end_x is None else end_x,y1=y,
        start_ms=0,end_ms=end_ms,easing="linear",opacity_from=opacity,opacity_to=opacity)

def fixture(fps):
    return dict(width=W,height=H,fps=fps,duration_ms=500,background="#000000",
        layers=[rect(32,20,12,12,224,end_ms=200),rect(200,80,24,10,color="#444444")])

def tool(w,name,args,error=False):
    r=w.request('tools/call',{'name':name,'arguments':args})['result']
    assert bool(r.get('isError'))==error,(name,args,r)
    if error:return str(r['content'])
    return json.loads(r['content'][0]['text'])

def render(w,root,p,name):
    t0=time.monotonic()
    r=tool(w,'render_tween',{'plan':p,'output':name})
    wall=time.monotonic()-t0
    n=p['duration_ms']*p['fps']//1000
    assert r['probe']['audio'] is None and r['render']['frames']==n
    info=json.loads(subprocess.check_output(['ffprobe','-v','error','-select_streams','v:0','-show_entries','stream=time_base,avg_frame_rate:frame=best_effort_timestamp','-of','json',str(root/name)],timeout=30))
    s=info['streams'][0]
    a,b=map(int,s['time_base'].split('/')); c,d=map(int,s['avg_frame_rate'].split('/'))
    assert c==p['fps']*d and len(info['frames'])==n
    assert all(int(f['best_effort_timestamp'])*a*p['fps']==i*b for i,f in enumerate(info['frames']))
    raw=subprocess.check_output(['ffmpeg','-v','error','-i',str(root/name),'-map','0:v:0','-f','rawvideo','-pix_fmt','rgb24','-'],timeout=30)
    a=np.frombuffer(raw,dtype=np.uint8).reshape(-1,p['height'],p['width'],3)
    assert a.shape==(n,p['height'],p['width'],3)
    return a,wall

def samples_ms(i,p):
    blur=p.get('motion_blur',{'shutter_angle':0,'samples':2})
    if not blur['shutter_angle']:return [i*1000/p['fps']]
    n=blur['samples'];frame=1000/p['fps'];delta=frame*blur['shutter_angle']/360
    # midpoint bins constructed as independent linspace edges -> pair averages
    edges=np.linspace(i*frame-delta/2,i*frame+delta/2,n+1)
    return np.clip((edges[1:]+edges[:-1])/2,0,p['duration_ms'])

def expected_box_row(p,l,y):
    # Analytical area coverage on the central row of our original axis-aligned rectangles.
    # Layer color/alpha are composited per shutter sample, matching explicit sRGB-byte convention.
    assert l['y0']==l['y1'] and l['y0']+1<=y<l['y0']+l['height']-1
    out=[]
    x=np.arange(p['width'])
    for i in range(p['duration_ms']*p['fps']//1000):
        raw=[]
        for ms in samples_ms(i,p):
            t=np.clip((ms-l['start_ms'])/(l['end_ms']-l['start_ms']),0,1)
            left=l['x0']+(l['x1']-l['x0'])*t
            cov=np.clip(np.minimum(x+1,left+l['width'])-np.maximum(x,left),0,1)
            raw.append(np.floor(cov*255+0.5))
        out.append(np.floor(np.mean(raw,axis=0)+0.5))
    return np.array(out)

def worst_and_mae(a,b):
    e=np.abs(a.astype(np.float64)-b)
    return float(e.max()),float(e.mean())

def check_motion(a,p,label):
    expected=expected_box_row(p,p['layers'][0],25)
    actual=a[:,25].mean(axis=-1)
    mx,mae=worst_and_mae(actual,expected)
    assert mx<=20 and mae<1.6,(label,mx,mae)
    # Independent centroid of shutter-integrated brightness samples.
    coords=np.arange(p['width'])
    ce=(expected*coords).sum(axis=1)/expected.sum(axis=1)
    # suppress encoder black-level dust outside expected motion support
    act=np.where(expected>0,actual,0)
    ca=(act*coords).sum(axis=1)/act.sum(axis=1)
    err=np.max(np.abs(ca-ce))
    assert err<0.7,(label,err)
    return mx,mae,err

def check_overlap_image(w,root,fps):
    # Gray alpha PNG: no source/reference asset and no rights concerns.
    pix=np.zeros((12,4,4),dtype=np.uint8);pix[:,:,:3]=0;pix[:,:,3]=128
    Image.fromarray(pix).save(root/'alpha.png')
    fg=rect(0,20,4,12,96,end_ms=200,color="#000000")
    fg['clip_rect']={'x':10,'y':20,'width':100,'height':12}
    fg.pop('color');fg.update(kind="image",image_path='alpha.png',fit='contain')
    p=dict(width=W,height=H,fps=fps,duration_ms=500,background='#000000',
        layers=[rect(8,15,160,40),fg],motion_blur=dict(shutter_angle=180,samples=4))
    a,_=render(w,root,p,f'alpha-{fps}.mp4')
    x=np.arange(W)
    expected=[]
    for i in range(len(a)):
        samples=[]
        for ms in samples_ms(i,p):
            # Foreground alpha and aperture are independently composed over
            # opaque white background at each time sample.
            left=96*np.clip(ms/200,0,1)
            cov=np.clip(np.minimum(x+1,left+4)-np.maximum(x,left),0,1)
            cov*=((x>=10)&(x<110))
            background=np.where((x>=8)&(x<168),255,0)
            samples.append(np.floor(background*(1-cov*128/255)+0.5))
        expected.append(np.floor(np.mean(samples,axis=0)+0.5))
    mx,mae=worst_and_mae(a[:,25].mean(axis=-1),np.array(expected))
    assert mx<=15 and mae<1.6,(mx,mae)
    print(f'PASS {fps}fps alpha PNG + clip + full-scene occlusion: {len(a)} actual decoded rows, max error={mx:.1f} byte, MAE={mae:.3f}.')
    
def main():
    arg=argparse.ArgumentParser();arg.add_argument('binary',type=Path);arg.add_argument('--baseline',type=Path);arg.add_argument('--era',choices=['legacy','inline'],default='legacy');a=arg.parse_args()
    with tempfile.TemporaryDirectory(prefix='motion-temporal-') as name:
        root=Path(name)
        w=Wire(a.binary.resolve(),root,a.era);w.initialize()
        old=Wire(a.baseline.resolve(),root,a.era) if a.baseline else None
        if old:old.initialize()
        try:
            t=w.request('tools/list',{})['result']['tools']
            for name in ['validate_tween_plan','render_tween']:
                schema=next(z for z in t if z['name']==name)['inputSchema']['properties']['plan']['properties']['motion_blur']
                assert schema['required']==['shutter_angle','samples'] and not schema['additionalProperties']
                assert schema['properties']['shutter_angle']['maximum']==180 and schema['properties']['samples']['maximum']==4
            parity=0
            for fps in (30,60):
                p=fixture(fps)
                plain,t0=render(w,root,p,f'plain-{fps}.mp4')
                if old:
                    baseline,_=render(old,root,p,f'old-{fps}.mp4')
                    assert np.array_equal(baseline,plain)
                zero=copy.deepcopy(p);zero['motion_blur']={'shutter_angle':0,'samples':4}
                render_zero,_=render(w,root,zero,f'zero-{fps}.mp4')
                assert np.array_equal(plain,render_zero)
                parity+=(2 if old else 1)*len(plain)
                times=[]
                for n in (2,3,4):
                    p['motion_blur']={'shutter_angle':180,'samples':n}
                    summary=tool(w,'validate_tween_plan',{'plan':p})
                    assert summary['motion_blur']['enabled'] and summary['motion_blur']['samples_per_frame']==n
                    blurred,t1=render(w,root,p,f'blur-{fps}-{n}.mp4');times.append(t1)
                    mx,mae,ce=check_motion(blurred,p,f'{fps}fps/{n} samples')
                    mid=fps//10
                    bw=int(np.sum(blurred[mid,25].mean(axis=-1)>30))
                    pw=int(np.sum(plain[mid,25].mean(axis=-1)>30))
                    assert bw>pw,(fps,n,bw,pw)
                    # Compare centrally stationary patch, never touched by moving shape.
                    sta_mx,sta_mae=worst_and_mae(blurred[:,82:88,202:222],plain[:,82:88,202:222])
                    assert sta_mx<=4 and sta_mae<0.7,(sta_mx,sta_mae)
                    print(f'PASS {fps}fps/{n} samples: {len(blurred)}/{len(blurred)} exact PTS, motion support {pw}->{bw}px, decoded row max={mx:.1f} MAE={mae:.3f}, centroid max {ce:.3f}px; stationary ROI max={sta_mx:.1f} MAE={sta_mae:.3f}.')
                print(f'Performance small {fps}fps 320x120/0.5s, total MCP render/probe wall: one sample {t0:.3f}s, blur n=2/3/4 {times[0]:.3f}/{times[1]:.3f}/{times[2]:.3f}s. Not a benchmark.')
                half=copy.deepcopy(p);half['motion_blur']['shutter_angle']=90
                bh,_=render(w,root,half,f'half-shutter-{fps}.mp4')
                mx,mae,ce=check_motion(bh,half,'90 degree shutter')
                hw=int(np.sum(bh[mid,25].mean(axis=-1)>30))
                assert pw<hw<bw,(fps,pw,hw,bw)
                print(f'PASS {fps}fps 90° shutter has intermediate support {pw}<{hw}<{bw}px, centroid max {ce:.3f}px.')
                # Last frame still inside moving timeline, sample times extend
                # beyond last output PTS but remain within declared duration.
                p['layers'][0]=rect(32,20,12,12,232,end_ms=500)
                q,_=render(w,root,p,f'moving-to-end-{fps}.mp4')
                mx,mae,ce=check_motion(q,p,'moving to end')
                print(f'PASS {fps}fps moving to timeline end: {len(q)} exact sample rows including final output; max={mx:.1f} MAE={mae:.3f}, centroid max {ce:.3f}px.')
                assert samples_ms(len(q)-1,p)[-1] > (len(q)-1)*1000/fps
                check_overlap_image(w,root,fps)
                out=f'blur-{fps}-4.mp4';raw=(root/out).read_bytes()
                tool(w,'render_tween',{'plan':p,'output':out},True)
                assert (root/out).read_bytes()==raw
            print(f'PASS {parity}/{parity} full decoded parity (old/new if baseline provided; absent/zero always); all overwrites rejected.')
            bad=[]
            for b in [None,True,{}, {'samples':4}, {'shutter_angle':90}, {'shutter_angle':-0.1,'samples':3}, {'shutter_angle':180.1,'samples':4}, {'shutter_angle':'90','samples':4},{'shutter_angle':90,'samples':1},{'shutter_angle':90,'samples':5},{'shutter_angle':90,'samples':2.5},{'shutter_angle':90,'samples':True},{'shutter_angle':90,'samples':4,'extra':0}]:
                p=fixture(30);p['motion_blur']=b;bad.append((p,None))
            # All four additional workload constraints: canvas, shape, image, text.
            p=fixture(60);p.update(width=1920,height=1080,duration_ms=1000)
            tool(w,'validate_tween_plan',{'plan':p})
            p['motion_blur']={'shutter_angle':180,'samples':2}
            tool(w,'validate_tween_plan',{'plan':p}) # 622.08M combined canvas passes, fits
            p['motion_blur']['samples']=4
            bad.append((copy.deepcopy(p),'canvas-pass budget'))
            p=fixture(30);p.update(width=640,height=480,duration_ms=2000,layers=[rect(0,0,640,480)]*12)
            tool(w,'validate_tween_plan',{'plan':p})
            p['motion_blur']={'shutter_angle':180,'samples':4}
            bad.append((p,'CPU raster budget'))
            p=fixture(30);p.update(width=640,height=480,duration_ms=2000,layers=[])
            for j in range(3):
                l=rect(0,0,640,480);l.pop('color');l.update(kind='image',image_path='alpha.png',fit='contain');p['layers'].append(l)
            tool(w,'validate_tween_plan',{'plan':p})
            p['motion_blur']={'shutter_angle':180,'samples':4}
            bad.append((p,'image raster budget'))
            shutil.copyfile(Path(__file__).parent/'fixtures/visual/fonts/ibm-plex-sans/IBMPlexSans_700Bold.ttf',root/'font.ttf')
            p=fixture(30);p.update(width=640,height=480,duration_ms=2000,layers=[],text_layers=[dict(text='M'*30,font='font.ttf',font_size=100,color='#ffffff',x0=0,y0=120,x1=0,y1=120,start_ms=0,end_ms=2000,easing='linear')]*6)
            tool(w,'validate_tween_plan',{'plan':p})
            p['motion_blur']={'shutter_angle':180,'samples':4}
            bad.append((p,'text plan exceeds raster budget'))
            for i,(p,msg) in enumerate(bad):
                e=tool(w,'validate_tween_plan',{'plan':p},True)
                out=f'bad-{i}.mp4';f=tool(w,'render_tween',{'plan':p,'output':out},True)
                if msg:assert msg in e and msg in f,(e,f)
                assert not (root/out).exists()
            # Fractional angle including accepted near zero and samples=3.
            p=fixture(30);p['motion_blur']={'shutter_angle':0.5,'samples':3}
            tool(w,'validate_tween_plan',{'plan':p})
            assert not list(root.glob('.motion-tmp-*'))
            print(f'PASS {len(bad)}/{len(bad)} invalid/over-budget plans rejected by validate + render, no partial files. Native 30/60 fps retained; 60fps FHD 1s n=2 budget accepted, n=4 rejected.')
        finally:
            w.close()
            if old:old.close()

if __name__=='__main__':main()
