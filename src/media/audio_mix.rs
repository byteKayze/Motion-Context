//! Typed, local SFX-only mix and stream-copy mux. No external fetch or synthesis.
use super::{
    Engine, MAX_FILE, Output, R, TEMP_SEQ, audio_loudness, check_cancelled, ffmpeg, integer,
    numeric, object, parse_num, probe, run, string, text,
};
use serde_json::{Value, json};
use std::{
    fs,
    io::{BufWriter, Write},
    path::{Path, PathBuf},
    process::Command,
    sync::atomic::Ordering,
    time::Duration,
};

const RATE: u64 = 48_000;
const CHANNELS: u64 = 2;
const MAX_WAV: u64 = 32 * 1024 * 1024;
const MAX_SOURCE_MS: u64 = 120_000;
const MAX_MIX_MS: u64 = 30_000;

#[derive(Debug)]
struct Sfx {
    path: PathBuf,
    trim_ms: u64,
    duration_ms: u64,
    offset_ms: u64,
    gain_db: f64,
    channels: u64,
}
struct Clip {
    samples: u64,
    duration_ms: u64,
    hash: Vec<u8>,
    video_metadata: Value,
}

fn inspect(p: &Path, formats: &str) -> R<Value> {
    let mut c = Command::new("ffprobe");
    c.args(["-v","error","-protocol_whitelist","file,pipe","-format_whitelist",formats,
        "-max_alloc","67108864","-probesize","8388608","-analyzeduration","5000000",
        "-show_entries","stream=index,codec_type,codec_name,profile,start_pts,start_time,duration_ts,duration,time_base,channels,channel_layout,sample_rate,width,height:stream_disposition=attached_pic:format=format_name,duration,start_time",
        "-of","json","-i"]).arg(p);
    let (b, _) = run(c, 128 * 1024, 64 * 1024, Duration::from_secs(15))?;
    serde_json::from_slice(&b).map_err(|_| "invalid bounded media probe".into())
}

fn ticks_seconds(ticks: &Value, base: &Value) -> Option<f64> {
    let ticks = ticks.as_i64()?;
    let (a, b) = base.as_str()?.split_once('/')?;
    let (a, b) = (a.parse::<u32>().ok()?, b.parse::<u32>().ok()?);
    if a == 0 || b == 0 {
        return None;
    }
    Some(ticks as f64 * a as f64 / b as f64)
}
fn duration_seconds(s: &Value) -> Option<f64> {
    ticks_seconds(&s["duration_ts"], &s["time_base"])
        .or_else(|| parse_num(&s["duration"]))
        .filter(|t| t.is_finite() && *t > 0.0)
}
fn packet_hash(p: &Path) -> R<Vec<u8>> {
    let mut c = ffmpeg("error");
    c.args(["-xerror", "-i"]).arg(p).args([
        "-map",
        "0:v:0",
        "-c:v",
        "copy",
        "-an",
        "-sn",
        "-dn",
        "-f",
        "framehash",
        "-hash",
        "sha256",
        "pipe:1",
    ]);
    let (bytes, _) = run(c, 2 * 1024 * 1024, 128 * 1024, Duration::from_secs(30))?;
    let s = std::str::from_utf8(&bytes).map_err(|_| "non-UTF8 packet hash")?;
    let packets = s
        .lines()
        .filter(|l| !l.starts_with('#') && !l.trim().is_empty())
        .count();
    if packets == 0
        || packets > 3_601
        || !s.contains("#extradata ")
        || !s.contains("#tb 0:")
        || !s.contains("#hash: SHA256")
    {
        return Err("unsupported video packet evidence".into());
    }
    Ok(bytes)
}
fn video_clip(p: &Path) -> R<Clip> {
    let meta = probe(p)?;
    if !meta["audio"].is_null() {
        return Err(
            "only a silent source video is accepted (no source audio may be copied or replaced)"
                .into(),
        );
    }
    let v = inspect(p, "mov")?;
    let streams = v["streams"].as_array().ok_or("media streams unavailable")?;
    if streams.len() != 1
        || streams[0]["codec_type"] != "video"
        || streams[0]["codec_name"] != "h264"
        || streams[0]["disposition"]["attached_pic"] == 1
    {
        return Err("expected one actual H.264 video stream and no other streams".into());
    }
    let s = &streams[0];
    let start =
        ticks_seconds(&s["start_pts"], &s["time_base"]).or_else(|| parse_num(&s["start_time"]));
    if start != Some(0.0) {
        return Err(
            "source video must have zero presentation origin; render a fresh silent timeline first"
                .into(),
        );
    }
    let dur = duration_seconds(s).ok_or("video stream duration unavailable")?;
    if !(0.2..=30.0).contains(&dur) {
        return Err("silent timeline must be 200–30000 ms".into());
    }
    let samples = (dur * RATE as f64).round() as u64;
    let ms = (dur * 1000.0 - 1e-8).ceil() as u64;
    Ok(Clip {
        samples,
        duration_ms: ms,
        hash: packet_hash(p)?,
        video_metadata: meta["video"].clone(),
    })
}
fn wav_info(p: &Path) -> R<(f64, u64)> {
    let v = inspect(p, "wav")?;
    let a = v["streams"].as_array().ok_or("WAV streams missing")?;
    if a.len() != 1
        || a[0]["codec_type"] != "audio"
        || !["pcm_u8", "pcm_s16le", "pcm_s24le", "pcm_s32le"]
            .contains(&a[0]["codec_name"].as_str().unwrap_or(""))
    {
        return Err("SFX must be a single uncompressed integer PCM WAV stream (8/16/24/32-bit); no MP3, AAC or floating-point samples".into());
    }
    let channels = a[0]["channels"]
        .as_u64()
        .filter(|n| (1..=2).contains(n))
        .ok_or("WAV needs mono or stereo channels")?;
    let rate = parse_num(&a[0]["sample_rate"])
        .filter(|n| n.fract() == 0.0 && (8000.0..=96000.0).contains(n))
        .ok_or("WAV sample rate must be 8–96 kHz")?;
    let dur = duration_seconds(&a[0]).ok_or("WAV duration unavailable")?;
    if dur > MAX_SOURCE_MS as f64 / 1000.0 || rate * dur < 1.0 {
        return Err("WAV source duration exceeds 120s or is empty".into());
    }
    Ok((dur, channels))
}

fn decode(track: &Sfx) -> R<Vec<u8>> {
    let mut c = Command::new("ffmpeg");
    // All expressions consist only of constants and bounded typed integers.
    let first = track.trim_ms * 48;
    let end = first + track.duration_ms * 48;
    let mut filter =
        format!("aresample=48000,atrim=start_sample={first}:end_sample={end},asetpts=N/SR/TB");
    if track.channels == 1 {
        filter.push_str(",pan=stereo|c0=c0|c1=c0");
    }
    c.args([
        "-hide_banner",
        "-loglevel",
        "error",
        "-nostats",
        "-nostdin",
        "-xerror",
        "-protocol_whitelist",
        "file,pipe",
        "-format_whitelist",
        "wav",
        "-max_alloc",
        "67108864",
        "-threads",
        "1",
        "-f",
        "wav",
        "-i",
    ])
    .arg(&track.path)
    .args([
        "-map",
        "0:a:0",
        "-vn",
        "-sn",
        "-dn",
        "-af",
        &filter,
        "-filter_threads",
        "1",
        "-ac",
        "2",
        "-ar",
        "48000",
        "-c:a",
        "pcm_f32le",
        "-f",
        "f32le",
        "pipe:1",
    ]);
    let expected = (track.duration_ms * 48 * CHANNELS * 4) as usize;
    let (data, _) = run(c, expected, 64 * 1024, Duration::from_secs(30))?;
    if data.len() != expected {
        return Err("decoded WAV trim does not contain the exact required sample count".into());
    }
    Ok(data)
}
fn add_pcm(mix: &mut [f64], data: &[u8], offset_frames: u64, gain_db: f64) -> R<()> {
    if !gain_db.is_finite() || !(-60.0..=6.0).contains(&gain_db) || data.len() % 8 != 0 {
        return Err("invalid bounded PCM mix input".into());
    }
    let offset = usize::try_from(
        offset_frames
            .checked_mul(CHANNELS)
            .ok_or("mix offset overflow")?,
    )
    .map_err(|_| "mix offset overflow")?;
    let size = data.len() / 4;
    let dst = mix
        .get_mut(offset..offset.checked_add(size).ok_or("mix length overflow")?)
        .ok_or("track outside timeline")?;
    let gain = 10f64.powf(gain_db / 20.0);
    for (out, v) in dst.iter_mut().zip(data.chunks_exact(4)) {
        let v = f32::from_le_bytes(v.try_into().unwrap()) as f64;
        if !v.is_finite() {
            return Err("nonfinite decoded WAV sample".into());
        }
        *out += v * gain;
        if !out.is_finite() {
            return Err("nonfinite mix sample".into());
        }
    }
    Ok(())
}
fn peak(mix: &[f64]) -> R<Option<f64>> {
    if mix.iter().any(|x| !x.is_finite()) {
        return Err("nonfinite PCM mix".into());
    }
    let m = mix.iter().map(|x| x.abs()).fold(0.0, f64::max);
    if !m.is_finite() || m >= 1.0 {
        return Err(
            "mix sample peak reaches/exceeds full scale; lower track gains and retry".into(),
        );
    }
    Ok((m > 0.0).then(|| 20.0 * m.log10()))
}
struct Temp {
    root: PathBuf,
}
impl Temp {
    fn new(parent: &Path) -> R<Self> {
        for _ in 0..64 {
            let path = parent.join(format!(
                ".motion-sfx-{}-{}",
                std::process::id(),
                TEMP_SEQ.fetch_add(1, Ordering::Relaxed)
            ));
            let mut b = fs::DirBuilder::new();
            #[cfg(unix)]
            {
                use std::os::unix::fs::DirBuilderExt;
                b.mode(0o700);
            }
            match b.create(&path) {
                Ok(()) => return Ok(Self { root: path }),
                Err(e) if e.kind() == std::io::ErrorKind::AlreadyExists => continue,
                Err(_) => return Err("could not create private mix staging directory".into()),
            }
        }
        Err("mix temporary name collision limit reached".into())
    }
}
impl Drop for Temp {
    fn drop(&mut self) {
        let _ = fs::remove_file(self.root.join("mix.f32le"));
        let _ = fs::remove_file(self.root.join("out.mp4"));
        let _ = fs::remove_dir(&self.root);
    }
}
fn write_pcm(path: &Path, mix: &[f64]) -> R<()> {
    let file = fs::OpenOptions::new()
        .create_new(true)
        .write(true)
        .open(path)
        .map_err(|_| "could not create mix staging file")?;
    let mut writer = BufWriter::new(file);
    for &sample in mix {
        writer
            .write_all(&(sample as f32).to_le_bytes())
            .map_err(|_| "could not write mix staging file")?;
    }
    writer
        .flush()
        .map_err(|_| "could not flush mix staging file".into())
}
impl Engine {
    pub(super) fn mix_audio(&self, args: &Value) -> R<Vec<Output>> {
        object(args, &["video", "output", "authorized_sfx_only", "tracks"])?;
        if args["authorized_sfx_only"] != true {
            return Err("explicit original/authorized local SFX confirmation required; no protected music reconstruction or external sources".into());
        }
        let video_name = string(args, "video")?;
        let output = string(args, "output")?;
        let video = self.safe_path(video_name, false, &["mp4"], MAX_FILE)?;
        let dest = self.path(output, true)?;
        let clip = video_clip(&video)?;
        let items = args["tracks"].as_array().ok_or("tracks array required")?;
        if items.is_empty() || items.len() > 8 {
            return Err("1..8 SFX tracks required".into());
        }
        let mut tracks = Vec::new();
        for row in items {
            object(
                row,
                &[
                    "path",
                    "trim_start_ms",
                    "duration_ms",
                    "timeline_offset_ms",
                    "gain_db",
                ],
            )?;
            let name = string(row, "path")?;
            let path = self.safe_path(name, false, &["wav"], MAX_WAV)?;
            let trim_ms = integer(row, "trim_start_ms", 0, MAX_SOURCE_MS)?;
            let duration_ms = integer(row, "duration_ms", 1, MAX_MIX_MS)?;
            let offset_ms = integer(row, "timeline_offset_ms", 0, MAX_MIX_MS)?;
            let gain_db = numeric(row, "gain_db", -60.0, 6.0)?;
            if (offset_ms + duration_ms) * 48 > clip.samples {
                return Err("SFX extends outside video timeline".into());
            }
            let (source_duration, channels) = wav_info(&path)?;
            if (trim_ms + duration_ms) as f64 > source_duration * 1000.0 + 1e-7 {
                return Err("SFX trim extends outside WAV source".into());
            }
            tracks.push((
                name.to_string(),
                Sfx {
                    path,
                    trim_ms,
                    duration_ms,
                    offset_ms,
                    gain_db,
                    channels,
                },
            ));
        }
        let mut mix = vec![0.0f64; (clip.samples * CHANNELS) as usize];
        for (name, t) in &tracks {
            // Validate again immediately before opening file, not just at plan creation.
            if self.safe_path(name, false, &["wav"], MAX_WAV)? != t.path {
                return Err("WAV path changed".into());
            }
            let decoded = decode(t)?;
            add_pcm(&mut mix, &decoded, t.offset_ms * 48, t.gain_db)?;
        }
        let pre_peak = peak(&mix)?;
        let temp = Temp::new(dest.parent().ok_or("output parent unavailable")?)?;
        let pcm = temp.root.join("mix.f32le");
        let out = temp.root.join("out.mp4");
        write_pcm(&pcm, &mix)?;
        drop(mix);
        if self.safe_path(video_name, false, &["mp4"], MAX_FILE)? != video {
            return Err("video path changed".into());
        }
        let mut c = ffmpeg("error");
        c.args(["-xerror", "-n", "-i"])
            .arg(&video)
            .args([
                "-protocol_whitelist",
                "file,pipe",
                "-format_whitelist",
                "f32le",
                "-f",
                "f32le",
                "-ar",
                "48000",
                "-ac",
                "2",
                "-i",
            ])
            .arg(&pcm)
            .args([
                "-map",
                "0:v:0",
                "-map",
                "1:a:0",
                "-c:v",
                "copy",
                "-c:a",
                "aac",
                "-profile:a",
                "aac_low",
                "-b:a",
                "192k",
                "-ar",
                "48000",
                "-ac",
                "2",
                "-threads",
                "1",
                "-map_metadata",
                "-1",
                "-map_chapters",
                "-1",
                "-sn",
                "-dn",
                "-movflags",
                "+faststart",
            ])
            .arg(&out);
        run(c, 1024, 128 * 1024, Duration::from_secs(45))?;
        let size = fs::metadata(&out).map_err(|_| "audio mux missing")?.len();
        if size == 0 || size > MAX_FILE {
            return Err("audio mux outside output size bound".into());
        }
        if packet_hash(&out)? != clip.hash {
            return Err(
                "video packet hashes/extradata/timestamps changed during mux; refused publication"
                    .into(),
            );
        }
        let meta = probe(&out)?;
        if meta["audio"]["codec"] != "aac"
            || meta["audio"]["channels"].as_u64() != Some(2)
            || parse_num(&meta["audio"]["sample_rate"]) != Some(48000.0)
        {
            return Err("unexpected audio output format".into());
        }
        for key in [
            "codec",
            "width",
            "height",
            "sample_aspect_ratio",
            "display_aspect_ratio",
            "rotation_deg",
            "time_base",
            "start_s",
        ] {
            if meta["video"][key] != clip.video_metadata[key] {
                return Err("video display properties changed during mux".into());
            }
        }
        let output_probe = inspect(&out, "mov")?;
        let streams = output_probe["streams"]
            .as_array()
            .ok_or("mux streams unavailable")?;
        let audio = streams
            .iter()
            .find(|x| x["codec_type"] == "audio")
            .ok_or("AAC output stream missing")?;
        if streams.len() != 2 || audio["profile"] != "LC" {
            return Err("unexpected mux stream count or profile".into());
        }
        let encoded_duration = duration_seconds(audio).ok_or("AAC stream duration unavailable")?;
        let target_duration = clip.samples as f64 / RATE as f64;
        if (encoded_duration - target_duration).abs() > 0.00101
            || (parse_num(&meta["duration_s"]).ok_or("mux duration unavailable")? - target_duration)
                .abs()
                > 0.002
        {
            return Err("encoded audio/container duration does not match preserved video".into());
        }
        let qc = audio_loudness::measure(&out, 0, clip.duration_ms)?;
        let count = qc["decoded_samples_per_channel"]
            .as_u64()
            .ok_or("missing decoded audio sample count")?;
        if count.abs_diff(clip.samples) > 1024 {
            return Err("audio duration differs from timeline by more than one AAC frame".into());
        }
        let offset = parse_num(&qc["audio_start_minus_video_start_ms"])
            .ok_or("missing audio/video stream start offset")?;
        if offset.abs() > 1.0 {
            return Err(
                "unexpected audio/video clock start difference; refused publication".into(),
            );
        }
        if count == 0 || (pre_peak.is_some() && qc["true_peak_dbtp"].is_null()) {
            return Err("post-encode audio verification unavailable".into());
        }
        if parse_num(&qc["sample_peak_dbfs"]).is_some_and(|x| x >= 0.0)
            || parse_num(&qc["true_peak_dbtp"]).is_some_and(|x| x >= 0.0)
        {
            return Err(
                "decoded AAC sample/true peak reaches full scale; lower SFX gains and retry".into(),
            );
        }
        // Repeat path policy immediately before atomic no-replace publication.
        if self.path(output, true)? != dest {
            return Err("output path changed".into());
        }
        check_cancelled()?;
        fs::hard_link(&out, &dest)
            .map_err(|_| "could not publish new output (possibly already exists)")?;
        Ok(text(
            json!({"output":output,"bytes":size,"tracks":tracks.len(),"sample_rate_hz":RATE,"channels":CHANNELS,
            "timeline_samples_per_channel":clip.samples,"timeline_duration_ms":clip.samples as f64/48.0,
            "mixed_pcm_sample_peak_dbfs":pre_peak,"encoded_audio_stream_duration_s":encoded_duration,"encoded_audio_qc":qc,"video_packet_sha256_and_timestamps_unchanged":true,
            "notes":"Authorized PCM SFX only; mono duplicated into stereo at unity; gain is explicit, no hidden limiter or normalization. Video packets, codec extradata and packet timebase/timestamps verified identical. AAC timing metadata is not perceptual sync; raw decoders may expose codec end padding outside the container playback duration."}),
        ))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn pcm(s: &[f32]) -> Vec<u8> {
        s.iter().flat_map(|x| x.to_le_bytes()).collect()
    }
    #[test]
    fn offset_gain_and_channels() {
        let mut mix = [0.0; 8];
        add_pcm(&mut mix, &pcm(&[0.4, -0.2]), 2, -6.020599913279624).unwrap();
        assert!((mix[4] - 0.2).abs() < 1e-7 && (mix[5] + 0.1).abs() < 1e-7);
        assert!(mix[..4].iter().all(|v| *v == 0.0));
    }
    #[test]
    fn sum_and_reject_clip() {
        let mut mix = [0.0; 2];
        let a = pcm(&[0.6, 0.6]);
        add_pcm(&mut mix, &a, 0, 0.0).unwrap();
        assert!(peak(&mix).unwrap().unwrap() < 0.0);
        add_pcm(&mut mix, &a, 0, 0.0).unwrap();
        assert!(peak(&mix).is_err());
    }
    #[test]
    fn invalid_bounds() {
        let mut mix = [0.0; 2];
        assert!(add_pcm(&mut mix, &pcm(&[1.0, 1.0]), 1, 0.0).is_err());
        assert!(add_pcm(&mut mix, &pcm(&[f32::NAN, 0.0]), 0, 0.0).is_err());
        assert!(add_pcm(&mut mix, &pcm(&[0.1, 0.1]), 0, 6.1).is_err());
        assert!(peak(&[0.0; 2]).unwrap().is_none());
    }
}
