//! Opt-in RGB evidence from the same native temporal decode as scan_timeline.
//! FFmpeg splits decoded frames, makes independent 160² gray/RGB branches, and
//! transports the gray byte as the fourth channel of RGBA. No source alpha used.
use super::{R, Stamp, motion_phase};
use serde_json::{Value, json};

const SIDE: usize = 160;
const PIXELS: usize = SIDE * SIDE;
const PACKED: usize = PIXELS * 4;
const CAP: usize = 360;
pub(super) const STDOUT_CAP: usize = 40 * 1024 * 1024;
pub(super) const STDERR_CAP: usize = 4 * 1024 * 1024;
pub(super) const FILTER: &str = "showinfo,split=2[gs][rs];[gs]scale=160:160,setsar=1,format=gray,showinfo@motion_rgb_gray[g];[rs]scale=160:160,setsar=1,format=rgb24,showinfo@motion_rgb_color[r];[r][g]alphamerge=shortest=1:repeatlast=0,format=rgba,showinfo@motion_rgb_out";
const GRAY: &str = "[showinfo@motion_rgb_gray @";
const RGB: &str = "[showinfo@motion_rgb_color @";
const OUT: &str = "[showinfo@motion_rgb_out @";

// Keep source-only showinfo log for the existing source PTS parser. Named log
// branches use an independent strict parser and are never mistaken for source rows.
pub(super) fn source_log(log: &[u8]) -> Vec<u8> {
    let mut dst = Vec::new();
    for line in String::from_utf8_lossy(log).lines() {
        let t = line.trim_start();
        if [GRAY, RGB, OUT].iter().any(|prefix| t.starts_with(prefix)) {
            continue;
        }
        dst.extend_from_slice(line.as_bytes());
        dst.push(b'\n');
    }
    dst
}

#[derive(Clone, Copy)]
struct Receipt {
    tick: i64,
    base: [i64; 2],
    checksum: u32,
}
fn branch_rows(log: &[u8], prefix: &str, fmt: &str, count: usize) -> R<Vec<Receipt>> {
    let log = String::from_utf8_lossy(log);
    let mut rows = Vec::with_capacity(count);
    let mut base = None;
    for line in log.lines() {
        let line = line.trim_start();
        if !line.starts_with(prefix) {
            continue;
        }
        let (_, tail) = line
            .split_once("] ")
            .ok_or("malformed paired decoder log")?;
        let tail = tail.trim_start();
        if let Some(config) = tail.strip_prefix("config in time_base:") {
            base = config
                .trim_start()
                .split([',', ' '])
                .next()
                .and_then(|v| v.split_once('/'))
                .and_then(|(a, b)| Some([a.parse::<i64>().ok()?, b.parse::<i64>().ok()?]))
                .filter(|[a, b]| {
                    *a > 0 && *b > 0 && *a <= i32::MAX as i64 && *b <= i32::MAX as i64
                });
        }
        if let Some(rest) = tail.strip_prefix("n:") {
            let index = rest
                .split_whitespace()
                .next()
                .and_then(|i| i.parse::<usize>().ok());
            let token = |label: &str| {
                rest.split_once(label)
                    .and_then(|(_, v)| v.split_whitespace().next())
            };
            if index != Some(rows.len())
                || token(" fmt:") != Some(fmt)
                || token(" s:") != Some("160x160")
            {
                return Err("paired decoder frame index/size/format mismatch".into());
            }
            let stamp = Receipt {
                tick: token(" pts:")
                    .and_then(|v| v.parse::<i64>().ok())
                    .ok_or("paired decoder missing exact ticks")?,
                base: base.ok_or("paired decoder missing time base")?,
                checksum: token(" checksum:")
                    .and_then(|v| u32::from_str_radix(v, 16).ok())
                    .ok_or("paired decoder missing checksum")?,
            };
            if rows.first().is_some_and(|p: &Receipt| p.base != stamp.base) {
                return Err("paired decoder time base changed".into());
            }
            rows.push(stamp);
            if rows.len() == count {
                return Ok(rows);
            }
        }
    }
    Err("paired decoder log missing frame rows".into())
}
fn same_pts(r: Receipt, s: Stamp) -> bool {
    let Some(tick) = s.ticks else {
        return false;
    };
    let Some([a, b]) = s.base else {
        return false;
    };
    if !(1..=i32::MAX as i64).contains(&a) || !(1..=i32::MAX as i64).contains(&b) {
        return false;
    }
    // i64 ticks × two positive i32 rationals are within i128. This avoids lossy
    // seconds comparison and permits an equivalent framesync output time base.
    tick as i128 * a as i128 * r.base[1] as i128 == r.tick as i128 * r.base[0] as i128 * b as i128
}

// FFmpeg showinfo uses av_adler32_update with initial value zero (not zlib's 1).
// Every channel has ≤102,400 bytes/frame, so unreduced sums fit in u64 by far.
#[derive(Default)]
struct Adler {
    a: u64,
    b: u64,
}
impl Adler {
    fn byte(&mut self, v: u8) {
        self.a += v as u64;
        self.b += self.a;
    }
    fn finish(&self) -> u32 {
        ((self.b % 65521) as u32) << 16 | (self.a % 65521) as u32
    }
}

/// Bind all three named branch receipts to the source timeline and independently
/// compare the actual packed bytes to each branch Adler checksum; fail closed if
/// filter negotiation changes either branch during the transport packing.
pub(super) fn unpack_gray(
    packed: &[u8],
    log: &[u8],
    stamps: &[Stamp],
    requested: usize,
) -> R<Vec<u8>> {
    if packed.is_empty()
        || packed.len() % PACKED != 0
        || packed.len() / PACKED > CAP
        || packed.len() / PACKED > requested
    {
        return Err("invalid paired RGB/gray frame data".into());
    }
    let n = packed.len() / PACKED;
    let stamps = stamps
        .get(..n)
        .ok_or("paired decoder missing source frames")?;
    let gr = branch_rows(log, GRAY, "gray", n)?;
    let rgb = branch_rows(log, RGB, "rgb24", n)?;
    let out = branch_rows(log, OUT, "rgba", n)?;
    let mut gray = Vec::with_capacity(n * PIXELS);
    for (i, frame) in packed.chunks_exact(PACKED).enumerate() {
        if ![gr[i], rgb[i], out[i]]
            .iter()
            .all(|&r| same_pts(r, stamps[i]))
        {
            return Err("paired RGB/gray/source PTS mismatch".into());
        }
        let (mut g, mut c, mut p) = (Adler::default(), Adler::default(), Adler::default());
        for px in frame.chunks_exact(4) {
            for &v in &px[..3] {
                c.byte(v);
                p.byte(v);
            }
            g.byte(px[3]);
            p.byte(px[3]);
            gray.push(px[3]);
        }
        if (g.finish(), c.finish(), p.finish())
            != (gr[i].checksum, rgb[i].checksum, out[i].checksum)
        {
            return Err("paired RGB/gray transport checksum mismatch".into());
        }
    }
    Ok(gray)
}

#[derive(Clone, Copy)]
struct Region([usize; 4]);
impl Region {
    fn pixels(self) -> u64 {
        let [x0, y0, x1, y1] = self.0;
        ((x1 - x0) * (y1 - y0)) as u64
    }
    fn diff(self, a: &[u8], b: &[u8]) -> [u64; 3] {
        let [x0, y0, x1, y1] = self.0;
        let mut result = [0u64; 3];
        for y in y0..y1 {
            let offset = (y * SIDE + x0) * 4;
            let end = (y * SIDE + x1) * 4;
            for (a, b) in a[offset..end]
                .chunks_exact(4)
                .zip(b[offset..end].chunks_exact(4))
            {
                let dr = a[0].abs_diff(b[0]);
                let dg = a[1].abs_diff(b[1]);
                let db = a[2].abs_diff(b[2]);
                let max = dr.max(dg).max(db);
                result[0] += dr as u64 + dg as u64 + db as u64;
                result[1] += max as u64;
                result[2] += u64::from(max > 10);
            }
        }
        result
    }
}
fn sorted_stats(a: &[u64], den: u64) -> Value {
    let mut values = a.to_vec();
    values.sort_unstable();
    motion_phase::stats(&values, 1.0 / den as f64)
}
fn summarize_region(samples: &[&[u8]], r: Region) -> Value {
    let n = r.pixels();
    let mut channel_sum = Vec::new();
    let mut max_sum = Vec::new();
    let mut changed_count = Vec::new();
    for pair in samples.windows(2) {
        let [c, m, p] = r.diff(pair[0], pair[1]);
        channel_sum.push(c);
        max_sum.push(m);
        changed_count.push(p);
    }
    json!({"sampling_pixel_rect":r.0,"pixel_count":n,"rgb_abs_diff_denominator":3*n*255,"max_channel_abs_diff_denominator":n*255,
        "adjacent_rgb_abs_diff_sums":channel_sum,"adjacent_max_channel_abs_diff_sums":max_sum,"adjacent_changed_pixels_max_channel_gt10":changed_count,
        "mean_abs_rgb_delta_stats":sorted_stats(&channel_sum,3*n*255),"mean_max_channel_abs_delta_stats":sorted_stats(&max_sum,n*255),"changed_pixel_fraction_gt10_stats":sorted_stats(&changed_count,n)})
}
pub(super) fn summarize(packed: &[u8], roi: [usize; 4]) -> R<Value> {
    if packed.is_empty()
        || packed.len() % PACKED != 0
        || packed.len() / PACKED > CAP
        || roi[0] >= roi[2]
        || roi[1] >= roi[3]
        || roi[2] > SIDE
        || roi[3] > SIDE
    {
        return Err("invalid RGB evidence geometry or count".into());
    }
    let samples = packed.chunks_exact(PACKED).collect::<Vec<_>>();
    let global = summarize_region(&samples, Region([0, 0, SIDE, SIDE]));
    let local = if roi == [0, 0, SIDE, SIDE] {
        None
    } else {
        Some(summarize_region(&samples, Region(roi)))
    };
    Ok(json!({
        "schema":1,"basis":"Same source decoder frames and exact PTS as phase_summary.timing, independent 160×160 RGB24 branch, no temporal resampling.",
        "binding":"RGB, legacy gray and packed RGBA branch frame indices, exact rational PTS and Adler transport checksums verified. Fourth transport channel is gray, not source alpha.",
        "index_note":"Array entry k is source frame k→k+1; use existing frames and phase_summary.timing for PTS. Divide integer sums by respective denominators, and changed pixels by pixel_count. Empty arrays/null quantiles for one frame.",
        "rgb_abs_diff_definition":"Sum over pixels of |ΔR|+|ΔG|+|ΔB|; denominator = 3×pixel_count×255.",
        "max_channel_abs_diff_definition":"Sum over pixels of max(|ΔR|,|ΔG|,|ΔB|); denominator = pixel_count×255.",
        "changed_pixel_count_max_channel_threshold":10,"threshold_comparison":"strictly greater than 10 RGB8 code values",
        "global":global,"roi":local,"roi_same_as_global":roi==[0,0,SIDE,SIDE],
        "caution":"RGB evidence captures luma and chroma change; not a chroma-only classifier, perceptual delta-E, physical motion vector, semantic cut, or exact native pixel hash. FFmpeg 8-bit RGB conversion uses decoded color metadata/defaults and scale; source range, HDR, matrix, subsampling, clipping, compression, resized details and version can change results. No source-alpha measure or color calibration. Review actual frames."}))
}

#[cfg(test)]
mod tests {
    use super::*;
    const FAKE_PREFIX: &str = "[showinfo@motion_rgb_color @ 0x1]";
    #[test]
    fn exact_byte_metrics_and_threshold() {
        let mut a = [0u8; PACKED];
        let mut b = a;
        a[3] = 255;
        b[3] = 1; // alpha transport ignored in RGB sums
        b[0] = 10;
        b[1] = 3;
        b[2] = 8;
        b[4] = 11;
        b[5] = 20;
        b[6] = 1;
        assert_eq!(Region([0, 0, 2, 1]).diff(&a, &b), [53, 30, 1]);
        assert_eq!(Region([0, 0, 1, 1]).diff(&a, &b), [21, 10, 0]);
    }
    #[test]
    fn branch_binding_and_rational_time() {
        let log = format!(
            "{FAKE_PREFIX} config in time_base: 1/1000, frame_rate: 60/1\n{FAKE_PREFIX} n: 0 pts: 17 pts_time:0.017 fmt:rgb24 s:160x160 checksum:12345678\n"
        );
        let r = branch_rows(log.as_bytes(), RGB, "rgb24", 1).unwrap()[0];
        assert!(same_pts(
            r,
            Stamp {
                ticks: Some(34),
                base: Some([1, 2000]),
                seconds: 0.017
            }
        ));
        assert!(!same_pts(
            r,
            Stamp {
                ticks: Some(35),
                base: Some([1, 2000]),
                seconds: 0.0175
            }
        ));
        for bad in [
            log.replace("n: 0", "n: 1"),
            log.replace("rgb24", "yuv444p"),
            log.replace("160x160", "161x160"),
            log.replace("checksum:12345678", "checksum:N/A"),
            log.replace("pts: 17", "pts:N/A"),
        ] {
            assert!(branch_rows(bad.as_bytes(), RGB, "rgb24", 1).is_err());
        }
    }
    #[test]
    fn reject_tampered_packing_or_misaligned_branch() {
        let mut frame = vec![0u8; PACKED];
        let mut log = String::new();
        for (prefix, fmt) in [(GRAY, "gray"), (RGB, "rgb24"), (OUT, "rgba")] {
            log += &format!(
                "{prefix} 0x1] config in time_base: 1/1000, frame_rate: 60/1\n{prefix} 0x1] n: 0 pts: 17 pts_time:0.017 fmt:{fmt} s:160x160 checksum:00000000\n"
            );
        }
        let stamps = [Stamp {
            ticks: Some(17),
            base: Some([1, 1000]),
            seconds: 0.017,
        }];
        assert_eq!(
            unpack_gray(&frame, log.as_bytes(), &stamps, 1).unwrap(),
            vec![0u8; PIXELS]
        );
        for i in [0, 3] {
            frame[i] = 1;
            assert!(unpack_gray(&frame, log.as_bytes(), &stamps, 1).is_err());
            frame[i] = 0;
        }
        let bad = log.replace("pts: 17", "pts: 18");
        assert!(unpack_gray(&frame, bad.as_bytes(), &stamps, 1).is_err());
        assert!(unpack_gray(&frame[..PACKED - 1], log.as_bytes(), &stamps, 1).is_err());
    }
    #[test]
    fn checksum_uses_zero_seed() {
        let mut x = Adler::default();
        for &v in b"abc" {
            x.byte(v);
        }
        assert_eq!(x.finish(), 0x024a0126);
    }
}
