#!/usr/bin/env python3
"""Real two-protocol cancellation after encoder output, followed by a new render."""
import argparse
import json
import subprocess
import tempfile
import time
from pathlib import Path
from protocol_smoke import Wire


def plan(width, height, duration, fps):
    return {"width": width, "height": height, "fps": fps,
            "duration_ms": duration, "background": "#141414",
            "layers": [{"kind": "rect", "color": "#999999", "width": width // 2,
                        "height": height // 2, "radius": 4, "x0": 0, "y0": 0,
                        "x1": width // 4, "y1": height // 4, "start_ms": 0,
                        "end_ms": duration, "easing": "linear"}]}


def call(w, method, params, request_id=None):
    if w.era == "inline":
        params = dict(params, _meta=w.meta)
    p = {"jsonrpc": "2.0", "method": method, "params": params}
    if request_id is not None:
        p["id"] = request_id
    w.send(p)


def recv(w, rid):
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        row = w.messages.get(timeout=max(.01, deadline - time.monotonic()))
        if isinstance(row, Exception):
            raise row
        if row.get("id") == rid:
            return row
    raise AssertionError("missing response")


def run(binary, era):
    with tempfile.TemporaryDirectory(prefix="motion-local-cancel-") as d:
        root = Path(d)
        w = Wire(binary, root, era)
        try:
            w.initialize()
            w.id += 1
            rid = w.id
            call(w, "tools/call", {"name": "render_tween", "arguments": {
                "plan": plan(1280, 720, 3000, 60), "output": "cancel.mp4"}}, rid)
            deadline = time.monotonic() + 10
            while True:
                try:
                    if any(f.stat().st_size >= 32 for f in root.glob(".motion-tmp-*/render.mp4")):
                        break
                except FileNotFoundError:
                    pass
                assert time.monotonic() < deadline, "no actual encoder output before cancellation"
                time.sleep(.005)
            assert not (root / "cancel.mp4").exists()
            started = time.monotonic()
            call(w, "notifications/cancelled", {"requestId": rid, "reason": "isolated test"})
            while True:
                w.id += 1
                call(w, "tools/call", {"name": "validate_tween_plan", "arguments": {
                    "plan": plan(64, 64, 100, 30)}}, w.id)
                response = recv(w, w.id)["result"]
                if not response.get("isError"):
                    break
                assert "busy" in str(response).lower() and time.monotonic() - started < 3, response
                time.sleep(.006)
            assert not (root / "cancel.mp4").exists(), "cancelled output published"
            assert not list(root.glob(".motion-tmp-*")), "temporary output left behind"
            print(f"{era}: cancelled and recovered in {time.monotonic() - started:.3f}s")
            res = w.request("tools/call", {"name": "render_tween", "arguments": {
                "plan": plan(64, 64, 100, 30), "output": "recovered.mp4"}})["result"]
            assert not res.get("isError"), res
            path = root / "recovered.mp4"
            frames = subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", "v:0",
                "-count_frames", "-show_entries", "stream=nb_read_frames", "-of", "csv=p=0", str(path)], timeout=10)
            assert int(frames.strip()) == 3, frames
        finally:
            w.close()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("binary", type=Path)
    args = p.parse_args()
    for era in ("legacy", "inline"):
        run(args.binary.resolve(), era)
