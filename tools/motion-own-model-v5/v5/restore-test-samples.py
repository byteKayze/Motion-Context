#!/usr/bin/env python3
"""Restore omitted bulk raw RGB test samples from authenticated original videos."""
from pathlib import Path
import hashlib,json,subprocess
R=Path(__file__).resolve().parent
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
rows=json.loads((R/'test/frozen-ground-truth.json').read_text());assert len(rows)==224
sample=R/'test/samples';sample.mkdir(exist_ok=True)
for r in rows:
 src=R/'test/videos'/(r['id']+'.mp4');assert sha(src)==r['video_sha']
 probe=json.loads(subprocess.check_output(['ffprobe','-v','error','-select_streams','v:0','-show_frames','-show_streams','-show_entries','stream=time_base:frame=best_effort_timestamp','-of','json',str(src)],timeout=25))
 st=probe['streams'][0];assert st['time_base']==r['time_base']
 ticks=[int(x['best_effort_timestamp'])for x in probe['frames']];assert len(ticks)==r['actual_source_frames']
 idx=r['sample_indices'];assert [ticks[i]for i in idx]==r['actual_pts_ticks']
 rgb=subprocess.check_output(['ffmpeg','-v','error','-threads','1','-i',str(src),'-vf','scale=64:48:flags=bicubic','-fps_mode','passthrough','-an','-pix_fmt','rgb24','-f','rawvideo','-'],timeout=25)
 n=64*48*3;assert len(rgb)==len(ticks)*n
 raw=b''.join(rgb[i*n:(i+1)*n]for i in idx);assert len(raw)==55296 and hashlib.sha256(raw).hexdigest()==r['rgb_sha']
 p=sample/(r['id']+'.rgb')
 if p.exists():assert sha(p)==r['rgb_sha']
 else:
  with p.open('xb')as f:f.write(raw)
for line in (R/'TEST-FREEZE.sha256').read_text().splitlines():
 h,p=line.split('  ',1);assert sha(R/p)==h,p
print('224/224 exact RGB sample SHA/actual PTS, complete test freeze verified')
