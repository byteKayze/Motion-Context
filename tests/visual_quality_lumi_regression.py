#!/usr/bin/env python3
"""Independent actual MCP tests for plateau return, native thin edge and uncertain contrast."""
import argparse
import json
import subprocess
import tempfile
from pathlib import Path
from PIL import Image, ImageDraw
from protocol_smoke import Wire


def make_video(root, name, values):
    w = h = 128
    raw = b"".join(bytes([v] * 3) * w * h for v in values)
    subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-threads", "1",
                    "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", "60",
                    "-i", "pipe:0", "-an", "-c:v", "libx264rgb", "-crf", "0",
                    "-threads", "1", str(root / name)], input=raw, check=True, timeout=30)


def fixtures(root):
    make_video(root, "plateau.mp4", [255 * ((i // 2) % 2) for i in range(12)])
    make_video(root, "cut.mp4", [0] * 6 + [255] * 6)
    make_video(root, "fade.mp4", [round(i * 255 / 11) for i in range(12)])
    for name, touch, alpha in [("thin.png", True, False), ("safe.png", False, False),
                                ("alpha.png", True, True)]:
        mode = "RGBA" if alpha else "RGB"
        image = Image.new(mode, (1024, 256), (0, 0, 0, 0) if alpha else (18, 24, 36))
        draw = ImageDraw.Draw(image)
        draw.rectangle((380, 70, 639, 169), fill=(230, 230, 230, 255) if alpha else (230, 230, 230))
        if touch:
            draw.line((0, 65, 0, 189), fill=(255, 90, 35, 255) if alpha else (255, 90, 35), width=1)
        image.save(root / name)
    image = Image.new("RGB", (256, 256), (70, 70, 70))
    draw = ImageDraw.Draw(image)
    draw.rectangle((100, 100, 153, 153), fill=(180, 180, 180))
    for x in (127, 129):
        draw.point((x, 128), fill=(160, 160, 160))
    image.save(root / "contrast.png")
    strong = Image.new("RGB", (256, 256), (0, 0, 0))
    ImageDraw.Draw(strong).rectangle((100, 100, 153, 153), fill=(255, 255, 255))
    strong.save(root / "strong.png")


def run(binary, root, era):
    w = Wire(binary, root, era)
    w.initialize()
    results = []
    def record(label, ok, actual):
        results.append({"era": era, "label": label, "pass": bool(ok), "actual": actual})
    def request(name, **args):
        r = w.request("tools/call", {"name": "visual_quality", "arguments": {"path": name, **args}})["result"]
        assert not r.get("isError"), r
        return json.loads(r["content"][0]["text"])
    try:
        for name, expected in [("plateau.mp4", 4), ("cut.mp4", 0), ("fade.mp4", 0)]:
            v = request(name, frame_count=12)
            obs = v["temporal"]
            events = obs["return_events"]
            event_ok = all(e.get("intervening_frames") == 1 and
                           abs(e.get("return_span_seconds", -1) - .05) < 1e-8 for e in events) if expected else not events
            record(name, v["decoded_frame_count"] == 12 and obs["broad_flash_candidates"] == expected and event_ok,
                   {"count": obs["broad_flash_candidates"], "events": events})
        for name, expected in [("thin.png", 1), ("safe.png", 0), ("alpha.png", 1)]:
            g = request(name)["automatic_foreground_geometry"]
            native = g.get("native_png_geometry") or {}
            record(name, g["candidate_edge_contact_frames"] == expected and
                   (not expected or native.get("native_contact_edge_pixels") == 125),
                   {"edge_frames": g["candidate_edge_contact_frames"], "native": native})
        for name, expected in [("contrast.png", "abstained_neighborhood_contrast_spans_threshold"),
                               ("strong.png", "threshold_met_in_eligible_samples")]:
            z = request(name, contrast_pairs=[{"id": "fg_bg", "foreground": [.5, .5],
                                               "background": [.1, .1], "minimum_ratio": 4.5}])["sampled_contrast"][0]
            record(name, z["status"] == expected, z)
        return results
    finally:
        w.close()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("binary", type=Path)
    p.add_argument("--receipt", type=Path)
    a = p.parse_args()
    with tempfile.TemporaryDirectory(prefix="motion-visual-independent-") as d:
        root = Path(d)
        fixtures(root)
        rows = [r for era in ("legacy", "inline") for r in run(a.binary.resolve(), root, era)]
    if a.receipt:
        a.receipt.write_text(json.dumps(rows, indent=2) + "\n")
    print("PASS", sum(r["pass"] for r in rows), "/", len(rows))
    print("RED", [(r["era"], r["label"]) for r in rows if not r["pass"]])
    assert all(r["pass"] for r in rows)
