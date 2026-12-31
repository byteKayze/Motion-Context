# Frame integrity (standalone integration module)

Exact SHA-256 per decoded native-size rawvideo packet, not thumbnail fingerprints and not compressed-packet hashes. Source PTS ticks and demux-equivalent time base are authoritative; seconds are convenience values. Duplicate adjacency is exact equality of decoded rawvideo bytes (including format/padding semantics). First row has `same_as_previous: null`; no cross-window duplicate claim. This is not a perceptual freeze, cut, or quality judgment. Mixed raster/unsupported pixel format fails closed. Native encoded orientation is deliberate (`-noautorotate`). No thumbnails, filtergraph, interpolation, audio results or media writes. Seek is relative to FFmpeg input start; returned ticks preserve original source clock. Empty/short output is reported honestly.

Tested FFmpeg/ffprobe 7.1.6 with `-enc_time_base demux`, `-fps_mode passthrough`, `-pix_fmt +`, and rawvideo framehash SHA256 support. Require an FFmpeg build supporting these flags. No new dependencies in the parent project; only `serde_json` already used. Conservative limits: source ≤512 MiB/600 s, 4096 px axes and UHD area, ≤120 nominal average fps, ≤600 requested frames per call, ≤500 million native pixels per window, 60s decoder timeout, 256 KiB checksum stdout, and 2 billion rawvideo packet bytes checked on response. Accurate seeking can internally decode additional GOP frames; cap is requested output pixel budget, not whole codec work. Use trusted media, current patched programs and a dedicated OS-confined project root; not a sandbox.

## Standalone build and local acceptance

```
cargo test --locked
cargo build --release --locked
python3 tests/independent_scan.py target/release/motion-frame-integrity ../project
./target/release/motion-frame-integrity ../project/tests/fixtures/oracle/vfr.mkv 0 6
```

Synthetic original fixtures only. The test hashes each native-size decoded rawvideo packet independently with Python hashlib, compares source presentation ticks with ffprobe, tests VFR, off-grid/short/empty windows, translated source clock, rotation metadata, and negative cases, and checks inputs are unchanged.

## MCP integration

Copy `src/scan_integrity.rs` to the parent project's `src/scan_integrity.rs`; in `src/main.rs` declare `mod scan_integrity;`. In `src/media.rs`, after `frame_window` add the real `tool_list()` entry:

```rust
tool(
    "frame_integrity",
    "Exact SHA-256 of native-size decoded rawvideo packets. Source ticks and within-window adjacent byte duplicates; no thumbnail resizing, FPS resampling or perceptual freeze claims. Bounded by native pixel budget.",
    json!({"path":path,"start_ms":{"type":"integer","minimum":0,"maximum":600000},"frame_count":{"type":"integer","minimum":1,"maximum":600}}),
    json!(["path","start_ms","frame_count"]),
    true
),
```

Dispatch from `Engine::call()` after `frame_window`:

```rust
"frame_integrity" => {
    object(&args, &["path", "start_ms", "frame_count"])?;
    let p = self.path(string(&args, "path")?, false)?;
    let start = integer(&args, "start_ms", 0, 600_000)?;
    let count = integer(&args, "frame_count", 1, 600)?;
    Ok(text(crate::scan_integrity::scan_integrity(&p, start, count)?))
}
```

Actual JSON-RPC `tools/call` request example after successful protocol initialization:

```json
{"jsonrpc":"2.0","id":42,"method":"tools/call","params":{"name":"frame_integrity","arguments":{"path":"vfr.mkv","start_ms":0,"frame_count":6}}}
```

`path` must be a working copy inside the configured root; the MCP Engine already validates every path component. Add the independently tested module to the parent project's Rust tests. Add a protocol-level call for VFR fixture and update expected tool count to 13. The standalone CLI takes an explicit local file path; it is not the MCP server and is not meant to expose user filesystem to remote clients.

Test fixture VFR source 6 frames at exact demux ticks `[0,40,160,240,480,520]`, time base `[1,1000]`; final two hash identically. First result null predecessor, last true, duplicate total 1. Off-grid `start_ms:41, frame_count:3` returns ticks `[160,240,480]`. Short empty result at 550 ms is valid because the source ends at 560 ms and its last actual PTS is 520 ms.
