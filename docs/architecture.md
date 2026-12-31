# Architecture, research, and roadmap

**Implemented:** Rust stdio via pinned official rmcp 3.17.1; local FFmpeg process adapter; bounded, typed inputs and result limits; PNG images and PTS; deterministic CPU shape renderer and exact-source reference index. Stateless modern discovery and legacy MCP initialization are exercised over actual pipes. No cloud API.

**Research, not implementation claims:**

- MCP: [Rust SDK](https://github.com/modelcontextprotocol/rust-sdk), [2026-07-28 transport](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports), [tools](https://modelcontextprotocol.io/specification/2026-07-28/server/tools).
- FFmpeg: [ffprobe](https://ffmpeg.org/ffprobe.html), [filters](https://ffmpeg.org/ffmpeg-filters.html), [protocols](https://ffmpeg.org/ffmpeg-protocols.html), [license](https://ffmpeg.org/legal.html). Use installed tools; do not redistribute a random build, especially one configured with nonfree components.
- Easing: [CSS easing spec](https://www.w3.org/TR/css-easing-2/). Named polynomial curves do not prove equivalence to arbitrary cubic Bézier.
- CPU vector/text candidates: [tiny-skia](https://github.com/linebender/tiny-skia), [cosmic-text](https://github.com/pop-os/cosmic-text). GPU/text shaping candidates: [Vello](https://github.com/linebender/vello), [Parley](https://github.com/linebender/parley), [Slang](https://github.com/shader-slang/slang). No GPU renderer in alpha.
- Editorial interchange [OpenTimelineIO](https://github.com/AcademySoftwareFoundation/OpenTimelineIO); NLE [MLT](https://mltframework.org/features/), [GStreamer Editing Services](https://docs.rs/gstreamer-editing-services/latest/gstreamer_editing_services/index.html); [Motion Canvas](https://motioncanvas.io/docs/) as vector animation workflow reference. None is bundled or implied compatible yet. Remotion has separate licensing conditions: [FAQ](https://www.remotion.dev/docs/license/faq).
- Languages: [Zig](https://ziglang.org/learn/overview/) and [Odin](https://odin-lang.org/docs/faq/) are possible C/graphics options, [Mojo](https://mojolang.org/docs/requirements/) is a candidate for compute-specific benchmarking, [Go GC](https://go.dev/doc/gc-guide) for latency trade-offs. No blanket claim that any is faster than Rust. Compare identical render/encode target, pixel error, cold/warm wall time, p95, RSS and hardware; adopt only measured wins.

## Next gates

1. Continuous reference preview, exact frame-index/VFR traversal, scene cut calibration, per-shot observation with captured frame and PTS. Vision review must be real and sequential.
2. Editable multishot timeline with custom curves, paths, text shaping/fallback/Cyrillic, masking, transitions, safe-area checks. Compare rendered frames against independent truth, including rotation and alpha.
3. Original scene design capability, true kinetic typography, sound sync and EBU R128 measurements. Never claim musical recognition from RMS; use authorized source audio.
4. CPU renderer baseline vs optional GPU; isolate encoder and render timings. Native Windows/macOS builds and host compatibility; no claim until tested. Source archive and reproducible commands, then public release only in approved repository.

Implemented after the first prototype: ordered source frame windows, individual detail images, exact source ticks/time base when decoder exposes them, local tile/flash candidates, hard-cut silent montage, explicit font shaping via [rustybuzz](https://docs.rs/rustybuzz/latest/rustybuzz/) and [Fontdue](https://docs.rs/fontdue/latest/fontdue/), true constrained cubic Bézier and horizontal reveal. No local VLM inference claim; see `skill/motion-context/references/vision-delivery.md`. Original demo assets contain no external reference media.
