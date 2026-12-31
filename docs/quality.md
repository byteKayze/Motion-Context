# Quality checklist

## Verify the subject and evidence
- Source rights and intended output are explicit. Reference assets aren't published or substituted into a new original scene.
- Duration, dimensions, actual decoded PTS and track availability are measured.
- Inspect chronological preview plus dense frames around transitions. Separate observed, measured, inferred and unavailable. A thumbnail is not proof.
- For VFR, use presentation timestamps rather than nominal frame-rate arithmetic.

## Design and motion
- Intentional visual hierarchy, precise composition, clean geometry and consistent spacing. The subject carries each beat.
- Real licensed fonts; correct script coverage, shaping, kerning, masks and readable hold. Missing glyphs or unapproved fallback are errors.
- Keyframes have finite values and valid time ordering; cubic Bézier solves x(progress) before y. Preserve motion continuity except deliberate cuts or impacts.
- Distinguish intentional holds, flashes, and transitions from detection errors.
- Sound, if present, must be authorized and checked for sync, clipping, and appropriate levels. Don't reproduce a protected melody.

## Actual render
- Decode the final exported media; validate expected duration and frame timing, dimensions, track presence and scene boundaries.
- View the full sequence at normal speed and visually inspect key moments at delivery size. Listen to the audio mix when available.
- Use timestamped defects and specific fixes. Never present a synthetic fixture, static contact sheet, or schema pass as a complete artistic review.
- Benchmark comparable inputs and settings, distinguish author runs and independent runs, document hardware, CPU/GPU, wall-time, peak RAM and failed cases.

## Release gate
A public package contains only authorized source, licenses, and original or redistributable examples. No private references, account information, access credentials or unapproved media. Verify source/archive integrity, real setup instructions, a reproducible minimal example, and the current MCP tool schemas.
