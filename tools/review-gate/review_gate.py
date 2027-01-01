#!/usr/bin/env python3
"""Local evidence-first review checkpoint: compact, no opaque aesthetic score."""
import argparse, importlib.util, json, math, sys, shutil, hashlib, subprocess
from pathlib import Path
from fractions import Fraction
REPO=Path(__file__).resolve().parents[2]
spec=importlib.util.spec_from_file_location("mc_demo",REPO/"examples/live-demo/run_demo.py")
demo=importlib.util.module_from_spec(spec);spec.loader.exec_module(demo)
CRITERIA={"composition","continuity","timing","material_contact","typography","audio_sync","reference_alignment"}
STATUSES={"pass","fail","unknown"}
def valid_int(x,lo,hi):return type(x) is int and lo<=x<=hi
def load(path):
 path=Path(path)
 if path.is_symlink() or not path.is_file() or path.stat().st_size>4*1024*1024:raise ValueError("JSON must be a regular file <=4 MiB")
 return json.loads(path.read_text(encoding="utf-8"))
def dump(path,value):Path(path).write_text(json.dumps(value,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
def validate_plan(plan):
 keys={"schema","width","height","fps","frames","audio","required_criteria","anchors"}
 if set(plan)!=keys or plan["schema"]!=1: raise ValueError("invalid closed plan schema")
 if not valid_int(plan["width"],16,1920) or not valid_int(plan["height"],16,1920) or not valid_int(plan["fps"],1,120) or not valid_int(plan["frames"],1,600): raise ValueError("bounded integer width/height/fps/frames")
 if plan["width"]*plan["height"]*plan["frames"]>500_000_000:raise ValueError("native pixel budget")
 if plan["frames"]/plan["fps"]>30:raise ValueError("max 30 seconds; split longer scenes")
 if type(plan["audio"]) is not bool:raise ValueError("audio must be boolean")
 crit=plan["required_criteria"]
 if not isinstance(crit,list) or len(crit)!=len(set(crit)) or not {"composition","continuity","timing"}<=set(crit)<=CRITERIA or (plan["audio"] and "audio_sync" not in crit):raise ValueError("required review criteria invalid")
 anchors=plan["anchors"]
 if not isinstance(anchors,list) or not 1<=len(anchors)<=8:raise ValueError("1–8 anchors")
 ids=set()
 covered=set()
 for x in anchors:
  if not isinstance(x,dict) or set(x)!={"id","frame","criteria","intent"} or not isinstance(x["id"],str) or not x["id"].isascii() or not x["id"].replace("-","").isalnum() or len(x["id"])>24 or x["id"] in ids or not valid_int(x["frame"],0,plan["frames"]-1) or not isinstance(x["intent"],str) or not 1<=len(x["intent"])<=512:raise ValueError("invalid anchor")
  if not isinstance(x["criteria"],list) or not x["criteria"] or not set(x["criteria"])<=set(crit):raise ValueError("invalid anchor criteria")
  ids.add(x["id"]);covered.update(x["criteria"])
 if covered!=set(crit):raise ValueError("all required review criteria need evidence anchors")
 return plan

def display_correct(stream, plan):
 """The review plan describes an upright square-pixel canvas, not just coded size."""
 try:
  if [stream.get("width"),stream.get("height")] != [plan["width"],plan["height"]]:return False
  for key,expected in (("sample_aspect_ratio",Fraction(1)),("display_aspect_ratio",Fraction(plan["width"],plan["height"]))):
   value=stream.get(key)
   if value not in (None,"N/A","0:1") and Fraction(value.replace(":","/"))!=expected:return False
  for row in stream.get("side_data_list",[]):
   if row.get("side_data_type")=="Display Matrix":
    matrix=[int(x) for line in row.get("displaymatrix","").splitlines() if ":" in line for x in line.split(":",1)[1].split()]
    if matrix!=[65536,0,0,0,65536,0,0,0,1073741824] or row.get("rotation",0)!=0:return False
  return True
 except (ValueError,TypeError,AttributeError,ZeroDivisionError):return False

def anchor_matches(image,plan):
 try:
  w,h=image["width"],image["height"]
  # The decoder can round a proportional resize by one pixel.
  return valid_int(w,1,4096) and valid_int(h,1,4096) and abs(w*plan["height"]-h*plan["width"])<=max(plan["width"],plan["height"])
 except (KeyError,TypeError):return False

def quality_stamp(row, index, instant):
 try:
  ticks,base=row["source_pts_ticks"],row["source_time_base"]
  if not valid_int(row["index_in_window"],index,index) or not valid_int(ticks,-(1<<63),(1<<63)-1) or not isinstance(base,list) or len(base)!=2 or not all(valid_int(x,1,(1<<63)-1) for x in base):return False
  observed=row["source_pts_seconds"]
  return type(observed) in (float,int) and math.isfinite(observed) and Fraction(ticks)*Fraction(*base)==instant and math.isclose(observed,float(instant),rel_tol=0,abs_tol=1e-8)
 except (KeyError,TypeError,ValueError,ZeroDivisionError,OverflowError):return False

def quality_window_valid(window, first, count, plan):
 """Structural local evidence consistency; not a signature or semantic attestation."""
 try:
  if not valid_int(window["requested_frame"],first,first) or not valid_int(window["requested_count"],count,count):return False
  result=window["result"]
  if result["requested_frame_count"]!=count or result["decoded_frame_count"]!=count or result["coverage_complete_for_requested_count"] is not True:return False
  if result["source_dimensions_reported"]!=[plan["width"],plan["height"]] or result["analysis_grid"]!=[256,256] or result["scope"]!="deterministic visual quality evidence; no holistic taste or premium score":return False
  for key,i in (("source_pts_first",0),("source_pts_last",count-1)):
   if window[key]!=result[key] or not quality_stamp(result[key],i,Fraction(first+i,plan["fps"])):return False
  if result["source_pts_first"]["source_time_base"]!=result["source_pts_last"]["source_time_base"]:return False
  geometry=result["automatic_foreground_geometry"]
  counts=("eligible_frames","abstained_frames","candidate_safe_margin_frames","candidate_edge_contact_frames")
  if not all(valid_int(geometry[k],0,count) for k in counts):return False
  eligible=geometry["eligible_frames"]
  if eligible+geometry["abstained_frames"]!=count or max(geometry["candidate_safe_margin_frames"],geometry["candidate_edge_contact_frames"])>eligible:return False
  status=("abstained_no_confident_foreground" if not eligible else "review_candidate" if geometry["candidate_safe_margin_frames"] or geometry["candidate_edge_contact_frames"] else "no_candidate_in_eligible_frames")
  if geometry["status"]!=status:return False
  worst=geometry["worst_example"]
  if eligible:
   frame=worst["frame"];j=frame["index_in_window"]
   if not valid_int(j,0,count-1) or not quality_stamp(frame,j,Fraction(first+j,plan["fps"])):return False
  elif worst is not None:return False
  temporal=result["temporal"]
  if not isinstance(temporal.get("note"),str) or not temporal["note"].strip():return False
  if count<3:return temporal["status"]=="abstained_no_temporal_sequence"
  if temporal["status"]!="measured_candidates_only":return False
  counters={"exact_duplicate_adjacent_transitions":count-1,"near_duplicate_transition_count_rgb_mad_le_0_5":count-1,"broad_flash_candidates":count-2,"local_or_broad_flicker_candidates":count-2,"max_return_candidates_in_any_1s":count-2,"short_cycle_centroid_jitter_runs":count-2,"source_pts_gaps_gt_2x_median":count-1}
  if not all(valid_int(temporal[k],0,upper) for k,upper in counters.items()):return False
  if temporal["broad_flash_candidates"]>temporal["local_or_broad_flicker_candidates"] or temporal["exact_duplicate_adjacent_transitions"]>temporal["near_duplicate_transition_count_rgb_mad_le_0_5"]:return False
  for field in ("duplicate_runs","return_events","jitter_events"):
   if not isinstance(temporal[field],list) or len(temporal[field])>32:return False
  if len(temporal["return_events"])!=min(32,temporal["local_or_broad_flicker_candidates"]):return False
  if len(temporal["jitter_events"])!=min(32,temporal["short_cycle_centroid_jitter_runs"]):return False
  return True
 except (KeyError,TypeError,AttributeError,ValueError,ZeroDivisionError):return False

def collect(binary,input,plan_path,out):
 plan=validate_plan(load(plan_path));input=Path(input).resolve()
 if input.suffix.lower() not in (".mp4",".m4v",".mov") or not input.is_file() or input.stat().st_size>128*1024*1024:raise ValueError("explicit local MP4/MOV <=128 MiB")
 out=Path(out).resolve();out.mkdir(exist_ok=False);source=out/("video"+input.suffix.lower());shutil.copyfile(input,source)
 file_sha=demo.sha(source);client=demo.Client(Path(binary).resolve(),out)
 checks=[]; anchors=[]; quality=[]
 def check(id,ok,actual,expected):checks.append({"id":id,"pass":bool(ok),"actual":actual,"expected":expected})
 try:
  info=client.initialize()
  available={t["name"] for t in client.rpc("tools/list",{})["tools"]}
  meta,_=client.call("probe","probe_video",{"path":source.name})
  fp,_=client.call("fingerprint","fingerprint_video",{"path":source.name})
  check("file_identity",fp["sha256"]==file_sha,fp["sha256"],file_sha)
  check("dimensions",[meta["video"]["width"],meta["video"]["height"]]==[plan["width"],plan["height"]],[meta["video"]["width"],meta["video"]["height"]],[plan["width"],plan["height"]])
  check("fps",abs(meta["video"]["avg_fps"]-plan["fps"])<.000001,meta["video"]["avg_fps"],plan["fps"])
  audio=meta.get("audio") is not None
  # The probe audio field is a JSON object or null. No audio content is extracted here.
  check("audio_expected",audio==plan["audio"],audio,plan["audio"])
  check("duration",abs(meta["duration_s"]-plan["frames"]/plan["fps"])<=1/plan["fps"],meta["duration_s"],plan["frames"]/plan["fps"])
  argv=["ffprobe","-v","error","-protocol_whitelist","file,pipe","-format_whitelist","mov","-select_streams","v:0","-show_frames","-show_entries","stream=time_base,width,height,sample_aspect_ratio,display_aspect_ratio:stream_side_data=side_data_type,displaymatrix,rotation:frame=best_effort_timestamp","-of","json","-i",str(source)]
  if meta["duration_s"]>31:raise ValueError("actual clip exceeds review window")
  raw=subprocess.check_output(argv,timeout=40)
  if len(raw)>2_000_000:raise ValueError("ffprobe output cap")
  data=json.loads(raw);base=Fraction(data["streams"][0]["time_base"]);pts=[Fraction(int(x["best_effort_timestamp"]))*base for x in data["frames"]]
  stream=data["streams"][0]
  check("display_geometry",display_correct(stream,plan),{k:stream.get(k) for k in ("width","height","sample_aspect_ratio","display_aspect_ratio","side_data_list")},{"width":plan["width"],"height":plan["height"],"upright_square_pixels":True})
  expected=[Fraction(i,plan["fps"]) for i in range(plan["frames"])]
  check("native_pts",pts==expected,{"count":len(pts),"first":str(pts[0]) if pts else None,"last":str(pts[-1]) if pts else None},{"count":len(expected),"first":str(expected[0]),"last":str(expected[-1])})
  if len(pts)>600:raise ValueError("actual decoded frame cap exceeded")
  native,_=client.call("native","frame_integrity",{"path":source.name,"start_ms":0,"frame_count":min(plan["frames"]+1,600)})
  nbase=Fraction(*native["source_time_base"]);npts=[Fraction(x["source_pts_ticks"])*nbase for x in native["frames"]]
  check("native_full_decode",npts==pts and native["hash_basis"].startswith("decoded native"),len(npts),len(pts))
  for x in plan["anchors"]:
   # floor milliseconds chooses precise source PTS at/after source-relative requested time; verify.
   ms=(1000*x["frame"])//plan["fps"]
   t,imgs=client.call("anchor-"+x["id"],"frame_detail",{"path":source.name,"time_ms":ms,"max_size":min(max(plan["width"],plan["height"]),1920) if max(plan["width"],plan["height"])>=640 else 640})
   actual=demo.exact_time(t)
   check("anchor:"+x["id"],actual==Fraction(x["frame"],plan["fps"]) and len(imgs)==1,str(actual),str(Fraction(x["frame"],plan["fps"])))
   check("anchor_aspect:"+x["id"],len(imgs)==1 and anchor_matches(imgs[0],plan),[imgs[0]["width"],imgs[0]["height"]] if imgs else None,[plan["width"],plan["height"]])
   anchors.append({**x,"source_pts":str(actual),"image":imgs[0]})
  check("visual_quality_available","visual_quality" in available,"visual_quality" in available,True)
  if "visual_quality" in available:
   # Overlap windows to keep boundary transitions in at least one call.
   for i in range(0,len(pts),100):
    count=min(120,len(pts)-i)
    value,_=client.call("quality-"+str(i),"visual_quality",{"path":source.name,"start_ms":(1000*i)//plan["fps"],"frame_count":count})
    window={"requested_frame":i,"requested_count":count,"source_pts_first":value.get("source_pts_first"),"source_pts_last":value.get("source_pts_last"),"result":value}
    quality.append(window)
    check("quality_window:"+str(i),quality_window_valid(window,i,count,plan),{"count":value.get("decoded_frame_count"),"first":value.get("source_pts_first"),"last":value.get("source_pts_last")}, {"count":count,"first":str(Fraction(i,plan["fps"])),"last":str(Fraction(i+count-1,plan["fps"]))})
  if plan["audio"] and plan["frames"]/plan["fps"]>=.2:
   loudness,_=client.call("loudness","audio_loudness",{"path":source.name,"start_ms":0,"duration_ms":max(200,round(plan["frames"]*1000/plan["fps"]))})
  else:loudness=None
  check("unchanged",demo.sha(input)==file_sha and demo.sha(source)==file_sha,demo.sha(source),file_sha)
  receipt={"schema":1,"source":source.name,"source_sha256":file_sha,"plan":plan,"server":info["serverInfo"],"technical_status":"pass" if all(x["pass"] for x in checks) else "fail","checks":checks,"anchors":anchors,"native_duplicate_count":native["adjacent_exact_duplicates"],"audio_loudness":loudness,"automatic_quality":quality,"creative_status":"review_required","note":"Actual native evidence only. Exact duplicate frames can be intentional. No artistic, semantic or perceptual acceptance is produced by these checks."}
  dump(out/"receipt.json",receipt);dump(out/"review-template.json",{"schema":1,"source_sha256":file_sha,"receipt_sha256":demo.sha(out/"receipt.json"),"full_sequence_observed":False,"automatic_quality_review":{"status":"unknown","note":""},"reviewer_kind":"vision_host_or_human","observations":[{"criterion":c,"status":"unknown","anchor_ids":[a["id"] for a in anchors if c in a["criteria"]],"note":"","correction":""} for c in plan["required_criteria"]]})
  print(receipt["technical_status"],"creative review required",len(pts),"native PTS",len(anchors),"sample images");return receipt
 finally:client.close()

def verdict(directory,review_path):
 directory=Path(directory).resolve();r=load(directory/"receipt.json");p=validate_plan(r["plan"]);v=load(review_path)
 if set(v)!={"schema","source_sha256","receipt_sha256","full_sequence_observed","automatic_quality_review","reviewer_kind","observations"} or v["schema"]!=1 or v["source_sha256"]!=r["source_sha256"] or v["receipt_sha256"]!=demo.sha(directory/"receipt.json") or type(v["full_sequence_observed"]) is not bool or v["reviewer_kind"] not in ("vision_host_or_human","text_only"):raise ValueError("review not bound to exact source or invalid schema")
 source=directory/r["source"]; reasons=[]
 if source.parent!=directory or source.is_symlink() or not source.is_file() or demo.sha(source)!=r["source_sha256"]:reasons.append("source bytes changed")
 byid={a["id"]:a for a in r["anchors"]}
 planned={a["id"]:a for a in p["anchors"]}
 if len(byid)!=len(r["anchors"]) or set(byid)!=set(planned):reasons.append("anchor inventory differs from plan")
 for id,a in byid.items():
  expected=planned.get(id)
  try:
   if expected is None or any(a.get(k)!=expected[k] for k in ("frame","criteria","intent")) or Fraction(a["source_pts"])!=Fraction(expected["frame"],p["fps"]) or not anchor_matches(a["image"],p):reasons.append("anchor evidence differs from plan: "+id)
  except (KeyError,TypeError,ValueError,ZeroDivisionError):reasons.append("invalid anchor evidence: "+id)
 for a in byid.values():
  f=directory/a["image"]["file"]
  if f.parent!=directory or f.is_symlink() or not f.is_file() or demo.sha(f)!=a["image"]["sha256"]:reasons.append("anchor bytes changed: "+a["id"])
 if r["technical_status"]!="pass":reasons.append("technical failure")
 starts=list(range(0,p["frames"],100))
 required={"file_identity","dimensions","fps","audio_expected","duration","display_geometry","native_pts","native_full_decode","visual_quality_available","unchanged"}
 required.update("quality_window:"+str(i) for i in starts)
 for id in planned:required.update(("anchor:"+id,"anchor_aspect:"+id))
 checks=r.get("checks")
 if not isinstance(checks,list) or not all(isinstance(c,dict) and isinstance(c.get("id"),str) and c.get("pass") is True for c in checks):reasons.append("technical check failed or missing")
 else:
  ids=[c["id"] for c in checks]
  if len(ids)!=len(set(ids)) or not required<=set(ids):reasons.append("technical check inventory incomplete; recollect")
 quality=r.get("automatic_quality")
 if not isinstance(quality,list) or len(quality)!=len(starts) or not all(quality_window_valid(v,i,min(120,p["frames"]-i),p) for i,v in zip(starts,quality)):
  reasons.append("quality evidence is missing or inconsistent; recollect")
 elif isinstance(checks,list) and all(isinstance(c,dict) and isinstance(c.get("id"),str) for c in checks):
  bycheck={c["id"]:c for c in checks}
  for i,window in zip(starts,quality):
   count=min(120,p["frames"]-i)
   row=bycheck.get("quality_window:"+str(i),{})
   actual={"count":count,"first":window["source_pts_first"],"last":window["source_pts_last"]}
   expected={"count":count,"first":str(Fraction(i,p["fps"])),"last":str(Fraction(i+count-1,p["fps"]))}
   if row.get("actual")!=actual or row.get("expected")!=expected:reasons.append("quality check contradicts receipt; recollect")
 if not v["full_sequence_observed"] or v["reviewer_kind"]=="text_only":reasons.append("continuous visual review unconfirmed")
 aq=v["automatic_quality_review"]
 if not isinstance(aq,dict) or set(aq)!={"status","note"} or aq["status"] not in STATUSES or not isinstance(aq["note"],str):raise ValueError("invalid automatic-quality review")
 if r.get("automatic_quality") and (aq["status"]!="pass" or not aq["note"].strip()):reasons.append("automatic-quality candidate review unconfirmed")
 obs=v["observations"]; seen=set()
 if not isinstance(obs,list):raise ValueError("invalid observations")
 for o in obs:
  if set(o)!={"criterion","status","anchor_ids","note","correction"} or o["criterion"] not in p["required_criteria"] or o["criterion"] in seen or o["status"] not in STATUSES or not isinstance(o["anchor_ids"],list) or not o["anchor_ids"] or not all(i in byid and o["criterion"] in byid[i]["criteria"] for i in o["anchor_ids"]) or not isinstance(o["note"],str) or not isinstance(o["correction"],str):raise ValueError("invalid observation or evidence association")
  seen.add(o["criterion"])
  if o["status"]!="pass" or not o["note"].strip():reasons.append(o["criterion"]+": "+o["status"]+" or missing observation")
  if o["status"]=="fail" and not o["correction"].strip():reasons.append(o["criterion"]+": missing repair")
 if seen!=set(p["required_criteria"]):reasons.append("missing required criteria")
 result={"status":"hold" if reasons else "reviewer_attestation_complete","reasons":reasons,"source_sha256":r["source_sha256"],"note":"No independent verification of subjective reviewer claims. This is not automated aesthetic acceptance."}
 print(json.dumps(result,ensure_ascii=False));return result
def main():
 ap=argparse.ArgumentParser(description=__doc__);sub=ap.add_subparsers(dest="cmd",required=True)
 c=sub.add_parser("collect");c.add_argument("--binary",required=True);c.add_argument("--input",required=True);c.add_argument("--plan",required=True);c.add_argument("--out",required=True)
 v=sub.add_parser("verdict");v.add_argument("--dir",required=True);v.add_argument("--review",required=True)
 a=ap.parse_args()
 if a.cmd=="collect":r=collect(a.binary,a.input,a.plan,a.out);return 0 if r["technical_status"]=="pass" else 2
 r=verdict(a.dir,a.review);return 0 if r["status"]=="reviewer_attestation_complete" else 2
if __name__=="__main__":sys.exit(main())
