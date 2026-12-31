# Integration: actual source-channel loudness and peak QC

## Hook into the existing Motion Context Engine

Copy only `audio_loudness.rs` to `project/src/audio_loudness.rs`. Add at the top of `src/media.rs`:

```rust
#[path = "audio_loudness.rs"]
mod audio_loudness;
```

The child module reuses the parent module's existing helpers (`ffmpeg`, `run`, `parse_num`, `FORMATS`, `R<T>`). No new Cargo dependency. It only accepts already validated **local authorized** paths. Never expose a bare absolute path parameter to MCP; call the existing `Engine::window()` to enforce project root, relative paths, bounded regular file/symlink rules, media size/time and permitted formats.

Suggested separate tool, retaining the mono-grid semantics of existing `audio_metrics`:

```rust
// tool_list: clone the interval schema for both tools instead of moving it twice.
tool("audio_loudness",
    "EBU R128 integrated loudness/range, sample dBFS and oversampled true peak dBTP from the original audio channels for a local 0.2–30s window. No audio, notes or lyrics returned; stream-start offset is metadata.",
    interval.clone(), json!(["path", "start_ms", "duration_ms"]), true)
// Engine dispatch:
"audio_loudness" => {
    let (path, _, start, duration) = self.window(&args)?;
    Ok(text(audio_loudness::measure(&path, start, duration)?))
}
```

Use the existing same interval's 200..30000ms bounds. Explicit first audio stream (absolute source stream index). Probe exact PTS/time base when available; fallback `start_time`. EBU R128 filter preserves channels; input `-t` plus `atrim` before meter; validates actual decoded samples from `astats`. Running a partial interval does not measure integrated whole-program loudness; never label a mono downsampled peak as dBTP. FFmpeg printed true-peak dBFS label describes true peak of oversampled signal; JSON labels it correctly as dBTP. Integrated and LRA silence sentinels are nulled; LRA not claimed below 3s actual audio. Exact silence yields null peaks; empty window does not use misleading 0.0 dBFS from FFmpeg. Positive true peak is a potential inter-sample over, not proof of clipping. Container offsets are not audition/sync claims.

Dependencies: FFmpeg with `ebur128` and `astats` (tested FFmpeg 7.1.6); FFprobe. Bounded execution 15s probe, 30s decoder, 128KiB probe JSON and 256KiB log; protocols/formats/max allocations inherited. Raw subprocess logs are not exposed. Decoder rejection, missing/ambiguous summary (e.g. filter reinit), incompatible rates/layout and over-bound decoded coverage return an error instead of bogus success. Support limited to 1–8 source channels and 8–192kHz source rates.

## Reproduce isolated verification

```sh
cargo test --manifest-path audio-qc/Cargo.toml --offline
cargo build --manifest-path audio-qc/Cargo.toml --offline
cd audio-qc
python live_test.py
```

`harness.rs` copies exact parent FFmpeg/run/probe helper definitions at integration time. `live_test.py` creates diagnostic signals and video fixtures only in a temporary directory, deletes on exit; no downloaded music and no user reference required. No test video source files or `target/` files should be delivered.

- Unit tests: 6/6 PASS.
- Live synthetic test results: `live-results.txt`.
- Private author-provided source files were also measured with their own authorized local paths, not included in the live test script or artifacts.

