# Opt-in same-PTS RGB evidence for scan_timeline phases

## Integration

Isolated patch; no dependencies, model changes, network/media downloads, output files, or main project modifications made by this author. Current default grayscale path and legacy results are preserved. `rgb-phase.patch` changes existing `media.rs` and `media/motion_phase.rs` only; copy new module and independent test as follows:

```sh
# From motion-mcp/project
patch -p1 --dry-run < ../rgb-phase-evidence/rgb-phase.patch
cp ../rgb-phase-evidence/src/media/motion_rgb.rs src/media/
cp ../rgb-phase-evidence/tests/rgb_phase_smoke.py tests/
patch -p1 < ../rgb-phase-evidence/rgb-phase.patch
cargo test --locked --release
cargo build --locked --release
python3 tests/motion_phase_smoke.py target/release/motion-mcp
python3 tests/rgb_phase_smoke.py target/release/motion-mcp
```

Python test-only dependencies `numpy`, `jsonschema`, installed FFmpeg/ffprobe with FFV1/libx264; no Rust dependency changes. Patch rebased against `ribbon_layer`-enabled current core; do not overwrite newer `media.rs` wholesale.

## MCP call

```json
{"name":"scan_timeline","arguments":{"path":"original-clip.mp4","start_ms":0,"frame_count":180,"roi":[0.15,0.2,0.8,0.85],"phases":{"threshold":0.01,"return_threshold":0.002,"rgb":true}}}
```

`rgb` is optional, defaults false, and must be Boolean. Luma phase thresholds remain luma-only. `phase_summary.rgb_evidence` adds **measurements**, not a classifier or change to prior phase labels. For each adjacent source frame `k→k+1`, the regional arrays contain exact integer sums over the normalized 160×160 RGB8 grid:

- `adjacent_rgb_abs_diff_sums`: sum of |ΔR|+|ΔG|+|ΔB|; divide by `rgb_abs_diff_denominator` (=3×pixel count×255).
- `adjacent_max_channel_abs_diff_sums`: sum of max(|ΔR|,|ΔG|,|ΔB|); divide by `max_channel_abs_diff_denominator` (=pixel count×255). Captures high color/code-value differences that grayscale may miss, but is not a chroma-only measure.
- `adjacent_changed_pixels_max_channel_gt10`: count of pixels with strict max-channel difference >10 RGB8 code values; divide by `pixel_count`. No hidden significance or automatic direction/hold/cut claim attached to this fixed reporting threshold.
- Per-region normalized nearest-rank p25/p50/p95 etc. (descriptive, not noise/perceptual calibration). Global/ROI alias if ROI is full grid; actual PTS from the already-present source `frames` and `phase_summary.timing`. One frame yields empty arrays/null quantiles, not an inferred hold.

Use both luma and RGB evidence to locate changes for visual review. Equal normalized luma plus positive RGB deltas may flag a case for additional review; do not derive a semantic color-only event, object movement, actual source duplicate status, optical flow or flash safety. Source color range, metadata/default matrix, HDR, chroma sampling, clipping and downscale can affect results. Not native full-pixel-precision or calibrated delta-E; decoder/time observation is native, spatial evidence is 8-bit downsampled.

## Single decode / fail-closed binding

One FFmpeg decode emits the same consecutive native source frames, splits to the original gray8 branch and independent RGB24 branch, and synchronously packs into RGBA (fourth byte is the gray value for transport, **not source alpha**). Source, gray, RGB and packed frame index/actual source rational PTS are checked. Actual unpacked branch bytes are compared to installed FFmpeg showinfo Adler checksums (non-cryptographic integrity checks, not exact-file hashes). Output format/geometry/indices and time base changes rejected; source strict-increasing PTS rules remain. No second decode or synthetic time resampling. Named showinfo / alphamerge failure or a checksum discrepancy fails the opt-in call; no gray-derived RGB fallback. Existing default works as before.

The existing source decode/pixel limits (≤360 frames, ≤1e9 source-pixel budget) stay in force. Opt-in bounded pipe capture: 40 MiB packed, 4 MiB logs, extracted gray ≤9.216 MB; at most 36.864 MB actual packed bytes. Analysis O(frames×160²) plus small sorted scalar arrays. Global and ROI computations are independent, with full-ROI alias. Actual 360-frame stress case RGB result <50 KB serialized. No additional image/audio output or source modification.

## Measured evidence

- 57/57 Rust tests on pre-ribbon base including new exact-byte arithmetic, strict `>10`, rational PTS and tampered transport/checksum failure.
- 588 real MCP assertions PASS including independent separate RGB decoder raw integer oracle for every regional metric/quantile; actual 60fps CFR/VFR exact equal-luma/chroma-only localized 6400-pixel changes, static and luma flashes, partial/one-frame windows, 360 frames/359 unsmoothed chroma changes, H.264 B-frame display order, source gray/BGR0/420 full and limited range/10-bit/smaller-asymmetric resize. `rgb:true` minus additional evidence equals `rgb:false` and prior luma phase result exactly; no-phase default result also unchanged.
- Original phase smoke regression 1143/1143 PASS.
- Installed FFmpeg 7.1.6 single decode graph vs two independent decodes, original synthetic H264 1280×720/60fps/180 frames, 5 rotated-order runs each. Captured byte/log parity and median wall/combined child CPU seconds: gray-only 0.349/0.589; separate gray+RGB 0.860/1.433; paired gray+RGB 0.531/0.880. Paired ~38.3% wall and ~38.6% CPU less than two decoder invocations here. This is FFmpeg subprocess/pipe-only benchmark, not end-to-end MCP, real footage, source hardware, or universal speed promise. `benchmark.json`, `tests/rgb_decode_benchmark.py` reproduce. Separate decoder route was unnecessary and slower in this measured example; keep opt-in pipeline.

No user clips or protected references were used in these tests.
