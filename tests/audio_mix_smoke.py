#!/usr/bin/env python3
"""Actual sound-effects mux only; original nonmusical diagnostic impulses."""
import argparse,hashlib,json,subprocess,tempfile,wave
from pathlib import Path
import numpy as np
from protocol_smoke import Wire

def run(cmd):return subprocess.check_output(cmd,stderr=subprocess.PIPE,timeout=60)
def main():
 p=argparse.ArgumentParser();p.add_argument('binary',type=Path);a=p.parse_args()
 with tempfile.TemporaryDirectory(prefix='motion-mix-') as name:
  root=Path(name);src=root/'video.mp4';subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=size=320x180:rate=24:duration=3','-an','-c:v','libx264','-pix_fmt','yuv420p',str(src)],check=True)
  for file,n,ch,peak in [('one.wav',4800,1,.26),('two.wav',4800,2,.26)]:
   x=np.zeros((n,ch),dtype=np.int16);t=np.arange(128);env=np.exp(-((t-64)/12)**2);pulse=np.round(peak*32767*env).astype(np.int16);x[2400-64:2400+64,0]=pulse
   if ch==2:x[2400-64:2400+64,1]=-pulse//2
   with wave.open(str(root/file),'wb') as w:w.setparams((ch,2,48000,n,'NONE','not compressed'));w.writeframes(x.astype('<i2').tobytes())
  before=hashlib.sha256(src.read_bytes()).hexdigest()
  w=Wire(a.binary.resolve(),root,'legacy');w.initialize()
  try:
   def call(name,args,error=False):
    z=w.request('tools/call',{'name':name,'arguments':args})['result'];assert bool(z.get('isError'))==error,z;return json.loads(z['content'][0]['text']) if not error else None
   args={'video':'video.mp4','output':'mix.mp4','authorized_sfx_only':True,'tracks':[{'path':'one.wav','trim_start_ms':0,'duration_ms':100,'timeline_offset_ms':400,'gain_db':0},{'path':'two.wav','trim_start_ms':0,'duration_ms':100,'timeline_offset_ms':1450,'gain_db':0}]}
   call('mix_audio_sfx',args);out=root/'mix.mp4';assert out.exists() and hashlib.sha256(src.read_bytes()).hexdigest()==before
   def hash_video(f):return hashlib.sha256(run(['ffmpeg','-v','error','-i',str(f),'-map','0:v:0','-an','-f','rawvideo','-pix_fmt','rgb24','-'])).hexdigest()
   assert hash_video(out)==hash_video(src)
   x=np.frombuffer(run(['ffmpeg','-v','error','-i',str(out),'-map','0:a:0','-ac','2','-ar','48000','-f','f32le','-']),dtype='<f4').reshape(-1,2)
   for ms in [450,1500]:
    i=round(ms*48);offset=int(np.argmax(np.abs(x[i-96:i+96,0])))+i-96;assert abs(offset-i)<96 and abs(x[offset,0])>.15,(ms,offset,x[offset])
   loud=call('audio_loudness',{'path':'mix.mp4','start_ms':0,'duration_ms':3000});assert loud['true_peak_dbtp']<0 and loud['decoded_samples_per_channel']==144000,loud
   original=out.read_bytes();call('mix_audio_sfx',args,True);assert out.read_bytes()==original
   for bad in [{'authorized_sfx_only':False},{'tracks':[dict(args['tracks'][0],path='../one.wav')]},{'tracks':[dict(args['tracks'][0],gain_db=25)]},{'tracks':[dict(args['tracks'][0],timeline_offset_ms=2990)]}]:
    call('mix_audio_sfx',dict(args,output='bad.mp4',**bad),True);assert not (root/'bad.mp4').exists()
   print('PASS actual MCP sound-effects mux, two impulse times ±2ms, same all decoded video pixels, 144000 samples, no clipping/overwrite and 4 invalid cases')
  finally:w.close()
if __name__=='__main__':main()
