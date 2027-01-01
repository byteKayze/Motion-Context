//! Hard opt-in, narrow original learned RGB two-object image/video events.
//! Source pixels are decoded through Engine bounds; no generic semantics,
//! interpolation, frame fabrication, external model, or raw user pixel export.
use super::{
    Engine, Output, R, exact_model_stamps, ffmpeg, integer, motion_selector, object, parse_num,
    probe, run, string, text,
};
use serde_json::{Value, json};
use std::time::Duration;
#[path = "object_vision_model/mod.rs"]
mod model;
const SHA: &str = "98bf936944e40f7b69875cf867a54390b2bc53d5b615b3ea993305d6fbba96dc";
const WINDOW_MS: u64 = 1500;
const FRAME_BYTES: usize = 64 * 48 * 3;
const CAVEAT: &str = "Original synthetic-trained narrow color-coded two-disk object-state model only. No natural/general scene semantics, causal or physical contact proof. Model coordinates are 64x48 normalized decoded RGB pixels; human review required.";
fn scope(args: &Value) -> R<&str> {
    let s = string(args, "scope")?;
    if s != model::SUPPORTED_SCOPE {
        return Err("scope must explicitly be color_coded_objects".into());
    }
    Ok(s)
}
struct Candidates {
    data: Vec<u8>,
    pts: Vec<i64>,
    timeline: Vec<Value>,
    cap: usize,
    area: u64,
    complete: bool,
    single_frame: bool,
}
fn decode(engine: &Engine, args: &Value, time_key: &str, single_frame: bool) -> R<Candidates> {
    let path = engine.path(string(args, "path")?, false)?;
    let meta = probe(&path)?;
    let start = integer(args, time_key, 0, 600000)?;
    if start as f64 / 1000. >= parse_num(&meta["duration_s"]).ok_or("duration unavailable")? {
        return Err("start outside video".into());
    }
    let w = meta["video"]["width"]
        .as_u64()
        .ok_or("source width unavailable")?;
    let h = meta["video"]["height"]
        .as_u64()
        .ok_or("source height unavailable")?;
    let (window_cap, area) = motion_selector::candidate_cap(w, h)?;
    let cap = if single_frame { 1 } else { window_cap };
    if window_cap == 0 {
        return Err("candidate pixel budget too small".into());
    }
    let mut c = ffmpeg("info");
    c.args(["-copyts", "-ss", &format!("{:.3}", start as f64 / 1000.)]);
    // Single-image inference needs only the first actual frame. A temporal
    // window cap or a long gap before the next frame is not an image failure.
    if !single_frame {
        c.args(["-t", "1.5"]);
    }
    c.args(["-threads", "1", "-i"]).arg(path);
    // Bound the filter graph itself before recording frame ordinals. Older
    // FFmpeg can feed more frames into showinfo than the output -frames limit
    // ultimately emits. trim does not change timestamps or synthesize frames.
    let vf = if single_frame {
        "trim=end_frame=1,showinfo=checksum=0,scale=64:48:flags=bicubic,setsar=1,format=rgb24"
    } else {
        "showinfo=checksum=0,scale=64:48:flags=bicubic,setsar=1,format=rgb24"
    };
    c.args([
        "-map",
        "0:v:0",
        "-an",
        "-sn",
        "-dn",
        "-frames:v",
        &cap.to_string(),
        "-vf",
        vf,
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
    let (data, log) = run(c, cap * FRAME_BYTES, 1024 * 1024, Duration::from_secs(30))?;
    if data.len() % FRAME_BYTES != 0 || data.len() > cap * FRAME_BYTES {
        return Err("invalid object-model candidate RGB bytes".into());
    }
    let count = data.len() / FRAME_BYTES;
    // Full *temporal* cap is conservatively incomplete. One frame is the
    // complete result for a single-image request, not a truncated video window.
    if !single_frame && count == cap {
        return Ok(Candidates {
            data,
            pts: vec![],
            timeline: vec![],
            cap,
            area,
            complete: false,
            single_frame,
        });
    }
    let stamps = exact_model_stamps(&log, count, area)?;
    let mut pts = Vec::with_capacity(count);
    for s in &stamps {
        let ticks = i128::from(s.ticks.ok_or("source PTS ticks unavailable")?);
        let [n, d] = s.base.ok_or("source time base unavailable")?;
        let a = ticks
            .checked_mul(i128::from(n))
            .and_then(|v| v.checked_mul(1_000_000))
            .ok_or("PTS overflow")?;
        let den = i128::from(d);
        let rounded = if a < 0 {
            a.checked_sub(den / 2)
        } else {
            a.checked_add(den / 2)
        }
        .ok_or("PTS rounding overflow")?
            / den;
        pts.push(i64::try_from(rounded).map_err(|_| "PTS microseconds overflow")?);
    }
    if pts.windows(2).any(|p| p[0] > p[1]) {
        return Err("decreasing candidate source PTS".into());
    }
    let timeline=stamps.iter().zip(&pts).enumerate().map(|(i,(s,u))|json!({"candidate_index":i,"pts_ticks":s.ticks,"source_time_base":s.base,"seconds":s.seconds,"pts_us":u})).collect();
    Ok(Candidates {
        data,
        pts,
        timeline,
        cap,
        area,
        complete: true,
        single_frame,
    })
}
/// Select each actual source frame nearest a first-frame anchored 1/12s grid.
/// Ties choose earliest existing index. Duplicate/non-increasing selection is
/// a conservative abstention, never a repeated or interpolated source frame.
fn nearest(pts: &[i64]) -> R<Option<[usize; 12]>> {
    if pts.len() < 12 {
        return Ok(None);
    }
    if pts.windows(2).any(|p| p[0] > p[1]) {
        return Err("decreasing source PTS".into());
    }
    let mut idx = [0usize; 12];
    let anchor = i128::from(pts[0]);
    for k in 1..12 {
        let target = anchor + (k as i128 * 1_000_000 + 6) / 12;
        let j = (0..pts.len())
            .min_by_key(|&j| ((i128::from(pts[j]) - target).unsigned_abs(), j))
            .ok_or("empty candidates")?;
        if j <= idx[k - 1] || pts[j] <= pts[idx[k - 1]] {
            return Ok(None);
        }
        idx[k] = j;
    }
    Ok(Some(idx))
}
fn base(c: &Candidates, kind: &str) -> Value {
    json!({"model":"Own Vision Events RGB v3","trained_parameters":16944,"weights_sha256":SHA,
 "scope":model::SUPPORTED_SCOPE,"task":kind,"review_required":true,"trust":model::TRUST,
 "input_format":"RGB24 normalized 64x48","decoded_frames":c.data.len()/FRAME_BYTES,
 "candidate_frame_cap":c.cap,"candidate_window_ms":if c.single_frame { Value::Null } else { json!(WINDOW_MS) },"candidate_window_complete":c.complete,
 "candidate_window_mode":if c.single_frame { "first_frame_search" } else { "bounded_temporal_window" },
 "candidate_source_pixel_budget":motion_selector::SOURCE_PIXEL_BUDGET,"candidate_source_frame_pixels":c.area,
 "candidate_timeline":c.timeline,"source_timeline":[],"selected_frames":0,"caution":CAVEAT})
}
pub(super) fn video(engine: &Engine, args: &Value) -> R<Vec<Output>> {
    object(args, &["path", "start_ms", "scope"])?;
    let s = scope(args)?;
    let c = decode(engine, args, "start_ms", false)?;
    let mut out = base(&c, "ordered_object_event");
    out["labels"] = json!(model::EVTL);
    out["label"] = json!("unknown_mixed");
    out["abstained"] = json!(true);
    out["frame_selection"] = json!(
        "first actual frame anchor; nearest actual PTS to each of 12 targets at 1/12s, earliest index tie, strict increasing unique source frames, no interpolation"
    );
    if !c.complete {
        out["reason"] = json!("candidate_frame_cap_reached");
        return Ok(text(out));
    }
    if c.pts.len() < 12 {
        out["reason"] = json!("fewer_than_twelve_candidate_frames");
        return Ok(text(out));
    }
    let Some(idx) = nearest(&c.pts)? else {
        out["reason"] = json!("no_unique_nearest_pts_schedule");
        return Ok(text(out));
    };
    let p = idx.map(|i| c.pts[i]);
    let mut rgb = Vec::with_capacity(model::RGB_CLIP_BYTES);
    for i in idx {
        rgb.extend_from_slice(&c.data[i * FRAME_BYTES..(i + 1) * FRAME_BYTES]);
    }
    out["selected_frames"] = json!(12);
    out["source_timeline"] = json!(idx.iter().map(|&i| &c.timeline[i]).collect::<Vec<_>>());
    match model::predict_timed_rgb12(s, &rgb, &p)? {
        model::TimedEventPrediction::InRange(q) => {
            out["label"] = json!(q.label);
            out["scores"] = json!(q.scores);
            out["abstained"] = json!(q.abstained);
            out["scope"] = json!(q.scope);
            out["review_required"] = json!(q.review_required);
            out["trust"] = json!(q.trust);
        }
        model::TimedEventPrediction::CadenceAbstention {
            scope,
            label,
            reason,
            review_required,
            trust,
        } => {
            out["scope"] = json!(scope);
            out["label"] = json!(label);
            out["reason"] = json!(reason);
            out["review_required"] = json!(review_required);
            out["trust"] = json!(trust);
        }
    }
    Ok(text(out))
}
pub(super) fn frame(engine: &Engine, args: &Value) -> R<Vec<Output>> {
    object(args, &["path", "time_ms", "scope"])?;
    let s = scope(args)?;
    let c = decode(engine, args, "time_ms", true)?;
    let mut out = base(&c, "single_object_state");
    out["labels"] = json!(model::IMGL);
    out["label"] = json!("ambiguous");
    if !c.complete {
        out["reason"] = json!("candidate_frame_cap_reached");
        return Ok(text(out));
    }
    if c.pts.is_empty() {
        out["reason"] = json!("no_actual_frame");
        return Ok(text(out));
    }
    let q = model::predict_image_rgb(s, &c.data[..FRAME_BYTES])?;
    out["selected_frames"] = json!(1);
    out["source_timeline"] = json!([c.timeline[0]]);
    out["label"] = json!(q.label);
    out["scores"] = json!(q.scores);
    out["scope"] = json!(q.scope);
    out["review_required"] = json!(q.review_required);
    out["trust"] = json!(q.trust);
    out["objects"]=json!(q.objects.iter().map(|o|json!({"identity":o.identity,"visible_pixels":o.visible_pixels,"centroid_model_px":o.centroid_model_px})).collect::<Vec<_>>());
    Ok(text(out))
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn nearest_cfr_24_36() {
        for fps in [24, 36] {
            let pts = (0..fps)
                .map(|k| (i64::from(k) * 1_000_000 + i64::from(fps) / 2) / i64::from(fps))
                .collect::<Vec<_>>();
            let i = nearest(&pts).unwrap().unwrap();
            assert_eq!(
                i,
                (0..12)
                    .map(|k| k * fps as usize / 12)
                    .collect::<Vec<_>>()
                    .try_into()
                    .unwrap_or([0; 12])
            );
        }
    }
    #[test]
    fn nearest_low_rate_and_tie() {
        let pts = (0..10).map(|k| k * 200_000).collect::<Vec<_>>();
        assert_eq!(nearest(&pts), Ok(None));
        let pts = (0..30).map(|k| k * 83_333).collect::<Vec<_>>();
        assert_eq!(
            nearest(&pts).unwrap().unwrap(),
            [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11]
        );
        assert!(nearest(&[1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]).is_err());
    }
}
