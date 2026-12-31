#!/usr/bin/env python3
from pathlib import Path
import math,subprocess,json,hashlib
R=Path(__file__).resolve().parent
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def run(a):return subprocess.check_output(a,stderr=subprocess.STDOUT,timeout=25)
rows=json.loads((R/'test/plan.json').read_text());assert len(rows)==224
sample=R/'test/samples';sample.mkdir()
for r in rows:
 p=R/'test/videos'/(r['id']+'.mp4')
 q=json.loads(run(['ffprobe','-v','error','-select_streams','v:0','-show_frames','-show_streams','-show_entries','stream=codec_name,width,height,nb_frames,r_frame_rate,time_base:frame=best_effort_timestamp','-of','json',str(p)]))
 st=q['streams'][0];assert [st['width'],st['height']]==[128,96];a,b=map(int,st['time_base'].split('/'));ticks=[int(x['best_effort_timestamp'])for x in q['frames']];assert len(ticks)==r['source_frames'];assert all(x<y for x,y in zip(ticks,ticks[1:]))
 all_s=json.loads(run(['ffprobe','-v','error','-show_entries','stream=codec_type','-of','json',str(p)]));assert [x['codec_type']for x in all_s['streams']]==['video']
 rgb=run(['ffmpeg','-v','error','-threads','1','-i',str(p),'-vf','scale=64:48:flags=bicubic','-fps_mode','passthrough','-an','-pix_fmt','rgb24','-f','rawvideo','-'])
 n=64*48*3;assert len(rgb)==len(ticks)*n
 idx=r['sample_indices'];pts=[round(ticks[i]*a*1e6/b)for i in idx];assert pts==[0,166667,333333,500000,666667,833333]
 assert all(125000<=y-x<=210000 for x,y in zip(pts,pts[1:]));assert 700000<=pts[-1]-pts[0]<=950000
 raw=b''.join(rgb[i*n:(i+1)*n]for i in idx);assert len(raw)==55296
 s=sample/(r['id']+'.rgb');s.write_bytes(raw)
 r.update({"time_base":st['time_base'],"actual_pts_ticks":[ticks[i]for i in idx],"actual_pts_us":pts,
 "video_sha":sha(p),"rgb_sha":sha(s),"actual_source_frames":len(ticks),"audio_streams":0,
 "crf": [18,30,40][r['seed']%3]})
with (R/'test/frozen-ground-truth.json').open('x')as f:json.dump(rows,f,indent=2)
files=['test/plan.json','test/frozen-ground-truth.json','freeze-test.py','FIT-FREEZE.sha256']
files += [str(p.relative_to(R))for p in sorted((R/'test/videos').glob('*.mp4'))]
files += [str(p.relative_to(R))for p in sorted(sample.glob('*.rgb'))]
with (R/'TEST-FREEZE.sha256').open('x')as f:
 for x in files:f.write(f'{sha(R/x)}  {x}\n')
print(f"frozen {len(rows)} test clips, {sum(x['actual_source_frames']for x in rows)} source frames, {len(rows)*6} sampled frames, manifest {len(files)} items, sha {sha(R/'TEST-FREEZE.sha256')}")
