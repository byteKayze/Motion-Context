#!/usr/bin/env python3
"""Actual MCP stdio regression: generated nonmusical RGBA film tile, native H264."""
import copy, hashlib, json, math, os, pathlib, queue, struct, subprocess, sys, tempfile, threading, zlib
BINARY=pathlib.Path(sys.argv[1]).resolve()
with tempfile.TemporaryDirectory(prefix="ribbon-mcp-smoke-") as directory:
    root=pathlib.Path(directory)
    W=H=256; FPS=12
    COLORS=[(230,40,40),(35,90,220),(220,160,40),(160,45,190)]
    def chunk(t,data): return struct.pack(">I",len(data))+t+data+struct.pack(">I",zlib.crc32(t+data)&0xffffffff)
    rows=[]
    for y in range(40):
        row=bytearray([0])
        for x in range(32):
            if (3<=x<=7 or 24<=x<=28) and (5<=y<=13 or 25<=y<=33):
                rgba=(0,255,0,0) # hidden RGB must not make green fringes
            elif 10<=x<=21:
                rgba=(*COLORS[y//10],255)
            else: rgba=(190,115,60,255)
            row.extend(rgba)
        rows.append(row)
    png=b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">IIBBBBB",32,40,8,6,0,0,0))+chunk(b"IDAT",zlib.compress(b"".join(rows)))+chunk(b"IEND",b"")
    (root/"tile.png").write_bytes(png)
    p=subprocess.Popen([str(BINARY),"--root",str(root)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
    inbox=queue.Queue()
    def reader():
        for line in p.stdout:
            try:inbox.put(json.loads(line))
            except Exception as e:inbox.put(e)
        inbox.put(None)
    threading.Thread(target=reader,daemon=True).start()
    req_id=0; cases=0
    def send(v):p.stdin.write(json.dumps(v)+"\n");p.stdin.flush()
    def req(method,params=None):
        global req_id
        req_id+=1;send(dict(jsonrpc="2.0",id=req_id,method=method,params=params or {}))
        while True:
            x=inbox.get(timeout=130)
            assert x is not None and not isinstance(x,Exception),x
            if x.get("id")==req_id:return x
    def call(tool,arguments,expect=True):
        global cases
        r=req("tools/call",{"name":tool,"arguments":arguments});cases+=1
        bad="error" in r or r.get("result",{}).get("isError",False)
        if expect:
            assert not bad,(tool,r)
            return json.loads(r["result"]["content"][0]["text"])
        assert bad,(tool,r)
        print("rejected",tool, str(r.get("result",r.get("error")))[:160])
    def decode(name):
        data=subprocess.check_output(["ffmpeg","-v","error","-nostdin","-i",str(root/name),"-map","0:v:0","-pix_fmt","rgb24","-f","rawvideo","pipe:1"])
        assert len(data)==FPS*W*H*3,(name,len(data))
        return data
    def px(data,f,x,y):
        i=((f*H+y)*W+x)*3;return tuple(data[i:i+3])
    def check_color(got,wanted,tol=55):
        assert max(abs(a-b) for a,b in zip(got,wanted))<=tol,(got,wanted)
    def render(plan,name):
        val=call("validate_tween_plan",{"plan":plan})
        r=call("render_tween",{"plan":plan,"output":name})
        assert (root/name).is_file()
        return val,r,decode(name)
    def plan(two=False):
        ribbon={"image_path":"tile.png","insert_before_layer":0,"center_x":125,"center_y":75,
                "radius_px":50,"start_deg":-90,"sweep_deg":90,"lead_in_px":50,"lead_out_px":50,
                "strip_width_px":20,"tile_length_px":40,"opacity":1,
                "phase_keyframes":[{"time_ms":0,"phase_px":0,"easing":"linear"},{"time_ms":1000,"phase_px":40,"easing":"linear"}]}
        if two:ribbon.update(middle_tangent_px=70,second_sweep_deg=90)
        return {"width":W,"height":H,"fps":FPS,"duration_ms":1000,"background":"#101827","layers":[],"ribbon_layers":[ribbon]}
    def points(two):
        out=[(75+x,25) for x in range(1,51)]
        out += [(125+50*math.cos(-math.pi/2+i/50),75+50*math.sin(-math.pi/2+i/50)) for i in range(1,79)]
        if two:
            out += [(175,75+i) for i in range(1,71)]
            out += [(125+50*math.cos(i/50),145+50*math.sin(i/50)) for i in range(1,79)]
            out += [(125-i,195) for i in range(1,50)]
        else: out += [(175,75+i) for i in range(1,50)]
        return out
    def check_ribbon(data,two):
        count=0
        for f in range(FPS):
            for x,y in points(two):
                rgb=px(data,f,int(x),int(y))
                assert max(rgb)>85,(f,x,y,rgb,"centerline gap")
                count+=1
        # Horizontal tangent, exact phase drift along arc-length. x=90.5 -> s=15.5.
        for f,wanted in [(0,COLORS[1]),(3,COLORS[0]),(6,COLORS[3]),(9,COLORS[2])]:
            check_color(px(data,f,90,25),wanted,tol=65)
        # Native decoded centerline phase across arc changes; no frozen geometry.
        frame_size=W*H*3
        assert hashlib.sha256(data[:frame_size]).digest()!=hashlib.sha256(data[3*frame_size:4*frame_size]).digest()
        # Transparent hole center on top lead. Start frame: u≈8 and across-width x≈5.
        hole=px(data,0,83,18)
        check_color(hole,(16,24,39),tol=60)
        assert hole[1]<110,("hidden green contamination",hole)
        return count
    try:
        init=req("initialize",{"protocolVersion":"2025-11-25","capabilities":{},"clientInfo":{"name":"ribbon_smoke","version":"1"}})
        assert "result" in init
        send(dict(jsonrpc="2.0",method="notifications/initialized"))
        listed=req("tools/list")["result"]["tools"]
        assert any(t["name"]=="render_tween" and "ribbon_layers" in t["inputSchema"]["properties"]["plan"]["properties"] for t in listed)
        total_checks=0
        for two,name in [(False,"single.mp4"),(True,"two.mp4")]:
            val,rr,data=render(plan(two),name)
            assert val["ribbon_layers"]==1 and val["frames"]==FPS
            total_checks+=check_ribbon(data,two)
            print(name,"decoded frames",FPS,"centerline sample checks",len(points(two))*FPS)
            digest=hashlib.sha256((root/name).read_bytes()).digest()
            call("render_tween",{"plan":plan(two),"output":name},False)
            assert hashlib.sha256((root/name).read_bytes()).digest()==digest

        old={"width":W,"height":H,"fps":FPS,"duration_ms":1000,"background":"#101827",
             "layers":[{"kind":"rect","color":"#e6a456","width":40,"height":40,"x0":60,"y0":60,"x1":90,"y1":70,"start_ms":0,"end_ms":1000,"easing":"linear"}]}
        a,_,rgb1=render(old,"old.mp4")
        b,_,rgb2=render({**old,"ribbon_layers":[]},"old-empty-ribbons.mp4")
        assert a==b and rgb1==rgb2,("old plan behavior changed",a,b)
        # z-order: the same shape covers a bright red ribbon center at selected point.
        z=plan(True); z["layers"]=[{"kind":"rect","color":"#22ee77","width":18,"height":24,"x0":167,"y0":90,"x1":167,"y1":90,"start_ms":0,"end_ms":1000,"easing":"linear"}]
        _,_,rgb=render(z,"z-order.mp4");check_color(px(rgb,0,175,100),(34,238,119),35)
        def invalid(change):
            q=plan(True);change(q,q["ribbon_layers"][0]);call("validate_tween_plan",{"plan":q},False)
        invalid(lambda p,r:r.update(radius_px=9))
        invalid(lambda p,r:r.update(center_x=1e9))
        invalid(lambda p,r:r.update(insert_before_layer=1))
        invalid(lambda p,r:r.update(second_sweep_deg=92))
        invalid(lambda p,r:r.update(second_sweep_deg=-90))
        invalid(lambda p,r:r.pop("middle_tangent_px"))
        invalid(lambda p,r:r.update(flip_texture_x="true"))
        invalid(lambda p,r:r.update(unknown="x"))
        invalid(lambda p,r:r["phase_keyframes"][1].update(time_ms=0))
        invalid(lambda p,r:r["phase_keyframes"][1].update(time_ms=999))
        invalid(lambda p,r:r.update(tile_length_px=0))
        invalid(lambda p,r:r.update(image_path="../tile.png"))
        (root/"link.png").symlink_to(root/"tile.png")
        invalid(lambda p,r:r.update(image_path="link.png"))
        (root/"invalid.png").write_bytes(b"not PNG")
        invalid(lambda p,r:r.update(image_path="invalid.png"))
        def over(p,r):
            p.update(width=1920,height=1080,fps=30,duration_ms=10000)
            r.update(center_x=960,center_y=540,radius_px=520,strip_width_px=512,sweep_deg=180,lead_in_px=1500,lead_out_px=1500)
            r.pop("middle_tangent_px");r.pop("second_sweep_deg");r["phase_keyframes"][1]["time_ms"]=10000
        invalid(over)
        def raster_over(p,r):
            p.update(width=1280,height=1024,fps=30,duration_ms=10000)
            r.update(center_x=600,center_y=512,radius_px=300,strip_width_px=300,sweep_deg=180,lead_in_px=400,lead_out_px=400)
            r.pop("middle_tangent_px");r.pop("second_sweep_deg");r["phase_keyframes"][1]["time_ms"]=10000
        invalid(raster_over)
        assert not list(root.glob(".motion-tmp-*"))
        print("PASS:",cases,"actual valid/rejected MCP calls;",total_checks,"native decoded centerline checks; old/empty ribbons byte-identical decoded frames; no overwrite")
    finally:
        p.stdin.close()
        if p.wait(timeout=10)!=0:raise RuntimeError("MCP process failed")
