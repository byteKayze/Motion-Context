#!/usr/bin/env python3
"""Real rendered typography oracle; explicit local fonts, no downloads.
Test requires Python/Pillow/NumPy, FFmpeg and ffprobe. Runtime does not.
"""
import argparse, hashlib, json, shutil, subprocess, tempfile
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from protocol_smoke import Wire

def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()

def call(w,name,args,error=False):
    r=w.request("tools/call",{"name":name,"arguments":args})
    if error:
        assert r.get("result",{}).get("isError") or "error" in r,r
        return r.get("result",{}).get("content",r.get("error"))
    assert "result" in r and not r["result"].get("isError"),r
    return json.loads(r["result"]["content"][0]["text"])

def entry(text,font,x,y,size=40,**extra):
    return {"text":text,"font":font,"font_size":size,"color":"#FFFFFF",
            "x0":x,"y0":y,"x1":x,"y1":y,"start_ms":250,"end_ms":750,
            "easing":"linear",**extra}

def bbox(a,threshold=40):
    y,x=np.where(a>threshold)
    if not len(x): return None
    return [int(x.min()),int(y.min()),int(x.max()+1),int(y.max()+1)]

def expected_mask(font,text,x,baseline,size,w,h):
    im=Image.new("L",(w,h),0)
    ImageDraw.Draw(im).text((x,baseline),text,fill=255,
        font=ImageFont.truetype(str(font),size=size),anchor="ls")
    return np.array(im)

def check_fonts(visual,root,cyrillic):
    manifest=dict((n.strip(),s) for s,n in (line.split(None,1) for line in
                      (visual.parent/"SHA256SUMS").read_text().splitlines()))
    sources=[visual/"space-grotesk/SpaceGrotesk_700Bold.ttf",
             visual/"dm-mono/DMMono_400Regular.ttf"]
    for p in sources:
        rel=str(p.relative_to(visual.parent))
        assert sha(p)==manifest[rel],p
        assert (p.parent/"OFL.txt").is_file()
        shutil.copyfile(p,root/p.name)
    shutil.copyfile(cyrillic,root/"Cyrillic.ttf")
    print("OFL fonts verified from source manifests; explicit Cyrillic test font SHA256",sha(cyrillic))
    return sources

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("binary",type=Path)
    parser.add_argument("--fonts",type=Path,required=True)
    parser.add_argument("--cyrillic-font",type=Path,required=True)
    args=parser.parse_args()
    exe=args.binary.resolve();print("Binary SHA256",sha(exe))
    with tempfile.TemporaryDirectory(prefix="motion-type-test-") as directory:
        root=Path(directory);sources=check_fonts(args.fonts.resolve(),root,args.cyrillic_font.resolve())
        latin=sources[0].name; mono=sources[1].name
        p={"width":640,"height":360,"fps":24,"duration_ms":1000,"background":"#000000",
           "layers":[],"text_layers":[
              entry("Agyp AV",latin,40,65),
              entry("Привет, мир","Cyrillic.ttf",40,140),
              entry("REVEAL",mono,40,215,reveal_from=0,reveal_to=1),
              entry("ALPHA",latin,40,290,opacity_from=0,opacity_to=1)
           ]}
        w=Wire(exe,root,"legacy")
        try:
            w.initialize();assert len(w.request("tools/list",{})["result"]["tools"])==23
            call(w,"validate_tween_plan",{"plan":p})
            call(w,"render_tween",{"plan":p,"output":"type.mp4"})
            raw=subprocess.check_output(["ffmpeg","-v","error","-i",str(root/"type.mp4"),
                                         "-map","0:v:0","-f","rawvideo","-pix_fmt","gray","pipe:1"],
                                         timeout=30)
            a=np.frombuffer(raw,dtype=np.uint8).reshape((-1,360,640));assert len(a)==24
            # Verify actual rendered glyph locations against an independent FreeType/Pillow baseline.
            for j,(top,bottom) in enumerate([(0,90),(90,165),(165,240),(240,340)]):
                layer=p["text_layers"][j]
                expected=expected_mask(root/layer["font"],layer["text"],layer["x0"],layer["y0"],
                                       layer["font_size"],640,360)
                eb=bbox(expected[top:bottom]); rb=bbox(a[23,top:bottom]);assert eb and rb
                assert max(abs(x-y) for x,y in zip(eb,rb))<=4,(layer["text"],eb,rb)
                # Compare foreground overlap tolerant to raster hinting differences.
                em=expected[top:bottom]>40;rm=a[23,top:bottom]>40
                overlap=(em&rm).sum()/(em|rm).sum()
                assert overlap>.60,(layer["text"],overlap)
                print("PASS baseline/shape",layer["text"],"bbox",rb,"independent overlap",round(overlap,3))
            # Reveal: zero before start, complete at/after end, and no render spill past expected mask boundary.
            full=a[23,165:240]; box=bbox(full);assert box
            left,_,right,_=box; length=right-left
            for i,f in enumerate(a):
                q=max(0,min(1,(i*1000/24-250)/500)); cur=f[165:240]
                if q==0: assert cur.max()<=12,(i,cur.max())
                else:
                    # Glyph gaps may put the visible right edge behind the clip boundary; no pixel should exceed it significantly.
                    cur_box=bbox(cur)
                    if cur_box: assert cur_box[2]<=left+q*length+5,(i,cur_box,box,q)
                    if q>=1:
                        assert np.abs(cur.astype(float)-full).mean()<1.0,(i,"full reveal differs")
            assert 0.25<np.count_nonzero(a[12,165:240]>40)/np.count_nonzero(full>40)<0.75
            print("PASS reveal 24/24 decoded frames, zero-before, mid-mask clipped, full end held")
            full=a[23,240:340]; mask=full>180
            assert np.count_nonzero(mask)>100
            for i,f in enumerate(a):
                q=max(0,min(1,(i*1000/24-250)/500)); cur=f[240:340]
                if q==0: assert cur.max()<=12,(i,cur.max())
                else:
                    expected=full[mask].mean()*q
                    assert abs(cur[mask].mean()-expected)<=8,(i,cur[mask].mean(),expected)
            print("PASS opacity 24/24 decoded frames (<=8 luma levels on opaque glyph interiors)")
            # Errors are tested on actual validate call, not static parser inspection.
            (root/"invalid.ttf").write_bytes(b"not a font")
            variants=[
                ("font absent",{"font":"absent.ttf"}),
                ("path traversal",{"font":"../font.ttf"}),
                ("absolute path",{"font":str(args.cyrillic_font.resolve())}),
                ("invalid font",{"font":"invalid.ttf"}),
                ("font absent glyph",{"font":mono,"text":"Ж"}),
                ("bad text control",{"text":"a\nb"}),
                ("bad opacity",{"opacity_from":1.1}),
                ("bad reveal",{"reveal_from":-0.1}),
                ("bad time",{"end_ms":250}),
            ]
            for name,change in variants:
                invalid=json.loads(json.dumps(p));invalid["text_layers"]=[dict(p["text_layers"][0],**change)]
                call(w,"validate_tween_plan",{"plan":invalid},True)
                print("PASS denial",name)
            call(w,"render_tween",{"plan":p,"output":"type.mp4"},True)
            print("PASS no overwrite")
        finally:
            w.close()

if __name__=="__main__":main()
