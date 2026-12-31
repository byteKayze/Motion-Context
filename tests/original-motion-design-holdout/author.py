#!/usr/bin/env python3
"""Original procedural vector artwork, independent of all model training/ref inputs.
No downloaded images, music, fonts or external APIs."""
import hashlib, json, math, pathlib, random, subprocess, sys
from PIL import Image, ImageDraw, ImageFilter
ROOT=pathlib.Path(__file__).resolve().parent
W,H=320,240; OW,OH=256,192
FAMILIES=["paper-city","signal-glass","orbital-atlas","paper-theatre","gel-poster"]
LABELS=["hold","local_motion","global_translation","cut","exposure_flash","unknown"]
UNKNOWN=["gradual_glow_no_return","chroma_only_equal_luma","zoom_rotation","mask_wipe_reveal","mixed_parallax_local_glow"]
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def ease(t):return t*t*(3-2*t)
def rgba(c):return c if len(c)==4 else (*c,255)
def canvas():return Image.new('RGBA',(W,H),(0,0,0,0))
def mix(a,b,t):return tuple(round(x*(1-t)+y*t) for x,y in zip(a,b))
def gradient(top,bottom):
 im=canvas();d=ImageDraw.Draw(im)
 for y in range(H):d.line((0,y,W,y),fill=rgba(mix(top,bottom,y/(H-1))))
 return im
def glow(im,x,y,r,color,strength=0.65):
 layer=canvas();d=ImageDraw.Draw(layer)
 d.ellipse((x-r,y-r,x+r,y+r),fill=(*color,round(255*strength)))
 layer=layer.filter(ImageFilter.GaussianBlur(max(2,r*.46)));im.alpha_composite(layer)
def rounded(d,xy,r,c,outline=None,w=1):d.rounded_rectangle(xy,radius=r,fill=rgba(c),outline=rgba(outline) if outline else None,width=w)
def line(d,xy,c,w=1):d.line(xy,fill=rgba(c),width=w,joint="curve")
def ellipse(d,xy,c,outline=None,w=1):d.ellipse(xy,fill=rgba(c),outline=rgba(outline) if outline else None,width=w)
def poly(d,xy,c):d.polygon(xy,fill=rgba(c))
def plate(im,s,alt):
 # Subtle original registration marks, framing and fine graphic stripes.
 d=ImageDraw.Draw(im)
 for x,y in [(17,19),(303,19),(17,221),(303,221)]:
  line(d,[(x-5,y),(x+5,y)],(200,218,228,100));line(d,[(x,y-5),(x,y+5)],(200,218,228,100))
 for i in range(8):line(d,[(25+i*5,215),(25+i*5,215-(3+(s+i)%4))],(220,225,230,130))
def stars(d,seed,n,col=(200,220,235,180)):
 r=random.Random(seed)
 for _ in range(n):
  x=r.randrange(8,W-8);y=r.randrange(6,H-6);r0=1 if r.random()<.93 else 2
  ellipse(d,(x,y,x+r0,y+r0),col)
def city(seed,p,local,alt,unknown):
 r=random.Random(seed);warm=alt
 im=gradient((100,55,64) if warm else (15,23,45),(215,113,80) if warm else (47,73,98))
 glow(im,220,67,48,(255,177,116) if warm else (119,173,239),.42);d=ImageDraw.Draw(im)
 ellipse(d,(207,38,243,74),(249,190,127) if warm else (195,224,242))
 for i in range(3):
  x=10+i*108+r.randrange(-12,12);y=54+i%2*13
  poly(d,[(x,y+9),(x+38,y),(x+74,y+8),(x+63,y+15),(x+3,y+14)],(107,121,142,100))
 for depth in [0,1]:
  layer=canvas();a=ImageDraw.Draw(layer);x=-12
  while x<W:
   bw=r.randrange(22,50);bh=r.randrange(46,102)+(depth*22);bottom=169+depth*15;top=bottom-bh
   c=(41+depth*4,45+depth*7,70+depth*4) if not warm else (70+depth*8,43+depth*6,56+depth*6)
   rounded(a,(x,top,x+bw,bottom),2,c)
   line(a,[(x+3,top+2),(x+bw-3,top+2)],(89,106,131),1)
   for yy in range(top+9,bottom-5,13):
    for xx in range(x+5,x+bw-4,9):
     lit=r.random()>.39
     rounded(a,(xx,yy,xx+4,yy+6),1,(230,169,96) if lit else (48,56,81))
   x+=bw+3
  im.alpha_composite(layer)
 d=ImageDraw.Draw(im)
 # Track and foreground railing.
 poly(d,[(0,186),(320,174),(320,235),(0,235)],(24,30,44))
 for yy in [194,206]:line(d,[(0,yy+8),(320,yy-7)],(92,106,119),2)
 for xx in range(0,W,29):line(d,[(xx,206),(xx+11,192)],(50,62,75),2)
 tx=103+int(52*p if local else 0);ty=149
 tram=canvas();a=ImageDraw.Draw(tram)
 rounded(a,(tx,ty,tx+75,ty+28),9,(198,93,76) if alt else (69,173,166),(223,221,186),2)
 for i in range(3):rounded(a,(tx+7+i*19,ty+5,tx+22+i*19,ty+16),3,(21,48,60),(173,219,211),1)
 for xx in [tx+14,tx+60]:ellipse(a,(xx-4,ty+24,xx+4,ty+32),(17,24,34),(101,119,122),1)
 ellipse(a,(tx+68,ty+12,tx+73,ty+16),(255,241,172))
 im.alpha_composite(tram)
 d=ImageDraw.Draw(im)
 for x in [9,305]:line(d,[(x,94),(x,230)],(17,24,38),5);rounded(d,(x-8,90,x+8,99),3,(123,145,153))
 if unknown:glow(im,152,112,92,(255,205,100),.04+.80*p)
 plate(im,seed,alt);return im
def panel(seed,p,local,alt,unknown):
 im=gradient((17,27,42),(40,53,81)) if not alt else gradient((55,25,48),(94,55,70))
 glow(im,214,78,94,(54,136,208),.25);d=ImageDraw.Draw(im)
 for x in range(14,W,12):
  for y in range(15,H,12):ellipse(d,(x,y,x+1,y+1),(104,145,181,70))
 card=canvas();a=ImageDraw.Draw(card)
 rounded(a,(40,35,279,202),18,(23,38,56,229),(112,153,181,230),2)
 rounded(a,(50,44,268,67),10,(58,88,109,170),(146,195,216,140))
 for j in range(3):ellipse(a,(58+j*10,52,63+j*10,57),(227,143,124) if j==0 else (118,207,191))
 rounded(a,(190,49,259,59),5,(104,132,152,150))
 cx,cy=114,119
 for rr,cc in [(48,(77,108,147)),(43,(30,56,74)),(33,(49,96,116))]:ellipse(a,(cx-rr,cy-rr,cx+rr,cy+rr),cc,(140,183,196))
 for j in range(18):
  t=math.pi*2*j/18;line(a,[(cx+34*math.cos(t),cy+34*math.sin(t)),(cx+39*math.cos(t),cy+39*math.sin(t))],(190,218,226),2)
 a.arc((cx-40,cy-40,cx+40,cy+40),start=205,end=335,fill=(100,238,216),width=4)
 angle=-2.5+(1.6*p if local else 0)
 line(a,[(cx,cy),(cx+31*math.cos(angle),cy+31*math.sin(angle))],(244,228,165),4);ellipse(a,(cx-5,cy-5,cx+5,cy+5),(245,227,171))
 rounded(a,(184,80,254,144),9,(40,65,84),(117,167,191))
 pts=[(190+i*3,113+math.sin(i*.68+seed)*9+math.cos(i*.22)*5) for i in range(20)];line(a,pts,(78,227,207),2)
 for j in range(4):rounded(a,(190,151+j*9,250,156+j*9),2,(49,74,96));rounded(a,(190,151+j*9,190+(j*13+seed)%57,156+j*9),2,(123,183,219))
 # Equal-luma chromatic state. RGB pair differs in Rec.601 luma < 1 code.
 accent=mix((220,64,100),(40,147,140),p) if unknown else ((91,204,182) if not alt else (230,114,169))
 rounded(a,(68,173,158,188),7,accent)
 im.alpha_composite(card);plate(im,seed,alt);return im
def orbit(seed,p,local,alt,unknown):
 im=gradient((13,16,44),(40,62,102)) if not alt else gradient((37,15,51),(93,40,82))
 glow(im,150,136,111,(70,138,237),.24)
 d=ImageDraw.Draw(im);stars(d,seed,86)
 # Orbit tracks and diagram lines.
 for r in [38,67,91]:
  d.ellipse((160-r,120-r*.49,160+r,120+r*.49),outline=(139,184,224,95),width=1)
 planet=canvas();a=ImageDraw.Draw(planet);r=47 if not alt else 37;cx=160;cy=120
 mask=Image.new('L',(W,H),0);ImageDraw.Draw(mask).ellipse((cx-r,cy-r,cx+r,cy+r),fill=255)
 shade=gradient((82,142,198),(32,64,108)) if not alt else gradient((241,135,105),(110,50,85))
 b=ImageDraw.Draw(shade)
 for j in range(-4,6):
  yy=cy+j*11
  b.arc((cx-70,yy-23,cx+80,yy+30),0,180,fill=(170,202,229,135) if not alt else (255,195,143,140),width=7)
 planet.paste(shade,(0,0),mask);im.alpha_composite(planet)
 d=ImageDraw.Draw(im);d.ellipse((cx-r-2,cy-r-2,cx+r+2,cy+r+2),outline=(113,193,240,180),width=2)
 angle=0.4+1.4*p if local else .4;sx=cx+84*math.cos(angle);sy=cy+41*math.sin(angle)
 ship=canvas();a=ImageDraw.Draw(ship)
 rounded(a,(sx-14,sy-5,sx-5,sy+5),2,(82,172,212),(181,228,242));rounded(a,(sx+5,sy-5,sx+14,sy+5),2,(82,172,212),(181,228,242));rounded(a,(sx-5,sy-8,sx+5,sy+8),4,(217,218,192),(250,235,177));line(a,[(sx,sy-8),(sx,sy-14)],(239,233,193),1)
 im.alpha_composite(ship);d=ImageDraw.Draw(im)
 for j in range(4):line(d,[(37,81+j*8),(37+(j*7+seed)%27,81+j*8)],(124,175,216,160),2)
 plate(im,seed,alt);return im
def theatre(seed,p,local,alt,unknown):
 im=gradient((53,23,56),(138,63,80)) if not alt else gradient((16,47,63),(47,105,107))
 d=ImageDraw.Draw(im)
 # Stage arch, curtain strips with sculpted folds.
 rounded(d,(35,21,285,218),38,(35,26,47),(208,128,112),4)
 rounded(d,(51,37,269,199),30,(67,42,62) if not alt else (26,62,71),(156,100,103),2)
 glow(im,157,86,80,(242,178,132) if not alt else (132,220,218),.44)
 curtains=canvas();a=ImageDraw.Draw(curtains)
 for i in range(6):
  xx=25+i*11;poly(a,[(xx,20),(xx+12,20),(xx+24,99),(xx+5,151),(xx-9,151)],(112+i*7,35+i*4,61+i*4,255))
  xx=295-i*11;poly(a,[(xx,20),(xx-12,20),(xx-24,99),(xx-5,151),(xx+9,151)],(112+i*7,35+i*4,61+i*4,255))
 im.alpha_composite(curtains);d=ImageDraw.Draw(im)
 poly(d,[(36,191),(284,191),(320,235),(0,235)],(62,41,52))
 for y in range(198,231,9):line(d,[(0,y),(320,y)],(116,76,80),1)
 # Original puppet silhouettes, layered face, hair, scarf, limbs.
 for i,(cx,cy) in enumerate([(132,139),(192,141)]):
  c=(64,171,166) if i==0 else (218,133,103)
  if alt:c=(224,173,99) if i==0 else (113,158,219)
  ellipse(d,(cx-13,cy-38,cx+13,cy-12),(236,184,140),(53,44,48),2)
  d.pieslice((cx-14,cy-40,cx+14,cy-10),180,360,fill=(50,39,47))
  rounded(d,(cx-14,cy-14,cx+14,cy+24),8,c,(50,40,50),2)
  line(d,[(cx-6,cy+24),(cx-9,cy+42)],(51,42,51),6);line(d,[(cx+6,cy+24),(cx+10,cy+42)],(51,42,51),6)
  line(d,[(cx-12,cy-5),(cx-25,cy+11)],(234,184,144),5)
  hand=(cx+25,cy-13-int(31*p if local and i==0 else 0))
  line(d,[(cx+12,cy-5),(cx+18,cy+1),hand],(234,184,144),5)
  ellipse(d,(cx-5,cy-27,cx-3,cy-25),(45,38,45));ellipse(d,(cx+3,cy-27,cx+5,cy-25),(45,38,45))
  if i==0:ellipse(d,(hand[0]-6,hand[1]-7,hand[0]+7,hand[1]+6),(246,211,142),(122,94,77))
 if unknown:
  # Moving mask reveals a genuinely different layer; neither hard cut nor simple pan.
  reveal=canvas();a=ImageDraw.Draw(reveal);rounded(a,(56,40,264,180),26,(50,106,108),(120,211,198),3)
  for j in range(7):line(a,[(66,67+j*14),(254,67+j*14)],(88,146,153),2)
  mask=Image.new('L',(W,H),0);ImageDraw.Draw(mask).ellipse((67,18,67+210*p,225),fill=255)
  mask=mask.filter(ImageFilter.GaussianBlur(2));im.paste(reveal,(0,0),mask)
 plate(im,seed,alt);return im
def gel(seed,p,local,alt,unknown):
 im=gradient((24,35,55),(69,49,92)) if not alt else gradient((49,57,38),(121,96,55))
 glow(im,95+(25*p if unknown else 0),77,58,(116,98,242),.72)
 glow(im,239,156,76,(41,209,196),.48)
 if unknown:glow(im,200,101,70,(255,110,161),.65*p)
 d=ImageDraw.Draw(im)
 for i in range(8):
  x=18+i*39;line(d,[(x,0),(x,240)],(188,204,230,33),1)
 card=canvas();a=ImageDraw.Draw(card)
 rounded(a,(51,48,264,193),24,(28,42,63,141),(204,223,248,172),2)
 rounded(a,(63,59,252,95),13,(150,163,208,101),(221,233,253,125),1)
 for i in range(4):rounded(a,(72+i*36,68,101+i*36,85),8,(119,172,198,130))
 x=80+int((42*p if local or unknown else 0));y=111-int(8*p if local else 0)
 rounded(a,(x,y,x+70,y+53),14,(90,157,217,225),(207,235,246),2)
 ellipse(a,(x+11,y+10,x+27,y+26),(193,235,232));forline=[(x+10,y+34),(x+59,y+34)]
 line(a,forline,(224,233,243),2)
 rounded(a,(169-int(24*p if unknown else 0),108,240-int(24*p if unknown else 0),174),17,(206,119,189,180),(245,203,231),2)
 for j in range(4):rounded(a,(186-int(24*p if unknown else 0),118+j*12,222-int(24*p if unknown else 0),123+j*12),2,(244,214,237,170))
 im.alpha_composite(card);plate(im,seed,alt);return im
RENDER=[city,panel,orbit,theatre,gel]
def plan():
 rows=[]
 for f,fam in enumerate(FAMILIES):
  for c,label in enumerate(LABELS):
   fps=24 if (f+c)%2==0 else 30
   cid=f"{f+1:02d}-{c+1:02d}-{fam}-{label}"
   rows.append({"id":cid,"design_family":fam,"family_index":f,"label":label,"unknown_reason":UNKNOWN[f] if c==5 else None,
     "seed":190000+f*113+c*19,"source_fps":fps,"source_frames":fps,"duration_s":1,
     "view":"macro" if (f+c)%2 else "wide","cut_destination":FAMILIES[(f+1)%5] if c==3 else None,"event":"original authored ground truth; label fixed before inference",
     "sample_indices":[i*(fps//6) for i in range(6)],"expected_pts_us":[0,166667,333333,500000,666667,833333]})
 return rows
def render(s,i):
 f=s["family_index"];fps=s["source_fps"];t=i/fps;p=ease(t);label=s["label"]
 alt=label=="cut" and i>=round(fps*.42)
 unk=label=="unknown";local=label=="local_motion"
 im=RENDER[(f+1)%5 if alt else f](s["seed"]+791 if alt else s["seed"],p,local,alt,unk).convert("RGB")
 # Layered image composed at constant source size. Camera translates all layers;
 # macro/wide are fixed view scales except zoom/rotation unknown.
 zoom=1.38 if s["view"]=="macro" else 1.0
 dx=dy=0.
 if label=="global_translation":dx=28*p;dy=-13*p
 if unk and f==2:zoom*=1.+p*.22;im=im.rotate(9*p,resample=Image.Resampling.BICUBIC)
 if unk and f==4:dx=18*p;dy=-5*p
 cw=OW/zoom;ch=OH/zoom;cx=W/2+dx;cy=H/2+dy
 im=im.crop((round(cx-cw/2),round(cy-ch/2),round(cx+cw/2),round(cy+ch/2))).resize((OW,OH),Image.Resampling.LANCZOS)
 if label=="exposure_flash" and .27<=t<.58:
  # Whole-frame transient exposure excursion returning to initial composition.
  im=Image.blend(im,Image.new("RGB",(OW,OH),(255,255,255)),.34)
 return im
def main():
 out=ROOT/'videos';out.mkdir(exist_ok=True)
 rows=plan();(ROOT/'plan.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2))
 for s in rows:
  p=out/(s["id"]+".mp4");proc=subprocess.Popen(["ffmpeg","-v","error","-nostdin","-threads","1","-f","rawvideo","-pixel_format","rgb24","-video_size",f"{OW}x{OH}","-framerate",str(s["source_fps"]),"-i","-","-an","-c:v","libx264","-threads","1","-crf","23","-pix_fmt","yuv420p","-n",str(p)],stdin=subprocess.PIPE)
  try:
   for i in range(s["source_frames"]):proc.stdin.write(render(s,i).tobytes())
   proc.stdin.close();assert proc.wait(timeout=45)==0
  except BaseException:
   proc.kill();proc.wait();raise
 print(f"authored {len(rows)} silent original clips, no models invoked")
if __name__=="__main__":main()
