# MotionOwn RGB v5 — original seven-category learned model

**Experimental own-data CPU classifier. Not full VLM, video generator, optical-flow proof, direction estimator, or validated natural/real-video product.** No prior private reference, downloaded model, external ML dependency or music used. All train/dev/test sources are original 2D analytic geometry/artwork. Earlier frozen 30 own motion-design clips motivated RGB and coherent-shift features, never entered train/dev, and were evaluated only after immutable new-model final test.

## Model / evidence

New 189-feature MLP 189→44 tanh→7 outputs, 8,675 learned parameters, deterministic SGD/standardization trained only on fresh data. 113 grayscale statistical/contrast features from previous method, 40 temporal RGB max-channel/opponent-color/delta statistics, 36 bounded patch-coherence features over three time pairs (common crop, exposure-centered shift residual, nonzero alignment support, texture coverage and residual). RGB permits color-only changes that grayscale cannot observe; patch consensus permits global-vs-local differentiation, not densely measured optical flow or direction. 60 epochs, no external model or online dependency.
Labels, fixed order: hold, local_motion, global_translation, cut, exposure_flash, chroma_change, unknown. Chroma_change means observed chromatic composition change with little/no grayscale/geometric change, not semantic interpretation. Unknown is learned on enumerated mixed/ambiguous mechanisms. All outputs untrusted hypotheses, mandatory human review; softmax uncalibrated. Frozen gate known minimum .00, unknown score ≥ .50 or unknown argmax abstains, determined by grid on separate dev only. No threshold tuning after final test.

Fresh seeds train 12M, dev 14M, test 16M. Train primary families 0–5, separate dev 6–7, final test 8–11. 756 original source clips ×3 views (raw area-resample + actual H.264 CRF18 and CRF32 decoded/bicubic resize) =2,268 fit observations; dev 196×3=588. Training and dev source sequences use actual 6fps sample windows. Frozen weights/gate and source/plan hashes saved before final test generation. Final test: 224 wholly new source-clip identities, 32 per class, real source CFR24/30, varying authored-style layered scene motifs and macro/wide crop, H.264 CRF18/30/40. Actual ffprobe 6,048 source video frames, all silent, 1,344 actual selected frames with integer PTS conversion; no hidden interpolation/CFR duplicates; decode -fps_mode passthrough, RGB24 bicubic 64×48, exact byte count. 452-entry test manifest frozen before inference (SHA b692087f3eb67c66f9d90242e42ca4253f4dda52dde5564a9153dd0c20315cfd). No held-out clip/seed used for training or calibration.

**Family overlap caveat:** primary families disjoint, but hard-cut destination is next renderer family and crosses split boundary: train5→dev6, dev7→test8, test11→train0. Thus not strictly unseen motifs for all test clips, despite no duplicated seed/clip. Explicit post-hoc diagnostic excluding all cuts and entire dev-exposed primary family8 leaves 144 clips in renderer families9–11 entirely unseen even as cut destinations. v5 95/96 common known correct (global24/24) vs v3 93/96 (global21/24), v4 70/96 (global4/24); v5 chroma23/24 (one false hold), OOD24/24. This subset was not preregistered and is diagnostic only; full 224 frozen final remains primary result. See family-overlap-audit.json.

## Frozen blind final results (224 independent source identities)
| Metric, shared 5 known + non-common | v3 | v4 | v5 |
|---|---:|---:|---:|
| normalized 6-class macro F1 | .8167 | .6722 | .9883 |
| common known total correct | 154/160 | 125/160 | 159/160 |
| common known coverage | 159/160 | 142/160 | 159/160 |
| accuracy among accepted common known | 96.86% | 88.03% | 100% |
| global translations correct | 26/32 | 5/32 | 32/32 |
| chroma false hold (out of 32) | 30 | 27 | 1 |
| explicit chroma_change correct | unavailable | unavailable | 31/32 |
| true unknown abstention | 23/32 | 25/32 | 31/32 |

Both frozen v3/v4 use **the exact grayscale conversion from the same decoded RGB samples** (integer Rec.601 approximation), and same verified valid PTS window as v5. Their taxonomies lack chroma_change. Normalized 6-class table maps actual and predicted chroma_change to unknown/non-common solely for comparability; a correctly identified v5 chroma event is **not** abstention. Report the true unknown and true chroma above separately. No post-test thresholds. Reject-all normalized macro F1 .0741, zero known coverage, 64/64 non-common detections (vocabulary-compatible but useless as sole policy). Exact 7-class and normalized matrices, by family/CRF/macro-wide metrics and per-clip scores in results-v5.json.

V5 seven-class macro-F1 .9866, known coverage191/192, accepted-known accuracy190/191=99.48%, true unknown recall31/32=96.875%, unknown precision31/32=96.875%. It missed one local (abstained), one chroma (false hold), and one unknown compound (accepted global). True result matrix (rows actual, columns predicted, label order above):

    hold                32  0  0  0  0  0  0
    local_motion         0 31  0  0  0  0  1
    global_translation   0  0 32  0  0  0  0
    cut                  0  0  0 32  0  0  0
    exposure_flash       0  0  0  0 32  0  0
    chroma_change        1  0  0  0  0 31  0
    unknown              0  0  1  0  0  0 31

**RED** zero-chroma-false-hold goal not met: original CRF40 lantern clip test-9-01-5 confidently labeled hold (.9839), although 83/3072 decoded RGB pixels max-channel delta >10 and mean RGB delta .379 vs mean gray .104; visible signals small and lost by aggregation, not completely absent. Compound CRF30 stairwell unknown accepted global (.693628); lantern local CRF40 abstained (.600485 unknown). Preserve failures; do not tune on test.
**Already-seen diagnostic only**: after frozen blind 224 evaluation, v5 on original prior 30 authored designs common23/25, global5/5, explicit chroma1/1, unknown4/4; prior v3 common24/25. Earlier designs motivated architecture, so not independent and cannot justify universal superiority. Prior private real-video RED remains untested by v5. No user refs examined.

## Integration API, physics/cadence contract

Copy v5/inference/{rgb_inference.rs,weights-v5.hex,gate-v5.txt,LICENSE-MIT} into same source directory. No I/O, network, training or external dependencies, immutable embedded bit-valid model cached via OnceLock. Recommended:

    predict_timed_rgb6_v5(raw: &[u8], pts_us: &[i64]) -> Result<TimedPrediction,String>

Exactly 55,296 interleaved RGB24 bytes: six 64×48 row-major frames. Six actual source timestamps converted to µs via caller exact rational ticks; strictly increasing with checked delta/overflow. Interval bounds 125–210 ms, total 700–950 ms (conservative support, not learned time calibration). Outside bounds → CadenceAbstention, label unknown, reason cadence_outside_supported_window, review_required:true, trust:untrusted_model_hypothesis with NO fabricated scores. Invalid size/PTS errors. In-range returns label, scores[7], abstained, review_required:true, trust, max_softmax_uncalibrated. No source decode, frame selection, interpolation, fps normalization or timestamp fabrication. Low-level predict_rgb6_v5 is experimental and lacks cadence guard. V3/v4 comparison CLI accepts only bytes; evaluator validates timing from actual provenance before each comparison and matches seven scores to timed v5 module. Native high-fps six consecutive frames outside support should abstain; use actual timestamp-spaced source frames, not synthetic interpolation. Mandatory review remains even inside contract.

## CPU measurements and reproducibility

Train generation 10.905s / peak RSS 18,432 KiB, dev generation 2.233s / 17,792 KiB; actual video encoding separate. Fit and dev together 4.678s / peak RSS 5,492 KiB; repeated fit 4.645s and exact same weights/gate bytes. Final test generation 22.903s / 40,448 KiB and source-decode/PTS freeze 36.669s / 37,236 KiB. 224 frozen CLI evaluations (all models) + timed v5 parity wrapper 1.368s / 12,840 KiB; 224/224 labels/trust/seven displayed scores identical to timed module. 9/9 Rust binary tests (including embedded old model checks), 3/3 standalone module tests including malformed/short cadence, 48/48 actual CLI/module assertions, 30 fresh timed v5 process calls median 2.592ms, p95 3.789ms, max RSS 9,796 KiB including fork/exec/model-load; no decode, Linux cloud CPU, not user hardware or real-video latency. Rust 1.101.0, FFmpeg 7.1.6, Pillow 13.0.0, Python 3. No third-party Rust dependency.

Raw train/dev/test RGB datasets omitted to keep archive portable; all 224 original test silent proof videos, exact test labels, source ticks, timebase, RGB hash included. Source generator independent of prior data. To verify archive manifest, then restore exact test samples without changing labels/weights:

    sha256sum -c MANIFEST.sha256
    python3 v5/restore-test-samples.py
    cargo test --release --offline --bin motion-own-rgb
    cargo build --release --offline --bin motion-own-rgb
    rustc --edition 2021 -O --test v5/inference/rgb_inference.rs -o v5/inference/module-tests
    v5/inference/module-tests
    rustc --edition 2021 -O v5/inference/parity.rs -o v5/inference/parity
    # In a fresh evaluation copy without existing v5/results-v5.json:
    python3 v5/evaluate.py
    python3 v5/cli-test.py

Restore verifies actual PTS and exact sample SHA; encoder/decoder build differences fail closed. For independent refit, delete only copied plan files in a clean reproduction directory (never original freeze; train/dev source writes refuse overwrite), run sh v5/reproduce-fit.sh. Frozen weights/gates should compare byte-for-byte, no test files enter fit. Test generation can also be reproduced in a clean tree with python3 v5/generate.py test followed by python3 v5/freeze-test.py; container encoding may differ by environment and must be honestly rehashed. Old authored diagnostic script requires earlier own holdout archive and final v5 results already present; its output is included but prior 30 source videos are not bundled here.
