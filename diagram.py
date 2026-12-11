#!/usr/bin/env python3
"""Render an evidence-linked, editable apparatus or technical route diagram.

Usage:
    python diagram.py model.json output-dir [--diff prev-model.json]

Outputs:
    figure-model.json          Copy of the source-grounded JSON model
    figure.svg                 Editable vector diagram with semantic object IDs
    figure.pdf                 Vector print export
    figure.png                 Raster preview for visual inspection
    figure-audit.json          Provenance, coordinates, geometry/export checks, warnings
    figure-change-record.json  Structured diff against prev-model.json (when --diff is used)
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import math
import re
import shutil
import struct
import subprocess
import sys
from pathlib import Path
from typing import Any

GROUP_FILLS = ("#e7f1ee", "#ebf1f7", "#f7efe3", "#efeaf5", "#f0f2e6", "#f6ebed")
LANE_FILLS = ("#f4faf8", "#f4f8fc", "#fcf8f2", "#f8f5fc", "#f7f9f2", "#fbf4f6")
INK = "#1f2933"
MUTED = "#52606d"
BORDER = "#6e7d87"
BADGE_BG = "#2c4a63"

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


def text_units(text: str) -> float:
    return sum(char_units(c) for c in str(text))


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


def slugify(text: str) -> str:
    s = re.sub(r"[^A-Za-z0-9_-]+", "-", str(text)).strip("-")
    return s or "item"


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


def group_index(group: str) -> int:
    if not group:
        return 0
    return int(hashlib.sha256(group.encode("utf-8")).hexdigest()[:2], 16) % len(GROUP_FILLS)


def group_color(group: str) -> str:
    return GROUP_FILLS[group_index(group)]


def lane_color(group: str) -> str:
    return LANE_FILLS[group_index(group)]


def edge_style(edge: dict[str, Any]) -> tuple[str, str, str, str]:
    kind = str(edge.get("kind", "sequence")).lower()
    color, dash_svg, mpl_ls, arrow = EDGE_STYLES.get(kind, ("#4a5568", "", "-", "arrow"))
    if edge.get("uncertain"):
        dash_svg = dash_svg or "4,4"
        mpl_ls = "--"
    return color, dash_svg, mpl_ls, arrow


def build_edge_index_entries(edges: list[dict[str, Any]]) -> list[str]:
    entries: list[str] = []
    for i, e in enumerate(edges, 1):
        lbl = f" {e['label']}" if e.get("label") else ""
        fp, tp = str(e.get("from_port", "")).strip(), str(e.get("to_port", "")).strip()
        ports = f" [{fp}->{tp}]" if (fp or tp) else ""
        unc = " [uncertain]" if e.get("uncertain") else ""
        entries.append(f"{i}. {e['kind']}:{lbl}{ports}{unc}".replace(": ", ": ").rstrip(":"))
    return entries


def _rects_overlap(a: tuple[float, float, float, float], b: tuple[float, float, float, float], pad: float = 0.04) -> bool:
    return not (a[2] + pad <= b[0] or b[2] + pad <= a[0] or a[3] + pad <= b[1] or b[3] + pad <= a[1])


def compute_group_lanes(
    node_map: dict[str, dict[str, Any]],
    positions: dict[str, tuple[float, float]],
    bw: float,
    bh: float,
) -> dict[str, tuple[float, float, float, float]]:
    """Compute non-overlapping bounding containers for groups when clean separation holds."""
    by_group: dict[str, list[str]] = {}
    for nid, n in node_map.items():
        grp = str(n.get("group", "")).strip()
        if grp:
            by_group.setdefault(grp, []).append(nid)

    candidates: dict[str, tuple[float, float, float, float]] = {}
    for grp, members in by_group.items():
        xs0 = [positions[m][0] for m in members]
        ys0 = [positions[m][1] for m in members]
        x0 = min(xs0) - 0.24
        y0 = min(ys0) - 0.22
        x1 = max(xs0) + bw + 0.24
        y1 = max(ys0) + bh + 0.42
        # Reject if this bounding box accidentally encloses a node from another group
        intrusion = False
        for oid, (ox, oy) in positions.items():
            if oid not in members and _rects_overlap((x0, y0, x1, y1), (ox, oy, ox + bw, oy + bh), pad=0.02):
                intrusion = True
                break
        if not intrusion:
            candidates[grp] = (round(x0, 4), round(y0, 4), round(x1, 4), round(y1, 4))

    # Keep only mutually non-overlapping lanes (larger groups prioritized)
    accepted: dict[str, tuple[float, float, float, float]] = {}
    for grp in sorted(candidates, key=lambda g: (-len(by_group[g]), g)):
        box = candidates[grp]
        if all(not _rects_overlap(box, other, pad=0.06) for other in accepted.values()):
            accepted[grp] = box
    return accepted


def compute_geometry(node_map: dict[str, dict[str, Any]], edges: list[dict[str, Any]]) -> dict[str, Any]:
    node_ids = list(node_map.keys())
    ranks = compute_ranks(node_ids, edges)
    buckets: dict[int, list[str]] = {}
    for nid, r in ranks.items():
        buckets.setdefault(r, []).append(nid)
    for r, items in buckets.items():
        items.sort(key=lambda k: (
            str(node_map[k].get("group", "")),
            str(node_map[k].get("order", "")).zfill(6) if str(node_map[k].get("order", "")).isdigit() else str(node_map[k].get("order", "zzz")),
            k,
        ))

    wrapped = {nid: wrap_text(node_map[nid]["label"], 20.0) for nid in node_ids}
    max_lines = max(len(ls) for ls in wrapped.values())
    has_milestone = any(bool(n.get("milestone")) for n in node_map.values())
    box_w = 2.65
    box_h = max(0.96, 0.44 + max_lines * 0.27 + (0.16 if has_milestone else 0.0))
    col_step = 3.85
    row_step = box_h + 0.78
    n_cols = max(buckets) + 1
    max_rows = max(len(v) for v in buckets.values())

    has_back_edge = any(ranks[e["to"]] < ranks[e["from"]] for e in edges)
    used_kinds: list[str] = []
    for e in edges:
        k = str(e.get("kind", "sequence")).lower()
        if k not in used_kinds:
            used_kinds.append(k)

    edge_index_text = "; ".join(build_edge_index_entries(edges))
    width = max(11.0, n_cols * col_step + 1.3)
    edge_index_lines = wrap_text(edge_index_text, max(74.0, width * 9.8)) if edge_index_text else []
    legend_rows = max(1, math.ceil(len(used_kinds) / max(1, int((width - 1.3) // 2.05)))) if used_kinds else 0
    footer_h = 0.55 + legend_rows * 0.34 + len(edge_index_lines) * 0.24 + (0.75 if has_back_edge else 0.15)
    top_margin = 1.35
    height = max(5.2, max_rows * row_step + top_margin + footer_h + 0.35)

    positions: dict[str, tuple[float, float]] = {}
    for r in sorted(buckets):
        items = buckets[r]
        col_h = (len(items) - 1) * row_step + box_h
        top_y = height - top_margin - max(0.0, (max_rows * row_step - box_h - col_h) / 2.0)
        for row, nid in enumerate(items):
            x = 0.80 + r * col_step
            y = top_y - box_h - row * row_step
            positions[nid] = (round(x, 4), round(y, 4))

    lanes = compute_group_lanes(node_map, positions, box_w, box_h)
    min_node_y = min(p[1] for p in positions.values())
    if lanes:
        min_node_y = min(min_node_y, min(b[1] for b in lanes.values()))

    return {
        "width": round(width, 4),
        "height": round(height, 4),
        "box_w": box_w,
        "box_h": box_h,
        "positions": positions,
        "lanes": lanes,
        "wrapped": wrapped,
        "used_kinds": used_kinds,
        "edge_index_text": edge_index_text,
        "edge_index_lines": edge_index_lines,
        "legend_rows": legend_rows,
        "min_node_y": round(min_node_y, 4),
        "footer_h": round(footer_h, 4),
    }


def edge_badge_text(idx: int, edge: dict[str, Any]) -> str:
    lbl = str(edge.get("label", "")).strip()
    if lbl and text_units(lbl) <= 14.0:
        return f"{idx}: {lbl}"
    return str(idx)


def render_with_matplotlib(model: dict[str, Any], node_map: dict[str, dict[str, Any]], geom: dict[str, Any], out_dir: Path) -> dict[str, Any]:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib import font_manager
    from matplotlib.patches import FancyArrowPatch, FancyBboxPatch, PathPatch, Polygon
    from matplotlib.path import Path as MplPath

    chosen_font = "DejaVu Sans"
    for fam in ("Noto Sans CJK SC", "Source Han Sans SC", "Microsoft YaHei", "SimHei", "DengXian", "WenQuanYi Zen Hei", "DejaVu Sans"):
        if any(f.name == fam for f in font_manager.fontManager.ttflist):
            plt.rcParams["font.family"] = fam
            chosen_font = fam
            break
    plt.rcParams["axes.unicode_minus"] = False
    plt.rcParams["svg.fonttype"] = "none"

    w, h = geom["width"], geom["height"]
    bw, bh = geom["box_w"], geom["box_h"]
    pos = geom["positions"]
    lanes = geom["lanes"]
    edges = model.get("edges", [])

    fig, ax = plt.subplots(figsize=(w, h), dpi=180)
    fig.patch.set_facecolor("#ffffff")
    ax.set_xlim(0, w)
    ax.set_ylim(0, h)
    ax.axis("off")

    # 1. Group/Stage swimlanes
    for grp, (lx0, ly0, lx1, ly1) in lanes.items():
        gid = f"group-{slugify(grp)}"
        lane = FancyBboxPatch(
            (lx0, ly0), lx1 - lx0, ly1 - ly0,
            boxstyle="round,pad=0.02,rounding_size=0.14",
            facecolor=lane_color(grp), edgecolor="#b0bec5", linewidth=1.0, linestyle="--", zorder=1,
        )
        lane.set_gid(gid)
        ax.add_patch(lane)
        t = ax.text(lx0 + 0.12, ly1 - 0.10, grp, ha="left", va="top", fontsize=8.8, weight="bold", color=MUTED, zorder=2)
        t.set_gid(f"{gid}-label")

    # 2. Nodes
    for nid, n in node_map.items():
        x, y = pos[nid]
        grp = str(n.get("group", "")).strip()
        fill = group_color(grp)
        shape = str(n.get("shape", "rounded")).lower()
        gid = f"node-{slugify(nid)}"
        if shape == "diamond":
            pts = [(x + bw / 2, y + bh), (x + bw, y + bh / 2), (x + bw / 2, y), (x, y + bh / 2)]
            patch = Polygon(pts, closed=True, facecolor=fill, edgecolor=BORDER, linewidth=1.25, zorder=3)
        else:
            bstyle = (
                "round,pad=0.03,rounding_size=0.38" if shape == "capsule"
                else "square,pad=0.03" if shape == "box"
                else "round,pad=0.03,rounding_size=0.12"
            )
            patch = FancyBboxPatch((x, y), bw, bh, boxstyle=bstyle, facecolor=fill, edgecolor=BORDER, linewidth=1.25, zorder=3)
        patch.set_gid(gid)
        ax.add_patch(patch)

        lines = geom["wrapped"][nid]
        fs = 10.2 if len(lines) <= 2 else 9.0
        cy_text = y + bh / 2 + (0.06 if n.get("milestone") else 0.0)
        txt = ax.text(x + bw / 2, cy_text, "\n".join(lines), ha="center", va="center", fontsize=fs, color=INK, zorder=4)
        txt.set_gid(f"{gid}-text")

        step = str(n.get("step", "")).strip()
        if step:
            st = ax.text(
                x + 0.10, y + bh - 0.07, step, ha="left", va="top", fontsize=7.6, weight="bold", color="#ffffff",
                bbox={"facecolor": BADGE_BG, "edgecolor": "none", "boxstyle": "round,pad=0.22"}, zorder=5,
            )
            st.set_gid(f"{gid}-step")

        ms = n.get("milestone")
        if ms:
            ms_label = ms if isinstance(ms, str) else "Milestone"
            mt = ax.text(x + bw / 2, y + 0.08, f"★ {ms_label}", ha="center", va="bottom", fontsize=7.6, weight="bold", color="#8c5a18", zorder=5)
            mt.set_gid(f"{gid}-milestone")

        if grp and grp not in lanes:
            gt = ax.text(x + bw / 2, y - 0.11, grp, ha="center", va="top", fontsize=8.0, color=MUTED, zorder=4)
            gt.set_gid(f"{gid}-group")

    # 3. Edges
    back_floor = geom["min_node_y"] - 0.58
    for idx, e in enumerate(edges, 1):
        a, b = pos[e["from"]], pos[e["to"]]
        color, _, mpl_ls, arrow_kind = edge_style(e)
        gid = f"edge-{idx}"
        astyle = "-[" if arrow_kind == "tee" else "-" if arrow_kind == "none" else "-|>"

        if b[0] < a[0]:
            sx, sy = a[0] + bw / 2, a[1]
            ex, ey = b[0] + bw / 2, b[1]
            target_y = back_floor - (idx % 3) * 0.22
            cx, cy = (sx + ex) / 2.0, 2.0 * target_y - 0.5 * (sy + ey)
            bez = MplPath([(sx, sy), (cx, cy), (ex, ey)], [MplPath.MOVETO, MplPath.CURVE3, MplPath.CURVE3])
            arr = FancyArrowPatch(
                path=bez, arrowstyle=astyle, mutation_scale=13, linewidth=1.6,
                color=color, linestyle=mpl_ls, zorder=2,
            )
            arr.set_gid(gid)
            ax.add_patch(arr)
            mx = 0.25 * sx + 0.5 * cx + 0.25 * ex
            my = 0.25 * sy + 0.5 * cy + 0.25 * ey
        else:
            if b[0] > a[0]:
                start, end = (a[0] + bw, a[1] + bh / 2), (b[0], b[1] + bh / 2)
                rad = 0.0 if abs(b[1] - a[1]) < 0.25 else (0.11 if idx % 2 else -0.11)
            else:
                off = 0.15 * ((idx % 4) - 1.5)
                start = (a[0] + bw / 2 + off, a[1] + (bh if b[1] > a[1] else 0.0))
                end = (b[0] + bw / 2 + off, b[1] + (0.0 if b[1] > a[1] else bh))
                rad = 0.08 if idx % 2 else -0.08
            arr = FancyArrowPatch(
                start, end, arrowstyle=astyle, mutation_scale=13, linewidth=1.6,
                color=color, linestyle=mpl_ls, connectionstyle=f"arc3,rad={rad}", zorder=2,
            )
            arr.set_gid(gid)
            ax.add_patch(arr)
            mx = (start[0] + end[0]) / 2.0
            my = (start[1] + end[1]) / 2.0 + (0.14 if b[0] > a[0] else 0.0)

        bt = ax.text(
            mx, my, edge_badge_text(idx, e), color=color, ha="center", va="center", fontsize=7.8,
            bbox={"facecolor": "#ffffff", "edgecolor": color, "linewidth": 0.65, "boxstyle": "round,pad=0.18"}, zorder=5,
        )
        bt.set_gid(f"{gid}-label")

    # 4. Title, visual legend samples, and edge index
    title = str(model.get("title", "Apparatus & Technical Route Diagram"))
    ax.text(0.65, h - 0.30, title, fontsize=15.0, weight="bold", color=INK, va="top")

    index_h = len(geom["edge_index_lines"]) * 0.24
    if geom["edge_index_lines"]:
        ax.text(0.65, 0.22, "\n".join(geom["edge_index_lines"]), fontsize=8.0, color=MUTED, va="bottom")

    if geom["used_kinds"]:
        ly_base = 0.36 + index_h + (geom["legend_rows"] - 1) * 0.32
        cols_per_row = max(1, int((w - 1.3) // 2.05))
        for k_idx, kind in enumerate(geom["used_kinds"]):
            row_i, col_i = divmod(k_idx, cols_per_row)
            lx = 0.65 + col_i * 2.05
            ly = ly_base - row_i * 0.32
            color, _, mpl_ls, arrow_kind = EDGE_STYLES.get(kind, ("#4a5568", "", "-", "arrow"))
            astyle = "-[" if arrow_kind == "tee" else "-" if arrow_kind == "none" else "-|>"
            sample = FancyArrowPatch((lx, ly), (lx + 0.55, ly), arrowstyle=astyle, mutation_scale=10, linewidth=1.6, color=color, linestyle=mpl_ls, zorder=4)
            ax.add_patch(sample)
            ax.text(lx + 0.63, ly, kind, ha="left", va="center", fontsize=8.3, color=INK, zorder=4)

    out_dir.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_dir / "figure.svg", format="svg", bbox_inches="tight", pad_inches=0.14)
    fig.savefig(out_dir / "figure.pdf", format="pdf", bbox_inches="tight", pad_inches=0.14)
    fig.savefig(out_dir / "figure.png", format="png", bbox_inches="tight", pad_inches=0.14, dpi=240)
    plt.close(fig)
    return {"renderer": "matplotlib", "font_family": chosen_font, "exports": {"svg": True, "pdf": True, "png": True}}


def _draw_svg_arrow_head(ex: float, ey: float, cx: float, cy: float, color: str, akind: str) -> str:
    tx, ty = ex - cx, ey - cy
    tlen = math.hypot(tx, ty) or 1.0
    ux, uy = tx / tlen, ty / tlen
    px, py_n = -uy, ux
    if akind == "arrow":
        alen, aw = 10.0, 4.5
        p1 = (ex, ey)
        p2 = (ex - ux * alen + px * aw, ey - uy * alen + py_n * aw)
        p3 = (ex - ux * alen - px * aw, ey - uy * alen - py_n * aw)
        return f'<polygon points="{p1[0]:.1f},{p1[1]:.1f} {p2[0]:.1f},{p2[1]:.1f} {p3[0]:.1f},{p3[1]:.1f}" fill="{color}"/>'
    if akind == "tee":
        aw = 6.0
        return f'<line x1="{ex + px * aw:.1f}" y1="{ey + py_n * aw:.1f}" x2="{ex - px * aw:.1f}" y2="{ey - py_n * aw:.1f}" stroke="{color}" stroke-width="2.4"/>'
    return ""


def _render_svg_doc(model: dict[str, Any], node_map: dict[str, dict[str, Any]], geom: dict[str, Any]) -> str:
    scale = 96.0
    W, H = geom["width"] * scale, geom["height"] * scale
    bw, bh = geom["box_w"] * scale, geom["box_h"] * scale
    pos = geom["positions"]
    lanes = geom["lanes"]
    edges = model.get("edges", [])
    font_stack = "Noto Sans CJK SC, Microsoft YaHei, DejaVu Sans, sans-serif"

    def py(y_in: float) -> float:
        return H - y_in * scale

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W:.1f}" height="{H:.1f}" viewBox="0 0 {W:.1f} {H:.1f}">',
        f'<rect x="0" y="0" width="{W:.1f}" height="{H:.1f}" fill="#ffffff"/>',
        f'<text x="62" y="40" font-family="{font_stack}" font-size="20" font-weight="700" fill="{INK}">{html.escape(str(model.get("title", "Diagram")))}</text>',
    ]

    # 1. Group/Stage swimlanes
    for grp, (lx0, ly0, lx1, ly1) in lanes.items():
        sx0, sy0 = lx0 * scale, py(ly1)
        sw, sh = (lx1 - lx0) * scale, (ly1 - ly0) * scale
        parts.append(
            f'<g id="group-{slugify(grp)}">'
            f'<rect x="{sx0:.1f}" y="{sy0:.1f}" width="{sw:.1f}" height="{sh:.1f}" rx="12" fill="{lane_color(grp)}" stroke="#b0bec5" stroke-width="1.2" stroke-dasharray="6,4"/>'
            f'<text x="{sx0 + 12:.1f}" y="{sy0 + 20:.1f}" font-family="{font_stack}" font-size="11.5" font-weight="700" fill="{MUTED}">{html.escape(grp)}</text>'
            f"</g>"
        )

    # 2. Edges
    back_floor_px = py(geom["min_node_y"] - 0.58)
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
            target_y = back_floor_px + (idx % 3) * 20
            cx, cy = (sx + ex) / 2, 2.0 * target_y - 0.5 * (sy + ey)
        else:
            off = 14 * ((idx % 4) - 1.5)
            sx = ax0 + bw / 2 + off
            ex = bx0 + bw / 2 + off
            sy = ay0 if by0 < ay0 else ay0 + bh
            ey = by0 + bh if by0 < ay0 else by0
            cx, cy = (sx + ex) / 2 + (16 if idx % 2 else -16), (sy + ey) / 2
        d_attr = f' stroke-dasharray="{dash}"' if dash else ""
        mx, my = 0.25 * sx + 0.5 * cx + 0.25 * ex, 0.25 * sy + 0.5 * cy + 0.25 * ey
        head_el = _draw_svg_arrow_head(ex, ey, cx, cy, color, akind)
        badge = edge_badge_text(idx, e)
        badge_w = max(22.0, text_units(badge) * 6.8 + 12.0)
        parts.append(
            f'<g id="edge-{idx}" data-from="{html.escape(e["from"])}" data-to="{html.escape(e["to"])}" data-kind="{html.escape(str(e["kind"]))}">'
            f'<path d="M {sx:.1f} {sy:.1f} Q {cx:.1f} {cy:.1f} {ex:.1f} {ey:.1f}" fill="none" stroke="{color}" stroke-width="2"{d_attr}/>'
            f'{head_el}'
            f'<rect x="{mx - badge_w / 2:.1f}" y="{my - 10:.1f}" width="{badge_w:.1f}" height="20" rx="5" fill="#ffffff" stroke="{color}" stroke-width="0.9"/>'
            f'<text x="{mx:.1f}" y="{my + 4:.1f}" text-anchor="middle" font-family="{font_stack}" font-size="10.5" fill="{color}">{html.escape(badge)}</text>'
            f"</g>"
        )

    # 3. Nodes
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
        fs = 13.0 if len(lines) <= 2 else 11.5
        lh = fs * 1.28
        ms_shift = -7.0 if n.get("milestone") else 0.0
        ty0 = y0 + bh / 2 + ms_shift - (len(lines) - 1) * lh / 2 + fs * 0.35
        tspans = "".join(
            f'<text x="{x0 + bw/2:.1f}" y="{ty0 + i * lh:.1f}" text-anchor="middle" font-family="{font_stack}" font-size="{fs:.1f}" fill="{INK}">{html.escape(ln)}</text>'
            for i, ln in enumerate(lines)
        )

        step = str(n.get("step", "")).strip()
        step_el = ""
        if step:
            sw_b = max(22.0, text_units(step) * 7.2 + 10.0)
            step_el = (
                f'<rect x="{x0 + 8:.1f}" y="{y0 + 7:.1f}" width="{sw_b:.1f}" height="18" rx="5" fill="{BADGE_BG}"/>'
                f'<text x="{x0 + 8 + sw_b / 2:.1f}" y="{y0 + 19.5:.1f}" text-anchor="middle" font-family="{font_stack}" font-size="10.2" font-weight="700" fill="#ffffff">{html.escape(step)}</text>'
            )

        ms = n.get("milestone")
        ms_el = ""
        if ms:
            ms_label = ms if isinstance(ms, str) else "Milestone"
            ms_el = f'<text x="{x0 + bw/2:.1f}" y="{y0 + bh - 8:.1f}" text-anchor="middle" font-family="{font_stack}" font-size="10.2" font-weight="700" fill="#8c5a18">★ {html.escape(ms_label)}</text>'

        grp_el = (
            f'<text x="{x0 + bw/2:.1f}" y="{y0 + bh + 16:.1f}" text-anchor="middle" font-family="{font_stack}" font-size="10.5" fill="{MUTED}">{html.escape(grp)}</text>'
            if (grp and grp not in lanes) else ""
        )
        parts.append(f'<g id="node-{slugify(nid)}">{shape_el}{tspans}{step_el}{ms_el}{grp_el}</g>')

    # 4. Visual legend & edge index
    index_lines = geom["edge_index_lines"]
    index_h_px = len(index_lines) * 16.0
    if index_lines:
        ly0 = H - 16.0 - (len(index_lines) - 1) * 16.0
        for i, ln in enumerate(index_lines):
            parts.append(f'<text x="62" y="{ly0 + i * 16.0:.1f}" font-family="{font_stack}" font-size="11" fill="{MUTED}">{html.escape(ln)}</text>')

    if geom["used_kinds"]:
        cols_per_row = max(1, int((geom["width"] - 1.3) // 2.05))
        ly_base_px = H - 30.0 - index_h_px - (geom["legend_rows"] - 1) * 26.0
        parts.append('<g id="legend-visual">')
        for k_idx, kind in enumerate(geom["used_kinds"]):
            row_i, col_i = divmod(k_idx, cols_per_row)
            lx = 62.0 + col_i * 196.0
            ly = ly_base_px + row_i * 26.0
            color, dash, _, akind = EDGE_STYLES.get(kind, ("#4a5568", "", "-", "arrow"))
            d_attr = f' stroke-dasharray="{dash}"' if dash else ""
            head_el = _draw_svg_arrow_head(lx + 48.0, ly, lx, ly, color, akind)
            parts.append(
                f'<line x1="{lx:.1f}" y1="{ly:.1f}" x2="{lx + 48.0:.1f}" y2="{ly:.1f}" stroke="{color}" stroke-width="2"{d_attr}/>'
                f'{head_el}'
                f'<text x="{lx + 56.0:.1f}" y="{ly + 4.0:.1f}" font-family="{font_stack}" font-size="11.5" fill="{INK}">{html.escape(kind)}</text>'
            )
        parts.append("</g>")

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
                exports["pdf"] = pdf_path.exists() and pdf_path.stat().st_size > 0
                exports["png"] = png_path.exists() and png_path.stat().st_size > 0
                backend = "pure-svg+rsvg-convert"

    return {"renderer": backend, "font_family": "system-svg-stack", "exports": exports}


def _read_png_dimensions(png_path: Path) -> list[int] | None:
    try:
        data = png_path.read_bytes()
        if len(data) >= 24 and data[:8] == b"\x89PNG\r\n\x1a\n":
            w, h = struct.unpack(">II", data[16:24])
            return [w, h]
    except Exception:
        pass
    return None


def run_audit_checks(
    model: dict[str, Any],
    node_map: dict[str, dict[str, Any]],
    geom: dict[str, Any],
    info: dict[str, Any],
    out_dir: Path,
) -> tuple[dict[str, Any], list[str]]:
    """Non-blocking geometry, semantics, and export verification checks."""
    edges = model.get("edges", [])
    pos = geom["positions"]
    bw, bh = geom["box_w"], geom["box_h"]
    warnings: list[str] = []

    # 1. Node overlap and canvas bounds check
    ids = list(node_map.keys())
    overlaps: list[list[str]] = []
    out_of_bounds: list[str] = []
    for i, a in enumerate(ids):
        ax, ay = pos[a]
        if ax < 0 or ay < 0 or ax + bw > geom["width"] or ay + bh > geom["height"]:
            out_of_bounds.append(a)
        for b in ids[i + 1:]:
            bx, by = pos[b]
            if _rects_overlap((ax, ay, ax + bw, ay + bh), (bx, by, bx + bw, by + bh), pad=0.0):
                overlaps.append([a, b])
    if overlaps:
        warnings.append(f"Detected overlapping node boxes: {overlaps}")
    if out_of_bounds:
        warnings.append(f"Nodes outside canvas bounds: {out_of_bounds}")

    # 2. Isolated nodes & duplicate edges & undeclared port references
    connected = {e["from"] for e in edges} | {e["to"] for e in edges}
    isolated = [nid for nid in ids if len(ids) > 1 and nid not in connected]
    if isolated:
        warnings.append(f"Isolated nodes without edges: {isolated}")

    seen_pairs: set[tuple[str, str, str]] = set()
    dup_edges: list[int] = []
    uncertain_edges: list[int] = []
    for idx, e in enumerate(edges, 1):
        key = (e["from"], e["to"], str(e.get("kind", "")).lower())
        if key in seen_pairs:
            dup_edges.append(idx)
        seen_pairs.add(key)
        if e.get("uncertain"):
            uncertain_edges.append(idx)
        for side, pkey in (("from", "from_port"), ("to", "to_port")):
            pval = str(e.get(pkey, "")).strip()
            declared = node_map[e[side]].get("ports")
            if pval and isinstance(declared, list) and pval not in declared:
                warnings.append(f"Edge #{idx} {pkey}={pval!r} not listed in node {e[side]!r} ports.")
    if dup_edges:
        warnings.append(f"Duplicate (from, to, kind) edge indices: {dup_edges}")

    # 3. Export & editability verification
    svg_path, pdf_path, png_path = out_dir / "figure.svg", out_dir / "figure.pdf", out_dir / "figure.png"
    svg_text = svg_path.read_text(encoding="utf-8", errors="ignore") if svg_path.exists() else ""
    svg_text_count = svg_text.count("<text")
    png_dims = _read_png_dimensions(png_path) if png_path.exists() else None
    file_sizes = {
        "svg": svg_path.stat().st_size if svg_path.exists() else 0,
        "pdf": pdf_path.stat().st_size if pdf_path.exists() else 0,
        "png": png_path.stat().st_size if png_path.exists() else 0,
    }
    for ext, sz in file_sizes.items():
        if sz == 0:
            warnings.append(f"Export figure.{ext} is missing or empty.")
    if svg_text_count == 0:
        warnings.append("figure.svg contains no <text> elements (text editability not verified).")

    # Check if CJK characters exist while Matplotlib fell back to DejaVu Sans
    has_cjk = any(ord(ch) > 127 for ch in json.dumps(model, ensure_ascii=False))
    if has_cjk and info.get("font_family") == "DejaVu Sans":
        warnings.append("CJK text detected but only DejaVu Sans was found; verify glyphs in figure.png.")

    checks = {
        "node_count_matches": len(pos) == len(node_map),
        "edge_count": len(edges),
        "overlapping_node_pairs": overlaps,
        "out_of_bounds_nodes": out_of_bounds,
        "isolated_nodes": isolated,
        "uncertain_edge_indices": uncertain_edges,
        "svg_text_elements": svg_text_count,
        "png_dimensions_px": png_dims,
        "file_sizes_bytes": file_sizes,
        "cjk_present": has_cjk,
        "font_family": info.get("font_family"),
    }
    return checks, warnings


def compute_model_diff(prev: dict[str, Any], curr: dict[str, Any]) -> dict[str, Any]:
    prev_nodes = {n["id"]: n for n in prev.get("nodes", [])}
    curr_nodes = {n["id"]: n for n in curr.get("nodes", [])}

    added_nodes = [nid for nid in curr_nodes if nid not in prev_nodes]
    removed_nodes = [nid for nid in prev_nodes if nid not in curr_nodes]
    modified_nodes: list[dict[str, Any]] = []
    for nid in curr_nodes:
        if nid in prev_nodes and curr_nodes[nid] != prev_nodes[nid]:
            changed_fields = {
                k: {"before": prev_nodes[nid].get(k), "after": curr_nodes[nid].get(k)}
                for k in sorted(set(prev_nodes[nid]) | set(curr_nodes[nid]))
                if prev_nodes[nid].get(k) != curr_nodes[nid].get(k)
            }
            modified_nodes.append({"id": nid, "changes": changed_fields})

    def edge_key(e: dict[str, Any]) -> tuple[str, str, str]:
        return (str(e.get("from", "")), str(e.get("to", "")), str(e.get("kind", "")))

    prev_edges = {edge_key(e): e for e in prev.get("edges", [])}
    curr_edges = {edge_key(e): e for e in curr.get("edges", [])}
    added_edges = [curr_edges[k] for k in curr_edges if k not in prev_edges]
    removed_edges = [prev_edges[k] for k in prev_edges if k not in curr_edges]
    modified_edges = [
        {"edge": list(k), "before": prev_edges[k], "after": curr_edges[k]}
        for k in curr_edges if k in prev_edges and curr_edges[k] != prev_edges[k]
    ]

    return {
        "title_changed": prev.get("title") != curr.get("title"),
        "added_nodes": added_nodes,
        "removed_nodes": removed_nodes,
        "modified_nodes": modified_nodes,
        "added_edges": added_edges,
        "removed_edges": removed_edges,
        "modified_edges": modified_edges,
        "uncertainties_changed": prev.get("uncertainties", []) != curr.get("uncertainties", []),
    }


def draw(model: dict[str, Any], out_dir: Path) -> dict[str, Any]:
    node_map = validate_model(model)
    edges = model.get("edges", [])
    geom = compute_geometry(node_map, edges)
    try:
        info = render_with_matplotlib(model, node_map, geom, out_dir)
    except ImportError:
        info = render_svg_fallback(model, node_map, geom, out_dir)
    checks, warnings = run_audit_checks(model, node_map, geom, info, out_dir)
    return {
        "nodes": len(node_map),
        "edges": len(edges),
        "renderer": info["renderer"],
        "font_family": info.get("font_family"),
        "exports": info["exports"],
        "lanes": list(geom["lanes"].keys()),
        "positions": {k: list(v) for k, v in geom["positions"].items()},
        "node_sources": {nid: n["source"] for nid, n in node_map.items()},
        "edge_sources": [
            {
                "index": i,
                "from": e["from"],
                "to": e["to"],
                "from_port": e.get("from_port"),
                "to_port": e.get("to_port"),
                "kind": e["kind"],
                "source": e["source"],
                "uncertain": bool(e.get("uncertain", False)),
            }
            for i, e in enumerate(edges, 1)
        ],
        "uncertainties": list(model.get("uncertainties", [])),
        "legend": geom["edge_index_text"],
        "checks": checks,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Render an evidence-linked apparatus or technical route diagram.")
    parser.add_argument("model", help="Path to the UTF-8 JSON diagram model.")
    parser.add_argument("output", help="Destination directory for SVG, PDF, PNG, model, and audit outputs.")
    parser.add_argument("--diff", dest="diff_prev", default=None, help="Optional previous JSON model to generate figure-change-record.json.")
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

    change_record_written = False
    if args.diff_prev:
        prev_path = Path(args.diff_prev)
        prev_model = json.loads(prev_path.read_text(encoding="utf-8"))
        diff_data = compute_model_diff(prev_model, model)
        diff_data["previous_model_sha256"] = hashlib.sha256(prev_path.read_bytes()).hexdigest()
        diff_data["current_model_sha256"] = report["model_sha256"]
        (out_dir / "figure-change-record.json").write_text(json.dumps(diff_data, ensure_ascii=False, indent=2), encoding="utf-8")
        change_record_written = True

    print(json.dumps({
        "status": "rendered",
        "output": str(out_dir),
        "renderer": report["renderer"],
        "exports": report["exports"],
        "nodes": report["nodes"],
        "edges": report["edges"],
        "warnings": report["warnings"],
        "change_record": change_record_written,
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
