#!/usr/bin/env python3
"""New independent source family generator. No prior authored benchmark or ref input."""
from PIL import Image,ImageDraw,ImageFilter
from pathlib import Path
import math,random,subprocess,json,hashlib,sys
ROOT=Path(__file__).resolve().parent
W,H=192,144;OW,OH=128,96
FAMILIES=['train-terrace','train-poster','train-foliage','train-schematic','train-hills','train-ribbons','dev-interior','dev-machinery','test-stairwell','test-lanterns','test-ceramic','test-aquarium']
LABELS=['hold','local_motion','global_translation','cut','exposure_flash','chroma_change','unknown']
def mix(a,b,x):return tuple(round(a[i]*(1-x)+b[i]*x) for i in range(3))
def color(a,t):return tuple(max(0,min(255,round(v*t))) for v in a)
def rgba(a):return (*a,255)
def layer():return Image.new('RGBA',(W,H),(0,0,0,0))
def glow(im,x,y,r,c,a):
 l=layer();d=ImageDraw.Draw(l);d.ellipse((x-r,y-r,x+r,y+r),fill=(*c,int(255*a)));im.alpha_composite(l.filter(ImageFilter.GaussianBlur(max(2,r*.46))))
def gr(a,b):
 z=layer();d=ImageDraw.Draw(z)
 for y in range(H):d.line((0,y,W,y),fill=rgba(mix(a,b,y/(H-1))))
 return z
def rounded(d,xy,r,c,outline=None,w=1):d.rounded_rectangle(xy,radius=r,fill=c,outline=outline,width=w)
def line(d,xy,c,w=1):d.line(xy,fill=c,width=w,joint='curve')
def scene(seed,f,alt=False):
 r=random.Random(seed);low=seed%5==0
 palette=[((24,35,58),(82,122,151),(238,165,104)),((44,40,73),(96,64,125),(153,222,210)),((18,58,50),(69,125,94),(230,193,113)),((27,40,63),(71,91,121),(103,214,212)),((54,37,52),(165,104,96),(247,200,114)),((22,29,59),(101,76,151),(134,207,239)),((34,47,51),(119,113,88),(235,184,126)),((24,32,40),(70,100,122),(240,167,86)),((42,39,68),(105,108,144),(212,197,143)),((27,33,57),(87,75,108),(241,174,106)),((36,56,62),(93,124,122),(217,171,122)),((16,38,61),(52,110,129),(120,230,218))]
 a,b,c=palette[f];shade=.38 if low else r.uniform(.80,1.08);a,b,c=[color(x,shade) for x in (a,b,c)]
 z=gr(a,b);glow(z,r.randrange(20,172),r.randrange(20,90),r.randrange(22,52),c,r.uniform(.16,.3))
 d=ImageDraw.Draw(z)
 # Fine paper grain and sparse accents; deterministic per source.
 for _ in range(150):
  x=r.randrange(W);y=r.randrange(H);d.point((x,y),fill=(*mix(a,c,.4),150))
 # Each family has a materially different layout, not merely color. Final
 # test designs 8–11 never occur in train or dev.
 if f==0:
  for i in range(9):
   x=7+i*21;top=r.randrange(30,77);rounded(d,(x,top,x+14,117),2,color(b,.65),color(c,.55))
   for y in range(top+7,111,12):rounded(d,(x+4,y,x+10,y+6),1,color(c,r.uniform(.55,1)))
  for y in [116,124,134]:line(d,[(0,y),(W,y-4)],color(c,.55),2)
 elif f==1:
  for j in range(5):
   x=18+j*35;y=25+(j%2)*18
   d.ellipse((x-10,y,x+30,y+44),fill=mix(a,b,.5),outline=c,width=2)
   rounded(d,(x,y+34,x+21,y+78),6,mix(b,c,.3),c)
  for yy in range(45,133,12):line(d,[(6,yy),(186,yy)],color(c,.45))
 elif f==2:
  for i in range(16):
   x=r.randrange(8,W-8);y=r.randrange(55,129);h=r.randrange(22,48)
   line(d,[(x,y),(x+3,y-h)],color(c,.60),2)
   d.ellipse((x-8,y-h,x+6,y-h+14),fill=mix(a,c,.50),outline=color(c,.76))
  d.polygon([(0,123),(58,110),(113,122),(192,109),(192,144),(0,144)],fill=color(a,.75))
 elif f==3:
  for y in range(12,H,14):
   for x in range(10,W,14):d.ellipse((x,y,x+1,y+1),fill=color(c,.7))
  for j in range(5):
   x=19+j*34;y=25+(j%2)*42;rounded(d,(x,y,x+25,y+27),5,mix(a,c,.27),c)
   line(d,[(x+25,y+13),(x+32,y+13),(x+32,y+47)],color(c,.64),2)
 elif f==4:
  for j in range(4):
   pts=[(0,H)]+[(x,round(77+j*13+math.sin(x*.04+j*1.1+seed)*12))for x in range(0,W+1,4)]+[(W,H)]
   d.polygon(pts,fill=mix(a,c,(j+1)*.12));line(d,pts[1:-1],color(c,.65))
  d.ellipse((138,19,164,45),fill=c)
 elif f==5:
  for i in range(6):
   pts=[(x,round(20+i*20+math.sin(x*.035+i)*11))for x in range(-4,W+4,3)]
   line(d,pts,mix(a,c,.35+i*.09),9);line(d,pts,color(c,.7),1)
 elif f==6:
  rounded(d,(18,18,174,126),14,mix(a,b,.5),c,3)
  for x in (38,81,124):
   rounded(d,(x,31,x+32,77),8,color(b,.75),c);line(d,[(x+16,31),(x+16,77)],c)
  for y in (95,111):line(d,[(30,y),(162,y)],color(c,.8),3)
 elif f==7:
  for i in range(8):
   x=16+i*23;y=35+(i%3)*20
   d.ellipse((x-10,y-10,x+10,y+10),fill=color(b,.6),outline=c,width=2)
   for k in range(6):
    q=k*math.pi/3;line(d,[(x,y),(x+9*math.cos(q),y+9*math.sin(q))],c,2)
  rounded(d,(11,109,180,129),7,color(a,.6),color(c,.8))
 elif f==8:
  # Strongly planar, repetitive staircase and fine railing lines.
  for i in range(7):
   x=4+i*28;y=112-i*11
   d.polygon([(x,y),(x+28,y),(x+28,y+9),(x,y+9)],fill=mix(a,c,.24+i*.04),outline=c)
   line(d,[(x+6,y),(x+6,y-30)],color(c,.75),2)
  line(d,[(8,83),(180,17)],c,3)
  for j in range(5):line(d,[(16+j*35,15),(16+j*35,133)],color(b,.8))
 elif f==9:
  # Hanging lantern cut-paper patterns with vertical supports.
  for j in range(5):
   x=22+j*36;y=31+(j%2)*13
   line(d,[(x,0),(x,y)],color(c,.65));rounded(d,(x-10,y,x+10,y+30),9,c,color(b,.65),2)
   for k in range(-7,9,4):line(d,[(x+k,y+3),(x+k,y+27)],color(b,.7))
   line(d,[(x,y+30),(x,y+38)],c,2)
  rounded(d,(18,107,178,129),9,color(a,.6),color(c,.7))
 elif f==10:
  # Layered ceramic shelf/plates, arches and bands.
  for x,y in [(33,48),(94,43),(155,45),(56,102),(130,103)]:
   d.ellipse((x-18,y-18,x+18,y+18),fill=mix(a,b,.5),outline=c,width=3)
   d.ellipse((x-12,y-12,x+12,y+12),outline=color(c,.7),width=2)
   d.arc((x-10,y-10,x+10,y+10),25,300,fill=c,width=2)
  for y in (74,126):line(d,[(10,y),(184,y)],color(c,.60),3)
 elif f==11:
  # Aquarium: layered plant silhouettes, bubbles, light beams, contours.
  for i in range(8):
   x=8+i*26
   for y in range(74,130,7):line(d,[(x+(y%9),y),(x+math.sin(y*.3+i)*8,y+7)],color(c,.55),3)
   d.ellipse((x+4,34+i%3*13,x+9,39+i%3*13),outline=color(c,.65),width=1)
  for j in range(3):line(d,[(30+j*64,7),(10+j*49,133)],color(c,.42),2)
  d.polygon([(0,127),(65,119),(127,130),(192,119),(192,144),(0,144)],fill=color(a,.74))
 # Foreground registration/trim gives geometric continuity across camera moves.
 for x,y in [(5,6),(187,6),(5,138),(187,138)]:
  line(d,[(x-3,y),(x+3,y)],color(c,.55));line(d,[(x,y-3),(x,y+3)],color(c,.55))
 return z,(a,b,c),low
def prop(img,seed,p,local,chroma,style,colors,low):
 r=random.Random(seed^0x9a6f);cx=r.randrange(69,118);cy=r.randrange(55,96);sz=r.randrange(9,24)
 if local:cx+=round((r.randrange(13,36))*p);cy+=round((r.randrange(-13,15))*p)
 d=ImageDraw.Draw(img);a,b,c=colors
 # Color-state pairs are luma-matched; variable sized, static geometry.
 pair=[((220,64,100),(40,147,140)),((31,154,207),(215,73,137)),((80,170,24),(193,93,128))]
 c0,c1=pair[seed%len(pair)]
 # Force equal Rec.601 luma by adjusting second green channel; within quantization.
 y0=.299*c0[0]+.587*c0[1]+.114*c0[2];c1=(c1[0],max(0,min(255,round((y0-.299*c1[0]-.114*c1[2])/.587))),c1[2])
 accent=mix(c0,c1,p) if chroma else c
 if low:accent=color(accent,.55) if chroma else c
 if style%3==0:
  rounded(d,(cx-sz,cy-sz*.65,cx+sz,cy+sz*.65),7,accent,color(c,.9),2)
  rounded(d,(cx-sz*.6,cy-sz*.35,cx+sz*.6,cy+sz*.35),3,color(a,.7))
 elif style%3==1:
  d.ellipse((cx-sz,cy-sz,cx+sz,cy+sz),fill=accent,outline=color(c,.9),width=2)
  d.ellipse((cx-sz*.6,cy-sz*.6,cx+sz*.6,cy+sz*.6),outline=color(a,.7),width=3)
 else:
  d.polygon([(cx,cy-sz),(cx+sz,cy),(cx,cy+sz),(cx-sz,cy)],fill=accent,outline=color(c,.9))
  rounded(d,(cx-4,cy-4,cx+4,cy+4),2,color(a,.7))
 return img
def samples(split):
 f0,f1,n,offset= {'train':(0,6,18,12000000),'dev':(6,8,14,14000000),'test':(8,12,8,16000000)}[split]
 out=[]
 for f in range(f0,f1):
  for i in range(n):
   for label in range(7):
    seed=offset+f*100000+i*97+label*9
    kind=(i+f)%6 if label==6 else None
    fps=6 if split!='test' else (24 if (i+label+f)%2==0 else 30)
    out.append({'id':f'{split}-{f}-{i:02d}-{label}','family':FAMILIES[f],'fam':f,'label':LABELS[label],'label_id':label,'seed':seed,'unknown_kind':kind,'fps':fps,'source_frames':fps,'macro':(i+f+label)%2==0,'sample_indices':[k*fps//6 for k in range(6)]})
 return out
def render(s,i):
 f=s['fam'];seed=s['seed'];k=s['label_id'];t=i/s['fps'];p=t*t*(3-2*t);kind=s['unknown_kind']
 # Camera uses actual source time, no per-clip normalization of selected span.
 alt=k==3 and t>=.42
 bg,c,low=scene(seed+17001 if alt else seed, (f+1)%12 if alt else f,alt)
 local=k==1 or (k==6 and kind==0);chroma=k==5
 prop(bg,seed,p,local,chroma,f,c,low)
 im=bg.convert('RGB')
 zoom=1.28 if s['macro']else 1.
 dx=dy=0.
 if k==2 or(k==6 and kind==0):
  r=random.Random(seed^0x7d89);ang=r.uniform(-math.pi,math.pi);dist=r.randrange(8,31);dx=dist*math.cos(ang)*p;dy=dist*math.sin(ang)*p
 if k==6:
  if kind==1:zoom*=1.+p*.35;im=im.rotate(13*p,resample=Image.Resampling.BICUBIC)
  elif kind==2:im=Image.blend(im,Image.new('RGB',(W,H),(252,222,143)),p*.4)
  elif kind==3:
   d=ImageDraw.Draw(im);d.rounded_rectangle((14,16,14+130*p,128),radius=7,fill=(9,20,32))
  elif kind==4:im=Image.blend(im,Image.new('RGB',(W,H),(2,2,2)),.97)
  elif kind==5:
   d=ImageDraw.Draw(im);d.ellipse((60-p*24,25,132+p*30,116),fill=(160,58,96))
 cw=OW/zoom;ch=OH/zoom;cx=W/2+dx;cy=H/2+dy
 im=im.crop((round(cx-cw/2),round(cy-ch/2),round(cx+cw/2),round(cy+ch/2))).resize((OW,OH),Image.Resampling.LANCZOS)
 if k==4 and .27<=t<.58:im=Image.blend(im,Image.new('RGB',(OW,OH),(255,255,255)),.22+(seed%7)*.035)
 return im
def make(split):
 specs=samples(split);d=ROOT/split;d.mkdir(exist_ok=True)
 with (d/'plan.json').open('x')as f:json.dump(specs,f,indent=2)
 if split!='test':
  with (d/'source-hi.rgb').open('xb')as f:
   for s in specs:
    for t in s['sample_indices']:f.write(render(s,t).tobytes())
 else:
  videos=d/'videos';videos.mkdir()
  for s in specs:
   p=videos/(s['id']+'.mp4')
   proc=subprocess.Popen(['ffmpeg','-v','error','-nostdin','-threads','1','-f','rawvideo','-pixel_format','rgb24','-video_size',f'{OW}x{OH}','-framerate',str(s['fps']),'-i','-','-an','-c:v','libx264','-threads','1','-crf',str([18,30,40][s['seed']%3]),'-pix_fmt','yuv420p','-n',str(p)],stdin=subprocess.PIPE)
   for i in range(s['source_frames']):proc.stdin.write(render(s,i).tobytes())
   proc.stdin.close();assert proc.wait(timeout=45)==0
 print(split,len(specs),'source clips, families:',sorted({x['family']for x in specs}))
if __name__=='__main__':make(sys.argv[1])
