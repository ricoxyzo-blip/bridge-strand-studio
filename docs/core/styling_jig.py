"""
Printable 70C Hot-Water Styling Jig Toolkit (配套可打印热塑定型治具) matched to the user's Santa Beard!
Returns 3 cleanly separated, ergonomic, 100% support-free tools laid flat on the print bed (Z=0):
  1. parting_plug (嘴部八字分流塞):
     Arch-matched mouth plug with ergonomic back finger-pull tab, tactile anti-slip grip ridges
     on the top parting wedge & grip handle, and raised front inverted-V parting wedge so 70C
     hot-water-softened upper-lip strands sweep cleanly left & right and NEVER cover the mouth!
  2. beard_comb (宽齿顺毛梳):
     Ergonomic wide-tooth comb (12 smooth rounded + 45-deg beveled-tip teeth, ~3.4mm gap) with
     anti-slip ribbed finger handle for brushing softened PLA beard strands cleanly downward.
  3. curl_rod (Ø12mm 卷毛定型棒):
     Flattened-bottom Ø12mm curling barrel with twin end-stop flanges for rolling classic curly Santa tips!
"""
from __future__ import annotations
import math
import numpy as np
from typing import Dict, Any, List, Tuple
from shapely.geometry import Polygon
from shapely.geometry.polygon import orient as shapely_orient
from .mesh_utils import (
    make_box,
    make_centered_box,
    make_cylinder,
    rotate_verts,
    merge_meshes,
    estimate_print_metrics,
)


def _make_lofted_convex_solid(rings_xyz: List[np.ndarray]) -> Tuple[np.ndarray, np.ndarray]:
    """
    Build a 100% watertight solid with outward CCW normals from K >= 2 matching CCW convex rings
    stacked in ascending Z order.
    """
    k = len(rings_xyz)
    m = len(rings_xyz[0])
    bot_c = rings_xyz[0].mean(axis=0)
    top_c = rings_xyz[-1].mean(axis=0)

    verts = np.vstack(rings_xyz + [bot_c[None, :], top_c[None, :]]).astype(np.float64)
    bot_idx = k * m
    top_idx = k * m + 1

    tris: List[List[int]] = []
    # Bottom cap (-Z outward)
    for i in range(m):
        j = (i + 1) % m
        tris.append([bot_idx, j, i])
    # Side wall strips between consecutive rings
    for r in range(k - 1):
        b0 = r * m
        b1 = (r + 1) * m
        for i in range(m):
            j = (i + 1) % m
            tris.append([b0 + i, b0 + j, b1 + j])
            tris.append([b0 + i, b1 + j, b1 + i])
    # Top cap (+Z outward)
    top_base = (k - 1) * m
    for i in range(m):
        j = (i + 1) % m
        tris.append([top_idx, top_base + i, top_base + j])

    return verts, np.array(tris, dtype=np.int32)


def _make_grip_rib(
    xmin: float,
    xmax: float,
    ymin: float,
    ymax: float,
    z_bot: float,
    z_top: float,
    bevel: float = 0.32,
) -> Tuple[np.ndarray, np.ndarray]:
    """Create a watertight, support-free trapezoidal anti-slip grip ridge tapering cleanly upward."""
    bx = min(bevel, max(0.05, (xmax - xmin) * 0.30))
    by = min(bevel, max(0.05, (ymax - ymin) * 0.30))
    r0 = np.array([
        [xmin, ymin, z_bot],
        [xmax, ymin, z_bot],
        [xmax, ymax, z_bot],
        [xmin, ymax, z_bot],
    ], dtype=np.float64)
    r1 = np.array([
        [xmin + bx, ymin + by, z_top],
        [xmax - bx, ymin + by, z_top],
        [xmax - bx, ymax - by, z_top],
        [xmin + bx, ymax - by, z_top],
    ], dtype=np.float64)
    return _make_lofted_convex_solid([r0, r1])


def _make_beveled_comb_tooth(
    cx: float,
    y_tip: float,
    y_root: float,
    half_w: float,
    height: float,
) -> Tuple[np.ndarray, np.ndarray]:
    """
    Create a single watertight comb tooth lying flat on Z=0 with a smooth rounded bullet-nose tip
    in XY AND a silky 45-deg top-edge chamfer along the tip & flanks (100% support-free!).
    """
    n_arc = 9
    nose_len = min(4.2, (y_root - y_tip) * 0.25)

    def _tooth_ring(hw: float, tip_y: float, root_y: float, z: float) -> np.ndarray:
        n_l = min(nose_len, max(1.0, (root_y - tip_y) * 0.35))
        y_arc_c = tip_y + n_l
        # CCW contour: root-right -> root-left -> rounded tip arc (-pi to 0, i.e. left -> tip -> right)
        pts = [
            [cx + hw, root_y, z],
            [cx - hw, root_y, z],
        ]
        for k in range(n_arc):
            ang = math.pi + math.pi * (k / (n_arc - 1))  # pi (left) -> 1.5*pi (tip) -> 2*pi (right)
            pts.append([cx + hw * math.cos(ang), y_arc_c + n_l * math.sin(ang), z])
        return np.array(pts, dtype=np.float64)

    ch = min(0.85, height * 0.28)
    z_mid = height - ch
    r_bot = _tooth_ring(half_w, y_tip, y_root, 0.0)
    r_mid = _tooth_ring(half_w, y_tip, y_root, z_mid)
    r_top = _tooth_ring(max(0.45, half_w - 0.55), y_tip + 0.95, y_root - 0.25, height)
    return _make_lofted_convex_solid([r_bot, r_mid, r_top])


def _build_mouth_insert_polygon(
    mouth_half_width: float,
    mouth_height: float,
    clearance: float = 0.40,
    mouth_bottom_z: float | None = None,
    mouth_top_z: float | None = None,
    total_height: float | None = None,
) -> Polygon:
    """
    Build the exact filleted Gothic mouth cavity polygon matching santa_beard._build_mouth_polygon_sz
    (including buffer(-2.2).buffer(2.2) corner rounding), then inset by `clearance` mm for a snug,
    zero-interference fit in 70C hot water. Centered in Y around 0.
    """
    s_mw = max(12.0, float(mouth_half_width))
    z_bot_c = 0.0 if mouth_bottom_z is None else float(mouth_bottom_z)
    z_top = (z_bot_c + max(14.0, float(mouth_height))) if mouth_top_z is None else float(mouth_top_z)
    z_corner = z_bot_c + 6.0
    z_peak = max(z_top, z_corner + s_mw * 0.92)
    if total_height is not None:
        z_peak = min(z_peak, float(total_height) - 10.5)

    mouth_pts: List[Tuple[float, float]] = []
    for k in range(33):
        u = -1.0 + 2.0 * (k / 32.0)
        mouth_pts.append((u * s_mw, z_bot_c + (z_corner - z_bot_c) * (u * u)))
    for k in range(1, 25):
        t = k / 24.0
        mouth_pts.append((s_mw * (1.0 - t), z_corner + (z_peak - z_corner) * (t ** 0.92)))
    for k in range(1, 24):
        t = k / 24.0
        mouth_pts.append((-s_mw * t, z_corner + (z_peak - z_corner) * ((1.0 - t) ** 0.92)))

    mouth_poly = Polygon(mouth_pts).buffer(-2.2, join_style=1).buffer(2.2, join_style=1, quad_segs=14)
    plug_poly = mouth_poly.buffer(-clearance, join_style=1, quad_segs=12)
    if plug_poly.is_empty:
        plug_poly = mouth_poly.convex_hull.buffer(-clearance, join_style=1, quad_segs=12)
    plug_poly = plug_poly.simplify(0.05, preserve_topology=True)
    # Keep strictly convex CCW ring for watertight lofting
    return shapely_orient(plug_poly.convex_hull, sign=1.0)


def generate_styling_jig_kit(
    mouth_half_width: float = 23.0,
    mouth_height: float = 25.0,
    mouth_bottom_z: float | None = None,
    mouth_top_z: float | None = None,
    total_height: float | None = None,
) -> Dict[str, Any]:
    """
    Generate the 3-piece printable heat-styling toolkit lying flat on Z=0 (100% support-free!).
    Returns combined mesh (`verts`, `tris`) AND individual colorable `parts` for interactive 3D preview!
    """
    # ---------- 1. Mustache Parting Plug (left side of plate, X ~ -46mm) ----------
    # Match the real buffer(-2.2).buffer(2.2) filleted mouth cavity from santa_beard.py minus 0.40mm clearance per side!
    plug_poly = _build_mouth_insert_polygon(
        mouth_half_width=mouth_half_width,
        mouth_height=mouth_height,
        clearance=0.40,
        mouth_bottom_z=mouth_bottom_z,
        mouth_top_z=mouth_top_z,
        total_height=total_height,
    )
    mb = plug_poly.bounds
    y_mid = 0.5 * (mb[1] + mb[3])
    core_hw = 0.5 * (mb[2] - mb[0])
    core_y_min = mb[1] - y_mid
    core_y_max = mb[3] - y_mid
    ph = max(16.0, mb[3] - mb[1])

    cx_p = -46.0
    plug_parts = []
    y_plate_min = core_y_min - 3.0
    y_plate_max = core_y_max + 3.0
    # Smooth ergonomic backing plate (Z=0..2.4mm)
    plug_parts.append(make_box(cx_p - core_hw - 5.0, cx_p + core_hw + 5.0, y_plate_min, y_plate_max, 0.0, 2.4))
    # Ergonomic rear finger-pull grip handle tab (flat on Z=0..2.6mm)
    grip_y0 = y_plate_min - 11.0
    grip_y1 = y_plate_min + 0.8
    plug_parts.append(make_box(cx_p - 12.5, cx_p + 12.5, grip_y0, grip_y1, 0.0, 2.6))
    # Anti-slip grip ridges on the finger-pull handle (4 parallel chamfered tactile ribs)
    for ry in np.linspace(grip_y0 + 1.8, y_plate_min - 1.6, 4):
        plug_parts.append(_make_grip_rib(cx_p - 10.0, cx_p + 10.0, float(ry - 0.75), float(ry + 0.75), 2.4, 3.45, bevel=0.32))

    # Exact filleted Gothic-arch mouth insert core (Z=2.2..9.0mm, 0.40mm clearance all around!)
    coords_xy = np.asarray(plug_poly.exterior.coords[:-1], dtype=np.float64)
    core_xy = np.column_stack([cx_p + coords_xy[:, 0], coords_xy[:, 1] - y_mid])
    ring_bot = np.column_stack([core_xy, np.full(len(core_xy), 2.2)])
    ring_top = np.column_stack([core_xy, np.full(len(core_xy), 9.0)])
    plug_parts.append(_make_lofted_convex_solid([ring_bot, ring_top]))

    # Anti-slip thumb-press grip ribs on left & right backing plate shoulders (strictly outside core, Z=2.2..3.15mm)
    for sign in (-1.0, 1.0):
        sx0 = cx_p + sign * (core_hw + 0.6)
        sx1 = cx_p + sign * (core_hw + 4.4)
        s_lo, s_hi = min(sx0, sx1), max(sx0, sx1)
        for ry in np.linspace(core_y_min * 0.72, core_y_max * 0.65, 4):
            plug_parts.append(_make_grip_rib(s_lo, s_hi, float(ry - 0.75), float(ry + 0.75), 2.2, 3.15, bevel=0.30))

    # Inverted-V center parting ridge on top (Z=9.0..15.5mm) — stays cleanly inside arch tip!
    ridge_y_min = max(core_y_min + 2.0, -ph * 0.30)
    ridge_y_max = min(ph * 0.46, core_y_max - 3.2)
    plug_parts.append(make_box(cx_p - 2.4, cx_p + 2.4, ridge_y_min, ridge_y_max, 9.0, 15.5))
    # Tactile anti-slip grip ridges along the crown of the top parting ridge (Z=15.3..16.25mm)
    for ry in np.linspace(ridge_y_min + 1.4, ridge_y_max - 1.4, 5):
        plug_parts.append(_make_grip_rib(cx_p - 2.15, cx_p + 2.15, float(ry - 0.72), float(ry + 0.72), 15.3, 16.25, bevel=0.32))

    # Little diagonal guide wings on left & right of ridge
    wing_len = min(11.0, core_hw * 0.46)
    wing_x = min(6.5, core_hw * 0.26)
    wing_y = min(ph * 0.16, core_y_max - 8.2)
    for sign in (-1.0, 1.0):
        wv, wt = make_centered_box((wing_len, 3.0, 5.0))
        wv = rotate_verts(wv, sign * math.radians(-26.0), (0.0, 0.0, 1.0))
        wv = wv + np.array([cx_p + sign * wing_x, wing_y, 11.5])
        plug_parts.append((wv, wt))
    plug_v, plug_t = merge_meshes(plug_parts)

    # ---------- 2. Wide-Tooth Beard Styling Comb (right-bottom of plate, X ~ +26mm, Y ~ -10mm) ----------
    cx_c = 26.0
    comb_w = 72.0
    comb_t = 3.6
    comb_parts = []
    # Ergonomic comb spine + finger grip handle
    comb_parts.append(make_box(cx_c - comb_w * 0.5, cx_c + comb_w * 0.5, -2.0, 12.0, 0.0, comb_t))
    comb_parts.append(make_box(cx_c - 12.0, cx_c + 12.0, 11.5, 22.0, 0.0, comb_t))
    # Anti-slip grip ridges on comb handle top (Z=comb_t-0.2..comb_t+0.75)
    for ry in np.linspace(13.2, 20.2, 4):
        comb_parts.append(_make_grip_rib(cx_c - 9.5, cx_c + 9.5, float(ry - 0.65), float(ry + 0.65), comb_t - 0.2, comb_t + 0.75, bevel=0.28))
    # 12 wide smooth comb teeth with rounded bullet-nose tips & 45-deg top chamfer (zero snagging!)
    for tx in np.linspace(cx_c - comb_w * 0.5 + 2.2, cx_c + comb_w * 0.5 - 2.2, 12):
        comb_parts.append(_make_beveled_comb_tooth(float(tx), y_tip=-28.5, y_root=-1.5, half_w=1.28, height=comb_t))
    comb_v, comb_t_arr = merge_meshes(comb_parts)

    # ---------- 3. Ø12mm Curling Barrel Rod with End Flanges (right-top, X ~ +26mm, Y ~ +34mm) ----------
    rod_parts = []
    rv, rt = make_cylinder(radius=6.0, height=78.0, sections=36)
    rv = rotate_verts(rv, math.pi * 0.5, (0.0, 1.0, 0.0)) + np.array([cx_c, 34.0, 5.2])
    rv[:, 2] = np.maximum(rv[:, 2], 0.0)  # Flat bed contact for support-free printing
    rod_parts.append((rv, rt))
    # Twin end-stop flanges so rolled strands don't slip off the barrel
    for sign in (-1.0, 1.0):
        fv, ft = make_cylinder(radius=8.5, height=3.0, sections=36)
        fv = rotate_verts(fv, math.pi * 0.5, (0.0, 1.0, 0.0)) + np.array([cx_c + sign * 39.0, 34.0, 5.2])
        fv[:, 2] = np.maximum(fv[:, 2], 0.0)
        rod_parts.append((fv, ft))
    rod_v, rod_t = merge_meshes(rod_parts)

    # Combine & center cleanly on print bed (Z_min = 0)
    all_v, all_t = merge_meshes([(plug_v, plug_t), (comb_v, comb_t_arr), (rod_v, rod_t)])
    vmin = all_v.min(axis=0)
    vmax = all_v.max(axis=0)
    shift = np.array([-0.5 * (vmin[0] + vmax[0]), -0.5 * (vmin[1] + vmax[1]), -vmin[2]], dtype=np.float64)
    all_v += shift
    plug_v += shift
    comb_v += shift
    rod_v += shift

    parts_dict = {
        "parting_plug": (plug_v, plug_t),
        "beard_comb": (comb_v, comb_t_arr),
        "curl_rod": (rod_v, rod_t),
    }
    bbox_mm = [round(float(x), 2) for x in (all_v.max(axis=0) - all_v.min(axis=0))]
    print_estimate = estimate_print_metrics(parts_dict, layer_height=0.20, strand_count=0, bbox_mm=bbox_mm)

    return {
        "verts": all_v,
        "tris": all_t,
        "parts": parts_dict,
        "stats": {
            "title": "圣诞胡子 70°C 热水定型治具套件（分流塞 + 顺毛梳 + 卷毛棒）",
            "bbox_mm": bbox_mm,
            "triangle_count": int(len(all_t)),
            "print_estimate": print_estimate,
            "slicer_profile": {
                "layer_height": 0.20,
                "initial_layer_print_height": 0.20,
                "wall_generator": "classic",
                "detect_thin_wall": 0,
                "bridge_speed": 50,
                "fan_max_speed": 100,
                "enable_support": 0,
                "sparse_infill_density": "15%",
                "brim_type": "no_brim",
                "brim_width": 0,
                "filament_color": "#EF4444",
                "filament_type": "PLA",
            },
        },
    }
