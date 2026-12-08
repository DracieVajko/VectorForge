//! End-to-end contour reconstruction: geometry in, SVG out.
//!
//! Pipeline: simplify -> exact primitive (line/circle/ellipse) -> polygon ->
//! Bézier curves -> polyline fallback. Every stage is optional and the result
//! reports which method produced it, so the UI can explain the outcome.

use vectorforge_geometry_core::{
    detect_polygon, detect_primitive, douglas_peucker, fit_bezier, is_closed, Circle, CubicBezier,
    Ellipse, Line, Point, Primitive,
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

    // Scale-aware tolerance: a hand-drawn ring that wobbles by 2 px on a 400 px
    // shape is still a circle, but a flat 0.75 px tolerance would reject it and
    // fall through to thousands of Bézier nodes. 1% of the diagonal is small
    // enough that a triangle or square never fits a circle by accident.
    let (min_x, min_y, max_x, max_y) = bounding_box(&sampled);
    let diagonal = ((max_x - min_x).powi(2) + (max_y - min_y).powi(2)).sqrt();
    let shape_tolerance = options.tolerance.max(diagonal * 0.01);

    if let Some(primitive) = detect_primitive(&sampled, shape_tolerance) {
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

fn bounding_box(points: &[Point]) -> (f64, f64, f64, f64) {
    let mut min_x = f64::INFINITY;
    let mut min_y = f64::INFINITY;
    let mut max_x = f64::NEG_INFINITY;
    let mut max_y = f64::NEG_INFINITY;
    for p in points {
        min_x = min_x.min(p.x);
        min_y = min_y.min(p.y);
        max_x = max_x.max(p.x);
        max_y = max_y.max(p.y);
    }
    (min_x, min_y, max_x, max_y)
}

fn centroid(points: &[Point]) -> Option<Point> {
    if points.is_empty() {
        return None;
    }
    let n = points.len() as f64;
    let (sx, sy) = points
        .iter()
        .fold((0.0, 0.0), |(x, y), p| (x + p.x, y + p.y));
    Some(Point::new(sx / n, sy / n))
}

/// Reconstruct every contour of one drawing.
///
/// Beyond fitting each contour, this applies the design-intent pass: shapes
/// nested inside a circle are snapped to its centre, because a triangle drawn
/// "inside a ring" is meant concentric even when the pixels are a few units off.
pub fn reconstruct_contours(
    contours: &[Vec<Point>],
    options: ReconstructionOptions,
) -> Vec<ReconstructionResult> {
    let mut results: Vec<ReconstructionResult> = contours
        .iter()
        .map(|contour| reconstruct_contour(contour, options))
        .collect();
    snap_to_containers(&mut results);
    snap_shared_axes(&mut results);
    results
}

fn shape_center(reconstruction: &Reconstruction) -> Option<Point> {
    match reconstruction {
        Reconstruction::Primitive(Primitive::Circle { circle, .. }) => Some(circle.center),
        Reconstruction::Primitive(Primitive::Ellipse { ellipse, .. }) => Some(ellipse.center),
        Reconstruction::Polygon(points) | Reconstruction::Polyline(points) => centroid(points),
        Reconstruction::Curves(curves) => {
            let mut points = Vec::with_capacity(curves.len() * 4);
            for curve in curves {
                points.extend([curve.p0, curve.p1, curve.p2, curve.p3]);
            }
            centroid(&points)
        }
        _ => None,
    }
}

fn shifted_point(point: Point, delta: Point) -> Point {
    Point::new(point.x + delta.x, point.y + delta.y)
}

/// Move a shape by `delta` and re-render its SVG.
///
/// Line primitives are deliberately excluded: their extent depends on the
/// original contour, which is not kept here.
fn shift_reconstruction(result: &mut ReconstructionResult, delta: Point) -> bool {
    match &mut result.reconstruction {
        Reconstruction::Primitive(Primitive::Circle { circle, rms_error }) => {
            circle.center = shifted_point(circle.center, delta);
            let moved = Primitive::Circle {
                circle: *circle,
                rms_error: *rms_error,
            };
            result.svg = primitive_svg(moved, &[]);
        }
        Reconstruction::Primitive(Primitive::Ellipse { ellipse, .. }) => {
            ellipse.center = shifted_point(ellipse.center, delta);
            result.svg = ellipse_svg(*ellipse);
        }
        Reconstruction::Polygon(points) => {
            for point in points.iter_mut() {
                *point = shifted_point(*point, delta);
            }
            result.svg = polygon_svg(points);
        }
        Reconstruction::Polyline(points) => {
            let closed = points
                .first()
                .zip(points.last())
                .is_none_or(|(first, last)| first.distance_to(*last) < 1e-6);
            for point in points.iter_mut() {
                *point = shifted_point(*point, delta);
            }
            result.svg = polyline_svg(points, closed);
        }
        Reconstruction::Curves(curves) => {
            for curve in curves.iter_mut() {
                curve.p0 = shifted_point(curve.p0, delta);
                curve.p1 = shifted_point(curve.p1, delta);
                curve.p2 = shifted_point(curve.p2, delta);
                curve.p3 = shifted_point(curve.p3, delta);
            }
            let start = curves.first().map(|c| c.p0).unwrap_or_else(default_point);
            let closed = curves
                .last()
                .is_none_or(|last| last.p3.distance_to(start) < 1e-6);
            result.svg = curves_svg(curves, start, closed);
        }
        _ => return false,
    }
    true
}

fn default_point() -> Point {
    Point::new(0.0, 0.0)
}

/// Snap shapes that sit inside a circle to its centre.
///
/// The tolerance is 15% of the radius: anything closer is treated as a drawing
/// imprecision, anything farther is treated as an intentional composition.
fn snap_to_containers(results: &mut [ReconstructionResult]) {
    let circles: Vec<Circle> = results
        .iter()
        .filter_map(|result| match &result.reconstruction {
            Reconstruction::Primitive(Primitive::Circle { circle, .. }) => Some(*circle),
            _ => None,
        })
        .collect();
    if circles.is_empty() {
        return;
    }

    for result in results.iter_mut() {
        if matches!(
            result.reconstruction,
            Reconstruction::Primitive(Primitive::Circle { .. })
        ) {
            continue;
        }
        let Some(center) = shape_center(&result.reconstruction) else {
            continue;
        };
        for circle in &circles {
            let distance = center.distance_to(circle.center);
            if distance > 1e-9 && distance < circle.radius * 0.15 {
                let delta = Point::new(circle.center.x - center.x, circle.center.y - center.y);
                shift_reconstruction(result, delta);
                break;
            }
        }
    }
}

/// Snap shapes that already agree on an axis onto one shared row or column.
///
/// Graphic designers place a wordmark and its icon on one baseline, siblings in
/// one column. Only centres that already agree within 2% of the drawing span are
/// merged, so loose compositions stay untouched.
fn snap_shared_axes(results: &mut [ReconstructionResult]) {
    let entries: Vec<(usize, Point)> = results
        .iter()
        .enumerate()
        .filter_map(|(i, r)| shape_center(&r.reconstruction).map(|c| (i, c)))
        .collect();
    if entries.len() < 2 {
        return;
    }

    let min_x = entries.iter().map(|(_, c)| c.x).fold(f64::MAX, f64::min);
    let max_x = entries.iter().map(|(_, c)| c.x).fold(f64::MIN, f64::max);
    let min_y = entries.iter().map(|(_, c)| c.y).fold(f64::MAX, f64::min);
    let max_y = entries.iter().map(|(_, c)| c.y).fold(f64::MIN, f64::max);
    let span = (max_x - min_x).max(max_y - min_y).max(1.0);
    let tolerance = span * 0.02;

    // Group by y (a row) and by x (a column), align each group to its mean.
    for axis in [0, 1] {
        let mut values: Vec<(usize, f64)> = entries
            .iter()
            .map(|(i, c)| (*i, if axis == 0 { c.y } else { c.x }))
            .collect();
        values.sort_by(|a, b| a.1.partial_cmp(&b.1).unwrap_or(std::cmp::Ordering::Equal));

        let mut start = 0;
        while start < values.len() {
            let mut end = start + 1;
            while end < values.len() && values[end].1 - values[start].1 <= tolerance {
                end += 1;
            }
            if end - start >= 2 {
                let mean: f64 =
                    values[start..end].iter().map(|v| v.1).sum::<f64>() / (end - start) as f64;
                for (index, value) in &values[start..end] {
                    let delta = if axis == 0 {
                        Point::new(0.0, mean - value)
                    } else {
                        Point::new(mean - value, 0.0)
                    };
                    if delta.x.abs() > 1e-9 || delta.y.abs() > 1e-9 {
                        shift_reconstruction(&mut results[*index], delta);
                    }
                }
            }
            start = end;
        }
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
    fn wobbly_ring_is_still_a_circle() {
        // Radius 100 with a 2 px wobble: a flat 0.75 px tolerance would reject
        // it and fall through to thousands of Bézier nodes.
        let mut points: Vec<Point> = (0..96)
            .map(|i| {
                let t = i as f64 / 96.0 * std::f64::consts::TAU;
                let r = 100.0 + if i % 2 == 0 { 2.0 } else { -2.0 };
                Point::new(200.0 + r * t.cos(), 200.0 + r * t.sin())
            })
            .collect();
        points.push(points[0]);

        let result = reconstruct_contour(&points, ReconstructionOptions::default());
        assert_eq!(result.method, "circle", "got {:?}", result.reconstruction);
    }

    #[test]
    fn nested_shape_is_snapped_to_the_circle_centre() {
        // A triangle drawn inside a ring, a few units off-centre.
        let ring = dense_circle(100.0, 100.0, 50.0, 72);
        let triangle = dense_polygon(
            &[
                Point::new(104.0, 70.0),
                Point::new(134.0, 121.0),
                Point::new(74.0, 121.0),
            ],
            15,
        );

        let results = reconstruct_contours(&[ring, triangle], ReconstructionOptions::default());

        assert_eq!(results[0].method, "circle");
        match &results[1].reconstruction {
            Reconstruction::Polygon(points) => {
                let c = centroid(points).expect("polygon points");
                assert!((c.x - 100.0).abs() < 1e-6, "x was {}", c.x);
                assert!((c.y - 100.0).abs() < 1e-6, "y was {}", c.y);
            }
            other => panic!("expected polygon, got {other:?}"),
        }
    }

    #[test]
    fn off_centre_composition_is_left_alone() {
        // Far outside the 15% radius tolerance: intentional placement.
        let ring = dense_circle(100.0, 100.0, 50.0, 72);
        let square = dense_polygon(
            &[
                Point::new(160.0, 160.0),
                Point::new(190.0, 160.0),
                Point::new(190.0, 190.0),
                Point::new(160.0, 190.0),
            ],
            12,
        );

        let results = reconstruct_contours(&[ring, square], ReconstructionOptions::default());

        match &results[1].reconstruction {
            Reconstruction::Polygon(points) => {
                let c = centroid(points).expect("polygon points");
                assert!((c.x - 175.0).abs() < 1e-6);
                assert!((c.y - 175.0).abs() < 1e-6);
            }
            other => panic!("expected polygon, got {other:?}"),
        }
    }

    #[test]
    fn shapes_on_one_row_are_aligned() {
        // Two squares whose centres differ by 3 units: a wordmark row.
        let left = dense_polygon(
            &[
                Point::new(0.0, 100.0),
                Point::new(40.0, 100.0),
                Point::new(40.0, 140.0),
                Point::new(0.0, 140.0),
            ],
            10,
        );
        let right = dense_polygon(
            &[
                Point::new(200.0, 103.0),
                Point::new(240.0, 103.0),
                Point::new(240.0, 143.0),
                Point::new(200.0, 143.0),
            ],
            10,
        );

        let results = reconstruct_contours(&[left, right], ReconstructionOptions::default());
        let centres: Vec<Point> = results
            .iter()
            .map(|r| shape_center(&r.reconstruction).expect("centre"))
            .collect();
        assert!(
            (centres[0].y - centres[1].y).abs() < 1e-6,
            "expected one row, got {centres:?}"
        );
    }

    #[test]
    fn distant_shapes_keep_their_place() {
        let a = dense_polygon(
            &[
                Point::new(0.0, 0.0),
                Point::new(40.0, 0.0),
                Point::new(40.0, 40.0),
                Point::new(0.0, 40.0),
            ],
            10,
        );
        let b = dense_polygon(
            &[
                Point::new(300.0, 90.0),
                Point::new(340.0, 90.0),
                Point::new(340.0, 130.0),
                Point::new(300.0, 130.0),
            ],
            10,
        );

        let results = reconstruct_contours(&[a, b], ReconstructionOptions::default());
        let centre = shape_center(&results[1].reconstruction).expect("centre");
        assert!((centre.y - 110.0).abs() < 1e-6, "y was {}", centre.y);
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
