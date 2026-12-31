# Taste Rank — research, RED
Original synthetic layout images, 63 pixel-derived features, 64 learned logistic parameters. A clean authored layout is paired with one designed perturbation: crop, collision, contrast, off-axis alignment or clutter. No human preference labels, no protected reference content, no claim of general taste. The three early diagnostic groups were already observed; final test families were newly authored before second evaluation and did not influence fit/threshold. Split by entire layout family and seed, never by random crops.

Train 300 pairs, dev 100, previously seen diagnostic 150, final held-out 150. Dev-only selective threshold 4 requires >=95% precision, >=25% coverage and >=90% abstention on clean-clean controls. Final held-out 104/150 raw, 60/64 accepted correct (93.75%), 42.67% coverage, clean-clean abstention 24/27. **RED, not a production quality gate** (target 95% precision, 60% coverage, 95% ambiguous abstention was not met). Crop 11/30; collision 20/30; contrast 17/30; off-axis 26/30; clutter 30/30. Even obvious perturbed pairs can be misranked. Clean-clean controls do not assert identical human aesthetic quality; the criterion is abstention under ambiguity.

Recreate all original PNGs, weights and reports using NumPy, Pillow and scikit-learn:

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python tools/taste-rank/train.py --out taste-pilot-output
python tools/taste-rank/rank.py taste-pilot-output/test/stacked-400000-clean.png taste-pilot-output/test/stacked-400000-crop.png
```

The inference output is a relative hypothesis, never release approval. Source fonts bundled under OFL; generated graphic designs and training code are original. Pixel features and training model are not a replacement for reviewing typography, visual integrity, anatomy, acting or story. The full actual PNG dataset is in original-pilot-images.zip with per-file hashes.

Re-running training independently reproduced all 840 PNG byte hashes, weights and result JSON exactly.
