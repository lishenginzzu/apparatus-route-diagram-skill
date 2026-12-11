# Evidence-Linked Apparatus & Technical Route Interface

## Model Format
Provide a UTF-8 JSON object containing `title`, `nodes`, and `edges` (optional `diagram_type` and `uncertainties`):
- **Node**: required `id` (unique), `label`, and `source` (locator such as `methods.txt L12` or `paper.pdf p.4, Fig.2A`); optional `group`, `shape` (`rounded`, `box`, `diamond`, `capsule`), `order`, and `ports`.
- **Edge**: required `from`, `to`, `kind`, and `source`; optional `label` and `uncertain` (`true`/`false`).
- **Supported `kind` values** (color + line-style double-encoded): `material`, `energy`, `signal`, `control`, `data`, `optical`, `electrical`, `physical`, `recycle`, `waste`, `sequence`, `dependency`, `branch`, `association`, `activation`, `inhibition`. Use `association` when evidence shows linkage without direction.

## CLI Usage
Run `python diagram.py model.json output-dir` (Python 3.10+; uses `matplotlib` when installed, or falls back to built-in editable SVG + `pymupdf`/`cairosvg`/`rsvg-convert` for PDF/PNG).

Outputs written to `output-dir`:
- `figure-model.json`: exact copy of the input model for reproducibility.
- `figure.svg`: individually editable vector objects and text (`svg.fonttype = 'none'`).
- `figure.pdf` and `figure.png`: vector print and raster preview exports.
- `figure-audit.json`: SHA-256 hash, node/edge source locators, computed coordinates, uncertainties, and renderer status.

## Scope & Boundaries
This script automates layout, double-encoded rendering, and provenance auditing from the JSON model. It does not judge scientific validity, resolve conflicting literature claims, perform statistical fitting, or infer case-specific `result.json` schemas. For localized edits of an existing native diagram, modify only target elements while keeping untouched objects intact.

`example.json` is a synthetic demonstration only. Test with `python diagram.py example.json demo-out`.
