#!/usr/bin/env python3
"""Actual two-protocol regression for independent single-image versus video candidate limits."""
import argparse,json,sys,tempfile,subprocess,time
from pathlib import Path
from PIL import Image,ImageDraw
P=argparse.ArgumentParser(description=__doc__);P.add_argument('binary',type=Path);P.add_argument('--repo',type=Path,default=Path(__file__).resolve().parents[1]);P.add_argument('--fixtures',type=Path,help='Already authored fixture folder; otherwise generate locally');P.add_argument('--receipt',type=Path);a=P.parse_args();sys.path.insert(0,str(a.repo.resolve()/'tests'));from protocol_smoke import Wire

def gen(root):
 im=Image.new('RGB',(3840,2160),(48,64,80));d=ImageDraw.Draw(im);d.ellipse((520,800,1040,1320),fill=(43,195,205));d.ellipse((2800,800,3320,1320),fill=(230,110,71));im.save(root/'two-disks.png')
 for name,fps,dur,scale in [('uhd120-disks.mp4','120','1',None),('timelapse.mp4','1/5','15','192:144')]:
  cmd=['ffmpeg','-v','error','-nostdin','-n','-loop','1','-framerate',fps,'-i',str(root/'two-disks.png'),'-t',dur]
  if scale:cmd+=['-vf','scale='+scale]
  subprocess.run(cmd+['-an','-c:v','libx264','-preset','ultrafast','-threads','2','-crf','28','-pix_fmt','yuv420p',str(root/name)],check=True,timeout=60)

def check(root):
 out=[]
 for era in ('legacy','inline'):
  w=Wire(a.binary.resolve(),root,era);w.initialize()
  try:
   for file,ms,pts in [('uhd120-disks.mp4',0,0),('uhd120-disks.mp4',500,500000),('timelapse.mp4',0,0),('timelapse.mp4',1000,5000000),('timelapse.mp4',11000,None)]:
    p=json.loads(subprocess.check_output(['ffprobe','-v','error','-select_streams','v:0','-show_entries','stream=time_base:frame=best_effort_timestamp_time','-of','json',str(root/file)]));native=[round(float(f['best_effort_timestamp_time'])*1e6)for f in p['frames']];assert next((x for x in native if x>=ms*1000),None)==pts
    t=time.monotonic();r=w.request('tools/call',{'name':'object_state_frame','arguments':{'path':file,'time_ms':ms,'scope':'color_coded_objects'}});res=r.get('result',{});err='error' in r or bool(res.get('isError'));q=json.loads(res['content'][0]['text']) if not err else None
    if pts is not None:
     good=(not err and q['decoded_frames']==q['selected_frames']==q['candidate_frame_cap']==1 and q['candidate_window_complete'] and q['candidate_window_ms'] is None and q['candidate_window_mode']=='first_frame_search' and len(q['source_timeline'])==1 and q['source_timeline'][0]['pts_us']==pts and len(q['scores'])==5 and q['review_required'] and q['label']=='both_separate' and all(o['visible_pixels']>0 for o in q['objects']))
    else:good=(not err and q['decoded_frames']==q['selected_frames']==0 and q['label']=='ambiguous' and q['reason']=='no_actual_frame' and 'scores' not in q)
    out.append({'era':era,'tool':'object_state_frame','path':file,'time_ms':ms,'expected_pts_us':pts,'ok':good,'wall_s':round(time.monotonic()-t,4),'result':q,'error':r.get('error') if err else None})
   t=time.monotonic();r=w.request('tools/call',{'name':'object_event_video','arguments':{'path':'uhd120-disks.mp4','start_ms':0,'scope':'color_coded_objects'}});res=r.get('result',{});err='error' in r or bool(res.get('isError'));q=json.loads(res['content'][0]['text']) if not err else None
   good=not err and q['decoded_frames']==q['candidate_frame_cap']==120 and not q['candidate_window_complete'] and q['selected_frames']==0 and q['label']=='unknown_mixed' and q['reason']=='candidate_frame_cap_reached' and q['abstained'] and 'scores' not in q
   out.append({'era':era,'tool':'object_event_video','path':'uhd120-disks.mp4','time_ms':0,'ok':good,'wall_s':round(time.monotonic()-t,4),'result':q})
  finally:w.close()
 return out

def main():
 if a.fixtures: rows=check(a.fixtures.resolve())
 else:
  with tempfile.TemporaryDirectory() as td:
   root=Path(td);gen(root);rows=check(root)
 if a.receipt:a.receipt.write_text(json.dumps(rows,indent=2)+'\n')
 print('PASS',sum(r['ok']for r in rows),'/',len(rows));print('RED',[(r['era'],r['tool'],r['path'],r['time_ms'])for r in rows if not r['ok']]);assert all(r['ok']for r in rows)
if __name__=='__main__':main()
