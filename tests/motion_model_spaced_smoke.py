#!/usr/bin/env python3
"""Actual native PTS selection, cadence abstention and no frame generation."""
import argparse,json,math,subprocess,tempfile
from pathlib import Path
from fractions import Fraction
from protocol_smoke import Wire

def main():
 p=argparse.ArgumentParser();p.add_argument('binary',type=Path);a=p.parse_args()
 with tempfile.TemporaryDirectory(prefix='motion-own-v4-') as name:
  root=Path(name)
  for fps in [4,6,7,24,30,60,120]:
   subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i',f'testsrc2=size=128x96:rate={fps}:duration=2','-an','-c:v','libx264','-pix_fmt','yuv420p',str(root/f'{fps}.mp4')],check=True)
  w=Wire(a.binary.resolve(),root,'legacy');w.initialize()
  try:
   def pred(path,start,error=False):
    r=w.request('tools/call',{'name':'motion_model_predict_spaced','arguments':{'path':path,'start_ms':start}})['result']
    assert bool(r.get('isError'))==error,r
    return json.loads(r['content'][0]['text']) if not error else None
   for fps in [4,6,7,24,30,60,120]:
    path=f'{fps}.mp4';v=pred(path,0)
    probe=json.loads(subprocess.check_output(['ffprobe','-v','error','-select_streams','v:0','-show_frames','-show_streams','-show_entries','frame=best_effort_timestamp:stream=time_base','-of','json',str(root/path)]))
    tb=Fraction(probe['streams'][0]['time_base']);times=[Fraction(x['best_effort_timestamp'])*tb for x in probe['frames']]
    candidates=[Fraction(x['pts_ticks'])*Fraction(*x['source_time_base']) for x in v['candidate_timeline']]
    assert candidates==[t for t in times if t<Fraction(3,2)],(fps,candidates,v)
    actual=[Fraction(x['pts_ticks'])*Fraction(*x['source_time_base']) for x in v['source_timeline']]
    assert v['review_required'] and v['decoded_frames']==len(candidates) and v['model']=='MotionOwn transfer v4' and v['candidate_window_complete']
    if fps==4:
     assert actual==[] and v['selected_frames']==0 and v['label']=='unknown' and v['reason']=='no_feasible_cadence_schedule' and 'scores' not in v,v
    else:
     # On these CFR rates the optimal path uses the unique closest frame
     # interval to 1/6s every step. 7fps's actual 1/7s is within support.
     step=1 if fps==7 else fps//6
     assert actual==[times[k*step] for k in range(6)],(fps,actual,v)
     assert v['selected_frames']==6 and len(v['scores'])==6 and all(math.isfinite(x) for x in v['scores']) and abs(sum(v['scores'])-1)<1e-5,v
    print('PASS native',fps,'fps',list(map(float,actual)),v['label'],v.get('reason'))
   eof=pred('60.mp4',1800);assert eof['selected_frames']==0 and 'scores' not in eof and eof['label']=='unknown',eof
   for path,start in [('60.mp4',2000),('../60.mp4',0),('absent.mp4',0),('60.mp4',-1)]:pred(path,start,True)
   print('PASS short EOF and 4 invalid requests.')
  finally:w.close()
if __name__=='__main__':main()
