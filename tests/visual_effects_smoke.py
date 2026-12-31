#!/usr/bin/env python3
"""Real MCP/FFmpeg QA for fixed shape aperture and bounded exterior halo.

Only generated geometry; independent RGB oracle and actual H.264 frames.
"""
from pathlib import Path
import argparse
import copy
import hashlib
import json
import math
import subprocess
import tempfile

import numpy as np

from protocol_smoke import Wire

W, H, N, BG = 256, 192, 24, 16

def layer(kind="rect", **kw):
    d=dict(kind=kind,color="#d0d0d0",width=50,height=50,x0=103,x1=103,y0=71,y1=71,
           start_ms=0,end_ms=1000,easing="linear")
    d.update(kw)
    return d

def plan(*layers, **kw):
    d=dict(width=W,height=H,fps=24,duration_ms=1000,background="#101010",layers=list(layers))
    d.update(kw)
    return d

def edit(p, key, value):
    out=copy.deepcopy(p)
    out["layers"][0][key]=value
    return out

def call(w,name,args,error=False):
    r=w.request("tools/call",{"name":name,"arguments":args})["result"]
    assert bool(r.get("isError"))==error,(name,args,r)
    return None if error else json.loads(r["content"][0]["text"])

def decode(root,name):
    f=root/name
    probe=json.loads(subprocess.check_output([
        "ffprobe","-v","error","-count_frames","-show_streams","-show_format","-of","json",str(f)
    ],timeout=20))
    streams=probe["streams"]
    assert len(streams)==1 and streams[0]["codec_type"]=="video" and streams[0]["codec_name"]=="h264"
    assert (streams[0]["width"],streams[0]["height"],streams[0]["avg_frame_rate"],
            int(streams[0]["nb_read_frames"]))==(W,H,"24/1",N)
    assert abs(float(probe["format"]["duration"])-1)<1e-4
    raw=subprocess.check_output(["ffmpeg","-v","error","-i",str(f),"-pix_fmt","rgb24","-f","rawvideo","-"],timeout=20)
    assert len(raw)==W*H*3*N
    return np.frombuffer(raw,np.uint8).reshape((N,H,W,3)).astype(np.int16)

def run(exe,report_dir):
    with tempfile.TemporaryDirectory(prefix="motion-effects-smoke-") as work:
        root=Path(work)
        w=Wire(exe,root,"legacy")
        w.initialize()
        try:
            schema={t["name"]:t for t in w.request("tools/list")["result"]["tools"]}
            for tool in ("validate_tween_plan","render_tween"):
                props=schema[tool]["inputSchema"]["properties"]["plan"]["properties"]["layers"]["items"]["properties"]
                assert props["clip_rect"]["additionalProperties"] is False
                assert props["glow"]["additionalProperties"] is False
                assert props["glow"]["properties"]["radius"]["maximum"]==96
            print("PASS both actual tool schemas advertise strict optional effects")

            # 1. Rotated rounded rect traverses a fixed aperture. All 24 frames.
            clipped=plan(layer(width=60,height=40,radius=8,x0=0,x1=178,y0=70,y1=78,
                               rotation_from_deg=0,rotation_to_deg=45,
                               clip_rect={"x":64,"y":50,"width":92,"height":92}))
            v=call(w,"validate_tween_plan",{"plan":clipped})
            assert v["shape_effects"]["clipped_layers"]==1
            r=call(w,"render_tween",{"plan":clipped,"output":"clip.mp4"})
            assert r["render"]["frames"]==N
            a=decode(root,"clip.mp4")
            ys,xs=np.ogrid[:H,:W]
            # Away from the boundary where lossy 4:2:0 and codec ringing can occur.
            outside=(xs<60)|(xs>=160)|(ys<46)|(ys>=146)
            outside_err=np.abs(a[:,outside]-BG)
            assert np.quantile(outside_err,.999)<=8 and outside_err.mean()<1.5
            assert np.max(a[0])-BG<=3, np.max(a[0])
            assert np.min(a[12,96,119])-BG>150, a[12,96,119]
            assert np.max(a[23])-BG<=10, np.max(a[23])
            clip_stats={"outside_error_mean":float(outside_err.mean()),
                        "outside_error_p999":float(np.quantile(outside_err,.999)),
                        "outside_error_max":int(outside_err.max()),
                        "first_max_rgb":int(a[0].max()),"middle_center_rgb":a[12,96,119].tolist(),
                        "last_max_rgb":int(a[23].max())}
            print("PASS clip 24/24 real frames",clip_stats)

            # 2. Circle on a dark neutral background. A colored halo's independent
            #    Euclidean screen-pixel oracle on a horizontal center line.
            glow={"color":"#f48020","radius":36,"opacity":0.8}
            circle=plan(layer("circle",glow=glow))
            v=call(w,"validate_tween_plan",{"plan":circle})
            assert v["shape_effects"]["glow_layers"]==1
            call(w,"render_tween",{"plan":circle,"output":"glow.mp4"})
            a=decode(root,"glow.mp4")
            errors=[]
            rgb_samples=[]
            for n in range(N):
                assert np.max(np.abs(a[n,96,128]-208))<=5
                values=[]
                for x in (157,162,169,177,184,190,195):
                    # center=(128,96), shape radius=25; deprojected distance in canvas px
                    d=math.hypot(x+.5-128,.5)-25
                    k=.8*max(0.,1-d/36)**2
                    pred=np.array([BG,BG,BG])*(1-k)+np.array([244,128,32])*k
                    observed=a[n,96,x]
                    e=int(np.max(np.abs(observed-np.rint(pred))))
                    assert e<=12,(n,x,d,pred,observed)
                    errors.append(e)
                    values.append(observed[0])
                    if n==0:rgb_samples.append({"x":x,"distance":round(d,3),
                                               "expected":np.rint(pred).astype(int).tolist(),
                                               "decoded":observed.tolist(),"max_error":e})
                assert values[0]>values[1]>values[2]>values[3]>values[4]
                assert np.max(np.abs(a[n,96,197]-BG))<=4
            print("PASS independent circle halo",len(errors),"RGB probes; max error",max(errors))

            # 3. Alpha-faded layer: halo opacity scales with layer, fill center is not tinted.
            faded=edit(edit(circle,"opacity_from",0),"opacity_to",1)
            call(w,"render_tween",{"plan":faded,"output":"fade.mp4"})
            fade=decode(root,"fade.mp4")
            assert np.max(np.abs(fade[0]-BG))<=4
            for n in (6,12,18,23):
                alpha=n/N
                expected=BG+(208-BG)*alpha
                assert np.max(np.abs(fade[n,96,128]-round(expected)))<=6
                d=math.hypot(162+.5-128,.5)-25
                k=.8*max(0,1-d/36)**2*alpha
                pred=np.array([BG]*3)*(1-k)+np.array([244,128,32])*k
                assert np.max(np.abs(fade[n,96,162]-pred))<=12
            print("PASS layer-opacity multiplier and unchanged fill interior")

            # 4. Aperture intersects both fill and the outer halo.
            both=plan(layer("circle",x0=55,x1=55,y0=71,y1=71,
                        glow=glow,clip_rect={"x":90,"y":64,"width":68,"height":59}))
            call(w,"render_tween",{"plan":both,"output":"mask-glow.mp4"})
            a=decode(root,"mask-glow.mp4")
            for n in range(N):
                assert np.max(np.abs(a[n,96,80]-BG))<=5, a[n,96,80]
                assert np.max(np.abs(a[n,96,95]-208))<=6, a[n,96,95]
                assert int(a[n,118,102,0])>BG+35, a[n,118,102]
                assert np.max(np.abs(a[n,138,102]-BG))<=5,a[n,138,102]
                assert np.max(np.abs(a[n,96,164]-BG))<=5,a[n,96,164]
            outside=(xs<86)|(xs>=162)|(ys<60)|(ys>=127)
            outside_err2=np.abs(a[:,outside]-BG)
            assert np.quantile(outside_err2,.999)<=8 and outside_err2.mean()<1.5
            print("PASS both fill and halo clipped 24/24 real frames; p999 outside error",
                  float(np.quantile(outside_err2,.999)))

            # 5. Zero glow opacity remains exactly the no-glow baseline after decode.
            legacy=plan(layer("circle"))
            zero=edit(legacy,"glow",{"color":"#f48020","radius":96,"opacity":0})
            call(w,"render_tween",{"plan":legacy,"output":"legacy.mp4"})
            call(w,"render_tween",{"plan":zero,"output":"zero.mp4"})
            assert np.array_equal(decode(root,"legacy.mp4"),decode(root,"zero.mp4"))
            print("PASS 24/24 no-glow vs zero-opacity decoded pixel-identical frames")

            # 6. Strict nested fields, type and bounds rejection; parser does not run FFmpeg.
            invalid=[]
            clips=[None,{"x":0,"y":0,"width":0,"height":1},{"x":255,"y":0,"width":5,"height":1},
                   {"x":0,"y":191,"width":1,"height":12},{"x":-1,"y":0,"width":1,"height":1},
                   {"x":0.5,"y":0,"width":1,"height":1},{"x":0,"y":0,"width":1,"height":1,"other":"x"},
                   {"x":0,"y":0,"width":1}]
            invalid.extend(edit(legacy,"clip_rect",x) for x in clips)
            glows=[None,{"color":"#ffffff","radius":0,"opacity":1},{"color":"#ffffff","radius":100,"opacity":1},
                   {"color":"white","radius":8,"opacity":1},{"color":"#ffffff","radius":8,"opacity":1.1},
                   {"color":"#ffffff","radius":8,"opacity":-.1},{"color":"#ffffff","radius":8},
                   {"color":"#ffffff","radius":8,"opacity":1,"blend":"x"},
                   {"color":"#ffffff","radius":"8","opacity":1}]
            invalid.extend(edit(legacy,"glow",x) for x in glows)
            invalid.append(edit(legacy,"unknown_effect",1))
            for bad in invalid:
                call(w,"validate_tween_plan",{"plan":bad},error=True)
                call(w,"render_tween",{"plan":bad,"output":"forbidden.mp4"},error=True)
                assert not (root/"forbidden.mp4").exists()
            budget=plan(layer(width=780,height=660,x0=0,x1=0,y0=0,y1=0),
                        width=1000,height=800,fps=30,duration_ms=10000)
            call(w,"validate_tween_plan",{"plan":budget})
            enlarged=edit(budget,"glow",{"color":"#ffffff","radius":96,"opacity":1})
            call(w,"validate_tween_plan",{"plan":enlarged},error=True)
            small=edit(enlarged,"clip_rect",{"x":0,"y":0,"width":90,"height":90})
            call(w,"validate_tween_plan",{"plan":small})
            existing=root/"glow.mp4"
            oldhash=hashlib.sha256(existing.read_bytes()).hexdigest()
            call(w,"render_tween",{"plan":circle,"output":"glow.mp4"},error=True)
            assert hashlib.sha256(existing.read_bytes()).hexdigest()==oldhash
            print("PASS",len(invalid),"invalid inputs rejected by both tools; expanded budget, aperture budget reduction, no overwrite")
            result={"decoded_frames":{"clip":N,"glow":N,"opacity":N,"clip_and_glow":N,
                         "legacy":N,"zero_glow":N},"clip_stats":clip_stats,"independent_halo_rgb_checks":len(errors),
                         "halo_max_channel_error":max(errors),"halo_centerline_examples":rgb_samples,
                         "glow_clip_outside_error_p999":float(np.quantile(outside_err2,.999)),
                         "rejected_invalid_plan_count":len(invalid),"all_checks_passed":True}
            if report_dir:
                report_dir.mkdir(parents=True,exist_ok=True)
                (report_dir/"effects-checks.json").write_text(json.dumps(result,indent=2)+"\n")
                # Save only original generated media as QA fixtures, not any user reference.
                for fp in sorted(root.glob("*.mp4")):
                    (report_dir/fp.name).write_bytes(fp.read_bytes())
        finally:
            w.close()

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("binary",type=Path)
    p.add_argument("--report-dir",type=Path)
    a=p.parse_args()
    run(a.binary.resolve(),a.report_dir)
