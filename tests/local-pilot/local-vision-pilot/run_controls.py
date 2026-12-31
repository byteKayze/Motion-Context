#!/usr/bin/env python3
import json, sys
sys.dont_write_bytecode=True
from run_pilot import run,R,E,M,P
ROOT=R.parent/'local-vision-adapter'
opts=[str(E),'-m',str(M),'--mmproj',str(P),'--offline','--no-mmproj-offload','-ngl','0','-t','2','-tb','2','-c','1024','-n','24','--temp','0','--seed','7','--no-warmup','--log-colors','off']
results=[]
for i in [1,2,3]:
    question='Which half of the image contains the colored shape, left or right? Answer in one word.' if i<3 else 'Which half of the image contains the colored shape, top or bottom? Answer in one word.'
    results.append(run(f'location{i}',opts+['--image',f'f{i:03}.png','-p',question]))
video_reverse='visual-reverse.mp4'
if not (R/video_reverse).exists():
    (R/'visual-reverse.concat').write_text('file f002.png\nduration 1\nfile f001.png\nduration 1\nfile f001.png\n')
    make=run('fixture-reverse',['/usr/bin/ffmpeg','-hide_banner','-loglevel','error','-f','concat','-safe','1','-i','visual-reverse.concat','-t','2','-vf','fps=1','-threads','2','-c:v','libx264','-preset','ultrafast','-pix_fmt','yuv420p','-an',video_reverse],10)
    assert make['exit_code']==0, make
q='These pictures are in chronological order. How does the object change position from the first picture to the second? Give a short factual answer.'
results.append(run('video21',opts+['--video',video_reverse,'--video-fps','1','--video-timestamp-interval','1000','-p',q]))
(R/'controls-results.json').write_text(json.dumps(results,indent=2,ensure_ascii=False)+'\n')
manifest={'schema':1,'time_base_num':1,'time_base_den':1,'frames':[{'pts':0,'png':'f001.png'},{'pts':1,'png':'f002.png'}]}
(R/'adapter-input.json').write_text(json.dumps(manifest,indent=2)+'\n')
results.append(run('adapter-real',[str(ROOT/'target/release/motion-local-vision'),'analyze','--root',str(R),'--manifest','adapter-input.json','--runtime',str(E),'--model',str(M),'--projector',str(P),'--threads','2','--context','2048','--tokens','192','--timeout-ms','25000'],35))
(R/'controls-results.json').write_text(json.dumps(results,indent=2,ensure_ascii=False)+'\n')
