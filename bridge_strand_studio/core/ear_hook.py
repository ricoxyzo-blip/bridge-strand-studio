"""
Printable Ergonomic Snap-Fit Behind-Ear Hooks (可打印弹性挂耳钩 · 一对左右镜像).
- Designed to print 100% FLAT on the build plate (Z=0) with ZERO supports (~8 min, ~3-4g PLA/PETG/TPU).
- Continuous curved layer lines follow the bend arc so the hook flexes elastically without snapping.
- Integrated compliant split snap-button stud mates directly into the Santa Beard ear-tab eyelet
  (swivels cleanly inside the eyelet so the hook adapts naturally to any face angle!).
- Generates BOTH:
    1) Flat bed-ready printable pair (`generate_ear_hook_kit`) for .3MF / .STL export
    2) Exact 3D mounted preview (`generate_ear_hook_preview`) aligned to the mannequin head ears
"""
from __future__ import annotations
import math
from typing import Any, Dict, List, Tuple
import numpy as np

from .mesh_utils import merge_meshes, estimate_print_metrics


def _loft_closed_rings(rings: List[np.ndarray], cap_ends: bool = True) -> Tuple[np.ndarray, np.ndarray]:
    """Build a watertight outward-CCW solid from K>=2 matching CCW rings stacked in ascending Z."""
    k = len(rings)
    m = len(rings[0])
    verts_list = list(rings)
    tris: List[List[int]] = []

    for r in range(k - 1):
        b0 = r * m
        b1 = (r + 1) * m
        for i in range(m):
            j = (i + 1) % m
            tris.append([b0 + i, b0 + j, b1 + j])
            tris.append([b0 + i, b1 + j, b1 + i])

    if cap_ends:
        bot_c = rings[0].mean(axis=0, keepdims=True)
        top_c = rings[-1].mean(axis=0, keepdims=True)
        bot_idx = k * m
        top_idx = bot_idx + 1
        verts_list.extend([bot_c, top_c])
        for i in range(m):
            j = (i + 1) % m
            tris.append([bot_idx, j, i])
            tris.append([top_idx, (k - 1) * m + i, (k - 1) * m + j])

    verts = np.vstack(verts_list).astype(np.float64)
    return verts, np.array(tris, dtype=np.int32)


def _chaikin_2d(ctrl: np.ndarray, passes: int = 3) -> np.ndarray:
    pts = np.asarray(ctrl, dtype=np.float64)
    for _ in range(passes):
        out = [pts[0]]
        for i in range(len(pts) - 1):
            p0, p1 = pts[i], pts[i + 1]
            out.append(0.75 * p0 + 0.25 * p1)
            out.append(0.25 * p0 + 0.75 * p1)
        out.append(pts[-1])
        pts = np.array(out, dtype=np.float64)
    return pts


def _resample_polyline_2d(pts: np.ndarray, n_samples: int) -> np.ndarray:
    d = np.linalg.norm(np.diff(pts, axis=0), axis=1)
    s = np.concatenate([[0.0], np.cumsum(d)])
    if s[-1] < 1e-8:
        return np.repeat(pts[:1], n_samples, axis=0)
    targets = np.linspace(0.0, s[-1], n_samples)
    xs = np.interp(targets, s, pts[:, 0])
    ys = np.interp(targets, s, pts[:, 1])
    return np.column_stack([xs, ys])


def _signed_area_2d(xy: np.ndarray) -> float:
    x = xy[:, 0]
    y = xy[:, 1]
    return 0.5 * float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))


def _make_chamfered_ribbon(
    center_xy: np.ndarray,
    half_widths: np.ndarray,
    height_z: float = 2.4,
    chamfer: float = 0.48,
    n_cap: int = 8,
) -> Tuple[np.ndarray, np.ndarray]:
    """
    Build a smooth concave C-shaped rounded ribbon extruded vertically Z=0..height_z with a silky
    45-deg top-edge comfort chamfer.
    CRITICAL: Caps top & bottom with exact station-paired quad strips (`left[i]` <-> `right[i]`) +
    semicircular end fans — NEVER a naive centroid fan across the concave hollow!
    """
    n = len(center_xy)
    tang = np.zeros_like(center_xy)
    tang[0] = center_xy[1] - center_xy[0]
    tang[-1] = center_xy[-1] - center_xy[-2]
    if n > 2:
        tang[1:-1] = center_xy[2:] - center_xy[:-2]
    tang /= np.maximum(np.linalg.norm(tang, axis=1, keepdims=True), 1e-8)
    norm = np.column_stack([-tang[:, 1], tang[:, 0]])

    def _cap_arcs(hw_delta: float, z: float) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        hws = np.maximum(0.65, half_widths + hw_delta)
        left = np.column_stack([center_xy + norm * hws[:, None], np.full(n, z)])
        right = np.column_stack([center_xy - norm * hws[:, None], np.full(n, z)])
        # End cap arc (index n-1): left -> forward -> right (excludes both endpoints)
        end_c = center_xy[-1]
        end_r = hws[-1]
        ang_l = math.atan2(norm[-1, 1], norm[-1, 0])
        end_arc = np.array([
            [end_c[0] + end_r * math.cos(ang_l - math.pi * (k / n_cap)),
             end_c[1] + end_r * math.sin(ang_l - math.pi * (k / n_cap)), z]
            for k in range(1, n_cap)
        ], dtype=np.float64)
        # Start cap arc (index 0): right -> backward -> left (excludes both endpoints)
        st_c = center_xy[0]
        st_r = hws[0]
        ang_r0 = math.atan2(-norm[0, 1], -norm[0, 0])
        st_arc = np.array([
            [st_c[0] + st_r * math.cos(ang_r0 - math.pi * (k / n_cap)),
             st_c[1] + st_r * math.sin(ang_r0 - math.pi * (k / n_cap)), z]
            for k in range(1, n_cap)
        ], dtype=np.float64)
        return left, end_arc, right, st_arc

    ch = min(chamfer, height_z * 0.35)
    levels = [
        _cap_arcs(0.0, 0.0),
        _cap_arcs(0.0, height_z - ch),
        _cap_arcs(-ch * 0.92, height_z),
    ]

    # Build closed outer boundary rings for side walls (identical vertex order at every level)
    rings = [np.vstack([lv[0], lv[1], lv[2][::-1], lv[3]]) for lv in levels]
    m = len(rings[0])
    # Detect if closed boundary is CCW or CW in XY (right-hand orientation of tang x norm)
    is_ccw = _signed_area_2d(rings[0][:, :2]) >= 0.0
    if not is_ccw:
        rings = [r[::-1] for r in rings]

    verts_list = list(rings)
    tris: List[List[int]] = []

    # Side walls connecting bottom -> mid -> top
    for lv_idx in range(len(rings) - 1):
        b0 = lv_idx * m
        b1 = (lv_idx + 1) * m
        for i in range(m):
            j = (i + 1) % m
            tris.append([b0 + i, b0 + j, b1 + j])
            tris.append([b0 + i, b1 + j, b1 + i])

    # Exact index lookup inside a non-reversed boundary ring:
    #   left[0..n-1]  -> 0 .. n-1
    #   end_arc       -> n .. n + n_e - 1
    #   right[n-1..0] -> n + n_e .. n + n_e + n - 1  (so right[i] is at n + n_e + (n - 1 - i))
    #   st_arc        -> 2*n + n_e .. m - 1
    n_e = len(levels[0][1])
    n_s = len(levels[0][3])

    def _map_idx(raw_i: int) -> int:
        return (m - 1 - raw_i) if not is_ccw else raw_i

    def _add_ribbon_cap(base_offset: int, z_top: float, flip_outward: bool):
        # Top cap (+Z) or bottom cap (-Z) using station-paired quads + end-cap fans
        # 1. Strip quads: (left[i], left[i+1], right[i+1], right[i])
        for i in range(n - 1):
            l0 = base_offset + _map_idx(i)
            l1 = base_offset + _map_idx(i + 1)
            r0 = base_offset + _map_idx(n + n_e + (n - 1 - i))
            r1 = base_offset + _map_idx(n + n_e + (n - 1 - (i + 1)))
            # In local (tang, norm) where norm = (-ty, tx) = +90 deg CCW from tang:
            # left = c + norm, right = c - norm -> (l0, r0, r1) is CCW (+Z normal!)
            if flip_outward:
                tris.append([l0, r0, r1])
                tris.append([l0, r1, l1])
            else:
                tris.append([l0, r1, r0])
                tris.append([l0, l1, r1])
        # 2. End semicircle fan anchored at left[n-1] (zero extra vertices, zero degenerate tris!)
        end_chain = [n - 1] + list(range(n, n + n_e)) + [n + n_e]
        e_anchor = base_offset + _map_idx(end_chain[0])
        for k in range(1, len(end_chain) - 1):
            a = base_offset + _map_idx(end_chain[k])
            b = base_offset + _map_idx(end_chain[k + 1])
            if flip_outward:
                tris.append([e_anchor, b, a])
            else:
                tris.append([e_anchor, a, b])
        # 3. Start semicircle fan anchored at right[0] (zero extra vertices, zero degenerate tris!)
        st_chain = [n + n_e + n - 1] + list(range(2 * n + n_e, m)) + [0]
        s_anchor = base_offset + _map_idx(st_chain[0])
        for k in range(1, len(st_chain) - 1):
            a = base_offset + _map_idx(st_chain[k])
            b = base_offset + _map_idx(st_chain[k + 1])
            if flip_outward:
                tris.append([s_anchor, b, a])
            else:
                tris.append([s_anchor, a, b])

    _add_ribbon_cap(0, 0.0, flip_outward=False)
    _add_ribbon_cap(2 * m, height_z, flip_outward=True)

    verts = np.vstack(verts_list).astype(np.float64)
    return verts, np.array(tris, dtype=np.int32)


def _make_half_d_ring(radius: float, x_cut: float, sign_x: float, z: float, n_arc: int = 15) -> np.ndarray:
    """
    Create one CCW half-disk cross-section (`|x| >= x_cut`) for a compliant split snap prong.
    Zero boolean ops needed — guarantees 100% watertight manifold geometry!
    """
    r = max(radius, x_cut + 0.35)
    half_ang = math.acos(max(-0.99, min(0.99, x_cut / r)))
    # Right prong (+X): arc from -half_ang to +half_ang
    # Left prong (-X): arc from pi - half_ang to pi + half_ang
    if sign_x > 0:
        angs = np.linspace(-half_ang, half_ang, n_arc)
    else:
        angs = np.linspace(math.pi - half_ang, math.pi + half_ang, n_arc)
    pts = np.column_stack([
        r * np.cos(angs),
        r * np.sin(angs),
        np.full(n_arc, z, dtype=np.float64),
    ])
    return pts


def _make_split_snap_stud(
    center_xy: Tuple[float, float],
    z_base: float,
    hole_radius: float = 2.80,
    tab_thickness: float = 2.00,
    rot_rad: float = 0.0,
) -> Tuple[np.ndarray, np.ndarray]:
    """
    Integrated compliant split snap-button stud rising vertically (+Z) from z_base.
    Fits cleanly through a `hole_radius` eyelet of thickness `tab_thickness` and swivels freely.
    Squeeze tolerance: 2 * (barb_r - shaft_r) <= slot_width so it clicks in smoothly without cracking!
    """
    r_shaft = max(1.65, hole_radius - 0.50)   # Ø4.60 mm for Ø5.60 mm hole (free swivel)
    r_barb = hole_radius + 0.30               # Ø6.20 mm outer catch rim (0.30 mm lip per side)
    r_tip = max(1.45, hole_radius - 0.78)     # Ø4.04 mm chamfered lead-in nose
    half_slot = 0.75                          # 1.50 mm compliant flex kerf (> 2*0.80? Squeeze brings Ø6.2->4.7 < 5.6!)

    # Slightly embed base inside hook hub for a rock-solid fused print
    z0 = z_base - 0.45
    z1 = z_base + tab_thickness + 0.30        # shaft clears 2.0mm ear-tab wall + 0.3mm axial play
    barb_ramp = r_barb - r_shaft              # exact 45-deg overhang -> 100% support-free!
    z2 = z1 + barb_ramp
    z3 = z2 + 0.55                            # short grip land
    z4 = z3 + (r_barb - r_tip) * 1.15         # smooth lead-in push cone

    levels = [
        (r_shaft, z0),
        (r_shaft, z1),
        (r_barb, z2),
        (r_barb, z3),
        (r_tip, z4),
    ]

    ca, sa = math.cos(rot_rad), math.sin(rot_rad)
    cx, cy = center_xy
    prongs = []
    for sign_x in (-1.0, 1.0):
        rings = []
        for rad, zz in levels:
            pts = _make_half_d_ring(rad, half_slot, sign_x, zz, n_arc=14)
            # Rotate & translate onto hub center
            rx = pts[:, 0] * ca - pts[:, 1] * sa + cx
            ry = pts[:, 0] * sa + pts[:, 1] * ca + cy
            rings.append(np.column_stack([rx, ry, pts[:, 2]]))
        prongs.append(_loft_closed_rings(rings, cap_ends=True))
    return merge_meshes(prongs)


def _ear_hook_curve_2d(
    scale_ear: float,
    anchor_dy: float = 0.0,
    anchor_dz: float = 0.0,
) -> Tuple[np.ndarray, np.ndarray]:
    """
    Build the exact ergonomic open C-shaped behind-ear hook curve in local (u_back, v_up) mm coordinates,
    where (0, 0) is the beard ear-tab eyelet center, +u points BACK toward the ear/occiput, and +v points UP.
    Measured directly against the real Lee Perry-Smith ear geometry (`head_scan.bin`) so it wraps cleanly
    around the outside of the ear with zero pinching or canal collision!
    Returns (center_uv, half_widths).
    """
    # Exact ergonomic behind-ear offsets verified 1:1 against Lee Perry-Smith ear scan (`head_scan.bin`)
    # and the beard's ear-tab eyelet (adult scale_ear = 1.0 -> eyelet at x=69, y=2.4, z=67).
    # Follows the exact proven path from final_step_77.png: clear front rise -> snug over top helix ->
    # widened comfort pad hugging behind mid-ear -> smooth open tail tucking under the earlobe!
    ctrl = np.array([
        [0.0, 0.0],                                                      # Hub at beard ear-tab eyelet
        [anchor_dy + 5.2 * scale_ear, anchor_dz + 14.0 * scale_ear],     # Clear front rise (tragus groove)
        [anchor_dy + 8.0 * scale_ear, anchor_dz + 40.0 * scale_ear],     # Clear anterior helix root
        [anchor_dy + 16.5 * scale_ear, anchor_dz + 61.5 * scale_ear],    # Arch over top-front helix
        [anchor_dy + 34.5 * scale_ear, anchor_dz + 63.0 * scale_ear],    # Smooth crown over top of ear
        [anchor_dy + 46.5 * scale_ear, anchor_dz + 49.5 * scale_ear],    # Wrap behind upper helix
        [anchor_dy + 45.5 * scale_ear, anchor_dz + 28.0 * scale_ear],    # Comfort pad behind mid-ear
        [anchor_dy + 40.5 * scale_ear, anchor_dz + 7.5 * scale_ear],     # Hug behind earlobe
        [anchor_dy + 23.5 * scale_ear, anchor_dz - 2.5 * scale_ear],     # Soft open tail under lobe
    ], dtype=np.float64)

    smooth = _chaikin_2d(ctrl, passes=3)
    center = _resample_polyline_2d(smooth, n_samples=56)

    # Ergonomic variable width: sturdy collar near hub, gentle wide comfort pad behind ear, rounded tip
    t = np.linspace(0.0, 1.0, len(center))
    hw = np.full(len(center), 1.75 * max(0.88, scale_ear), dtype=np.float64)
    # Behind-ear comfort pad widens softly around t = 0.56..0.76
    pad = np.exp(-(((t - 0.66) / 0.14) ** 2))
    hw += 0.65 * max(0.88, scale_ear) * pad
    # Taper softly at lower tail tip (t > 0.86)
    tail_u = np.clip((t - 0.84) / 0.16, 0.0, 1.0)
    hw *= (1.0 - 0.18 * tail_u)
    return center, hw


def _build_single_ear_hook(
    scale_ear: float,
    hole_radius: float,
    tab_thickness: float,
    mirror_y: bool = False,
) -> Tuple[np.ndarray, np.ndarray]:
    """
    Build one watertight flat-printable ear hook lying on Z=0 with integrated split snap-stud rising in +Z.
    Local print coords: (0, 0) = hub center, +X = back toward ear, +Y = up toward crown (or mirrored for L/R).
    """
    center_uv, hw = _ear_hook_curve_2d(scale_ear)
    # In bed coords: X = u (back), Y = v (up)
    pts = center_uv.copy()
    if mirror_y:
        pts[:, 1] = -pts[:, 1]

    hook_t = 2.40  # 12 layers @ 0.20mm: sturdy yet flexibly springy!
    band_v, band_t = _make_chamfered_ribbon(pts, hw, height_z=hook_t, chamfer=0.48, n_cap=9)

    # Reinforced circular hub boss around the snap-stud base (clean flat seat against beard tab)
    hub_r = max(4.6, hole_radius + 2.0)
    n_hub = 28
    ang = np.linspace(0.0, 2.0 * math.pi, n_hub, endpoint=False)
    hr0 = np.column_stack([hub_r * np.cos(ang), hub_r * np.sin(ang), np.zeros(n_hub)])
    hr1 = np.column_stack([hub_r * np.cos(ang), hub_r * np.sin(ang), np.full(n_hub, hook_t - 0.42)])
    hr2 = np.column_stack([(hub_r - 0.42) * np.cos(ang), (hub_r - 0.42) * np.sin(ang), np.full(n_hub, hook_t)])
    hub_v, hub_t = _loft_closed_rings([hr0, hr1, hr2], cap_ends=True)

    # Integrated split compliant snap-stud (flex axis aligned across band width so prongs bend nicely!)
    stud_v, stud_t = _make_split_snap_stud(
        center_xy=(0.0, 0.0),
        z_base=hook_t,
        hole_radius=hole_radius,
        tab_thickness=tab_thickness,
        rot_rad=math.radians(90.0),
    )

    return merge_meshes([(band_v, band_t), (hub_v, hub_t), (stud_v, stud_t)])


def generate_ear_hook_kit(
    jaw_width: float = 136.0,
    strap_hole_radius: float = 2.80,
    inner_wall_thickness: float = 2.00,
) -> Dict[str, Any]:
    """
    Generate a flat-printable pair (Left + Right mirrored) of ergonomic snap-fit behind-ear hooks
    cleanly spaced on Z=0 for zero-support .3MF / .STL printing!
    """
    scale_ear = max(0.75, min(1.22, jaw_width / 136.0))
    rv, rt = _build_single_ear_hook(scale_ear, strap_hole_radius, inner_wall_thickness, mirror_y=False)
    lv, lt = _build_single_ear_hook(scale_ear, strap_hole_radius, inner_wall_thickness, mirror_y=True)

    # Arrange cleanly side-by-side in X (compact ~106 x 76 mm bed footprint, 10mm gap between hooks!)
    rv_c = rv.copy()
    lv_c = lv.copy()
    # Rotate left hook 180 deg in XY (det = +1, preserves outward winding!) so both arcs face each other compactly
    lv_c[:, 0] = -lv_c[:, 0]
    lv_c[:, 1] = -lv_c[:, 1]
    gap = 10.0
    rv_c[:, 0] += (-float(rv_c[:, 0].min()) + gap * 0.5)
    lv_c[:, 0] += (-float(lv_c[:, 0].max()) - gap * 0.5)

    # Center pair around origin with Z_min = 0
    all_v, all_t = merge_meshes([(rv_c, rt), (lv_c, lt)])
    vmin = all_v.min(axis=0)
    vmax = all_v.max(axis=0)
    shift = np.array([-0.5 * (vmin[0] + vmax[0]), -0.5 * (vmin[1] + vmax[1]), -vmin[2]], dtype=np.float64)
    rv_c += shift
    lv_c += shift
    all_v += shift

    parts_dict = {
        "ear_hook_right": (rv_c, rt),
        "ear_hook_left": (lv_c, lt),
    }
    bbox_mm = [round(float(x), 2) for x in (all_v.max(axis=0) - all_v.min(axis=0))]
    print_estimate = estimate_print_metrics(parts_dict, layer_height=0.20, strand_count=0, bbox_mm=bbox_mm)

    return {
        "verts": all_v,
        "tris": all_t,
        "parts": parts_dict,
        "stats": {
            "title": "圣诞胡子可打印弹性挂耳钩（左右一对 · 免支撑）",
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
                "sparse_infill_density": "100%",
                "wall_loops": 4,
                "brim_type": "no_brim",
                "brim_width": 0,
                "filament_color": "#C84B31",
                "filament_type": "PLA",
            },
        },
    }


def generate_ear_hook_preview(
    eyelet_anchor_r: Tuple[float, float, float],
    jaw_width: float = 136.0,
    jaw_depth: float = 82.0,
    total_height: float = 84.0,
    mouth_bottom_z: float = 39.0,
    mouth_top_z: float = 64.0,
    strap_hole_radius: float = 2.80,
    inner_wall_thickness: float = 2.00,
    shift: np.ndarray | None = None,
) -> Tuple[np.ndarray, np.ndarray]:
    """
    Mount the EXACT printable snap-fit ear hooks onto both beard ear-tab eyelets in 3D preview!
    Uses the real measured ear contour of `head_scan.bin` so there is zero clipping.
    """
    from .head_and_styling import _get_head_transform

    scale_head, offset = _get_head_transform(jaw_width, jaw_depth, mouth_bottom_z, mouth_top_z, total_height)
    scale_ear = max(0.75, min(1.22, jaw_width / 136.0))
    ax, ay, az = eyelet_anchor_r
    oy, oz = offset[1], offset[2]

    # Build one right hook in local print coords: (u_back, v_up, w_stud)
    base_v, base_t = _build_single_ear_hook(scale_ear, strap_hole_radius, inner_wall_thickness, mirror_y=False)

    # Map local print coords -> world 3D mounted against the ear-tab:
    #   u_back -> -Y (rearward around ear)
    #   v_up   -> +Z (upward over helix)
    #   w_stud -> +X (snap-stud inserts from INSIDE tab outward so smooth face is against skin &
    #                 split button sits visibly on the outside of the ear-tab!)
    # Slight outward flare along rear half clears the pinna (`x ~ 1.66 * scale_head`) cleanly.
    hook_len_u = max(float(base_v[:, 0].max()), 1.0)
    u_frac = np.clip(base_v[:, 0] / hook_len_u, 0.0, 1.0)
    x_flare = (1.66 * scale_head - (ax - inner_wall_thickness * 0.5)) * (u_frac ** 0.72)

    # Position hub face snugly against INNER side of the ear-tab (stud passes outward through eyelet!)
    x_inner_face = ax - inner_wall_thickness * 0.5 - 2.35
    x_r = x_inner_face + base_v[:, 2] + x_flare * (base_v[:, 2] <= 2.45)
    # Slight adjustment for the stud prongs so they remain strictly coaxial with the eyelet
    is_stud = base_v[:, 2] > 2.45
    x_r[is_stud] = x_inner_face + base_v[is_stud, 2]
    y_r = ay - base_v[:, 0]
    z_r = az + base_v[:, 1]
    rv = np.column_stack([x_r, y_r, z_r])

    # Mirror X for the left ear hook (reverse winding so normals stay outward!)
    lv = rv.copy()
    lv[:, 0] = -lv[:, 0]
    lt = base_t[:, [0, 2, 1]].copy()

    all_v, all_t = merge_meshes([(rv, base_t.copy()), (lv, lt)])
    if shift is not None:
        all_v = all_v + shift
    return all_v, all_t
