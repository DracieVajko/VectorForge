# 03 — UX, Screens and Workflows

## 1. Desktop application shell

Primary navigation:
- Home / Recent Projects
- New Reconstruction
- Vector Editor
- Model Center
- Learning & Preferences
- Brand Manual
- Settings

The main workspace is a native desktop window. The interface may use a bundled webview UI through Tauri, but it is not a hosted website and must not require a browser tab or web server.

## 2. First-run experience

1. Welcome and privacy summary.
2. Detect operating system, CPU, RAM, GPU and available disk space.
3. Ask whether the user wants Local-only or Hybrid mode.
4. Detect existing local inference providers (optional).
5. Offer recommended models with download sizes and license details.
6. Let user skip all model downloads and use non-AI vector tools.
7. Ask where model files, projects and cache should be stored.
8. Open a sample project or start a new one.

Do not force a login or model download to use basic vector functionality.

## 3. New project workflow

- Import image or start from an optional image-generation connector.
- Choose project type: Logo, Icon, Illustration, Infographic, Technical Diagram, General.
- Choose processing mode: Autonomous, Guided, Adaptive.
- Choose design profile: Preserve Original, Geometric Minimalist, Organic, Corporate, Technical, Infographic, Custom.
- Set quality/speed preference and maximum processing time.
- Run analysis.

## 4. Analysis review screen

Show:
- Original image.
- Detected objects and masks.
- Proposed object hierarchy.
- Text candidates.
- Colors.
- Geometric primitive candidates.
- Relationships and constraints.
- Confidence and reasons.
- Warnings, such as ambiguous overlaps or low-resolution text.

Users can approve all, approve selected proposals or edit them.

## 5. Clickable annotation

Interaction model:
- Click object in canvas or layer tree to select.
- Shift-click to add/remove selection.
- Point/box prompt for segmentation.
- Drag handles to refine mask.
- Merge, split, group, ungroup and relabel.
- Set parent/child relationship.
- Mark symmetric pair or intentional asymmetry.
- Lock geometry or color.
- Add a note explaining design intent.

The canvas should display selection outlines, object IDs, relation guides, symmetry axes and confidence indicators as overlays. These overlays must not become part of the exported artwork.

## 6. Reconstruction review

Present:
- Raster original.
- Reconstructed vector.
- Overlay/difference view.
- Object and path counts.
- Geometric constraints applied.
- Warnings and validation results.
- Editable list of detected primitives and curves.

Allow per-object operations:
- Preserve exactly.
- Smooth boundary.
- Fit primitive.
- Match sibling dimensions.
- Align.
- Enforce symmetry.
- Keep intentional asymmetry.
- Simplify nodes.
- Restore original contour.

## 7. Modes

### Autonomous
The pipeline proceeds automatically. It stops only for blocking decisions or explicit user-defined approval gates. User can review the result and undo any change.

### Guided
The app presents major decisions: object grouping, text recognition, symmetry, geometry fitting, color cleanup and redesign suggestions.

### Adaptive
Ask when:
- Confidence is below task-specific threshold.
- Two plausible interpretations lead to materially different output.
- A hard constraint conflicts with source geometry.
- Text/font recognition is uncertain.
- A redesign would alter identity-bearing features.
- A destructive operation is requested.

Never use one global confidence threshold for every task.

## 8. Versioning and undo

Every major pipeline stage creates a recoverable checkpoint. User edits are recorded as operations. Keep original input immutable. Support undo/redo, named versions and restore-to-version.

## 9. Model Center

For each model:
- Name and task category.
- Publisher and exact source.
- License and usage restrictions.
- Version/revision and checksum.
- Download size and installed size.
- Hardware recommendation.
- Supported backends.
- Quantization and precision.
- Capabilities and known limitations.
- Download, pause, resume, verify, update, remove.

## 10. Learning settings

Separate switches:
- Save correction history locally.
- Use corrections for personal preference adaptation.
- Enable local fine-tuning experiments.
- Contribute selected examples to community dataset.
- Include source images/masks in contribution (separate explicit consent).

Before upload, show a preview of the exact records and files. No background contribution without explicit consent.

## 11. Brand manual workflow

1. Select approved logo and variants.
2. Confirm brand name, description and tone.
3. Review color palette and typography.
4. Review geometric construction and clear-space proposal.
5. Choose manual template.
6. Edit all generated text and mockups.
7. Export PDF/HTML.
8. Store manual version inside the project.

## 12. Accessibility and interaction

Keyboard shortcuts for import, save, undo/redo, select, pan/zoom, group/ungroup, export and switching panels. Provide high-contrast mode, scalable UI and non-color-only status indicators.
