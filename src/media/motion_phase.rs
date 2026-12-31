//! Deterministic threshold-defined luma phases. No semantic labels or motion vectors.
//! Uses the exact scan_timeline decoded samples; no additional media decode or time grid.
use super::{R, Stamp, numeric, object};
use serde_json::{Value, json};

const SIDE: usize = 160;
const N: usize = SIDE * SIDE;
#[derive(Clone, Copy)]
pub(super) struct Settings {
    threshold: f64,
    return_threshold: f64,
    pub(super) rgb: bool,
}

pub(super) fn schema() -> Value {
    json!({
        "type":"object","additionalProperties":false,"required":["threshold","return_threshold"],
        "description":"Optional native temporal luma phase report. Per-adjacent-frame normalized mean absolute luma delta ≥ threshold defines active edges; return_threshold must be strictly lower. Exact source PTS required. No semantic motion/cut/flash/duplicate classification.",
        "properties":{
            "threshold":{"type":"number","minimum":0.000001,"maximum":1},
            "return_threshold":{"type":"number","minimum":0,"maximum":1},
            "rgb":{"type":"boolean","description":"Optional default false; add same-PTS independent 160×160 RGB24 change evidence. No semantic color-only label."}
        }
    })
}

pub(super) fn parse(v: &Value) -> R<Settings> {
    object(v, &["threshold", "return_threshold", "rgb"])?;
    let rgb = match v.get("rgb") {
        Some(v) => v.as_bool().ok_or("phases.rgb must be a boolean")?,
        None => false,
    };
    let threshold = numeric(v, "threshold", 0.000001, 1.0)?;
    let return_threshold = numeric(v, "return_threshold", 0.0, 1.0)?;
    if return_threshold >= threshold {
        return Err("phases.return_threshold must be strictly lower than threshold".into());
    }
    Ok(Settings {
        threshold,
        return_threshold,
        rgb,
    })
}

/// Bind the first emitted frames to sequential showinfo frame indices and exact ticks.
/// Decoder lookahead beyond the requested output is allowed, but a missing prefix row,
/// unexpected filter reset, or disagreement with the public per-frame stamps is not.
pub(super) fn validate_decoder_binding(log: &[u8], stamps: &[Stamp], count: usize) -> R<()> {
    let log = String::from_utf8_lossy(log);
    let mut seen = 0usize;
    let mut base = None;
    for line in log.lines() {
        let line = line.trim_start();
        if !line.starts_with("[Parsed_showinfo_") {
            continue;
        }
        let Some((_, tail)) = line.split_once("] ") else {
            continue;
        };
        let tail = tail.trim_start();
        if let Some(config) = tail.strip_prefix("config in time_base:") {
            base = config
                .trim_start()
                .split([',', ' '])
                .next()
                .and_then(|v| v.split_once('/'))
                .and_then(|(a, b)| Some([a.parse::<i64>().ok()?, b.parse::<i64>().ok()?]))
                .filter(|[a, b]| *a > 0 && *b > 0);
        }
        if let Some(rest) = tail.strip_prefix("n:") {
            let index = rest
                .split_whitespace()
                .next()
                .and_then(|i| i.parse::<usize>().ok());
            let tick = rest
                .split_once(" pts:")
                .and_then(|(_, v)| v.split_whitespace().next())
                .and_then(|v| v.parse::<i64>().ok());
            let expected = stamps
                .get(seen)
                .ok_or("phase decoder frame index mismatch")?;
            if index != Some(seen)
                || tick.is_none()
                || tick != expected.ticks
                || base.is_none()
                || base != expected.base
            {
                return Err(
                    "could not bind exact phase decoder frame index/ticks/time base".into(),
                );
            }
            seen += 1;
            if seen == count {
                return Ok(());
            }
        }
    }
    Err("phase decoder log has insufficient exact frame rows".into())
}

#[derive(Clone, Copy)]
struct Region([usize; 4]);
impl Region {
    fn denominator(self) -> u64 {
        let [x0, y0, x1, y1] = self.0;
        ((x1 - x0) * (y1 - y0) * 255) as u64
    }
    fn diff(self, a: &[u8], b: &[u8]) -> u64 {
        let [x0, y0, x1, y1] = self.0;
        (y0..y1)
            .map(|y| {
                let start = y * SIDE + x0;
                let end = y * SIDE + x1;
                a[start..end]
                    .iter()
                    .zip(&b[start..end])
                    .map(|(a, b)| a.abs_diff(*b) as u64)
                    .sum::<u64>()
            })
            .sum()
    }
}

// Nearest-rank empirical percentiles by sorted observation count, not time weighted.
fn percentile(sorted: &[u64], pct: usize) -> Option<u64> {
    (!sorted.is_empty()).then(|| sorted[(sorted.len() * pct).div_ceil(100).max(1) - 1])
}
fn exact_tick_stats(sorted: &[u64]) -> Value {
    json!({"min":sorted.first().copied(),"p25":percentile(sorted,25),"p50":percentile(sorted,50),"p95":percentile(sorted,95),"max":sorted.last().copied()})
}
pub(super) fn stats(sorted: &[u64], scale: f64) -> Value {
    let value = |x: Option<u64>| x.map(|n| n as f64 * scale);
    json!({"min":value(sorted.first().copied()),"p25":value(percentile(sorted,25)),"p50":value(percentile(sorted,50)),"p95":value(percentile(sorted,95)),"max":value(sorted.last().copied())})
}
struct Timeline {
    ticks: Vec<i64>,
    gaps: Vec<u64>,
    base: [i64; 2],
}
impl Timeline {
    fn from_stamps(stamps: &[Stamp], count: usize) -> R<Self> {
        let stamps = stamps
            .get(..count)
            .filter(|s| !s.is_empty())
            .ok_or("phase report missing source PTS")?;
        let base = stamps[0]
            .base
            .filter(|[n, d]| *n > 0 && *d > 0)
            .ok_or("phase report requires exact source time base")?;
        let mut ticks = Vec::with_capacity(count);
        let mut gaps = Vec::with_capacity(count.saturating_sub(1));
        for s in stamps {
            if s.base != Some(base) {
                return Err("phase report requires stable source time base".into());
            }
            let t = s.ticks.ok_or("phase report requires exact source ticks")?;
            if let Some(prev) = ticks.last() {
                let gap = t
                    .checked_sub(*prev)
                    .filter(|n| *n > 0)
                    .ok_or("phase report requires strictly increasing source PTS")?;
                gaps.push(gap as u64);
            }
            ticks.push(t);
        }
        // Every reported sub-span is within this safely representable total span.
        ticks
            .last()
            .unwrap()
            .checked_sub(ticks[0])
            .ok_or("phase PTS span overflow")?;
        Ok(Self { ticks, gaps, base })
    }
    fn seconds_per_tick(&self) -> f64 {
        self.base[0] as f64 / self.base[1] as f64
    }
    fn span(&self, from: usize, to: usize) -> i64 {
        self.ticks[to] - self.ticks[from]
    }
    fn span_json(&self, from: usize, to: usize) -> Value {
        let span = self.span(from, to);
        json!({"from_frame_index":from,"to_frame_index":to,"from_pts_ticks":self.ticks[from],"to_pts_ticks":self.ticks[to],"pts_span_ticks":span,"pts_span_seconds":span as f64*self.seconds_per_tick()})
    }
    fn summary(&self) -> Value {
        let mut gaps = self.gaps.clone();
        gaps.sort_unstable();
        let last = self.ticks.len() - 1;
        let span = self.span(0, last);
        json!({"source_time_base":self.base,"first_pts_ticks":self.ticks[0],"last_pts_ticks":self.ticks[last],"first_pts_seconds":self.ticks[0] as f64*self.seconds_per_tick(),"last_pts_seconds":self.ticks[last] as f64*self.seconds_per_tick(),"first_to_last_pts_span_ticks":span,"first_to_last_pts_span_seconds":span as f64*self.seconds_per_tick(),"observed_adjacent_intervals":gaps.len(),"adjacent_interval_tick_stats":exact_tick_stats(&gaps),"adjacent_interval_seconds_stats":stats(&gaps,self.seconds_per_tick()),"all_adjacent_intervals_same_ticks":gaps.first().map(|n|gaps.last()==Some(n)),"observed_intervals_per_second":if span>0{Some(gaps.len() as f64/(span as f64*self.seconds_per_tick()))}else{None},"note":"Observed first-to-last PTS only; not full frame display duration or stream FPS. Quantized CFR timestamps may alternate tick intervals."})
    }
}

#[derive(Clone, Copy)]
struct Run {
    active: bool,
    from: usize,
    to: usize,
}

fn report_region(samples: &[&[u8]], region: Region, t: &Timeline, s: Settings) -> Value {
    let den = region.denominator();
    let normalized = |d: u64| d as f64 / den as f64;
    let d: Vec<u64> = samples
        .windows(2)
        .map(|w| region.diff(w[0], w[1]))
        .collect();
    let active: Vec<bool> = d.iter().map(|&x| normalized(x) >= s.threshold).collect();
    let runs = {
        // Edge e connects source frame e to source frame e+1. A run's frame endpoints
        // are observations, not guessed frame display intervals. Neighbours share endpoints.
        let mut runs = Vec::<Run>::new();
        for (i, &a) in active.iter().enumerate() {
            match runs.last_mut() {
                Some(r) if r.active == a => r.to = i + 1,
                _ => runs.push(Run {
                    active: a,
                    from: i,
                    to: i + 1,
                }),
            }
        }
        runs
    };
    let mut sorted = d.clone();
    sorted.sort_unstable();
    let mut high_ticks = 0i64;
    let mut rows = Vec::new();
    for r in &runs {
        let mut in_run = d[r.from..r.to].to_vec();
        in_run.sort_unstable();
        let net = region.diff(samples[r.from], samples[r.to]);
        if r.active {
            high_ticks += t.span(r.from, r.to);
        }
        let peak = in_run.last().copied().unwrap();
        let mut row = t.span_json(r.from, r.to);
        row["kind"] = json!(if r.active {
            "active_luma_delta"
        } else {
            "below_threshold_luma_delta"
        });
        row["transition_count"] = json!(r.to - r.from);
        row["first_transition_to_frame_index"] = json!(r.from + 1);
        row["last_transition_to_frame_index"] = json!(r.to);
        row["touches_window_start"] = json!(r.from == 0);
        row["touches_window_end"] = json!(r.to == samples.len() - 1);
        row["peak_adjacent_mean_abs_luma_delta"] = json!(normalized(peak));
        row["median_adjacent_mean_abs_luma_delta"] =
            json!(normalized(percentile(&in_run, 50).unwrap()));
        row["entry_exit_mean_abs_luma_delta"] = json!(normalized(net));
        row["exit_near_entry_luma"] = json!(normalized(net) <= s.return_threshold);
        rows.push(row);
    }
    let mut singles = Vec::new();
    // Preserve each actual one-frame excursion even inside a longer high-delta run.
    for i in 1..samples.len().saturating_sub(1) {
        if !active[i - 1] || !active[i] {
            continue;
        }
        let net = region.diff(samples[i - 1], samples[i + 1]);
        if normalized(net) <= s.return_threshold {
            let mut row = t.span_json(i - 1, i + 1);
            row["middle_frame_index"] = json!(i);
            row["middle_pts_ticks"] = json!(t.ticks[i]);
            row["middle_to_next_pts_ticks"] = json!(t.span(i, i + 1));
            row["entry_exit_mean_abs_luma_delta"] = json!(normalized(net));
            singles.push(row);
        }
    }
    let mut plateau_returns = Vec::new();
    // A lower-delta plateau enclosed in two active runs may return to its entry.
    // Only check adjacent run triples, O(n), never search arbitrarily for a matching image.
    for (i, w) in runs.windows(3).enumerate() {
        if !w[0].active || w[1].active || !w[2].active {
            continue;
        }
        let net = region.diff(samples[w[0].from], samples[w[2].to]);
        if normalized(net) <= s.return_threshold {
            let mut row = t.span_json(w[0].from, w[2].to);
            row["first_active_run_index"] = json!(i);
            row["below_threshold_run_index"] = json!(i + 1);
            row["second_active_run_index"] = json!(i + 2);
            row["plateau_span"] = t.span_json(w[1].from, w[1].to);
            row["entry_exit_mean_abs_luma_delta"] = json!(normalized(net));
            plateau_returns.push(row);
        }
    }
    let count = active.iter().filter(|&&a| a).count();
    let low_ticks = t.span(0, samples.len() - 1) - high_ticks;
    json!({
        "sampling_pixel_rect":region.0,
        "mean_abs_luma_delta_denominator":den,
        "adjacent_abs_luma_diff_sums":d,
        "sum_index_note":"Array entry k is exact integer sum |Y[k+1]-Y[k]| over region; divide by denominator. Legacy per-frame scan fields are rounded to 4 decimals; classifications use unrounded ratios.",
        "delta_stats":stats(&sorted,1.0/den as f64),
        "active_transition_count":count,"below_threshold_transition_count":d.len()-count,
        "active_transition_pts_span_ticks":high_ticks,"below_threshold_transition_pts_span_ticks":low_ticks,
        "runs":rows,"single_frame_excursion_returns":singles,"bracketed_plateau_returns":plateau_returns
    })
}

pub(super) fn summarize(
    samples: &[&[u8]],
    stamps: &[Stamp],
    roi: [usize; 4],
    s: Settings,
) -> R<Value> {
    if samples.is_empty()
        || samples.len() > 360
        || samples.iter().any(|f| f.len() != N)
        || roi[0] >= roi[2]
        || roi[1] >= roi[3]
        || roi[2] > SIDE
        || roi[3] > SIDE
    {
        return Err("invalid phase report sample geometry or count".into());
    }
    let t = Timeline::from_stamps(stamps, samples.len())?;
    let global = report_region(samples, Region([0, 0, SIDE, SIDE]), &t, s);
    let local = if roi == [0, 0, SIDE, SIDE] {
        None
    } else {
        Some(report_region(samples, Region(roi), &t, s))
    };
    Ok(
        json!({"schema":1,"basis":"exact consecutive decoder PTS, normalized 160×160 gray8; no fps resampling or temporal smoothing","threshold":s.threshold,"return_threshold":s.return_threshold,"classification":"Adjacent-frame normalized mean absolute luma delta >= threshold is active; below threshold is not a proven still image. Exit near entry means normalized endpoint luma delta <= return_threshold. No transition before the first or after last observed frame is inferred.","quantiles":"Nearest-rank empirical observation quantiles, not time weighted. p25 is a descriptive lower-quartile floor, not a sensor noise estimate or automatic threshold.","timing":t.summary(),"global":global,"roi":local,"roi_same_as_global":roi==[0,0,SIDE,SIDE],"caution":"Luma differences can be lighting, object motion, or scene changes. Chroma-only or tiny motion can be invisible after downsampling. Return candidates are endpoint similarity only (may overlap); not direction, semantic cuts, exact duplicate evidence, or photosensitivity certification. Inspect the corresponding native frames and source context."}),
    )
}

#[cfg(test)]
mod tests {
    use super::*;
    fn stamp(t: i64) -> Stamp {
        Stamp {
            ticks: Some(t),
            base: Some([1, 1000]),
            seconds: t as f64 / 1000.0,
        }
    }
    #[test]
    fn log_requires_continuous_exact_frame_indices() {
        let log = "[Parsed_showinfo_0 @ 0x1] config in time_base: 1/1000, frame_rate: 60/1\n[Parsed_showinfo_0 @ 0x1] n:   0 pts:      0 pts_time:0\n[Parsed_showinfo_0 @ 0x1] n:   1 pts:     17 pts_time:0.017\n[Parsed_showinfo_0 @ 0x1] n:   2 pts:     33 pts_time:0.033\n";
        let stamps = [stamp(0), stamp(17)];
        assert!(validate_decoder_binding(log.as_bytes(), &stamps, 2).is_ok());
        for malformed in [
            log.replace(" n:   1", " n:   4"),
            log.replace(" pts:     17", " pts:     NA"),
            log.replace("1/1000", "1/100"),
            log.replace(" n:   1", " n:   0"),
            log.replace("[Parsed_showinfo_0", "[unrelated_showinfo_0"),
            log.replace(" pts:     17", " pts:     19"),
        ] {
            assert!(validate_decoder_binding(malformed.as_bytes(), &stamps, 2).is_err());
        }
    }
    #[test]
    fn reject_invalid_exact_timeline() {
        let f = [0u8; N];
        let samples: [&[u8]; 2] = [&f, &f];
        let s = Settings {
            threshold: 0.1,
            return_threshold: 0.0,
            rgb: false,
        };
        for bad in [
            vec![stamp(0)],
            vec![stamp(0), stamp(0)],
            vec![stamp(9), stamp(1)],
            vec![stamp(i64::MIN), stamp(i64::MAX)],
            vec![
                stamp(0),
                Stamp {
                    ticks: None,
                    ..stamp(1)
                },
            ],
            vec![
                stamp(0),
                Stamp {
                    base: Some([1, 100]),
                    ..stamp(1)
                },
            ],
        ] {
            assert!(summarize(&samples, &bad, [0, 0, SIDE, SIDE], s).is_err());
        }
    }
    #[test]
    fn strict_threshold_uses_unrounded_luma() {
        let a = [0u8; N];
        let mut b = a;
        b[0] = 1;
        let samples: [&[u8]; 2] = [&a, &b];
        let stamps = [stamp(0), stamp(17)];
        let res = summarize(
            &samples,
            &stamps,
            [0, 0, 1, 1],
            Settings {
                threshold: 0.0039,
                return_threshold: 0.0,
                rgb: false,
            },
        )
        .unwrap();
        assert_eq!(res["roi"]["adjacent_abs_luma_diff_sums"], json!([1]));
        assert_eq!(res["roi"]["active_transition_count"], 1);
        assert_eq!(res["global"]["active_transition_count"], 0);
        let res = summarize(
            &samples,
            &stamps,
            [0, 0, 1, 1],
            Settings {
                threshold: 0.00393,
                return_threshold: 0.0,
                rgb: false,
            },
        )
        .unwrap();
        assert_eq!(res["roi"]["active_transition_count"], 0);
    }
}
