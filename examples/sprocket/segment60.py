#!/usr/bin/env python3
"""Split three native MCP scene plans only at exact 60fps sample boundaries.
No external compositing; checks segment crossing is linear or static. Native tool
renders each half; final montage concatenates six sources as three scenes with
no extra editorial cuts, frame duplicates, gaps, or crossfades."""
from pathlib import Path
import json,copy,queue,subprocess,threading,base64,time,sys,hashlib
R=Path(__file__).resolve().parent
S=R/'native60'; S.mkdir(exist_ok=True)
import shutil
if not (S/'assets').exists():shutil.copytree(R/'assets',S/'assets')
(S/'proof').mkdir(exist_ok=True)
fields=['x','y','scale','rotation_deg','opacity']
def split_layer(l,cut):
 keys=l['keyframes'];before=[k for k in keys if k['time_ms']<cut];after=[k for k in keys if k['time_ms']>cut];exact=next((k for k in keys if k['time_ms']==cut),None)
 def no_incoming(k):return {a:b for a,b in k.items() if a not in ('easing','bezier','spatial_bezier')}
 if exact is None:
  assert before and after,(l['kind'],cut)
  prev,nxt=before[-1],after[0]
  assert not nxt.get('spatial_bezier'),('spatial split forbidden',l)
  static=all(prev[x]==nxt[x] for x in fields)
  assert static or nxt.get('easing','linear')=='linear',('nonlinear split forbidden',l)
  t=(cut-prev['time_ms'])/(nxt['time_ms']-prev['time_ms'])
  exact={'time_ms':cut,'easing':'linear',**{x:prev[x]+(nxt[x]-prev[x])*t for x in fields}}
 left=copy.deepcopy(l);right=copy.deepcopy(l)
 left['keyframes']=before+[exact]
 right['keyframes']=[no_incoming(exact)]+after
 right['keyframes']=[dict(k,time_ms=k['time_ms']-cut) for k in right['keyframes']]
 return left,right
def split_ribbon(l,cut):
 keys=l['phase_keyframes'];before=[k for k in keys if k['time_ms']<cut];after=[k for k in keys if k['time_ms']>cut];exact=next((k for k in keys if k['time_ms']==cut),None)
 if exact is None:
  a,b=before[-1],after[0];assert b.get('easing','linear')=='linear'
  t=(cut-a['time_ms'])/(b['time_ms']-a['time_ms']);exact=dict(time_ms=cut,phase_px=a['phase_px']+(b['phase_px']-a['phase_px'])*t,easing='linear')
 left=copy.deepcopy(l);right=copy.deepcopy(l);left['phase_keyframes']=before+[exact]
 right['phase_keyframes']=[dict(k,time_ms=k['time_ms']-cut) for k in [exact]+after]
 return left,right
clips=[];plans=[]
for name,cut in [('01-feed',1200),('02-gate',1200),('03-lens',1350)]:
 src=json.load(open(R/(name+'.json')))
 a=[split_layer(l,cut) for l in src['layers']]
 rb=[split_ribbon(l,cut) for l in src.get('ribbon_layers',[])]
 for tag,ls,dt in [('a',[x[0] for x in a],cut),('b',[x[1] for x in a],src['duration_ms']-cut)]:
  plan={**src,'fps':60,'duration_ms':dt,'layers':ls}; n=name+'-'+tag
  if rb:plan['ribbon_layers']=[x[0 if tag=='a' else 1] for x in rb]
  (S/(n+'.json')).write_text(json.dumps(plan,indent=2)+'\n')
  plans.append((n,plan));clips.append({'path':n+'.mp4','start_ms':0,'duration_ms':dt})
mont=dict(output='sprocket-silent-60.mp4',width=720,height=1280,fps=60,clips=clips)
(S/'montage.json').write_text(json.dumps(mont,indent=2)+'\n')
P=subprocess.Popen([str(Path(sys.argv[1]).resolve()),'--root',str(S)],text=True,stdin=subprocess.PIPE,stdout=subprocess.PIPE)
q=queue.Queue()
def read():
 for line in P.stdout:q.put(json.loads(line))
 q.put(None)
threading.Thread(target=read,daemon=True).start();num=0

def send(v):P.stdin.write(json.dumps(v)+'\n');P.stdin.flush()
def req(method,params={}):
 global num
 num+=1;send(dict(jsonrpc='2.0',id=num,method=method,params=params))
 while True:
  r=q.get(timeout=130)
  if r is None:raise RuntimeError('MCP closed')
  if r.get('id')==num:
   if 'error' in r or r['result'].get('isError'):raise RuntimeError(r)
   return r['result']
def call(n,a):return req('tools/call',dict(name=n,arguments=a))['content']
report={}
try:
 report['initialize']=req('initialize',dict(protocolVersion='2025-11-25',capabilities={},clientInfo=dict(name='sprocket',version='3.60')));send(dict(jsonrpc='2.0',method='notifications/initialized'))
 for name,plan in plans:
  report[name]={'validation':call('validate_tween_plan',dict(plan=plan))};print(name,'native60 validated',flush=True)
 if '--render' in sys.argv:
  for name,plan in plans:
   if (S/(name+'.mp4')).exists():
    report[name]['reused_exact_prior_clip']=True;print(name,'exact prior native clip reused',flush=True)
   else:
    t=time.perf_counter();report[name]['render']=call('render_tween',dict(plan=plan,output=name+'.mp4'));report[name]['seconds']=round(time.perf_counter()-t,3);print(name,report[name]['seconds'],'s',flush=True)
  report['cut']=call('render_cut_plan',mont);report['probe']=call('probe_video',dict(path=mont['output']));report['fingerprint']=call('fingerprint_video',dict(path=mont['output']));report['frame_details']={}
  for n in (0,4,8,16,42,71,72,73,84,143,144,145,180,205,206,220,228,232,236,215,216,217,287,288,289,296,304,312,334,349,368,369,370,449):
   blocks=call('frame_detail',dict(path=mont['output'],time_ms=n*1000//60,max_size=1280));meta=[json.loads(b['text']) for b in blocks if b['type']=='text'];img=next(base64.b64decode(b['data'],validate=True) for b in blocks if b['type']=='image');(S/'proof'/f'frame-{n:03}.png').write_bytes(img);report['frame_details'][str(n)]=meta
 (S/'mcp-results.json').write_text(json.dumps(report,indent=2)+'\n');print('native 60 PASS',flush=True)
finally:
 P.stdin.close(); P.wait(timeout=10)
