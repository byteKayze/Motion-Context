import os, json, statistics, subprocess, sys, tempfile, time
from pathlib import Path
base=Path(__file__).resolve().parent.parent;exe=base/'target/release/motion-own-transfer';model=base/'v4/weights-v4.hex';gate=base/'v4/gate-v4.txt';data=base/'v4/test-40.gray';size=18432
n=0
def check(x):
 global n
 assert x
 n+=1
with tempfile.TemporaryDirectory() as d:
 d=Path(d);p=d/'clip.gray';bad=d/'bad'
 def run(m=model,g=gate):
  return subprocess.run([exe,'infer-raw',m,g,p],capture_output=True,timeout=5)
 with data.open('rb') as f:
  for i in range(7):
   p.write_bytes(f.read(size));r=run();check(r.returncode==0);a=json.loads(r.stdout);check(a['label'] in ["hold","local_motion","global_translation","cut","exposure_flash","unknown"]);check(a['trust']=="untrusted_model_hypothesis");check(a['review_required'] is True);check(a['abstained']==(a['label']=="unknown"));check(abs(sum(a['scores'])-1)<5e-6)
 for x in [b'',bytes(size-1),bytes(size+1)]:p.write_bytes(x);check(run().returncode==2)
 p.write_bytes(bytes(size));check(run().returncode==0)
 m=model.read_text()
 for x in [m+"00000000",m.replace("V4","V9"),m[:90],m.replace("113","114",1),"x"*100001]:bad.write_text(x);check(run(m=bad).returncode==2)
 for g in ["TRANSFER-GATE-V4 NaN .40","TRANSFER-GATE-V4 .55 1.01","BOGUS .55 .40",gate.read_text()+"junk","a"*101]:bad.write_text(g);check(run(g=bad).returncode==2)
 with data.open('rb') as f:p.write_bytes(f.read(size))
 timings=[];rss=[]
 for i in range(30):
  t=time.perf_counter();pid=os.fork()
  if pid==0:
   fd=os.open(os.devnull,os.O_WRONLY);os.dup2(fd,1);os.close(fd);os.execv(exe,[str(exe),"infer-raw",str(model),str(gate),str(p)])
  _,status,u=os.wait4(pid,0);check(status==0);timings.append((time.perf_counter()-t)*1000);rss.append(u.ru_maxrss)
 print(json.dumps({"runs":30,"median_wall_ms":statistics.median(timings),"p95_wall_ms":sorted(timings)[28],"max_rss_kib":max(rss),"includes_fork_exec_and_model_load":True}))
print(f"{n}/{n} actual CLI assertions passed")
