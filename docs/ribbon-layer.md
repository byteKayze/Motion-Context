# Native textured ribbon: bounded analytic arc-length UV

Module `ribbon_layer.rs`: SHA256 296495782570099002a0fab708c85308ad0d26d6df4f6528e60bfe87074c3890. Optional `ribbon_layers` in a typed tween plan, up to 2. `integration.diff` integrates it with the current renderer without changing default plan behavior (no ribbon means same compositing). Copy the module to `src/media/ribbon_layer.rs`; parent prepares actual PNG assets with existing safe root path/PNG decoder. `insert_before_layer` controls z-order against ordinary image/shape layers. Static ribbon geometry and cached inverse UV; not a generic mesh/physics solver. No source audio, external assets or protected music in the module.

## Geometry contract

A straight lead, one signed circular arc, and straight outlet; optional middle tangent and a second same-signed circular arc (same radius), then outlet. Combined bend ≤180°, radius at least half-width+2, so the offset map does not fold. One UV per visible pixel; no repeated rigid sprites, no separately blended triangles. Real centerline distance s (pixels) and signed normal v; source x across width, y repeats along s−phase. Optional `flip_texture_x` mirrors the cross-width convention without reversing travel. Premultiplied RGBA bilinear interpolation; wrapping only along source y. Periodic texture must itself have compatible top/bottom edges; wrapping cannot repair design discontinuities already in the texture. Geometric edge AA and transparent holes preserved. This narrow analytic primitive does not handle arbitrary spline folds or arbitrary moving geometry.

Animation phase keyframes cover the full duration, strictly increasing integer milliseconds, bounded phase; incoming easing linear/cubic-in/out/in-out. Map computed once, shared immutable across frame clones. Maximum two ribbons, combined 600,000 visible pixels, 100,000,000 mapped pixel × frame/blur sample visits, 1,048,576 source pixels per tile, 8 MiB PNG. Invalid paths, unsupported PNG/animated PNG, invalid geometry and over-budget validation reject before publishing output.

## V3 exact transport oracle

From the authorized original V3 Vasilisa oracle:
- center=(380,438), radius=34, start=−90°, sweep=+90°, lead-in 215
- middle tangent 434, second sweep +90°, lead-out 215
- width 54 (inner radius 7); source tile pitch122 at .36 scale => tile_length43.92.
- flip_texture_x=true.
- path enters (165,404), gate center (414,620), exits (165,906).
- gate centerline distance 450.4070751110265, destination phase = gate_s + .36*(source_global_phase−520) − 21.96.
- `v3-oracle-plan.json` maps original wide travel keys; `v3-ribbon-test.mp4` demonstrates exactly that U-path with the original 450×366 author-provided film texture. The tight inner arc compresses the inner perforations, not a texture gap. The film's endpoint artwork is to be covered by the original machinery layers. This is a standalone transport demonstration, not a complete finished edit.

## Verified results

- 6/6 Rust units: positive/negative tangent joins, arc-length position and width, wrapped premultiplied alpha, invalid fold/sweep, phase easing, and 1464 sampled vertices from the exact V3 geometry with UV mapping.
- Standalone renderer originals: 90 H.264 frames at 720×1280/30, separate procedural tile, actual still f0/f45 examined; no wedge gaps. V3 two-bend asset 72 H.264 frames at 720×1280/30; actual stills f0/21/42/71 examined. No full-speed playback claim.
- Actual integrated MCP binary pinned SHA256 6fcd419ee37bf890cc1bd56f32c131845e478f098632f664a33d38b476c21bbb: `python ribbon_smoke.py /path/to/engine` PASS, 28 valid/rejected calls. Single/two bend 6024 RGB centerline coverage samples from real H.264 decoded frames, phase samples and transparent alpha, layer z-order, old plan and explicit empty ribbon equivalence, atomic no overwrite, malformed inputs and visible pixel and sample raster caps. See `mcp-smoke-results.txt`.
- Initial standalone actual render identified a floating remainder endpoint bug (could round exactly to source height); fixed and covered by an edge-case test before publishing final module; all subsequent actual renders and MCP smoke passed.

Keep synthetic geometry test media and author-approved artifacts separate from unrelated user reference content. Copy only source and test script into the project; no compiled buffers, copied source tree or generated build targets necessary.
