# Opt-in temporal motion blur (CPU, original scene)
 
Isolated feature; current project untouched. No new dependencies. Apply with:
 
```sh
cd motion-mcp/project
patch -p1 --dry-run --fuzz=0 < ../temporal-motion-blur/temporal-motion.patch
patch -p1 --fuzz=0 < ../temporal-motion-blur/temporal-motion.patch
cp ../temporal-motion-blur/temporal_motion_smoke.py tests/
```
 
## Schema and timing
 
Optional plan-level field:
```json
"motion_blur": {"shutter_angle": 180, "samples": 4}
```
 
Angle is finite 0..180 degrees; sample count integer 2..4, both explicit. Omitted field or angle 0 takes the original single-sample rendering path. Other fields, null, fractions for sample count, invalid angle are rejected. No schema change for layers, no frame count/fps modification. Existing no-overwrite publication preserved.
 
For an output pose at t = i/fps, evaluate N equally spaced **midpoints** within exposure interval of duration (angle/360)/fps centered on t. Clamp sample times to outer timeline [0,duration]; first frame holds scene start for any negative samples rather than extrapolating. The final output frame remains at (frames-1)/fps, not duration, and sample times may extend beyond that last frame PTS within the actual timeline. Individual pose holding and all easing/keyframes/curves remain unchanged.
 
Each sample is a complete composited scene (same background, shape/halo, alpha PNG, clips, text masks, layer order). Average each rounded RGB8 channel of those finished samples, not independent partially transparent layers composited after averaging. One u16-per-channel accumulation buffer reused across frames; maximum 4×255=1020. Stationary scene pixels exactly preserved before encoding. The existing renderer's sRGB-assumed byte-space convention is preserved; this is **not linear-light or continuous shutter integration**, and discrete samples may yield ghost silhouettes at very rapid speeds (4 samples do not imply photorealism). No frame interpolation, optical flow, shader, or imported geometry. Avoid blur on scenes where sharp text is crucial, or lower shutter; this scene-wide setting also affects moving text.
 
## Work caps
 
All sample work is bounded by the original geometry/image/text budget constraints multiplied by actual samples-per-frame (400M shape visits, 160M image visits, 160M text-mask pixels). In addition, positive shutter requires `width*height*frames*(2*samples+1) <= 700,000,000` full-canvas pixel passes (render/accumulate each sample + resolve). This conservative cap prevents merely enabling blur from multiplying existing full-canvas work without limit. Scratch allocation max 2×RGB bytes (~12.44MB at 1920×1080); existing RGB buffer reused and no frame history stored. No added scratch when disabled. Example 1920×1080/60fps/1s: 2 samples accepted, 4 rejected. Break longer plans into shorter original segments (careful on shutter boundaries) or lower fps/resolution/sample count, rather than weakening caps.
 
## Validation
 
```sh
cargo test --locked --offline --bin motion-mcp
cargo build --release --locked --offline
python3 tests/temporal_motion_smoke.py target/release/motion-mcp --baseline ../temporal-motion-blur/baseline-mcp
python3 tests/temporal_motion_smoke.py target/release/motion-mcp --baseline ../temporal-motion-blur/baseline-mcp --era inline
```
 
44/44 Rust tests on isolated project; raw exact stationary pixels, independent dwell/coverage oracle, first/last holds, exact zero parity and per-sample occlusion. Actual H.264 MCP raw decode: native 30/60fps, all exact rational PTS, nonzero shutter streak width grows accurately, centroid max <0.1px, stationary ROI byte-exact at 30fps and ±1 decoded byte at 60fps (compression). Transparent PNG with clipping and opaque lower layer tested. Old/absent/zero output decoded parity 90/90, no overwrite. 17/17 invalid or over-budget plans rejected via *both* validate and render, no partial files. All tests are original synthetic monochrome geometry/RGBA, not source footage; no audio. See smoke.log and smoke-inline.log. 
 

Performance probe is end-to-end render plus native probe for original 1280×720 60fps 1s, one rounded rect in motion and stationary rectangle, interleaved one/four samples over three runs each. One isolated pass is not hardware guarantee; measure locally if needed. The test only samples one modest scene. No GPU promises.
