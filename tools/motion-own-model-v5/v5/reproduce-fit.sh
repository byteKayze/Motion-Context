#!/bin/sh
# Use clean generated-data directory or new checkout. Frozen source writes refuse overwrite.
set -eu
cargo test --release --offline --bin motion-own-rgb
cargo build --release --offline --bin motion-own-rgb
for s in train dev; do
 python3 v5/generate.py "$s"
 ffmpeg -v error -threads 1 -f rawvideo -pixel_format rgb24 -video_size 128x96 -framerate 6 -i "v5/$s/source-hi.rgb" -vf scale=64:48:flags=area -fps_mode passthrough -an -pix_fmt rgb24 -f rawvideo "v5/$s/raw.rgb"
 for q in 18 32;do
  ffmpeg -v error -threads 1 -f rawvideo -pixel_format rgb24 -video_size 128x96 -framerate 6 -i "v5/$s/source-hi.rgb" -an -c:v libx264 -threads 1 -crf "$q" -pix_fmt yuv420p "v5/$s/$q.mp4"
  ffmpeg -v error -threads 1 -i "v5/$s/$q.mp4" -vf scale=64:48:flags=bicubic -fps_mode passthrough -an -pix_fmt rgb24 -f rawvideo "v5/$s/$q.rgb"
 done
done
python3 measure.py target/release/motion-own-rgb train v5/train/raw.rgb v5/train/18.rgb v5/train/32.rgb v5/dev/raw.rgb v5/dev/18.rgb v5/dev/32.rgb v5/repro-weights-v5.hex v5/repro-gate-v5.txt
cmp v5/weights-v5.hex v5/repro-weights-v5.hex
cmp v5/gate-v5.txt v5/repro-gate-v5.txt
