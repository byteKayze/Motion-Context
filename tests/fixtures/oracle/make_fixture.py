"""Original diagnostic fixtures, no media downloads, no musical material.
Python is a QA oracle only; production backend is Rust.
"""
from pathlib import Path
import math, json, subprocess, wave, struct
from PIL import Image, ImageDraw
import numpy as np
P=Path(__file__).resolve().parent
W,H,FPS,N=320,180,24,96
def ff(*args,**kw):
    return subprocess.run(['ffmpeg','-v','error','-y',*map(str,args)],check=True,**kw)
def probe(path):
    return json.loads(subprocess.check_output(['ffprobe','-v','error','-select_streams','v:0','-show_frames','-show_entries','frame=best_effort_timestamp_time','-of','json',str(path)]))
def bezier(a,b,t):return 3*(1-t)**2*t*a+3*(1-t)*t*t*b+t**3
def ease(progress):
    lo,hi=0.,1.
    for _ in range(52):
        m=(lo+hi)/2
        if bezier(.22,.36,m)<progress:lo=m
        else:hi=m
    return bezier(1,1,(lo+hi)/2)
raw=bytearray();truth=[]
for n in range(N):
    t=n/FPS
    # Deliberate stills, one low-amplitude gray flash, true tween and hold.
    x=40 if n<24 else 280 if n>=72 else round(40+240*ease((n-24)/47))
    bg=(70,70,70) if n==12 else (18,23,36)
    im=Image.new('RGB',(W,H),bg); d=ImageDraw.Draw(im)
    d.rectangle((x-10,80,x+10,100),fill=(240,210,40))
    raw.extend(im.tobytes()); truth.append(dict(frame=n,timestamp_us=round(t*1e6),cx=x,cy=90,phase='hold' if n<24 or n>=72 else 'tween',flash=n==12))
wav=P/'sync-impulses.wav'
# Three isolated, short nonmusical discontinuities for synchronization measurements.
rate=48000
samples=np.zeros(rate*4,dtype='<i2')
for t in (.5,1,3):samples[int(t*rate):int(t*rate)+96]=10000
with wave.open(str(wav),'wb') as f:f.setnchannels(1);f.setsampwidth(2);f.setframerate(rate);f.writeframes(samples.tobytes())
ff('-f','rawvideo','-pix_fmt','rgb24','-s',f'{W}x{H}','-r',FPS,'-i','pipe:0','-i',wav,'-c:v','ffv1','-pix_fmt','bgr0','-c:a','pcm_s16le',P/'tween-sync.mkv',input=bytes(raw))
# Decode actual encoded pixels, independent centroid measurement.
decoded=subprocess.check_output(['ffmpeg','-v','error','-i',str(P/'tween-sync.mkv'),'-map','0:v:0','-f','rawvideo','-pix_fmt','rgb24','pipe:1'])
arr=np.frombuffer(decoded,dtype=np.uint8).reshape((-1,H,W,3));assert len(arr)==N
for f,expected in zip(arr,truth):
    ys,xs=np.where((f[:,:,0]==240)&(f[:,:,1]==210)&(f[:,:,2]==40))
    assert len(xs)==441 and abs(xs.mean()-expected['cx'])<.01 and abs(ys.mean()-90)<.01,expected
pts=[round(float(i['best_effort_timestamp_time'])*1e6) for i in probe(P/'tween-sync.mkv')['frames']]
assert len(pts)==96 and all(a<b for a,b in zip(pts,pts[1:]))
assert max(abs(a['timestamp_us']-b) for a,b in zip(truth,pts))<=500
pcm=subprocess.check_output(['ffmpeg','-v','error','-i',str(P/'tween-sync.mkv'),'-map','0:a:0','-f','s16le','pipe:1'])
s=np.frombuffer(pcm,dtype='<i2');onsets=np.where((s!=0)&(np.r_[0,s[:-1]]==0))[0].tolist()
assert onsets==[24000,48000,144000],onsets
# VFR exact controlled intervals via ffconcat; last duplicate final-frame marker.
v=P/'vfr_inputs';v.mkdir(exist_ok=True)
dur=[.04,.12,.08,.24,.04]
for i in range(len(dur)):
    im=Image.new('RGB',(160,90),(30+28*i,70+10*i,120));ImageDraw.Draw(im).rectangle((10+20*i,25,30+20*i,45),fill=(255,255,255));im.save(v/f'{i}.png')
lines=['ffconcat version 1.0']
for i,d in enumerate(dur):
    lines.extend([f"file 'vfr_inputs/{i}.png'",f'duration {d:.2f}'])
lines.append("file 'vfr_inputs/4.png'")
(P/'vfr.ffconcat').write_text('\n'.join(lines)+'\n')
ff('-f','concat','-safe','1','-i',P/'vfr.ffconcat','-fps_mode','vfr','-c:v','ffv1',P/'vfr.mkv')
actual=[round(float(i['best_effort_timestamp_time'])*1e6) for i in probe(P/'vfr.mkv')['frames']]
expected=[0,40000,160000,240000,480000,520000];assert actual==expected,actual
(P/'truth.json').write_text(json.dumps({'tween':{'codec':'FFV1 lossless','frame_count':96,'fps':24,'curve':[.22,1,.36,1],'pts_max_error_us':max(abs(a['timestamp_us']-b) for a,b in zip(truth,pts)),'frames':truth,'audio_impulse_sample_indices':onsets,'audio_hz':rate,'intentional_flash_frame':12},'vfr':{'pts_us':actual,'frame_count':6,'interval_us':[b-a for a,b in zip(actual,actual[1:])]}},indent=2))
(P/'QA.txt').write_text(f'96/96 actual lossless decoded centroids match truth exactly; 96/96 monotonic PTS, max rounding {max(abs(a["timestamp_us"]-b) for a,b in zip(truth,pts))} us; 3/3 nonmusical impulse onsets exact samples {onsets}; VFR 6/6 exact PTS {actual}; intervals irregular. One intentional low-amplitude single-frame flash and planned holds. Not a showcase, no protected media.\n')
print((P/'QA.txt').read_text())
