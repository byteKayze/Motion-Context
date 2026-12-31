# Local vision pilot (synthetic data only)

## Provenance and isolation

- Linux x86_64, AMD EPYC 9V45, CPU only, llama.cpp generation and batch threads each limited to two, one process at a time. Linux seccomp returns EPERM for socket/network syscalls and is inherited by subprocesses. Test verified AF_INET socket creation was denied, and llama.cpp also used `--offline`. Local caps: 4 GiB virtual address space, 85 s CPU time, 512 KiB per output file, 55 s default wall time. RSS values are `wait4.ru_maxrss` for the process (including reaped descendants where reported), not machine memory or concurrent worst-case. Wall times include process startup with possibly warm OS file cache, not a cold-cache hardware benchmark.
- [Official llama.cpp b13869](https://github.com/ggml-org/llama.cpp/releases/tag/b13869), executable reports `1.3.0-dev`, commit `08b5e678f`. [GitHub published asset digest](https://github.com/ggml-org/llama.cpp/releases/expanded_assets/b13869) and downloaded Ubuntu x64 CPU archive SHA-256 match: `296efce2d75e12b26c3ab0206f8bcb1a721686a558bec67b8ca2a2493afe1ad2`. Executable SHA-256 `7c364989cdcd5a53ba0c8402e2fade55dfb1c7533151e94418dbba648ad7eafb`.
- [Official ggml-org SmolVLM2-500M-Video-Instruct-GGUF](https://huggingface.co/ggml-org/SmolVLM2-500M-Video-Instruct-GGUF/tree/ccd7aae53bcb1997355c2f094959e72b3642ce17), pinned revision `ccd7aae53bcb1997355c2f094959e72b3642ce17`, Apache-2.0. Q8_0 text model 436,808,704 B SHA-256 `6f67b8036b2469fcd71728702720c6b51aebd759b78137a8120733b4d66438bc`; Q8_0 projector 108,785,184 B SHA-256 `921dc7e259f308e5b027111fa185efcbf33db13f6e35749ddf7f5cdb60ef520b`. Both match repository file digests. Files are for local test only, not bundled.
- Fixture is original plotted geometry: three 384×384 PNGs, red disc centered at x=88 or x=295 at y=194, blue square near top at y=82. Two silent 2.000 s MP4s each decode to exactly two frames at PTS 0 and 1 s; independently decoded RGB red centroids x≈88→295 and x≈295→88. No visual answer or labels occur in prompt or filenames. No user media, external service, or copyrighted audio used. No human playback claim.
- `run_pilot.py`, `run_controls.py` produce fixtures and record outputs. `pilot-results.json`, `controls-results.json` retain actual stdout, exit status, wall and RSS, stderr diagnostics. These scripts require Linux and system libseccomp and FFmpeg; they are test tools, not part of the production adapter.

## SmolVLM2 results (exact sampled checks)

| Case | Expected | Actual response or outcome | Wall | Max RSS |
|---|---|---|---:|---:|
| Still A | red circle on left | “The colored shape is a red circle.” (missing position) | 2.923s | 664476 KiB |
| Still B | red circle on right | “A red circle” (missing position) | 2.591s | 664448 KiB |
| Still C | blue square at top | “Blue square.” (missing position) | 2.869s | 664592 KiB |
| Explicit location A | left | “left.” | 4.435s | 664324 KiB |
| Explicit location B | right | “left.” **Wrong** | 2.797s | 664540 KiB |
| Explicit location C | top | “Top.” | 2.591s | 664512 KiB |
| PNG sequence A,B | left→right | “The object moves from the left to the right.” | 5.539s | 668072 KiB |
| PNG sequence B,A | right→left | “The object moves from the left to the right.” **Wrong** | 6.028s | 668060 KiB |
| Direct MP4 A,B, 1 fps sampling | left→right | “The object moves to the right.” | 6.246s | 667896 KiB |
| Direct MP4 B,A, 1 fps sampling | right→left | “The object moves from the left to the right.” **Wrong** | 5.385s | 667984 KiB |
| Rust adapter actual runtime/weights, A,B | schema-valid hypotheses with frame indices and hashes | Exit 0; red circle on white background twice, both `[0,1]`; no motion claim; trust `untrusted_model_hypotheses` | 6.968s | 714100 KiB |

Conclusion: actual offline model inference and strict Rust adapter execution verified. For the small model, color+shape 3/3, explicit position 2/3 (right failed), paired direction 1/2 for PNG and 1/2 for MP4. A correct forward answer by itself is not evidence of temporal reasoning when the reversed control fails. Offer as optional assisted visual hypotheses only; never use as independent measurement or all-frame semantic review. `--video-fps 1` is runtime sampling; it is not continuous viewing. Rust adapter is deliberately sampled-frame only and has no hard network sandbox by itself; the pilot wrapper provides that additional control.

## Qwen3-VL-2B comparison

[Official Qwen3-VL-2B-Instruct-GGUF](https://huggingface.co/Qwen/Qwen3-VL-2B-Instruct-GGUF/tree/52d6c8ffea26cc873ac5ad116f8631268d7eb503), pinned revision `52d6c8ffea26cc873ac5ad116f8631268d7eb503`, Apache-2.0. Q4_K_M model 1,107,409,952 B SHA-256 `089d75c52f4b7ffc56ba998ffc50aae89fcafc755f9e7208aacca281dca6c2ae`; Q8_0 projector 445,053,216 B SHA-256 `f9a68fabba69c3b81e153367b2c7521030b0fa8bb0de400c9599c8e6725f9c82`. Identical original PNG/MP4 inputs and questions, same runtime and sandbox, two CPU threads, 2,048-token context (Smol CLI 1,024), request wall cap 90 s, max virtual address 4 GiB. Model warning about grounding at least 1,024 per-image tokens was not suppressed; these tests do not establish OCR, accurate spatial grounding, or larger frame batch memory.

| Case | Expected | Qwen response or outcome | Wall | Max RSS |
|---|---|---|---:|---:|
| Still A | red circle on left | “The shape is a red circle, and it is on the left side of the image.” | 4.474s | 2544204 KiB |
| Still B | red circle on right | “The shape is a red circle, and it is on the right side of the image.” | 4.793s | 2544292 KiB |
| Still C | blue square at top | “The shape is a blue square, and it is located in the center of the image.” Position inaccurate under strict scoring | 4.436s | 2544412 KiB |
| Explicit location A | left | “left” | 3.828s | 2544404 KiB |
| Explicit location B | right | “right” | 3.790s | 2544232 KiB |
| Explicit location C | top | “top” | 5.427s | 2544228 KiB |
| PNG sequence A,B | left→right | “The red circle moves from the left side of the image to the right side.” | 9.100s | 2547844 KiB |
| PNG sequence B,A | right→left | “The object moves from the right side of the image to the left side.” | 9.914s | 2548212 KiB |
| Direct MP4 A,B, 1 fps sampling | left→right | “moves to the right” | 4.280s | 2546388 KiB |
| Direct MP4 B,A, 1 fps sampling | right→left | “moves to the right” **Wrong** | 4.287s | 2545712 KiB |
| Rust adapter actual runtime/weights, A,B | schema-valid hypotheses with frame indices and hashes | Exit 0; one composition claim describes first frame correctly then trails off after “and its x,”; no motion claim; trust `untrusted_model_hypotheses` | 10.158s | 2561056 KiB |

Color+shape 3/3 for both. Qwen explicit location 3/3 vs Smol 2/3; broad combined position 2/3 vs Smol 0/3. Qwen ordered-PNG direction 2/2 vs Smol 1/2, but direct MP4 at 1fps was 1/2 in both. The paired reversal is a counterfactual, not a population accuracy estimate. Real Rust bridge speaks strict schema with both models, but schema acceptance does not guarantee completeness, grounding, or motion reasoning. For this workload use optional Qwen sampled-PNG hypotheses if ~2.45 GiB observed runtime RSS is acceptable; keep deterministic decoder PTS and measurement authoritative. Native-video semantic support is not demonstrated reliably by this pilot, and decoded timestamps come from the decoder, not model guesses.

Additional direct MP4 at **2 fps** sampling (500 ms timestamp interval): forward “moves to the right” 6.309 s / 2,545,804 KiB; reverse also “moves to the right” 4.228 s / 2,546,264 KiB. Direct-video reverse failure persisted; increasing this sample-rate flag did not resolve it on the fixture. The native media decode used the experimental llama.cpp interface. The correct ordered-image comparison does not imply reliable analysis of a longer clip.

## Reproduction order

Place the verified official CPU archive/extracted b13869 and pinned weights in this directory according to the asset filenames documented above. For bridge cases, build separately distributed `motion-local-vision` in adjacent `local-vision-adapter/target/release`; the benchmark never installs or downloads a runtime/model. Run `python3 -B run_pilot.py`, `python3 -B run_controls.py`, `python3 -B verify_fixtures.py`, `python3 -B run_qwen.py`, then `python3 -B run_qwen_video_controls.py`. The first scripts create geometry and video fixtures, and the fixture verifier independently decodes both videos without the model. The JSON files in the portable evidence archive contain the captured stdout (including bridge JSON), timing and RSS; runtime stderr was cropped and sanitized to remove absolute local paths. The original model and runtime artifacts are not included.
