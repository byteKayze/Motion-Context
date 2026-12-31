# Evidence and quality gates

## Technical gates (machine checks)
- Decoded frame count, dimensions, expected timing/duration and monotonic presentation timestamps (VFR-aware) and no missing expected track. Distinguish frame duplication in source, intentional holds and export errors.
- Frame/cut candidate report; inspect false positives and negatives manually. Flag unexpected black intervals, freeze, clipped highlights/geometry, alpha halos, accidental cropping, invalid glyphs, illegible text or invisible subject. Some intentionally black/hold segments are expected: compare against storyboard.
- Timeline endpoints, monotonic keyframe order, supported easing, finite numeric values, transform origins and layer ordering; expected audio/video sync expressed in frame/ms tolerance appropriate to brief. Check audio true peaks and level; EBU R128's broadcast target is not a universal social-video mastering target. Use target only if declared.
- Replay real output at normal speed and visually inspect transitions, preserve original media; record objective facts and perceptual notes separately. Verify first/last frames, no accidental placeholder text, title/contact spelling and aspect-safe composition.

- For learned evidence, hold model and thresholds fixed before independent testing; require precision, coverage, negative/ambiguous false acceptance and resolution/codec results. Abstaining is not correctness; a sparse selected series does not prove a continuous event-free interval. See [temporal-evidence.md](temporal-evidence.md).

## Creative review (not reducible to tests)
Score dimensions separately (reject if any critical flaw, no invented overall %):
1. Composition/hierarchy: subject visible, leads attention deliberately.
2. Typography: expressive but legible, hierarchy and correct glyph shaping.
3. Motion: timing, weight, continuity, intention; no visibly jittery or mechanically repetitive easing.
4. Editorial rhythm: shots make sense, transitions earn their use, beats have breathing room.
5. Visual system: consistent palette and contrast, clean masks, detailed geometry, real asset provenance.
6. Audio (if present): intelligible and appropriate, time relation to action, no accidental clipping.
Use observation timestamps and specific revisions rather than generic compliments. No requirement to force effects everywhere or add audio to silent deliverables.

## Primary sources
- FFmpeg ffprobe and filter documentation: https://ffmpeg.org/ffprobe.html and https://ffmpeg.org/ffmpeg-filters.html
- W3C easing: https://www.w3.org/TR/css-easing-2/
- OpenTimelineIO time model: https://opentimelineio.readthedocs.io/en/latest/tutorials/otio-timeline-structure.html
- IBM Carbon motion: https://carbondesignsystem.com/building-blocks/foundations/motion/overview/
- EBU R128: https://tech.ebu.ch/publications/r128/
