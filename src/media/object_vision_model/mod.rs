//! Narrow learned image+object-event inference. Original authored color-coded
//! two-object domain only. This is NOT generic vision, language, or proof.
//! Explicit scope opt-in, exact RGB input, actual source PTS. MIT.
//! No I/O, GPU, external model, dynamic weights, training or interpolation.
use std::sync::OnceLock;
pub const SUPPORTED_SCOPE: &str = "color_coded_objects";
pub const TRUST: &str = "untrusted_model_hypothesis";
pub const WIDTH: usize = 64;
pub const HEIGHT: usize = 48;
pub const FRAME_COUNT: usize = 12;
const W: usize = WIDTH;
const H: usize = HEIGHT;
const N: usize = W * H;
const T: usize = FRAME_COUNT;
pub const RGB_FRAME_BYTES: usize = N * 3;
pub const RGB_CLIP_BYTES: usize = T * RGB_FRAME_BYTES;
const FRAME: usize = RGB_FRAME_BYTES;
const CLIP: usize = RGB_CLIP_BYTES;
const DPIX: usize = 6;
const HPIX: usize = 12;
const CPIX: usize = 3;
const DIMG: usize = 26;
const HIMG: usize = 24;
const CIMG: usize = 5;
const DEVT: usize = T * (DIMG + CIMG) + 20;
const HEVT: usize = 40;
const CEVT: usize = 8;
pub const IMGL: [&str; CIMG] = [
    "both_separate",
    "both_contact",
    "a_occluded",
    "b_occluded",
    "ambiguous",
];
pub const EVTL: [&str; CEVT] = [
    "a_then_b",
    "b_then_a",
    "contact",
    "separation",
    "occlusion_reappear",
    "pass_without_contact",
    "hold",
    "unknown_mixed",
];
#[derive(Clone)]
struct Net {
    d: usize,
    h: usize,
    k: usize,
    mean: Vec<f32>,
    std: Vec<f32>,
    w: Vec<f32>,
    b: Vec<f32>,
    v: Vec<f32>,
    c: Vec<f32>,
}
impl Net {
    fn norm(&self, x: &[f32]) -> Vec<f32> {
        x.iter()
            .enumerate()
            .map(|(i, &a)| ((a - self.mean[i]) / self.std[i]).clamp(-8., 8.))
            .collect()
    }
    fn pass(&self, x: &[f32]) -> (Vec<f32>, Vec<f32>) {
        let mut h = vec![0.; self.h];
        for j in 0..self.h {
            let mut a = self.b[j];
            for i in 0..self.d {
                a += self.w[j * self.d + i] * x[i];
            }
            h[j] = a.tanh();
        }
        let mut p = vec![0.; self.k];
        for k in 0..self.k {
            let mut a = self.c[k];
            for j in 0..self.h {
                a += self.v[k * self.h + j] * h[j];
            }
            p[k] = a;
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
    fn predict(&self, x: &[f32]) -> Vec<f32> {
        self.pass(&self.norm(x)).1
    }
    fn load(
        it: &mut std::str::SplitWhitespace<'_>,
        d: usize,
        h: usize,
        k: usize,
    ) -> Result<Self, String> {
        for n in [d, h, k] {
            if it.next().and_then(|x| x.parse::<usize>().ok()) != Some(n) {
                return Err("model dimensions".into());
            }
        }
        let mut read = |n: usize| -> Result<Vec<f32>, String> {
            (0..n)
                .map(|_| {
                    let x = it.next().ok_or("short model")?;
                    if x.len() != 8 {
                        return Err("bad weight token".into());
                    }
                    let v = f32::from_bits(u32::from_str_radix(x, 16).map_err(|_| "bad weight")?);
                    if !v.is_finite() || v.abs() > 1000. {
                        return Err("invalid weight".into());
                    }
                    Ok(v)
                })
                .collect()
        };
        let mean = read(d)?;
        let std = read(d)?;
        let w = read(d * h)?;
        let b = read(h)?;
        let v = read(h * k)?;
        let c = read(k)?;
        if std.iter().any(|&v| v < 0.003) {
            return Err("invalid scale".into());
        }
        Ok(Self {
            d,
            h,
            k,
            mean,
            std,
            w,
            b,
            v,
            c,
        })
    }
}
fn arg(p: &[f32]) -> usize {
    (0..p.len()).max_by(|&a, &b| p[a].total_cmp(&p[b])).unwrap()
}
fn pxid(p: &[u8]) -> usize {
    ((p[0] as usize >> 3) << 10) | ((p[1] as usize >> 3) << 5) | (p[2] as usize >> 3)
}
fn pxf(id: usize) -> Vec<f32> {
    let r = ((id >> 10) * 8 + 4) as f32 / 255.;
    let g = (((id >> 5) & 31) * 8 + 4) as f32 / 255.;
    let b = ((id & 31) * 8 + 4) as f32 / 255.;
    vec![r, g, b, r - g, b - g, r.max(g).max(b) - r.min(g).min(b)]
}
fn lut(n: &Net, threshold: [f32; 2]) -> Vec<(u8, f32)> {
    (0..32768)
        .map(|i| {
            let p = n.predict(&pxf(i));
            let j = arg(&p);
            if j != 0 && p[j] < threshold[j - 1] {
                (0, p[0])
            } else {
                (j as u8, p[j])
            }
        })
        .collect()
}
fn mask_pred(raw: &[u8], l: &[(u8, f32)]) -> Vec<u8> {
    raw.chunks_exact(3).map(|p| l[pxid(p)].0).collect()
}
#[derive(Clone, Debug)]
struct Obj {
    count: usize,
    total: usize,
    cx: f32,
    cy: f32,
    w: f32,
    h: f32,
    idx: Vec<usize>,
}
fn simple_obj(mark: &[u8], cls: u8) -> Obj {
    let total = mark.iter().filter(|&&a| a == cls).count();
    let mut seen = vec![false; N];
    let mut best = vec![];
    let mut best_score = 0f32;
    for i in 0..N {
        if mark[i] != cls || seen[i] {
            continue;
        }
        let mut stack = vec![i];
        let mut v = vec![];
        seen[i] = true;
        while let Some(p) = stack.pop() {
            v.push(p);
            let x = p % W;
            let y = p / W;
            let near = [
                if x > 0 { Some(p - 1) } else { None },
                if x + 1 < W { Some(p + 1) } else { None },
                if y > 0 { Some(p - W) } else { None },
                if y + 1 < H { Some(p + W) } else { None },
            ];
            for q in near.into_iter().flatten() {
                if !seen[q] && mark[q] == cls {
                    seen[q] = true;
                    stack.push(q);
                }
            }
        }
        if v.len() >= 3 && v.len() <= 340 {
            let cw = (v.iter().map(|&p| p % W).max().unwrap()
                - v.iter().map(|&p| p % W).min().unwrap()
                + 1) as f32;
            let ch = (v.iter().map(|&p| p / W).max().unwrap()
                - v.iter().map(|&p| p / W).min().unwrap()
                + 1) as f32;
            let compact = v.len() as f32 / (cw * ch);
            let aspect = cw.min(ch) / cw.max(ch);
            let size_penalty = if v.len() > 180 {
                (180. / v.len() as f32).powi(2)
            } else {
                1.
            };
            let score = (v.len() as f32).sqrt() * compact.max(0.1) * aspect.sqrt() * size_penalty;
            if score > best_score {
                best_score = score;
                best = v;
            }
        }
    }
    if best.len() < 3 {
        return Obj {
            count: 0,
            total,
            cx: 0.,
            cy: 0.,
            w: 0.,
            h: 0.,
            idx: vec![],
        };
    }
    let n = best.len();
    let sx = best.iter().map(|&p| p % W).sum::<usize>() as f32;
    let sy = best.iter().map(|&p| p / W).sum::<usize>() as f32;
    let w = (best.iter().map(|&p| p % W).max().unwrap()
        - best.iter().map(|&p| p % W).min().unwrap()
        + 1) as f32;
    let h = (best.iter().map(|&p| p / W).max().unwrap()
        - best.iter().map(|&p| p / W).min().unwrap()
        + 1) as f32;
    Obj {
        count: n,
        total,
        cx: sx / n as f32,
        cy: sy / n as f32,
        w,
        h,
        idx: best,
    }
}
fn frame_features(mask: &[u8], raw: &[u8], l: &[(u8, f32)]) -> Vec<f32> {
    let a = simple_obj(mask, 1);
    let b = simple_obj(mask, 2);
    let mut f = vec![];
    for o in [&a, &b] {
        let z = o.count as f32;
        let conf = if o.count > 0 {
            o.idx
                .iter()
                .map(|&p| l[pxid(&raw[p * 3..p * 3 + 3])].1)
                .sum::<f32>()
                / z
        } else {
            0.
        };
        f.extend([
            if z > 0. { 1. } else { 0. },
            z / N as f32,
            o.total as f32 / N as f32,
            o.cx / (W - 1) as f32,
            o.cy / (H - 1) as f32,
            o.w / W as f32,
            o.h / H as f32,
            z / (o.total as f32 + 1.),
            conf,
        ]);
    }
    let both = a.count > 0 && b.count > 0;
    if !both {
        f.extend([0.; 8]);
        return f;
    }
    let dx = b.cx - a.cx;
    let dy = b.cy - a.cy;
    let dist = (dx * dx + dy * dy).sqrt();
    let ra = (a.count as f32 / std::f32::consts::PI).sqrt();
    let rb = (b.count as f32 / std::f32::consts::PI).sqrt();
    // Exact nearest distance between predicted components, no GT geometry.
    let mut near = 100.;
    for &i in &a.idx {
        for &j in &b.idx {
            let x = (i % W) as f32 - (j % W) as f32;
            let y = (i / W) as f32 - (j / W) as f32;
            let q = x * x + y * y;
            if q < near {
                near = q;
            }
        }
    }
    let gap = near.sqrt();
    f.extend([
        1.,
        dx / W as f32,
        dy / H as f32,
        dist / 80.,
        (dist / (ra + rb + 0.1)).min(6.) / 6.,
        gap / 10.,
        if gap <= 1.5 { 1. } else { 0. },
        a.count.min(b.count) as f32 / a.count.max(b.count) as f32,
    ]);
    debug_assert_eq!(f.len(), DIMG);
    f
}
fn event_features(frames: &[Vec<f32>], img: &Net) -> Vec<f32> {
    let mut f = vec![];
    let mut pr = vec![];
    for x in frames {
        f.extend(x);
        let p = img.predict(x);
        f.extend(&p);
        pr.push(p);
    }
    for o in 0..2 {
        let j = o * 9;
        let mut steps = vec![];
        let mut vis = 0.;
        let mut maxarea = 0f32;
        let mut minarea = 1f32;
        for t in 0..T {
            vis += frames[t][j];
            maxarea = maxarea.max(frames[t][j + 1]);
            minarea = minarea.min(frames[t][j + 1]);
            if t > 0 {
                let a = &frames[t - 1];
                let b = &frames[t];
                let d = if a[j] > 0. && b[j] > 0. {
                    ((b[j + 3] - a[j + 3]).powi(2) + (b[j + 4] - a[j + 4]).powi(2)).sqrt()
                } else {
                    0.
                };
                steps.push(d);
            }
        }
        f.extend([
            steps[..5].iter().sum::<f32>(),
            steps[5..].iter().sum::<f32>(),
            steps.iter().copied().fold(0., f32::max),
            vis / T as f32,
            minarea / (maxarea + 0.0001),
            frames[0][j],
            frames[T - 1][j],
            (frames[T - 1][j + 3] - frames[0][j + 3]).abs(),
        ]);
    }
    let contact = pr.iter().map(|p| p[1]).collect::<Vec<_>>();
    f.extend([
        contact[0],
        contact[T - 1],
        contact.iter().copied().fold(0., f32::max),
        contact.iter().sum::<f32>() / T as f32,
    ]);
    debug_assert_eq!(f.len(), DEVT);
    f
}
#[derive(Clone, Copy)]
struct Gate {
    known: f32,
    unknown: f32,
}
fn decision(p: &[f32], g: Gate) -> usize {
    let j = arg(p);
    if j == 7 || p[j] < g.known || p[7] >= g.unknown {
        7
    } else {
        j
    }
}
struct Bundle {
    pix: Net,
    img: Net,
    event: Net,
    gate: Gate,
    pixel_gate: [f32; 2],
}
impl Bundle {
    fn load(s: &str) -> Result<Self, String> {
        if s.len() > 500_000 {
            return Err("model oversized".into());
        }
        let mut it = s.split_whitespace();
        if it.next() != Some("OWN-VISION-EVENTS-V2") {
            return Err("bad model header".into());
        }
        let a: f32 = it
            .next()
            .ok_or("gate missing")?
            .parse()
            .map_err(|_| "bad gate")?;
        let b: f32 = it
            .next()
            .ok_or("gate missing")?
            .parse()
            .map_err(|_| "bad gate")?;
        if !(0.0..=1.0).contains(&a) || !(0.0..=1.0).contains(&b) {
            return Err("bad gate".into());
        }
        let ta: f32 = it
            .next()
            .ok_or("pixel gate missing")?
            .parse()
            .map_err(|_| "bad pixel gate")?;
        let tb: f32 = it
            .next()
            .ok_or("pixel gate missing")?
            .parse()
            .map_err(|_| "bad pixel gate")?;
        if !(0.5..=0.99).contains(&ta) || !(0.5..=0.99).contains(&tb) {
            return Err("invalid pixel gate".into());
        }
        let pix = Net::load(&mut it, DPIX, HPIX, CPIX)?;
        let img = Net::load(&mut it, DIMG, HIMG, CIMG)?;
        let event = Net::load(&mut it, DEVT, HEVT, CEVT)?;
        if it.next().is_some() {
            return Err("extra tokens".into());
        }
        Ok(Self {
            pix,
            img,
            event,
            gate: Gate {
                known: a,
                unknown: b,
            },
            pixel_gate: [ta, tb],
        })
    }
}
fn timed_ok(pts: &[i64]) -> Result<bool, String> {
    if pts.len() != T {
        return Err("expected 12 actual PTS".into());
    }
    let mut okay = true;
    for p in pts.windows(2) {
        let v = p[1].checked_sub(p[0]).ok_or("PTS overflow")?;
        if v <= 0 {
            return Err("PTS not strictly increasing".into());
        }
        okay &= (62_000..=105_000).contains(&v);
    }
    let span = pts[T - 1].checked_sub(pts[0]).ok_or("PTS overflow")?;
    Ok(okay && (760_000..=1_080_000).contains(&span))
}

const MODEL: &str = include_str!("weights-events-v3.hex");
static FROZEN: OnceLock<Result<(Bundle, Vec<(u8, f32)>), String>> = OnceLock::new();
fn frozen() -> Result<&'static (Bundle, Vec<(u8, f32)>), String> {
    FROZEN
        .get_or_init(|| {
            let m = Bundle::load(MODEL)?;
            let l = lut(&m.pix, m.pixel_gate);
            Ok((m, l))
        })
        .as_ref()
        .map_err(Clone::clone)
}
fn scope_check(scope: &str) -> Result<(), String> {
    if scope != SUPPORTED_SCOPE {
        return Err("unsupported scope; explicitly choose color_coded_objects".into());
    }
    Ok(())
}
#[derive(Clone, Debug, PartialEq)]
pub struct ObjectEvidence {
    pub identity: &'static str,
    pub visible_pixels: usize,
    pub centroid_model_px: Option<[f32; 2]>,
}
#[derive(Clone, Debug, PartialEq)]
pub struct ImagePrediction {
    pub scope: &'static str,
    pub label: &'static str,
    pub scores: [f32; 5],
    pub objects: [ObjectEvidence; 2],
    pub review_required: bool,
    pub trust: &'static str,
}
#[derive(Clone, Debug, PartialEq)]
pub struct EventPrediction {
    pub scope: &'static str,
    pub label: &'static str,
    pub scores: [f32; 8],
    pub abstained: bool,
    pub review_required: bool,
    pub trust: &'static str,
}
#[derive(Clone, Debug, PartialEq)]
pub enum TimedEventPrediction {
    InRange(EventPrediction),
    CadenceAbstention {
        scope: &'static str,
        label: &'static str,
        reason: &'static str,
        review_required: bool,
        trust: &'static str,
    },
}
fn obj_evidence(o: &Obj, id: &'static str) -> ObjectEvidence {
    ObjectEvidence {
        identity: id,
        visible_pixels: o.count,
        centroid_model_px: if o.count >= 3 {
            Some([o.cx, o.cy])
        } else {
            None
        },
    }
}
/// Exactly one 64x48 actual RGB24 frame. No GT mask supplied.
pub fn predict_image_rgb(scope: &str, raw: &[u8]) -> Result<ImagePrediction, String> {
    scope_check(scope)?;
    if raw.len() != FRAME {
        return Err("expected exactly 9216 RGB24 bytes".into());
    }
    let (m, l) = frozen()?;
    let p = mask_pred(raw, l);
    let v = frame_features(&p, raw, l);
    let probs = m.img.predict(&v);
    let j = arg(&probs);
    if !probs.iter().all(|v| v.is_finite() && *v >= 0. && *v <= 1.) {
        return Err("nonfinite model output".into());
    }
    let a = simple_obj(&p, 1);
    let b = simple_obj(&p, 2);
    Ok(ImagePrediction {
        scope: SUPPORTED_SCOPE,
        label: IMGL[j],
        scores: probs.try_into().map_err(|_| "score shape")?,
        objects: [obj_evidence(&a, "a"), obj_evidence(&b, "b")],
        review_required: true,
        trust: TRUST,
    })
}
/// Twelve actual ordered 64x48 RGB24 frames, exact source PTS microseconds.
/// Conservative supported interval 62–105ms, total 760–1080ms.
/// No resampling, interpolation, generic semantic interpretation or fake scores.
pub fn predict_timed_rgb12(
    scope: &str,
    raw: &[u8],
    pts_us: &[i64],
) -> Result<TimedEventPrediction, String> {
    scope_check(scope)?;
    if raw.len() != CLIP {
        return Err("expected exactly 110592 RGB24 bytes".into());
    }
    if !timed_ok(pts_us)? {
        return Ok(TimedEventPrediction::CadenceAbstention {
            scope: SUPPORTED_SCOPE,
            label: "unknown_mixed",
            reason: "cadence_outside_supported_window",
            review_required: true,
            trust: TRUST,
        });
    }
    let (m, l) = frozen()?;
    let mut ff = vec![];
    for x in raw.chunks_exact(FRAME) {
        let p = mask_pred(x, l);
        ff.push(frame_features(&p, x, l));
    }
    let probs = m.event.predict(&event_features(&ff, &m.img));
    let j = decision(&probs, m.gate);
    if !probs.iter().all(|v| v.is_finite() && *v >= 0. && *v <= 1.) {
        return Err("nonfinite model output".into());
    }
    Ok(TimedEventPrediction::InRange(EventPrediction {
        scope: SUPPORTED_SCOPE,
        label: EVTL[j],
        scores: probs.try_into().map_err(|_| "score shape")?,
        abstained: j == 7,
        review_required: true,
        trust: TRUST,
    }))
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn scope_shape() {
        assert!(predict_image_rgb("generic", &vec![0; FRAME]).is_err());
        assert!(predict_image_rgb(SUPPORTED_SCOPE, &[]).is_err());
        assert!(predict_timed_rgb12(SUPPORTED_SCOPE, &[], &[]).is_err());
    }
    #[test]
    fn cadence() {
        let a = vec![0; CLIP];
        let p = (0..T).map(|i| i as i64 * 16667).collect::<Vec<_>>();
        assert!(matches!(
            predict_timed_rgb12(SUPPORTED_SCOPE, &a, &p),
            Ok(TimedEventPrediction::CadenceAbstention {
                reason: "cadence_outside_supported_window",
                ..
            })
        ));
        assert!(predict_timed_rgb12(SUPPORTED_SCOPE, &a, &[0; 12]).is_err());
    }
    #[test]
    fn deterministic() {
        let raw = vec![0; FRAME];
        let a = predict_image_rgb(SUPPORTED_SCOPE, &raw).unwrap();
        assert_eq!(a, predict_image_rgb(SUPPORTED_SCOPE, &raw).unwrap());
        assert!(a.review_required);
        assert_eq!(a.trust, TRUST);
        assert!((a.scores.iter().sum::<f32>() - 1.).abs() < 1e-5);
    }
}
