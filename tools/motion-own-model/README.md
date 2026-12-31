# MotionOwn v0.1.0 — собственная модель событий движения на CPU

**Experimental / synthetic-only.** Original Rust model and generated data only. No Qwen, SmolVLM, downloaded model, external ML library, user asset, music, or API. This is a supervised six-category motion-event classifier, not a general-purpose vision-language/video model, detector, generator or renderer.

## Recommended experimental model: v3 selective

Input is exactly **six ordered 64×48 row-major gray8 frames** (18,432 bytes), no container/audio. The caller must decode the source, retain actual per-frame timestamps, and choose six frames without inventing timestamps. Models neither infer direction (left/right) nor know elapsed time; the training fixture uses six frames per second, but the model does not read frame rate. A resize or grayscale conversion can erase small or chromatic movements. Do not equate this output to native video understanding, editing decisions, playback or proof. Every output is `untrusted_model_hypothesis`, `review_required:true`, including apparently confident outcomes.

Labels in fixed order:

1. `hold`: composition stationary, sensor noise/flicker permitted.
2. `local_motion`: a local object trajectory against stationary background.
3. `global_translation`: primarily translational camera/world motion.
4. `cut`: abrupt full-scene replacement.
5. `exposure_flash`: transient global exposure change followed by recovery.
6. `unknown`: abstention, trained on compound or out-of-vocabulary synthetic situations, not a universal catch-all.

Feature extractor observes pixels only: pairwise luma deltas, signed change, 16-bin histograms, 12 tile changes, exposure-centered exhaustive bounded shifts on a common crop, endpoint-vs-jump aggregates, frame luminance/variance/clipping/edge statistics. No seed, class, generator id, file path, metadata or label enters features. 91 features → 32 tanh hidden units → 6 softmax outputs; 3,142 learned weights/biases, train-only feature standardization, deterministic SGD with cross-entropy, 80 passes. The probability-like outputs are uncalibrated softmax scores. The decision selects unknown for argmax unknown, maximum known below selected gate, or unknown score ≥ gate. Gate selected on dev only by fixed grid preferring ≥80% OOD recall and ≥90% known coverage; chosen known minimum 0.00, unknown threshold .35. No claims about calibrated confidence.

### Measured results, v3

Training families 10–13 and seed ranges starting 2,100,000; separate development 14–15/2,700,000; fresh final holdout 16–17/3,300,000. Known classes share counterfactual scene seeds within each split, so trials are not independent population samples. No prior v1/v2 holdout used for training or gate selection. Training: 1,840 original sequences, 3,680 observations including their locally H.264 encoded/decoded counterparts. Development: 780 original sequences, 1,560 observations including decoded versions. Test: 920 distinct sequences, each raw and decoded: 680 known (including 80 extra static low-texture scenes), 240 unknown. Test video ffprobe = 5,520 frames, 64×48, H.264 CRF26, 6 fps, 920 s, no audio. The data stream concatenates six-frame clips; temporal boundaries are fixed and evaluated per clip, not inferred by model.

| frozen result | macro F1 | unknown recall | known coverage | accepted known accuracy | abstain precision |
|---|---:|---:|---:|---:|---:|
| fresh raw | .9903 | 239/240 = 99.58% | 676/680 = 99.41% | 99.41% | 98.35% |
| fresh decoded | .9853 | 238/240 = 99.17% | 677/680 = 99.56% | 98.82% | 98.76% |

Decoded confusion matrix (rows actual, columns predicted, order above):
```
hold                198   2   0   0   0   0
local_motion          4 115   1   0   0   0
global_translation    0   0 117   0   0   3
cut                   0   1   0 119   0   0
exposure_flash        0   0   0   0 120   0
unknown               0   0   2   0   0 238
```
Thus eight known misclassifications among accepted known clips; three known translations abstained; two compound flash+translation unknowns wrongly accepted as translation. Known coverage is the fraction of true known clips not abstained. Accepted-known accuracy excludes unknown clips but counts misclassified accepted known clips. Macro F1 treats unknown as sixth class. All 48/48 monotone fades, 48/48 zooms, 48/48 partial clipping/occlusions and 48/48 extremely low-contrast ambiguous clips abstained; combined motion/flash 46/48. Extra flat hold 80/80 accepted after actual decode. New rotation/shear OOD mechanism not trained or calibrated: 80/80 raw synthetic stress clips abstained; no claim about arbitrary real OOD. An unknown case can visually resemble known, and no classifier can resolve information not in input. The output remains mandatory review and is not an authoritative motion label.

Actual timings on cloud Linux x64 AMD EPYC CPU, no GPU:
* v3 training+dev 4.162 s, peak RSS 52,864 KiB (excludes FFmpeg generation/encoding).
* v3 fresh raw+decoded evaluation plus stress 1.169 s, peak RSS 19,036 KiB.
* 30 separate inference CLI processes on one decoded clip: median wall 2.042 ms, p95 2.708 ms, max peak RSS 9,092 KiB including Python fork/exec, process launch, weight file parsing and feature extraction. No video decode included, no user laptop measurement, one fixed sample.
* Frozen learned weights 29,954 bytes text-encoded bit exact, gate 28 bytes (see actual file); repeat fit produced **identical model and gate bytes**.
* Rust tests 12/12 across historical and selective binaries; standalone module tests 2/2; v1/v2 real CLI 34/34; v3 CLI 86/86 assertions (includes 30 independent invocations); module vs CLI 140/140 actual decoded holdout predictions and six scores identical at six-decimal output precision.

### Honest history (preserved)

V1 known-only 71→24→5 MLP, 1,853 parameters: raw holdout 399/400, F1 .9975; actual H.264 decoded 383/400, F1 .9571. Fixed simplistic heuristic 301/400, F1 .7046; its hold threshold wrongly treats all local motion as hold, so it is only a weak sanity baseline, not a state-of-art competitor. Textureless hold only 12/40; compound/fade confidently mislabeled. V1 training/eval 1.562 s / 4,504 KiB; decoded eval .096 s / 4,508 KiB.

V2 used newly seeded training raw+H264 (2,320 observations), new static low-texture cases and new holdout families 8/9: raw 400/400 macro F1 1.0, decoded 398/400 F1 .9950 (two local→hold), 80/80 additional flat holds raw/decoded, 40/40 extra textureless. Fixed heuristic decoded 297/400, F1 .6976. Training 1.831 s / 28,812 KiB, eval .562 s / 10,476 KiB. Known-class-only OOD still RED: fades and combined situations often confident incorrect labels. Therefore v3 adds supervised unknown with separate gate calibration and new data. V3 cannot be directly compared with 5-class heuristic without defining its abstention policy.

### Integration

Pure Rust module in `inference/`: copy exactly `selective_inference.rs`, `weights-v3.hex`, `gate-v3.txt`, and MIT license into the same source directory. Use `mod selective_inference;` and `predict_gray6(&pixels)`. The module has no file/network I/O, no training code, no dependency except Rust std, embeds the original weights using include_str, validates known bit patterns and dimensions, caches immutable model using OnceLock. Preflight inputs by exact dimensions and ordered actual frame PTS outside this module; never misstate a classification as a real-video result. Weights and gate hashes in `data-SHA256SUMS.txt`.

### Reproduce

Rust 1.101.0, FFmpeg 7.1.6; cargo has no dependencies, builds offline. Python 3 for measurement and verification only. Use a fresh directory; writers refuse to replace existing weights/raw fixtures. The attached compressed proof videos are original synthetic and silent, not a benchmark of actual filmed/user content. The raw datasets are not included in the archive; regenerate from source using commands below. Files with exact hashes listed may differ across encoder builds; verify settings and report differences rather than falsify.

```bash
cargo test --release --offline
cargo build --release --offline
# New v3 session, from clean directory:
for s in train dev test; do
  target/release/motion-own-selective make-raw "$s" "$s-v3.gray"
  ffmpeg -v error -threads 1 -f rawvideo -pixel_format gray -video_size 64x48 -framerate 6 -i "$s-v3.gray" -an -c:v libx264 -threads 1 -crf 26 -pix_fmt yuv420p "$s-v3.mp4"
  ffmpeg -v error -threads 1 -i "$s-v3.mp4" -an -pix_fmt gray -f rawvideo "$s-v3-dec.gray"
done
python3 measure.py target/release/motion-own-selective train train-v3-dec.gray dev-v3-dec.gray new-weights-v3.hex new-gate-v3.txt
python3 measure.py target/release/motion-own-selective evaluate new-weights-v3.hex new-gate-v3.txt test-v3-dec.gray
python3 cli-selective-test.py target/release/motion-own-selective new-weights-v3.hex new-gate-v3.txt test-v3-dec.gray
# Module parity uses original pinned weights and generated decoded test data:
rustc --edition 2021 -O --test inference/selective_inference.rs -o inference/module-tests
inference/module-tests
rustc --edition 2021 -O inference/parity.rs -o inference/parity
inference/parity test-v3-dec.gray > inference/module-parity.txt
python3 inference/parity.py
```

Historical v1: `target/release/motion-own-model train-eval NEW_WEIGHTS NEW_TEST_GRAY`, encode/decode with the same FFmpeg options, then `eval-decoded`. Historical v2: `make-v2-raw train|test NEW_GRAY`, encode/decode, then `train-v2 TRAIN_DECODED NEW_WEIGHTS` and `evaluate-v2 WEIGHTS TEST_DECODED`. V1 snapshot source retained, original v1/v2 weights hex and reports included. All metric logs are exact tool outputs; see `fit-v3.txt`, `results-v3.txt`, and timing/CLI logs.

### Remaining limitations / RED

Synthetic-only, low spatial resolution, simple generated 2D shapes and scene families. Unknown trained categories are enumerated and not evidence for truly novel natural video. No duration or direction analysis; no detection of semantic events, faces, camera trajectory, audio, optical flow beyond bounded simple shift features, natural scenes, complex mixed effects, variable cadence, adversarial input robustness or hardware acceleration. No real user media processing. Keep the model optional and never use this as a release-quality production QA decision gate by itself.
