# Reconstruction rules

What VectorForge infers from a raster, and the evidence behind each rule. Every
rule below has a regression test; the test names are listed so a change can be
checked quickly.

## Geometry inference (Rust, `native/`)

| Rule | Behaviour | Test |
|---|---|---|
| Scale-aware primitive tolerance | A primitive is accepted within `max(tolerance, 1% of the contour diagonal)`. A 400 px ring that wobbles by 2 px is still a circle; a triangle never is. | `wobbly_ring_is_still_a_circle` |
| Primitives need dense samples | Circles and ellipses require at least 8 samples. Four corners of any rectangle lie on one circle, so a 3x35 px stem used to become a 17 px-radius circle that covered the letter. | `four_corner_strip_is_not_a_circle`, `letter_d_straight_stem_is_not_an_ellipse` |
| Circle sanity | A circle must have a roughly square bounding box, a radius close to half of it, most of the fitted circle's area (`>= 90%`) and no large angular gap. | `detect_returns_circle_for_round_contour`, `thin_arc_is_not_a_circle`, `thin_ring_contour_is_not_a_circle` |
| Ellipse sanity | A fitted ellipse must fill its point bounding box; a `D` with a straight stem cannot be rounded into an `O`. It also needs `>= 90%` of its area and no large angular gap, because an arc fits an ellipse with tiny radial error. | `letter_d_straight_stem_is_not_an_ellipse`, `thin_arc_is_not_a_circle` |
| Scale-aware polygon tolerance | Polygon simplification uses `max(tolerance, 0.5% of the diagonal)`. A noisy hand-drawn triangle snaps to three corners instead of falling through to bulging curves. | `noisy_triangle_snaps_to_three_corners` |
| Staircase removal | Douglas-Peucker runs at `0.75 * tolerance` before curve fitting; a quarter-pixel threshold kept every pixel jaggy. | `messy_wave_fits_within_tolerance` |
| Straight runs stay straight | A run within `bezier_error` of its chord is emitted as a cubic whose handles lie on the chord. Letter stems stop wobbling. | `noisy_straight_run_is_fitted_exactly_straight` |
| Corner splitting | The fitter splits at sharp turns measured on the dense contour (40 degrees within ±4 points by default), and leaves rounded turns to the curve fit. Fitting across a corner swung a control handle outside the glyph and turned `D` into `O`. | `letter_d_corner_does_not_loop`, `dense_corner_detects_a_right_angle`, `dense_corner_detects_an_acute_corner`, `dense_corner_ignores_a_rounded_arc` |
| Handle cap | Bézier handles are capped at 2x the chord. A 2 px closing segment could otherwise grow a 200 px spike on a 44 px letter. | `short_closing_segment_does_not_spike` |
| Baked ellipses | Axis-aligned ellipses stay native `<ellipse>`; rotated ones become a path with baked coordinates. No `transform` reaches an export. | `rotated_ellipse_has_baked_coordinates_not_a_transform` |

## Design intent (Rust, `reconstruct_contours`)

These passes only run in mono/filled mode. Colour layers pass
`design_passes: false`.

- **Text rows.** Three or more top-level contours of similar height (ratio
  0.55-1.8) whose bottoms agree within 15% of the height, following each other
  horizontally (gap <= 2.5x the median height), form a text row. The row shares
  the median bottom (baseline). Only glyphs within 12% of the row height move,
  so descenders (`g`, `y`) stay put. Centres are never aligned: `O` and `L` have
  different centre heights on one baseline.
  Tests: `text_row_shares_a_baseline_not_a_centre`,
  `descender_is_left_on_its_own_baseline`.
- **Counters move with their letter.** Every contour nested inside another is a
  child and moves with its parent, so a baseline-nudged `O` keeps its hole.
  Test: `counter_moves_with_its_letter`.
- **Containers.** A shape inside a circle is centred only when it covers at
  least 15% of the circle's bounding box and sits within 12% of the radius. A
  triangle inside a ring is centred; a letter inside a badge is not.
  Test: `nested_shape_is_snapped_to_the_circle_centre`,
  `glyph_inside_a_badge_is_not_centred`.
- **Shared axes.** Elements already within 2% of the drawing span on one centre
  axis are aligned. Text row members are excluded. Loose compositions are left
  alone. Test: `shapes_on_one_row_are_aligned`,
  `distant_shapes_keep_their_place`.
- **No movement of line primitives.** A line's rendered extent comes from the
  source contour; moving it would keep the old endpoints, so its group is not
  translated.

## Colour reconstruction (Python, `backend/app/engines/color_trace.py`)

| Rule | Behaviour | Test |
|---|---|---|
| Max-coverage quantization | Keeps rare high-contrast colours. Median cut assigned white wordmarks to `#6c8284` (measured); max coverage gives `#fbfcfc`. | `test_reconstruction_produces_coloured_layers` |
| Two-tone line art | When two neutral colours cover at least 98% of the image and the dominant one is light (paper, luminance >= 190/255), quantize with twice the palette entries before merging. 16 entries spent too much of the palette on anti-aliasing greys and the ink boundary got chunky; `otl2h` MAE 9.56 -> 2.60 with the same two output layers. A dark logo background with white text is excluded (re-quantizing split its gradient into speckles). | `test_line_art_detection`, `test_dark_logo_background_is_not_line_art` |
| Perceptual merging | OkLab distance <= 0.09 with a 30-degree hue guard. Merges `#089a31`/`#12b430`; keeps navy and olive apart. | `test_near_identical_greens_are_merged`, `test_dark_navy_and_olive_are_kept_apart` |
| Rare-shade folding | Entries below 0.2% are reassigned to the nearest hue-compatible real colour. Anti-aliasing fringes stop becoming layers. | covered by trace tests |
| Mask cleanup | A 3x3 rank filter keeps pixels with at least four foreground neighbours: 1 px seams vanish, 2 px glyph strokes survive. | `test_one_pixel_line_is_cleaned_but_a_three_pixel_stroke_survives` |
| Counters below the floor | A small ring enclosed by a kept ring is a counter and is retained. | `test_counter_survives_an_area_floor_above_its_size` |
| Thin glyphs survive | The speckle floor is `0.00001` of the image area (about 42 px at 2048). A 2 px `I` stroke in a tagline is kept; one-pixel JPEG seams are still removed by mask cleanup. | `test_one_pixel_line_is_cleaned_but_a_three_pixel_stroke_survives` |
| Sliver rejection | Rings longer than 30 px and thinner than 3.5% of their length are dropped; they are JPEG seams, not artwork. | `test_long_thin_sliver_is_rejected` |
| True background | The `<rect>` uses the most common exact border colour. The palette may choose one dark entry for navy and olive artwork; the border is the authority. | `test_background_uses_the_real_border_colour` |
| Background as a region | Scanline flood fill from the border marks background **pixels**: a step is allowed only between neighbouring colours within OkLab 0.06, so the walk follows a smooth gradient but cannot cross a sharp artwork edge. An enclosed counter that happens to share the border colour stays a foreground layer. | `test_smooth_gradient_is_absorbed`, `test_sharp_edge_is_not_crossed`, `test_enclosed_counter_stays_foreground` |
| Background palette graph | A palette-entry walk still groups colours for the background gradient fit and the cut-out markup; it no longer decides which pixels become layers. | `test_transparent_flat_background_is_cut_out`, `test_gradient_background_becomes_a_real_gradient` |
| Background gradient | A linear or radial gradient is fitted to the background pixels and emitted as a real SVG gradient. A flat background stays a rect. | `test_gradient_background_becomes_a_real_gradient` |
| Gradient artwork | If the whole foreground fits one linear 8-stop ramp (smooth steps, no brand-colour jump), it becomes one compound shape with one gradient instead of many flat bands. A two-colour logo fails the fit and keeps its layers. | `test_gradient_artwork_layer_gets_a_real_gradient`, `test_two_distinct_colours_stay_distinct` |
| Native resolution | Both mono and colour trace up to 2048 px. `STUDIOS` at 20 px tall is unreadable at 640; at 2048 it is legible. | `test_smaller_max_side_is_faster_and_still_valid` |
| Small inputs are upscaled | A colour input whose longest side is below 1024 px is upscaled with nearest-neighbour (up to 4x) before tracing. At 275 px a calligraphic stroke is one pixel and mask cleanup erases it; coordinates still map back to the original canvas. | `test_small_colour_image_is_upscaled_for_thin_strokes`, `test_tiny_colour_image_is_capped_at_four_times` |

### Layers without seams (`layer_stack.py`)

- **Every pixel has one owner.** Soft edges and removed specks go to the
  neighbour with the closest colour, so nothing is left uncovered.
- **Lower layers continue 5 px or more under the upper ones.** The largest is painted
  first. One outline alone then decides where two colours meet. The added part
  stays 1 px inside the artwork, so the outer shape does not change.
- **Colour layers follow the traced edge.** An exact circle or polygon may
  differ by one tolerance, not by a share of its size, and curves are checked
  against the whole contour (`fit_closed_contour`).
- **Flat shades are not merged.** A colour with many pixels within 4 levels and
  few up to 10 levels away fills an area; the steps of a gradient do not look
  like that.

`tests/test_layer_stack.py` counts pixels whose colour does not occur in the
sample within 1.5 px. SVG, PDF and EPS give the same numbers:

| Sample picture | 0.2.0 | 0.2.1 |
|---|---|---|
| 1x (640 px) | 2901 | 1 |
| 4x (2560 px) | 42298 | 86 |

On the 13 test pictures the mean error fell from 4.81 to 4.76 and the edge
score rose from 0.962 to 0.973. Two detailed pictures (`IMG_9038`, `IMG_9039`)
got about 1.3 levels worse.

## Research basis

The colour rules follow what VTracer does at the source level: agglomerate
colours by area, fold thin fringes into their parent, order layers largest
first, and keep one-pixel seams out of the mask. Potrace's colour workflow
confirms the same stacking principle: darker/narrower bands paint over wider
ones, so boundary drift cannot open a hole. The text rule is the standard glyph
clustering heuristic (baseline plus x-height grouping, tolerance about 0.2x the
x-height) rather than OCR: replacing a traced brand wordmark with a guessed
font would be a different promise, not a better trace.

## Smoothing control (`smoothing`, 0..1)

One user-facing knob scales the detail of a trace instead of exposing every
internal constant. `0` keeps maximum detail, `0.5` reproduces the tuned
defaults exactly, `1` merges and smooths aggressively. The API accepts it as
`smoothing` on `POST /api/v1/reconstruct` and the canvas shows it as a 0-100
slider.

| Value | Palette merge | Speckle floor | Rare colour | Point simplify | Bezier error | Native tolerance | Corner threshold |
|---|---|---|---|---|---|---|---|
| 0.0 | 2 | 2e-6 | 0.001 | 0 | 0.45 | 0.40 | 0.940 (20°) |
| 0.5 | 12 | 1e-5 | 0.002 | 0 | 1.25 | 0.75 | 0.766 (40°) |
| 1.0 | 22 | 1.8e-5 | 0.003 | 2.0 | 2.05 | 1.10 | -0.500 (120°) |

The corner threshold is the Potrace `alphamax` idea in cosine form. The
decision is made on the **dense** contour: a sharp corner concentrates its turn
within a few pixels, while a rounded corner spreads the same turn along the arc.
A kept vertex becomes a hard split when at least the threshold of turn sits in
a ±4-point window and most of the wider turn is there too, so a right angle or
an acute 45° corner stays hard and a rounded corner stays smooth. Lower values
only split at sharper turns. `0.5` (40°) is the default; the API also accepts
`corner_threshold` directly (`-1..1`) for callers that do not use `smoothing`.

Colour tracing runs with `design_passes=false`: each colour layer is a fragment
of one artwork, and snapping a fragment's centre opens a crack between fills.
Direct engine callers now get that production default too; the earlier research
harness accidentally ran the mono design pass and measured the cracks as error
(`a pr` MAE 2.96 -> 1.90, Edge F1 0.742 -> 0.921 after the fix).

Measured on the sample corpus: ECO LAB drops from 39.6 KB of SVG at 0 to
22.1 KB at 1 with the same five colour layers; NOVA goes from 40 shapes to 32.
`test_midpoint_matches_the_default_pipeline` pins the midpoint to the previous
output, and `test_smoothing_reaches_the_native_options` checks the wiring.

## Text instead of tracing (OCR, optional)

When `ocr_text` is enabled and Tesseract is installed, small confident
alphanumeric regions are OCR'd, matched against the fonts installed on the
machine and replaced by a real `<text>` element. The pixels under them are
blanked with the surrounding colour before tracing, so they do not also become
vector blobs. Large or uncertain lettering is left alone (`plain_text: false`)
because it is custom art, not a font. Font metadata is cached, so ranking the
624 fonts of a stock Windows install costs about a second per process.

## Performance (pure Python, no numpy)

A 2048x2048 colour trace was dominated by per-pixel Python loops. Three
C-level shortcuts keep it responsive without adding a dependency:

- layer masks use `bytes.translate` plus one big-int `AND` against the
  background mask (about 14x faster than a per-pixel comprehension);
- bounding boxes use row-wise `bytearray.find`/`rfind` instead of scanning
  every pixel;
- the background flood fill tests palette pairs through a 256x256 lookup
  table instead of recomputing OkLab distances per neighbour.

Measured on `a pr.jpeg` (2048x2048, 9 layers): 23.6 s -> 7.2 s. `otl2h`
17.9 s -> 8.5 s, `IMG_9039` 3.2 s. Output is byte-identical before and after;
the full suite pins the shapes.
