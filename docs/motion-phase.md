# Opt-in deterministic luma phase report

## Merge and test

This is an isolated source patch. No additional runtime dependencies, models, downloads, reference media, output files, or core files changed by this patch author. The patch extends existing `scan_timeline`, preserving the old result when optional `phases` is absent.

From `motion-mcp/project`:

```sh
patch -p1 --dry-run < ../motion-phase-report/motion-phase.patch
cp ../motion-phase-report/src/media/motion_phase.rs src/media/
cp ../motion-phase-report/tests/motion_phase_smoke.py tests/
patch -p1 < ../motion-phase-report/motion-phase.patch
cargo test --locked --release
cargo build --locked --release
python3 tests/motion_phase_smoke.py target/release/motion-mcp
```

Test dependencies only: Python 3, jsonschema, installed FFmpeg/ffprobe with FFV1, existing `protocol_smoke.Wire`. The MCP server itself requires no new package. The isolated patch was rebased on `motion_selector` integrated; if another module changed the header, insert `mod motion_phase;` and apply the three `scan_timeline` hunks only. Do not copy isolated `media.rs` over newer core.

## MCP call

```json
{"name":"scan_timeline","arguments":{"path":"original-clip.mp4","start_ms":0,"frame_count":180,"roi":[0.15,0.2,0.8,0.85],"phases":{"threshold":0.01,"return_threshold":0.002}}}
```

Thresholds are deliberately supplied by the caller, in normalized 0..1 mean absolute luma units. The example is illustrative, not a validated classifier or a universal motion threshold. `return_threshold` must be lower than `threshold`. To interpret a model abstention, select relevant ROI(s), first inspect the empirical p25/p50/p95 and raw observations, then inspect the native frames at the marked PTS. Keep original `frames` and `exposure_candidates` separate from learned hypotheses. Do not turn phase evidence into a semantic claim.

### Meaning of results

- `phase_summary.timing`: exact decoder time-base + first/last signed PTS ticks, first-to-last observed span, adjacent interval percentiles and achieved intervals/sec. No inferred terminal frame display time, no inferred clip FPS or CFR/VFR classification. 60 fps in a 1 ms timestamp base often alternates gaps of 16/17 ticks.
- `global` and `roi`: one region per scope. If ROI rounds to the same 160×160 grid as global, `roi` is null and `roi_same_as_global` true to avoid duplicate reports. Otherwise both scopes are independent. `adjacent_abs_luma_diff_sums[k]` is the integer sum of |Y[k+1]-Y[k]| of the normalized 160×160 gray8 grid. Divide by the supplied denominator (`255 × pixel count`) to reconstruct each edge ratio. Legacy `frames` luma deltas are rounded to four decimals; phase decisions use the unrounded ratios.
- `delta_stats.p25` is the descriptive nearest-rank empirical lower quartile, not a noise calibration nor a recommendation to set threshold to it. P25/p50/p95 have equal weight per observed transition, not per second; VFR cadence is reported separately.
- `runs`: maximal contiguous active/below-threshold *edges*, not inferred scenes. In run `[from_frame_index,to_frame_index]`, source edges end at indices `from+1` through `to`; adjacent runs share a frame endpoint. Span is actual difference of the endpoint PTS ticks. Runs touching the observation boundary are marked; no transition before/after is assumed.
- `entry_exit_mean_abs_luma_delta` is separately computed distance, so below-threshold per-edge drift can accumulate to a visibly different endpoint; check it before describing a hold. `exit_near_entry_luma` means threshold-defined similar luma only.
- `single_frame_excursion_returns`: every middle frame whose incoming and outgoing observed edge are active and whose surrounding endpoint luma is within return threshold. No smoothing/minimum duration; the candidate can occur in a longer active burst. Might be an intentional flash, brief pose, cut or other change; only the numeric relation is established.
- `bracketed_plateau_returns`: each adjacent triple of active/low/active runs whose outer endpoints return near each other in luma. `plateau_span` records the central lower-delta observed edges, not a guessed exposure interval. Candidates can overlap or have other motion inside. No arbitrary O(n²) matches to find similar scenes.

This scanner is exact in **native temporal observation**, not pixel resolution: normalized 160×160 spatial gray8 with the existing scan filter. Chroma-only changes can yield zero luma delta despite distinct native frames; smaller details can vanish after downscaling. It measures differences (including lighting and cuts), not optical flow, emotion, pose, physical motion, exact duplicate status, or photosensitivity. Source cadence affects per-edge change; do not compare different source frame rates as velocity. Use `frame_integrity` for exact decoded pixel packet hashes and `frame_window` for actual PNG inspection. The opt-in report rejects missing, nonincreasing or unstable PTS, missing decoder index rows or inconsistent bindings. The original scan remains available without the option.

Bounded by existing scan length ≤360 frames and pixel/decode caps. Analysis adds O(frames × pixels) work (no second media decode), plus bounded sorting of ≤359 scalar deltas. One frame yields no transitions, null quantiles, no return candidates; no fabricated hold.

## Evidence

Actual synthetic FFV1 60fps CFR/VFR bytes and PTS independently verified with ffmpeg/ffprobe. 1,143 MCP assertions: each global/ROI integer delta, every run/observed span, hold-bracket return and isolated one-frame return, independent localized changes, partial/one-frame windows, strict config and old output parity. Stress 360 original alternating frames, 359 active edges and 358 excursion returns. Equal-luma/different-chroma fixture has zero luma active edges, and `frame_integrity` confirms zero native adjacent duplicates. No protected or user clips used. See `cargo-test.log` and `smoke.log`; rebased run logs separate.
