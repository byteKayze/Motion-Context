# Spatial motion path (opt-in)

Apply the minimal patch to current project root with `patch -p1 --dry-run --fuzz=0 < ../spatial-motion-path/spatial-motion.patch`; if clean, apply the same command without --dry-run. Copy `spatial_motion_smoke.py` into `tests/` alongside protocol_smoke.py. The main project was not edited. No new dependencies.

## Contract
For an incoming keyframe only:
```json
{"time_ms":700,"x":220,"y":170,"easing":"cubic_in_out","spatial_bezier":[40,20,180,20]}
```
The array contains **absolute canvas pixels** `[c1x,c1y,c2x,c2y]` using the top-left untransformed box anchor. x bounds are [-2*canvas width, 3*canvas width]; y bounds are [-2*canvas height, 3*canvas height]. All coordinates finite. Four control values required, no null/strings. First keyframe has no incoming segment so field invalid there. No inheritance: omitted field on next segment means ordinary linear spatial interpolation with its own temporal easing. Legacy pose representation remains unchanged and cannot carry this keyframe-only field. Both shape and image layer schemas inherit the shared keyframe schema.

Temporal easing maps normalized segment time to the curve parameter; spatial coordinates evaluate true cubic using de Casteljau. Scale, opacity and rotation retain the original interpolation. No automatic tangent matching or arc-length parameterization claim. Exact stored poses returned at boundaries, same hold semantics as existing keyframes. Endpoint/control-point convex hull remains inside coordinate bounds. Existing per-frame scale/rotation/clip/raster complexity bounds are unchanged, since changing position cannot expand a layer's per-frame extent or canvas work.

## Why this isn't redundant
On the independent test curve, straight endpoint interpolation differs by up to 112.88px from the eased spatial curve. Twelve uniformly sampled position keyframes with linear interpolation approximate it to max 6.97px and introduce piecewise tangent changes. The new optional cubic requires two keys, specifies the intended continuous curve exactly between them, and keeps independent timing control. More carefully chosen samples can improve the approximation; this is a measured specific example, not universal superiority.

## Tests
In the isolated copy:
```sh
cargo test --locked --offline --bin motion-mcp spatial_
cargo build --release --locked --offline
python3 tests/spatial_motion_smoke.py target/release/motion-mcp --baseline ../baseline-mcp
```
The old binary used for the parity oracle is pinned in BASELINE.sha256. It is not a distributable dependency. On latest main build, run smoke using a pre-patch build as baseline. All actual test assets are generated on the fly, no source references or sound. See smoke.log and unit.log.
