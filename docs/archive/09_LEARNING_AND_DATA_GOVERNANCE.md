# 09 — Learning, Personalization and Community Data

## 1. Three independent layers

### A. Local history
Save corrections, preferences and accepted/rejected suggestions for undo, reproducibility and analytics. This does not imply model training.

### B. Personal adaptation
Use local history to adapt profiles, defaults, ranking and recommendations. Initially use deterministic preference rules and small classifiers; do not fine-tune a foundation model by default.

### C. Community contribution
An optional, separate opt-in to share selected records with a project-controlled dataset service. This must not be enabled by default.

## 2. What can be learned

- Whether user accepts or rejects proposed symmetry.
- Preferred node complexity.
- Preferred curve smoothness.
- Shape-class corrections.
- Object grouping and hierarchy.
- Preferred palette preservation.
- Which reconstruction candidate the user selects.
- Profile-specific quality preferences.

## 3. Data quality

A correction is not automatically a good training label. Require:
- Explicit user action or confirmation.
- Valid project state.
- Source and target geometry linkage.
- Model/engine version provenance.
- Duplicate detection.
- Consistency checks.
- Optional expert review for community datasets.

## 4. Dataset schema

Each example should include:
- `example_id`
- task and profile
- input modality and asset reference
- object/mask/contour reference
- model proposal and confidence
- user action and corrected target
- final approved geometry
- model and engine versions
- consent scope
- license/rights declaration
- quality status

Keep raw image data separate from metadata. Community uploads should support metadata-only or geometry-only contribution where useful, but do not claim such data is anonymous by default.

## 5. Personalization before fine-tuning

Start with:
- User preference profile.
- Per-profile weights.
- Rule adaptation.
- Candidate ranking.
- Reusable project templates.

These methods are easier to inspect and reverse than fine-tuning.

## 6. Fine-tuning

Later, evaluate LoRA/QLoRA only for compatible models and tasks where there is sufficient clean data. Training is optional and should be a separate workflow.

Before enabling an adapter:
1. Establish baseline benchmark.
2. Split training/validation/test data by project/source to prevent leakage.
3. Train adapter.
4. Evaluate on fixed benchmark and user-specific holdout.
5. Check regressions and bias.
6. Require user approval.
7. Keep previous model/adapter for rollback.

Do not assume LoRA is suitable for every vision model or every model architecture. Verify compatibility.

## 7. Community data flow

1. User explicitly enables contribution.
2. App shows the exact categories of data proposed for upload.
3. User previews and approves a batch.
4. Client strips unnecessary metadata.
5. Upload is authenticated and encrypted in transit.
6. Server validates schema, malware/archive safety, rights declaration and duplicates.
7. Dataset curator accepts/rejects.
8. Dataset version is published with provenance and license.
9. Training pipeline consumes only approved dataset versions.
10. Model release publishes evaluation and data provenance.

## 8. Consent controls

Separate toggles:
- Save local correction history.
- Use corrections for personal preferences.
- Run local training.
- Share structured geometry/annotations.
- Share masks.
- Share source images.
- Share trained updates/adapters.

Each consent must be revocable for future use. Explain that revocation cannot always remove data already incorporated into a released model; the policy must describe this accurately.

## 9. Privacy and ownership

Do not upload user artwork by default. Users may not own rights to every imported logo/image. Require rights confirmation for community contributions. Avoid storing names, customer details, EXIF and unrelated metadata. Never claim gradient sharing or geometry-only data is inherently anonymous.
