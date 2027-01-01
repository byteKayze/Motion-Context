//! Bounded exact SHA-256 checksums of decoded native-size rawvideo packets.
//! Engine supplies a validated local path and request-scoped cooperative cancellation.
use crate::media::check_cancelled;
use serde_json::{Value, json};
use std::{
    fs,
    io::Read,
    path::Path,
    process::{Command, Stdio},
    thread,
    time::{Duration, Instant},
};

type R<T> = Result<T, String>;
const MAX_FILE: u64 = 512 * 1024 * 1024;
const MAX_FRAMES: u64 = 600;
const MAX_PIXELS: u64 = 3840 * 2160;
const PIXEL_BUDGET: u64 = 500_000_000;
const PACKET_BYTE_BUDGET: u64 = 2_000_000_000;
const FORMATS: &str = "mov,matroska,webm,avi";

fn bounded_read(r: impl Read, cap: usize) -> R<Vec<u8>> {
    let mut b = Vec::new();
    r.take(cap as u64 + 1)
        .read_to_end(&mut b)
        .map_err(|_| "media process pipe error".to_owned())?;
    if b.len() > cap {
        return Err("media process output exceeds cap".into());
    }
    Ok(b)
}

fn run(mut cmd: Command, stdout_cap: usize, timeout_s: u64, label: &str) -> R<Vec<u8>> {
    check_cancelled()?;
    let mut child = cmd
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .map_err(|_| format!("{label} unavailable"))?;
    let out = child.stdout.take().ok_or("missing stdout")?;
    let err = child.stderr.take().ok_or("missing stderr")?;
    let read_out = thread::spawn(move || bounded_read(out, stdout_cap));
    let read_err = thread::spawn(move || bounded_read(err, 256 * 1024));
    let began = Instant::now();
    let result = loop {
        if let Err(e) = check_cancelled() {
            let _ = child.kill();
            let _ = child.wait();
            break Err(e);
        }
        match child.try_wait() {
            Ok(Some(s)) => break Ok(s),
            Ok(None) if began.elapsed() < Duration::from_secs(timeout_s) => {
                thread::sleep(Duration::from_millis(10))
            }
            Ok(None) => {
                let _ = child.kill();
                let _ = child.wait();
                break Err(format!("{label} timed out"));
            }
            Err(_) => {
                let _ = child.kill();
                let _ = child.wait();
                break Err(format!("{label} wait failed"));
            }
        }
    };
    // Join both pipe readers after reap, including on cancellation. Report
    // the cancellation before interpreting a truncated decoder stream.
    let out = read_out.join().map_err(|_| "stdout reader failed");
    let err = read_err.join().map_err(|_| "stderr reader failed");
    let status = result?;
    let out = out??;
    let _ = err??;
    check_cancelled()?;
    if !status.success() {
        return Err(format!(
            "{label} rejected input; FFmpeg must support passthrough, -enc_time_base demux and native rawvideo"
        ));
    }
    Ok(out)
}

fn rational(s: &str) -> R<[i64; 2]> {
    let (a, b) = s.split_once('/').ok_or("invalid time base")?;
    let a: i64 = a.parse().map_err(|_| "invalid time base numerator")?;
    let b: i64 = b.parse().map_err(|_| "invalid time base denominator")?;
    if a <= 0 || b <= 0 {
        return Err("nonpositive time base".into());
    }
    Ok([a, b])
}
fn same_rational(a: [i64; 2], b: [i64; 2]) -> bool {
    i128::from(a[0]) * i128::from(b[1]) == i128::from(a[1]) * i128::from(b[0])
}
fn seconds(n: i64, base: [i64; 2]) -> f64 {
    n as f64 * base[0] as f64 / base[1] as f64
}
fn number(v: &Value) -> Option<f64> {
    v.as_f64()
        .or_else(|| v.as_str()?.parse().ok())
        .filter(|v| v.is_finite())
}

#[derive(Debug)]
struct Meta {
    width: u64,
    height: u64,
    time_base: [i64; 2],
    pix_fmt: String,
    duration: f64,
    start_s: Option<f64>,
}
fn inspect(path: &Path) -> R<Meta> {
    // Parent Engine also checks each component for symlinks/traversal; this module is not a sandbox.
    let stats = fs::symlink_metadata(path).map_err(|_| "input unavailable")?;
    if !stats.is_file()
        || stats.file_type().is_symlink()
        || stats.len() == 0
        || stats.len() > MAX_FILE
    {
        return Err("input must be a nonempty regular file <=512 MiB".into());
    }
    let ext = path
        .extension()
        .and_then(|v| v.to_str())
        .unwrap_or("")
        .to_ascii_lowercase();
    if !["mp4", "mov", "mkv", "webm", "avi", "m4v"].contains(&ext.as_str()) {
        return Err("unsupported media extension".into());
    }
    let mut c = Command::new("ffprobe");
    c.args([
        "-v",
        "error",
        "-protocol_whitelist",
        "file,pipe",
        "-format_whitelist",
        FORMATS,
        "-max_alloc",
        "67108864",
        "-probesize",
        "8388608",
        "-analyzeduration",
        "5000000",
        "-show_streams",
        "-show_format",
        "-of",
        "json",
        "-i",
    ])
    .arg(path);
    let raw = run(c, 512 * 1024, 15, "ffprobe")?;
    let v: Value = serde_json::from_slice(&raw).map_err(|_| "invalid ffprobe JSON")?;
    let vid = v["streams"]
        .as_array()
        .ok_or("no media streams")?
        .iter()
        .find(|s| s["codec_type"] == "video")
        .ok_or("no video stream")?;
    if vid["disposition"]["attached_pic"] == 1 {
        return Err("first video stream is cover art".into());
    }
    let width = vid["width"].as_u64().ok_or("invalid video width")?;
    let height = vid["height"].as_u64().ok_or("invalid video height")?;
    if width == 0
        || height == 0
        || width > 4096
        || height > 4096
        || width.saturating_mul(height) > MAX_PIXELS
    {
        return Err("native raster exceeds 4096 axes / UHD area cap".into());
    }
    let base = rational(
        vid["time_base"]
            .as_str()
            .ok_or("source time base unavailable")?,
    )?;
    let pix_fmt = vid["pix_fmt"]
        .as_str()
        .filter(|v| {
            !v.is_empty()
                && v.len() <= 64
                && v.chars().all(|c| c.is_ascii_alphanumeric() || c == '_')
        })
        .ok_or("source pixel format unavailable")?
        .to_owned();
    let duration = number(&v["format"]["duration"])
        .or_else(|| number(&vid["duration"]))
        .ok_or("media duration unavailable")?;
    if !(0.0 < duration && duration <= 600.0) {
        return Err("duration outside local limit".into());
    }
    if vid["avg_frame_rate"]
        .as_str()
        .and_then(|f| rational(f).ok())
        .is_some_and(|[n, d]| n as f64 / d as f64 > 120.0)
    {
        return Err("video rate exceeds 120fps".into());
    }
    Ok(Meta {
        width,
        height,
        time_base: base,
        pix_fmt,
        duration,
        start_s: number(&vid["start_time"]),
    })
}

#[derive(Debug)]
struct Frame {
    pts: i64,
    dts: i64,
    duration: i64,
    bytes: u64,
    hash: String,
}
fn one_header<T>(slot: &mut Option<T>, value: T, label: &str) -> R<()> {
    if slot.replace(value).is_some() {
        return Err(format!("duplicate framehash {label} header"));
    }
    Ok(())
}
fn parse(raw: &[u8], meta: &Meta, requested: u64) -> R<([i64; 2], Vec<Frame>)> {
    let s = std::str::from_utf8(raw).map_err(|_| "framehash output not UTF-8")?;
    let mut base = None;
    let mut hash_type = None;
    let mut dimensions = None;
    let mut codec = None;
    let mut media = None;
    let mut frames: Vec<Frame> = Vec::new();
    let mut total_bytes = 0_u64;
    for line in s.lines().map(str::trim).filter(|l| !l.is_empty()) {
        if let Some(v) = line.strip_prefix("#tb 0:") {
            one_header(&mut base, rational(v.trim())?, "time base")?;
            continue;
        }
        if let Some(v) = line.strip_prefix("#hash:") {
            one_header(&mut hash_type, v.trim(), "algorithm")?;
            continue;
        }
        if let Some(v) = line.strip_prefix("#dimensions 0:") {
            let (w, h) = v
                .trim()
                .split_once('x')
                .ok_or("invalid framehash dimensions")?;
            one_header(
                &mut dimensions,
                (
                    w.parse::<u64>().map_err(|_| "invalid frame width")?,
                    h.parse::<u64>().map_err(|_| "invalid frame height")?,
                ),
                "dimensions",
            )?;
            continue;
        }
        if let Some(v) = line.strip_prefix("#codec_id 0:") {
            one_header(&mut codec, v.trim(), "codec")?;
            continue;
        }
        if let Some(v) = line.strip_prefix("#media_type 0:") {
            one_header(&mut media, v.trim(), "media type")?;
            continue;
        }
        if line.starts_with("#tb ")
            || line.starts_with("#dimensions ")
            || line.starts_with("#codec_id ")
            || line.starts_with("#media_type ")
        {
            return Err("unexpected framehash stream header".into());
        }
        if line.starts_with('#') {
            continue;
        }
        if u64::try_from(frames.len()).unwrap_or(u64::MAX) >= requested {
            return Err("framehash returned more frames than requested".into());
        }
        let fields: Vec<_> = line.split(',').map(str::trim).collect();
        if fields.len() != 6 || fields[0] != "0" {
            return Err("invalid framehash packet row".into());
        }
        let dts: i64 = fields[1].parse().map_err(|_| "invalid frame DTS")?;
        let pts: i64 = fields[2].parse().map_err(|_| "invalid frame PTS")?;
        let duration: i64 = fields[3].parse().map_err(|_| "invalid frame duration")?;
        let bytes: u64 = fields[4].parse().map_err(|_| "invalid frame byte size")?;
        let hash = fields[5];
        if duration < 0
            || bytes == 0
            || bytes > 64 * 1024 * 1024
            || hash.len() != 64
            || !hash.bytes().all(|b| b.is_ascii_hexdigit())
        {
            return Err("invalid rawvideo checksum row".into());
        }
        total_bytes = total_bytes
            .checked_add(bytes)
            .ok_or("byte budget overflow")?;
        if total_bytes > PACKET_BYTE_BUDGET {
            return Err("native packet byte budget exceeded".into());
        }
        if frames
            .last()
            .is_some_and(|p| p.pts > pts || p.bytes != bytes)
        {
            return Err(
                "nonmonotonic PTS or changing native packet size; mixed raster unsupported".into(),
            );
        }
        if dts != pts {
            return Err("rawvideo packet clock ambiguous: DTS differs from PTS".into());
        }
        frames.push(Frame {
            pts,
            dts,
            duration,
            bytes,
            hash: hash.to_ascii_lowercase(),
        });
    }
    let base = base.ok_or("missing output time base")?;
    if !same_rational(base, meta.time_base) {
        return Err("framehash time base differs from demux stream".into());
    }
    if hash_type != Some("SHA256")
        || codec != Some("rawvideo")
        || media != Some("video")
        || dimensions != Some((meta.width, meta.height))
    {
        return Err("framehash header does not prove native size rawvideo SHA-256".into());
    }
    Ok((base, frames))
}

/// Start is relative to FFmpeg's input seek timeline; returned integer PTS is the demux source clock.
/// The caller must pass a local path validated by its project-root policy. This function never writes media.
pub fn scan_integrity(path: &Path, start_ms: u64, frame_count: u64) -> R<Value> {
    if start_ms > 600_000 || !(1..=MAX_FRAMES).contains(&frame_count) {
        return Err("request start 0..600000 ms, count 1..600 frames".into());
    }
    let meta = inspect(path)?;
    if start_ms as f64 / 1000.0 >= meta.duration {
        return Err("start is outside video duration".into());
    }
    let pixels = meta
        .width
        .checked_mul(meta.height)
        .and_then(|v| v.checked_mul(frame_count))
        .ok_or("decode budget overflow")?;
    if pixels > PIXEL_BUDGET {
        return Err(format!(
            "native scan pixel budget exceeded; request <= {} frames at this resolution",
            PIXEL_BUDGET / (meta.width * meta.height)
        ));
    }
    // `-pix_fmt +` disables automatic conversion; unsupported formats fail instead of silently resampling.
    // No filters / scale / crop / deinterlace: encoded orientation (noautorotate), decoder raster as rawvideo.
    let mut c = Command::new("ffmpeg");
    c.args([
        "-hide_banner",
        "-loglevel",
        "error",
        "-nostdin",
        "-xerror",
        "-protocol_whitelist",
        "file,pipe",
        "-format_whitelist",
        FORMATS,
        "-max_alloc",
        "67108864",
        "-probesize",
        "8388608",
        "-analyzeduration",
        "5000000",
        "-copyts",
        "-ss",
        &format!("{}.{:03}", start_ms / 1000, start_ms % 1000),
        "-noautorotate",
        "-threads",
        "1",
        "-i",
    ])
    .arg(path)
    .args([
        "-map",
        "0:v:0",
        "-an",
        "-sn",
        "-dn",
        "-frames:v",
        &frame_count.to_string(),
        "-fps_mode",
        "passthrough",
        "-enc_time_base",
        "demux",
        "-avoid_negative_ts",
        "disabled",
        "-c:v",
        "rawvideo",
        "-pix_fmt",
        "+",
        "-threads:v",
        "1",
        "-f",
        "framehash",
        "-hash",
        "sha256",
        "pipe:1",
    ]);
    let raw = run(c, 256 * 1024, 60, "frame integrity decoder")?;
    let (base, frames) = parse(&raw, &meta, frame_count)?;
    let mut previous: Option<&Frame> = None;
    let mut duplicates = 0_u64;
    let rows=frames.iter().enumerate().map(|(i,f)|{
        let duplicate=previous.map(|p|p.bytes==f.bytes&&p.hash==f.hash);
        if duplicate==Some(true) {duplicates+=1;}
        previous=Some(f);
        let pts_s=seconds(f.pts,base);
        json!({"index_in_window":i,"source_pts_ticks":f.pts,"source_dts_ticks":f.dts,"source_pts_seconds":pts_s,"source_pts_relative_seconds":meta.start_s.map(|v|pts_s-v),"packet_duration_ticks":f.duration,"rawvideo_byte_count":f.bytes,"sha256":f.hash,"same_as_previous":duplicate})
    }).collect::<Vec<_>>();
    Ok(
        json!({"requested_start_ms":start_ms,"requested_frames":frame_count,"decoded_frames":frames.len(),"short_window":(frames.len() as u64)<frame_count,"source_time_base":base,"source_width":meta.width,"source_height":meta.height,"source_pixel_format":meta.pix_fmt,"source_start_seconds":meta.start_s,"hash_algorithm":"SHA-256","hash_basis":"decoded native-size rawvideo packet bytes in encoded orientation, no scale or resampling","fps_resampling":false,"adjacent_exact_duplicates":duplicates,"frames":rows,"note":"Exact byte equality within this window, not semantic similarity or freeze classification. First frame has no predecessor within the window. Short windows may be EOF; seek is relative to the input timeline, exact source ticks are authoritative. Mixed raster unsupported; hashes need not match across decoder implementations/builds. No audio readout."}),
    )
}

#[cfg(test)]
mod tests {
    use super::*;
    const H: &str = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef";
    fn meta() -> Meta {
        Meta {
            width: 160,
            height: 90,
            time_base: [1, 1000],
            pix_fmt: "bgr0".into(),
            duration: 4.0,
            start_s: Some(0.0),
        }
    }
    fn header() -> String {
        "#hash: SHA256\n#tb 0: 1/1000\n#media_type 0: video\n#codec_id 0: rawvideo\n#dimensions 0: 160x90\n".into()
    }
    fn row(pts: i64, size: u64) -> String {
        format!("0, {pts}, {pts}, 40, {size}, {H}\n")
    }
    #[test]
    fn exact_signed_pts_and_rows() {
        let s = header() + &row(-40, 57600) + &row(123, 57600);
        let (base, rows) = parse(s.as_bytes(), &meta(), 2).unwrap();
        assert_eq!(base, [1, 1000]);
        assert_eq!(rows[0].pts, -40);
        assert_eq!(rows[1].duration, 40);
        assert_eq!(rows[1].hash, H);
    }
    #[test]
    fn short_and_empty_rows() {
        assert_eq!(parse(header().as_bytes(), &meta(), 5).unwrap().1.len(), 0);
        assert_eq!(
            parse((header() + &row(1, 57600)).as_bytes(), &meta(), 5)
                .unwrap()
                .1
                .len(),
            1
        );
    }
    #[test]
    fn reject_wrong_basis() {
        for (from, to) in [
            ("SHA256", "MD5"),
            ("rawvideo", "h264"),
            ("160x90", "80x45"),
            ("1/1000", "1/24"),
            ("video", "audio"),
        ] {
            let s = header().replace(from, to) + &row(0, 57600);
            assert!(parse(s.as_bytes(), &meta(), 1).is_err());
        }
    }
    #[test]
    fn reject_bad_rows() {
        for s in [
            header() + &row(1, 0),
            header() + &row(2, 57600) + &row(1, 57600),
            header() + &row(1, 57600) + &row(2, 4),
            header() + &row(1, 57600) + &row(2, 57600) + &row(3, 57600),
            header() + "0,0,0,40,57600,xyz\n",
            header() + "1,0,0,40,57600,012345\n",
            header() + &format!("0, 0, 1, 40, 57600, {H}\n"),
            header() + "#tb 0: 1/1000\n",
        ] {
            assert!(parse(s.as_bytes(), &meta(), 2).is_err());
        }
    }
    #[test]
    fn cap_and_bad_requests() {
        let p = Path::new("does-not-exist.mp4");
        assert!(scan_integrity(p, 0, 0).is_err());
        assert!(scan_integrity(p, 0, 601).is_err());
        assert!(scan_integrity(p, 600_001, 1).is_err());
        assert!(scan_integrity(p, 0, 1).is_err());
    }
}
