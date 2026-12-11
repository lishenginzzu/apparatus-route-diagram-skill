---
name: apparatus-route-diagram
description: Build editable, source-grounded experimental apparatus diagrams, process flows, and technical routes from documented components, ports, flows, and step dependencies, with verified redraws on input changes.
---

Read `/input/task.md`, `/input/case.json`, the methods text, and any supplied apparatus or route figures first. Perform intermediate work in `/app/work`, and write all final deliverables plus `result.json` to `/app/output` using the exact `case_id` and output fields required by the case.

For an experimental apparatus, inventory each documented component, its role, and every source-backed physical, fluid, optical, electrical, control, or data connection. Label typed ports only when explicitly supported by the source. Never infer a link merely because two parts appear adjacent in a photograph or schematic; record unreported wiring, ports, or operating parameters in `uncertainties`.

For a process flow or technical route, extract the real steps, inputs, outputs, branches, recycle/waste streams, and task dependencies. Orient every arrow strictly along the documented direction of material, energy, signal, or workflow transfer, using distinct color and line-style pairs per flow kind. Use undirected association lines when no directional or causal evidence exists.

Author an evidence-linked JSON model following `README.md`, then run `python diagram.py model.json <out-dir>` to generate `figure.svg`, `figure.pdf`, `figure.png`, `figure-model.json`, and `figure-audit.json` (layout is recomputed from the current graph on every run). When an apparatus requires custom geometric shapes, author clean grouped editable SVG components and connect only source-supported ports. To verify reusability, copy the model, apply one source-backed component or dependency edit, regenerate a separate preview, and record the change. When editing a supplied native diagram, preserve all untouched objects and save a separate updated source file.

Visually inspect every rendered preview (both primary and revised). Trace each line end-to-end and verify junctions, arrowheads, flow-type legend, label clearance, and symbol clarity. Deliver real SVG, PDF, and PNG files alongside the model and change record, and report missing source topology, uncertain ports, or export failures accurately in `result.json` without fabricating facts or claiming scientific validity.

`example.json` is a synthetic interface demonstration, not a benchmark case. Runs on Python 3.10+ (uses Matplotlib when available, with a built-in pure-SVG fallback).
