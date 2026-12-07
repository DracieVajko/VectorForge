# 01 — Product Brief

## 1. Product vision

Build a cross-platform desktop application that transforms raster artwork into professional, editable vector documents by combining computer vision, AI-assisted interpretation, geometric optimization and human feedback.

The differentiator is **design-aware reconstruction**. A conventional tracer approximates visible pixels with paths. VectorForge should infer the underlying design system where possible: circles should become circles, repeated elements should share dimensions, symmetry should be detected but not forced, curves should be smooth, text should remain editable when feasible, and object relationships should be preserved.

## 2. Product promise

"From image to editable design system — not just from pixels to paths."

VectorForge should:
- Reconstruct geometry instead of merely tracing every edge.
- Preserve the original identity and recognizable features.
- Offer controlled refinement, not uncontrolled redesign.
- Explain important inferences and let users correct them.
- Produce structured SVG and other practical deliverables.
- Generate a design/brand manual from verified project data.
- Learn user preferences locally, with explicit controls over training and sharing.

## 3. Target users

- Logo designers and brand designers.
- Freelancers and small studios.
- Illustrators and icon designers.
- Technical illustrators and infographic creators.
- Makers and engineers who need clean vector artwork.
- Users who generate raster images with image models but need editable vector output.

## 4. Core use cases

### A. Reconstruct a logo
Input: PNG/JPG/WebP or generated raster image.  
Output: layered SVG with geometric primitives, paths, colors, text where possible, and a reconstruction report.

### B. Refine a rough design
Input: low-resolution, uneven or hand-created design.  
Output: cleaned geometry with user-controlled symmetry, alignment, spacing, smoothness and shape regularity.

### C. Rebuild an infographic
Input: raster infographic or diagram.  
Output: vector objects, text elements, lines, shapes, groups and editable layers. Preserve content and hierarchy.

### D. AI-assisted creation
Input: text prompt or image generation result.  
Output: generated raster concept followed by vector reconstruction. Direct vector generation may be supported later, but raster-to-vector remains a distinct path.

### E. Create brand guidelines
Input: approved logo family, palette and typography.  
Output: PDF/HTML/PPTX/Markdown brand manual with construction grid, safe area, variants, colors, typography and usage examples.

## 5. Processing modes

- **Autonomous:** run the complete pipeline using the selected quality profile; ask only for blocking decisions.
- **Guided:** present analysis, detected objects, relationships and geometry proposals for approval.
- **Adaptive:** continue automatically when confidence and impact are acceptable; ask when uncertainty or design impact is high.

A user can select the default mode globally and override it per project.

## 6. Design profiles

Profiles are structured configurations, not merely system prompts:
- Geometric Minimalist: regular primitives, alignment, low node count.
- Organic: natural curves, shape fidelity, avoid forced symmetry.
- Corporate: consistency, legibility, scalable variants.
- Technical: dimension accuracy, line styles, grid and topology.
- Infographic: text hierarchy, alignment, grouping and readability.
- Preserve Original: minimal deviation from the input.
- Redesign: larger changes allowed only within user-approved constraints.

Profiles control optimization weights, validation rules, model routing and UI defaults.

## 7. Non-goals for the first release

- Replacing Adobe Illustrator or Affinity Designer as full-featured illustration suites.
- Perfectly recovering original vector source from arbitrary raster images.
- Guaranteed identification of the exact font used in an image.
- Automatic creation of legally safe or trademark-cleared logos.
- Full CAD-grade dimensional reconstruction.
- Automatic training of large foundation models on every user correction.
- Bundling large models inside the installer.

## 8. Success criteria

- The output is genuinely editable, not a single embedded bitmap.
- Common geometric logos contain native circles, ellipses, rectangles and polygons where appropriate.
- The user can inspect and correct object segmentation and relationships.
- The application can explain uncertain decisions.
- Projects reopen with full editability and history.
- Exported SVG renders consistently in supported vector editors.
- Local workflows work without a cloud account.
- The app installs and launches on all supported operating systems.
