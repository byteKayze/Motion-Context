#!/usr/bin/env python3
"""Real MCP v5 RGB frames, exact cadence, actual scores and optional frozen benchmark."""
import argparse,json,math,subprocess,tempfile
from pathlib import Path
from protocol_smoke import Wire

def main():
 p=argparse.ArgumentParser();p.add_argument('binary',type=Path);p.add_argument('--holdout',type=Path);a=p.parse_args()
 with tempfile.TemporaryDirectory(prefix='motion-own-rgb-') as name:
  root=Path(name)
  for fps in [4,6,24,30,60]:
   subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i',f'testsrc2=size=128x96:rate={fps}:duration=2','-an','-c:v','libx264','-pix_fmt','yuv420p',str(root/f'{fps}.mp4')],check=True)
  w=Wire(a.binary.resolve(),root,'legacy');w.initialize()
  try:
   def pred(path,start,error=False):
    r=w.request('tools/call',{'name':'motion_model_predict_rgb','arguments':{'path':path,'start_ms':start}})['result']
    assert bool(r.get('isError'))==error,r
    return json.loads(r['content'][0]['text']) if not error else None
   for fps in (4,6,24,30,60):
    r=pred(f'{fps}.mp4',0);assert r['model']=='MotionOwn RGB v5' and r['review_required'] and r['input_format']=='RGB24 normalized 64x48'
    if fps==4:assert r['selected_frames']==0 and 'scores' not in r and r['abstained']
    else:
     assert r['selected_frames']==6 and len(r['scores'])==7 and 'chroma_change' in r['labels']
     assert [x['pts_us'] for x in r['source_timeline']]==[0,166667,333333,500000,666667,833333]
     assert all(math.isfinite(x) and 0<=x<=1 for x in r['scores']) and abs(sum(r['scores'])-1)<1e-5
   r=pred('60.mp4',1800);assert r['selected_frames']==0 and 'scores' not in r and r['abstained']
   for path,start in [('60.mp4',2000),('../60.mp4',0),('absent.mp4',0),('60.mp4',-1)]:pred(path,start,True)
   print('PASS v5 actual MCP RGB, 4/6/24/30/60fps exact PTS, EOF, four invalids')
  finally:w.close()
 if a.holdout:
  base=a.holdout.resolve();w=Wire(a.binary.resolve(),base/'test/videos','legacy');w.initialize()
  rows=json.loads((base/'results-v5.json').read_text())['rows']
  try:
   for x in rows:
    r=w.request('tools/call',{'name':'motion_model_predict_rgb','arguments':{'path':x['id']+'.mp4','start_ms':0}})['result'];assert not r.get('isError'),r
    p=json.loads(r['content'][0]['text'])
    assert [z['pts_us'] for z in p['source_timeline']]==x['actual_pts_us']
    assert p['label']==x['v5_label']
    assert len(p['scores'])==7 and max(abs(a-b) for a,b in zip(p['scores'],x['v5_scores']))<1e-6
  finally:w.close()
  print(f'PASS {len(rows)}/{len(rows)} frozen authored video clips: actual MCP PTS, labels, score parity')
if __name__=='__main__':main()
