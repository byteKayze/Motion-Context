#!/usr/bin/env python3
"""Actual RGB v5 crop-local hypothesis; exact source PTS, no full-scene claim."""
import argparse,json,math,subprocess,tempfile
from pathlib import Path
from protocol_smoke import Wire
def main():
 p=argparse.ArgumentParser();p.add_argument('binary',type=Path);a=p.parse_args()
 with tempfile.TemporaryDirectory(prefix='motion-own-roi-') as name:
  root=Path(name)
  subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=size=128x96:rate=30:duration=2','-an','-c:v','libx264','-pix_fmt','yuv420p',str(root/'fixture.mp4')],check=True)
  w=Wire(a.binary.resolve(),root,'legacy');w.initialize()
  try:
   def pred(extra={},error=False):
    r=w.request('tools/call',{'name':'motion_model_predict_rgb','arguments':{'path':'fixture.mp4','start_ms':0,**extra}})['result']
    assert bool(r.get('isError'))==error,r
    return json.loads(r['content'][0]['text']) if not error else None
   p0=pred();full=pred({'roi':[0,0,1,1]});assert p0['scores']==full['scores'] and p0['source_timeline']==full['source_timeline']
   assert full['scope']=='crop_only' and full['roi_display_pixels']==[0,0,128,96]
   crop=pred({'roi':[17/128,11/96,99/128,83/96]})
   assert crop['scope']=='crop_only' and crop['roi_display_pixels']==[17,11,99,83],crop
   assert crop['source_timeline']==p0['source_timeline'] and len(crop['scores'])==7
   assert all(math.isfinite(x) for x in crop['scores']) and 'within this crop only' in crop['scope_caution']
   for invalid in [[.1,.2,.1,.8],[-1,0,1,1],[0,0,1,2],[0,0,.01,.01],[0,1],None,['a',0,1,1]]:
    pred({'roi':invalid},True)
   # Actual display rotation metadata, source area unchanged.
   subprocess.run(['ffmpeg','-v','error','-display_rotation','90','-i',str(root/'fixture.mp4'),'-c','copy',str(root/'rotate.mp4')],check=True)
   r=w.request('tools/call',{'name':'motion_model_predict_rgb','arguments':{'path':'rotate.mp4','start_ms':0,'roi':[.25,.25,.75,.75]}})['result'];assert not r.get('isError'),r
   rr=json.loads(r['content'][0]['text']);assert rr['roi_display_pixels']==[24,32,72,96] and rr["source_timeline"]==p0["source_timeline"],(rr["roi_display_pixels"],rr["source_timeline"]==p0["source_timeline"])
   r=w.request('tools/call',{'name':'motion_model_predict_spaced','arguments':{'path':'fixture.mp4','start_ms':0,'roi':[0,0,1,1]}})['result'];assert r.get('isError')
  finally:w.close()
 print('PASS ROI: full crop equals old scores, odd exact crop bounds and source PTS, 90-degree display rotation, seven invalid ROI plus v4 unsupported ROI fail closed.')
if __name__=='__main__':main()
