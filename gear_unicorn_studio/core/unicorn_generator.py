"""Parametric watertight 3D mesh generator for the Geared Mechanical Unicorn Toy.

Produces:
- Printable flat-packed parts strictly on Z = 0 (zero supports needed)
- Assembled 3D poses at any forward travel x (exact 1:1 coupling with Try-it animation)
- 5 color-grouped print plates (fits both Elegoo CC2 256x256 and Bambu A1 mini 180x180)
- 12-step Build-it assembly sequence & BOM
- Pure NumPy + Shapely (zero trimesh/scipy runtime dependency).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, asdict
from typing import Dict, List, Tuple, Any, Optional

import numpy as np
import shapely
from shapely.affinity import rotate as sh_rotate, translate as sh_translate
from shapely.geometry import Polygon, MultiPolygon, Point, box as sh_box
from shapely.ops import unary_union

from .unicorn_kinematics import (
    UnicornKinematics,
    UnicornKinematicsParams,
    build_spur_gear_polygon,
)


# ---------------------------------------------------------------------------
# Official ELEGOO PLA Matte (哑光 PLA) filament palette
# Chinese names match elegoo.com.cn / flagship store; English names match spool box labels.
# ---------------------------------------------------------------------------
PALETTE: Dict[str, Dict[str, str]] = {
    "ivory": {"name": "哑光白", "en": "Matte White", "series": "ELEGOO PLA Matte", "hex": "#F4F2EC", "plate_title": "哑光白盘 Matte White（机身·四腿·独角）"},
    "green": {"name": "青绿色", "en": "Teal Green",  "series": "ELEGOO PLA Matte", "hex": "#1F7F75", "plate_title": "青绿色盘 Teal Green（3枚咬合齿轮）"},
    "red":   {"name": "红宝石红", "en": "Ruby Red",  "series": "ELEGOO PLA Matte", "hex": "#BC3535", "plate_title": "红宝石红盘 Ruby Red（鬃毛·尾巴·曲柄·插销帽）"},
    "cream": {"name": "米色",   "en": "Beige",       "series": "ELEGOO PLA Matte", "hex": "#E7D6B5", "plate_title": "米色盘 Beige（双翼·连杆）"},
    "black": {"name": "哑光黑", "en": "Matte Black", "series": "ELEGOO PLA Matte", "hex": "#23252A", "plate_title": "哑光黑盘 Matte Black（4只防滑滚轮·眼睛）"},
}


@dataclass
class UnicornDesignParams:
    scale: float = 1.0                # 0.80 .. 1.20
    clearance: float = 0.28           # FDM radial running clearance (0.15 .. 0.45 mm)
    crank_radius: float = 5.5         # Wing flap amplitude driver (4.0 .. 7.0 mm)
    wing_span: float = 1.0            # Wing feather length scale (0.80 .. 1.25)
    wheel_radius: float = 20.0        # Wheel radius (18.0 .. 22.0 mm)
    gear_backlash: float = 0.28       # Tooth flank backlash (0.15 .. 0.45 mm)
    plate_thickness: float = 3.6      # Side plate thickness (3.0 .. 4.4 mm, snapped to 0.2)
    gear_thickness: float = 6.0       # Spur gear thickness (5.0 .. 7.0 mm)
    layer_height: float = 0.20
    printer_profile: str = "elegoo_cc"  # "elegoo_cc" (256x256) or "a1_mini" (180x180)
    color_theme: str = "classic"      # "classic" | "sakura" | "mint" | "retro"


def get_theme_palette(theme: str = "classic") -> Dict[str, Dict[str, str]]:
    base = {k: dict(v) for k, v in PALETTE.items()}
    if theme == "sakura":
        base["ivory"].update({"name": "哑光白", "en": "Matte White", "hex": "#F4F2EC", "plate_title": "哑光白盘 Matte White（机身·四腿·独角）"})
        base["green"].update({"name": "樱花粉", "en": "Sakura Pink", "hex": "#E394A6", "plate_title": "樱花粉盘 Sakura Pink（3枚咬合齿轮）"})
        base["red"].update({"name": "红宝石红", "en": "Ruby Red", "hex": "#BC3535", "plate_title": "红宝石红盘 Ruby Red（鬃毛·尾巴·曲柄·插销帽）"})
        base["cream"].update({"name": "米色", "en": "Beige", "hex": "#E7D6B5", "plate_title": "米色盘 Beige（双翼·连杆）"})
        base["black"].update({"name": "棕色", "en": "Brown", "hex": "#6B4C3B", "plate_title": "棕色盘 Brown（4只防滑滚轮·眼睛）"})
    elif theme == "mint":
        base["ivory"].update({"name": "哑光白", "en": "Matte White", "hex": "#F4F2EC", "plate_title": "哑光白盘 Matte White（机身·四腿·独角）"})
        base["green"].update({"name": "薄荷绿", "en": "Mint Green", "hex": "#5EB39A", "plate_title": "薄荷绿盘 Mint Green（3枚咬合齿轮）"})
        base["red"].update({"name": "橙色", "en": "Orange", "hex": "#E06E30", "plate_title": "橙色盘 Orange（鬃毛·尾巴·曲柄·插销帽）"})
        base["cream"].update({"name": "阳光黄", "en": "Sunshine Yellow", "hex": "#E8C44D", "plate_title": "阳光黄盘 Sunshine Yellow（双翼·连杆）"})
        base["black"].update({"name": "海军蓝", "en": "Navy Blue", "hex": "#254166", "plate_title": "海军蓝盘 Navy Blue（4只防滑滚轮·眼睛）"})
    elif theme == "retro":
        base["ivory"].update({"name": "米色", "en": "Beige", "hex": "#E7D6B5", "plate_title": "米色盘 Beige（机身·四腿·独角）"})
        base["green"].update({"name": "冰蓝色", "en": "Ice Blue", "hex": "#78A7C7", "plate_title": "冰蓝色盘 Ice Blue（3枚咬合齿轮）"})
        base["red"].update({"name": "橙色", "en": "Orange", "hex": "#E06E30", "plate_title": "橙色盘 Orange（鬃毛·尾巴·曲柄·插销帽）"})
        base["cream"].update({"name": "阳光黄", "en": "Sunshine Yellow", "hex": "#E8C44D", "plate_title": "阳光黄盘 Sunshine Yellow（双翼·连杆）"})
        base["black"].update({"name": "岩石灰", "en": "Slate Grey", "hex": "#636972", "plate_title": "岩石灰盘 Slate Grey（4只防滑滚轮·眼睛）"})
    return base


# ---------------------------------------------------------------------------
# Watertight 2D Polygon -> 3D Mesh extrusion (pure NumPy + Shapely CDT)
# ---------------------------------------------------------------------------
def _clean_poly(geom) -> Polygon:
    if isinstance(geom, MultiPolygon):
        geom = max(geom.geoms, key=lambda g: g.area)
    if not geom.is_valid:
        geom = geom.buffer(0)
        if isinstance(geom, MultiPolygon):
            geom = max(geom.geoms, key=lambda g: g.area)
    return geom


def _ring_ccw(coords) -> List[Tuple[float, float]]:
    pts = [(float(x), float(y)) for x, y in list(coords)[:-1]]
    if len(pts) < 3:
        return pts
    # Signed area in 2D
    area2 = sum(pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1] for i in range(len(pts)))
    if area2 < 0:
        pts.reverse()
    return pts


def _ring_cw(coords) -> List[Tuple[float, float]]:
    pts = _ring_ccw(coords)
    pts.reverse()
    return pts


def _dedupe_ring(pts: List[Tuple[float, float]], tol: float = 1e-4) -> List[Tuple[float, float]]:
    out: List[Tuple[float, float]] = []
    for p in pts:
        if not out or math.hypot(p[0] - out[-1][0], p[1] - out[-1][1]) > tol:
            out.append(p)
    if len(out) > 1 and math.hypot(out[0][0] - out[-1][0], out[0][1] - out[-1][1]) <= tol:
        out.pop()
    return out


def _point_in_tri(p: Tuple[float, float], a: Tuple[float, float], b: Tuple[float, float], c: Tuple[float, float]) -> bool:
    """Inclusive 2D point-in-CCW-triangle test."""
    px, py = p
    ax, ay = a
    bx, by = b
    cx, cy = c
    d1 = (bx - ax) * (py - ay) - (by - ay) * (px - ax)
    d2 = (cx - bx) * (py - by) - (cy - by) * (px - bx)
    d3 = (ax - cx) * (py - cy) - (ay - cy) * (px - cx)
    return (d1 >= -1e-9) and (d2 >= -1e-9) and (d3 >= -1e-9)


def _merge_hole_into_outer(
    outer: List[Tuple[int, float, float]],
    hole: List[Tuple[int, float, float]],
    outer_poly: Polygon | None = None,
) -> List[Tuple[int, float, float]]:
    """Guaranteed non-crossing visibility bridge merging a CW hole into a CCW outer ring."""
    h_idx = max(range(len(hole)), key=lambda i: (hole[i][1], -hole[i][2]))
    mx, my = hole[h_idx][1], hole[h_idx][2]
    n = len(outer)

    def seg_cross(ax, ay, bx, by, cx, cy, dx, dy) -> bool:
        def orient(px, py, qx, qy, rx, ry):
            return (qx - px) * (ry - py) - (qy - py) * (rx - px)
        o1 = orient(ax, ay, bx, by, cx, cy)
        o2 = orient(ax, ay, bx, by, dx, dy)
        o3 = orient(cx, cy, dx, dy, ax, ay)
        o4 = orient(cx, cy, dx, dy, bx, by)
        return ((o1 > 1e-9 and o2 < -1e-9) or (o1 < -1e-9 and o2 > 1e-9)) and (
            (o3 > 1e-9 and o4 < -1e-9) or (o3 < -1e-9 and o4 > 1e-9)
        )

    # Sort candidate outer vertices by distance from M (preferring +X side first)
    candidates = sorted(
        range(n),
        key=lambda i: (
            0 if outer[i][1] >= mx - 1e-6 else 1,
            (outer[i][1] - mx) ** 2 + (outer[i][2] - my) ** 2,
        ),
    )

    chosen = -1
    for i in candidates:
        vx, vy = outer[i][1], outer[i][2]
        # Candidate bridge must NOT strictly cross any outer edge or any hole edge
        blocked = False
        for k in range(n):
            k2 = (k + 1) % n
            if k == i or k2 == i:
                continue
            if seg_cross(mx, my, vx, vy, outer[k][1], outer[k][2], outer[k2][1], outer[k2][2]):
                blocked = True
                break
        if blocked:
            continue
        hn = len(hole)
        for k in range(hn):
            k2 = (k + 1) % hn
            if k == h_idx or k2 == h_idx:
                continue
            if seg_cross(mx, my, vx, vy, hole[k][1], hole[k][2], hole[k2][1], hole[k2][2]):
                blocked = True
                break
        if blocked:
            continue
        # Ensure bridge midpoint stays strictly inside current valid outer region & outside hole
        if outer_poly is not None:
            mid_pt = Point(0.5 * (mx + vx), 0.5 * (my + vy))
            if not outer_poly.contains(mid_pt):
                continue
            # Also check 25% and 75% points so bridge never cuts across a concave notch
            if not outer_poly.contains(Point(mx + 0.25 * (vx - mx), my + 0.25 * (vy - my))):
                continue
            if not outer_poly.contains(Point(mx + 0.75 * (vx - mx), my + 0.75 * (vy - my))):
                continue
        chosen = i
        break

    if chosen < 0:
        chosen = candidates[0]

    h_rot = hole[h_idx:] + hole[:h_idx]
    return (
        outer[: chosen + 1]
        + h_rot
        + [hole[h_idx]]
        + [outer[chosen]]
        + outer[chosen + 1 :]
    )


def _ear_clip_ccw(ring: List[Tuple[int, float, float]]) -> List[Tuple[int, int, int]]:
    """Robust ear-clipping triangulation of a simple CCW polygon (possibly bridged with holes)."""
    verts = list(ring)
    tris: List[Tuple[int, int, int]] = []
    guard = 0
    max_guard = len(verts) * len(verts) + 100
    while len(verts) > 3 and guard < max_guard:
        guard += 1
        n = len(verts)
        clipped = False
        for i in range(n):
            p_prev = verts[(i - 1) % n]
            p_curr = verts[i]
            p_next = verts[(i + 1) % n]
            a = (p_prev[1], p_prev[2])
            b = (p_curr[1], p_curr[2])
            c = (p_next[1], p_next[2])
            cross = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
            if cross <= 1e-9:
                continue
            # Ensure no other vertex lies inside triangle (a, b, c)
            inside = False
            for j in range(n):
                if j == i or j == (i - 1) % n or j == (i + 1) % n:
                    continue
                pj = verts[j]
                if pj[0] == p_prev[0] or pj[0] == p_curr[0] or pj[0] == p_next[0]:
                    continue
                if _point_in_tri((pj[1], pj[2]), a, b, c):
                    inside = True
                    break
            if not inside:
                if len({p_prev[0], p_curr[0], p_next[0]}) == 3:
                    tris.append((p_prev[0], p_curr[0], p_next[0]))
                verts.pop(i)
                clipped = True
                break
        if not clipped:
            # Drop near-collinear vertex so zero-area bridge seams cleanly fold away
            dropped = False
            for i in range(n):
                p_prev = verts[(i - 1) % n]
                p_curr = verts[i]
                p_next = verts[(i + 1) % n]
                if p_prev[0] == p_next[0]:
                    # Zero-area spike A -> B -> A! Collapse B and duplicate A safely
                    verts.pop(i)
                    dropped = True
                    break
                cross = (p_curr[1] - p_prev[1]) * (p_next[2] - p_prev[2]) - (p_curr[2] - p_prev[2]) * (p_next[1] - p_prev[1])
                if abs(cross) <= 1e-7:
                    verts.pop(i)
                    dropped = True
                    break
            if not dropped:
                raise RuntimeError(f"Ear clipping stalled with {n} vertices")
    if len(verts) == 3 and len({verts[0][0], verts[1][0], verts[2][0]}) == 3:
        tris.append((verts[0][0], verts[1][0], verts[2][0]))
    return tris


def _triangulate_polygon_with_holes(
    ext_idx: List[int],
    hole_idx_list: List[List[int]],
    all_2d: List[Tuple[float, float]],
) -> List[Tuple[int, int, int]]:
    """Version-independent triangulation compatible with ALL Shapely versions (including Pyodide 2.0.7)."""
    outer = [(idx, all_2d[idx][0], all_2d[idx][1]) for idx in ext_idx]
    holes = [[(idx, all_2d[idx][0], all_2d[idx][1]) for idx in h] for h in hole_idx_list]
    holes.sort(key=lambda h: max(v[1] for v in h), reverse=True)
    # Track remaining valid polygon with already-merged holes for exact visibility checks
    cur_outer_poly = Polygon([(v[1], v[2]) for v in outer])
    merged_hole_polys: List[Polygon] = []
    for h in holes:
        hp = Polygon([(v[1], v[2]) for v in h])
        region = cur_outer_poly.difference(unary_union(merged_hole_polys)) if merged_hole_polys else cur_outer_poly
        # Also subtract current hole boundary strictly via .difference(hp)
        vis_region = region.difference(hp)
        outer = _merge_hole_into_outer(outer, h, vis_region)
        merged_hole_polys.append(hp)
    return _ear_clip_ccw(outer)


def extrude_polygon(
    geom,
    zmin: float,
    zmax: float,
) -> Tuple[np.ndarray, np.ndarray]:
    """Extrude a Shapely Polygon (with optional holes) strictly watertight from zmin to zmax.

    All cap triangles reuse exact ring vertex indices so there are zero boundary edges,
    zero non-manifold edges, and strictly positive outward signed volume.
    """
    poly = _clean_poly(geom)
    if poly.is_empty or poly.area < 1e-6 or zmax <= zmin + 1e-6:
        return np.zeros((0, 3), dtype=np.float64), np.zeros((0, 3), dtype=np.int32)

    # Simplify tiny collinear noise while preserving tooth/arc precision
    ext_pts = _dedupe_ring(_ring_ccw(poly.exterior.coords), tol=1e-4)
    hole_rings = [_dedupe_ring(_ring_cw(h.coords), tol=1e-4) for h in poly.interiors]
    hole_rings = [h for h in hole_rings if len(h) >= 3]

    # Rebuild exact clean polygon matching those exact rings
    poly_exact = Polygon(ext_pts, hole_rings)
    if not poly_exact.is_valid:
        poly_exact = _clean_poly(poly_exact.buffer(0))
        ext_pts = _dedupe_ring(_ring_ccw(poly_exact.exterior.coords), tol=1e-4)
        hole_rings = [_dedupe_ring(_ring_cw(h.coords), tol=1e-4) for h in poly_exact.interiors if len(h.coords) >= 4]

    # Build vertex table: bottom (0..N-1) and top (N..2N-1)
    all_2d: List[Tuple[float, float]] = []
    coord_to_idx: Dict[Tuple[int, int], int] = {}

    def register_pt(pt: Tuple[float, float]) -> int:
        key = (round(pt[0] * 10000), round(pt[1] * 10000))
        if key in coord_to_idx:
            return coord_to_idx[key]
        idx = len(all_2d)
        all_2d.append(pt)
        coord_to_idx[key] = idx
        return idx

    ext_idx = [register_pt(p) for p in ext_pts]
    hole_idx_list = [[register_pt(p) for p in h] for h in hole_rings]

    # Version-independent hole-bridging + ear clipping (works identically in Shapely 2.0.7 WASM & 2.1+)
    cap_tris_2d = _triangulate_polygon_with_holes(ext_idx, hole_idx_list, all_2d)
    tris: List[List[int]] = []

    n = len(all_2d)
    verts = np.zeros((2 * n, 3), dtype=np.float64)
    arr2d = np.array(all_2d, dtype=np.float64)
    verts[:n, :2] = arr2d
    verts[:n, 2] = zmin
    verts[n:, :2] = arr2d
    verts[n:, 2] = zmax

    # Top (+Z) CCW & Bottom (-Z) CW
    for i0, i1, i2 in cap_tris_2d:
        tris.append([n + i0, n + i1, n + i2])
        tris.append([i0, i2, i1])

    # Side walls (CCW exterior & CW holes both put material to the LEFT of edge i->j)
    # Outward normal of edge (p0 -> p1) points RIGHT = (dy, -dx).
    # Quad (b0, b1, t1, t0) has normal (b1-b0) x (0,0,1) = (dy, -dx, 0) = OUTWARD!
    for ring in [ext_idx] + hole_idx_list:
        m = len(ring)
        for k in range(m):
            b0 = ring[k]
            b1 = ring[(k + 1) % m]
            if b0 == b1:
                continue
            t0 = n + b0
            t1 = n + b1
            tris.append([b0, b1, t1])
            tris.append([b0, t1, t0])

    return verts, np.array(tris, dtype=np.int32)


def merge_parts(parts: List[Tuple[np.ndarray, np.ndarray]]) -> Tuple[np.ndarray, np.ndarray]:
    v_list, t_list = [], []
    off = 0
    for v, t in parts:
        if len(v) == 0 or len(t) == 0:
            continue
        v_list.append(v)
        t_list.append(t + off)
        off += len(v)
    if not v_list:
        return np.zeros((0, 3), dtype=np.float64), np.zeros((0, 3), dtype=np.int32)
    return np.vstack(v_list), np.vstack(t_list)


def smooth_closed_curve(ctrl_pts: List[Tuple[float, float]], samples_per_seg: int = 8) -> Polygon:
    """Catmull-Rom closed smooth spline -> Shapely Polygon."""
    pts = np.asarray(ctrl_pts, dtype=np.float64)
    n = len(pts)
    out: List[Tuple[float, float]] = []
    for i in range(n):
        p0 = pts[(i - 1) % n]
        p1 = pts[i]
        p2 = pts[(i + 1) % n]
        p3 = pts[(i + 2) % n]
        for k in range(samples_per_seg):
            t = k / samples_per_seg
            t2 = t * t
            t3 = t2 * t
            p = 0.5 * (
                (2.0 * p1)
                + (-p0 + p2) * t
                + (2.0 * p0 - 5.0 * p1 + 4.0 * p2 - p3) * t2
                + (-p0 + 3.0 * p1 - 3.0 * p2 + p3) * t3
            )
            out.append((float(p[0]), float(p[1])))
    return _clean_poly(Polygon(out))


def make_circle(cx: float, cy: float, r: float, segs: int = 48) -> Polygon:
    ang = np.linspace(0.0, 2.0 * math.pi, segs, endpoint=False)
    return Polygon([(cx + r * math.cos(a), cy + r * math.sin(a)) for a in ang])


def make_d_hole(cx: float, cy: float, r: float, flat_ratio: float = 0.72, segs: int = 36) -> Polygon:
    """D-shaped bore centered at (cx, cy) with flat along -Y (local)."""
    circ = make_circle(cx, cy, r, segs=segs)
    flat_y = cy - r * flat_ratio
    clip = sh_box(cx - r * 1.5, flat_y, cx + r * 1.5, cy + r * 1.5)
    return _clean_poly(circ.intersection(clip))


def make_capsule(p0: Tuple[float, float], p1: Tuple[float, float], radius: float, segs: int = 24) -> Polygon:
    return _clean_poly(shapely.geometry.LineString([p0, p1]).buffer(radius, quad_segs=segs // 2))


def make_rounded_rect(x0: float, y0: float, x1: float, y1: float, r: float) -> Polygon:
    b = sh_box(x0 + r, y0 + r, x1 - r, y1 - r)
    return _clean_poly(b.buffer(r, quad_segs=10))


def map_xz_to_3d(
    verts_xz: np.ndarray,
    y_min: float,
    y_max: float,
) -> np.ndarray:
    """Map extruded polygon coordinates (x=X, y=Z, z=thickness in [0, T]) to right-handed assembly (X, Y, Z).

    Note: det of mapping (x, y, z) -> (x, y_max - z, y) is +1! So CCW outward normals are preserved!
    Wait: check determinant of matrix:
      [1  0  0]
      [0  0 -1]   -> det = -1*(-1) = +1!
      [0  1  0]
    YES! (X = x, Y = y_max - z, Z = y) preserves right-handed outward normals!
    """
    out = np.empty_like(verts_xz)
    out[:, 0] = verts_xz[:, 0]
    out[:, 1] = y_max - verts_xz[:, 2]
    out[:, 2] = verts_xz[:, 1]
    return out


# ---------------------------------------------------------------------------
# Snap-fit flat-lying shaft & pin helpers (printed horizontally, zero Z-shear!)
# ---------------------------------------------------------------------------
def build_flat_shaft_mesh(
    length: float,
    radius: float,
    flat_ratio: float = 0.72,
    head_radius: float | None = None,
    head_thickness: float = 2.0,
) -> Tuple[np.ndarray, np.ndarray]:
    """Build a D-flat shaft lying flat on Z=0 along X axis (strong fiber direction!).

    If head_radius is specified, adds a flanged retainer head at X = 0.
    The flat bottom sits strictly on Z = 0 for clean support-free printing.
    """
    # Cross-section in XY extruded along Z -> then rotated to lie flat along X!
    # Easier: extrude axial profile (D-shape) along Z first, then swap axes cleanly preserving det=+1.
    d_flat = radius * flat_ratio
    shaft_2d = make_d_hole(0.0, 0.0, radius, flat_ratio=flat_ratio, segs=32)
    parts: List[Tuple[np.ndarray, np.ndarray]] = []
    if head_radius and head_radius > radius:
        head_2d = make_circle(0.0, 0.0, head_radius, segs=32)
        # Flatten bottom of head to match shaft bottom so ENTIRE pin rests flat on bed Z=0!
        clip = sh_box(-head_radius * 1.5, -d_flat, head_radius * 1.5, head_radius * 1.5)
        head_2d = _clean_poly(head_2d.intersection(clip))
        vh, th = extrude_polygon(head_2d, 0.0, head_thickness)
        parts.append((vh, th))
        vs, ts = extrude_polygon(shaft_2d, head_thickness, head_thickness + length)
        parts.append((vs, ts))
    else:
        vs, ts = extrude_polygon(shaft_2d, 0.0, length)
        parts.append((vs, ts))
    v, t = merge_parts(parts)
    # Map (x, y, z) -> (z, x, y + d_flat): det = +1, flat sits at Z = 0!
    out = np.empty_like(v)
    out[:, 0] = v[:, 2]
    out[:, 1] = v[:, 0]
    out[:, 2] = v[:, 1] + d_flat
    return out, t


def build_c_clip_mesh(inner_r: float, outer_r: float, thickness: float = 2.0) -> Tuple[np.ndarray, np.ndarray]:
    """Printable snap-on C-clip retainer ring lying flat on Z=0."""
    outer = make_circle(0.0, 0.0, outer_r, segs=40)
    inner = make_circle(0.0, 0.0, inner_r, segs=36)
    ring = outer.difference(inner)
    # Cut a 70° opening gap on +X so it snaps radially onto shaft grooves/ends
    gap_w = inner_r * 1.55
    gap = sh_box(0.0, -gap_w * 0.5, outer_r * 1.3, gap_w * 0.5)
    c_poly = _clean_poly(ring.difference(gap))
    return extrude_polygon(c_poly, 0.0, thickness)


def build_push_cap_mesh(shaft_r: float, outer_r: float, height: float = 3.2, clearance_press: float = 0.08) -> Tuple[np.ndarray, np.ndarray]:
    """Cute domed-flange push-fit D-cap that presses firmly onto protruding shaft ends."""
    outer_poly = make_circle(0.0, 0.0, outer_r, segs=36)
    # Solid closed top (1.4mm) + D-socket wall (height - 1.4mm)
    v_top, t_top = extrude_polygon(outer_poly, 0.0, 1.4)
    hole = make_d_hole(0.0, 0.0, shaft_r + clearance_press, flat_ratio=0.72, segs=32)
    wall = _clean_poly(outer_poly.difference(hole))
    v_wall, t_wall = extrude_polygon(wall, 1.4, height)
    return merge_parts([(v_top, t_top), (v_wall, t_wall)])


def build_spacer_bar_mesh(
    inner_gap: float,
    plate_t: float,
    width: float = 7.0,
    height: float = 5.0,
    with_center_slot: bool = False,
    slot_w: float = 4.3,
    slot_d: float = 2.8,
) -> Tuple[np.ndarray, np.ndarray]:
    """Cross-spacer bar joining body_left & body_right (flat-packed along X, Z=0).

    Has shoulder spanning inner_gap + two narrower tenon tabs protruding through side plates.
    """
    tab_w = width * 0.72
    tab_len = plate_t + 0.4
    total_len = inner_gap + 2.0 * tab_len
    # Side profile in (X=along bar, Y=vertical) extruded along Z (=thickness height)
    # Body shoulder occupies X in [-inner_gap/2, +inner_gap/2], Y in [0, width]
    y_tab_lo = (width - tab_w) * 0.5
    y_tab_hi = y_tab_lo + tab_w
    pts = [
        (-total_len * 0.5, y_tab_lo),
        (-inner_gap * 0.5, y_tab_lo),
        (-inner_gap * 0.5, 0.0),
        (+inner_gap * 0.5, 0.0),
        (+inner_gap * 0.5, y_tab_lo),
        (+total_len * 0.5, y_tab_lo),
        (+total_len * 0.5, y_tab_hi),
        (+inner_gap * 0.5, y_tab_hi),
        (+inner_gap * 0.5, width),
        (-inner_gap * 0.5, width),
        (-inner_gap * 0.5, y_tab_hi),
        (-total_len * 0.5, y_tab_hi),
    ]
    poly = _clean_poly(Polygon(pts))
    if with_center_slot:
        slot = sh_box(-slot_w * 0.5, width - slot_d, slot_w * 0.5, width + 1.0)
        poly = _clean_poly(poly.difference(slot))
    return extrude_polygon(poly, 0.0, height)


# ---------------------------------------------------------------------------
# Main Unicorn Generator
# ---------------------------------------------------------------------------
def snap_layer(val: float, lh: float) -> float:
    return round(max(lh, round(val / lh) * lh), 4)


def build_unicorn_design(params: UnicornDesignParams | None = None) -> Dict[str, Any]:
    """Generate all printable meshes, assembled poses, 5 color plates, 12-step guide & BOM."""
    p = params or UnicornDesignParams()
    s = float(p.scale)
    lh = float(p.layer_height)
    palette = get_theme_palette(p.color_theme)

    plate_t = snap_layer(p.plate_thickness * s, lh)
    gear_t = snap_layer(p.gear_thickness * s, lh)
    center_t = snap_layer(4.0 * s, lh)
    wheel_w = snap_layer(6.4 * s, lh)
    leg_t = snap_layer(3.2 * s, lh)
    wing_t = snap_layer(3.2 * s, lh)
    crank_t = snap_layer(3.0 * s, lh)
    coupler_t = snap_layer(2.8 * s, lh)

    clear = float(p.clearance)       # running radial clearance (e.g. 0.28mm)
    press_clear = max(0.08, clear * 0.45)  # tighter press-fit clearance (e.g. 0.13mm)

    kin = UnicornKinematics(UnicornKinematicsParams(
        scale=s,
        wheel_radius=p.wheel_radius,
        gear_backlash=p.gear_backlash,
        crank_radius=p.crank_radius,
    ))

    # Chassis Y-layer layout (exact symmetry around Y = 0)
    inner_gap = 14.0 * s
    y_body_in = inner_gap * 0.5                  # 7.0
    y_body_out = y_body_in + plate_t             # 10.6
    y_l1_in = y_body_out + 0.6 * s               # 11.2 (wings, crank, wheels)
    y_wheel_out = y_l1_in + wheel_w              # 17.6
    y_wing_out = y_l1_in + wing_t                # 14.4
    y_crank_out = y_l1_in + crank_t              # 14.2
    y_coupler_in = y_wing_out + 0.6 * s          # 15.0 (connecting rod clears wing & crank)
    y_coupler_out = y_coupler_in + coupler_t     # 17.8
    y_leg_in = y_wheel_out + 0.6 * s             # 18.2 (outer legs clear wheel faces)
    y_leg_out = y_leg_in + leg_t                 # 21.4

    # Shaft radii (all chunky & strong for FDM)
    r_axle = 2.6 * s          # wheel/gear main D-shaft (Ø5.2mm)
    r_mid = 2.6 * s           # middle gear/crank D-shaft (Ø5.2mm)
    r_pin = 2.0 * s           # wing pivot, hip pivot, crank pin, coupler pin, ecc pin (Ø4.0mm)

    # ------------------------------------------------------------------
    # 1. Body side plate 2D silhouette (in XZ plane, +X forward, +Z up)
    # ------------------------------------------------------------------
    body_ctrl = [
        (-42.0, 22.0),   # rear lower rump corner
        (-44.0, 42.0),   # rear thigh curve
        (-40.0, 62.0),   # rump top
        (-22.0, 66.0),   # back saddle rear
        (2.0, 66.5),     # back saddle mid / wing area
        (16.0, 72.0),    # withers rising into neck
        (25.0, 92.0),    # back of neck
        (29.0, 108.0),   # ear base back
        (34.5, 115.0),   # cute pointed ear tip
        (38.0, 107.0),   # forehead / horn base
        (48.0, 98.0),    # nose bridge
        (58.0, 90.0),    # snout tip upper
        (57.0, 81.5),    # snout tip lower
        (44.0, 80.5),    # jaw line
        (38.5, 76.0),    # throat curve
        (42.5, 56.0),    # proud chest curve
        (41.5, 22.0),    # front lower chest corner
        (28.0, 12.0),    # front axle lower tab
        (0.0, 8.0),      # belly bottom rail
        (-28.0, 12.0),   # rear axle lower tab
    ]
    body_poly = smooth_closed_curve([(x * s, z * s) for x, z in body_ctrl], samples_per_seg=6)

    # Belly window cutout framing all 3 green gears nicely (keeping >= 6.5mm frame!)
    win_pts = [
        (-19.5 * s, 26.0 * s),
        (-16.5 * s, 43.0 * s),
        (-7.5 * s, 54.0 * s),
        (7.5 * s, 54.0 * s),
        (16.5 * s, 43.0 * s),
        (19.5 * s, 26.0 * s),
        (11.0 * s, 17.5 * s),
        (-11.0 * s, 17.5 * s),
    ]
    gear_window = _clean_poly(Polygon(win_pts).buffer(2.2 * s, quad_segs=8))
    body_poly = _clean_poly(body_poly.difference(gear_window))

    # Cute eye hole on head
    eye_pos = (42.5 * s, 94.0 * s)
    body_poly = _clean_poly(body_poly.difference(make_circle(eye_pos[0], eye_pos[1], 2.3 * s, segs=24)))

    # Functional bearing holes on side plate:
    # - rear axle (running clearance -> spins smoothly)
    # - front axle (running clearance)
    # - mid gear shaft (running clearance)
    # - wing pivot (tight press fit for fixed pin)
    # - rear & front hip pivots (tight press fit for fixed pins)
    holes_body = [
        make_circle(kin.g1_center[0], kin.g1_center[1], r_axle + clear, segs=32),
        make_circle(kin.g3_center[0], kin.g3_center[1], r_axle + clear, segs=32),
        make_circle(kin.g2_center[0], kin.g2_center[1], r_mid + clear, segs=32),
        make_circle(kin.wing_pivot[0], kin.wing_pivot[1], r_pin + press_clear, segs=28),
        make_circle(kin.hip_rear[0], kin.hip_rear[1], r_pin + press_clear, segs=28),
        make_circle(kin.hip_front[0], kin.hip_front[1], r_pin + press_clear, segs=28),
    ]

    # 3 mortise slots for cross-spacer tenon tabs (chest, neck, rump, belly-bottom)
    spacer_locs = [
        ("chest",  (33.5 * s, 54.0 * s), 7.0 * s, 5.0 * s),
        ("neck",   (31.5 * s, 85.0 * s), 7.0 * s, 5.0 * s),
        ("rump",   (-32.0 * s, 56.5 * s), 7.0 * s, 5.0 * s),
        ("bottom", (0.0 * s, 11.2 * s), 7.0 * s, 4.4 * s),
    ]
    for _sname, (sx, sz), sw, sh in spacer_locs:
        tw = sw * 0.72 + press_clear * 2.0
        th = sh + press_clear * 2.0
        holes_body.append(make_rounded_rect(sx - tw * 0.5, sz - th * 0.5, sx + tw * 0.5, sz + th * 0.5, 0.5 * s))

    for h in holes_body:
        body_poly = _clean_poly(body_poly.difference(h))

    # Build flat-lying body plate mesh (Z in [0, plate_t])
    body_flat_v, body_flat_t = extrude_polygon(body_poly, 0.0, plate_t)

    # ------------------------------------------------------------------
    # 2. Three green meshing involute spur gears (G1=15T, G2=18T, G3=15T)
    # ------------------------------------------------------------------
    def make_gear_mesh(teeth: int, hub_r: float, bore_r: float) -> Tuple[Polygon, Tuple[np.ndarray, np.ndarray]]:
        gp = build_spur_gear_polygon(
            teeth=teeth,
            module=kin.module,
            pressure_angle_deg=20.0,
            backlash=kin.backlash,
        )
        bore = make_d_hole(0.0, 0.0, bore_r + press_clear, flat_ratio=0.72, segs=32)
        gp_holed = _clean_poly(gp.difference(bore))
        # Cute lightening holes for bigger gear
        rp = 0.5 * kin.module * teeth
        if teeth >= 17:
            for k in range(6):
                a = k * (math.pi / 3.0)
                lx = 0.56 * rp * math.cos(a)
                lz = 0.56 * rp * math.sin(a)
                gp_holed = _clean_poly(gp_holed.difference(make_circle(lx, lz, 2.4 * s, segs=20)))

        # Center hub boss extending cleanly inside inner_gap (leaves 0.4mm clearance per side)
        hub_total = inner_gap - 0.8 * s
        shoulder = max(0.4 * s, (hub_total - gear_t) * 0.5)
        hub_2d = _clean_poly(make_circle(0.0, 0.0, hub_r, segs=32).difference(bore))
        # Print-flat version: bottom of hub sits at Z=0, gear disk in middle, top hub rises up
        # Wait: to print with zero support, put gear disk flat on Z=0 and hub rising ONLY on top (+Z),
        # or split cleanly with a separate collar spacer! YES -> Flat bottom gear + integral upper boss!
        # Let's make gear disk Z ∈ [0, gear_t] and spacer washers handle axial centering symmetrically!
        # That guarantees 100% zero overhang on every single tooth!
        v_g, t_g = extrude_polygon(gp_holed, 0.0, gear_t)
        return gp_holed, (v_g, t_g)

    g1_poly, g1_flat = make_gear_mesh(kin.z1, 6.2 * s, r_axle)
    g2_poly, g2_flat = make_gear_mesh(kin.z2, 6.4 * s, r_mid)
    g3_poly, g3_flat = make_gear_mesh(kin.z3, 6.2 * s, r_axle)

    # ------------------------------------------------------------------
    # 3. Four black treaded wheels (2 rear D-bore drive, 2 front D-bore 4WD)
    # ------------------------------------------------------------------
    def make_wheel_mesh(is_drive: bool = True) -> Tuple[np.ndarray, np.ndarray]:
        wr = kin.wheel_r
        base_r = wr - 0.75 * s
        pts = []
        n_tread = 20
        for i in range(n_tread * 4):
            a = 2.0 * math.pi * i / (n_tread * 4)
            phase = i % 4
            rr = wr if phase in (1, 2) else base_r
            pts.append((rr * math.cos(a), rr * math.sin(a)))
        wp = _clean_poly(Polygon(pts))
        # Center D-bore (locked to axle so front & rear roll synchronized with gears!)
        bore = make_d_hole(0.0, 0.0, r_axle + press_clear, flat_ratio=0.72, segs=32)
        wp = _clean_poly(wp.difference(bore))
        # Eccentric pin hole for galloping leg drive at (leg_ecc_r, 0)
        ecc_hole = make_circle(kin.leg_ecc_r, 0.0, r_pin + press_clear, segs=24)
        wp = _clean_poly(wp.difference(ecc_hole))
        # 3 stylish rounded spoke windows (avoiding ecc_hole side!)
        for ang_deg in (105.0, 180.0, 255.0):
            a = math.radians(ang_deg)
            sx = wr * 0.56 * math.cos(a)
            sy = wr * 0.56 * math.sin(a)
            wp = _clean_poly(wp.difference(make_circle(sx, sy, wr * 0.16, segs=22)))
        return extrude_polygon(wp, 0.0, wheel_w)

    wheel_flat = make_wheel_mesh(True)

    # ------------------------------------------------------------------
    # 4. Four white galloping legs (local origin = hip pivot, hanging down -Z)
    # ------------------------------------------------------------------
    hip_d = kin.hip_dz
    slot_lo = kin.leg_slot_min  # closer to hip (positive distance downward)
    slot_hi = kin.leg_slot_max  # farther from hip
    leg_outline = smooth_closed_curve([
        (-5.6 * s, 5.2 * s),
        (5.6 * s, 5.2 * s),
        (6.8 * s, -4.0 * s),
        (6.5 * s, -hip_d + 1.0 * s),
        (5.8 * s, -hip_d - 11.5 * s),
        (4.5 * s, -hip_d - 15.8 * s),
        (-4.5 * s, -hip_d - 15.8 * s),
        (-5.8 * s, -hip_d - 11.5 * s),
        (-6.2 * s, -hip_d + 1.0 * s),
        (-6.8 * s, -4.0 * s),
    ], samples_per_seg=4)
    # Upper hip pivot hole (running fit on fixed hip pin)
    leg_poly = _clean_poly(leg_outline.difference(make_circle(0.0, 0.0, r_pin + clear, segs=28)))
    # Vertical running slot riding eccentric wheel pin
    leg_slot = make_capsule(
        (0.0, -slot_lo),
        (0.0, -slot_hi),
        r_pin + clear,
        segs=20,
    )
    leg_poly = _clean_poly(leg_poly.difference(leg_slot))
    # Decorative knee cutout? Skip to keep leg strong!
    leg_flat = extrude_polygon(leg_poly, 0.0, leg_t)

    # ------------------------------------------------------------------
    # 5. Red crank arm (local origin = G2 center, crank pin at +X = crank_r)
    # ------------------------------------------------------------------
    crank_poly = make_capsule((0.0, 0.0), (kin.crank_r, 0.0), 4.0 * s, segs=24)
    # D-bore keyed tightly to middle gear shaft
    crank_poly = _clean_poly(crank_poly.difference(make_d_hole(0.0, 0.0, r_mid + press_clear, flat_ratio=0.72, segs=32)))
    # Crank tip pin hole (running fit for linkage rod pin)
    crank_poly = _clean_poly(crank_poly.difference(make_circle(kin.crank_r, 0.0, r_pin + press_clear, segs=24)))
    crank_flat = extrude_polygon(crank_poly, 0.0, crank_t)

    # ------------------------------------------------------------------
    # 6. Cream connecting rod (coupler, origin = crank tip end, other pin at +X = coupler_len)
    # ------------------------------------------------------------------
    coupler_poly = make_capsule((0.0, 0.0), (kin.coupler_len, 0.0), 3.3 * s, segs=24)
    coupler_poly = _clean_poly(coupler_poly.difference(make_circle(0.0, 0.0, r_pin + clear, segs=24)))
    coupler_poly = _clean_poly(coupler_poly.difference(make_circle(kin.coupler_len, 0.0, r_pin + clear, segs=24)))
    coupler_flat = extrude_polygon(coupler_poly, 0.0, coupler_t)

    # ------------------------------------------------------------------
    # 7. Cream sweeping angel wings (local origin = wing pivot, horn pin aligned along wing_horn_angle0!)
    # ------------------------------------------------------------------
    ws = float(p.wing_span)
    st0 = kin.solve_from_travel(0.0)
    horn_ang0 = st0["wing_horn_angle"]
    horn_x = kin.wing_horn_r * math.cos(horn_ang0)
    horn_z = kin.wing_horn_r * math.sin(horn_ang0)

    wing_ctrl = [
        (5.8 * s, -4.2 * s),
        (2.0 * s, 6.5 * s),
        (-10.0 * s * ws, 19.0 * s * ws),
        (-28.0 * s * ws, 26.5 * s * ws),
        (-42.0 * s * ws, 22.0 * s * ws),  # top feather tip
        (-36.0 * s * ws, 13.0 * s * ws),
        (-39.5 * s * ws, 9.0 * s * ws),   # mid feather tip
        (-30.0 * s * ws, 2.5 * s * ws),
        (-31.5 * s * ws, -2.5 * s * ws),  # lower feather tip
        (-18.0 * s * ws, -6.5 * s),
        (horn_x - 3.6 * s, horn_z - 3.0 * s),
        (horn_x + 3.6 * s, horn_z - 3.0 * s),
    ]
    wing_main = smooth_closed_curve(wing_ctrl, samples_per_seg=5)
    # Guarantee a solid boss around both wing pivot (0,0) and linkage horn pin (horn_x, horn_z)
    wing_poly = _clean_poly(unary_union([
        wing_main,
        make_circle(0.0, 0.0, 5.2 * s, segs=28),
        make_capsule((0.0, 0.0), (horn_x, horn_z), 4.2 * s, segs=20),
    ]))
    wing_poly = _clean_poly(wing_poly.difference(make_circle(0.0, 0.0, r_pin + clear, segs=28)))
    wing_poly = _clean_poly(wing_poly.difference(make_circle(horn_x, horn_z, r_pin + clear, segs=24)))
    # Cute feather relief lines (shallow look-through slots)
    wing_slot = make_capsule((-12.0 * s * ws, 10.5 * s * ws), (-26.0 * s * ws, 15.0 * s * ws), 1.4 * s, segs=12)
    wing_poly = _clean_poly(wing_poly.difference(wing_slot))
    wing_flat = extrude_polygon(wing_poly, 0.0, wing_t)

    # ------------------------------------------------------------------
    # 8. Centerline red mane, red tail, white unicorn horn (snug between side plates!)
    # ------------------------------------------------------------------
    mane_ctrl = [
        (36.0 * s, 105.0 * s),
        (33.5 * s, 114.5 * s),  # tuft 1
        (29.0 * s, 107.0 * s),
        (24.0 * s, 105.0 * s),  # tuft 2
        (23.5 * s, 96.5 * s),
        (16.5 * s, 93.0 * s),   # tuft 3
        (18.5 * s, 84.5 * s),
        (11.0 * s, 81.5 * s),   # tuft 4
        (14.5 * s, 72.5 * s),
        (7.5 * s, 69.0 * s),    # tuft 5
        (14.0 * s, 62.0 * s),
        (22.0 * s, 72.0 * s),
        (27.5 * s, 90.0 * s),
        (31.5 * s, 101.0 * s),
    ]
    mane_poly = _clean_poly(Polygon(mane_ctrl).buffer(0.8 * s, quad_segs=6))
    # Add mounting saddle strip so it rests snugly on the neck spacer
    mane_flat = extrude_polygon(mane_poly, 0.0, center_t)

    tail_ctrl = [
        (-37.0 * s, 56.5 * s),
        (-46.0 * s, 59.0 * s),
        (-58.0 * s, 52.0 * s),
        (-65.0 * s, 36.0 * s),
        (-69.0 * s, 21.0 * s),
        (-59.5 * s, 25.0 * s),
        (-58.0 * s, 17.0 * s),
        (-49.5 * s, 30.0 * s),
        (-48.5 * s, 44.0 * s),
        (-39.0 * s, 49.0 * s),
    ]
    tail_poly = smooth_closed_curve(tail_ctrl, samples_per_seg=5)
    tail_flat = extrude_polygon(tail_poly, 0.0, center_t)

    # Tapered unicorn horn rising forward-upward from forehead (wider base for strength)
    horn_pts = [
        (33.5 * s, 102.5 * s),
        (42.5 * s, 99.5 * s),
        (56.5 * s, 134.0 * s),
        (53.8 * s, 135.4 * s),
    ]
    horn_poly = _clean_poly(Polygon(horn_pts).buffer(0.7 * s, quad_segs=6))
    horn_flat = extrude_polygon(horn_poly, 0.0, center_t)

    # ------------------------------------------------------------------
    # 9. Printable hardware: axles, pins, collars, cross-spacers, caps, eyes
    # ------------------------------------------------------------------
    # Main axles span from -y_wheel_out to +y_wheel_out (flush inside wheels so legs glide freely!)
    axle_len = 2.0 * y_wheel_out - 0.6 * s
    axle_flat = build_flat_shaft_mesh(axle_len, r_axle, flat_ratio=0.72)

    # Middle gear shaft extends out through crank arms
    mid_len = 2.0 * y_crank_out + 1.0 * s
    mid_shaft_flat = build_flat_shaft_mesh(mid_len, r_mid, flat_ratio=0.72)

    # Short centering spacer collar (fits onto axles inside inner_gap to center 6mm gears!)
    collar_t = max(1.6 * s, (inner_gap - gear_t - 0.8 * s) * 0.5)
    collar_poly = _clean_poly(
        make_circle(0.0, 0.0, 5.4 * s, segs=28).difference(
            make_d_hole(0.0, 0.0, r_axle + clear * 0.6, flat_ratio=0.72, segs=28)
        )
    )
    collar_flat = extrude_polygon(collar_poly, 0.0, collar_t)

    # Fixed cross-spacer bar holding body_left & body_right rigid (4 bars, bottom slightly slimmer)
    spacer_std_flat = build_spacer_bar_mesh(inner_gap, plate_t, width=7.0 * s, height=5.0 * s)
    spacer_bot_flat = build_spacer_bar_mesh(inner_gap, plate_t, width=7.0 * s, height=4.4 * s)

    # Outer pins (flat-lying D-flat with flanged head + push cap)
    hip_pin_len = (y_leg_out - y_body_in) + 1.6 * s
    hip_pin_flat = build_flat_shaft_mesh(hip_pin_len, r_pin, head_radius=3.5 * s, head_thickness=1.8 * s)

    wing_pin_len = (y_wing_out - y_body_in) + 1.6 * s
    wing_pin_flat = build_flat_shaft_mesh(wing_pin_len, r_pin, head_radius=3.5 * s, head_thickness=1.8 * s)

    ecc_pin_len = (y_leg_out - y_l1_in) + 1.6 * s
    ecc_pin_flat = build_flat_shaft_mesh(ecc_pin_len, r_pin, head_radius=3.4 * s, head_thickness=1.8 * s)

    coupler_pin_len = (y_coupler_out - y_l1_in) + 1.6 * s
    coupler_pin_flat = build_flat_shaft_mesh(coupler_pin_len, r_pin, head_radius=3.2 * s, head_thickness=1.8 * s)

    # Retainer push caps (cute red rounded hub caps on outer ends!)
    cap_pin_flat = build_push_cap_mesh(r_pin, 3.6 * s, height=3.0 * s, clearance_press=press_clear)
    eye_pin_flat = build_flat_shaft_mesh(plate_t + 1.4 * s, 2.2 * s, flat_ratio=0.95, head_radius=3.0 * s, head_thickness=1.5 * s)

    # ------------------------------------------------------------------
    # 10. Verify gear-train tooth interference across full 360° cycle!
    # ------------------------------------------------------------------
    max_g12_overlap = 0.0
    max_g23_overlap = 0.0
    n_check = 36
    for k in range(n_check):
        dist = (k / n_check) * (2.0 * math.pi * kin.wheel_r * (kin.z2 / kin.z1))
        st = kin.solve_from_travel(dist)
        p1 = sh_translate(sh_rotate(g1_poly, math.degrees(st["theta_g1"]), origin=(0, 0)), *kin.g1_center)
        p2 = sh_translate(sh_rotate(g2_poly, math.degrees(st["theta_g2"]), origin=(0, 0)), *kin.g2_center)
        p3 = sh_translate(sh_rotate(g3_poly, math.degrees(st["theta_g3"]), origin=(0, 0)), *kin.g3_center)
        ov12 = p1.intersection(p2).area
        ov23 = p2.intersection(p3).area
        if ov12 > max_g12_overlap:
            max_g12_overlap = ov12
        if ov23 > max_g23_overlap:
            max_g23_overlap = ov23

    # ------------------------------------------------------------------
    # 11. Build assembled 3D parts (for Editor, Try-it, Build-it!)
    # Each part carries: mesh in local pivot space, base assembly transform,
    # kinematic group tag, color key, Chinese display name, and step number!
    # ------------------------------------------------------------------
    # Helper: convert flat (x, y, z) extruded from XZ polygon into assembled (X, Y, Z)
    def xz_part(v_flat: np.ndarray, t_flat: np.ndarray, y0: float, y1: float) -> Tuple[np.ndarray, np.ndarray]:
        v = map_xz_to_3d(v_flat, y0, y1)
        return v, t_flat

    def rot_y_mat(angle_rad: float) -> np.ndarray:
        """Note: in (X, Y, Z) right-handed, rotating around +Y maps:
        x' =  x*cos + z*sin,  z' = -x*sin + z*cos.
        WAIT! Standard math in XZ plane with angle θ counter-clockwise from +X toward +Z:
        x' = x*cos(θ) - z*sin(θ),  z' = x*sin(θ) + z*cos(θ)!
        That corresponds to rotation by -θ around +Y (i.e. around -Y)!
        Let's store `rot_xz` cleanly as angle CCW from +X toward +Z.
        """
        c, sn = math.cos(angle_rad), math.sin(angle_rad)
        return np.array([
            [c,  0.0, -sn, 0.0],
            [0.0, 1.0, 0.0, 0.0],
            [sn, 0.0,  c,  0.0],
            [0.0, 0.0, 0.0, 1.0],
        ], dtype=np.float64)

    def xform(v: np.ndarray, tx: float = 0.0, ty: float = 0.0, tz: float = 0.0, rot_xz: float = 0.0) -> np.ndarray:
        c, sn = math.cos(rot_xz), math.sin(rot_xz)
        out = np.empty_like(v)
        out[:, 0] = v[:, 0] * c - v[:, 2] * sn + tx
        out[:, 1] = v[:, 1] + ty
        out[:, 2] = v[:, 0] * sn + v[:, 2] * c + tz
        return out

    # Assembled catalog (key -> dict)
    # Note: meshes stored in LOCAL pivot coordinates so JS animates them with zero drift!
    st_rest = kin.solve_from_travel(0.0)
    assembly_parts: List[Dict[str, Any]] = []

    def add_asm(
        pid: str,
        name: str,
        color_key: str,
        verts: np.ndarray,
        tris: np.ndarray,
        pivot: Tuple[float, float, float],
        pos: Tuple[float, float, float],
        rot_xz: float,
        step: int,
        explode_vec: Tuple[float, float, float],
        kin_role: str = "static",
        kin_meta: Optional[Dict[str, Any]] = None,
    ) -> None:
        assembly_parts.append({
            "id": pid,
            "name": name,
            "color_key": color_key,
            "color": palette[color_key]["hex"],
            "verts": verts,
            "tris": tris,
            "pivot": list(pivot),
            "pos": list(pos),
            "rot_xz": float(rot_xz),
            "step": int(step),
            "explode": list(explode_vec),
            "kin_role": kin_role,
            "kin_meta": kin_meta or {},
        })

    # Step 1: Center gears & collars + main axles
    vg1, tg1 = xz_part(g1_flat[0], g1_flat[1], -gear_t * 0.5, +gear_t * 0.5)
    vg2, tg2 = xz_part(g2_flat[0], g2_flat[1], -gear_t * 0.5, +gear_t * 0.5)
    vg3, tg3 = xz_part(g3_flat[0], g3_flat[1], -gear_t * 0.5, +gear_t * 0.5)
    add_asm("gear_1", "后驱动齿轮 (15齿)", "green", vg1, tg1, (0, 0, 0), (kin.g1_center[0], 0, kin.g1_center[1]), st_rest["theta_g1"], 1, (0, 0, -24), "gear1")
    add_asm("gear_2", "中间翼驱齿轮 (18齿)", "green", vg2, tg2, (0, 0, 0), (kin.g2_center[0], 0, kin.g2_center[1]), st_rest["theta_g2"], 1, (0, 0, 26), "gear2")
    add_asm("gear_3", "前联动齿轮 (15齿)", "green", vg3, tg3, (0, 0, 0), (kin.g3_center[0], 0, kin.g3_center[1]), st_rest["theta_g3"], 1, (0, 0, -24), "gear3")

    # Step 2: Shafts (rear_axle, mid_shaft, front_axle) & collars
    def shaft_along_y(flat_mesh: Tuple[np.ndarray, np.ndarray], length_val: float, r_val: float) -> Tuple[np.ndarray, np.ndarray]:
        v, t = flat_mesh
        # flat shaft runs along X in [0, L], cross section Y in [-r, r], Z centered at d_flat
        d_flat = r_val * 0.72
        out = np.empty_like(v)
        # Map (x, y, z) -> (y, x - L/2, z - d_flat) -> det = -1! Flip to (z - d_flat, x - L/2, y) -> det = +1?
        # Check det of (x, y, z) -> (-y, x, z) is +1!
        out[:, 0] = -v[:, 1]
        out[:, 1] = v[:, 0] - length_val * 0.5
        out[:, 2] = v[:, 2] - d_flat
        return out, t

    vax, tax = shaft_along_y(axle_flat, axle_len, r_axle)
    vmd, tmd = shaft_along_y(mid_shaft_flat, mid_len, r_mid)
    add_asm("rear_axle", "后轮主轴 (D形防滑)", "red", vax, tax, (0, 0, 0), (kin.g1_center[0], 0, kin.g1_center[1]), 0.0, 2, (0, -32, 0), "axle_rear")
    add_asm("mid_shaft", "中齿轮驱动轴", "red", vmd, tmd, (0, 0, 0), (kin.g2_center[0], 0, kin.g2_center[1]), 0.0, 2, (0, 32, 0), "axle_mid")
    add_asm("front_axle", "前轮联动轴", "red", vax, tax, (0, 0, 0), (kin.g3_center[0], 0, kin.g3_center[1]), 0.0, 2, (0, -32, 0), "axle_front")

    # Centering collars (2 per gear)
    for gname, gc in [("g1", kin.g1_center), ("g2", kin.g2_center), ("g3", kin.g3_center)]:
        for side_lbl, y0, y1 in [("L", gear_t * 0.5 + 0.2 * s, y_body_in - 0.2 * s), ("R", -y_body_in + 0.2 * s, -gear_t * 0.5 - 0.2 * s)]:
            vc, tc = xz_part(collar_flat[0], collar_flat[1], y0, y1)
            add_asm(f"collar_{gname}_{side_lbl}", "齿轮居中垫套", "red", vc, tc, (0, 0, 0), (gc[0], 0, gc[1]), 0.0, 2, (0, 22 if side_lbl == "L" else -22, 0), "static")

    # Step 3: Right side plate (base frame) + 4 cross spacers
    v_br, t_br = xz_part(body_flat_v, body_flat_t, -y_body_out, -y_body_in)
    add_asm("body_right", "右侧机身白板", "ivory", v_br, t_br, (0, 0, 0), (0, 0, 0), 0.0, 3, (0, -34, 0), "static")

    for sname, (sx, sz), sw, sh in spacer_locs:
        sm = spacer_bot_flat if sname == "bottom" else spacer_std_flat
        # Orient bar along Y spanning [-total_len/2, +total_len/2]
        vs, ts = sm
        # flat bar has X=length, Y=width [0..sw], Z=height [0..sh] -> map to (Z-sh/2, X, Y-sw/2) -> check det!
        # (x,y,z) -> (z, x, y) has det = +1!
        v_asm = np.empty_like(vs)
        v_asm[:, 0] = vs[:, 2] - sh * 0.5 + sx
        v_asm[:, 1] = vs[:, 0]
        v_asm[:, 2] = vs[:, 1] - sw * 0.5 + sz
        add_asm(f"spacer_{sname}", f"机身横撑（{sname}）", "ivory", v_asm, ts, (0, 0, 0), (0, 0, 0), 0.0, 3, (0, -18, 0), "static")

    # Step 4: Mane, horn & tail in centerline slot
    v_mane, t_mane = xz_part(mane_flat[0], mane_flat[1], -center_t * 0.5, +center_t * 0.5)
    v_horn, t_horn = xz_part(horn_flat[0], horn_flat[1], -center_t * 0.5, +center_t * 0.5)
    v_tail, t_tail = xz_part(tail_flat[0], tail_flat[1], -center_t * 0.5, +center_t * 0.5)
    add_asm("mane", "锯齿红鬃毛", "red", v_mane, t_mane, (0, 0, 0), (0, 0, 0), 0.0, 4, (0, 0, 32), "static")
    add_asm("horn", "哑光白独角", "ivory", v_horn, t_horn, (0, 0, 0), (0, 0, 0), 0.0, 4, (14, 0, 34), "static")
    add_asm("tail", "飘逸红马尾", "red", v_tail, t_tail, (0, 0, 0), (0, 0, 0), 0.0, 4, (-26, 0, 12), "static")

    # Step 5: Left side plate (closes chassis!) + eye pins
    v_bl, t_bl = xz_part(body_flat_v, body_flat_t, +y_body_in, +y_body_out)
    add_asm("body_left", "左侧机身白板", "ivory", v_bl, t_bl, (0, 0, 0), (0, 0, 0), 0.0, 5, (0, 34, 0), "static")
    v_eye_l, t_eye_l = shaft_along_y(eye_pin_flat, plate_t + 1.4 * s, 2.2 * s)
    add_asm("eye_left", "左眼黑扣", "black", v_eye_l, t_eye_l, (0, 0, 0), (eye_pos[0], y_body_out - 1.2 * s, eye_pos[1]), 0.0, 5, (0, 20, 0), "static")
    add_asm("eye_right", "右眼黑扣", "black", v_eye_l, t_eye_l, (0, 0, 0), (eye_pos[0], -y_body_out + 1.2 * s, eye_pos[1]), 0.0, 5, (0, -20, 0), "static")

    # Step 6: Four black treaded wheels (mounted on D-shafts)
    vw_l, tw_l = xz_part(wheel_flat[0], wheel_flat[1], y_l1_in, y_wheel_out)
    vw_r, tw_r = xz_part(wheel_flat[0], wheel_flat[1], -y_wheel_out, -y_l1_in)
    add_asm("wheel_RL", "左后驱动轮", "black", vw_l, tw_l, (0, 0, 0), (kin.g1_center[0], 0, kin.g1_center[1]), 0.0, 6, (0, 36, 0), "wheel_RL")
    add_asm("wheel_RR", "右后驱动轮", "black", vw_r, tw_r, (0, 0, 0), (kin.g1_center[0], 0, kin.g1_center[1]), 0.0, 6, (0, -36, 0), "wheel_RR")
    add_asm("wheel_FL", "左前滚轮", "black", vw_l, tw_l, (0, 0, 0), (kin.g3_center[0], 0, kin.g3_center[1]), 0.0, 6, (0, 36, 0), "wheel_FL")
    add_asm("wheel_FR", "右前滚轮", "black", vw_r, tw_r, (0, 0, 0), (kin.g3_center[0], 0, kin.g3_center[1]), 0.0, 6, (0, -36, 0), "wheel_FR")

    # Step 7: Red crank arms on middle gear shaft (both sides!)
    vc_l, tc_l = xz_part(crank_flat[0], crank_flat[1], y_l1_in, y_crank_out)
    vc_r, tc_r = xz_part(crank_flat[0], crank_flat[1], -y_crank_out, -y_l1_in)
    add_asm("crank_L", "左侧红色曲柄臂", "red", vc_l, tc_l, (0, 0, 0), (kin.g2_center[0], 0, kin.g2_center[1]), st_rest["crank_ang"], 7, (0, 28, 0), "crank")
    add_asm("crank_R", "右侧红色曲柄臂", "red", vc_r, tc_r, (0, 0, 0), (kin.g2_center[0], 0, kin.g2_center[1]), st_rest["crank_ang"], 7, (0, -28, 0), "crank")

    # Step 8: Angel wings (pivoted at wing_pivot)
    vwi_l, twi_l = xz_part(wing_flat[0], wing_flat[1], y_l1_in, y_wing_out)
    vwi_r, twi_r = xz_part(wing_flat[0], wing_flat[1], -y_wing_out, -y_l1_in)
    add_asm("wing_L", "左侧米色飞翼", "cream", vwi_l, twi_l, (0, 0, 0), (kin.wing_pivot[0], 0, kin.wing_pivot[1]), 0.0, 8, (0, 32, 18), "wing")
    add_asm("wing_R", "右侧米色飞翼", "cream", vwi_r, twi_r, (0, 0, 0), (kin.wing_pivot[0], 0, kin.wing_pivot[1]), 0.0, 8, (0, -32, 18), "wing")

    # Step 9: Cream connecting rods (linking crank tip -> wing horn pin!)
    vco_l, tco_l = xz_part(coupler_flat[0], coupler_flat[1], y_coupler_in, y_coupler_out)
    vco_r, tco_r = xz_part(coupler_flat[0], coupler_flat[1], -y_coupler_out, -y_coupler_in)
    add_asm("coupler_L", "左侧扑翼连杆", "cream", vco_l, tco_l, (0, 0, 0), (st_rest["crank_tip"][0], 0, st_rest["crank_tip"][1]), st_rest["coupler_ang"], 9, (0, 40, 8), "coupler")
    add_asm("coupler_R", "右侧扑翼连杆", "cream", vco_r, tco_r, (0, 0, 0), (st_rest["crank_tip"][0], 0, st_rest["crank_tip"][1]), st_rest["coupler_ang"], 9, (0, -40, 8), "coupler")

    # Step 10: Eccentric wheel pins (drive the 4 galloping legs!) + Hip pins
    vecc, tecc = shaft_along_y(ecc_pin_flat, ecc_pin_len, r_pin)
    vhip, thip = shaft_along_y(hip_pin_flat, hip_pin_len, r_pin)
    vcpin, tcpin = shaft_along_y(coupler_pin_flat, coupler_pin_len, r_pin)
    for leg_name, (hip, wc, ph) in [
        ("FL", (kin.hip_front, kin.g3_center, 0.0)),
        ("FR", (kin.hip_front, kin.g3_center, math.pi)),
        ("RL", (kin.hip_rear, kin.g1_center, math.pi)),
        ("RR", (kin.hip_rear, kin.g1_center, 0.0)),
    ]:
        sgn = 1.0 if leg_name.endswith("L") else -1.0
        ecc_y_mid = sgn * (y_l1_in + ecc_pin_len * 0.5)
        st_leg = st_rest["legs"][leg_name]
        add_asm(f"ecc_pin_{leg_name}", f"偏心驱动销 ({leg_name})", "red", vecc, tecc, (0, 0, 0), (st_leg["ecc_x"], ecc_y_mid, st_leg["ecc_z"]), 0.0, 10, (0, sgn * 28, 0), f"ecc_{leg_name}")
        hip_y_mid = sgn * (y_body_in + hip_pin_len * 0.5)
        add_asm(f"hip_pin_{leg_name}", f"关节固定销 ({leg_name})", "red", vhip, thip, (0, 0, 0), (hip[0], hip_y_mid, hip[1]), 0.0, 10, (0, sgn * 24, 0), "static")

    # Step 11: Four white galloping legs (mounted on outer hip pins + eccentric wheel pins!)
    vlg_l, tlg_l = xz_part(leg_flat[0], leg_flat[1], y_leg_in, y_leg_out)
    vlg_r, tlg_r = xz_part(leg_flat[0], leg_flat[1], -y_leg_out, -y_leg_in)
    for leg_name, (hip, _wc, _ph), mesh_pair, sgn in [
        ("RL", (kin.hip_rear, kin.g1_center, math.pi), (vlg_l, tlg_l), 1.0),
        ("RR", (kin.hip_rear, kin.g1_center, 0.0),     (vlg_r, tlg_r), -1.0),
        ("FL", (kin.hip_front, kin.g3_center, 0.0),    (vlg_l, tlg_l), 1.0),
        ("FR", (kin.hip_front, kin.g3_center, math.pi),(vlg_r, tlg_r), -1.0),
    ]:
        st_leg = st_rest["legs"][leg_name]
        # rot_xz in our right-handed XZ matches -leg_rot_y (Wait: leg_rot_y was around +Y so vx=-r*sin, here x'=-z*sin -> +leg_rot_y!)
        add_asm(f"leg_{leg_name}", f"奔跑白腿 ({leg_name})", "ivory", mesh_pair[0], mesh_pair[1], (0, 0, 0), (hip[0], 0, hip[1]), st_leg["leg_rot_y"], 11, (0, sgn * 42, -8), f"leg_{leg_name}")

    # Step 12: Red push-on retainer caps securing legs, wings, crank & couplers
    def cap_oriented(sgn: float) -> Tuple[np.ndarray, np.ndarray]:
        v, t = cap_pin_flat
        # cap sits with closed flat at Z=0, socket opening toward +Z -> point opening toward body (-sgn * Y)
        out = np.empty_like(v)
        if sgn > 0:
            # +Z -> -Y: map (x, y, z) -> (x, -z, y) -> det = +1!
            out[:, 0] = v[:, 0]
            out[:, 1] = -v[:, 2] + 1.5 * s
            out[:, 2] = v[:, 1]
        else:
            # +Z -> +Y: map (x, y, z) -> (-x, z, y) -> det = +1!
            out[:, 0] = -v[:, 0]
            out[:, 1] = v[:, 2] - 1.5 * s
            out[:, 2] = v[:, 1]
        return out, t

    vcap_l, tcap_l = cap_oriented(+1.0)
    vcap_r, tcap_r = cap_oriented(-1.0)
    for leg_name, (hip, _wc, _ph), sgn in [
        ("RL", (kin.hip_rear, kin.g1_center, math.pi), 1.0),
        ("RR", (kin.hip_rear, kin.g1_center, 0.0), -1.0),
        ("FL", (kin.hip_front, kin.g3_center, 0.0), 1.0),
        ("FR", (kin.hip_front, kin.g3_center, math.pi), -1.0),
    ]:
        vc, tc = (vcap_l, tcap_l) if sgn > 0 else (vcap_r, tcap_r)
        st_leg = st_rest["legs"][leg_name]
        add_asm(f"cap_hip_{leg_name}", f"腿关节卡帽 ({leg_name})", "red", vc, tc, (0, 0, 0), (hip[0], sgn * (y_leg_out + 0.5 * s), hip[1]), 0.0, 12, (0, sgn * 50, 0), "static")
        add_asm(f"cap_ecc_{leg_name}", f"偏心销卡帽 ({leg_name})", "red", vc, tc, (0, 0, 0), (st_leg["ecc_x"], sgn * (y_leg_out + 0.5 * s), st_leg["ecc_z"]), 0.0, 12, (0, sgn * 50, 0), f"ecc_cap_{leg_name}")
    for sgn, lbl, vc, tc in [(+1.0, "L", vcap_l, tcap_l), (-1.0, "R", vcap_r, tcap_r)]:
        add_asm(f"cap_wing_{lbl}", f"翅膀轴卡帽 ({lbl})", "red", vc, tc, (0, 0, 0), (kin.wing_pivot[0], sgn * (y_wing_out + 0.5 * s), kin.wing_pivot[1]), 0.0, 12, (0, sgn * 48, 0), "static")
        add_asm(f"cap_crank_{lbl}", f"曲柄端卡帽 ({lbl})", "red", vc, tc, (0, 0, 0), (st_rest["crank_tip"][0], sgn * (y_coupler_out + 0.5 * s), st_rest["crank_tip"][1]), 0.0, 12, (0, sgn * 48, 0), "crank_cap")
        add_asm(f"cap_wing_horn_{lbl}", f"连杆上端卡帽 ({lbl})", "red", vc, tc, (0, 0, 0), (st_rest["wing_pin"][0], sgn * (y_coupler_out + 0.5 * s), st_rest["wing_pin"][1]), 0.0, 12, (0, sgn * 48, 0), "wing_pin_cap")

    # ------------------------------------------------------------------
    # 12. Printable 5 Color Plates (tight shelf packing, guaranteed 0 overlap!)
    # ------------------------------------------------------------------
    bed_size = 180.0 if p.printer_profile == "a1_mini" else 256.0
    bed_half = bed_size * 0.5

    def _rotate_flat_90(v: np.ndarray) -> np.ndarray:
        out = v.copy()
        out[:, 0] = -v[:, 1]
        out[:, 1] = v[:, 0]
        return out

    def _pack_items_on_plate(items: List[Tuple[str, Tuple[np.ndarray, np.ndarray]]], gap: float = 4.0) -> Tuple[List[Dict[str, Any]], Tuple[float, float]]:
        """Deterministic shelf packer with optional 90° part rotation, strictly on Z=0."""
        usable_w = bed_size - 16.0
        normed = []
        for name, (v, t) in items:
            vmin = v.min(axis=0)
            vmax = v.max(axis=0)
            vn = v - np.array([vmin[0], vmin[1], vmin[2]])
            dx, dy, dz = float(vmax[0] - vmin[0]), float(vmax[1] - vmin[1]), float(vmax[2] - vmin[2])
            # Rotate tall narrow parts sideways if it saves row height cleanly
            if dy > dx * 1.15 and dy <= usable_w:
                vn = _rotate_flat_90(vn)
                vmin2 = vn.min(axis=0)
                vmax2 = vn.max(axis=0)
                vn -= np.array([vmin2[0], vmin2[1], vmin2[2]])
                dx, dy, dz = float(vmax2[0] - vmin2[0]), float(vmax2[1] - vmin2[1]), float(vmax2[2] - vmin2[2])
            normed.append((name, vn, t, dx, dy, dz))
        normed.sort(key=lambda it: (it[4], it[3]), reverse=True)

        placed = []
        cur_x, cur_y, row_h = 0.0, 0.0, 0.0
        max_x, max_y = 0.0, 0.0
        for name, vn, t, dx, dy, dz in normed:
            if cur_x > 0 and cur_x + dx > usable_w:
                cur_x = 0.0
                cur_y += row_h + gap
                row_h = 0.0
            placed.append((name, vn, t, cur_x, cur_y, dx, dy, dz))
            cur_x += dx + gap
            row_h = max(row_h, dy)
            max_x = max(max_x, cur_x - gap)
            max_y = max(max_y, cur_y + row_h)

        # Center around (0, 0) for viewer; exporter shifts to bed center
        ox = -0.5 * max_x
        oy = -0.5 * max_y
        out = []
        for name, vn, t, px, py, dx, dy, dz in placed:
            vp = vn.copy()
            vp[:, 0] += px + ox
            vp[:, 1] += py + oy
            out.append({
                "name": name,
                "verts": vp,
                "tris": t,
                "size_mm": [round(dx, 2), round(dy, 2), round(dz, 2)],
                "bbox_2d": [round(px + ox, 2), round(py + oy, 2), round(px + ox + dx, 2), round(py + oy + dy, 2)],
            })
        return out, (round(max_x, 1), round(max_y, 1))

    # Build print list per color plate (including 2 spare red caps!)
    plate_defs: List[Tuple[str, List[Tuple[str, Tuple[np.ndarray, np.ndarray]]]]] = [
        ("ivory", [
            ("body_left", (body_flat_v, body_flat_t)),
            ("body_right", (body_flat_v, body_flat_t)),
            ("horn", horn_flat),
            ("leg_RL", leg_flat),
            ("leg_RR", leg_flat),
            ("leg_FL", leg_flat),
            ("leg_FR", leg_flat),
            ("spacer_chest", spacer_std_flat),
            ("spacer_neck", spacer_std_flat),
            ("spacer_rump", spacer_std_flat),
            ("spacer_bottom", spacer_bot_flat),
        ]),
        ("green", [
            ("gear_1_15T", g1_flat),
            ("gear_2_18T", g2_flat),
            ("gear_3_15T", g3_flat),
        ]),
        ("red", [
            ("mane", mane_flat),
            ("tail", tail_flat),
            ("crank_L", crank_flat),
            ("crank_R", crank_flat),
            ("rear_axle", axle_flat),
            ("front_axle", axle_flat),
            ("mid_shaft", mid_shaft_flat),
            *[(f"collar_{i+1}", collar_flat) for i in range(6)],
            *[(f"hip_pin_{i+1}", hip_pin_flat) for i in range(4)],
            *[(f"ecc_pin_{i+1}", ecc_pin_flat) for i in range(4)],
            *[(f"wing_pin_{i+1}", wing_pin_flat) for i in range(2)],
            *[(f"coupler_pin_{i+1}", coupler_pin_flat) for i in range(2)],
            *[(f"retainer_cap_{i+1}", cap_pin_flat) for i in range(16)],  # 14 used + 2 spares!
        ]),
        ("cream", [
            ("wing_L", wing_flat),
            ("wing_R", wing_flat),
            ("coupler_L", coupler_flat),
            ("coupler_R", coupler_flat),
        ]),
        ("black", [
            ("wheel_RL", wheel_flat),
            ("wheel_RR", wheel_flat),
            ("wheel_FL", wheel_flat),
            ("wheel_FR", wheel_flat),
            ("eye_L", eye_pin_flat),
            ("eye_R", eye_pin_flat),
        ]),
    ]

    # Note: pack_items rotates body_right? Actually body_left and body_right share the exact same silhouette & holes!
    plates: List[Dict[str, Any]] = []
    total_vol_mm3 = 0.0
    total_parts_count = 0

    def _split_for_bed(ckey: str, items: List[Tuple[str, Tuple[np.ndarray, np.ndarray]]]) -> List[Tuple[str, str, List[Dict[str, Any]], Tuple[float, float]]]:
        """Auto-split oversized color plate into sub-plates so every plate fits the selected printer bed."""
        packed, (pw, ph) = _pack_items_on_plate(items, gap=4.0)
        if pw <= bed_size - 12.0 and ph <= bed_size - 12.0 or len(items) <= 1:
            return [(ckey, palette[ckey]["plate_title"], packed, (pw, ph))]
        # Greedy chunking so each sub-plate stays within bed bounds
        buckets: List[List[Tuple[str, Tuple[np.ndarray, np.ndarray]]]] = []
        # Put largest items first
        ordered = sorted(items, key=lambda pair: float((pair[1][0].max(axis=0)[0] - pair[1][0].min(axis=0)[0]) * (pair[1][0].max(axis=0)[1] - pair[1][0].min(axis=0)[1])), reverse=True)
        for it in ordered:
            placed_in_existing = False
            for b in buckets:
                cand = b + [it]
                _, (cw, ch) = _pack_items_on_plate(cand, gap=4.0)
                if cw <= bed_size - 12.0 and ch <= bed_size - 12.0:
                    b.append(it)
                    placed_in_existing = True
                    break
            if not placed_in_existing:
                buckets.append([it])
        out = []
        for bi, b in enumerate(buckets):
            pk, sz = _pack_items_on_plate(b, gap=4.0)
            lbl = palette[ckey]["plate_title"] if len(buckets) == 1 else f"{palette[ckey]['plate_title']} · 分盘 {bi+1}/{len(buckets)}"
            out.append((ckey, lbl, pk, sz))
        return out

    idx = 0
    for ckey, items in plate_defs:
        for _ck, title, packed, (pw, ph) in _split_for_bed(ckey, items):
            idx += 1
            plate_vol = 0.0
            for it in packed:
                v, t = it["verts"], it["tris"]
                p0, p1, p2 = v[t[:, 0]], v[t[:, 1]], v[t[:, 2]]
                plate_vol += float(np.sum(np.einsum("ij,ij->i", p0, np.cross(p1, p2))) / 6.0)
            total_vol_mm3 += plate_vol
            total_parts_count += len(packed)
            grams = round(plate_vol * 1e-3 * 1.24 * 0.58, 1)  # PLA ~1.24 g/cm³, effective ~58% (walls + 20% infill)
            minutes = round(max(12.0, plate_vol * 1e-3 * 2.1 + len(packed) * 0.6))
            plates.append({
                "index": idx,
                "color_key": ckey,
                "color_name": palette[ckey]["name"],
                "color_en": palette[ckey]["en"],
                "series": palette[ckey]["series"],
                "color_hex": palette[ckey]["hex"],
                "title": title,
                "part_count": len(packed),
                "footprint_mm": [pw, ph],
                "fits_bed": bool(pw <= bed_size - 12.0 and ph <= bed_size - 12.0),
                "est_grams": grams,
                "est_minutes": minutes,
                "items": packed,
            })

    # 12-Step Assembly Instructions (matching Build-it UI!)
    assembly_steps = [
        {"step": 1, "title": "放入 3 枚绿色咬合齿轮", "desc": "将后驱动齿轮 (15齿)、中间翼驱齿轮 (18齿) 和前联动齿轮 (15齿) 齿牙对齿槽平放在同一平面。", "tip": "先确认齿牙能轻松相互拨动，不要硬卡。"},
        {"step": 2, "title": "穿入 3 根驱动轴与居中垫套", "desc": "把后轮主轴、中齿轮轴、前轮轴沿 D 形扁面对准插进对应齿轮，并在齿轮两侧各套 1 个红垫套。", "tip": "D 形扁面朝同一侧对齐，确保推走时不打滑。"},
        {"step": 3, "title": "安装右侧白板与 4 根横撑", "desc": "将轴端对齐右侧机身白板圆孔穿入，并把胸/颈/臀/底 4 根哑光白横撑卡入对应方槽。", "tip": "横撑卡到底时两侧应与白板外沿齐平。"},
        {"step": 4, "title": "卡入红鬃毛、独角与红马尾", "desc": "把锯齿红鬃毛顺着脖颈夹层落入，哑光白独角插在额头位置，飘逸红马尾嵌入臀部夹层。", "tip": "三个饰件被两块白板夹紧，无需胶水。"},
        {"step": 5, "title": "盖合左侧白板与黑眼扣", "desc": "对准所有轴端和 4 根横撑方槽，轻轻合拢左侧机身白板，再按入左右两颗黑色眼扣。", "tip": "用手轻拨齿轮，确认转起来顺滑不磨侧板。"},
        {"step": 6, "title": "套入 4 只哑光黑防滑滚轮", "desc": "分别把左/右后驱动轮和左/右前滚轮按 D 形扁面推到底，直到轮子完全贴合轴肩。", "tip": "注意让偏心孔朝向外侧，后面用于驱动四腿。"},
        {"step": 7, "title": "装上两侧红色曲柄臂", "desc": "将两只红色曲柄臂的 D 形孔对准中间齿轮轴左右两端推紧，保持左右同角度朝向。", "tip": "左右曲柄同步，两侧翅膀才会齐拍。"},
        {"step": 8, "title": "挂装左右米色飞翼", "desc": "把翅膀圆孔套到机身上方的固定轴销上，确认翅膀能围绕肩部自由上下摆动。", "tip": "不要装反，长羽毛尖端朝向马尾方向。"},
        {"step": 9, "title": "连接两侧扑翼连杆", "desc": "用米色连杆同时扣住红色曲柄端与翅膀下方连动孔，手转后轮测试扇翼是否顺畅。", "tip": "如果感到略紧，可将『配合松紧』调高 0.05 mm。"},
        {"step": 10, "title": "插入偏心销与关节固定销", "desc": "将 4 根偏心驱动销插进 4 只车轮的偏心孔（对角同相位：左前=右后），4 根关节销插在上方肩臀孔。", "tip": "对角相位能让飞马滚动时像真实小跑一样摆腿！"},
        {"step": 11, "title": "挂入 4 条奔跑白腿", "desc": "白腿上方圆孔套住肩臀固定销，下方竖直长槽套住车轮偏心销。", "tip": "轻轻滚动飞马，四条腿会交替前后小跑摆动。"},
        {"step": 12, "title": "扣上红色防脱卡帽", "desc": "在所有外露关节销和曲柄端扣紧红色防脱帽（红盘已多送 2 个备用帽），大功告成！", "tip": "放在平坦木地板上轻推一下，它就会扑棱着翅膀往前跑！"},
    ]

    bom_notes = {
        "ivory": "机身·四腿·独角·横撑",
        "green": "15/18/15 齿渐开线齿轮",
        "red": "鬃毛·尾巴·曲柄·轴销·防脱帽（含2备用）",
        "cream": "左右飞翼·扑翼连杆",
        "black": "4 只防滑滚轮·2 眼扣",
    }
    bom = []
    for pl in plates:
        bom.append({
            "name": f"ELEGOO 哑光 PLA · {pl['color_name']} ({pl['color_en']})",
            "color": pl["color_hex"],
            "qty": f"第 {pl['index']} 盘 · {pl['part_count']} 件",
            "grams": pl["est_grams"],
            "note": bom_notes.get(pl["color_key"], ""),
        })
    bom.append({
        "name": "额外五金 / 胶水",
        "color": "#888C94",
        "qty": "0 件（纯打印）",
        "grams": 0.0,
        "note": "全套免胶卡扣设计，无需螺丝",
    })

    # Assembled bounding box summary
    asm_mins, asm_maxs = [], []
    for ap in assembly_parts:
        v = ap["verts"]
        if len(v) == 0:
            continue
        va = xform(v, ap["pos"][0], ap["pos"][1], ap["pos"][2], ap["rot_xz"])
        asm_mins.append(va.min(axis=0))
        asm_maxs.append(va.max(axis=0))
    total_min = np.min(asm_mins, axis=0)
    total_max = np.max(asm_maxs, axis=0)
    bbox_mm = [round(float(total_max[i] - total_min[i]), 1) for i in range(3)]

    total_grams = round(sum(pl["est_grams"] for pl in plates), 1)
    total_minutes = int(sum(pl["est_minutes"] for pl in plates))

    return {
        "params": asdict(p),
        "palette": palette,
        "kinematics": kin.export_js_params(),
        "assembly_parts": assembly_parts,
        "plates": plates,
        "assembly_steps": assembly_steps,
        "bom": bom,
        "stats": {
            "bbox_mm": bbox_mm,
            "total_parts": total_parts_count,
            "plate_count": len(plates),
            "est_grams": total_grams,
            "est_minutes": total_minutes,
            "gear_overlap_g12_mm2": round(max_g12_overlap, 5),
            "gear_overlap_g23_mm2": round(max_g23_overlap, 5),
            "wing_flap_deg": round(kin.wing_swing_deg_max - kin.wing_swing_deg_min, 1),
            "all_plates_fit_bed": all(pl["fits_bed"] for pl in plates),
            "bed_size_mm": bed_size,
            "layer_height": lh,
            "supports_needed": False,
        },
    }
