#!/usr/bin/env python3
"""Actual CLI regression, using only own silent rendered fixture."""
import argparse, json, subprocess, sys, tempfile
from pathlib import Path
HERE=Path(__file__).resolve().parent
REPO=HERE.parents[1]
def write(p,v):p.write_text(json.dumps(v))
def run(*a,code=None):
 r=subprocess.run([sys.executable,str(HERE/"review_gate.py"),*map(str,a)],capture_output=True,text=True,timeout=100)
 if code is not None:assert r.returncode==code,(r.returncode,r.stdout,r.stderr)
 return r
def main():
 ap=argparse.ArgumentParser();ap.add_argument("--binary",required=True);a=ap.parse_args()
 with tempfile.TemporaryDirectory() as t:
  root=Path(t);plan=root/"plan.json";output=root/"actual"
  base={"schema":1,"width":640,"height":360,"fps":30,"frames":60,"audio":False,"required_criteria":["composition","continuity","timing"],"anchors":[{"id":"start","frame":0,"criteria":["composition","continuity"],"intent":"start"},{"id":"end","frame":59,"criteria":["continuity","timing"],"intent":"end"}]}
  write(plan,base);src=REPO/"examples/live-demo/evidence/edited-tween.mp4"
  run("collect","--binary",a.binary,"--input",src,"--plan",plan,"--out",output,code=0)
  rr=output/"review-template.json";empty=json.loads(rr.read_text());receipt=json.loads((output/"receipt.json").read_text());assert receipt["technical_status"]=="pass"
  res=run("verdict","--dir",output,"--review",rr,code=2);assert json.loads(res.stdout)["status"]=="hold"
  claimed=json.loads(rr.read_text());claimed["full_sequence_observed"]=True;claimed["automatic_quality_review"]={"status":"pass","note":"SYNTHETIC TEST ATTESTATION ONLY"}
  for x in claimed["observations"]:x["status"]="pass";x["note"]="SYNTHETIC TEST ATTESTATION ONLY, not actual creative review"
  f=root/"complete.json";write(f,claimed);res=run("verdict","--dir",output,"--review",f,code=0);assert json.loads(res.stdout)["status"]=="reviewer_attestation_complete"
  broken=json.loads(f.read_text());broken["reviewer_kind"]="text_only";write(f,broken);run("verdict","--dir",output,"--review",f,code=2)
  broken=json.loads(json.dumps(claimed));broken["observations"][0]["status"]="fail";broken["observations"][0]["correction"]="revise clip";write(f,broken);run("verdict","--dir",output,"--review",f,code=2)
  broken=json.loads(json.dumps(claimed));broken["observations"].pop();write(f,broken);run("verdict","--dir",output,"--review",f,code=2)
  broken=json.loads(json.dumps(claimed));broken["receipt_sha256"]="0"*64;write(f,broken);assert run("verdict","--dir",output,"--review",f).returncode!=0
  broken=json.loads(json.dumps(claimed));broken["observations"][0]["anchor_ids"]=["end"];write(f,broken);assert run("verdict","--dir",output,"--review",f).returncode!=0
  write(f,claimed);image=output/receipt["anchors"][0]["image"]["file"];old=image.read_bytes();image.write_bytes(old+b"changed");run("verdict","--dir",output,"--review",f,code=2);image.write_bytes(old)
  source=output/receipt["source"];old=source.read_bytes();source.write_bytes(old+b"changed");run("verdict","--dir",output,"--review",f,code=2);source.write_bytes(old)
  base["width"]=641;write(plan,base);run("collect","--binary",a.binary,"--input",src,"--plan",plan,"--out",root/"bad",code=2)
  base["anchors"][0]["frame"]=-1;write(plan,base);assert run("collect","--binary",a.binary,"--input",src,"--plan",plan,"--out",root/"invalid").returncode!=0
  print("12/12 real CLI evidence/review checks PASS. Test attestations were deliberately synthetic; no visual acceptance claimed.")
if __name__=="__main__":main()
