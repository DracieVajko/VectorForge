# 08 — Project Format and Data Schema

> Design document from the start of the project. Parts of it were not built; see [what works today](README.md).

## 1. VFD purpose

`.vfd` is the native project container. It stores editable project state, not just exported SVG. It must be versioned, documented and migratable.

Recommended initial implementation: ZIP container with a manifest and structured JSON plus assets. Treat the archive as untrusted input when opening.

## 2. Proposed layout

```text
project.vfd
├── manifest.json
├── project.json
├── assets/
│   ├── source/
│   ├── masks/
│   ├── previews/
│   └── generated/
├── scene/
│   ├── objects.json
│   ├── relationships.json
│   └── constraints.json
├── revisions/
│   ├── 0001/
│   │   ├── document.svg
│   │   └── revision.json
│   └── 0002/
├── annotations/
│   └── events.jsonl
├── provenance/
│   ├── models.json
│   └── operations.jsonl
└── manuals/
```

## 3. Manifest fields

- `format`: `vectorforge`
- `format_version`
- `application_version`
- `project_id`
- `created_at`, `updated_at`
- `default_revision`
- `asset_index`
- `integrity`: hashes for included files

## 4. Object model

Each object:
- `object_id`
- `type`: primitive, path, text, image-reference, group
- `name`
- `parent_id`
- `geometry`
- `style`
- `transform`
- `z_index`
- `locked`
- `visibility`
- `source_region_id`
- `confidence`
- `provenance`
- `constraints`

## 5. Geometry examples

Circle:
```json
{"type":"circle","cx":120.0,"cy":80.0,"r":42.0}
```

Ellipse:
```json
{"type":"ellipse","cx":120.0,"cy":80.0,"rx":50.0,"ry":32.0,"rotation":0}
```

Path:
```json
{"type":"path","commands":[
  {"cmd":"M","x":10,"y":10},
  {"cmd":"C","x1":20,"y1":0,"x2":40,"y2":0,"x":50,"y":10},
  {"cmd":"Z"}
]}
```

## 6. Relationship model

Relationships are directed or undirected typed edges:
- `contains`
- `part_of`
- `aligned_with`
- `symmetric_to`
- `same_geometry_as`
- `same_stroke_as`
- `overlaps`
- `connected_to`
- `intentionally_asymmetric`
- `preserve`

Store confidence, source (AI/user/algorithm), evidence and whether user-confirmed.

## 7. Constraint model

Each constraint includes:
- `constraint_id`
- `type`
- `object_ids`
- `strength`: hard or soft
- `parameters`
- `weight` for soft constraints
- `origin`: user, profile, AI proposal
- `status`: proposed, accepted, rejected, active
- `created_at`

## 8. Annotation record

Store:
- selected object or region.
- user action.
- previous value and new value.
- relation changes.
- optional explanatory note.
- timestamp.
- source stage.
- consent/training eligibility flags.

Do not assume every annotation can be used for training. A separate data-governance decision controls eligibility.

## 9. Versioning

Every accepted major result creates an immutable revision. Operations may be stored as an event log, but periodic snapshots are required to prevent unbounded replay time.

## 10. Migration and compatibility

- Never silently discard unknown fields.
- Migrations must be tested with fixture projects from previous versions.
- Keep a backup before migration.
- Provide export to SVG and JSON where possible.
- Reject malformed archives safely.
- Limit decompressed size and path traversal.
