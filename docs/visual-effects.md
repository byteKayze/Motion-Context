# Fixed shape aperture and bounded outer glow

Isolated patch for Motion Context. Base `src/media.rs` SHA-256 `3ec26ebbc6ecf9bf37a24c0c45a5cee207325198a184a803189b112afd1760bd`. The patch modifies `src/media.rs` and creates `tests/visual_effects_smoke.py`. No dependency changes, no external assets, no shader/GPU/blur claims.

From the project checkout:

```sh
git apply --check ../visual-effects/visual-effects.patch
git apply ../visual-effects/visual-effects.patch
cargo test --locked
cargo build --release --locked
python3 tests/visual_effects_smoke.py target/release/motion-mcp
```

On an already-built project, recompile before calling the tests. The Python check uses project `tests/protocol_smoke.py`, installed FFmpeg/ffprobe with libx264 and NumPy.

## Optional fields of an existing shape layer

```json
{
  "kind": "rect",
  "color": "#FFBC65",
  "width": 96, "height": 66, "radius": 16,
  "x0": 231, "x1": 526, "y0": 142, "y1": 148,
  "start_ms": 180, "end_ms": 1850,
  "easing": "cubic_bezier", "bezier": [0.24, 0.85, 0.25, 1],
  "rotation_from_deg": -18, "rotation_to_deg": 0,
  "clip_rect": {"x": 304, "y": 92, "width": 290, "height": 182},
  "glow": {"color": "#FF9D37", "radius": 36, "opacity": 0.67}
}
```

- **clip_rect**: shape-local, integer output-canvas coordinates. The rectangle must be strictly nonempty and fully within the current canvas; it does not follow shape transforms. The right/bottom endpoints are exclusive. Both source fill and glow are clipped. Other shapes and text layers are unaffected. No syntax for animated, soft or arbitrary-path clipping.
- **glow**: explicit color `#RRGGBB`, finite numeric radius 1–96 **output pixels** (not object units) and finite numeric opacity 0–1. It follows the transformed silhouette; uniform scale does not multiply halo radius. Glow is an exterior signed-distance falloff, not a Gaussian blur, additive blend, post-process or physical lighting system. The fill and halo are separate alpha composites. The halo fades with the layer alpha; fully covered interior pixels remain untinted by glow. Both effects are optional.
- Additional nested properties, malformed types, missing required nested fields and out-of-canvas clip bounds are rejected. Zero glow opacity behaves like absent glow.
- The CPU-bound validation conservatively counts shape visits including rotation diagonal, padding/coordinate rounding, glow expansion and up to two composites. Fixed clip size provides a tighter upper bound. The existing per-plan 400M visit budget remains. Existing ordinary plans can be slightly more conservatively capped near the budget edge due to padding.

## Independent QA

Using an isolated release build of the patched source: 22/22 Rust tests (including five new effect tests), actual MCP stdout JSON-RPC, six 24-frame videos, 144 decoded H.264 frames total. Exact in-memory clip pixel classification and independent Euclidean halo calculation are separate from lossy decoded MP4 checks. Actual test report `qa/effects-checks.json`:

- 24-frame animated rotation/translation clip: outside-aperture p99.9 channel error 0, maximum 1.
- 168 independently predicted glow RGB sampling positions: maximum channel error 4.
- Layer-animated alpha affects both glow and fill as specified, interior unchanged by halo.
- Combined clip+glow: 24/24 real frames, outside-aperture p99.9 channel error 0.
- Zero glow opacity and absent glow: decoded pixels identical across all 24 frames.
- 18 invalid plans rejected by both validation and rendering, no output created. Expanded effect budget overrun rejected, narrow-aperture budget reduction passed. Existing-file refusal preserved.

`demo/aperture-glow.mp4` is an original silent 640×360 P30 material study "Light. Contained." Actual Rust MCP render and ffprobe: 78 decoded frames, 2.600 s, 0 audio streams. It has editable `demo/aperture-glow-plan.json` and OFL font licenses. Three individual rendered frame details were examined (400, 950, 1800 ms). It is not a continuous playback review or GPU shader.

All media in this patch package are generated from authored geometry and local OFL fonts.
