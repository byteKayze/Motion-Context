#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Developer-only controlled probe of fixed trusted driver, not a user entrypoint."""
import json, os, statistics, subprocess, tempfile, time
from pathlib import Path
here=Path(__file__).resolve().parent
p=json.loads((here/'demo/compare.json').read_text())
# Larger scene to see whether persistent geometry helps for a reused simple scene.
p.update(width=640,height=360,fps=30,duration_ms=600,samples=4)
for l in p['layers']:l['end_ms']=600;l['x0']*=2;l['x1']*=2;l['y0']*=2;l['y1']*=2;l['width']*=2;l['height']*=2;l['radius']=l.get('radius',0)*2
driver=(here/'src/driver.py').read_text()
# Defaults normally serialized by Rust adapter.
for l in p['layers']:
 for k,v in [('radius',0),('rotation_from_deg',0),('rotation_to_deg',0),('scale_from',1),('scale_to',1)]:l.setdefault(k,v)
times={True:[],False:[]}
with tempfile.TemporaryDirectory(prefix='motion-blender-persist-') as name:
 root=Path(name);(root/'plan.json').write_text(json.dumps(p))
 (root/'off.py').write_text(driver);(root/'on.py').write_text(driver.replace('scene.render.use_persistent_data=False','scene.render.use_persistent_data=True'))
 for i,persist in enumerate([False,True,True,False,False,True]):
  out=root/f'frames-{i}';out.mkdir()
  env={'PATH':'/usr/bin:/bin','HOME':name,'TMPDIR':name,'BLENDER_USER_CONFIG':str(root/'config'),'BLENDER_USER_SCRIPTS':str(root/'scripts'),'BLENDER_USER_DATAFILES':str(root/'datafiles'),'OMP_NUM_THREADS':'2','OPENBLAS_NUM_THREADS':'2'}
  t=time.monotonic()
  subprocess.run(['/usr/bin/blender','--background','--factory-startup','--disable-autoexec','--offline-mode','--threads','2','--python-exit-code','17','--python',str(root/('on.py' if persist else 'off.py')),'--',str(root/'plan.json'),str(out)],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True,timeout=30)
  dt=time.monotonic()-t;times[persist].append(dt)
  assert len(list(out.glob('frame*.png')))==18
  print(f'persistent={persist}: {dt:.3f}s',flush=True)
 print(f'median persistent OFF={statistics.median(times[False]):.3f}s, ON={statistics.median(times[True]):.3f}s; ratio ON/OFF={statistics.median(times[True])/statistics.median(times[False]):.3f}')
