#!/usr/bin/env python3
"""Independent original scene, real FFmpeg CFR/VFR source timestamps.
No model fitting or model changes; all samples taken from actual decoded source."""
import json, math, pathlib, subprocess, tempfile
base=pathlib.Path(__file__).resolve().parent.parent
out=base/'v4/cadence'
out.mkdir(exist_ok=True)
W,H=64,48; N=W*H
def run(a): return subprocess.check_output(a,stderr=subprocess.STDOUT,timeout=60)
def generate(fps):
 p=out/f'{fps}.gray'
 with p.open('xb') as f:
  for i in range(fps+1):
   t=i/fps
   # Physical model-space translation 6 pixels/s, same texture and trajectory.
   b=bytearray()
   for y in range(H):
    for x in range(W):
     u=x-6*t;v=y
     z=105+33*math.sin(u*.32+v*.11)+29*math.cos(v*.25-u*.18)+13*math.sin(u*.84)*math.cos(v*.71)
     # Stationary world foreground patch translates with the camera.
     if (u-42)**2/60+(v-18)**2/45<1:z+=55
     if 8<u<18 and 29<v<41:z-=45
     b.append(max(0,min(255,round(z))))
   f.write(b)
 mp=out/f'{fps}.mp4'
 run(['ffmpeg','-v','error','-threads','1','-f','rawvideo','-pixel_format','gray','-video_size','64x48','-framerate',str(fps),'-i',str(p),'-an','-c:v','libx264','-threads','1','-crf','18','-pix_fmt','yuv420p',str(mp)])
 return mp
def decode(mp):
 q=json.loads(run(['ffprobe','-v','error','-select_streams','v:0','-show_frames','-show_entries','frame=best_effort_timestamp_time','-of','json',str(mp)]))
 pts=[round(float(f['best_effort_timestamp_time'])*1e6) for f in q['frames']]
 raw=run(['ffmpeg','-v','error','-threads','1','-i',str(mp),'-an','-fps_mode','passthrough','-pix_fmt','gray','-f','rawvideo','-'])
 assert len(raw)==len(pts)*N,(len(raw),len(pts))
 return raw,pts
def evaluate(name,raw,pts,indices):
 selected=[pts[i] for i in indices]
 p=out/(name+'.clip.gray')
 p.write_bytes(b''.join(raw[i*N:(i+1)*N] for i in indices))
 q=run([base/'v4/inference/parity',p,*map(str,selected)]).decode().splitlines()
 old=json.loads(run([base/'target/release/motion-own-selective','infer-raw',base/'weights-v3.hex',base/'gate-v3.txt',p]))
 return {'scenario':name,'actual_pts_us':selected,'span_us':selected[-1]-selected[0],'frame_indices':indices,
         'v3_label':old['label'],'v3_conf':old['max_softmax_uncalibrated'],
         'v4_raw':q[0],'v4_timed':q[1]}
rows=[]
for fps in [6,24,30,60]:
 mp=generate(fps);raw,pts=decode(mp)
 rows.append(evaluate(f'{fps}fps-native-six',raw,pts,list(range(6))))
 step=fps//6;rows.append(evaluate(f'{fps}fps-actual-spaced-six',raw,pts,[k*step for k in range(6)]))
for name, indices in [('vfr-in-range',[0,9,20,29,41,50]),('vfr-out-of-range',[0,5,20,22,44,50])]:
 mp=out/(name+'.mp4')
 # Select only actual existing frames; preserve timestamps, no fps normalization.
 expr='+'.join(f'eq(n\\,{i})' for i in indices)
 run(['ffmpeg','-v','error','-threads','1','-i',str(out/'60.mp4'),'-vf','select='+expr,'-fps_mode','vfr','-an','-c:v','libx264','-threads','1','-crf','18','-pix_fmt','yuv420p',str(mp)])
 raw,pts=decode(mp);assert len(pts)==6
 rows.append(evaluate(name,raw,pts,list(range(6))))
for r in rows:
 expected=all(125000<=b-a<=210000 for a,b in zip(r['actual_pts_us'],r['actual_pts_us'][1:])) and 700000<=r['span_us']<=950000
 assert ('cadence_outside_supported_window' not in r['v4_timed'])==expected
print(json.dumps(rows,indent=2))
