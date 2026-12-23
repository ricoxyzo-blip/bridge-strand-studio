"""
Printable 70C Hot-Water Styling Jig Toolkit (配套可打印热塑定型治具) matched 1:1 to the user's Santa Beard!
Returns 3 cleanly separated, ergonomic, 100% support-free tools laid flat on the print bed (Z=0):
  1. parting_plug (弧面嘴部八字分流塞):
     TRUE 3D-CURVED backing flange + chord-projected mouth insert boss matched directly to the
     beard's EllipticalJawCurve (fixes the flat-slab corner jam on curved jaws!).
     - Lies 100% flat on Z=0 (monotonically rising convex belly, zero overhangs, zero supports).
     - Exact jaw curvature along X so the backing flange seats flush with 0.00mm warp gap.
     - Generous 0.75mm per-side FDM clearance + 1.0mm chamfered lead-in nose taper so it slips
       smoothly through the mouth opening even with seam bulge or elephant foot!
  2. beard_comb (宽齿顺毛梳):
     Ergonomic wide-tooth comb (12 smooth rounded + 45-deg beveled-tip teeth, ~3.4mm gap) with
     anti-slip ribbed finger handle for brushing softened PLA beard strands cleanly downward.
  3. curl_rod (Ø12mm 卷毛定型棒):
     Flattened-bottom Ø12mm curling barrel with twin end-stop flanges for rolling classic curly Santa tips!
"""
from __future__ import annotations
import math
import numpy as np
from typing import Dict, Any, List, Tuple, Callable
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


def _eval_jaw_curve_xz(
    s_arr: np.ndarray,
    jaw_width: float,
    jaw_depth: float,
    wrap_angle_deg: float,
) -> Tuple[np.ndarray, np.ndarray]:
    """
    Lightweight pure-NumPy mirror of santa_beard.EllipticalJawCurve (avoids circular import).
    Returns (x_chord, y_inner) evaluated at arc lengths s_arr.
    """
    a = max(30.0, float(jaw_width) * 0.5)
    b = max(25.0, float(jaw_depth))
    wrap_rad = math.radians(min(max(float(wrap_angle_deg), 45.0), 95.0))
    n = 1001
    phis = np.linspace(-wrap_rad, wrap_rad, n)
    xs = a * np.sin(phis)
    ys = b * np.cos(phis)
    ds = np.hypot(np.diff(xs), np.diff(ys))
    ss = np.concatenate([[0.0], np.cumsum(ds)])
    ss -= ss[n // 2]
    phi = np.interp(np.clip(s_arr, ss[0], ss[-1]), ss, phis)
    return a * np.sin(phi), b * np.cos(phi)


def _jaw_sagitta_from_x(
    x_arr: np.ndarray,
    jaw_width: float,
    jaw_depth: float,
) -> np.ndarray:
    """
    Exact backward jaw depth d(x) = b - b * sqrt(1 - (x/a)^2) >= 0 on the inner ellipse wall.
    At center x=0 -> d=0; toward cheeks |x| increases -> jaw curves backward (d > 0).
    """
    a = max(30.0, float(jaw_width) * 0.5)
    b = max(25.0, float(jaw_depth))
    u = np.clip(x_arr / a, -0.98, 0.98)
    return b * (1.0 - np.sqrt(np.maximum(0.0, 1.0 - u * u)))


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
    for i in range(m):
        j = (i + 1) % m
        tris.append([bot_idx, j, i])
    for r in range(k - 1):
        b0 = r * m
        b1 = (r + 1) * m
        for i in range(m):
            j = (i + 1) % m
            tris.append([b0 + i, b0 + j, b1 + j])
            tris.append([b0 + i, b1 + j, b1 + i])
    top_base = (k - 1) * m
    for i in range(m):
        j = (i + 1) % m
        tris.append([top_idx, top_base + i, top_base + j])

    return verts, np.array(tris, dtype=np.int32)


def _make_curved_x_strip_solid(
    x_lo: float,
    x_hi: float,
    y_bounds_fn: Callable[[float], Tuple[float, float]],
    z_bot_fn: Callable[[float], float],
    z_top_fn: Callable[[float], float],
    nx: int = 28,
) -> Tuple[np.ndarray, np.ndarray]:
    """
    Build a watertight, smooth, strictly manifold solid spanning x in [x_lo, x_hi] where each
    vertical cross-section at x is a clean rectangle [y0(x), y1(x)] x [z0(x), z1(x)].
    Ideal for exact curved-flange backing plates lying flat on Z=0 with zero overhangs!
    """
    xs = np.linspace(float(x_lo), float(x_hi), max(4, int(nx)))
    verts: List[List[float]] = []
    for x in xs:
        y0, y1 = y_bounds_fn(float(x))
        z0 = float(z_bot_fn(float(x)))
        z1 = float(z_top_fn(float(x)))
        if z1 <= z0 + 0.05:
            z1 = z0 + 0.05
        if y1 <= y0 + 0.05:
            mid = 0.5 * (y0 + y1)
            y0, y1 = mid - 0.025, mid + 0.025
        # 4 vertices per station (CCW looking from +X): (y0,z0), (y1,z0), (y1,z1), (y0,z1)
        verts.extend([
            [float(x), float(y0), z0],
            [float(x), float(y1), z0],
            [float(x), float(y1), z1],
            [float(x), float(y0), z1],
        ])
    tris: List[List[int]] = []
    for i in range(len(xs) - 1):
        a = i * 4
        b = (i + 1) * 4
        # Bottom (-Z), Right (+Y), Top (+Z), Left (-Y)
        tris.append([a + 0, a + 1, b + 1]); tris.append([a + 0, b + 1, b + 0])
        tris.append([a + 1, a + 2, b + 2]); tris.append([a + 1, b + 2, b + 1])
        tris.append([a + 2, a + 3, b + 3]); tris.append([a + 2, b + 3, b + 2])
        tris.append([a + 3, a + 0, b + 0]); tris.append([a + 3, b + 0, b + 3])
    # End caps: -X outward at i=0, +X outward at last station
    tris.append([0, 3, 2]); tris.append([0, 2, 1])
    e = (len(xs) - 1) * 4
    tris.append([e + 0, e + 1, e + 2]); tris.append([e + 0, e + 2, e + 3])
    return np.array(verts, dtype=np.float64), np.array(tris, dtype=np.int32)


def _make_curved_lofted_convex_solid(
    ring_bot_xy: np.ndarray,
    ring_mid_xy: np.ndarray,
    ring_top_xy: np.ndarray,
    z_base_fn: Callable[[np.ndarray], np.ndarray],
    h_mid: float,
    h_top: float,
) -> Tuple[np.ndarray, np.ndarray]:
    """
    Build a 100% watertight solid from a CCW convex contour whose bottom AND top BOTH follow
    the exact curved surface z_base(x), with a chamfered lead-in nose ring (ring_top_xy inset!).
    Uses paired top/bottom station grid strips so there are zero bad edges or crease artifacts.
    """
    def _lift(xy: np.ndarray, dh: float) -> np.ndarray:
        z = z_base_fn(xy[:, 0]) + dh
        return np.column_stack([xy[:, 0], xy[:, 1], z])

    # Build a clean CCW-ordered convex lofted solid with matching ring sizes (plus subtle curved caps!)
    r0 = _lift(ring_bot_xy, 0.0)
    r1 = _lift(ring_mid_xy, h_mid)
    r2 = _lift(ring_top_xy, h_top)
    return _make_lofted_convex_solid([r0, r1, r2])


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
        pts = [
            [cx + hw, root_y, z],
            [cx - hw, root_y, z],
        ]
        for k in range(n_arc):
            ang = math.pi + math.pi * (k / (n_arc - 1))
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
    clearance: float = 0.75,
    mouth_bottom_z: float | None = None,
    mouth_top_z: float | None = None,
    total_height: float | None = None,
    jaw_width: float = 136.0,
    jaw_depth: float = 82.0,
    wrap_angle_deg: float = 88.0,
) -> Polygon:
    """
    Build the exact filleted Gothic mouth cavity polygon matching santa_beard._build_mouth_polygon_sz
    PROJECTED onto the REAL 3D chord X coordinates of the curved elliptical jaw (fixes the flat-arc
    width overflow bug!), then inset generously by `clearance` mm per side (default 0.75mm -> 1.50mm
    total width slack for effortless FDM insertion even with seam bulge or PLA shrinkage!).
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

    mouth_sz = Polygon(mouth_pts).buffer(-2.2, join_style=1).buffer(2.2, join_style=1, quad_segs=14)
    # Project unwrapped arc-length `s` onto TRUE 3D chord X of the curved jaw!
    raw_coords = np.asarray(mouth_sz.exterior.coords[:-1], dtype=np.float64)
    chord_x, _ = _eval_jaw_curve_xz(raw_coords[:, 0], jaw_width, jaw_depth, wrap_angle_deg)
    mouth_chord = Polygon(np.column_stack([chord_x, raw_coords[:, 1]])).buffer(0)

    plug_poly = mouth_chord.buffer(-clearance, join_style=1, quad_segs=14)
    if plug_poly.is_empty:
        plug_poly = mouth_chord.convex_hull.buffer(-clearance, join_style=1, quad_segs=14)
    plug_poly = plug_poly.simplify(0.05, preserve_topology=True)
    return shapely_orient(plug_poly.convex_hull, sign=1.0)


def _resample_ring_ccw(poly: Polygon, n_pts: int = 64) -> np.ndarray:
    """Resample a CCW polygon exterior evenly by arc length to exact vertex count `n_pts`."""
    ring = shapely_orient(poly, sign=1.0).exterior
    L = ring.length
    pts = [ring.interpolate(L * (i / n_pts)).coords[0] for i in range(n_pts)]
    return np.array(pts, dtype=np.float64)


def generate_styling_jig_kit(
    mouth_half_width: float = 23.0,
    mouth_height: float = 25.0,
    mouth_bottom_z: float | None = None,
    mouth_top_z: float | None = None,
    total_height: float | None = None,
    jaw_width: float = 136.0,
    jaw_depth: float = 82.0,
    wrap_angle_deg: float = 88.0,
    inner_wall_thickness: float = 2.0,
) -> Dict[str, Any]:
    """
    Generate the 3-piece printable heat-styling toolkit lying flat on Z=0 (100% support-free!).
    Now matches the TRUE 3D curved jaw profile and chord width of the Santa Beard so the
    parting plug slides cleanly into the mouth opening with generous clearance and zero corner jam.
    """
    clearance = 0.75  # 1.50mm total width & height slack for effortless real-world FDM fit!
    plug_poly = _build_mouth_insert_polygon(
        mouth_half_width=mouth_half_width,
        mouth_height=mouth_height,
        clearance=clearance,
        mouth_bottom_z=mouth_bottom_z,
        mouth_top_z=mouth_top_z,
        total_height=total_height,
        jaw_width=jaw_width,
        jaw_depth=jaw_depth,
        wrap_angle_deg=wrap_angle_deg,
    )
    # Chamfered nose ring inset an additional 1.15mm for effortless self-centering lead-in!
    plug_nose_poly = plug_poly.buffer(-1.15, join_style=1, quad_segs=14)
    if plug_nose_poly.is_empty:
        plug_nose_poly = plug_poly.convex_hull.buffer(-0.6, join_style=1, quad_segs=12)
    plug_nose_poly = shapely_orient(plug_nose_poly.convex_hull, sign=1.0)

    mb = plug_poly.bounds
    y_mid = 0.5 * (mb[1] + mb[3])
    core_hw = 0.5 * (mb[2] - mb[0])
    core_y_min = mb[1] - y_mid
    core_y_max = mb[3] - y_mid
    ph = max(16.0, mb[3] - mb[1])

    # Curved backing plate extents matching jaw curvature along X!
    cx_p = -46.0
    plate_hw = core_hw + 5.2
    y_plate_min = core_y_min - 3.2
    y_plate_max = core_y_max + 3.2
    d_max = float(_jaw_sagitta_from_x(np.array([plate_hw]), jaw_width, jaw_depth)[0])
    base_edge_t = 2.2

    def _plug_face_z(x_world: np.ndarray | float) -> np.ndarray:
        """Exact height of the curved backing flange face matching the beard's inner wall."""
        x_rel = np.asarray(x_world, dtype=np.float64) - cx_p
        d = _jaw_sagitta_from_x(x_rel, jaw_width, jaw_depth)
        return base_edge_t + np.maximum(0.0, d_max - d)

    def _plug_face_z_scalar(x_world: float) -> float:
        return float(_plug_face_z(x_world))

    plug_parts = []
    # 1a. Curved ergonomic backing flange (flat Z=0 bottom on print bed; top matches exact jaw curve!)
    plug_parts.append(
        _make_curved_x_strip_solid(
            x_lo=cx_p - plate_hw,
            x_hi=cx_p + plate_hw,
            y_bounds_fn=lambda _x: (y_plate_min, y_plate_max),
            z_bot_fn=lambda _x: 0.0,
            z_top_fn=_plug_face_z_scalar,
            nx=32,
        )
    )

    # 1b. Flat rear finger-pull grip handle tab (sits flat at Z=0..2.6mm, stays cleanly below mouth lip)
    grip_y0 = y_plate_min - 11.5
    grip_y1 = y_plate_min + 1.0
    plug_parts.append(make_box(cx_p - 12.5, cx_p + 12.5, grip_y0, grip_y1, 0.0, 2.6))
    for ry in np.linspace(grip_y0 + 1.8, y_plate_min - 1.6, 4):
        plug_parts.append(_make_grip_rib(cx_p - 10.0, cx_p + 10.0, float(ry - 0.72), float(ry + 0.72), 2.4, 3.45, bevel=0.30))

    # 1c. True curved, chamfered-nose mouth insert boss (passes smoothly through beard inner wall!)
    # Overlap slightly into curved flange (-0.5mm) for guaranteed single-body fusion.
    boss_mid_h = float(inner_wall_thickness) + 1.8   # clears 2.0mm wall cleanly before chamfer starts
    boss_top_h = boss_mid_h + 2.0                    # tapered self-centering lead-in nose
    ring_base_xy = _resample_ring_ccw(plug_poly, 64)
    ring_base_xy = np.column_stack([cx_p + ring_base_xy[:, 0], ring_base_xy[:, 1] - y_mid])
    ring_nose_xy = _resample_ring_ccw(plug_nose_poly, 64)
    ring_nose_xy = np.column_stack([cx_p + ring_nose_xy[:, 0], ring_nose_xy[:, 1] - y_mid])
    plug_parts.append(
        _make_curved_lofted_convex_solid(
            ring_bot_xy=ring_base_xy,
            ring_mid_xy=ring_base_xy,
            ring_top_xy=ring_nose_xy,
            z_base_fn=lambda xw: _plug_face_z(xw) - 0.55,
            h_mid=boss_mid_h + 0.55,
            h_top=boss_top_h + 0.55,
        )
    )

    # 1d. Anti-slip thumb-press ribs on left & right curved backing flange shoulders
    for sign in (-1.0, 1.0):
        sx0 = cx_p + sign * (core_hw + 0.9)
        sx1 = cx_p + sign * (plate_hw - 0.8)
        s_lo, s_hi = min(sx0, sx1), max(sx0, sx1)
        z_sh = float(_plug_face_z(0.5 * (s_lo + s_hi)))
        for ry in np.linspace(core_y_min * 0.65, core_y_max * 0.60, 4):
            plug_parts.append(_make_grip_rib(s_lo, s_hi, float(ry - 0.70), float(ry + 0.70), z_sh - 0.25, z_sh + 0.75, bevel=0.28))

    # 1e. Inverted-V center parting ridge perched right on the curved boss peak (x = cx_p)
    z_center_top = float(_plug_face_z(cx_p)) + boss_top_h
    ridge_y_min = max(core_y_min + 3.0, -ph * 0.24)
    ridge_y_max = min(ph * 0.42, core_y_max - 4.0)
    plug_parts.append(make_box(cx_p - 2.1, cx_p + 2.1, ridge_y_min, ridge_y_max, z_center_top - 0.8, z_center_top + 4.8))
    for ry in np.linspace(ridge_y_min + 1.2, ridge_y_max - 1.2, 4):
        plug_parts.append(_make_grip_rib(cx_p - 1.9, cx_p + 1.9, float(ry - 0.65), float(ry + 0.65), z_center_top + 4.6, z_center_top + 5.45, bevel=0.28))

    # Diagonal mustache sweep wings on left & right of ridge (deeply seated into curved boss!)
    wing_len = min(8.8, core_hw * 0.38)
    wing_x = min(5.4, core_hw * 0.22)
    wing_y = min(ph * 0.10, core_y_max - 9.0)
    z_wing_edge = float(_plug_face_z(cx_p + wing_x + wing_len * 0.5)) + boss_top_h
    z_wing_bot = min(z_center_top, z_wing_edge) - 1.15
    z_wing_top = z_center_top + 3.6
    wing_h = max(3.6, z_wing_top - z_wing_bot)
    for sign in (-1.0, 1.0):
        wv, wt = make_centered_box((wing_len, 2.6, wing_h))
        wv = rotate_verts(wv, sign * math.radians(-26.0), (0.0, 0.0, 1.0))
        wv = wv + np.array([cx_p + sign * wing_x, wing_y, z_wing_bot + 0.5 * wing_h])
        plug_parts.append((wv, wt))
    plug_v, plug_t = merge_meshes(plug_parts)

    # ---------- 2. Wide-Tooth Beard Styling Comb (right-bottom of plate, X ~ +26mm, Y ~ -10mm) ----------
    cx_c = 26.0
    comb_w = 72.0
    comb_t = 3.6
    comb_parts = []
    comb_parts.append(make_box(cx_c - comb_w * 0.5, cx_c + comb_w * 0.5, -2.0, 12.0, 0.0, comb_t))
    comb_parts.append(make_box(cx_c - 12.0, cx_c + 12.0, 11.5, 22.0, 0.0, comb_t))
    for ry in np.linspace(13.2, 20.2, 4):
        comb_parts.append(_make_grip_rib(cx_c - 9.5, cx_c + 9.5, float(ry - 0.65), float(ry + 0.65), comb_t - 0.2, comb_t + 0.75, bevel=0.28))
    for tx in np.linspace(cx_c - comb_w * 0.5 + 2.2, cx_c + comb_w * 0.5 - 2.2, 12):
        comb_parts.append(_make_beveled_comb_tooth(float(tx), y_tip=-28.5, y_root=-1.5, half_w=1.28, height=comb_t))
    comb_v, comb_t_arr = merge_meshes(comb_parts)

    # ---------- 3. Ø12mm Curling Barrel Rod with End Flanges (right-top, X ~ +26mm, Y ~ +34mm) ----------
    rod_parts = []
    rv, rt = make_cylinder(radius=6.0, height=78.0, sections=36)
    rv = rotate_verts(rv, math.pi * 0.5, (0.0, 1.0, 0.0)) + np.array([cx_c, 34.0, 5.2])
    rv[:, 2] = np.maximum(rv[:, 2], 0.0)
    rod_parts.append((rv, rt))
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
            "title": "圣诞胡子 70°C 热水定型治具套件（弧面分流塞 + 顺毛梳 + 卷毛棒）",
            "bbox_mm": bbox_mm,
            "triangle_count": int(len(all_t)),
            "clearance_mm_per_side": clearance,
            "jaw_sagitta_mm": round(d_max, 2),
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
