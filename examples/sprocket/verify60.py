#!/usr/bin/env python3
"""Independent actual FFmpeg decode + PTS, seam, phase, sun verification."""
from pathlib import Path
from fractions import Fraction
import sys,json,hashlib,subprocess,math
import numpy as np
from PIL import Image
R=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else Path(__file__).resolve().parent/'native60'
P=R/'sprocket-silent-60.mp4'
report={}
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def probe(p,n):
 j=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-show_frames','-of','json',str(p)]));st=j['streams'];f=[x for x in j['frames'] if x['media_type']=='video'];assert len(st)==1 and st[0]['codec_type']=='video';s=st[0];assert (s['width'],s['height'])==(720,1280) and s['codec_name']=='h264' and Fraction(s['avg_frame_rate'])==60 and len(f)==n
 tb=Fraction(s['time_base']);assert [int(x['best_effort_timestamp'])*tb for x in f]==[Fraction(i,60) for i in range(n)],p
 return {'frames':n,'fps':'60/1','last_pts':str(Fraction(n-1,60)),'sha256':sha(p),'silent':True,'exact_pts':True}
for name,count in [('01-feed-a',72),('01-feed-b',72),('02-gate-a',72),('02-gate-b',72),('03-lens-a',81),('03-lens-b',81),('sprocket-silent-60',450)]:report[name]=probe(R/(name+'.mp4'),count)
w,h=360,640
q=subprocess.Popen(['ffmpeg','-hide_banner','-loglevel','error','-i',str(P),'-vf',f'scale={w}:{h}:flags=area','-f','rawvideo','-pix_fmt','rgb24','-'],stdout=subprocess.PIPE)
frames=[];diff=[0.0];roi=[0.0];prev=None
for i in range(450):
 raw=q.stdout.read(w*h*3);assert len(raw)==w*h*3,(i,len(raw));a=np.frombuffer(raw,np.uint8).reshape((h,w,3));frames.append(hashlib.sha256(raw).hexdigest())
 if prev is not None:
  d=np.abs(a.astype(np.int16)-prev.astype(np.int16));diff.append(float(d.mean()));roi.append(float(d[250:374,128:232].mean()))
 prev=a
assert not q.stdout.read(1) and q.wait()==0
# Exact internal subplan boundaries should be ordinary adjacent motion or static
# holds, never additional editorial cuts. Actual, independently decoded pixels.
cut={i:diff[i] for i in [144,288]};seams={i:diff[i] for i in [72,216,369]}
assert cut[144]>10 and cut[288]>10
seam_near={i:float(np.mean(diff[i-3:i]+diff[i+1:i+4])) for i in seams}
assert seams[72]<max(3.0,2*seam_near[72]),(seams,seam_near)
assert seams[216]<.5 and seams[369]<.5,(seams,seam_near)
pre=float(np.mean(roi[155:195]));hold=float(np.mean(roi[207:228]));post=float(np.mean(roi[239:270]));assert hold<min(pre,post)*.33,(pre,hold,post)
# Actual warm sun shape at final seated frame 287 and fully opened lens frames.
# Full decoded PNG from native frame_detail. Compare centroid and area directly.
def sun(i):
 a=np.array(Image.open(R/'proof'/f'frame-{i:03}.png').convert('RGB')).astype(np.int16);yy,xx=np.mgrid[0:1280,0:720];r=((xx-405)**2+(yy-565)**2<32**2)
 mask=r&(a[:,:,0]>170)&(a[:,:,0]>a[:,:,1]+42)&(a[:,:,0]>a[:,:,2]+75)
 y,x=np.nonzero(mask)
 return dict(pixels=len(x),centroid=[float(np.mean(x)) if len(x) else None,float(np.mean(y)) if len(x) else None],bbox=[int(min(x)),int(min(y)),int(max(x)),int(max(y))] if len(x) else None)
sun_poses={str(i):sun(i) for i in [287,288,312,334,349,449]}
a,b=sun_poses['287'],sun_poses['449'];assert a['pixels']>1600 and b['pixels']>1600,(a,b);assert math.dist(a['centroid'],b['centroid'])<4,(a,b);assert .90<a['pixels']/b['pixels']<1.10,(a,b)
# Verify detail metadata against exact requested frame timestamps, not PNG names.
meta=json.load(open(R/'mcp-results.json'))['frame_details']
for i,r in meta.items():
 q=r[0]; a0,b0=q['source_time_base'];assert Fraction(q['source_pts_ticks']*a0,b0)==Fraction(int(i),60),(i,q)
report['motion']={'editorial_cut_delta':cut,'internal_segment_delta':seams,'internal_neighbor_mean':seam_near,'macro_roi_pre_hold_post':[pre,hold,post], 'sun':sun_poses,'full_frame_count':len(frames),'distinct_frame_hashes':len(set(frames)), 'native_detail_pts_verified':len(meta),'end_hold_mean':float(np.mean(diff[350:]))}
report['result']='PASS (actual native 60fps 450-frame full decode; 3 scene cuts represented by two editorial boundary differences, three invisible segment seams; actual phase re-seat and full sun match)'
(R/'independent-verification.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2))
