#!/usr/bin/env python3
"""Generate isolated synthetic local footage, test both MCP eras and decode rendered output."""
import argparse
import json
import subprocess
import tempfile
from pathlib import Path
from protocol_smoke import run

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("binary", type=Path)
    opt = parser.parse_args()
    exe = opt.binary.resolve()
    calls = json.loads(Path(__file__).with_name("media_calls.json").read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory(prefix="motion-mcp-test-") as directory:
        root = Path(directory)
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                        "testsrc2=size=320x240:rate=24:duration=2",
                        "-f", "lavfi", "-i",
                        "sine=frequency=440:sample_rate=48000:duration=2",
                        "-c:v", "mpeg4", "-c:a", "aac", "-shortest",
                        str(root / "fixture test.mp4")], check=True, timeout=30)
        (root / "broken.mp4").write_bytes(b"not a video\n")
        for era in ("legacy", "inline"):
            run(exe, root, era, calls)
        hashes = []
        for era in ("legacy", "inline"):
            rendered = root / f"render-{era}.mp4"
            probe = json.loads(subprocess.check_output(
                ["ffprobe", "-v", "error", "-count_frames", "-show_streams", "-of", "json", str(rendered)],
                timeout=20))
            streams = probe["streams"]
            assert len(streams) == 1 and streams[0]["codec_type"] == "video", streams
            v = streams[0]
            assert (v["width"], v["height"], int(v["nb_read_frames"])) == (320, 240, 24), v
            # Decode every frame; compare the decoded video across protocol modes.
            md5 = subprocess.check_output(
                ["ffmpeg", "-v", "error", "-i", str(rendered), "-map", "0:v:0",
                 "-f", "md5", "-"], timeout=20)
            hashes.append(md5)
        assert hashes[0] == hashes[1], hashes
        print("PASS independent decode: 24/24 frames per render, 320x240, silent, decoded frame hash parity:", hashes[0].decode().strip())

if __name__ == "__main__":
    main()
