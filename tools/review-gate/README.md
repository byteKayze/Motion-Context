# Evidence-first review gate
Collect a bounded review packet through **real local MCP** calls and independent ffprobe source PTS. It records source SHA, actual dimensions/frame count/rate/duration, audio presence, native byte-hash decode, actual individually decoded PNGs at declared scene anchors, duplicate count (not a defect by itself), and optional audio loudness. No arbitrary aesthetic rating. CFR original rendered clips only, <=600 frames <=30 seconds <=500M source pixels. Split longer sequences; VFR references remain supported by existing tools, not this CFR review contract.

The SPROCKET example and regression script are in pinned QA. [Materialize QA safely](../../docs/qa-materialization.md) first, or supply your own authorized clip and review plan.

```sh
cargo build --release --locked
python tools/review-gate/review_gate.py collect --binary target/release/motion-mcp --input examples/sprocket/native60/sprocket-original-motion-60.mp4 --plan tools/review-gate/sprocket-plan.json --out sprocket-review
python tools/review-gate/review_gate.py verdict --dir sprocket-review --review sprocket-review/review-template.json
```

When the server advertises visual_quality, the collector includes consecutive overlapping 120-frame analysis windows, 20-frame overlap where possible. Review these candidate/abstention results; they do not prove the absence of a defect. The blank template deliberately returns HOLD even if the technical checks pass. Use a vision-capable reviewer and actual sequential playback, not merely screenshots; write a concrete observation for each required criterion and associate the declared evidence anchors. If a criterion fails, record the correction and render a new candidate. Recollect all evidence against its new SHA; never reuse an old receipt. The checker validates receipt and media/PNG hashes and presence of review claims, not their subjective truth. The most permissive outcome is `reviewer_attestation_complete`, **not** automated creative approval. Text-only reviewers and missing/unknown/failed observations produce HOLD. Audio claims require actual listening; loudness alone is not synchronization or intelligibility.

Regression: `python tools/review-gate/smoke.py --binary target/release/motion-mcp`. 12 real CLI checks including 60 original rendered frames, empty/text-only/failed/missing review, wrong anchor, wrong resolution, mutated source/image and invalid plan. Synthetic test attestations are not real creative acceptance. SPROCKET real run: 450/450 exact PTS, 7 actual PNGs, technical PASS, empty review HOLD.

## Optional manual landmark evidence

Use [landmark evidence](landmark-evidence.md) to measure declared, manually marked native-frame geometry and uncertainty after `collect`. It does not replace creative review, does not run a model and does not change the existing gate. The optional helper and its generated silent regression are Python standard-library tools.
