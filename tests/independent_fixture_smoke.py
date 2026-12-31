#!/usr/bin/env python3
"""Independent source fixture QA. Test-only Python/Pillow/NumPy; no downloads."""
import argparse, base64, hashlib, io, json, math, shutil, subprocess, tempfile, time
from pathlib import Path
from PIL import Image, ImageDraw
import numpy as np
from protocol_smoke import Wire

def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def verified_copy(source, root, names):
    manifest = dict((name.strip(), sha) for sha,name in
                    (line.split(None, 1) for line in (source/"SHA256SUMS").read_text().splitlines()))
    for name in names:
        p = source/name
        assert digest(p) == manifest[name], f"fixture hash mismatch: {name}"
        shutil.copyfile(p, root/p.name)

def call(w,name,args,error=False):
    r=w.request("tools/call",{"name":name,"arguments":args})
    if error:
        assert r.get("result",{}).get("isError") or "error" in r,r
        return None
    assert "result" in r and not r["result"].get("isError"),r
    return r["result"]["content"]

def result(w,name,args):
    b=call(w,name,args)
    assert len(b)==1 and b[0]["type"]=="text",b
    return json.loads(b[0]["text"])

def frames(w,name,times,size=320):
    b=call(w,"frame_samples",{"path":name,"times_ms":times,"max_size":size})
    assert len(b)==2*len(times)
    for i, t in enumerate(times):
        assert b[2*i]["type"]=="text" and b[2*i+1]["type"]=="image"
        meta=json.loads(b[2*i]["text"]); assert meta["requested_ms"]==t
        assert b[2*i+1]["mimeType"]=="image/png"
        im=Image.open(io.BytesIO(base64.b64decode(b[2*i+1]["data"],validate=True)))
        assert im.format=="PNG" and im.size==(meta["width"],meta["height"])
        yield meta,im.convert("RGB")

def check_tween(w,truth):
    rows=truth["tween"]["frames"]
    started=time.perf_counter()
    for i in range(0,len(rows),6):
        group=rows[i:i+6]
        times=[round(x["timestamp_us"]/1000) for x in group]
        for (m,im),x in zip(frames(w,"tween-sync.mkv",times),group):
            pts=round(m["source_pts_seconds"]*1_000_000)
            assert abs(pts-x["timestamp_us"])<=500,(x,m)
            assert im.size==(320,180)
            cx=x["cx"]; expected=Image.new("RGB",(320,180),(70,70,70) if x["flash"] else (18,23,36))
            ImageDraw.Draw(expected).rectangle((cx-10,80,cx+10,100),fill=(240,210,40))
            assert im.tobytes()==expected.tobytes(),f"pixel mismatch frame {x['frame']}"
    elapsed=time.perf_counter()-started
    print(f"PASS tween {len(rows)}/{len(rows)} exact RGB PNG pixel matrices; PTS <=500us from truth; planned hold/flash preserved; sample path {elapsed:.3f}s")
    return elapsed

def check_windows(w,truth,baseline):
    rows=truth['tween']['frames']; started=time.perf_counter()
    for i in range(0,len(rows),12):
        g=rows[i:i+12];start=round(g[0]['timestamp_us']/1000)
        blocks=call(w,'frame_window',{'path':'tween-sync.mkv','start_ms':start,'frame_count':len(g),'max_size':320})
        head=json.loads(blocks[0]['text']);assert head['decoded_frames']==len(g) and head['fps_resampling'] is False
        for j,x in enumerate(g):
            m=json.loads(blocks[1+j*2]['text']);im=Image.open(io.BytesIO(base64.b64decode(blocks[2+j*2]['data'],validate=True))).convert('RGB')
            assert abs(round(m['source_pts_seconds']*1e6)-x['timestamp_us'])<=500,(i,j,m,x)
            expected=Image.new('RGB',(320,180),(70,70,70) if x['flash'] else (18,23,36));cx=x['cx'];ImageDraw.Draw(expected).rectangle((cx-10,80,cx+10,100),fill=(240,210,40))
            assert im.tobytes()==expected.tobytes(),(i,j)
    elapsed=time.perf_counter()-started
    b=call(w,'frame_window',{'path':'vfr.mkv','start_ms':0,'frame_count':12});assert json.loads(b[0]['text'])['decoded_frames']==6
    assert [round(json.loads(b[1+j*2]['text'])['source_pts_seconds']*1e6) for j in range(6)]==truth['vfr']['pts_us']
    b=call(w,'frame_window',{'path':'vfr.mkv','start_ms':41,'frame_count':3});assert [round(json.loads(b[1+j*2]['text'])['source_pts_seconds']*1e6) for j in range(3)]==truth['vfr']['pts_us'][2:5]
    call(w,'frame_window',{'path':'vfr.mkv','start_ms':0,'frame_count':13},True)
    print(f'PASS frame_window 96/96 RGB + PTS; VFR 6/6 and off-grid 3/3, short EOF and over-limit; sample={baseline:.3f}s sequence={elapsed:.3f}s speedup={baseline/elapsed:.2f}x (this fixture, one run, end-to-end including oracle)')

def check_vfr(w,truth):
    pts=truth["vfr"]["pts_us"]
    outputs=list(frames(w,"vfr.mkv",[t//1000 for t in pts]))
    for i,(m,im) in enumerate(outputs):
        assert round(m["source_pts_seconds"]*1e6)==pts[i]
        j=min(i,4); assert im.getpixel((0,0))==(30+28*j,70+10*j,120)
    assert outputs[4][1].tobytes()==outputs[5][1].tobytes()
    # Requested non-grid times should expose actual PTS of decoded frame.
    for (m,im),expect in zip(frames(w,"vfr.mkv",[1,41,161,241,481]),pts[1:]):
        assert round(m["source_pts_seconds"]*1e6)==expect,(m,expect)
    assert result(w,"audio_metrics",{"path":"vfr.mkv","start_ms":0,"duration_ms":200})=={"audio_present":False,"measurements":[]}
    print("PASS VFR 6/6 exact irregular PTS, 5/5 off-grid actual next PTS, marker corners and duplicate final frame, no-audio negative")

def check_audio(w,root):
    r=result(w,"audio_metrics",{"path":"tween-sync.mkv","start_ms":0,"duration_ms":4000})
    assert r["audio_present"] and r["sample_rate"]==8000 and r["window_ms"]==100
    assert len(r["windows"])==40
    assert [x["grid_ms"] for x in r["windows"] if not x["silence_candidate"]]==[500,1000,3000]
    # Recompute actual downsampled signal using ffmpeg, then independent numeric math.
    pcm=subprocess.check_output(["ffmpeg","-v","error","-i",str(root/"tween-sync.mkv"),
                                 "-map","0:a:0","-ac","1","-ar","8000","-f","s16le","pipe:1"],timeout=20)
    s=np.frombuffer(pcm,dtype="<i2").astype(np.float64)/32768
    assert len(s)==32000
    for i,x in enumerate(r["windows"]):
        a=s[i*800:(i+1)*800]; rms=float(np.sqrt((a*a).mean())); peak=float(np.abs(a).max())
        assert x["grid_ms"]==i*100 and x["silence_candidate"]==(rms<.00316227766)
        for field,y in [("rms_dbfs",rms),("peak_dbfs",peak)]:
            if y: assert abs(x[field]-20*math.log10(y))<0.00006,(field,i,x[field],y)
            else: assert x[field] is None
    print("PASS audio 40/40 windows, 80/80 numerical RMS/peak assertions, 3/3 expected non-silence candidates")
    motion=result(w,'motion_metrics',{'path':'tween-sync.mkv','start_ms':0,'duration_ms':4000,'sample_hz':24})
    assert motion['sample_count']==96
    assert [f['grid_ms'] for f in motion['frames'] if f['candidate_flash_one_sample']]==[500.0]
    assert motion['frames'][13]['candidate_flash_return'] and not motion['frames'][13]['candidate_cut']
    assert any(f['candidate_local_motion'] for f in motion['frames'])
    detail=call(w,'frame_detail',{'path':'tween-sync.mkv','time_ms':1500,'max_size':1920})
    assert json.loads(detail[0]['text'])['source_pts_ticks']==1500
    assert Image.open(io.BytesIO(base64.b64decode(detail[1]['data']))).size==(320,180)
    print('PASS 96-grid local motion, exact synthetic one-grid flash/return, high-resolution single-frame no upscale + source ticks')


def check_reference(w,root):
    for name in ("tween-sync.mkv","vfr.mkv","original-cut-fixture.mp4"):
        r=result(w,"fingerprint_video",{"path":name});assert r["sha256"]==digest(root/name)
    args={"index":"observation.json","query":"transition","source_video":"original-cut-fixture.mp4"}
    r=result(w,"reference_search",args)
    assert r["source_sha_verified"] is True and len(r["observations"])==2 and "UNTRUSTED" in r["note"],r
    r=result(w,"reference_search",{k:v for k,v in args.items() if k!="source_video"})
    assert r["source_sha_verified"] is False
    call(w,"reference_search",dict(args,source_video="vfr.mkv"),True)
    p=root/"observation.json"; original=json.loads(p.read_text())
    for problem in ("duplicate", "missing", "unknown", "bad_digest", "evidence"):
        v=json.loads(json.dumps(original))
        if problem=="duplicate": v["observations"].append(v["observations"][0])
        if problem=="missing": del v["source"]["review_status"]
        if problem=="unknown": v["observations"][0]["unexpected"]=True
        if problem=="bad_digest": v["source"]["sha256"]="0"*64
        if problem=="evidence": v["observations"][0]["evidence"]=[]
        (root/"bad.json").write_text(json.dumps(v))
        call(w,"reference_search",dict(args,index="bad.json"),True)
    print("PASS fingerprint 3/3; genuine Vasilisa observation schema + source SHA, unverified status, wrong source rejected, 5 invalid schema cases rejected")

def check_transform(w,root):
    p={"width":320,"height":180,"fps":24,"duration_ms":1000,"background":"#000000",
       "layers":[{"kind":"rect","color":"#FFFFFF","width":40,"height":20,
                  "x0":140,"x1":140,"y0":80,"y1":80,"start_ms":0,"end_ms":1000,
                  "easing":"linear","scale_from":1,"scale_to":2,
                  "rotation_from_deg":0,"rotation_to_deg":90}]}
    result(w,"validate_tween_plan",{"plan":p})
    result(w,"render_tween",{"plan":p,"output":"transform.mp4"})
    raw=subprocess.check_output(["ffmpeg","-v","error","-i",str(root/"transform.mp4"),
                                 "-map","0:v:0","-f","rawvideo","-pix_fmt","rgb24","pipe:1"],timeout=30)
    a=np.frombuffer(raw,dtype=np.uint8).reshape((-1,180,320,3))
    assert len(a)==24
    for i,f in enumerate(a):
        y,x=np.where((f[:,:,0]>128)&(f[:,:,1]>128)&(f[:,:,2]>128))
        t=i/24; s=1+t; rot=t*math.pi/2
        expected_w=s*(40*abs(math.cos(rot))+20*abs(math.sin(rot)))
        expected_h=s*(40*abs(math.sin(rot))+20*abs(math.cos(rot)))
        actual_w=x.max()-x.min()+1;actual_h=y.max()-y.min()+1
        assert abs(actual_w-expected_w)<=3 and abs(actual_h-expected_h)<=3,(i,actual_w,actual_h,expected_w,expected_h)
        assert abs(x.mean()-159.5)<=.6 and abs(y.mean()-89.5)<=.6,(i,x.mean(),y.mean())
    call(w,"render_tween",{"plan":p,"output":"transform.mp4"},True)
    print("PASS transform 24/24 real decoded frames: scale/rotation bounding boxes and fixed center, <=3px bbox tolerance; no overwrite")

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("binary",type=Path)
    parser.add_argument("--oracle",type=Path,required=True)
    parser.add_argument("--skill",type=Path,required=True)
    args=parser.parse_args()
    exe=args.binary.resolve();print("Binary SHA256",digest(exe))
    with tempfile.TemporaryDirectory(prefix="motion-independent-") as d:
        root=Path(d)
        verified_copy(args.oracle,root,["truth.json","tween-sync.mkv","vfr.mkv"])
        verified_copy(args.skill,root,["qa/observation.json","qa/original-cut-fixture.mp4"])
        truth=json.loads((root/"truth.json").read_text())
        w=Wire(exe,root,"legacy")
        try:
            w.initialize()
            assert len(w.request("tools/list",{})["result"]["tools"])==23
            baseline=check_tween(w,truth);check_windows(w,truth,baseline);check_vfr(w,truth);check_audio(w,root)
            check_reference(w,root);check_transform(w,root)
        finally:
            w.close()
if __name__=="__main__":main()
