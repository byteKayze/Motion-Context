# Reference analysis (local, evidence-first)

## Three distinct passes per supplied reference
Record attachment identity and bytes/hash once. Identical bytes can share a decode cache; record underlying duplicate source explicitly, do not treat it as additional independent evidence. Preserve a review ledger for every submitted entry.

1. **Continuous playback:** observe the entire clip in chronology at actual playback rate; note story beats, dominant rhythm, scene boundaries, overall camera/layer motion and audio presence. Do not claim playback if only still frames or metadata were accessible.
2. **Dense visual inspection:** select actual full-resolution or useful high-resolution individual frames at transitions, holds and moving intervals. Use short original-speed and slow segments where a model can actually consume video; inspect every frame locally around rapid transitions if necessary. Track exact original PTS and frame areas, mask, focal point, typography, direction, velocity, easing estimates. Never rely on microscopic contact sheets. The source remains available on-demand at original resolution; do not artificially enlarge lower resolution sources.
3. **Independent reconciliation:** revisit the entire observed evidence, compare candidate cut times/visual notes with frame data and audio/sync measurements, check for alternate explanations (flash versus cut, motion versus shake, intentional hold versus frozen export). Where feasible ask a second reviewer not primed with conclusions. Record measurement, observation and inference separately, resolve or disclose disagreement. A missing modality remains unavailable.

Record pass identifiers, coverage interval(s), mode (actual_video, ordered_individual_frames, measured_only, unavailable), actual decoded samples and unreviewed gaps. All three statuses can be complete only if the stated modalities were truly inspected; repeated extraction cannot stand in for repeated analysis. No source media is published; only generalized techniques and authorized evidence summaries.

## Observation record
One row per shot, plus spans for transitions and moving layers:
- source_id/hash, start/end timestamps and frame indices, representative frame references;
- visible subject, composition (normalized boxes, alignment, negative space), type role, weight/scale/line breaks, palette, texture, mask/occlusion;
- motion: property, start/end states, path, direction, duration, holds, ease family, observed velocity/acceleration, anticipation and overshoot. Record estimated curve as estimate, not exact designer parameter.
- edit: cut/dissolve/match/whip/other, transition purpose, continuity and rhythm;
- audio: if available, onset timestamps, volume envelope, speech/sound effects distinction and relation to visible events; preserve rights. No transcribing or reproducing a protected musical sequence.
- status measured / observed / inferred / unavailable, evidence timestamps, alternative interpretation.
- generalizable pattern + what *not* to borrow (identity, unique protected content, signature elements).
A reference with an inaccessible file must be marked unavailable rather than described from its cover.

## Model-neutral interface
The local backend can supply bounded JPEG/PNG frames with timecodes and an ordered low-resolution preview (human/vision model), plus text/JSON observations usable by text-only models. Provide precise interval selectors for on-demand dense samples; never dump thousands of frames or whole decoded audio into context. Where a text-only model cannot distinguish style, require human or available vision review rather than fabricating.

Use [observation.schema.json](observation.schema.json) for portable records. Times are integer microseconds; ranges must satisfy start < end ≤ duration, evidence timestamps inside the source. Validate both schema and relational constraints. Each measured/observed claim requires evidence; inferred/unavailable claims require limitations. A schema-valid claim still requires a genuine corresponding evidence artifact.
