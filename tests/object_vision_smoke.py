#!/usr/bin/env python3
"""Actual MCP integration against independently frozen original object-event corpus."""
import argparse, importlib.util, json, zipfile, hashlib, shutil, tempfile, subprocess
from pathlib import Path
REPO=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location("mc_demo",REPO/"examples/live-demo/run_demo.py")
demo=importlib.util.module_from_spec(spec);spec.loader.exec_module(demo)
def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument("binary",type=Path);p.add_argument("--full",action="store_true");a=p.parse_args()
 archive=REPO/"tools/object-vision/Own-Vision-Events-RGB-v3-Synthetic-QA.zip"
 assert demo.sha(archive)=="6095ba8b0aa474ee163c5717a73284bbed22785b87da8a5b4830fcffcfc22690"
 with tempfile.TemporaryDirectory() as td:
  root=Path(td)
  with zipfile.ZipFile(archive) as z:
   expected=json.loads(z.read("results.json")); manifest={l.split("  ",1)[1]:l.split("  ",1)[0] for l in z.read("MANIFEST.sha256").decode().splitlines()}
   video=expected["rows"] if a.full else [r for r in expected["rows"] if int(r["id"].split("-")[2])==0]
   img=expected["image_rows"] if a.full else [r for r in expected["image_rows"] if r["frame_i"]==0]
   for id in {r["id"] for r in video+img}:
    name="test/videos/"+id+".mp4";data=z.read(name);assert hashlib.sha256(data).hexdigest()==manifest[name]
    (root/(id+".mp4")).write_bytes(data)
  c=demo.Client(a.binary.resolve(),root);hello=c.initialize();tools=c.rpc("tools/list",{})["tools"];assert len(tools)==23
  vpass=ipass=0;worst=0.0
  try:
   for row in video:
    r,_=c.call("v","object_event_video",{"path":row["id"]+".mp4","start_ms":0,"scope":"color_coded_objects"})
    assert r["scope"]=="color_coded_objects" and r["label"]==row["event"] and r["abstained"]==row["abstained"] and r["review_required"] and r["trust"]=="untrusted_model_hypothesis",row["id"]
    assert [t["pts_us"] for t in r["source_timeline"]]==row["actual_pts_us"],row["id"]
    e=max(abs(x-y)for x,y in zip(r["scores"],row["scores"]));assert e<2e-6,(row["id"],e);worst=max(worst,e);vpass+=1
   for row in img:
    # seek to floor(ms) so first actual PTS is the selected original frame.
    r,_=c.call("i","object_state_frame",{"path":row["id"]+".mp4","time_ms":row["actual_pts_us"]//1000,"scope":"color_coded_objects"})
    assert r["scope"]=="color_coded_objects" and r["label"]==row["image_label"] and r["review_required"] and r["trust"]=="untrusted_model_hypothesis",(row["id"],row["frame_i"])
    assert r["source_timeline"][0]["pts_us"]==row["actual_pts_us"]
    e=max(abs(x-y)for x,y in zip(r["scores"],row["scores"]));assert e<2e-6,(row["id"],e);worst=max(worst,e)
    for x,y in zip(r["objects"],row["objects"]):
     assert x["identity"]==y["identity"] and x["visible_pixels"]==y["visible_pixels"]
     if x["centroid_model_px"] is not None:assert max(abs(i-j)for i,j in zip(x["centroid_model_px"],y["centroid"]))<.0006
    ipass+=1
   path=video[0]["id"]+".mp4"
   for name,args in [("object_event_video",{"path":path,"start_ms":0,"scope":"generic"}),("object_state_frame",{"path":path,"time_ms":0,"scope":"generic"}),("object_event_video",{"path":"../outside.mp4","start_ms":0,"scope":"color_coded_objects"}),("object_event_video",{"path":path,"start_ms":0}),("object_state_frame",{"path":path,"time_ms":-1,"scope":"color_coded_objects"})]:
    c.call("bad",name,args,expect_error=True)
   r,_=c.call("short","object_event_video",{"path":path,"start_ms":950,"scope":"color_coded_objects"})
   assert r["abstained"] and r["label"]=="unknown_mixed" and "scores" not in r
   print(f"PASS {vpass}/{len(video)} actual MCP video parity, {ipass}/{len(img)} actual image state parity, 5 invalid + 1 cadence abstention, max score delta {worst:.9f}; scope color-coded only.")
  finally:c.close()
if __name__=="__main__":main()
