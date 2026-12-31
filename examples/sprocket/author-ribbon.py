#!/usr/bin/env python3
"""Wide native continuous two-bend ribbon + exact original materials; no shot master."""
from pathlib import Path
import math,json,subprocess
from PIL import Image
R=Path(__file__).resolve().parent
W,H=720,1280;fps=30
ms=lambda f:round(f*1000/30)
def k(f,x,y,s=1,r=0,a=1,e='linear'):
 v=dict(time_ms=ms(f),x=round(x,6),y=round(y,6),scale=s,rotation_deg=r,opacity=a)
 if f:v['easing']=e
 return v
def still(x,y,r=0):return [k(0,x,y,r=r),k(72,x,y,r=r)]
def image(name,w,h,poses):return dict(kind='image',image_path='assets/'+name,fit='contain',width=w,height=h,keyframes=poses)
def rect(c,w,h,poses,radius=0,glow=None):
 l=dict(kind='rect',color=c,width=w,height=h,keyframes=poses,radius=radius)
 if glow:l['glow']=glow
 return l
def circle(c,d,poses,glow=None):
 l=dict(kind='circle',color=c,width=d,height=d,keyframes=poses)
 if glow:l['glow']=glow
 return l
m=json.load(open(R/'vasilisa-manifest.json'));route=m['wide_route'];source=m['phase_source_units'];travel=[(f/2,d) for f,d in source if f<=144]
mag=.36
# Manifest exact centerline M165 404 H380 A34 34 0 0 1 414 438 ... H165.
# Guide contact with inner ribbon edge, source winding-pack tangent start/end.
supply=route['supply_center'];takeup=route['takeup_center'];g1,g2=route['guide_rollers'];gate=(414,620)
def spin(name,d,C,radius,sign=1,r0=0):
 return image(name,d,d,[k(f,C[0]-d/2,C[1]-d/2,r=r0+sign*math.degrees(v*mag/radius)) for f,v in travel])
# Physical pressure-link pivot: curved arm seating in gate with spatial cubic.
pivot=(570.,615.); armR=96.;a0=math.radians(-135);a1=-math.pi; angs=[(0,a0),(4,a0+(a1-a0)*.35),(8,a1),(72,a1)]
def arm_poses(w,h):
 p=[];prev=None;rad=armR/2
 for f,a in angs:
  x=pivot[0]+rad*math.cos(a);y=pivot[1]+rad*math.sin(a)
  key=k(f,x-w/2,y-h/2,r=math.degrees(a),e='cubic_out' if f==8 else 'linear')
  if prev is not None and a!=prev:
   t=4/3*rad*math.tan((a-prev)/4)
   x0=pivot[0]+rad*math.cos(prev);y0=pivot[1]+rad*math.sin(prev)
   key['spatial_bezier']=[x0-t*math.sin(prev)-w/2,y0+t*math.cos(prev)-h/2,x+t*math.sin(a)-w/2,y-t*math.cos(a)-h/2]
  p.append(key);prev=a
 return p
# Static two-part gate backing: off-the-shelf authored gate-back plus a small
# beveled actuator mounting plate. No animated parts flattened. Both are fixed
# substrate components upstream of the film/ribbon and movable actuator.
a=R/'assets'; housing='''<svg xmlns="http://www.w3.org/2000/svg" width="106" height="122" viewBox="0 0 106 122"><defs><linearGradient id="metal" x1="0" y1="0" x2="1" y2="1"><stop stop-color="#6F7C85"/><stop offset=".2" stop-color="#333E47"/><stop offset=".75" stop-color="#202A34"/><stop offset="1" stop-color="#67747C"/></linearGradient><radialGradient id="screw"><stop stop-color="#9FA5A8"/><stop offset=".5" stop-color="#56636C"/><stop offset="1" stop-color="#151D26"/></radialGradient></defs><rect x="1" y="1" width="104" height="120" rx="13" fill="#101820" stroke="#69767F" stroke-width="1.7"/><rect x="5" y="5" width="96" height="112" rx="10" fill="url(#metal)" stroke="#4D5861"/><rect x="13" y="13" width="80" height="96" rx="7" fill="#1C2730" stroke="#303F4A"/><path d="M 18 18 H 86" stroke="#66717A" stroke-width="1"/><circle cx="53" cy="61" r="19" fill="#0E161F" stroke="#65727C" stroke-width="1.8"/><circle cx="53" cy="61" r="13" fill="url(#screw)" stroke="#131C24" stroke-width="1.3"/><path d="M 45 63 L 61 59" stroke="#343E47" stroke-width="2.3" stroke-linecap="round"/><g fill="url(#screw)" stroke="#17212A" stroke-width=".8"><circle cx="88" cy="18" r="5"/><circle cx="88" cy="103" r="5"/><circle cx="18" cy="18" r="5"/><circle cx="18" cy="103" r="5"/></g><path d="M 85 17 L 91 19 M 85 102 L 91 104 M 15 17 L 21 19 M 15 102 L 21 104" stroke="#313A43" stroke-width="1.3" stroke-linecap="round"/></svg>'''
(a/'actuator-housing.svg').write_text(housing)
subprocess.run(['inkscape',str(a/'actuator-housing.svg'),'--export-type=png','--export-width=212','--export-filename='+str(a/'actuator-housing.png')],check=True,capture_output=True)
compound=Image.new('RGBA',(624,284)) # canvas x=314..626 y=549..691 at 2×
back=Image.open(a/'layer-gate-back.png').convert('RGBA').resize((396,281),Image.Resampling.LANCZOS)
compound.alpha_composite(back,(2,1));compound.alpha_composite(Image.open(a/'actuator-housing.png').convert('RGBA'),((518-314)*2,(554-549)*2));compound.save(a/'gate-backing-compound.png')
armH=armR*70/500
layers=[image('layer-body.png',720,1280,still(0,0)),spin('layer-roller.png',74,g1,34,1),spin('layer-roller.png',74,g2,34,1),
    image('gate-backing-compound.png',312,142,still(314,549)),
    # Native continuous ribbon immediately above original gate backing and guides.
    spin('layer-reel-supply.png',310,supply,106,-1,r0=-9),spin('layer-reel-takeup.png',290,takeup,94,-1,r0=17),
    image('layer-gate.png',550*mag,390*mag,still(gate[0]-275*mag,gate[1]-195*mag)),
    image('pressure-arm.png',armR,armH,arm_poses(armR,armH)),
    circle('#F38A57',32,[k(0,gate[0]-16,gate[1]-16,a=.03,s=.35),k(4,gate[0]-16,gate[1]-16,a=.07,s=.5),k(8,gate[0]-16,gate[1]-16,a=.12,s=1,e='cubic_out'),k(72,gate[0]-16,gate[1]-16,a=.045,s=1)],glow={'color':'#FF915F','radius':18,'opacity':.3})]
plan=json.load(open(R/'v3-oracle-plan.json'));plan['background']='#0B1221';plan['layers']=layers;ribbon=plan['ribbon_layers'][0];ribbon['image_path']='assets/v3-film-tile-hd.png';ribbon['insert_before_layer']=4
# Exact oracle phase: physical arc distance to gate minus source centerline
# registration. Proof separately renders same cyclic phase through macro.
assert len(layers)==9 and len([l for l in layers if l['kind']=='image'])==8
(R/'01-feed.json').write_text(json.dumps(plan,indent=2)+'\n')
# Macro axis and magnification matched to optical projection exactly: same
# original center, vertical tangent from wide, constant 2.5 × scale so final
# sun (405,565), r25, equals original projection. No unnecessary camera whip.
p=R/'02-gate.json';macro=json.load(open(p))
if macro['layers'][0]['width']>1376:
 ratio=2.5/2.6
 for l in macro['layers'][:3]:
  l['width']*=ratio;l['height']*=ratio
  for key in l['keyframes']:
   key['x']=360+(key['x']-360)*ratio;key['y']=620+(key['y']-620)*ratio
p.write_text(json.dumps(macro,indent=2)+'\n')
montage=dict(output='sprocket-silent.mp4',width=720,height=1280,fps=30,clips=[dict(path=n+'.mp4',start_ms=0,duration_ms=d) for n,d in [('01-feed',2400),('02-gate',2400),('03-lens',2700)]])
(R/'montage.json').write_text(json.dumps(montage,indent=2)+'\n')
meta={'route':route,'ribbon_oracle':ribbon,'macro_scale':2.5,'macro_rotation':0,'projection_sun':[405,565,25],'phase_at_cuts':[366,366,764],'phase_hold':[206,228,520],'spatial_actuator':angs,'scope':'Native continuous ribbon exact V3 route, original material layers, no static scene master.'}
(R/'path-evidence.json').write_text(json.dumps(meta,indent=2)+'\n')
