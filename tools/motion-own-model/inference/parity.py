import json,pathlib,subprocess,tempfile
base=pathlib.Path(__file__).resolve().parent.parent; data=base/'test-v3-dec.gray'
rows=(base/'inference/module-parity.txt').read_text().splitlines(); assert len(rows)==140
with tempfile.TemporaryDirectory() as d:
 p=pathlib.Path(d)/'frame.gray'
 with data.open('rb') as f:
  for i,r in enumerate(rows):
   p.write_bytes(f.read(18432));j=json.loads(subprocess.check_output([base/'target/release/motion-own-selective','infer-raw',base/'weights-v3.hex',base/'gate-v3.txt',p],timeout=5))
   a=r.split();assert a[:4]==[j['label'],str(j['abstained']).lower(),str(j['review_required']).lower(),j['trust']], i
   assert [float(x) for x in a[4:]]==[j['max_softmax_uncalibrated']]+j['scores'], i
print('140/140 actual decoded holdout clip decisions, trust flags and six scores identical to standalone CLI at 6-decimal output precision')
