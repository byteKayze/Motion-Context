#!/usr/bin/env python3
"""Frozen own-motion benchmark, v3/v4 untouched; no training or threshold tuning."""
import hashlib,json,pathlib,subprocess,time
R=pathlib.Path(__file__).resolve().parent;B=R.parent
LABELS=["hold","local_motion","global_translation","cut","exposure_flash","unknown"]
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def run(a):return subprocess.check_output(a,stderr=subprocess.STDOUT,timeout=8).decode()
frozen=R/'frozen-ground-truth.json'
manifest=R/'FREEZE.sha256';expected="1c83f0d7d934fe26e9aa68767d66c7b29f15c3565e10ce6d15b32c1202559e7d"
assert sha(manifest)==expected
for line in manifest.read_text().splitlines():
 h,p=line.split('  ',1);assert sha(R/p)==h,p
m3=B/'weights-v3.hex';g3=B/'gate-v3.txt';m4=B/'v4/inference/weights-v4.hex';g4=B/'v4/inference/gate-v4.txt';module=B/'v4/inference/transfer_inference.rs'
assert sha(m3)=="623bc19973bb88e307c9d6d4a9cdbec38366684987fc05cb5a268bc7d88eb838"
assert sha(g3)=="cded9facb659c64e0eb64388c6e4ac357cbd027994bddbdbb30c49c219d0e009"
assert sha(m4)=="6398c5540167e5f82032884e3fc13d176f02c148fda5de00e113fbc4aceaf305"
assert sha(g4)=="e9454fe37693706b65c659481398a51d8f6d3d4b70153c81486ea7d3603e59ee"
assert sha(module)=="11fd9e8ff9a873de3f2e8553fb40489e903f05c53e0a512552426967eed6793f"
rows=json.loads(frozen.read_text());e=[]
for r in rows:
 p=R/'sample-gray'/(r['id']+'.gray');assert sha(p)==r['gray_sha256'];assert len(p.read_bytes())==18432
 v3=json.loads(run([B/'target/release/motion-own-selective','infer-raw',m3,g3,p]))
 v4raw,timed=run([B/'v4/inference/parity',p,*map(str,r['actual_pts_us'])]).splitlines()
 a=v4raw.split();b=timed.split()
 assert len(a)==11 and b[0]=='timed' and len(b)==3
 assert a[0]==b[1] and a[1]==b[2] and a[2]=='true' and a[3]=='untrusted_model_hypothesis'
 assert v3['review_required'] is True and v3['trust']=='untrusted_model_hypothesis'
 v4={"label":b[1],"abstained":b[2]=='true',"review_required":True,"trust":a[3],"max_softmax_uncalibrated":float(a[4]),"scores":[float(x) for x in a[5:]],"timed_contract":"in_range"}
 e.append({"id":r['id'],"family":r['design_family'],"view":r['view'],"actual_pts_us":r['actual_pts_us'],"truth":r['label'],"unknown_reason":r['unknown_reason'],"v3":v3,"v4":v4,"reject_all":{"label":"unknown"}})
 assert sha(p)==r['gray_sha256']
def div(a,b):return a/b if b else None
def metrics(rows,k):
 cm=[[0]*6 for _ in range(6)]
 for r in rows:cm[LABELS.index(r['truth'])][LABELS.index(r[k]['label'])]+=1
 known=sum(sum(m)for m in cm[:5]);ac=sum(sum(m[:5])for m in cm[:5]);correct=sum(cm[j][j]for j in range(5));ood=sum(cm[5]);tp=cm[5][5]
 abst=sum(m[5]for m in cm);f1=[]
 for j in range(6):f1.append(div(2*cm[j][j],sum(cm[j])+sum(m[j]for m in cm)))
 return {"n":len(rows),"matrix":cm,"macro_f1":sum(x or 0 for x in f1)/6,"per_class_f1":f1,"known":known,"known_accepted":ac,"known_correct_accepted":correct,"known_coverage":div(ac,known),"accepted_known_accuracy":div(correct,ac),"ood":ood,"ood_abstained":tp,"ood_recall":div(tp,ood),"abstain_precision":div(tp,abst),"abstained_total":abst}
out={"freeze_sha256":expected,"frozen_model_hashes":{"v3_weights":sha(m3),"v3_gate":sha(g3),"v4_weights":sha(m4),"v4_gate":sha(g4),"v4_timed_module":sha(module)},"labels":LABELS,"rows":e,"metrics":{k:metrics(e,k)for k in ["v3","v4","reject_all"]},
"per_family":{fam:{k:metrics([r for r in e if r["family"]==fam],k)for k in ["v3","v4","reject_all"]}for fam in sorted({r["family"]for r in e})},
"per_view":{view:{k:metrics([r for r in e if r["view"]==view],k)for k in ["v3","v4","reject_all"]}for view in ['macro','wide']}}
with (R/'results.json').open('x')as f:json.dump(out,f,indent=2)
for k,m in out['metrics'].items():
 print(k, 'macro-F1',m['macro_f1'],'known coverage',m['known_coverage'],'accepted known accuracy',m['accepted_known_accuracy'],'OOD recall',m['ood_recall'],'abstain precision',m['abstain_precision'])
 for label,row in zip(LABELS,m["matrix"]):print(" ",label,row)
for r in e:
 print(r["family"],r["view"],r["truth"],r['unknown_reason'] or '',"v3",r["v3"]["label"],r["v3"]["max_softmax_uncalibrated"],"v4",r["v4"]["label"],r["v4"]["max_softmax_uncalibrated"])
print("Post-evaluation manifest verification")
for line in manifest.read_text().splitlines():
 h,p=line.split('  ',1);assert sha(R/p)==h
