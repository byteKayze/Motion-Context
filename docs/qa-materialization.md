# Reproduce QA from a lean checkout / Воспроизведение QA

The default branch is deliberately small. The complete historical QA materials are preserved at [the pinned snapshot](https://github.com/byteKayze/Motion-Context/tree/c96e6652a335709df6913a94c25dd7236f19bd2e). The current runtime stays in your checkout; never replace it with old source from that snapshot. Use a disposable clean clone for the steps below, not an existing project with uncommitted changes. Bash, Git, Rust 1.101.0, FFmpeg/ffprobe and Python 3 with Pillow, NumPy and jsonschema are required for the full Linux suite.

## Restore only missing QA paths

At the repository root in the disposable clone:

```bash
set -euo pipefail
qa=c96e6652a335709df6913a94c25dd7236f19bd2e
git fetch --no-tags origin refs/heads/qa/code1
test "$(git rev-parse FETCH_HEAD)" = "$qa"
paths=(
  tests
  brand
  examples/caretaker
  examples/sprocket
  examples/live-demo/evidence
  tools/motion-own-model
  tools/motion-own-model-v4
  tools/motion-own-model-v5
  tools/object-vision
  tools/semantic-vision-pilot
  tools/taste-rank
  tools/vision-bench
  tools/replay-motion-holdout.sh
  tools/local-vision-adapter/tests
  tools/review-gate/smoke.py
  tools/review-gate/sprocket-plan.json
  docs/local-vision-pilot.md
  docs/model-real-validation-plan.md
  docs/motionown-v5-mcp-parity.json
)
for path in "${paths[@]}"; do
  if [[ -e "$path" || -L "$path" ]]; then
    printf 'Refusing to overwrite: %s\n' "$path" >&2
    exit 1
  fi
done
git archive --format=tar "$qa" "${paths[@]}" | tar -xf -
sha256sum -c SHA256SUMS
```

This copies only the absent QA directories/files used by [Linux CI](../.github/workflows/ci.yml). It does not import old Rust sources, workflows, weights embedded in the current runtime, or a previous binary. The manifest still verifies the lean source. Do not commit the restored QA paths or package them as a download; discard your disposable clone when done.

## Run the current source against the pinned QA

```bash
cargo +1.101.0 fmt --all -- --check
cargo +1.101.0 test --locked
cargo +1.101.0 build --release --locked
python3 tests/real_media_smoke.py target/release/motion-mcp
python3 tests/cancel_frame_integrity_qa.py target/release/motion-mcp
python3 tests/review_gate_lumi_regression.py target/release/motion-mcp
python3 tools/review-gate/smoke.py --binary target/release/motion-mcp
```

For the entire command list, see the CI workflow's **Build and verify** step. The standalone optional Blender unit tests do not require restoring QA or installing Blender; the small required `demo/compare.json` is committed:

```bash
cargo +1.101.0 test --release --locked --manifest-path tools/optional-blender/motion-blender-0.1.0/Cargo.toml
```

Optional historical Blender benchmark receipts and scripts have a different original sibling-checkout layout; see the [archived adapter QA](https://github.com/byteKayze/Motion-Context/tree/c96e6652a335709df6913a94c25dd7236f19bd2e/tools/optional-blender/motion-blender-0.1.0). Their historical results are not an automatic test of the current native binary. To reproduce the current adapter mock, first materialize QA above, then `cd tools/local-vision-adapter`, build the adapter and run its documented mock test.

## По-русски

Текущие исходники не заменяются: команда выше добавляет только отсутствующие QA-пути из зафиксированной версии. Запускайте её в отдельном чистом клоне. Тесты не входят в пользовательские архивы. Технический PASS не означает автоматическую художественную приёмку или проверку реального VLM/ASR.
