# Manual landmark evidence — optional local tool

A small local Python 3 standard-library extension to the existing `tools/review-gate/review_gate.py` workflow. It does **not** add an aesthetic score, learn a model, infer identity, detect contact, track landmarks, or decide creative acceptance. `visual_quality` already reports low-resolution visual candidates; `review_gate` already binds reviewer observations to native PTS and image hashes. This helper supplements those observations with explicit manually marked projected distances and reference-relative shifts, not another collector or review gate.

## Run

1. Collect a review packet with the existing release tool using a CFR scene plan, actual source, and individual native-image anchors. Follow its documented limits: 1–8 anchors, <=600 frames, <=30 s, <=500M source pixels. Use the same hard-cut/occlusion/approach/release moments you would actually inspect.
2. Inspect the actual frames at native scale and the sequence. Make one JSON annotation document using the schema below. Define landmarks and shot boundaries explicitly. For each visible landmark enter a screen coordinate (pixel-center x/y in the PNG coordinate system, top-left origin) and a conservative uncertainty radius in pixels. If a location is ambiguous, off-screen or occluded, record its state without a guessed coordinate. These are reviewer estimates, **not** statistical probabilities.
3. Run:

```sh
python tools/review-gate/landmark_evidence.py --dir review-packet --annotations annotations.json --out landmark-result.json
```

The output path must be new. A successful process means measurements were computed, **not** that the clip or any subject passed. Check the per-query status: `within_declared_tolerance`, `outside_declared_tolerance`, `indeterminate`, `unobserved`, `not_comparable`. The tolerance is an explicitly chosen shot-specific geometric requirement, not a universal contact or design threshold. Use the original review gate for qualitative review and corrections as before.

### Annotation schema (illustrative, replace digest/anchor IDs with actual receipt values)

```json
{
  "schema": 1,
  "receipt_sha256": "exact existing receipt.json SHA256",
  "source_sha256": "exact source SHA256 from receipt",
  "author_note": "Method and reviewer provenance; label uncertainty and selection limitations",
  "landmarks": {
    "hull": "same defined hull feature when used for tracking",
    "obstacle": "marked obstacle contour point for the gap",
    "origin": "stationary reference point",
    "axis": "second stationary reference point on the same plane"
  },
  "frames": [
    {"anchor":"a","shot":"s1","landmarks":{"hull":{"state":"visible","xy":[80,90],"radius_px":2},"obstacle":{"state":"visible","xy":[82,90],"radius_px":2},"origin":{"state":"visible","xy":[20,20],"radius_px":1},"axis":{"state":"visible","xy":[20,100],"radius_px":1}}},
    {"anchor":"b","shot":"s1","landmarks":{"hull":{"state":"visible","xy":[100,90],"radius_px":2},"obstacle":{"state":"occluded"},"origin":{"state":"visible","xy":[20,20],"radius_px":1},"axis":{"state":"visible","xy":[20,100],"radius_px":1}}}
  ],
  "queries": [
    {"kind":"gap","id":"near-a","anchor":"a","a":"hull","b":"obstacle","max_px":6},
    {"kind":"registered_shift","id":"relative-ab","from":"a","to":"b","target":"hull","origin":"origin","axis":"axis","max_relative":0.1}
  ]
}
```

The receipt must use the collector's exact integer schema 1 (not a boolean or float), integer planned/actual anchor ordinals, and canonical reduced rational PTS strings produced by `str(Fraction(frame, fps))`, for example `"0"`, `"1/3"`, or `"1"`. Numeric PTS, noncanonical equivalents such as `"0/1"` or `"4/12"`, exponent and malformed strings are rejected before parsing. This intentionally matches the pinned collector contract, not arbitrary third-party receipt encodings.

The frame inventory must exactly match the receipt's 1–8 native anchors, each with a unique frame ordinal. Define 2–16 landmarks; include every landmark state at every anchor (`visible`, `occluded`, `lost`, `not_applicable`). Up to 128 queries. Visible radius 0.5–64 px. Native PNG must match source plan geometry exactly, both dimensions and byte SHA. Resized anchors are refused. Coordinates outside the native raster, duplicate keys/IDs, unbound source/receipt digests, changed files, missing or failed core receipt checks, wrong PTS and non-native geometry are rejected. Gap tolerance <=128 px; shift tolerance <=10 reference-axis lengths. The helper validates the relevant structural receipt consistency and hashes; it does not cryptographically authenticate the author, prove the truth of manually marked points, replace existing receipt verification, or provide a hostile-file sandbox.

## What the numbers mean

For two marked points with measured distance `d` and error-disk radii `e1,e2`, the conservative distance interval is `[max(0,d-e1-e2), d+e1+e2]`. A threshold lies **within** the measured constraint only when the entire interval is at or below it; if the full interval is above it then it is **outside**; otherwise indeterminate. This is a distance between two marked projected points, not minimum contour distance, interpenetration, grip strength, physical contact or depth. Points picked anew for proximity at each anchor are not persistent identities.

For registered shift use two genuinely fixed reference landmarks on the same stable plane. In complex screen coordinates `z=(p-o)/(q-o)`, a similarity transform (translation, rotation and uniform scale) cancels. Denote `d=q-o`, `h=p-o`, `L=|d|`, `ed=e_q+e_o`, `eh=e_p+e_o`. For perturbations satisfying those bounds, `|z_true-z| <= eh/(L-ed)+|h|*ed/(L*(L-ed))`. Add the two endpoint error bounds for the displacement interval. Short/uncertain reference axes and declared cut boundaries are non-comparable; a missing/occluded target or reference anywhere among sampled anchors prevents a shift comparison. This does **not** compensate for perspective, parallax, deformation or different camera viewpoints. A reviewer needs to certify the reference premise. Sparse observations cannot prove what happened between anchors; the script never says all frames are clear. A hard cut must be declared, not inferred from coordinates.

## Reproduction without private media

Use the exact authorized release binary and existing repository's `review_gate.py`. The included smoke script creates its own silent original 128×128 geometric video with 16 frames and four anchors, calls actual release MCP via the existing collector, and checks separated, near, occluded, moved and cross-shot outcomes. No private clips, reference images, music, weights, internet or inference API are needed.

```sh
python tools/review-gate/landmark_smoke.py --binary /path/to/motion-mcp --review-gate tools/review-gate/review_gate.py --out new-local-smoke
python tools/review-gate/landmark_controls.py --fixture new-local-smoke --out landmark-controls.json
```

## Integration and limits

Optional script beside `review_gate.py`, no new Rust/MCP dependency or core schema change. Mention it in the skill's taste checkpoint only for explicitly visible, manually marked geometry. Keep any result as supplemental evidence; it must never change the reviewer's creative HOLD to PASS. Make actual sequence/large native-frame inspection and meaningful narrative/acting evaluation mandatory independent steps. A future MCP tool is unnecessary until real reviewer workflow requires it; if proposed, use a closed schema with explicit uncertainty and per-query non-comparability instead of a single "quality" score. This is an optional Python workflow: no Rust server protocol change, no new model, unchanged MCP binary. The existing prebuilt server runs without Python; use the source checkout for this optional helper. Test fixtures are generated locally, not shipped media.
