#!/usr/bin/env python3
"""Original silent generated rectangles; actual existing MCP review_gate, then landmark helper.
No external data. The authored coordinates here are controlled regression labels, not vision inference.
"""
import argparse,json,subprocess,sys
from pathlib import Path
import landmark_evidence as lm

def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--binary',type=Path,required=True);p.add_argument('--review-gate',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args();d=a.out.resolve();d.mkdir(exist_ok=False);w=h=128;n=16;fps=12
 # Two independently drawn rectangles: static A from x16..40, translating B; overlap stage and separate shot.
 for i in range(n):
  x=60-5*i if i<=8 else (20 if i<12 else 85);pix=bytearray(bytes((18,24,32))*w*h)
  for y in range(48,81):
   for xx in range(16,41):pix[(y*w+xx)*3:(y*w+xx+1)*3]=bytes((30,190,170))
  for y in range(55,74):
   for xx in range(x,x+20):pix[(y*w+xx)*3:(y*w+xx+1)*3]=bytes((245,130,38))
  (d/f'f{i:03}.ppm').write_bytes(f'P6\n{w} {h}\n255\n'.encode()+pix)
 subprocess.run(['ffmpeg','-v','error','-y','-threads','1','-framerate',str(fps),'-i',str(d/'f%03d.ppm'),'-an','-c:v','libx264','-threads','1','-pix_fmt','yuv420p','-crf','18',str(d/'original.mp4')],check=True,timeout=30)
 cr=['composition','continuity','timing','material_contact'];inds=[0,4,8,12];plan={'schema':1,'width':w,'height':h,'fps':fps,'frames':n,'audio':False,'required_criteria':cr,'anchors':[{'id':f'f{i:03}','frame':i,'criteria':cr,'intent':'Synthetic declared geometry regression'} for i in inds]};(d/'plan.json').write_text(json.dumps(plan))
 subprocess.run([sys.executable,str(a.review_gate.resolve()),'collect','--binary',str(a.binary.resolve()),'--input',str(d/'original.mp4'),'--plan',str(d/'plan.json'),'--out',str(d/'receipt')],check=True,timeout=90)
 # Actual release preserves this native 128x128 raster; verify rather than assuming upscale.
 lm.read_receipt(d/'receipt');print('PASS small receipt actual native raster')
 rpath=d/'receipt'/'receipt.json';r=json.loads(rpath.read_text());marks=[]
 def pt(x,y):return {'state':'visible','xy':[x,y],'radius_px':1}
 for i in inds:
  x=60-5*i if i<=8 else 85
  marks.append({'anchor':f'f{i:03}','shot':'B' if i==12 else 'A','landmarks':{'a':{'state':'occluded'} if i==8 else pt(39 if i==4 else 40,64),'b':pt(x,64),'origin':pt(16,48),'axis':pt(16,80)}})
 queries=[{'kind':'gap','id':f'gap{i}','anchor':f'f{i:03}','a':'a','b':'b','max_px':3} for i in inds]
 for id,f,t in [('motion',0,4),('cut',8,12)]:queries.append({'kind':'registered_shift','id':id,'from':f'f{f:03}','to':f'f{t:03}','target':'b','origin':'origin','axis':'axis','max_relative':.1})
 ann={'schema':1,'receipt_sha256':lm.sha(rpath),'source_sha256':r['source_sha256'],'author_note':'Synthetic exact authored rectangle positions used only to test arithmetic and controls; not automated vision.','landmarks':{'a':'A right-edge mark','b':'B left-edge mark','origin':'A upper-left fixed marker','axis':'A lower-left fixed marker'},'frames':marks,'queries':queries};ap=d/'annotations.json';ap.write_text(json.dumps(ann));result=lm.analyze(d/'receipt',ap);subprocess.run([sys.executable,str(Path(lm.__file__).resolve()),'--dir',str(d/'receipt'),'--annotations',str(ap),'--out',str(d/'result.json')],check=True,timeout=30);assert json.loads((d/'result.json').read_text())==result,'CLI result differs';status={z['id']:z['status'] for z in result['results']};expect={'gap0':'outside_declared_tolerance','gap4':'within_declared_tolerance','gap8':'unobserved','gap12':'outside_declared_tolerance','motion':'outside_declared_tolerance','cut':'not_comparable'}
 assert status==expect,(status,expect);print('PASS 6/6 real native synthetic measurement outcomes:',status);return 0
if __name__=='__main__':sys.exit(main())
