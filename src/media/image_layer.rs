//! Bounded local transparent PNG cutouts. Decode once; share immutable RGBA pixels.
use super::{Engine, Layer, R, bounded, string};
use png::{BitDepth, ColorType, Decoder, Limits, Transformations};
use serde_json::{Value, json};
use std::collections::HashMap;
use std::fs::File;
use std::io::Cursor;
use std::path::PathBuf;
use std::sync::Arc;

const MAX_FILE: usize = 8 * 1024 * 1024;
const MAX_EDGE: u32 = 4096;
const MAX_SOURCE_PIXELS: u64 = 4_194_304;
const MAX_PLAN_SOURCE_PIXELS: u64 = 8_388_608;
const MAX_IMAGE_LAYERS: usize = 8;
const MAX_IMAGE_RASTER: f64 = 160_000_000.0;

#[derive(Clone, Copy)]
enum Fit {
    Contain,
    Cover,
}

pub(super) struct Asset {
    pub(super) width: usize,
    pub(super) height: usize,
    pub(super) rgba: Box<[u8]>,
}

#[derive(Clone)]
pub(super) struct ImageLayer {
    source: String,
    fit: Fit,
    asset: Option<Arc<Asset>>,
}

impl ImageLayer {
    pub(super) fn parse(v: &Value) -> R<Self> {
        let fit = match string(v, "fit")? {
            "contain" => Fit::Contain,
            "cover" => Fit::Cover,
            _ => return Err("image fit must be contain or cover".into()),
        };
        Ok(Self {
            source: string(v, "image_path")?.to_owned(),
            fit,
            asset: None,
        })
    }

    /// The untransformed parent box is the aspect-fit/crop viewport and rotation pivot.
    pub(super) fn composite(
        &self,
        rgb: &mut [u8],
        canvas: [usize; 2],
        center: [f64; 2],
        size: [f64; 2],
        scale: f64,
        sin_cos: [f64; 2],
        opacity: f64,
        clip: Option<[usize; 4]>,
    ) {
        let Some(asset) = self.asset.as_ref() else {
            return;
        };
        let [cw, ch] = canvas;
        let [cx, cy] = center;
        let [w, h] = size;
        let [sin, cos] = sin_cos;
        let iw = asset.width as f64;
        let ih = asset.height as f64;
        let ratio = match self.fit {
            Fit::Contain => (w / iw).min(h / ih),
            Fit::Cover => (w / iw).max(h / ih),
        };
        // For contain, the unused area is transparent. For cover, crop at the
        // declared parent box; there is never an implicit stretch.
        let half_w = (iw * ratio).min(w) / 2.0;
        let half_h = (ih * ratio).min(h) / 2.0;
        let hx = scale * (cos.abs() * half_w + sin.abs() * half_h);
        let hy = scale * (sin.abs() * half_w + cos.abs() * half_h);
        let [left, top, right, bottom] = clip.unwrap_or([0, 0, cw, ch]);
        let min_x = ((cx - hx - 1.0).floor().clamp(0.0, cw as f64) as usize).max(left);
        let max_x = ((cx + hx + 1.0).ceil().clamp(0.0, cw as f64) as usize).min(right);
        let min_y = ((cy - hy - 1.0).floor().clamp(0.0, ch as f64) as usize).max(top);
        let max_y = ((cy + hy + 1.0).ceil().clamp(0.0, ch as f64) as usize).min(bottom);
        let inv_scale = 1.0 / scale;
        let inv_ratio = 1.0 / ratio;
        for yy in min_y..max_y {
            for xx in min_x..max_x {
                // Inverse mapping: destination pixel centers -> rotated/scaled
                // local viewport -> image pixel centers.
                let px = xx as f64 + 0.5 - cx;
                let py = yy as f64 + 0.5 - cy;
                let lx = (cos * px + sin * py) * inv_scale;
                let ly = (-sin * px + cos * py) * inv_scale;
                let edge = (half_w - lx.abs()).min(half_h - ly.abs());
                let coverage = (0.5 + edge * scale).clamp(0.0, 1.0) * opacity;
                if coverage <= 0.0 {
                    continue;
                }
                let sx = lx * inv_ratio + iw / 2.0 - 0.5;
                let sy = ly * inv_ratio + ih / 2.0 - 0.5;
                let (premult, a) = sample_premult(asset, sx, sy);
                if a <= 0.0 {
                    continue;
                }
                let opacity = coverage as f32;
                let effective_alpha = a * opacity;
                let off = (yy * cw + xx) * 3;
                for k in 0..3 {
                    rgb[off + k] = (rgb[off + k] as f32 * (1.0 - effective_alpha)
                        + premult[k] * opacity)
                        .round()
                        .clamp(0.0, 255.0) as u8;
                }
            }
        }
    }
}

/// Bilinear sampling in premultiplied component space prevents transparent RGB
/// fringes when a cutout is resized/rotated. Input/output components are sRGB-
/// assumed bytes (not linear-light); ICC/gamma transforms are intentionally absent.
fn sample_premult(asset: &Asset, x: f64, y: f64) -> ([f32; 3], f32) {
    // At the viewport edge, clamp the image sample; coverage antialiases the
    // geometric boundary separately. Never let off-image coordinates wrap.
    let x = x.clamp(0.0, (asset.width - 1) as f64);
    let y = y.clamp(0.0, (asset.height - 1) as f64);
    let x0 = x.floor() as usize;
    let y0 = y.floor() as usize;
    let x1 = (x0 + 1).min(asset.width - 1);
    let y1 = (y0 + 1).min(asset.height - 1);
    let fx = (x - x0 as f64) as f32;
    let fy = (y - y0 as f64) as f32;
    let mut p = [0.0; 3];
    let mut a = 0.0;
    for (x, y, weight) in [
        (x0, y0, (1.0 - fx) * (1.0 - fy)),
        (x1, y0, fx * (1.0 - fy)),
        (x0, y1, (1.0 - fx) * fy),
        (x1, y1, fx * fy),
    ] {
        let off = (y * asset.width + x) * 4;
        let aw = asset.rgba[off + 3] as f32 * (1.0 / 255.0) * weight;
        a += aw;
        for k in 0..3 {
            p[k] += asset.rgba[off + k] as f32 * aw;
        }
    }
    (p, a.clamp(0.0, 1.0))
}

/// Keep existing shape schema intact, including future shape-only fields.
/// Add a disjoint image variant using only the shared tween parameters.
pub(super) fn extend_schema(item: &mut Value) {
    let shape = item.clone();
    let mut common = serde_json::Map::new();
    for key in [
        "width",
        "height",
        "x0",
        "y0",
        "x1",
        "y1",
        "start_ms",
        "end_ms",
        "easing",
        "bezier",
        "opacity_from",
        "opacity_to",
        "scale_from",
        "scale_to",
        "rotation_from_deg",
        "rotation_to_deg",
        "clip_rect",
        "keyframes",
    ] {
        if let Some(schema) = shape["properties"].get(key) {
            common.insert(key.to_owned(), schema.clone());
        }
    }
    common.insert("kind".into(), json!({"const":"image"}));
    common.insert(
        "image_path".into(),
        json!({"type":"string","description":"Authorized local transparent PNG, project-relative"}),
    );
    common.insert("fit".into(), json!({"enum":["contain","cover"]}));
    let mut image = json!({
        "type":"object", "additionalProperties":false,
        "required":["kind","image_path","fit","width","height"],
        "properties":common
    });
    // Preserve the exact core legacy-versus-keyframe pose constraints in
    // both branches. The shape-only fields remain forbidden on images.
    image["oneOf"] = shape["oneOf"].clone();
    let mut union = shape["properties"].as_object().cloned().unwrap_or_default();
    union.insert("kind".into(), json!({"enum":["rect","circle","image"]}));
    for (key, value) in image["properties"].as_object().unwrap() {
        if key != "kind" {
            union.insert(key.clone(), value.clone());
        }
    }
    *item = json!({"type":"object","properties":union,"additionalProperties":false,
                  "required":["kind","width","height"],
                  "oneOf":[shape,image]});
}

/// Run after Plan::parse and before any rendering or returning validation success.
pub(super) fn prepare_images(
    engine: &Engine,
    layers: &mut [Layer],
    canvas_width: u64,
    canvas_height: u64,
    frames: u64,
) -> R<()> {
    let n = layers.iter().filter(|l| l.kind == "image").count();
    if n > MAX_IMAGE_LAYERS {
        return Err("at most 8 image layers permitted".into());
    }
    let area: f64 = layers
        .iter()
        .filter(|l| l.kind == "image")
        .map(|l| {
            let (s, rotated) = l.max_scale_rot();
            // Bound loop overscan too, not just continuous image geometry.
            let (bw, bh) = if !rotated {
                (l.w * s + 4.0, l.h * s + 4.0)
            } else {
                let d = l.w.hypot(l.h) * s + 4.0;
                (d, d)
            };
            let (cw, ch) = l
                .clip
                .map_or((canvas_width as f64, canvas_height as f64), |c| {
                    ((c.right - c.x) as f64, (c.bottom - c.y) as f64)
                });
            bw.min(cw) * bh.min(ch)
        })
        .sum();
    if area * frames as f64 > MAX_IMAGE_RASTER {
        return Err("plan exceeds image raster budget".into());
    }
    let mut cache: HashMap<PathBuf, Arc<Asset>> = HashMap::new();
    let mut remaining = MAX_PLAN_SOURCE_PIXELS;
    for l in layers {
        if let Some(img) = &mut l.image {
            let path = engine.safe_path(&img.source, false, &["png"], MAX_FILE as u64)?;
            // Reject reuse by different messages pointing at names beyond root;
            // this is the same local-path policy as fonts and existing videos.
            if let Some(asset) = cache.get(&path) {
                img.asset = Some(asset.clone());
                continue;
            }
            let file = File::open(&path).map_err(|_| "image unavailable")?;
            if !file
                .metadata()
                .map_err(|_| "image metadata unavailable")?
                .is_file()
            {
                return Err("image must be a regular file".into());
            }
            let bytes = bounded(file, MAX_FILE)?;
            let asset = Arc::new(decode(&bytes, remaining)?);
            remaining -= (asset.width * asset.height) as u64;
            cache.insert(path, asset.clone());
            img.asset = Some(asset);
        }
    }
    Ok(())
}

fn inspect_container(bytes: &[u8]) -> R<()> {
    if bytes.len() < 45 || &bytes[..8] != b"\x89PNG\r\n\x1a\n" || &bytes[8..16] != b"\0\0\0\rIHDR" {
        return Err("PNG header required".into());
    }
    let mut i = 8;
    let mut chunks = 0;
    let mut idat = false;
    while i + 12 <= bytes.len() {
        chunks += 1;
        if chunks > 4096 {
            return Err("PNG exceeds chunk count limit".into());
        }
        let size = u32::from_be_bytes(bytes[i..i + 4].try_into().unwrap()) as usize;
        let kind = &bytes[i + 4..i + 8];
        let next = i
            .checked_add(12)
            .and_then(|v| v.checked_add(size))
            .filter(|&v| v <= bytes.len())
            .ok_or("invalid PNG chunk length")?;
        if matches!(kind, b"acTL" | b"fcTL" | b"fdAT") {
            return Err("animated PNG is unsupported".into());
        }
        if kind == b"IDAT" && size > 0 {
            idat = true;
        }
        if kind == b"IEND" {
            return if next == bytes.len() && size == 0 && idat {
                Ok(())
            } else {
                Err("invalid PNG end or trailing bytes".into())
            };
        }
        i = next;
    }
    Err("truncated PNG".into())
}

pub(super) fn decode(bytes: &[u8], remaining: u64) -> R<Asset> {
    inspect_container(bytes)?;
    let w = u32::from_be_bytes(bytes[16..20].try_into().unwrap());
    let h = u32::from_be_bytes(bytes[20..24].try_into().unwrap());
    let n = u64::from(w) * u64::from(h);
    if w == 0 || h == 0 || w > MAX_EDGE || h > MAX_EDGE || n > MAX_SOURCE_PIXELS || n > remaining {
        return Err("PNG exceeds decoded dimension or plan pixel budget".into());
    }
    let mut d = Decoder::new_with_limits(
        Cursor::new(bytes),
        Limits {
            bytes: 32 * 1024 * 1024,
        },
    );
    d.set_transformations(Transformations::EXPAND | Transformations::STRIP_16);
    d.ignore_checksums(false);
    d.set_ignore_text_chunk(true);
    d.set_ignore_iccp_chunk(true);
    let mut r = d.read_info().map_err(|_| "invalid PNG data")?;
    let (type_out, depth_out) = r.output_color_type();
    if depth_out != BitDepth::Eight
        || !matches!(type_out, ColorType::Rgba | ColorType::GrayscaleAlpha)
    {
        return Err("transparent PNG with alpha required".into());
    }
    let size = r
        .output_buffer_size()
        .filter(|&v| v <= n as usize * 4)
        .ok_or("PNG decoded output exceeds pixel budget")?;
    let mut buf = vec![0u8; size];
    let out = r
        .next_frame(&mut buf)
        .map_err(|_| "PNG pixel decode failed")?;
    r.finish().map_err(|_| "PNG integrity check failed")?;
    let channels = if out.color_type == ColorType::Rgba {
        4
    } else {
        2
    };
    if out.width != w
        || out.height != h
        || out.bit_depth != BitDepth::Eight
        || out.color_type != type_out
        || out.buffer_size() != n as usize * channels
    {
        return Err("PNG decoded output does not match expected RGBA dimensions".into());
    }
    let rgba = if channels == 4 {
        buf.truncate(out.buffer_size());
        buf
    } else {
        let mut data = Vec::with_capacity(n as usize * 4);
        for p in buf[..out.buffer_size()].chunks_exact(2) {
            data.extend_from_slice(&[p[0], p[0], p[0], p[1]]);
        }
        data
    };
    if !rgba.chunks_exact(4).any(|p| p[3] < 255) {
        return Err("PNG contains no transparent pixels".into());
    }
    if !rgba.chunks_exact(4).any(|p| p[3] > 0) {
        return Err("PNG contains no visible pixels".into());
    }
    Ok(Asset {
        width: w as usize,
        height: h as usize,
        rgba: rgba.into_boxed_slice(),
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn hidden_rgb_does_not_bleed() {
        let asset = Asset {
            width: 2,
            height: 1,
            rgba: vec![0, 255, 0, 0, 255, 0, 0, 255].into_boxed_slice(),
        };
        let (p, a) = sample_premult(&asset, 0.5, 0.0);
        assert!(p[1] == 0.0 && (p[0] - 127.5).abs() < 0.01 && (a - 0.5).abs() < 0.001);
    }
    #[test]
    fn compositing_respects_transparency_and_layer_opacity() {
        let layer = ImageLayer {
            source: String::new(),
            fit: Fit::Contain,
            asset: Some(Arc::new(Asset {
                width: 2,
                height: 1,
                rgba: vec![0, 255, 0, 0, 255, 0, 0, 128].into_boxed_slice(),
            })),
        };
        let mut rgb = vec![40u8; 6];
        layer.composite(
            &mut rgb,
            [2, 1],
            [1.0, 0.5],
            [2.0, 1.0],
            1.0,
            [0.0, 1.0],
            0.5,
            None,
        );
        assert_eq!(&rgb[..3], &[40, 40, 40]);
        assert_eq!(&rgb[3..], &[94, 30, 30]);
    }
}
