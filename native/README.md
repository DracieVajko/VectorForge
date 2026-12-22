# VectorForge Native Core

Rust workspace behind VectorForge's deterministic geometry pipeline. It
converts raster contours into editable SVG primitives — circles, ellipses,
lines, polygons, Bézier paths and polylines — using geometry inference,
simplification, fitting and design-intent passes.

## Crates

| Crate | Binary / library | Role |
|---|---|---|
| `geometry-core` | `vectorforge-geometry-core` | Points, Béziers, primitives, ellipses, simplification, symmetry and constraints |
| `svg-core` | `vectorforge-svg-core` | Contour reconstruction into SVG elements, design passes, example demo |
| `cli` | `vectorforge` binary | Stdin JSON → stdout JSON bridge used by the Python sidecar and verification scripts |

## Requirements

- Rust stable (edition 2021)
- On Windows without MSVC build tools, use the GNU toolchain:
  `rustup toolchain install stable-x86_64-pc-windows-gnu` and
  `cargo +stable-x86_64-pc-windows-gnu test`. The Tauri desktop shell itself
  still requires MSVC.

## Build, test and lint

```bash
cd native
cargo build -p vectorforge-cli            # debug binary -> target/debug/vectorforge(.exe)
cargo build --release -p vectorforge-cli  # release binary for packaging
cargo test --offline --locked             # 3 + 50 + 21 = 74 tests
cargo fmt --all -- --check
cargo clippy --all-targets --offline --locked -- -D warnings
```

The backend looks for the CLI via `VECTORFORGE_CLI`, next to the frozen
sidecar, or at `native/target/debug/vectorforge`. Build the debug CLI before
running backend integration tests or `scripts/debug_all.py`.

## CLI contract

The `vectorforge` binary reads one JSON request from stdin and writes one JSON
response to stdout:

```bash
echo '{"contours": [[[0,0],[10,0],[10,10],[0,10],[0,0]]],
       "options": {"tolerance": 0.75}}' | ./target/debug/vectorforge
```

Request fields:

- `contours`: array of closed polylines (`[[x, y], ...]`)
- `options` (all optional): `tolerance`, `polygon_max_vertices`, `fit_curves`,
  `bezier_error`, `corner_threshold`, `design_passes`

Response fields:

- `results`: one item per contour with `method`
  (`circle`, `ellipse`, `line`, `polygon`, `bezier`, `polyline`, `empty`),
  emitted `svg` element(s) and `points`
- `summary`: counts per inferred method

## Example

`svg-core/examples/reconstruct_demo.rs` demonstrates library usage; run with
`cargo run -p vectorforge-svg-core --example reconstruct_demo`.

## Pipeline rules

Implemented rules and their guarding tests are documented in
[`docs/RECONSTRUCTION_RULES.md`](../docs/RECONSTRUCTION_RULES.md); export
semantics are in [`docs/EXPORT_FORMATS.md`](../docs/EXPORT_FORMATS.md). The
sidecar wraps this CLI through `backend/app/engines/vectorize.py` and never
rewrites the returned SVG geometry.

Related: [root README](../README.md) · [install guide](../docs/INSTALL.md) ·
[verification scripts](../scripts/README.md)
