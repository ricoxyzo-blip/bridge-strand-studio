"""
Crisp TrueType / OpenType Vector Text Engine for Chip Studio (Server-side).
Uses matplotlib.textpath.TextPath (true Bezier outlines -> exact Shapely polygons)
instead of blurry raster-traced Canvas bitmaps!

Every corner, curve, and crossbar of Latin / CJK / numeric glyphs is razor-sharp CAD vector geometry.
"""
from __future__ import annotations
import math
import os
from typing import Dict, Any, List, Tuple, Optional

import numpy as np
from matplotlib.font_manager import FontProperties
from matplotlib.path import Path as MplPath
from matplotlib.textpath import TextPath
from shapely.geometry import Polygon, MultiPolygon, LineString
from shapely.ops import unary_union
from shapely import affinity
from shapely.validation import make_valid

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUNDLED_FONTS_DIR = os.path.join(ROOT_DIR, "fonts")

# 6 free/open-source fonts bundled inside chip_studio/fonts/ (see fonts/LICENSE.md)
# Zero Windows proprietary font redistribution!
FONT_PRESETS: List[Dict[str, str]] = [
    {"id": "harmony", "name": "鸿蒙粗黑", "desc": "中英文通用 · 默认", "file": "HarmonyOS_Sans_SC_Bold.ttf", "fallback": "Alibaba-PuHuiTi-Regular.otf", "css": "'ChipHarmony', sans-serif", "sample": "创客 100"},
    {"id": "puhuiti", "name": "普惠体", "desc": "清爽现代 · 中文", "file": "Alibaba-PuHuiTi-Regular.otf", "fallback": "HarmonyOS_Sans_SC_Bold.ttf", "css": "'ChipPuHuiTi', sans-serif", "sample": "纪念币"},
    {"id": "narrow", "name": "紧缩数字", "desc": "筹码分值首选", "file": "LiberationSansNarrow-Bold.ttf", "fallback": "HarmonyOS_Sans_SC_Bold.ttf", "css": "'ChipNarrow', sans-serif", "sample": "100 / 500"},
    {"id": "serif", "name": "复古衬线", "desc": "典雅纪念感", "file": "LiberationSerif-Bold.ttf", "fallback": "HarmonyOS_Sans_SC_Bold.ttf", "css": "'ChipSerif', serif", "sample": "CLASSIC"},
    {"id": "sans", "name": "利落无衬", "desc": "小字清晰好打", "file": "LiberationSans-Bold.ttf", "fallback": "HarmonyOS_Sans_SC_Bold.ttf", "css": "'ChipSans', sans-serif", "sample": "MAKER"},
    {"id": "mono", "name": "创客等宽", "desc": "科技编号风格", "file": "DejaVuSansMono-Bold.ttf", "fallback": "HarmonyOS_Sans_SC_Bold.ttf", "css": "'ChipMono', monospace", "sample": "NO.026"},
]

_FONT_ALIASES = {
    "yahei": "harmony",
    "simhei": "harmony",
    "impact": "narrow",
    "georgia": "serif",
    "tahoma": "sans",
    "consolas": "mono",
}


def _resolve_font_path(font_id: str) -> str:
    fid = _FONT_ALIASES.get(font_id, font_id)
    chosen = next((f for f in FONT_PRESETS if f["id"] == fid), FONT_PRESETS[0])
    for candidate in (chosen["file"], chosen["fallback"], "HarmonyOS_Sans_SC_Bold.ttf", "LiberationSans-Bold.ttf"):
        p = os.path.join(BUNDLED_FONTS_DIR, candidate)
        if os.path.exists(p):
            return p
    return ""


def _has_cjk(text: str) -> bool:
    return any("\u4e00" <= ch <= "\u9fff" or "\u3000" <= ch <= "\u303f" for ch in text)


def _sample_mpl_path_to_rings(mpath: MplPath, curve_steps: int = 10) -> List[List[Tuple[float, float]]]:
    """Flatten a matplotlib Bezier Path into crisp closed polyline rings."""
    rings: List[List[Tuple[float, float]]] = []
    cur: List[Tuple[float, float]] = []
    verts = mpath.vertices
    codes = mpath.codes
    if codes is None or len(verts) == 0:
        return rings

    i = 0
    n = len(codes)
    while i < n:
        c = codes[i]
        if c == MplPath.MOVETO:
            if len(cur) >= 3:
                rings.append(cur)
            cur = [(float(verts[i][0]), float(verts[i][1]))]
            i += 1
        elif c == MplPath.LINETO:
            cur.append((float(verts[i][0]), float(verts[i][1])))
            i += 1
        elif c == MplPath.CURVE3:
            p0 = cur[-1] if cur else (float(verts[i][0]), float(verts[i][1]))
            p1 = (float(verts[i][0]), float(verts[i][1]))
            p2 = (float(verts[i + 1][0]), float(verts[i + 1][1]))
            for s in range(1, curve_steps + 1):
                t = s / curve_steps
                u = 1.0 - t
                x = u * u * p0[0] + 2 * u * t * p1[0] + t * t * p2[0]
                y = u * u * p0[1] + 2 * u * t * p1[1] + t * t * p2[1]
                cur.append((x, y))
            i += 2
        elif c == MplPath.CURVE4:
            p0 = cur[-1] if cur else (float(verts[i][0]), float(verts[i][1]))
            p1 = (float(verts[i][0]), float(verts[i][1]))
            p2 = (float(verts[i + 1][0]), float(verts[i + 1][1]))
            p3 = (float(verts[i + 2][0]), float(verts[i + 2][1]))
            for s in range(1, curve_steps + 1):
                t = s / curve_steps
                u = 1.0 - t
                x = (u ** 3) * p0[0] + 3 * (u ** 2) * t * p1[0] + 3 * u * (t ** 2) * p2[0] + (t ** 3) * p3[0]
                y = (u ** 3) * p0[1] + 3 * (u ** 2) * t * p1[1] + 3 * u * (t ** 2) * p2[1] + (t ** 3) * p3[1]
                cur.append((x, y))
            i += 3
        elif c == MplPath.CLOSEPOLY:
            if len(cur) >= 3:
                rings.append(cur)
            cur = []
            i += 1
        else:
            i += 1
    if len(cur) >= 3:
        rings.append(cur)
    return rings


def _rings_to_shapely(rings: List[List[Tuple[float, float]]]) -> Optional[Polygon | MultiPolygon]:
    """
    Convert font outline rings to exact Shapely Polygon/MultiPolygon using even-odd parity
    (symmetric difference across all rings correctly carves every counter hole in O/A/e/g/8/中/回!).
    """
    valid_polys: List[Polygon] = []
    for r in rings:
        if len(r) < 3:
            continue
        try:
            p = Polygon(r)
            if not p.is_valid:
                p = make_valid(p)
            if p.geom_type == "Polygon" and p.area > 1e-4:
                valid_polys.append(p)
            elif p.geom_type in ("MultiPolygon", "GeometryCollection"):
                for g in p.geoms:
                    if g.geom_type == "Polygon" and g.area > 1e-4:
                        valid_polys.append(g)
        except Exception:
            continue
    if not valid_polys:
        return None

    # Sort largest first, then XOR each nested ring so counters punch clean holes accurately
    valid_polys.sort(key=lambda p: p.area, reverse=True)
    result = valid_polys[0]
    for p in valid_polys[1:]:
        result = result.symmetric_difference(p)
    if not result.is_valid:
        result = make_valid(result)
    return result if not result.is_empty else None


def _line_to_geom(line: str, fp: FontProperties, size: float = 100.0) -> Optional[Polygon | MultiPolygon]:
    if not line:
        return None
    # Build glyph by glyph so overlapping/touching kerning never breaks even-odd XOR inside a word!
    tp = TextPath((0, 0), line, size=size, prop=fp)
    rings = _sample_mpl_path_to_rings(tp, curve_steps=8)
    if not rings:
        return None
    # Group rings safely by bounding-box parity using Matplotlib path compound splitting:
    # For clean TTF fonts, symmetric_difference across all rings handles counters accurately
    # when characters don't overlap; if two rings only barely touch, buffer(0) cleans it.
    geom = _rings_to_shapely(rings)
    return geom


def _shapely_to_paths(geom) -> List[Dict[str, Any]]:
    if geom is None or geom.is_empty:
        return []
    polys = [geom] if geom.geom_type == "Polygon" else [g for g in getattr(geom, "geoms", []) if g.geom_type == "Polygon"]
    out: List[Dict[str, Any]] = []
    for p in polys:
        if p.area < 0.02:
            continue
        p = p.simplify(0.018, preserve_topology=True)
        if p.is_empty or p.area < 0.02:
            continue
        sub = [p] if p.geom_type == "Polygon" else [g for g in getattr(p, "geoms", []) if g.geom_type == "Polygon"]
        for sp in sub:
            ext = [[round(float(x), 3), round(float(y), 3)] for x, y in list(sp.exterior.coords)[:-1]]
            if len(ext) < 3:
                continue
            holes = []
            for h in sp.interiors:
                hc = [[round(float(x), 3), round(float(y), 3)] for x, y in list(h.coords)[:-1]]
                if len(hc) >= 3:
                    holes.append(hc)
            out.append({"outer": ext, "holes": holes})
    return out


def render_text_vector_paths(
    text: str,
    font_id: str = "yahei",
    mode: str = "straight",  # "straight" | "top_arc" | "bot_arc"
    target_width_mm: float = 18.0,
    target_height_mm: float = 0.0,
    letter_spacing: float = 0.0,
) -> List[Dict[str, Any]]:
    """
    Generate razor-sharp CAD vector polygon paths [{outer, holes}] directly from real TTF outlines.
    Auto-falls back to Microsoft YaHei Bold if user picks a Latin-only font for Chinese text.
    """
    content = (text or "").strip()
    if not content:
        return []

    fid = _FONT_ALIASES.get(font_id, font_id)
    if _has_cjk(content) and fid in ("narrow", "serif", "sans", "mono"):
        font_path = _resolve_font_path("harmony")
    else:
        font_path = _resolve_font_path(fid)
    if not font_path:
        return []

    fp = FontProperties(fname=font_path)
    base_size = 100.0

    if mode == "ring":
        # Full-circle perimeter badge text around the chip inner ring
        chars = list(content.replace("\n", " ").strip()) + [" ", "·", " "]
        char_geoms = []
        for ch in chars:
            if ch == " ":
                char_geoms.append((None, 42.0))
                continue
            g = _line_to_geom(ch, fp, size=base_size)
            if g is None:
                continue
            bx0, _, bx1, _ = g.bounds
            char_geoms.append((g, max(26.0, bx1 - bx0) + 20.0 + letter_spacing * 10.0))
        if not char_geoms:
            return []
        total_w = sum(w for _, w in char_geoms)
        chip_arc_r = min(11.6, max(8.5, target_width_mm * 0.62))
        s = min(3.1 / base_size, (2 * math.pi * chip_arc_r * 0.90) / max(1.0, total_w))
        arc_r = chip_arc_r / s
        placed = []
        cur_ang = 0.0
        for g, cw in char_geoms:
            da = (cw / max(1.0, total_w)) * (2.0 * math.pi)
            mid_ang = cur_ang + da * 0.5
            if g is not None:
                bx0, by0, bx1, by1 = g.bounds
                g0 = affinity.translate(g, xoff=-0.5 * (bx0 + bx1), yoff=-0.5 * (by0 + by1))
                gr = affinity.rotate(g0, -math.degrees(mid_ang), origin=(0, 0))
                px = math.sin(mid_ang) * arc_r
                py = math.cos(mid_ang) * arc_r
                placed.append(affinity.translate(gr, xoff=px, yoff=py))
            cur_ang += da
        if not placed:
            return []
        scaled = affinity.scale(unary_union(placed), xfact=s, yfact=s, origin=(0, 0))
        return _shapely_to_paths(scaled)

    if mode in ("top_arc", "bot_arc"):
        chars = list(content.replace("\n", " "))
        char_geoms: List[Tuple[Optional[Polygon | MultiPolygon], float]] = []
        for ch in chars:
            if ch == " ":
                char_geoms.append((None, 32.0))
                continue
            g = _line_to_geom(ch, fp, size=base_size)
            if g is None:
                continue
            bx0, by0, bx1, by1 = g.bounds
            cw = max(24.0, bx1 - bx0) + 18.0 + letter_spacing * 10.0
            char_geoms.append((g, cw))
        if not char_geoms:
            return []
        total_w = sum(w for _, w in char_geoms)
        # Map cleanly onto a chip rim arc (around r ≈ 10.8mm inside Ø30.1mm safe zone)
        chip_arc_r = min(11.4, max(8.2, target_width_mm * 0.60))
        desired_glyph_h = 3.5  # crisp readable height on 40mm chip without dominating center
        s = desired_glyph_h / base_size
        arc_r = chip_arc_r / s  # working radius in unscaled font space

        # Total angular span capped comfortably to avoid wrapping past 150°
        natural_angle = total_w / arc_r
        max_angle = min(math.radians(150), natural_angle)
        if natural_angle > max_angle:
            s *= max_angle / natural_angle
            arc_r = chip_arc_r / s

        # Both top_arc and bot_arc read LEFT -> RIGHT!
        placed = []
        cur_ang = -max_angle * 0.5
        for g, cw in char_geoms:
            da = (cw / max(1.0, total_w)) * max_angle
            mid_ang = cur_ang + da * 0.5
            if g is not None:
                bx0, by0, bx1, by1 = g.bounds
                g0 = affinity.translate(g, xoff=-0.5 * (bx0 + bx1), yoff=-0.5 * (by0 + by1))
                if mode == "top_arc":
                    # Top arc: -ang -> +ang left-to-right, upright facing inward/down
                    gr = affinity.rotate(g0, -math.degrees(mid_ang), origin=(0, 0))
                    px = math.sin(mid_ang) * arc_r
                    py = math.cos(mid_ang) * arc_r
                else:
                    # Bottom arc: -ang -> +ang left-to-right, upright reading cleanly!
                    gr = affinity.rotate(g0, math.degrees(mid_ang), origin=(0, 0))
                    px = math.sin(mid_ang) * arc_r
                    py = -math.cos(mid_ang) * arc_r
                placed.append(affinity.translate(gr, xoff=px, yoff=py))
            cur_ang += da
        if not placed:
            return []
        merged = unary_union(placed)
        # Keep true arc position around chip center (0, 0) — DO NOT re-center vertically to y=0!
        scaled = affinity.scale(merged, xfact=s, yfact=s, origin=(0, 0))
        return _shapely_to_paths(scaled)

    # Straight single or multi-line text (build per-glyph to prevent kerning self-overlap artifacts)
    lines = [ln.strip() for ln in content.splitlines() if ln.strip()]
    if not lines:
        return []
    line_geoms = []
    line_heights = []
    for ln in lines:
        # Render glyph-by-glyph using Matplotlib advance positions for exact crispness
        glyphs = []
        cursor_x = 0.0
        for ch in ln:
            if ch == " ":
                cursor_x += 34.0
                continue
            g = _line_to_geom(ch, fp, size=base_size)
            if g is None:
                continue
            bx0, by0, bx1, by1 = g.bounds
            gw = bx1 - bx0
            glyphs.append(affinity.translate(g, xoff=cursor_x - bx0, yoff=0.0))
            cursor_x += gw + 8.5 + letter_spacing * 10.0
        if not glyphs:
            continue
        lg = unary_union(glyphs)
        bx0, by0, bx1, by1 = lg.bounds
        # Normalize horizontal center to 0, keep vertical baseline relative
        lg = affinity.translate(lg, xoff=-0.5 * (bx0 + bx1), yoff=0.0)
        line_geoms.append(lg)
        line_heights.append(max(base_size * 0.85, by1 - by0))

    if not line_geoms:
        return []

    step_y = base_size * 1.18
    stacked = []
    n_lines = len(line_geoms)
    for idx, lg in enumerate(line_geoms):
        y_off = ((n_lines - 1) * 0.5 - idx) * step_y
        stacked.append(affinity.translate(lg, xoff=0.0, yoff=y_off))
    merged = unary_union(stacked)
    bx0, by0, bx1, by1 = merged.bounds
    w0 = max(1.0, bx1 - bx0)
    h0 = max(1.0, by1 - by0)
    max_h = target_height_mm if target_height_mm > 0.5 else target_width_mm * 0.72
    s = min(target_width_mm / w0, max_h / h0)
    centered = affinity.translate(merged, xoff=-0.5 * (bx0 + bx1), yoff=-0.5 * (by0 + by1))
    scaled = affinity.scale(centered, xfact=s, yfact=s, origin=(0, 0))
    return _shapely_to_paths(scaled)
