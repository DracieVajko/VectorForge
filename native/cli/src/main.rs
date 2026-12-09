//! VectorForge geometry CLI.
//!
//! Reads one JSON request from stdin and writes one JSON response to stdout:
//!
//! ```json
//! {"contours": [[[0,0],[1,0],[1,1]]], "options": {"tolerance": 0.75}}
//! ```
//!
//! This is the Phase 0 IPC bridge between the Python sidecar and the native
//! geometry core. A long-running service (or shared library) replaces it
//! later without changing the geometry API.

use std::io::Read;

use serde::{Deserialize, Serialize};
use vectorforge_geometry_core::Point;
use vectorforge_svg_core::{reconstruct_contours, ReconstructionOptions};

#[derive(Debug, Default, Deserialize)]
struct Options {
    tolerance: Option<f64>,
    polygon_max_vertices: Option<usize>,
    fit_curves: Option<bool>,
    bezier_error: Option<f64>,
    corner_threshold: Option<f64>,
    design_passes: Option<bool>,
}

#[derive(Debug, Deserialize)]
struct Request {
    contours: Vec<Vec<[f64; 2]>>,
    #[serde(default)]
    options: Options,
}

#[derive(Debug, Serialize)]
struct ContourResult {
    method: String,
    svg: String,
    points: usize,
}

#[derive(Debug, Default, Serialize)]
struct Summary {
    total: usize,
    circle: usize,
    ellipse: usize,
    line: usize,
    polygon: usize,
    bezier: usize,
    polyline: usize,
    empty: usize,
}

#[derive(Debug, Serialize)]
struct Response {
    results: Vec<ContourResult>,
    summary: Summary,
}

fn run(input: &str) -> Result<String, String> {
    let request: Request =
        serde_json::from_str(input).map_err(|e| format!("invalid request: {e}"))?;
    let defaults = ReconstructionOptions::default();
    let options = ReconstructionOptions {
        tolerance: request.options.tolerance.unwrap_or(defaults.tolerance),
        polygon_max_vertices: request
            .options
            .polygon_max_vertices
            .unwrap_or(defaults.polygon_max_vertices),
        fit_curves: request.options.fit_curves.unwrap_or(defaults.fit_curves),
        bezier_error: request
            .options
            .bezier_error
            .unwrap_or(defaults.bezier_error),
        corner_threshold: request
            .options
            .corner_threshold
            .unwrap_or(defaults.corner_threshold),
        design_passes: request
            .options
            .design_passes
            .unwrap_or(defaults.design_passes),
    };

    let mut summary = Summary::default();
    let mut results = Vec::with_capacity(request.contours.len());

    let all: Vec<Vec<Point>> = request
        .contours
        .iter()
        .map(|contour| contour.iter().map(|p| Point::new(p[0], p[1])).collect())
        .collect();
    // Batch reconstruction so the design-intent pass can align nested shapes.
    for (points, result) in all.iter().zip(reconstruct_contours(&all, options)) {
        summary.total += 1;
        match result.method {
            "circle" => summary.circle += 1,
            "ellipse" => summary.ellipse += 1,
            "line" => summary.line += 1,
            "polygon" => summary.polygon += 1,
            "bezier" => summary.bezier += 1,
            "empty" => summary.empty += 1,
            _ => summary.polyline += 1,
        }
        results.push(ContourResult {
            method: result.method.to_string(),
            svg: result.svg,
            points: points.len(),
        });
    }

    serde_json::to_string(&Response { results, summary }).map_err(|e| e.to_string())
}

fn main() {
    let mut input = String::new();
    if let Err(error) = std::io::stdin().read_to_string(&mut input) {
        eprintln!("error: cannot read stdin: {error}");
        std::process::exit(1);
    }
    match run(&input) {
        Ok(output) => println!("{output}"),
        Err(error) => {
            eprintln!("error: {error}");
            std::process::exit(1);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn circle_contour_is_summarized() {
        let mut contour = Vec::new();
        for i in 0..72 {
            let t = i as f64 / 72.0 * std::f64::consts::TAU;
            contour.push([20.0 + 10.0 * t.cos(), 20.0 + 10.0 * t.sin()]);
        }
        contour.push(contour[0]);
        let request = serde_json::json!({ "contours": [contour] }).to_string();

        let response: serde_json::Value =
            serde_json::from_str(&run(&request).expect("run")).expect("json");
        assert_eq!(response["summary"]["circle"], 1);
        assert_eq!(response["results"][0]["method"], "circle");
        assert!(response["results"][0]["svg"]
            .as_str()
            .expect("svg")
            .starts_with("<circle"));
    }

    #[test]
    fn invalid_request_is_rejected() {
        assert!(run("not json").is_err());
    }

    #[test]
    fn options_are_applied() {
        let request = serde_json::json!({
            "contours": [[[0,0],[1,0],[2,0],[3,0]]],
            "options": { "tolerance": 0.1 }
        })
        .to_string();
        let response: serde_json::Value =
            serde_json::from_str(&run(&request).expect("run")).expect("json");
        assert_eq!(response["summary"]["line"], 1);
    }
}
