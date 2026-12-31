#!/usr/bin/env bash
# Replay the frozen original holdout without modifying its files or weights.
set -euo pipefail
repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
cp "$repo/tools/motion-own-model/Cargo.toml" "$repo/tools/motion-own-model/Cargo.lock" "$repo/tools/motion-own-model/weights-v3.hex" "$repo/tools/motion-own-model/gate-v3.txt" "$work/"
cp -r "$repo/tools/motion-own-model/src" "$work/src"
mkdir -p "$work/v4"
cp -r "$repo/tools/motion-own-model-v4/v4/inference" "$work/v4/inference"
cp -r "$repo/tests/original-motion-design-holdout" "$work/design-benchmark"
# Original evaluator refuses overwriting. Remove only the result in our scratch copy.
rm "$work/design-benchmark/results.json"
(cd "$work" && cargo build --release --locked --offline)
(cd "$work" && rustc --edition 2021 -O v4/inference/parity.rs -o v4/inference/parity)
python3 "$work/design-benchmark/evaluate.py"
