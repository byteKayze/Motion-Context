Synthetic original silent cut-test, not a showcase or reference video. FFmpeg 7.1.6, 320×568, 24 fps, 96 frames, 4s. Ground truth intervals [0,1.5), [1.5,2.5), [2.5,4). The fixture was generated with three static color/shape lavfi streams concatenated, encoded H.264. No external footage, music, or images.
Re-run:
    ffprobe -v error -select_streams v:0 -show_frames -show_entries frame=best_effort_timestamp_time -of json original-cut-fixture.mp4
    ffmpeg -hide_banner -i original-cut-fixture.mp4 -vf "select='gt(scene,0.2)',showinfo" -an -f null -
`pts.json` and `cuts.log` contain actual results. 1.5 and 2.5 seconds are exact cut candidates. The fixture proves decode/timecode under one simple input, not general scene detection accuracy. Use reference uploads and expanded VFR, fade, rapid motion, flash and intentional hold tests next.
