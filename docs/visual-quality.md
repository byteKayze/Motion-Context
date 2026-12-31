# Visual-quality evidence tool (alpha.6)

Integrated in alpha.6, no patch required. No new Rust dependency. The original implementation was separately reviewed and tested on the alpha.5 baseline.

Base alpha.5 media.rs SHA256 `2a97f13143b6c6143e5d198b6edc18f400cc078bee0c9f2d5ca053a80f7990bc`. The current module reuses Engine::path/safe_path, bounded subprocess helpers, exact_model_stamps, existing local probe, typed argument helpers and the existing png crate. Initial isolated test binary built from a separate source copy; the tool is now included in the main alpha.6 MCP server.

```sh
cargo build --release --locked --offline -j 2
cargo test --release --locked --offline --bin motion-mcp visual_quality::tests
python tests/visual_quality_smoke.py target/release/motion-mcp
```

Actual QA used CPU affinity 0,1 and cargo jobs2. Video decoder uses `-threads 1`, `-filter_threads 1`, normalized 256×256 area-resampled RGB grid, passthrough cadence and exact source PTS. PNG uses a bounded native decode and nearest normalized grid, including alpha. Maximum 120 consecutive frames per call, 500M decoded-source pixel budget, 60s decoder timeout, 32 MiB PNG input, max 4096 edge/4,194,304 native PNG pixels. Root-safe local paths only; no external media/network or output files.

## Call examples

Minimal automatic candidate scan:

```json
{"path":"exports/shot.mp4","start_ms":0,"frame_count":90,"safe_area":[0.05,0.05,0.95,0.95]}
```

For a still, omit start_ms/frame_count. Rects and safe-area use normalized [left,top,right,bottom], not [x,y,width,height]. Safe area default 5% each edge is a configurable heuristic, not a platform-specific prescription. Optional layout intent makes objective design criteria stronger:

```json
{
  "path":"preview.png",
  "safe_area":[0.06,0.08,0.94,0.90],
  "regions":[
    {"id":"title","role":"text","rect":[0.10,0.12,0.78,0.27],"safe_required":true,"exclusive":true},
    {"id":"caption","role":"overlay","rect":[0.10,0.75,0.90,0.85],"safe_required":true,"exclusive":true}
  ],
  "contrast_pairs":[{"id":"title_color","foreground":[0.22,0.18],"background":[0.85,0.35],"minimum_ratio":4.5}],
  "hierarchy_pairs":[{"primary_id":"title","secondary_id":"caption","minimum_area_ratio":1.1}]
}
```

Use actual boxes/known foreground-background sample points from the editable plan or independent visual inspection. Don't invent coordinates or label an unreviewed scene "bad". A declared exclusive pair means the caller explicitly expects no overlap; role names alone do not mark artistic overlap as a defect. The hierarchy ratio is an explicitly requested geometric visible-area constraint, not a model of semantic prominence.

## Criterion logic and evidence

- **Declared clipping / safe margin.** Intersect each declared rect with normalized canvas and safe area. Report visible/safe fractions; flag any material violation (epsilon 1e-6) when safe_required. High confidence for the given rect math only. Boxes outside canvas are intentionally permitted so clipping can be measured.
- **Declared overlay collisions.** Any positive-area intersection of two visible exclusive rectangles is reported with overlap fraction of canvas and smaller box. Not OCR/glyph mask overlap.
- **Hierarchy area rule.** Compare visible primary/secondary box area ratio against explicitly requested minimum. Secondary off-canvas (zero visible area) yields null/unknown. It does NOT derive a hierarchy order from subject meaning, text importance or aesthetics.
- **Automatic foreground geometry.** Transparent PNG uses alpha >=64/255 as sampled occupancy. Opaque imagery has a candidate flat background only if at least three 8×8 corner patches have >=58/64 pixels within max RGB-channel difference 18 of an inferred common color; foreground threshold 30. Opaque segmentation abstains if occupancy exceeds 85%, and if no stable corner model or no qualifying component. Connected components <32 grid pixels excluded. Report counts for region extending beyond safe area (>=32 marked samples) or touching image edge (>=4), plus normalized bounding box, visible component statistics, worst sample and confidence scope. These are review candidates, not proof of unintended crop/full-bleed defect.
- **Sampled contrast.** Caller identifies foreground/background normalized points. Take 3×3 per-channel median, abstain if fewer than 75% of samples are within max-channel distance20 of median or if a sampled PNG neighborhood is non-opaque (alpha<250). Calculate sRGB-assumed relative luminance ratio (Lhi+0.05)/(Llo+0.05), with 0.2126/0.7152/0.0722 weights and sRGB transfer. Report worst measured color pair and ratio, eligible/abstained frames, threshold failures. The threshold is caller-specified, not an automatic claim of accessibility compliance or legibility of actual glyphs. No OCR.
- **Duplicates/cadence.** Exact equality of consecutive analysis-grid RGB bytes and run boundaries with source PTS; near-duplicate mean absolute RGB difference <=0.5/255. Report counts and observed spans. PTS gap count >2×median source interval is measured, not a claim that VFR or intentional hold is broken.
- **Flash/flicker candidate.** Three sequential actual frames spanning <=120ms; per-pixel opposite relative-luminance changes each >=46/255, returning to within13/255 of first frame. Report localized candidate >=5% changed-return area and broad flash candidate >=25%, source frame and return frame, maximum candidate count in 1s. Deliberate effects also trigger it; slower/more complex flashes may not. Not a recognized photosensitivity conformance test or safe-content certification.
- **Jitter candidate.** Same inferred foreground method, one dominant connected component (>=80% marked pixels), area stable within18%, two consecutive normalized centroid displacements each 0.003..0.07, opposite direction (dot < -0.75*length product), return distance <0.6*max displacement. At least three such reversals within five frames and 0.25 sec required. Report candidate runs and eligible segmentation count; intended vibration, expressive animation, object changes or camera effects may confound it. No arbitrary-error verdict.
- **Abstention.** Subjective taste, narrative coherence, anatomy, expression, physics and source intent remain unknown. Unknown complex background and transparent/heterogeneous contrast samples explicitly abstain. No universal premium score, no unsupported semantic quality label, no "all clear" from absent candidates. Exact event source PTS supplied; normalized low-resolution grid can miss small detail, so confirm using full native frame/detail evidence.

## Verified

Exact isolated integrated binary SHA256 `15afbf95d1309f172f613a6da846087ee61f4a349847ffe557a3fb7c6ab1ed09`.

- 5/5 actual Rust unit tests PASS.
- 18/18 actual MCP requests PASS (8 accepted PNG/video cases and 10 expected rejected cases), on authored RGBA/RGB fixtures and 4 actual FFmpeg-encoded H.264 sequences. Positive layout no candidate and sampled 21:1; negative layout clipping/safe/overlap/area and sampled contrast 1.07663:1. Complex foreground, heterogeneous color and transparent point abstentions correct. Smooth 0 jitter, intentional hold 11 observed duplicate transitions, 12-frame oscillation 2 jitter candidates, alternating 10-frame flash 8 A→B→A broad returns. Nonzero seek source PTS 0.1s verified exactly. Invalid path, symlink, invalid PNG, PNG video-window, frame_count121, rect/ID/pair/unknown keys rejected.
- These fixtures test known measurable outcomes, not human aesthetic preferences. No trained taste model or general visual intelligence is claimed.

Evidence: `mcp-smoke-results.txt`, `unit-results.txt`. Package the module, patch, test and docs; exclude copied integration-root and compiled artifacts.

A real complex scene stress test CATCH (fixed and defective versions, 372 frames each) produced no eligible foreground frames in four overlapping scan windows for either version. This is explicit abstention, not defect-free. Known scene-specific tracker detects the planted foot slide, object teleport and grip gap independently. See examples/caretaker/README.md.
