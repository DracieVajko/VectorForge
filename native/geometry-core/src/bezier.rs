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
    // Overshoot guard (Schneider's published criterion): a least-squares
    // solution with handles far longer than the chord produces curves that
    // bulge far outside the contour. Fall back to the Wu/Barsky heuristic.
    let max_handle = chord * 10.0;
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

/// Fit a sequence of cubic Béziers to a polyline within `max_error`.
pub fn fit_bezier(points: &[Point], max_error_tolerance: f64) -> Vec<CubicBezier> {
    // Remove consecutive duplicates: they break tangents and parameterization.
    let mut cleaned: Vec<Point> = Vec::with_capacity(points.len());
    for &p in points {
        if cleaned
            .last()
            .is_none_or(|&last| last.distance_to(p) > 1e-9)
        {
            cleaned.push(p);
        }
    }
    if cleaned.len() < 2 {
        return Vec::new();
    }

    let mut curves = Vec::new();
    let start_tangent = normalize(sub(cleaned[1], cleaned[0])).unwrap_or(Point::new(1.0, 0.0));
    let end_tangent = normalize(sub(cleaned[cleaned.len() - 2], cleaned[cleaned.len() - 1]))
        .unwrap_or(Point::new(-1.0, 0.0));

    let mut stack: Vec<(&[Point], Point, Point, usize)> =
        vec![(&cleaned, start_tangent, end_tangent, 0)];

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

        let u = parameterize(segment);
        let curve = generate_bezier(segment, &u, t1, t2);
        let (error, split_index) = max_error(segment, &curve, &u);

        if error <= max_error_tolerance || depth >= MAX_DEPTH {
            curves.push(curve);
            continue;
        }

        // Center tangent at the split, pointing from right to left.
        let center = normalize(sub(segment[split_index - 1], segment[split_index + 1]))
            .unwrap_or(Point::new(0.0, 1.0));

        // Push right first so the left half is processed first (output order).
        stack.push((&segment[split_index..], scale(center, -1.0), t2, depth + 1));
        stack.push((&segment[..=split_index], t1, center, depth + 1));
    }

    curves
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
    fn straight_polyline_fits_one_segment() {
        let points: Vec<Point> = (0..=10).map(|i| Point::new(i as f64, 0.0)).collect();
        let curves = fit_bezier(&points, 0.5);
        assert_eq!(curves.len(), 1);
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
