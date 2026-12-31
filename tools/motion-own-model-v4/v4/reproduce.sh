#!/bin/sh
set -eu
gen() {
 s="$1"
 python3 measure.py target/release/motion-own-transfer make-hi "$s" "v4/$s-hi.gray" 2> "v4/$s-gen-time.txt"
 ffmpeg -v error -threads 1 -f rawvideo -pixel_format gray -video_size 128x96 -framerate 6 -i "v4/$s-hi.gray" -vf scale=64:48:flags=area -an -pix_fmt gray -f rawvideo "v4/$s-raw.gray"
 for q in 18 30 40; do
  ffmpeg -v error -threads 1 -f rawvideo -pixel_format gray -video_size 128x96 -framerate 6 -i "v4/$s-hi.gray" -an -c:v libx264 -threads 1 -crf "$q" -pix_fmt yuv420p "v4/$s-$q.mp4"
  ffmpeg -v error -threads 1 -i "v4/$s-$q.mp4" -vf scale=64:48:flags=bicubic -an -pix_fmt gray -f rawvideo "v4/$s-$q.gray"
 done
}
gen train
gen dev
python3 measure.py target/release/motion-own-transfer train v4/train-raw.gray v4/train-18.gray v4/train-30.gray v4/train-40.gray v4/dev-raw.gray v4/dev-18.gray v4/dev-30.gray v4/dev-40.gray v4/weights-v4.hex v4/gate-v4.txt > v4/fit-v4.txt 2> v4/fit-time.txt
# New test clips are generated only after training/calibration.
gen test
python3 measure.py target/release/motion-own-transfer evaluate v4/weights-v4.hex v4/gate-v4.txt v4/test-raw.gray v4/test-18.gray v4/test-30.gray v4/test-40.gray > v4/results-v4.txt 2> v4/eval-time.txt
cat v4/fit-v4.txt v4/fit-time.txt v4/results-v4.txt v4/eval-time.txt
