import json,pathlib,subprocess,tempfile
base=pathlib.Path(__file__).resolve().parents[2]; data=base/'v4/test-40.gray'
rows=(base/'v4/inference/module-parity.txt').read_text().splitlines(); assert len(rows)==140
with tempfile.TemporaryDirectory() as d:
 p=pathlib.Path(d)/'frame.gray'
 with data.open('rb') as f:
  for i,r in enumerate(rows):
   p.write_bytes(f.read(18432));j=json.loads(subprocess.check_output([base/'target/release/motion-own-transfer','infer-raw',base/'v4/weights-v4.hex',base/'v4/gate-v4.txt',p],timeout=5))
   a=r.split();assert a[:4]==[j['label'],str(j['abstained']).lower(),str(j['review_required']).lower(),j['trust']], i
   assert [float(x) for x in a[4:]]==[j['max_softmax_uncalibrated']]+j['scores'], i
print('140/140 actual CRF40 decoded holdout clip decisions, trust flags and six scores identical to standalone CLI at 6-decimal output precision')
