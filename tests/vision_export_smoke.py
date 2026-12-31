#!/usr/bin/env python3
"""Actual frame export and model adapter manifest contract, no VLM inference claim."""
import argparse,hashlib,json,shutil,tempfile
from pathlib import Path
from protocol_smoke import Wire
from PIL import Image

def call(w,name,args,error=False):
 r=w.request('tools/call',{'name':name,'arguments':args})['result'];assert bool(r.get('isError'))==error,r
 return json.loads(r['content'][0]['text']) if not error else None

def main():
 p=argparse.ArgumentParser();p.add_argument('binary',type=Path);p.add_argument('--oracle',type=Path,required=True);a=p.parse_args()
 with tempfile.TemporaryDirectory() as tmp:
  root=Path(tmp);shutil.copyfile(a.oracle/'vfr.mkv',root/'vfr.mkv');w=Wire(a.binary.resolve(),root,'legacy');w.initialize()
  try:
   args={'path':'vfr.mkv','times_ms':[0,40,160,240,480,520],'max_size':1920,'output_dir':'batch-1'}
   r=call(w,'export_vision_frames',args);assert r['frame_count']==6
   m=json.loads((root/r['manifest']).read_text());q=json.loads((root/r['provenance']).read_text())
   assert m['schema']==1 and [m['time_base_num'],m['time_base_den']]==[1,1000]
   assert [f['pts'] for f in m['frames']]==[0,40,160,240,480,520]
   assert q['source_sha256']==hashlib.sha256((root/'vfr.mkv').read_bytes()).hexdigest()
   images=[]
   for f,g in zip(m['frames'],q['frames']):
    p=root/f['png'];assert hashlib.sha256(p.read_bytes()).hexdigest()==g['sha256'];im=Image.open(p).convert('RGB');assert im.size==(160,90);images.append(im.tobytes())
   assert images[-1]==images[-2]
   call(w,'export_vision_frames',args,True)
   for change in ({'output_dir':'bad','times_ms':[1,40]}, {'output_dir':'bad','times_ms':[40,0]},{'output_dir':'../bad'},{'output_dir':'bad','times_ms':[9999]}):
    call(w,'export_vision_frames',dict(args,**change),True);assert not (root/'bad').exists()
   d=w.request('tools/call',{'name':'frame_detail','arguments':{'path':'vfr.mkv','time_ms':160}})['result'];assert not d.get('isError') and 'structuredContent' not in d and d['content'][1]['type']=='image'
   print('PASS 6/6 exact VFR exported PNG SHA and timestamps, no upscale; 5/5 negative cases, no mixed structuredContent/image')
   scan=call(w,'scan_timeline',{'path':'vfr.mkv','start_ms':0,'frame_count':12});assert scan['decoded_frames']==6 and [f['source_pts_ticks'] for f in scan['frames']]==[0,40,160,240,480,520]
   scan=call(w,'scan_timeline',{'path':'vfr.mkv','start_ms':41,'frame_count':3,'roi':[.2,.2,.8,.8]});assert [f['source_pts_ticks'] for f in scan['frames']]==[160,240,480] and scan['roi_sampling_pixels']==[32,32,128,128]
   call(w,'scan_timeline',{'path':'vfr.mkv','start_ms':0,'frame_count':13,'roi':[.8,.2,.2,.7]},True)
   print('PASS native-grid scan 6/6+3/3 PTS, ROI and invalid reversed ROI')
  finally:w.close()
if __name__=='__main__':main()
