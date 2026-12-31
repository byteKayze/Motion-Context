#!/usr/bin/env python3
"""Exercise real MCP decoding and selective model without external assets."""
import argparse,json,math,subprocess,tempfile
from pathlib import Path
from protocol_smoke import Wire

def main():
 p=argparse.ArgumentParser();p.add_argument('binary',type=Path);a=p.parse_args()
 with tempfile.TemporaryDirectory(prefix='motion-own-') as name:
  root=Path(name)
  subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','color=c=gray:size=64x48:rate=6:duration=2','-an','-c:v','libx264','-pix_fmt','yuv420p',str(root/'hold.mp4')],check=True)
  w=Wire(a.binary.resolve(),root,'legacy');w.initialize()
  try:
   def pred(path,start,error=False):
    r=w.request('tools/call',{'name':'motion_model_predict','arguments':{'path':path,'start_ms':start}})['result']
    assert bool(r.get('isError'))==error,r
    return json.loads(r['content'][0]['text']) if not error else None
   v=pred('hold.mp4',0)
   assert v['decoded_frames']==6 and len(v['source_timeline'])==6 and v['review_required']
   assert v['model']=='MotionOwn selective v3' and v['label'] in ('hold','unknown'),v
   assert len(v['scores'])==6 and all(math.isfinite(x) and 0<=x<=1 for x in v['scores']) and abs(sum(v['scores'])-1)<1e-5
   for i,x in enumerate(v['source_timeline']):
    assert abs(x['seconds']-i/6)<1e-5,(i,x)
   eof=pred('hold.mp4',1800);assert eof['decoded_frames']<6 and eof['label']=='unknown' and eof['abstained'] and 'scores' not in eof,eof
   for path,start in [('hold.mp4',2000),('../hold.mp4',0),('absent.mp4',0),('hold.mp4',-1)]:pred(path,start,True)
   print('PASS real MCP MotionOwn: six ordered PTS, normalized finite scores, selective hold label, EOF no inference, four rejects')
  finally:w.close()
if __name__=='__main__':main()
