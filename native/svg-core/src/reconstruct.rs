//! End-to-end contour reconstruction: geometry in, SVG out.
//!
//! Pipeline: simplify -> exact primitive (line/circle/ellipse) -> polygon ->
//! Bézier curves -> polyline fallback. Every stage is optional and the result
//! reports which method produced it, so the UI can explain the outcome.

use vectorforge_geometry_core::{
    detect_polygon, detect_primitive, douglas_peucker, fit_bezier, is_closed, CubicBezier, Ellipse,
    Line, Point, Primitive,
};

/// Tuning for the reconstruction pipeline.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct ReconstructionOptions {
    /// Maximum deviation accepted for exact primitives.
    pub tolerance: f64,
    /// Above this corner count the polygon stage gives up.
    pub polygon_max_vertices: usize,
    /// Whether to fit Bézier curves when no primitive fits.
    pub fit_curves: bool,
    /// Maximum error for Bézier segments.
    pub bezier_error: f64,
}

impl Default for ReconstructionOptions {
    fn default() -> Self {
        Self {
            tolerance: 0.75,
            polygon_max_vertices: 12,
            fit_curves: true,
            bezier_error: 1.0,
        }
    }
}

/// What the pipeline decided the contour is.
#[derive(Debug, Clone, PartialEq)]
pub enum Reconstruction {
    Primitive(Primitive),
    Polygon(Vec<Point>),
    Curves(Vec<CubicBezier>),
    Polyline(Vec<Point>),
    Empty,
}

/// Reconstruction output with the generated SVG markup.
#[derive(Debug, Clone, PartialEq)]
pub struct ReconstructionResult {
    pub reconstruction: Reconstruction,
    /// A short machine-readable method name: `line`, `circle`, `ellipse`,
    /// `polygon`, `bezier` or `polyline`.
    pub method: &'static str,
    pub svg: String,
}

fn fmt(value: f64) -> String {
    let rounded = (value * 1000.0).round() / 1000.0;
    if rounded == rounded.trunc() {
        format!("{}", rounded as i64)
    } else {
        format!("{rounded}")
    }
}

fn primitive_svg(primitive: Primitive, contour: &[Point]) -> String {
    match primitive {
        Primitive::Circle { circle, .. } => format!(
            r#"<circle cx="{}" cy="{}" r="{}" />"#,
            fmt(circle.center.x),
            fmt(circle.center.y),
            fmt(circle.radius)
        ),
        Primitive::Ellipse { ellipse, .. } => ellipse_svg(ellipse),
        Primitive::Line { line, .. } => line_svg(line, contour),
    }
}

fn ellipse_svg(ellipse: Ellipse) -> String {
    let degrees = ellipse.rotation.to_degrees();
    format!(
        r#"<ellipse cx="{}" cy="{}" rx="{}" ry="{}" transform="rotate({} {} {})" />"#,
        fmt(ellipse.center.x),
        fmt(ellipse.center.y),
        fmt(ellipse.rx),
        fmt(ellipse.ry),
        fmt(degrees),
        fmt(ellipse.center.x),
        fmt(ellipse.center.y)
    )
}

/// A line primitive is infinite; clip it to the contour extent.
fn line_svg(line: Line, contour: &[Point]) -> String {
    let mut min_t = f64::INFINITY;
    let mut max_t = f64::NEG_INFINITY;
    for p in contour {
        let t = (p.x - line.origin.x) * line.direction.x + (p.y - line.origin.y) * line.direction.y;
        min_t = min_t.min(t);
        max_t = max_t.max(t);
    }
    if !min_t.is_finite() || !max_t.is_finite() {
        min_t = 0.0;
        max_t = 0.0;
    }
    let start = Point::new(
        line.origin.x + line.direction.x * min_t,
        line.origin.y + line.direction.y * min_t,
    );
    let end = Point::new(
        line.origin.x + line.direction.x * max_t,
        line.origin.y + line.direction.y * max_t,
    );
    format!(
        r#"<line x1="{}" y1="{}" x2="{}" y2="{}" />"#,
        fmt(start.x),
        fmt(start.y),
        fmt(end.x),
        fmt(end.y)
    )
}

fn polygon_svg(vertices: &[Point]) -> String {
    let points: Vec<String> = vertices
        .iter()
        .map(|p| format!("{},{}", fmt(p.x), fmt(p.y)))
        .collect();
    format!(r#"<polygon points="{}" />"#, points.join(" "))
}

fn polyline_svg(points: &[Point], closed: bool) -> String {
    let mut d = String::new();
    for (i, p) in points.iter().enumerate() {
        let command = if i == 0 { "M" } else { "L" };
        d.push_str(&format!("{command} {} {} ", fmt(p.x), fmt(p.y)));
    }
    if closed {
        d.push('Z');
    }
    format!(r#"<path d="{}" />"#, d.trim())
}

fn curves_svg(curves: &[CubicBezier], start: Point, closed: bool) -> String {
    let mut d = format!("M {} {} ", fmt(start.x), fmt(start.y));
    for curve in curves {
        d.push_str(&curve.svg_commands());
        d.push(' ');
    }
    if closed {
        d.push('Z');
    }
    format!(r#"<path d="{}" />"#, d.trim())
}

/// Reconstruct a contour (ordered points, possibly closed) as editable SVG.
pub fn reconstruct_contour(
    points: &[Point],
    options: ReconstructionOptions,
) -> ReconstructionResult {
    // Deduplicate and pre-simplify lightly to remove pixel noise.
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
        return ReconstructionResult {
            reconstruction: Reconstruction::Empty,
            method: "empty",
            svg: String::new(),
        };
    }

    let closed = is_closed(&cleaned, options.tolerance.max(1e-9) * 2.0);
    let simplified = douglas_peucker(&cleaned, options.tolerance * 0.25);

    // Judge primitives on the full contour, subsampled to bound cost: a
    // polygon's corners lie exactly on a circle, so fitting the simplified
    // 4-corner square would wrongly win against the polygon stage.
    let step = cleaned.len().div_ceil(512).max(1);
    let sampled: Vec<Point> = cleaned.iter().step_by(step).copied().collect();

    if let Some(primitive) = detect_primitive(&sampled, options.tolerance) {
        let method = match primitive {
            Primitive::Circle { .. } => "circle",
            Primitive::Ellipse { .. } => "ellipse",
            Primitive::Line { .. } => "line",
        };
        return ReconstructionResult {
            svg: primitive_svg(primitive, &sampled),
            reconstruction: Reconstruction::Primitive(primitive),
            method,
        };
    }

    if closed {
        if let Some(vertices) =
            detect_polygon(&simplified, options.tolerance, options.polygon_max_vertices)
        {
            return ReconstructionResult {
                svg: polygon_svg(&vertices),
                reconstruction: Reconstruction::Polygon(vertices),
                method: "polygon",
            };
        }
    }

    if options.fit_curves {
        let curves = fit_bezier(&simplified, options.bezier_error);
        if !curves.is_empty() {
            let start = simplified[0];
            return ReconstructionResult {
                svg: curves_svg(&curves, start, closed),
                reconstruction: Reconstruction::Curves(curves),
                method: "bezier",
            };
        }
    }

    ReconstructionResult {
        svg: polyline_svg(&simplified, closed),
        reconstruction: Reconstruction::Polyline(simplified),
        method: "polyline",
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn dense_polygon(vertices: &[Point], per_edge: usize) -> Vec<Point> {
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
        points.push(vertices[0]);
        points
    }

    fn dense_circle(cx: f64, cy: f64, r: f64, n: usize) -> Vec<Point> {
        let mut points: Vec<Point> = (0..n)
            .map(|i| {
                let t = i as f64 / n as f64 * std::f64::consts::TAU;
                Point::new(cx + r * t.cos(), cy + r * t.sin())
            })
            .collect();
        points.push(points[0]);
        points
    }

    #[test]
    fn circle_contour_becomes_native_circle() {
        let result = reconstruct_contour(&dense_circle(100.0, 100.0, 40.0, 72), Default::default());
        assert_eq!(result.method, "circle");
        assert!(result.svg.starts_with("<circle"));
        assert!(result.svg.contains(r#"cx="100""#));
        assert!(result.svg.contains(r#"r="40""#));
    }

    #[test]
    fn square_contour_becomes_polygon() {
        let square = dense_polygon(
            &[
                Point::new(0.0, 0.0),
                Point::new(20.0, 0.0),
                Point::new(20.0, 20.0),
                Point::new(0.0, 20.0),
            ],
            20,
        );
        let result = reconstruct_contour(&square, Default::default());
        assert_eq!(result.method, "polygon");
        assert!(result.svg.starts_with("<polygon"));
        match result.reconstruction {
            Reconstruction::Polygon(vertices) => assert_eq!(vertices.len(), 4),
            other => panic!("expected polygon, got {other:?}"),
        }
    }

    #[test]
    fn straight_contour_becomes_line() {
        let points: Vec<Point> = (0..=20).map(|i| Point::new(i as f64, 5.0)).collect();
        let result = reconstruct_contour(&points, Default::default());
        assert_eq!(result.method, "line");
        assert!(result.svg.starts_with("<line"));
        assert!(result.svg.contains(r#"y1="5""#));
    }

    #[test]
    fn wavy_open_contour_becomes_bezier_path() {
        let points: Vec<Point> = (0..60)
            .map(|i| {
                let x = i as f64 * 0.5;
                Point::new(x, (x * 0.4).sin() * 8.0)
            })
            .collect();
        let result = reconstruct_contour(&points, Default::default());
        assert_eq!(result.method, "bezier");
        assert!(result.svg.contains(" C "));
        assert!(result.svg.starts_with(r#"<path d="M "#));
    }

    #[test]
    fn bezier_can_be_disabled_for_polyline_fallback() {
        let points: Vec<Point> = (0..60)
            .map(|i| {
                let x = i as f64 * 0.5;
                Point::new(x, (x * 0.4).sin() * 8.0)
            })
            .collect();
        let options = ReconstructionOptions {
            fit_curves: false,
            ..Default::default()
        };
        let result = reconstruct_contour(&points, options);
        assert_eq!(result.method, "polyline");
        assert!(result.svg.contains(" L "));
    }

    #[test]
    fn empty_input_is_empty() {
        let result = reconstruct_contour(&[], Default::default());
        assert_eq!(result.method, "empty");
        assert!(result.svg.is_empty());
    }

    #[test]
    fn ellipse_contour_becomes_native_ellipse() {
        let mut points: Vec<Point> = (0..72)
            .map(|i| {
                let t = i as f64 / 72.0 * std::f64::consts::TAU;
                Point::new(50.0 * t.cos(), 20.0 * t.sin())
            })
            .collect();
        points.push(points[0]);
        let result = reconstruct_contour(&points, Default::default());
        assert_eq!(result.method, "ellipse");
        assert!(result.svg.starts_with("<ellipse"));
    }
}
