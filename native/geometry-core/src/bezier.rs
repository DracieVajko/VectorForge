//! Cubic Bézier fitting of polylines (Schneider's algorithm).
//!
//! Turns a simplified contour into a small number of smooth, editable cubic
//! Bézier segments. This is what makes the SVG output feel hand-drawn and
//! professional instead of pixel-traced. Algorithm: "An Algorithm for
//! Automatically Fitting Digitized Curves" (Graphics Gems), adapted
//! iteratively with a recursion depth cap.

use crate::Point;

/// A cubic Bézier segment with four control points.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct CubicBezier {
    pub p0: Point,
    pub p1: Point,
    pub p2: Point,
    pub p3: Point,
}

impl CubicBezier {
    pub fn new(p0: Point, p1: Point, p2: Point, p3: Point) -> Self {
        Self { p0, p1, p2, p3 }
    }

    /// Point on the curve at parameter `t` in 0..=1.
    pub fn evaluate(&self, t: f64) -> Point {
        let u = 1.0 - t;
        let b0 = u * u * u;
        let b1 = 3.0 * u * u * t;
        let b2 = 3.0 * u * t * t;
        let b3 = t * t * t;
        Point::new(
            b0 * self.p0.x + b1 * self.p1.x + b2 * self.p2.x + b3 * self.p3.x,
            b0 * self.p0.y + b1 * self.p1.y + b2 * self.p2.y + b3 * self.p3.y,
        )
    }

    /// Split at `t` (de Casteljau), keeping both halves.
    pub fn split(&self, t: f64) -> (CubicBezier, CubicBezier) {
        let p01 = lerp(self.p0, self.p1, t);
        let p12 = lerp(self.p1, self.p2, t);
        let p23 = lerp(self.p2, self.p3, t);
        let p012 = lerp(p01, p12, t);
        let p123 = lerp(p12, p23, t);
        let p = lerp(p012, p123, t);
        (
            CubicBezier::new(self.p0, p01, p012, p),
            CubicBezier::new(p, p123, p23, self.p3),
        )
    }

    /// SVG path continuation commands (`C ...`), for appending to a path.
    pub fn svg_commands(&self) -> String {
        format!(
            "C {:.3} {:.3} {:.3} {:.3} {:.3} {:.3}",
            self.p1.x, self.p1.y, self.p2.x, self.p2.y, self.p3.x, self.p3.y
        )
    }
}

fn lerp(a: Point, b: Point, t: f64) -> Point {
    Point::new(a.x + (b.x - a.x) * t, a.y + (b.y - a.y) * t)
}

fn sub(a: Point, b: Point) -> Point {
    Point::new(a.x - b.x, a.y - b.y)
}

fn scale(a: Point, s: f64) -> Point {
    Point::new(a.x * s, a.y * s)
}

fn dot(a: Point, b: Point) -> f64 {
    a.x * b.x + a.y * b.y
}

fn normalize(a: Point) -> Option<Point> {
    let len = (a.x * a.x + a.y * a.y).sqrt();
    if len < 1e-12 {
        None
    } else {
        Some(Point::new(a.x / len, a.y / len))
    }
}

/// Chord-length parameterization normalized to 0..=1.
fn parameterize(points: &[Point]) -> Vec<f64> {
    let mut u = vec![0.0; points.len()];
    for i in 1..points.len() {
        u[i] = u[i - 1] + points[i].distance_to(points[i - 1]);
    }
    let total = *u.last().unwrap_or(&0.0);
    if total > 1e-12 {
        for value in &mut u {
            *value /= total;
        }
    }
    u
}

/// Least-squares control points for a fixed parameterization and endpoint
/// tangents. Falls back to the Wu/Barsky heuristic when the system is
/// singular or produces negative handle lengths.
fn generate_bezier(points: &[Point], u: &[f64], tangent1: Point, tangent2: Point) -> CubicBezier {
    let p0 = points[0];
    let p3 = *points.last().expect("non-empty");

    let mut c00 = 0.0;
    let mut c01 = 0.0;
    let mut c11 = 0.0;
    let mut x0 = 0.0;
    let mut x1 = 0.0;

    for (i, &pt) in points.iter().enumerate() {
        let ui = u[i];
        let b = 1.0 - ui;
        let b0 = b * b * b;
        let b1 = 3.0 * ui * b * b;
        let b2 = 3.0 * ui * ui * b;
        let b3 = ui * ui * ui;

        let a1 = scale(tangent1, b1);
        let a2 = scale(tangent2, b2);

        c00 += dot(a1, a1);
        c01 += dot(a1, a2);
        c11 += dot(a2, a2);

        let tmp = sub(
            pt,
            Point::new(
                p0.x * (b0 + b1) + p3.x * (b2 + b3),
                p0.y * (b0 + b1) + p3.y * (b2 + b3),
            ),
        );
        x0 += dot(a1, tmp);
        x1 += dot(a2, tmp);
    }

    let det = c00 * c11 - c01 * c01;
    let mut alpha1 = if det.abs() > 1e-12 {
        (x0 * c11 - x1 * c01) / det
    } else {
        f64::NAN
    };
    let mut alpha2 = if det.abs() > 1e-12 {
        (c00 * x1 - c01 * x0) / det
    } else {
        f64::NAN
    };

    let chord = p0.distance_to(p3);
    // Overshoot guard (Schneider's criterion). A handle may be a multiple of
    // the chord, but 10x let a 2 px closing segment grow a 200 px spike on a
    // 44 px letter. Twice the chord is enough for a smooth arc and keeps a
    // short segment short.
    let max_handle = chord * 2.0;
    let sane = |alpha: f64| alpha.is_finite() && alpha >= 0.0 && alpha <= max_handle;
    if !(sane(alpha1) && sane(alpha2)) {
        let heuristic = chord / 3.0;
        alpha1 = heuristic;
        alpha2 = heuristic;
    }

    CubicBezier::new(
        p0,
        Point::new(p0.x + tangent1.x * alpha1, p0.y + tangent1.y * alpha1),
        Point::new(p3.x + tangent2.x * alpha2, p3.y + tangent2.y * alpha2),
        p3,
    )
}

/// Max distance between the fitted curve and the points, plus the index of
/// the worst point (never the first or last element).
fn max_error(points: &[Point], curve: &CubicBezier, u: &[f64]) -> (f64, usize) {
    let mut max = 0.0;
    let mut index = points.len() / 2;
    for i in 1..points.len() - 1 {
        let distance = curve.evaluate(u[i]).distance_to(points[i]);
        if distance > max {
            max = distance;
            index = i;
        }
    }
    (max, index)
}

const MAX_DEPTH: usize = 24;

/// Deviation from a straight line, in pixels, that tracing alone can cause.
const ARC_NOISE: f64 = 0.5;

/// Distance of the points a closed contour is fitted to, in pixels.
const RING_STEP: f64 = 0.75;

/// Newton steps before a run is split.
const REFINEMENTS: usize = 6;

/// Points of a dense contour between which a direction is measured.
const TANGENT_REACH: usize = 8;

/// Maximum perpendicular distance of the points from the chord.
fn chord_deviation(points: &[Point]) -> f64 {
    let p0 = points[0];
    let p3 = *points.last().expect("non-empty");
    let dx = p3.x - p0.x;
    let dy = p3.y - p0.y;
    let length = (dx * dx + dy * dy).sqrt();
    if length < 1e-9 {
        // A run that returns to its start is a loop, not a straight line.
        return points.iter().map(|p| p.distance_to(p0)).fold(0.0, f64::max);
    }
    points
        .iter()
        .map(|p| ((p.x - p0.x) * dy - (p.y - p0.y) * dx).abs() / length)
        .fold(0.0, f64::max)
}

/// A cubic whose control points lie on the chord renders as a straight line.
/// Pixel-level noise on a letter stem would otherwise become a visibly bent
/// curve; within `max_error_tolerance` the straight reading is the better one.
fn straight_curve(points: &[Point]) -> CubicBezier {
    let p0 = points[0];
    let p3 = *points.last().expect("non-empty");
    CubicBezier::new(
        p0,
        Point::new(p0.x + (p3.x - p0.x) / 3.0, p0.y + (p3.y - p0.y) / 3.0),
        Point::new(
            p0.x + (p3.x - p0.x) * 2.0 / 3.0,
            p0.y + (p3.y - p0.y) * 2.0 / 3.0,
        ),
        p3,
    )
}

/// Indices where the contour turns sharply.
///
/// Fitting a cubic across such a corner makes the control handle swing around
/// it: a letter `D` loses its straight stem and turns into an `O`. The fitter
/// splits at these vertices and restarts the tangent on each side.
///
/// `corner_threshold` is the cosine of the accepted turn angle: a vertex is a
/// corner when the incoming and outgoing directions have a smaller dot
/// product. `0.5` means turns above 60 degrees split; `-0.7` only nearly
/// reversing turns do, which is the Potrace `alphamax` "almost no corners"
/// end and yields smoother curves. The default keeps the previous behaviour.
fn corner_indices(points: &[Point], corner_threshold: f64) -> Vec<usize> {
    let mut corners = Vec::new();
    for index in 1..points.len().saturating_sub(1) {
        let incoming = normalize(sub(points[index], points[index - 1]));
        let outgoing = normalize(sub(points[index + 1], points[index]));
        if let (Some(a), Some(b)) = (incoming, outgoing) {
            if dot(a, b) < corner_threshold {
                corners.push(index);
            }
        }
    }
    corners
}

/// Turn angle at a dense contour point (zero at the endpoints).
fn dense_turn(points: &[Point], index: usize) -> f64 {
    if index == 0 || index + 1 >= points.len() {
        return 0.0;
    }
    let incoming = normalize(sub(points[index], points[index - 1]));
    let outgoing = normalize(sub(points[index + 1], points[index]));
    match (incoming, outgoing) {
        (Some(a), Some(b)) => dot(a, b).clamp(-1.0, 1.0).acos(),
        _ => 0.0,
    }
}

/// Total turn within `window` dense points of `center`.
fn turn_sum(points: &[Point], center: usize, window: usize) -> f64 {
    let start = center.saturating_sub(window).max(1);
    let end = (center + window).min(points.len().saturating_sub(2));
    (start..=end).map(|index| dense_turn(points, index)).sum()
}

/// Sharp corners measured on the dense contour, as simplified vertex indices.
///
/// The simplified polyline alone cannot tell a right angle from a rounded
/// corner: both arrive as a few vertices with moderate turns. On the dense
/// contour a sharp corner concentrates most of its turn within a handful of
/// pixels, while a rounded corner spreads the same turn over a much longer
/// arc. `min_turn` is the total turn (radians) that must sit inside
/// `tight_window` points, and at least 60% of the wider `turn_sum` must be
/// there too, so an arc that happens to cross a kept vertex is not split.
///
/// `simplified_indices[i]` is the dense index of simplified vertex `i`.
pub fn dense_corner_indices(
    dense: &[Point],
    simplified_indices: &[usize],
    min_turn: f64,
    tight_window: usize,
) -> Vec<usize> {
    const WIDE_WINDOW: usize = 10;
    if simplified_indices.len() < 3 || dense.len() < 3 {
        return Vec::new();
    }

    let mut scores = vec![0.0; simplified_indices.len()];
    for position in 1..simplified_indices.len() - 1 {
        let center = simplified_indices[position];
        let tight = turn_sum(dense, center, tight_window);
        let wide = turn_sum(dense, center, WIDE_WINDOW);
        let concentrated = wide < 1e-9 || tight >= 0.6 * wide;
        if tight >= min_turn && concentrated {
            scores[position] = tight;
        }
    }

    // Non-maximum suppression: one physical corner should split once, even if
    // two neighbouring simplified vertices both see it through their windows.
    let mut corners = Vec::new();
    let mut position = 1;
    while position + 1 < simplified_indices.len() {
        let score = scores[position];
        if score <= 0.0 {
            position += 1;
            continue;
        }
        let mut best = position;
        let mut best_score = score;
        let mut next = position + 1;
        while next + 1 < simplified_indices.len() && scores[next] > 0.0 {
            if scores[next] > best_score {
                best = next;
                best_score = scores[next];
            }
            next += 1;
        }
        corners.push(best);
        position = next;
    }
    corners
}

/// Move every parameter towards the point of the curve nearest to its sample
/// (one Newton step, as in Schneider's algorithm).
fn refine(points: &[Point], curve: &CubicBezier, u: &mut [f64]) {
    let d = [
        scale(sub(curve.p1, curve.p0), 3.0),
        scale(sub(curve.p2, curve.p1), 3.0),
        scale(sub(curve.p3, curve.p2), 3.0),
    ];
    for (point, value) in points.iter().zip(u.iter_mut()) {
        let t = *value;
        let s = 1.0 - t;
        let offset = sub(curve.evaluate(t), *point);
        let first = Point::new(
            d[0].x * s * s + 2.0 * d[1].x * s * t + d[2].x * t * t,
            d[0].y * s * s + 2.0 * d[1].y * s * t + d[2].y * t * t,
        );
        let second = Point::new(
            2.0 * ((d[1].x - d[0].x) * s + (d[2].x - d[1].x) * t),
            2.0 * ((d[1].y - d[0].y) * s + (d[2].y - d[1].y) * t),
        );
        let slope = dot(first, first) + dot(offset, second);
        if slope.abs() > 1e-12 {
            *value = (t - dot(offset, first) / slope).clamp(0.0, 1.0);
        }
    }
}

fn fit_run(
    points: &[Point],
    max_error_tolerance: f64,
    start_tangent: Point,
    end_tangent: Point,
    keep_arcs: bool,
    curves: &mut Vec<CubicBezier>,
) {
    let mut stack: Vec<(&[Point], Point, Point, usize)> =
        vec![(points, start_tangent, end_tangent, 0)];

    while let Some((segment, t1, t2, depth)) = stack.pop() {
        if segment.len() == 2 {
            let chord = segment[0].distance_to(segment[1]) / 3.0;
            curves.push(CubicBezier::new(
                segment[0],
                Point::new(segment[0].x + t1.x * chord, segment[0].y + t1.y * chord),
                Point::new(segment[1].x + t2.x * chord, segment[1].y + t2.y * chord),
                segment[1],
            ));
            continue;
        }

        // Design intent: a run that deviates by at most 1% of its chord is
        // a straight edge with sampling noise, not a curve. Without the
        // relative limit, the inner sides of long shapes (petals, rings)
        // acquire a visible bow from a flat 1.25px error budget.
        let chord_length = segment[0].distance_to(*segment.last().expect("non-empty"));
        let straight_limit = max_error_tolerance.max(chord_length * 0.01);
        let deviation = chord_deviation(segment);
        if deviation <= straight_limit && !keep_arcs {
            curves.push(straight_curve(segment));
            continue;
        }

        let mut u = parameterize(segment);
        let mut curve = generate_bezier(segment, &u, t1, t2);
        let (mut error, mut split_index) = max_error(segment, &curve, &u);
        if keep_arcs {
            // The first guess compares points at the same share of the length,
            // which splits a good arc for no reason. Compare the nearest ones.
            for _ in 0..REFINEMENTS {
                if error <= ARC_NOISE {
                    break;
                }
                refine(segment, &curve, &mut u);
                curve = generate_bezier(segment, &u, t1, t2);
                (error, split_index) = max_error(segment, &curve, &u);
            }
        }

        // A shallow arc is within the limit too. Straight pieces would turn a
        // circle into a polygon, so a clearly closer curve wins.
        if deviation <= straight_limit && (deviation <= ARC_NOISE || error > deviation * 0.5) {
            curves.push(straight_curve(segment));
            continue;
        }

        if error <= max_error_tolerance || depth >= MAX_DEPTH {
            curves.push(curve);
            continue;
        }

        // Center tangent at the split, pointing from right to left.
        let reach = if keep_arcs { TANGENT_REACH } else { 1 };
        let before = segment[split_index.saturating_sub(reach)];
        let after = segment[(split_index + reach).min(segment.len() - 1)];
        let center = normalize(sub(before, after)).unwrap_or(Point::new(0.0, 1.0));

        // Push right first so the left half is processed first (output order).
        stack.push((&segment[split_index..], scale(center, -1.0), t2, depth + 1));
        stack.push((&segment[..=split_index], t1, center, depth + 1));
    }
}

fn deduplicate(points: &[Point]) -> Vec<Point> {
    let mut cleaned: Vec<Point> = Vec::with_capacity(points.len());
    for &p in points {
        if cleaned
            .last()
            .is_none_or(|&last| last.distance_to(p) > 1e-9)
        {
            cleaned.push(p);
        }
    }
    cleaned
}

fn fit_runs(cleaned: &[Point], max_error_tolerance: f64, corners: &[usize]) -> Vec<CubicBezier> {
    let mut curves = Vec::new();
    if cleaned.len() < 2 {
        return curves;
    }
    let mut start = 0;
    for &corner in corners {
        if corner > start && corner < cleaned.len() {
            let run = &cleaned[start..=corner];
            let start_tangent = normalize(sub(run[1], run[0])).unwrap_or(Point::new(1.0, 0.0));
            let end_tangent = normalize(sub(run[run.len() - 2], run[run.len() - 1]))
                .unwrap_or(Point::new(-1.0, 0.0));
            fit_run(
                run,
                max_error_tolerance,
                start_tangent,
                end_tangent,
                false,
                &mut curves,
            );
        }
        start = corner;
    }
    if start < cleaned.len() - 1 {
        let run = &cleaned[start..];
        let start_tangent = normalize(sub(run[1], run[0])).unwrap_or(Point::new(1.0, 0.0));
        let end_tangent =
            normalize(sub(run[run.len() - 2], run[run.len() - 1])).unwrap_or(Point::new(-1.0, 0.0));
        fit_run(
            run,
            max_error_tolerance,
            start_tangent,
            end_tangent,
            false,
            &mut curves,
        );
    }
    curves
}

/// Average every point with its neighbours, which removes the steps of the
/// pixel grid. Corners and both ends stay where they are.
fn smooth_steps(points: &[Point], corners: &[usize]) -> Vec<Point> {
    const REACH: usize = 2;
    let last = points.len() - 1;
    let mut result = points.to_vec();
    let mut limits = vec![0];
    limits.extend_from_slice(corners);
    limits.push(last);
    for pair in limits.windows(2) {
        for index in pair[0] + 1..pair[1] {
            let reach = REACH.min(index - pair[0]).min(pair[1] - index);
            let near = &points[index - reach..=index + reach];
            let count = near.len() as f64;
            result[index] = Point::new(
                near.iter().map(|p| p.x).sum::<f64>() / count,
                near.iter().map(|p| p.y).sum::<f64>() / count,
            );
        }
    }
    result
}

/// The same closed contour with points at equal distances of about `step`.
fn resample_ring(ring: &[Point], step: f64) -> Vec<Point> {
    let count = ring.len();
    let length: f64 = (0..count)
        .map(|index| ring[index].distance_to(ring[(index + 1) % count]))
        .sum();
    let parts = (length / step).round().max(3.0) as usize;
    let step = length / parts as f64;
    let mut result = Vec::with_capacity(parts);
    let mut walked = 0.0;
    for index in 0..count {
        let (from, to) = (ring[index], ring[(index + 1) % count]);
        let side = from.distance_to(to);
        while result.len() < parts && result.len() as f64 * step < walked + side {
            let t = (result.len() as f64 * step - walked) / side;
            result.push(lerp(from, to, t.clamp(0.0, 1.0)));
        }
        walked += side;
    }
    result
}

/// Corners of a closed contour given without the repeated last point.
///
/// Measures the change of direction over a few points on both sides. At a
/// corner a short look already sees nearly the whole turn; on an arc it grows
/// with the distance. The steps of the pixel grid are too small to count.
fn ring_corners(ring: &[Point], min_turn: f64) -> Vec<usize> {
    const LOOK: usize = 6;
    let count = ring.len();
    let look = LOOK.min(count / 6);
    if look < 2 {
        return Vec::new();
    }
    let turn = |index: usize, reach: usize| {
        let before = ring[(index + count - reach) % count];
        let after = ring[(index + reach) % count];
        match (
            normalize(sub(ring[index], before)),
            normalize(sub(after, ring[index])),
        ) {
            (Some(a), Some(b)) => dot(a, b).clamp(-1.0, 1.0).acos(),
            _ => 0.0,
        }
    };
    let turns: Vec<f64> = (0..count).map(|index| turn(index, look)).collect();
    (0..count)
        .filter(|&index| {
            turns[index] >= min_turn
                && turn(index, look / 2) >= 0.7 * turns[index]
                && (1..=look / 2 + 1).all(|step| {
                    turns[index] > turns[(index + count - step) % count]
                        && turns[index] >= turns[(index + step) % count]
                })
        })
        .collect()
}

/// Fit a closed contour, checking the curves against every traced point.
///
/// Fitting the simplified outline is not enough for shapes that share an edge:
/// between two distant vertices a curve can bulge unnoticed, and a gentle arc
/// has already become a few straight lines. `min_turn` is the turn (radians)
/// that makes a corner.
pub fn fit_closed_contour(
    contour: &[Point],
    max_error_tolerance: f64,
    min_turn: f64,
) -> Vec<CubicBezier> {
    let mut ring = deduplicate(contour);
    if ring.len() > 1 && ring[0].distance_to(ring[ring.len() - 1]) < 1e-9 {
        ring.pop();
    }
    if ring.len() < 3 {
        return Vec::new();
    }
    // The tracer joins the points of a straight run. Equal steps make "a few
    // points away" mean the same distance everywhere.
    let ring = &mut resample_ring(&ring, RING_STEP);
    // Begin at a corner when there is one, so that no curve crosses it.
    let mut corners = ring_corners(ring, min_turn);
    let sharp_start = !corners.is_empty();
    if sharp_start {
        let first = corners.remove(0);
        ring.rotate_left(first);
        for corner in &mut corners {
            *corner -= first;
        }
    }
    ring.push(ring[0]);

    let points = smooth_steps(ring, &corners);
    let last = points.len() - 1;
    // On a smooth outline both ends continue in the same direction.
    let seam = normalize(sub(
        points[TANGENT_REACH.min(last)],
        points[last - TANGENT_REACH.min(last)],
    ));
    let mut limits = vec![0];
    limits.extend(corners);
    limits.push(last);
    let mut curves = Vec::new();
    for pair in limits.windows(2) {
        let run = &points[pair[0]..=pair[1]];
        if run.len() < 2 {
            continue;
        }
        let end = run.len() - 1;
        let reach = TANGENT_REACH.min(end);
        let mut start_tangent = normalize(sub(run[reach], run[0]));
        let mut end_tangent = normalize(sub(run[end - reach], run[end]));
        if !sharp_start && seam.is_some() {
            if pair[0] == 0 {
                start_tangent = seam;
            }
            if pair[1] == last {
                end_tangent = seam.map(|direction| scale(direction, -1.0));
            }
        }
        fit_run(
            run,
            max_error_tolerance,
            start_tangent.unwrap_or(Point::new(1.0, 0.0)),
            end_tangent.unwrap_or(Point::new(-1.0, 0.0)),
            true,
            &mut curves,
        );
    }
    curves
}

/// Fit a sequence of cubic Béziers to a polyline within `max_error`.
///
/// Uses the historical 60-degree corner threshold. Callers that expose a
/// smoothing control use [`fit_bezier_with_corners`] instead.
pub fn fit_bezier(points: &[Point], max_error_tolerance: f64) -> Vec<CubicBezier> {
    fit_bezier_with_corners(points, max_error_tolerance, 0.5)
}

/// Fit Bézier curves split at explicit corner positions.
///
/// `corner_indices` index into `points`; callers pass a deduplicated polyline
/// (the Douglas-Peucker output).
pub fn fit_bezier_with_corner_indices(
    points: &[Point],
    max_error_tolerance: f64,
    corner_indices: &[usize],
) -> Vec<CubicBezier> {
    let cleaned = deduplicate(points);
    if cleaned.len() < 2 {
        return Vec::new();
    }
    let corners: Vec<usize> = corner_indices
        .iter()
        .copied()
        .filter(|&index| index > 0 && index + 1 < cleaned.len())
        .collect();
    fit_runs(&cleaned, max_error_tolerance, &corners)
}

/// Fit Bézier curves with an explicit corner threshold.
///
/// See [`corner_indices`] for the meaning of `corner_threshold`.
pub fn fit_bezier_with_corners(
    points: &[Point],
    max_error_tolerance: f64,
    corner_threshold: f64,
) -> Vec<CubicBezier> {
    let cleaned = deduplicate(points);
    if cleaned.len() < 2 {
        return Vec::new();
    }
    let corners = corner_indices(&cleaned, corner_threshold);
    fit_runs(&cleaned, max_error_tolerance, &corners)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn arc_points(r: f64, start: f64, end: f64, n: usize) -> Vec<Point> {
        (0..=n)
            .map(|i| {
                let t = start + (end - start) * i as f64 / n as f64;
                Point::new(r * t.cos(), r * t.sin())
            })
            .collect()
    }

    #[test]
    fn evaluate_hits_endpoints() {
        let curve = CubicBezier::new(
            Point::new(0.0, 0.0),
            Point::new(1.0, 2.0),
            Point::new(3.0, 2.0),
            Point::new(4.0, 0.0),
        );
        assert_eq!(curve.evaluate(0.0), curve.p0);
        assert_eq!(curve.evaluate(1.0), curve.p3);
    }

    #[test]
    fn split_halves_are_continuous() {
        let curve = CubicBezier::new(
            Point::new(0.0, 0.0),
            Point::new(1.0, 3.0),
            Point::new(5.0, 3.0),
            Point::new(6.0, 0.0),
        );
        let (left, right) = curve.split(0.5);
        assert!(left.p3.distance_to(right.p0) < 1e-12);
        let mid = curve.evaluate(0.5);
        assert!(left.evaluate(1.0).distance_to(mid) < 1e-12);
        assert!(right.evaluate(0.0).distance_to(mid) < 1e-12);
    }

    #[test]
    fn closed_contour_without_corners_stays_round() {
        // Uneven points, as the tracer gives them, and no exact circle.
        let points: Vec<Point> = (0..=200)
            .map(|i| {
                let t = (i % 200) as f64 / 200.0 * std::f64::consts::TAU;
                let r = 100.0 + 8.0 * (3.0 * t).cos();
                Point::new((r * t.cos()).round(), (r * t.sin()).round())
            })
            .collect();
        let curves = fit_closed_contour(&points, 1.25, 0.7);
        assert!(curves.len() >= 3 && curves.len() <= 16, "{}", curves.len());
        for curve in &curves {
            for step in 0..=10 {
                let p = curve.evaluate(step as f64 / 10.0);
                let t = p.y.atan2(p.x);
                let r = p.distance_to(Point::new(0.0, 0.0));
                assert!((r - 100.0 - 8.0 * (3.0 * t).cos()).abs() < 2.0, "{p:?}");
            }
        }
    }

    #[test]
    fn closed_square_keeps_its_corners() {
        let points: Vec<Point> = [(50, 0), (100, 0), (100, 100), (0, 100), (0, 0), (50, 0)]
            .iter()
            .map(|&(x, y)| Point::new(x as f64, y as f64))
            .collect();
        let curves = fit_closed_contour(&points, 1.25, 0.7);
        assert_eq!(curves.len(), 4);
        for curve in &curves {
            let (p, q) = (curve.p0.x, curve.p0.y);
            assert!(p.min(100.0 - p) < 1.0 && q.min(100.0 - q) < 1.0, "{p} {q}");
        }
    }

    #[test]
    fn straight_polyline_fits_one_segment() {
        let points: Vec<Point> = (0..=10).map(|i| Point::new(i as f64, 0.0)).collect();
        let curves = fit_bezier(&points, 0.5);
        assert_eq!(curves.len(), 1);
    }

    #[test]
    fn corner_threshold_controls_corner_splitting() {
        // An L: a 90-degree turn is a corner at the historical 0.5 threshold,
        // but the Potrace-style smooth end only splits near reversals.
        let points: Vec<Point> = (0..=5)
            .map(|i| Point::new(i as f64 * 10.0, 0.0))
            .chain((1..=5).map(|i| Point::new(50.0, i as f64 * 10.0)))
            .collect();
        assert_eq!(corner_indices(&points, 0.5), vec![5]);
        assert!(corner_indices(&points, -0.7).is_empty());
    }

    #[test]
    fn almost_straight_run_stays_straight() {
        // A 200px edge that bows by 1.6px is a straight side with pixel noise,
        // not an intentional curve. The flat 1.25px budget used to bow it.
        let points: Vec<Point> = (0..=100)
            .map(|index| {
                let t = index as f64 / 100.0;
                Point::new(index as f64 * 2.0, 1.6 * (std::f64::consts::PI * t).sin())
            })
            .collect();
        let curves = fit_bezier(&points, 1.25);
        assert_eq!(curves.len(), 1);
        let curve = curves[0];
        let chord = Point::new(curve.p3.x - curve.p0.x, curve.p3.y - curve.p0.y);
        let cross =
            |point: Point| (point.x - curve.p0.x) * chord.y - (point.y - curve.p0.y) * chord.x;
        assert!(cross(curve.p1).abs() < 1e-9, "handle left the chord");
        assert!(cross(curve.p2).abs() < 1e-9, "handle left the chord");
    }

    #[test]
    fn dense_corner_detects_a_right_angle() {
        use crate::simplify::douglas_peucker_indices;

        let mut dense = Vec::new();
        for i in 0..=60 {
            dense.push(Point::new(i as f64, 0.0));
        }
        for i in 1..=60 {
            dense.push(Point::new(60.0, i as f64));
        }
        let kept = douglas_peucker_indices(&dense, 0.75);
        let corners = dense_corner_indices(&dense, &kept, 40_f64.to_radians(), 4);
        assert_eq!(corners.len(), 1);
        let apex = dense[kept[corners[0]]];
        assert!(
            apex.distance_to(Point::new(60.0, 0.0)) < 1.5,
            "apex at {apex:?}"
        );
    }

    #[test]
    fn dense_corner_detects_an_acute_corner() {
        use crate::simplify::douglas_peucker_indices;

        let angle = 50_f64.to_radians();
        let mut dense = Vec::new();
        for i in 0..=60 {
            dense.push(Point::new(i as f64, 0.0));
        }
        for i in 1..=60 {
            dense.push(Point::new(
                60.0 + i as f64 * angle.cos(),
                i as f64 * angle.sin(),
            ));
        }
        let kept = douglas_peucker_indices(&dense, 0.75);
        let corners = dense_corner_indices(&dense, &kept, 40_f64.to_radians(), 4);
        assert_eq!(corners.len(), 1);
        let apex = dense[kept[corners[0]]];
        assert!(
            apex.distance_to(Point::new(60.0, 0.0)) < 1.5,
            "apex at {apex:?}"
        );
    }

    #[test]
    fn dense_corner_ignores_a_rounded_arc() {
        use crate::simplify::douglas_peucker_indices;

        // A quarter circle: the total turn is 90 degrees but only a few
        // degrees sit inside any four-point window, so it stays smooth.
        let dense: Vec<Point> = (0..=200)
            .map(|i| {
                let t = i as f64 / 200.0 * std::f64::consts::FRAC_PI_2;
                Point::new(60.0 * t.cos(), 60.0 * t.sin())
            })
            .collect();
        let kept = douglas_peucker_indices(&dense, 0.75);
        let corners = dense_corner_indices(&dense, &kept, 40_f64.to_radians(), 4);
        assert!(corners.is_empty(), "rounded arc got corners at {corners:?}");
    }

    #[test]
    fn noisy_straight_run_is_fitted_exactly_straight() {
        // A letter stem traced from pixels wobbles by a fraction of a pixel.
        // The fit must not turn that into a visibly bent curve.
        let points: Vec<Point> = (0..=40)
            .map(|i| {
                let y = 0.4 * ((i * 37 % 5) as f64 - 2.0);
                Point::new(i as f64 * 3.0, y)
            })
            .collect();
        let curves = fit_bezier(&points, 2.0);
        assert_eq!(curves.len(), 1);
        let curve = curves[0];
        let chord = Point::new(curve.p3.x - curve.p0.x, curve.p3.y - curve.p0.y);
        let cross = |p: Point| (p.x - curve.p0.x) * chord.y - (p.y - curve.p0.y) * chord.x;
        assert!(cross(curve.p1).abs() < 1e-9, "handle left the chord");
        assert!(cross(curve.p2).abs() < 1e-9, "handle left the chord");
    }

    #[test]
    fn letter_d_corner_does_not_loop() {
        // The bottom-left 90-degree corner used to swing a control handle to
        // x=997, outside the glyph (left edge x=1011), turning `D` into `O`.
        let points = [
            (1011.0, 1438.0),
            (1034.0, 1437.0),
            (1036.0, 1439.0),
            (1044.0, 1441.0),
            (1049.0, 1446.0),
            (1053.0, 1454.0),
            (1053.0, 1464.0),
            (1049.0, 1472.0),
            (1042.0, 1479.0),
            (1038.0, 1479.0),
            (1036.0, 1481.0),
            (1011.0, 1480.0),
            (1011.0, 1440.0),
        ]
        .map(|(x, y)| Point::new(x, y));

        let curves = fit_bezier(&points, 1.0);
        for curve in &curves {
            for step in 0..=20 {
                let point = curve.evaluate(step as f64 / 20.0);
                assert!(
                    point.x > 1010.0 && point.x < 1054.0,
                    "curve left the glyph at {point:?}"
                );
                assert!(
                    point.y > 1436.0 && point.y < 1482.0,
                    "curve left the glyph at {point:?}"
                );
            }
        }
    }

    #[test]
    fn short_closing_segment_does_not_spike() {
        // A 44 px `U` whose last segment is almost vertical and only 2 px
        // long. The old 10x handle guard allowed a control point at y=1639.
        let points = [
            (949.0, 1438.0),
            (955.0, 1438.0),
            (955.0, 1468.0),
            (958.0, 1473.0),
            (966.0, 1477.0),
            (974.0, 1475.0),
            (979.0, 1468.0),
            (979.0, 1440.0),
            (982.0, 1437.0),
            (985.0, 1438.0),
            (985.0, 1470.0),
            (976.0, 1481.0),
            (960.0, 1481.0),
            (951.0, 1474.0),
            (951.0, 1470.0),
            (949.0, 1468.0),
            (949.0, 1440.0),
        ]
        .map(|(x, y)| Point::new(x, y));

        let curves = fit_bezier(&points, 1.0);
        for curve in &curves {
            for point in [curve.p0, curve.p1, curve.p2, curve.p3] {
                assert!(
                    point.y < 1520.0 && point.y > 1400.0,
                    "handle spiked to {point:?}"
                );
            }
        }
    }

    #[test]
    fn semicircle_fits_with_small_error() {
        let points = arc_points(50.0, 0.0, std::f64::consts::PI, 60);
        let tolerance = 0.5;
        let curves = fit_bezier(&points, tolerance);
        assert!(curves.len() <= 8, "used {} segments", curves.len());

        // Every input point is close to some fitted curve.
        for p in &points {
            let nearest = curves
                .iter()
                .flat_map(|c| (0..=32).map(move |i| c.evaluate(i as f64 / 32.0)))
                .map(|q| q.distance_to(*p))
                .fold(f64::INFINITY, f64::min);
            assert!(nearest < tolerance * 3.0, "point {p:?} off by {nearest}");
        }
    }

    #[test]
    fn messy_wave_fits_within_tolerance() {
        let points: Vec<Point> = (0..80)
            .map(|i| {
                let x = i as f64 * 0.5;
                Point::new(x, (x * 0.3).sin() * 10.0)
            })
            .collect();
        let tolerance = 0.2;
        let curves = fit_bezier(&points, tolerance);
        assert!(!curves.is_empty());

        for p in &points {
            let nearest = curves
                .iter()
                .flat_map(|c| (0..=64).map(move |i| c.evaluate(i as f64 / 64.0)))
                .map(|q| q.distance_to(*p))
                .fold(f64::INFINITY, f64::min);
            assert!(nearest < tolerance * 3.0, "point {p:?} off by {nearest}");
        }
    }

    #[test]
    fn empty_and_single_point_return_no_curves() {
        assert!(fit_bezier(&[], 1.0).is_empty());
        assert!(fit_bezier(&[Point::new(1.0, 1.0)], 1.0).is_empty());
    }

    #[test]
    fn handles_never_overshoot_the_chord_wildly() {
        // A jagged contour is the classic case where the least-squares
        // solution produces handles far outside the shape.
        let mut points = Vec::new();
        for i in 0..40 {
            let x = i as f64 * 3.0;
            let y = if i % 2 == 0 { 0.0 } else { 6.0 };
            points.push(Point::new(x, y));
        }

        let curves = fit_bezier(&points, 0.5);
        assert!(!curves.is_empty());
        for curve in &curves {
            let chord = curve.p0.distance_to(curve.p3);
            let handle1 = curve.p0.distance_to(curve.p1);
            let handle2 = curve.p3.distance_to(curve.p2);
            let limit = chord * 10.0 + 1e-6;
            assert!(
                handle1 <= limit && handle2 <= limit,
                "handles {handle1}/{handle2} exceed {limit} for chord {chord}"
            );
        }
    }

    #[test]
    fn svg_commands_are_cubic() {
        let curve = CubicBezier::new(
            Point::new(0.0, 0.0),
            Point::new(1.0, 1.0),
            Point::new(2.0, 1.0),
            Point::new(3.0, 0.0),
        );
        assert!(curve.svg_commands().starts_with("C "));
    }
}
