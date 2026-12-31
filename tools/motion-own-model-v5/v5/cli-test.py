import os,json,pathlib,subprocess,tempfile,time,statistics
R=pathlib.Path(__file__).resolve().parent;B=R.parent
exe=B/'target/release/motion-own-rgb';m=R/'weights-v5.hex';g=R/'gate-v5.txt';p0=next((R/'test/samples').glob('*.rgb'));n=0
def check(x):
 global n
 assert x
 n+=1
with tempfile.TemporaryDirectory()as d:
 d=pathlib.Path(d);p=d/'clip.rgb';bad=d/'bad'
 def run(model=m,gate=g):return subprocess.run([exe,'infer',model,gate,p],capture_output=True,timeout=10)
 for v in [b'',bytes(55295),bytes(55297)]:p.write_bytes(v);check(run().returncode==2)
 p.write_bytes(p0.read_bytes());a=run();check(a.returncode==0);a=json.loads(a.stdout);check(a['review_required'] is True);check(a['trust']=='untrusted_model_hypothesis');check(len(a['v5_scores'])==7);check(abs(sum(a['v5_scores'])-1)<5e-6)
 text=m.read_text()
 for v in [text+'00000000',text.replace('V5','V7'),text[:60],text.replace('189','190',1),'x'*160001]:bad.write_text(v);check(run(model=bad).returncode==2)
 for v in ['RGB-GATE-V5 NaN 0.50','RGB-GATE-V5 0.0 1.01','junk 0.0 0.5',g.read_text()+'junk','x'*101]:bad.write_text(v);check(run(gate=bad).returncode==2)
 pts=['0','166667','333333','500000','666667','833333'];timings=[];rss=[];mod=R/'inference/parity'
 for _ in range(30):
  t=time.perf_counter();pid=os.fork()
  if pid==0:
   fd=os.open(os.devnull,os.O_WRONLY);os.dup2(fd,1);os.close(fd);os.execv(mod,[str(mod),str(p),*pts])
  _,status,u=os.wait4(pid,0);check(status==0);timings.append((time.perf_counter()-t)*1000);rss.append(u.ru_maxrss)
 print(json.dumps({'v5_timed_module_fresh_process_runs':30,'median_wall_ms':statistics.median(timings),'p95_wall_ms':sorted(timings)[28],'max_rss_kib':max(rss),'no_video_decode':True}))
 print(f'{n}/{n} actual CLI/module assertions PASS')
