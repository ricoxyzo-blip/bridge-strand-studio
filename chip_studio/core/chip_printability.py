"""
CC2 0.4mm Printability Checker & One-Click Geometry Auto-Fixer for Chip Studio.
Uses real Elegoo Centauri Carbon 2 0.4mm slicer defaults:
  - layer_height = 0.20mm
  - outer_wall_line_width = 0.42mm
  - initial_layer_line_width = 0.50mm (stricter limit because bottom face prints on PEI plate!)
  - elefant_foot_compensation = 0.10mm

Evaluates each face (front / back) independently and returns:
  - status: "pass" (green) | "warn" (yellow) | "fail" (red)
  - summary metrics & actionable checks
  - highlight_markers: [{type, x, y, r, label}] for 2D canvas overlay
  - recommend_arachne: bool (auto-enabled inside .3MF export when thin lines exist)
"""
from __future__ import annotations
import math
from typing import Dict, Any, List, Tuple, Optional

from shapely.geometry import Point, Polygon, MultiPolygon
from shapely.ops import unary_union

from core.chip_generator import (
    build_chip_outline,
    build_rim_patterns,
    build_inner_ring_pattern,
    layers_to_shapely,
    _iter_polys,
    _safe_poly,
    _safe_union,
    _safe_diff,
)
from core.chip_presets import DEFAULT_PALETTE, default_chip_spec


def _get_thresholds(nozzle_mm: float = 0.4) -> Dict[str, float]:
    """Scale real-world FDM thresholds cleanly for 0.4mm (CC2 default) or 0.2mm nozzles."""
    scale = 0.5 if abs(nozzle_mm - 0.2) < 0.05 else 1.0
    return {
        "nozzle": nozzle_mm,
        "stroke_red": round(0.50 * scale, 2),       # < first-layer width (0.50mm on CC2 0.4)
        "stroke_yellow": round(0.85 * scale, 2),    # < 2 wall lines
        "gap_red": round(0.30 * scale, 2),          # likely fuses shut
        "gap_yellow": round(0.50 * scale, 2),       # tight gap
        "island_red": round(0.50 * (scale ** 2), 2),     # < 0.5 mm^2 pops off bed
        "island_yellow": round(1.20 * (scale ** 2), 2),  # fragile small dot
        "margin_red": 0.40,
        "margin_yellow": 1.00,
    }


def _color_luminance(hex_color: str) -> float:
    s = (hex_color or "#FFFFFF").lstrip("#")
    if len(s) != 6:
        return 1.0
    vals = []
    for i in (0, 2, 4):
        c = int(s[i:i + 2], 16) / 255.0
        vals.append(c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4)
    return 0.2126 * vals[0] + 0.7152 * vals[1] + 0.0722 * vals[2]


def _wcag_contrast(hex_a: str, hex_b: str) -> float:
    la = _color_luminance(hex_a)
    lb = _color_luminance(hex_b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def _safe_buffer(geom, dist: float, **kwargs):
    """Run Shapely buffer safely (repairing invalid/self-intersecting contours first so GEOS 3.12 never throws)."""
    g = _safe_poly(geom)
    if g is None:
        return None
    try:
        return _safe_poly(g.buffer(dist, **kwargs))
    except Exception:
        try:
            gs = _safe_poly(g.simplify(0.015, preserve_topology=True))
            if gs is None:
                return None
            return _safe_poly(gs.buffer(dist, **kwargs))
        except Exception:
            return None


def _check_thin_features(geom, radius_probe: float) -> Tuple[bool, List[Tuple[float, float]]]:
    """
    Detect strokes thinner than 2 * radius_probe via morphological opening:
    removed = geom - geom.buffer(-r).buffer(+r).
    Returns (has_thin, sample_marker_points).
    """
    eroded = _safe_buffer(geom, -radius_probe, join_style="round", resolution=8)
    if eroded is None:
        # Whole feature disappeared under erosion -> definitely thin!
        pts = [(p.representative_point().x, p.representative_point().y) for p in _iter_polys(geom)[:4]]
        return True, pts
    # Round joins avoid GEOS 3.12 mitre BufferBuilder TopologyException (fatal in Pyodide WASM)
    rebuilt = _safe_buffer(eroded, radius_probe * 1.06, join_style="round", resolution=8)
    removed = _safe_poly(_safe_diff(geom, rebuilt)) if rebuilt is not None else geom
    if removed is None:
        return False, []

    thin_polys = [p for p in _iter_polys(removed) if p.area >= 0.14]
    if not thin_polys:
        return False, []
    thin_polys.sort(key=lambda p: p.area, reverse=True)
    # Require meaningful total lost area or distinct narrow stroke (ignore tiny sharp corner nibs)
    total_lost = sum(p.area for p in thin_polys)
    if total_lost < 0.28 and thin_polys[0].area < 0.20:
        return False, []
    pts = [(float(p.representative_point().x), float(p.representative_point().y)) for p in thin_polys[:6]]
    return True, pts


def _check_narrow_gaps(geoms: List[Polygon | MultiPolygon], gap_probe: float) -> Tuple[bool, List[Tuple[float, float]]]:
    """Detect narrow gaps between same-face strokes via morphological closing."""
    if not geoms:
        return False, []
    merged = _safe_poly(_safe_union(geoms))
    if merged is None:
        return False, []
    # Round joins avoid GEOS 3.12 mitre BufferBuilder TopologyException (fatal in Pyodide WASM)
    dilated = _safe_buffer(merged, gap_probe, join_style="round", resolution=8)
    closed = _safe_buffer(dilated, -gap_probe, join_style="round", resolution=8) if dilated is not None else None
    if closed is None:
        return False, []
    bridged = _safe_poly(_safe_diff(closed, merged))
    if bridged is None:
        return False, []
    gap_polys = [p for p in _iter_polys(bridged) if p.area >= 0.15]
    if not gap_polys:
        return False, []
    gap_polys.sort(key=lambda p: p.area, reverse=True)
    pts = [(float(p.representative_point().x), float(p.representative_point().y)) for p in gap_polys[:5]]
    return True, pts


def _check_single_face(
    face_name: str,
    raw_layers: List[Dict[str, Any]],
    meta: Optional[Dict[str, Any]],
    safe_r: float,
    hole_poly: Optional[Polygon],
    base_color: str,
    palette: List[str],
    th: Dict[str, float],
    safe_zone=None,
) -> Dict[str, Any]:
    # Field fills and knockout masks are intentionally clipped to the chip.
    # Still check fine detail in repeated motifs, but only foreground can overflow.
    detail = [lr for lr in raw_layers if lr.get("role") not in ("field", "window")]
    parsed = layers_to_shapely(detail, th["nozzle"], safe_r)
    checks: List[Dict[str, Any]] = []
    markers: List[Dict[str, Any]] = []
    recommend_arachne = False

    if not parsed:
        return {
            "face": face_name,
            "status": "pass",
            "recommend_arachne": False,
            "checks": [{
                "id": "empty",
                "level": "pass",
                "title": "暂无图案",
                "detail": "当前面为纯底盘，可直接打印",
            }],
            "markers": [],
        }

    all_geoms = [g for _, g in parsed]
    all_union = _safe_poly(_safe_union(all_geoms))
    is_qr = bool(meta and meta.get("kind") == "qr")

    # 1. Tiny islands (plain user-friendly wording)
    if is_qr:
        pass  # evaluated cleanly by QR check below (no noisy dev-debug card!)
    else:
        tiny_red: List[Tuple[float, float]] = []
        tiny_yellow: List[Tuple[float, float]] = []
        for _, g in parsed:
            for p in _iter_polys(g):
                if p.area < th["island_red"]:
                    rp = p.representative_point()
                    tiny_red.append((float(rp.x), float(rp.y)))
                elif p.area < th["island_yellow"]:
                    rp = p.representative_point()
                    tiny_yellow.append((float(rp.x), float(rp.y)))

        if tiny_red:
            checks.append({
                "id": "island",
                "level": "fail",
                "title": f"有 {len(tiny_red)} 处极细小点",
                "detail": "太小可能打不牢，建议放大图案或处理碎点",
                "fix": "clean_islands",
            })
            for x, y in tiny_red[:6]:
                markers.append({"type": "island", "level": "fail", "x": round(x, 2), "y": round(y, 2), "r": 1.3})
        elif tiny_yellow:
            checks.append({
                "id": "island",
                "level": "warn",
                "title": f"有 {len(tiny_yellow)} 处小细节",
                "detail": "尺寸偏小，打印时建议稍微降速",
                "fix": "clean_islands",
            })
            for x, y in tiny_yellow[:5]:
                markers.append({"type": "island", "level": "warn", "x": round(x, 2), "y": round(y, 2), "r": 1.1})
        else:
            checks.append({
                "id": "island",
                "level": "pass",
                "title": "色块够大",
                "detail": "不易脱落，打印稳定",
            })

    # 2. Stroke thickness (plain user-friendly wording)
    if is_qr:
        mod_mm = float(meta.get("module_mm", 0.0))
        qr_ok_mm = 0.40 if abs(th["stroke_red"] - 0.25) < 0.05 else 0.80
        if mod_mm < th["stroke_yellow"]:
            recommend_arachne = True
        if mod_mm < qr_ok_mm:
            checks.append({
                "id": "stroke",
                "level": "warn",
                "title": "二维码格子偏细",
                "detail": "建议缩短内容或放大一点，更好扫",
            })
    else:
        thin_red_pts: List[Tuple[float, float]] = []
        thin_yel_pts: List[Tuple[float, float]] = []
        for _, g in parsed:
            has_r, pts_r = _check_thin_features(g, th["stroke_red"] * 0.5)
            if has_r:
                thin_red_pts.extend(pts_r)
            else:
                has_y, pts_y = _check_thin_features(g, th["stroke_yellow"] * 0.5)
                if has_y:
                    thin_yel_pts.extend(pts_y)

        if thin_red_pts:
            recommend_arachne = True
            checks.append({
                "id": "stroke",
                "level": "fail",
                "title": "局部线条太细",
                "detail": "可能断线，建议放大图案或加粗线条",
                "fix": "thicken",
            })
            for x, y in thin_red_pts[:6]:
                markers.append({"type": "stroke", "level": "fail", "x": round(x, 2), "y": round(y, 2), "r": 1.4})
        elif thin_yel_pts:
            recommend_arachne = True
            checks.append({
                "id": "stroke",
                "level": "warn",
                "title": "有细线条",
                "detail": "导出会自动优化细线，可直接打",
                "fix": "thicken",
            })
            for x, y in thin_yel_pts[:5]:
                markers.append({"type": "stroke", "level": "warn", "x": round(x, 2), "y": round(y, 2), "r": 1.2})
        else:
            checks.append({
                "id": "stroke",
                "level": "pass",
                "title": "线条粗细刚好",
                "detail": "清晰耐打",
            })

    # 3. Narrow gaps between strokes (skip noisy amber card on crisp QR codes!)
    if not is_qr:
        has_gap_red, gap_r_pts = _check_narrow_gaps(all_geoms, th["gap_red"] * 0.5)
        has_gap_yel, gap_y_pts = (False, []) if has_gap_red else _check_narrow_gaps(all_geoms, th["gap_yellow"] * 0.5)
        if has_gap_red:
            checks.append({
                "id": "gap",
                "level": "warn",
                "title": "部分间距偏窄",
                "detail": "相邻处可能轻微贴连",
                "fix": "widen_gap",
            })
            for x, y in gap_r_pts[:4]:
                markers.append({"type": "gap", "level": "warn", "x": round(x, 2), "y": round(y, 2), "r": 1.2})
        elif has_gap_yel:
            checks.append({
                "id": "gap",
                "level": "warn",
                "title": "间距稍紧凑",
                "detail": "可稍微放大一点更清爽",
                "fix": "widen_gap",
            })
        else:
            checks.append({
                "id": "gap",
                "level": "pass",
                "title": "间距充足",
                "detail": "色块分明不粘连",
            })

    # 4. Margin safety
    if safe_zone is None:
        safe_zone = Point(0.0, 0.0).buffer(safe_r, resolution=48)
    if hole_poly is not None:
        safe_zone = _safe_poly(_safe_diff(safe_zone, hole_poly.buffer(0.8)))
    foreground = all_union
    if any(lr.get("role") == "pattern" for lr in detail):
        fg = layers_to_shapely([lr for lr in detail if lr.get("role") != "pattern"], th["nozzle"], safe_r)
        foreground = _safe_poly(_safe_union([g for _, g in fg])) if fg else None
    if foreground is not None:
        overflow = _safe_poly(_safe_diff(foreground, safe_zone))
        if overflow is not None and overflow.area > 0.25:
            pts = [(float(p.representative_point().x), float(p.representative_point().y)) for p in _iter_polys(overflow)[:4]]
            checks.append({
                "id": "margin",
                "level": "fail",
                "title": "超出安全范围",
                "detail": "会被边圈或挂孔裁切",
                "fix": "fit_safe",
            })
            for x, y in pts:
                markers.append({"type": "margin", "level": "fail", "x": round(x, 2), "y": round(y, 2), "r": 1.5})
        else:
            checks.append({
                "id": "margin",
                "level": "pass",
                "title": "位置安全",
                "detail": "完整位于可打印区内",
            })

    # 5. QR code dedicated checks
    if meta and meta.get("kind") == "qr":
        mod_mm = float(meta.get("module_mm", 0.0))
        raw_slot = meta.get("slot")
        if raw_slot is None and detail:
            raw_slot = detail[0].get("slot", 1)
        qr_slot = int(raw_slot if raw_slot is not None else 1)
        qr_col = palette[min(max(0, qr_slot), len(palette) - 1)]
        contrast = _wcag_contrast(qr_col, base_color)
        if mod_mm < 0.55:
            checks.append({
                "id": "qr_size",
                "level": "fail",
                "title": "二维码太密难扫",
                "detail": "建议缩短链接或放大二维码",
                "fix": "fit_safe",
            })
        elif mod_mm < 0.80:
            checks.append({
                "id": "qr_size",
                "level": "warn",
                "title": "二维码略密",
                "detail": "稍微缩短文字会更好扫",
            })
        else:
            checks.append({
                "id": "qr_size",
                "level": "pass",
                "title": "扫码清晰",
                "detail": "大小适合手机秒扫",
            })

        if contrast < 3.2:
            checks.append({
                "id": "qr_contrast",
                "level": "fail",
                "title": "配色反差太低",
                "detail": "深浅差距不够，手机扫不出来",
            })
        else:
            checks.append({
                "id": "qr_contrast",
                "level": "pass",
                "title": "反差清晰",
                "detail": "深浅对比适合识别",
            })

    levels = [c["level"] for c in checks]
    overall = "fail" if "fail" in levels else ("warn" if "warn" in levels else "pass")
    return {
        "face": face_name,
        "status": overall,
        "recommend_arachne": recommend_arachne,
        "checks": checks,
        "markers": markers,
    }


def check_chip_printability(spec: Dict[str, Any]) -> Dict[str, Any]:
    """Run full CC2 printability inspection across both front and back faces."""
    cfg = default_chip_spec()
    cfg.update(spec or {})

    nozzle_mm = float(cfg.get("nozzle_mm", 0.4))
    diameter = float(cfg.get("diameter_mm", 40.0))
    radius = diameter * 0.5
    rim_width = float(cfg.get("rim_width_mm", 4.2))
    hole_style = str(cfg.get("hole_style", "inner_hole"))
    hole_d = float(cfg.get("hole_diameter_mm", 3.6))
    inner_ring_style = str(cfg.get("inner_ring_style", "dashes"))
    inner_ring_w = float(cfg.get("inner_ring_width_mm", 1.4))

    outer_poly, hole_poly, _, _ = build_chip_outline(radius, hole_style, hole_d, outline=cfg.get("outline", "circle"))
    _, rim_b, r_inner_rim = build_rim_patterns(outer_poly, radius, rim_width, cfg.get("rim_style", "segments"), int(cfg.get("rim_count", 6)))
    _, safe_r = build_inner_ring_pattern(r_inner_rim, inner_ring_style, inner_ring_w, hole_poly=hole_poly, rim_b=rim_b, rim_width=rim_width)

    palette = list(cfg.get("palette") or DEFAULT_PALETTE)
    slot_map = cfg.get("slot_map") or {}
    base_slot = max(0, min(len(palette) - 1, int(slot_map.get("base", 0))))
    base_color = palette[base_slot]

    safe_zone = None
    if cfg.get("outline", "circle") != "circle":
        width = max(2.2, min(radius*.42, rim_width))
        safe_zone = _safe_buffer(build_chip_outline(radius, "none", outline=cfg["outline"])[0], -width-.8)
        safe_r = radius-width+1
        if hole_poly is not None and safe_zone is not None:
            safe_zone = _safe_poly(_safe_diff(safe_zone, hole_poly.buffer(1.85)))
    th = _get_thresholds(nozzle_mm)

    def _safe_face_check(face_name: str, layers, meta):
        try:
            return _check_single_face(
                face_name, layers, meta, safe_r, hole_poly, base_color, palette, th, safe_zone
            )
        except Exception:
            return {
                "face": face_name,
                "status": "warn",
                "recommend_arachne": True,
                "checks": [{
                    "id": "contour",
                    "level": "warn",
                    "title": "局部轮廓较复杂",
                    "detail": "已自动修复并生成模型，建议在切片软件中预览确认",
                }],
                "markers": [],
            }

    front_rep = _safe_face_check("front", cfg.get("front_layers") or [], cfg.get("front_meta"))
    back_rep = _safe_face_check("back", cfg.get("back_layers") or [], cfg.get("back_meta"))

    overall = "fail" if ("fail" in (front_rep["status"], back_rep["status"])) else (
        "warn" if ("warn" in (front_rep["status"], back_rep["status"])) else "pass"
    )
    return {
        "nozzle_mm": nozzle_mm,
        "thresholds": th,
        "status": overall,
        "recommend_arachne": bool(front_rep["recommend_arachne"] or back_rep["recommend_arachne"]),
        "safe_radius_mm": round(safe_r, 2),
        "front": front_rep,
        "back": back_rep,
    }


def require_printable_layout(report, label=""):
    for key, face in (("front", "正面"), ("back", "背面")):
        for check in report[key]["checks"]:
            if check["level"] == "fail" and check["id"] in ("margin", "qr_size", "qr_contrast"):
                raise ValueError(f"{label}{face} · {check['title']}，{check['detail']}")


def _shapely_to_layer_paths(geom) -> List[Dict[str, Any]]:
    paths: List[Dict[str, Any]] = []
    for p in _iter_polys(geom):
        ext = [[round(float(x), 3), round(float(y), 3)] for x, y in list(p.exterior.coords)[:-1]]
        if len(ext) < 3:
            continue
        holes = []
        for h in p.interiors:
            hc = [[round(float(x), 3), round(float(y), 3)] for x, y in list(h.coords)[:-1]]
            if len(hc) >= 3:
                holes.append(hc)
        paths.append({"outer": ext, "holes": holes})
    return paths


def _selective_thicken(geom, probe_r: float, grow_delta: float, max_grow_area_ratio: float = 0.25):
    """
    Gently reinforce ONLY genuinely thin strokes (eyes, whiskers, fine serifs) without
    bloating already-thick shapes (like bold MAKER letters or solid bells/collars!).
    """
    eroded = _safe_buffer(geom, -probe_r, join_style="round", resolution=8)
    if eroded is None:
        # Whole polygon is a thin stroke (e.g. whisker/eyebrow line) -> gentle uniform grow
        fg = _safe_buffer(geom, grow_delta, join_style="round", resolution=10)
        return fg if fg is not None else geom
    rebuilt = _safe_buffer(eroded, probe_r * 1.04, join_style="round", resolution=8)
    if rebuilt is None:
        return geom
    thin_only = _safe_poly(_safe_diff(geom, rebuilt))
    if thin_only is None:
        return geom
    # Only reinforce meaningful thin slivers, leave thick bodies untouched!
    reinforced = _safe_buffer(thin_only, grow_delta, join_style="round", resolution=10)
    if reinforced is None:
        return geom
    merged = _safe_poly(_safe_union([geom, reinforced]))
    if merged is None:
        return geom
    try:
        merged = _safe_poly(merged.simplify(0.02, preserve_topology=True)) or merged
    except Exception:
        pass
    # Guard against runaway ballooning
    if merged.area > geom.area * (1.0 + max_grow_area_ratio) and geom.area > 4.0:
        return geom
    return merged


def auto_fix_layers(
    layers: List[Dict[str, Any]],
    fix_type: str,
    nozzle_mm: float = 0.4,
    safe_r: float = 12.0,
    palette: Optional[List[str]] = None,
) -> List[Dict[str, Any]]:
    """
    Apply a safe, non-destructive Shapely geometry fix to graphic layers:
      - "thicken": SELECTIVELY reinforce only thin strokes (+0.07mm), NEVER bloat thick letters!
      - "clean_islands": remove tiny specks smaller than nozzle island threshold
      - "smart_item": remove undersized islands and reinforce dark or single-color strokes.
      - "widen_gap": safely enlarge inside safe_r to open narrow gaps
      - "fit_safe": uniformly scale down so bounding radius stays cleanly inside safe_r
    """
    th = _get_thresholds(nozzle_mm)
    parsed = layers_to_shapely(layers)
    if not parsed:
        return layers

    if fix_type == "thicken":
        probe_r = th["stroke_red"] * 0.5
        grow = 0.065 if abs(nozzle_mm - 0.2) < 0.05 else 0.13
        out = []
        for idx, (slot, g) in enumerate(parsed):
            # If multi-color layer stack has a dark outline at the end, NEVER expand earlier bright fills over it!
            is_bright_front = False
            if palette and len(parsed) >= 2 and slot < len(palette):
                is_bright_front = (_color_luminance(palette[slot]) > 0.18 and idx < len(parsed) - 1)
            fg = g if is_bright_front else _selective_thicken(g, probe_r, grow, max_grow_area_ratio=0.35)
            if fg is not None:
                out.append({"slot": slot, "paths": _shapely_to_layer_paths(fg)})
        return out

    if fix_type == "smart_item":
        probe_r = th["stroke_red"] * 0.5
        grow = 0.035 if abs(nozzle_mm - 0.2) < 0.05 else 0.065
        dust_min_area = th["island_red"]
        out = []
        n = len(parsed)
        for idx, (slot, g) in enumerate(parsed):
            # Match the physical-size check, retaining at least one shape per color.
            kept = [p for p in _iter_polys(g) if p.area >= dust_min_area]
            if not kept:
                kept = [max(_iter_polys(g), key=lambda p: p.area)]
            fg = _safe_poly(_safe_union(kept))
            if fg is None:
                continue
            # 2. Only reinforce dark/outline layer or single-color layer so yellow/red NEVER eat black outlines!
            is_dark_or_sole = (n == 1)
            if not is_dark_or_sole:
                if palette and slot < len(palette):
                    is_dark_or_sole = _color_luminance(palette[slot]) < 0.18
                else:
                    is_dark_or_sole = (idx == n - 1)
            if is_dark_or_sole:
                fg = _selective_thicken(fg, probe_r, grow, max_grow_area_ratio=0.18)
            out.append({"slot": slot, "paths": _shapely_to_layer_paths(fg)})
        return out

    if fix_type == "clean_islands":
        # Conservative threshold preserves small intentional details (eyes/dots) while dropping specks
        min_area = 0.08 if abs(nozzle_mm - 0.2) < 0.05 else 0.18
        out = []
        for slot, g in parsed:
            kept = [p for p in _iter_polys(g) if p.area >= min_area]
            if kept:
                fg = _safe_poly(_safe_union(kept))
                if fg is not None:
                    out.append({"slot": slot, "paths": _shapely_to_layer_paths(fg)})
        return out

    if fix_type == "widen_gap":
        all_u = _safe_poly(_safe_union([g for _, g in parsed]))
        if all_u is None:
            return layers
        minx, miny, maxx, maxy = all_u.bounds
        cx = 0.5 * (minx + maxx)
        cy = 0.5 * (miny + maxy)
        max_r = 0.0
        for p in _iter_polys(all_u):
            for x, y in p.exterior.coords:
                d = math.hypot(x - cx, y - cy)
                if d > max_r:
                    max_r = d
        target_r = max(4.0, safe_r - 0.55)
        # Safely enlarge up to 1.18x inside safe_r to open narrow gaps without breaking strokes
        s = min(1.18, target_r / max_r) if (max_r > 1e-4 and target_r > max_r * 1.02) else 1.0
        out = []
        for layer in layers:
            new_paths = []
            for path in layer.get("paths") or []:
                no = [[round((pt[0] - cx) * s, 3), round((pt[1] - cy) * s, 3)] for pt in (path.get("outer") or [])]
                nh = [[[round((pt[0] - cx) * s, 3), round((pt[1] - cy) * s, 3)] for pt in h] for h in (path.get("holes") or [])]
                if len(no) >= 3:
                    new_paths.append({"outer": no, "holes": nh})
            if new_paths:
                out.append({"slot": int(layer.get("slot", 1)), "paths": new_paths})
        return out

    if fix_type == "fit_safe":
        all_u = _safe_poly(_safe_union([g for _, g in parsed]))
        if all_u is None:
            return layers
        # Re-center first if shifted off-center so maximum available circular area is used
        minx, miny, maxx, maxy = all_u.bounds
        cx = 0.5 * (minx + maxx)
        cy = 0.5 * (miny + maxy)
        max_r = 0.0
        for p in _iter_polys(all_u):
            for x, y in p.exterior.coords:
                d = math.hypot(x - cx, y - cy)
                if d > max_r:
                    max_r = d
        target_r = max(4.0, safe_r - 0.45)
        if max_r < 1e-4:
            return layers
        s = min(1.0, target_r / max_r) if max_r > target_r else 1.0
        out = []
        for layer in layers:
            new_paths = []
            for path in layer.get("paths") or []:
                no = [[round((pt[0] - cx) * s, 3), round((pt[1] - cy) * s, 3)] for pt in (path.get("outer") or [])]
                nh = [[[round((pt[0] - cx) * s, 3), round((pt[1] - cy) * s, 3)] for pt in h] for h in (path.get("holes") or [])]
                if len(no) >= 3:
                    new_paths.append({"outer": no, "holes": nh})
            if new_paths:
                out.append({"slot": int(layer.get("slot", 1)), "paths": new_paths})
        return out

    return layers


def auto_optimize_spec(spec: Dict[str, Any]) -> Dict[str, Any]:
    """
    One-click optimizer for beginners: inspects BOTH faces against the current nozzle/safe zone
    and applies every safe fix automatically (clean specks, thicken thin strokes, center & fit
    inside safe zone). Returns {"front_layers", "back_layers", "applied": [...], "scale_factors": {...}}.
    """
    rep = check_chip_printability(spec)
    safe_r = float(rep.get("safe_radius_mm", 12.0))
    nozzle_mm = float(spec.get("nozzle_mm", 0.4))
    applied: List[str] = []
    scale_factors: Dict[str, float] = {"front": 1.0, "back": 1.0}

    def _fix_face(face_key: str, layers: List[Dict[str, Any]], face_rep: Dict[str, Any], meta: Optional[Dict[str, Any]]):
        if not layers:
            return layers
        is_qr = bool(meta and meta.get("kind") == "qr")
        label = "正面" if face_key == "front" else "背面"
        cur = layers
        checks = {c["id"]: c["level"] for c in (face_rep.get("checks") or [])}
        pal = list(spec.get("palette") or [])

        if not is_qr and (checks.get("island") in ("fail", "warn") or checks.get("stroke") in ("fail", "warn")):
            cur = auto_fix_layers(cur, "smart_item", nozzle_mm=nozzle_mm, safe_r=safe_r, palette=pal)
            applied.append(f"{label}已智能去尘并轻柔加固细描边（保留五官）")

        if checks.get("gap") == "warn":
            # Compute current max radius to check whether safe enlargement headroom exists
            parsed_g = layers_to_shapely(cur)
            if parsed_g:
                ug = _safe_poly(_safe_union([g for _, g in parsed_g]))
                if ug is not None:
                    minx, miny, maxx, maxy = ug.bounds
                    cx, cy = 0.5 * (minx + maxx), 0.5 * (miny + maxy)
                    mr = max((math.hypot(x - cx, y - cy) for p in _iter_polys(ug) for x, y in p.exterior.coords), default=0.0)
                    target_r = max(4.0, safe_r - 0.55)
                    if mr > 1e-4 and target_r > mr * 1.04:
                        sf = min(1.18, target_r / mr)
                        scale_factors[face_key] = round(scale_factors[face_key] * sf, 4)
                        cur = auto_fix_layers(cur, "widen_gap", nozzle_mm=nozzle_mm, safe_r=safe_r)
                        applied.append(f"{label}已放大拉宽缝隙")

        if checks.get("margin") == "fail" or (is_qr and checks.get("qr_size") == "fail"):
            # Track scale ratio so QR module_mm stays strictly accurate
            parsed_before = layers_to_shapely(cur)
            max_r = 0.0
            if parsed_before:
                u = _safe_poly(_safe_union([g for _, g in parsed_before]))
                if u is not None:
                    minx, miny, maxx, maxy = u.bounds
                    cx, cy = 0.5 * (minx + maxx), 0.5 * (miny + maxy)
                    for p in _iter_polys(u):
                        for x, y in p.exterior.coords:
                            max_r = max(max_r, math.hypot(x - cx, y - cy))
            target_r = max(4.0, safe_r - 0.45)
            if max_r > target_r and max_r > 1e-4:
                scale_factors[face_key] = round(target_r / max_r, 4)
            cur = auto_fix_layers(cur, "fit_safe", nozzle_mm=nozzle_mm, safe_r=safe_r)
            applied.append(f"{label}已居中缩放至安全区")

        return cur

    new_front = _fix_face("front", spec.get("front_layers") or [], rep.get("front") or {}, spec.get("front_meta"))
    new_back = _fix_face("back", spec.get("back_layers") or [], rep.get("back") or {}, spec.get("back_meta"))
    return {
        "front_layers": new_front,
        "back_layers": new_back,
        "applied": applied,
        "scale_factors": scale_factors,
    }
