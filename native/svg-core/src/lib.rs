//! SVG document helpers for VectorForge.
//!
//! SVG is a first-class export format; this crate builds native SVG elements
//! from the geometry core. The internal project format stays VFD.

use vectorforge_geometry_core::Circle;

pub mod reconstruct;
pub use reconstruct::{
    reconstruct_contour, reconstruct_contours, Reconstruction, ReconstructionOptions,
    ReconstructionResult,
};

/// Render a circle as a native SVG element (not a path approximation).
pub fn circle_to_svg(circle: Circle, fill: &str) -> String {
    format!(
        r#"<circle cx="{cx}" cy="{cy}" r="{r}" fill="{fill}" />"#,
        cx = circle.center.x,
        cy = circle.center.y,
        r = circle.radius,
        fill = fill
    )
}

/// Wrap element markup in a minimal SVG document.
pub fn document(width: f64, height: f64, body: &str) -> String {
    format!(
        r#"<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">{body}</svg>"#
    )
}

#[cfg(test)]
mod tests {
    use super::*;
    use vectorforge_geometry_core::Point;

    #[test]
    fn circle_is_exported_as_native_svg_element() {
        let circle = Circle::new(Point::new(100.0, 100.0), 50.0);
        let svg = circle_to_svg(circle, "#ff0000");
        assert_eq!(
            svg,
            r##"<circle cx="100" cy="100" r="50" fill="#ff0000" />"##
        );
    }

    #[test]
    fn document_contains_viewbox() {
        let doc = document(200.0, 100.0, "");
        assert!(doc.contains(r#"viewBox="0 0 200 100""#));
    }
}
