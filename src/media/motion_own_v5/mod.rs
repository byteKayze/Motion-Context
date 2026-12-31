//! Offline experimental original RGB MotionOwn v5.
//! Six actual ordered RGB24 frames, 64x48 each. No file/network I/O.
//! Timed contract requires source PTS microseconds; no temporal synthesis.
//! All outputs untrusted hypotheses, mandatory review, not semantic vision.
use std::sync::OnceLock;
pub const WIDTH: usize = 64;
pub const HEIGHT: usize = 48;
pub const FRAMES: usize = 6;
const W: usize = WIDTH;
const H: usize = HEIGHT;
const N: usize = W * H;
const T: usize = FRAMES;
const K: usize = 7;
const HID: usize = 44;
const D: usize = 189;
pub const LABELS: [&str; K] = [
    "hold",
    "local_motion",
    "global_translation",
    "cut",
    "exposure_flash",
    "chroma_change",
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

fn gray_features(c: &[u8]) -> Vec<f32> {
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
    debug_assert_eq!(f.len(), 113);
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
        if s.len() > 160000 {
            return Err("model too large".into());
        }
        let mut it = s.split_whitespace();
        if it.next() != Some("MOTION-OWN-RGB-V5")
            || it.next() != Some("189")
            || it.next() != Some("44")
            || it.next() != Some("7")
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
pub const RGB_BYTES: usize = T * N * 3;
pub fn gray_from_rgb(c: &[u8]) -> Vec<u8> {
    c.chunks_exact(3)
        .map(|p| ((299 * p[0] as u32 + 587 * p[1] as u32 + 114 * p[2] as u32 + 500) / 1000) as u8)
        .collect()
}
fn rgb_pair(a: &[u8], b: &[u8], ga: &[u8], gb: &[u8]) -> [f32; 10] {
    let mut m = 0.;
    let mut ch = 0.;
    let mut frac = 0.;
    let mut cf = 0.;
    let mut ld = 0.;
    let mut co = 0.;
    let mut spread = 0.;
    let mut mean = [0.; 3];
    let mut sat = 0.;
    let mut px = 0.;
    for i in 0..N {
        let (j, k) = (i * 3, i * 3);
        let dr = b[k] as f32 - a[j] as f32;
        let dg = b[k + 1] as f32 - a[j + 1] as f32;
        let db = b[k + 2] as f32 - a[j + 2] as f32;
        let max = dr.abs().max(dg.abs()).max(db.abs());
        let l = (gb[i] as f32 - ga[i] as f32).abs();
        let c = (dr - dg).abs().max((db - dg).abs());
        m += max;
        ch += c;
        ld += l;
        frac += if max > 6. { 1. } else { 0. };
        cf += if c > 8. { 1. } else { 0. };
        co += if c > 8. && l < 4. { 1. } else { 0. };
        spread += (dr - dg).abs() + (db - dg).abs();
        mean[0] += dr;
        mean[1] += dg;
        mean[2] += db;
        let sa = (a[j] as f32).max(a[j + 1] as f32).max(a[j + 2] as f32)
            - (a[j] as f32).min(a[j + 1] as f32).min(a[j + 2] as f32);
        let sb = (b[k] as f32).max(b[k + 1] as f32).max(b[k + 2] as f32)
            - (b[k] as f32).min(b[k + 1] as f32).min(b[k + 2] as f32);
        sat += (sb - sa).abs();
        px += if max > 8. && c < 4. { 1. } else { 0. };
    }
    let n = N as f32;
    [
        m / n / 255.,
        ch / n / 510.,
        frac / n,
        cf / n,
        ld / n / 255.,
        co / n,
        spread / n / 1020.,
        (mean[0] - mean[1]).abs().max((mean[2] - mean[1]).abs()) / n / 510.,
        sat / n / 255.,
        px / n,
    ]
}
// Global alignment computed against common valid 12-patch crop with
// exposure-offset invariant squared residual. No optical-flow claim.
fn alignment(a: &[u8], b: &[u8], radius: i32) -> [f32; 12] {
    let centers_x = [16i32, 27, 37, 48];
    let centers_y = [15i32, 24, 33];
    let mut patches = vec![];
    for cy in centers_y {
        for cx in centers_x {
            let mut va = vec![];
            let mut pos = vec![];
            for yy in (-4..=4).step_by(2) {
                for xx in (-4..=4).step_by(2) {
                    let i = ((cy + yy) as usize) * W + (cx + xx) as usize;
                    va.push(a[i] as f32);
                    pos.push((cx + xx, cy + yy));
                }
            }
            let mu = va.iter().sum::<f32>() / va.len() as f32;
            let std = (va.iter().map(|x| (x - mu).powi(2)).sum::<f32>() / va.len() as f32).sqrt();
            if std > 2.0 {
                patches.push((va, pos, std));
            }
        }
    }
    let n = patches.len();
    if n == 0 {
        return [0.; 12];
    }
    let side = (radius * 2 + 1) as usize;
    let total = side * side;
    let zero = (radius as usize) * side + radius as usize;
    let mut costs = vec![vec![0f32; total]; n];
    let mut totals = vec![0f32; total];
    let mut best = vec![0usize; n];
    for (pi, (v, pos, std)) in patches.iter().enumerate() {
        for dy in -radius..=radius {
            for dx in -radius..=radius {
                let idx = ((dy + radius) as usize) * side + (dx + radius) as usize;
                let (mut sum, mut sq) = (0f32, 0f32);
                for j in 0..v.len() {
                    let (x, y) = pos[j];
                    let d = b[(y + dy) as usize * W + (x + dx) as usize] as f32 - v[j];
                    sum += d;
                    sq += d * d;
                }
                let k = v.len() as f32;
                let rm = (sq / k - (sum / k) * (sum / k)).max(0.).sqrt();
                let cost = rm / (std + 2.);
                costs[pi][idx] = cost;
                totals[idx] += cost;
            }
        }
        best[pi] = (0..total)
            .min_by(|&i, &j| {
                costs[pi][i].total_cmp(&costs[pi][j]).then_with(|| {
                    let md = |u: usize| {
                        ((u % side) as i32 - radius).abs() + ((u / side) as i32 - radius).abs()
                    };
                    md(i).cmp(&md(j))
                })
            })
            .unwrap();
    }
    let vec2 = |i: usize| ((i % side) as i32 - radius, (i / side) as i32 - radius);
    let dist = |i: usize, j: usize| {
        let (x, y) = vec2(i);
        let (a, b) = vec2(j);
        (x - a).abs() + (y - b).abs()
    };
    let common = (0..total)
        .min_by(|&i, &j| {
            totals[i]
                .total_cmp(&totals[j])
                .then_with(|| dist(i, zero).cmp(&dist(j, zero)))
        })
        .unwrap();
    let (
        mut active,
        mut consensus,
        mut coherent_gain,
        mut still,
        mut residual,
        mut max_gain,
        mut mean_gain,
    ) = (0f32, 0f32, 0f32, 0f32, 0f32, 0f32, 0f32);
    for i in 0..n {
        let base = costs[i][zero];
        let best_cost = costs[i][best[i]];
        let gain = (base - best_cost).max(0.) / (base + 0.02);
        if base > 0.065 {
            active += 1.
        }
        if base < 0.035 || dist(best[i], zero) == 0 {
            still += 1.
        }
        if common != zero && dist(best[i], common) <= 2 && gain > 0.1 {
            consensus += 1.
        }
        if common != zero && (base - costs[i][common]) / (base + 0.02) > 0.10 {
            coherent_gain += 1.
        }
        residual += costs[i][common];
        max_gain = max_gain.max(gain);
        mean_gain += gain;
    }
    let (cx, cy) = vec2(common);
    let d = (cx.abs() + cy.abs()) as f32 / (2. * radius as f32);
    let mut modal = 0usize;
    for &v in &best {
        if dist(v, zero) > 0 {
            modal = modal.max(best.iter().filter(|&&w| dist(v, w) <= 1).count());
        }
    }
    let n = n as f32;
    [
        n / 12.,
        active / n,
        still / n,
        consensus / n,
        coherent_gain / n,
        d,
        (totals[zero] - totals[common]).max(0.) / (totals[zero] + 0.02),
        residual / n,
        mean_gain / n,
        max_gain,
        modal as f32 / n,
        totals[zero] / n,
    ]
}
fn extract(c: &[u8]) -> Vec<f32> {
    assert_eq!(c.len(), RGB_BYTES);
    let g = gray_from_rgb(c);
    let mut f = gray_features(&g);
    let p: Vec<_> = (0..T - 1)
        .map(|t| {
            rgb_pair(
                &c[t * N * 3..(t + 1) * N * 3],
                &c[(t + 1) * N * 3..(t + 2) * N * 3],
                &g[t * N..(t + 1) * N],
                &g[(t + 1) * N..(t + 2) * N],
            )
        })
        .collect();
    let q = rgb_pair(
        &c[..N * 3],
        &c[(T - 1) * N * 3..],
        &g[..N],
        &g[(T - 1) * N..],
    );
    for i in 0..10 {
        let v = p.iter().map(|r| r[i]).collect::<Vec<_>>();
        f.push(v.iter().sum::<f32>() / (T - 1) as f32);
        f.push(v.iter().copied().fold(0., f32::max));
        f.push(quantile(v, 0.5));
        f.push(q[i]);
    }
    for (a, b, r) in [(0, 2, 6), (2, 4, 6), (0, 5, 10)] {
        f.extend(alignment(&g[a * N..(a + 1) * N], &g[b * N..(b + 1) * N], r));
    }
    debug_assert_eq!(f.len(), D);
    f
}
const MODEL_TEXT: &str = include_str!("weights-v5.hex");
const GATE_TEXT: &str = include_str!("gate-v5.txt");
static FROZEN: OnceLock<Result<(Model, f32, f32), String>> = OnceLock::new();
fn frozen() -> Result<&'static (Model, f32, f32), String> {
    let loaded = FROZEN.get_or_init(|| {
        let m = Model::load(MODEL_TEXT)?;
        let mut it = GATE_TEXT.split_whitespace();
        if it.next() != Some("RGB-GATE-V5") {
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
    pub scores: [f32; 7],
    pub abstained: bool,
    pub review_required: bool,
    pub trust: &'static str,
    pub max_softmax_uncalibrated: f32,
}
/// Exactly 55,296 bytes. No file/network I/O and no model training at runtime.
pub fn predict_rgb6_v5(raw: &[u8]) -> Result<Prediction, String> {
    if raw.len() != RGB_BYTES {
        return Err("expected exactly 6 x 64 x 48 RGB24 bytes".into());
    }
    let (m, known, unknown) = frozen()?;
    let p = m.predict(&extract(raw));
    let arg = argmax(p);
    if !p.iter().all(|v| v.is_finite() && *v >= 0. && *v <= 1.) {
        return Err("nonfinite model output".into());
    }
    let j = if arg == 6 || p[arg] < *known || p[6] >= *unknown {
        6
    } else {
        arg
    };
    Ok(Prediction {
        label: LABELS[j],
        scores: p,
        abstained: j == 6,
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
pub fn predict_timed_rgb6_v5(raw: &[u8], pts_us: &[i64]) -> Result<TimedPrediction, String> {
    if raw.len() != RGB_BYTES {
        return Err("expected exactly 6 x 64 x 48 RGB24 bytes".into());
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
    Ok(TimedPrediction::InRange(predict_rgb6_v5(raw)?))
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn timed_contract() {
        let raw = vec![100; RGB_BYTES];
        assert!(matches!(
            predict_timed_rgb6_v5(&raw, &[0, 166667, 333333, 500000, 666667, 833333]),
            Ok(TimedPrediction::InRange(_))
        ));
        assert!(matches!(
            predict_timed_rgb6_v5(&raw, &[0, 16667, 33333, 50000, 66667, 83333]),
            Ok(TimedPrediction::CadenceAbstention {
                reason: "cadence_outside_supported_window",
                ..
            })
        ));
        assert!(matches!(
            predict_timed_rgb6_v5(&raw, &[0, 150000, 333333, 483333, 683333, 833333]),
            Ok(TimedPrediction::InRange(_))
        ));
        assert!(matches!(
            predict_timed_rgb6_v5(&raw, &[0, 83000, 333333, 366667, 733333, 833333]),
            Ok(TimedPrediction::CadenceAbstention { .. })
        ));
        assert!(predict_timed_rgb6_v5(&raw, &[0, 1, 1, 2, 3, 4]).is_err());
        assert!(predict_timed_rgb6_v5(&raw, &[i64::MIN, 0, 1, 2, 3, i64::MAX]).is_err());
        assert!(predict_timed_rgb6_v5(&raw, &[0, 166667]).is_err());
    }
    #[test]
    fn wrong_length() {
        assert!(predict_rgb6_v5(&[]).is_err());
        assert!(predict_rgb6_v5(&vec![0; RGB_BYTES - 1]).is_err());
        assert!(predict_rgb6_v5(&vec![0; RGB_BYTES + 1]).is_err());
    }
    #[test]
    fn exact_bounded_finite() {
        let a = vec![100; RGB_BYTES];
        let p = predict_rgb6_v5(&a).unwrap();
        assert_eq!(p, predict_rgb6_v5(&a).unwrap());
        assert!(LABELS.contains(&p.label));
        assert!(p.review_required);
        assert_eq!(p.trust, "untrusted_model_hypothesis");
        assert!((p.scores.iter().sum::<f32>() - 1.).abs() < 1e-5);
    }
}
