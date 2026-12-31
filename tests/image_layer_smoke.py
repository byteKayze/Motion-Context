#!/usr/bin/env python3
"""Independent real MCP + MP4 pixel assertions using original synthetic RGBA cutouts."""
import binascii
import copy
import json
import struct
import subprocess
import sys
import tempfile
import zlib
from pathlib import Path
from protocol_smoke import Wire

def chunk(tag, b):
    return struct.pack(">I",len(b))+tag+b+struct.pack(">I",binascii.crc32(tag+b))

def png(w, h, color_type, get, extras=b""):
    raw=b"".join(b"\x00"+b"".join(bytes(get(x,y)) for x in range(w)) for y in range(h))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR",struct.pack(">IIBBBBB",w,h,8,color_type,0,0,0))
            + extras + chunk(b"IDAT",zlib.compress(raw)) + chunk(b"IEND",b""))

def image(path="asset.png",fit="contain", **kw):
    d=dict(kind="image",image_path=path,fit=fit,width=96,height=96,
           x0=32,x1=32,y0=16,y1=16,start_ms=0,end_ms=500,easing="linear")
    return dict(d, **kw)

def shape(color, x, y, w, h):
    return dict(kind="rect",color=color,width=w,height=h,x0=x,x1=x,y0=y,y1=y,
                start_ms=0,end_ms=500,easing="linear")

def plan(layers,**kw):
    return dict(dict(width=160,height=128,fps=12,duration_ms=1000,
                     background="#101010",layers=layers),**kw)

def main():
    binary=Path(sys.argv[1] if len(sys.argv)>1 else "target/release/motion-mcp").resolve()
    cases=0
    with tempfile.TemporaryDirectory(prefix="image-layer-smoke-") as root_dir:
        root=Path(root_dir)
        asset=png(16,8,6,lambda x,y: ([255,0,0,255] if x<8 else [0,255,0,0])
                    if y<4 else ([0,0,255,128] if x<8 else [255,255,255,255]))
        (root/"asset.png").write_bytes(asset)
        (root/"rgb.png").write_bytes(png(4,4,2,lambda x,y:[255,0,0]))
        (root/"opaque.png").write_bytes(png(4,4,6,lambda x,y:[1,2,3,255]))
        (root/"blank.png").write_bytes(png(4,4,6,lambda x,y:[1,2,3,0]))
        (root/"gray.png").write_bytes(png(8,4,4,lambda x,y:[200,255 if x<4 else 0]))
        (root/"key.png").write_bytes(png(8,4,2,lambda x,y:[0,0,0] if x<4 else [255,0,0],
                                                chunk(b"tRNS",b"\0"*6)))
        (root/"bad.png").write_bytes(asset[:30])
        (root/"extra.png").write_bytes(asset+b"trailing")
        crc=bytearray(asset); crc[-1]^=1
        (root/"crc.png").write_bytes(crc)
        (root/"animated.png").write_bytes(asset[:33]+chunk(b"acTL",struct.pack(">II",1,0))+asset[33:])
        huge=bytearray(asset); huge[16:20]=struct.pack(">I",5000)
        (root/"huge.png").write_bytes(huge)
        with (root/"oversized.png").open("wb") as f: f.truncate(8*1024*1024+1)
        if sys.platform!="win32":
            (root/"link.png").symlink_to(root/"asset.png")
        w=Wire(binary,root,"legacy")
        try:
            w.initialize()
            tools={t["name"]:t for t in w.request("tools/list",{})["result"]["tools"]}
            schema=tools["render_tween"]["inputSchema"]["properties"]["plan"]["properties"]["layers"]["items"]
            assert "glow" in schema["properties"] and "image_path" in schema["properties"]
            assert len(schema["oneOf"])==2 and "clip_rect" in schema["oneOf"][1]["properties"]
            cases+=1

            def call(tool, args, err=False):
                nonlocal cases
                r=w.request("tools/call",{"name":tool,"arguments":args})
                result=r.get("result",{})
                if err:
                    assert result.get("isError") or "error" in r,r
                else:
                    assert not result.get("isError") and "error" not in r,r
                cases+=1
                return result

            def summary(p):
                return json.loads(call("validate_tween_plan",{"plan":p})["content"][0]["text"])

            def render(p,name):
                call("render_tween",{"plan":p,"output":name})
                out=subprocess.check_output(["ffmpeg","-v","error","-i",str(root/name),
                                       "-f","rawvideo","-pix_fmt","rgb24","pipe:1"],timeout=20)
                n=p["width"]*p["height"]*3
                assert len(out)==n*p["duration_ms"]*p["fps"]//1000,len(out)
                return out

            def check(data,frame,x,y,c,tol=19):
                nonlocal cases
                off=(frame*160*128+y*160+x)*3
                got=list(data[off:off+3])
                assert len(got)==3 and max(abs(a-b) for a,b in zip(got,c))<=tol,(frame,x,y,got,c)
                cases+=1

            # Underlay/foreground order, transparency, contain preserving ratio, half alpha.
            p=plan([shape("#204060",32,16,96,96),image(),shape("#ffff00",96,70,24,12)])
            assert summary(p)["image_layers"]==1
            q=render(p,"contain.mp4")
            check(q,0,48,30,[32,64,96]) # transparent letterbox, not stretched
            check(q,0,48,52,[255,0,0])
            check(q,0,112,52,[32,64,96]) # hidden green alpha=0
            check(q,0,48,76,[16,32,175]) # half-opacity blue
            check(q,0,108,76,[255,255,0]) # later vector foreground
            check(q,0,122,84,[255,255,255])

            # Cover crops the horizontally overflowing asset into the parent box.
            q=render(plan([image(fit="cover")]),"cover.mp4")
            check(q,0,24,24,[16,16,16])
            check(q,0,44,28,[255,0,0])
            check(q,0,116,28,[16,16,16])
            check(q,0,116,100,[255,255,255])
            check(q,0,140,100,[16,16,16])

            # Rotation around parent-box center and fixed canvas clip.
            rot=image(rotation_from_deg=90,rotation_to_deg=90)
            q=render(plan([rot]),"rotation.mp4")
            check(q,0,91,36,[255,0,0])
            check(q,0,91,90,[16,16,16])
            check(q,0,68,90,[255,255,255])
            check(q,0,68,36,[8,8,136])
            q=render(plan([dict(rot,clip_rect={"x":80,"y":0,"width":80,"height":128})]),"clip.mp4")
            check(q,0,91,36,[255,0,0])
            check(q,0,68,90,[16,16,16])

            # Animated position/scale/opacity, frames after end hold final pose.
            anim=image(width=48,height=24,x0=8,x1=88,y0=20,y1=80,
                       scale_from=1.0,scale_to=1.5,opacity_from=1.0,opacity_to=0.5)
            q=render(plan([anim]),"motion.mp4")
            check(q,0,15,25,[255,0,0])
            check(q,0,90,82,[16,16,16])
            check(q,3,55,50,[195,4,4])
            check(q,7,90,82,[135,8,8])
            check(q,7,15,25,[16,16,16])
            check(q,11,90,82,[135,8,8])

            # Multi-keyframe images share the exact shape pose track. Exercise
            # intermediate scale/rotation/opacity, fixed clip and hold frames.
            keyed={"kind":"image","image_path":"asset.png","fit":"contain",
                   "width":48,"height":24,"clip_rect":{"x":25,"y":0,"width":110,"height":128},
                   "keyframes":[
                       {"time_ms":100,"x":8,"y":20,"scale":1,"rotation_deg":0,"opacity":1},
                       {"time_ms":400,"x":80,"y":50,"scale":2,"rotation_deg":90,"opacity":0.5},
                       {"time_ms":700,"x":88,"y":80,"scale":1.5,"rotation_deg":0}
                   ]}
            keyplan=plan([keyed],fps=20)
            summ=summary(keyplan);assert summ["keyframe_layers"]==1 and summ["image_layers"]==1
            q=render(keyplan,"keyframes.mp4")
            check(q,0,28,25,[255,0,0]); check(q,2,28,25,[255,0,0])
            check(q,2,15,25,[16,16,16])
            check(q,8,116,38,[135,8,8]); check(q,8,116,88,[16,16,16])
            check(q,8,92,38,[12,12,76]); check(q,8,92,88,[135,135,135])
            check(q,14,90,82,[135,8,8]); check(q,19,90,82,[135,8,8])
            check(q,19,140,103,[16,16,16])
            call("validate_tween_plan",{"plan":plan([dict(keyed,x0=4)],fps=20)},err=True)
            assert schema["oneOf"][1]["oneOf"]==schema["oneOf"][0]["oneOf"]
            budget={"kind":"image","image_path":"asset.png","fit":"cover","width":300,"height":300,
                    "keyframes":[{"time_ms":0,"x":0,"y":0,"scale":1},
                                 {"time_ms":5000,"x":0,"y":0,"scale":3},
                                 {"time_ms":10000,"x":0,"y":0,"scale":1}]}
            bplan=plan([budget],width=1000,height=1000,fps=30,duration_ms=10000)
            res=call("validate_tween_plan",{"plan":bplan},err=True)
            assert "image raster budget" in str(res),res
            budget.update(width=750,height=100,keyframes=[
                {"time_ms":0,"x":0,"y":0,"rotation_deg":0},
                {"time_ms":5000,"x":0,"y":0,"rotation_deg":45},
                {"time_ms":10000,"x":0,"y":0,"rotation_deg":0}])
            res=call("validate_tween_plan",{"plan":bplan},err=True)
            assert "image raster budget" in str(res),res
            # Fixed clip is counted conservatively even for large keyframes.
            budget["clip_rect"]={"x":0,"y":0,"width":80,"height":80}
            assert summary(bplan)["image_layers"]==1

            # Both gray+alpha and RGB tRNS are normalized to RGBA.
            q=render(plan([image(path="gray.png")]),"gray.mp4")
            check(q,0,48,52,[200,200,200])
            check(q,0,110,52,[16,16,16])
            q=render(plan([image(path="key.png")]),"key.mp4")
            check(q,0,48,52,[16,16,16])
            check(q,0,110,52,[255,0,0])

            # Asset validation and limits exercised via real MCP entry points.
            rejected=["rgb.png","opaque.png","blank.png","bad.png","extra.png","crc.png",
                      "animated.png","huge.png","oversized.png","missing.png",
                      "../asset.png",str(root/"asset.png"),"https://example.com/image.png"]
            if sys.platform!="win32": rejected.append("link.png")
            for path in rejected:
                call("validate_tween_plan",{"plan":plan([image(path)])},err=True)
            for l in [image(fit="stretch"), image(color="#000000"),image(radius=1),
                      image(glow={"color":"#fff000","radius":2,"opacity":1}),
                      image(clip_rect={"x":159,"y":0,"width":2,"height":1}),
                      dict(shape("#000000",32,16,40,40),image_path="asset.png"),
                      dict(shape("#000000",32,16,40,40),fit="cover")]:
                call("validate_tween_plan",{"plan":plan([l])},err=True)
            missing=image();missing.pop("fit");call("validate_tween_plan",{"plan":plan([missing])},err=True)
            missing=image();missing.pop("image_path");call("validate_tween_plan",{"plan":plan([missing])},err=True)
            call("validate_tween_plan",{"plan":plan([image() for _ in range(9)])},err=True)
            call("validate_tween_plan",{"plan":plan([image(width=960,height=960,x0=0,x1=0,y0=0,y1=0)],
                     width=1000,height=1000,fps=30,duration_ms=10000)},err=True)
            # Failure before output publication, successful output never overwritten.
            call("render_tween",{"plan":plan([image("bad.png")]),"output":"rejected.mp4"},err=True)
            assert not (root/"rejected.mp4").exists();cases+=1
            call("render_tween",{"plan":p,"output":"contain.mp4"},err=True)
            assert summary(plan([image()]))["image_layers"]==1
        finally:
            w.close()
    print(f"PASS {cases}/{cases} real MCP checks + RGB pixels decoded from 8 MP4 outputs")

if __name__=="__main__":
    main()
