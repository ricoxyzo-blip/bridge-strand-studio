"""
Parametric MakerChip / Poker Chip 3D Geometry Engine.
Pure NumPy + Shapely (zero trimesh/scipy runtime dependencies — Pyodide WASM ready).

Coordinate convention:
- Right-handed Z-up, units = mm, bottom strictly at Z = 0.
- Center of the chip disc at XY = (0, 0).
- Three Z zones aligned to layer_height (default 0.2mm):
    Bottom face inlay: [0.0, z_bot]         (default 0.0 -> 0.8mm)
    Solid core band:   [z_bot, z_top]       (default 0.8 -> 2.2mm, single color = no mid swaps)
    Top face inlay:    [z_top, T]           (default 2.2 -> 3.0mm)
- All colors on each face are boolean-mutually-exclusive (zero overlapping volumes).
- On export, geometry is grouped by physical filament slot (slot_0, slot_1, ...) so slicers
  import clean per-color objects instead of dozens of tiny shards.
"""
from __future__ import annotations
import math
from typing import Dict, Any, List, Tuple, Optional

import numpy as np
import shapely
from shapely import affinity
from shapely.geometry import (
    Polygon,
    MultiPolygon,
    Point,
    LineString,
    box,
)
from shapely.ops import unary_union, triangulate
from shapely.validation import make_valid

from core.mesh_utils import snap_to_layer, estimate_print_metrics
from core.chip_presets import DEFAULT_PALETTE, default_chip_spec


_GEOS_GRID = 0.005  # 0.005 mm (5um) snap-rounding (OverlayNG) kills grazing slivers & Pyodide TopologyException


def _clean_ring_pts(pts, tol: float = 1e-3) -> List[Tuple[float, float]]:
    """Snap coordinates to tol, strip consecutive duplicates and zero-area A->B->A spikes."""
    if not pts:
        return []
    inv = 1.0 / tol
    snapped: List[Tuple[float, float]] = []
    for p in pts:
        x = round(float(p[0]) * inv) / inv
        y = round(float(p[1]) * inv) / inv
        if not snapped or (x != snapped[-1][0] or y != snapped[-1][1]):
            snapped.append((x, y))
    if len(snapped) >= 2 and snapped[0] == snapped[-1]:
        snapped.pop()
    # Iteratively drop exact A->B->A hairpin backtrack vertices
    changed = True
    while changed and len(snapped) >= 3:
        changed = False
        out: List[Tuple[float, float]] = []
        n = len(snapped)
        for i in range(n):
            prev_p = snapped[(i - 1) % n]
            next_p = snapped[(i + 1) % n]
            if prev_p == next_p:
                changed = True
                continue
            out.append(snapped[i])
        snapped = out
    return snapped


def _safe_union(geoms) -> Optional[Polygon | MultiPolygon]:
    items = [g for g in geoms if g is not None and not g.is_empty]
    if not items:
        return None
    if len(items) == 1:
        return items[0]
    try:
        res = shapely.union_all(items, grid_size=_GEOS_GRID)
    except Exception:
        res = unary_union(items)
    return None if (res is None or res.is_empty) else res


def _safe_diff(a, b):
    if a is None or a.is_empty:
        return None
    if b is None or b.is_empty:
        return a
    try:
        return shapely.difference(a, b, grid_size=_GEOS_GRID)
    except Exception:
        return a.difference(b)


def _safe_inter(a, b):
    if a is None or a.is_empty or b is None or b.is_empty:
        return None
    try:
        return shapely.intersection(a, b, grid_size=_GEOS_GRID)
    except Exception:
        return a.intersection(b)


def _safe_poly(geom) -> Optional[Polygon | MultiPolygon]:
    """Repair geometry into clean polygonal form (dropping lines/points) cleanly for CPython + Pyodide."""
    if geom is None or geom.is_empty:
        return None
    if not geom.is_valid:
        try:
            geom = make_valid(geom)
        except Exception:
            try:
                geom = geom.buffer(0)
            except Exception:
                return None
    polys: List[Polygon] = []

    def _collect(g):
        if g is None or g.is_empty:
            return
        gt = g.geom_type
        if gt == "Polygon":
            if g.area > 1e-6:
                polys.append(g)
        elif gt in ("MultiPolygon", "GeometryCollection"):
            for sub in g.geoms:
                _collect(sub)

    _collect(geom)
    if not polys:
        return None
    if len(polys) == 1:
        return polys[0]
    res = _safe_union(polys)
    if res is None or res.is_empty:
        return None
    return res


def _iter_polys(geom) -> List[Polygon]:
    """Yield individual Polygon instances from any polygonal geometry."""
    if geom is None or geom.is_empty:
        return []
    gt = geom.geom_type
    if gt == "Polygon":
        return [geom] if geom.area > 1e-6 else []
    if gt in ("MultiPolygon", "GeometryCollection"):
        out: List[Polygon] = []
        for g in geom.geoms:
            out.extend(_iter_polys(g))
        return out
    return []


def _triangulate_polygon(poly: Polygon) -> Tuple[np.ndarray, np.ndarray]:
    """
    Triangulate a 2D Shapely Polygon (possibly with holes) into CCW 2D triangles.
    Uses Shapely 2.1 constrained_delaunay_triangles when available, with a pure
    Shapely 2.0 fallback via ops.triangulate + centroid containment filter.
    Returns (pts_2d [V, 2], tris [F, 3]).
    """
    if poly is None or poly.is_empty or poly.area <= 1e-6:
        return np.zeros((0, 2), dtype=np.float64), np.zeros((0, 3), dtype=np.int32)

    tri_polys: List[Polygon] = []
    if hasattr(shapely, "constrained_delaunay_triangles"):
        try:
            cdt = shapely.constrained_delaunay_triangles(poly)
            tri_polys = [g for g in _iter_polys(cdt) if g.area > 1e-8]
        except Exception:
            tri_polys = []

    if not tri_polys:
        try:
            raw = triangulate(poly)
            prepared = shapely.prepared.prep(poly) if hasattr(shapely, "prepared") else None
            for t in raw:
                if t.area <= 1e-8:
                    continue
                c = t.representative_point()
                if prepared is not None:
                    if prepared.contains(c):
                        tri_polys.append(t)
                elif poly.contains(c):
                    tri_polys.append(t)
        except Exception:
            return np.zeros((0, 2), dtype=np.float64), np.zeros((0, 3), dtype=np.int32)

    if not tri_polys:
        return np.zeros((0, 2), dtype=np.float64), np.zeros((0, 3), dtype=np.int32)

    vert_map: Dict[Tuple[float, float], int] = {}
    verts: List[Tuple[float, float]] = []
    tris: List[Tuple[int, int, int]] = []

    def _vid(x: float, y: float) -> int:
        key = (round(x, 5), round(y, 5))
        idx = vert_map.get(key)
        if idx is None:
            idx = len(verts)
            vert_map[key] = idx
            verts.append((float(x), float(y)))
        return idx

    for tp in tri_polys:
        coords = list(tp.exterior.coords)
        if len(coords) < 4:
            continue
        x0, y0 = coords[0][0], coords[0][1]
        x1, y1 = coords[1][0], coords[1][1]
        x2, y2 = coords[2][0], coords[2][1]
        cross = (x1 - x0) * (y2 - y0) - (y1 - y0) * (x2 - x0)
        if abs(cross) < 1e-10:
            continue
        i0, i1, i2 = _vid(x0, y0), _vid(x1, y1), _vid(x2, y2)
        if i0 == i1 or i1 == i2 or i0 == i2:
            continue
        if cross > 0:
            tris.append((i0, i1, i2))
        else:
            tris.append((i0, i2, i1))

    if not tris:
        return np.zeros((0, 2), dtype=np.float64), np.zeros((0, 3), dtype=np.int32)
    return np.asarray(verts, dtype=np.float64), np.asarray(tris, dtype=np.int32)


def _extrude_polygon(poly: Polygon, z0: float, z1: float) -> Tuple[np.ndarray, np.ndarray]:
    """
    Build a watertight CCW extruded 3D mesh from a single 2D Polygon (with optional holes)
    spanning [z0, z1].
    """
    if z1 <= z0 + 1e-6 or poly is None or poly.is_empty or poly.area <= 1e-6:
        return np.zeros((0, 3), dtype=np.float64), np.zeros((0, 3), dtype=np.int32)

    pts2, tris2 = _triangulate_polygon(poly)
    if len(tris2) == 0:
        return np.zeros((0, 3), dtype=np.float64), np.zeros((0, 3), dtype=np.int32)

    n_cap = len(pts2)
    v_top_cap = np.column_stack([pts2, np.full(n_cap, z1, dtype=np.float64)])
    v_bot_cap = np.column_stack([pts2, np.full(n_cap, z0, dtype=np.float64)])
    t_top = tris2.copy()
    t_bot = tris2[:, [0, 2, 1]] + n_cap

    # Side walls along exterior (CCW -> outward normal) and each interior hole (CW -> outward normal)
    wall_verts_list: List[np.ndarray] = []
    wall_tris_list: List[np.ndarray] = []
    offset = 2 * n_cap

    def _add_ring_walls(ring_coords, want_ccw: bool):
        nonlocal offset
        coords = [(float(c[0]), float(c[1])) for c in ring_coords[:-1]]
        if len(coords) < 3:
            return
        # Deduplicate consecutive identical points
        cleaned: List[Tuple[float, float]] = []
        for p in coords:
            if not cleaned or (abs(p[0] - cleaned[-1][0]) > 1e-6 or abs(p[1] - cleaned[-1][1]) > 1e-6):
                cleaned.append(p)
        if len(cleaned) >= 2 and abs(cleaned[0][0] - cleaned[-1][0]) <= 1e-6 and abs(cleaned[0][1] - cleaned[-1][1]) <= 1e-6:
            cleaned.pop()
        m = len(cleaned)
        if m < 3:
            return
        # Signed area to enforce orientation
        arr = np.asarray(cleaned, dtype=np.float64)
        xs, ys = arr[:, 0], arr[:, 1]
        area2 = float(np.sum(xs * np.roll(ys, -1) - np.roll(xs, -1) * ys))
        if (area2 > 0) != want_ccw:
            arr = arr[::-1]
        bot_ring = np.column_stack([arr, np.full(m, z0, dtype=np.float64)])
        top_ring = np.column_stack([arr, np.full(m, z1, dtype=np.float64)])
        wall_verts_list.append(np.vstack([bot_ring, top_ring]))
        idx = np.arange(m, dtype=np.int32)
        nxt = (idx + 1) % m
        b0 = offset + idx
        b1 = offset + nxt
        t0 = offset + m + idx
        t1 = offset + m + nxt
        # Outward CCW for ring traveling CCW (exterior) or CW (hole): (b0, b1, t1) & (b0, t1, t0)
        q1 = np.column_stack([b0, b1, t1])
        q2 = np.column_stack([b0, t1, t0])
        wall_tris_list.append(np.vstack([q1, q2]))
        offset += 2 * m

    _add_ring_walls(list(poly.exterior.coords), want_ccw=True)
    for interior in poly.interiors:
        _add_ring_walls(list(interior.coords), want_ccw=False)

    verts = np.vstack([v_top_cap, v_bot_cap] + wall_verts_list)
    tris = np.vstack([t_top, t_bot] + wall_tris_list)
    return verts, tris


def extrude_geom(geom, z0: float, z1: float) -> Tuple[np.ndarray, np.ndarray]:
    """Extrude a Shapely Polygon/MultiPolygon into a combined watertight mesh."""
    polys = _iter_polys(geom)
    if not polys or z1 <= z0 + 1e-6:
        return np.zeros((0, 3), dtype=np.float64), np.zeros((0, 3), dtype=np.int32)
    vs: List[np.ndarray] = []
    ts: List[np.ndarray] = []
    off = 0
    for p in polys:
        v, t = _extrude_polygon(p, z0, z1)
        if len(t) == 0:
            continue
        vs.append(v)
        ts.append(t + off)
        off += len(v)
    if not ts:
        return np.zeros((0, 3), dtype=np.float64), np.zeros((0, 3), dtype=np.int32)
    return np.vstack(vs), np.vstack(ts)


def _merge_meshes(pairs: List[Tuple[np.ndarray, np.ndarray]]) -> Tuple[np.ndarray, np.ndarray]:
    vs: List[np.ndarray] = []
    ts: List[np.ndarray] = []
    off = 0
    for v, t in pairs:
        if v is None or t is None or len(v) == 0 or len(t) == 0:
            continue
        vs.append(v)
        ts.append(t + off)
        off += len(v)
    if not ts:
        return np.zeros((0, 3), dtype=np.float64), np.zeros((0, 3), dtype=np.int32)
    return np.vstack(vs), np.vstack(ts)


def _sector_polygon(r_in: float, r_out: float, a0_deg: float, a1_deg: float, steps: int = 16) -> Polygon:
    """Annular sector between r_in and r_out from a0_deg to a1_deg."""
    a0 = math.radians(a0_deg)
    a1 = math.radians(a1_deg)
    ang = np.linspace(a0, a1, max(3, steps))
    outer = [(r_out * math.cos(a), r_out * math.sin(a)) for a in ang]
    inner = [(r_in * math.cos(a), r_in * math.sin(a)) for a in ang[::-1]]
    return Polygon(outer + inner)


def build_chip_outline(
    radius: float,
    hole_style: str = "inner_hole",
    hole_diameter: float = 3.6,
    seg_res: int = 48,
) -> Tuple[Polygon, Optional[Polygon], Tuple[float, float] | None, float]:
    """
    Build the 2D outer chip silhouette, hole geometry, hole center, and safe inner radius offset.
    Returns (outer_poly, hole_poly, hole_center, extra_top_y).
    """
    disc = Point(0.0, 0.0).buffer(radius, resolution=seg_res)
    hole_r = max(1.0, min(3.5, hole_diameter * 0.5))

    if hole_style == "inner_hole":
        # Centered inside top rim area, preserving >= 1.8mm outer wall above hole
        wall_top = max(1.6, min(2.4, radius * 0.095))
        hy = radius - wall_top - hole_r
        hole_poly = Point(0.0, hy).buffer(hole_r, resolution=28)
        return _safe_poly(disc), _safe_poly(hole_poly), (0.0, hy), 0.0

    if hole_style == "outer_lug":
        # Reinforced top keyring lug similar to ELEGOO MakerChip v2 (+~6.7mm for D=40)
        lug_outer_r = hole_r + 2.5
        hy = radius + hole_r + 0.6
        lug_circle = Point(0.0, hy).buffer(lug_outer_r, resolution=32)
        # Smooth neck bridging disc and lug so no weak notch occurs
        neck_w = lug_outer_r * 1.92
        neck = box(-neck_w * 0.5, radius - 3.0, neck_w * 0.5, hy)
        outer_raw = _safe_union([disc, lug_circle, neck])
        outer = _safe_poly(outer_raw.buffer(0.6).buffer(-0.6)) if outer_raw is not None else _safe_poly(disc)
        hole_poly = Point(0.0, hy).buffer(hole_r, resolution=28)
        extra_y = (hy + lug_outer_r) - radius
        return outer, _safe_poly(hole_poly), (0.0, hy), max(0.0, extra_y)

    return _safe_poly(disc), None, None, 0.0


def build_rim_patterns(
    outer_poly: Polygon,
    radius: float,
    rim_width: float,
    rim_style: str = "segments",
    rim_count: int = 6,
    seg_res: int = 48,
    phase_shift_half: bool = False,
) -> Tuple[Optional[Polygon | MultiPolygon], Optional[Polygon | MultiPolygon], float]:
    """
    Generate mutually exclusive rim band geometries:
    - rim_a: primary outer ring area (minus rim_b)
    - rim_b: contrasting accent spots/segments/teeth on outer ring
    When phase_shift_half=True (used for inner_hole keyrings), offsets accent blocks by half
    a sector so the 12 o'clock keyring hole sits dead-center inside a solid rim_a block!
    """
    r_inner = max(8.0, radius - max(2.2, min(8.0, rim_width)))
    disc_outer = Point(0.0, 0.0).buffer(radius + 0.5, resolution=seg_res)
    disc_inner = Point(0.0, 0.0).buffer(r_inner, resolution=seg_res)
    rim_ring = _safe_poly(_safe_diff(outer_poly, disc_inner))

    count = max(4, min(24, int(rim_count or 6)))
    accents: List[Polygon] = []

    if rim_style == "segments":
        step = 360.0 / count
        span = step * 0.36
        phase = step * 0.5 if phase_shift_half else 0.0
        for i in range(count):
            ang = 90.0 + phase + i * step
            accents.append(_sector_polygon(r_inner - 0.05, radius + 0.5, ang - span * 0.5, ang + span * 0.5, steps=18))

    elif rim_style == "five_band":
        # Classic 10-division wide rim (5 primary + 5 contrast blocks, 36 deg each)
        cnt = 5
        step = 360.0 / cnt
        span = step * 0.50
        phase = step * 0.5 if phase_shift_half else 0.0
        for i in range(cnt):
            ang = 90.0 + phase + i * step
            accents.append(_sector_polygon(r_inner - 0.05, radius + 0.5, ang - span * 0.5, ang + span * 0.5, steps=22))

    elif rim_style == "semicircle":
        cnt = count if count >= 8 else 12
        step = 360.0 / cnt
        phase = step * 0.5 if phase_shift_half else 0.0
        spot_r = max(1.6, min(rim_width * 0.88, (math.pi * radius / cnt) * 0.62))
        for i in range(cnt):
            ang = math.radians(90.0 + phase + i * step)
            cx = radius * math.cos(ang)
            cy = radius * math.sin(ang)
            accents.append(Point(cx, cy).buffer(spot_r, resolution=24))

    elif rim_style == "gear":
        cnt = count if count >= 10 else 16
        step = 360.0 / cnt
        phase = step * 0.5 if phase_shift_half else 0.0
        for i in range(cnt):
            ang = 90.0 + phase + i * step
            # Trapezoidal gear tooth (narrower inside, slightly wider outside)
            w_in = math.radians(step * 0.24)
            w_out = math.radians(step * 0.30)
            ca = math.radians(ang)
            pts = [
                ((r_inner - 0.05) * math.cos(ca - w_in), (r_inner - 0.05) * math.sin(ca - w_in)),
                ((radius + 0.5) * math.cos(ca - w_out), (radius + 0.5) * math.sin(ca - w_out)),
                ((radius + 0.5) * math.cos(ca + w_out), (radius + 0.5) * math.sin(ca + w_out)),
                ((r_inner - 0.05) * math.cos(ca + w_in), (r_inner - 0.05) * math.sin(ca + w_in)),
            ]
            accents.append(Polygon(pts))

    elif rim_style == "double_ring":
        # Casino double-stripe radial bars + thin outer ring
        cnt = count if count >= 6 else 8
        step = 360.0 / cnt
        bar_w = math.radians(step * 0.14)
        gap_w = math.radians(step * 0.22)
        for i in range(cnt):
            base_a = 90.0 + i * step
            for offset_deg in (-math.degrees(gap_w) * 0.5, math.degrees(gap_w) * 0.5):
                a_mid = base_a + offset_deg
                half_deg = math.degrees(bar_w) * 0.5
                accents.append(_sector_polygon(r_inner + 0.5, radius - 0.5, a_mid - half_deg, a_mid + half_deg, steps=8))

    elif rim_style == "sunburst":
        # Dynamic triangular sunburst rays radiating outward (eye-catching when spinning!)
        cnt = 16
        step = 360.0 / cnt
        for i in range(cnt):
            ang = math.radians(90.0 + i * step)
            half_out = math.radians(step * 0.34)
            pts = [
                ((r_inner + 0.15) * math.cos(ang), (r_inner + 0.15) * math.sin(ang)),
                ((radius + 0.5) * math.cos(ang - half_out), (radius + 0.5) * math.sin(ang - half_out)),
                ((radius + 0.5) * math.cos(ang + half_out), (radius + 0.5) * math.sin(ang + half_out)),
            ]
            accents.append(Polygon(pts))

    elif rim_style == "card_pips":
        # Alternating large/small dice-pip dots around the outer rim ring (playful tabletop vibe!)
        cnt = 18
        r_mid = 0.5 * (r_inner + radius)
        for i in range(cnt):
            ang = math.radians(90.0 + i * (360.0 / cnt))
            dot_r = max(0.85, rim_width * (0.31 if i % 2 == 0 else 0.19))
            accents.append(Point(r_mid * math.cos(ang), r_mid * math.sin(ang)).buffer(dot_r, resolution=20))

    # "smooth" leaves accents empty -> pure clean single-color ring

    if accents:
        raw_b = _safe_poly(_safe_union(accents))
        rim_b = _safe_poly(_safe_inter(raw_b, rim_ring)) if raw_b is not None else None
        rim_a = _safe_poly(_safe_diff(rim_ring, raw_b)) if raw_b is not None else rim_ring
    else:
        rim_b = None
        rim_a = rim_ring
    return rim_a, rim_b, r_inner


def build_inner_ring_pattern(
    r_inner_rim: float,
    ring_style: str = "dashes",
    ring_width: float = 1.4,
    hole_poly: Optional[Polygon] = None,
    rim_b: Optional[Polygon | MultiPolygon] = None,
    rim_width: float = 4.2,
) -> Tuple[Optional[Polygon | MultiPolygon], float]:
    """
    Build inner decorative ring (dashes, dots, dashed, solid, or none) inlaid INSIDE the dark
    rim band (just like real poker chips & the physical JupiterSR keyring sample — high contrast
    white dashes embedded inside the black rim, freeing up maximum center space for graphics/QR!).
    Returns (ring_geom, graphic_safe_radius).
    """
    if ring_style == "none":
        return None, max(6.0, r_inner_rim - 0.8)

    # Place band neatly along the inner track of the outer rim band
    band_w = max(0.75, min(1.55, float(ring_width or 1.25), rim_width * 0.42))
    r_in = r_inner_rim + 0.55
    r_out = r_in + band_w
    r_mid = 0.5 * (r_in + r_out)
    safe_r = max(6.0, r_inner_rim - 0.75)

    geoms: List[Polygon] = []
    if ring_style == "accent_bars":
        # Curved accent bars inlaid centered INSIDE each rim_b contrast block
        r_mid_band = r_inner_rim + rim_width * 0.46
        bar_hw = max(0.55, min(0.85, rim_width * 0.135))
        b_in = max(r_inner_rim + 0.65, r_mid_band - bar_hw)
        b_out = min(r_inner_rim + rim_width - 0.65, r_mid_band + bar_hw)
        if b_out > b_in + 0.25 and rim_b is not None:
            for pb in _iter_polys(rim_b):
                if pb.area < 4.0:
                    continue
                # Extract angular bounds of this rim_b block
                angs = []
                for px, py in list(pb.exterior.coords)[:-1]:
                    rr = math.hypot(px, py)
                    if rr >= r_inner_rim + 0.2:
                        angs.append(math.degrees(math.atan2(py, px)))
                if len(angs) < 2:
                    continue
                vecs = [(math.cos(math.radians(a)), math.sin(math.radians(a))) for a in angs]
                mid_a = math.degrees(math.atan2(sum(v[1] for v in vecs), sum(v[0] for v in vecs)))
                diffs = [((a - mid_a + 180.0) % 360.0) - 180.0 for a in angs]
                span = max(min(diffs) * -1.0, max(diffs)) * 2.0
                bar_half = max(3.5, min(9.5, span * 0.22))
                sec = _sector_polygon(b_in, b_out, mid_a - bar_half, mid_a + bar_half, steps=10)
                if hole_poly is not None and sec.intersects(hole_poly.buffer(2.4)):
                    continue
                # Keep inside rim_b with clean margin
                clipped = _safe_poly(_safe_inter(sec, pb.buffer(-0.45)))
                if clipped is not None:
                    geoms.extend(_iter_polys(clipped))
        else:
            # Graceful fallback when rim_b is empty (e.g. smooth rim)
            n_bars = 5
            step = 360.0 / n_bars
            for i in range(n_bars):
                a_center = 90.0 + i * step + step * 0.5
                sec = _sector_polygon(b_in, max(b_in + 0.8, b_out), a_center - 7.5, a_center + 7.5, steps=10)
                if hole_poly is not None and sec.intersects(hole_poly.buffer(2.4)):
                    continue
                geoms.append(sec)
        ring_geom = _safe_poly(_safe_union(geoms)) if geoms else None
        return ring_geom, safe_r

    if ring_style == "dashes":
        # Pairs of crisp short dashes sitting cleanly on the dark rim segments (JupiterSR signature)
        n_groups = 12
        step = 360.0 / n_groups
        for i in range(n_groups):
            a_center = 90.0 + i * step + step * 0.5
            geoms.append(_sector_polygon(r_in, r_out, a_center - 8.2, a_center + 8.2, steps=10))
    elif ring_style == "dots":
        n_dots = 24
        dot_r = max(0.45, band_w * 0.46)
        for i in range(n_dots):
            ang = math.radians(90.0 + i * (360.0 / n_dots))
            geoms.append(Point(r_mid * math.cos(ang), r_mid * math.sin(ang)).buffer(dot_r, resolution=16))
    elif ring_style == "dashed":
        n_seg = 18
        step = 360.0 / n_seg
        for i in range(n_seg):
            a0 = 90.0 + i * step
            geoms.append(_sector_polygon(r_in + band_w * 0.12, r_out - band_w * 0.12, a0, a0 + step * 0.55, steps=10))
    elif ring_style == "solid":
        outer = Point(0.0, 0.0).buffer(r_out, resolution=48)
        inner = Point(0.0, 0.0).buffer(r_in + band_w * 0.22, resolution=48)
        solid_ring = _safe_diff(outer, inner)
        if solid_ring is not None:
            geoms.append(solid_ring)

    # Keep inner dashes completely clear of rim_b accent blocks & keyring hole (drop WHOLE dash if touching hole!)
    if hole_poly is not None:
        hole_keepout = hole_poly.buffer(2.8)
        geoms = [g for g in geoms if not g.intersects(hole_keepout)]
    if rim_b is not None:
        rb_keepout = rim_b.buffer(0.45)
        geoms = [g for g in geoms if not g.intersects(rb_keepout)]
    ring_geom = _safe_poly(_safe_union(geoms)) if geoms else None
    return ring_geom, safe_r


def layers_to_shapely(layers: List[Dict[str, Any]]) -> List[Tuple[int, Polygon | MultiPolygon]]:
    """
    Convert frontend serialized graphic layers into [(slot_index, Shapely Polygon/MultiPolygon)].
    Expected layer schema:
      {
        "slot": 2,
        "paths": [
          { "outer": [[x, y], ...], "holes": [ [[x, y], ...], ... ] },
          ...
        ]
      }
    """
    out: List[Tuple[int, Polygon | MultiPolygon]] = []
    if not layers:
        return out
    for layer in layers:
        slot = int(layer.get("slot", 1))
        paths = layer.get("paths") or []
        polys: List[Polygon] = []
        for p in paths:
            outer = _clean_ring_pts(p.get("outer") or [], tol=_GEOS_GRID)
            if len(outer) < 3:
                continue
            holes = []
            for h_raw in (p.get("holes") or []):
                hc = _clean_ring_pts(h_raw, tol=_GEOS_GRID)
                if len(hc) >= 3:
                    holes.append(hc)
            try:
                poly = Polygon(outer, holes)
                fixed = _safe_poly(poly)
                if fixed is not None:
                    polys.extend(_iter_polys(fixed))
            except Exception:
                continue
        if polys:
            merged = _safe_poly(_safe_union(polys))
            if merged is not None:
                out.append((slot, merged))
    return out


def compute_plate_positions(count: int, step_x: float, step_y: float) -> List[Tuple[float, float]]:
    """Compute neat centered grid offsets for batch printing (1 / 4 / 8 / 12 chips on one plate)."""
    n = max(1, min(16, int(count or 1)))
    if n == 1:
        return [(0.0, 0.0)]
    cols = math.ceil(math.sqrt(n))
    rows = math.ceil(n / cols)
    pts: List[Tuple[float, float]] = []
    for i in range(n):
        r = i // cols
        c = i % cols
        # Center last row nicely
        in_row = cols if r < rows - 1 else (n - r * cols)
        x = (c - (in_row - 1) * 0.5) * step_x
        y = ((rows - 1) * 0.5 - r) * step_y
        pts.append((x, y))
    return pts


def generate_chip_model(spec: Dict[str, Any]) -> Dict[str, Any]:
    """
    Generate the complete parametric MakerChip 3D model, grouped by filament slot for clean
    multi-color .3MF export and WebGL2 preview.

    Returns standard generator_kit dict:
      { "verts", "tris", "parts", "part_colors", "slot_palette", "stats", "face_geoms" }
    """
    cfg = default_chip_spec()
    cfg.update(spec or {})

    lh = max(0.08, min(0.32, float(cfg.get("layer_height_mm", 0.2))))
    nozzle_mm = float(cfg.get("nozzle_mm", 0.4))
    if abs(nozzle_mm - 0.2) < 0.05 and float(cfg.get("layer_height_mm", 0.2)) > 0.14:
        lh = 0.10
    diameter = max(24.0, min(80.0, float(cfg.get("diameter_mm", 40.0))))
    radius = diameter * 0.5
    cavity_mode = str(cfg.get("cavity_mode", "nfc" if cfg.get("nfc_slot") else "none"))
    raw_t = float(cfg.get("thickness_mm", 3.0))
    if cavity_mode == "coin" and raw_t < 3.8:
        raw_t = 4.0  # auto-ensure 0.8mm floor + 2.0mm 1-yuan coin pocket + 1.2mm ceiling
    total_t = snap_to_layer(max(2.0, min(8.0, raw_t)), lh)
    inlay_d = snap_to_layer(max(0.4, min(total_t * 0.42, float(cfg.get("inlay_depth_mm", 0.8)))), lh)
    z_bot = inlay_d
    z_top = max(z_bot + lh * 2, total_t - inlay_d)

    rim_width = max(2.2, min(radius * 0.42, float(cfg.get("rim_width_mm", 4.2))))
    rim_style = str(cfg.get("rim_style", "segments"))
    rim_mode = str(cfg.get("rim_mode", "eco")).lower()
    if rim_mode not in ("eco", "full"):
        rim_mode = "eco"
    rim_count = int(cfg.get("rim_count", 6))
    inner_ring_style = str(cfg.get("inner_ring_style", "dashes"))
    inner_ring_w = float(cfg.get("inner_ring_width_mm", 1.35))
    hole_style = str(cfg.get("hole_style", "none"))
    hole_d = float(cfg.get("hole_diameter_mm", 3.6))
    craft_mode = str(cfg.get("craft_mode", "flush"))
    relief_h = snap_to_layer(max(0.2, min(0.4, float(cfg.get("relief_height_mm", 0.2)))), lh)
    nfc_slot = cavity_mode == "nfc" or bool(cfg.get("nfc_slot", False))
    nfc_d = max(14.0, min(diameter - 10.0, float(cfg.get("nfc_diameter_mm", 25.4))))
    nfc_h = snap_to_layer(max(0.4, min(z_top - z_bot - 0.2, float(cfg.get("nfc_height_mm", 0.8)))), lh)
    mag_slot = cavity_mode == "magnet"
    mag_d = max(5.0, min(18.0, float(cfg.get("magnet_diameter_mm", 10.3))))
    mag_h = snap_to_layer(max(0.6, min(z_top - z_bot - 0.2, float(cfg.get("magnet_height_mm", 1.2)))), lh)
    coin_slot = cavity_mode == "coin"
    coin_d = max(18.0, min(diameter - 8.0, float(cfg.get("coin_diameter_mm", 25.4))))
    coin_h = snap_to_layer(max(1.2, min(z_top - z_bot - 0.2, float(cfg.get("coin_height_mm", 1.9)))), lh)
    back_plate_type = str(cfg.get("back_plate_type", "textured_pei"))
    edge_profile = str(cfg.get("edge_profile", "chamfer")).lower()
    if edge_profile not in ("chamfer", "round"):
        edge_profile = "chamfer"
    raw_chamfer = float(cfg.get("chamfer_mm", 0.6 if edge_profile == "round" else 0.4))
    chamfer_mm = max(0.0, min(0.85, raw_chamfer))
    raw_groove = float(cfg.get("inner_groove_mm", 0.0))
    groove_d = max(0.0, min(0.65, raw_groove, inlay_d * 0.58))
    groove_hw = groove_d  # strict 45-degree self-supporting V-groove
    plate_count = max(1, min(16, int(cfg.get("plate_count", 1))))
    printer_profile = str(cfg.get("printer_profile", "elegoo_cc"))

    palette = list(cfg.get("palette") or DEFAULT_PALETTE)
    if len(palette) < 2:
        palette = list(DEFAULT_PALETTE)
    n_slots = len(palette)

    slot_map = dict(default_chip_spec()["slot_map"])
    slot_map.update(cfg.get("slot_map") or {})

    def _clamp_slot(s: Any) -> int:
        try:
            idx = int(s)
        except Exception:
            idx = 0
        return max(0, min(n_slots - 1, idx))

    s_base = _clamp_slot(slot_map.get("base", 0))
    s_core = _clamp_slot(slot_map.get("core", s_base))
    s_rim_a = _clamp_slot(slot_map.get("rim_a", 1))
    s_rim_b = _clamp_slot(slot_map.get("rim_b", min(2, n_slots - 1)))
    s_ring = _clamp_slot(slot_map.get("inner_ring", s_base))

    # 1. Outer silhouette & hole
    outer_poly, hole_poly, hole_center, extra_top_y = build_chip_outline(radius, hole_style, hole_d)
    body_2d = _safe_poly(_safe_diff(outer_poly, hole_poly)) if hole_poly is not None else outer_poly

    # 2. Rim + inner decorative ring
    # Shift rim accents by half a sector when inner_hole is active so 12 o'clock sits cleanly in solid rim_a!
    rim_a, rim_b, r_inner_rim = build_rim_patterns(
        outer_poly,
        radius,
        rim_width,
        rim_style,
        rim_count,
        phase_shift_half=(hole_style == "inner_hole"),
    )
    hole_reinforced = False
    hole_boss = None
    if hole_poly is not None:
        # Solid single-color eyelet boss around inner_hole (prevents 2-color seams & white slivers inside hole!)
        if hole_style == "inner_hole":
            collar = Point(hole_center[0], hole_center[1]).buffer(hole_d * 0.5 + 1.8, resolution=32)
            # When V-groove is active and rim is wide enough, keep the collar strictly inside the rim band
            # so the 360-degree inner V-groove remains completely unbroken and factory-clean!
            if groove_d >= 0.05 and (hole_center[1] - hole_d * 0.5) >= r_inner_rim + 0.15:
                rim_keep = Point(0.0, 0.0).buffer(r_inner_rim + groove_hw, resolution=64)
                collar = _safe_poly(_safe_diff(collar, rim_keep)) or collar
            hole_boss = _safe_poly(_safe_diff(_safe_inter(collar, outer_poly), hole_poly))
            if rim_b is not None:
                recovered = _safe_poly(_safe_inter(rim_b, collar))
                if recovered is not None:
                    rim_a = _safe_poly(_safe_union([rim_a, recovered])) if rim_a is not None else recovered
                rim_b = _safe_poly(_safe_diff(rim_b, collar))
            hole_reinforced = True
        rim_a = _safe_poly(_safe_diff(rim_a, hole_poly)) if rim_a is not None else None
        rim_b = _safe_poly(_safe_diff(rim_b, hole_poly)) if rim_b is not None else None

    inner_ring, safe_r = build_inner_ring_pattern(
        r_inner_rim,
        inner_ring_style,
        inner_ring_w,
        hole_poly=hole_poly,
        rim_b=rim_b,
        rim_width=rim_width,
    )
    # Cut inner decorative dashes cleanly out of BOTH rim_a and rim_b so zero volume overlaps
    # (supports both classic dashes in rim_a AND accent_bars inlaid inside rim_b!)
    if inner_ring is not None:
        ring_cut = _safe_poly(inner_ring.buffer(0.015))
        rim_a_face = _safe_poly(_safe_diff(rim_a, ring_cut)) if rim_a is not None else None
        rim_b_face = _safe_poly(_safe_diff(rim_b, ring_cut)) if rim_b is not None else None
    else:
        rim_a_face = rim_a
        rim_b_face = rim_b
    center_domain = _safe_poly(Point(0.0, 0.0).buffer(r_inner_rim, resolution=48))
    if hole_boss is not None:
        # Carve hole boss out of center_domain so the entire keyring eyelet wall is 100% solid rim_a!
        center_domain = _safe_poly(_safe_diff(center_domain, hole_boss))
        rim_a_face = _safe_poly(_safe_union([g for g in (rim_a_face, _safe_poly(_safe_diff(hole_boss, rim_b)) if rim_b else hole_boss) if g is not None]))
    if hole_poly is not None:
        center_domain = _safe_poly(_safe_diff(center_domain, hole_poly))

    # Helper to resolve one face's mutually exclusive color polygons
    def _compose_face(raw_layers: List[Dict[str, Any]], mirror_x: bool = False):
        parsed = layers_to_shapely(raw_layers)
        # Keep graphics inside center safe area (minus hole)
        g_bound = Point(0.0, 0.0).buffer(safe_r + 0.65, resolution=48)
        if hole_poly is not None:
            g_bound = _safe_poly(_safe_diff(g_bound, hole_poly.buffer(0.45)))

        slot_geoms: Dict[int, List[Polygon]] = {}
        placed = None
        for slot_idx, geom in parsed:
            si = _clamp_slot(slot_idx)
            # Back face viewed from below needs X-mirroring so text/QR reads right when flipped
            g = affinity.scale(geom, xfact=-1.0, yfact=1.0, origin=(0.0, 0.0)) if mirror_x else geom
            g = _safe_poly(_safe_inter(g, g_bound))
            if g is None:
                continue
            if placed is not None:
                g = _safe_poly(_safe_diff(g, placed))
            if g is None:
                continue
            slot_geoms.setdefault(si, []).extend(_iter_polys(g))
            placed = _safe_poly(_safe_union([placed, g])) if placed is not None else g

        # Unify per slot
        final_graphics: Dict[int, Polygon | MultiPolygon] = {}
        for si, plist in slot_geoms.items():
            u = _safe_poly(_safe_union(plist))
            if u is not None:
                final_graphics[si] = u

        # Base fill inside center (everything not taken by graphics)
        bg = center_domain
        if placed is not None:
            bg = _safe_poly(_safe_diff(bg, placed))
        return final_graphics, bg, placed

    front_graphics, front_bg, front_union = _compose_face(cfg.get("front_layers") or [], mirror_x=False)
    back_graphics, back_bg, back_union = _compose_face(cfg.get("back_layers") or [], mirror_x=True)

    # 3. Extrude per physical slot on a single chip
    slot_meshes: Dict[int, List[Tuple[np.ndarray, np.ndarray]]] = {i: [] for i in range(n_slots)}

    def _add(slot_idx: int, geom, z0: float, z1: float):
        if geom is None or z1 <= z0 + 1e-6:
            return
        v, t = extrude_geom(geom, z0, z1)
        if len(t) > 0:
            slot_meshes[slot_idx].append((v, t))

    # --- True Parametric Smooth Beveled Rim (zero stair-stepping, zero missing caps!) ---
    # Uses exact radial inset for circular chips (mathematically guaranteed non-self-intersecting
    # along every radial sector edge!) and local inward normal for outer_lug necks.
    def _build_beveled_rim_mesh(geom, z_start: float, z_end: float, edge_side: str) -> Tuple[np.ndarray, np.ndarray]:
        if geom is None or z_end <= z_start + 1e-6:
            return np.zeros((0, 3), dtype=np.float64), np.zeros((0, 3), dtype=np.int32)
        h_seg = z_end - z_start
        if chamfer_mm < 0.08 or h_seg < chamfer_mm * 1.15:
            return extrude_geom(geom, z_start, z_end)

        outer_boundary = outer_poly.boundary
        c_h = min(chamfer_mm, h_seg * 0.48)
        if edge_profile == "round":
            # True quarter-circle rounded fillet (5 smooth steps, e.g. R=0.60mm like reference chip)
            r_fillet = min(chamfer_mm, h_seg * 0.48)
            thetas = [math.pi * 0.5 * (k / 5.0) for k in range(6)]
            if edge_side == "bottom":
                z_levels = [z_start + r_fillet * (1.0 - math.cos(th)) for th in thetas] + [z_end]
                insets = [r_fillet * (1.0 - math.sin(th)) for th in thetas] + [0.0]
            else:
                z_levels = [z_start] + [z_end - r_fillet * (1.0 - math.cos(th)) for th in reversed(thetas)]
                insets = [0.0] + [r_fillet * (1.0 - math.sin(th)) for th in reversed(thetas)]
        elif edge_side == "bottom":
            z_levels = [z_start, z_start + c_h * 0.28, z_start + c_h * 0.64, z_start + c_h, z_end]
            insets = [chamfer_mm * 0.92, chamfer_mm * 0.56, chamfer_mm * 0.22, 0.0, 0.0]
        else:
            z_levels = [z_start, z_end - c_h, z_end - c_h * 0.64, z_end - c_h * 0.28, z_end]
            insets = [0.0, 0.0, chamfer_mm * 0.22, chamfer_mm * 0.56, chamfer_mm * 0.92]

        use_radial = (hole_style != "outer_lug")

        def _shift_ring_xy(xy: np.ndarray, inset: float) -> np.ndarray:
            if inset <= 1e-6:
                return xy.copy()
            out = xy.copy()
            if use_radial:
                # Exact CNC-lathe radial clamp: ANY vertex beyond (radius - inset) clamps cleanly
                # onto the shared chamfer cylinder r = radius - inset -> ZERO bevel slivers,
                # ZERO seam Z-fighting, ZERO triangular corner cracks across ALL rim styles!
                r_clamp = max(1.0, radius - inset)
                r_arr = np.hypot(xy[:, 0], xy[:, 1])
                mask = r_arr > r_clamp
                if np.any(mask):
                    scale = r_clamp / np.maximum(1e-6, r_arr[mask])
                    out[mask, 0] = xy[mask, 0] * scale
                    out[mask, 1] = xy[mask, 1] * scale
                return out
            for idx in range(len(xy)):
                px, py = float(xy[idx, 0]), float(xy[idx, 1])
                if Point(px, py).distance(outer_boundary) <= 0.12:
                    p_prev = xy[(idx - 1) % len(xy)]
                    p_next = xy[(idx + 1) % len(xy)]
                    tx = float(p_next[0] - p_prev[0])
                    ty = float(p_next[1] - p_prev[1])
                    tlen = math.hypot(tx, ty)
                    if tlen > 1e-9:
                        nx, ny = -ty / tlen, tx / tlen
                        if not outer_poly.contains(Point(px + nx * 0.08, py + ny * 0.08)):
                            nx, ny = -nx, -ny
                        out[idx, 0] = px + nx * inset
                        out[idx, 1] = py + ny * inset
            return out

        def _cap_poly_from_ring(poly_base: Polygon, inset: float) -> Optional[Polygon]:
            ext = _shift_ring_xy(np.asarray(list(poly_base.exterior.coords)[:-1], dtype=np.float64), inset)
            holes = [
                _shift_ring_xy(np.asarray(list(h.coords)[:-1], dtype=np.float64), inset)
                for h in poly_base.interiors
            ]
            try:
                cp = Polygon(ext, holes)
                if not cp.is_valid:
                    cp = cp.buffer(0)
                if cp.is_empty or cp.geom_type != "Polygon" or cp.area <= 1e-4:
                    return None
                return cp
            except Exception:
                return None

        vs_all: List[np.ndarray] = []
        ts_all: List[np.ndarray] = []
        v_off = 0

        for poly in _iter_polys(geom):
            pb = _cap_poly_from_ring(poly, insets[0])
            pt_g = _cap_poly_from_ring(poly, insets[-1])
            v2b, t2b = _triangulate_polygon(pb) if pb is not None else (np.zeros((0, 2)), np.zeros((0, 3), dtype=np.int32))
            v2t, t2t = _triangulate_polygon(pt_g) if pt_g is not None else (np.zeros((0, 2)), np.zeros((0, 3), dtype=np.int32))

            # Safety guard: NEVER drop a cap face! Fall back to clean vertical extrusion if bevel cap fails.
            if len(t2b) == 0 or len(t2t) == 0:
                v, t = _extrude_polygon(poly, z_start, z_end)
                if len(t) > 0:
                    vs_all.append(v)
                    ts_all.append(t + v_off)
                    v_off += len(v)
                continue

            vs_all.append(np.column_stack([v2b, np.full(len(v2b), z_levels[0])]))
            ts_all.append(t2b[:, [0, 2, 1]] + v_off)
            v_off += len(v2b)

            vs_all.append(np.column_stack([v2t, np.full(len(v2t), z_levels[-1])]))
            ts_all.append(t2t + v_off)
            v_off += len(v2t)

            # Continuous lofted side walls across all Z levels (true smooth beveled surface!)
            def _loft_ring(coords, want_ccw: bool):
                nonlocal v_off
                raw = [(float(c[0]), float(c[1])) for c in coords[:-1]]
                cleaned: List[Tuple[float, float]] = []
                for p in raw:
                    if not cleaned or (abs(p[0] - cleaned[-1][0]) > 1e-6 or abs(p[1] - cleaned[-1][1]) > 1e-6):
                        cleaned.append(p)
                if len(cleaned) >= 2 and abs(cleaned[0][0] - cleaned[-1][0]) <= 1e-6 and abs(cleaned[0][1] - cleaned[-1][1]) <= 1e-6:
                    cleaned.pop()
                m = len(cleaned)
                if m < 3:
                    return
                arr = np.asarray(cleaned, dtype=np.float64)
                xs, ys = arr[:, 0], arr[:, 1]
                area2 = float(np.sum(xs * np.roll(ys, -1) - np.roll(xs, -1) * ys))
                if (area2 > 0) != want_ccw:
                    arr = arr[::-1]

                rings_3d = []
                for z_val, ins in zip(z_levels, insets):
                    r_xy = _shift_ring_xy(arr, ins)
                    rings_3d.append(np.column_stack([r_xy, np.full(m, z_val, dtype=np.float64)]))
                vs_all.append(np.vstack(rings_3d))
                idx = np.arange(m, dtype=np.int32)
                nxt = (idx + 1) % m
                for li in range(len(z_levels) - 1):
                    b0 = v_off + li * m + idx
                    b1 = v_off + li * m + nxt
                    t0 = v_off + (li + 1) * m + idx
                    t1 = v_off + (li + 1) * m + nxt
                    ts_all.append(np.vstack([np.column_stack([b0, b1, t1]), np.column_stack([b0, t1, t0])]))
                v_off += len(z_levels) * m

            _loft_ring(list(poly.exterior.coords), want_ccw=True)
            for h in poly.interiors:
                _loft_ring(list(h.coords), want_ccw=False)

        if not ts_all:
            return np.zeros((0, 3), dtype=np.float64), np.zeros((0, 3), dtype=np.int32)
        return np.vstack(vs_all), np.vstack(ts_all)

    def _add_beveled(slot_idx: int, geom, z_start: float, z_end: float, side: str):
        if geom is None or z_end <= z_start + 1e-6:
            return
        v, t = _build_beveled_rim_mesh(geom, z_start, z_end, side)
        if len(t) > 0:
            slot_meshes[slot_idx].append((v, t))

    # --- Optional 45-deg self-supporting V-groove ring along inner disc / rim seam ---
    def _build_vgroove_strip(geom, z0: float, z1: float, side: str, r_mid: float, hw: float, depth: float, is_inner_side: bool):
        """Extrude a thin annular strip [r_mid - hw, r_mid] or [r_mid, r_mid + hw] with exact V-slope on the exposed face."""
        if geom is None or hw < 0.05 or depth < 0.05:
            return np.zeros((0, 3), dtype=np.float64), np.zeros((0, 3), dtype=np.int32)
        v, t = extrude_geom(geom, z0, z1)
        if len(t) == 0:
            return v, t
        rr = np.hypot(v[:, 0], v[:, 1])
        # Normalized slope weight: 1.0 right at seam r_mid -> 0.0 at r_mid ± hw
        w = np.clip(1.0 - np.abs(rr - r_mid) / max(1e-6, hw), 0.0, 1.0)
        if side == "top":
            face_mask = v[:, 2] >= (z1 - 1e-4)
            v[face_mask, 2] = z1 - depth * w[face_mask]
        else:
            face_mask = v[:, 2] <= (z0 + 1e-4)
            v[face_mask, 2] = z0 + depth * w[face_mask]
        return v, t

    def _add_rim_with_optional_groove(slot_idx: int, geom, z_start: float, z_end: float, side: str):
        if geom is None or z_end <= z_start + 1e-6:
            return
        if groove_d < 0.05:
            _add_beveled(slot_idx, geom, z_start, z_end, side)
            return
        r_g_out = r_inner_rim + groove_hw
        disc_g_out = Point(0.0, 0.0).buffer(r_g_out, resolution=64)
        strip_g = _safe_poly(_safe_inter(geom, disc_g_out))
        outer_part = _safe_poly(_safe_diff(geom, disc_g_out))
        # Preserve flat solid eyelet collar wall only if hole actually cuts into the groove ring
        if hole_poly is not None and strip_g is not None and hole_poly.distance(Point(0.0, 0.0)) < r_g_out + 0.05:
            hk = hole_poly.buffer(0.45)
            collar_keep = _safe_poly(_safe_inter(strip_g, hk))
            if collar_keep is not None:
                strip_g = _safe_poly(_safe_diff(strip_g, hk))
                _add(slot_idx, collar_keep, z_start, z_end)
        if outer_part is not None:
            _add_beveled(slot_idx, outer_part, z_start, z_end, side)
        if strip_g is not None:
            v, t = _build_vgroove_strip(strip_g, z_start, z_end, side, r_inner_rim, groove_hw, groove_d, is_inner_side=False)
            if len(t) > 0:
                slot_meshes[slot_idx].append((v, t))

    def _add_bg_with_optional_groove(slot_idx: int, bg_geom, z_start: float, z_end: float, side: str):
        if bg_geom is None or z_end <= z_start + 1e-6:
            return
        if groove_d < 0.05:
            _add(slot_idx, bg_geom, z_start, z_end)
            return
        r_g_in = max(4.0, r_inner_rim - groove_hw)
        disc_g_in = Point(0.0, 0.0).buffer(r_g_in, resolution=64)
        inner_flat = _safe_poly(_safe_inter(bg_geom, disc_g_in))
        strip_g = _safe_poly(_safe_diff(bg_geom, disc_g_in))
        if inner_flat is not None:
            _add(slot_idx, inner_flat, z_start, z_end)
        if strip_g is not None:
            v, t = _build_vgroove_strip(strip_g, z_start, z_end, side, r_inner_rim, groove_hw, groove_d, is_inner_side=True)
            if len(t) > 0:
                slot_meshes[slot_idx].append((v, t))

    # --- P0-1 True Monolithic Interlocked Structural Core + Eco / Full Rim Mode ---
    # Top & Bottom inlay rim bands (always show 2-tone chamfered/rounded stripes on top & bottom bevels)
    _add_rim_with_optional_groove(s_rim_b, rim_b_face, 0.0, z_bot, "bottom")
    _add_rim_with_optional_groove(s_rim_b, rim_b_face, z_top, total_t, "top")
    _add_rim_with_optional_groove(s_rim_a, rim_a_face, 0.0, z_bot, "bottom")
    _add_rim_with_optional_groove(s_rim_a, rim_a_face, z_top, total_t, "top")
    _add(s_ring, inner_ring, 0.0, z_bot)
    _add(s_ring, inner_ring, z_top, total_t)

    # Middle core band [z_bot, z_top]:
    #   - "eco" (default): ONE continuous solid monolithic disc spanning 0 -> R (0 mid-layer swaps!)
    #   - "full": continuous interlocked solid core spanning 0 -> R - 0.95mm (2 walls inside edge!)
    #             while outer 0.95mm rim skin displays true full-height stripes AND keys into core.
    if rim_mode == "full" and rim_b is not None:
        core_outer_r = max(r_inner_rim + 1.0, radius - 0.90)
        core_base_disc = _safe_poly(Point(0.0, 0.0).buffer(core_outer_r, resolution=48))
        if hole_poly is not None:
            core_base_disc = _safe_poly(_safe_diff(core_base_disc, hole_poly))
        if hole_boss is not None:
            core_base_disc = _safe_poly(_safe_diff(core_base_disc, hole_boss))
        rim_skin_zone = _safe_poly(_safe_diff(body_2d, core_base_disc))
        # Outer visible stripe skin on [radius-0.90, radius]
        rim_b_skin = _safe_poly(_safe_inter(rim_skin_zone, rim_b)) if rim_skin_zone is not None else None
        # Build TRUE trapezoidal dovetail anchors inside the solid core (narrow neck -> wider head!)
        # Physically locks every outer stripe into the core so it CANNOT pull out or shatter!
        dovetail_geoms: List[Polygon] = []
        r_neck_in = max(r_inner_rim - 0.1, core_outer_r - 0.55)
        r_head_in = max(r_inner_rim - 0.8, core_outer_r - 1.55)
        for poly_b in _iter_polys(rim_b_skin):
            if poly_b.area < 0.35:
                continue
            # Estimate angular span of this rim_b block
            angs = []
            for px, py in list(poly_b.exterior.coords)[:-1]:
                if math.hypot(px, py) >= core_outer_r - 0.15:
                    angs.append(math.degrees(math.atan2(py, px)))
            if len(angs) < 2:
                continue
            # Unwrap angles around mean vector
            vecs = [(math.cos(math.radians(a)), math.sin(math.radians(a))) for a in angs]
            mid_a = math.degrees(math.atan2(sum(v[1] for v in vecs), sum(v[0] for v in vecs)))
            diffs = [((a - mid_a + 180.0) % 360.0) - 180.0 for a in angs]
            half_span = max(3.0, min(18.0, max(abs(min(diffs)), abs(max(diffs))) * 0.68))
            a_neck = half_span * 0.72
            a_head = half_span * 1.18
            # Trapezoidal dovetail polygon: narrow at outer neck -> wide inside core!
            pts_dt = [
                (core_outer_r * math.cos(math.radians(mid_a - a_neck)), core_outer_r * math.sin(math.radians(mid_a - a_neck))),
                (r_neck_in * math.cos(math.radians(mid_a - a_neck)), r_neck_in * math.sin(math.radians(mid_a - a_neck))),
                (r_head_in * math.cos(math.radians(mid_a - a_head)), r_head_in * math.sin(math.radians(mid_a - a_head))),
                (r_head_in * math.cos(math.radians(mid_a + a_head)), r_head_in * math.sin(math.radians(mid_a + a_head))),
                (r_neck_in * math.cos(math.radians(mid_a + a_neck)), r_neck_in * math.sin(math.radians(mid_a + a_neck))),
                (core_outer_r * math.cos(math.radians(mid_a + a_neck)), core_outer_r * math.sin(math.radians(mid_a + a_neck))),
            ]
            dt_poly = _safe_poly(Polygon(pts_dt))
            if dt_poly is not None:
                if hole_boss is not None:
                    dt_poly = _safe_poly(_safe_diff(dt_poly, hole_boss))
                if dt_poly is not None:
                    dovetail_geoms.append(dt_poly)
        dovetail_union = _safe_poly(_safe_union(dovetail_geoms)) if dovetail_geoms else None
        # Ensure zero overlap with solid_core_2d & zero razor-needle outer spikes
        rim_b_cut = _safe_poly(rim_b.buffer(0.02)) if rim_b is not None else None
        rim_a_skin = _safe_poly(_safe_diff(rim_skin_zone, rim_b_cut)) if (rim_skin_zone is not None and rim_b_cut is not None) else rim_skin_zone
        if hole_boss is not None:
            rim_a_skin = _safe_poly(_safe_union([g for g in (rim_a_skin, hole_boss) if g is not None]))
        solid_core_2d = _safe_poly(_safe_diff(core_base_disc, dovetail_union)) if dovetail_union is not None else core_base_disc
        rim_b_core = _safe_poly(_safe_union([g for g in (rim_b_skin, dovetail_union) if g is not None]))
        _add(s_rim_a, rim_a_skin, z_bot, z_top)
        _add(s_rim_b, rim_b_core, z_bot, z_top)
        core_diameter_mm = round(core_outer_r * 2.0, 1)
    else:
        # "eco": full edge-to-edge monolithic core spanning the ENTIRE chip cross-section!
        solid_core_2d = _safe_poly(_safe_diff(body_2d, hole_boss)) if hole_boss is not None else body_2d
        if hole_boss is not None:
            _add(s_rim_a, hole_boss, z_bot, z_top)
        core_diameter_mm = round(diameter, 1)

    # Cut optional internal cavity (NFC / Magnet / 1-Yuan Coin Counterweight) out of solid_core_2d
    active_cav_d = 0.0
    active_cav_h = 0.0
    eps = 1e-4
    if nfc_slot and (z_top - z_bot) + eps >= nfc_h + lh:
        active_cav_d, active_cav_h = nfc_d, nfc_h
    elif mag_slot and (z_top - z_bot) + eps >= mag_h + lh:
        active_cav_d, active_cav_h = mag_d, mag_h
    elif coin_slot and (z_top - z_bot) + eps >= coin_h + lh:
        active_cav_d, active_cav_h = coin_d, coin_h

    if active_cav_d > 0.0 and active_cav_h > 0.0:
        cav_z0 = snap_to_layer(z_bot + 0.5 * ((z_top - z_bot) - active_cav_h), lh)
        cav_z1 = snap_to_layer(cav_z0 + active_cav_h, lh)
        cav_hole = Point(0.0, 0.0).buffer(active_cav_d * 0.5, resolution=40)
        core_ring = _safe_poly(_safe_diff(solid_core_2d, cav_hole))
        _add(s_core, solid_core_2d, z_bot, cav_z0)
        _add(s_core, core_ring, cav_z0, cav_z1)
        _add(s_core, solid_core_2d, cav_z1, z_top)
        nfc_pause_z = round(cav_z1, 2)
    else:
        _add(s_core, solid_core_2d, z_bot, z_top)
        nfc_pause_z = None

    # --- Top (front) face center + graphics according to craft_mode ---
    if craft_mode == "emboss":
        # Flush inlay base + raised embossed top for tactile / filament-swap appeal
        _add_bg_with_optional_groove(s_base, front_bg, z_top, total_t, "top")
        for si, g in front_graphics.items():
            _add(si, g, z_top, total_t + relief_h)
        # Keep bottom face strictly flush on the print bed for perfect first-layer adhesion
        _add_bg_with_optional_groove(s_base, back_bg, 0.0, z_bot, "bottom")
        for si, g in back_graphics.items():
            _add(si, g, 0.0, z_bot)
    elif craft_mode == "deboss":
        # Carved recess on top (and optionally bottom shallow recess)
        deb_z_top = max(z_top + lh, total_t - relief_h)
        _add_bg_with_optional_groove(s_base, front_bg, z_top, total_t, "top")
        for si, g in front_graphics.items():
            _add(si, g, z_top, deb_z_top)
        deb_z_bot = min(z_bot - lh, relief_h)
        _add_bg_with_optional_groove(s_base, back_bg, 0.0, z_bot, "bottom")
        if deb_z_bot > 0.05:
            for si, g in back_graphics.items():
                _add(si, g, deb_z_bot, z_bot)
    else:
        # Flush inlay (default recommended — flat both sides, classic casino chip feel)
        _add_bg_with_optional_groove(s_base, front_bg, z_top, total_t, "top")
        for si, g in front_graphics.items():
            _add(si, g, z_top, total_t)
        _add_bg_with_optional_groove(s_base, back_bg, 0.0, z_bot, "bottom")
        for si, g in back_graphics.items():
            _add(si, g, 0.0, z_bot)

    # 4. Merge per slot & optionally tile multiple identical chips onto the plate
    single_slot_parts: Dict[int, Tuple[np.ndarray, np.ndarray]] = {}
    for si, pairs in slot_meshes.items():
        v, t = _merge_meshes(pairs)
        if len(t) > 0:
            single_slot_parts[si] = (v, t)

    gap = 4.0
    step_x = diameter + gap
    step_y = diameter + extra_top_y + gap
    offsets = compute_plate_positions(plate_count, step_x, step_y)

    parts: Dict[str, Tuple[np.ndarray, np.ndarray]] = {}
    part_colors: Dict[str, str] = {}
    used_slots: List[int] = []

    for si in sorted(single_slot_parts.keys()):
        sv, st = single_slot_parts[si]
        if len(offsets) == 1:
            pv, pt = sv, st
        else:
            tiled: List[Tuple[np.ndarray, np.ndarray]] = []
            for ox, oy in offsets:
                tv = sv.copy()
                tv[:, 0] += ox
                tv[:, 1] += oy
                tiled.append((tv, st))
            pv, pt = _merge_meshes(tiled)
        pname = f"slot_{si + 1}"
        parts[pname] = (pv, pt)
        part_colors[pname] = palette[si]
        used_slots.append(si)

    all_v, all_t = _merge_meshes(list(parts.values()))
    if len(all_v) > 0:
        bmin = all_v.min(axis=0)
        bmax = all_v.max(axis=0)
        bbox = [round(float(bmax[0] - bmin[0]), 2), round(float(bmax[1] - bmin[1]), 2), round(float(bmax[2] - bmin[2]), 2)]
    else:
        bbox = [0.0, 0.0, 0.0]

    # Honest realistic filament swap & print time estimates (single-nozzle purge overhead!)
    n_bot_layers = max(1, int(round(z_bot / lh)))
    n_top_layers = max(1, int(round((total_t - z_top) / lh)))
    n_core_layers = max(0, int(round((z_top - z_bot) / lh)))
    bot_colors = {s_rim_a if rim_a else s_base, s_rim_b if rim_b else s_base, s_ring if inner_ring else s_base, s_base} | set(back_graphics.keys())
    top_colors = {s_rim_a if rim_a else s_base, s_rim_b if rim_b else s_base, s_ring if inner_ring else s_base, s_base} | set(front_graphics.keys())
    n_bot_colors = max(1, len(bot_colors))
    n_top_colors = max(1, len(top_colors))
    full_core_colors = {s_rim_a if rim_a else s_core, s_rim_b if rim_b else s_core, s_core}
    n_core_colors = 1 if rim_mode == "eco" else max(1, len(full_core_colors))
    extra_emboss_layers = max(0, int(round(relief_h / lh))) if craft_mode == "emboss" else 0

    eco_swaps = max(
        0,
        n_bot_layers * max(0, n_bot_colors - 1)
        + (1 if (n_core_layers > 0 and s_core not in bot_colors) else 0)
        + max(0, n_top_layers - 1) * max(0, n_top_colors - 1)
        + (1 if n_top_colors > 1 else 0),
    )
    full_swaps = max(
        0,
        n_bot_layers * max(0, n_bot_colors - 1)
        + n_core_layers * max(0, len(full_core_colors) - 1)
        + max(0, n_top_layers - 1) * max(0, n_top_colors - 1)
        + (1 if n_top_colors > 1 else 0),
    )
    est_swaps = eco_swaps if rim_mode == "eco" else full_swaps
    if extra_emboss_layers > 0 and len(front_graphics) > 0:
        est_swaps += 1

    print_est = estimate_print_metrics(parts, layer_height=lh)
    # Realistic single-nozzle cut/purge overhead (~0.45g & ~1.2 min per color swap)
    flush_waste_g = round(est_swaps * 0.45, 1)
    per_chip_waste_g = round(flush_waste_g / max(1, plate_count), 2)
    base_min = float(print_est.get("estimated_minutes") or (plate_count * 4.5))
    est_minutes = round(max(4.0, base_min + est_swaps * 1.2), 0)
    print_est["estimated_minutes"] = est_minutes
    print_est["swap_count"] = est_swaps
    print_est["eco_swaps"] = eco_swaps
    print_est["full_swaps"] = full_swaps
    print_est["flush_waste_g"] = flush_waste_g
    print_est["per_chip_waste_g"] = per_chip_waste_g
    # Rough finished chip weight (PLA solid + optional 6.1g 1-yuan coin)
    vol_g = max(3.5, round(((math.pi * (radius ** 2) * total_t) / 1000.0) * 1.24, 1))
    print_est["single_chip_g"] = round(vol_g + (6.1 if coin_slot else 0.0), 1)
    print_est["total_filament_g"] = round(vol_g * plate_count + flush_waste_g, 1)

    # Bed fit check
    bed_size = 180.0 if printer_profile == "a1_mini" else 256.0
    bed_fit = (bbox[0] <= bed_size - 6.0) and (bbox[1] <= bed_size - 6.0)

    # Check if similar colors exist across used slots
    def _hex_to_rgb(h: str) -> Tuple[int, int, int]:
        s = h.lstrip("#")
        if len(s) != 6:
            return (128, 128, 128)
        return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))

    similar_pairs: List[Dict[str, Any]] = []
    for i in range(len(used_slots)):
        for j in range(i + 1, len(used_slots)):
            sa, sb = used_slots[i], used_slots[j]
            ra, ga, ba = _hex_to_rgb(palette[sa])
            rb, gb, bb = _hex_to_rgb(palette[sb])
            dist = math.sqrt((ra - rb) ** 2 + (ga - gb) ** 2 + (ba - bb) ** 2)
            if dist < 28.0:
                similar_pairs.append({
                    "slot_a": sa,
                    "slot_b": sb,
                    "color_a": palette[sa],
                    "color_b": palette[sb],
                    "distance": round(dist, 1),
                })

    pause_layer = (int(round(nfc_pause_z / lh)) + 1) if nfc_pause_z is not None else None
    pause_z_top = round(nfc_pause_z + lh, 2) if nfc_pause_z is not None else None
    active_cav_mode = "nfc" if nfc_slot else ("magnet" if mag_slot else ("coin" if coin_slot else "none"))
    ironing_enabled = (craft_mode == "flush")

    slicer_profile = {
        "layer_height": lh,
        "initial_layer_print_height": lh,
        "nozzle_mm": nozzle_mm,
        "wall_generator": "arachne" if abs(nozzle_mm - 0.2) < 0.05 else "classic",
        "detect_thin_wall": 1 if abs(nozzle_mm - 0.2) < 0.05 else 0,
        "enable_support": 0,
        "brim_type": "no_brim",
        "sparse_infill_density": "100%",
        "sparse_infill_pattern": "zig-zag",
        "wall_loops": 3,
        "top_shell_layers": 5,
        "bottom_shell_layers": 5,
        "ironing_type": "top" if ironing_enabled else "no ironing",
        "ironing_flow": "10%",
        "ironing_speed": "30",
        "back_plate_type": back_plate_type,
        "filament_color": palette[s_base],
        "filament_type": "PLA",
        "strand_width": 0.22 if abs(nozzle_mm - 0.2) < 0.05 else 0.60,
        "pause_z_mm": pause_z_top,
        "pause_layer": pause_layer,
        "cavity_mode": active_cav_mode,
        "flush_into_infill": 0,  # safe default so dark swaps don't bleed under light tops
    }

    return {
        "verts": all_v,
        "tris": all_t,
        "parts": parts,
        "part_colors": part_colors,
        "slot_palette": [palette[si] for si in sorted(single_slot_parts.keys())],
        "used_slots": used_slots,
        "stats": {
            "triangle_count": int(len(all_t)),
            "bbox_mm": bbox,
            "bed_size_mm": bed_size,
            "bed_fit": bed_fit,
            "plate_count": plate_count,
            "chip_centers": [[round(float(ox), 2), round(float(oy), 2), round(float(radius), 2)] for ox, oy in offsets],
            "safe_graphic_radius_mm": round(safe_r, 2),
            "r_inner_rim_mm": round(r_inner_rim, 2),
            "rim_mode": rim_mode,
            "core_diameter_mm": core_diameter_mm,
            "hole_reinforced": hole_reinforced,
            "hole_center_mm": list(hole_center) if hole_center else None,
            "hole_diameter_mm": round(hole_d, 2) if hole_poly is not None else 0.0,
            "core_z_mm": [round(z_bot, 2), round(z_top, 2)],
            "nfc_pause_z_mm": pause_z_top,
            "nfc_pause_layer": pause_layer,
            "cavity_diameter_mm": round(active_cav_d, 1),
            "cavity_height_mm": round(active_cav_h, 2),
            "cavity_mode": active_cav_mode,
            "ironing_enabled": ironing_enabled,
            "back_plate_type": back_plate_type,
            "chamfer_mm": round(chamfer_mm, 2),
            "edge_profile": edge_profile,
            "inner_groove_mm": round(groove_d, 2),
            "inlay_depth_mm": round(inlay_d, 2),
            "color_count": len(used_slots),
            "n_bot_colors": n_bot_colors,
            "n_top_colors": n_top_colors,
            "similar_color_pairs": similar_pairs,
            "print_estimate": print_est,
            "slicer_profile": slicer_profile,
        },
        "slicer_profile": slicer_profile,
    }
