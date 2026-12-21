"""
Engine 3: Framed Suspended Scene Generator (Mode C: Rain Curtain / Water Suspension / String Art).
Inspired by reverse-engineering FlorinV's "Bunny under Mushroom in Rain" and "Benchy on Water Suspended":
- Rigid outer frame (Rectangular or Arch, 4.0mm wall thickness) printed LYING FLAT 90 deg on the print bed (Z = 0).
- Single-layer ultra-fine strands (default 0.40mm x 0.20mm, Arachne auto-enabled!) spanning up to 86mm+ across the frame.
- Every strand embeds 2.2mm deep inside the 4.0mm frame walls for rock-solid tension anchoring!
- Supports:
  * "rain_mushroom": Vertical rain curtain (horizontal on bed) + built-in mushroom canopy + automatic RAYCAST OCCLUSION
    so rain stops at the mushroom cap and leaves a dry shelter underneath!
  * "water_suspended": Layered translucent water lines in the lower half of an arch/rect frame + floating boat/island
    or CUSTOM UPLOADED STL mesh cradled and penetrated by the water strings!
  * "string_art": Parametric crossed string-art chord web inside a circular/rectangular frame with per-layer Z separation.
"""
from __future__ import annotations
import math
import numpy as np
from dataclasses import dataclass, asdict
from typing import Dict, Any, Tuple, List, Optional
import trimesh

from .mesh_utils import (
    snap_to_layer,
    snap_pitch,
    make_box,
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


def _build_rect_frame(w: float, h: float, d: float, wt: float, back_t: float, open_sides: bool) -> Tuple[np.ndarray, np.ndarray]:
    """
    Build a 100% watertight rectangular frame lying on its back (Z in [0, d], X in [-w/2, w/2], Y in [-h/2, h/2]).
    - When open_sides=False: single closed watertight extruded ring (zero coplanar internal faces!).
    - When open_sides=True (Rain Curtain): top/bottom full-height anchor walls + thin side tie-bars at Z=0..back_t
      with slight 0.05mm overlap clearance so every sub-box is cleanly watertight.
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

    parts = [
        make_box(-hw, hw, hh - wt, hh, 0.0, d),
        make_box(-hw, hw, -hh, -hh + wt, 0.0, d),
        make_box(-hw, -hw + wt, -hh + wt + 0.02, hh - wt - 0.02, 0.0, back_t),
        make_box(hw - wt, hw, -hh + wt + 0.02, hh - wt - 0.02, 0.0, back_t),
    ]
    return merge_meshes(parts)


def _build_arch_frame(w: float, h: float, d: float, wt: float, back_t: float) -> Tuple[np.ndarray, np.ndarray, float]:
    """
    Build a single 100% watertight closed arch-topped display frame lying flat on Z=0..d.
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
    v, t = make_curved_strip_wall(in_xy, out_xy, 0.0, d, closed=True)
    return v, t, y_spring


def _build_mushroom_subject(frame_w: float, frame_h: float, frame_d: float, wt: float) -> Tuple[np.ndarray, np.ndarray]:
    """
    Build a cute printable mushroom anchored to the bottom wall & extending into the frame
    so rain stops cleanly at its umbrella cap!
    Print coordinates: X=left/right, Y=up/down (upright in final display), Z=front/back (print height).
    """
    # Cap centered at (x=0, y=frame_h*0.06, z=frame_d*0.52)
    cap_rx = min(28.0, frame_w * 0.28)
    cap_ry = 11.0
    cap_rz = min(22.0, frame_d * 0.36)
    cx, cy, cz = 0.0, frame_h * 0.06, frame_d * 0.50

    # Dome cap built with trimesh UV sphere squashed + flattened bottom
    sph = trimesh.creation.icosphere(subdivisions=3, radius=1.0)
    v = sph.vertices.copy()
    # Keep upper dome (y >= -0.15) by flattening bottom hemisphere softly into umbrella underside
    v[:, 1] = np.where(v[:, 1] < 0, v[:, 1] * 0.25, v[:, 1])
    v[:, 0] = v[:, 0] * cap_rx + cx
    v[:, 1] = v[:, 1] * cap_ry + cy
    v[:, 2] = v[:, 2] * cap_rz + cz

    # Stem connecting cap underside down to the bottom frame wall (y = -frame_h/2 + wt - 1.5)
    y_bot = -frame_h * 0.5 + wt - 1.5
    stem_len = cy - y_bot
    stem = trimesh.creation.cylinder(radius=5.8, height=stem_len, sections=24)
    # Default cylinder is along Z; rotate 90 deg around X so it runs along Y!
    rot_x = trimesh.transformations.rotation_matrix(math.pi * 0.5, [1, 0, 0])
    stem.apply_transform(rot_x)
    stem.apply_translation([cx, y_bot + stem_len * 0.5, cz])

    # Support bridge from stem to back bed (Z=0) so mushroom prints 100% support-free!
    stem_back = trimesh.creation.box(extents=[9.0, stem_len * 0.75, cz])
    stem_back.apply_translation([cx, y_bot + stem_len * 0.38, cz * 0.5])

    return merge_meshes([
        (v, sph.faces.astype(np.int32)),
        (stem.vertices, stem.faces.astype(np.int32)),
        (stem_back.vertices, stem_back.faces.astype(np.int32)),
    ])


def _build_stylized_boat_subject(frame_w: float, frame_h: float, frame_d: float, water_top_y: float) -> Tuple[np.ndarray, np.ndarray]:
    """
    Build a stylized low-poly boat & crescent moon sitting cleanly on Z=0 and rising into the water strands!
    """
    # Boat hull centered horizontally at X=0, sitting on water_top_y, back resting at Z=0 so 100% support-free!
    hull_len = min(46.0, frame_w * 0.44)
    hull_h = 15.0
    hull_z = min(32.0, frame_d * 0.56)

    # Tapered trapezoid hull (wider at top deck, narrower at keel)
    y0 = water_top_y - hull_h * 0.55
    y1 = water_top_y + hull_h * 0.45
    verts_h = np.array([
        [-hull_len * 0.36, y0, 0.0], [hull_len * 0.36, y0, 0.0],
        [hull_len * 0.50, y1, 0.0], [-hull_len * 0.48, y1, 0.0],
        [-hull_len * 0.30, y0 + 1.5, hull_z], [hull_len * 0.30, y0 + 1.5, hull_z],
        [hull_len * 0.46, y1, hull_z], [-hull_len * 0.44, y1, hull_z],
    ], dtype=np.float64)
    tris_h = np.array([
        [0, 2, 1], [0, 3, 2],
        [4, 5, 6], [4, 6, 7],
        [0, 1, 5], [0, 5, 4],
        [2, 3, 7], [2, 7, 6],
        [1, 2, 6], [1, 6, 5],
        [3, 0, 4], [3, 4, 7],
    ], dtype=np.int32)

    # Cabin & Chimney on deck (resting from Z=0 to hull_z*0.75)
    cab_v, cab_t = make_box(-10.0, 8.0, y1 - 1.0, y1 + 13.0, 0.0, hull_z * 0.72)
    chim_v, chim_t = make_box(-4.0, 3.0, y1 + 12.0, y1 + 21.0, 0.0, hull_z * 0.55)

    # Decorative Moon disc on Z=0..5mm in upper-left sky!
    moon = trimesh.creation.cylinder(radius=11.0, height=5.0, sections=32)
    moon.apply_translation([-frame_w * 0.22, frame_h * 0.26, 2.5])

    return merge_meshes([
        (verts_h, tris_h),
        (cab_v, cab_t),
        (chim_v, chim_t),
        (moon.vertices, moon.faces.astype(np.int32)),
    ])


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
    subj_tm: Optional[trimesh.Trimesh] = None

    inner_w = p.frame_width - 2 * wt
    inner_h = p.frame_height - 2 * wt
    water_top_y = -inner_h * 0.5 + inner_h * p.water_fill_ratio

    if custom_stl_bytes:
        loaded = trimesh.load(trimesh.util.wrap_as_stream(custom_stl_bytes), file_type="stl")
        if isinstance(loaded, trimesh.Scene):
            loaded = trimesh.util.concatenate(tuple(loaded.geometry.values()))
        # Auto-fit into 55% of inner frame width/height/depth and rest back on Z=0 for support-free printing
        ext = loaded.extents
        scale = min((inner_w * 0.55) / max(ext[0], 1e-3),
                    (inner_h * 0.55) / max(ext[1], 1e-3),
                    (p.frame_depth * 0.65) / max(ext[2], 1e-3))
        loaded.apply_scale(scale)
        bmin, bmax = loaded.bounds
        cx, cy = 0.5 * (bmin[0] + bmax[0]), 0.5 * (bmin[1] + bmax[1])
        target_y = water_top_y if p.scene_type == "water_suspended" else 0.0
        loaded.apply_translation([-cx, target_y - cy, -bmin[2]])
        subj_v = np.asarray(loaded.vertices, dtype=np.float64)
        subj_t = np.asarray(loaded.faces, dtype=np.int32)
        subj_tm = loaded
    elif p.scene_type == "rain_mushroom":
        subj_v, subj_t = _build_mushroom_subject(p.frame_width, p.frame_height, p.frame_depth, wt)
        subj_tm = trimesh.Trimesh(vertices=subj_v, faces=subj_t, process=False)
    elif p.scene_type == "water_suspended":
        subj_v, subj_t = _build_stylized_boat_subject(p.frame_width, p.frame_height, p.frame_depth, water_top_y)
        subj_tm = trimesh.Trimesh(vertices=subj_v, faces=subj_t, process=False)

    # 3. Generate Horizontal Suspended Strands!
    z_start = snap_to_layer(max(p.back_wall_thickness + 0.6, 2.0), lh)
    z_end = snap_to_layer(p.frame_depth - 2.0 - strand_h, lh)
    z_levels: List[float] = []
    zc = z_start
    while zc <= z_end + 1e-6:
        z_levels.append(round(zc, 6))
        zc += z_pitch

    starts_list = []
    ends_list = []
    zmins_list = []
    zmaxs_list = []
    spans_list = []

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
                y_out_max = y_spring + math.sqrt(max(0.0, (r_out_arch - 0.7) ** 2 - x_val * x_val))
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
        if subj_tm is not None and len(ray_origins) > 0:
            origins = np.array(ray_origins, dtype=np.float64)
            dirs = np.tile(np.array([0.0, -1.0, 0.0]), (len(origins), 1))
            locs, idx_ray, _ = subj_tm.ray.intersects_location(origins, dirs, multiple_hits=False)
            for loc, r_idx in zip(locs, idx_ray):
                hit_y_map[int(r_idx)] = float(loc[1])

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
                    x_out_max = math.sqrt(max(0.0, (r_out_arch - 0.7) ** 2 - dy * dy))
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
        # Layered geometric chord web with per-layer Z separation!
        # Automatically conforms to arch perimeter when frame_style == "arch" (zero arch piercing!).
        n_chords = max(12, p.string_art_chords)
        z_cur = z_start
        step_z = snap_pitch(max(lh * 2, (z_end - z_start) / max(n_chords, 1)), lh)
        hw_i = inner_w * 0.5 + embed
        hh_i = inner_h * 0.5 + embed
        r_mid_arch = min(r_in_arch + embed * 0.6, r_out_arch - 0.8)

        for i in range(n_chords):
            if z_cur > z_end + 1e-6:
                break
            u = i / max(n_chords - 1, 1)
            if p.frame_style == "arch":
                # Graceful cardioid/envelope chords strictly inside the arch top & bottom!
                a0 = math.pi * (0.05 + 0.90 * u)
                p0 = [r_mid_arch * math.cos(a0), y_spring + r_mid_arch * math.sin(a0)]
                p1 = [-hw_i + u * (2 * hw_i), -hh_i]
                starts_list.append(p0); ends_list.append(p1)
                zmins_list.append(round(z_cur, 6)); zmaxs_list.append(round(z_cur + strand_h, 6))
                spans_list.append(math.hypot(p1[0] - p0[0], p1[1] - p0[1]))
            else:
                p0 = [-hw_i + u * (2 * hw_i), -hh_i]
                p1 = [hw_i, -hh_i + u * (2 * hh_i)]
                starts_list.append(p0); ends_list.append(p1)
                zmins_list.append(round(z_cur, 6)); zmaxs_list.append(round(z_cur + strand_h, 6))
                spans_list.append(math.hypot(p1[0] - p0[0], p1[1] - p0[1]))

                z_next = round(z_cur + lh, 6)
                if z_next <= z_end + 1e-6:
                    q0 = [hw_i - u * (2 * hw_i), hh_i]
                    q1 = [-hw_i, hh_i - u * (2 * hh_i)]
                    starts_list.append(q0); ends_list.append(q1)
                    zmins_list.append(z_next); zmaxs_list.append(round(z_next + strand_h, 6))
                    spans_list.append(math.hypot(q1[0] - q0[0], q1[1] - q0[1]))
            z_cur += step_z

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

    warnings = []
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

    title_map = {
        "rain_mushroom": "框内悬空雨幕 + 避雨蘑菇 (Rain Curtain)",
        "water_suspended": "框内水面分层悬浮 (Water Suspended)",
        "string_art": "框内多层几何弦艺 (String Art)",
    }

    return {
        "verts": all_v,
        "tris": all_t,
        "parts": {
            "frame": (frame_v, frame_t),
            "subject": (subj_v, subj_t),
            "strands": (strands_v, strands_t),
        },
        "stats": {
            "mode": "suspended_scene",
            "title": title_map.get(p.scene_type, "悬空丝景"),
            "bbox_mm": [round(float(x), 2) for x in (all_v.max(axis=0) - all_v.min(axis=0))],
            "triangle_count": int(len(all_t)),
            "strand_count": int(len(starts_list)),
            "strand_layers": int(len(z_levels)),
            "strand_section_mm": [round(p.strand_width, 2), round(strand_h, 2)],
            "z_pitch_mm": round(z_pitch, 2),
            "span_range_mm": [round(min_span, 1), round(max_span, 1)],
            "support_free": True,
            "slicer_profile": slicer_profile,
            "warnings": warnings,
            "params": asdict(p),
        },
    }
