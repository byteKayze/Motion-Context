//! Deterministic visual-quality evidence, not an aesthetics model.
//! Process only root-authorized local PNGs or consecutive video frames.
use super::{
    Engine, Output, R, Stamp, bounded, exact_model_stamps, ffmpeg, integer, numeric, object,
    parse_num, probe, run, string, text,
};
use png::{BitDepth, ColorType, Decoder, Limits, Transformations};
use serde_json::{Value, json};
use std::{collections::HashSet, fs::File, io::Cursor, path::Path, time::Duration};

const GRID: usize = 256;
const N: usize = GRID * GRID;
const RGB: usize = N * 3;
const MAX_FRAMES: u64 = 120;
const SOURCE_PIXELS: u64 = 4_194_304;
const PNG_BYTES: u64 = 32 * 1024 * 1024;
const EVENT_LIMIT: usize = 32;
const MIN_COMPONENT: usize = 32;

#[derive(Clone, Copy, Debug)]
struct Rect([f64; 4]); // normalized left top right bottom
impl Rect {
    fn parse(v: &Value, allow_outside: bool) -> R<Self> {
        let a = v
            .as_array()
            .filter(|a| a.len() == 4)
            .ok_or("rect must contain normalized [left,top,right,bottom]")?;
        let mut r = [0.; 4];
        let (lo, hi) = if allow_outside { (-1., 2.) } else { (0., 1.) };
        for (i, x) in a.iter().enumerate() {
            r[i] = x
                .as_f64()
                .filter(|x| x.is_finite() && *x >= lo && *x <= hi)
                .ok_or("invalid finite rect coordinate")?;
        }
        if r[0] >= r[2] || r[1] >= r[3] {
            return Err("rect needs positive area".into());
        }
        Ok(Self(r))
    }
    fn area(self) -> f64 {
        (self.0[2] - self.0[0]).max(0.) * (self.0[3] - self.0[1]).max(0.)
    }
    fn intersect(self, b: Self) -> Self {
        Self([
            self.0[0].max(b.0[0]),
            self.0[1].max(b.0[1]),
            self.0[2].min(b.0[2]),
            self.0[3].min(b.0[3]),
        ])
    }
    fn contains(self, x: f64, y: f64) -> bool {
        x >= self.0[0] && x < self.0[2] && y >= self.0[1] && y < self.0[3]
    }
}
const CANVAS: Rect = Rect([0., 0., 1., 1.]);
fn bool_field(v: &Value, key: &str) -> R<bool> {
    v[key]
        .as_bool()
        .ok_or_else(|| format!("{key}: boolean required"))
}
fn id(v: &Value, key: &str) -> R<String> {
    let s = string(v, key)?;
    if s.len() > 48
        || !s
            .bytes()
            .all(|c| c.is_ascii_alphanumeric() || b"_-".contains(&c))
    {
        return Err(
            "IDs must contain 1..48 ASCII alphanumeric/underscore/hyphen characters".into(),
        );
    }
    Ok(s.into())
}
#[derive(Clone)]
struct Region {
    id: String,
    role: String,
    rect: Rect,
    safe: bool,
    exclusive: bool,
}
#[derive(Clone)]
struct Contrast {
    id: String,
    fg: [f64; 2],
    bg: [f64; 2],
    min: f64,
}
#[derive(Clone)]
struct Hierarchy {
    primary: String,
    secondary: String,
    min: f64,
}
fn point(v: &Value) -> R<[f64; 2]> {
    let a = v
        .as_array()
        .filter(|x| x.len() == 2)
        .ok_or("point must contain normalized [x,y]")?;
    let mut p = [0.; 2];
    for (i, x) in a.iter().enumerate() {
        p[i] = x
            .as_f64()
            .filter(|x| x.is_finite() && (0.0..=1.0).contains(x))
            .ok_or("invalid point coordinate")?;
    }
    Ok(p)
}
fn read_regions(v: &Value) -> R<Vec<Region>> {
    let Some(rows) = v.get("regions") else {
        return Ok(vec![]);
    };
    let a = rows
        .as_array()
        .filter(|x| x.len() <= 16)
        .ok_or("regions must have at most 16 rows")?;
    let (mut out, mut ids) = (Vec::new(), HashSet::new());
    for r in a {
        object(r, &["id", "role", "rect", "safe_required", "exclusive"])?;
        let name = id(r, "id")?;
        if !ids.insert(name.clone()) {
            return Err("duplicate region ID".into());
        }
        let role = string(r, "role")?;
        if ![
            "primary",
            "secondary",
            "text",
            "overlay",
            "decorative",
            "content",
        ]
        .contains(&role)
        {
            return Err("invalid region role".into());
        }
        out.push(Region {
            id: name,
            role: role.into(),
            rect: Rect::parse(&r["rect"], true)?,
            safe: bool_field(r, "safe_required")?,
            exclusive: bool_field(r, "exclusive")?,
        });
    }
    Ok(out)
}
fn read_contrasts(v: &Value) -> R<Vec<Contrast>> {
    let Some(rows) = v.get("contrast_pairs") else {
        return Ok(vec![]);
    };
    let a = rows
        .as_array()
        .filter(|x| x.len() <= 16)
        .ok_or("contrast_pairs must have at most 16 rows")?;
    let (mut out, mut ids) = (Vec::new(), HashSet::new());
    for r in a {
        object(r, &["id", "foreground", "background", "minimum_ratio"])?;
        let name = id(r, "id")?;
        if !ids.insert(name.clone()) {
            return Err("duplicate contrast pair ID".into());
        }
        let fg = point(&r["foreground"])?;
        let bg = point(&r["background"])?;
        if fg == bg {
            return Err("foreground and background points must differ".into());
        }
        out.push(Contrast {
            id: name,
            fg,
            bg,
            min: numeric(r, "minimum_ratio", 1., 21.)?,
        });
    }
    Ok(out)
}
fn read_hierarchy(v: &Value, regions: &[Region]) -> R<Vec<Hierarchy>> {
    let Some(rows) = v.get("hierarchy_pairs") else {
        return Ok(vec![]);
    };
    let a = rows
        .as_array()
        .filter(|x| x.len() <= 16)
        .ok_or("hierarchy_pairs must have at most 16 rows")?;
    let (mut out, mut keys) = (Vec::new(), HashSet::new());
    for r in a {
        object(r, &["primary_id", "secondary_id", "minimum_area_ratio"])?;
        let primary = id(r, "primary_id")?;
        let secondary = id(r, "secondary_id")?;
        if primary == secondary
            || !keys.insert((primary.clone(), secondary.clone()))
            || !regions.iter().any(|x| x.id == primary)
            || !regions.iter().any(|x| x.id == secondary)
        {
            return Err("hierarchy pair must reference distinct declared regions".into());
        }
        out.push(Hierarchy {
            primary,
            secondary,
            min: numeric(r, "minimum_area_ratio", 0.01, 100.)?,
        });
    }
    Ok(out)
}

fn geometry(regions: &[Region], hierarchy: &[Hierarchy], safe: Rect) -> Value {
    let mut metrics = Vec::new();
    let mut findings = Vec::new();
    for r in regions {
        let full = r.rect.area();
        let visible = r.rect.intersect(CANVAS).area();
        let safe_area = r.rect.intersect(safe).area();
        if visible / full < 0.999999 {
            findings.push(json!({"kind":"declared_region_clipped","region_id":r.id,"visible_fraction":visible/full,"evidence":"declared geometry intersects canvas","confidence":"high_for_geometry_only"}));
        }
        if r.safe && safe_area / full < 0.999999 {
            findings.push(json!({"kind":"declared_safe_margin_violation","region_id":r.id,"fraction_outside_safe":1.-safe_area/full,"evidence":"declared required-safe box intersects normalized safe region","confidence":"high_for_declared_constraint"}));
        }
        metrics.push(json!({"id":r.id,"role":r.role,"normalized_box":r.rect.0,"area_fraction_of_canvas":visible,"declared_visible_fraction":visible/full,"declared_safe_fraction":safe_area/full}));
    }
    for (i, a) in regions.iter().enumerate() {
        for b in &regions[i + 1..] {
            if !a.exclusive || !b.exclusive {
                continue;
            }
            let aa = a.rect.intersect(CANVAS);
            let bb = b.rect.intersect(CANVAS);
            let overlap = aa.intersect(bb).area();
            if overlap > 1e-10 {
                findings.push(json!({"kind":"declared_exclusive_overlap","region_ids":[a.id,b.id],"intersection_canvas_fraction":overlap,"intersection_fraction_of_smaller_visible_box":overlap/aa.area().min(bb.area()),"confidence":"high_for_declared_constraint","note":"Overlap of declared boxes, not OCR/glyph mask collision."}));
            }
        }
    }
    let mut dominance = Vec::new();
    for pair in hierarchy {
        let a = regions
            .iter()
            .find(|r| r.id == pair.primary)
            .unwrap()
            .rect
            .intersect(CANVAS)
            .area();
        let b = regions
            .iter()
            .find(|r| r.id == pair.secondary)
            .unwrap()
            .rect
            .intersect(CANVAS)
            .area();
        let ratio = (b > 0.).then(|| a / b);
        if ratio.is_some_and(|x| x < pair.min) {
            findings.push(json!({"kind":"declared_hierarchy_area_rule_not_met","primary_id":pair.primary,"secondary_id":pair.secondary,"visible_area_ratio":ratio,"required_ratio":pair.min,"confidence":"high_for_declared_geometric_rule_only"}));
        }
        dominance.push(json!({"primary_id":pair.primary,"secondary_id":pair.secondary,"visible_area_ratio":ratio,"minimum_ratio":pair.min,"note":"Area only; not semantic prominence or aesthetic judgment."}));
    }
    json!({"region_metrics":metrics,"hierarchy_area_checks":dominance,"findings":findings})
}

struct Frame {
    rgb: Vec<u8>,
    alpha: Option<Vec<u8>>,
    stamp: Option<Stamp>,
    native_edge: Option<NativeEdge>,
}
#[derive(Clone, Copy)]
struct NativeEdge {
    pixels: usize,
    outside_safe: usize,
    minimum: usize,
    method: &'static str,
}
// Inspect the perimeter of the already validated, bounded PNG buffer. This
// supplements the nearest-neighbor grid, not a semantic foreground detector.
fn inspect_native_edge(
    raw: &[u8],
    w: usize,
    h: usize,
    c: usize,
    frame: &Frame,
    safe: Rect,
) -> Option<NativeEdge> {
    let alpha = (c == 2 || c == 4) && raw.chunks_exact(c).any(|p| p[c - 1] != 255);
    let background = if alpha {
        None
    } else {
        let bg = flat_bg(frame)?;
        let occupied = (0..N).filter(|i| dist(pixel(frame, *i), bg) >= 30).count();
        if occupied > N * 85 / 100 {
            return None;
        }
        Some(bg)
    };
    let mut pixels = 0;
    let mut outside_safe = 0;
    let border = (0..w)
        .map(|x| (x, 0))
        .chain((0..w).filter(|_| h > 1).map(|x| (x, h - 1)))
        .chain((1..h.saturating_sub(1)).map(|y| (0, y)))
        .chain(
            (1..h.saturating_sub(1))
                .filter(|_| w > 1)
                .map(|y| (w - 1, y)),
        );
    for (x, y) in border {
        let i = (y * w + x) * c;
        let occupied = if alpha {
            raw[i + c - 1] >= 64
        } else {
            let color = if c >= 3 {
                [raw[i], raw[i + 1], raw[i + 2]]
            } else {
                [raw[i]; 3]
            };
            dist(color, background?) >= 30
        };
        if occupied {
            pixels += 1;
            if !safe.contains((x as f64 + 0.5) / w as f64, (y as f64 + 0.5) / h as f64) {
                outside_safe += 1;
            }
        }
    }
    Some(NativeEdge {
        pixels,
        outside_safe,
        minimum: w.max(h).div_ceil(64).max(4),
        method: if alpha {
            "native_alpha_border"
        } else {
            "native_border_with_flat_grid_background"
        },
    })
}
fn parse_png(path: &Path, safe: Rect) -> R<(Frame, [u64; 2])> {
    let bytes = bounded(
        File::open(path).map_err(|_| "PNG unavailable")?,
        PNG_BYTES as usize,
    )?;
    if bytes.len() < 45 || &bytes[..16] != b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR" {
        return Err("PNG header required".into());
    }
    let mut offset = 8;
    let mut chunks = 0;
    let mut ended = false;
    while offset + 12 <= bytes.len() {
        chunks += 1;
        if chunks > 4096 {
            return Err("PNG chunk budget exceeded".into());
        }
        let n = u32::from_be_bytes(bytes[offset..offset + 4].try_into().unwrap()) as usize;
        let kind = &bytes[offset + 4..offset + 8];
        if matches!(kind, b"acTL" | b"fcTL" | b"fdAT") {
            return Err("animated PNG unsupported".into());
        }
        offset = offset
            .checked_add(n + 12)
            .filter(|x| *x <= bytes.len())
            .ok_or("invalid PNG chunk length")?;
        if kind == b"IEND" {
            ended = n == 0 && offset == bytes.len();
            break;
        }
    }
    if !ended {
        return Err("incomplete or trailing PNG data".into());
    }
    let w = u32::from_be_bytes(bytes[16..20].try_into().unwrap()) as usize;
    let h = u32::from_be_bytes(bytes[20..24].try_into().unwrap()) as usize;
    if w == 0 || h == 0 || w > 4096 || h > 4096 || w as u64 * h as u64 > SOURCE_PIXELS {
        return Err("PNG decoded dimensions exceed quality-check budget".into());
    }
    let mut d = Decoder::new_with_limits(
        Cursor::new(&bytes),
        Limits {
            bytes: 32 * 1024 * 1024,
        },
    );
    d.set_transformations(Transformations::EXPAND | Transformations::STRIP_16);
    d.ignore_checksums(false);
    d.set_ignore_text_chunk(true);
    d.set_ignore_iccp_chunk(true);
    let mut r = d.read_info().map_err(|_| "invalid PNG")?;
    let (color, depth) = r.output_color_type();
    if depth != BitDepth::Eight {
        return Err("unsupported PNG bit depth".into());
    }
    let c = match color {
        ColorType::Rgb => 3,
        ColorType::Rgba => 4,
        ColorType::Grayscale => 1,
        ColorType::GrayscaleAlpha => 2,
        _ => return Err("unsupported PNG colors".into()),
    };
    let mut raw = vec![
        0;
        r.output_buffer_size()
            .filter(|s| *s <= w * h * 4)
            .ok_or("PNG output cap")?
    ];
    let info = r.next_frame(&mut raw).map_err(|_| "PNG decode failed")?;
    if info.width as usize != w || info.height as usize != h || info.buffer_size() != w * h * c {
        return Err("PNG dimensions changed".into());
    }
    r.finish().map_err(|_| "PNG integrity failed")?;
    // Normalized nearest grid; exact-alpha threshold at sampled points. No hidden RGB from transparent samples.
    let mut rgb = vec![0u8; RGB];
    let mut alpha = vec![255u8; N];
    for y in 0..GRID {
        for x in 0..GRID {
            let sx = ((2 * x + 1) * w / (2 * GRID)).min(w - 1);
            let sy = ((2 * y + 1) * h / (2 * GRID)).min(h - 1);
            let off = (sy * w + sx) * c;
            let out = y * GRID + x;
            let a = if c == 2 || c == 4 {
                raw[off + c - 1]
            } else {
                255
            };
            alpha[out] = a;
            let color = [
                raw[off],
                if c >= 3 { raw[off + 1] } else { raw[off] },
                if c >= 3 { raw[off + 2] } else { raw[off] },
            ];
            if a > 0 {
                rgb[3 * out..3 * out + 3].copy_from_slice(&color);
            }
        }
    }
    let alpha = alpha.iter().any(|x| *x != 255).then_some(alpha);
    let mut frame = Frame {
        rgb,
        alpha,
        stamp: None,
        native_edge: None,
    };
    frame.native_edge = inspect_native_edge(&raw, w, h, c, &frame, safe);
    Ok((frame, [w as u64, h as u64]))
}
fn decode_video(path: &Path, start: u64, count: u64) -> R<(Vec<Frame>, [u64; 2])> {
    let meta = probe(path)?;
    if start as f64 / 1000. >= parse_num(&meta["duration_s"]).ok_or("duration unavailable")? {
        return Err("start outside video".into());
    }
    let w = meta["video"]["width"].as_u64().ok_or("width unavailable")?;
    let h = meta["video"]["height"]
        .as_u64()
        .ok_or("height unavailable")?;
    let area = w * h;
    if area * count > 500_000_000 {
        return Err("visual quality decode exceeds pixel budget".into());
    }
    let mut c = ffmpeg("info");
    c.args([
        "-copyts",
        "-ss",
        &format!("{:.3}", start as f64 / 1000.),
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
        &count.to_string(),
        "-vf",
        "showinfo,scale=256:256:flags=area,format=rgb24",
        "-filter_threads",
        "1",
        "-fps_mode",
        "passthrough",
        "-threads",
        "1",
        "-f",
        "rawvideo",
        "pipe:1",
    ]);
    let (data, log) = run(
        c,
        RGB * count as usize,
        1024 * 1024,
        Duration::from_secs(60),
    )?;
    if data.is_empty() || data.len() % RGB != 0 || data.len() / RGB > count as usize {
        return Err("invalid bounded video RGB decode".into());
    }
    let stamps = exact_model_stamps(&log, data.len() / RGB, area)?;
    if stamps.windows(2).any(|p| p[1].seconds <= p[0].seconds) {
        return Err("non-increasing source PTS; temporal evidence withheld".into());
    }
    Ok((
        data.chunks_exact(RGB)
            .zip(stamps)
            .map(|(rgb, stamp)| Frame {
                rgb: rgb.to_vec(),
                alpha: None,
                stamp: Some(stamp),
                native_edge: None,
            })
            .collect(),
        [w, h],
    ))
}
fn stamp(f: &Frame, index: usize) -> Value {
    json!({"index_in_window":index,"source_pts_seconds":f.stamp.map(|s|s.seconds),"source_pts_ticks":f.stamp.and_then(|s|s.ticks),"source_time_base":f.stamp.and_then(|s|s.base)})
}
fn dist(a: [u8; 3], b: [u8; 3]) -> u8 {
    a[0].abs_diff(b[0])
        .max(a[1].abs_diff(b[1]))
        .max(a[2].abs_diff(b[2]))
}
fn pixel(f: &Frame, i: usize) -> [u8; 3] {
    [f.rgb[3 * i], f.rgb[3 * i + 1], f.rgb[3 * i + 2]]
}
fn median(mut xs: Vec<[u8; 3]>) -> [u8; 3] {
    let n = xs.len() / 2;
    let mut out = [0; 3];
    for c in 0..3 {
        xs.sort_unstable_by_key(|x| x[c]);
        out[c] = xs[n][c];
    }
    out
}
fn flat_bg(f: &Frame) -> Option<[u8; 3]> {
    let patches = [[0, 0], [GRID - 8, 0], [0, GRID - 8], [GRID - 8, GRID - 8]].map(|[x, y]| {
        (y..y + 8)
            .flat_map(|yy| (x..x + 8).map(move |xx| pixel(f, yy * GRID + xx)))
            .collect::<Vec<_>>()
    });
    let med = patches.each_ref().map(|p| median(p.clone()));
    let mut best = None;
    let mut count = 0;
    for color in med {
        let n = patches
            .iter()
            .filter(|p| p.iter().filter(|x| dist(**x, color) <= 18).count() >= 58)
            .count();
        if n > count {
            count = n;
            best = Some(color);
        }
    }
    if count >= 3 { best } else { None }
}
#[derive(Clone, Copy)]
struct Component {
    area: usize,
    cx: f64,
    cy: f64,
    bbox: [usize; 4],
    outside: usize,
    edge: usize,
}
#[derive(Clone)]
struct Foreground {
    method: &'static str,
    background: Option<[u8; 3]>,
    components: Vec<Component>,
    pixels: usize,
    outside: usize,
    edge: usize,
    bbox: [usize; 4],
}
fn segment(f: &Frame, safe: Rect) -> Option<Foreground> {
    let (mask, method, bg) = if let Some(a) = &f.alpha {
        (
            a.iter().map(|v| *v >= 64).collect::<Vec<_>>(),
            "sampled_alpha",
            None,
        )
    } else {
        let bg = flat_bg(f)?;
        (
            (0..N)
                .map(|i| dist(pixel(f, i), bg) >= 30)
                .collect::<Vec<_>>(),
            "flat_3_of_4_corner_model",
            Some(bg),
        )
    };
    let occupied = mask.iter().filter(|x| **x).count();
    if occupied == 0 || (method != "sampled_alpha" && occupied > N * 85 / 100) {
        return None;
    }
    let mut seen = vec![false; N];
    let mut components = Vec::new();
    let mut queue = Vec::new();
    for root in 0..N {
        if seen[root] || !mask[root] {
            continue;
        }
        queue.clear();
        queue.push(root);
        seen[root] = true;
        let (mut i, mut sx, mut sy, mut outside, mut edge) = (0, 0usize, 0usize, 0, 0);
        let (mut x0, mut y0, mut x1, mut y1) = (GRID, GRID, 0, 0);
        while i < queue.len() {
            let at = queue[i];
            i += 1;
            let x = at % GRID;
            let y = at / GRID;
            sx += x;
            sy += y;
            x0 = x0.min(x);
            y0 = y0.min(y);
            x1 = x1.max(x + 1);
            y1 = y1.max(y + 1);
            if !safe.contains(
                (x as f64 + 0.5) / GRID as f64,
                (y as f64 + 0.5) / GRID as f64,
            ) {
                outside += 1;
            }
            if x == 0 || y == 0 || x == GRID - 1 || y == GRID - 1 {
                edge += 1;
            }
            for v in [
                (x > 0).then(|| at - 1),
                (x + 1 < GRID).then(|| at + 1),
                (y > 0).then(|| at - GRID),
                (y + 1 < GRID).then(|| at + GRID),
            ]
            .into_iter()
            .flatten()
            {
                if mask[v] && !seen[v] {
                    seen[v] = true;
                    queue.push(v);
                }
            }
        }
        let area = queue.len();
        if area >= MIN_COMPONENT {
            components.push(Component {
                area,
                cx: (sx as f64 / area as f64 + 0.5) / GRID as f64,
                cy: (sy as f64 / area as f64 + 0.5) / GRID as f64,
                bbox: [x0, y0, x1, y1],
                outside,
                edge,
            });
        }
    }
    if components.is_empty() {
        return None;
    }
    components.sort_unstable_by_key(|x| std::cmp::Reverse(x.area));
    let mut bbox = [GRID, GRID, 0, 0];
    let (mut pixels, mut outside, mut edge) = (0, 0, 0);
    for c in &components {
        pixels += c.area;
        outside += c.outside;
        edge += c.edge;
        bbox[0] = bbox[0].min(c.bbox[0]);
        bbox[1] = bbox[1].min(c.bbox[1]);
        bbox[2] = bbox[2].max(c.bbox[2]);
        bbox[3] = bbox[3].max(c.bbox[3]);
    }
    Some(Foreground {
        method,
        background: bg,
        components,
        pixels,
        outside,
        edge,
        bbox,
    })
}
fn norm_bbox(b: [usize; 4]) -> [f64; 4] {
    b.map(|x| x as f64 / GRID as f64)
}
fn auto_geometry(frames: &[Frame], fg: &[Option<Foreground>]) -> Value {
    let supported = |f: &Frame| f.native_edge.is_some_and(|e| e.pixels >= e.minimum);
    let count = frames
        .iter()
        .zip(fg)
        .filter(|(f, g)| g.is_some() || supported(f))
        .count();
    let safe = frames
        .iter()
        .zip(fg)
        .filter(|(f, g)| {
            g.as_ref().is_some_and(|g| g.outside >= MIN_COMPONENT)
                || f.native_edge.is_some_and(|e| e.outside_safe >= e.minimum)
        })
        .count();
    let edge = frames
        .iter()
        .zip(fg)
        .filter(|(f, g)| g.as_ref().is_some_and(|g| g.edge >= 4) || supported(f))
        .count();
    let native = frames.iter().find_map(|f| f.native_edge).map(|e| json!({
        "method":e.method,"native_contact_edge_pixels":e.pixels,"native_outside_safe_border_pixels":e.outside_safe,
        "minimum_edge_pixels":e.minimum,"candidate_edge_contact":e.pixels>=e.minimum,
        "note":"Only PNG perimeter occupancy; coarse background model or source alpha, not proof of clipping."}));
    let worst = fg
        .iter()
        .enumerate()
        .filter_map(|(i, f)| f.as_ref().map(|x| (i, x)))
        .max_by(|a, b| {
            (a.1.outside as f64 / a.1.pixels as f64)
                .total_cmp(&(b.1.outside as f64 / b.1.pixels as f64))
        });
    let evidence=worst.map(|(i,f)|json!({"frame":stamp(&frames[i],i),"method":f.method,"background_rgb":f.background,"normalized_foreground_bbox":norm_bbox(f.bbox),"foreground_pixels":f.pixels,"safe_outside_fraction":f.outside as f64/f.pixels as f64,"contact_edge_pixels":f.edge,"largest_components":f.components.iter().take(3).map(|x|json!({"area_fraction":x.area as f64/N as f64,"bbox":norm_bbox(x.bbox),"centroid":[x.cx,x.cy]})).collect::<Vec<_>>()}));
    json!({"eligible_frames":count,"abstained_frames":frames.len()-count,"candidate_safe_margin_frames":safe,"candidate_edge_contact_frames":edge,"worst_example":evidence,"native_png_geometry":native,"status":if count==0{"abstained_no_confident_foreground"}else if safe>0||edge>0{"review_candidate"}else{"no_candidate_in_eligible_frames"},"confidence":"high for sampled alpha geometry; heuristic for flat-corner RGB; neither proves clipping or artistic intent","note":"Intentional bleed, backgrounds, framing and small content can invalidate apparent problems. Connected components <32 grid pixels excluded; native PNG border occupancy supplements the grid."})
}
fn linear(c: u8) -> f64 {
    let x = c as f64 / 255.;
    if x <= 0.04045 {
        x / 12.92
    } else {
        ((x + 0.055) / 1.055).powf(2.4)
    }
}
fn luminance(c: [u8; 3]) -> f64 {
    0.2126 * linear(c[0]) + 0.7152 * linear(c[1]) + 0.0722 * linear(c[2])
}
fn ratio(a: [u8; 3], b: [u8; 3]) -> f64 {
    let a = luminance(a);
    let b = luminance(b);
    (a.max(b) + 0.05) / (a.min(b) + 0.05)
}
struct ColorNeighborhood {
    center: [u8; 3],
    samples: Vec<[u8; 3]>,
}
fn sample_color(f: &Frame, p: [f64; 2]) -> Option<ColorNeighborhood> {
    let x = (p[0] * GRID as f64).floor().min((GRID - 1) as f64) as usize;
    let y = (p[1] * GRID as f64).floor().min((GRID - 1) as f64) as usize;
    let mut rows = Vec::new();
    for yy in y.saturating_sub(1)..=(y + 1).min(GRID - 1) {
        for xx in x.saturating_sub(1)..=(x + 1).min(GRID - 1) {
            let at = yy * GRID + xx;
            if f.alpha.as_ref().is_some_and(|a| a[at] < 250) {
                return None;
            }
            rows.push(pixel(f, at));
        }
    }
    let m = median(rows.clone());
    if rows.iter().filter(|x| dist(**x, m) <= 20).count() * 4 < rows.len() * 3 {
        return None;
    }
    Some(ColorNeighborhood {
        center: m,
        samples: rows,
    })
}
fn contrast_checks(frames: &[Frame], pairs: &[Contrast]) -> Value {
    let mut out = Vec::new();
    for p in pairs {
        let (mut eligible, mut low, mut uncertain) = (0, 0, 0);
        let mut min_sampled_pair: Option<f64> = None;
        let mut best: Option<(usize, f64, [u8; 3], [u8; 3])> = None;
        let mut max: Option<f64> = None;
        for (i, f) in frames.iter().enumerate() {
            let (Some(a), Some(b)) = (sample_color(f, p.fg), sample_color(f, p.bg)) else {
                continue;
            };
            let r = ratio(a.center, b.center);
            // Every actual sampled color-pair is considered; a favorable
            // median is not sufficient if another observed pair is below the gate.
            let min_pair = a
                .samples
                .iter()
                .flat_map(|x| b.samples.iter().map(move |y| ratio(*x, *y)))
                .fold(21.0, f64::min);
            min_sampled_pair = Some(min_sampled_pair.map_or(min_pair, |v| v.min(min_pair)));
            uncertain += usize::from(r >= p.min && min_pair < p.min);
            eligible += 1;
            low += usize::from(r < p.min);
            if best.is_none_or(|x| r < x.1) {
                best = Some((i, r, a.center, b.center));
            }
            max = Some(max.map_or(r, |x| x.max(r)));
        }
        let worst=best.map(|(i,r,a,b)|json!({"frame":stamp(&frames[i],i),"contrast_ratio":r,"foreground_rgb":a,"background_rgb":b}));
        out.push(json!({"id":p.id,"minimum_ratio":p.min,"eligible_frames":eligible,"abstained_frames":frames.len()-eligible,"below_threshold_frames":low,"uncertain_pass_frames":uncertain,"minimum_observed_neighborhood_pair_ratio":min_sampled_pair,"worst":worst,"maximum_observed_ratio":max,"status":if eligible==0{"abstained_nonuniform_or_transparent_points"}else if low>0{"sampled_contrast_below_explicit_threshold"}else if uncertain>0{"abstained_neighborhood_contrast_spans_threshold"}else{"threshold_met_in_eligible_samples"},"confidence":"sampled local color only","note":"Median and actual neighborhood color-pair ratios; do not claim a pass if any observed pair falls below threshold. Not whole text WCAG conformance or legibility."}));
    }
    json!(out)
}
fn luma_frames(frames: &[Frame]) -> Vec<Vec<u8>> {
    let lut = (0..=255).map(|x| linear(x as u8)).collect::<Vec<_>>();
    frames
        .iter()
        .map(|f| {
            f.rgb
                .chunks_exact(3)
                .map(|c| {
                    ((0.2126 * lut[c[0] as usize]
                        + 0.7152 * lut[c[1] as usize]
                        + 0.0722 * lut[c[2] as usize])
                        * 255.)
                        .round() as u8
                })
                .collect()
        })
        .collect()
}
fn temporal(frames: &[Frame], fg: &[Option<Foreground>]) -> Value {
    if frames.len() < 3 || frames.iter().any(|f| f.stamp.is_none()) {
        return json!({"status":"abstained_no_temporal_sequence","note":"At least three actual video frames and source PTS required."});
    }
    let t = frames
        .iter()
        .map(|f| f.stamp.unwrap().seconds)
        .collect::<Vec<_>>();
    let luma = luma_frames(frames);
    let mut deltas = vec![0.];
    let mut dup = Vec::new();
    let mut dup_count = 0;
    let mut run_start: Option<usize> = None;
    for i in 1..frames.len() {
        let a = &frames[i - 1].rgb;
        let b = &frames[i].rgb;
        let d = a
            .iter()
            .zip(b)
            .map(|(x, y)| x.abs_diff(*y) as u64)
            .sum::<u64>() as f64
            / RGB as f64;
        deltas.push(d);
        if a == b {
            dup_count += 1;
            if run_start.is_none() {
                run_start = Some(i - 1);
            }
        }
        if (a != b || i == frames.len() - 1) && run_start.is_some() {
            let s = run_start.take().unwrap();
            let e = if a == b { i } else { i - 1 };
            if dup.len() < EVENT_LIMIT {
                dup.push(json!({"start":stamp(&frames[s],s),"end":stamp(&frames[e],e),"frames":e-s+1,"observed_span_seconds":t[e]-t[s]}));
            }
        }
    }
    let (mut flash_count, mut local_count) = (0, 0);
    let mut flash_events = Vec::new();
    let mut rapid_times = Vec::new();
    // One strong onset can have a short plateau. Pair it with the first
    // observed opposing return whose full source-PTS span is <=120ms.
    for i in 1..frames.len() - 1 {
        let possible = (0..N)
            .filter(|&j| luma[i][j].abs_diff(luma[i - 1][j]) >= 46)
            .count();
        if possible * 20 < N {
            continue;
        }
        for k in i + 1..frames.len().min(i + 17) {
            let span = t[k] - t[i - 1];
            if span > 0.12 + 1e-9 {
                break;
            }
            let n = (0..N)
                .filter(|&j| {
                    let a = luma[i - 1][j] as i16;
                    let b = luma[i][j] as i16;
                    let prev = luma[k - 1][j] as i16;
                    let c = luma[k][j] as i16;
                    let d = b - a;
                    let e = c - prev;
                    d.abs() >= 46
                        && e.abs() >= 46
                        && d.signum() != e.signum()
                        && (c - a).abs() <= 13
                })
                .count();
            let fraction = n as f64 / N as f64;
            if fraction < 0.05 {
                continue;
            }
            local_count += 1;
            rapid_times.push(t[i]);
            if fraction >= 0.25 {
                flash_count += 1;
            }
            if flash_events.len() < EVENT_LIMIT {
                flash_events.push(json!({"frame":stamp(&frames[i],i),"return_frame":stamp(&frames[k],k),"returning_luma_fraction":fraction,"return_span_seconds":span,"intervening_frames":k-i-1,"kind":if fraction>=0.25{"broad_A_B_A_flash_candidate"}else{"localized_A_B_A_flicker_candidate"}}));
            }
            break;
        }
    }
    let repeated = rapid_times
        .iter()
        .enumerate()
        .map(|(i, x)| {
            rapid_times[i..]
                .iter()
                .take_while(|y| **y - *x <= 1.)
                .count()
        })
        .max()
        .unwrap_or(0);
    let mut jitter_runs = 0;
    let mut jitter_events = Vec::new();
    let mut reversal: Vec<usize> = Vec::new();
    for i in 1..frames.len() - 1 {
        if t[i + 1] - t[i - 1] > 0.12 {
            continue;
        }
        let (Some(a), Some(b), Some(c)) = (&fg[i - 1], &fg[i], &fg[i + 1]) else {
            continue;
        };
        let [aa, bb, cc] = [a, b, c].map(|x| x.components[0]);
        if a.method != b.method
            || b.method != c.method
            || [a, b, c]
                .into_iter()
                .any(|x| x.components[0].area * 5 < x.pixels * 4)
        {
            continue;
        }
        let area = [aa.area, bb.area, cc.area];
        if *area.iter().max().unwrap() as f64 > 1.18 * (*area.iter().min().unwrap() as f64) {
            continue;
        }
        let u = [bb.cx - aa.cx, bb.cy - aa.cy];
        let v = [cc.cx - bb.cx, cc.cy - bb.cy];
        let m = u[0].hypot(u[1]);
        let n = v[0].hypot(v[1]);
        if !(0.003..=0.07).contains(&m) || !(0.003..=0.07).contains(&n) {
            continue;
        }
        let dot = u[0] * v[0] + u[1] * v[1];
        if dot < -0.75 * m * n && (cc.cx - aa.cx).hypot(cc.cy - aa.cy) < 0.6 * m.max(n) {
            reversal.push(i);
        }
    }
    // Require at least 3 reversals in 5 frames, not a single intentional direction change.
    let mut used_until = 0;
    for (i, pos) in reversal.iter().enumerate() {
        if *pos < used_until {
            continue;
        }
        let near = reversal[i..]
            .iter()
            .take_while(|x| **x - *pos <= 4)
            .copied()
            .collect::<Vec<_>>();
        if near.len() >= 3 && t[*near.last().unwrap()] - t[*pos] <= 0.25 {
            jitter_runs += 1;
            used_until = near.last().unwrap() + 1;
            if jitter_events.len() < EVENT_LIMIT {
                jitter_events.push(json!({"start":stamp(&frames[*pos],*pos),"end":stamp(&frames[*near.last().unwrap()],*near.last().unwrap()),"reversals":near.len(),"kind":"short_cycle_centroid_jitter_candidate","confidence":"heuristic for stable dominant foreground"}));
            }
        }
    }
    let mut steps = t.windows(2).map(|x| x[1] - x[0]).collect::<Vec<_>>();
    steps.sort_by(f64::total_cmp);
    let median = steps[steps.len() / 2];
    let cadence = steps.iter().filter(|x| **x > median * 2.0 + 1e-8).count();
    let mut transitions = deltas[1..].to_vec();
    transitions.sort_by(f64::total_cmp);
    json!({
        "status":"measured_candidates_only","exact_duplicate_adjacent_transitions":dup_count,"duplicate_runs":dup,
        "near_duplicate_transition_count_rgb_mad_le_0_5":deltas[1..].iter().filter(|x|**x<=0.5).count(),
        "adjacent_rgb_mad_median_0_255":transitions[transitions.len()/2],
        "broad_flash_candidates":flash_count,"local_or_broad_flicker_candidates":local_count,"max_return_candidates_in_any_1s":repeated,"return_events":flash_events,
        "short_cycle_centroid_jitter_runs":jitter_runs,"jitter_events":jitter_events,
        "jitter_foreground_eligible_frames":fg.iter().filter(|x|x.as_ref().is_some_and(|f|f.components[0].area*5>=f.pixels*4)).count(),
        "median_source_pts_step_s":median,"source_pts_gaps_gt_2x_median":cadence,
        "note":"RGB grid duplicates/near-duplicates may be intentional holds. Return candidates use actual source PTS <=120ms with up to 16-frame lookahead, relative luma reversals >=46/255, return within13/255, area>=5% (broad>=25%). This is not photosensitivity testing or a semantic edit detector. Centroid oscillation can be intentional."
    })
}
pub(super) fn schema() -> Value {
    let rect = json!({"type":"array","minItems":4,"maxItems":4,"items":{"type":"number"},"description":"Normalized left,top,right,bottom"});
    let point = json!({"type":"array","minItems":2,"maxItems":2,"items":{"type":"number","minimum":0,"maximum":1}});
    json!({"path":{"type":"string","description":"Authorized project-relative PNG or video"},
      "start_ms":{"type":"integer","minimum":0,"maximum":600000},"frame_count":{"type":"integer","minimum":1,"maximum":120},
      "safe_area":rect,"regions":{"type":"array","maxItems":16,"items":{"type":"object","additionalProperties":false,
       "required":["id","role","rect","safe_required","exclusive"],"properties":{"id":{"type":"string"},"role":{"enum":["primary","secondary","text","overlay","decorative","content"]},"rect":rect,"safe_required":{"type":"boolean"},"exclusive":{"type":"boolean"}}}},
      "contrast_pairs":{"type":"array","maxItems":16,"items":{"type":"object","additionalProperties":false,"required":["id","foreground","background","minimum_ratio"],"properties":{"id":{"type":"string"},"foreground":point,"background":point,"minimum_ratio":{"type":"number","minimum":1,"maximum":21}}}},
      "hierarchy_pairs":{"type":"array","maxItems":16,"items":{"type":"object","additionalProperties":false,"required":["primary_id","secondary_id","minimum_area_ratio"],"properties":{"primary_id":{"type":"string"},"secondary_id":{"type":"string"},"minimum_area_ratio":{"type":"number","minimum":0.01,"maximum":100}}}}
    })
}
impl Engine {
    pub(super) fn visual_quality(&self, args: &Value) -> R<Vec<Output>> {
        object(
            args,
            &[
                "path",
                "start_ms",
                "frame_count",
                "safe_area",
                "regions",
                "contrast_pairs",
                "hierarchy_pairs",
            ],
        )?;
        let name = string(args, "path")?;
        let safe = args
            .get("safe_area")
            .map(|v| Rect::parse(v, false))
            .transpose()?
            .unwrap_or(Rect([0.05, 0.05, 0.95, 0.95]));
        let regions = read_regions(args)?;
        let contrasts = read_contrasts(args)?;
        let hierarchy = read_hierarchy(args, &regions)?;
        let is_png = Path::new(name)
            .extension()
            .and_then(|e| e.to_str())
            .is_some_and(|e| e.eq_ignore_ascii_case("png"));
        let (frames, dims, requested) = if is_png {
            if args.get("start_ms").is_some() || args.get("frame_count").is_some() {
                return Err("PNG does not accept a video window".into());
            }
            let p = self.safe_path(name, false, &["png"], PNG_BYTES)?;
            let (f, size) = parse_png(&p, safe)?;
            (vec![f], size, 1)
        } else {
            let p = self.path(name, false)?;
            let start = if args.get("start_ms").is_some() {
                integer(args, "start_ms", 0, 600000)?
            } else {
                0
            };
            let count = if args.get("frame_count").is_some() {
                integer(args, "frame_count", 1, MAX_FRAMES)?
            } else {
                60
            };
            let (f, size) = decode_video(&p, start, count)?;
            (f, size, count)
        };
        let fg = frames.iter().map(|f| segment(f, safe)).collect::<Vec<_>>();
        Ok(text(
            json!({"scope":"deterministic visual quality evidence; no holistic taste or premium score","source_dimensions_reported":dims,"analysis_grid":[GRID,GRID],"decoded_frame_count":frames.len(),"requested_frame_count":requested,"coverage_complete_for_requested_count":frames.len()as u64==requested,"source_pts_first":stamp(&frames[0],0),"source_pts_last":stamp(frames.last().unwrap(),frames.len()-1),"safe_area":safe.0,
         "declared_geometry":geometry(&regions,&hierarchy,safe),"automatic_foreground_geometry":auto_geometry(&frames,&fg),"sampled_contrast":contrast_checks(&frames,&contrasts),"temporal":temporal(&frames,&fg),
         "abstentions":["Subjective taste, narrative coherence, anatomy, expression, realistic physics and source intent require reviewed semantic/visual evidence.","No OCR or automatic text content/legibility claims; declared geometry and sampled color contrast only.","No photosensitivity compliance guarantee. Absence of candidates within this bounded window does not certify design quality.","Normalized 256x256 raster may miss fine details; PNG nearest sampling, video area resampling; exact source PTS for video. Full native frame inspection remains necessary for confirmation."]}),
        ))
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    fn solid(c: [u8; 3]) -> Frame {
        Frame {
            rgb: c.repeat(N),
            alpha: None,
            stamp: None,
            native_edge: None,
        }
    }
    fn rect_frame(x: usize, y: usize, w: usize, h: usize) -> Frame {
        let mut f = solid([20, 20, 20]);
        for yy in y..y + h {
            for xx in x..x + w {
                f.rgb[(yy * GRID + xx) * 3..(yy * GRID + xx) * 3 + 3]
                    .copy_from_slice(&[200, 200, 200]);
            }
        }
        f
    }
    #[test]
    fn rect_and_collision() {
        let a = Region {
            id: "a".into(),
            role: "text".into(),
            rect: Rect([-0.01, 0.1, 0.4, 0.4]),
            safe: true,
            exclusive: true,
        };
        let b = Region {
            id: "b".into(),
            role: "overlay".into(),
            rect: Rect([0.2, 0.1, 0.9, 0.8]),
            safe: true,
            exclusive: true,
        };
        let h = Hierarchy {
            primary: "a".into(),
            secondary: "b".into(),
            min: 1.,
        };
        let v = geometry(&[a, b], &[h], Rect([0.05, 0.05, 0.95, 0.95]));
        let kinds = v["findings"]
            .as_array()
            .unwrap()
            .iter()
            .map(|x| x["kind"].as_str().unwrap())
            .collect::<Vec<_>>();
        assert!(
            kinds.contains(&"declared_region_clipped")
                && kinds.contains(&"declared_exclusive_overlap")
                && kinds.contains(&"declared_hierarchy_area_rule_not_met")
        );
    }
    #[test]
    fn alpha_and_flat_background() {
        let f = rect_frame(0, 40, 40, 40);
        let s = segment(&f, Rect([0.05, 0.05, 0.95, 0.95])).unwrap();
        assert_eq!(s.pixels, 1600);
        assert!(s.edge >= 40 && s.outside > 0);
        let f = rect_frame(50, 50, 40, 40);
        let s = segment(&f, Rect([0.05, 0.05, 0.95, 0.95])).unwrap();
        assert_eq!(s.outside, 0);
        assert_eq!(s.edge, 0);
    }
    #[test]
    fn luminance_and_nonuniform_abstain() {
        assert!((ratio([255; 3], [0; 3]) - 21.).abs() < 1e-8);
        let mut f = solid([0; 3]);
        f.alpha = Some(vec![0; N]);
        assert!(sample_color(&f, [0.5, 0.5]).is_none());
    }
    #[test]
    fn flash_and_duplicate() {
        let mut f = vec![solid([0; 3]), solid([255; 3]), solid([0; 3]), solid([0; 3])];
        for (i, x) in f.iter_mut().enumerate() {
            x.stamp = Some(Stamp {
                ticks: Some(i as i64),
                base: Some([1, 60]),
                seconds: i as f64 / 60.,
            });
        }
        let fg = vec![None; f.len()];
        let v = temporal(&f, &fg);
        assert_eq!(v["broad_flash_candidates"], 1);
        assert_eq!(v["exact_duplicate_adjacent_transitions"], 1);
    }
    #[test]
    fn repeated_small_jitter_is_candidate() {
        let mut f = (0..8)
            .map(|i| rect_frame(80 + (i % 2) * 4, 80, 40, 40))
            .collect::<Vec<_>>();
        for (i, x) in f.iter_mut().enumerate() {
            x.stamp = Some(Stamp {
                ticks: Some(i as i64),
                base: Some([1, 60]),
                seconds: i as f64 / 60.,
            });
        }
        let fg = f.iter().map(|x| segment(x, CANVAS)).collect::<Vec<_>>();
        assert!(
            temporal(&f, &fg)["short_cycle_centroid_jitter_runs"]
                .as_u64()
                .unwrap()
                > 0
        );
    }
}
