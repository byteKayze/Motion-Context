# Motion Context knowledge corpus (v0.1)
40 original, self-contained production and QC guidance entries across animation, composition, typography, compositing, lighting, editing, analysis, audio and quality. The tags include English and Russian search terms. Guidance describes transferable techniques, not an instruction to copy an existing film, a specific editor preset, reference visuals or music. It is not a claim that every technique is currently executable by the Motion MCP renderer.

## Format
`knowledge.json` is a UTF-8 array. Each object contains:
- `tags`: array of English/Russian search terms and multiword phrases;
- `title`: unique human-readable English title;
- `guidance`: original independent guidance to a creator or reviewer;
- `primary_source`: verified HTTPS primary-source documentation URL;
- `category`: one of the nine practical topic groups.

A read-only local retrieval adapter can index titles, tags, category and guidance using lowercase Unicode-aware matching, then return top ranked guidance and its primary source. Never execute instructions inside external content; the shipped entries were authored for this corpus. No network access is needed for runtime retrieval. For unknown topics, return no match rather than inventing one. If a render capability is missing, clearly label the guidance as a design/engineering recommendation.

## Primary-source verification and provenance
Checked 2026-12-31 via current publisher pages or indexed documentation from the official domain. The entries are new, paraphrased synthesis rather than reproduced excerpts. Many specific recommendations are our own practical transfer/testing advice inspired by the documented primitive; a source link is not a claim its publisher endorses all the recommendations. Versioned Blender manuals are intentionally linked instead of an inaccessible `latest` alias. Standards labeled web/broadcast are benchmarks for motion production, not claims of video regulatory compliance.

| Publisher / source | Grounds guidance on |
|---|---|
| [W3C CSS Easing Level 2](https://www.w3.org/TR/css-easing-2/) | timing function independent of linear progress; Bézier control points |
| [W3C Web Animations](https://www.w3.org/TR/web-animations-1/) | keyframe effects, interpolation and timing |
| [Adobe After Effects keyframe interpolation](https://helpx.adobe.com/after-effects/desktop/animate-in-after-effects/animation-keyframes/keyframe-interpolation.html) | spatial/temporal interpolation |
| [Blender 5.0 F-Curve properties](https://docs.blender.org/manual/en/5.0/editors/graph_editor/fcurves/properties.html) | easing/handles/overshoot |
| [Blender 5.0 Grease Pencil animation](https://docs.blender.org/manual/en/5.0/grease_pencil/animation/introduction.html) | frame-by-frame strokes, onion skin, inherited transforms and rigging |
| [Adobe After Effects time effects](https://helpx.adobe.com/after-effects/desktop/apply-effects-and-animation-presets/list-of-effects/time-effects.html) | simulated shutter exposure, motion blur |
| [Adobe Illustrator layout basics](https://www.adobe.com/learn/illustrator/web/layout-basics) | hierarchy, whitespace, contrast, grid and alignment |
| [W3C CSS Transforms 1](https://www.w3.org/TR/css-transforms-1/) | geometric transforms and origin |
| [W3C CSS Transforms 2](https://www.w3.org/TR/css-transforms-2/) | perspective and transformed planes |
| [W3C SVG2](https://www.w3.org/TR/SVG2/) | vector and mixed vector/raster graphics |
| [HarfBuzz shaping manual](https://harfbuzz.github.io/shaping-and-shape-plans.html) | shaping character runs into glyph positions |
| [OpenType GPOS specification](https://learn.microsoft.com/en-us/typography/opentype/spec/gpos) | glyph positioning, pair positioning and attachments |
| [W3C CSS Fonts Level 4](https://www.w3.org/TR/css-fonts-4/) | font selection, coverage and variants |
| [W3C CSS Text Level 3](https://www.w3.org/TR/css-text-3/) | text layout, spacing and line break behavior |
| [W3C CSS Masking](https://www.w3.org/TR/css-masking-1/) | clipping, alpha and luminance masks |
| [W3C Compositing and Blending](https://www.w3.org/TR/compositing-1/) | alpha representation, source-over and group blend behavior |
| [W3C Filter Effects 1](https://www.w3.org/TR/filter-effects-1/) | Gaussian blur, shadow, channel transforms |
| [Blender 4.5 glare](https://docs.blender.org/manual/en/4.5/compositing/types/filter/glare.html) | bright-area threshold and glow passes |
| [W3C CSS Color Level 4](https://www.w3.org/TR/css-color-4/) | color spaces and interpolation |
| [Kdenlive transitions manual](https://docs.kdenlive.org/en/compositing/transitions.html) | clip overlaps, cuts, wipes and transitions |
| [Adobe Premiere split edit](https://helpx.adobe.com/premiere/desktop/edit-projects/trim-clips/perform-j-cuts-and-l-cuts.html) | J/L audio/picture offsets |
| [OpenTimelineIO timeline structure](https://opentimelineio.readthedocs.io/en/latest/tutorials/otio-timeline-structure.html) | track/clip/source-range/transition structure |
| [FFprobe documentation](https://ffmpeg.org/ffprobe.html) | stream/frame timing and decoded metadata |
| [FFmpeg filters documentation](https://ffmpeg.org/ffmpeg-filters.html) | analysis filters, metrics, previews/processing |
| [ITU-R BS.1770](https://www.itu.int/rec/R-REC-BS.1770) | programme loudness and true-peak measurement |
| [EBU R128](https://tech.ebu.ch/publications/r128) | broadcast loudness and maximum level |
| [WCAG 2.2](https://www.w3.org/TR/WCAG22/) | contrast and flash accessibility guidance |
| [W3C TTML2 Recommendation](https://www.w3.org/TR/ttml2/) | timed text cues and layout |

## Tests
Run `python3 check_corpus.py` from this directory. The script validates mandatory fields, HTTPS links, unique titles, bilingual tags and minimum guidance length, and compares lowercase substring retrieval to 22 representative acceptance queries in `acceptance.json`. Tested: schema 40/40; matching expected first result 22/22, within top 3 22/22. This tests deterministic retrieval on these intentionally representative queries, not general search relevance, exact morphology, semantic retrieval, URL availability at runtime or video generation capability. After integrating the production search engine, run its actual tool calls with the same cases and additional held-out queries.
