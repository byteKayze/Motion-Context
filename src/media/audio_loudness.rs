//! EBU R128 measurement of decoded local source audio, no audio bytes returned.
//! Parent module must provide ffmpeg(), run(), FORMATS, parse_num(), and R<T>.
use super::{FORMATS, R, ffmpeg, parse_num, run};
use serde_json::{Value, json};
use std::path::Path;
use std::process::Command;
use std::time::Duration;

#[derive(Default, Debug)]
struct Meter {
    integrated: Option<f64>,
    threshold: Option<f64>,
    range: Option<f64>,
    range_threshold: Option<f64>,
    range_low: Option<f64>,
    range_high: Option<f64>,
    sample_peak: Option<f64>,
    true_peak: Option<f64>,
    sample_count: Option<u64>,
    saw_sample_peak: bool,
    saw_true_peak: bool,
}

fn number(line: &str, prefix: &str, suffix: &str) -> Option<f64> {
    let v = line
        .strip_prefix(prefix)?
        .trim()
        .strip_suffix(suffix)?
        .trim();
    v.parse::<f64>().ok().filter(|n| n.is_finite())
}

fn log_message<'a>(line: &'a str, component: &str) -> Option<&'a str> {
    let prefix = format!("[Parsed_{component}_");
    let (index, rest) = line.strip_prefix(&prefix)?.split_once(" @ ")?;
    if index.is_empty() || !index.bytes().all(|c| c.is_ascii_digit()) {
        return None;
    }
    let (address, message) = rest.split_once("] ")?;
    let address = address.strip_prefix("0x")?;
    if address.is_empty() || !address.bytes().all(|c| c.is_ascii_hexdigit()) {
        return None;
    }
    Some(message)
}

fn parse_meter(log: &str) -> R<Meter> {
    let mut m = Meter::default();
    let mut summary_count = 0;
    let mut section = 0;
    for line in log.lines() {
        if let Some("Summary:") = log_message(line, "ebur128") {
            summary_count += 1;
            section = 0;
            continue;
        }
        if let Some(message) = log_message(line, "astats") {
            if let Some(n) = message.strip_prefix("Number of samples: ") {
                let n = n
                    .trim()
                    .parse::<f64>()
                    .map_err(|_| "invalid sample count")?;
                if !n.is_finite()
                    || !(0.0..=100_000_000.0).contains(&n)
                    || n.fract() != 0.0
                    || m.sample_count.replace(n as u64).is_some()
                {
                    return Err("invalid or multiple sample counts".into());
                }
            }
        }
        if summary_count != 1 {
            continue;
        }
        if line.starts_with('[') {
            section = 0;
            continue;
        }
        let l = line.trim();
        match l {
            "Integrated loudness:" => section = 1,
            "Loudness range:" => section = 2,
            "Sample peak:" => section = 3,
            "True peak:" => section = 4,
            _ => match section {
                1 => {
                    if l.starts_with("I:") {
                        m.integrated = number(l, "I:", "LUFS");
                    }
                    if l.starts_with("Threshold:") {
                        m.threshold = number(l, "Threshold:", "LUFS");
                    }
                }
                2 => {
                    if l.starts_with("LRA:") {
                        m.range = number(l, "LRA:", "LU");
                    }
                    if l.starts_with("Threshold:") {
                        m.range_threshold = number(l, "Threshold:", "LUFS");
                    }
                    if l.starts_with("LRA low:") {
                        m.range_low = number(l, "LRA low:", "LUFS");
                    }
                    if l.starts_with("LRA high:") {
                        m.range_high = number(l, "LRA high:", "LUFS");
                    }
                }
                3 if l.starts_with("Peak:") => {
                    m.saw_sample_peak = true;
                    m.sample_peak = number(l, "Peak:", "dBFS");
                }
                4 if l.starts_with("Peak:") => {
                    m.saw_true_peak = true;
                    // FFmpeg uses dBFS in its text summary for both modes.
                    // For a true-peak measurement (oversampled), the proper unit is dBTP.
                    m.true_peak = number(l, "Peak:", "dBFS").or_else(|| number(l, "Peak:", "dBTP"));
                }
                _ => {}
            },
        }
    }
    // A reinitialized filter may print independent partial summaries. Never merge them.
    if summary_count != 1
        || m.integrated.is_none()
        || m.threshold.is_none()
        || m.range.is_none()
        || m.range_threshold.is_none()
        || !m.saw_sample_peak
        || !m.saw_true_peak
    {
        return Err("missing or ambiguous EBU R128 summary".into());
    }
    if m.sample_count.is_none() {
        // ffmpeg 7.x prints 0.0 peaks even for wholly empty output; these are not measurements.
        let empty = log.lines().any(|l| {
            (l.starts_with("[out#") && l.contains("Output file is empty, nothing was encoded"))
                || (l.starts_with("[af#") && l.contains("No filtered frames for output stream"))
        });
        if !empty {
            return Err("decoded audio sample count unavailable".into());
        }
        m.sample_count = Some(0);
    }
    Ok(m)
}

fn meter_values(m: Meter, rate: u64) -> Value {
    let count = m.sample_count.unwrap_or(0);
    let elapsed = count as f64 / rate as f64;
    let integrated = m.integrated.filter(|v| elapsed >= 0.4 && *v > -70.0);
    let lra = m.range.filter(|v| {
        integrated.is_some()
            && elapsed >= 3.0
            && *v >= 0.0
            && m.range_low.is_some()
            && m.range_high.is_some()
            && m.range_threshold
                .is_some_and(|x| x != 0.0 || m.range_low != Some(0.0) || m.range_high != Some(0.0))
    });
    let measured = count != 0;
    json!({
        "analysis_status": if !measured {"no_decoded_audio_in_window"} else if integrated.is_none() {"integrated_unavailable_or_below_gate"} else {"measured"},
        "decoded_samples_per_channel": count,
        "decoded_audio_seconds": elapsed,
        "integrated_lufs": integrated,
        "loudness_range_lu": lra,
        "sample_peak_dbfs": if measured {m.sample_peak} else {None},
        "true_peak_dbtp": if measured {m.true_peak} else {None},
        "integrated_gate_note": "null when under 400ms or at/below the rounded -70 LUFS EBU gate; a finite peak can still exist",
        "range_note": "null without qualifying >=3s short-term material; a measured 0 LU is valid",
        "peak_note": "null for silence (-inf), empty audio or unavailable nonfinite peaks. FFmpeg's true-peak summary text says dBFS, but this oversampled reading is dBTP. Not a clipping guarantee."
    })
}

fn clock_start(stream: &Value) -> Option<f64> {
    let exact = || -> Option<f64> {
        let ticks = stream["start_pts"].as_i64()?;
        let (num, den) = stream["time_base"].as_str()?.split_once('/')?;
        let numerator = num.parse::<u32>().ok()?;
        let denominator = den.parse::<u32>().ok()?;
        if numerator == 0 || denominator == 0 {
            return None;
        }
        Some(ticks as f64 * numerator as f64 / denominator as f64)
    };
    exact()
        .or_else(|| parse_num(&stream["start_time"]))
        .filter(|t| t.is_finite())
}

/// Call only with a path already authorized by Engine::path/window. Times are
/// relative to FFmpeg's container start; missing audio is never replaced with silence.
pub(super) fn measure(path: &Path, start_ms: u64, duration_ms: u64) -> R<Value> {
    if start_ms > 600_000 || !(200..=30_000).contains(&duration_ms) {
        return Err("audio QC window outside 200..30000 ms bounds".into());
    }
    // Need the real stream index and both stream clock origins, without exporting metadata tags.
    let mut p = Command::new("ffprobe");
    p.args(["-v","error","-protocol_whitelist","file,pipe","-format_whitelist",FORMATS,
        "-max_alloc","67108864","-probesize","8388608","-analyzeduration","5000000",
        "-show_entries","stream=index,codec_type,start_time,start_pts,time_base,duration,sample_rate,channels,channel_layout:stream_disposition=attached_pic:format=start_time,duration",
        "-of","json","-i"]).arg(path).env("LC_ALL","C").env("AV_LOG_FORCE_NOCOLOR","1");
    let (out, _) = run(p, 128 * 1024, 64 * 1024, Duration::from_secs(15))?;
    let v: Value = serde_json::from_slice(&out).map_err(|_| "invalid audio stream probe")?;
    let streams = v["streams"].as_array().ok_or("media streams unavailable")?;
    let video = streams
        .iter()
        .find(|s| s["codec_type"] == "video" && s["disposition"]["attached_pic"] != 1)
        .ok_or("audio QC requires an actual video stream")?;
    let media_duration = parse_num(&v["format"]["duration"])
        .or_else(|| parse_num(&video["duration"]))
        .ok_or("container duration unavailable")?;
    if media_duration <= 0.0
        || media_duration > 600.0
        || (start_ms + duration_ms) as f64 > media_duration * 1000.0 + 1.0
    {
        return Err("audio QC window outside bounded source".into());
    }
    let Some(audio) = streams.iter().find(|s| s["codec_type"] == "audio") else {
        return Ok(
            json!({"audio_present":false,"analysis_status":"no_audio_stream",
            "decoded_samples_per_channel":0,"decoded_audio_seconds":0,
            "source_channel_count":null,"source_sample_rate_hz":null,"stream_index":null,
            "audio_start_minus_video_start_ms":null,
            "window_start_ms":start_ms,"window_duration_ms":duration_ms,
            "integrated_lufs":null,"loudness_range_lu":null,"sample_peak_dbfs":null,"true_peak_dbtp":null}),
        );
    };
    let index = audio["index"]
        .as_u64()
        .ok_or("audio stream index unavailable")?;
    let channels = audio["channels"]
        .as_u64()
        .filter(|c| (1..=8).contains(c))
        .ok_or("unsupported channel count")?;
    let rate = parse_num(&audio["sample_rate"])
        .filter(|n| n.fract() == 0.0 && (8000.0..=192000.0).contains(n))
        .ok_or("unsupported audio rate")? as u64;
    let audio_start = clock_start(audio);
    let video_start = clock_start(video);
    let format_start = parse_num(&v["format"]["start_time"]);
    let offset = audio_start.zip(video_start).map(|(a, b)| (a - b) * 1000.0);

    let start = format!("{:.3}", start_ms as f64 / 1000.0);
    let len = format!("{:.3}", duration_ms as f64 / 1000.0);
    let map = format!("0:{index}");
    // Input -t bounds demuxing; timestamp trim bounds the signal passed to the meter.
    // No -ac/-ar before measurement: preserve source channel layout and sample rate.
    // Internal oversampling is performed by ebur128's true-peak scanner.
    let filter = format!(
        "atrim=start=0:end={len},astats=measure_perchannel=none:measure_overall=Number_of_samples,ebur128=peak=sample+true:framelog=verbose"
    );
    let mut c = ffmpeg("info");
    c.env("LC_ALL", "C")
        .env("AV_LOG_FORCE_NOCOLOR", "1")
        .args(["-xerror", "-ss", &start, "-t", &len, "-i"])
        .arg(path)
        .args([
            "-map",
            &map,
            "-vn",
            "-sn",
            "-dn",
            "-map_metadata",
            "-1",
            "-af",
            &filter,
            "-f",
            "null",
            "-",
        ]);
    let (_, logs) = run(c, 1024, 256 * 1024, Duration::from_secs(30))?;
    let log = String::from_utf8_lossy(&logs);
    let m = parse_meter(&log)?;
    let maximum = duration_ms * rate / 1000 + 1;
    if m.sample_count.is_some_and(|n| n > maximum) {
        return Err("decoded audio exceeds requested window (overlap/timebase ambiguity)".into());
    }
    let mut result = meter_values(m, rate);
    result["audio_present"] = json!(true);
    result["stream_index"] = json!(index);
    result["source_sample_rate_hz"] = json!(rate);
    result["source_channel_count"] = json!(channels);
    result["source_channel_layout"] = json!(audio["channel_layout"].as_str().filter(|s| {
        s.len() <= 64
            && s.bytes()
                .all(|x| x.is_ascii_alphanumeric() || b" ._()+-/".contains(&x))
    }));
    result["audio_stream_start_s"] = json!(audio_start);
    result["video_stream_start_s"] = json!(video_start);
    result["container_start_s"] = json!(format_start);
    result["audio_stream_duration_s"] = json!(parse_num(&audio["duration"]));
    result["audio_start_minus_video_start_ms"] = json!(offset);
    result["window_start_ms"] = json!(start_ms);
    result["window_duration_ms"] = json!(duration_ms);
    result["method"] = json!(
        "FFmpeg ebur128=peak=sample+true, source channels preserved; 0.1 dB/LU summary resolution"
    );
    result["caution"] = json!(
        "Window is relative to container start; short or absent decoded coverage is not synthetic silence. Stream start offset uses ffprobe PTS/time base when available (else start_time); it is metadata, not waveform onset or perceptual A/V sync. No whole-program claim or audio returned."
    );
    Ok(result)
}

#[cfg(test)]
mod tests {
    use super::*;
    fn fixture(i: &str, other: &str, sp: &str, tp: &str, count: &str) -> String {
        format!(
            "[Parsed_ebur128_2 @ 0xabc] Summary:\n\n Integrated loudness:\n I: {i} LUFS\n Threshold: -30.0 LUFS\n\n Loudness range:\n LRA: 0.0 LU\n Threshold: {other} LUFS\n LRA low: 0.0 LUFS\n LRA high: 0.0 LUFS\n\n Sample peak:\n Peak: {sp} dBFS\n\n True peak:\n Peak: {tp} dBFS\n[Parsed_astats_1 @ 0xabc] Number of samples: {count}\n"
        )
    }
    #[test]
    fn exact_pts_start_and_fallback() {
        let measured =
            clock_start(&json!({"start_pts":1024,"time_base":"1/48000","start_time":"0.021333"}))
                .unwrap();
        assert!((measured * 1000.0 - 21.3333333333).abs() < 1e-8);
        assert_eq!(
            clock_start(&json!({"start_pts":0,"time_base":"1/0","start_time":"0.500000"})),
            Some(0.5)
        );
        assert_eq!(clock_start(&json!({"start_time":"N/A"})), None);
    }
    #[test]
    fn distinct_peak_units() {
        let v = meter_values(
            parse_meter(&fixture("-13.0", "-33.0", "-2.5", "0.5", "192000")).unwrap(),
            48_000,
        );
        assert_eq!(v["integrated_lufs"], -13.0);
        assert_eq!(v["sample_peak_dbfs"], -2.5);
        assert_eq!(v["true_peak_dbtp"], 0.5);
        assert_eq!(v["loudness_range_lu"], 0.0);
    }
    #[test]
    fn exact_silence_is_null_not_zero() {
        let v = meter_values(
            parse_meter(&fixture("-70.0", "0.0", "-inf", "-inf", "192000")).unwrap(),
            48_000,
        );
        for k in [
            "integrated_lufs",
            "loudness_range_lu",
            "sample_peak_dbfs",
            "true_peak_dbtp",
        ] {
            assert!(v[k].is_null());
        }
        assert_eq!(v["decoded_samples_per_channel"], 192000);
    }
    #[test]
    fn gates_peak_still_valid_and_short_lra_null() {
        let v = meter_values(
            parse_meter(&fixture("-70.0", "0.0", "-100.0", "-99.9", "192000")).unwrap(),
            48_000,
        );
        assert!(v["integrated_lufs"].is_null());
        assert!(v["loudness_range_lu"].is_null());
        assert_eq!(v["true_peak_dbtp"], -99.9);
        let v = meter_values(
            parse_meter(&fixture("-12.0", "-32.0", "-6.0", "-5.0", "96000")).unwrap(),
            48_000,
        );
        assert_eq!(v["integrated_lufs"], -12.0);
        assert!(v["loudness_range_lu"].is_null());
        let v = meter_values(
            parse_meter(&fixture("-12.0", "-32.0", "-6.0", "-5.0", "12000")).unwrap(),
            48_000,
        );
        assert!(v["integrated_lufs"].is_null());
        assert_eq!(v["true_peak_dbtp"], -5.0);
    }
    #[test]
    fn empty_summary_placeholder_not_clipping() {
        let f = fixture("-70.0", "0.0", "0.0", "0.0", "0");
        let s = f.split("[Parsed_astats_1").next().unwrap().to_string()
            + "[out#0/null @ 0xabc] Output file is empty, nothing was encoded\n";
        let v = meter_values(parse_meter(&s).unwrap(), 48_000);
        assert_eq!(v["analysis_status"], "no_decoded_audio_in_window");
        assert!(v["true_peak_dbtp"].is_null());
    }
    #[test]
    fn reject_missing_and_multiple_summaries() {
        let f = fixture("-15.0", "-32.0", "-6.0", "-5.0", "12000");
        assert!(parse_meter(&format!("{f}{f}")).is_err());
        assert!(parse_meter("Summary:\n I: -9.0 LUFS").is_err());
        assert!(parse_meter(f.split("[Parsed_astats_1").next().unwrap()).is_err());
        assert!(parse_meter(&f.replace("True peak:", "Unlabeled peak:")).is_err());
    }
}
