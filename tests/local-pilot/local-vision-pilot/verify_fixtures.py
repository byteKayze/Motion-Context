#!/usr/bin/env python3
import json,subprocess
from pathlib import Path
R=Path(__file__).resolve().parent
for n,expected in [('visual-only.mp4',[88,295]),('visual-reverse.mp4',[295,88])]:
    p=R/n
    stat=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-show_frames','-show_entries','stream=codec_type,width,height,time_base:frame=pts','-of','json',str(p)],timeout=6))
    assert len(stat['streams'])==1 and stat['streams'][0]['codec_type']=='video'
    assert [stat['streams'][0]['width'],stat['streams'][0]['height']]==[384,384]
    assert stat['streams'][0]['time_base']=='1/16384' and [r['pts'] for r in stat['frames']]==[0,16384]
    raw=subprocess.check_output(['ffmpeg','-hide_banner','-loglevel','error','-threads','2','-i',str(p),'-vf','format=rgb24','-f','rawvideo','-an','-'],timeout=8)
    frames=[raw[i:i+384*384*3] for i in range(0,len(raw),384*384*3)]
    assert len(frames)==2 and all(len(f)==384*384*3 for f in frames)
    cent=[]
    for fr in frames:
        pts=[(i//3%384,i//(384*3)) for i in range(0,len(fr),3) if fr[i]>125 and fr[i]>fr[i+1]*1.8 and fr[i]>fr[i+2]*1.8]
        cent.append([round(sum(p[j] for p in pts)/len(pts),2) for j in (0,1)])
    assert all(abs(c[0]-e)<1 for c,e in zip(cent,expected))
    print(n, 'frames', len(frames),'pts', [r['pts'] for r in stat['frames']], 'time_base 1/16384','centroids',cent)
