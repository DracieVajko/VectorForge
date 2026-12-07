//! Mirror symmetry detection.
//!
//! Symmetry is never applied automatically: this module only proposes an
//! axis with an error score. The user (or a policy) decides whether the
//! design is intentionally asymmetric. See docs/07.

use crate::Point;

/// A mirror axis: infinite line through `origin` with unit `direction`.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct MirrorAxis {
    pub origin: Point,
    pub direction: Point,
}

/// Best axis proposal with its root-mean-square reflection error.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct SymmetryResult {
    pub axis: MirrorAxis,
    pub rms_error: f64,
}

/// Reflect a point across an axis.
pub fn reflect(point: Point, axis: MirrorAxis) -> Point {
    let vx = point.x - axis.origin.x;
    let vy = point.y - axis.origin.y;
    let projection = vx * axis.direction.x + vy * axis.direction.y;
    let closest = Point::new(
        axis.origin.x + projection * axis.direction.x,
        axis.origin.y + projection * axis.direction.y,
    );
    Point::new(2.0 * closest.x - point.x, 2.0 * closest.y - point.y)
}

/// RMS distance between reflected points and the corresponding original
/// points. The contour is treated as an ordered ring: a reflection reverses
/// its order, so the best cyclic shift is searched for.
fn axis_error(points: &[Point], axis: MirrorAxis) -> f64 {
    let n = points.len();
    if n < 3 {
        return f64::INFINITY;
    }
    let mut best = f64::INFINITY;
    for shift in 0..n {
        let mut sum = 0.0;
        for (i, p) in points.iter().enumerate() {
            let reflected = reflect(*p, axis);
            let target = points[(shift + n - i) % n];
            sum += (reflected.x - target.x).powi(2) + (reflected.y - target.y).powi(2);
        }
        best = best.min(sum / n as f64);
    }
    best.sqrt()
}

fn centroid(points: &[Point]) -> Point {
    let n = points.len() as f64;
    let (sx, sy) = points
        .iter()
        .fold((0.0, 0.0), |(x, y), p| (x + p.x, y + p.y));
    Point::new(sx / n, sy / n)
}

fn axis_at(origin: Point, angle_degrees: f64) -> MirrorAxis {
    let t = angle_degrees.to_radians();
    MirrorAxis {
        origin,
        direction: Point::new(t.cos(), t.sin()),
    }
}

/// Find the best mirror axis (through the centroid) for an ordered contour.
///
/// Points are treated as a closed ring (as produced by mask contour
/// extraction). Coarse scan over 0..180 degrees (5 degree step) followed by a
/// fine scan (+/-5 degrees, 0.5 degree step). Deterministic.
pub fn best_mirror_axis(points: &[Point]) -> Option<SymmetryResult> {
    if points.len() < 3 {
        return None;
    }
    // Bound the O(n^2) correspondence search for dense contours.
    const MAX_SAMPLES: usize = 128;
    let step = points.len().div_ceil(MAX_SAMPLES);
    let sampled: Vec<Point> = points.iter().step_by(step).copied().collect();
    let center = centroid(&sampled);

    let mut best_angle = 0.0;
    let mut best_error = f64::INFINITY;
    let mut angle = 0.0;
    while angle < 180.0 {
        let error = axis_error(&sampled, axis_at(center, angle));
        if error < best_error {
            best_error = error;
            best_angle = angle;
        }
        angle += 5.0;
    }

    let mut refine = best_angle - 5.0;
    let stop = best_angle + 5.0;
    while refine <= stop {
        let error = axis_error(&sampled, axis_at(center, refine));
        if error < best_error {
            best_error = error;
            best_angle = refine;
        }
        refine += 0.5;
    }

    Some(SymmetryResult {
        axis: axis_at(center, best_angle),
        rms_error: best_error,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Dense ordered contour of a polygon outline (closed ring).
    fn polygon_contour(vertices: &[Point], per_edge: usize) -> Vec<Point> {
        let mut points = Vec::new();
        for i in 0..vertices.len() {
            let from = vertices[i];
            let to = vertices[(i + 1) % vertices.len()];
            for k in 0..per_edge {
                let t = k as f64 / per_edge as f64;
                points.push(Point::new(
                    from.x + (to.x - from.x) * t,
                    from.y + (to.y - from.y) * t,
                ));
            }
        }
        points
    }

    #[test]
    fn reflect_point_across_vertical_axis() {
        let axis = MirrorAxis {
            origin: Point::new(5.0, 0.0),
            direction: Point::new(0.0, 1.0),
        };
        let reflected = reflect(Point::new(2.0, 4.0), axis);
        assert!((reflected.x - 8.0).abs() < 1e-9);
        assert!((reflected.y - 4.0).abs() < 1e-9);
    }

    #[test]
    fn vertical_symmetry_is_detected_on_isosceles_triangle() {
        // Isosceles triangle: exactly one mirror axis, x = 5.
        let points = polygon_contour(
            &[
                Point::new(0.0, 0.0),
                Point::new(10.0, 0.0),
                Point::new(5.0, 6.0),
            ],
            30,
        );
        let result = best_mirror_axis(&points).expect("axis");
        assert!(result.rms_error < 0.1, "error was {}", result.rms_error);
        // Axis is vertical (direction parallel to (0, 1) up to sign).
        assert!(result.axis.direction.y.abs() > 0.99);
        assert!((result.axis.origin.x - 5.0).abs() < 0.2);
    }

    #[test]
    fn asymmetric_shape_has_large_symmetry_error() {
        // Teardrop / comma-like contour: no mirror symmetry.
        let points = polygon_contour(
            &[
                Point::new(0.0, 0.0),
                Point::new(8.0, -1.0),
                Point::new(9.0, 3.0),
                Point::new(3.0, 4.0),
                Point::new(1.0, 2.0),
            ],
            24,
        );
        let result = best_mirror_axis(&points).expect("axis");
        // Measured ~0.96; the symmetric case is ~0.0.
        assert!(result.rms_error > 0.5, "error was {}", result.rms_error);
    }

    #[test]
    fn too_few_points_returns_none() {
        assert!(best_mirror_axis(&[Point::new(0.0, 0.0), Point::new(1.0, 1.0)]).is_none());
    }
}
