#!/usr/bin/env python3
"""Non-blocking render, geometry/pixel audit, SVG diff, and contract verifier (v5).

Subcommands:
    env     Inspect installed Python libs, SVG rasterizers, and CJK fonts
    render  Convert SVG -> PDF/PNG and run SVG/PDF/PNG geometry & pixel checks
    diff    Compare two SVGs to verify preserved IDs and changed text/elements
    verify  Validate result.json against case.json case_id and output_contract
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import re
import shutil
import subprocess
import sys
import warnings
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True

URL_REF_RE = re.compile(r"url\(#([^)\s]+)\)")
NUM_RE = re.compile(r"[-+]?\d*\.?\d+")
STEP_RE = re.compile(r"(?:\bstep|\b步骤|\b阶段)\s*([1-9]\d?)\b", re.I)


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def _num(val: str | None) -> float | None:
    if val is None:
        return None
    m = NUM_RE.search(str(val))
    return float(m.group(0)) if m else None


def _load_pymupdf():
    try:
        import pymupdf  # type: ignore
        return pymupdf
    except Exception:
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                import fitz as pymupdf  # type: ignore
            return pymupdf
        except Exception:
            return None


def _probe_lib(name: str) -> dict[str, Any]:
    if name == "pymupdf":
        mod = _load_pymupdf()
        return {"available": mod is not None, "version": getattr(mod, "__version__", None) if mod else None}
    if importlib.util.find_spec(name) is None:
        return {"available": False, "version": None}
    try:
        mod = __import__(name)
        return {"available": True, "version": getattr(mod, "__version__", None)}
    except Exception:
        return {"available": True, "version": None}


def _find_cjk_fonts() -> list[str]:
    found: list[str] = []
    if shutil.which("fc-list"):
        try:
            out = subprocess.check_output(["fc-list", ":lang=zh", "family"], text=True, timeout=5)
            for ln in out.splitlines():
                fam = ln.split(",")[0].strip()
                if fam and fam not in found:
                    found.append(fam)
        except Exception:
            pass
    try:
        from matplotlib import font_manager  # type: ignore
        keys = ("cjk", "source han", "noto sans sc", "wqy", "wenquanyi", "yahei", "simhei", "dengxian", "pingfang", "uming", "ukai")
        for f in font_manager.fontManager.ttflist:
            if any(k in f.name.lower() for k in keys) and f.name not in found:
                found.append(f.name)
    except Exception:
        pass
    return sorted(found)


def _recommend_cjk_font(fonts: list[str]) -> str | None:
    if not fonts:
        return None
    prefs = ("noto sans cjk sc", "noto sans cjk jp", "wenquanyi micro hei", "wenquanyi zen hei", "source han sans", "microsoft yahei", "dengxian", "simhei", "ar pl uming")
    for p in prefs:
        for f in fonts:
            if p in f.lower():
                return f
    return fonts[0]


def cmd_env(_: argparse.Namespace) -> int:
    cjk = _find_cjk_fonts()
    report = {
        "command": "env",
        "python": sys.version.split()[0],
        "libs": {m: _probe_lib(m) for m in ("matplotlib", "pymupdf", "PIL", "cairosvg", "lxml", "pdfplumber")},
        "cli": {t: bool(shutil.which(t)) for t in ("pdftotext", "pdftoppm", "rsvg-convert", "inkscape", "fc-list")},
        "recommended_cjk_font": _recommend_cjk_font(cjk),
        "cjk_fonts": cjk,
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


def _est_text_width(text: str, fs: float) -> float:
    return sum((fs * 0.98 if ord(ch) > 127 else fs * 0.56) for ch in text)


def _seg_hits_box(p1: tuple[float, float], p2: tuple[float, float], box: tuple[float, float, float, float]) -> bool:
    x0, y0, x1, y1 = box
    if x1 <= x0 or y1 <= y0:
        return False
    # Fast AABB reject
    if max(p1[0], p2[0]) < x0 or min(p1[0], p2[0]) > x1 or max(p1[1], p2[1]) < y0 or min(p1[1], p2[1]) > y1:
        return False
    # Sample along segment
    dx, dy = p2[0] - p1[0], p2[1] - p1[1]
    steps = max(4, int((abs(dx) + abs(dy)) / 10.0))
    for i in range(steps + 1):
        t = i / steps
        x, y = p1[0] + dx * t, p1[1] + dy * t
        if x0 <= x <= x1 and y0 <= y <= y1:
            return True
    return False


def _extract_segments(el: ET.Element) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    tag = _local(el.tag)
    segs: list[tuple[tuple[float, float], tuple[float, float]]] = []
    if tag == "line":
        x1, y1, x2, y2 = _num(el.attrib.get("x1")), _num(el.attrib.get("y1")), _num(el.attrib.get("x2")), _num(el.attrib.get("y2"))
        if None not in (x1, y1, x2, y2):
            segs.append(((x1, y1), (x2, y2)))  # type: ignore[arg-type]
    elif tag == "polyline":
        nums = [float(n) for n in NUM_RE.findall(el.attrib.get("points", ""))]
        pts = [(nums[i], nums[i + 1]) for i in range(0, len(nums) - 1, 2)]
        for a, b in zip(pts, pts[1:]):
            segs.append((a, b))
    elif tag == "path":
        d = el.attrib.get("d", "")
        # Extract M/L/H/V orthogonal vertices for accurate collision checking
        tokens = re.findall(r"[MLHVZmlhvz]|[-+]?\d*\.?\d+", d)
        pts: list[tuple[float, float]] = []
        cx = cy = 0.0
        i = 0
        cmd = ""
        while i < len(tokens):
            tok = tokens[i]
            if tok.isalpha():
                cmd = tok
                i += 1
                continue
            try:
                if cmd in ("M", "L") and i + 1 < len(tokens):
                    cx, cy = float(tokens[i]), float(tokens[i + 1])
                    pts.append((cx, cy))
                    i += 2
                elif cmd in ("m", "l") and i + 1 < len(tokens):
                    cx += float(tokens[i])
                    cy += float(tokens[i + 1])
                    pts.append((cx, cy))
                    i += 2
                elif cmd == "H":
                    cx = float(tokens[i])
                    pts.append((cx, cy))
                    i += 1
                elif cmd == "h":
                    cx += float(tokens[i])
                    pts.append((cx, cy))
                    i += 1
                elif cmd == "V":
                    cy = float(tokens[i])
                    pts.append((cx, cy))
                    i += 1
                elif cmd == "v":
                    cy += float(tokens[i])
                    pts.append((cx, cy))
                    i += 1
                else:
                    i += 1
            except ValueError:
                i += 1
        for a, b in zip(pts, pts[1:]):
            segs.append((a, b))
    return segs


def _audit_svg(svg_path: Path, mode: str) -> tuple[dict[str, Any], list[str], list[str]]:
    issues: list[str] = []
    warnings_list: list[str] = []
    if not svg_path.is_file():
        return {"xml_valid": False}, [f"missing_svg: {svg_path}"], []
    raw = svg_path.read_text(encoding="utf-8", errors="replace")
    try:
        root = ET.fromstring(raw)
    except Exception as exc:
        return {"xml_valid": False, "error": str(exc)}, [f"invalid_svg_xml: {exc}"], []

    all_ids = {el.attrib["id"] for el in root.iter() if "id" in el.attrib}
    refs = set(URL_REF_RE.findall(raw))
    broken_refs = sorted(r for r in refs if r not in all_ids)
    if broken_refs:
        issues.append(f"broken_refs: {broken_refs[:8]}")

    rects: list[tuple[float, float, float, float, str]] = []
    text_boxes: list[tuple[float, float, float, float, str]] = []
    texts: list[str] = []

    for el in root.iter():
        tag = _local(el.tag)
        if tag == "rect":
            x, y, w, h = _num(el.attrib.get("x")) or 0.0, _num(el.attrib.get("y")) or 0.0, _num(el.attrib.get("width")), _num(el.attrib.get("height"))
            if w and h and w > 24 and h > 16 and w < 900:
                rects.append((x, y, x + w, y + h, el.attrib.get("id", "")))
        elif tag == "text":
            txt = " ".join("".join(el.itertext()).split())
            if not txt:
                continue
            texts.append(txt)
            tx, ty = _num(el.attrib.get("x")), _num(el.attrib.get("y"))
            fs = _num(el.attrib.get("font-size")) or 13.0
            if tx is not None and ty is not None:
                tw = _est_text_width(txt, fs)
                anchor = el.attrib.get("text-anchor", "start")
                x0 = tx - tw / 2 if anchor == "middle" else (tx - tw if anchor == "end" else tx)
                text_boxes.append((x0, ty - fs * 0.85, x0 + tw, ty + fs * 0.25, txt))

    # Box text overflow check
    box_overflows: list[dict[str, Any]] = []
    for tx0, ty0, tx1, ty1, txt in text_boxes:
        cx, cy = (tx0 + tx1) / 2, (ty0 + ty1) / 2
        containers = [r for r in rects if r[0] <= cx <= r[2] and r[1] <= cy <= r[3]]
        if containers:
            smallest = min(containers, key=lambda r: (r[2] - r[0]) * (r[3] - r[1]))
            if tx0 < smallest[0] - 3.0 or tx1 > smallest[2] + 3.0:
                box_overflows.append({"text": txt[:40], "box_width": round(smallest[2] - smallest[0], 1), "text_width": round(tx1 - tx0, 1)})
    if box_overflows:
        issues.append(f"box_overflows: {len(box_overflows)}")

    # Static SVG text-to-text overlap check (works even without pymupdf)
    svg_text_overlaps: list[dict[str, Any]] = []
    for i in range(len(text_boxes)):
        a = text_boxes[i]
        for j in range(i + 1, len(text_boxes)):
            b = text_boxes[j]
            ix, iy = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
            if ix > 4.0 and iy > 3.0:
                area = min(max(1.0, (a[2] - a[0]) * (a[3] - a[1])), max(1.0, (b[2] - b[0]) * (b[3] - b[1])))
                if (ix * iy) / area > 0.12:
                    svg_text_overlaps.append({"a": a[4][:32], "b": b[4][:32]})
    if svg_text_overlaps:
        issues.append(f"svg_text_overlaps: {len(svg_text_overlaps)}")

    # Edge/line vs text collision check
    line_hits: list[dict[str, Any]] = []
    for el in root.iter():
        if _local(el.tag) not in ("line", "polyline", "path"):
            continue
        if el.attrib.get("fill", "none") not in ("none", "", "transparent"):
            continue
        segs = _extract_segments(el)
        if not segs:
            continue
        eid = el.attrib.get("id", _local(el.tag))
        for p1, p2 in segs:
            for tx0, ty0, tx1, ty1, txt in text_boxes:
                if len(txt) <= 2:
                    continue
                if _seg_hits_box(p1, p2, (tx0 + 2.0, ty0 + 2.0, tx1 - 2.0, ty1 - 2.0)):
                    line_hits.append({"edge": eid, "text": txt[:40]})
                    break
    if line_hits:
        issues.append(f"line_text_hits: {len(line_hits)}")

    # Step sequence continuity check
    step_nums = sorted({int(m) for t in texts for m in STEP_RE.findall(t)})
    step_gaps = sorted(set(range(1, max(step_nums) + 1)) - set(step_nums)) if len(step_nums) >= 2 and step_nums[0] == 1 else []
    if step_gaps and mode in ("workflow", "route"):
        issues.append(f"step_gaps: missing {step_gaps}")

    has_legend = any("legend" in i.lower() for i in all_ids) or any("legend" in t.lower() or "图例" in t for t in texts)
    if not has_legend:
        warnings_list.append("no_legend_group_or_label_detected")
    if len(texts) == 0:
        issues.append("no_editable_text_elements")

    info = {
        "xml_valid": True,
        "editable_text_count": len(texts),
        "broken_refs": broken_refs[:10],
        "box_overflows": box_overflows[:10],
        "svg_text_overlaps": svg_text_overlaps[:10],
        "line_text_hits": line_hits[:10],
        "step_numbers": step_nums,
        "step_gaps": step_gaps,
        "has_legend": has_legend,
    }
    return info, issues, warnings_list


def _rasterize_svg(svg_path: Path, pdf_out: Path, png_out: Path) -> str | None:
    if shutil.which("rsvg-convert"):
        try:
            subprocess.run(["rsvg-convert", "-f", "pdf", "-o", str(pdf_out), str(svg_path)], check=True, capture_output=True, timeout=30)
            subprocess.run(["rsvg-convert", "-d", "200", "-p", "200", "-f", "png", "-o", str(png_out), str(svg_path)], check=True, capture_output=True, timeout=30)
            return "rsvg-convert"
        except Exception:
            pass
    if shutil.which("inkscape"):
        try:
            subprocess.run(["inkscape", str(svg_path), f"--export-filename={pdf_out}"], check=True, capture_output=True, timeout=45)
            subprocess.run(["inkscape", str(svg_path), "--export-dpi=200", f"--export-filename={png_out}"], check=True, capture_output=True, timeout=45)
            return "inkscape"
        except Exception:
            pass
    try:
        import cairosvg  # type: ignore
        cairosvg.svg2pdf(url=str(svg_path), write_to=str(pdf_out))
        cairosvg.svg2png(url=str(svg_path), write_to=str(png_out), scale=2.0)
        return "cairosvg"
    except Exception:
        pass
    pymupdf = _load_pymupdf()
    if pymupdf is not None:
        try:
            raw = svg_path.read_bytes()
            pdf_bytes = pymupdf.open(stream=raw, filetype="svg").convert_to_pdf()
            pdf_out.write_bytes(pdf_bytes)
            pymupdf.open(stream=pdf_bytes, filetype="pdf")[0].get_pixmap(dpi=200, alpha=False).save(str(png_out))
            return "pymupdf"
        except Exception:
            pass
    return None


def _audit_pdf(pdf_path: Path) -> dict[str, Any]:
    pymupdf = _load_pymupdf()
    if pymupdf is None:
        return {"inspected": False, "reason": "pymupdf_unavailable"}
    try:
        doc = pymupdf.open(str(pdf_path))
        overlaps, clipping = [], []
        for pidx, page in enumerate(doc, 1):
            pw, ph = float(page.rect.width), float(page.rect.height)
            boxes: list[tuple[tuple[float, float, float, float], str]] = []
            for blk in page.get_text("dict").get("blocks", []):
                if blk.get("type") != 0:
                    continue
                for ln in blk.get("lines", []):
                    txt = " ".join("".join(sp.get("text", "") for sp in ln.get("spans", [])).split())
                    lb = ln.get("bbox")
                    if len(txt) < 2 or not lb or len(lb) < 4:
                        continue
                    b = (float(lb[0]), float(lb[1]), float(lb[2]), float(lb[3]))
                    boxes.append((b, txt))
                    if b[0] < 1.0 or b[1] < 1.0 or b[2] > pw - 1.0 or b[3] > ph - 1.0:
                        clipping.append({"page": pidx, "text": txt[:40], "bbox": [round(v, 1) for v in b]})
            for i in range(len(boxes)):
                for j in range(i + 1, len(boxes)):
                    a, b = boxes[i][0], boxes[j][0]
                    ix, iy = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
                    if ix > 4.0 and iy > 2.5:
                        area = min(max(1.0, (a[2] - a[0]) * (a[3] - a[1])), max(1.0, (b[2] - b[0]) * (b[3] - b[1])))
                        if (ix * iy) / area > 0.08:
                            overlaps.append({"page": pidx, "a": boxes[i][1][:32], "b": boxes[j][1][:32]})
        doc.close()
        return {"inspected": True, "pdf_overlaps": overlaps[:10], "pdf_clipping": clipping[:10]}
    except Exception as exc:
        return {"inspected": False, "error": str(exc)}


def _audit_png(png_path: Path) -> dict[str, Any]:
    try:
        from PIL import Image, ImageStat  # type: ignore
        with Image.open(png_path) as im:
            rgb = im.convert("RGB")
            w, h = rgb.size
            std = sum(ImageStat.Stat(rgb).stddev) / 3.0
            px = rgb.load()
            ink = total = 0
            for x in range(0, w, max(1, w // 200)):
                for y in (0, h - 1):
                    r, g, b = px[x, y]
                    total += 1
                    if r < 240 or g < 240 or b < 240:
                        ink += 1
            for y in range(0, h, max(1, h // 200)):
                for x in (0, w - 1):
                    r, g, b = px[x, y]
                    total += 1
                    if r < 240 or g < 240 or b < 240:
                        ink += 1
            ratio = ink / max(1, total)
            return {"inspected": True, "width_px": w, "height_px": h, "png_blank": std < 1.5, "border_clip_ratio": round(ratio, 3), "png_clipped": ratio > 0.03}
    except Exception as exc:
        return {"inspected": False, "error": str(exc)}


def cmd_render(args: argparse.Namespace) -> int:
    svg_path = Path(args.svg)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    svg_eye, issues, warnings_list = _audit_svg(svg_path, args.mode)
    pdf_out = Path(args.pdf) if args.pdf else out_dir / f"{svg_path.stem}.pdf"
    png_out = Path(args.png) if args.png else out_dir / f"{svg_path.stem}.png"
    renderer = None
    if svg_path.is_file() and not args.pdf and not args.png:
        renderer = _rasterize_svg(svg_path, pdf_out, png_out)
        if renderer is None:
            warnings_list.append("no_svg_rasterizer_available_do_not_fabricate_pdf_or_png")

    pdf_eye = _audit_pdf(pdf_out) if pdf_out.is_file() else None
    if pdf_eye and pdf_eye.get("pdf_overlaps"):
        issues.append(f"pdf_overlaps: {len(pdf_eye['pdf_overlaps'])}")
    if pdf_eye and pdf_eye.get("pdf_clipping"):
        issues.append(f"pdf_clipping: {len(pdf_eye['pdf_clipping'])}")

    png_eye = _audit_png(png_out) if png_out.is_file() else None
    if png_eye and png_eye.get("png_blank"):
        issues.append("png_blank")
    if png_eye and png_eye.get("png_clipped"):
        issues.append(f"png_clipped: ratio={png_eye.get('border_clip_ratio')}")

    print(json.dumps({
        "command": "render",
        "renderer": renderer,
        "svg_eye": svg_eye,
        "pdf_eye": pdf_eye,
        "png_eye": png_eye,
        "warnings": warnings_list,
        "issues": issues,
        "passed": len(issues) == 0,
    }, ensure_ascii=False, indent=2))
    return 0


def cmd_diff(args: argparse.Namespace) -> int:
    b_p, a_p = Path(args.before), Path(args.after)
    if not b_p.is_file() or not a_p.is_file():
        print(json.dumps({"command": "diff", "error": "missing_before_or_after_svg"}, ensure_ascii=False, indent=2))
        return 0
    br, ar = ET.parse(b_p).getroot(), ET.parse(a_p).getroot()
    bids = {e.attrib["id"] for e in br.iter() if "id" in e.attrib}
    aids = {e.attrib["id"] for e in ar.iter() if "id" in e.attrib}
    btxt = {" ".join("".join(e.itertext()).split()) for e in br.iter() if _local(e.tag) == "text" and "".join(e.itertext()).strip()}
    atxt = {" ".join("".join(e.itertext()).split()) for e in ar.iter() if _local(e.tag) == "text" and "".join(e.itertext()).strip()}
    print(json.dumps({
        "command": "diff",
        "preserved_ids": len(bids & aids),
        "added_ids": sorted(aids - bids)[:20],
        "removed_ids": sorted(bids - aids)[:20],
        "added_texts": sorted(atxt - btxt)[:20],
        "removed_texts": sorted(btxt - atxt)[:20],
    }, ensure_ascii=False, indent=2))
    return 0


def _contract_keys(contract: Any) -> list[str]:
    if isinstance(contract, dict):
        if isinstance(contract.get("required_fields"), list):
            return [str(x) for x in contract["required_fields"]]
        if isinstance(contract.get("fields"), dict):
            return [str(k) for k in contract["fields"]]
        if isinstance(contract.get("fields"), list):
            return [str(x) for x in contract["fields"]]
        return [str(k) for k in contract if k not in ("description", "notes", "format")]
    if isinstance(contract, list):
        return [str(x) for x in contract]
    return []


def cmd_verify(args: argparse.Namespace) -> int:
    issues, warnings_list = [], []
    res_p, case_p = Path(args.result), Path(args.case)
    res_obj: dict[str, Any] = {}
    case_obj: dict[str, Any] = {}
    if res_p.is_file():
        try:
            res_obj = json.loads(res_p.read_text(encoding="utf-8"))
        except Exception as exc:
            issues.append(f"invalid_result_json: {exc}")
    else:
        issues.append(f"missing_result_json: {res_p}")
    if case_p.is_file():
        try:
            case_obj = json.loads(case_p.read_text(encoding="utf-8"))
        except Exception as exc:
            warnings_list.append(f"invalid_case_json: {exc}")
    if case_obj.get("case_id") and res_obj.get("case_id") != case_obj.get("case_id"):
        issues.append("case_id_mismatch")
    missing = [k for k in _contract_keys(case_obj.get("output_contract")) if k not in res_obj]
    if missing:
        issues.append(f"missing_contract_keys: {missing}")
    out_dir = Path(args.out_dir) if args.out_dir else res_p.parent
    files = sorted(p.name for p in out_dir.iterdir() if p.is_file()) if out_dir.is_dir() else []
    empty_files = sorted(p.name for p in out_dir.iterdir() if p.is_file() and p.stat().st_size == 0) if out_dir.is_dir() else []
    if empty_files:
        issues.append(f"empty_output_files: {empty_files}")
    print(json.dumps({
        "command": "verify",
        "missing_contract_keys": missing,
        "output_files": files,
        "empty_files": empty_files,
        "warnings": warnings_list,
        "issues": issues,
        "valid": len(issues) == 0,
    }, ensure_ascii=False, indent=2))
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description="Non-blocking SVG/PDF/PNG audit & contract verifier.")
    sub = p.add_subparsers(dest="subcmd", required=True)
    sub.add_parser("env").set_defaults(func=cmd_env)
    r = sub.add_parser("render")
    r.add_argument("--svg", required=True)
    r.add_argument("--out-dir", required=True)
    r.add_argument("--mode", default="workflow", choices=("workflow", "apparatus", "route"))
    r.add_argument("--pdf", default=None)
    r.add_argument("--png", default=None)
    r.set_defaults(func=cmd_render)
    d = sub.add_parser("diff")
    d.add_argument("--before", required=True)
    d.add_argument("--after", required=True)
    d.set_defaults(func=cmd_diff)
    v = sub.add_parser("verify")
    v.add_argument("--result", required=True)
    v.add_argument("--case", required=True)
    v.add_argument("--out-dir", default=None)
    v.set_defaults(func=cmd_verify)
    args = p.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
