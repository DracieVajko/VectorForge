//! Polyline simplification and polygon detection.
//!
//! Contours extracted from masks are dense pixel chains. Before primitive
//! fitting we simplify them (Douglas-Peucker) and, when the result has few
//! vertices, treat the contour as an editable polygon.

use crate::Point;

/// Squared distance from `p` to the segment `a..b` (handles `a == b`).
fn squared_distance_to_segment(p: Point, a: Point, b: Point) -> f64 {
    let dx = b.x - a.x;
    let dy = b.y - a.y;
    let len_sq = dx * dx + dy * dy;
    if len_sq < 1e-12 {
        return (p.x - a.x).powi(2) + (p.y - a.y).powi(2);
    }
    let t = (((p.x - a.x) * dx + (p.y - a.y) * dy) / len_sq).clamp(0.0, 1.0);
    let proj = Point::new(a.x + t * dx, a.y + t * dy);
    (p.x - proj.x).powi(2) + (p.y - proj.y).powi(2)
}

/// Douglas-Peucker simplification. Iterative (explicit stack) so very long
/// contours cannot overflow the call stack.
pub fn douglas_peucker(points: &[Point], tolerance: f64) -> Vec<Point> {
    douglas_peucker_indices(points, tolerance)
        .into_iter()
        .map(|index| points[index])
        .collect()
}

/// Douglas-Peucker simplification that returns the kept **original indices**.
///
/// Corner detection needs to map simplified vertices back onto the dense
/// contour, so a sharp turn can be told apart from a rounded arc.
pub fn douglas_peucker_indices(points: &[Point], tolerance: f64) -> Vec<usize> {
    if points.len() <= 2 {
        return (0..points.len()).collect();
    }
    let last = points.len() - 1;
    let mut keep = vec![false; points.len()];
    keep[0] = true;
    keep[last] = true;

    let mut stack = vec![(0usize, last)];
    while let Some((start, end)) = stack.pop() {
        let mut max_dist_sq = 0.0;
        let mut index = start;
        for i in (start + 1)..end {
            let d = squared_distance_to_segment(points[i], points[start], points[end]);
            if d > max_dist_sq {
                max_dist_sq = d;
                index = i;
            }
        }
        if max_dist_sq > tolerance * tolerance {
            keep[index] = true;
            stack.push((start, index));
            stack.push((index, end));
        }
    }

    keep.iter()
        .enumerate()
        .filter(|(_, kept)| **kept)
        .map(|(index, _)| index)
        .collect()
}

/// True when the polyline's first and last points coincide within `tolerance`.
pub fn is_closed(points: &[Point], tolerance: f64) -> bool {
    points.len() >= 4 && points[0].distance_to(*points.last().expect("non-empty")) <= tolerance
}

/// Signed polygon area (shoelace). Positive for counter-clockwise in a
/// y-up coordinate system; the sign is meaningful, the magnitude is the area.
pub fn polygon_area(points: &[Point]) -> f64 {
    if points.len() < 3 {
        return 0.0;
    }
    let mut sum = 0.0;
    for i in 0..points.len() {
        let a = points[i];
        let b = points[(i + 1) % points.len()];
        sum += a.x * b.y - b.x * a.y;
    }
    sum / 2.0
}

/// Polyline length, optionally including the closing edge.
pub fn perimeter(points: &[Point], closed: bool) -> f64 {
    let mut sum: f64 = points.windows(2).map(|w| w[0].distance_to(w[1])).sum();
    if closed && points.len() > 1 {
        sum += points[points.len() - 1].distance_to(points[0]);
    }
    sum
}

fn centroid(points: &[Point]) -> Point {
    let n = points.len() as f64;
    let (sx, sy) = points
        .iter()
        .fold((0.0, 0.0), |(x, y), p| (x + p.x, y + p.y));
    Point::new(sx / n, sy / n)
}

/// Detect a closed contour as an editable polygon.
///
/// Returns the vertex list (without the duplicated closing point) when the
/// contour is closed and simplifies to between 3 and `max_vertices` corners.
pub fn detect_polygon(points: &[Point], tolerance: f64, max_vertices: usize) -> Option<Vec<Point>> {
    if !is_closed(points, tolerance.max(1e-9)) {
        return None;
    }
    let ring = &points[..points.len() - 1];
    if ring.len() < 3 {
        return None;
    }

    // Rotate the ring so it starts at the point farthest from the centroid:
    // Douglas-Peucker depends on the start point, this makes it stable.
    let c = centroid(ring);
    let start = ring
        .iter()
        .enumerate()
        .max_by(|(_, a), (_, b)| {
            a.distance_to(c)
                .partial_cmp(&b.distance_to(c))
                .unwrap_or(std::cmp::Ordering::Equal)
        })
        .map(|(i, _)| i)?;
    let mut rotated: Vec<Point> = ring[start..].to_vec();
    rotated.extend_from_slice(&ring[..start]);
    rotated.push(rotated[0]);

    let mut simplified = douglas_peucker(&rotated, tolerance);
    simplified.pop(); // drop the closing duplicate

    if (3..=max_vertices).contains(&simplified.len()) {
        Some(simplified)
    } else {
        None
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn douglas_peucker_keeps_a_spike() {
        let points = vec![
            Point::new(0.0, 0.0),
            Point::new(1.0, 0.0),
            Point::new(2.0, 3.0), // spike
            Point::new(3.0, 0.0),
            Point::new(4.0, 0.0),
        ];
        let simplified = douglas_peucker(&points, 1.0);
        assert_eq!(
            simplified,
            vec![
                Point::new(0.0, 0.0),
                Point::new(2.0, 3.0),
                Point::new(4.0, 0.0)
            ]
        );
    }

    #[test]
    fn douglas_peucker_collapses_collinear_points() {
        let points: Vec<Point> = (0..=10).map(|i| Point::new(i as f64, 0.0)).collect();
        assert_eq!(
            douglas_peucker(&points, 0.1),
            vec![Point::new(0.0, 0.0), Point::new(10.0, 0.0)]
        );
    }

    #[test]
    fn closed_detection() {
        let square = vec![
            Point::new(0.0, 0.0),
            Point::new(10.0, 0.0),
            Point::new(10.0, 10.0),
            Point::new(0.0, 10.0),
            Point::new(0.0, 0.0),
        ];
        assert!(is_closed(&square, 0.5));
        assert!(!is_closed(&square[..3], 0.5));
    }

    #[test]
    fn polygon_area_of_square() {
        let square = vec![
            Point::new(0.0, 0.0),
            Point::new(10.0, 0.0),
            Point::new(10.0, 10.0),
            Point::new(0.0, 10.0),
        ];
        assert!((polygon_area(&square).abs() - 100.0) < 1e-9);
    }

    #[test]
    fn detect_polygon_finds_four_corners_of_a_dense_square() {
        let mut contour = Vec::new();
        let side = |from: Point, to: Point, n: usize| {
            (0..n)
                .map(|i| {
                    let t = i as f64 / n as f64;
                    Point::new(from.x + (to.x - from.x) * t, from.y + (to.y - from.y) * t)
                })
                .collect::<Vec<_>>()
        };
        let corners = [
            Point::new(0.0, 0.0),
            Point::new(20.0, 0.0),
            Point::new(20.0, 20.0),
            Point::new(0.0, 20.0),
        ];
        for i in 0..4 {
            contour.extend(side(corners[i], corners[(i + 1) % 4], 25));
        }
        contour.push(corners[0]);

        let polygon = detect_polygon(&contour, 0.5, 8).expect("polygon");
        assert_eq!(polygon.len(), 4);
    }

    #[test]
    fn detect_polygon_rejects_open_contour() {
        let points = vec![
            Point::new(0.0, 0.0),
            Point::new(1.0, 0.0),
            Point::new(1.0, 1.0),
        ];
        assert!(detect_polygon(&points, 0.1, 8).is_none());
    }
}
