//! End-to-end contour reconstruction: geometry in, SVG out.
//!
//! Pipeline: simplify -> exact primitive (line/circle/ellipse) -> polygon ->
//! Bézier curves -> polyline fallback. Every stage is optional and the result
//! reports which method produced it, so the UI can explain the outcome.

use std::collections::HashSet;

use vectorforge_geometry_core::{
    dense_corner_indices, detect_polygon, detect_primitive, douglas_peucker_indices,
    fit_bezier_with_corner_indices, fit_closed_contour, is_closed, Circle, CubicBezier, Ellipse,
    Line, Point, Primitive,
};

/// How many tolerances an exact shape may differ from the edge of a colour layer.
const COLOUR_LAYER_SLACK: f64 = 1.0;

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
    /// Cosine threshold for corner splitting in the Bézier stage.
    ///
    /// `0.766` splits at turns above 40 degrees (the default: right angles and
    /// acute corners stay hard, rounded corners stay smooth). Lower values
    /// only split at sharper turns; the Potrace `alphamax` smooth end is
    /// around `-0.5` (120 degrees).
    pub corner_threshold: f64,
    /// Whether to run the design-intent pass (baseline and axis snapping).
    ///
    /// Colour tracing disables it: each colour layer is a fragment of one
    /// artwork, so translating a fragment opens a crack between fills. The
    /// per-contour geometry inference still runs, but stays within
    /// `COLOUR_LAYER_SLACK` tolerances of the traced edge.
    pub design_passes: bool,
}

impl Default for ReconstructionOptions {
    fn default() -> Self {
        Self {
            tolerance: 0.75,
            polygon_max_vertices: 12,
            fit_curves: true,
            bezier_error: 1.25,
            corner_threshold: 0.766044443118978,
            design_passes: true,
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
    use std::f64::consts::PI;

    // Native `<ellipse>` has no rotation; keep it when the fit is already
    // axis-aligned, and bake the rotation into a path otherwise. A `transform`
    // would break the "every shape is directly editable" export contract.
    let rotation = ellipse.rotation.rem_euclid(PI);
    if rotation < 0.02 || PI - rotation < 0.02 {
        return format!(
            r#"<ellipse cx="{}" cy="{}" rx="{}" ry="{}" />"#,
            fmt(ellipse.center.x),
            fmt(ellipse.center.y),
            fmt(ellipse.rx),
            fmt(ellipse.ry)
        );
    }
    if (rotation - PI / 2.0).abs() < 0.02 {
        return format!(
            r#"<ellipse cx="{}" cy="{}" rx="{}" ry="{}" />"#,
            fmt(ellipse.center.x),
            fmt(ellipse.center.y),
            fmt(ellipse.ry),
            fmt(ellipse.rx)
        );
    }

    // Four cubic quarter-arcs (kappa approximation), rotated into place.
    const KAPPA: f64 = 0.552_284_749_830_793_6;
    let (cos, sin) = (rotation.cos(), rotation.sin());
    let map = |x: f64, y: f64| {
        Point::new(
            ellipse.center.x + x * cos - y * sin,
            ellipse.center.y + x * sin + y * cos,
        )
    };
    let (rx, ry) = (ellipse.rx, ellipse.ry);
    let right = map(rx, 0.0);
    let top = map(0.0, ry);
    let left = map(-rx, 0.0);
    let bottom = map(0.0, -ry);
    let curves = [
        (map(rx, ry * KAPPA), map(rx * KAPPA, ry), top),
        (map(-rx * KAPPA, ry), map(-rx, ry * KAPPA), left),
        (map(-rx, -ry * KAPPA), map(-rx * KAPPA, -ry), bottom),
        (map(rx * KAPPA, -ry), map(rx, -ry * KAPPA), right),
    ];

    let mut data = format!("M {} {}", fmt(right.x), fmt(right.y));
    for (first, second, end) in curves {
        data.push_str(&format!(
            " C {} {} {} {} {} {}",
            fmt(first.x),
            fmt(first.y),
            fmt(second.x),
            fmt(second.y),
            fmt(end.x),
            fmt(end.y)
        ));
    }
    data.push_str(" Z");
    format!(r#"<path d="{data}" />"#)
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
    // Remove pixel staircases before curve fitting. A quarter-pixel threshold
    // keeps every jaggy (glyph edges end up as torn paper); three quarters of
    // the primitive tolerance smooths sampling noise without rounding corners
    // that the polygon stage should keep.
    let simplified_indices = douglas_peucker_indices(&cleaned, options.tolerance * 0.9);
    let simplified: Vec<Point> = simplified_indices
        .iter()
        .map(|&index| cleaned[index])
        .collect();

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
    //
    // A colour layer is different: its neighbours were cut along the same
    // edge, so an outline that is several pixels off opens a gap between them.
    let slack = |share: f64| {
        let scaled = diagonal * share;
        if options.design_passes {
            scaled
        } else {
            scaled.min(options.tolerance * COLOUR_LAYER_SLACK)
        }
    };
    let shape_tolerance = options.tolerance.max(slack(0.012));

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
        // Noisy edges (JPEG, anti-aliasing) leave more Douglas-Peucker
        // vertices than the polygon budget, so a triangle falls through to
        // Bézier curves and its straight edges bulge. Scale the polygon
        // tolerance with the shape: 0.5% of the diagonal snaps a large
        // triangle to its three corners, while a small glyph keeps its detail.
        let polygon_tolerance = options.tolerance.max(slack(0.008));
        if let Some(vertices) =
            detect_polygon(&simplified, polygon_tolerance, options.polygon_max_vertices)
        {
            return ReconstructionResult {
                svg: polygon_svg(&vertices),
                reconstruction: Reconstruction::Polygon(vertices),
                method: "polygon",
            };
        }
    }

    if options.fit_curves {
        let min_turn = options.corner_threshold.clamp(-1.0, 1.0).acos();
        // Colour layers share their edges, so there every traced point counts.
        let exact = closed && !options.design_passes;
        let curves = if exact {
            fit_closed_contour(&cleaned, options.bezier_error, min_turn)
        } else {
            let corners = dense_corner_indices(&cleaned, &simplified_indices, min_turn, 4);
            fit_bezier_with_corner_indices(&simplified, options.bezier_error, &corners)
        };
        if !curves.is_empty() {
            let start = curves[0].p0;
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

/// Bounding box of one contour in source coordinates.
#[derive(Debug, Clone, Copy, PartialEq)]
struct BBox {
    min_x: f64,
    min_y: f64,
    max_x: f64,
    max_y: f64,
}

impl BBox {
    fn from_points(points: &[Point]) -> Self {
        let (min_x, min_y, max_x, max_y) = bounding_box(points);
        Self {
            min_x,
            min_y,
            max_x,
            max_y,
        }
    }

    fn width(self) -> f64 {
        self.max_x - self.min_x
    }

    fn height(self) -> f64 {
        self.max_y - self.min_y
    }

    fn area(self) -> f64 {
        self.width().max(0.0) * self.height().max(0.0)
    }

    fn center(self) -> Point {
        Point::new(
            (self.min_x + self.max_x) / 2.0,
            (self.min_y + self.max_y) / 2.0,
        )
    }

    fn contains(self, other: Self) -> bool {
        self.min_x <= other.min_x + 1e-9
            && self.min_y <= other.min_y + 1e-9
            && self.max_x >= other.max_x - 1e-9
            && self.max_y >= other.max_y - 1e-9
    }
}

/// Per-contour structure used by the design-intent pass.
///
/// A contour nested inside another contour's bounding box is treated as part
/// of that shape: a letter counter, or a hole. Moves always apply to the whole
/// group, so a baseline-snapped `O` keeps its hole in place.
struct ContourInfo {
    bbox: BBox,
    parent: Option<usize>,
    children: Vec<usize>,
    depth: usize,
}

fn contour_infos(contours: &[Vec<Point>]) -> Vec<ContourInfo> {
    let boxes: Vec<BBox> = contours
        .iter()
        .map(|points| BBox::from_points(points))
        .collect();
    let mut infos: Vec<ContourInfo> = boxes
        .iter()
        .map(|bbox| ContourInfo {
            bbox: *bbox,
            parent: None,
            children: Vec::new(),
            depth: 0,
        })
        .collect();

    for index in 0..boxes.len() {
        let mut best: Option<usize> = None;
        for candidate in 0..boxes.len() {
            if candidate == index || !boxes[candidate].contains(boxes[index]) {
                continue;
            }
            // Equal boxes are duplicate contours, not parent and child;
            // nesting needs strictly more area to avoid a cycle.
            if boxes[candidate].area() <= boxes[index].area() + 1e-9 {
                continue;
            }
            if best.is_none_or(|current| boxes[candidate].area() < boxes[current].area()) {
                best = Some(candidate);
            }
        }
        infos[index].parent = best;
        if let Some(parent) = best {
            infos[parent].children.push(index);
        }
    }

    for index in 0..infos.len() {
        let mut depth = 0;
        let mut cursor = infos[index].parent;
        while let Some(parent) = cursor {
            depth += 1;
            cursor = infos[parent].parent;
        }
        infos[index].depth = depth;
    }
    infos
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

fn default_point() -> Point {
    Point::new(0.0, 0.0)
}

/// Move a reconstruction by `delta` and re-render its SVG.
///
/// Line primitives are not handled: their extent depends on the source
/// contour, which is not kept here.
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

/// All contour indices that move together with `root`.
fn group_members(infos: &[ContourInfo], root: usize) -> Vec<usize> {
    let mut members = Vec::new();
    let mut stack = vec![root];
    while let Some(index) = stack.pop() {
        members.push(index);
        stack.extend(infos[index].children.iter().copied());
    }
    members
}

/// Translate a shape and its nested parts.
///
/// Line primitives are skipped: their rendered extent comes from the source
/// contour, which is not kept, so a moved line would keep its old endpoints.
fn move_group(
    results: &mut [ReconstructionResult],
    infos: &[ContourInfo],
    root: usize,
    delta: Point,
) {
    if delta.x.abs() < 1e-9 && delta.y.abs() < 1e-9 {
        return;
    }
    let members = group_members(infos, root);
    if members.iter().any(|&index| {
        matches!(
            results[index].reconstruction,
            Reconstruction::Primitive(Primitive::Line { .. })
        )
    }) {
        return;
    }
    for index in members {
        shift_reconstruction(&mut results[index], delta);
    }
}

/// Detect horizontal text rows among top-level contours.
///
/// A row needs at least three shapes of similar height whose bottoms agree
/// within 15% of the height, following each other horizontally. Three is the
/// minimum where a "row" is statistically meaningful: two icons side by side
/// are a composition, three letters on one baseline are text.
fn detect_text_rows(infos: &[ContourInfo]) -> Vec<Vec<usize>> {
    let top_level: Vec<usize> = (0..infos.len())
        .filter(|&index| infos[index].parent.is_none())
        .collect();
    let mut used = vec![false; infos.len()];
    let mut rows = Vec::new();

    for &seed in &top_level {
        if used[seed] {
            continue;
        }
        let seed_box = infos[seed].bbox;
        let seed_height = seed_box.height();
        if seed_height < 2.0 {
            continue;
        }

        let mut group = vec![seed];
        for &index in &top_level {
            if index == seed || used[index] {
                continue;
            }
            let candidate = infos[index].bbox;
            let height = candidate.height();
            if height <= 0.0 {
                continue;
            }
            let ratio = height / seed_height;
            if !(0.55..=1.8).contains(&ratio) {
                continue;
            }
            if (candidate.max_y - seed_box.max_y).abs() > 0.15 * seed_height.max(height) {
                continue;
            }
            group.push(index);
        }
        if group.len() < 3 {
            continue;
        }

        group.sort_by(|&a, &b| {
            infos[a]
                .bbox
                .min_x
                .partial_cmp(&infos[b].bbox.min_x)
                .unwrap_or(std::cmp::Ordering::Equal)
        });
        let mut heights: Vec<f64> = group
            .iter()
            .map(|&index| infos[index].bbox.height())
            .collect();
        heights.sort_by(|a, b| a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal));
        let median_height = heights[heights.len() / 2];

        let mut start = 0;
        while start < group.len() {
            let mut end = start + 1;
            while end < group.len() {
                let gap = infos[group[end]].bbox.min_x - infos[group[end - 1]].bbox.max_x;
                if gap > 2.5 * median_height {
                    break;
                }
                end += 1;
            }
            if end - start >= 3 {
                for index in &group[start..end] {
                    used[*index] = true;
                }
                rows.push(group[start..end].to_vec());
            }
            start = end;
        }
    }
    rows
}

/// Snap each text row to one shared baseline and return its glyph indices.
///
/// Centres are intentionally not aligned: `O` and `L` have different centre
/// heights even when they sit on the same baseline. Only the bottom edge is
/// typographic, and only near-miss glyphs move - descenders (`g`, `y`) sit
/// farther down than 12% of the row height and stay untouched.
fn snap_text_baselines(
    results: &mut [ReconstructionResult],
    infos: &[ContourInfo],
    rows: &[Vec<usize>],
) -> HashSet<usize> {
    let mut glyphs = HashSet::new();
    for row in rows {
        let mut bottoms: Vec<f64> = row.iter().map(|&index| infos[index].bbox.max_y).collect();
        bottoms.sort_by(|a, b| a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal));
        let baseline = bottoms[bottoms.len() / 2];

        let mut heights: Vec<f64> = row
            .iter()
            .map(|&index| infos[index].bbox.height())
            .collect();
        heights.sort_by(|a, b| a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal));
        let median_height = heights[heights.len() / 2];

        for &index in row {
            glyphs.insert(index);
            let delta = baseline - infos[index].bbox.max_y;
            if delta.abs() > 1e-9 && delta.abs() <= 0.12 * median_height {
                move_group(results, infos, index, Point::new(0.0, delta));
            }
        }
    }
    glyphs
}

/// Snap shapes that sit inside a circle to its centre.
///
/// Restricted to substantial shapes: a triangle inside a ring is meant
/// concentric, a letter inside a badge is not. A shape must cover at least 15%
/// of the circle's bounding box and sit within 12% of the radius, otherwise it
/// is treated as intentional placement.
fn snap_to_containers(
    results: &mut [ReconstructionResult],
    infos: &[ContourInfo],
    glyphs: &HashSet<usize>,
) {
    let circles: Vec<(usize, Circle)> = results
        .iter()
        .enumerate()
        .filter_map(|(index, result)| match &result.reconstruction {
            Reconstruction::Primitive(Primitive::Circle { circle, .. }) => Some((index, *circle)),
            _ => None,
        })
        .collect();
    if circles.is_empty() {
        return;
    }
    let circle_indices: HashSet<usize> = circles.iter().map(|(index, _)| *index).collect();

    // A nested detail (a hole in a letter) belongs to its parent and must not
    // be pulled to the circle centre on its own. A shape nested directly in a
    // circle is independent artwork and may be centred.
    let candidates: Vec<usize> = (0..infos.len())
        .filter(|&index| {
            infos[index].parent.is_none()
                || infos[index]
                    .parent
                    .is_some_and(|parent| circle_indices.contains(&parent))
        })
        .collect();
    for index in candidates {
        if glyphs.contains(&index)
            || matches!(
                results[index].reconstruction,
                Reconstruction::Primitive(Primitive::Circle { .. })
            )
        {
            continue;
        }
        let bbox = infos[index].bbox;
        let center = shape_center(&results[index].reconstruction).unwrap_or_else(|| bbox.center());
        for (_, circle) in &circles {
            let circle_bbox = BBox {
                min_x: circle.center.x - circle.radius,
                min_y: circle.center.y - circle.radius,
                max_x: circle.center.x + circle.radius,
                max_y: circle.center.y + circle.radius,
            };
            if !circle_bbox.contains(bbox) {
                continue;
            }
            if bbox.area() < 0.15 * circle_bbox.area() {
                continue;
            }
            let distance = center.distance_to(circle.center);
            if distance > 1e-9 && distance < circle.radius * 0.12 {
                let delta = Point::new(circle.center.x - center.x, circle.center.y - center.y);
                move_group(results, infos, index, delta);
                break;
            }
        }
    }
}

/// Snap shapes that already agree on an axis onto one shared row or column.
///
/// Text rows are excluded (they are handled by baseline alignment), and only
/// centres that already agree within 2% of the drawing span are merged, so a
/// loose composition stays untouched.
fn snap_shared_axes(
    results: &mut [ReconstructionResult],
    infos: &[ContourInfo],
    glyphs: &HashSet<usize>,
) {
    let entries: Vec<(usize, Point)> = (0..infos.len())
        .filter(|&index| infos[index].parent.is_none() && !glyphs.contains(&index))
        .map(|index| (index, infos[index].bbox.center()))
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

    for axis in [0, 1] {
        let mut values: Vec<(usize, f64)> = entries
            .iter()
            .map(|(index, center)| (*index, if axis == 0 { center.y } else { center.x }))
            .collect();
        values.sort_by(|a, b| a.1.partial_cmp(&b.1).unwrap_or(std::cmp::Ordering::Equal));

        let mut start = 0;
        while start < values.len() {
            let mut end = start + 1;
            while end < values.len() && values[end].1 - values[start].1 <= tolerance {
                end += 1;
            }
            if end - start >= 2 {
                let mean: f64 = values[start..end].iter().map(|value| value.1).sum::<f64>()
                    / (end - start) as f64;
                for (index, value) in &values[start..end] {
                    let delta = if axis == 0 {
                        Point::new(0.0, mean - value)
                    } else {
                        Point::new(mean - value, 0.0)
                    };
                    move_group(results, infos, *index, delta);
                }
            }
            start = end;
        }
    }
}

/// Reconstruct every contour of one drawing.
///
/// Beyond fitting each contour, this applies the design-intent pass: text rows
/// share a baseline, shapes nested in a circle are centred, and elements that
/// already agree on an axis are aligned. Set `design_passes` to false for
/// colour layers, where every shape must stay registered with its mask.
pub fn reconstruct_contours(
    contours: &[Vec<Point>],
    options: ReconstructionOptions,
) -> Vec<ReconstructionResult> {
    let mut results: Vec<ReconstructionResult> = contours
        .iter()
        .map(|contour| reconstruct_contour(contour, options))
        .collect();
    if !options.design_passes || results.len() < 2 {
        return results;
    }

    let infos = contour_infos(contours);
    let rows = detect_text_rows(&infos);
    let glyphs = snap_text_baselines(&mut results, &infos, &rows);
    snap_to_containers(&mut results, &infos, &glyphs);
    snap_shared_axes(&mut results, &infos, &glyphs);
    results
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
    fn noisy_triangle_snaps_to_three_corners() {
        // A hand-drawn triangle whose edges wobble by 0.6 px: the flat
        // tolerance leaves too many vertices, the curve stage bulges the
        // edges. Scale-aware polygon tolerance must recover the three corners.
        let base = dense_polygon(
            &[
                Point::new(0.0, 200.0),
                Point::new(100.0, 0.0),
                Point::new(200.0, 200.0),
            ],
            60,
        );
        let points: Vec<Point> = base
            .iter()
            .enumerate()
            .map(|(index, point)| {
                let wobble = if index % 2 == 0 { 0.6 } else { -0.6 };
                Point::new(point.x + wobble * 0.3, point.y + wobble)
            })
            .collect();

        let result = reconstruct_contour(&points, ReconstructionOptions::default());
        assert_eq!(result.method, "polygon", "got {:?}", result.reconstruction);
        match result.reconstruction {
            Reconstruction::Polygon(vertices) => assert_eq!(vertices.len(), 3),
            other => panic!("expected polygon, got {other:?}"),
        }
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

    fn rect(x0: f64, y0: f64, x1: f64, y1: f64, per_edge: usize) -> Vec<Point> {
        dense_polygon(
            &[
                Point::new(x0, y0),
                Point::new(x1, y0),
                Point::new(x1, y1),
                Point::new(x0, y1),
            ],
            per_edge,
        )
    }

    #[test]
    fn text_row_shares_a_baseline_not_a_centre() {
        // Three letters of different heights whose bottoms are 1-2 px off.
        let letters = [
            rect(0.0, 60.0, 30.0, 100.0, 10),   // tall
            rect(60.0, 72.0, 90.0, 102.0, 10),  // short
            rect(120.0, 59.0, 150.0, 99.0, 10), // tall
        ];
        let results = reconstruct_contours(&letters, ReconstructionOptions::default());

        let centres: Vec<Point> = results
            .iter()
            .map(|r| shape_center(&r.reconstruction).expect("centre"))
            .collect();
        let bottoms: Vec<f64> = results
            .iter()
            .map(|r| match &r.reconstruction {
                Reconstruction::Polygon(points) => {
                    points.iter().map(|p| p.y).fold(f64::MIN, f64::max)
                }
                other => panic!("expected polygon, got {other:?}"),
            })
            .collect();

        assert!(
            bottoms.iter().all(|y| (y - 100.0).abs() < 1e-6),
            "bottoms were {bottoms:?}"
        );
        assert!(
            (centres[0].y - centres[1].y).abs() > 1.0,
            "different-height letters must not share a centre"
        );
    }

    #[test]
    fn descender_is_left_on_its_own_baseline() {
        let letters = [
            rect(0.0, 60.0, 30.0, 100.0, 10),
            rect(60.0, 60.0, 90.0, 100.0, 10),
            rect(120.0, 60.0, 150.0, 100.0, 10),
            rect(180.0, 88.0, 210.0, 118.0, 10), // descender, 18 px below
        ];
        let results = reconstruct_contours(&letters, ReconstructionOptions::default());
        let bottoms: Vec<f64> = results
            .iter()
            .map(|r| match &r.reconstruction {
                Reconstruction::Polygon(points) => {
                    points.iter().map(|p| p.y).fold(f64::MIN, f64::max)
                }
                other => panic!("expected polygon, got {other:?}"),
            })
            .collect();

        assert!(
            (bottoms[3] - 118.0).abs() < 1e-6,
            "descender moved: {bottoms:?}"
        );
    }

    #[test]
    fn glyph_inside_a_badge_is_not_centred() {
        // A small mark near the centre of a big ring is decoration, not a
        // shape that should be pulled onto the circle centre.
        let ring = dense_circle(100.0, 100.0, 60.0, 72);
        let mark = rect(96.0, 100.0, 104.0, 108.0, 4);

        let results = reconstruct_contours(&[ring, mark], ReconstructionOptions::default());
        let centre = shape_center(&results[1].reconstruction).expect("centre");
        assert!((centre.y - 104.0).abs() < 0.2, "mark moved to {centre:?}");
    }

    #[test]
    fn counter_moves_with_its_letter() {
        // Each O is an outer square plus an inner hole. Aligning the baseline
        // must move the hole with its letter.
        let mut contours = Vec::new();
        for (x, y) in [(0.0, 60.0), (60.0, 61.0), (120.0, 60.0)] {
            contours.push(rect(x, y, x + 40.0, y + 40.0, 10));
            contours.push(rect(x + 14.0, y + 14.0, x + 26.0, y + 26.0, 4));
        }

        let results = reconstruct_contours(&contours, ReconstructionOptions::default());
        let inner_bottoms: Vec<f64> = (1..6)
            .step_by(2)
            .map(|index| match &results[index].reconstruction {
                Reconstruction::Polygon(points) => {
                    points.iter().map(|p| p.y).fold(f64::MIN, f64::max)
                }
                other => panic!("expected polygon, got {other:?}"),
            })
            .collect();

        assert!(
            inner_bottoms.iter().all(|y| (y - 86.0).abs() < 1e-6),
            "holes did not follow their letters: {inner_bottoms:?}"
        );
    }

    #[test]
    fn colour_layers_keep_a_long_arc_curved() {
        // A half disc: 0.8% of its size is over four pixels, enough to turn
        // the arc into a few straight lines that leave gaps to the next layer.
        let mut points: Vec<Point> = (0..=300)
            .map(|i| {
                let t = i as f64 / 300.0 * std::f64::consts::PI;
                Point::new(222.0 * t.cos(), 222.0 * t.sin())
            })
            .collect();
        points.extend((1..100).map(|i| Point::new(-222.0 + 4.44 * i as f64, 0.0)));
        points.push(points[0]);
        let options = ReconstructionOptions {
            design_passes: false,
            ..Default::default()
        };
        let result = reconstruct_contour(&points, options);
        assert_eq!(result.method, "bezier");
        let Reconstruction::Curves(curves) = &result.reconstruction else {
            panic!("expected curves, got {:?}", result.reconstruction);
        };
        // Neither the arc nor the straight side may bulge or lose its shape.
        for curve in curves {
            for step in 0..=20 {
                let p = curve.evaluate(step as f64 / 20.0);
                let from_arc = (p.distance_to(Point::new(0.0, 0.0)) - 222.0).abs();
                assert!(from_arc.min(p.y.abs()) < 1.0, "{p:?}");
            }
        }
    }

    #[test]
    fn design_passes_can_be_disabled_for_colour_layers() {
        let left = rect(0.0, 100.0, 40.0, 140.0, 10);
        let right = rect(200.0, 103.0, 240.0, 143.0, 10);
        let options = ReconstructionOptions {
            design_passes: false,
            ..Default::default()
        };

        let results = reconstruct_contours(&[left, right], options);
        let centres: Vec<Point> = results
            .iter()
            .map(|r| shape_center(&r.reconstruction).expect("centre"))
            .collect();
        assert!((centres[0].y - centres[1].y).abs() > 1.0);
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

    #[test]
    fn rotated_ellipse_has_baked_coordinates_not_a_transform() {
        let angle = 0.5_f64;
        let (cos, sin) = (angle.cos(), angle.sin());
        let mut points: Vec<Point> = (0..72)
            .map(|i| {
                let t = i as f64 / 72.0 * std::f64::consts::TAU;
                let local_x = 50.0 * t.cos();
                let local_y = 20.0 * t.sin();
                Point::new(
                    100.0 + local_x * cos - local_y * sin,
                    100.0 + local_x * sin + local_y * cos,
                )
            })
            .collect();
        points.push(points[0]);

        let result = reconstruct_contour(&points, Default::default());
        assert_eq!(result.method, "ellipse");
        assert!(
            !result.svg.contains("transform"),
            "export must not need a transform: {}",
            result.svg
        );
        assert!(result.svg.starts_with("<path"));
    }
}
