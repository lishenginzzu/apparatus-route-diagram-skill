#!/usr/bin/env python3
"""Render an evidence-linked, editable apparatus or technical route diagram.

Usage:
    python diagram.py model.json output-dir

Outputs:
    figure-model.json  Copy of the source-grounded JSON model
    figure.svg         Editable vector diagram (objects & text selectable)
    figure.pdf         Vector print export
    figure.png         Raster preview for visual inspection
    figure-audit.json  Provenance, coordinates, uncertainties, and export report
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import math
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

GROUP_FILLS = ("#e7f1ee", "#ebf1f7", "#f7efe3", "#efeaf5", "#f0f2e6", "#f6ebed")
INK = "#1f2933"
MUTED = "#52606d"
BORDER = "#6e7d87"

# (color, dash_pattern_svg, mpl_linestyle, arrow_kind)
EDGE_STYLES: dict[str, tuple[str, str, str, str]] = {
    "material": ("#1b6ca8", "", "-", "arrow"),
    "energy": ("#d96b27", "8,4", "--", "arrow"),
    "signal": ("#7b4b94", "2,3", ":", "arrow"),
    "data": ("#7b4b94", "2,3", ":", "arrow"),
    "information": ("#7b4b94", "2,3", ":", "arrow"),
    "control": ("#8c5a18", "7,3,2,3", "-.", "arrow"),
    "electrical": ("#8c5a18", "7,3,2,3", "-.", "arrow"),
    "optical": ("#c23b5a", "", "-", "arrow"),
    "physical": ("#4a5568", "", "-", "none"),
    "recycle": ("#2a7f62", "6,4", "--", "arrow"),
    "waste": ("#8b4513", "3,3", ":", "arrow"),
    "sequence": ("#3b556e", "", "-", "arrow"),
    "dependency": ("#3b556e", "", "-", "arrow"),
    "branch": ("#2c7a7b", "6,3", "--", "arrow"),
    "association": ("#6c757d", "5,4", "--", "none"),
    "activation": ("#25745c", "", "-", "arrow"),
    "inhibition": ("#ad454b", "", "-", "tee"),
}

BACK_EDGE_KINDS = {"recycle", "feedback"}


def char_units(ch: str) -> float:
    return 1.85 if ord(ch) > 127 else 1.0


def wrap_text(text: str, max_units: float = 22.0) -> list[str]:
    text = " ".join(str(text).split())
    if not text:
        return [""]
    lines: list[str] = []
    cur: list[str] = []
    cur_u = 0.0
    for ch in text:
        u = char_units(ch)
        if cur and cur_u + u > max_units:
            line = "".join(cur).rstrip()
            if ch == " ":
                lines.append(line)
                cur, cur_u = [], 0.0
                continue
            if " " in line and ord(ch) < 128:
                head, tail = line.rsplit(" ", 1)
                lines.append(head)
                cur = list(tail) + [ch]
                cur_u = sum(char_units(c) for c in cur)
            else:
                lines.append(line)
                cur, cur_u = [ch], u
        else:
            cur.append(ch)
            cur_u += u
    if cur:
        lines.append("".join(cur).strip())
    return lines


def validate_model(model: dict[str, Any]) -> dict[str, dict[str, Any]]:
    nodes = model.get("nodes", [])
    edges = model.get("edges", [])
    if not isinstance(nodes, list) or not (1 <= len(nodes) <= 40):
        raise ValueError("Provide 1 to 40 source-backed nodes; split larger diagrams into panels.")
    if not isinstance(edges, list):
        raise ValueError("'edges' must be a list.")
    seen: set[str] = set()
    node_map: dict[str, dict[str, Any]] = {}
    for n in nodes:
        nid = str(n.get("id", "")).strip()
        if not nid or nid in seen:
            raise ValueError(f"Each node needs a unique nonempty id (bad id: {nid!r}).")
        if not str(n.get("label", "")).strip() or not str(n.get("source", "")).strip():
            raise ValueError(f"Node {nid!r} requires both 'label' and 'source'.")
        seen.add(nid)
        node_map[nid] = n
    for idx, e in enumerate(edges, 1):
        src, dst = str(e.get("from", "")).strip(), str(e.get("to", "")).strip()
        if src not in node_map or dst not in node_map:
            raise ValueError(f"Edge #{idx} references an unknown node ({src!r} -> {dst!r}).")
        if not str(e.get("kind", "")).strip() or not str(e.get("source", "")).strip():
            raise ValueError(f"Edge #{idx} ({src} -> {dst}) requires both 'kind' and 'source'.")
    return node_map


def compute_ranks(node_ids: list[str], edges: list[dict[str, Any]]) -> dict[str, int]:
    """Longest-path layering over Tarjan SCCs; ignore explicit recycle/feedback edges for forward rank."""
    fwd_edges = [e for e in edges if str(e.get("kind", "")).lower() not in BACK_EDGE_KINDS]
    adj: dict[str, list[str]] = {nid: [] for nid in node_ids}
    for e in fwd_edges:
        if e["from"] != e["to"]:
            adj[e["from"]].append(e["to"])

    index = 0
    stack: list[str] = []
    on_stack: set[str] = set()
    indices: dict[str, int] = {}
    low: dict[str, int] = {}
    comps: list[list[str]] = []

    def strongconnect(v: str) -> None:
        nonlocal index
        indices[v] = low[v] = index
        index += 1
        stack.append(v)
        on_stack.add(v)
        for w in adj[v]:
            if w not in indices:
                strongconnect(w)
                low[v] = min(low[v], low[w])
            elif w in on_stack:
                low[v] = min(low[v], indices[w])
        if low[v] == indices[v]:
            comp: list[str] = []
            while True:
                w = stack.pop()
                on_stack.remove(w)
                comp.append(w)
                if w == v:
                    break
            comps.append(comp)

    for nid in node_ids:
        if nid not in indices:
            strongconnect(nid)

    owner = {nid: cid for cid, members in enumerate(comps) for nid in members}
    preds: dict[int, set[int]] = {cid: set() for cid in range(len(comps))}
    for e in fwd_edges:
        a, b = owner[e["from"]], owner[e["to"]]
        if a != b:
            preds[b].add(a)

    depth: dict[int, int] = {}

    def rank_comp(cid: int) -> int:
        if cid not in depth:
            depth[cid] = 0 if not preds[cid] else 1 + max(rank_comp(p) for p in preds[cid])
        return depth[cid]

    for cid in preds:
        rank_comp(cid)
    return {nid: depth[owner[nid]] for nid in node_ids}


def group_color(group: str) -> str:
    if not group:
        return GROUP_FILLS[0]
    idx = int(hashlib.sha256(group.encode("utf-8")).hexdigest()[:2], 16) % len(GROUP_FILLS)
    return GROUP_FILLS[idx]


def edge_style(edge: dict[str, Any]) -> tuple[str, str, str, str]:
    kind = str(edge.get("kind", "sequence")).lower()
    color, dash_svg, mpl_ls, arrow = EDGE_STYLES.get(kind, ("#4a5568", "", "-", "arrow"))
    if edge.get("uncertain"):
        dash_svg = dash_svg or "4,4"
        mpl_ls = "--"
    return color, dash_svg, mpl_ls, arrow


def build_legend_entries(edges: list[dict[str, Any]]) -> list[str]:
    entries: list[str] = []
    for i, e in enumerate(edges, 1):
        lbl = f" ({e['label']})" if e.get("label") else ""
        unc = " [uncertain]" if e.get("uncertain") else ""
        entries.append(f"{i}. {e['kind']}{lbl}{unc}")
    return entries


def compute_geometry(node_map: dict[str, dict[str, Any]], edges: list[dict[str, Any]]) -> dict[str, Any]:
    node_ids = list(node_map.keys())
    ranks = compute_ranks(node_ids, edges)
    buckets: dict[int, list[str]] = {}
    for nid, r in ranks.items():
        buckets.setdefault(r, []).append(nid)
    for r, items in buckets.items():
        items.sort(key=lambda k: (
            str(node_map[k].get("order", "")).zfill(6) if str(node_map[k].get("order", "")).isdigit() else str(node_map[k].get("order", "zzz")),
            str(node_map[k].get("group", "")),
            k,
        ))
    wrapped = {nid: wrap_text(node_map[nid]["label"], 20.0) for nid in node_ids}
    max_lines = max(len(ls) for ls in wrapped.values())
    box_w = 2.55
    box_h = max(0.92, 0.42 + max_lines * 0.28)
    col_step = 3.65
    row_step = box_h + 0.72
    n_cols = max(buckets) + 1
    max_rows = max(len(v) for v in buckets.values())

    legend_text = "; ".join(build_legend_entries(edges))
    uncertainties = [str(u) for u in (edges and [] or [])]
    width = max(10.4, n_cols * col_step + 1.4)
    legend_lines = wrap_text(legend_text, max(68.0, width * 9.5)) if legend_text else []
    footer_h = 0.55 + len(legend_lines) * 0.25
    height = max(4.8, max_rows * row_step + 1.55 + footer_h)

    positions: dict[str, tuple[float, float]] = {}
    for r in sorted(buckets):
        items = buckets[r]
        col_h = (len(items) - 1) * row_step + box_h
        top_y = height - 1.15 - max(0.0, (max_rows * row_step - box_h - col_h) / 2.0)
        for row, nid in enumerate(items):
            x = 0.75 + r * col_step
            y = top_y - box_h - row * row_step
            positions[nid] = (round(x, 4), round(y, 4))

    return {
        "width": round(width, 4),
        "height": round(height, 4),
        "box_w": box_w,
        "box_h": box_h,
        "positions": positions,
        "wrapped": wrapped,
        "legend_text": legend_text,
        "legend_lines": legend_lines,
        "uncertainties": uncertainties,
    }


def render_with_matplotlib(model: dict[str, Any], node_map: dict[str, dict[str, Any]], geom: dict[str, Any], out_dir: Path) -> dict[str, Any]:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib import font_manager
    from matplotlib.patches import FancyArrowPatch, FancyBboxPatch, Polygon

    for fam in ("Noto Sans CJK SC", "Source Han Sans SC", "Microsoft YaHei", "SimHei", "DengXian", "WenQuanYi Zen Hei", "DejaVu Sans"):
        if any(f.name == fam for f in font_manager.fontManager.ttflist):
            plt.rcParams["font.family"] = fam
            break
    plt.rcParams["axes.unicode_minus"] = False
    plt.rcParams["svg.fonttype"] = "none"

    w, h = geom["width"], geom["height"]
    bw, bh = geom["box_w"], geom["box_h"]
    pos = geom["positions"]
    edges = model.get("edges", [])

    fig, ax = plt.subplots(figsize=(w, h), dpi=180)
    fig.patch.set_facecolor("#ffffff")
    ax.set_xlim(0, w)
    ax.set_ylim(0, h)
    ax.axis("off")

    for nid, n in node_map.items():
        x, y = pos[nid]
        grp = str(n.get("group", "")).strip()
        fill = group_color(grp)
        shape = str(n.get("shape", "rounded")).lower()
        if shape == "diamond":
            pts = [(x + bw / 2, y + bh), (x + bw, y + bh / 2), (x + bw / 2, y), (x, y + bh / 2)]
            patch = Polygon(pts, closed=True, facecolor=fill, edgecolor=BORDER, linewidth=1.25, zorder=3)
        else:
            bstyle = (
                "round,pad=0.03,rounding_size=0.36" if shape == "capsule"
                else "square,pad=0.03" if shape == "box"
                else "round,pad=0.03,rounding_size=0.12"
            )
            patch = FancyBboxPatch((x, y), bw, bh, boxstyle=bstyle, facecolor=fill, edgecolor=BORDER, linewidth=1.25, zorder=3)
        ax.add_patch(patch)
        lines = geom["wrapped"][nid]
        fs = 10.5 if len(lines) <= 2 else 9.2
        ax.text(x + bw / 2, y + bh / 2, "\n".join(lines), ha="center", va="center", fontsize=fs, color=INK, zorder=4)
        if grp:
            ax.text(x + bw / 2, y - 0.11, grp, ha="center", va="top", fontsize=8.0, color=MUTED, zorder=4)

    for idx, e in enumerate(edges, 1):
        a, b = pos[e["from"]], pos[e["to"]]
        color, _, mpl_ls, arrow_kind = edge_style(e)
        if b[0] > a[0]:
            start, end = (a[0] + bw, a[1] + bh / 2), (b[0], b[1] + bh / 2)
            rad = 0.0 if abs(b[1] - a[1]) < 0.25 else (0.12 if idx % 2 else -0.12)
        elif b[0] < a[0]:
            start, end = (a[0] + bw / 2, a[1]), (b[0] + bw / 2, b[1])
            rad = 0.28
        else:
            off = 0.14 * ((idx % 4) - 1.5)
            start = (a[0] + bw / 2 + off, a[1] + (bh if b[1] > a[1] else 0.0))
            end = (b[0] + bw / 2 + off, b[1] + (0.0 if b[1] > a[1] else bh))
            rad = 0.08 if idx % 2 else -0.08
        astyle = "-[" if arrow_kind == "tee" else "-" if arrow_kind == "none" else "-|>"
        arr = FancyArrowPatch(
            start, end, arrowstyle=astyle, mutation_scale=14, linewidth=1.6,
            color=color, linestyle=mpl_ls, connectionstyle=f"arc3,rad={rad}", zorder=2,
        )
        ax.add_patch(arr)
        mx = (start[0] + end[0]) / 2.0
        my = (start[1] + end[1]) / 2.0 + (0.14 if b[0] >= a[0] else -0.35)
        ax.text(mx, my, str(idx), color=color, ha="center", va="center", fontsize=8.0,
                bbox={"facecolor": "#ffffff", "edgecolor": color, "linewidth": 0.6, "pad": 0.18}, zorder=5)

    title = str(model.get("title", "Apparatus & Technical Route Diagram"))
    ax.text(0.65, h - 0.35, title, fontsize=15.5, weight="bold", color=INK, va="top")
    if geom["legend_lines"]:
        ax.text(0.65, 0.30, "\n".join(geom["legend_lines"]), fontsize=8.3, color=MUTED, va="bottom")

    out_dir.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_dir / "figure.svg", format="svg", bbox_inches="tight", pad_inches=0.14)
    fig.savefig(out_dir / "figure.pdf", format="pdf", bbox_inches="tight", pad_inches=0.14)
    fig.savefig(out_dir / "figure.png", format="png", bbox_inches="tight", pad_inches=0.14, dpi=240)
    plt.close(fig)
    return {"renderer": "matplotlib", "exports": {"svg": True, "pdf": True, "png": True}}


def _render_svg_doc(model: dict[str, Any], node_map: dict[str, dict[str, Any]], geom: dict[str, Any]) -> str:
    scale = 96.0
    W, H = geom["width"] * scale, geom["height"] * scale
    bw, bh = geom["box_w"] * scale, geom["box_h"] * scale
    pos = geom["positions"]
    edges = model.get("edges", [])

    def py(y_in: float) -> float:
        return H - y_in * scale

    max_node_bottom = max(py(pos[nid][1]) for nid in node_map)

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W:.1f}" height="{H:.1f}" viewBox="0 0 {W:.1f} {H:.1f}">',
        f'<rect x="0" y="0" width="{W:.1f}" height="{H:.1f}" fill="#ffffff"/>',
        f'<text x="62" y="42" font-family="Noto Sans CJK SC, Microsoft YaHei, DejaVu Sans, sans-serif" font-size="20" font-weight="700" fill="{INK}">{html.escape(str(model.get("title", "Diagram")))}</text>',
    ]

    for idx, e in enumerate(edges, 1):
        a, b = pos[e["from"]], pos[e["to"]]
        ax0, ay0 = a[0] * scale, py(a[1] + geom["box_h"])
        bx0, by0 = b[0] * scale, py(b[1] + geom["box_h"])
        color, dash, _, akind = edge_style(e)
        if b[0] > a[0]:
            sx, sy, ex, ey = ax0 + bw, ay0 + bh / 2, bx0, by0 + bh / 2
            cx, cy = (sx + ex) / 2, (sy + ey) / 2 + (0 if abs(sy - ey) < 20 else (18 if idx % 2 else -18))
        elif b[0] < a[0]:
            sx, sy, ex, ey = ax0 + bw / 2, ay0 + bh, bx0 + bw / 2, by0 + bh
            cx, cy = (sx + ex) / 2, max_node_bottom + 76 + (idx % 3) * 18
        else:
            off = 14 * ((idx % 4) - 1.5)
            sx = ax0 + bw / 2 + off
            ex = bx0 + bw / 2 + off
            sy = ay0 if by0 < ay0 else ay0 + bh
            ey = by0 + bh if by0 < ay0 else by0
            cx, cy = (sx + ex) / 2 + (16 if idx % 2 else -16), (sy + ey) / 2
        d_attr = f' stroke-dasharray="{dash}"' if dash else ""
        mx, my = 0.25 * sx + 0.5 * cx + 0.25 * ex, 0.25 * sy + 0.5 * cy + 0.25 * ey
        # Tangent at t=1 for quadratic Bezier is (ex - cx, ey - cy)
        tx, ty = ex - cx, ey - cy
        tlen = math.hypot(tx, ty) or 1.0
        ux, uy = tx / tlen, ty / tlen
        px, py_n = -uy, ux
        head_el = ""
        if akind == "arrow":
            alen, aw = 10.0, 4.5
            p1 = (ex, ey)
            p2 = (ex - ux * alen + px * aw, ey - uy * alen + py_n * aw)
            p3 = (ex - ux * alen - px * aw, ey - uy * alen - py_n * aw)
            head_el = f'<polygon points="{p1[0]:.1f},{p1[1]:.1f} {p2[0]:.1f},{p2[1]:.1f} {p3[0]:.1f},{p3[1]:.1f}" fill="{color}"/>'
        elif akind == "tee":
            aw = 6.0
            head_el = f'<line x1="{ex + px * aw:.1f}" y1="{ey + py_n * aw:.1f}" x2="{ex - px * aw:.1f}" y2="{ey - py_n * aw:.1f}" stroke="{color}" stroke-width="2.4"/>'
        parts.append(
            f'<g id="edge-{idx}" data-from="{html.escape(e["from"])}" data-to="{html.escape(e["to"])}" data-kind="{html.escape(str(e["kind"]))}">'
            f'<path d="M {sx:.1f} {sy:.1f} Q {cx:.1f} {cy:.1f} {ex:.1f} {ey:.1f}" fill="none" stroke="{color}" stroke-width="2"{d_attr}/>'
            f'{head_el}'
            f'<rect x="{mx - 10:.1f}" y="{my - 9:.1f}" width="20" height="18" rx="4" fill="#ffffff" stroke="{color}" stroke-width="0.8"/>'
            f'<text x="{mx:.1f}" y="{my + 4:.1f}" text-anchor="middle" font-family="DejaVu Sans, sans-serif" font-size="11" fill="{color}">{idx}</text>'
            f"</g>"
        )

    for nid, n in node_map.items():
        x0, y0 = pos[nid][0] * scale, py(pos[nid][1] + geom["box_h"])
        grp = str(n.get("group", "")).strip()
        fill = group_color(grp)
        shape = str(n.get("shape", "rounded")).lower()
        if shape == "diamond":
            pts = f"{x0 + bw/2:.1f},{y0:.1f} {x0 + bw:.1f},{y0 + bh/2:.1f} {x0 + bw/2:.1f},{y0 + bh:.1f} {x0:.1f},{y0 + bh/2:.1f}"
            shape_el = f'<polygon points="{pts}" fill="{fill}" stroke="{BORDER}" stroke-width="1.5"/>'
        else:
            rx = bh / 2 if shape == "capsule" else (2 if shape == "box" else 12)
            shape_el = f'<rect x="{x0:.1f}" y="{y0:.1f}" width="{bw:.1f}" height="{bh:.1f}" rx="{rx:.1f}" fill="{fill}" stroke="{BORDER}" stroke-width="1.5"/>'
        lines = geom["wrapped"][nid]
        fs = 13.5 if len(lines) <= 2 else 12.0
        lh = fs * 1.28
        ty0 = y0 + bh / 2 - (len(lines) - 1) * lh / 2 + fs * 0.35
        tspans = "".join(
            f'<text x="{x0 + bw/2:.1f}" y="{ty0 + i * lh:.1f}" text-anchor="middle" font-family="Noto Sans CJK SC, Microsoft YaHei, DejaVu Sans, sans-serif" font-size="{fs:.1f}" fill="{INK}">{html.escape(ln)}</text>'
            for i, ln in enumerate(lines)
        )
        grp_el = (
            f'<text x="{x0 + bw/2:.1f}" y="{y0 + bh + 16:.1f}" text-anchor="middle" font-family="Noto Sans CJK SC, Microsoft YaHei, DejaVu Sans, sans-serif" font-size="10.5" fill="{MUTED}">{html.escape(grp)}</text>'
            if grp else ""
        )
        parts.append(f'<g id="node-{html.escape(nid)}">{shape_el}{tspans}{grp_el}</g>')

    if geom["legend_lines"]:
        ly = H - 18 - (len(geom["legend_lines"]) - 1) * 16
        for i, ln in enumerate(geom["legend_lines"]):
            parts.append(
                f'<text x="62" y="{ly + i * 16:.1f}" font-family="Noto Sans CJK SC, Microsoft YaHei, DejaVu Sans, sans-serif" font-size="11.5" fill="{MUTED}">{html.escape(ln)}</text>'
            )

    parts.append("</svg>")
    return "\n".join(parts)


def render_svg_fallback(model: dict[str, Any], node_map: dict[str, dict[str, Any]], geom: dict[str, Any], out_dir: Path) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    svg_path = out_dir / "figure.svg"
    pdf_path = out_dir / "figure.pdf"
    png_path = out_dir / "figure.png"
    svg_text = _render_svg_doc(model, node_map, geom)
    svg_path.write_text(svg_text, encoding="utf-8")

    exports = {"svg": True, "pdf": False, "png": False}
    backend = "pure-svg"

    try:
        import pymupdf  # type: ignore
        doc = pymupdf.open(stream=svg_text.encode("utf-8"), filetype="svg")
        pdf_bytes = doc.convert_to_pdf()
        pdf_path.write_bytes(pdf_bytes)
        pdf_doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
        pix = pdf_doc[0].get_pixmap(dpi=220, alpha=False)
        pix.save(str(png_path))
        exports["pdf"] = exports["png"] = True
        backend = "pure-svg+pymupdf"
    except Exception:
        try:
            import cairosvg  # type: ignore
            cairosvg.svg2pdf(url=str(svg_path), write_to=str(pdf_path))
            cairosvg.svg2png(url=str(svg_path), write_to=str(png_path), scale=2.2)
            exports["pdf"] = exports["png"] = True
            backend = "pure-svg+cairosvg"
        except Exception:
            if shutil.which("rsvg-convert"):
                subprocess.run(["rsvg-convert", "-f", "pdf", "-o", str(pdf_path), str(svg_path)], check=False)
                subprocess.run(["rsvg-convert", "-f", "png", "-z", "2", "-o", str(png_path), str(svg_path)], check=False)
                exports["pdf"] = pdf_path.exists()
                exports["png"] = png_path.exists()
                backend = "pure-svg+rsvg-convert"

    return {"renderer": backend, "exports": exports}


def draw(model: dict[str, Any], out_dir: Path) -> dict[str, Any]:
    node_map = validate_model(model)
    edges = model.get("edges", [])
    geom = compute_geometry(node_map, edges)
    try:
        info = render_with_matplotlib(model, node_map, geom, out_dir)
    except ImportError:
        info = render_svg_fallback(model, node_map, geom, out_dir)
    return {
        "nodes": len(node_map),
        "edges": len(edges),
        "renderer": info["renderer"],
        "exports": info["exports"],
        "positions": {k: list(v) for k, v in geom["positions"].items()},
        "node_sources": {nid: n["source"] for nid, n in node_map.items()},
        "edge_sources": [{"index": i, "from": e["from"], "to": e["to"], "kind": e["kind"], "source": e["source"], "uncertain": bool(e.get("uncertain", False))} for i, e in enumerate(edges, 1)],
        "uncertainties": list(model.get("uncertainties", [])),
        "legend": geom["legend_text"],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Render an evidence-linked apparatus or technical route diagram.")
    parser.add_argument("model", help="Path to the UTF-8 JSON diagram model.")
    parser.add_argument("output", help="Destination directory for SVG, PDF, PNG, model, and audit outputs.")
    args = parser.parse_args()

    source = Path(args.model)
    out_dir = Path(args.output)
    model = json.loads(source.read_text(encoding="utf-8"))
    report = draw(model, out_dir)

    target_model = out_dir / "figure-model.json"
    if source.resolve() != target_model.resolve():
        shutil.copy2(source, target_model)
    report["model_sha256"] = hashlib.sha256(source.read_bytes()).hexdigest()
    (out_dir / "figure-audit.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({
        "status": "rendered",
        "output": str(out_dir),
        "renderer": report["renderer"],
        "exports": report["exports"],
        "nodes": report["nodes"],
        "edges": report["edges"],
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
