//! Demonstration of the reconstruction pipeline: contour in, SVG out.
//!
//! Run: cargo run -p vectorforge-svg-core --example reconstruct_demo

use vectorforge_geometry_core::Point;
use vectorforge_svg_core::{reconstruct_contour, ReconstructionOptions};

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

fn dense_ellipse(rx: f64, ry: f64, rotation: f64, n: usize) -> Vec<Point> {
    let (cos, sin) = (rotation.cos(), rotation.sin());
    let mut points: Vec<Point> = (0..n)
        .map(|i| {
            let t = i as f64 / n as f64 * std::f64::consts::TAU;
            let (x, y) = (rx * t.cos(), ry * t.sin());
            Point::new(x * cos - y * sin, x * sin + y * cos)
        })
        .collect();
    points.push(points[0]);
    points
}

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

fn wave(n: usize) -> Vec<Point> {
    (0..n)
        .map(|i| {
            let x = i as f64 * 4.0;
            Point::new(x, (x * 0.15).sin() * 12.0)
        })
        .collect()
}

fn show(name: &str, points: &[Point]) {
    let result = reconstruct_contour(points, ReconstructionOptions::default());
    println!("== {name} ==");
    println!(
        "input : {} points · first {:?} · last {:?}",
        points.len(),
        points.first().expect("non-empty"),
        points.last().expect("non-empty")
    );
    println!("method: {}", result.method);
    println!("output: {}", result.svg);
    println!();
}

fn main() {
    show("circle contour", &dense_circle(100.0, 100.0, 40.0, 72));
    show(
        "square contour",
        &dense_polygon(
            &[
                Point::new(0.0, 0.0),
                Point::new(20.0, 0.0),
                Point::new(20.0, 20.0),
                Point::new(0.0, 20.0),
            ],
            20,
        ),
    );
    show("ellipse contour", &dense_ellipse(50.0, 20.0, 0.3, 64));
    show("open sine wave", &wave(60));
    show(
        "straight line",
        &(0..=20)
            .map(|i| Point::new(i as f64, 5.0))
            .collect::<Vec<_>>(),
    );
}
