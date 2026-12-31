#!/usr/bin/env python3
"""Independent actual MCP render/decode oracle; original synthetic geometry, no music."""
import argparse, copy, json, math, subprocess, tempfile
from pathlib import Path
import numpy as np
from protocol_smoke import Wire

W,H,FPS=320,240,20
KEYS=[
 {'time_ms':100,'x':20,'y':40},
 {'time_ms':300,'x':80,'y':40,'scale':1.5,'opacity':0.5,'easing':'linear'},
 {'time_ms':600,'x':150,'y':120,'scale':2,'rotation_deg':90,'easing':'cubic_in'},
 {'time_ms':800,'x':200,'y':80,'opacity':1,'easing':'cubic_bezier','bezier':[.22,1,.36,1]},
]
def plan():return {'width':W,'height':H,'fps':FPS,'duration_ms':1000,'background':'#000000','layers':[{'kind':'rect','color':'#ffffff','width':24,'height':16,'keyframes':copy.deepcopy(KEYS)}]}
def tool(w,name,args,error=False):
 r=w.request('tools/call',{'name':name,'arguments':args})['result'];assert bool(r.get('isError'))==error,r
 return json.loads(r['content'][0]['text']) if not error else r
# Independent dense inverse-curve lookup; no reuse of prototype bisection implementation.
def curve(value,b):
 t=np.linspace(0,1,100001);u=1-t;x=3*u*u*t*b[0]+3*u*t*t*b[2]+t**3;y=3*u*u*t*b[1]+3*u*t*t*b[3]+t**3
 return float(y[np.argmin(np.abs(x-value))])
def expected(ms, keys):
 poses=[];scale,rot,alpha=1.,0.,1.
 for k in keys:
  scale=k.get('scale',scale);rot=k.get('rotation_deg',rot);alpha=k.get('opacity',alpha)
  poses.append(np.array([k['x'],k['y'],scale,rot,alpha],dtype=float))
 if ms<=keys[0]['time_ms']:return poses[0]
 if ms>=keys[-1]['time_ms']:return poses[-1]
 for i in range(1,len(keys)):
  a,b=keys[i-1],keys[i]
  if ms==b['time_ms']:return poses[i]
  if ms<b['time_ms']:
   t=(ms-a['time_ms'])/(b['time_ms']-a['time_ms']);e=b.get('easing','linear')
   if e=='cubic_in':t=t**3
   elif e=='cubic_bezier':t=curve(t,b['bezier'])
   elif e!='linear':raise AssertionError(e)
   return poses[i-1]*(1-t)+poses[i]*t
 raise AssertionError('missing segment')
def decode(p):
 raw=subprocess.check_output(['ffmpeg','-v','error','-i',str(p),'-map','0:v:0','-f','rawvideo','-pix_fmt','rgb24','-'],timeout=30)
 return np.frombuffer(raw,dtype=np.uint8).reshape(-1,H,W,3)
def render(w,root,p,name):
 r=tool(w,'render_tween',{'plan':p,'output':name}); assert r['probe']['audio'] is None and r['render']['frames']==20
 return decode(root/name)
def qa_frames(raw,keys):
 assert len(raw)==20
 report=[]
 for i,f in enumerate(raw):
  ms=i*50.;x,y,scale,rot,alpha=expected(ms,keys)
  cx=x+12-.5;cy=y+8-.5;theta=math.radians(rot)
  width=scale*(abs(math.cos(theta))*24+abs(math.sin(theta))*16);height=scale*(abs(math.sin(theta))*24+abs(math.cos(theta))*16)
  luminance=f.mean(axis=2); center_level=float(np.median(luminance[round(cy)-1:round(cy)+2,round(cx)-1:round(cx)+2]))
  assert abs(center_level-255*alpha)<=11,(i,center_level,alpha)
  ry,rx=np.where(luminance>=max(35,0.5*255*alpha));assert rx.size>0
  assert abs(float(rx.mean())-cx)<=1.2 and abs(float(ry.mean())-cy)<=1.2,(i,rx.mean(),ry.mean(),cx,cy)
  aw=rx.max()-rx.min()+1; ah=ry.max()-ry.min()+1
  assert abs(aw-width)<=3.5 and abs(ah-height)<=3.5,(i,aw,ah,width,height)
  report.append((int(ms),round(float(rx.mean()),2),round(float(ry.mean()),2),aw,ah,round(center_level)))
 return report
def main():
 p=argparse.ArgumentParser();p.add_argument('binary',type=Path);args=p.parse_args();exe=args.binary.resolve()
 with tempfile.TemporaryDirectory(prefix='motion-keyframes-') as name:
  root=Path(name); w=Wire(exe,root,'legacy');w.initialize()
  try:
   tools=w.request('tools/list',{})['result']['tools'];schema=next(t for t in tools if t['name']=='validate_tween_plan')['inputSchema']['properties']['plan']['properties']['layers']['items'];assert 'keyframes' in schema['properties'] and len(schema['oneOf'])==2
   p0=plan();r=tool(w,'validate_tween_plan',{'plan':p0});assert r['keyframe_layers']==1
   raw=render(w,root,p0,'keyframes.mp4'); report=qa_frames(raw,KEYS)
   print('PASS 20/20 real decoded H264 frames: centroid ≤1.2px, rotated AABB ≤3.5px, center opacity ≤11 levels, including exact 100/300/600/800ms poses + boundary holds')
   print('SEQUENCE ms,cx,cy,w,h,center_level:',report)
   # Pixel-exact parity expectation: equivalence of a 2-keyframe shape and legacy on identical input.
   legacy={'kind':'rect','color':'#ffffff','width':24,'height':16,'x0':20,'y0':40,'x1':150,'y1':120,'start_ms':100,'end_ms':800,'scale_from':1,'scale_to':2,'rotation_from_deg':0,'rotation_to_deg':90,'opacity_from':1,'opacity_to':.5,'easing':'cubic_bezier','bezier':[.22,1,.36,1]}
   current={'kind':'rect','color':'#ffffff','width':24,'height':16,'keyframes':[{'time_ms':100,'x':20,'y':40},{'time_ms':800,'x':150,'y':120,'scale':2,'rotation_deg':90,'opacity':.5,'easing':'cubic_bezier','bezier':[.22,1,.36,1]}]}
   pa={**p0,'layers':[legacy]};pb={**p0,'layers':[current]};a=render(w,root,pa,'legacy.mp4');b=render(w,root,pb,'key2.mp4');assert np.array_equal(a,b)
   print('PASS 20/20 pixel-identical decoded frames: equivalent legacy vs two-keyframe plan')
   # Effects coexist on the same shape. Verify actual output far from lossy clip edge.
   fx=plan();fx['layers'][0].update({'clip_rect':{'x':145,'y':96,'width':34,'height':64},'glow':{'color':'#ff0000','radius':10,'opacity':1}})
   f=render(w,root,fx,'fx.mp4')[12];assert np.max(f[:, :138])<15 and np.max(f[:,185:])<15
   assert np.max(f[:89])<15 and np.max(f[167:])<15 and np.all(f[128,162]>100)
   # Lower / upper halo is visible inside clip and outside white shape's vertical AABB.
   assert int(f[102,162,0])>int(f[102,162,1])+15, f[102,162]
   print('PASS keyframe+clip+glow, actual encoded transformed fill/colored halo and far-outside containment')
   z=plan();z['layers'][0]['keyframes'][0]['opacity']=0;black=render(w,root,z,'zero.mp4')[0];assert int(black.max())<=4
   print('PASS zero-opacity initial boundary hold encoded black')
   bad=[]
   def withval(i,k,v):
    p=plan();p['layers'][0]['keyframes'][i][k]=v;return p
   for i,k,v in [(0,'easing','linear'),(1,'time_ms',100),(2,'time_ms',299),(3,'time_ms',1001),(2,'time_ms',600.5),(2,'x',-641),(2,'scale',0),(2,'opacity',1.01),(2,'rotation_deg',721),(3,'bezier',[.22,2,.36,1]),(3,'easing','linear'),(3,'bogus',0)]:bad.append(withval(i,k,v))
   for k,v in [('x0',1),('bezier',[0,0,1,1]),('keyframes',None),('keyframes',KEYS[:1]),('keyframes',[{'time_ms':i*50,'x':0,'y':0} for i in range(13)])]:
    p=plan();p['layers'][0][k]=v;bad.append(p)
   for i,k in [(1,'x'),(3,'bezier')]:
    p=plan();del p['layers'][0]['keyframes'][i][k];bad.append(p)
   huge={'width':1920,'height':1080,'fps':30,'duration_ms':10000,'background':'#000000','layers':[{'kind':'rect','color':'#ffffff','width':500,'height':500,'glow':{'color':'#fffFFF','radius':96,'opacity':1},'keyframes':[{'time_ms':0,'x':0,'y':0,'scale':1},{'time_ms':5000,'x':0,'y':0,'scale':2},{'time_ms':10000,'x':0,'y':0,'scale':1}]}]}
   bad.append(huge)
   for idx,p in enumerate(bad):
    tool(w,'validate_tween_plan',{'plan':p},True)
    tool(w,'render_tween',{'plan':p,'output':f'invalid-{idx}.mp4'},True);assert not (root/f'invalid-{idx}.mp4').exists()
   print(f'PASS {len(bad)}/{len(bad)} invalid plans rejected by validate + render, no partial outputs')
   old=(root/'keyframes.mp4').read_bytes();tool(w,'render_tween',{'plan':p0,'output':'keyframes.mp4'},True);assert (root/'keyframes.mp4').read_bytes()==old
   print('PASS no overwrite')
  finally:w.close()
if __name__=='__main__':main()
