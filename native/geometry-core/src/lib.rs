//! Deterministic geometry core for VectorForge.
//!
//! Phase 0 primitives only. The full engine (primitive detection, Bézier
//! fitting, symmetry, constraints, topology) is specified in
//! docs/07_VECTOR_GEOMETRY_ENGINE.md.

#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Point {
    pub x: f64,
    pub y: f64,
}

impl Point {
    pub const fn new(x: f64, y: f64) -> Self {
        Self { x, y }
    }

    pub fn distance_to(self, other: Point) -> f64 {
        ((self.x - other.x).powi(2) + (self.y - other.y).powi(2)).sqrt()
    }
}

/// Arithmetic mean of a point set (the origin for an empty set).
pub fn centroid(points: &[Point]) -> Point {
    if points.is_empty() {
        return Point::new(0.0, 0.0);
    }
    let n = points.len() as f64;
    let (sx, sy) = points
        .iter()
        .fold((0.0, 0.0), |(x, y), p| (x + p.x, y + p.y));
    Point::new(sx / n, sy / n)
}

#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Circle {
    pub center: Point,
    pub radius: f64,
}

impl Circle {
    pub const fn new(center: Point, radius: f64) -> Self {
        Self { center, radius }
    }

    pub fn contains(self, point: Point) -> bool {
        self.center.distance_to(point) <= self.radius
    }

    pub fn circumference(self) -> f64 {
        2.0 * std::f64::consts::PI * self.radius
    }
}

#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Bounds {
    pub min_x: f64,
    pub min_y: f64,
    pub max_x: f64,
    pub max_y: f64,
}

pub mod bezier;
pub mod constraints;
pub mod ellipse;
pub mod primitives;
pub mod simplify;
pub mod symmetry;
pub use bezier::{
    dense_corner_indices, fit_bezier, fit_bezier_with_corner_indices, fit_bezier_with_corners,
    fit_closed_contour, CubicBezier,
};
pub use constraints::{solve, Constraint, SolveReport};
pub use ellipse::{ellipse_rms_error, fit_ellipse, Ellipse};
pub use primitives::{detect_primitive, fit_circle, fit_line, Line, Primitive};
pub use simplify::{
    detect_polygon, douglas_peucker, douglas_peucker_indices, is_closed, perimeter, polygon_area,
};
pub use symmetry::{best_mirror_axis, reflect, MirrorAxis, SymmetryResult};

impl Bounds {
    pub fn of_circle(circle: Circle) -> Self {
        Self {
            min_x: circle.center.x - circle.radius,
            min_y: circle.center.y - circle.radius,
            max_x: circle.center.x + circle.radius,
            max_y: circle.center.y + circle.radius,
        }
    }

    pub fn width(&self) -> f64 {
        self.max_x - self.min_x
    }

    pub fn height(&self) -> f64 {
        self.max_y - self.min_y
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn circle_contains_point_inside_and_on_edge() {
        let circle = Circle::new(Point::new(0.0, 0.0), 10.0);
        assert!(circle.contains(Point::new(3.0, 4.0)));
        assert!(circle.contains(Point::new(10.0, 0.0)));
        assert!(!circle.contains(Point::new(10.1, 0.0)));
    }

    #[test]
    fn bounds_of_circle_are_symmetric() {
        let bounds = Bounds::of_circle(Circle::new(Point::new(5.0, 5.0), 2.0));
        assert_eq!(bounds.width(), 4.0);
        assert_eq!(bounds.height(), 4.0);
        assert_eq!(bounds.min_x, 3.0);
        assert_eq!(bounds.max_y, 7.0);
    }
}
