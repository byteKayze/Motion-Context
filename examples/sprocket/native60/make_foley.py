"""Original non-musical mechanical foley; no external samples or melodic material."""
from pathlib import Path
import numpy as np, wave
R=48000
rng=np.random.default_rng(20270101)
out=Path(__file__).parent/'foley';out.mkdir(exist_ok=True)
def smooth_noise(n,period):
 return np.interp(np.arange(n),np.arange(0,n+period,period),rng.uniform(-1,1,len(np.arange(0,n+period,period))))
def write(name,y):
 y=np.asarray(y,dtype=float);y=y/max(1,np.max(np.abs(y))/.72);x=np.round(np.clip(y,-1,1)*32767).astype('<i2')
 with wave.open(str(out/name),'wb') as w:w.setparams((1,2,R,len(x),'NONE','not compressed'));w.writeframes(x.tobytes())
def click(d=.11,seed=1):
 t=np.arange(round(R*d))/R;noise=rng.normal(0,1,len(t));hp=np.r_[noise[0],np.diff(noise)]
 env=np.exp(-t*82)*(1-np.exp(-t*3800));body=.14*np.sin(2*np.pi*340*t)*np.exp(-t*48)+.09*np.sin(2*np.pi*1460*t)*np.exp(-t*105)
 return .14*hp*env+body
# Dry, tactile individual sprocket and shutter impacts: no musical sequencing.
write('sprocket-click.wav',click(.12))
t=np.arange(int(R*.31))/R;y=np.zeros(len(t));
for at,amp in [(0.007,.87),(.052,.65),(.121,.34)]:
 c=click(.16);i=int(at*R);n=min(len(c),len(y)-i);y[i:i+n]+=amp*c[:n]
y+=.03*smooth_noise(len(y),22)*np.exp(-t*16)
write('shutter.wav',y)
# Quiet rotating motor with mechanical friction and acceleration, no tune.
t=np.arange(int(R*2.7))/R;env=np.minimum(1,t/.16)*np.minimum(1,(2.7-t)/.22);white=rng.normal(0,1,len(t));rough=np.r_[white[0],np.diff(white)]
phase=2*np.pi*(44*t+11.5*t*t)
rumble=.035*np.sin(phase)+.014*np.sin(2*phase+.3);friction=(.04*smooth_noise(len(t),30)+.018*rough)*(0.65+0.35*np.sin(phase)**2)
write('mechanical-wind.wav',(rumble+friction)*env)
# Short soft air sweep produced by filtered noise, no note/hook or external assets.
t=np.arange(int(R*.48))/R;env=np.sin(np.pi*t/.48)**2;noise=smooth_noise(len(t),9)-smooth_noise(len(t),40)
write('film-sweep.wav',.12*noise*env)
print('Original diagnostic mechanical textures created:',', '.join(p.name for p in sorted(out.glob('*.wav'))))
