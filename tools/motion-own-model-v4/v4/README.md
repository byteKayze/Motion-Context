# MotionOwn v4 — transfer-robustness experiment (original synthetic only)
**Not a video generator, VLM, direction estimator, or validated general real-video classifier.** No private reference was opened, copied, parsed, transferred or used for fitting. All clips below were built from original analytic geometry, lighting, texture and trajectories on CPU. No third-party model, network or audio.

## What changed from v3
- Original new 128×96 multilayer artistic renderer: light gradients, overlapping outlined translucent/geometric layers and procedurally shaded prop/character silhouettes, stable distributed complex texture, low-light grayscale scenes, easing and subpixel motion before resizing. Known classes share counterfactual seeds inside a split, making results correlated rather than independent real-world trials.
- Six-event taxonomy preserved: hold, local_motion, global_translation, cut, exposure_flash, unknown. Additional unknowns are monotone exposure fade, combined global translation+flash, zoom, partial clipping/occlusion, extreme insufficient contrast, and compound local/global/parallax.
- Raw high-resolution frames actually area-resampled to 64×48. Three separate high-resolution H.264 encode/decode views (CRF18/30/40, bicubic downsample). No synthetic metadata provided as a feature. Each sampled sequence has six frames; evaluation grouping is fixed from original dataset indexing, not learned segmentation.
- 113 observed-pixel features (v3 features plus bounded shared percentile contrast stretch and selected features), 36 tanh units, six outputs, 4,326 learned parameters. Gain capped 8×; contrast stretch shared over entire sequence to preserve temporal exposure shifts. Pure Rust, no ML deps. 60 deterministic SGD epochs; train-only standardization. 41,006-byte frozen text weights, 27-byte gate. Dev-selected gate maximum known score ≥.55 and unknown score <.40; no post-holdout tuning. Gate not calibrated probability.
- Fresh synthetic seeds/families deliberately disjoint: train 20–23 at 5.1M offset (1,088 unique clips ×4 views=4,352 observations), dev 24–25 at 6.1M (460×4=1,840), final new holdout 26–27 at 7.1M (608 clips, 448 known /160 unknown incl 48 extra flat hold). Test generated after fitting/gate calibration. No old evaluation data or private material fed to v4.
- Each actual proof video (CRF18/30/40) has 3,648 frames, 6fps, 128×96, H.264, no audio. Decoded resampling produces exact 608×6 gray8 slices. Each result in each column is the same held-out 608 clip identities under a different codec/resize view, not 4 independent datasets.

## Measured v4 vs frozen v3 (same bytes)
| input | v3 macro F1 | v4 macro F1 | v3 known coverage | v4 known coverage | v3 OOD abstain recall | v4 OOD abstain recall |
|---|---:|---:|---:|---:|---:|---:|
| raw area | .7936 | .9821 | .8884 | .9955 | .8062 | .9625 |
| CRF18 | .7845 | .9871 | .8795 | .9978 | .8062 | .9750 |
| CRF30 | .7884 | .9857 | .8795 | .9955 | .8188 | .9688 |
| CRF40 | .7546 | .9551 | .8750 | .9777 | .8062 | .9312 |

At CRF40, v4 438/448 known accepted (coverage 97.77%), 430/438 accepted correctly (98.17% accepted-known accuracy), 149/160 unknown abstained, 149/159 abstentions correct (93.71% precision). Eight known accepted wrong and eleven unknowns accepted wrong: still RED for high-confidence application. Compound/parallax particularly difficult: only 18/26 abstained at CRF40; combined flash 25/28. Extra flat hold 47/48 accepted correctly. Low-light known test subset correct: v3→v4 56→96/100 raw, 57→98/100 CRF18, 59→99/100 CRF30, 53→89/100 CRF40. This is measured original-synthetic domain transfer, **not evidence that private or general real video improves**. Exact confusion matrices and dev gate details in results-v4.txt and fit-v4.txt.

## Cadence: enforce the timed contract
The model receives no timestamps in its learned pixel features. A native six-frame span can vary 10× across 6/60fps. The low-level pixel-only API is NOT appropriate for arbitrary cadence. Recommended `predict_timed_gray6_v4(raw, pts_us)`, exact 18,432 bytes (six actual row-major Gray8 64×48 frames) and six actual source frame PTS converted by caller to microseconds. The API does no decoding, frame selection, interpolation, fps normalization, frame synthesis or timestamp fabrication. Strict monotonicity and checked subtraction; malformed input errors. Each actual interval must be 125,000–210,000 us and total span 700,000–950,000 us. These conservative support bounds enclose the 6fps training interval; they are not learned calibration. Outside bounds: `CadenceAbstention` unknown/review-required, reason cadence_outside_supported_window, **no fabricated model score**. Within bounds, pixel model can still abstain/misclassify. Use spaced actual source frames around 1/6 s apart if available, without hidden resampling; never silently pass six native high-fps frames as valid. Maintain explicit actual PTS and source-frame index provenance.

Independent original analytic translation (6 model px/s, one world trajectory) on actual decoded H.264 and ffprobe PTS, no fitting:
- 6fps native and spaced 6: global_translation, 833ms.
- Native six at 24/30/60fps: spans 208/167/83ms, all abstain cadence. Frozen v3 native 60fps confidently returned local_motion (.999616); v4 pixel-only native30 returned global_translation, but unsupported timing contract abstains.
- Spaced actual source frames at 24/60fps: global_translation; 30fps: model abstains despite valid timing. In-range VFR model abstains; out-of-range VFR abstains cadence. No incorrect accepted timed classification in this one trajectory, but 2 model abstentions within support show RED cadence/codec coverage. No general pacing guarantee.
- **Critical actual decoder discovery:** ffmpeg default rawvideo conversion on a VFR source of six frames emitted 58 frames (178,176 bytes) while ffprobe had six timestamps. QA corrected output with `-fps_mode passthrough` and verified exact frame count/PTS before evaluating. Use equivalent no-synthetic-frame path, not default CFR. 10/10 timed contract checks passed; exact result JSON and independent source generator included.

## Reproduction and integration
Rust 1.101.0, FFmpeg 7.1.6, Python 3 for measurement/test harness only. Cargo release offline, no third-party Rust dependency. New clean directory:
```sh
cargo test --release --offline --bin motion-own-transfer
cargo build --release --offline --bin motion-own-transfer
sh v4/reproduce.sh
python3 v4/cli-test.py
rustc --edition 2021 -O --test v4/inference/transfer_inference.rs -o v4/inference/module-tests
v4/inference/module-tests
rustc --edition 2021 -O v4/inference/parity.rs -o v4/inference/parity
v4/inference/parity v4/test-40.gray > v4/inference/module-parity.txt
python3 v4/inference/parity.py
python3 v4/cadence-test.py
```
Original raw inputs generated locally from deterministic source, not shipped. Proof videos are original synthetic and silent. Hashes of all generated data are in data-SHA256SUMS.txt; codec build differences can affect bytes. Frozen v3 comparison uses included v3 inference-only source and weights, no v3 refit.

Integration folder `v4/inference/`: copy exactly transfer_inference.rs, weights-v4.hex, gate-v4.txt, LICENSE-MIT in same directory. API has no file/network I/O, no training or CLI dependency; immutable frozen weights are loaded via include_str+OnceLock, strict shape. Mandatory `trust: untrusted_model_hypothesis`, `review_required:true`; never claim true direction or verified content. Raw API explicitly experimental; timed API recommended.

Actual validation: six Rust binary/module-inclusion tests, 3/3 standalone timed module tests, 86/86 CLI assertions, 140/140 CRF40 actual decoded predictions parity at 6-decimal score display between CLI and embedded pure Rust model, repeat training reproduced weight+gate byte-identical. Fit/dev 5.119s peak RSS 23,388 KiB; evaluation (four views both models) 2.185s/12,736 KiB; 30 fresh-process v4 CLI median 2.529ms, p95 4.608ms, peak max RSS 8,876 KiB including fork/exec/model-load but no decode or user device. Test only fixed synthetic clips on cloud Linux CPU.

## RED and limits
No user references examined or tested, no natural video validation, no guarantee of production transfer. Pixel-only silhouette/grayscale, low spatial resolution, sparse observed interval, no semantics or temporal direction, no audio, no optical-flow ground-truth, no motion outside selected frames. Similar-looking compound events can be confused. All results remain optional hypotheses for human review, never automated acceptance or replacement of independent film QA. We did not tune using any real reference or final holdout.
