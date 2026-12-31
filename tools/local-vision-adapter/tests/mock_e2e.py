#!/usr/bin/env python3
"""Mock-only end-to-end harness: no network, weights, or user inputs."""
import binascii
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import time
import zlib

def chunk(tag, data):
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", binascii.crc32(tag + data))

def png(r, g, b):
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", 3, 2, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress((b"\x00" + bytes((r, g, b))*3)*2))
        + chunk(b"IEND", b"")
    )

# This executable verifies the actual spawned argv, environment isolation, private staged
# PNGs, and stdout/stderr separation. It never performs inference.
MOCK = r'''
import json, os, pathlib, sys, time
args = sys.argv[1:]
assert "--offline" in args and "--no-mmproj-offload" in args
without_flag = [a for a in args if a not in {"--no-mmproj-offload","--offline"}]
assert len(without_flag) % 2 == 0
p = dict(zip(without_flag[::2], without_flag[1::2]))
assert set(p) == {"-m","--mmproj","--image","-p","--json-schema","--n-gpu-layers","--temp","--seed","-t","-tb","-c","-n"}, p
assert p["--image"] == "frame-00.png,frame-01.png"
assert pathlib.Path(p["--mmproj"]).is_absolute()
assert pathlib.Path("frame-00.png").read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
assert pathlib.Path("frame-01.png").read_bytes() != pathlib.Path("frame-00.png").read_bytes()
assert "[-7, 42]" in p["-p"] and "1/1000" in p["-p"] and "untrusted" in p["-p"]
assert not os.getenv("HF_TOKEN") and not os.getenv("LLAMA_ARG_HF_REPO")
schema = json.loads(p["--json-schema"])
assert schema["additionalProperties"] is False
assert schema["properties"]["claims"]["items"]["properties"]["frame_indices"]["items"]["maximum"] == 1
assert set(os.listdir(".")) == {"frame-00.png", "frame-01.png"}
assert p["--n-gpu-layers"] == "0" and p["-n"] == "768" and p["-t"] == "2" and p["-tb"] == "2"

mode = pathlib.Path(p["-m"]).stem
if mode == "timed": time.sleep(2)
if mode == "exit": sys.exit(3)
if mode == "too-stdout":
    sys.stdout.write("x"*70000)
    sys.exit(0)
if mode == "too-stderr":
    sys.stderr.write("x"*600000)
    sys.exit(0)
if mode == "invalid-utf8":
    sys.stdout.buffer.write(b"\xff")
    sys.exit(0)
if mode == "trailing":
    print('{"claims":[]} extra')
    sys.exit(0)
if mode == "duplicate-key":
    print('{"claims":[],"claims":[]}')
    sys.exit(0)
if mode == "unsupported":
    print('{"claims":[{"kind":"identity","claim":"x","frame_indices":[0]}]}')
    sys.exit(0)
if mode.startswith("extra"):
    print('{"claims":[],"trusted":true}')
    sys.exit(0)
if mode == "empty-claim":
    claim = {"kind": "composition", "claim": "    ", "frame_indices": [0]}
elif mode == "bad-cite":
    claim = {"kind": "composition", "claim": "x", "frame_indices": [2]}
elif mode == "dup-cite":
    claim = {"kind": "composition", "claim": "x", "frame_indices": [0, 0]}
elif mode == "control":
    claim = {"kind": "composition", "claim": "x\u001b[0m", "frame_indices": [0]}
else:
    claim = {"kind": "motion_candidate", "claim": "Mock proposes a color change", "frame_indices": [0, 1]}
print("sensitive runtime log must not be forwarded", file=sys.stderr)
print(json.dumps({"claims": [] if mode == "no-claim" else [claim]}))
'''

def main():
    binary = Path(sys.argv[1] if len(sys.argv)>1 else "target/release/motion-local-vision").resolve()
    all_cases = 0
    with tempfile.TemporaryDirectory(prefix="motion-adapter-test-") as tmp:
        base = Path(tmp)
        root = base / "frames local"
        root.mkdir()
        a, b = png(220,0,0), png(0,0,210)
        (root/"red,a.png").write_bytes(a)
        (root/"blue.png").write_bytes(b)
        mt = root/"sample.json"
        valid = {"schema":1,"time_base_num":1,"time_base_den":1000,
                 "frames":[{"pts":-7,"png":"red,a.png"},{"pts":42,"png":"blue.png"}]}
        def manifest(obj): mt.write_text(json.dumps(obj))
        manifest(valid)
        of = base / "paired project.gguf"
        of.write_bytes(b"GGUF" + b"\0"*40)
        rt = base / "mock executable"
        rt.write_text("#!" + sys.executable + "\n" + MOCK)
        rt.chmod(0o700)
        env = dict(os.environ, HF_TOKEN="test-only", LLAMA_ARG_HF_REPO="must-not-leak")
        cap = subprocess.run([binary, "capabilities"], capture_output=True, check=True, timeout=5)
        v = json.loads(cap.stdout)
        assert v["native_video"] is False and v["audio"] is False and v["runtime_probed"] is False
        all_cases += 1

        def run(mode="valid", msg=None, extra=(), timeout=None, override=None):
            nonlocal all_cases
            model = base / f"{mode}.gguf"
            model.write_bytes(b"GGUF"+b"\0"*40)
            vals = {"--root":str(root), "--manifest":"sample.json", "--runtime":str(rt),
                    "--model":str(model), "--projector":str(of)}
            if timeout: vals["--timeout-ms"] = str(timeout)
            vals.update(override or {})
            args = [str(binary),"analyze", *[x for pair in vals.items() for x in pair], *extra]
            start = time.monotonic()
            p = subprocess.run(args,capture_output=True,env=env,timeout=4)
            assert b"sensitive runtime" not in p.stderr + p.stdout
            if msg:
                assert p.returncode==2 and msg.encode() in p.stderr and not p.stdout, (args,p.returncode,p.stdout,p.stderr)
            else:
                assert p.returncode==0 and not p.stderr, (args,p.returncode,p.stderr)
            if mode=="timed": assert time.monotonic()-start < 1.0, "deadline not enforced"
            all_cases += 1
            return json.loads(p.stdout) if not msg else None

        out = run()
        assert out["trust"] == "untrusted_model_hypotheses" and out["time_base"] == [1,1000]
        assert out["mode"] == "sampled_frame_conditioning" and not out["native_video_analyzed"]
        assert out["claims"][0]["frame_indices"] == [0,1] and [i["pts"] for i in out["frames"]] == [-7,42]
        assert [x["sha256"] for x in out["frames"]] == [hashlib.sha256(p).hexdigest() for p in (a,b)]
        assert all(x["width"]==3 and x["height"]==2 for x in out["frames"])
        assert run("no-claim")["claims"] == []
        for mode, msg in [
            ("timed","timed out"), ("exit","nonzero exit"), ("too-stdout","output exceeded limit"),
            ("too-stderr","output exceeded limit"), ("invalid-utf8","valid claim object"),
            ("trailing","valid claim object"), ("duplicate-key","valid claim object"),
            ("unsupported","valid claim object"), ("extra-field","valid claim object"),
            ("bad-cite","valid cited frame"), ("dup-cite","valid cited frame"),
            ("control","valid cited frame"), ("empty-claim","valid cited frame")
        ]:
            run(mode,msg,timeout=120 if mode=="timed" else None)
        run(msg="Unknown or duplicate",extra=["--threads","2","--threads","3"])
        run(msg="Unknown or duplicate",extra=["--hf","user/model"])
        run(msg="out of range",override={"--tokens":"30000"})
        run(msg="must be absolute",override={"--model":"https://example.com/weights.gguf"})
        run(msg="must be distinct",override={"--model":str(of)})
        invalid = base/"bad.gguf"
        invalid.write_bytes(b"not a gguf"*10)
        run(msg="Invalid or oversized",override={"--model":str(invalid)})
        run(msg="Cannot resolve runtime",override={"--runtime":str(base/"absent")})
        run(msg="Invalid relative media path",override={"--manifest":"../sample.json"})
        mt.write_text('{"schema":1,"schema":1,"time_base_num":1,"time_base_den":1000,"frames":[]}')
        run(msg="Invalid manifest schema")
        manifest({**valid, "time_base_num":0})
        run(msg="ordered frames")
        manifest({**valid,"frames":valid["frames"][::-1]})
        run(msg="ordered frames")
        manifest({**valid,"frames":[{"pts":i,"png":"blue.png"} for i in range(9)]})
        run(msg="ordered frames")
        manifest({**valid,"frames":[{"pts":-7,"png":"blue.png"},{"pts":42,"png":"blue.png"}]})
        run(msg="Duplicate file path")
        (root/"sym.png").symlink_to(base/"fake.png")
        manifest({**valid,"frames":[{"pts":0,"png":"sym.png"}]})
        run(msg="Symlink or special file")
        (root/"bad.png").write_bytes(a[:20])
        manifest({**valid,"frames":[{"pts":0,"png":"bad.png"}]})
        run(msg="PNG header")
        (root/"bad.png").write_bytes(a+b"trailing")
        run(msg="Invalid PNG end")
        (root/"bad.png").write_bytes(a[:16]+struct.pack(">I",2001)+a[20:])
        run(msg="dimensions exceed")
        (root/"bad.png").write_bytes(a[:33]+chunk(b"acTL",b"\0"*8)+a[33:])
        run(msg="Animated PNG unsupported")
        with (root/"bad.png").open("wb") as file:
            file.truncate(8*1024*1024+1)
        run(msg="Cannot read bounded input")
    print(f"{all_cases}/{all_cases} actual adapter CLI checks passed (synthetic mock, no model inference).")

if __name__ == "__main__":
    main()
