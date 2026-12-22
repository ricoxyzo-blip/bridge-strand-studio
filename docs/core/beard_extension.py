"""
Snap-Fit Chin Beard Extension Curtain (可单独打印、免胶水卡扣组装的下巴加长胡须片).

Solves the two biggest physical limits of single-piece FDM bridge-hair Santa beards:
1. Breaks past the ~45-50mm single-piece bridging limit by printing a dedicated lower chin tier
   flat on the bed (fits even 180x180mm A1 mini!) with 40-78mm lush chest-length strands.
2. Fills the hollow underside chin gap right below Z=0 with a sculpted 22mm curved inner chin
   skirt + smooth 0.55mm skin-comfort bevel, creating a volumetric 2-tier Santa waterfall beard!

Assembly (100% support-free, zero glue required):
- Three vertical snap-tabs (9.4mm wide, 0.30mm clearance per side, 0.80mm top roof clearance)
  rise from the top edge of the extension spine and slide straight UP into the three matching
  45-deg self-supporting Gothic-roof slots cut into the main beard's Z=0 chin rim.
"""
from __future__ import annotations
import math
from typing import Dict, Any, List, Tuple
import numpy as np
from shapely.geometry import Polygon
from shapely.prepared import prep

from .mesh_utils import (
    snap_to_layer,
    snap_pitch,
    make_beams_batch,
    make_curved_strip_wall,
    merge_meshes,
    estimate_print_metrics,
)
from .head_and_styling import generate_styled_santa_strands

EXT_SPINE_HEIGHT = 22.0
SLOT_WIDTH = 10.0
SLOT_SIDE_H = 6.5
TAB_CLEARANCE_SIDE = 0.30
TAB_CLEARANCE_TOP = 0.80


def get_extension_slot_layout(p: Any, s_max: float) -> Tuple[float, List[float]]:
    """
    Compute the exact shared arc half-span and 3 snap-slot center s-coordinates
    used by both santa_beard.py (slots) and beard_extension.py (tabs).
    """
    eff_sb_top = min(float(p.sideburn_top_z), float(p.total_height) - 10.0)
    z_sb_bot = max(0.0, min(float(p.sideburn_bottom_z), eff_sb_top - 18.0))
    s_flat = max(24.0, float(s_max) - z_sb_bot * 0.90)
    ext_s_half = min(s_flat - 4.0, 50.0)
    s_side = round(ext_s_half * 0.62, 1)
    return float(ext_s_half), [-s_side, 0.0, s_side]


def build_extension_slot_polys(p: Any, s_max: float) -> List[Polygon]:
    """
    Build the 3 self-supporting 45-deg Gothic-roof slot polygons in (s, z) coordinates
    to subtract from the main beard's bottom Z=0 chin rim.
    """
    _, centers = get_extension_slot_layout(p, s_max)
    hw = SLOT_WIDTH * 0.5
    z_roof_top = SLOT_SIDE_H + hw  # Exact 45-deg overhang -> 100% support-free!
    polys: List[Polygon] = []
    for cx in centers:
        pts = [
            (cx - hw, -0.5),
            (cx + hw, -0.5),
            (cx + hw, SLOT_SIDE_H),
            (cx, z_roof_top),
            (cx - hw, SLOT_SIDE_H),
        ]
        polys.append(Polygon(pts).buffer(0))
    return polys


def _build_extension_spine_polygon(p: Any, s_max: float) -> Polygon:
    """
    Build the 2D unwrapped extension chin-skirt polygon in (s, z) coordinates:
    - Rounded lower chin corners sitting flat on Z=0 for 100% support-free printing.
    - 3 vertical snap-tabs rising cleanly from Z=EXT_SPINE_HEIGHT with exact 0.30mm side
      clearance and 0.80mm roof clearance against the main beard's bottom chin slots!
    """
    ext_s_half, centers = get_extension_slot_layout(p, s_max)
    h = EXT_SPINE_HEIGHT
    r_bot = 5.0

    pts: List[Tuple[float, float]] = [
        (-ext_s_half + r_bot, 0.0),
        (ext_s_half - r_bot, 0.0),
    ]
    # Smooth rounded bottom-right chin corner
    for k in range(1, 13):
        ang = -0.5 * math.pi + 0.5 * math.pi * (k / 12.0)
        pts.append((ext_s_half - r_bot + r_bot * math.cos(ang), r_bot + r_bot * math.sin(ang)))
    pts.append((ext_s_half, h))
    pts.append((-ext_s_half, h))
    # Smooth rounded bottom-left chin corner
    for k in range(1, 12):
        ang = math.pi + 0.5 * math.pi * (k / 12.0)
        pts.append((-ext_s_half + r_bot + r_bot * math.cos(ang), r_bot + r_bot * math.sin(ang)))

    poly = Polygon(pts).buffer(0)

    # Add 3 vertical snap-fit tabs rising from top edge (Z=h .. h+10.7mm)
    tab_hw = SLOT_WIDTH * 0.5 - TAB_CLEARANCE_SIDE
    tab_side_h = max(3.5, SLOT_SIDE_H - 0.2)
    tab_peak_h = SLOT_SIDE_H + SLOT_WIDTH * 0.5 - TAB_CLEARANCE_TOP
    for cx in centers:
        t_pts = [
            (cx - tab_hw, h - 0.6),
            (cx + tab_hw, h - 0.6),
            (cx + tab_hw, h + tab_side_h),
            (cx, h + tab_peak_h),
            (cx - tab_hw, h + tab_side_h),
        ]
        poly = poly.union(Polygon(t_pts).buffer(0))

    poly = poly.simplify(0.015, preserve_topology=True).buffer(0)
    if poly.geom_type == "MultiPolygon":
        poly = max(poly.geoms, key=lambda g: g.area)
    return poly


def generate_beard_extension(
    p: Any,
    main_shift: np.ndarray | None = None,
) -> Dict[str, Any]:
    """
    Generate the standalone printable Chin Beard Extension piece (flat on Z=0, ready for .3MF/.STL)
    AND optionally the assembled preview meshes aligned directly beneath the main beard's Z=0 rim.
    """
    from .santa_beard import EllipticalJawCurve, _extrude_polygon_along_curve, _ray_intersect_polyline

    lh = float(p.layer_height)
    strand_h = max(lh, snap_to_layer(float(p.strand_height), lh))
    z_pitch = snap_pitch(float(p.z_pitch), lh)
    ext_len = float(max(36.0, min(82.0, getattr(p, "extension_length", 58.0))))

    curve = EllipticalJawCurve(p.jaw_width, p.jaw_depth, p.wrap_angle_deg)
    ext_s_half, tab_centers = get_extension_slot_layout(p, curve.s_max)
    spine_poly = _build_extension_spine_polygon(p, curve.s_max)
    spine_v, spine_t = _extrude_polygon_along_curve(
        spine_poly, curve, p.inner_wall_thickness, strip_step_mm=2.2, comfort_bevel=p.comfort_edge_bevel
    )

    # Strand root zone stays strictly inside spine body (never enters snap-tabs!)
    root_zone = spine_poly.buffer(-1.2).intersection(
        Polygon([
            (-ext_s_half, 0.5),
            (ext_s_half, 0.5),
            (ext_s_half, EXT_SPINE_HEIGHT - 1.2),
            (-ext_s_half, EXT_SPINE_HEIGHT - 1.2),
        ])
    )
    root_prep = prep(root_zone)

    # 2. Curved sacrificial wall hugging the extension arc (slightly wider than spine so end strands anchor!)
    phi_half = abs(float(curve.phi_from_s(ext_s_half)))
    sac_phi_half = min(math.radians(90.0), phi_half + math.radians(3.5))
    sac_phis = np.linspace(-sac_phi_half, sac_phi_half, 100)
    sx, sy, snx, sny = curve.eval_phi(sac_phis)

    # Gentle tapered length profile: longest at chin center, slightly tapered toward side cheeks
    u = np.minimum(1.0, np.abs(sac_phis) / max(sac_phi_half, 1e-4))
    ext_lens = ext_len * (0.80 + 0.20 * (0.5 * (1.0 + np.cos(math.pi * u))))
    sac_offset = p.inner_wall_thickness + ext_lens

    sac_in_xy = np.column_stack([sx + sac_offset * snx, sy + sac_offset * sny])
    t_vec = np.gradient(sac_in_xy, axis=0)
    t_unit = t_vec / np.maximum(np.linalg.norm(t_vec, axis=1, keepdims=True), 1e-12)
    sac_n = np.column_stack([-t_unit[:, 1], t_unit[:, 0]])
    if sac_n[len(sac_n) // 2, 1] < 0:
        sac_n = -sac_n
    sac_out_xy = sac_in_xy + p.sacrificial_wall_thickness * sac_n

    sac_top_z = snap_to_layer(EXT_SPINE_HEIGHT + 1.2, lh)
    sac_wall_v, sac_wall_t = make_curved_strip_wall(sac_in_xy, sac_out_xy, 0.0, sac_top_z, closed=False)
    sac_parts = [(sac_wall_v, sac_wall_t)]
    if p.sacrificial_foot_brim and p.sacrificial_foot_width > 0.5:
        foot_in_xy = sac_out_xy - 0.25 * sac_n
        foot_out_xy = sac_out_xy + p.sacrificial_foot_width * sac_n
        foot_v, foot_t = make_curved_strip_wall(foot_in_xy, foot_out_xy, 0.0, round(2 * lh, 6), closed=False)
        sac_parts.append((foot_v, foot_t))
    sac_v, sac_t = merge_meshes(sac_parts)

    # 3. Ultra-long chest-beard bridge strands (guaranteed >=0.9mm sealed inner skin wall!)
    embed_in = min(1.0, p.inner_wall_thickness - 0.9)
    embed_out = min(0.35, p.sacrificial_wall_thickness * 0.55)
    z_start = snap_to_layer(1.4, lh)
    z_end = snap_to_layer(EXT_SPINE_HEIGHT - 1.4, lh)
    z_levels: List[float] = []
    z_cur = z_start
    while z_cur <= z_end + 1e-6:
        z_levels.append(round(z_cur, 6))
        z_cur += z_pitch

    starts_list, ends_list, zmins_list, zmaxs_list, spans_list, strand_meta = [], [], [], [], [], []
    step_s = float(p.xy_pitch_inner)
    for layer_idx, z_bot in enumerate(z_levels):
        z_mid = z_bot + strand_h * 0.5
        offset_s = (0.5 * step_s) if (p.stagger_layers and (layer_idx % 2 == 1)) else 0.0
        n_half = int(math.floor((ext_s_half - 1.2) / step_s))
        for k in range(-n_half, n_half + 1):
            s_val = k * step_s + offset_s
            if abs(s_val) > ext_s_half - 1.2:
                continue
            from shapely.geometry import Point
            if not root_prep.contains(Point(s_val, z_mid)):
                continue
            rx, ry, rnx, rny = curve.eval_s(np.array([s_val]))
            rx, ry, rnx, rny = float(rx[0]), float(ry[0]), float(rnx[0]), float(rny[0])
            ox = rx + p.inner_wall_thickness * rnx
            oy = ry + p.inner_wall_thickness * rny
            hit = _ray_intersect_polyline(ox, oy, rnx, rny, sac_in_xy)
            if hit is None:
                continue
            hx, hy, span_len = hit
            starts_list.append([ox - embed_in * rnx, oy - embed_in * rny])
            ends_list.append([hx + embed_out * rnx, hy + embed_out * rny])
            zmins_list.append(z_bot)
            zmaxs_list.append(round(z_bot + strand_h, 6))
            spans_list.append(span_len)
            strand_meta.append((ox, oy, z_bot, rnx, rny, s_val, span_len, float(layer_idx), 0.0))

    starts = np.array(starts_list, dtype=np.float64) if starts_list else np.zeros((0, 2))
    ends = np.array(ends_list, dtype=np.float64) if ends_list else np.zeros((0, 2))
    strands_v, strands_t = make_beams_batch(
        starts, ends, p.strand_width,
        np.array(zmins_list, dtype=np.float64),
        np.array(zmaxs_list, dtype=np.float64),
    )

    # Assembled preview meshes (in main beard coordinate frame when main_shift is provided!)
    assembled_parts: Dict[str, Tuple[np.ndarray, np.ndarray]] = {}
    if main_shift is not None:
        asm_offset = np.array([main_shift[0], main_shift[1], main_shift[2] - EXT_SPINE_HEIGHT], dtype=np.float64)
        ext_styled_v, ext_styled_t = generate_styled_santa_strands(
            strand_meta=strand_meta,
            strand_width=p.strand_width,
            strand_height=strand_h,
            mouth_top_z=999.0,  # Pure lower chin waterfall (no mustache split!)
            s_max=curve.s_max,
            shift=asm_offset,
            droop=1.0,
            curl=0.65,
        )
        assembled_parts = {
            "ext_spine_preview": (spine_v + asm_offset, spine_t.copy()),
            "ext_strands_preview": (strands_v + asm_offset, strands_t.copy()),
            "ext_styled_preview": (ext_styled_v, ext_styled_t),
        }

    # Combine & center standalone printable piece flat on Z=0 bed!
    all_v, all_t = merge_meshes([(spine_v, spine_t), (strands_v, strands_t), (sac_v, sac_t)])
    vmin = all_v.min(axis=0)
    vmax = all_v.max(axis=0)
    shift = np.array([
        -0.5 * (vmin[0] + vmax[0]),
        -0.5 * (vmin[1] + vmax[1]),
        -vmin[2],
    ], dtype=np.float64)

    all_v = all_v + shift
    spine_v_bed = spine_v + shift
    strands_v_bed = strands_v + shift
    sac_v_bed = sac_v + shift

    bbox_size = (all_v.max(axis=0) - all_v.min(axis=0)).tolist()
    min_span = float(min(spans_list)) if spans_list else 0.0
    max_span = float(max(spans_list)) if spans_list else 0.0
    needs_arachne = p.strand_width <= 0.45

    warnings = []
    if max_span > 65.0:
        warnings.append(f"加长片最大跨度 {max_span:.1f}mm > 65mm，务必使用干燥 PLA、100% 风扇与 30mm/s 桥速")
    if needs_arachne:
        warnings.append("单丝宽 <= 0.45mm，切片必须启用 Arachne 墙生成器（导出 .3mf 已自动配置）")

    parts_dict = {
        "ext_spine": (spine_v_bed, spine_t),
        "ext_strands": (strands_v_bed, strands_t),
        "ext_sacrificial_wall": (sac_v_bed, sac_t),
    }
    print_estimate = estimate_print_metrics(
        parts_dict,
        layer_height=lh,
        strand_count=len(spans_list),
        bbox_mm=bbox_size,
    )

    slicer_profile = {
        "layer_height": lh,
        "initial_layer_print_height": lh,
        "wall_generator": "arachne" if needs_arachne else "classic",
        "detect_thin_wall": 1 if needs_arachne else 0,
        "bridge_speed": 30 if max_span > 60 else 35,
        "fan_max_speed": 100,
        "enable_support": 0,
        "brim_type": "outer_only" if not p.sacrificial_foot_brim else "auto_brim",
        "brim_width": 5,
        "filament_color": "#FFFFFF",
        "filament_type": "PLA",
    }

    return {
        "verts": all_v,
        "tris": all_t,
        "parts": parts_dict,
        "assembled_parts": assembled_parts,
        "strand_meta": strand_meta,
        "stats": {
            "mode": "beard_extension",
            "title": "圣诞胡子卡扣加长片（免胶水双层组装）",
            "bbox_mm": [round(x, 2) for x in bbox_size],
            "triangle_count": int(len(all_t)),
            "strand_count": int(len(spans_list)),
            "strand_layers": int(len(z_levels)),
            "span_range_mm": [round(min_span, 1), round(max_span, 1)],
            "tab_centers_s_mm": tab_centers,
            "slot_clearance_side_mm": TAB_CLEARANCE_SIDE,
            "slot_clearance_top_mm": TAB_CLEARANCE_TOP,
            "print_estimate": print_estimate,
            "slicer_profile": slicer_profile,
            "warnings": warnings,
        },
    }
