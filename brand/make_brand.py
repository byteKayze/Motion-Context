from pathlib import Path
from fontTools.ttLib import TTFont
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
import html
import subprocess
from PIL import Image,ImageDraw,ImageFont
P=Path(__file__).resolve().parents[1]
B=P/'brand/fonts/space-grotesk/SpaceGrotesk_700Bold.ttf'
R=P/'brand/fonts/space-grotesk/SpaceGrotesk_400Regular.ttf'
M=P/'brand/fonts/dm-mono/DMMono_400Regular.ttf'
def textpath(s,x,y,size,fill,font=B,tracking=0):
 f=TTFont(font);gs=f.getGlyphSet();cm=f.getBestCmap();u=f['head'].unitsPerEm;sc=size/u
 p=SVGPathPen(gs)
 for ch in s:
  g=cm[ord(ch)];tp=TransformPen(p,(sc,0,0,-sc,x,y));gs[g].draw(tp)
  x+=f['hmtx'][g][0]*sc+tracking
 return '<path fill="'+fill+'" d="'+p.getCommands()+'"/>'
paper='#F3EEE3';ink='#151A2B';blue='#2449DF';accent='#F46842';muted='#62666A'
s=['<svg xmlns="http://www.w3.org/2000/svg" width="1600" height="620" viewBox="0 0 1600 620" role="img"><title>Motion Context — evidence-first video and motion for AI</title>']
s+=[f'<rect width="1600" height="620" fill="{paper}"/>',f'<rect x="36" y="36" width="1528" height="548" rx="8" fill="none" stroke="{ink}" stroke-opacity=".16"/>']
s.append(textpath('OPEN SOURCE / LOCAL BY DESIGN',76,106,23,ink,M,1.3))
s.append(textpath('MOTION',76,246,114,ink,B,-2.5))
s.append(textpath('CONTEXT.',76,362,114,ink,B,-2.5))
s.append(textpath('Turn reference footage into observable motion.',80,422,32,ink,R))
s.append(textpath('Analyze. Edit. Render. Verify.',80,470,30,muted,R))
s+=[f'<path d="M80 518 H782" stroke="{ink}" opacity=".28"/>',textpath('RUST  /  MCP  /  FRAME-LEVEL EVIDENCE',80,550,19,ink,M,1.1)]
# strong original proof mark, precise graph underneath, not random gradients
s.append(f'<rect x="882" y="76" width="640" height="468" rx="12" fill="{blue}"/>')
for p in range(1,6):
 x=902+p*100;s.append(f'<path d="M{x} 112 V455" stroke="#FFFFFF" stroke-opacity=".13"/>')
for y in [156,220,284,348,412]:
 s.append(f'<path d="M916 {y} H1489" stroke="#FFFFFF" stroke-opacity=".15"/>')
s.append('<path d="M930 426 C1030 420 1045 138 1468 134" stroke="#F3EEE3" stroke-width="7" stroke-linecap="round" fill="none"/>')
t=.62; omt=1-t; px=omt**3*930+3*omt**2*t*1030+3*omt*t*t*1045+t**3*1468; py=omt**3*426+3*omt**2*t*420+3*omt*t*t*138+t**3*134
s.append(f'<path d="M{px:.3f} {py:.3f} V426" stroke="{accent}" stroke-width="3"/><circle cx="{px:.3f}" cy="{py:.3f}" r="13" fill="{accent}" stroke="{paper}" stroke-width="3"/>')
for d in ['M947 164 V127 H984','M1462 164 V127 H1425','M947 396 V433 H984','M1462 396 V433 H1425']:
 s.append(f'<path d="{d}" stroke="{paper}" stroke-width="5" stroke-linejoin="round" stroke-linecap="round" fill="none"/>')
s.append(textpath('TIME  /  CURVE  /  FRAME',918,502,19,paper,M,1.3));s.append('</svg>')
svg=''.join(s);(P/'docs/assets/hero.svg').write_text(svg)
subprocess.run(['inkscape',str(P/'docs/assets/hero.svg'),'--export-type=png','--export-filename='+str(P/'docs/assets/hero.png')],check=True)
# Social card with same visual identity, crop-safe without external text resources.
im=Image.open(P/'docs/assets/hero.png').convert('RGB');back=Image.new('RGB',(1280,640),paper);scaled=im.resize((1280,496),Image.Resampling.LANCZOS);back.paste(scaled,(0,72));back.save(P/'docs/assets/social-preview.png')
# geometric icon with no text
icon=f'<svg xmlns="http://www.w3.org/2000/svg" width="256" height="256" viewBox="0 0 256 256" role="img"><title>Motion Context mark</title><rect x="12" y="12" width="232" height="232" rx="56" fill="{blue}"/><path d="M67 93 V67 H93 M163 67 H189 V93 M189 163 V189 H163 M93 189 H67 V163" fill="none" stroke="{paper}" stroke-width="13" stroke-linecap="round" stroke-linejoin="round"/><circle cx="128" cy="128" r="37" fill="{accent}"/><path d="M83 128 H173" stroke="{blue}" stroke-width="5"/></svg>'
(P/'docs/assets/logo.svg').write_text(icon);subprocess.run(['inkscape',str(P/'docs/assets/logo.svg'),'--export-type=png','--export-filename='+str(P/'docs/assets/logo.png')],check=True)
