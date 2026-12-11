# Evidence-Linked Apparatus & Technical Route Diagram Skill

## 1. Input JSON Model Contract
Provide a UTF-8 JSON object with `title`, `nodes`, and `edges` (optional: `diagram_type`, `uncertainties`):

- **Node (required)**: `id` (unique string), `label` (visible text), `source` (locator, e.g., `methods.txt L12` or `paper.pdf p.4, Fig.2B`).
- **Node (optional)**: `group` (stage/subsystem container), `step` (step badge, e.g., `1`, `2a`), `milestone` (string or `true`), `shape` (`rounded`, `box`, `diamond`, `capsule`), `order` (within-column sort hint), `ports` (list of documented ports).
- **Edge (required)**: `from`, `to`, `kind`, `source`.
- **Edge (optional)**: `label`, `from_port`, `to_port`, `uncertain` (`true`/`false`).

## 2. Visual Grammar (Double-Encoded Flows & Shapes)

| Node `shape` | Typical Meaning |
| --- | --- |
| `capsule` | Start / feed supply / terminal outlet |
| `rounded` | Apparatus unit / reaction or processing step (default) |
| `box` | Instrument / controller / analyzer / milestone deliverable |
| `diamond` | Decision / quality gate / branch condition |

| Edge `kind` | Color | Line Style | Ending | Usage |
| --- | --- | --- | --- | --- |
| `material` | `#1b6ca8` | Solid | Arrow | Mass / fluid / reagent / gas flow |
| `energy` | `#d96b27` | Dashed | Arrow | Heat / power / thermal transfer |
| `signal` / `data` / `information` | `#7b4b94` | Dotted | Arrow | Sensor readout / data acquisition |
| `control` / `electrical` | `#8c5a18` | Dash-dot | Arrow | PID control / electrical drive |
| `optical` | `#c23b5a` | Solid | Arrow | Laser / light path |
| `recycle` | `#2a7f62` | Dashed | Arrow | Recycle / reflux / feedback loop |
| `waste` | `#8b4513` | Dotted | Arrow | Exhaust / purge / waste outlet |
| `sequence` / `dependency` | `#3b556e` | Solid | Arrow | Ordered step or stage dependency |
| `branch` | `#2c7a7b` | Dashed | Arrow | Conditional or parallel branch |
| `physical` | `#4a5568` | Solid | None | Mechanical mounting / undirected contact |
| `association` | `#6c757d` | Dashed | None | Evidence-backed linkage without direction |
| `activation` / `inhibition` | `#25745c` / `#ad454b` | Solid | Arrow / T-bar | Regulatory promotion / suppression |

Edges marked `"uncertain": true` are forced to dashed style and tagged `[uncertain]` in both legend and audit output.

## 3. CLI Usage & Export Parameters
```bash
# Standard render (in Harbor: python /skills/weekly-skill/diagram.py model.json out-dir)
python diagram.py model.json output-dir

# Revised render with machine-verifiable diff against previous model
python diagram.py model-v2.json output-v2 --diff model-v1.json
```

Outputs written to `output-dir`:
- `figure-model.json`: exact copy of the input JSON model.
- `figure.svg`: editable vector diagram (`svg.fonttype = 'none'`, semantic IDs `node-<id>`, `edge-<idx>`, `group-<name>`).
- `figure.pdf`: vector export for print/manuscript review.
- `figure.png`: raster preview (`240 dpi` in Matplotlib, `220 dpi` in PyMuPDF fallback).
- `figure-audit.json`: SHA-256 hash, node/edge provenance map, computed positions, non-blocking geometry & export checks (`checks`, `warnings`), CJK font status, and uncertainties.
- `figure-change-record.json` *(when `--diff` is passed)*: structured node/edge additions, removals, and field-level modifications.

## 4. Common Failure Checklist & Remedies
1. **Component count or name mismatch**: Cross-check `figure-audit.json` `node_count` and `node_sources` against the source inventory before finalizing.
2. **Fabricated tubing/wiring**: Never connect parts solely due to visual proximity; place unverified links in `uncertainties` or mark `uncertain: true`.
3. **Reversed arrow direction**: Inspect each arrowhead in `figure.png` end-to-end against material/signal direction in the text.
4. **Step numbering drift**: Use explicit `step` fields (`1`, `2a`, `2b`, ...) on nodes so diagram badges stay synced with prose steps.
5. **Legend mismatch**: Rely on the script's auto-generated visual legend, which renders only the exact `kind` styles present in the figure.
6. **CJK font garbling or missing renderer**: Check `figure-audit.json` (`font_family`, `renderer`, `exports`); if a CJK font is absent or PDF/PNG export fails, report it honestly rather than masking it.
7. **Canvas clipping or overlap**: Review `warnings` in `figure-audit.json` and shorten overly verbose labels or split >30-node figures into sub-panels.

## 5. Scope, Limits & Maintenance
- **In scope**: apparatus topology, numbered process flows, material/energy/information/recycle/waste streams, staged technical roadmaps, editable vector exports, and provenance-preserving edits.
- **Out of scope**: statistical data fitting, judging scientific validity of experimental protocols, resolving contradictory literature claims, or full journal typesetting.
- **Synthetic example**: `example.json` is a synthetic interface demo only, not a benchmark answer. Verify installation with `python diagram.py example.json demo-out`.
- **Runtime**: Python 3.10+; uses `matplotlib` when installed, with automatic fallback to built-in pure-SVG + `pymupdf`/`cairosvg`/`rsvg-convert`.
