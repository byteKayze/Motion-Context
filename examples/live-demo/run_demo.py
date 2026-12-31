#!/usr/bin/env python3
"""Motion Context live demo. Python stdlib only. Reads bundled original fixtures.
Runs real newline-delimited MCP stdio; never invokes a remote model or fetches media.
"""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import queue
import shutil
import subprocess
import threading
from fractions import Fraction


def sha(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_json(path, value):
    with path.open("x", encoding="utf-8") as file:
        json.dump(value, file, ensure_ascii=False, indent=2)
        file.write("\n")


class Client:
    def __init__(self, binary, root):
        self.root = root
        self.proc = subprocess.Popen(
            [str(binary), "--root", str(root)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, text=True, encoding="utf-8",
        )
        self.messages = queue.Queue()
        self.id = 0
        self.calls = []
        def read():
            try:
                for line in self.proc.stdout:
                    self.messages.put(json.loads(line))
            except Exception as error:
                self.messages.put(error)
            finally:
                self.messages.put(EOFError("MCP server closed stdout"))
        threading.Thread(target=read, daemon=True).start()

    def send(self, value):
        self.proc.stdin.write(json.dumps(value) + "\n")
        self.proc.stdin.flush()

    def rpc(self, method, params):
        self.id += 1
        self.send({"jsonrpc": "2.0", "id": self.id, "method": method, "params": params})
        while True:
            result = self.messages.get(timeout=90)
            if isinstance(result, Exception):
                raise result
            if result.get("id") != self.id:
                if "id" in result:
                    raise RuntimeError("unexpected response id")
                continue
            if "error" in result:
                raise RuntimeError(f"MCP {method}: {result['error']}")
            return result["result"]

    def initialize(self):
        hello = self.rpc("initialize", {
            "protocolVersion": "2025-11-25",
            "capabilities": {},
            "clientInfo": {"name": "motion-context-live-demo", "version": "1.0"},
        })
        self.send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        return hello

    def call(self, step, name, args, expect_error=False):
        result = self.rpc("tools/call", {"name": name, "arguments": args})
        if bool(result.get("isError")) != expect_error:
            raise RuntimeError(f"{name}: unexpected tool status {result.get('content')}")
        text, pngs = [], []
        for block in result["content"]:
            if block["type"] == "text":
                try:
                    value = json.loads(block["text"])
                except json.JSONDecodeError:
                    value = block["text"]
                text.append(value)
            elif block["type"] == "image" and block.get("mimeType") == "image/png":
                data = base64.b64decode(block["data"], validate=True)
                if data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
                    raise RuntimeError("invalid PNG response")
                filename = f"{step}-{len(pngs):02d}.png"
                with (self.root / filename).open("xb") as file:
                    file.write(data)
                pngs.append({"file": filename, "sha256": sha(self.root / filename),
                             "width": int.from_bytes(data[16:20], "big"),
                             "height": int.from_bytes(data[20:24], "big")})
            else:
                raise RuntimeError("unexpected MCP content block")
        self.calls.append({"step": step, "tool": name, "arguments": args,
                           "is_error": bool(result.get("isError")), "text": text,
                           "images": pngs})
        if expect_error:
            return text
        return text[0] if len(text) == 1 else text, pngs

    def close(self):
        self.proc.stdin.close()
        try:
            self.proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait(timeout=10)
        if self.proc.returncode:
            raise RuntimeError(f"MCP server exited {self.proc.returncode}")


def ffprobe(path, frames=False):
    args = ["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json"]
    if frames:
        args += ["-select_streams", "v:0", "-show_frames", "-show_entries",
                 "stream=codec_type,width,height,time_base:frame=best_effort_timestamp"]
    return json.loads(subprocess.check_output([*args, str(path)], timeout=25))


def exact_time(row):
    return Fraction(row["source_pts_ticks"]) * Fraction(*row["source_time_base"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[2],
                        help="repository root (default: two levels above examples/live-demo)")
    parser.add_argument("--binary", type=Path, help="override built motion-mcp binary")
    parser.add_argument("--output", type=Path, default=Path("motion-demo-output"),
                        help="new directory only; never overwrites an earlier demo")
    args = parser.parse_args()
    repo = args.repo.resolve()
    binary = (args.binary or repo / "target/release/motion-mcp").resolve()
    if not binary.is_file():
        parser.error("build the release binary first: cargo build --release --locked")
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        parser.error("FFmpeg and ffprobe need to be on PATH")
    app = repo / "tests/sprocket-application-rgb"
    ground = json.loads((app / "rgb-v5-eval-contract.json").read_text())["scored"]
    sources = {"sprocket.mp4": repo / "examples/sprocket/native60/sprocket-original-motion-60.mp4",
               **{f"{name}.mp4": app / f"{name}.mp4" for name in ground}}
    plan = json.loads((repo / "examples/tween-plan.json").read_text())
    # Demonstrate an observable edit to the bundled original geometry plan.
    plan["fps"] = 30
    plan["layers"][1]["y1"] = 105
    # Preserve the input tree: work only on these explicit fixture copies.
    root = args.output.resolve()
    root.mkdir(exist_ok=False)
    for name, path in sources.items():
        shutil.copyfile(path, root / name)
    write_json(root / "editable-demo-plan.json", plan)
    input_shas = {name: sha(root / name) for name in sources}
    client = Client(binary, root)
    try:
        hello = client.initialize()
        tools = client.rpc("tools/list", {})["tools"]
        print("1. Подключение:", hello["serverInfo"]["version"], f"{len(tools)} инструментов")
        print("   Настоящие вызовы MCP; локальный stdio, без API-ключа.")
        metadata, _ = client.call("probe", "probe_video", {"path": "sprocket.mp4"})
        fingerprint, _ = client.call("fingerprint", "fingerprint_video", {"path": "sprocket.mp4"})
        assert fingerprint["sha256"] == input_shas["sprocket.mp4"]
        print(f"2. SPROCKET: {metadata['video']['width']}×{metadata['video']['height']}, "
              f"{metadata['video']['avg_fps']:g} fps, {metadata['duration_s']:g} s")
        frame, images = client.call("detail", "frame_detail",
            {"path": "sprocket.mp4", "time_ms": 2700, "max_size": 1280})
        assert len(images) == 1 and images[0]["width"] == frame["width"]
        print(f"   Настоящий PNG: {images[0]['file']}, исходный PTS {float(exact_time(frame)):.6f}s.")
        window, small = client.call("window", "frame_window",
            {"path": "sprocket.mp4", "start_ms": 1000, "frame_count": 4, "max_size": 384})
        window_pts = [exact_time(row) for row in window[1:]]
        assert len(window_pts) == len(small) == 4
        native, _ = client.call("native-sha", "frame_integrity",
            {"path": "sprocket.mp4", "start_ms": 1000, "frame_count": 4})
        assert native["hash_algorithm"] == "SHA-256"
        assert window_pts == [Fraction(row["source_pts_ticks"]) * Fraction(*native["source_time_base"])
                              for row in native["frames"]]
        scan, _ = client.call("rgb-scan", "scan_timeline",
            {"path": "sprocket.mp4", "start_ms": 1000, "frame_count": 12,
             "roi": [0, .2, 1, .8], "phases": {"threshold": .03, "return_threshold": .01, "rgb": True}})
        assert scan["decoded_frames"] == 12 and scan["frame_rate_resampled"] is False
        rgb = scan["phase_summary"]["rgb_evidence"]
        assert rgb["roi_same_as_global"] is False
        assert len(rgb["roi"]["adjacent_rgb_abs_diff_sums"]) == 11
        # Independently enumerate the original source's decoder PTS, rather
        # than trusting a screenshot or deriving frame count from duration.
        source_probe = ffprobe(root / "sprocket.mp4", frames=True)
        source_base = Fraction(source_probe["streams"][0]["time_base"])
        source_pts = [Fraction(item["best_effort_timestamp"])*source_base
                      for item in source_probe["frames"]]
        assert source_pts == [Fraction(i,60) for i in range(450)]
        assert exact_time(frame) == source_pts[162]
        assert window_pts == source_pts[60:64]
        assert [exact_time(row) for row in scan["frames"]] == source_pts[60:72]
        print("   450 исходных кадров и их PTS перепроверены через ffprobe.")
        print("   4 последовательных исходных PTS:", ", ".join(f"{float(t):.6f}" for t in window_pts))
        print(f"   native SHA-256: {native['adjacent_exact_duplicates']} точных соседних дублей в окне; "
              "12 реальных кадров для RGB/яркости.")
        print("3. MotionOwn RGB v5: шесть заранее размеченных оригинальных клипов")
        evaluations = []
        for name, expected in ground.items():
            value, _ = client.call("model-" + name, "motion_model_predict_rgb",
                {"path": name + ".mp4", "start_ms": 0})
            assert value["review_required"] and value["trust"] == "untrusted_model_hypothesis"
            assert value["selected_frames"] == 6 and len(value["scores"]) == 7
            outcome = value["label"]
            row = {"clip": name, "expected": expected, "actual": outcome,
                   "match": outcome == expected, "abstained": value["abstained"],
                   "pts_us": [item["pts_us"] for item in value["source_timeline"]]}
            evaluations.append(row)
            print(f"   {name:16s} ожидание {expected:18s} → {outcome:18s} "
                  f"{'OK' if row['match'] else 'RED'}")
        # Use the ROI defined in the included diagnostics; not a new inferred mask.
        crop, _ = client.call("model-carrier-roi", "motion_model_predict_rgb",
            {"path": "local_gate.mp4", "start_ms": 0, "roi": [0, 205/640, 1, 435/640]})
        assert crop["review_required"] and crop["trust"] == "untrusted_model_hypothesis"
        assert crop["scope"] == "crop_only" and crop["roi_display_pixels"] == [0,205,360,435]
        print(f"   ROI carrier: {crop['label']} — только выбранная область, не весь кадр/направление.")
        audio, _ = client.call("foley-meter", "audio_loudness",
            {"path": "sprocket.mp4", "start_ms": 0, "duration_ms": 7500})
        assert audio["audio_present"] and audio["analysis_status"] == "measured"
        print(f"4. Оригинальный Foley: {audio['integrated_lufs']} LUFS, {audio['true_peak_dbtp']} dBTP.")
        validated, _ = client.call("validate-edit", "validate_tween_plan", {"plan": plan})
        rendered, _ = client.call("render-edit", "render_tween", {"plan": plan, "output": "edited-tween.mp4"})
        assert rendered["render"]["frames"] == validated["frames"] == 60
        output = root / "edited-tween.mp4"
        rendered_sha = sha(output)
        probe = ffprobe(output, frames=True)
        all_streams = ffprobe(output)["streams"]
        video = probe["streams"][0]
        pts = [Fraction(item["best_effort_timestamp"]) * Fraction(video["time_base"])
               for item in probe["frames"]]
        assert pts == [Fraction(i,30) for i in range(60)]
        assert (video["width"], video["height"]) == (640,360)
        assert [stream["codec_type"] for stream in all_streams] == ["video"]
        edited_frame, edited_png = client.call("edited-frame", "frame_detail",
            {"path": "edited-tween.mp4", "time_ms": 1500, "max_size": 640})
        assert len(edited_png) == 1
        client.call("no-overwrite", "render_tween", {"plan": plan, "output": "edited-tween.mp4"},
                    expect_error=True)
        assert sha(output) == rendered_sha
        assert input_shas == {name: sha(root/name) for name in sources}
        print("5. Изменённый JSON → MP4: 640×360, 30 fps, 60 действительных кадров, без звука.")
        print("   Все 60 PTS перепроверены через ffprobe; перезапись отклонена, входные SHA неизменны.")
        receipt = {"schema": 1, "server": hello["serverInfo"], "protocol": hello["protocolVersion"],
                   "binary_sha256": sha(binary), "tool_count": len(tools),
                   "source_sha256": input_shas,
                   "source_verification": {"file":"sprocket.mp4","frames":len(source_pts),
                                           "fps":"60/1","last_pts":str(source_pts[-1]),
                                           "mcp_detail_window_and_rgb_pts_match":True},
                   "model_scored_application": evaluations,
                   "render_verification": {"file": "edited-tween.mp4", "sha256": rendered_sha,
                                           "width": 640, "height": 360, "frames": len(pts),
                                           "fps": "30/1", "last_pts": str(pts[-1]),
                                           "audio": False, "overwrite_rejected": True},
                   "calls": client.calls,
                   "caution": "Actual tool results; predictions are hypotheses from a narrow synthetic-trained model. "
                              "These selected known application diagnostics are not a population test."}
        write_json(root / "demo-receipt.json", receipt)
        print(f"Готово: {args.output}/edited-tween.mp4, detail-00.png, demo-receipt.json")
    finally:
        client.close()


if __name__ == "__main__":
    main()
