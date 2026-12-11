---
name: apparatus-route-diagram
description: Draw editable experimental apparatus diagrams and technical routes from real components, ports, flows, and step dependencies, then regenerate verified previews when inputs change.
---

Read `/input/task.md`, `/input/case.json`, the methods text, and any supplied apparatus or route figures first. Perform intermediate work in `/app/work`; write final files and `result.json` to `/app/output` using the exact `case_id` and all original output fields required by the case.

For an experimental apparatus, list each documented component (name, count, role) and every source-backed physical, fluid, optical, electrical, control, or data connection. Add typed ports only where the source explicitly supports them. Never infer a link merely because two parts appear adjacent in a photograph or schematic; record unreported wiring, ports, or parameters in `uncertainties`.

For a process flow or technical route, list the real steps, inputs, outputs, branches, recycle/waste streams, and dependencies. Orient arrows strictly along material, energy, signal, or workflow direction; use `association` for undirected links without causal evidence.

Save an evidence-linked JSON model following `README.md`. For a dependency route or process flow, run `python /skills/weekly-skill/diagram.py model.json <out-dir>` (layout recomputes from the current graph on every run). For apparatus geometry, build reusable grouped components in an editable vector SVG format, connect only source-supported ports, and export real PDF and PNG previews (e.g., via `cairosvg`, `rsvg-convert`, or `pymupdf`). To demonstrate reuse, copy the model, apply one source-backed component or dependency change, and regenerate a separate preview with a change record. For localized edits of a supplied native diagram, preserve all untouched objects and save a separate updated source file.

Inspect both primary and revised previews visually. Trace every connection end to end and verify junctions, arrowheads, flow-type legend, label clearance, symbols, and CJK text rendering. Deliver real SVG, PDF, and PNG outputs alongside the model and change record, and report missing topology, uncertain ports, or export failures accurately in `result.json`.

`example.json` is a synthetic route example, not a benchmark case. Requires Python 3.10+ and Matplotlib 3.8+ (includes a pure-SVG fallback).
