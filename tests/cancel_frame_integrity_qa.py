#!/usr/bin/env python3
"""Actual native-size frame_integrity cancellation and independent byte/PTS oracle."""
import argparse, hashlib, json, subprocess, sys, tempfile, time
from pathlib import Path
from protocol_smoke import Wire

def send(w,method,params,rid=None):
 if w.era=="inline":params=dict(params,_meta=w.meta)
 p={"jsonrpc":"2.0","method":method,"params":params}
 if rid is not None:p["id"]=rid
 w.send(p)
def start(w,tool,args):
 w.id+=1;r=w.id;send(w,"tools/call",{"name":tool,"arguments":args},r);return r
def recv(w,rid):
 while True:
  v=w.messages.get(timeout=20)
  if isinstance(v,dict) and v.get("id")==rid:return v["result"]
def call(w,tool,args):
 r=recv(w,start(w,tool,args));assert not r.get("isError"),r
 return json.loads(r["content"][0]["text"])
def children(w):
 # Only direct children of our own isolated test MCP process.
 p=subprocess.run(["ps","--ppid",str(w.proc.pid),"-o","pid=,comm="],capture_output=True,text=True)
 return [(int(a.split()[0]),a.split()[1]) for a in p.stdout.splitlines() if len(a.split())==2]
def oracle(root):
 raw=subprocess.check_output(["ffmpeg","-v","error","-nostdin","-threads","1","-i",str(root/"synthetic.mp4"),"-map","0:v:0","-frames:v","3","-pix_fmt","yuv420p","-c:v","rawvideo","-threads:v","1","-f","rawvideo","-"],timeout=20)
 frame_bytes=3840*2160*3//2
 assert len(raw)==3*frame_bytes
 out=[hashlib.sha256(raw[i*frame_bytes:(i+1)*frame_bytes]).hexdigest() for i in range(3)]
 return frame_bytes,out
def assert_normal(v,size,hashes):
 assert v["decoded_frames"]==3 and v["source_width"]==3840 and v["source_height"]==2160 and v["source_pixel_format"]=="yuv420p"
 n,d=v["source_time_base"]
 for i,r in enumerate(v["frames"]):
  assert r["source_pts_ticks"]*n*60==i*d
  assert r["rawvideo_byte_count"]==size and r["sha256"]==hashes[i]
 assert v["adjacent_exact_duplicates"]==2
def main():
 a=argparse.ArgumentParser();a.add_argument("binary",type=Path);a.add_argument("--baseline",type=Path);opt=a.parse_args()
 with tempfile.TemporaryDirectory(prefix="motion-cancel-integrity-") as tmp:
  root=Path(tmp);source=root/"synthetic.mp4"
  subprocess.run(["ffmpeg","-v","error","-nostdin","-f","lavfi","-i","color=c=0x304050:s=3840x2160:r=60:d=1.2","-frames:v","72","-an","-c:v","libx264","-preset","ultrafast","-threads","2","-pix_fmt","yuv420p",str(source)],check=True,timeout=30)
  source_hash=hashlib.sha256(source.read_bytes()).hexdigest();size,hashes=oracle(root)
  small={"path":"synthetic.mp4","start_ms":0,"frame_count":3}
  baseline=None
  if opt.baseline:
   old=Wire(opt.baseline.resolve(),root,"legacy");old.initialize()
   try:baseline=call(old,"frame_integrity",small);assert_normal(baseline,size,hashes)
   finally:old.close()
  for era in ("legacy","inline"):
   w=Wire(opt.binary.resolve(),root,era);w.initialize()
   try:
    before=call(w,"frame_integrity",small);assert_normal(before,size,hashes)
    if baseline is not None:assert before==baseline
    rid=start(w,"frame_integrity",dict(small,frame_count=60));t=time.monotonic();pid=None
    while pid is None:
     pid=next((x for x,name in children(w) if name=="ffmpeg"),None)
     assert time.monotonic()-t<5,"active native hash decoder not observed"
     time.sleep(.003)
    t=time.monotonic();send(w,"notifications/cancelled",{"requestId":rid,"reason":"Independent benign native hash cancellation"})
    while any(x==pid for x,_ in children(w)):
     assert time.monotonic()-t<1.0,"native framehash decoder kept running after cancellation"
     time.sleep(.01)
    stop=time.monotonic()-t
    # Reuse actual frame_integrity entrypoint, not a mock, after cancellation.
    deadline=time.monotonic()+3;busy=0
    while True:
     r=recv(w,start(w,"frame_integrity",small))
     if not r.get("isError"):break
     assert "busy" in str(r).lower() and time.monotonic()<deadline,r
     busy+=1;time.sleep(.005)
    after=json.loads(r["content"][0]["text"]);assert after==before;assert_normal(after,size,hashes)
    assert hashlib.sha256(source.read_bytes()).hexdigest()==source_hash and not list(root.glob(".motion-tmp-*"))
    print(f"PASS {era}: direct active native 60-frame UHD decoder gone after {stop:.3f}s; {busy} busy retries; subsequent 3/3 PTS+raw bytes+SHA exact; normal {('baseline/full JSON and ' if baseline is not None else '')}pre/post results identical; source unchanged.")
   finally:w.close()
if __name__=="__main__":main()
