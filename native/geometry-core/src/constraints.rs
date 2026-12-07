//! Geometric constraint solver.
//!
//! Constraints are relations the user (or a design profile) declares to be
//! intentional: equal radii, alignment, mirror pairs. The solver performs
//! iterative projection: each pass minimally adjusts the objects to satisfy
//! every constraint, until the largest residual is within tolerance.
//!
//! Constraints are always optional input: nothing here is applied
//! automatically. See docs/07_VECTOR_GEOMETRY_ENGINE.md.

use crate::{reflect, Circle, MirrorAxis, Point};

/// A relation between indexed objects in the document.
#[derive(Debug, Clone, Copy, PartialEq)]
pub enum Constraint {
    /// Two circles must have the same radius.
    EqualRadius { a: usize, b: usize },
    /// Two circles must share the same center x coordinate.
    SameCenterX { a: usize, b: usize },
    /// Two circles must share the same center y coordinate.
    SameCenterY { a: usize, b: usize },
    /// Circle `b` must be the mirror image of circle `a` across `axis`.
    Mirror {
        a: usize,
        b: usize,
        axis: MirrorAxis,
    },
    /// Three circles must be evenly spaced along x (a, b, c in order).
    EqualSpacingX { a: usize, b: usize, c: usize },
}

impl Constraint {
    /// Residual (0 = satisfied). `None` when an index is out of range.
    pub fn residual(&self, circles: &[Circle]) -> Option<f64> {
        match *self {
            Constraint::EqualRadius { a, b } => {
                Some((circles.get(a)?.radius - circles.get(b)?.radius).abs())
            }
            Constraint::SameCenterX { a, b } => {
                Some((circles.get(a)?.center.x - circles.get(b)?.center.x).abs())
            }
            Constraint::SameCenterY { a, b } => {
                Some((circles.get(a)?.center.y - circles.get(b)?.center.y).abs())
            }
            Constraint::Mirror { a, b, axis } => {
                let ca = circles.get(a)?;
                let cb = circles.get(b)?;
                let reflected = reflect(ca.center, axis);
                Some(
                    reflected
                        .distance_to(cb.center)
                        .max((ca.radius - cb.radius).abs()),
                )
            }
            Constraint::EqualSpacingX { a, b, c } => {
                let xa = circles.get(a)?.center.x;
                let xb = circles.get(b)?.center.x;
                let xc = circles.get(c)?.center.x;
                Some(((xa + xc) / 2.0 - xb).abs())
            }
        }
    }

    /// Minimal adjustment of the involved objects towards satisfaction.
    fn project(&self, circles: &mut [Circle]) {
        match *self {
            Constraint::EqualRadius { a, b } => {
                if let Some([ca, cb]) = pair(circles, a, b) {
                    let mean = (ca.radius + cb.radius) / 2.0;
                    ca.radius = mean;
                    cb.radius = mean;
                }
            }
            Constraint::SameCenterX { a, b } => {
                if let Some([ca, cb]) = pair(circles, a, b) {
                    let mean = (ca.center.x + cb.center.x) / 2.0;
                    ca.center.x = mean;
                    cb.center.x = mean;
                }
            }
            Constraint::SameCenterY { a, b } => {
                if let Some([ca, cb]) = pair(circles, a, b) {
                    let mean = (ca.center.y + cb.center.y) / 2.0;
                    ca.center.y = mean;
                    cb.center.y = mean;
                }
            }
            Constraint::Mirror { a, b, axis } => {
                if a == b || a >= circles.len() || b >= circles.len() {
                    return;
                }
                let reflected = reflect(circles[a].center, axis);
                let target = Point::new(
                    (circles[b].center.x + reflected.x) / 2.0,
                    (circles[b].center.y + reflected.y) / 2.0,
                );
                circles[b].center = target;
                circles[a].center = reflect(target, axis);
                let mean = (circles[a].radius + circles[b].radius) / 2.0;
                circles[a].radius = mean;
                circles[b].radius = mean;
            }
            Constraint::EqualSpacingX { a, b, c } => {
                if a >= circles.len() || b >= circles.len() || c >= circles.len() {
                    return;
                }
                // Least-squares projection: residual r = (xa + xc)/2 - xb,
                // gradient (1/2, -1, 1/2), |grad|^2 = 3/2.
                let xa = circles[a].center.x;
                let xb = circles[b].center.x;
                let xc = circles[c].center.x;
                let r = (xa + xc) / 2.0 - xb;
                circles[a].center.x = xa - r / 3.0;
                circles[b].center.x = xb + 2.0 * r / 3.0;
                circles[c].center.x = xc - r / 3.0;
            }
        }
    }
}

/// Two distinct mutable references, or `None` for equal/out-of-range indices.
fn pair(circles: &mut [Circle], a: usize, b: usize) -> Option<[&mut Circle; 2]> {
    if a == b || a >= circles.len() || b >= circles.len() {
        return None;
    }
    let (lo, hi) = if a < b { (a, b) } else { (b, a) };
    let (left, right) = circles.split_at_mut(hi);
    let first = &mut left[lo];
    let second = &mut right[0];
    if a < b {
        Some([first, second])
    } else {
        Some([second, first])
    }
}

/// Result of a solve pass.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct SolveReport {
    pub iterations: usize,
    pub max_residual: f64,
    pub converged: bool,
}

/// Solve constraints by iterative projection.
///
/// Constraints referencing out-of-range objects are ignored. Returns a
/// report instead of panicking so callers can show the residual to the user.
pub fn solve(
    circles: &mut [Circle],
    constraints: &[Constraint],
    max_iterations: usize,
    tolerance: f64,
) -> SolveReport {
    let mut iterations = 0;
    let mut max_residual = 0.0;

    for _ in 0..max_iterations.max(1) {
        iterations += 1;
        for constraint in constraints {
            constraint.project(circles);
        }
        max_residual = constraints
            .iter()
            .filter_map(|c| c.residual(circles))
            .fold(0.0_f64, f64::max);
        if max_residual <= tolerance {
            return SolveReport {
                iterations,
                max_residual,
                converged: true,
            };
        }
    }

    SolveReport {
        iterations,
        max_residual,
        converged: max_residual <= tolerance,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn circle(x: f64, y: f64, r: f64) -> Circle {
        Circle::new(Point::new(x, y), r)
    }

    #[test]
    fn equal_radius_converges_to_mean() {
        let mut circles = [circle(0.0, 0.0, 10.0), circle(5.0, 5.0, 20.0)];
        let report = solve(
            &mut circles,
            &[Constraint::EqualRadius { a: 0, b: 1 }],
            50,
            1e-9,
        );
        assert!(report.converged);
        assert!((circles[0].radius - 15.0).abs() < 1e-9);
        assert!((circles[1].radius - 15.0).abs() < 1e-9);
        // Centers untouched.
        assert_eq!(circles[0].center, Point::new(0.0, 0.0));
    }

    #[test]
    fn same_center_aligns_both_axes() {
        let mut circles = [circle(0.0, 10.0, 1.0), circle(8.0, 2.0, 1.0)];
        let constraints = [
            Constraint::SameCenterX { a: 0, b: 1 },
            Constraint::SameCenterY { a: 0, b: 1 },
        ];
        let report = solve(&mut circles, &constraints, 50, 1e-9);
        assert!(report.converged);
        assert!((circles[0].center.x - 4.0).abs() < 1e-9);
        assert!((circles[0].center.y - 6.0).abs() < 1e-9);
        assert_eq!(circles[0].center, circles[1].center);
    }

    #[test]
    fn mirror_makes_b_the_reflection_of_a() {
        let axis = MirrorAxis {
            origin: Point::new(5.0, 0.0),
            direction: Point::new(0.0, 1.0),
        };
        let mut circles = [circle(2.0, 3.0, 4.0), circle(0.0, 0.0, 8.0)];
        let report = solve(
            &mut circles,
            &[Constraint::Mirror { a: 0, b: 1, axis }],
            50,
            1e-9,
        );
        assert!(report.converged);
        let expected = reflect(circles[0].center, axis);
        assert!(expected.distance_to(circles[1].center) < 1e-9);
        assert!((circles[0].radius - circles[1].radius).abs() < 1e-9);
    }

    #[test]
    fn equal_spacing_x_distributes_correction() {
        let mut circles = [
            circle(0.0, 0.0, 1.0),
            circle(10.0, 0.0, 1.0),
            circle(10.0, 0.0, 1.0),
        ];
        let report = solve(
            &mut circles,
            &[Constraint::EqualSpacingX { a: 0, b: 1, c: 2 }],
            50,
            1e-9,
        );
        assert!(report.converged);
        let mid = (circles[0].center.x + circles[2].center.x) / 2.0;
        assert!((circles[1].center.x - mid).abs() < 1e-9);
    }

    #[test]
    fn combined_constraints_converge() {
        let axis = MirrorAxis {
            origin: Point::new(0.0, 0.0),
            direction: Point::new(1.0, 0.0), // horizontal axis
        };
        let mut circles = [
            circle(1.0, 2.0, 3.0),
            circle(5.0, 7.0, 9.0),
            circle(-4.0, 1.0, 2.0),
        ];
        let constraints = [
            Constraint::EqualRadius { a: 0, b: 1 },
            Constraint::Mirror { a: 0, b: 2, axis },
        ];
        let report = solve(&mut circles, &constraints, 200, 1e-6);
        assert!(report.converged, "residual {}", report.max_residual);
        assert!((circles[0].radius - circles[1].radius).abs() < 1e-6);
        let reflected = reflect(circles[0].center, axis);
        assert!(reflected.distance_to(circles[2].center) < 1e-6);
    }

    #[test]
    fn out_of_range_indices_are_ignored() {
        let mut circles = [circle(0.0, 0.0, 1.0)];
        let report = solve(
            &mut circles,
            &[Constraint::EqualRadius { a: 0, b: 99 }],
            10,
            1e-9,
        );
        assert_eq!(report.max_residual, 0.0);
        assert!(report.converged);
    }
}
