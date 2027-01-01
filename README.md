<div align="center">
<img src="docs/assets/hero.png" alt="Motion Context — evidence-first motion design" width="100%">

[Русский](README.ru.md) · [Quality](docs/quality.md) · [Architecture](docs/architecture.md) · [Contributors](CONTRIBUTORS.md)
</div>

# Motion Context — 0.2.0-alpha.7-code.1

Free, local-first MCP server and portable skill for evidence-driven motion design and video editing. Russian and English search terms. No API key, account, model download, or network service is needed to run the server. A vision-capable MCP host is needed to inspect returned PNG images; a text-only host gets metadata and measurements, not visual understanding.

## Quick start

> The source branch is a code-only preview with cancellation, FFmpeg single-frame compatibility and independently tested visual/review integrity fixes. The full alpha.7 research artifacts and new experimental weights are not included. Verified native code.1 packages are available below. The full QA corpus and detailed examples are preserved in a separate pinned snapshot.

**[Watch the 14-second real demo](examples/live-demo/screen-demo.mp4)** — no installation required.

1. Download and unpack **[Windows x64 (.zip)](https://github.com/byteKayze/Motion-Context/releases/download/v0.2.0-alpha.7-code.1/Motion-Context-alpha7-code1-windows-x64.zip)** or **[Linux x64 (.tar.gz)](https://github.com/byteKayze/Motion-Context/releases/download/v0.2.0-alpha.7-code.1/Motion-Context-alpha7-code1-linux-x64.tar.gz)**. [Release notes and checksums](https://github.com/byteKayze/Motion-Context/releases/tag/v0.2.0-alpha.7-code.1). It includes the executable and a sample video. You do not need Rust for a prebuilt package. If your platform has no verified download, see [Build from source](#build-from-source).
2. Install [FFmpeg](https://ffmpeg.org/download.html) with `ffmpeg` and `ffprobe` on your PATH. In your local MCP-enabled client's settings, add the executable as a **stdio** server. Use the actual absolute paths to the unpacked executable and the existing `project` folder.
3. Restart or reload the client. Ask: **“Use Motion Context to analyse example.mp4. Give me the duration, frame rate, three actual frames and the main motion changes.”** The packaged example lives in `project/`; you can replace it with an authorized working copy of your own video.

<details>
<summary>Copyable example configuration (Windows / Linux)</summary>

Windows (adjust paths):

```json
{"mcpServers":{"motion-context":{"command":"C:/MotionContext/motion-mcp.exe","args":["--root","C:/MotionContext/project"]}}}
```

Linux (adjust paths):

```json
{"mcpServers":{"motion-context":{"command":"/home/me/MotionContext/motion-mcp","args":["--root","/home/me/MotionContext/project"]}}}
```

This is an illustrative local MCP configuration; use your client's native settings. When connected, `tools/list` should show 23 tools in alpha.6. A text-only client gets measurements, not automatic image vision. The server itself is free and local; the chosen AI client may have separate charges. It is not a standalone video editor.
</details>

**For more:** [repeat the real demo](examples/live-demo/README.md) · [original video example](https://github.com/byteKayze/Motion-Context/blob/c96e6652a335709df6913a94c25dd7236f19bd2e/examples/sprocket/README.md) · [advanced / developer documentation](#developer-details-and-evidence).

---

## Developer details and evidence

**QA and research:** the [immutable QA snapshot](https://github.com/byteKayze/Motion-Context/tree/c96e6652a335709df6913a94c25dd7236f19bd2e) contains regression scripts, licensed experimental data, detailed example evidence and the complete original checks. CI retrieves only the required QA files at that exact commit into its temporary worktree. The default branch keeps functional source, the skill, and a compact demo.

**Implementation languages:** Rust is the MCP server and renderer. Python is used for research, test tooling, packaging and optional review/Blender workflows. GitHub’s language bar excludes explicitly auxiliary tests, fixtures, demo examples and evidence via `.gitattributes`; all remain in the repository. Functional Python tools are still counted.

## What works today

| Capability | Evidence |
|---|---|
| Local reference inspection | Native source PTS, individual image blocks, luma/RGB phase measurements |
| Editable original motion | Bezier timing/paths, shaped text, PNG alpha, masks, glow, temporal exposure, continuous ribbon UV |
| Own experimental model | Three frozen trained Rust models, explicit abstention, original regeneration source |
| Real verified output | [Sprocket V3](https://github.com/byteKayze/Motion-Context/blob/c96e6652a335709df6913a94c25dd7236f19bd2e/examples/sprocket/README.md), 450/450 native frames, 60 FPS and original Foley |
| General video understanding | **Not established**: visual host required and real-reference model pilot remains RED |

<p align="center">
  <img src="https://github.com/byteKayze/Motion-Context/blob/c96e6652a335709df6913a94c25dd7236f19bd2e/examples/sprocket/native60/proof/frame-084.png" width="27%" alt="Actual decoded frame: continuous film transport">
  <img src="https://github.com/byteKayze/Motion-Context/blob/c96e6652a335709df6913a94c25dd7236f19bd2e/examples/sprocket/native60/proof/frame-287.png" width="27%" alt="Actual decoded frame: registered aperture">
  <img src="https://github.com/byteKayze/Motion-Context/blob/c96e6652a335709df6913a94c25dd7236f19bd2e/examples/sprocket/native60/proof/frame-349.png" width="27%" alt="Actual decoded frame: optical reveal">
</p>

Actual decoded individual frames from the original render, not generated cover art. [Play the 60 FPS example](https://github.com/byteKayze/Motion-Context/blob/c96e6652a335709df6913a94c25dd7236f19bd2e/examples/sprocket/native60/sprocket-original-motion-60.mp4).

**[Watch the real MCP demo (13.8 seconds)](examples/live-demo/screen-demo.mp4)** · [Run the same calls yourself](examples/live-demo/README.md).

**Alpha.6 quality workflow:** [visual-quality evidence](docs/visual-quality.md), [review checkpoint](tools/review-gate/README.md), [original taste training pilot (RED, disabled gate)](https://github.com/byteKayze/Motion-Context/blob/c96e6652a335709df6913a94c25dd7236f19bd2e/tools/taste-rank/README.md), [optional independent Blender adapter](tools/optional-blender/README.md). The alpha.5 screen demo remains historical evidence; current alpha.6 reports 23 tools.

**New original movement regression:** [CATCH / real comparison](https://github.com/byteKayze/Motion-Context/blob/c96e6652a335709df6913a94c25dd7236f19bd2e/examples/caretaker/README.md). [Independent video benchmark](https://github.com/byteKayze/Motion-Context/blob/c96e6652a335709df6913a94c25dd7236f19bd2e/tools/vision-bench/README.md) and [small local VLM results (RED)](https://github.com/byteKayze/Motion-Context/blob/c96e6652a335709df6913a94c25dd7236f19bd2e/tools/semantic-vision-pilot/README.md).

**Own object events:** [16,944 learned parameters, explicit color-coded two-target scope, reproducible training and 192-clip heldout](https://github.com/byteKayze/Motion-Context/blob/c96e6652a335709df6913a94c25dd7236f19bd2e/tools/object-vision/README.md). Not general image or video understanding.

## Build from source

Install Rust (the build was tested with 1.101.0) and FFmpeg + ffprobe on PATH, with PNG decoding/encoding and a `libx264` encoder. FFmpeg is an external dependency, not bundled. Python 3 + Pillow/NumPy are only for test utilities.

```sh
cargo build --release --locked
mkdir -p project
cp examples/original-title.mp4 project/example.mp4
cp -r examples/fonts project/fonts
./target/release/motion-mcp --root "$PWD/project"
```

This speaks newline-delimited MCP JSON-RPC on stdin/stdout, not an interactive terminal. For a supported local MCP client, configure an absolute executable and a dedicated absolute project root, e.g.:

```json
{"mcpServers":{"motion-context":{"command":"/absolute/path/motion-mcp","args":["--root","/absolute/path/motion-project"]}}}
```

The `mcpServers` container is illustrative; use your client's native configuration. Install the `skill/motion-context` directory using the host's supported skill mechanism. Put only authorized working copies in that project root. Both legacy MCP initialize (2025-11-25) and 2026-07-28 discovery/request metadata were tested on Linux stdio, not all hosts or OSes. The 2026-07-28 protocol removed ping (SEP-2575); after modern discovery/tool listing it correctly returns method-not-found, while legacy ping remains supported.

## Tools

| Tool | Actual behavior |
|---|---|
| `visual_quality` | Bounded local PNG/video QA: declared safe area, overlaps/hierarchy, sampled contrast, flash/jitter/duplicate candidates. Abstains when evidence insufficient; not aesthetic approval. |
| `probe_video` | Local container, duration, stream dimensions, rotation, frame rates, audio metadata |
| `frame_samples` | Up to six decoded PNGs, sought times and decoder-reported PTS (not a promise of exact timestamp) |
| `frame_detail` | One individual high-resolution PNG (up to 1920px), original PTS ticks/time base, no collage |
| `frame_window` | Up to 12 consecutive actual source frames per seek; VFR PTS, no frame-rate resampling |
| `motion_metrics` | 5–60 Hz bounded grid, global/tile changes, one-sample flash and return candidates |
| `scan_timeline` | Consecutive actual decoder PTS, normalized ROI luma; optional threshold phases, exact delta sums/returns and paired RGB evidence, near-white/dark intervals |
| `frame_integrity` | Native decoded rawvideo SHA-256, exact PTS, exact adjacent duplicates |
| `export_vision_frames` | Local individual high-res PNGs and manifest/provenance for the optional vision adapter |
| `audio_metrics` | 8 kHz mono downmix 100 ms RMS/peak dBFS and silence candidates, not LUFS |
| `audio_loudness` | EBU R128 I/LRA, sample/true peak, source channel preservation, stream offset |
| `fingerprint_video` | SHA-256 of exact file bytes for evidence binding |
| `reference_search` | Retrieval from local validated observation index; optional source SHA equality; does not verify claims |
| `object_event_video` | Own 16,944-parameter event+image model, 12 actual 64×48 RGB PTS; required scope color_coded_objects only, unknown/abstention, not general vision. |
| `object_state_frame` | One actual decoded video frame, narrow visible A/B counts, centroids and five relation-state scores; explicit same scope. |
| `motion_model_predict_rgb` | Experimental own v5 RGB24 seven-class classifier, bounded DP/PTS, optional explicit display ROI; narrow evidence only |
| `motion_model_predict_spaced` | Experimental own v4, six actual source PTS selected by bounded dynamic programming, explicit cadence rejection; synthetic only |
| `motion_model_predict` | Own Rust-trained selective six-frame grayscale event classifier, six classes, hypotheses only |
| `search_motion_knowledge` | 40 bilingual technique notes with relevance-ranked lexical search and primary-source links |
| `validate_tween_plan` | Validate deterministic bounded editable vector timeline |
| `render_tween` | Render silent MP4; rounded rectangles/circles, position/scale/rotation/opacity, multi-keyframe tracks, temporal and optional spatial cubic Bézier, opt-in temporal exposure blur; transparent PNG images, continuous one/two-bend textured ribbon layers, fixed clip and shape SDF glow; explicit TTF/OTF glyph shaping, movement/opacity/reveal; no overwrite |
| `render_cut_plan` | Local silent hard-cut montage, fit preserving aspect, decoded frame count check, no overwrite |
| `mix_audio_sfx` | Original/authorized PCM WAV SFX trim, offsets/gain, AAC stereo; preserve video packets and reject clipping or overwrite |

Use the original [title study](examples/original-title.mp4) rendered by this engine from `examples/title-plan.json` with included OFL fonts. This early example is a renderer regression fixture, not a showcase-quality edit.

![Actual decoded title samples](docs/assets/actual-title-render.png)

See the actual tool schemas via `tools/list`. Example original geometry timeline: `examples/tween-plan.json`. Pass its object as `plan` and choose a fresh relative `.mp4` output name. Source files are not changed. Scale/rotation centered on each shape; `x0/y0` and `x1/y1` specify untransformed top-left. Poses clamp to first/last state. The final displayed frame is at `(frames-1)/fps`, not `duration`.

## Limits and safety

Local files up to 512 MiB, duration ≤600 s, decoded image dimensions ≤4096 each and area ≤3840×2160 pixels, common MP4/MOV/MKV/WebM/AVI formats; no remote fetching. Six samples per call, 128–640px; one detail PNG up to 1920px; twelve consecutive frames up to 384px; 30s window and 360 motion grid samples. Renderer 64–1920 pixels on either axis, even dimensions, at most 2.0736 MP, 12–60 fps (conservative high-fps workload cap), 0.1–10 s, 12 shape/image layers (≤8 images), 6 text layers and CPU work cap. Text supports single Latin/Cyrillic lines with explicit font, baseline and horizontal reveal, no silent fallback. Use a dedicated root not concurrently modified by an untrusted process. FFmpeg processes are bounded and path-checked but this is not an OS sandbox for hostile media; run confined with current patched external tools. No automatic protected audio or media downloading; no general semantic motion recognition or browser scraping, OCR, advanced text layout, shaders, full editor, or production-quality character animation claimed in this alpha. Do not copy protected footage/soundtracks into new projects. Use supplied/authorized assets or original content.

## Optional actual offline vision

The [local Rust adapter](tools/local-vision-adapter/README.md) consumes `export_vision_frames` manifests with exact source PTS. [Measured CPU pilot](https://github.com/byteKayze/Motion-Context/blob/c96e6652a335709df6913a94c25dd7236f19bd2e/docs/local-vision-pilot.md): Qwen3-VL-2B passed both ordered-PNG directions on a simple independent synthetic pair, but direct MP4 reversed control failed even at 2 fps; SmolVLM2 was weaker. Results are hypotheses requiring source verification. Local runtime and weights are not bundled. The adapter does not hard-isolate network by itself (use a sandbox if needed).

[SPROCKET V3](https://github.com/byteKayze/Motion-Context/blob/c96e6652a335709df6913a94c25dd7236f19bd2e/examples/sprocket/README.md): original motion-system demo actually rendered at 720×1280 / 60 fps, 450 frames, three editorial scenes, seamless two-bend UV film transport, real layer masks and a verified original Foley mix. [Rendered MP4](https://github.com/byteKayze/Motion-Context/blob/c96e6652a335709df6913a94c25dd7236f19bd2e/examples/sprocket/native60/sprocket-original-motion-60.mp4). Technical motion demonstration, not natural-video generation or a finished narrative cartoon.

## Own narrow learned model

[MotionOwn v3](https://github.com/byteKayze/Motion-Context/blob/c96e6652a335709df6913a94c25dd7236f19bd2e/tools/motion-own-model/README.md) includes complete MIT-licensed Rust training, data generation, frozen weights, independent parity and synthetic test outputs. 3,142 parameters; 920 new decoded synthetic sequences: macro-F1 0.9853, abstained on 238/240 unknown cases. On a private exploratory ten-window real-media check it abstained nine times and identified one hard cut; this is **not validated transfer**, and the six frames span different elapsed time at differing native frame rates (synthetic training 6 fps; an independently tested slow pan at 60 fps was falsely labeled local motion), and classification is never a substitute for actually observing ordered frames. Not a video generator. The standalone training proof video is 920 s, beyond the MCP 600 s input limit; short slices alone are intended for MCP integration.

MotionOwn v4 transfer variant: original 113→36→6 MLP, 4,326 parameters; independently generated multi-layer 128×96 scenes, H.264 CRF18/30/40 then 64×48 gray. On the same fresh synthetic 608 clips CRF40 macro-F1 .9551 versus v3 .7546; unknown recall 93.12% versus 80.62%. Timed inference requires six strictly increasing actual PTS, intervals 125–210ms and span 700–950ms. Spaced sampler chooses actual source frames using timestamp-only dynamic programming (first source frame anchored; minimum squared deviation from 166667µs intervals), not synthetic duplicates. Up to 240 candidates over 1.5s, estimated 1G source-pixel decode cap; no feasible schedule or cap reached abstains without fabricated scores. Not an OS decoder sandbox. Private exploratory real-media sample: 10/10 abstained, no usable transfer established. On a separate frozen, complex original authored 2D benchmark (30 independent clips, 810 source frames, 180 actual spaced PTS), v3 macro-F1 .9327 versus v4 .7069; v4 global pan 0/5 correct. Synthetic domain improvement does not imply transfer; keep both models explicitly experimental. Both miss equal-luma chroma-only change. Mixed/parallax remains RED. Detect brief events with native-frame tools instead.

Optional incoming `spatial_bezier:[c1x,c1y,c2x,c2y]` keyframes define absolute canvas-space control points for shape/image. Temporal easing maps to the cubic parameter; no constant arc-length claim. See docs/spatial-motion.md. Optional scene-wide motion blur `motion_blur:{"shutter_angle":180,"samples":4}` composites independent temporal samples and averages RGB bytes under explicit raster/canvas budgets; not linear-light integration and not a spatial blur. Continuous textured ribbon path: optional `ribbon_layers` renders tangent-connected line/arc(s) from a single inverse UV map, with animated texture phase and premultiplied alpha; one/two same-sign bends, not generic mesh warping. See [ribbon-layer](docs/ribbon-layer.md). `scan_timeline` opt-in `phases.rgb:true` pairs actual decoded grayscale and RGB24 with verified binding, provides color difference measurements, not semantic motion.

**MotionOwn RGB v5:** 8,675 learned parameters, 224 frozen fresh authored-style test clips; macro-F1 .9866 across seven classes, global translation 32/32 vs v3 26/32 and v4 5/32, chroma 31/32, known accepted accuracy 190/191. Actual MCP 224/224 labels, source PTS and scores matched separate frozen module. One false chroma hold and one mixed unknown accepted remain RED. Primary families and seeds are disjoint, but hard-cut destination motifs cross split boundaries, so not all motifs strictly unseen. Post-hoc fully unseen non-cut subset 144: common classes 95/96 vs v3 93/96; chroma23/24; OOD24/24. This is post-hoc, not preregistered. On already-seen 30 original diagnostic v5 common23/25 vs v3 24/25. No universal superiority, no real natural-footage generalization.

### Optional local-region observation

`motion_model_predict_rgb` accepts an optional normalized display ROI `[left, top, right, bottom]` (at least 16×16 display pixels). The exact outward-rounded pixel rectangle and source PTS are returned; rotation-aware crop-local label is not full-scene motion. A crop can show apparent translation when the entire scene is static or mixed. Use both measurements and native frames; never infer direction from a class. Original nine-clip Sprocket application check: four of six predeclared event classes matched, local gate incorrectly hold and compound incorrectly global. Explicit frozen carrier crop detected local-region translation instead, and independent opposing reel crops detected regional translation while full scene abstained. Iris remains hold, a genuine limitation. This is diagnostic only, no tuning.

## Verification

The lean checkout supports Rust unit tests directly. Before running the Python regression scripts below, [materialize the pinned QA paths](docs/qa-materialization.md) in a disposable clone.

```sh
cargo build --release --locked
cargo test --locked
python3 tests/real_media_smoke.py target/release/motion-mcp
python3 tests/edit_smoke.py target/release/motion-mcp
python3 tests/independent_fixture_smoke.py target/release/motion-mcp --oracle tests/fixtures/oracle --skill tests/fixtures/skill
python3 tests/typography_smoke.py target/release/motion-mcp --fonts tests/fixtures/visual/fonts --cyrillic-font tests/fixtures/visual/fonts/ibm-plex-sans/IBMPlexSans_700Bold.ttf
```

The Python smoke tool creates short synthetic video and nonmusical diagnostic test signals, calls actual MCP stdio in both modes, decodes all output frames with FFmpeg, checks resolution, frame count, silence/no audio stream and decoded hash parity. External FFmpeg license obligations depend on the build you use. Source is MIT OR Apache-2.0; dependencies retain their own licenses. See `docs/architecture.md` for design choices, sources and roadmap.

## Support the project

If you would like to support Motion Context with Telegram Stars, contact [@ykKayze](https://t.me/ykKayze). This is a contact link, not an automatic payment page.
