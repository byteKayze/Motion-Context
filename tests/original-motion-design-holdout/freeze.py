#!/usr/bin/env python3
"""Read only our authored clips. Exact actual source PTS + no CFR synthesis."""
from pathlib import Path
import hashlib,json,subprocess,math
from PIL import Image,ImageDraw
R=Path(__file__).resolve().parent
def sha(x):return hashlib.sha256(x).hexdigest()
def run(a):return subprocess.check_output(a,stderr=subprocess.STDOUT,timeout=45)
rows=json.loads((R/'plan.json').read_text());assert len(rows)==30
sample=R/'sample-gray';sample.mkdir(exist_ok=True)
contact=Image.new('RGB',(960,760),(20,25,34));draw=ImageDraw.Draw(contact)
for j,r in enumerate(rows):
 p=R/'videos'/(r['id']+'.mp4')
 probe=json.loads(run(['ffprobe','-v','error','-show_streams','-show_frames','-select_streams','v:0','-show_entries','stream=codec_name,width,height,nb_frames,r_frame_rate,time_base:frame=best_effort_timestamp,best_effort_timestamp_time,pkt_duration_time','-of','json',str(p)]))
 stream=probe['streams'][0];frames=probe['frames'];assert len(frames)==r['source_frames'];assert int(stream['width'])==256 and int(stream['height'])==192
 # Verify no audio stream exists.
 all_s=json.loads(run(['ffprobe','-v','error','-show_entries','stream=codec_type','-of','json',str(p)]));assert [x['codec_type'] for x in all_s['streams']]==['video']
 ticks=[int(f['best_effort_timestamp'])for f in frames];a,b=map(int,stream['time_base'].split('/'));pts=[round(t*a*1e6/b)for t in ticks];assert all(x<y for x,y in zip(ticks,ticks[1:]))
 gray=run(['ffmpeg','-v','error','-threads','1','-i',str(p),'-vf','scale=64:48:flags=bicubic','-fps_mode','passthrough','-an','-pix_fmt','gray','-f','rawvideo','-'])
 assert len(gray)==len(pts)*64*48, (r['id'],len(gray),len(pts))
 idx=r['sample_indices'];selected=[pts[i]for i in idx];assert selected==r['expected_pts_us'];assert all(125000<=y-x<=210000 for x,y in zip(selected,selected[1:]))
 raw=b''.join(gray[i*3072:(i+1)*3072] for i in idx);assert len(raw)==18432
 q=sample/(r['id']+'.gray');q.write_bytes(raw)
 r.update({"video_sha256":sha(p.read_bytes()),"gray_sha256":sha(raw),"stream_time_base":stream['time_base'],"actual_pts_ticks":[ticks[i]for i in idx],"actual_pts_us":selected,"source_frame_count_actual":len(frames),"audio_streams":0,
  "model_invoked_at_freeze":False})
 # Visual contact sheet uses actual H264 decoded RGB frame 12/15 (mid-shot).
 rgb=run(['ffmpeg','-v','error','-threads','1','-i',str(p),'-vf',f'select=eq(n\\,{r["source_fps"]//2})','-fps_mode','passthrough','-frames:v','1','-pix_fmt','rgb24','-f','rawvideo','-'])
 assert len(rgb)==256*192*3
 pic=Image.frombytes('RGB',(256,192),rgb).resize((148,111),Image.Resampling.LANCZOS)
 x=5+(j%6)*160;y=5+(j//6)*151
 contact.paste(pic,(x,y));draw.text((x,y+113),r['id'].split('-',2)[0]+' '+r['label'].replace('_',' ')[:21],fill=(232,238,244));draw.text((x,y+128),r['view'],fill=(159,178,200))
contact.save(R/'contact-sheet.png')
frozen=R/'frozen-ground-truth.json'
with frozen.open('x') as f:json.dump(rows,f,ensure_ascii=False,indent=2)
manifest=['author.py','plan.json','freeze.py','frozen-ground-truth.json','contact-sheet.png']
manifest += [str(p.relative_to(R))for p in sorted((R/'videos').glob('*.mp4'))]
manifest += [str(p.relative_to(R))for p in sorted(sample.glob('*.gray'))]
with (R/'FREEZE.sha256').open('x')as f:
 for q in manifest:f.write(f'{sha((R/q).read_bytes())}  {q}\n')
print(f'FROZEN before inference: {len(rows)} clips, {len(manifest)} manifest items, total {sum(r["source_frame_count_actual"] for r in rows)} source frames, {len(rows)*6} exact ordered source sample PTS, no audio.')
print('FREEZE SHA256',sha((R/'FREEZE.sha256').read_bytes()))
