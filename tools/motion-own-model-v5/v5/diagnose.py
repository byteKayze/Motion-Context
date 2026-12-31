#!/usr/bin/env python3
"""Read only final frozen v5 results; optional already-seen prior own authored data.
No training/correction or model/gate writes."""
from pathlib import Path
import json,statistics,subprocess,hashlib,tempfile
R=Path(__file__).resolve().parent;B=R.parent
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
summary=json.loads((R/'results-v5.json').read_text());errors=[]
for x in summary['rows']:
 if x['label']==x['v5_label']:continue
 raw=(R/'test/samples'/(x['id']+'.rgb')).read_bytes();n=64*48*3;a,b=raw[:n],raw[-n:]
 d=[abs(i-j)for i,j in zip(a,b)];mx=[max(d[k:k+3])for k in range(0,n,3)]
 gray=lambda p:[(299*p[k]+587*p[k+1]+114*p[k+2]+500)//1000 for k in range(0,n,3)]
 gd=[abs(i-j)for i,j in zip(gray(a),gray(b))]
 y={k:x[k]for k in ['id','family','seed','label','unknown_kind','crf','macro','v5_label','v5_max_softmax_uncalibrated','v5_scores','v3_label','v4_label']}
 y.update({"rgb_channel_MAD":statistics.mean(d),"gray_MAD":statistics.mean(gd),"pixels_rgb_max_delta_gt10":sum(i>10 for i in mx),"pixels_gray_delta_gt3":sum(i>3 for i in gd)})
 errors.append(y)
(R/'error-diagnostic.json').write_text(json.dumps(errors,indent=2))
# Already-seen prior 30 clips explicitly NOT new holdout. This runs only after
# final blind 224 evaluation exists (above). No user references are read.
old=B/'design-benchmark';m=old/'FREEZE.sha256';assert sha(m)=='1c83f0d7d934fe26e9aa68767d66c7b29f15c3565e10ce6d15b32c1202559e7d'
for l in m.read_text().splitlines():
 h,p=l.split('  ',1);assert sha(old/p)==h
rows=json.loads((old/'frozen-ground-truth.json').read_text());out=[]
with tempfile.TemporaryDirectory() as d:
 p=Path(d)/'clip.rgb';n=64*48*3
 for r in rows:
  src=old/'videos'/(r['id']+'.mp4');assert sha(src)==r['video_sha256']
  c=subprocess.check_output(['ffmpeg','-v','error','-threads','1','-i',str(src),'-vf','scale=64:48:flags=bicubic','-fps_mode','passthrough','-an','-pix_fmt','rgb24','-f','rawvideo','-'],timeout=20)
  assert len(c)==n*r['source_frame_count_actual']
  raw=b''.join(c[i*n:(i+1)*n]for i in r['sample_indices']);p.write_bytes(raw)
  a=subprocess.check_output([R/'inference/parity',p,*map(str,r['actual_pts_us'])],timeout=10).decode().split()
  truth='chroma_change' if r['unknown_reason']=='chroma_only_equal_luma' else r['label']
  out.append({"id":r['id'],"family":r['design_family'],"truth":truth,"old_truth":r['label'],"v5_label":a[0],"abstained":a[1]=='true',"scores":[float(x)for x in a[5:]],"raw_rgb_sha":hashlib.sha256(raw).hexdigest(),"actual_pts_us":r['actual_pts_us']})
result={"warning":"ALREADY-SEEN 30 authored design diagnostic after frozen final. Not independent; architecture informed by earlier failure. No tuning.","rows":out,"common_n":sum(x['truth']in ['hold','local_motion','global_translation','cut','exposure_flash']for x in out)}
result.update({"common_correct":sum(x['truth']in ['hold','local_motion','global_translation','cut','exposure_flash']and x['v5_label']==x['truth']for x in out),
"global_correct":sum(x['truth']=='global_translation'and x['v5_label']==x['truth']for x in out),
"chroma_correct":sum(x['truth']=='chroma_change'and x['v5_label']==x['truth']for x in out),
"unknown_correct":sum(x['truth']=='unknown'and x['v5_label']==x['truth']for x in out)})
(R/'already-seen-authored-diagnostic.json').write_text(json.dumps(result,indent=2))
print({k:v for k,v in result.items()if k!='rows'})
