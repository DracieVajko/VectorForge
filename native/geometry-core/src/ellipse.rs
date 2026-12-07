//! Least-squares ellipse fitting (Halir & Flusser direct method).
//!
//! Fits a general conic with the ellipse-specific constraint
//! `4ac - b² = 1`, which guarantees an ellipse instead of a hyperbola or
//! parabola. Used to recover exact ellipses from sampled contours.

use crate::Point;

/// Axis-aligned-in-local-frame ellipse: center, semi-axes and rotation
/// (radians, direction of the major axis `rx`, meaningful modulo π).
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Ellipse {
    pub center: Point,
    pub rx: f64,
    pub ry: f64,
    pub rotation: f64,
}

impl Ellipse {
    pub fn new(center: Point, rx: f64, ry: f64, rotation: f64) -> Self {
        Self {
            center,
            rx,
            ry,
            rotation,
        }
    }

    /// Approximate distance from a point to the ellipse (parametric nearest
    /// point approximation, mapping the point to the ellipse's local frame).
    pub fn distance_to(self, point: Point) -> f64 {
        let (cos, sin) = (self.rotation.cos(), self.rotation.sin());
        let dx = point.x - self.center.x;
        let dy = point.y - self.center.y;
        let local_x = dx * cos + dy * sin;
        let local_y = -dx * sin + dy * cos;

        let angle = (local_y / self.ry).atan2(local_x / self.rx);
        let nearest_x = self.rx * angle.cos();
        let nearest_y = self.ry * angle.sin();
        ((local_x - nearest_x).powi(2) + (local_y - nearest_y).powi(2)).sqrt()
    }
}

fn centroid(points: &[Point]) -> Point {
    let n = points.len() as f64;
    let (sx, sy) = points
        .iter()
        .fold((0.0, 0.0), |(x, y), p| (x + p.x, y + p.y));
    Point::new(sx / n, sy / n)
}

fn determinant(m: [[f64; 3]; 3]) -> f64 {
    m[0][0] * (m[1][1] * m[2][2] - m[1][2] * m[2][1])
        - m[0][1] * (m[1][0] * m[2][2] - m[1][2] * m[2][0])
        + m[0][2] * (m[1][0] * m[2][1] - m[1][1] * m[2][0])
}

fn invert_3x3(m: [[f64; 3]; 3]) -> Option<[[f64; 3]; 3]> {
    let det = determinant(m);
    if det.abs() < 1e-12 {
        return None;
    }
    let mut inv = [[0.0; 3]; 3];
    for (row, inv_row) in inv.iter_mut().enumerate() {
        for (col, value) in inv_row.iter_mut().enumerate() {
            // The two rows/columns other than (row, col).
            let (r0, r1) = match row {
                0 => (1, 2),
                1 => (0, 2),
                _ => (0, 1),
            };
            let (c0, c1) = match col {
                0 => (1, 2),
                1 => (0, 2),
                _ => (0, 1),
            };
            let minor = m[r0][c0] * m[r1][c1] - m[r0][c1] * m[r1][c0];
            let sign = if (row + col) % 2 == 0 { 1.0 } else { -1.0 };
            *value = sign * minor / det;
        }
    }
    Some(inv)
}

/// Real roots of `x³ - t·x² + q·x - d = 0`.
fn cubic_real_roots(t: f64, q: f64, d: f64) -> Vec<f64> {
    // Depressed cubic x = y + t/3.
    let p = q - t * t / 3.0;
    let r = -2.0 * t * t * t / 27.0 + t * q / 3.0 - d;
    let discriminant = r * r / 4.0 + p * p * p / 27.0;

    let shift = t / 3.0;
    if discriminant > 1e-14 {
        let sqrt_d = discriminant.sqrt();
        let u = (-r / 2.0 + sqrt_d).cbrt();
        let v = (-r / 2.0 - sqrt_d).cbrt();
        vec![u + v + shift]
    } else if discriminant.abs() <= 1e-14 {
        let u = (-r / 2.0).cbrt();
        vec![2.0 * u + shift, -u + shift]
    } else {
        // Three real roots (trigonometric form).
        let m = 2.0 * (-p / 3.0).sqrt();
        let theta = (3.0 * r / (p * m)).clamp(-1.0, 1.0).acos() / 3.0;
        (0..3)
            .map(|k| m * (theta - 2.0 * std::f64::consts::PI * k as f64 / 3.0).cos() + shift)
            .collect()
    }
}

/// Eigenvector for eigenvalue `lambda` of `m`, as the cross product of two
/// rows of `m - lambda·I` (the row pair with the largest cross product).
fn eigenvector(m: [[f64; 3]; 3], lambda: f64) -> Option<[f64; 3]> {
    let a = [m[0][0] - lambda, m[0][1], m[0][2]];
    let b = [m[1][0], m[1][1] - lambda, m[1][2]];
    let c = [m[2][0], m[2][1], m[2][2] - lambda];
    let cross = |u: [f64; 3], v: [f64; 3]| {
        [
            u[1] * v[2] - u[2] * v[1],
            u[2] * v[0] - u[0] * v[2],
            u[0] * v[1] - u[1] * v[0],
        ]
    };
    let candidates = [cross(a, b), cross(a, c), cross(b, c)];
    let best = candidates.iter().max_by(|x, y| {
        let nx = x[0] * x[0] + x[1] * x[1] + x[2] * x[2];
        let ny = y[0] * y[0] + y[1] * y[1] + y[2] * y[2];
        nx.partial_cmp(&ny).unwrap_or(std::cmp::Ordering::Equal)
    })?;
    let norm = (best[0] * best[0] + best[1] * best[1] + best[2] * best[2]).sqrt();
    if norm < 1e-12 {
        return None;
    }
    Some([best[0] / norm, best[1] / norm, best[2] / norm])
}

/// Fit an ellipse to a point set (at least 5 non-collinear points).
pub fn fit_ellipse(points: &[Point]) -> Option<Ellipse> {
    if points.len() < 5 {
        return None;
    }
    let center = centroid(points);
    let scale = points
        .iter()
        .map(|p| p.distance_to(center))
        .fold(0.0_f64, f64::max);
    if scale < 1e-12 {
        return None;
    }

    // Scatter matrix of the conic design matrix in normalized coordinates.
    let mut s = [[0.0_f64; 6]; 6];
    for p in points {
        let x = (p.x - center.x) / scale;
        let y = (p.y - center.y) / scale;
        let terms = [x * x, x * y, y * y, x, y, 1.0];
        for i in 0..6 {
            for j in 0..6 {
                s[i][j] += terms[i] * terms[j];
            }
        }
    }

    let s1 = [
        [s[0][0], s[0][1], s[0][2]],
        [s[1][0], s[1][1], s[1][2]],
        [s[2][0], s[2][1], s[2][2]],
    ];
    let s2 = [
        [s[0][3], s[0][4], s[0][5]],
        [s[1][3], s[1][4], s[1][5]],
        [s[2][3], s[2][4], s[2][5]],
    ];
    let s3 = [
        [s[3][3], s[3][4], s[3][5]],
        [s[4][3], s[4][4], s[4][5]],
        [s[5][3], s[5][4], s[5][5]],
    ];

    let s3_inv = invert_3x3(s3)?;

    // S2 * S3^-1 * S2^T
    let mut s2_s3i = [[0.0_f64; 3]; 3];
    for i in 0..3 {
        for j in 0..3 {
            s2_s3i[i][j] = (0..3).map(|k| s2[i][k] * s3_inv[k][j]).sum();
        }
    }
    let mut m = [[0.0_f64; 3]; 3];
    for i in 0..3 {
        for j in 0..3 {
            let reduction: f64 = (0..3).map(|k| s2_s3i[i][k] * s2[j][k]).sum();
            m[i][j] = s1[i][j] - reduction;
        }
    }

    // Generalized eigenproblem M·a = λ·C·a with C = [[0,0,2],[0,-1,0],[2,0,0]]
    // becomes the standard problem A·a = λ·a with A = C⁻¹·M.
    // C⁻¹ = [[0,0,0.5],[0,-1,0],[0.5,0,0]].
    let a = [
        [0.5 * m[2][0], 0.5 * m[2][1], 0.5 * m[2][2]],
        [-m[1][0], -m[1][1], -m[1][2]],
        [0.5 * m[0][0], 0.5 * m[0][1], 0.5 * m[0][2]],
    ];

    // Characteristic polynomial det(A - λI) = -(λ³ - t·λ² + q·λ - d).
    let trace = a[0][0] + a[1][1] + a[2][2];
    let minors = (a[0][0] * a[1][1] - a[0][1] * a[1][0])
        + (a[0][0] * a[2][2] - a[0][2] * a[2][0])
        + (a[1][1] * a[2][2] - a[1][2] * a[2][1]);
    let det = determinant(a);

    let mut conic: Option<[f64; 6]> = None;
    for lambda in cubic_real_roots(trace, minors, det) {
        let Some(a1) = eigenvector(a, lambda) else {
            continue;
        };
        // Ellipse constraint: 4·a·c - b² > 0.
        if 4.0 * a1[0] * a1[2] - a1[1] * a1[1] <= 0.0 {
            continue;
        }
        let mut a2 = [0.0_f64; 3];
        for i in 0..3 {
            a2[i] = -(0..3).map(|j| s2[j][i] * a1[j]).sum::<f64>();
        }
        // a2 = -S3⁻¹ · S2ᵀ · a1
        let mut a2_solved = [0.0_f64; 3];
        for i in 0..3 {
            a2_solved[i] = (0..3).map(|k| s3_inv[i][k] * a2[k]).sum();
        }
        conic = Some([
            a1[0],
            a1[1],
            a1[2],
            a2_solved[0],
            a2_solved[1],
            a2_solved[2],
        ]);
        break;
    }
    let [ca, cb, cc, cd, ce, cf] = conic?;

    // Convert conic parameters to center/axes/rotation.
    let denom = 4.0 * ca * cc - cb * cb;
    if denom.abs() < 1e-12 {
        return None;
    }
    let cx = (cb * ce - 2.0 * cc * cd) / denom;
    let cy = (cb * cd - 2.0 * ca * ce) / denom;
    let f0 = ca * cx * cx + cb * cx * cy + cc * cy * cy + cd * cx + ce * cy + cf;

    let mean = (ca + cc) / 2.0;
    let spread = ((ca - cc) / 2.0).hypot(cb / 2.0);
    let lambda1 = mean + spread; // larger eigenvalue -> minor axis
    let lambda2 = mean - spread; // smaller eigenvalue -> major axis
    if lambda1.abs() < 1e-12 || lambda2.abs() < 1e-12 {
        return None;
    }
    let minor_sq = -f0 / lambda1;
    let major_sq = -f0 / lambda2;
    if major_sq <= 0.0 || minor_sq <= 0.0 {
        return None;
    }
    // The eigenvector for the larger eigenvalue points along the minor
    // axis; rotate by 90 degrees so `rotation` follows the major axis.
    let rotation = 0.5 * cb.atan2(ca - cc) + std::f64::consts::FRAC_PI_2;

    Some(Ellipse::new(
        Point::new(center.x + cx * scale, center.y + cy * scale),
        major_sq.sqrt() * scale,
        minor_sq.sqrt() * scale,
        rotation,
    ))
}

/// RMS distance of points from the ellipse.
pub fn ellipse_rms_error(ellipse: Ellipse, points: &[Point]) -> f64 {
    if points.is_empty() {
        return f64::INFINITY;
    }
    let sum: f64 = points.iter().map(|p| ellipse.distance_to(*p).powi(2)).sum();
    (sum / points.len() as f64).sqrt()
}

#[cfg(test)]
mod tests {
    use super::*;

    fn ellipse_points(rx: f64, ry: f64, rotation: f64, center: Point, n: usize) -> Vec<Point> {
        let (cos, sin) = (rotation.cos(), rotation.sin());
        (0..n)
            .map(|i| {
                let t = i as f64 / n as f64 * std::f64::consts::TAU;
                let x = rx * t.cos();
                let y = ry * t.sin();
                Point::new(center.x + x * cos - y * sin, center.y + x * sin + y * cos)
            })
            .collect()
    }

    #[test]
    fn rotated_ellipse_is_recovered() {
        let points = ellipse_points(50.0, 30.0, 0.4, Point::new(10.0, 20.0), 80);
        let ellipse = fit_ellipse(&points).expect("ellipse fit");

        assert!((ellipse.center.x - 10.0).abs() < 0.1);
        assert!((ellipse.center.y - 20.0).abs() < 0.1);
        let (major, minor) = if ellipse.rx >= ellipse.ry {
            (ellipse.rx, ellipse.ry)
        } else {
            (ellipse.ry, ellipse.rx)
        };
        assert!((major - 50.0).abs() < 0.5, "major was {major}");
        assert!((minor - 30.0).abs() < 0.5, "minor was {minor}");

        // Every sampled point lies on the fitted ellipse.
        assert!(ellipse_rms_error(ellipse, &points) < 0.05);
    }

    #[test]
    fn axis_aligned_ellipse_is_recovered() {
        let points = ellipse_points(40.0, 15.0, 0.0, Point::new(0.0, 0.0), 60);
        let ellipse = fit_ellipse(&points).expect("ellipse fit");
        assert!((ellipse.center.x).abs() < 0.1);
        assert!((ellipse.center.y).abs() < 0.1);
        assert!(ellipse_rms_error(ellipse, &points) < 0.05);
    }

    #[test]
    fn too_few_points_returns_none() {
        let points = ellipse_points(10.0, 5.0, 0.0, Point::new(0.0, 0.0), 4);
        assert!(fit_ellipse(&points).is_none());
    }

    #[test]
    fn collinear_points_return_none() {
        let points: Vec<Point> = (0..10)
            .map(|i| Point::new(i as f64, 2.0 * i as f64))
            .collect();
        assert!(fit_ellipse(&points).is_none());
    }

    #[test]
    fn distance_to_ellipse_is_zero_on_the_ellipse() {
        let ellipse = Ellipse::new(Point::new(0.0, 0.0), 10.0, 5.0, 0.0);
        assert!(ellipse.distance_to(Point::new(10.0, 0.0)) < 1e-9);
        assert!(ellipse.distance_to(Point::new(0.0, 5.0)) < 1e-9);
        assert!(ellipse.distance_to(Point::new(0.0, 10.0)) > 4.0);
    }
}
