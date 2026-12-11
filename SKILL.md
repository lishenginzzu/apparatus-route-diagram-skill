---
name: apparatus-route-diagram
description: Build editable, source-grounded experimental apparatus diagrams, numbered process flows, and staged technical routes from documented components, ports, flows, and dependencies, with automated audit checks and verified redraws on input changes.
---

Read `/input/task.md`, `/input/case.json`, `environment/resources.yaml` (if present), the methods text, and any supplied apparatus or route figures first. Perform intermediate work in `/app/work`, and write all final deliverables plus `result.json` to `/app/output` using the exact `case_id` and every field required by the case's `output_contract`. Within the run budget, save a valid primary draft early before iterating.

For an **experimental apparatus**, inventory every documented component (exact name, count, and role) and each source-backed physical, fluid, optical, electrical, control, or data connection. Label typed ports (`from_port` / `to_port`) only when explicitly supported by the source. Never infer a tube, wire, or link merely because two parts appear adjacent in a photograph or schematic; record unreported wiring, ports, or parameters in `uncertainties`.

For a **process flow or technical route**, extract numbered steps (`step`) aligned 1-to-1 with the source text, inputs/outputs, parallel branches, recycle/waste streams, stage groupings (`group`), and milestones (`milestone`). Orient every arrow strictly along the documented direction of material, energy, signal, or workflow transfer, using distinct color + line-style pairs per flow kind. Use undirected `association` or `physical` links when no directional or causal evidence exists.

Author an evidence-linked JSON model following `README.md`, then invoke the bundled script next to this `SKILL.md` (in Harbor: `python /skills/weekly-skill/diagram.py model.json <out-dir>`). Each run recomputes layout, renders grouped editable `figure.svg`, `figure.pdf`, `figure.png`, copies `figure-model.json`, and writes non-blocking geometry/export checks to `figure-audit.json`. When an apparatus requires custom geometric shapes beyond block-and-port diagrams, author clean grouped editable SVG components with semantic `id`s and connect only source-supported ports.

To demonstrate reusability, copy the model, apply one source-backed component, port, or dependency edit, and rerun with `--diff <prev-model.json>` into a separate directory to produce both a revised preview and a machine-verifiable `figure-change-record.json`. When editing a supplied native diagram, modify only the targeted elements, preserve all untouched objects' coordinates and styles, and save a separate updated file.

Visually inspect every rendered PNG (primary and revised) and review `figure-audit.json` warnings (overlaps, clipping, font availability, non-empty exports). Trace each connection end-to-end and verify component counts, step numbering, arrowheads, visual legend consistency, and label clearance. Deliver real SVG, PDF, PNG, model, audit, and change-record files, and report missing source topology, uncertain ports, or export failures accurately in `result.json` without fabricating facts or claiming scientific validity.

`example.json` is a synthetic interface demonstration, not a benchmark case. Runs on Python 3.10+ (uses Matplotlib when available, with a built-in pure-SVG + PyMuPDF/CairoSVG/rsvg-convert fallback).
