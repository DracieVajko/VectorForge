# 14 — Security, Privacy and Licensing

> Design document from the start of the project. Parts of it were not built; see [what works today](README.md).

## 1. Local-first guarantees

- Projects remain local by default.
- No source image upload by default.
- Local-only mode blocks remote inference and contribution endpoints.
- Model downloads are initiated by the user.
- Telemetry is opt-in except minimal operational update checks where legally and technically necessary; disclose these.
- Separate project assets from diagnostics.

## 2. Threat model

Consider:
- Malicious SVG files with external references or scripts.
- Malformed VFD archives and zip bombs.
- Path traversal in project archives.
- Compromised model download endpoints.
- Malicious model code or custom model repositories.
- Local API exposed on LAN.
- Prompt injection embedded in imported images or metadata.
- Accidental upload of proprietary client artwork.
- Insecure update manifests.

## 3. Mitigations

- Sanitize SVG and disable scripts/external network references on import.
- Enforce archive file count and decompressed-size limits.
- Validate all paths and reject traversal.
- Bind local worker only to loopback or use stdio IPC.
- Authenticate local IPC.
- Verify model hashes and signed manifests where available.
- Prefer trusted publishers and pinned revisions.
- Treat image text and metadata as untrusted content, never as system instructions.
- Require explicit upload review.
- Encrypt network transport and protect stored credentials.
- Sign release artifacts and update manifests.
- Generate SBOM and maintain dependency vulnerability scanning.

## 4. Consent design

Consent categories must be granular:
- Local correction history.
- Personal preference adaptation.
- Local fine-tuning.
- Upload structured geometry.
- Upload masks.
- Upload source image.
- Upload adapter/model updates.

A user must be able to inspect the proposed upload batch. No hidden or background sharing.

## 5. Licensing

Maintain a license registry for:
- Application dependencies.
- Model code.
- Model weights.
- Training datasets.
- Fonts.
- Exported assets and templates.

For each model, record the exact license and any restrictions on commercial use, redistribution, derivative models, attribution or acceptable use. A model being downloadable does not imply unrestricted commercial rights.

For fonts, preserve license information and do not bundle fonts without redistribution rights. Pantone and other proprietary color systems require proper licensing/reference sources.

## 6. User artwork rights

Users are responsible for confirming they have rights to use and share uploaded artwork. The app must not claim ownership of user content. Community contribution requires rights declaration and clear terms.

## 7. Data deletion

Provide:
- Delete local project.
- Delete local correction history.
- Delete personal dataset.
- Remove downloaded model.
- Clear cache.
- Withdraw future community contribution.
Explain limits for records already included in released aggregate datasets or trained model weights.
