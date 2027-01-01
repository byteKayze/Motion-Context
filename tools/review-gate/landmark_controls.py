#!/usr/bin/env python3
"""Independent generated-fixture checks for the exact Python landmark helper.
No private media. No Rust runtime assertions."""
import argparse, copy, hashlib, json, shutil, subprocess, sys, tempfile, time, statistics
from pathlib import Path
D=Path(__file__).parent.resolve()
HELP=D/'landmark_evidence.py'
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--fixture',required=True,type=Path,help='Fresh output from landmark_smoke.py')
parser.add_argument('--out',required=True,type=Path,help='New JSON results path')
args=parser.parse_args()
FIX=args.fixture.resolve()
if args.out.exists(): parser.error('refusing to overwrite results')
R=json.loads((FIX/'receipt/receipt.json').read_text())
A=json.loads((FIX/'annotations.json').read_text())
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def write(p,x):Path(p).write_text(json.dumps(x,ensure_ascii=False,indent=2,allow_nan=False)+'\n')
def run(name,mut=None,expected=None,error=True,existing=False):
 with tempfile.TemporaryDirectory(prefix='landmark-control-') as tmp:
  td=Path(tmp);rdir=td/'receipt';shutil.copytree(FIX/'receipt',rdir);r=copy.deepcopy(R);a=copy.deepcopy(A)
  ap=td/'a.json';out=td/'out.json';extra={}
  if mut:mut(r,a,rdir,extra)
  write(rdir/'receipt.json',r)
  if not extra.get('bad_bind'):a['receipt_sha256']=sha(rdir/'receipt.json')
  if extra.get('raw_annotation') is not None:ap.write_text(extra['raw_annotation'](a))
  else:write(ap,a)
  if existing:out.write_text('existing sentinel')
  start=time.perf_counter();p=subprocess.run([sys.executable,'-B',str(HELP),'--dir',str(rdir),'--annotations',str(ap),'--out',str(out)],capture_output=True,timeout=10);elapsed=time.perf_counter()-start
  if error:
   passed=p.returncode==2 and (out.read_text()=='existing sentinel' if existing else not out.exists())
   result=None
  else:
   result=json.loads(out.read_text()) if p.returncode==0 and out.exists() else None
   passed=result is not None and (expected is None or expected(result))
  return {'name':name,'passed':passed,'exit':p.returncode,'stdout':p.stdout.decode()[:250],'stderr':p.stderr.decode()[:300],'elapsed_s':elapsed,'results':result and [{'id':x['id'],'status':x['status'],'distance':x.get('distance'),'lower':x.get('lower'),'upper':x.get('upper')} for x in result['results']]}
def status(id,want):
 return lambda r:next(z for z in r['results'] if z['id']==id)['status']==want
def shift(a,first,last,target='b'):
 a['queries']=[{'kind':'registered_shift','id':'shift','from':first,'to':last,'target':target,'origin':'origin','axis':'axis','max_relative':.1}]
def point(a,j,k):return a['frames'][j]['landmarks'][k]
controls=[]
controls.append(run('baseline six exact statuses',error=False,expected=lambda r:[x['status'] for x in r['results']]==['outside_declared_tolerance','within_declared_tolerance','unobserved','outside_declared_tolerance','outside_declared_tolerance','not_comparable']))
for lim,expected in [(22,'within_declared_tolerance'),(21.99,'indeterminate'),(17.99,'outside_declared_tolerance'),(18,'indeterminate')]:
 controls.append(run(f'uncertainty threshold {lim}',lambda r,a,d,e:a['queries'][0].update(max_px=lim),error=False,expected=status('gap0',expected)))
controls.extend([
 run('annotations wrong receipt binding',lambda r,a,d,e:(a.update(receipt_sha256='0'*64),e.update(bad_bind=True))),
 run('annotations wrong source binding',lambda r,a,d,e:a.update(source_sha256='0'*64)),
 run('duplicate nested state key',lambda r,a,d,e:e.update(raw_annotation=lambda a:json.dumps(a).replace('"state": "visible"','"state": "visible", "state": "visible"',1))),
 run('visible x outside native raster',lambda r,a,d,e:point(a,0,'a')['xy'].__setitem__(0,128)),
 run('visible radius below bound',lambda r,a,d,e:point(a,0,'a').update(radius_px=.49)),
 run('boolean coordinate',lambda r,a,d,e:point(a,0,'a')['xy'].__setitem__(0,True)),
 run('occluded point with guessed coordinate',lambda r,a,d,e:point(a,2,'a').update(xy=[40,64])),
 run('missing explicit landmark state',lambda r,a,d,e:a['frames'][0]['landmarks'].pop('axis')),
 run('missing anchor annotation',lambda r,a,d,e:a['frames'].pop()),
 run('duplicate annotation frame',lambda r,a,d,e:a['frames'].__setitem__(1,copy.deepcopy(a['frames'][0]))),
 run('duplicate query id',lambda r,a,d,e:a['queries'][1].update(id=a['queries'][0]['id'])),
 run('changed native anchor PTS',lambda r,a,d,e:r['anchors'][0].update(source_pts='1/12')),
 run('missing native decode check',lambda r,a,d,e:r.update(checks=[x for x in r['checks'] if x['id']!='native_full_decode'])),
 run('duplicate native check id',lambda r,a,d,e:r['checks'].append(copy.deepcopy(r['checks'][0]))),
 run('failed native check',lambda r,a,d,e:r['checks'][0].update(pass_=False) or r['checks'][0].__setitem__('pass',False)),
 run('changed source bytes',lambda r,a,d,e:(d/r['source']).write_bytes(b'tampered')),
 run('changed PNG bytes',lambda r,a,d,e:(d/r['anchors'][0]['image']['file']).write_bytes(b'tampered')),
 run('non-native PNG receipt geometry',lambda r,a,d,e:r['anchors'][0]['image'].update(width=64)),
 run('source path traversal',lambda r,a,d,e:r.update(source='../outside.mp4')),
 run('source symbolic link',lambda r,a,d,e:((d/r['source']).rename(d/'copy.mp4'),(d/r['source']).symlink_to('copy.mp4'))),
 run('output already exists',existing=True),
 run('nonfinite JSON coordinate',lambda r,a,d,e:e.update(raw_annotation=lambda a:json.dumps(a).replace('"xy": [40, 64]','"xy": [NaN, 64]',1))),
])
def short_axis(r,a,d,e):point(a,0,'axis')['xy']=[16,50]
controls.append(run('short reference axis',short_axis,error=False,expected=status('motion','not_comparable')))
def intermediate_occlusion(r,a,d,e):shift(a,'f000','f008');a['frames'][1]['landmarks']['b']={'state':'occluded'}
controls.append(run('intermediate reference-span occlusion',intermediate_occlusion,error=False,expected=status('shift','unobserved')))
def lost_state(r,a,d,e):point(a,2,'a').update(state='lost')
controls.append(run('lost explicit landmark state',lost_state,error=False,expected=status('gap8','unobserved')))
def na_state(r,a,d,e):point(a,2,'a').update(state='not_applicable')
controls.append(run('not-applicable explicit state',na_state,error=False,expected=status('gap8','unobserved')))
# Strict collector grammar controls. Rebind modified receipt intentionally.
extra_controls=[]
for bad in (True,False,1.0,'1',None):
 extra_controls.append(run(f'invalid receipt schema {bad!r}',lambda r,a,d,e,bad=bad:r.update(schema=bad)))
for bad in (0,0.0,False,None,[],{},'', '0/1','+0','00',' 0 ','0.0','0e999999999','0/0','1/0','-0','1/3'):
 extra_controls.append(run(f'noncanonical first native PTS {bad!r}',lambda r,a,d,e,bad=bad:r['anchors'][0].update(source_pts=bad)))
for bad in ('4/12','01/3','0.3333333333333333','1/03','+1/3',' 1/3 ',1/3):
 extra_controls.append(run(f'noncanonical second native PTS {bad!r}',lambda r,a,d,e,bad=bad:r['anchors'][1].update(source_pts=bad)))
for bad in (False,0.0,'0',None):
 extra_controls.append(run(f'noninteger planned ordinal {bad!r}',lambda r,a,d,e,bad=bad:r['plan']['anchors'][0].update(frame=bad)))
extra_controls.append(run('missing native PTS',lambda r,a,d,e:r['anchors'][0].pop('source_pts')))
extra_controls.append(run('valid canonical reduced PTS all anchors',error=False,expected=lambda z:len(z['results'])==6))
original_count=len(controls)
controls+=extra_controls
observations=[]

# Independent actual CLI timing, small generated receipt; no claim about large workloads
timings=[run('timing generated small receipt',error=False)['elapsed_s'] for _ in range(10)]
result={'scope':'Hardened source-only Python helper, real generated native receipt, all 31 independent prior controls and additional canonical contract controls. No Rust build, no native runtime equivalence, no private media. Timing is local process+file validation only.','helper_sha256':sha(HELP),'source_sha256':R['source_sha256'],'controls':controls,'observed_permissiveness':observations,'timing_seconds':{'n':len(timings),'median':statistics.median(timings),'min':min(timings),'max':max(timings)},'pass_count':sum(x['passed'] for x in controls),'total':len(controls),'prior_control_count':original_count,'extra_control_count':len(extra_controls)}
with args.out.open('x',encoding='utf-8') as out: json.dump(result,out,indent=2,ensure_ascii=False);out.write('\n')
print(f"{result['pass_count']}/{result['total']} controls; timing {result['timing_seconds']}")
for x in controls:
 if not x['passed']:print('FAILED',x)
print('permissiveness observations',[(x['name'],x['passed'],x['exit']) for x in observations])
assert result['pass_count']==result['total']
