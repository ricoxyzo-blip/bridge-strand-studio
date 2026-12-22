"""
Engine 3: Framed Suspended Scene Generator (Mode C: Rain Curtain / Water Suspension / String Art).
Inspired by reverse-engineering FlorinV's "Bunny under Mushroom in Rain" and "Benchy on Water Suspended":
- Rigid outer frame (Rectangular or Arch, 4.0mm wall thickness) printed LYING FLAT 90 deg on the print bed (Z = 0).
- Single-layer ultra-fine strands (default 0.40mm x 0.20mm, Arachne auto-enabled!) spanning up to 86mm+ across the frame.
- Every strand embeds 2.2mm deep inside the 4.0mm frame walls for rock-solid tension anchoring!
- Supports:
  * "rain_mushroom": Vertical rain curtain (horizontal on bed) + built-in mushroom canopy & cute low-poly sheltering
    bunny (flat back on Z=0, 100% support-free!) + automatic RAYCAST OCCLUSION so rain stops cleanly at the mushroom cap!
  * "water_suspended": Layered translucent water lines in the lower half of an arch/rect frame + refined Benchy-style
    tugboat (upturned bow, overhanging wheelhouse roof, chimney collar, stern deck) & crescent moon, or CUSTOM UPLOADED STL!
  * "string_art": Parametric geometric chord web inside a rect/arch frame with 3 iconic patterns ("hyperbola", "heart",
    "star"), per-layer Z separation, and exact frame-wall ray intersection (zero outer wall piercing!).
"""
from __future__ import annotations
import math
import numpy as np
from dataclasses import dataclass, asdict
from typing import Dict, Any, Tuple, List, Optional
from .mesh_utils import (
    snap_to_layer,
    snap_pitch,
    make_box,
    make_cylinder,
    load_stl_bytes,
    raycast_down_y,
    make_beams_batch,
    make_curved_strip_wall,
    merge_meshes,
)


@dataclass
class SuspendedSceneParams:
    scene_type: str = "rain_mushroom"  # "rain_mushroom" | "water_suspended" | "string_art"
    frame_style: str = "rect"          # "rect" | "arch"
    frame_width: float = 110.0         # Outer width (mm)
    frame_height: float = 90.0         # Outer height (mm, becomes Y on print bed!)
    frame_depth: float = 56.0          # Print Z height (mm)
    wall_thickness: float = 4.0        # Rigid frame wall thickness (3.5-5.0mm)
    back_wall_thickness: float = 2.0   # Solid backplate at Z=0 (for anchoring cantilever subjects)

    # Strand engineering specs (mm)
    layer_height: float = 0.20
    strand_width: float = 0.40         # 0.40mm = ultra-fine single-pass (Arachne); 0.55mm = Classic
    strand_height: float = 0.20        # Exact 1 layer height
    xy_pitch: float = 3.20             # Spacing between parallel strands in same layer
    z_pitch: float = 3.60              # Spacing between strand Z planes (snapped to layer_height)
    anchor_embed: float = 2.2          # Deep embed into 4.0mm frame walls!
    water_fill_ratio: float = 0.48     # For water_suspended: fraction of frame height filled with water lines
    string_art_chords: int = 36        # For string_art: number of chords around frame
    string_pattern: str = "hyperbola"  # For string_art: "hyperbola" | "heart" | "star"


# =====================================================================
# Pure-NumPy Print Metrics & Watertight Geometry Helpers
# =====================================================================

def _compute_mesh_volume_mm3(verts: np.ndarray, tris: np.ndarray) -> float:
    """Pure-NumPy signed tetrahedron volume in mm^3."""
    if len(verts) == 0 or len(tris) == 0:
        return 0.0
    v0 = verts[tris[:, 0]]
    v1 = verts[tris[:, 1]]
    v2 = verts[tris[:, 2]]
    return abs(float(np.sum(np.einsum("ij,ij->i", v0, np.cross(v1, v2))) / 6.0))


def _estimate_print_metrics(
    parts_dict: Dict[str, Tuple[np.ndarray, np.ndarray]],
    layer_height: float,
    strand_count: int,
    bbox_mm: List[float],
) -> Dict[str, Any]:
    """Lightweight pure-NumPy PLA weight, waste, print time, and build plate fit estimate."""
    pla_g_per_mm3 = 1.24 / 1000.0
    total_vol_mm3 = 0.0
    total_weight_g = 0.0
    sacrificial_waste_g = 0.0

    for name, (v, t) in parts_dict.items():
        vol = _compute_mesh_volume_mm3(v, t)
        total_vol_mm3 += vol
        if name == "strands":
            eff = 1.0
        elif name == "sacrificial_wall":
            eff = 0.36
        elif name == "frame":
            eff = 0.65  # 4mm thin walls are mostly perimeters
        else:
            eff = 0.46  # Subject figurine (~2 walls + 12% infill)
        part_g = vol * pla_g_per_mm3 * eff
        total_weight_g += part_g
        if name == "sacrificial_wall":
            sacrificial_waste_g += part_g

    z_height = float(bbox_mm[2]) if len(bbox_mm) >= 3 else 56.0
    n_layers = max(1.0, z_height / max(layer_height, 0.08))
    extrude_min = (total_weight_g / 1.24) * 1.20
    layer_min = n_layers * 0.065
    bridge_min = strand_count * 0.025
    est_minutes = max(8, int(round(extrude_min + layer_min + bridge_min)))

    max_xy = max(float(bbox_mm[0]), float(bbox_mm[1])) if len(bbox_mm) >= 2 else 0.0
    if max_xy <= 180.0:
        plate_fit = "A1 mini (180mm)"
    elif max_xy <= 256.0:
        plate_fit = "Standard (256mm)"
    else:
        plate_fit = "Large (>256mm)"

    return {
        "volume_cm3": round(total_vol_mm3 / 1000.0, 2),
        "weight_g": round(total_weight_g, 1),
        "sacrificial_waste_g": round(sacrificial_waste_g, 1),
        "estimated_minutes": est_minutes,
        "plate_fit": plate_fit,
    }


def _signed_area_2d(pts: np.ndarray) -> float:
    x = pts[:, 0]
    y = pts[:, 1]
    return 0.5 * float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))


def _point_in_tri_2d(px: float, py: float, ax: float, ay: float, bx: float, by: float, cx: float, cy: float) -> bool:
    c1 = (bx - ax) * (py - ay) - (by - ay) * (px - ax)
    c2 = (cx - bx) * (py - by) - (cy - by) * (px - bx)
    c3 = (ax - cx) * (py - cy) - (ay - cy) * (px - cx)
    return (c1 >= -1e-9) and (c2 >= -1e-9) and (c3 >= -1e-9)


def _triangulate_polygon_2d(pts: np.ndarray) -> List[Tuple[int, int, int]]:
    """Pure-Python/NumPy ear-clipping triangulation for a simple CCW 2D polygon."""
    n = len(pts)
    if n < 3:
        return []
    idx = list(range(n))
    tris: List[Tuple[int, int, int]] = []
    guard = 0
    max_iters = n * n + 10

    while len(idx) > 3 and guard < max_iters:
        guard += 1
        ear_found = False
        m = len(idx)
        for k in range(m):
            i_prev = idx[(k - 1) % m]
            i_curr = idx[k]
            i_next = idx[(k + 1) % m]
            ax, ay = float(pts[i_prev, 0]), float(pts[i_prev, 1])
            bx, by = float(pts[i_curr, 0]), float(pts[i_curr, 1])
            cx, cy = float(pts[i_next, 0]), float(pts[i_next, 1])
            cross = (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)
            if cross <= 1e-10:
                continue
            inside_any = False
            for j in idx:
                if j in (i_prev, i_curr, i_next):
                    continue
                if _point_in_tri_2d(float(pts[j, 0]), float(pts[j, 1]), ax, ay, bx, by, cx, cy):
                    inside_any = True
                    break
            if not inside_any:
                tris.append((i_prev, i_curr, i_next))
                idx.pop(k)
                ear_found = True
                break
        if not ear_found:
            # Degenerate fallback: clip most convex corner
            best_k = 0
            best_cross = -1e18
            for k in range(m):
                i_prev = idx[(k - 1) % m]
                i_curr = idx[k]
                i_next = idx[(k + 1) % m]
                cross = (
                    (pts[i_curr, 0] - pts[i_prev, 0]) * (pts[i_next, 1] - pts[i_prev, 1])
                    - (pts[i_curr, 1] - pts[i_prev, 1]) * (pts[i_next, 0] - pts[i_prev, 0])
                )
                if cross > best_cross:
                    best_cross = float(cross)
                    best_k = k
            i_prev = idx[(best_k - 1) % m]
            i_curr = idx[best_k]
            i_next = idx[(best_k + 1) % m]
            tris.append((i_prev, i_curr, i_next))
            idx.pop(best_k)

    if len(idx) == 3:
        tris.append((idx[0], idx[1], idx[2]))
    return tris


def _make_extruded_polygon_z(
    poly_xy: List[Tuple[float, float]] | np.ndarray,
    zmin: float,
    zmax: float,
    front_scale: float = 1.0,
) -> Tuple[np.ndarray, np.ndarray]:
    """
    Extrude a simple 2D polygon from zmin to zmax into a 100% watertight solid with outward normals.
    Optional front_scale (<1.0) adds a subtle 3D bevel/taper toward the +Z front face while keeping
    the back face strictly flat on zmin (e.g. Z = 0 for support-free printing!).
    """
    pts = np.asarray(poly_xy, dtype=np.float64)
    if len(pts) < 3 or zmax <= zmin + 1e-6:
        return np.zeros((0, 3), dtype=np.float64), np.zeros((0, 3), dtype=np.int32)
    if _signed_area_2d(pts) < 0:
        pts = pts[::-1].copy()

    cap_tris = _triangulate_polygon_2d(pts)
    n = len(pts)
    centroid = pts.mean(axis=0)
    top_pts = centroid + (pts - centroid) * front_scale if abs(front_scale - 1.0) > 1e-6 else pts

    verts = np.zeros((2 * n, 3), dtype=np.float64)
    verts[:n, :2] = pts
    verts[:n, 2] = zmin
    verts[n:, :2] = top_pts
    verts[n:, 2] = zmax

    tris: List[List[int]] = []
    # Bottom face (-Z outward)
    for a, b, c in cap_tris:
        tris.append([a, c, b])
    # Top face (+Z outward)
    for a, b, c in cap_tris:
        tris.append([n + a, n + b, n + c])
    # Side walls (CCW perimeter -> outward right normal)
    for i in range(n):
        j = (i + 1) % n
        tris.append([i, j, n + j])
        tris.append([i, n + j, n + i])

    return verts, np.array(tris, dtype=np.int32)


def _make_half_ellipsoid_z0(
    cx: float,
    cy: float,
    rx: float,
    ry: float,
    rz: float,
    lat_segs: int = 10,
    lon_segs: int = 18,
    y_bottom_scale: float = 1.0,
    rot_z_deg: float = 0.0,
) -> Tuple[np.ndarray, np.ndarray]:
    """
    Build a 100% watertight half-ellipsoid resting strictly flat on Z = 0 and doming forward to Z = rz.
    Optional rot_z_deg rotates in XY around (cx, cy) while preserving Z = 0 flatness (100% support-free!).
    """
    n_lat = max(3, int(lat_segs))
    n_lon = max(6, int(lon_segs))
    theta = np.linspace(0.0, 2.0 * math.pi, n_lon, endpoint=False)
    cos_t = np.cos(theta)
    sin_t = np.sin(theta)

    verts = np.zeros((n_lat * n_lon + 2, 3), dtype=np.float64)
    for r in range(n_lat):
        phi = 0.5 * math.pi * r / n_lat  # r=0 => phi=0 (z=0 flat base!)
        rho = math.cos(phi)
        zv = rz * math.sin(phi)
        ux = rho * cos_t
        uy = rho * sin_t
        if abs(y_bottom_scale - 1.0) > 1e-6:
            uy = np.where(uy < 0.0, uy * y_bottom_scale, uy)
        lx = rx * ux
        ly = ry * uy
        if abs(rot_z_deg) > 1e-6:
            ang = math.radians(rot_z_deg)
            ca, sa = math.cos(ang), math.sin(ang)
            rx_v = lx * ca - ly * sa
            ry_v = lx * sa + ly * ca
            lx, ly = rx_v, ry_v
        base = r * n_lon
        verts[base:base + n_lon, 0] = cx + lx
        verts[base:base + n_lon, 1] = cy + ly
        verts[base:base + n_lon, 2] = zv

    back_c = n_lat * n_lon
    front_c = n_lat * n_lon + 1
    verts[back_c] = [cx, cy, 0.0]
    verts[front_c] = [cx, cy, rz]

    tris: List[List[int]] = []
    # Flat back cap on Z = 0 (-Z outward)
    for i in range(n_lon):
        j = (i + 1) % n_lon
        tris.append([back_c, j, i])
    # Latitude dome bands
    for r in range(n_lat - 1):
        a = r * n_lon
        b = (r + 1) * n_lon
        for i in range(n_lon):
            j = (i + 1) % n_lon
            tris.append([a + i, a + j, b + j])
            tris.append([a + i, b + j, b + i])
    # Front apex fan (+Z outward)
    rl = (n_lat - 1) * n_lon
    for i in range(n_lon):
        j = (i + 1) % n_lon
        tris.append([front_c, rl + i, rl + j])

    return verts, np.array(tris, dtype=np.int32)


def _make_half_cylinder_y_z0(
    cx: float,
    y0: float,
    y1: float,
    rx_bot: float,
    rx_top: float,
    rz_bot: float,
    rz_top: float,
    arc_segs: int = 16,
) -> Tuple[np.ndarray, np.ndarray]:
    """
    Build a watertight tapered half-cylinder running along Y from y0 to y1 with its flat back on Z = 0.
    100% support-free on the print bed!
    """
    n_arc = max(6, int(arc_segs))
    ang = np.linspace(0.0, math.pi, n_arc + 1)  # 0 (+X, z=0) -> pi/2 (0, +Z) -> pi (-X, z=0)
    ca = np.cos(ang)
    sa = np.sin(ang)

    # Ring vertices per end: n_arc + 1 points (closed back across Z=0 from -X to +X)
    m = n_arc + 1
    verts = np.zeros((2 * m + 2, 3), dtype=np.float64)
    # Bottom ring at y = y0
    verts[0:m, 0] = cx + rx_bot * ca
    verts[0:m, 1] = y0
    verts[0:m, 2] = rz_bot * sa
    # Top ring at y = y1
    verts[m:2 * m, 0] = cx + rx_top * ca
    verts[m:2 * m, 1] = y1
    verts[m:2 * m, 2] = rz_top * sa

    c_bot = 2 * m
    c_top = 2 * m + 1
    verts[c_bot] = [cx, y0, rz_bot * 0.35]
    verts[c_top] = [cx, y1, rz_top * 0.35]

    tris: List[List[int]] = []
    # Check winding: ang goes 0 -> pi, so along the dome (+X,0) -> (0,+Z) -> (-X,0),
    # edge direction at top (0,+Z) is (-X). Loft direction y0->y1 is (+Y).
    # (-X) x (+Y) = -Z (inward!), so we use [i, m+j, j] / [i, m+i, m+j] for outward normal!
    for i in range(m):
        j = (i + 1) % m
        tris.append([i, m + j, j])
        tris.append([i, m + i, m + j])
    # Bottom cap at y0 (-Y outward): from +X to +Z is CCW when viewed from +Y, so [c_bot, i, j] points -Y!
    # Verify: (p0 - c) ~ (+X, 0, -Z), (p_mid - c) ~ (0, 0, +Z) => (+X,0,-Z) x (0,0,+Z) = (0, -X*Z, 0) = -Y! YES!
    for i in range(m):
        j = (i + 1) % m
        tris.append([c_bot, i, j])
    # Top cap at y1 (+Y outward)
    for i in range(m):
        j = (i + 1) % m
        tris.append([c_top, m + j, m + i])

    return verts, np.array(tris, dtype=np.int32)


# =====================================================================
# Outer Frames
# =====================================================================

def _build_rect_frame(w: float, h: float, d: float, wt: float, back_t: float, open_sides: bool) -> Tuple[np.ndarray, np.ndarray]:
    """
    Build a 100% watertight rectangular frame lying on its back (Z in [0, d], X in [-w/2, w/2], Y in [-h/2, h/2]).
    - When open_sides=False: single closed watertight extruded ring (zero coplanar internal faces!).
    - When open_sides=True (Rain Curtain): single connected watertight stepped frame with full-height
      top/bottom anchor walls (Z=0..d) seamlessly joined to thin side tie-bars (Z=0..back_t).
    """
    hw, hh = w * 0.5, h * 0.5
    if not open_sides:
        in_xy = np.array([
            [-hw + wt, -hh + wt],
            [hw - wt, -hh + wt],
            [hw - wt, hh - wt],
            [-hw + wt, hh - wt],
        ], dtype=np.float64)
        out_xy = np.array([
            [-hw, -hh],
            [hw, -hh],
            [hw, hh],
            [-hw, hh],
        ], dtype=np.float64)
        return make_curved_strip_wall(in_xy, out_xy, 0.0, d, closed=True)

    bt = max(0.0, min(back_t, d))
    if bt <= 0.05:
        parts = [
            make_box(-hw, hw, hh - wt, hh, 0.0, d),
            make_box(-hw, hw, -hh, -hh + wt, 0.0, d),
        ]
        return merge_meshes(parts)
    if bt >= d - 1e-6:
        return _build_rect_frame(w, h, d, wt, back_t, open_sides=False)

    # Emit exact boundary of the 3x3x2 stepped frame grid (1 single connected 2-manifold shell, zero air gap!)
    xs = (-hw, -hw + wt, hw - wt, hw)
    ys = (-hh, -hh + wt, hh - wt, hh)
    zs = (0.0, bt, d)

    def _occ(ix: int, iy: int, iz: int) -> bool:
        if ix < 0 or ix > 2 or iy < 0 or iy > 2 or iz < 0 or iz > 1:
            return False
        if iz == 0:
            return not (ix == 1 and iy == 1)
        return iy in (0, 2)

    vmap: Dict[Tuple[int, int, int], int] = {}
    verts_list: List[Tuple[float, float, float]] = []
    tris_list: List[List[int]] = []

    def _vid(ix: int, iy: int, iz: int) -> int:
        key = (ix, iy, iz)
        idx = vmap.get(key)
        if idx is None:
            idx = len(verts_list)
            vmap[key] = idx
            verts_list.append((xs[ix], ys[iy], zs[iz]))
        return idx

    def _emit_quad(p0: Tuple[int, int, int], p1: Tuple[int, int, int], p2: Tuple[int, int, int], p3: Tuple[int, int, int]) -> None:
        a, b, c, e = _vid(*p0), _vid(*p1), _vid(*p2), _vid(*p3)
        tris_list.append([a, b, c])
        tris_list.append([a, c, e])

    for iz in range(2):
        for iy in range(3):
            for ix in range(3):
                if not _occ(ix, iy, iz):
                    continue
                if not _occ(ix - 1, iy, iz):
                    _emit_quad((ix, iy, iz), (ix, iy, iz + 1), (ix, iy + 1, iz + 1), (ix, iy + 1, iz))
                if not _occ(ix + 1, iy, iz):
                    _emit_quad((ix + 1, iy, iz), (ix + 1, iy + 1, iz), (ix + 1, iy + 1, iz + 1), (ix + 1, iy, iz + 1))
                if not _occ(ix, iy - 1, iz):
                    _emit_quad((ix, iy, iz), (ix + 1, iy, iz), (ix + 1, iy, iz + 1), (ix, iy, iz + 1))
                if not _occ(ix, iy + 1, iz):
                    _emit_quad((ix, iy + 1, iz), (ix, iy + 1, iz + 1), (ix + 1, iy + 1, iz + 1), (ix + 1, iy + 1, iz))
                if not _occ(ix, iy, iz - 1):
                    _emit_quad((ix, iy, iz), (ix, iy + 1, iz), (ix + 1, iy + 1, iz), (ix + 1, iy, iz))
                if not _occ(ix, iy, iz + 1):
                    _emit_quad((ix, iy, iz + 1), (ix + 1, iy, iz + 1), (ix + 1, iy + 1, iz + 1), (ix, iy + 1, iz + 1))

    return np.array(verts_list, dtype=np.float64), np.array(tris_list, dtype=np.int32)


def _build_arch_frame(w: float, h: float, d: float, wt: float, back_t: float) -> Tuple[np.ndarray, np.ndarray, float]:
    """
    Build a single 100% watertight, connected arch-topped display frame lying flat on Z=0..d.
    When back_t > 0.1, seamlessly integrates a solid arch-shaped backplate (Z=[0, back_t]) so
    floating elements (e.g. crescent moon or custom STLs) anchor firmly to the print bed.
    Returns (verts, tris, y_spring).
    """
    hw = w * 0.5
    r_out = hw
    r_in = hw - wt
    y_bot = -h * 0.5
    y_spring = h * 0.5 - r_out
    if y_spring < y_bot + wt + 10.0:
        y_spring = y_bot + wt + 10.0

    # Single closed CCW loop: bottom-left -> bottom-right -> arch right..top..left -> back to bottom-left!
    ang = np.linspace(0.0, math.pi, 65)
    arch_in = np.column_stack([r_in * np.cos(ang), y_spring + r_in * np.sin(ang)])
    arch_out = np.column_stack([r_out * np.cos(ang), y_spring + r_out * np.sin(ang)])

    in_xy = np.vstack([
        [[-r_in, y_bot + wt], [r_in, y_bot + wt]],
        arch_in,
    ])
    out_xy = np.vstack([
        [[-r_out, y_bot], [r_out, y_bot]],
        arch_out,
    ])
    bt = max(0.0, min(back_t, d))
    if bt <= 0.1:
        v, t = make_curved_strip_wall(in_xy, out_xy, 0.0, d, closed=True)
        return v, t, y_spring

    if _signed_area_2d(in_xy) < 0:
        in_xy = in_xy[::-1].copy()
        out_xy = out_xy[::-1].copy()

    if bt >= d - 1e-6:
        v, t = _make_extruded_polygon_z(out_xy, 0.0, d)
        return v, t, y_spring

    # Single connected 2-manifold arch frame + integrated solid arch backplate (Z=[0, bt])
    m = len(in_xy)
    cap_tris = _triangulate_polygon_2d(in_xy)
    verts = np.zeros((5 * m, 3), dtype=np.float64)
    verts[0:m, :2] = in_xy; verts[0:m, 2] = 0.0
    verts[m:2 * m, :2] = out_xy; verts[m:2 * m, 2] = 0.0
    verts[2 * m:3 * m, :2] = in_xy; verts[2 * m:3 * m, 2] = bt
    verts[3 * m:4 * m, :2] = in_xy; verts[3 * m:4 * m, 2] = d
    verts[4 * m:5 * m, :2] = out_xy; verts[4 * m:5 * m, 2] = d

    tris: List[List[int]] = []
    # Bottom inner cap (z=0, -Z outward)
    for a, b, c in cap_tris:
        tris.append([a, c, b])
    # Inner backplate top cap (z=bt, +Z outward)
    for a, b, c in cap_tris:
        tris.append([2 * m + a, 2 * m + b, 2 * m + c])
    for i in range(m):
        j = (i + 1) % m
        # Bottom outer ring (z=0, -Z outward)
        tris.append([i, j, m + j])
        tris.append([i, m + j, m + i])
        # Outer wall (z=0..d, outward)
        tris.append([m + i, m + j, 4 * m + j])
        tris.append([m + i, 4 * m + j, 4 * m + i])
        # Top rim (z=d, +Z outward)
        tris.append([3 * m + i, 4 * m + i, 4 * m + j])
        tris.append([3 * m + i, 4 * m + j, 3 * m + j])
        # Inner cavity wall (z=bt..d, inward into cavity = outward from solid)
        tris.append([2 * m + i, 3 * m + i, 3 * m + j])
        tris.append([2 * m + i, 3 * m + j, 2 * m + j])

    return verts, np.array(tris, dtype=np.int32), y_spring


# =====================================================================
# Subject 1: Rain Mushroom + Cute Low-Poly Sheltering Bunny
# =====================================================================

def _build_mushroom_subject(frame_w: float, frame_h: float, frame_d: float, wt: float) -> Tuple[np.ndarray, np.ndarray]:
    """
    Build a charming "Bunny under Mushroom in Rain" subject:
    - Full-depth flat-backed mushroom umbrella canopy & tapered stem anchored into the bottom wall,
      resting flat on Z = 0 (100% support-free!).
    - Cute low-poly sheltering bunny (plump body, round head, snout, two long expressive ears,
      fluffy cotton tail, front paws) nestled cleanly underneath the mushroom umbrella cap on Z = 0!
    - Because the mushroom cap spans Z in [0, cap_rz] well beyond the bunny's Z and X footprint,
      top rain strands hit the mushroom cap via raycast_down_y and keep the bunny completely dry!
    """
    inner_w = frame_w - 2.0 * wt
    inner_h = frame_h - 2.0 * wt
    y_floor = -frame_h * 0.5 + wt

    # 1. Mushroom Umbrella Canopy (flat back on Z=0, doming forward to Z=cap_rz)
    cap_rx = min(31.0, inner_w * 0.31)
    cap_ry = min(13.0, inner_h * 0.16)
    cap_rz = min(frame_d * 0.78, 44.0)
    cx = 0.0
    cy = y_floor + inner_h * 0.61  # Generous dry headroom underneath (~50mm on default 90mm frame)

    cap_v, cap_t = _make_half_ellipsoid_z0(
        cx, cy, cap_rx, cap_ry, cap_rz,
        lat_segs=14, lon_segs=30, y_bottom_scale=0.22,
    )

    # 2. Tapered Mushroom Stem (slightly left of center to make cozy shelter for the bunny!)
    stem_x = -cap_rx * 0.28
    stem_y0 = y_floor - 1.5
    stem_y1 = cy + 2.5
    stem_v, stem_t = _make_half_cylinder_y_z0(
        cx=stem_x,
        y0=stem_y0,
        y1=stem_y1,
        rx_bot=min(7.2, cap_rx * 0.24),
        rx_top=min(5.2, cap_rx * 0.18),
        rz_bot=min(20.0, cap_rz * 0.48),
        rz_top=min(16.0, cap_rz * 0.38),
        arc_segs=16,
    )

    # 3. Cute Low-Poly Sheltering Bunny (all flat-backed on Z = 0, low-poly sculpted facets!)
    s = min(cap_rx / 30.0, inner_h / 82.0, frame_d / 56.0)
    bx = cap_rx * 0.22
    max_bunny_z = cap_rz * 0.44  # Strictly sheltered inside umbrella Z depth

    # Plump sitting body (extends slightly below y_floor to anchor solidly into bottom frame wall)
    body_v, body_t = _make_half_ellipsoid_z0(
        cx=bx, cy=y_floor + 8.8 * s,
        rx=7.8 * s, ry=10.0 * s, rz=min(15.5 * s, max_bunny_z),
        lat_segs=7, lon_segs=12, y_bottom_scale=0.98,
    )
    # Round bunny head looking slightly toward the stem/rain
    head_v, head_t = _make_half_ellipsoid_z0(
        cx=bx - 1.4 * s, cy=y_floor + 19.6 * s,
        rx=6.3 * s, ry=5.9 * s, rz=min(13.2 * s, max_bunny_z * 0.90),
        lat_segs=7, lon_segs=12,
    )
    # Cute cheeks / snout
    snout_v, snout_t = _make_half_ellipsoid_z0(
        cx=bx - 5.2 * s, cy=y_floor + 18.6 * s,
        rx=2.9 * s, ry=2.5 * s, rz=min(9.5 * s, max_bunny_z * 0.70),
        lat_segs=5, lon_segs=10,
    )
    # Long expressive left ear (tilted forward/left +13 deg in XY, flat on Z=0)
    ear_l_v, ear_l_t = _make_half_ellipsoid_z0(
        cx=bx - 2.8 * s, cy=y_floor + 29.2 * s,
        rx=2.3 * s, ry=7.8 * s, rz=min(8.8 * s, max_bunny_z * 0.65),
        lat_segs=6, lon_segs=10, rot_z_deg=13.0,
    )
    # Long expressive right ear (gently tilted back -19 deg in XY, flat on Z=0)
    ear_r_v, ear_r_t = _make_half_ellipsoid_z0(
        cx=bx + 2.0 * s, cy=y_floor + 28.6 * s,
        rx=2.3 * s, ry=8.2 * s, rz=min(8.4 * s, max_bunny_z * 0.62),
        lat_segs=6, lon_segs=10, rot_z_deg=-19.0,
    )
    # Fluffy round cotton tail on the right
    tail_v, tail_t = _make_half_ellipsoid_z0(
        cx=bx + 7.6 * s, cy=y_floor + 4.4 * s,
        rx=3.1 * s, ry=3.0 * s, rz=min(8.2 * s, max_bunny_z * 0.60),
        lat_segs=5, lon_segs=10,
    )
    # Tucked front paws on the left
    paw_v, paw_t = _make_half_ellipsoid_z0(
        cx=bx - 5.8 * s, cy=y_floor + 3.2 * s,
        rx=3.2 * s, ry=2.6 * s, rz=min(9.0 * s, max_bunny_z * 0.65),
        lat_segs=5, lon_segs=10,
    )

    return merge_meshes([
        (cap_v, cap_t),
        (stem_v, stem_t),
        (body_v, body_t),
        (head_v, head_t),
        (snout_v, snout_t),
        (ear_l_v, ear_l_t),
        (ear_r_v, ear_r_t),
        (tail_v, tail_t),
        (paw_v, paw_t),
    ])


# =====================================================================
# Subject 2: Benchy-Style Tugboat + Crescent Moon
# =====================================================================

def _build_crescent_moon(
    cx: float,
    cy: float,
    radius: float,
    depth: float,
    n_outer: int = 28,
    n_inner: int = 20,
) -> Tuple[np.ndarray, np.ndarray]:
    """
    Build a watertight crescent moon (弯月/月牙) resting flat on Z = 0..depth.
    Uses analytical circle-circle intersection with gently blunted printable horn tips.
    """
    r1 = radius
    r2 = radius * 0.84
    dx = radius * 0.44
    dy = radius * 0.22
    d = math.hypot(dx, dy)
    base_ang = math.atan2(dy, dx)

    # Law of cosines for intersection angle on outer circle
    cos_a = max(-0.98, min(0.98, (r1 * r1 + d * d - r2 * r2) / (2.0 * r1 * d)))
    alpha = math.acos(cos_a)

    # Outer CCW arc from base_ang + alpha to base_ang + 2*pi - alpha
    t_pad = 0.06  # Subtle horn-tip thickening for crisp 3D printing
    a_start = base_ang + alpha - t_pad
    a_end = base_ang + 2.0 * math.pi - alpha + t_pad
    outer_angs = np.linspace(a_start, a_end, n_outer)
    outer_pts = np.column_stack([cx + r1 * np.cos(outer_angs), cy + r1 * np.sin(outer_angs)])

    # Inner concave arc from p_end back to p_start: pick the arc whose midpoint lies strictly INSIDE outer circle!
    p_end = outer_pts[-1]
    p_start = outer_pts[0]
    icx, icy = cx + dx, cy + dy
    b_start = math.atan2(p_end[1] - icy, p_end[0] - icx)
    b_end_raw = math.atan2(p_start[1] - icy, p_start[0] - icx)

    # Candidate 1: CW arc (b_end_cw < b_start)
    b_end_cw = b_end_raw
    while b_end_cw > b_start:
        b_end_cw -= 2.0 * math.pi
    while b_start - b_end_cw > 2.0 * math.pi:
        b_end_cw += 2.0 * math.pi
    mid_cw = 0.5 * (b_start + b_end_cw)
    dist_cw = math.hypot(icx + r2 * math.cos(mid_cw) - cx, icy + r2 * math.sin(mid_cw) - cy)

    # Candidate 2: CCW arc (b_end_ccw > b_start)
    b_end_ccw = b_end_cw + 2.0 * math.pi
    mid_ccw = 0.5 * (b_start + b_end_ccw)
    dist_ccw = math.hypot(icx + r2 * math.cos(mid_ccw) - cx, icy + r2 * math.sin(mid_ccw) - cy)

    b_end = b_end_cw if dist_cw < dist_ccw else b_end_ccw
    inner_angs = np.linspace(b_start, b_end, n_inner)[1:-1]
    inner_pts = np.column_stack([
        icx + r2 * np.cos(inner_angs),
        icy + r2 * np.sin(inner_angs),
    ])

    poly = np.vstack([outer_pts, inner_pts]) if len(inner_pts) > 0 else outer_pts
    # Use front_scale=1.0 for concave crescent so horn tips never fold/self-intersect!
    return _make_extruded_polygon_z(poly, 0.0, depth, front_scale=1.0)


def _build_stylized_boat_subject(
    frame_w: float,
    frame_h: float,
    frame_d: float,
    water_top_y: float,
    wt: float = 4.0,
    frame_style: str = "rect",
    y_spring: float = 0.0,
) -> Tuple[np.ndarray, np.ndarray]:
    """
    Build a refined Benchy-style tugboat & crescent moon resting flat on Z = 0 (100% support-free, watertight):
    - Classic upturned Benchy bow sheer & curved keel,
    - Recessed stern deck with aft bitt/bollard,
    - Forward-raked wheelhouse cabin with overhanging roof eave,
    - Smokestack chimney with flared top collar ring,
    - Raised bow porthole medallion (prints cleanly atop hull +Z face),
    - Crescent moon (弯月) in the upper-left sky, auto-fitted inside both rect and arch frames!
    """
    inner_w = frame_w - 2.0 * wt
    hull_len = min(48.0, inner_w * 0.47)
    s = hull_len / 46.0
    hull_z = min(30.0, frame_d * 0.54)

    y_keel = water_top_y - 6.8 * s
    y_deck = water_top_y + 4.2 * s

    # 1. Benchy Hull Silhouette with Upturned Bow (微翘船头) & Stern Small Deck Cutout (船尾小甲板)
    hull_poly = [
        (-0.36 * hull_len, y_keel),                  # Stern keel corner
        (0.20 * hull_len, y_keel),                   # Forward keel
        (0.35 * hull_len, y_keel + 2.0 * s),         # Bow forefoot curve
        (0.45 * hull_len, water_top_y + 2.2 * s),    # Curved Benchy prow
        (0.52 * hull_len, y_deck + 5.2 * s),         # Upturned Benchy bow tip!
        (0.34 * hull_len, y_deck + 2.4 * s),         # Foredeck sheer
        (0.14 * hull_len, y_deck + 0.8 * s),         # Midship deck
        (-0.22 * hull_len, y_deck + 0.4 * s),        # Aft cabin junction
        (-0.26 * hull_len, y_deck - 0.8 * s),        # Stern small deck step-down
        (-0.44 * hull_len, y_deck - 0.4 * s),        # Stern little deck floor
        (-0.47 * hull_len, y_deck + 1.2 * s),        # Stern transom lip
        (-0.44 * hull_len, y_keel + 3.8 * s),        # Angled transom
    ]
    hull_v, hull_t = _make_extruded_polygon_z(hull_poly, 0.0, hull_z, front_scale=0.96)

    # 2. Stern Small Deck Cargo Box / Bollard (船尾小甲板细节)
    stern_box_v, stern_box_t = make_box(
        -0.41 * hull_len, -0.27 * hull_len,
        y_deck - 1.6 * s, y_deck + 2.6 * s,
        0.0, hull_z * 0.56,
    )
    stern_post_v, stern_post_t = make_box(
        -0.37 * hull_len, -0.32 * hull_len,
        y_deck + 2.2 * s, y_deck + 4.4 * s,
        0.0, hull_z * 0.42,
    )

    # 3. Wheelhouse Cabin (驾驶舱, Benchy forward-raked windshield profile)
    cab_z = hull_z * 0.78
    cab_poly = [
        (-0.21 * hull_len, y_deck - 1.2 * s),
        (0.15 * hull_len, y_deck - 1.2 * s),
        (0.19 * hull_len, y_deck + 12.6 * s),        # Iconic Benchy forward-tilted front wall!
        (-0.21 * hull_len, y_deck + 12.6 * s),
    ]
    cab_v, cab_t = _make_extruded_polygon_z(cab_poly, 0.0, cab_z, front_scale=0.98)

    # 4. Overhanging Wheelhouse Roof Eave (驾驶舱屋顶挑檐)
    roof_z = hull_z * 0.88
    roof_poly = [
        (-0.27 * hull_len, y_deck + 11.8 * s),       # Rear overhang eave
        (0.25 * hull_len, y_deck + 11.8 * s),        # Generous forward roof visor eave!
        (0.24 * hull_len, y_deck + 13.8 * s),
        (0.02 * hull_len, y_deck + 15.0 * s),        # Gently crowned cabin roof
        (-0.26 * hull_len, y_deck + 13.8 * s),
    ]
    roof_v, roof_t = _make_extruded_polygon_z(roof_poly, 0.0, roof_z, front_scale=0.97)

    # 5. Smokestack Chimney + Top Collar Ring (烟囱 + 烟囱顶圈)
    chim_z = hull_z * 0.62
    chim_cx = -0.05 * hull_len
    chim_hw = 2.8 * s
    chim_v, chim_t = make_box(
        chim_cx - chim_hw, chim_cx + chim_hw,
        y_deck + 13.4 * s, y_deck + 22.0 * s,
        0.0, chim_z,
    )
    collar_hw = chim_hw + 1.15 * s
    collar_v, collar_t = make_box(
        chim_cx - collar_hw, chim_cx + collar_hw,
        y_deck + 20.6 * s, y_deck + 23.0 * s,
        0.0, chim_z + 1.3 * s,
    )

    # 6. Raised Bow Porthole & Cabin Window Detail (prints cleanly on top of +Z hull/cabin faces!)
    port_v, port_t = make_cylinder(radius=2.2 * s, height=2.0, sections=16)
    port_v = port_v + np.array([0.28 * hull_len, water_top_y + 1.5 * s, hull_z - 0.3])

    win_v, win_t = make_box(
        -0.14 * hull_len, 0.10 * hull_len,
        y_deck + 5.2 * s, y_deck + 10.2 * s,
        cab_z - 0.8, cab_z + 1.4,
    )

    # 7. Crescent Moon (弯月) safely positioned inside upper-left sky for both rect & arch frames
    r_moon = min(9.8, inner_w * 0.098, frame_h * 0.115)
    mx = -inner_w * 0.21
    my = frame_h * 0.23
    if frame_style == "arch":
        r_in_arch = frame_w * 0.5 - wt
        max_r = max(4.0, r_in_arch - r_moon - 4.0)
        dx_a = mx
        dy_a = my - y_spring
        dist_a = math.hypot(dx_a, dy_a)
        if dist_a > max_r and dist_a > 1e-6:
            mx = dx_a * (max_r / dist_a)
            my = y_spring + dy_a * (max_r / dist_a)
    # Keep moon cleanly above the waterline
    my = max(my, water_top_y + r_moon + 8.0)
    moon_v, moon_t = _build_crescent_moon(mx, my, r_moon, depth=min(6.0, frame_d * 0.16))

    return merge_meshes([
        (hull_v, hull_t),
        (stern_box_v, stern_box_t),
        (stern_post_v, stern_post_t),
        (cab_v, cab_t),
        (roof_v, roof_t),
        (chim_v, chim_t),
        (collar_v, collar_t),
        (port_v, port_t),
        (win_v, win_t),
        (moon_v, moon_t),
    ])


# =====================================================================
# String Art Exact Frame-Wall Intersection & 3 Geometric Patterns
# =====================================================================

def _ray_intersect_frame_anchor(
    ox: float,
    oy: float,
    dx: float,
    dy: float,
    frame_style: str,
    hw_a: float,
    hh_a: float,
    y_bot_a: float,
    y_spring: float,
    r_a: float,
) -> Optional[Tuple[float, float]]:
    """
    Exact analytical intersection of ray (ox, oy) + t*(dx, dy) (t > 0) with the anchor perimeter
    lying inside the frame walls. Guarantees zero outer-wall piercing for both rect and arch frames!
    """
    norm = math.hypot(dx, dy)
    if norm < 1e-12:
        return None
    ux, uy = dx / norm, dy / norm
    best_t = float("inf")

    if frame_style == "arch":
        # 1. Bottom horizontal wall y = y_bot_a, |x| <= r_a
        if abs(uy) > 1e-12:
            t = (y_bot_a - oy) / uy
            if t > 1e-9:
                xh = ox + t * ux
                if abs(xh) <= r_a + 1e-6 and t < best_t:
                    best_t = t
        # 2. Left vertical wall x = -r_a, y in [y_bot_a, y_spring]
        if abs(ux) > 1e-12:
            for xw in (-r_a, r_a):
                t = (xw - ox) / ux
                if t > 1e-9:
                    yh = oy + t * uy
                    if y_bot_a - 1e-6 <= yh <= y_spring + 1e-6 and t < best_t:
                        best_t = t
        # 3. Top semicircular arch x^2 + (y - y_spring)^2 = r_a^2, y >= y_spring
        cy0 = oy - y_spring
        b = ox * ux + cy0 * uy
        c = ox * ox + cy0 * cy0 - r_a * r_a
        disc = b * b - c
        if disc >= 0.0:
            sq = math.sqrt(disc)
            for t in (-b - sq, -b + sq):
                if t > 1e-9:
                    yh = oy + t * uy
                    if yh >= y_spring - 1e-6 and t < best_t:
                        best_t = t
    else:
        if abs(ux) > 1e-12:
            for xw in (-hw_a, hw_a):
                t = (xw - ox) / ux
                if t > 1e-9:
                    yh = oy + t * uy
                    if -hh_a - 1e-6 <= yh <= hh_a + 1e-6 and t < best_t:
                        best_t = t
        if abs(uy) > 1e-12:
            for yw in (-hh_a, hh_a):
                t = (yw - oy) / uy
                if t > 1e-9:
                    xh = ox + t * ux
                    if -hw_a - 1e-6 <= xh <= hw_a + 1e-6 and t < best_t:
                        best_t = t

    if not math.isfinite(best_t):
        return None
    return (ox + best_t * ux, oy + best_t * uy)


def _clamp_point_inside_anchor(
    px: float,
    py: float,
    frame_style: str,
    hw_a: float,
    hh_a: float,
    y_bot_a: float,
    y_spring: float,
    r_a: float,
) -> Tuple[float, float]:
    """Defense-in-depth clamp ensuring no endpoint ever escapes the safe anchor boundary."""
    if frame_style == "arch":
        py = max(y_bot_a, py)
        if py > y_spring:
            dy = py - y_spring
            rr = math.hypot(px, dy)
            if rr > r_a and rr > 1e-9:
                px = px * (r_a / rr)
                py = y_spring + dy * (r_a / rr)
        else:
            px = max(-r_a, min(r_a, px))
    else:
        px = max(-hw_a, min(hw_a, px))
        py = max(-hh_a, min(hh_a, py))
    return (px, py)


def _generate_string_art_chords(
    p: SuspendedSceneParams,
    inner_w: float,
    inner_h: float,
    y_spring: float,
    r_in_arch: float,
    r_out_arch: float,
    embed: float,
    z_start: float,
    z_end: float,
    lh: float,
    strand_h: float,
    warnings_out: Optional[List[str]] = None,
) -> Tuple[List[List[float]], List[List[float]], List[float], List[float], List[float]]:
    """
    Generate geometric string-art chords for "hyperbola", "heart", or "star" patterns.
    Every chord is computed via exact boundary projection/intersection onto the anchor perimeter
    inside the frame wall so ZERO strands ever pierce the outer rect or arch wall!
    """
    pattern = (p.string_pattern or "hyperbola").strip().lower()
    if pattern not in ("hyperbola", "heart", "star"):
        pattern = "hyperbola"

    # Safe embed keeping full strand width (>= 0.85mm) inside the outer wall!
    d_emb = max(0.8, min(embed, p.wall_thickness - 0.85 - 0.5 * p.strand_width))
    hw_a = inner_w * 0.5 + d_emb
    hh_a = inner_h * 0.5 + d_emb
    y_bot_a = -p.frame_height * 0.5 + p.wall_thickness - d_emb
    r_a = min(r_in_arch + d_emb, r_out_arch - 0.90 - 0.5 * p.strand_width)

    n_chords = max(12, int(p.string_art_chords))
    raw_pairs: List[Tuple[Tuple[float, float], Tuple[float, float]]] = []

    if p.frame_style == "arch":
        y_center = 0.5 * (y_bot_a + (y_spring + r_in_arch * 0.78))
        cavity_r = min(r_in_arch, 0.5 * ((y_spring + r_in_arch) - (-p.frame_height * 0.5 + p.wall_thickness)))
    else:
        y_center = 0.0
        cavity_r = 0.5 * min(inner_w, inner_h)

    if pattern == "hyperbola":
        if p.frame_style == "arch":
            # 4-sector symmetric hyperbolic envelope strictly following arch perimeter & bottom wall
            m = max(6, n_chords // 2)
            for i in range(m):
                u = (i + 0.5) / m
                # Sector 1: right arch -> bottom (right to left)
                a_r = 0.06 * math.pi + 0.44 * math.pi * u
                p0 = (r_a * math.cos(a_r), y_spring + r_a * math.sin(a_r))
                p1 = (-r_a + (2.0 * r_a) * u, y_bot_a)
                raw_pairs.append((p0, p1))
                # Sector 2: left arch -> bottom (mirror symmetric)
                a_l = math.pi - a_r
                q0 = (r_a * math.cos(a_l), y_spring + r_a * math.sin(a_l))
                q1 = (r_a - (2.0 * r_a) * u, y_bot_a)
                raw_pairs.append((q0, q1))
            # Sector 3 & 4: upper arch cross-hyperbola connecting side walls to opposite arch
            m_side = max(4, n_chords // 4)
            for i in range(m_side):
                u = (i + 0.5) / m_side
                ys = y_bot_a + (y_spring - y_bot_a) * u
                a_opp = math.pi * (0.12 + 0.36 * u)
                raw_pairs.append(((-r_a, ys), (r_a * math.cos(a_opp), y_spring + r_a * math.sin(a_opp))))
                raw_pairs.append(((r_a, ys), (-r_a * math.cos(a_opp), y_spring + r_a * math.sin(a_opp))))
        else:
            # Classic 4-quadrant hyperbolic astroid envelope inside rectangular frame!
            m = max(6, round(n_chords * 0.45))
            for i in range(m):
                u = i / max(m - 1, 1)
                # Q1: bottom -> right
                raw_pairs.append(((-hw_a + 2.0 * hw_a * u, -hh_a), (hw_a, -hh_a + 2.0 * hh_a * u)))
                # Q3: top -> left (symmetric opposite)
                raw_pairs.append(((hw_a - 2.0 * hw_a * u, hh_a), (-hw_a, hh_a - 2.0 * hh_a * u)))
                # Q2: right -> top
                raw_pairs.append(((hw_a, -hh_a + 2.0 * hh_a * u), (hw_a - 2.0 * hw_a * u, hh_a)))
                # Q4: left -> bottom
                raw_pairs.append(((-hw_a, hh_a - 2.0 * hh_a * u), (-hw_a + 2.0 * hw_a * u, -hh_a)))

    elif pattern == "heart":
        # Clean negative-space symmetric heart tangent envelope:
        # Start tangents at upper lobe brow (t0=0.74) down to V-tip (pi-0.14) so the heart interior
        # stays crystal-clear negative space while tracing crisp twin upper lobes, top cleft, and V-tip!
        scale_h = cavity_r * 0.045
        gap_l = math.ceil(max(0.80, 4.0 * lh) / lh - 1e-9)
        min_step_l = gap_l + max(1, math.ceil(strand_h / lh - 1e-9))
        n_avail_l = max(1, int(math.floor((z_end - z_start + 1e-6) / lh)) + 1)
        max_sym_half = max(6, (1 + max(0, (n_avail_l - 1) // min_step_l)) // 2)
        half_n = min(max_sym_half, max(16, int(round(n_chords * 0.75))))
        t_vals = np.linspace(0.74, math.pi - 0.14, half_n)
        for t in t_vals:
            tf = float(t)
            st, ct = math.sin(tf), math.cos(tf)
            hx = 16.0 * (st ** 3) * scale_h
            hy = (13.0 * ct - 5.0 * math.cos(2.0 * tf) - 2.0 * math.cos(3.0 * tf) - math.cos(4.0 * tf)) * scale_h
            # Analytical derivative (tangent vector)
            tx = 48.0 * (st ** 2) * ct
            ty = -13.0 * st + 10.0 * math.sin(2.0 * tf) + 6.0 * math.sin(3.0 * tf) + 4.0 * math.sin(4.0 * tf)
            oy = y_center + hy + cavity_r * 0.10

            # Right half tangent chord + exact left mirror tangent chord
            for sign in (1.0, -1.0):
                ox_s = sign * hx
                tx_s = sign * tx
                p0 = _ray_intersect_frame_anchor(
                    ox_s, oy, tx_s, ty, p.frame_style, hw_a, hh_a, y_bot_a, y_spring, r_a,
                )
                p1 = _ray_intersect_frame_anchor(
                    ox_s, oy, -tx_s, -ty, p.frame_style, hw_a, hh_a, y_bot_a, y_spring, r_a,
                )
                if p0 is not None and p1 is not None:
                    raw_pairs.append((p0, p1))

    else:  # "star"
        # Radiant starburst beams + crisp geometric star-polygon envelope anchored strictly on frame walls!
        n_rays = max(12, n_chords)
        # 1. Alternating star-polygon chords (144-deg pentagram / 135-deg octagram envelope)
        for i in range(n_rays):
            a0 = 0.5 * math.pi + 2.0 * math.pi * i / n_rays
            step_ang = (2.0 * math.pi * 0.40) if (i % 2 == 0) else (2.0 * math.pi * 0.375)
            a1 = a0 + step_ang
            p0 = _ray_intersect_frame_anchor(
                0.0, y_center, math.cos(a0), math.sin(a0),
                p.frame_style, hw_a, hh_a, y_bot_a, y_spring, r_a,
            )
            p1 = _ray_intersect_frame_anchor(
                0.0, y_center, math.cos(a1), math.sin(a1),
                p.frame_style, hw_a, hh_a, y_bot_a, y_spring, r_a,
            )
            if p0 is not None and p1 is not None:
                raw_pairs.append((p0, p1))
        # 2. Radiant starburst diameters passing tightly around the glowing star core!
        n_burst = max(8, n_rays // 2)
        core_off = cavity_r * 0.06
        for i in range(n_burst):
            ang = math.pi * i / n_burst
            ca, sa = math.cos(ang), math.sin(ang)
            ox_b = -sa * core_off * (1.0 if i % 2 == 0 else -1.0)
            oy_b = y_center + ca * core_off * (1.0 if i % 2 == 0 else -1.0)
            p0 = _ray_intersect_frame_anchor(
                ox_b, oy_b, ca, sa, p.frame_style, hw_a, hh_a, y_bot_a, y_spring, r_a,
            )
            p1 = _ray_intersect_frame_anchor(
                ox_b, oy_b, -ca, -sa, p.frame_style, hw_a, hh_a, y_bot_a, y_spring, r_a,
            )
            if p0 is not None and p1 is not None:
                raw_pairs.append((p0, p1))

    # Filter degenerate chords & clamp endpoints inside safe anchor boundary
    valid_pairs: List[Tuple[Tuple[float, float], Tuple[float, float], float]] = []
    for p0, p1 in raw_pairs:
        c0 = _clamp_point_inside_anchor(p0[0], p0[1], p.frame_style, hw_a, hh_a, y_bot_a, y_spring, r_a)
        c1 = _clamp_point_inside_anchor(p1[0], p1[1], p.frame_style, hw_a, hh_a, y_bot_a, y_spring, r_a)
        span = math.hypot(c1[0] - c0[0], c1[1] - c0[1])
        if span >= 8.0:
            valid_pairs.append((c0, c1, span))

    # Distribute chords evenly across strictly snapped Z layers within [z_start, z_end]
    starts_list: List[List[float]] = []
    ends_list: List[List[float]] = []
    zmins_list: List[float] = []
    zmaxs_list: List[float] = []
    spans_list: List[float] = []
    string_warnings: List[str] = []

    if not valid_pairs or z_end < z_start - 1e-6:
        return starts_list, ends_list, zmins_list, zmaxs_list, spans_list

    # Hard anti-fusion Z-clearance constraint: adjacent crossing chords keep ΔZ_gap >= max(0.80, 4.0 * lh)
    gap_layers = math.ceil(max(0.80, 4.0 * lh) / lh - 1e-9)
    strand_layers = max(1, math.ceil(strand_h / lh - 1e-9))
    min_step_layers = gap_layers + strand_layers
    min_z_step = round(min_step_layers * lh, 6)
    min_gap_mm = round(gap_layers * lh, 6)

    n_avail_layers = max(1, int(math.floor((z_end - z_start + 1e-6) / lh)) + 1)
    max_safe_chords = 1 + max(0, (n_avail_layers - 1) // min_step_layers)

    if len(valid_pairs) <= max_safe_chords:
        selected = valid_pairs
    else:
        if max_safe_chords == 1:
            pick = [0]
        else:
            pick = np.linspace(0, len(valid_pairs) - 1, max_safe_chords).round().astype(int).tolist()
        selected = [valid_pairs[int(idx_p)] for idx_p in pick]
        if warnings_out is not None:
            warnings_out.append(
                f"当前景深 {p.frame_depth:.1f}mm 安全防粘连层预算有限（相邻交叉丝净空硬约束 ≥ {min_gap_mm:.2f}mm，"
                f"步距 ≥ {min_z_step:.2f}mm），已按安全防粘连间距自动抽稀至 {len(selected)} 根"
                f"（原 {len(valid_pairs)} 根），如需更多弦请增大景深 frame_depth"
            )

    n_sel = len(selected)
    if n_sel == 1:
        ks = [0]
    else:
        ideal = np.linspace(0, n_avail_layers - 1, n_sel)
        ks: List[int] = []
        for idx_p in range(n_sel):
            lo = 0 if idx_p == 0 else (ks[-1] + min_step_layers)
            hi = (n_avail_layers - 1) - (n_sel - 1 - idx_p) * min_step_layers
            k = int(round(float(ideal[idx_p])))
            k = max(lo, min(hi, k))
            ks.append(k)

    for k, (c0, c1, span) in zip(ks, selected):
        zb = round(z_start + k * lh, 6)
        if zb > z_end + 1e-6:
            break
        starts_list.append([c0[0], c0[1]])
        ends_list.append([c1[0], c1[1]])
        zmins_list.append(zb)
        zmaxs_list.append(round(zb + strand_h, 6))
        spans_list.append(span)

    return starts_list, ends_list, zmins_list, zmaxs_list, spans_list


# =====================================================================
# Main Scene Generator
# =====================================================================

def generate_suspended_scene(
    params: SuspendedSceneParams | None = None,
    custom_stl_bytes: Optional[bytes] = None,
) -> Dict[str, Any]:
    """
    Generate a complete framed suspended-strand 3D model (Rain Curtain / Water Suspension / String Art).
    """
    p = params or SuspendedSceneParams()
    lh = p.layer_height
    strand_h = max(lh, snap_to_layer(p.strand_height, lh))
    z_pitch = snap_pitch(p.z_pitch, lh)
    wt = p.wall_thickness
    embed = min(p.anchor_embed, wt - 0.8)  # Never pierce outer surface of frame!

    # 1. Outer rigid frame
    y_spring = p.frame_height * 0.5 - wt
    r_in_arch = p.frame_width * 0.5 - wt
    r_out_arch = p.frame_width * 0.5
    if p.frame_style == "arch":
        frame_v, frame_t, y_spring = _build_arch_frame(p.frame_width, p.frame_height, p.frame_depth, wt, p.back_wall_thickness)
    else:
        open_sides = (p.scene_type == "rain_mushroom")
        frame_v, frame_t = _build_rect_frame(p.frame_width, p.frame_height, p.frame_depth, wt, p.back_wall_thickness, open_sides)

    # 2. Subject mesh (built-in or user-uploaded STL auto-scaled & positioned!)
    subj_v = np.zeros((0, 3), dtype=np.float64)
    subj_t = np.zeros((0, 3), dtype=np.int32)

    inner_w = p.frame_width - 2 * wt
    inner_h = p.frame_height - 2 * wt
    water_top_y = -inner_h * 0.5 + inner_h * p.water_fill_ratio

    if custom_stl_bytes:
        lv, lt = load_stl_bytes(custom_stl_bytes)
        # Auto-fit into 55% of inner frame width/height/depth and rest back on Z=0 for support-free printing
        bmin, bmax = lv.min(axis=0), lv.max(axis=0)
        ext = bmax - bmin
        scale = min((inner_w * 0.55) / max(float(ext[0]), 1e-3),
                    (inner_h * 0.55) / max(float(ext[1]), 1e-3),
                    (p.frame_depth * 0.65) / max(float(ext[2]), 1e-3))
        lv = lv * scale
        bmin, bmax = lv.min(axis=0), lv.max(axis=0)
        cx, cy = 0.5 * (bmin[0] + bmax[0]), 0.5 * (bmin[1] + bmax[1])
        target_y = water_top_y if p.scene_type == "water_suspended" else 0.0
        lv = lv + np.array([-cx, target_y - cy, -bmin[2]])
        subj_v, subj_t = lv, lt
    elif p.scene_type == "rain_mushroom":
        subj_v, subj_t = _build_mushroom_subject(p.frame_width, p.frame_height, p.frame_depth, wt)
    elif p.scene_type == "water_suspended":
        subj_v, subj_t = _build_stylized_boat_subject(
            p.frame_width, p.frame_height, p.frame_depth, water_top_y,
            wt=wt, frame_style=p.frame_style, y_spring=y_spring,
        )

    # 3. Generate Horizontal Suspended Strands!
    z_start = snap_to_layer(max(p.back_wall_thickness + 0.6, 2.0), lh)
    z_end = snap_to_layer(p.frame_depth - 2.0 - strand_h, lh)
    z_levels: List[float] = []
    zc = z_start
    while zc <= z_end + 1e-6:
        z_levels.append(round(zc, 6))
        zc += z_pitch

    starts_list: List[List[float]] = []
    ends_list: List[List[float]] = []
    zmins_list: List[float] = []
    zmaxs_list: List[float] = []
    spans_list: List[float] = []
    string_warnings: List[str] = []

    if p.scene_type == "rain_mushroom":
        # Strands run vertically along Y (horizontal on print bed!) from TOP ceiling to BOTTOM floor.
        # For arch frames, top anchor follows exact arch ceiling so zero strands pierce outside the arch!
        y_bot_anchor = -inner_h * 0.5 - embed
        xs = np.arange(-inner_w * 0.5 + p.xy_pitch * 0.5, inner_w * 0.5 - p.xy_pitch * 0.4, p.xy_pitch)

        def _top_ceiling_y(x_val: float) -> Tuple[float, float]:
            if p.frame_style == "arch":
                if abs(x_val) >= r_in_arch - 0.5:
                    return (y_spring, y_spring)
                y_in = y_spring + math.sqrt(max(0.0, r_in_arch * r_in_arch - x_val * x_val))
                y_out_max = y_spring + math.sqrt(max(0.0, (r_out_arch - 0.85) ** 2 - x_val * x_val))
                return (y_in, min(y_in + embed, y_out_max))
            return (inner_h * 0.5, inner_h * 0.5 + embed)

        ray_origins = []
        ray_meta = []
        for z_bot in z_levels:
            z_mid = z_bot + strand_h * 0.5
            for x in xs:
                xf = float(x)
                y_ceil, y_top_anch = _top_ceiling_y(xf)
                if y_ceil - (-inner_h * 0.5) < 4.0:
                    continue
                ray_origins.append([xf, y_ceil - 0.1, z_mid])
                ray_meta.append((xf, z_bot, y_ceil, y_top_anch))

        hit_y_map: Dict[int, float] = {}
        if len(subj_t) > 0 and len(ray_origins) > 0:
            origins = np.array(ray_origins, dtype=np.float64)
            hit_y_map = raycast_down_y(subj_v, subj_t, origins)

        for r_idx, (x, z_bot, y_ceil, y_top_anch) in enumerate(ray_meta):
            if r_idx in hit_y_map:
                y_end = max(y_bot_anchor, hit_y_map[r_idx] - 2.0)
                span = y_ceil - hit_y_map[r_idx]
            else:
                y_end = y_bot_anchor
                span = y_ceil - (-inner_h * 0.5)
            if span >= 2.0:
                starts_list.append([x, y_top_anch])
                ends_list.append([x, y_end])
                zmins_list.append(z_bot)
                zmaxs_list.append(round(z_bot + strand_h, 6))
                spans_list.append(span)

    elif p.scene_type == "water_suspended":
        # Horizontal water strands along X from LEFT wall (-inner_w/2) to RIGHT wall (+inner_w/2)
        # Respecting arch curvature if water rises above y_spring!
        ys = np.arange(-inner_h * 0.5 + p.xy_pitch * 0.6, water_top_y + 1e-6, p.xy_pitch)
        for z_bot in z_levels:
            for y in ys:
                yf = float(y)
                if p.frame_style == "arch" and yf > y_spring:
                    dy = yf - y_spring
                    if dy >= r_in_arch - 1.0:
                        continue
                    x_in = math.sqrt(max(0.0, r_in_arch * r_in_arch - dy * dy))
                    x_out_max = math.sqrt(max(0.0, (r_out_arch - 0.85) ** 2 - dy * dy))
                    x_anch = min(x_in + embed, x_out_max)
                    span = 2.0 * x_in
                else:
                    x_anch = inner_w * 0.5 + embed
                    span = inner_w
                starts_list.append([-x_anch, yf])
                ends_list.append([x_anch, yf])
                zmins_list.append(z_bot)
                zmaxs_list.append(round(z_bot + strand_h, 6))
                spans_list.append(span)

    else:  # string_art
        starts_list, ends_list, zmins_list, zmaxs_list, spans_list = _generate_string_art_chords(
            p, inner_w, inner_h, y_spring, r_in_arch, r_out_arch, embed, z_start, z_end, lh, strand_h,
            warnings_out=string_warnings,
        )

    starts = np.array(starts_list, dtype=np.float64) if starts_list else np.zeros((0, 2))
    ends = np.array(ends_list, dtype=np.float64) if ends_list else np.zeros((0, 2))
    strands_v, strands_t = make_beams_batch(
        starts, ends, p.strand_width,
        np.array(zmins_list, dtype=np.float64),
        np.array(zmaxs_list, dtype=np.float64),
    )

    all_v, all_t = merge_meshes([(frame_v, frame_t), (subj_v, subj_t), (strands_v, strands_t)])
    vmin = all_v.min(axis=0)
    vmax = all_v.max(axis=0)
    shift = np.array([-0.5 * (vmin[0] + vmax[0]), -0.5 * (vmin[1] + vmax[1]), -vmin[2]], dtype=np.float64)
    all_v += shift
    frame_v += shift
    if len(subj_v):
        subj_v += shift
    strands_v += shift

    max_span = float(max(spans_list)) if spans_list else 0.0
    min_span = float(min(spans_list)) if spans_list else 0.0
    needs_arachne = p.strand_width <= 0.45

    warnings = list(string_warnings)
    if max_span > 95.0:
        warnings.append(f"最大悬空跨度 {max_span:.1f}mm 超过 95mm 极限区，建议缩小外框宽度或使用干爽 PLA + 30mm/s 桥速")
    if needs_arachne:
        warnings.append("单丝宽 <= 0.45mm，切片必须启用 Arachne 墙生成器（导出 .3mf 已自动预配置）")

    color_map = {
        "rain_mushroom": "#3096E2",
        "water_suspended": "#1E88E5",
        "string_art": "#F59E0B",
    }

    slicer_profile = {
        "layer_height": lh,
        "initial_layer_print_height": lh,
        "wall_generator": "arachne" if needs_arachne else "classic",
        "detect_thin_wall": 1 if needs_arachne else 0,
        "bridge_speed": 35 if max_span > 60 else 45,
        "fan_max_speed": 100,
        "enable_support": 0,
        "brim_type": "no_brim",
        "brim_width": 0,
        "filament_color": color_map.get(p.scene_type, "#3096E2"),
        "filament_type": "PLA",
    }

    pattern_labels = {
        "hyperbola": "双曲包络",
        "heart": "浪漫心形",
        "star": "放射星芒",
    }
    pat_tag = pattern_labels.get((p.string_pattern or "hyperbola").strip().lower(), "双曲包络")
    title_map = {
        "rain_mushroom": "框内悬空雨幕 + 避雨蘑菇小兔 (Rain Bunny)",
        "water_suspended": "框内水面分层悬浮 + Benchy 拖船 (Water Boat)",
        "string_art": f"框内多层几何弦艺 · {pat_tag} (String Art)",
    }

    parts = {
        "frame": (frame_v, frame_t),
        "subject": (subj_v, subj_t),
        "strands": (strands_v, strands_t),
    }
    bbox_mm = [round(float(x), 2) for x in (all_v.max(axis=0) - all_v.min(axis=0))]
    print_estimate = _estimate_print_metrics(parts, lh, len(starts_list), bbox_mm)
    actual_layers = len(set(zmins_list)) if p.scene_type == "string_art" else len(z_levels)

    return {
        "verts": all_v,
        "tris": all_t,
        "parts": parts,
        "stats": {
            "mode": "suspended_scene",
            "title": title_map.get(p.scene_type, "悬空丝景"),
            "bbox_mm": bbox_mm,
            "triangle_count": int(len(all_t)),
            "strand_count": int(len(starts_list)),
            "strand_layers": int(actual_layers),
            "strand_section_mm": [round(p.strand_width, 2), round(strand_h, 2)],
            "z_pitch_mm": round(z_pitch, 2),
            "span_range_mm": [round(min_span, 1), round(max_span, 1)],
            "support_free": True,
            "print_estimate": print_estimate,
            "slicer_profile": slicer_profile,
            "warnings": warnings,
            "params": asdict(p),
        },
    }
