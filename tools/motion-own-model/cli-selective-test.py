#!/usr/bin/env python3
"""Actual CLI regression + independent wait4 benchmark, on synthetic data only."""
import json, os, pathlib, resource, statistics, subprocess, sys, tempfile, time
exe, model, gate, data=[pathlib.Path(x).resolve() for x in sys.argv[1:]]
size=64*48*6
labels=["hold","local_motion","global_translation","cut","exposure_flash","unknown","unknown"]
n=0
def check(b):
 global n
 assert b
 n+=1
with tempfile.TemporaryDirectory() as d:
 d=pathlib.Path(d); raw=d/"input.gray"; original=model.read_text(); g0=gate.read_text()
 def run(m=model,g=gate,p=raw):
  return subprocess.run([str(exe),"infer-raw",str(m),str(g),str(p)],capture_output=True,timeout=5)
 with data.open("rb") as f:
  for i,label in enumerate(labels):
   raw.write_bytes(f.read(size));r=run();check(r.returncode==0); j=json.loads(r.stdout)
   check(j["label"]==label);check(j["trust"]=="untrusted_model_hypothesis");check(j["review_required"] is True)
   check(j["abstained"]==(label=="unknown"));check(len(j["scores"])==6 and abs(sum(j["scores"])-1)<5e-6)
   if i==5: print("OOD example",json.dumps(j))
 raw.write_bytes(b"");check(run().returncode==2)
 raw.write_bytes(bytes(size-1));check(run().returncode==2)
 raw.write_bytes(bytes(size+1));check(run().returncode==2)
 raw.write_bytes(bytes(size));check(run().returncode==0)
 bad=d/"bad.hex"
 for v in [original+"00000000",original.replace("V3","V9"),original[:90],original.replace("91", "92",1),"x"*100001]:
  bad.write_text(v);check(run(bad).returncode==2)
 for v in ["SELECTIVE-GATE-V3 nan 0.35","SELECTIVE-GATE-V3 0.0 1.01","INVALID 0.0 0.35",g0+"junk","x"*101]:
  bad.write_text(v);check(run(g=bad).returncode==2)
 with data.open("rb") as f:raw.write_bytes(f.read(size))
 timings=[];rss=[]
 for i in range(30):
  t=time.perf_counter();p=os.fork()
  if p==0:
   fd=os.open(os.devnull,os.O_WRONLY);os.dup2(fd,1);os.close(fd);os.execv(str(exe),[str(exe),"infer-raw",str(model),str(gate),str(raw)])
  _,status,u=os.wait4(p,0)
  check(status==0);timings.append((time.perf_counter()-t)*1000);rss.append(u.ru_maxrss)
 print("benchmark",json.dumps({"runs":30,"median_wall_ms":statistics.median(timings),"p95_wall_ms":sorted(timings)[28],"max_rss_kib":max(rss),"includes_fork_exec_and_model_load":True}))
print(f"{n}/{n} actual CLI assertions passed")
