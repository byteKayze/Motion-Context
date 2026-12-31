# Original Motion-Design Holdout 0.1 — 30 authored 2D clips
**Exploratory own-data benchmark. Not natural footage; not a user-reference benchmark; no claim of generalization or visual understanding.** 30 original silent 256×192 H.264 CRF23 one-second clips created in Python/Pillow with vector geometry, multilayer compositing and independent art directions. No imported references, assets, fonts, music, online model, or user content. The design is intentionally more structured than prior training scenes; still authored synthetic 2D, small, and not a representative sample of real motion design. All five design families are test-only; no calibration or training split uses them. Family-level grouping is fixed: 6 clips/family, each with a unique seed and authored event, not six crops from one source.

## Frozen before evaluation
- Five design families: paper-cut city; signal glass dashboard; orbital atlas; paper theatre; gel poster. Each has one stationary composition, localized prop/needle/character motion, camera-wide global translation, a hard scene cut to a different authored scene, transient full-frame flash, one out-of-vocabulary mechanism.
- Macro/wide views alternate independently of mechanism; 15 clips/view. Macro is fixed zoom 1.38×, wide 1×; not a label. Local motion changes only an independent element while camera stays stationary; global translation moves the crop across all scene layers. Exact event labels are declared by source program. Hard cuts use alternate authored family destination explicitly recorded; five cuts were revised for unambiguous hard replacement **before** freeze and before any inference. No tuning or alteration since freeze.
- OOD (one per family): gradual glow with no recovery, equal-luma chromatic change, zoom/rotation, masked wipe reveal, mixed parallax/local/glow.
- Actual ffprobe source count 810 video frames, 24 or 30 fps. Every clip has exactly one video stream, no audio. Decode with ffmpeg `-fps_mode passthrough`, not default CFR, downsample bicubic to 64×48 Gray8; exact decoded frame byte counts and strict actual PTS checked. Six source indices per clip, actual PTS 0,166667,333333,500000,666667,833333 µs (integer microsecond conversion from exact source ticks/timebase); 180 source samples. No frame interpolation or synthetic timestamps. All fall within v4 conservative timed contract. `frozen-ground-truth.json` contains source-frame index, raw PTS ticks, timebase, microseconds, labels, family/view, source and six-frame gray SHA. `FREEZE.sha256` hashes author.py, plan, freeze code, ground truth, contact sheet, all 30 actual source videos and all 30 gray samples (65 entries) before any model use; manifest SHA:
```
1c83f0d7d934fe26e9aa68767d66c7b29f15c3565e10ce6d15b32c1202559e7d
```
Manifest checked before and after untouched model inference. Contact sheet generated from actual decoded source frame at half second, not proof of motion by itself; individual silent clips supplied. No model or gate changed, no training or selection using results.

## Results (n=30, 25 known / 5 unknown)
| Frozen model | Macro-F1 (6 classes) | known coverage | accuracy among accepted known | OOD recall | abstain precision |
|---|---:|---:|---:|---:|---:|
| v3 untouched | .9327 | 25/25 = 100% | 24/25 = 96% | 4/5 = 80% | 4/4 = 100% |
| v4 untouched + timed contract | .7069 | 23/25 = 92% | 19/23 = 82.61% | 4/5 = 80% | 4/6 = 66.67% |
| reject all baseline | .0476 | 0/25 = 0% | undefined | 5/5 = 100% | 5/30 = 16.67% |

Full confusion matrices (rows truth, columns prediction, order hold/local_motion/global_translation/cut/exposure_flash/unknown):
```
v3:
hold                5 0 0 0 0 0
local_motion        0 5 0 0 0 0
global_translation  0 1 4 0 0 0
cut                 0 0 0 5 0 0
exposure_flash      0 0 0 0 5 0
unknown             1 0 0 0 0 4

v4:
hold                4 1 0 0 0 0
local_motion        0 5 0 0 0 0
global_translation  0 3 0 0 0 2
cut                 0 0 0 5 0 0
exposure_flash      0 0 0 0 5 0
unknown             1 0 0 0 0 4
```
**RED:** v4 improves on its new training-style synthetic scenes but reverses on independent authored designs, especially translation (v4 0/5 vs v3 4/5). V4 called paper-city, orbital-atlas and theatre camera translations local; signal-glass and gel translations unknown. One static gel hold called local. Both accepted all five local motions, hard cuts and flashes correctly; both rejected glow, zoom/rotation, wipe, mixed parallax. Both misclassified chroma-only OOD as hold. Macro known v3 12/12 correct vs v4 10/11 accepted; wide v3 12/13 vs v4 9/12 accepted. Wide/macro not balanced by all individual mechanisms; counts small and descriptive only.

Chroma diagnostic after **actual H.264 decode and 64×48 resize**: first-to-last mean gray absolute difference 0.0791/255, just 5/3072 gray pixels differ >3 codes, while RGB has 118/3072 pixels max-channel difference >10, mean RGB channel delta 2.883. This is absent observation information, not something a confidence threshold can reliably repair. Original target explicitly chromatic and equal-luma; grayscale cannot distinguish reliably from hold. Future evaluation needs actual RGB input for chroma-only events, and global spatial coherence over authentic scene surfaces, not threshold tuning on this benchmark.

Actual wall: 0.194 s for 60 fresh model CLI invocations plus Python wrapper, peak wrapper RSS 12,120 KiB (excludes video decoding and generation). Not per-request runtime or user hardware benchmark.

## Reproduce / limitations
Python Pillow 13.0.0, FFmpeg 7.1.6, Linux x64; prior MotionOwn model source releases v3 and v4 required for executable/module comparison. Frozen expected model hashes checked:
- v3 weights 623bc19973bb88e307c9d6d4a9cdbec38366684987fc05cb5a268bc7d88eb838; gate cded9facb659c64e0eb64388c6e4ac357cbd027994bddbdbb30c49c219d0e009.
- v4 weights 6398c5540167e5f82032884e3fc13d176f02c148fda5de00e113fbc4aceaf305; gate e9454fe37693706b65c659481398a51d8f6d3d4b70153c81486ea7d3603e59ee; timed module 11fd9e8ff9a873de3f2e8553fb40489e903f05c53e0a512552426967eed6793f.
- `evaluate.py` references the compiled executables in the parent own-motion-model tree (`target/release/motion-own-selective`, `v4/inference/parity`), whose source/build instructions are in corresponding model release archives; no models or executables bundled here. All actual test sample bytes supplied to permit identical evaluation without regeneration.
- Verify archived data with `sha256sum -c FREEZE.sha256`. For reproduction, copy scripts only to a new clean design-benchmark directory, run `python3 author.py` then `python3 freeze.py`. Encoder differences may change byte hashes; never overwrite frozen result or adjust expected hash silently. To run immutable archived data: place directory under original own-motion-model tree, ensure pinned builds and weights, run `python3 evaluate.py` in a fresh copy without results.json. It checks full manifest and model files pre/post, refuses duplicate evaluation output file, preserves untouched v3 and v4.
- Exact per-clip scores, abstentions, matrices, per-family and macro/wide grouped metrics: results.json and results.txt. Reject-all included to reveal coverage tradeoff. Softmax values uncalibrated. Every model result is an untrusted hypothesis requiring human review.
- This is small independent original-graphics exploration (five family designs, not random representative population, one OOD mechanism per family); no claim about natural video, unknown classes beyond these five, complex user motion footage, or real production usefulness. Prior private-reference result remains a separate RED, not evaluated here. Do not select one model globally based on this small domain.
