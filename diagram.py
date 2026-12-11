#!/usr/bin/env python3
"""Render an evidence-linked, editable technical route or process diagram.

Usage: python diagram.py model.json output-dir
Uses Matplotlib (svg.fonttype='none') when available, with a pure-SVG fallback.
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import math
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

FILLS = ("#e6f1ee", "#ebf1f7", "#f7efe1", "#efeaf5", "#f1f2e7")
INK = "#22303a"
MUTED = "#55626c"
BORDER = "#75848c"

# (color, svg_dash, mpl_linestyle, arrow_kind)
EDGE_STYLES: dict[str, tuple[str, str, str, str]] = {
    "material": ("#1b6ca8", "", "-", "arrow"),
    "energy": ("#d96b27", "7,4", "--", "arrow"),
    "signal": ("#7b4b94", "2,3", ":", "arrow"),
    "data": ("#7b4b94", "2,3", ":", "arrow"),
    "information": ("#7b4b94", "2,3", ":", "arrow"),
    "control": ("#8c5a18", "7,3,2,3", "-.", "arrow"),
    "electrical": ("#8c5a18", "7,3,2,3", "-.", "arrow"),
    "optical": ("#c23b5a", "", "-", "arrow"),
    "physical": ("#525d68", "", "-", "none"),
    "recycle": ("#25745c", "6,4", "--", "arrow"),
    "waste": ("#8b4513", "3,3", ":", "arrow"),
    "sequence": ("#4b616e", "", "-", "arrow"),
    "dependency": ("#4b616e", "", "-", "arrow"),
    "branch": ("#2c7a7b", "6,3", "--", "arrow"),
    "association": ("#6f777f", "5,4", "--", "none"),
    "activation": ("#25745c", "", "-", "arrow"),
    "inhibition": ("#ad454b", "", "-", "tee"),
}

BACK_KINDS = {"recycle", "feedback"}


def slugify(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]+", "-", str(text)).strip("-") or "item"


def wrap_cjk(text: str, max_units: float = 20.0) -> list[str]:
    text = " ".join(str(text).split())
    if not text:
        return [""]
    lines: list[str] = []
    cur: list[str] = []
    u = 0.0
    for ch in text:
        cu = 1.85 if ord(ch) > 127 else 1.0
        if cur and u + cu > max_units:
            line = "".join(cur).rstrip()
            if ch == " ":
                lines.append(line)
                cur, u = [], 0.0
                continue
            if " " in line and ord(ch) < 128:
                head, tail = line.rsplit(" ", 1)
                lines.append(head)
                cur = list(tail) + [ch]
                u = sum(1.85 if ord(c) > 127 else 1.0 for c in cur)
            else:
                lines.append(line)
                cur, u = [ch], cu
        else:
            cur.append(ch)
            u += cu
    if cur:
        lines.append("".join(cur).strip())
    return lines


def validate(model: dict[str, Any]) -> dict[str, dict[str, Any]]:
    nodes = model.get("nodes", [])
    edges = model.get("edges", [])
    if not isinstance(nodes, list) or not (1 <= len(nodes) <= 36):
        raise ValueError("Provide 1 to 36 source-backed nodes; split larger figures into panels.")
    node_map: dict[str, dict[str, Any]] = {}
    for n in nodes:
        nid = str(n.get("id", "")).strip()
        if not nid or nid in node_map:
            raise ValueError(f"Each node needs a unique nonempty id: {nid!r}")
        if not str(n.get("label", "")).strip() or not str(n.get("source", "")).strip():
            raise ValueError(f"Every node needs 'label' and 'source': {nid!r}")
        node_map[nid] = n
    for e in edges:
        if e.get("from") not in node_map or e.get("to") not in node_map:
            raise ValueError(f"Edge refers to an unknown node: {e.get('from')!r} -> {e.get('to')!r}")
        if not str(e.get("kind", "")).strip() or not str(e.get("source", "")).strip():
            raise ValueError("Every edge needs 'kind' and 'source'.")
    return node_map


def layers(node_ids: list[str], edges: list[dict[str, Any]]) -> dict[str, int]:
    """Longest-path layering over Tarjan SCCs; ignore explicit recycle/feedback back-edges."""
    fwd = [e for e in edges if str(e.get("kind", "")).lower() not in BACK_KINDS and e["from"] != e["to"]]
    adj: dict[str, list[str]] = {i: [] for i in node_ids}
    for e in fwd:
        adj[e["from"]].append(e["to"])

    idx, stack, on_stack, indices, low, comps = 0, [], set(), {}, {}, []

    def visit(v: str) -> None:
        nonlocal idx
        indices[v] = low[v] = idx
        idx += 1
        stack.append(v)
        on_stack.add(v)
        for w in adj[v]:
            if w not in indices:
                visit(w)
                low[v] = min(low[v], low[w])
            elif w in on_stack:
                low[v] = min(low[v], indices[w])
        if low[v] == indices[v]:
            comp = []
            while True:
                w = stack.pop()
                on_stack.remove(w)
                comp.append(w)
                if w == v:
                    break
            comps.append(comp)

    for nid in node_ids:
        if nid not in indices:
            visit(nid)

    owner = {nid: c for c, ms in enumerate(comps) for nid in ms}
    deps: dict[int, set[int]] = {c: set() for c in range(len(comps))}
    for e in fwd:
        a, b = owner[e["from"]], owner[e["to"]]
        if a != b:
            deps[b].add(a)
    depth: dict[int, int] = {}

    def rank(c: int) -> int:
        if c not in depth:
            depth[c] = 0 if not deps[c] else 1 + max(rank(p) for p in deps[c])
        return depth[c]

    for c in deps:
        rank(c)
    return {nid: depth[owner[nid]] for nid in node_ids}


def edge_style(edge: dict[str, Any]) -> tuple[str, str, str, str]:
    kind = str(edge.get("kind", "sequence")).lower()
    color, dash, mpl_ls, arrow = EDGE_STYLES.get(kind, ("#525d68", "", "-", "arrow"))
    if edge.get("uncertain"):
        dash = dash or "4,4"
        mpl_ls = "--"
    return color, dash, mpl_ls, arrow


def layout_graph(node_map: dict[str, dict[str, Any]], edges: list[dict[str, Any]]) -> dict[str, Any]:
    ids = list(node_map)
    ranks = layers(ids, edges)
    buckets: dict[int, list[str]] = {}
    for k, r in ranks.items():
        buckets.setdefault(r, []).append(k)
    for items in buckets.values():
        items.sort(key=lambda k: (str(node_map[k].get("group", "")), str(node_map[k].get("order", "")), k))

    wrapped = {k: wrap_cjk(node_map[k]["label"], 13.0 if str(node_map[k].get("shape", "")).lower() == "diamond" else 20.0) for k in ids}
    box_w = 2.45
    box_h = max(0.92, 0.40 + max(len(v) for v in wrapped.values()) * 0.26)
    col_step, row_step = 3.55, box_h + 0.82
    n_cols = max(buckets) + 1
    max_rows = max(len(v) for v in buckets.values())

    legend = "; ".join(
        f"{i}. {e['kind']}" + (f" ({e['label']})" if e.get("label") else "") + (" [uncertain]" if e.get("uncertain") else "")
        for i, e in enumerate(edges, 1)
    )
    width = max(10.2, n_cols * col_step + 1.4)
    legend_lines = wrap_cjk(legend, max(70.0, width * 9.8)) if legend else []
    has_back = any(ranks[e["to"]] < ranks[e["from"]] for e in edges)
    top_pad = 1.65 if has_back else 1.25
    bottom_pad = 0.65 + len(legend_lines) * 0.25 + (0.68 if has_back else 0.15)
    height = max(4.8, max_rows * row_step + top_pad + bottom_pad)

    positions: dict[str, tuple[float, float]] = {}
    for r, items in buckets.items():
        for row, k in enumerate(items):
            x = 0.78 + r * col_step
            y = height - top_pad - box_h - row * row_step
            positions[k] = (round(x, 4), round(y, 4))

    return {
        "width": round(width, 4),
        "height": round(height, 4),
        "box_w": box_w,
        "box_h": box_h,
        "positions": positions,
        "wrapped": wrapped,
        "legend": legend,
        "legend_lines": legend_lines,
    }


def _has_cjk(text: str) -> bool:
    return any(
        0x2E80 <= ord(ch) <= 0x2FFF
        or 0x3000 <= ord(ch) <= 0x30FF
        or 0x3400 <= ord(ch) <= 0x4DBF
        or 0x4E00 <= ord(ch) <= 0x9FFF
        or 0xF900 <= ord(ch) <= 0xFAFF
        for ch in text
    )


def _pick_cjk_family() -> str | None:
    """Locate a CJK-capable Matplotlib font family, preferring normal/regular weight over Thin."""
    import glob
    from matplotlib import font_manager

    kw = (
        "cjk", "source han", "noto sans sc", "noto serif sc", "noto sans tc",
        "wqy", "wenquanyi", "yahei", "simhei", "dengxian", "pingfang", "msyh",
        "droid sans fallback", "uming", "ukai",
    )

    def _select() -> str | None:
        by_fam: dict[str, set[int]] = {}
        for f in font_manager.fontManager.ttflist:
            low = f.name.lower()
            if any(k in low for k in kw):
                w = f.weight if isinstance(f.weight, int) else (700 if str(f.weight).lower() == "bold" else 400)
                by_fam.setdefault(f.name, set()).add(w)
        if not by_fam:
            return None

        def rank(item: tuple[str, set[int]]) -> tuple[int, int, int, str]:
            fam, weights = item
            low = fam.lower()
            has_normal = any(350 <= w <= 550 for w in weights)
            has_bold = any(w >= 600 for w in weights)
            sc_pref = 0 if ("sc" in low or "cn" in low or "yahei" in low or "simhei" in low or "deng" in low or "wqy" in low) else 1
            sans_pref = 0 if ("sans" in low or "yahei" in low or "simhei" in low or "deng" in low or "wqy" in low) else 1
            return (0 if has_normal else 1, 0 if has_bold else 1, sc_pref * 2 + sans_pref, fam)

        return sorted(by_fam.items(), key=rank)[0][0]

    best = _select()
    if best:
        return best

    patterns = (
        "/usr/share/fonts/**/*CJK*.ttc", "/usr/share/fonts/**/*CJK*.otf",
        "/usr/share/fonts/**/*Han*.ttc", "/usr/share/fonts/**/*Han*.otf",
        "/usr/share/fonts/**/wqy*", "/usr/share/fonts/**/uming*",
        "/usr/share/fonts/**/DroidSansFallback*", "/usr/local/share/fonts/**/*CJK*",
        "C:/Windows/Fonts/msyh*", "C:/Windows/Fonts/simhei*", "C:/Windows/Fonts/Deng*",
    )
    added = 0
    for pat in patterns:
        for path in sorted(glob.glob(pat, recursive=True)):
            try:
                font_manager.fontManager.addfont(path)
                added += 1
            except Exception:
                pass
            if added >= 40:
                break
        if added >= 40:
            break
    return _select()


def render_matplotlib(model: dict[str, Any], node_map: dict[str, dict[str, Any]], g: dict[str, Any], out_dir: Path, need_cjk: bool) -> dict[str, Any]:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import FancyArrowPatch, FancyBboxPatch, Polygon
    from matplotlib.path import Path as MplPath

    cjk_fam = _pick_cjk_family()
    if need_cjk and not cjk_fam:
        raise RuntimeError("no_cjk_font_for_matplotlib")
    chosen_font = cjk_fam or "DejaVu Sans"
    plt.rcParams["font.family"] = chosen_font
    plt.rcParams["axes.unicode_minus"] = False
    plt.rcParams["svg.fonttype"] = "none"

    w, h, bw, bh = g["width"], g["height"], g["box_w"], g["box_h"]
    pos = g["positions"]
    edges = model.get("edges", [])

    fig, ax = plt.subplots(figsize=(w, h), dpi=180)
    fig.patch.set_facecolor("#ffffff")
    ax.set_xlim(0, w)
    ax.set_ylim(0, h)
    ax.axis("off")

    for nid, n in node_map.items():
        x, y = pos[nid]
        grp = str(n.get("group", "")).strip()
        color = FILLS[int(hashlib.sha256(grp.encode()).hexdigest()[:2], 16) % len(FILLS)] if grp else FILLS[0]
        shape = str(n.get("shape", "rounded")).lower()
        gid = f"node-{slugify(nid)}"
        if shape == "diamond":
            pts = [(x + bw / 2, y + bh + 0.08), (x + bw + 0.18, y + bh / 2), (x + bw / 2, y - 0.08), (x - 0.18, y + bh / 2)]
            patch = Polygon(pts, closed=True, facecolor=color, edgecolor=BORDER, linewidth=1.2, zorder=3)
        else:
            bs = "round,pad=0.03,rounding_size=0.36" if shape == "capsule" else ("square,pad=0.03" if shape == "box" else "round,pad=0.03,rounding_size=0.12")
            patch = FancyBboxPatch((x, y), bw, bh, boxstyle=bs, facecolor=color, edgecolor=BORDER, linewidth=1.2, zorder=3)
        patch.set_gid(gid)
        ax.add_patch(patch)
        lines = g["wrapped"][nid]
        fs = (9.5 if len(lines) <= 2 else 8.5) if shape == "diamond" else (11 if len(lines) <= 2 else 9.5)
        t = ax.text(x + bw / 2, y + bh / 2, "\n".join(lines), ha="center", va="center", fontsize=fs, color=INK, zorder=4)
        t.set_gid(f"{gid}-text")
        if grp:
            gt = ax.text(x + bw / 2, y - 0.11, grp, ha="center", va="top", fontsize=8.0, color=MUTED, zorder=4)
            gt.set_gid(f"{gid}-group")

    min_all_y = min(p[1] for p in pos.values())
    max_all_y = max(p[1] for p in pos.values())
    has_below = lambda pt: any(abs(p[0] - pt[0]) < 0.1 and p[1] < pt[1] - 0.1 for p in pos.values())
    for idx, e in enumerate(edges, 1):
        a, b = pos[e["from"]], pos[e["to"]]
        color, _, mpl_ls, akind = edge_style(e)
        astyle = "-[" if akind == "tee" else ("-" if akind == "none" else "-|>")
        if b[0] < a[0]:
            use_top = has_below(b) or has_below(a)
            if use_top:
                sx, sy = a[0] + bw / 2, a[1] + bh
                ex, ey = b[0] + bw / 2, b[1] + bh
                target_y = max_all_y + bh + 0.52 + (idx % 3) * 0.16
            else:
                sx, sy = a[0] + bw / 2, a[1]
                ex, ey = b[0] + bw / 2, b[1]
                target_y = min_all_y - 0.58 - (idx % 3) * 0.18
            cx, cy = (sx + ex) / 2, 2.0 * target_y - 0.5 * (sy + ey)
            bez = MplPath([(sx, sy), (cx, cy), (ex, ey)], [MplPath.MOVETO, MplPath.CURVE3, MplPath.CURVE3])
            arr = FancyArrowPatch(path=bez, arrowstyle=astyle, mutation_scale=14, linewidth=1.6,
                                  color=color, linestyle=mpl_ls, zorder=2)
            mx, my = cx, target_y
        else:
            if b[0] > a[0]:
                start, end = (a[0] + bw, a[1] + bh / 2), (b[0], b[1] + bh / 2)
                rad = 0.0 if abs(b[1] - a[1]) < 0.25 else (0.12 if idx % 2 else -0.12)
                mx, my = (start[0] + end[0]) / 2, (start[1] + end[1]) / 2 + 0.13
            else:
                off = 0.30 if b[1] > a[1] else -0.30
                start = (a[0] + bw / 2 + off, a[1] + (bh if b[1] > a[1] else 0.0))
                end = (b[0] + bw / 2 + off, b[1] + (0.0 if b[1] > a[1] else bh))
                rad = 0.06 if b[1] > a[1] else -0.06
                mx, my = (start[0] + end[0]) / 2 + (0.05 if b[1] > a[1] else -0.05), (start[1] + end[1]) / 2 - 0.08
            arr = FancyArrowPatch(start, end, arrowstyle=astyle, mutation_scale=14, linewidth=1.6,
                                  color=color, linestyle=mpl_ls, connectionstyle=f"arc3,rad={rad}", zorder=2)
        arr.set_gid(f"edge-{idx}")
        ax.add_patch(arr)
        ax.text(mx, my, str(idx), color=color, ha="center", va="center", fontsize=8.2,
                bbox={"facecolor": "#ffffff", "edgecolor": color, "linewidth": 0.6, "pad": 0.22}, zorder=5)

    ax.text(0.70, h - 0.35, str(model.get("title", "Diagram")), fontsize=16, weight="bold", color=INK, va="top")
    if g["legend_lines"]:
        ax.text(0.70, 0.28, "\n".join(g["legend_lines"]), fontsize=8.4, color=MUTED, va="bottom")

    out_dir.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_dir / "figure.svg", format="svg", bbox_inches="tight", pad_inches=0.12)
    fig.savefig(out_dir / "figure.pdf", format="pdf", bbox_inches="tight", pad_inches=0.12)
    fig.savefig(out_dir / "figure.png", format="png", bbox_inches="tight", pad_inches=0.12, dpi=240)
    plt.close(fig)
    return {"renderer": "matplotlib", "font_family": chosen_font, "cjk_font_found": bool(cjk_fam), "exports": {"svg": True, "pdf": True, "png": True}}


def render_svg_fallback(model: dict[str, Any], node_map: dict[str, dict[str, Any]], g: dict[str, Any], out_dir: Path) -> dict[str, Any]:
    s = 96.0
    W, H, bw, bh = g["width"] * s, g["height"] * s, g["box_w"] * s, g["box_h"] * s
    pos = g["positions"]
    py = lambda y: H - y * s
    font = "Noto Sans CJK SC, Microsoft YaHei, DejaVu Sans, sans-serif"
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W:.1f}" height="{H:.1f}" viewBox="0 0 {W:.1f} {H:.1f}">',
        f'<rect width="{W:.1f}" height="{H:.1f}" fill="#ffffff"/>',
        f'<text x="64" y="40" font-family="{font}" font-size="20" font-weight="700" fill="{INK}">{html.escape(str(model.get("title", "Diagram")))}</text>',
    ]
    min_y_px = max(py(p[1]) for p in pos.values())
    max_y_px = min(py(p[1] + g["box_h"]) for p in pos.values())
    has_below_svg = lambda pt: any(abs(p[0] - pt[0]) < 0.1 and p[1] < pt[1] - 0.1 for p in pos.values())
    for idx, e in enumerate(model.get("edges", []), 1):
        a, b = pos[e["from"]], pos[e["to"]]
        ax0, ay0, bx0, by0 = a[0] * s, py(a[1] + g["box_h"]), b[0] * s, py(b[1] + g["box_h"])
        color, dash, _, akind = edge_style(e)
        if b[0] > a[0]:
            sx, sy, ex, ey = ax0 + bw, ay0 + bh / 2, bx0, by0 + bh / 2
            cx, cy = (sx + ex) / 2, (sy + ey) / 2 + (0 if abs(sy - ey) < 20 else (16 if idx % 2 else -16))
        elif b[0] < a[0]:
            if has_below_svg(b) or has_below_svg(a):
                sx, sy, ex, ey = ax0 + bw / 2, ay0, bx0 + bw / 2, by0
                cx, cy = (sx + ex) / 2, 2 * (max_y_px - 52) - 0.5 * (sy + ey)
            else:
                sx, sy, ex, ey = ax0 + bw / 2, ay0 + bh, bx0 + bw / 2, by0 + bh
                cx, cy = (sx + ex) / 2, 2 * (min_y_px + 64) - 0.5 * (sy + ey)
        else:
            off = 28.0 if by0 < ay0 else -28.0
            sx, ex = ax0 + bw / 2 + off, bx0 + bw / 2 + off
            sy, ey = (ay0, by0 + bh) if by0 < ay0 else (ay0 + bh, by0)
            cx, cy = (sx + ex) / 2 + (8 if by0 < ay0 else -8), (sy + ey) / 2
        tx, ty = ex - cx, ey - cy
        tl = math.hypot(tx, ty) or 1.0
        ux, uy, px, pyn = tx / tl, ty / tl, -ty / tl, tx / tl
        head = (
            f'<polygon points="{ex:.1f},{ey:.1f} {ex-ux*9+px*4:.1f},{ey-uy*9+pyn*4:.1f} {ex-ux*9-px*4:.1f},{ey-uy*9-pyn*4:.1f}" fill="{color}"/>'
            if akind == "arrow" else (f'<line x1="{ex+px*5:.1f}" y1="{ey+pyn*5:.1f}" x2="{ex-px*5:.1f}" y2="{ey-pyn*5:.1f}" stroke="{color}" stroke-width="2.2"/>' if akind == "tee" else "")
        )
        mx, my = 0.25 * sx + 0.5 * cx + 0.25 * ex, 0.25 * sy + 0.5 * cy + 0.25 * ey
        da = f' stroke-dasharray="{dash}"' if dash else ""
        parts.append(
            f'<g id="edge-{idx}"><path d="M {sx:.1f} {sy:.1f} Q {cx:.1f} {cy:.1f} {ex:.1f} {ey:.1f}" fill="none" stroke="{color}" stroke-width="2"{da}/>'
            f'{head}<rect x="{mx-10:.1f}" y="{my-9:.1f}" width="20" height="18" rx="4" fill="#fff" stroke="{color}" stroke-width="0.8"/>'
            f'<text x="{mx:.1f}" y="{my+4:.1f}" text-anchor="middle" font-family="{font}" font-size="11" fill="{color}">{idx}</text></g>'
        )
    for nid, n in node_map.items():
        x0, y0 = pos[nid][0] * s, py(pos[nid][1] + g["box_h"])
        grp = str(n.get("group", "")).strip()
        color = FILLS[int(hashlib.sha256(grp.encode()).hexdigest()[:2], 16) % len(FILLS)] if grp else FILLS[0]
        shape = str(n.get("shape", "rounded")).lower()
        sh = (f'<polygon points="{x0+bw/2:.1f},{y0:.1f} {x0+bw:.1f},{y0+bh/2:.1f} {x0+bw/2:.1f},{y0+bh:.1f} {x0:.1f},{y0+bh/2:.1f}" fill="{color}" stroke="{BORDER}" stroke-width="1.4"/>'
              if shape == "diamond" else f'<rect x="{x0:.1f}" y="{y0:.1f}" width="{bw:.1f}" height="{bh:.1f}" rx="{bh/2 if shape=="capsule" else (2 if shape=="box" else 12):.1f}" fill="{color}" stroke="{BORDER}" stroke-width="1.4"/>')
        ls = g["wrapped"][nid]
        ty0 = y0 + bh / 2 - (len(ls) - 1) * 8.5 + 4.5
        ts = "".join(f'<text x="{x0+bw/2:.1f}" y="{ty0+i*17:.1f}" text-anchor="middle" font-family="{font}" font-size="13" fill="{INK}">{html.escape(l)}</text>' for i, l in enumerate(ls))
        ge = f'<text x="{x0+bw/2:.1f}" y="{y0+bh+15:.1f}" text-anchor="middle" font-family="{font}" font-size="10.5" fill="{MUTED}">{html.escape(grp)}</text>' if grp else ""
        parts.append(f'<g id="node-{slugify(nid)}">{sh}{ts}{ge}</g>')
    for i, ln in enumerate(g["legend_lines"]):
        parts.append(f'<text x="64" y="{H - 16 - (len(g["legend_lines"]) - 1 - i) * 16:.1f}" font-family="{font}" font-size="11" fill="{MUTED}">{html.escape(ln)}</text>')
    parts.append("</svg>")
    out_dir.mkdir(parents=True, exist_ok=True)
    svg_text = "\n".join(parts)
    (out_dir / "figure.svg").write_text(svg_text, encoding="utf-8")
    exports = {"svg": True, "pdf": False, "png": False}
    backend = "pure-svg"
    try:
        import pymupdf  # type: ignore
        pdf_bytes = pymupdf.open(stream=svg_text.encode("utf-8"), filetype="svg").convert_to_pdf()
        (out_dir / "figure.pdf").write_bytes(pdf_bytes)
        pymupdf.open(stream=pdf_bytes, filetype="pdf")[0].get_pixmap(dpi=220, alpha=False).save(str(out_dir / "figure.png"))
        exports["pdf"] = exports["png"] = True
        backend = "pure-svg+pymupdf"
    except Exception:
        if shutil.which("rsvg-convert"):
            subprocess.run(["rsvg-convert", "-f", "pdf", "-o", str(out_dir / "figure.pdf"), str(out_dir / "figure.svg")], check=False)
            subprocess.run(["rsvg-convert", "-f", "png", "-z", "2", "-o", str(out_dir / "figure.png"), str(out_dir / "figure.svg")], check=False)
            exports["pdf"] = (out_dir / "figure.pdf").exists()
            exports["png"] = (out_dir / "figure.png").exists()
            backend = "pure-svg+rsvg-convert"
    return {"renderer": backend, "font_family": "system-svg-stack", "cjk_font_found": None, "exports": exports}


def draw(model: dict[str, Any], out_dir: Path) -> dict[str, Any]:
    node_map = validate(model)
    edges = model.get("edges", [])
    g = layout_graph(node_map, edges)
    need_cjk = _has_cjk(json.dumps(model, ensure_ascii=False))
    fallback_reason: str | None = None
    try:
        info = render_matplotlib(model, node_map, g, out_dir, need_cjk)
    except Exception as exc:
        fallback_reason = str(exc) or exc.__class__.__name__
        info = render_svg_fallback(model, node_map, g, out_dir)
        if need_cjk and fallback_reason == "no_cjk_font_for_matplotlib":
            info["cjk_font_found"] = False
    audit: dict[str, Any] = {
        "nodes": len(node_map),
        "edges": len(edges),
        "renderer": info["renderer"],
        "font_family": info.get("font_family"),
        "cjk_present": need_cjk,
        "cjk_font_found": info.get("cjk_font_found"),
        "exports": info["exports"],
        "positions": {k: list(v) for k, v in g["positions"].items()},
        "source_locators": {nid: n["source"] for nid, n in node_map.items()},
        "uncertainties": list(model.get("uncertainties", [])),
        "legend": g["legend"],
    }
    if fallback_reason:
        audit["fallback_reason"] = fallback_reason
    return audit


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("model")
    parser.add_argument("output")
    args = parser.parse_args()
    src, dst = Path(args.model), Path(args.output)
    model = json.loads(src.read_text(encoding="utf-8"))
    report = draw(model, dst)
    if src.resolve() != (dst / "figure-model.json").resolve():
        shutil.copy2(src, dst / "figure-model.json")
    report["model_sha256"] = hashlib.sha256(src.read_bytes()).hexdigest()
    (dst / "figure-audit.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"status": "rendered", "output": str(dst), "renderer": report["renderer"], "nodes": report["nodes"], "edges": report["edges"]}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
