#!/usr/bin/env python3
"""Actual CLI smoke test on generated local clips. No user media."""
import hashlib, json, pathlib, subprocess, sys, tempfile
bin=pathlib.Path(sys.argv[1]).resolve(); model=pathlib.Path(sys.argv[2]).resolve(); data=pathlib.Path(sys.argv[3]).resolve()
size=64*48*6
labels=["hold","local_motion","global_translation","cut","exposure_flash"]
n=0
def check(b):
 global n
 assert b
 n+=1
with tempfile.TemporaryDirectory() as d:
 d=pathlib.Path(d); raw=d/"input.gray"; original=model.read_text()
 def run(m=model,p=raw):
  return subprocess.run([str(bin),"infer-raw",str(m),str(p)],capture_output=True,timeout=5)
 with data.open("rb") as f:
  for i, label in enumerate(labels):
   raw.write_bytes(f.read(size))
   r=run();check(r.returncode==0); j=json.loads(r.stdout)
   check(j["label"]==label);check(j["trust"]=="untrusted_model_hypothesis");check(j["review_required"] is True)
   check(len(j["scores"])==5 and abs(sum(j["scores"])-1)<5e-6)
 raw.write_bytes(b"");check(run().returncode==2)
 raw.write_bytes(bytes(size-1));check(run().returncode==2)
 raw.write_bytes(bytes(size+1));check(run().returncode==2)
 raw.write_bytes(bytes(size));check(run().returncode==0)
 bad=d/"bad.hex"
 for v in [original+"00000000",original.replace("V1","V9"),original[:90],original.replace(" ", "  ",1).replace("71", "72",1),"x"*100001]:
  bad.write_text(v);check(run(bad).returncode==2)
print(f"{n}/{n} actual CLI assertions passed")
