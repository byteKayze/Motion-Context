# Frame integrity (MCP tool)

Exact SHA-256 per decoded native-size rawvideo packet, not thumbnail fingerprints and not compressed-packet hashes. Source PTS ticks and demux-equivalent time base are authoritative; seconds are convenience values. Duplicate adjacency is exact equality of decoded rawvideo bytes (including format/padding semantics). First row has `same_as_previous: null`; no cross-window duplicate claim. This is not a perceptual freeze, cut, or quality judgment. Mixed raster/unsupported pixel format fails closed. Native encoded orientation is deliberate (`-noautorotate`). No thumbnails, filtergraph, interpolation, audio results or media writes. Seek is relative to FFmpeg input start; returned ticks preserve original source clock. Empty/short output is reported honestly.

Tested FFmpeg/ffprobe 7.1.6 with `-enc_time_base demux`, `-fps_mode passthrough`, `-pix_fmt +`, and rawvideo framehash SHA256 support. Require an FFmpeg build supporting these flags. No new dependencies in the parent project; only `serde_json` already used. Conservative limits: source ≤512 MiB/600 s, 4096 px axes and UHD area, ≤120 nominal average fps, ≤600 requested frames per call, ≤500 million native pixels per window, 60s decoder timeout, 256 KiB checksum stdout, and 2 billion rawvideo packet bytes checked on response. Accurate seeking can internally decode additional GOP frames; cap is requested output pixel budget, not whole codec work. Use trusted media, current patched programs and a dedicated OS-confined project root; not a sandbox.

## Build and local acceptance

The frame-integrity module is already integrated in the Motion Context MCP server. Build the current server and run its pinned QA with the [materialization instructions](qa-materialization.md):

```sh
cargo test --locked
cargo build --release --locked
python3 tests/cancel_frame_integrity_qa.py target/release/motion-mcp
```

Synthetic original fixtures only. The regression uses actual MCP stdio, an independent native packet hash/PTS oracle, and a cancellation/recovery check. No standalone binary or manual code integration is needed.

## MCP call

Actual JSON-RPC `tools/call` request example after successful protocol initialization:

```json
{"jsonrpc":"2.0","id":42,"method":"tools/call","params":{"name":"frame_integrity","arguments":{"path":"vfr.mkv","start_ms":0,"frame_count":6}}}
```

`path` must be a working copy inside the configured root. Use the actual `tools/list` schema and a local authorized project root. Do not expose the server to untrusted remote clients.

Test fixture VFR source 6 frames at exact demux ticks `[0,40,160,240,480,520]`, time base `[1,1000]`; final two hash identically. First result null predecessor, last true, duplicate total 1. Off-grid `start_ms:41, frame_count:3` returns ticks `[160,240,480]`. Short empty result at 550 ms is valid because the source ends at 560 ms and its last actual PTS is 520 ms.
