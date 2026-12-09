//! Primitive detection: recover exact geometric shapes from sampled contours.
//!
//! Input is typically a contour extracted from a segmentation mask.
//! Output is an exact primitive (circle, line) when the points fit within a
//! tolerance, so reconstruction produces editable geometry instead of
//! hundreds of polyline nodes.

use crate::ellipse::{ellipse_rms_error, fit_ellipse, Ellipse};
use crate::{Circle, Point};

/// A straight line defined by a point and a unit direction.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Line {
    pub origin: Point,
    pub direction: Point,
}

impl Line {
    /// Perpendicular distance from `point` to the infinite line.
    pub fn distance_to(self, point: Point) -> f64 {
        let dx = point.x - self.origin.x;
        let dy = point.y - self.origin.y;
        (dx * self.direction.y - dy * self.direction.x).abs()
    }
}

/// Detected primitive with its fit quality.
#[derive(Debug, Clone, Copy, PartialEq)]
pub enum Primitive {
    Circle { circle: Circle, rms_error: f64 },
    Line { line: Line, max_deviation: f64 },
    Ellipse { ellipse: Ellipse, rms_error: f64 },
}

fn centroid(points: &[Point]) -> Point {
    let n = points.len() as f64;
    let sum_x: f64 = points.iter().map(|p| p.x).sum();
    let sum_y: f64 = points.iter().map(|p| p.y).sum();
    Point::new(sum_x / n, sum_y / n)
}

fn bounding_box(points: &[Point]) -> (f64, f64, f64, f64) {
    points.iter().fold(
        (f64::MAX, f64::MAX, f64::MIN, f64::MIN),
        |(min_x, min_y, max_x, max_y), p| {
            (
                min_x.min(p.x),
                min_y.min(p.y),
                max_x.max(p.x),
                max_y.max(p.y),
            )
        },
    )
}

fn solve_3x3(m: [[f64; 3]; 3], rhs: [f64; 3]) -> Option<[f64; 3]> {
    let det = |a: [[f64; 3]; 3]| {
        a[0][0] * (a[1][1] * a[2][2] - a[1][2] * a[2][1])
            - a[0][1] * (a[1][0] * a[2][2] - a[1][2] * a[2][0])
            + a[0][2] * (a[1][0] * a[2][1] - a[1][1] * a[2][0])
    };
    let d = det(m);
    if d.abs() < 1e-12 {
        return None;
    }
    let mut result = [0.0; 3];
    for i in 0..3 {
        let mut mi = m;
        for row in 0..3 {
            mi[row][i] = rhs[row];
        }
        result[i] = det(mi) / d;
    }
    Some(result)
}

/// Least-squares circle fit (Kasa algebraic method).
///
/// Returns `None` for degenerate input (fewer than 3 points, collinear
/// points or non-positive radius).
pub fn fit_circle(points: &[Point]) -> Option<Circle> {
    if points.len() < 3 {
        return None;
    }
    let (mut sx, mut sy, mut sxx, mut syy, mut sxy) = (0.0, 0.0, 0.0, 0.0, 0.0);
    let mut sz = 0.0;
    let mut sxz = 0.0;
    let mut syz = 0.0;
    for p in points {
        let z = p.x * p.x + p.y * p.y;
        sx += p.x;
        sy += p.y;
        sxx += p.x * p.x;
        syy += p.y * p.y;
        sxy += p.x * p.y;
        sz += z;
        sxz += p.x * z;
        syz += p.y * z;
    }
    let n = points.len() as f64;
    let matrix = [[sxx, sxy, sx], [sxy, syy, sy], [sx, sy, n]];
    let rhs = [-sxz, -syz, -sz];
    let [d, e, f] = solve_3x3(matrix, rhs)?;

    let center = Point::new(-d / 2.0, -e / 2.0);
    let radius_sq = center.x * center.x + center.y * center.y - f;
    if radius_sq <= 0.0 {
        return None;
    }
    Some(Circle::new(center, radius_sq.sqrt()))
}

/// Root-mean-square radial error of points against a circle.
pub fn circle_rms_error(circle: Circle, points: &[Point]) -> f64 {
    if points.is_empty() {
        return f64::INFINITY;
    }
    let sum: f64 = points
        .iter()
        .map(|p| {
            let err = circle.center.distance_to(*p) - circle.radius;
            err * err
        })
        .sum();
    (sum / points.len() as f64).sqrt()
}

/// Total-least-squares line fit (principal component through the centroid).
pub fn fit_line(points: &[Point]) -> Option<Line> {
    if points.len() < 2 {
        return None;
    }
    let c = centroid(points);
    let (mut sxx, mut syy, mut sxy) = (0.0, 0.0, 0.0);
    for p in points {
        let dx = p.x - c.x;
        let dy = p.y - c.y;
        sxx += dx * dx;
        syy += dy * dy;
        sxy += dx * dy;
    }
    if sxx + syy < 1e-12 {
        return None; // all points coincide
    }
    // Principal eigenvector of the covariance matrix.
    let theta = 0.5 * (2.0 * sxy).atan2(sxx - syy);
    let direction = Point::new(theta.cos(), theta.sin());
    Some(Line {
        origin: c,
        direction,
    })
}

/// Maximum perpendicular distance of points from a line.
pub fn line_max_deviation(line: Line, points: &[Point]) -> f64 {
    points
        .iter()
        .map(|p| line.distance_to(*p))
        .fold(0.0_f64, f64::max)
}

/// Absolute area enclosed by a polygon (shoelace formula).
fn polygon_area(points: &[Point]) -> f64 {
    let mut sum = 0.0;
    for (i, point) in points.iter().enumerate() {
        let next = points[(i + 1) % points.len()];
        sum += point.x * next.y - next.x * point.y;
    }
    sum.abs() / 2.0
}

/// Largest angular gap between consecutive points around `center`.
///
/// A complete contour covers the circle evenly; an arc leaves one large gap.
fn max_angular_gap(points: &[Point], center: Point) -> f64 {
    if points.len() < 2 {
        return std::f64::consts::TAU;
    }
    let mut angles: Vec<f64> = points
        .iter()
        .map(|p| (p.y - center.y).atan2(p.x - center.x))
        .collect();
    angles.sort_by(|a, b| a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal));
    let mut largest: f64 = 0.0;
    for i in 0..angles.len() {
        let next = if i + 1 < angles.len() {
            angles[i + 1]
        } else {
            angles[0] + std::f64::consts::TAU
        };
        largest = largest.max(next - angles[i]);
    }
    largest
}

/// Detect the best primitive for a contour within `tolerance` (same unit as
/// the coordinates).
///
/// Lines are tried first: collinear points can otherwise be fitted by a
/// huge circle with deceptively small error. Circles come before ellipses
/// (a circle is a special ellipse and should stay a circle).
pub fn detect_primitive(points: &[Point], tolerance: f64) -> Option<Primitive> {
    if points.len() < 2 {
        return None;
    }
    if let Some(line) = fit_line(points) {
        let max_deviation = line_max_deviation(line, points);
        if max_deviation <= tolerance {
            return Some(Primitive::Line {
                line,
                max_deviation,
            });
        }
    }
    if points.len() >= 3 {
        // Primitive fitting needs a densely sampled contour. A contour that
        // was reduced to its four corners (a thin stroke, a rectangle) has all
        // corners on one circle, so it would fit a circle with zero error and
        // a radius far larger than the stroke. Requiring eight samples keeps
        // rectangles and stems in the polygon stage.
        let (min_x, min_y, max_x, max_y) = bounding_box(points);
        let width = max_x - min_x;
        let height = max_y - min_y;
        let extent = width.max(height).max(1e-9);
        let aspect = width.min(height) / extent;

        if points.len() >= 8 {
            if let Some(circle) = fit_circle(points) {
                let rms_error = circle_rms_error(circle, points);
                // A full circle has a square bounding box and its radius is
                // half of it. This rejects a deceptively good fit to a short
                // arc or to a degenerate contour.
                //
                // A thin arc or ring also fits a circle with tiny radial
                // error (all its points sit near one radius) but encloses far
                // less than the circle: filling the fit painted over the
                // whole plate behind a broken ring (a logo's inner circle
                // interrupted by the steak). Require most of the fitted
                // circle's area and no large angular gap, so only a contour
                // that actually goes all the way around becomes a circle.
                let fill_ratio =
                    polygon_area(points) / (std::f64::consts::PI * circle.radius * circle.radius);
                let gap = max_angular_gap(points, circle.center);
                if aspect >= 0.75
                    && fill_ratio >= 0.9
                    && gap <= 0.9
                    && (circle.radius - extent / 2.0).abs() <= tolerance + 0.02 * extent
                    && rms_error <= tolerance
                {
                    return Some(Primitive::Circle { circle, rms_error });
                }
            }
            if let Some(ellipse) = fit_ellipse(points) {
                let rms_error = ellipse_rms_error(ellipse, points);
                // A true ellipse fills its own bounding box: the axis-aligned
                // extent of the rotated ellipse equals the point bbox. A `D`
                // with a straight stem reduces to two corner points and can
                // otherwise be fitted by an oversized ellipse, rounding the
                // stem away.
                let cos = ellipse.rotation.cos().abs();
                let sin = ellipse.rotation.sin().abs();
                let half_width = ((ellipse.rx * cos).powi(2) + (ellipse.ry * sin).powi(2)).sqrt();
                let half_height = ((ellipse.rx * sin).powi(2) + (ellipse.ry * cos).powi(2)).sqrt();
                let allowance = tolerance + 0.05 * extent;
                let fills_bbox = (half_width - width / 2.0).abs() <= allowance
                    && (half_height - height / 2.0).abs() <= allowance;
                let center_inside = ellipse.center.x >= min_x - tolerance
                    && ellipse.center.x <= max_x + tolerance
                    && ellipse.center.y >= min_y - tolerance
                    && ellipse.center.y <= max_y + tolerance;
                // Same arc/ring guard as for circles, in ellipse space.
                let fill_ratio =
                    polygon_area(points) / (std::f64::consts::PI * ellipse.rx * ellipse.ry);
                let gap = max_angular_gap(
                    &points
                        .iter()
                        .map(|p| {
                            Point::new(
                                (p.x - ellipse.center.x) / ellipse.rx.max(1e-9),
                                (p.y - ellipse.center.y) / ellipse.ry.max(1e-9),
                            )
                        })
                        .collect::<Vec<_>>(),
                    Point::new(0.0, 0.0),
                );
                if rms_error <= tolerance
                    && fill_ratio >= 0.9
                    && gap <= 0.9
                    && fills_bbox
                    && center_inside
                {
                    return Some(Primitive::Ellipse { ellipse, rms_error });
                }
            }
        }
    }
    None
}

#[cfg(test)]
mod tests {
    use super::*;

    fn circle_points(cx: f64, cy: f64, r: f64, n: usize, noise: f64) -> Vec<Point> {
        (0..n)
            .map(|i| {
                let t = i as f64 / n as f64 * std::f64::consts::TAU;
                // Deterministic pseudo-noise so the test is reproducible.
                let jitter = noise * ((i * 37 % 7) as f64 - 3.0) / 3.0;
                Point::new(cx + (r + jitter) * t.cos(), cy + (r + jitter) * t.sin())
            })
            .collect()
    }

    #[test]
    fn circle_is_recovered_from_noisy_points() {
        let points = circle_points(120.0, 80.0, 42.0, 64, 0.5);
        let circle = fit_circle(&points).expect("circle fit");
        assert!((circle.center.x - 120.0).abs() < 0.5);
        assert!((circle.center.y - 80.0).abs() < 0.5);
        assert!((circle.radius - 42.0).abs() < 0.5);
    }

    #[test]
    fn line_is_recovered_from_collinear_points() {
        let points: Vec<Point> = (0..10)
            .map(|i| Point::new(i as f64, 2.0 * i as f64 + 1.0))
            .collect();
        let line = fit_line(&points).expect("line fit");
        assert!(line_max_deviation(line, &points) < 1e-9);
    }

    #[test]
    fn detect_prefers_line_for_collinear_points() {
        let points: Vec<Point> = (0..20).map(|i| Point::new(i as f64, 0.0)).collect();
        match detect_primitive(&points, 0.1) {
            Some(Primitive::Line { .. }) => {}
            other => panic!("expected line, got {other:?}"),
        }
    }

    #[test]
    fn detect_returns_circle_for_round_contour() {
        let points = circle_points(0.0, 0.0, 10.0, 48, 0.05);
        match detect_primitive(&points, 0.2) {
            Some(Primitive::Circle { circle, .. }) => {
                assert!((circle.radius - 10.0).abs() < 0.1);
            }
            other => panic!("expected circle, got {other:?}"),
        }
    }

    #[test]
    fn four_corner_strip_is_not_a_circle() {
        // A thin stem reduced to its four corners: all corners lie exactly on
        // one circle, so the fit has zero error. It must stay a polygon; a
        // circle here covered the letter it belonged to.
        let strip = [
            Point::new(0.0, 0.0),
            Point::new(4.0, 0.0),
            Point::new(4.0, 34.0),
            Point::new(0.0, 34.0),
        ];
        assert!(
            detect_primitive(&strip, 0.75).is_none(),
            "a four-corner strip must not become a primitive"
        );
    }

    #[test]
    fn thin_arc_is_not_a_circle() {
        // A 270-degree arc (a logo's inner ring interrupted by other artwork)
        // has tiny radial error but encloses only the circular segment.
        // Filling the fitted circle painted over the whole plate.
        let points: Vec<Point> = (0..96)
            .map(|i| {
                let t = i as f64 / 96.0 * std::f64::consts::TAU * 0.75;
                Point::new(100.0 * t.cos(), 100.0 * t.sin())
            })
            .collect();
        assert!(
            detect_primitive(&points, 0.5).is_none(),
            "an open arc must not become a filled primitive"
        );
    }

    #[test]
    fn thin_ring_contour_is_not_a_circle() {
        // A one-pixel-thick ring traced as a single contour (outer boundary
        // out, inner boundary back): every point is within a couple of pixels
        // of one radius, but the enclosed area is only the thin band.
        let mut points = Vec::new();
        for i in 0..64 {
            let t = i as f64 / 64.0 * std::f64::consts::TAU;
            points.push(Point::new(100.0 * t.cos(), 100.0 * t.sin()));
        }
        for i in (0..64).rev() {
            let t = i as f64 / 64.0 * std::f64::consts::TAU;
            points.push(Point::new(96.0 * t.cos(), 96.0 * t.sin()));
        }
        points.push(points[0]);
        assert!(
            detect_primitive(&points, 3.0).is_none(),
            "a thin ring must not become a filled circle"
        );
    }

    #[test]
    fn detect_returns_ellipse_for_oval_contour() {
        let points: Vec<Point> = (0..64)
            .map(|i| {
                let t = i as f64 / 64.0 * std::f64::consts::TAU;
                Point::new(40.0 * t.cos(), 15.0 * t.sin())
            })
            .collect();
        match detect_primitive(&points, 0.5) {
            Some(Primitive::Ellipse { ellipse, .. }) => {
                let (major, minor) = if ellipse.rx >= ellipse.ry {
                    (ellipse.rx, ellipse.ry)
                } else {
                    (ellipse.ry, ellipse.rx)
                };
                assert!((major - 40.0).abs() < 0.5, "major was {major}");
                assert!((minor - 15.0).abs() < 0.5, "minor was {minor}");
            }
            other => panic!("expected ellipse, got {other:?}"),
        }
    }

    #[test]
    fn letter_d_straight_stem_is_not_an_ellipse() {
        // A `D` traced at low resolution: the straight left stem survives as
        // just its two corners, the rest is a curved bowl. A free ellipse fit
        // touched those corners and the bowl, then rounded the stem away.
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

        assert!(
            detect_primitive(&points, 0.75).is_none(),
            "a letter D must not become an ellipse"
        );
    }

    #[test]
    fn detect_returns_none_for_irregular_contour() {
        // Dense irregular hexagon: not a line, circle or ellipse.
        let vertices = [
            Point::new(0.0, 0.0),
            Point::new(8.0, 0.0),
            Point::new(9.0, 3.0),
            Point::new(4.0, 4.0),
            Point::new(5.0, 9.0),
            Point::new(1.0, 6.0),
        ];
        let mut points = Vec::new();
        for i in 0..vertices.len() {
            let from = vertices[i];
            let to = vertices[(i + 1) % vertices.len()];
            for k in 0..6 {
                let t = k as f64 / 6.0;
                points.push(Point::new(
                    from.x + (to.x - from.x) * t,
                    from.y + (to.y - from.y) * t,
                ));
            }
        }
        assert!(detect_primitive(&points, 0.1).is_none());
    }

    #[test]
    fn degenerate_input_returns_none() {
        assert!(fit_circle(&[]).is_none());
        assert!(fit_circle(&[Point::new(0.0, 0.0), Point::new(1.0, 1.0)]).is_none());
        assert!(fit_line(&[Point::new(3.0, 3.0), Point::new(3.0, 3.0)]).is_none());
    }
}
