#!/usr/bin/env python3
import json,sys
sys.dont_write_bytecode=True
from run_pilot import run,R,E
M=R/'Qwen3VL-2B-Instruct-Q4_K_M.gguf'; P=R/'mmproj-Qwen3VL-2B-Instruct-Q8_0.gguf'
opts=[str(E),'-m',str(M),'--mmproj',str(P),'--offline','--no-mmproj-offload','-ngl','0','-t','2','-tb','2','-c','2048','-n','36','--temp','0','--seed','7','--no-warmup','--log-colors','off']
q='These pictures are in chronological order. How does the object change position from the first picture to the second? Give a short factual answer.'
r=[]
for id,img in [('qwen-video12-2fps','visual-only.mp4'),('qwen-video21-2fps','visual-reverse.mp4')]:
    r.append(run(id,opts+['--video',img,'--video-fps','2','--video-timestamp-interval','500','-p',q],90))
(R/'qwen-video-controls-results.json').write_text(json.dumps(r,indent=2,ensure_ascii=False)+'\n')
