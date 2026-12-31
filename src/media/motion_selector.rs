//! Bounded, deterministic timestamp-only selection of model input frames.
use super::motion_own_v4::{FRAMES, MAX_DELTA_US, MAX_SPAN_US, MIN_DELTA_US, MIN_SPAN_US};

/// Reaching the cap is conservatively considered an incomplete decode window;
/// never run inference if the candidate list may have been truncated.
pub(super) const CANDIDATE_CAP: usize = 240;
pub(super) const SOURCE_PIXEL_BUDGET: u64 = 1_000_000_000;
pub(super) fn candidate_cap(width: u64, height: u64) -> Result<(usize, u64), String> {
    let area = width
        .checked_mul(height)
        .filter(|a| *a > 0)
        .ok_or("invalid candidate source dimensions")?;
    let cap = SOURCE_PIXEL_BUDGET / area;
    Ok((cap.min(CANDIDATE_CAP as u64) as usize, area))
}
pub(super) const TARGET_DELTA_US: i64 = 166_667;
#[derive(Clone, Copy, Debug, Eq, Ord, PartialEq, PartialOrd)]
pub(super) struct Selection {
    pub cost_us2: u64,
    pub indices: [usize; FRAMES],
}

/// Anchor the first actual decoded frame. Subject to exact model cadence bounds,
/// minimize the sum of squared deviations of five adjacent time gaps from
/// TARGET_DELTA_US. Equal-cost paths choose lexicographically earliest indices.
/// The state is (number of selected frames, final candidate index), so the
/// bounded algorithm uses O(FRAMES * N^2) time and O(N) memory. No pixels enter.
pub(super) fn select(pts_us: &[i64]) -> Result<Option<Selection>, String> {
    let n = pts_us.len();
    if n >= CANDIDATE_CAP {
        return Err("candidate list reached its cap".into());
    }
    if pts_us.windows(2).any(|p| p[0] > p[1]) {
        return Err("candidate timestamps must be nondecreasing".into());
    }
    if n < FRAMES {
        return Ok(None);
    }
    let anchor = pts_us[0];
    let span = |j: usize| {
        pts_us[j]
            .checked_sub(anchor)
            .ok_or_else(|| "candidate span overflow".to_string())
    };
    let mut previous = vec![None; n];
    previous[0] = Some(Selection {
        cost_us2: 0,
        indices: [0; FRAMES],
    });
    for k in 1..FRAMES {
        let mut next = vec![None; n];
        for j in k..n {
            let elapsed = span(j)?;
            if elapsed > MAX_SPAN_US {
                // All later candidates have nondecreasing timestamps.
                break;
            }
            if k == FRAMES - 1 && elapsed < MIN_SPAN_US {
                continue;
            }
            for i in (0..j).rev() {
                let dt = pts_us[j]
                    .checked_sub(pts_us[i])
                    .ok_or("candidate delta overflow")?;
                if dt > MAX_DELTA_US {
                    break;
                }
                if dt < MIN_DELTA_US {
                    continue;
                }
                if let Some(mut path) = previous[i] {
                    let deviation = (dt - TARGET_DELTA_US).unsigned_abs();
                    path.cost_us2 += deviation * deviation;
                    path.indices[k] = j;
                    if next[j].is_none_or(|best| path < best) {
                        next[j] = Some(path);
                    }
                }
            }
        }
        previous = next;
    }
    Ok(previous.into_iter().flatten().min())
}

#[cfg(test)]
mod tests {
    use super::*;
    fn brute_force(pts: &[i64]) -> Option<Selection> {
        fn walk(
            pts: &[i64],
            i: usize,
            k: usize,
            mut path: Selection,
            best: &mut Option<Selection>,
        ) {
            if k == FRAMES {
                let span = pts[i] - pts[0];
                if (MIN_SPAN_US..=MAX_SPAN_US).contains(&span) && best.is_none_or(|b| path < b) {
                    *best = Some(path);
                }
                return;
            }
            for j in i + 1..pts.len() {
                let dt = pts[j] - pts[i];
                if (MIN_DELTA_US..=MAX_DELTA_US).contains(&dt) {
                    let d = (dt - TARGET_DELTA_US).unsigned_abs();
                    path.cost_us2 += d * d;
                    path.indices[k] = j;
                    walk(pts, j, k + 1, path, best);
                    path.cost_us2 -= d * d;
                }
            }
        }
        if pts.is_empty() {
            return None;
        }
        let mut best = None;
        walk(
            pts,
            0,
            1,
            Selection {
                cost_us2: 0,
                indices: [0; FRAMES],
            },
            &mut best,
        );
        best
    }
    #[test]
    fn exact_cfr_and_low_fps_cases() {
        for rate in [6, 7, 11, 24, 30, 60, 120] {
            let pts: Vec<i64> = (0..rate * 3 / 2)
                .map(|i| (i as i64 * 1_000_000 + i64::from(rate) / 2) / i64::from(rate))
                .collect();
            let a = select(&pts).unwrap().unwrap();
            assert_eq!(a.indices[0], 0);
            let chosen = a.indices.map(|i| pts[i]);
            assert!((MIN_SPAN_US..=MAX_SPAN_US).contains(&(chosen[5] - chosen[0])));
            assert!(
                chosen
                    .windows(2)
                    .all(|x| (MIN_DELTA_US..=MAX_DELTA_US).contains(&(x[1] - x[0])))
            );
            if [6, 24, 30, 60, 120].contains(&rate) {
                assert!(a.cost_us2 <= 5, "{rate}: {a:?}");
            }
        }
        for rate in [1, 2, 3, 4, 5, 8, 9, 10] {
            let pts: Vec<i64> = (0..rate * 3 / 2 + 1)
                .map(|i| (i as i64 * 1_000_000 + i64::from(rate) / 2) / i64::from(rate))
                .collect();
            assert!(select(&pts).unwrap().is_none(), "{rate}");
        }
    }
    #[test]
    fn previously_missed_vfr_schedule() {
        let pts = [
            120, 151, 199, 319, 350, 499, 500, 650, 686, 855, 995, 999, 1090, 1290,
        ]
        .map(|x| x * 1000);
        let a = select(&pts).unwrap().unwrap();
        assert_eq!(Some(a), brute_force(&pts));
        let chosen = a.indices.map(|i| pts[i] / 1000);
        assert!(chosen[5] < 1090);
    }
    #[test]
    fn duplicate_pts_tie_earliest_and_shift_invariance() {
        let pts = [0, 166667, 166667, 333334, 500001, 666668, 833335, 833335];
        let expected = Selection {
            cost_us2: 0,
            indices: [0, 1, 3, 4, 5, 6],
        };
        assert_eq!(select(&pts).unwrap(), Some(expected));
        assert_eq!(
            select(&pts.map(|x| x - 11_000_000)).unwrap(),
            Some(expected)
        );
        assert_eq!(
            select(&pts.map(|x| x + 51_230_000)).unwrap(),
            Some(expected)
        );
    }
    #[test]
    fn native_pixel_budget() {
        assert_eq!(candidate_cap(3840, 2160).unwrap(), (120, 8_294_400));
        assert_eq!(candidate_cap(1920, 1080).unwrap(), (240, 2_073_600));
        assert_eq!(candidate_cap(400_000, 400_000).unwrap().0, 0);
        assert!(candidate_cap(0, 100).is_err());
        assert!(candidate_cap(u64::MAX, 2).is_err());
    }
    #[test]
    fn caps_short_unordered_and_overflow() {
        assert_eq!(select(&[]).unwrap(), None);
        assert_eq!(select(&[0, 1, 2]).unwrap(), None);
        assert!(select(&[1, 0]).is_err());
        assert!(select(&vec![0; CANDIDATE_CAP]).is_err());
        assert!(select(&[i64::MIN, 0, 1, 2, 3, i64::MAX]).is_err());
    }
    #[test]
    fn oracle_many_small_deterministic_cases_and_boundary_inclusive() {
        let mut rng = 0x9a8b7821u64;
        for _ in 0..400 {
            let mut pts = vec![-500_000];
            for _ in 1..15 {
                rng = rng.wrapping_mul(6364136223846793005).wrapping_add(1);
                pts.push(pts.last().unwrap() + ((rng >> 32) % 241) as i64 * 1000);
            }
            assert_eq!(select(&pts).unwrap(), brute_force(&pts), "{pts:?}");
        }
        assert!(
            select(&[0, 125000, 250000, 400000, 550000, 700000])
                .unwrap()
                .is_some()
        );
        assert!(
            select(&[0, 210000, 420000, 610000, 780000, 950000])
                .unwrap()
                .is_some()
        );
        assert!(
            select(&[0, 125000, 250000, 400000, 550000, 699999])
                .unwrap()
                .is_none()
        );
        assert!(
            select(&[0, 210000, 420000, 610000, 780000, 950001])
                .unwrap()
                .is_none()
        );
    }
}
