//! Offline experimental transfer classifier: original synthetic-only MotionOwn v4.
//! Exactly 6 ordered gray8 frames, row-major 64x48 each. Caller must retain
//! real source PTS. No source decode, metadata interpretation, or direction.
//! MIT license. Untrusted hypotheses; explicit unknown; always review.
use std::sync::OnceLock;
pub const WIDTH: usize = 64;
pub const HEIGHT: usize = 48;
pub const FRAMES: usize = 6;
pub const RAW_BYTES: usize = WIDTH * HEIGHT * FRAMES;
const W: usize = WIDTH;
const H: usize = HEIGHT;
const N: usize = W * H;
const T: usize = FRAMES;
const K: usize = 6;
const HID: usize = 36;
const D: usize = 113;
pub const LABELS: [&str; K] = [
    "hold",
    "local_motion",
    "global_translation",
    "cut",
    "exposure_flash",
    "unknown",
];
fn quantile(mut v: Vec<f32>, q: f32) -> f32 {
    v.sort_by(|a, b| a.total_cmp(b));
    v[((v.len() - 1) as f32 * q).round() as usize]
}
fn pair(a: &[u8], b: &[u8]) -> [f32; 17] {
    let mut ad = 0.;
    let mut sum = 0.;
    let mut changed = 0.;
    let mut pos = 0f32;
    let mut neg = 0f32;
    let mut ah = [0i32; 16];
    let mut bh = ah;
    let mut sq = 0.;
    let mut tiles = [0f32; 12];
    let mut atiles = [0f32; 12];
    for i in 0..N {
        let d = b[i] as f32 - a[i] as f32;
        let v = d.abs();
        ad += v;
        sum += d;
        sq += d * d;
        changed += if v > 12. { 1. } else { 0. };
        pos += if d > 12. { 1. } else { 0. };
        neg += if d < -12. { 1. } else { 0. };
        ah[a[i] as usize / 16] += 1;
        bh[b[i] as usize / 16] += 1;
        let tile = (i / W / 16) * 4 + (i % W / 16);
        tiles[tile] += v;
        atiles[tile] += d;
    }
    let mean = sum / N as f32;
    let mut hist = 0;
    for i in 0..16 {
        hist += (ah[i] - bh[i]).abs()
    }
    // Exposure-centered shift cost across identical crop for every dx/dy.
    let mut best = f32::INFINITY;
    let mut best_dx = 0i32;
    let mut best_dy = 0i32;
    let mut base = 0.;
    for dy in -4i32..=4 {
        for dx in -4i32..=4 {
            let mut s = 0f32;
            let mut ss = 0f32;
            let mut n = 0f32;
            for y in (5..H - 5).step_by(2) {
                for x in (5..W - 5).step_by(2) {
                    let i = y * W + x;
                    let j = ((y as i32 + dy) as usize) * W + (x as i32 + dx) as usize;
                    let d = b[j] as f32 - a[i] as f32;
                    s += d;
                    ss += d * d;
                    n += 1.;
                }
            }
            let cost = (ss / n - (s / n) * (s / n)).max(0.).sqrt();
            if dx == 0 && dy == 0 {
                base = cost;
            }
            if cost < best - 0.00001
                || (cost - best).abs() < 0.00001
                    && dx.abs() + dy.abs() < best_dx.abs() + best_dy.abs()
            {
                best = cost;
                best_dx = dx;
                best_dy = dy;
            }
        }
    }
    let tv: Vec<f32> = tiles.iter().map(|x| x / 256.).collect();
    let mut am = 0.;
    for x in atiles {
        am += x.abs() / 256.;
    }
    [
        ad / N as f32 / 255.,
        mean.abs() / 255.,
        (sq / N as f32 - mean * mean).max(0.).sqrt() / 255.,
        changed / N as f32,
        pos.max(neg) / N as f32,
        (pos - neg).abs() / (pos + neg + 1.),
        hist as f32 / (2. * N as f32),
        quantile(tv.clone(), 0.9) / 255.,
        quantile(tv.clone(), 0.5) / 255.,
        quantile(tv.clone(), 0.1) / 255.,
        (quantile(tv.clone(), 0.9) - quantile(tv, 0.1)) / 255.,
        am / 12. / 255.,
        base / 255.,
        best / 255.,
        (base - best).max(0.) / 255.,
        (base - best).max(0.) / (base + 1.),
        (best_dx.abs() + best_dy.abs()) as f32 / 8.,
    ]
}
fn extract_base(c: &[u8]) -> Vec<f32> {
    assert_eq!(c.len(), N * T);
    let p: Vec<[f32; 17]> = (0..T - 1)
        .map(|t| pair(&c[t * N..(t + 1) * N], &c[(t + 1) * N..(t + 2) * N]))
        .collect();
    let endpoints = pair(&c[..N], &c[(T - 1) * N..]);
    let mut f = Vec::new();
    for i in 0..17 {
        let v = p.iter().map(|x| x[i]).collect::<Vec<_>>();
        f.push(v.iter().sum::<f32>() / (T - 1) as f32);
        f.push(v.iter().copied().fold(0., f32::max));
        f.push(quantile(v.clone(), 0.5));
        f.push(endpoints[i]);
    }
    // First/last difference versus maximum jump, and number of eventful pair boundaries.
    f.push(endpoints[0] / (p.iter().map(|x| x[0]).fold(0., f32::max) + 0.001));
    f.push(p.iter().filter(|x| x[0] > 0.025).count() as f32 / (T - 1) as f32);
    f.push(p.iter().filter(|x| x[15] > 0.25 && x[16] > 0.01).count() as f32 / (T - 1) as f32);
    // Additional observed appearance evidence, no class/seed input.
    let mut stats = vec![];
    for frame in c.chunks_exact(N) {
        let mut sum = 0.;
        let mut sq = 0.;
        let mut low = 0.;
        let mut high = 0.;
        let mut ed = 0.;
        for (i, &v) in frame.iter().enumerate() {
            let v = v as f32;
            sum += v;
            sq += v * v;
            low += if v < 7. { 1. } else { 0. };
            high += if v > 248. { 1. } else { 0. };
            if i % W > 0 {
                ed += (v - frame[i - 1] as f32).abs();
            }
        }
        let mu = sum / N as f32;
        stats.push([
            mu / 255.,
            (sq / N as f32 - mu * mu).max(0.).sqrt() / 255.,
            low / N as f32,
            high / N as f32,
            ed / (N - W / 2) as f32 / 255.,
        ]);
    }
    for j in 0..5 {
        let a = stats.iter().map(|x| x[j]).collect::<Vec<_>>();
        f.push(a.iter().sum::<f32>() / T as f32);
        f.push(a.iter().copied().fold(f32::INFINITY, f32::min));
        f.push(a.iter().copied().fold(0., f32::max));
        f.push(a[T - 1] - a[0]);
    }
    f
}

fn extract(c: &[u8]) -> Vec<f32> {
    let mut f = extract_base(c);
    let mut hist = [0usize; 256];
    for &x in c {
        hist[x as usize] += 1;
    }
    let percentile = |p: usize| {
        let target = c.len() * p / 100;
        let mut n = 0;
        for (i, &h) in hist.iter().enumerate() {
            n += h;
            if n > target {
                return i as f32;
            }
        }
        255.
    };
    let lo = percentile(5);
    let hi = percentile(95);
    let span = hi - lo;
    // A shared contrast stretch across all six frames preserves temporal exposure shifts.
    // Limit gain to 8x so sensor noise does not become arbitrary extreme motion.
    let gain = (180. / span.max(1.)).min(8.);
    let mid = (lo + hi) / 2.;
    let nc: Vec<u8> = c
        .iter()
        .map(|&x| ((x as f32 - mid) * gain + 128.).round().clamp(0., 255.) as u8)
        .collect();
    let q = extract_base(&nc);
    for i in [
        0, 1, 2, 3, 4, 5, 7, 8, 9, 10, 12, 13, 32, 35, 48, 49, 60, 61, 62, 70,
    ] {
        f.push(q[i]);
    }
    f.push(span / 255.);
    f.push(mid / 255.);
    debug_assert_eq!(f.len(), D);
    f
}
#[derive(Clone)]
struct Model {
    mean: Vec<f32>,
    std: Vec<f32>,
    w: Vec<f32>,
    b: Vec<f32>,
    v: Vec<f32>,
    c: Vec<f32>,
}
impl Model {
    fn norm(&self, x: &[f32]) -> Vec<f32> {
        x.iter()
            .enumerate()
            .map(|(i, &a)| ((a - self.mean[i]) / self.std[i]).clamp(-8., 8.))
            .collect()
    }
    fn pass(&self, x: &[f32]) -> (Vec<f32>, [f32; K]) {
        let d = x.len();
        let h: Vec<_> = (0..HID)
            .map(|j| {
                (self.b[j]
                    + x.iter()
                        .enumerate()
                        .map(|(i, &a)| self.w[j * d + i] * a)
                        .sum::<f32>())
                .tanh()
            })
            .collect();
        let mut p = [0.; K];
        for k in 0..K {
            p[k] = self.c[k]
                + h.iter()
                    .enumerate()
                    .map(|(j, &a)| self.v[k * HID + j] * a)
                    .sum::<f32>();
        }
        let mx = p.iter().copied().fold(f32::NEG_INFINITY, f32::max);
        let z = p
            .iter_mut()
            .map(|x| {
                *x = (*x - mx).exp();
                *x
            })
            .sum::<f32>();
        for x in &mut p {
            *x /= z;
        }
        (h, p)
    }
    fn predict(&self, x: &[f32]) -> [f32; K] {
        self.pass(&self.norm(x)).1
    }
    fn load(s: &str) -> Result<Self, String> {
        if s.len() > 100000 {
            return Err("model too large".into());
        }
        let mut it = s.split_whitespace();
        if it.next() != Some("MOTION-OWN-TRANSFER-V4")
            || it.next() != Some("113")
            || it.next() != Some("36")
            || it.next() != Some("6")
        {
            return Err("model header".into());
        }
        let mut read = |n: usize| -> Result<Vec<f32>, String> {
            (0..n)
                .map(|_| {
                    let x = it.next().ok_or("short model")?;
                    if x.len() != 8 {
                        return Err("bad token".into());
                    }
                    let v = f32::from_bits(u32::from_str_radix(x, 16).map_err(|_| "bad float")?);
                    if !v.is_finite() || v.abs() > 1000. {
                        return Err("bad weight".into());
                    }
                    Ok(v)
                })
                .collect()
        };
        let mean = read(D)?;
        let std = read(D)?;
        let w = read(D * HID)?;
        let b = read(HID)?;
        let v = read(HID * K)?;
        let c = read(K)?;
        drop(read);
        if it.next().is_some() || std.iter().any(|&a| a < 0.002) {
            return Err("extra tokens or invalid scale".into());
        }
        Ok(Self {
            mean,
            std,
            w,
            b,
            v,
            c,
        })
    }
}
fn argmax(p: [f32; K]) -> usize {
    (0..K).max_by(|&a, &b| p[a].total_cmp(&p[b])).unwrap()
}
const MODEL_TEXT: &str = include_str!("weights-v4.hex");
const GATE_TEXT: &str = include_str!("gate-v4.txt");
static FROZEN: OnceLock<Result<(Model, f32, f32), String>> = OnceLock::new();
fn frozen() -> Result<&'static (Model, f32, f32), String> {
    let loaded = FROZEN.get_or_init(|| {
        let m = Model::load(MODEL_TEXT)?;
        let mut it = GATE_TEXT.split_whitespace();
        if it.next() != Some("TRANSFER-GATE-V4") {
            return Err("gate header".into());
        }
        let a: f32 = it
            .next()
            .ok_or("gate missing")?
            .parse()
            .map_err(|_| "gate parse")?;
        let b: f32 = it
            .next()
            .ok_or("gate missing")?
            .parse()
            .map_err(|_| "gate parse")?;
        if it.next().is_some() || !(0.0..=1.0).contains(&a) || !(0.0..=1.0).contains(&b) {
            return Err("invalid gate".into());
        }
        Ok((m, a, b))
    });
    loaded.as_ref().map_err(Clone::clone)
}
#[derive(Debug, Clone, PartialEq)]
pub struct Prediction {
    pub label: &'static str,
    pub scores: [f32; 6],
    pub abstained: bool,
    pub review_required: bool,
    pub trust: &'static str,
    pub max_softmax_uncalibrated: f32,
}
/// Exactly 18,432 bytes. No file/network I/O and no model training at runtime.
pub fn predict_gray6_v4(raw: &[u8]) -> Result<Prediction, String> {
    if raw.len() != RAW_BYTES {
        return Err("expected exactly 6 x 64 x 48 gray8 bytes".into());
    }
    let (m, known, unknown) = frozen()?;
    let p = m.predict(&extract(raw));
    let arg = argmax(p);
    if !p.iter().all(|v| v.is_finite() && *v >= 0. && *v <= 1.) {
        return Err("nonfinite model output".into());
    }
    let j = if arg == 5 || p[arg] < *known || p[5] >= *unknown {
        5
    } else {
        arg
    };
    Ok(Prediction {
        label: LABELS[j],
        scores: p,
        abstained: j == 5,
        review_required: true,
        trust: "untrusted_model_hypothesis",
        max_softmax_uncalibrated: p[arg],
    })
}
/// Explicit cadence contract, matching the six-frame training window (about 5/6 s).
/// Timestamps are actual frame PTS converted to integer microseconds by the caller.
/// No frames are generated, interpolated, or selected by the function.
/// Windows outside these conservative support bounds abstain WITHOUT synthetic scores.
pub const MIN_DELTA_US: i64 = 125_000;
pub const MAX_DELTA_US: i64 = 210_000;
pub const MIN_SPAN_US: i64 = 700_000;
pub const MAX_SPAN_US: i64 = 950_000;
#[derive(Debug, Clone, PartialEq)]
pub enum TimedPrediction {
    InRange(Prediction),
    CadenceAbstention {
        label: &'static str,
        reason: &'static str,
        review_required: bool,
        trust: &'static str,
    },
}
pub fn predict_timed_gray6_v4(raw: &[u8], pts_us: &[i64]) -> Result<TimedPrediction, String> {
    if raw.len() != RAW_BYTES {
        return Err("expected exactly 6 x 64 x 48 gray8 bytes".into());
    }
    if pts_us.len() != FRAMES {
        return Err("expected exactly six actual frame timestamps in microseconds".into());
    }
    let mut delta_ok = true;
    for pair in pts_us.windows(2) {
        let dt = pair[1]
            .checked_sub(pair[0])
            .ok_or("timestamp delta overflow")?;
        if dt <= 0 {
            return Err("frame timestamps must increase strictly".into());
        }
        delta_ok &= (MIN_DELTA_US..=MAX_DELTA_US).contains(&dt);
    }
    let span = pts_us[FRAMES - 1]
        .checked_sub(pts_us[0])
        .ok_or("timestamp span overflow")?;
    if !delta_ok || !(MIN_SPAN_US..=MAX_SPAN_US).contains(&span) {
        return Ok(TimedPrediction::CadenceAbstention {
            label: "unknown",
            reason: "cadence_outside_supported_window",
            review_required: true,
            trust: "untrusted_model_hypothesis",
        });
    }
    Ok(TimedPrediction::InRange(predict_gray6_v4(raw)?))
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn timed_contract() {
        let raw = vec![100; RAW_BYTES];
        assert!(matches!(
            predict_timed_gray6_v4(&raw, &[0, 166667, 333333, 500000, 666667, 833333]),
            Ok(TimedPrediction::InRange(_))
        ));
        assert!(matches!(
            predict_timed_gray6_v4(&raw, &[0, 16667, 33333, 50000, 66667, 83333]),
            Ok(TimedPrediction::CadenceAbstention {
                reason: "cadence_outside_supported_window",
                ..
            })
        ));
        assert!(matches!(
            predict_timed_gray6_v4(&raw, &[0, 150000, 333333, 483333, 683333, 833333]),
            Ok(TimedPrediction::InRange(_))
        ));
        assert!(matches!(
            predict_timed_gray6_v4(&raw, &[0, 83000, 333333, 366667, 733333, 833333]),
            Ok(TimedPrediction::CadenceAbstention { .. })
        ));
        assert!(predict_timed_gray6_v4(&raw, &[0, 1, 1, 2, 3, 4]).is_err());
        assert!(predict_timed_gray6_v4(&raw, &[i64::MIN, 0, 1, 2, 3, i64::MAX]).is_err());
        assert!(predict_timed_gray6_v4(&raw, &[0, 166667]).is_err());
    }
    #[test]
    fn wrong_length() {
        assert!(predict_gray6_v4(&[]).is_err());
        assert!(predict_gray6_v4(&vec![0; RAW_BYTES - 1]).is_err());
        assert!(predict_gray6_v4(&vec![0; RAW_BYTES + 1]).is_err());
    }
    #[test]
    fn exact_bounded_finite() {
        let a = vec![100; RAW_BYTES];
        let p = predict_gray6_v4(&a).unwrap();
        assert_eq!(p, predict_gray6_v4(&a).unwrap());
        assert!(LABELS.contains(&p.label));
        assert!(p.review_required);
        assert_eq!(p.trust, "untrusted_model_hypothesis");
        assert!((p.scores.iter().sum::<f32>() - 1.).abs() < 1e-5);
    }
}
