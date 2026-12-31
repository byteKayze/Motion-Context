#!/usr/bin/env python3
import json,sys
sys.dont_write_bytecode=True
from run_pilot import run,R,E
M=R/'Qwen3VL-2B-Instruct-Q4_K_M.gguf'
P=R/'mmproj-Qwen3VL-2B-Instruct-Q8_0.gguf'
assert M.stat().st_size==1107409952 and P.stat().st_size==445053216
opts=[str(E),'-m',str(M),'--mmproj',str(P),'--offline','--no-mmproj-offload','-ngl','0','-t','2','-tb','2','-c','2048','-n','36','--temp','0','--seed','7','--no-warmup','--log-colors','off']
p='What colored shape is shown, and where is it in the picture? Give a short factual answer.'
q='These pictures are in chronological order. How does the object change position from the first picture to the second? Give a short factual answer.'
cases=[]
for i in [1,2,3]:
    cases.append((f'image{i}',['--image',f'f{i:03}.png','-p',p]))
    question='Which half of the image contains the colored shape, left or right? Answer in one word.' if i<3 else 'Which half of the image contains the colored shape, top or bottom? Answer in one word.'
    cases.append((f'location{i}',['--image',f'f{i:03}.png','-p',question]))
for key,value in [('sequence12','f001.png,f002.png'),('sequence21','f002.png,f001.png')]: cases.append((key,['--image',value,'-p',q]))
for key,value in [('video12','visual-only.mp4'),('video21','visual-reverse.mp4')]: cases.append((key,['--video',value,'--video-fps','1','--video-timestamp-interval','1000','-p',q]))
results=[]
for key,argv in cases:
    r=run('qwen-'+key,opts+argv,90)
    results.append(r)
    (R/'qwen-results.json').write_text(json.dumps(results,indent=2,ensure_ascii=False)+'\n')
    if r['exit_code'] or r['timeout']:
        print('Stopping on first incompatible case.',flush=True)
        break
if len(results)==len(cases) and all(x['exit_code']==0 for x in results):
    bridge=R.parent/'local-vision-adapter'/'target/release/motion-local-vision'
    results.append(run('qwen-adapter-real',[str(bridge),'analyze','--root',str(R),'--manifest','adapter-input.json','--runtime',str(E),'--model',str(M),'--projector',str(P),'--threads','2','--context','2048','--tokens','192','--timeout-ms','60000'],75))
    (R/'qwen-results.json').write_text(json.dumps(results,indent=2,ensure_ascii=False)+'\n')
