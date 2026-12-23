"""
Flush-Lap Overlap Chin Beard Extension Curtain (可单独打印、大面积内侧贴合的下巴加长胡须片).

Replaces fragile thin vertical snap-prongs (which break easily along FDM Z-layer lines) with a
clean, rock-solid, zero-breakage **12mm × ~88-100mm Curved Flush-Lap Overlap Tongue**:
1. Main beard stays 100% smooth & un-notched along Z=0 (no ugly slots, no weak thin bridges!).
2. Extension top steps smoothly inward via a 45-deg self-supporting bevel to nest flush behind
   the main beard's inner chin wall (~1,000 mm² mating surface!).
3. Zero printer-tolerance headaches, zero Z-layer bending breakage:
   - Removable: stick one strip of double-sided nano tape / 3M tape / Velcro dot on the flap!
   - Permanent: a few drops of hot glue / CA glue across the wide lap joint (rock-solid!).
4. Fits even 180×180mm Bambu A1 mini, 100% support-free FDM print!
"""
from __future__ import annotations
import math
from typing import Dict, Any, List, Tuple
import numpy as np
from shapely.geometry import Polygon, Point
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
LAP_OVERLAP_HEIGHT = 12.0   # Smooth inner curved backing tongue nesting behind main beard Z=0..12mm
LAP_THICKNESS = 1.60        # Sturdy yet slim against chin
LAP_SIDE_INSET = 4.0        # Slightly narrower than main skirt so edges hide neatly behind cheeks
LAP_STEP_H = 2.0            # Exact 45-deg radial step ramp (100% support-free!)

# Backwards-compat constants for any diagnostics inspecting extension stats
SLOT_WIDTH = 0.0
SLOT_SIDE_H = 0.0
TAB_CLEARANCE_SIDE = 0.0
TAB_CLEARANCE_TOP = 0.0


def get_extension_slot_layout(p: Any, s_max: float) -> Tuple[float, List[float]]:
    """Compute the shared curved arc half-span for the chin beard extension."""
    eff_sb_top = min(float(p.sideburn_top_z), float(p.total_height) - 10.0)
    z_sb_bot = max(0.0, min(float(p.sideburn_bottom_z), eff_sb_top - 18.0))
    s_flat = max(24.0, float(s_max) - z_sb_bot * 0.90)
    ext_s_half = min(s_flat - 4.0, 50.0)
    return float(ext_s_half), []


def build_extension_slot_polys(p: Any, s_max: float) -> List[Polygon]:
    """
    Flush-lap design requires NO slots cut into the main beard!
    Main beard keeps a 100% smooth, continuous, un-notched chin bottom rim.
    """
    return []


def _build_extension_spine_polygon(p: Any, s_max: float) -> Polygon:
    """
    Lower beard skirt polygon (Z=0..EXT_SPINE_HEIGHT) with smooth rounded bottom chin corners,
    sitting flat on Z=0 for 100% support-free printing.
    """
    ext_s_half, _ = get_extension_slot_layout(p, s_max)
    h = EXT_SPINE_HEIGHT
    r_bot = 5.0

    pts: List[Tuple[float, float]] = [
        (-ext_s_half + r_bot, 0.0),
        (ext_s_half - r_bot, 0.0),
    ]
    for k in range(1, 13):
        ang = -0.5 * math.pi + 0.5 * math.pi * (k / 12.0)
        pts.append((ext_s_half - r_bot + r_bot * math.cos(ang), r_bot + r_bot * math.sin(ang)))
    pts.append((ext_s_half, h))
    pts.append((-ext_s_half, h))
    for k in range(1, 12):
        ang = math.pi + 0.5 * math.pi * (k / 12.0)
        pts.append((-ext_s_half + r_bot + r_bot * math.cos(ang), r_bot + r_bot * math.sin(ang)))

    poly = Polygon(pts).buffer(0)
    poly = poly.simplify(0.015, preserve_topology=True).buffer(0)
    if poly.geom_type == "MultiPolygon":
        poly = max(poly.geoms, key=lambda g: g.area)
    return poly


def _build_curved_lap_tongue(
    curve: Any,
    ext_s_half: float,
    inner_wall_t: float,
    z_base: float = EXT_SPINE_HEIGHT,
    lap_h: float = LAP_OVERLAP_HEIGHT,
    lap_t: float = LAP_THICKNESS,
    step_h: float = LAP_STEP_H,
    n_arc: int = 48,
) -> Tuple[np.ndarray, np.ndarray]:
    """
    Build a watertight curved flush-lap overlap tongue rising from the top inner rim of the
    extension skirt (Z=z_base-0.8 .. z_base+lap_h):
    - Smooth 45-deg self-supporting inward transition steps cleanly behind the main beard's
      inner skin-facing wall (nested with 0.15mm micro-clearance for tape/glue!).
    - Top corners softly chamfered so nothing sharp ever presses against the chin.
    - Outer mating face sits flat and continuous (~1,000 mm² bonding area for double-sided
      nano tape, Velcro dot, hot glue, or CA glue!).
    """
    s_half = max(18.0, ext_s_half - LAP_SIDE_INSET)
    s_vals = np.linspace(-s_half, s_half, n_arc)
    rx, ry, nx, ny = curve.eval_s(s_vals)

    # Radial offset profile (inner face, outer face) relative to curve r(s) (main beard = [0, inner_wall_t])
    # Nest extension lap cleanly behind main beard's inner face (x <= -0.15mm):
    gap = 0.15
    d_out_top = -gap
    d_in_top = d_out_top - lap_t

    # Z stations from slightly embedded inside skirt top up to rounded top of lap tongue
    levels = [
        # (z, d_in, d_out, side_inset_mm)
        (z_base - 0.8, 0.0, inner_wall_t, 0.0),                         # Fused cleanly inside skirt top
        (z_base, 0.0, inner_wall_t, 0.0),                               # Exact seam line
        (z_base + step_h, d_in_top, d_out_top, 0.25),                   # Exact 45-deg inward ramp (support-free!)
        (z_base + lap_h - 1.8, d_in_top, d_out_top, 0.25),              # Wide flat mating face
        (z_base + lap_h, d_in_top + 0.35, d_out_top - 0.35, 2.2),       # Soft top-edge comfort chamfer!
    ]

    # Build closed ring at every Z station (front/outer arc forward, back/inner arc reversed -> CCW outward!)
    rings: List[np.ndarray] = []
    for zz, d_in, d_out, s_in in levels:
        s_lo = -s_half + s_in
        s_hi = s_half - s_in
        sv = np.linspace(s_lo, s_hi, n_arc)
        ax, ay, anx, any_ = curve.eval_s(sv)
        outer = np.column_stack([ax + d_out * anx, ay + d_out * any_, np.full(n_arc, zz)])
        inner = np.column_stack([ax + d_in * anx, ay + d_in * any_, np.full(n_arc, zz)])
        ring = np.vstack([outer, inner[::-1]])
        rings.append(ring)

    # Check winding of bottom ring in XY (ensure CCW so side normals point outward!)
    xy0 = rings[0][:, :2]
    area2 = float(np.sum(xy0[:, 0] * np.roll(xy0[:, 1], -1) - np.roll(xy0[:, 0], -1) * xy0[:, 1]))
    if area2 < 0:
        rings = [r[::-1] for r in rings]

    m = len(rings[0])  # 2 * n_arc
    verts_list = list(rings)
    tris: List[List[int]] = []

    # Side walls across all 5 Z stations
    for r_idx in range(len(rings) - 1):
        b0 = r_idx * m
        b1 = (r_idx + 1) * m
        for i in range(m):
            j = (i + 1) % m
            tris.append([b0 + i, b0 + j, b1 + j])
            tris.append([b0 + i, b1 + j, b1 + i])

    # Station-paired quad caps (bottom -Z, top +Z) — NEVER centroid fan across concave curve!
    def _cap_strip(base: int, outward_up: bool):
        # Remember if area2 < 0 we reversed each ring
        for i in range(n_arc - 1):
            if area2 >= 0:
                o0 = base + i
                o1 = base + i + 1
                in0 = base + (m - 1 - i)
                in1 = base + (m - 1 - (i + 1))
            else:
                # Reversed order: inner[0..n-1] first, outer[n-1..0] second
                in0 = base + (n_arc - 1 - i)
                in1 = base + (n_arc - 1 - (i + 1))
                o0 = base + n_arc + i
                o1 = base + n_arc + i + 1
            if outward_up:
                tris.append([o0, o1, in1])
                tris.append([o0, in1, in0])
            else:
                tris.append([o0, in1, o1])
                tris.append([o0, in0, in1])

    _cap_strip(0, outward_up=False)
    _cap_strip((len(rings) - 1) * m, outward_up=True)

    verts = np.vstack(verts_list).astype(np.float64)
    tris_arr = np.array(tris, dtype=np.int32)
    # Guarantee positive outward signed volume!
    v0, v1, v2 = verts[tris_arr[:, 0]], verts[tris_arr[:, 1]], verts[tris_arr[:, 2]]
    if float(np.sum(v0 * np.cross(v1, v2)) / 6.0) < 0:
        tris_arr = tris_arr[:, [0, 2, 1]]
    return verts, tris_arr


def generate_beard_extension(
    p: Any,
    main_shift: np.ndarray | None = None,
) -> Dict[str, Any]:
    """
    Generate the standalone printable Chin Beard Extension piece (flat on Z=0, ready for .3MF/.STL)
    with a sturdy curved inner flush-lap overlap tongue (~1,000 mm² bonding surface!).
    """
    from .santa_beard import EllipticalJawCurve, _extrude_polygon_along_curve, _ray_intersect_polyline

    lh = float(p.layer_height)
    strand_h = max(lh, snap_to_layer(float(p.strand_height), lh))
    z_pitch = snap_pitch(float(p.z_pitch), lh)
    ext_len = float(max(36.0, min(82.0, getattr(p, "extension_length", 58.0))))

    curve = EllipticalJawCurve(p.jaw_width, p.jaw_depth, p.wrap_angle_deg)
    ext_s_half, _ = get_extension_slot_layout(p, curve.s_max)
    spine_poly = _build_extension_spine_polygon(p, curve.s_max)
    base_v, base_t = _extrude_polygon_along_curve(
        spine_poly, curve, p.inner_wall_thickness, strip_step_mm=2.2, comfort_bevel=p.comfort_edge_bevel
    )
    lap_v, lap_t = _build_curved_lap_tongue(
        curve=curve,
        ext_s_half=ext_s_half,
        inner_wall_t=float(p.inner_wall_thickness),
        z_base=EXT_SPINE_HEIGHT,
        lap_h=LAP_OVERLAP_HEIGHT,
        lap_t=LAP_THICKNESS,
        step_h=LAP_STEP_H,
    )
    spine_v, spine_t = merge_meshes([(base_v, base_t), (lap_v, lap_t)])

    # Strand root zone stays strictly inside lower skirt (never enters overlap tongue!)
    root_zone = spine_poly.buffer(-1.2).intersection(
        Polygon([
            (-ext_s_half, 0.5),
            (ext_s_half, 0.5),
            (ext_s_half, EXT_SPINE_HEIGHT - 1.2),
            (-ext_s_half, EXT_SPINE_HEIGHT - 1.2),
        ])
    )
    root_prep = prep(root_zone)

    # 2. Curved sacrificial wall hugging the extension arc
    phi_half = abs(float(curve.phi_from_s(ext_s_half)))
    sac_phi_half = min(math.radians(90.0), phi_half + math.radians(3.5))
    sac_phis = np.linspace(-sac_phi_half, sac_phi_half, 100)
    sx, sy, snx, sny = curve.eval_phi(sac_phis)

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

    sac_top_z = snap_to_layer(EXT_SPINE_HEIGHT + 0.6, lh)
    # Match first-version sturdy 0.65mm sacrificial wall (zero wobble under bridge tension!)
    ext_wall_t = max(float(p.sacrificial_wall_thickness), 0.65)
    sac_out_xy = sac_in_xy + ext_wall_t * sac_n
    sac_wall_v, sac_wall_t = make_curved_strip_wall(sac_in_xy, sac_out_xy, 0.0, sac_top_z, closed=False)
    sac_parts = [(sac_wall_v, sac_wall_t)]
    if p.sacrificial_foot_brim and p.sacrificial_foot_width > 0.5:
        # Bilateral bottom anchor flange (Z=0..2 layers) resists inward bridge-tension peel!
        foot_in_xy = sac_in_xy - 1.8 * sac_n
        foot_out_xy = sac_out_xy + p.sacrificial_foot_width * sac_n
        foot_v, foot_t = make_curved_strip_wall(foot_in_xy, foot_out_xy, 0.0, round(2 * lh, 6), closed=False)
        sac_parts.append((foot_v, foot_t))
    sac_v, sac_t = merge_meshes(sac_parts)

    # 3. Reliable chest-beard bridge strands with DEEP wall weld (0.55mm into 0.65mm wall!)
    embed_in = min(1.0, p.inner_wall_thickness - 0.9)
    embed_out = max(0.55, ext_wall_t - 0.10)  # passes full wall centerline -> zero detached loops!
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

    # Assembled preview meshes aligned flush behind main beard's Z=0..12mm inner rim!
    assembled_parts: Dict[str, Tuple[np.ndarray, np.ndarray]] = {}
    if main_shift is not None:
        asm_offset = np.array([main_shift[0], main_shift[1], main_shift[2] - EXT_SPINE_HEIGHT], dtype=np.float64)
        ext_styled_v, ext_styled_t = generate_styled_santa_strands(
            strand_meta=strand_meta,
            strand_width=p.strand_width,
            strand_height=strand_h,
            mouth_top_z=999.0,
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

    # Combine & center standalone printable piece flat on Z=0 bed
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
    if max_span > 75.0:
        warnings.append(f"加长片最大跨度 {max_span:.1f}mm > 75mm，务必使用干燥 PLA、100% 风扇与 30mm/s 桥速")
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
        "bridge_speed": 25 if max_span > 42 else 30,
        "fan_max_speed": 100,
        "enable_support": 0,
        "brim_type": "outer_only" if not p.sacrificial_foot_brim else "auto_brim",
        "brim_width": 5,
        "filament_color": "#FFFFFF",
        "filament_type": "PLA",
    }

    overlap_area_mm2 = round(2.0 * (ext_s_half - LAP_SIDE_INSET) * (LAP_OVERLAP_HEIGHT - LAP_STEP_H), 0)
    return {
        "verts": all_v,
        "tris": all_t,
        "parts": parts_dict,
        "assembled_parts": assembled_parts,
        "strand_meta": strand_meta,
        "stats": {
            "mode": "beard_extension",
            "title": "圣诞胡子下巴加长片（内侧隐形搭接贴合）",
            "bbox_mm": [round(x, 2) for x in bbox_size],
            "triangle_count": int(len(all_t)),
            "strand_count": int(len(spans_list)),
            "strand_layers": int(len(z_levels)),
            "span_range_mm": [round(min_span, 1), round(max_span, 1)],
            "joint_type": "flush_lap",
            "overlap_area_mm2": overlap_area_mm2,
            "print_estimate": print_estimate,
            "slicer_profile": slicer_profile,
            "warnings": warnings,
        },
    }
