# Motion Blender 0.1.0 — optional CPU backend experiment

**Independent adapter**, separate from the Motion Context MIT/Apache native renderer. Linux x86_64 verified on local Blender 4.3.2 and FFmpeg; requires trusted installed `/usr/bin/blender`, `/usr/bin/ffmpeg` and `/usr/bin/ffprobe` (fixed binaries; no arbitrary executable selector). This is a bounded proof that a real Blender backend can be used, not a feature-complete Blender editor or a speed upgrade for basic 2D motion.

## Build and use

```sh
cargo build --release --locked
target/release/motion-blender validate demo compare.json
target/release/motion-blender render demo compare.json output.mp4
```

The first parameter after command is an explicitly authorized local project directory. JSON input and MP4 output are relative paths; existing output is never overwritten. No dependency is fetched at render time. `validate` requires no Blender. Render writes one JSON receipt to stdout; subprocess-start receipts/errors go to stderr. The archived `demo/sample-final.mp4` is original silent native 320×180/30fps, 12 frames, with actual Blender output; it is not shipped in the lean checkout.

## Supported scene

Plan schema in `plan.schema.json`, with mandatory extra cross-field constraints in Rust. See `demo/compare.json`.

- Opaque flat rect/rounded rect/circle geometry on an orthographic camera, ordered depth planes; author background, colors, top-left positions and animation, scale and rotation about center. No copied source artwork, music, or external assets.
- Same basic named easing and pose semantics as the native two-pose plan; time is `i*1000/fps` and pose holds outside its interval. Positive rotation clockwise in canvas coordinates.
- Cycles CPU emissive flat colors, sRGB hex converted to linear then Standard view transform. Circle approximated by 128 vertices, rounded corners by 12 points each. Four fixed samples default; 8/16 optional. No adaptive sampling/denoise or secondary bounces because flat emissive geometry does not require light transport. Finite anti-alias samples can alias and are not pixel-identical to native analytic SDF; 16 samples can improve edges.
- **No** images, fonts, alpha, gradients, shadows, spatial paths, motion blur, camera animation, 3D meshes, lights, imported .blend, or arbitrary shader/script input in this version. Unsupported fields are errors, never silently approximated. Z ordering is not perspective 3D.
- The baseline native renderer remains the default for simple shape, text and PNG jobs. Select this adapter explicitly only where a Blender-backed workflow is required; future richer typed features can justify extending it.

## Limits and safety

Strict Rust typed serde input, duplicate/unknown fields rejected; 64KiB plan maximum. Resolution even 64–1280 each, max 921,600 pixels. 12–60 fps, 100–5000 ms, integral frame count 1–120, 1–12 bounded layers, fixed 4/8/16 samples and 160M total pixel-samples. Pose and dimensions bounded relative to canvas. A fresh private directory contains only audited fixed embedded script, normalized JSON, generated frames and intermediate MP4; no user-controlled script, .blend or asset paths. Blender background/factory/offline/disable-autoexec mode with fixed CPU thread count 2; clean environment and temporary home/script/config/cache. FFmpeg local file/pipe whitelist, 2 encoding/filter threads, no audio, H.264 CRF18. A 60-second total wall cap is enforced; SIGINT/SIGTERM cancellation kills/reaps isolated child process group, checks before publish. Hard-link commit is atomic create-if-absent; verification includes actual FFprobe frame count/duration/dimensions/fps and exactly one video stream; no use of output on partial failures. On SIGKILL/crash temporary artifacts may remain but no partially published MP4.

This is not a general OS/network sandbox: Blender's own offline flag is used and the fixed script has no network code; a separately compromised local Blender/FFmpeg install is outside the threat model. The adapter assumes the explicit authorized root is not concurrently restructured by a hostile actor. It rejects symlink path components, nonregular input, traversal, absolute paths and unsafe FFmpeg percent patterns; final input open uses O_NOFOLLOW; output no-overwrite atomic even after preflight. It is not a hardened filesystem sandbox against directory-replacement races or hostile local processes. No add-ons, asset downloads or auto-executed user scripts.

## Verification

```sh
cargo test --release --locked
```

For the separate historical render benchmark, see [QA reproduction](../../../docs/qa-materialization.md). The archived `smoke.py` assumes the adjacent Motion Context checkout `../motion-context` has the already-built native MCP `target/release/motion-mcp` and its existing `tests/protocol_smoke.py`; NumPy/Pillow not needed by renderer (NumPy used by QA). Real Blender encodes and FFmpeg decodes the resulting 12-frame fixture over three interleaved runs per backend. Independent expected circle centroids, exact rational timestamps, portrait and depth-layer tests, malformed/unknown/duplicate keys and paths, actual interrupt and no-overwrite race. `unit.log`, `smoke.log` contain results. `persistence_bench.py` is **developer-only**, renders additional fixed synthetic scenes to measure Blender persistent-data setting, not a supported plan path. Initial 640×360/30fps/18-frame probe had median ON 2.539s vs OFF 2.377s, noisy, no demonstrated advantage. OFF chosen to avoid storing unnecessary data in simple scenes.

Native is substantially faster for this simple scene. For 320×180, 30fps, 12 frames, native around 0.18s; Blender 4 samples around 1.3s; Blender 16 samples around 1.9s (end-to-end encode/verify, this machine only; exact latest log). This explicitly **does not claim acceleration over native**. Blender vs native decoded MAE ~0.46 RGB byte; PSNR ~38–39 dB, not bit-identical; this comparison is only the synthetic fixture.

## License and references

Standalone adapter and bpy driver **GPL-3.0-or-later**. Source distributed alongside executable if a binary is distributed; preserve Cargo.lock, copyright/license notices and corresponding source requirements including dependencies. Blender and FFmpeg not bundled; their own installations have their respective licenses. Do not copy this GPL implementation into the native MIT/Apache crate; if integrating, invoke the separate program with the strict JSON protocol as an optional external tool. The example is original artwork. Blender's policy distinguishes software/API source licensing from generated artwork/movie ownership.

Official sources consulted (Blender 4.3):
- [Command line arguments](https://docs.blender.org/manual/en/4.3/advanced/command_line/arguments.html): background rendering, factory startup, auto-exec disabling, Python exit code, thread limit. Local `blender --help` also verified `--offline-mode`.
- [Cycles sampling](https://docs.blender.org/manual/en/4.3/render/cycles/render_settings/sampling.html): sample/adaptive/denoise trade-offs.
- [Blender license](https://www.blender.org/about/license/): GPL for published bpy scripts; rendered artwork not automatically GPL.

No source footage or protected audio included.

The full historical benchmark, smoke scripts, demo receipts and logs are preserved at [the pinned QA snapshot](https://github.com/byteKayze/Motion-Context/tree/c96e6652a335709df6913a94c25dd7236f19bd2e/tools/optional-blender/motion-blender-0.1.0). The default checkout contains the optional functional adapter only.
