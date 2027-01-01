#!/usr/bin/env python3
"""Independent local review-gate tests: display geometry and receipt consistency."""
import argparse
import copy
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
GATE = REPO / "tools/review-gate/review_gate.py"


def write(path, value):
    path.write_text(json.dumps(value), encoding="utf-8")


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def call(*args):
    return subprocess.run([sys.executable, str(GATE), *map(str, args)],
                          capture_output=True, text=True, timeout=100)


def ff(*args):
    subprocess.run(["ffmpeg", "-v", "error", "-nostdin", *map(str, args)],
                   check=True, timeout=30)


def attest(directory, path):
    v = load(directory / "review-template.json")
    v["receipt_sha256"] = hashlib.sha256((directory / "receipt.json").read_bytes()).hexdigest()
    v["full_sequence_observed"] = True
    v["automatic_quality_review"] = {"status": "pass", "note": "SYNTHETIC TEST ONLY"}
    for observation in v["observations"]:
        observation.update(status="pass", note="SYNTHETIC TEST ONLY; not artistic approval")
    write(path, v)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("binary", type=Path)
    p.add_argument("--receipt", type=Path)
    args = p.parse_args()
    rows = []
    def record(label, ok, actual):
        rows.append({"label": label, "pass": bool(ok), "actual": actual})
    with tempfile.TemporaryDirectory(prefix="review-gate-lumi-") as temp:
        root = Path(temp)
        plan = {"schema": 1, "width": 320, "height": 180, "fps": 30, "frames": 12,
                "audio": False, "required_criteria": ["composition", "continuity", "timing"],
                "anchors": [{"id": "start", "frame": 0, "criteria": ["composition", "continuity"], "intent": "synthetic start"},
                            {"id": "end", "frame": 11, "criteria": ["timing"], "intent": "synthetic end"}]}
        pp = root / "plan.json"
        write(pp, plan)
        plain = root / "plain.mp4"
        ff("-f", "lavfi", "-i", "testsrc2=size=320x180:rate=30", "-frames:v", "12",
           "-an", "-c:v", "libx264", "-threads", "1", "-pix_fmt", "yuv420p", plain)
        # display_rotation is an explicit input override, propagated to MP4 display matrix on stream copy.
        ff("-display_rotation:v:0", "90", "-i", plain, "-map", "0:v:0", "-c", "copy", root / "rotated.mp4")
        ff("-i", plain, "-vf", "setsar=2/1", "-an", "-c:v", "libx264", "-threads", "1", root / "wide.mp4")
        for name, expected in [("plain", 0), ("rotated", 2), ("wide", 2)]:
            dest = root / (name + "-receipt")
            r = call("collect", "--binary", args.binary.resolve(), "--input", root / (name + ".mp4"), "--plan", pp, "--out", dest)
            receipt = load(dest / "receipt.json") if (dest / "receipt.json").exists() else {}
            record(name, r.returncode == expected and receipt.get("technical_status") == ("pass" if expected == 0 else "fail"),
                   {"exit": r.returncode, "status": receipt.get("technical_status"), "checks": receipt.get("checks")})
        good = root / "plain-receipt"
        review = root / "clean-review.json"
        attest(good, review)
        r = call("verdict", "--dir", good, "--review", review)
        record("clean-attestation", r.returncode == 0 and json.loads(r.stdout)["status"] == "reviewer_attestation_complete", r.stdout)
        def mutate(label, change):
            target = root / ("tamper-" + label)
            shutil.copytree(good, target)
            rp = target / "receipt.json"
            data = load(rp)
            change(data)
            write(rp, data)
            v = target / "review.json"
            attest(target, v)
            outcome = call("verdict", "--dir", target, "--review", v)
            record(label, outcome.returncode != 0, {"exit": outcome.returncode, "response": outcome.stdout.strip()})
        mutate("quality-missing", lambda r: r.pop("automatic_quality"))
        mutate("temporal-missing", lambda r: r["automatic_quality"][0]["result"].pop("temporal"))
        mutate("quality-pts-conflict", lambda r: r["automatic_quality"][0]["source_pts_last"].__setitem__("source_pts_ticks", 0))
        mutate("duplicate-anchor", lambda r: r["anchors"].append(copy.deepcopy(r["anchors"][0])))
        mutate("technical-check-false", lambda r: r["checks"][0].__setitem__("pass", False))
        mutate("geometry-missing", lambda r: r["automatic_quality"][0]["result"].pop("automatic_foreground_geometry"))
        mutate("geometry-count-conflict", lambda r: r["automatic_quality"][0]["result"]["automatic_foreground_geometry"].__setitem__("eligible_frames", 999))
        mutate("quality-check-count-conflict", lambda r: next(c for c in r["checks"] if c["id"]=="quality_window:0")["actual"].__setitem__("count", 999))
        short = root / "short.mp4"
        ff("-i", plain, "-frames:v", "2", "-an", "-c:v", "libx264", "-threads", "1", short)
        shortplan = copy.deepcopy(plan); shortplan["frames"] = 2; shortplan["anchors"][1]["frame"] = 1
        write(pp, shortplan)
        sh = root / "short-receipt"
        result = call("collect", "--binary", args.binary.resolve(), "--input", short, "--plan", pp, "--out", sh)
        if result.returncode == 0:
            evidence = load(sh / "receipt.json")["automatic_quality"]
            ok = len(evidence) == 1 and evidence[0]["result"]["temporal"]["status"] == "abstained_no_temporal_sequence"
        else:
            ok, evidence = False, []
        record("short-explicit-abstention", ok, {"exit": result.returncode, "windows": len(evidence)})
    if args.receipt:
        write(args.receipt, rows)
    print("PASS", sum(r["pass"] for r in rows), "/", len(rows))
    print("RED", [r["label"] for r in rows if not r["pass"]])
    assert all(r["pass"] for r in rows)


if __name__ == "__main__":
    main()
