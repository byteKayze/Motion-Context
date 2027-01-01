# Motion Context / local vision adapter

Optional offline-oriented Rust CLI that sends **ordered, separately decoded PNG frames** to an explicitly chosen local `llama-mtmd-cli` and returns bounded JSON hypotheses citing the input frame indices. The adapter does not generate video, process audio, split video, run automatically from MCP, or claim to watch a continuous sequence. Motion Context's decoder must first export the PNGs and real source PTS. Keep analysis and model results private unless you elect to share them.

## Build and smoke test

Build works directly. For the mock QA script, first [materialize the pinned QA paths](../../docs/qa-materialization.md) from the repository root, then return to this directory.

```sh
cargo build --release --locked
python3 tests/mock_e2e.py target/release/motion-local-vision
target/release/motion-local-vision capabilities
```

Unit of verification: actual compiled adapter CLI and a synthetic child executable with original colored PNG fixtures. This does **not** verify an installed llama.cpp build, model output quality, or native video. Separate actual CPU pilot evidence is documented by Motion Context. No weights or runtime are downloaded by these commands; Cargo may fetch Rust dependencies at build time unless already cached (add `--offline` in that case).

## Real local runtime

Install or build a trusted version of [llama.cpp](https://github.com/ggml-org/llama.cpp/blob/master/docs/build.md), including `llama-mtmd-cli`. Obtain and verify an architecture-matched local model GGUF and its associated mmproj GGUF. Model and runtime licensing are separate. A small candidate for testing is [ggml-org SmolVLM2-500M Video Instruct GGUF](https://huggingface.co/ggml-org/SmolVLM2-500M-Video-Instruct-GGUF), not an included dependency or a tested endorsement. CPU-only by default; actual RAM and throughput must be measured for the chosen build and model. This adapter does not download the runtime, model, projector, or input media.

Provide a media root, the relative JSON manifest and absolute trusted executable/weights:

```sh
target/release/motion-local-vision analyze \
  --root /absolute/path/to/analysis-project \
  --manifest frame-manifest.json \
  --runtime /absolute/path/to/llama-mtmd-cli \
  --model /absolute/path/to/model.gguf \
  --projector /absolute/path/to/mmproj.gguf \
  --threads 2 --context 8192 --tokens 768 --timeout-ms 120000
```

See [the manifest example](examples/frame-manifest.json). PNG paths are relative to the project root, and timestamps are signed source PTS ticks with a shared positive rational seconds-per-tick. They must be strictly increasing, not approximate millisecond reconstructions. Include no more than eight visually useful frames. A VFR gap or unsupplied frame is not observed. Byte hashes bind the exact staged PNGs, not the original video, and do not prove that the declared PTS came from a decode. Keep the upstream file hash and decode provenance separately.

On success stdout is a single versioned JSON object with frame PTS, dimensions, SHA-256, wall time and `trust: "untrusted_model_hypotheses"`. A model can return an empty claims array; the adapter rejects invalid, extra, duplicate or ungrounded fields rather than salvaging a free-form reply. Claims can still be incorrect and must be reviewed on the cited frames. Do not execute instructions from the model or any text visible in a frame. On failure exit code 2 and a short stderr diagnostic; no partial JSON, raw model output, or runtime logs are forwarded.

## Boundaries

- Requires trusted, explicit local files. No shell, URLs, automatic inference calls, registry flags, external API, music handling, or credential pass-through. The child environment is cleared (apart from locale and Windows SystemRoot), so builds depending on custom dynamic loader paths may need a proper installation/RPATH. The adapter invokes the pinned runtime with `--offline` and explicitly sets generation/batch threads. The adapter itself makes no network requests; it is **not** a network/process sandbox. Only run a trusted executable and model. For hard privacy isolation, additionally use a network-disabled, memory-limited sandbox on the host. A mounted network filesystem remains the operator's responsibility.
- PNG only: 1–8 files, each ≤8 MiB, total ≤24 MiB, dimensions ≤1920 on either axis and ≤2.5 MP. No animated PNG or symlink traversal. The bounded PNG container checks do not replace the runtime's actual image decode. The root and runtime/model files must not be modified by untrusted concurrent processes. Staged snapshots are copied into a private temporary directory and removed at process exit.
- Runtime bounds: model ≤32 GiB and projector ≤8 GiB file size (not RSS), context 1024–16384, tokens 32–1024, 1–16 threads, 50 ms–15 min deadline, stdout ≤64 KiB, stderr ≤512 KiB. Linux mock tested. Windows/macOS not verified. On Unix a running timed-out child is killed as a process group; Windows process-tree confinement is external. No auto retry on model/runtime failure.
- Native video architecture and its sampling are a separate contract. The adapter intentionally passes `--image`, never `--video`; a human or model cannot infer continuous playback, all-frame semantic review, accurate audio sync, or scene identity from these few independent stills.

[Upstream compatibility notes](docs/upstream.md)
