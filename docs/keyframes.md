# Multi-keyframe shape motion patch

**Use `keyframes-effects.patch`** (rebased against effects-aware `project/src/media.rs`, input SHA `fd13002805790230c99204279d26c3b8c05caec63dece36c73dbd68528dc9a93`). The earlier `keyframes.patch` targets the old pre-effect renderer and must not overwrite clip/glow. The final patch changes only `src/media.rs`; no dependencies or tool count change.

## Semantics

A shape may use **either** the existing two-pose fields (`x0`, `y0`, `x1`, `y1`, `start_ms`, `end_ms`, `easing` and optional paired transforms) **or** `keyframes`, never both. `kind`, `color`, `width`, `height`, and optional `radius`, `clip_rect`, `glow` retain existing meaning. Text and other layers are unchanged. Motion coordinates are top-left of the untransformed shape, scale/rotation around its center. Keyframes do not add mesh morph, arbitrary path, shader, or text shaping features.

- 2–12 keyframes, **strictly increasing** integer `time_ms` in `[0, duration_ms]`, with required `x`, `y` using existing canvas-relative bounds.
- Optional `scale` `[0.1,3]`, `rotation_deg` `[-720,720]`, `opacity` `[0,1]`; if omitted, carry forward previous value; first defaults `1,0,1` respectively.
- Per-segment `easing` belongs to the **destination** keyframe, so the first must omit both easing and `bezier` (there is no incoming segment). Default `linear`; all legacy named easings supported. `cubic_bezier` requires four control values `[x1,y1,x2,y2]` each `[0,1]`; the other easing types reject `bezier`. Intentional hold between keys is obtained by repeating the pose at distinct times (never duplicate timestamps). Rotation is numeric interpolation along specified turns, not shortest-arc auto-wrapping.
- First pose holds from timeline start to first keyframe; final pose holds after last keyframe. Exact internal keyframe samples return stored values. Rendering samples `i*1000/fps` for `i=0..frames-1`, not one extra frame at duration. Therefore a pose specified only at `duration_ms` is a mathematical boundary; to visibly hold it, place the last keyframe earlier.
- All shape effects unchanged. Raster work estimates now bound max scale across all poses and rotated diagonal if any nonzero rotation; this is conservative because eased progress remains in `[0,1]`. Existing halo expansion, antialias pad/rounding, fixed aperture reduction and double-composite limit all remain. Existing legacy area calculation in effects-aware core remains exact.

Example layer (synthetic movement QA, not an artistic showcase):

```json
{
  "kind": "rect", "color": "#F8F9FF", "width": 24, "height": 16,
  "keyframes": [
    {"time_ms":100,"x":20,"y":40},
    {"time_ms":300,"x":80,"y":40,"scale":1.5,"opacity":0.5,"easing":"linear"},
    {"time_ms":600,"x":150,"y":120,"scale":2,"rotation_deg":90,"easing":"cubic_in"},
    {"time_ms":800,"x":200,"y":80,"opacity":1,"easing":"cubic_bezier","bezier":[0.22,1,0.36,1]}
  ]
}
```

Place layer in normal `plan` passed to `validate_tween_plan` then `render_tween`; e.g. width320,height240,fps20,duration_ms1000,background `#000000`. `tools/list` advertises disjoint shape branches via oneOf. Result summary reports `keyframe_layers`. No new output path or write authorization is introduced.

## Integration / conflict handling

`git apply --check ../keyframe-patch/keyframes-effects.patch` on the effects-aware snapshot verified. Apply this patch before image layers or manually resolve later context differences. Specific changed regions: schema `shape_schema["properties"]["keyframes"]` + `oneOf`, `Layer.keyframes` and `ShapePose`/`ShapeKeyframe` helpers, shape parser (new `parse_shape_keyframes` + two-pose compatibility), shape raster budget maximum scale/rotation, summary keyframe count, shape render loop switched from direct endpoint math to `pose_at(ms)`, 6 new Rust tests. Follow-on image/effect changes to those regions must be retained. Do not copy entire isolated file over changed project; patch hunks only.

## Independent verification

Rust 28/28 on exact rebased source (6 new keyframe tests; existing effects/tests retained). Actual H264 verification on binary SHA `b3a491317282866d06b3fbe647233ab8ed36fcb06a178b7df9762b253ec469da` using FFmpeg 7.1.6 and independent dense Bézier lookup + analytic rotated extent:

```sh
python3 tests/independent_keyframes.py ./motion-mcp-keyframe-effects
```

In parent repo, copy `tests/independent_keyframes.py` to `tests/` next to existing `protocol_smoke.py`, and invoke against parent release binary. The suite validates 20/20 actual decoded frames (centroid within 1.2px, rotated AABB within 3.5px, center opacity within 11 RGB levels after lossy H264), including keyframe boundaries and holds; 20/20 pixel-identical decoded frames legacy vs equivalent two-keyframe; same layer clip+glow transformed fill and halo; zero-alpha initial black; 20/20 rejected malformed/ambiguous/over-budget plans via both validate and render, no partial outputs; no overwrite. All inputs are original synthetic geometry, no music.
