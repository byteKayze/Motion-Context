#!/usr/bin/env python3
"""Frozen independent authored-style RGB holdout, compare untouched v3/v4/v5."""
from pathlib import Path
import hashlib,json,subprocess
R=Path(__file__).resolve().parent;B=R.parent
L=['hold','local_motion','global_translation','cut','exposure_flash','chroma_change','unknown'];COMMON=L[:5]+['unknown']
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def manifest(path,root):
 for line in path.read_text().splitlines():
  h,p=line.split('  ',1);assert sha(root/p)==h,p
manifest(R/'FIT-FREEZE.sha256',B)
manifest(R/'TEST-FREEZE.sha256',R)
assert sha(B/'inference/weights-v3.hex')=='623bc19973bb88e307c9d6d4a9cdbec38366684987fc05cb5a268bc7d88eb838'
assert sha(B/'inference/gate-v3.txt')=='cded9facb659c64e0eb64388c6e4ac357cbd027994bddbdbb30c49c219d0e009'
assert sha(B/'v4/inference/weights-v4.hex')=='6398c5540167e5f82032884e3fc13d176f02c148fda5de00e113fbc4aceaf305'
assert sha(B/'v4/inference/gate-v4.txt')=='e9454fe37693706b65c659481398a51d8f6d3d4b70153c81486ea7d3603e59ee'
assert sha(R/'inference/weights-v5.hex')==sha(R/'weights-v5.hex')
assert sha(R/'inference/gate-v5.txt')==sha(R/'gate-v5.txt')
rows=json.loads((R/'test/frozen-ground-truth.json').read_text());assert len(rows)==224
results=[]
for r in rows:
 p=R/'test/samples'/(r['id']+'.rgb');assert sha(p)==r['rgb_sha'];assert len(p.read_bytes())==55296
 pts=r['actual_pts_us'];assert len(pts)==6 and all(125000<=y-x<=210000 for x,y in zip(pts,pts[1:]))and 700000<=pts[-1]-pts[0]<=950000
 a=json.loads(subprocess.check_output([B/'target/release/motion-own-rgb','infer',R/'weights-v5.hex',R/'gate-v5.txt',p],timeout=10))
 b=subprocess.check_output([R/'inference/parity',p,*map(str,pts)],timeout=10).decode().split()
 assert b[:4]==[a['v5_label'],str(a['v5_abstained']).lower(),'true','untrusted_model_hypothesis'],r['id']
 assert [float(x)for x in b[4:]]==[a['v5_max_softmax_uncalibrated']]+a['v5_scores'],r['id']
 assert a['review_required'] is True and a['trust']=='untrusted_model_hypothesis'
 results.append({**r,**a,'timed_contract':'in_range','reject_label':'unknown'})
print('224/224 frozen timed-module parity; exact labels, trust, and seven displayed scores.')
def norm(s):return 'unknown' if s=='chroma_change' else s
def div(a,b):return a/b if b else None
def metric(rows,k,shared=False):
 labels=COMMON if shared else L;n=len(labels);mat=[[0]*n for _ in range(n)]
 for r in rows:
  y=r['label'];p=r[k+'_label']
  if shared:y,p=norm(y),norm(p)
  mat[labels.index(y)][labels.index(p)]+=1
 known=sum(sum(m)for m in mat[:-1]);acc=sum(sum(m[:-1])for m in mat[:-1]);right=sum(mat[j][j]for j in range(n-1));ood=sum(mat[-1]);tp=mat[-1][-1];ab=sum(m[-1]for m in mat)
 f1=[div(2*mat[j][j],sum(mat[j])+sum(m[j]for m in mat))for j in range(n)]
 return {'labels':labels,'matrix':mat,'n':len(rows),'macro_f1':sum(x or 0 for x in f1)/n,'known_n':known,'known_accepted':acc,'known_correct':right,'known_coverage':div(acc,known),'accepted_accuracy':div(right,acc),'known_total_accuracy':div(right,known),'ood_n':ood,'ood_detected':tp,'ood_recall':div(tp,ood),'ood_precision':div(tp,ab),'abstention_or_noncommon_count':ab}
def diagnostic(rows,k):
 chroma=[r for r in rows if r['label']=='chroma_change'];common=[r for r in rows if r['label'] in COMMON[:5]];unknown=[r for r in rows if r['label']=='unknown']
 def counts(rs):return {l:sum(r[k+'_label']==l for r in rs)for l in L}
 return {'chroma_n':len(chroma),'chroma_predictions':counts(chroma),'chroma_false_hold':sum(r[k+'_label']=='hold'for r in chroma),
 'common_n':len(common),'common_correct':sum(r[k+'_label']==r['label']for r in common),
 'common_accepted':sum(r[k+'_label'] in COMMON[:5] for r in common),
 'global_predictions':counts([r for r in common if r['label']=='global_translation']),
 'unknown_n':len(unknown),'unknown_predictions':counts(unknown)}
key=['v3','v4','v5','reject']
summary={'fit_freeze_sha':sha(R/'FIT-FREEZE.sha256'),'test_freeze_sha':sha(R/'TEST-FREEZE.sha256'),
'full7':{k:metric(results,k)for k in key},'common_normalized6':{k:metric(results,k,True)for k in key},
'diagnostic':{k:diagnostic(results,k)for k in key},'by_family':{f:{k:diagnostic([r for r in results if r['family']==f],k)for k in key}for f in sorted({r['family']for r in results})},
'by_crf':{str(q):{k:diagnostic([r for r in results if r['crf']==q],k)for k in key}for q in (18,30,40)},'by_view':{str(q):{k:diagnostic([r for r in results if r['macro']==q],k)for k in key}for q in (False,True)},'rows':results}
with (R/'results-v5.json').open('x')as f:json.dump(summary,f,indent=2)
for k in key:
 print(k,'full7',summary['full7'][k]);print(k,'normalized6',summary['common_normalized6'][k]);print(k,'diagnostic',summary['diagnostic'][k])
manifest(R/'FIT-FREEZE.sha256',B);manifest(R/'TEST-FREEZE.sha256',R)
