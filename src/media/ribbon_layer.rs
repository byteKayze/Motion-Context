//! Continuous textured film ribbon: straight tangents joined to one circular arc.
//! The UV map is cached once; only texture phase changes per timeline sample.
use super::{Engine, R, bounded, image_layer, integer, numeric, object, string};
use serde_json::{Value, json};
use std::{f64::consts::TAU, fs::File, sync::Arc};

const MAX_RIBBONS: usize = 2;
const MAX_VISIBLE: usize = 600_000;
const MAX_RASTER: u64 = 100_000_000;
const MAX_TILE_PIXELS: u64 = 1_048_576;
const MAX_FILE: usize = 8 * 1024 * 1024;

#[derive(Clone, Copy, Debug)]
struct P(f64, f64);
impl P {
    fn add(self, p: Self) -> Self {
        Self(self.0 + p.0, self.1 + p.1)
    }
    fn sub(self, p: Self) -> Self {
        Self(self.0 - p.0, self.1 - p.1)
    }
    fn mul(self, k: f64) -> Self {
        Self(self.0 * k, self.1 * k)
    }
    fn dot(self, p: Self) -> f64 {
        self.0 * p.0 + self.1 * p.1
    }
    fn norm2(self) -> f64 {
        self.dot(self)
    }
    fn left(self) -> Self {
        Self(-self.1, self.0)
    }
}
#[derive(Clone, Copy)]
struct SecondArc {
    middle: f64,
    center: P,
    start: f64,
    sweep: f64,
    length: f64,
    endpoint: P,
    tangent: P,
}
#[derive(Clone, Copy)]
struct Geometry {
    center: P,
    radius: f64,
    start: f64,
    sweep: f64,
    lead_in: f64,
    lead_out: f64,
    width: f64,
    start_point: P,
    end_point: P,
    start_tangent: P,
    end_tangent: P,
    arc_length: f64,
    total: f64,
    second: Option<SecondArc>,
}
impl Geometry {
    fn new(
        center: P,
        radius: f64,
        start: f64,
        sweep: f64,
        lead_in: f64,
        lead_out: f64,
        width: f64,
    ) -> R<Self> {
        if ![
            center.0, center.1, radius, start, sweep, lead_in, lead_out, width,
        ]
        .iter()
        .all(|x| x.is_finite())
            || radius < width * 0.5 + 2.0
            || !(2.0..=512.0).contains(&width)
            || !(5f64.to_radians()..=std::f64::consts::PI).contains(&sweep.abs())
            || !(1.0..=8192.).contains(&lead_in)
            || !(1.0..=8192.).contains(&lead_out)
        {
            return Err("invalid or self-overlapping ribbon geometry".into());
        }
        let sign = sweep.signum();
        let basis = |a: f64| -> (P, P) {
            let (s, c) = a.sin_cos();
            (center.add(P(c, s).mul(radius)), P(-s, c).mul(sign))
        };
        let (a, t0) = basis(start);
        let (b, t1) = basis(start + sweep);
        let arc_length = radius * sweep.abs();
        Ok(Self {
            center,
            radius,
            start,
            sweep,
            lead_in,
            lead_out,
            width,
            start_point: a,
            end_point: b,
            start_tangent: t0,
            end_tangent: t1,
            arc_length,
            total: lead_in + arc_length + lead_out,
            second: None,
        })
    }
    fn with_second(mut self, middle: f64, sweep: f64) -> R<Self> {
        if !(1.0..=8192.).contains(&middle)
            || sweep.signum() != self.sweep.signum()
            || sweep.abs() < 5f64.to_radians()
            || !sweep.is_finite()
            || self.sweep.abs() + sweep.abs() > std::f64::consts::PI + 1e-12
        {
            return Err("second bend must turn in same direction; total bend <=180 degrees".into());
        }
        let start = self.start + self.sweep;
        let point = self.end_point.add(self.end_tangent.mul(middle));
        let center = point.add(
            self.end_tangent
                .left()
                .mul(self.radius * self.sweep.signum()),
        );
        let (sn, cs) = (start + sweep).sin_cos();
        let endpoint = center.add(P(cs, sn).mul(self.radius));
        let tangent = P(-sn, cs).mul(sweep.signum());
        let length = self.radius * sweep.abs();
        self.total += middle + length;
        self.second = Some(SecondArc {
            middle,
            center,
            start,
            sweep,
            length,
            endpoint,
            tangent,
        });
        Ok(self)
    }
    /// Exact analytic inverse of tangent-joined line/arc segments.
    /// Each destination pixel chooses one UV only, never drawing two seams.
    fn uv(&self, p: P) -> Option<(f64, f64, f64)> {
        let half = self.width / 2.0;
        let mut best: Option<(f64, f64, f64)> = None;
        let mut consider = |s: f64, v: f64| {
            let cov = (0.5 + (half - v.abs()).min(s).min(self.total - s)).clamp(0.0, 1.0);
            if cov > 0.0
                && best.is_none_or(|(_, old, oldcov)| {
                    cov > oldcov || (cov == oldcov && v.abs() < old.abs())
                })
            {
                best = Some((s.clamp(0.0, self.total), v, cov));
            }
        };
        let d = p.sub(self.start_point);
        let q = d.dot(self.start_tangent);
        if q >= -self.lead_in - 0.5 && q <= 0.0 {
            consider(self.lead_in + q, d.dot(self.start_tangent.left()));
        }
        let d = p.sub(self.end_point);
        let q = d.dot(self.end_tangent);
        let (middle, is_end) = self
            .second
            .map_or((self.lead_out, true), |s| (s.middle, false));
        if q >= 0.0 && q <= middle + if is_end { 0.5 } else { 0.0 } {
            consider(
                self.lead_in + self.arc_length + q,
                d.dot(self.end_tangent.left()),
            );
        }
        let arc = |center: P, start: f64, sweep: f64| -> Option<(f64, f64)> {
            let d = p.sub(center);
            let rho = d.norm2().sqrt();
            let v = sweep.signum() * (self.radius - rho);
            if v.abs() > half + 0.5 {
                return None;
            }
            let a = (sweep.signum() * (d.1.atan2(d.0) - start)).rem_euclid(TAU);
            let a = if a > TAU - 1e-12 { 0.0 } else { a };
            if a <= sweep.abs() + 1e-12 {
                Some((self.radius * a.min(sweep.abs()), v))
            } else {
                None
            }
        };
        if let Some((q, v)) = arc(self.center, self.start, self.sweep) {
            consider(self.lead_in + q, v);
        }
        if let Some(s) = self.second {
            let start_s = self.lead_in + self.arc_length + s.middle;
            if let Some((q, v)) = arc(s.center, s.start, s.sweep) {
                consider(start_s + q, v);
            }
            let d = p.sub(s.endpoint);
            let q = d.dot(s.tangent);
            if q >= 0.0 && q <= self.lead_out + 0.5 {
                consider(start_s + s.length + q, d.dot(s.tangent.left()));
            }
        }
        best
    }
}
#[derive(Clone, Copy)]
enum Easing {
    Linear,
    In,
    Out,
    InOut,
}
impl Easing {
    fn eval(self, t: f64) -> f64 {
        match self {
            Self::Linear => t,
            Self::In => t * t * t,
            Self::Out => 1.0 - (1.0 - t).powi(3),
            Self::InOut => {
                if t < 0.5 {
                    4.0 * t.powi(3)
                } else {
                    1.0 - (-2.0 * t + 2.0).powi(3) / 2.0
                }
            }
        }
    }
}
#[derive(Clone, Copy)]
struct Phase {
    time: u64,
    px: f64,
    ease: Easing,
}
#[derive(Clone, Copy)]
struct MapPixel {
    off: u32,
    s: f32,
    v: f32,
    coverage: f32,
}
struct Prepared {
    asset: image_layer::Asset,
    pixels: Vec<MapPixel>,
}
#[derive(Clone)]
pub(super) struct RibbonLayer {
    pub(super) before_layer: usize,
    source: String,
    geometry: Geometry,
    tile_length: f64,
    flip_texture_x: bool,
    opacity: f64,
    phase: Vec<Phase>,
    prepared: Option<Arc<Prepared>>,
}
impl RibbonLayer {
    pub(super) fn parse(
        value: &Value,
        w: u64,
        h: u64,
        duration: u64,
        normal_layers: usize,
    ) -> R<Self> {
        object(
            value,
            &[
                "image_path",
                "insert_before_layer",
                "center_x",
                "center_y",
                "radius_px",
                "start_deg",
                "sweep_deg",
                "lead_in_px",
                "lead_out_px",
                "strip_width_px",
                "tile_length_px",
                "opacity",
                "phase_keyframes",
                "middle_tangent_px",
                "second_sweep_deg",
                "flip_texture_x",
            ],
        )?;
        let source = string(value, "image_path")?.to_owned();
        let before_layer = integer(value, "insert_before_layer", 0, normal_layers as u64)? as usize;
        let mut geometry = Geometry::new(
            P(
                numeric(value, "center_x", -2. * w as f64, 3. * w as f64)?,
                numeric(value, "center_y", -2. * h as f64, 3. * h as f64)?,
            ),
            numeric(value, "radius_px", 4., 4096.)?,
            numeric(value, "start_deg", -720., 720.)?.to_radians(),
            numeric(value, "sweep_deg", -180., 180.)?.to_radians(),
            numeric(value, "lead_in_px", 1., 8192.)?,
            numeric(value, "lead_out_px", 1., 8192.)?,
            numeric(value, "strip_width_px", 2., 512.)?,
        )?;
        match (
            value.get("middle_tangent_px"),
            value.get("second_sweep_deg"),
        ) {
            (Some(_), Some(_)) => {
                geometry = geometry.with_second(
                    numeric(value, "middle_tangent_px", 1., 8192.)?,
                    numeric(value, "second_sweep_deg", -180., 180.)?.to_radians(),
                )?;
            }
            (None, None) => {}
            _ => return Err("middle_tangent_px and second_sweep_deg must appear together".into()),
        }
        let flip_texture_x = match value.get("flip_texture_x") {
            Some(v) => v.as_bool().ok_or("flip_texture_x must be boolean")?,
            None => false,
        };
        let tile_length = numeric(value, "tile_length_px", 4., 4096.)?;
        let opacity = numeric(value, "opacity", 0., 1.)?;
        let frames = value["phase_keyframes"]
            .as_array()
            .ok_or("phase_keyframes must be an array")?;
        if frames.len() < 2 || frames.len() > 32 {
            return Err("2..32 phase keyframes required".into());
        }
        let mut phase: Vec<Phase> = Vec::new();
        for row in frames {
            object(row, &["time_ms", "phase_px", "easing"])?;
            let time = integer(row, "time_ms", 0, duration)?;
            if phase.last().is_some_and(|p| time <= p.time) {
                return Err("phase keyframes must strictly increase".into());
            }
            let ease = match string(row, "easing")? {
                "linear" => Easing::Linear,
                "cubic_in" => Easing::In,
                "cubic_out" => Easing::Out,
                "cubic_in_out" => Easing::InOut,
                _ => return Err("unsupported phase easing".into()),
            };
            phase.push(Phase {
                time,
                px: numeric(row, "phase_px", -1_000_000., 1_000_000.)?,
                ease,
            });
        }
        if phase[0].time != 0 || phase.last().unwrap().time != duration {
            return Err("phase keys must cover 0 to timeline duration".into());
        }
        Ok(Self {
            source,
            before_layer,
            geometry,
            tile_length,
            flip_texture_x,
            opacity,
            phase,
            prepared: None,
        })
    }
    fn phase_at(&self, ms: f64) -> f64 {
        let phase = &self.phase;
        if ms <= phase[0].time as f64 {
            return phase[0].px;
        }
        for k in phase.windows(2) {
            if ms <= k[1].time as f64 {
                let t = (ms - k[0].time as f64) / (k[1].time - k[0].time) as f64;
                return k[0].px + (k[1].px - k[0].px) * k[1].ease.eval(t.clamp(0., 1.));
            }
        }
        phase.last().unwrap().px
    }
    pub(super) fn composite(&self, rgb: &mut [u8], ms: f64) {
        if self.opacity <= 0. {
            return;
        }
        let Some(p) = &self.prepared else {
            return;
        };
        let phase = self.phase_at(ms).rem_euclid(self.tile_length);
        let a = &p.asset;
        for v in &p.pixels {
            let cross = if self.flip_texture_x {
                -v.v as f64
            } else {
                v.v as f64
            };
            let sx = (cross / self.geometry.width + 0.5) * a.width as f64 - 0.5;
            // Phase advances the material toward increasing arc-length.
            let sy =
                ((v.s as f64 - phase) / self.tile_length).rem_euclid(1.) * a.height as f64 - 0.5;
            let (premult, alpha) = sample(a, sx, sy);
            let coverage = (v.coverage as f64 * self.opacity) as f32;
            let alpha = alpha * coverage;
            let off = v.off as usize;
            for k in 0..3 {
                rgb[off + k] = (rgb[off + k] as f32 * (1. - alpha) + premult[k] * coverage)
                    .round()
                    .clamp(0., 255.) as u8;
            }
        }
    }
}
/// Texture repeats only along source y; x is fitted across ribbon width.
/// Premultiplied component interpolation prevents invisible RGB fringe.
fn sample(a: &image_layer::Asset, x: f64, y: f64) -> ([f32; 3], f32) {
    let x = x.clamp(0., (a.width - 1) as f64);
    let height = a.height as f64;
    let y = y.rem_euclid(height);
    // Floating remainder can round exactly to the positive divisor for a
    // negative value near zero. Make that periodic endpoint index-safe.
    let y = if y >= height { 0.0 } else { y };
    let (x0, y0) = (x.floor() as usize, y.floor() as usize);
    let (x1, y1) = ((x0 + 1).min(a.width - 1), (y0 + 1) % a.height);
    let (fx, fy) = ((x - x0 as f64) as f32, (y - y0 as f64) as f32);
    let (mut premult, mut alpha) = ([0.; 3], 0.);
    for (ix, iy, w) in [
        (x0, y0, (1. - fx) * (1. - fy)),
        (x1, y0, fx * (1. - fy)),
        (x0, y1, (1. - fx) * fy),
        (x1, y1, fx * fy),
    ] {
        let off = (iy * a.width + ix) * 4;
        let weight = a.rgba[off + 3] as f32 / 255. * w;
        alpha += weight;
        for k in 0..3 {
            premult[k] += a.rgba[off + k] as f32 * weight;
        }
    }
    (premult, alpha.clamp(0., 1.))
}
pub(super) fn prepare_ribbons(
    engine: &Engine,
    ribbons: &mut [RibbonLayer],
    w: u64,
    h: u64,
    sample_frames: u64,
) -> R<()> {
    if ribbons.len() > MAX_RIBBONS {
        return Err("at most two ribbons".into());
    }
    let mut total = 0usize;
    for r in ribbons {
        let path = engine.safe_path(&r.source, false, &["png"], MAX_FILE as u64)?;
        let bytes = bounded(
            File::open(path).map_err(|_| "ribbon texture unavailable")?,
            MAX_FILE,
        )?;
        let asset = image_layer::decode(&bytes, MAX_TILE_PIXELS)?;
        let mut pixels = Vec::new();
        for y in 0..h {
            super::check_cancelled()?;
            for x in 0..w {
                if let Some((s, v, coverage)) = r.geometry.uv(P(x as f64 + 0.5, y as f64 + 0.5)) {
                    if total + pixels.len() >= MAX_VISIBLE {
                        return Err("ribbon UV map exceeds visible pixel budget".into());
                    }
                    pixels.push(MapPixel {
                        off: ((y * w + x) * 3) as u32,
                        s: s as f32,
                        v: v as f32,
                        coverage: coverage as f32,
                    });
                }
            }
        }
        if pixels.is_empty() {
            return Err("ribbon path has no visible pixels".into());
        }
        total += pixels.len();
        if total as u64 * sample_frames > MAX_RASTER {
            return Err("ribbon animation exceeds raster sample budget".into());
        }
        r.prepared = Some(Arc::new(Prepared { asset, pixels }));
    }
    Ok(())
}
pub(super) fn schema() -> Value {
    json!({"type":"array","maxItems":2,"items":{"type":"object","additionalProperties":false,
       "required":["image_path","insert_before_layer","center_x","center_y","radius_px","start_deg","sweep_deg","lead_in_px","lead_out_px","strip_width_px","tile_length_px","opacity","phase_keyframes"],
       "properties":{"image_path":{"type":"string","description":"Authorized local transparent PNG, periodic y tile; width across ribbon"},
       "insert_before_layer":{"type":"integer","minimum":0,"maximum":12},
       "center_x":{"type":"number","minimum":-3840,"maximum":5760},"center_y":{"type":"number","minimum":-3840,"maximum":5760},
       "radius_px":{"type":"number","minimum":4,"maximum":4096},"start_deg":{"type":"number","minimum":-720,"maximum":720},
       "sweep_deg":{"type":"number","minimum":-180,"maximum":180,"description":"Signed circular bend, |sweep|>=5; tangent leads"},
       "lead_in_px":{"type":"number","minimum":1,"maximum":8192},"lead_out_px":{"type":"number","minimum":1,"maximum":8192},
       "middle_tangent_px":{"type":"number","minimum":1,"maximum":8192,"description":"Optional middle tangent; requires second_sweep_deg"},
       "second_sweep_deg":{"type":"number","minimum":-180,"maximum":180,"description":"Optional same-signed second bend; requires middle_tangent_px; total <=180 degrees"},
       "flip_texture_x":{"type":"boolean","description":"Optional reverse across-width texture alignment; default false"},
       "strip_width_px":{"type":"number","minimum":2,"maximum":512},"tile_length_px":{"type":"number","minimum":4,"maximum":4096},
       "opacity":{"type":"number","minimum":0,"maximum":1},
       "phase_keyframes":{"type":"array","minItems":2,"maxItems":32,"items":{"type":"object","additionalProperties":false,
          "required":["time_ms","phase_px","easing"],"properties":{"time_ms":{"type":"integer","minimum":0,"maximum":10000},
          "phase_px":{"type":"number","minimum":-1000000,"maximum":1000000},"easing":{"enum":["linear","cubic_in","cubic_out","cubic_in_out"]}}}}}}})
}
#[cfg(test)]
mod tests {
    use super::*;
    fn g(sweep: f64) -> Geometry {
        Geometry::new(P(250., 250.), 100., 0., sweep.to_radians(), 100., 100., 40.).unwrap()
    }
    #[test]
    fn tangent_join_coordinates_are_continuous() {
        for sign in [-1., 1.] {
            let g = g(90. * sign);
            for v in [-19., 0., 19.] {
                let p = g.start_point.add(g.start_tangent.left().mul(v));
                let (s, q, c) = g.uv(p).unwrap();
                assert!((s - 100.).abs() < 1e-8 && (q - v).abs() < 1e-8 && c > 0.99);
                let p1 = p.sub(g.start_tangent.mul(0.0001));
                let p2 = p.add(g.start_tangent.mul(0.0001));
                let a = g.uv(p1).unwrap();
                let b = g.uv(p2).unwrap();
                assert!(
                    a.0 < 100. && b.0 > 100. && (b.0 - a.0) < 0.001 && (b.1 - a.1).abs() < 1e-6
                );
                let e = g.end_point.add(g.end_tangent.left().mul(v));
                let a = g.uv(e.sub(g.end_tangent.mul(0.0001))).unwrap();
                let b = g.uv(e.add(g.end_tangent.mul(0.0001))).unwrap();
                assert!(
                    a.0 < 100. + g.arc_length && b.0 > 100. + g.arc_length && b.0 - a.0 < 0.001
                );
            }
        }
    }
    #[test]
    fn arc_length_and_normals() {
        let g = g(180.);
        for i in 0..181 {
            let th = (i as f64).to_radians();
            for v in [-18., 0., 18.] {
                let (p0, p1) = th.sin_cos();
                let p = g.center.add(P(p1, p0).mul(g.radius - v));
                let (s, q, c) = g.uv(p).unwrap();
                assert!((s - (100. + 100. * th)).abs() < 1e-7 && (q - v).abs() < 1e-7 && c > 0.99);
            }
        }
    }
    #[test]
    fn transparent_wrap_has_no_hidden_rgb() {
        let a = image_layer::Asset {
            width: 1,
            height: 2,
            rgba: vec![0, 255, 0, 0, 255, 0, 0, 255].into_boxed_slice(),
        };
        let (p, q) = sample(&a, 0., -0.5);
        assert_eq!(p, [127.5, 0., 0.]);
        assert_eq!(q, 0.5);
        let (p2, q2) = sample(&a, 0., 1.5);
        assert_eq!((p, q), (p2, q2));
        let (_, rounded_endpoint) = sample(&a, 0., -f64::EPSILON / 16.);
        assert_eq!(rounded_endpoint, 0.0);
    }
    #[test]
    fn geometry_rejects_fold_and_sweep() {
        assert!(Geometry::new(P(0., 0.), 10., 0., 1., 10., 10., 20.).is_err());
        assert!(Geometry::new(P(0., 0.), 50., 0., 4., 10., 10., 20.).is_err());
    }
    #[test]
    fn exact_two_bend_oracle_geometry() {
        let g = Geometry::new(
            P(380., 438.),
            34.,
            -90f64.to_radians(),
            90f64.to_radians(),
            215.,
            215.,
            54.,
        )
        .unwrap()
        .with_second(434., 90f64.to_radians())
        .unwrap();
        let gate = 215. + 34. * std::f64::consts::FRAC_PI_2 + 182.;
        let (s, v, w) = g.uv(P(414., 620.)).unwrap();
        assert!((s - gate).abs() < 1e-8 && v.abs() < 1e-8 && w == 1.);
        let first = g.uv(P(165., 404.)).unwrap();
        let last = g.uv(P(165., 906.)).unwrap();
        assert!(first.0.abs() < 1e-8 && (last.0 - g.total).abs() < 1e-8);
        let mut count = 0;
        // Exact oracle-style 1464 sampled vertices, including boundaries.
        let arc = 34. * std::f64::consts::FRAC_PI_2;
        let cuts = [
            0.,
            215.,
            215. + arc,
            215. + arc + 434.,
            215. + 2. * arc + 434.,
            g.total,
        ];
        for seg in 0..5 {
            let n = ((cuts[seg + 1] - cuts[seg]) / 2.).ceil() as usize;
            for k in 0..=n {
                if seg > 0 && k == 0 {
                    continue;
                }
                let s = cuts[seg] + (cuts[seg + 1] - cuts[seg]) * k as f64 / n as f64;
                let (p, t) = match seg {
                    0 => (P(165. + s, 404.), P(1., 0.)),
                    1 => {
                        let a = -std::f64::consts::FRAC_PI_2 + (s - cuts[1]) / 34.;
                        let (sn, cs) = a.sin_cos();
                        (P(380. + 34. * cs, 438. + 34. * sn), P(-sn, cs))
                    }
                    2 => (P(414., 438. + s - cuts[2]), P(0., 1.)),
                    3 => {
                        let a = (s - cuts[3]) / 34.;
                        let (sn, cs) = a.sin_cos();
                        (P(380. + 34. * cs, 872. + 34. * sn), P(-sn, cs))
                    }
                    _ => (P(380. - (s - cuts[4]), 906.), P(-1., 0.)),
                };
                for u in [-27., 0., 27.] {
                    let p = p.add(t.left().mul(-u));
                    let (q, v, c) = g.uv(p).expect("continuous oracle coverage");
                    assert!((q - s).abs() < 1e-7 && (v + u).abs() < 1e-7 && c > 0.499999);
                    let phase = gate + 0.36 * (366. - 520.) - 21.96;
                    assert!(
                        ((q - phase) / 43.92 - ((s - gate) / 0.36 - (366. - 520.) + 61.) / 122.)
                            .abs()
                            < 1e-8
                    );
                    count += 1;
                }
            }
        }
        assert_eq!(count, 1464);
        assert!(g.with_second(10., -1.).is_err());
    }
    #[test]
    fn phase_key_exact_and_ease() {
        let r=RibbonLayer::parse(&json!({"image_path":"a.png","insert_before_layer":0,
         "center_x":200,"center_y":200,"radius_px":100,"start_deg":0,"sweep_deg":90,"lead_in_px":100,"lead_out_px":100,
         "strip_width_px":40,"tile_length_px":80,"opacity":1,"phase_keyframes":[{"time_ms":0,"phase_px":0,"easing":"linear"},{"time_ms":500,"phase_px":100,"easing":"linear"},{"time_ms":1000,"phase_px":200,"easing":"cubic_in"}]}),400,400,1000,0).unwrap();
        assert_eq!(r.phase_at(250.), 50.);
        assert_eq!(r.phase_at(500.), 100.);
        assert_eq!(r.phase_at(750.), 112.5);
        assert_eq!(r.phase_at(1000.), 200.);
    }
}
