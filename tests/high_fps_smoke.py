#!/usr/bin/env python3
import argparse,json,subprocess,tempfile
from pathlib import Path
from protocol_smoke import Wire
import numpy as np
p=argparse.ArgumentParser();p.add_argument('binary',type=Path);a=p.parse_args()
with tempfile.TemporaryDirectory() as d:
 root=Path(d);w=Wire(a.binary.resolve(),root,'legacy');w.initialize()
 try:
  def call(name,args):
   r=w.request('tools/call',{'name':name,'arguments':args})['result'];assert not r.get('isError'),r;return json.loads(r['content'][0]['text'])
  p={'width':320,'height':180,'fps':60,'duration_ms':1000,'background':'#000000','layers':[{'kind':'rect','color':'#ffffff','width':18,'height':18,'x0':20,'y0':80,'x1':280,'y1':80,'start_ms':0,'end_ms':1000,'easing':'linear'}]}
  r=call('render_tween',{'plan':p,'output':'native60.mp4'});assert r['render']['frames']==60
  meta=json.loads(subprocess.check_output(['ffprobe','-v','error','-select_streams','v:0','-show_entries','stream=avg_frame_rate:frame=pts_time','-show_frames','-of','json',str(root/'native60.mp4')]))
  assert meta['streams'][0]['avg_frame_rate']=='60/1' and len(meta['frames'])==60
  assert all(abs(float(f['pts_time'])-i/60)<1e-6 for i,f in enumerate(meta['frames']))
  raw=subprocess.check_output(['ffmpeg','-v','error','-i',str(root/'native60.mp4'),'-pix_fmt','gray','-f','rawvideo','-']);frames=np.frombuffer(raw,dtype=np.uint8).reshape((60,180,320))
  for i,frame in enumerate(frames):
   xx=np.where(frame[89]>128)[0];assert abs(xx.mean()-(20+260*i/60+8.5))<1.1,(i,xx.mean())
  assert all(frames[i].tobytes()!=frames[i-1].tobytes() for i in range(1,60))
  r=call('render_cut_plan',{'output':'montage60.mp4','width':320,'height':180,'fps':60,'clips':[{'path':'native60.mp4','start_ms':0,'duration_ms':500},{'path':'native60.mp4','start_ms':500,'duration_ms':500}]});assert r['frames']==60
  print('PASS 60/60 actual native interpolation frames and PTS, 59/59 distinct adjacencies, 60-frame montage')
 finally:w.close()
