#!/usr/bin/env python3
"""Actual MCP visual QA positive/negative fixtures; no downloaded media, no user files."""
import hashlib,json, pathlib, queue, struct, subprocess, sys, tempfile,threading,zlib
BINARY=pathlib.Path(sys.argv[1]).resolve();W=H=256;N=W*H
def rgb(color):return bytearray(bytes(color)*N)
def paint(frame,x,y,w,h,color,channels=3):
    for yy in range(y,y+h):
        off=(yy*W+x)*channels;frame[off:off+w*channels]=bytes(color)*w
def png(path,raw,channels=3):
    def chunk(t,data):return struct.pack(">I",len(data))+t+data+struct.pack(">I",zlib.crc32(t+data)&0xffffffff)
    rows=b"".join(b"\0"+raw[y*W*channels:(y+1)*W*channels] for y in range(H))
    path.write_bytes(b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">IIBBBBB",W,H,8,2 if channels==3 else 6,0,0,0))+chunk(b"IDAT",zlib.compress(rows))+chunk(b"IEND",b""))
def video(path,frames,fps=60):
    subprocess.run(["ffmpeg","-v","error","-nostdin","-threads","1","-f","rawvideo","-pix_fmt","rgb24","-s",f"{W}x{H}","-r",str(fps),"-i","pipe:0","-c:v","libx264rgb","-crf","0","-threads","1","-an",str(path)],input=b"".join(frames),check=True)
with tempfile.TemporaryDirectory(prefix="visual-qa-fixtures-") as directory:
    root=pathlib.Path(directory)
    g=rgb((0,0,0));paint(g,50,45,120,56,(255,255,255));paint(g,82,130,52,36,(100,140,200));png(root/"good.png",g)
    b=rgb((32,32,32));paint(b,0,50,70,50,(80,80,80));paint(b,95,115,100,70,(38,38,38));png(root/"bad.png",b)
    a=bytearray(bytes((0,255,0,0))*N);paint(a,0,75,60,55,(230,30,30,255),4);png(root/"alpha.png",a,4)
    c=rgb((30,30,30))
    for yy in range(H):
        for xx in range(W):
            i=(yy*W+xx)*3;c[i:i+3]=bytes((100 if xx%2 else 240,220 if yy%2 else 20,(xx*19+yy*37)%256))
    png(root/"complex.png",c)
    (root/"badfile.png").write_bytes(b"not png")
    (root/"link.png").symlink_to(root/"good.png")
    def move(xs):
        out=[]
        for x in xs:
            f=rgb((15,15,15));paint(f,x,95,40,40,(200,200,200));out.append(f)
        return out
    video(root/"smooth.mp4",move(range(30,54)),30)
    video(root/"hold.mp4",move([80]*12))
    video(root/"jitter.mp4",move([80,84]*6))
    video(root/"flash.mp4",[rgb((i%2*255,)*3) for i in range(10)])
    p=subprocess.Popen([str(BINARY),"--root",str(root)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
    q=queue.Queue()
    def reader():
        for line in p.stdout:
            try:q.put(json.loads(line))
            except Exception as e:q.put(e)
        q.put(None)
    threading.Thread(target=reader,daemon=True).start()
    n=0;cases=0
    def send(v):p.stdin.write(json.dumps(v)+"\n");p.stdin.flush()
    def req(method,params=None):
        global n;n+=1;send(dict(jsonrpc="2.0",id=n,method=method,params=params or {}))
        while True:
            x=q.get(timeout=130);assert x is not None and not isinstance(x,Exception),x
            if x.get("id")==n:return x
    def call(args,ok=True):
        global cases;cases+=1;r=req("tools/call",{"name":"visual_quality","arguments":args})
        bad="error" in r or r.get("result",{}).get("isError",False)
        if ok:assert not bad,r;return json.loads(r["result"]["content"][0]["text"])
        assert bad,r;print("expected rejection:",r.get("result",r.get("error")))
    def region(name,box,role,safe=True,exclusive=True):
        return dict(id=name,role=role,rect=box,safe_required=safe,exclusive=exclusive)
    def contrast(fg,bg,minimum=4.5):
        return {"id":"text_fg_bg","foreground":fg,"background":bg,"minimum_ratio":minimum}
    def kinds(v):return {x["kind"] for x in v["declared_geometry"]["findings"]}
    try:
        assert "result" in req("initialize",{"protocolVersion":"2025-11-25","capabilities":{},"clientInfo":{"name":"quality_fixture","version":"1"}})
        send({"jsonrpc":"2.0","method":"notifications/initialized"})
        assert any(t["name"]=="visual_quality" for t in req("tools/list")["result"]["tools"])
        good=call({"path":"good.png","regions":[region("primary",[.19,.17,.67,.40],"primary"),region("secondary",[.32,.50,.53,.66],"secondary")],
            "hierarchy_pairs":[dict(primary_id="primary",secondary_id="secondary",minimum_area_ratio=2)],"contrast_pairs":[contrast([.4,.25],[.8,.8])]})
        assert not kinds(good),good
        ag=good["automatic_foreground_geometry"];assert ag["eligible_frames"]==1 and ag["candidate_edge_contact_frames"]==0 and ag["candidate_safe_margin_frames"]==0,ag
        v=good["sampled_contrast"][0];assert v["worst"]["contrast_ratio"]==21 and v["below_threshold_frames"]==0,v
        assert good["temporal"]["status"]=="abstained_no_temporal_sequence"
        print("positive layout / contrast:",ag["status"],v["worst"]["contrast_ratio"])
        bad=call({"path":"bad.png","regions":[region("primary",[-.05,.10,.25,.35],"text"),region("secondary",[.1,.12,.8,.65],"overlay")],
             "hierarchy_pairs":[dict(primary_id="primary",secondary_id="secondary",minimum_area_ratio=1.5)],"contrast_pairs":[contrast([.45,.5],[.85,.85])]})
        assert {"declared_region_clipped","declared_safe_margin_violation","declared_exclusive_overlap","declared_hierarchy_area_rule_not_met"}<=kinds(bad),bad
        ab=bad["automatic_foreground_geometry"];assert ab["candidate_edge_contact_frames"]==1 and ab["candidate_safe_margin_frames"]==1,ab
        cb=bad["sampled_contrast"][0];assert cb["below_threshold_frames"]==1 and cb["worst"]["contrast_ratio"]<1.3,cb
        print("negative layout:",sorted(kinds(bad)),"contrast ratio",cb["worst"]["contrast_ratio"])
        alpha=call({"path":"alpha.png","contrast_pairs":[contrast([.1,.35],[.8,.8])]})
        assert alpha["automatic_foreground_geometry"]["worst_example"]["method"]=="sampled_alpha"
        assert alpha["automatic_foreground_geometry"]["candidate_edge_contact_frames"]==1
        assert alpha["sampled_contrast"][0]["eligible_frames"]==0
        complex=call({"path":"complex.png","contrast_pairs":[contrast([.3,.3],[.7,.7])]})
        assert complex["automatic_foreground_geometry"]["eligible_frames"]==0
        assert complex["sampled_contrast"][0]["eligible_frames"]==0
        print("transparent and cluttered evidence abstains correctly")
        smooth=call({"path":"smooth.mp4","start_ms":100,"frame_count":12})
        assert smooth["decoded_frame_count"]==12 and abs(smooth["source_pts_first"]["source_pts_seconds"]-.1)<1e-8,smooth
        t=smooth["temporal"];assert t["broad_flash_candidates"]==t["short_cycle_centroid_jitter_runs"]==t["exact_duplicate_adjacent_transitions"]==0,t
        hold=call({"path":"hold.mp4","frame_count":12})["temporal"];assert hold["exact_duplicate_adjacent_transitions"]==11 and len(hold["duplicate_runs"])==1 and hold["short_cycle_centroid_jitter_runs"]==0,hold
        jitter=call({"path":"jitter.mp4","frame_count":12})["temporal"];assert jitter["short_cycle_centroid_jitter_runs"]>=1 and jitter["broad_flash_candidates"]==0,jitter
        flash=call({"path":"flash.mp4","frame_count":10})["temporal"];assert flash["broad_flash_candidates"]==8 and flash["max_return_candidates_in_any_1s"]>=8,flash
        print("real video:",{"smooth":t["short_cycle_centroid_jitter_runs"],"hold_duplicates":hold["exact_duplicate_adjacent_transitions"],"jitter_runs":jitter["short_cycle_centroid_jitter_runs"],"flash_returns":flash["broad_flash_candidates"]})
        for args in [
            {"path":"../good.png"},{"path":"link.png"},{"path":"badfile.png"},
            {"path":"good.png","frame_count":1},{"path":"smooth.mp4","frame_count":121},
            {"path":"good.png","safe_area":[.9,.05,.1,.95]},
            {"path":"good.png","regions":[region("same",[0,0,.1,.1],"text"),region("same",[.2,.2,.3,.3],"text")]},
            {"path":"good.png","hierarchy_pairs":[dict(primary_id="missing",secondary_id="none",minimum_area_ratio=1)]},
            {"path":"good.png","contrast_pairs":[contrast([.1,.1],[.1,.1])]},
            {"path":"good.png","unknown":123},
        ]:call(args,False)
        print(f"PASS: {cases} actual MCP calls; positive/negative sampled design constraints, alpha/complex abstention, 4 actual video scenarios, exact PTS, invalids")
    finally:
        p.stdin.close();assert p.wait(timeout=10)==0
