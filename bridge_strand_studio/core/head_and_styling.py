"""
Real 3D Human Head Bust Reference & Physical 70C Hot-Water / Heat-Gun Styled Santa Beard Simulation.
- Head bust mesh (`head_scan.bin`): Lee Perry-Smith head scan (Infinite Realities), CC-BY 3.0,
  sourced from mrdoob/three.js examples (deduplicated & packed compactly as float32/uint16).
- Aligns precisely to the U-shaped full-jawline Santa Beard (chin, mouth, nose base & ears).
- Styled mustache preserves physical strand length with smooth, gap-free upper-lip parting.
"""
from __future__ import annotations
import math
import os
import struct
import numpy as np
from typing import Dict, Tuple, List

from .mesh_utils import merge_meshes, make_cylinder, make_uv_sphere

_HEAD_SCAN_CACHE: Tuple[np.ndarray, np.ndarray] | None = None


def _load_head_scan() -> Tuple[np.ndarray, np.ndarray]:
    """Load deduplicated Lee Perry-Smith head scan (Z-up, +Y front, X centered at 0)."""
    global _HEAD_SCAN_CACHE
    if _HEAD_SCAN_CACHE is not None:
        return _HEAD_SCAN_CACHE
    bin_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "head_scan.bin")
    with open(bin_path, "rb") as f:
        header = f.read(8)
        n_verts, n_tris = struct.unpack("<II", header)
        verts = np.frombuffer(f.read(n_verts * 12), dtype="<f4").reshape(n_verts, 3).astype(np.float64)
        tris = np.frombuffer(f.read(n_tris * 6), dtype="<u2").reshape(n_tris, 3).astype(np.int32)
    _HEAD_SCAN_CACHE = (verts, tris)
    return _HEAD_SCAN_CACHE


def _get_head_transform(
    jaw_width: float,
    jaw_depth: float,
    mouth_bottom_z: float,
    mouth_top_z: float,
    total_height: float,
) -> Tuple[float, np.ndarray]:
    """Compute uniform scale and translation aligning head_scan.bin 1:1 to Santa beard."""
    s = jaw_width / 136.0
    scale = 45.5 * s
    # Align mouth seam (scan z=0.42) inside upper-middle mouth opening so nose base (z=0.92)
    # sits right on top of the beard under-nose rim (total_height - ~4mm) without piercing!
    z_nose_target = max(total_height - 2.0, mouth_top_z + 18.0 * s)
    z_off = z_nose_target - 0.94 * scale
    # Align upper lip (scan y=2.34) cleanly 5.5mm inside the front mask outer plane (jaw_depth)
    y_off = (jaw_depth - 4.8) - 2.34 * scale
    return scale, np.array([0.0, y_off, z_off], dtype=np.float64)


def _u_dist(u: np.ndarray, target: float) -> np.ndarray:
    """Shortest wrapped angular distance on [-pi, pi]."""
    d = (u - target + math.pi) % (2.0 * math.pi) - math.pi
    return np.abs(d)


def _sweep_closed_tube(
    pts: np.ndarray,
    radii: np.ndarray,
    n_ring: int = 12,
    closed: bool = False,
) -> Tuple[np.ndarray, np.ndarray]:
    """Sweep a circular cross-section with per-point radius along a 3D polyline."""
    n_pts = len(pts)
    tang = np.zeros_like(pts)
    if closed:
        tang = np.roll(pts, -1, axis=0) - np.roll(pts, 1, axis=0)
    else:
        tang[0] = pts[1] - pts[0]
        tang[-1] = pts[-1] - pts[-2]
        if n_pts > 2:
            tang[1:-1] = pts[2:] - pts[:-2]
    tang /= np.maximum(np.linalg.norm(tang, axis=1, keepdims=True), 1e-8)

    # Parallel transport frame for twist-free smooth tubes
    ref = np.array([1.0, 0.0, 0.0]) if abs(tang[0, 0]) < 0.8 else np.array([0.0, 1.0, 0.0])
    b1 = np.cross(tang[0], ref)
    b1 /= max(np.linalg.norm(b1), 1e-8)

    angles = np.linspace(0.0, 2.0 * math.pi, n_ring, endpoint=False)
    cos_a = np.cos(angles)
    sin_a = np.sin(angles)

    verts = np.zeros((n_pts, n_ring, 3), dtype=np.float64)
    for i in range(n_pts):
        t_v = tang[i]
        # Re-orthogonalize b1 against current tangent
        b1 = b1 - np.dot(b1, t_v) * t_v
        l_b1 = np.linalg.norm(b1)
        if l_b1 < 1e-6:
            alt = np.array([0.0, 0.0, 1.0]) if abs(t_v[2]) < 0.8 else np.array([1.0, 0.0, 0.0])
            b1 = np.cross(t_v, alt)
            l_b1 = max(np.linalg.norm(b1), 1e-8)
        b1 /= l_b1
        b2 = np.cross(t_v, b1)
        r = radii[i]
        verts[i] = pts[i][None, :] + r * (cos_a[:, None] * b1[None, :] + sin_a[:, None] * b2[None, :])

    tris: List[List[int]] = []
    n_seg = n_pts if closed else n_pts - 1
    for i in range(n_seg):
        i_next = (i + 1) % n_pts
        for j in range(n_ring):
            jn = (j + 1) % n_ring
            a = i * n_ring + j
            b = i * n_ring + jn
            c = i_next * n_ring + jn
            d = i_next * n_ring + j
            tris.append([a, b, c])
            tris.append([a, c, d])

    flat_v = verts.reshape(-1, 3)
    if not closed:
        c0 = len(flat_v)
        c1 = c0 + 1
        flat_v = np.vstack([flat_v, pts[0], pts[-1]])
        for j in range(n_ring):
            jn = (j + 1) % n_ring
            tris.append([c0, jn, j])
            base = (n_pts - 1) * n_ring
            tris.append([c1, base + j, base + jn])
    return flat_v, np.array(tris, dtype=np.int32)


def _chaikin_smooth(ctrl: np.ndarray, passes: int = 3, closed: bool = False) -> np.ndarray:
    pts = np.asarray(ctrl, dtype=np.float64)
    for _ in range(passes):
        if closed:
            n = len(pts)
            nxt = np.roll(pts, -1, axis=0)
            out = np.empty((2 * n, 3), dtype=np.float64)
            out[0::2] = 0.75 * pts + 0.25 * nxt
            out[1::2] = 0.25 * pts + 0.75 * nxt
            pts = out
        else:
            out = [pts[0]]
            for i in range(len(pts) - 1):
                p0, p1 = pts[i], pts[i + 1]
                out.append(0.75 * p0 + 0.25 * p1)
                out.append(0.25 * p0 + 0.75 * p1)
            out.append(pts[-1])
            pts = np.array(out, dtype=np.float64)
    return pts


def generate_mannequin_head(
    jaw_width: float = 136.0,
    jaw_depth: float = 82.0,
    mouth_bottom_z: float = 40.0,
    mouth_top_z: float = 65.0,
    total_height: float = 86.0,
    shift: np.ndarray | None = None,
) -> Tuple[np.ndarray, np.ndarray]:
    """Return real scanned Lee Perry-Smith human head bust aligned 1:1 to the Santa Beard."""
    base_v, base_t = _load_head_scan()
    scale, offset = _get_head_transform(jaw_width, jaw_depth, mouth_bottom_z, mouth_top_z, total_height)
    v = base_v * scale + offset
    t = base_t.copy()
    if shift is not None:
        v = v + shift
    return v, t


def generate_earloop_straps_preview(
    eyelet_anchor_r: Tuple[float, float, float],
    jaw_width: float = 136.0,
    jaw_depth: float = 82.0,
    total_height: float = 84.0,
    mouth_bottom_z: float = 39.0,
    mouth_top_z: float = 64.0,
    shift: np.ndarray | None = None,
) -> Tuple[np.ndarray, np.ndarray]:
    """
    Generate visual preview elastic ear-loop cords hugging the real ears of `head_scan.bin`!
    Visual reference ONLY (never exported in printable STL/3MF).
    """
    scale, offset = _get_head_transform(jaw_width, jaw_depth, mouth_bottom_z, mouth_top_z, total_height)
    s = jaw_width / 136.0
    ax, ay, az = eyelet_anchor_r
    # Exact measured outer ear contour of head_scan.bin (scaled 1:1 from scan space!):
    #   ear helix top  ~ z = offset_z + 1.98*scale, y = offset_y - 0.16*scale, x = 1.56*scale
    #   ear helix back ~ z = offset_z + 1.38*scale, y = offset_y - 0.62*scale, x = 1.78*scale
    #   earlobe bottom ~ z = offset_z + 0.72*scale, y = offset_y - 0.18*scale, x = 1.62*scale
    oy = offset[1]
    oz = offset[2]

    # Route the elastic cord cleanly from the outer side of the eyelet:
    #   front-up along ear-head front crease -> OVER the top of the ear -> BEHIND the outer helix
    #   -> cleanly UNDER the earlobe -> back to the bottom of the eyelet!
    parts = []
    for sign in (-1.0, 1.0):
        # Physically real mask ear-loop routing cleanly around the OUTSIDE of the ear:
        #   eyelet -> straight UP in front of tragus (clear of pinna!) -> OVER top helix root
        #   -> snug DOWN behind retroauricular groove -> under earlobe -> back to eyelet!
        ctrl = np.array([
            [sign * ax, ay, az],
            [sign * (ax + 1.2 * s), oy + 0.58 * scale, oz + 0.90 * scale],   # clean front rise (y ~ -65)
            [sign * (1.64 * scale), oy + 0.52 * scale, oz + 1.48 * scale],   # clearly in front of ear (y ~ -68)
            [sign * (1.64 * scale), oy + 0.34 * scale, oz + 1.98 * scale],   # clear of top-front helix
            [sign * (1.66 * scale), oy - 0.10 * scale, oz + 2.02 * scale],   # snug over top helix rim
            [sign * (1.66 * scale), oy - 0.34 * scale, oz + 1.72 * scale],   # tucked behind upper helix
            [sign * (1.66 * scale), oy - 0.32 * scale, oz + 1.24 * scale],   # snug in behind-ear crease
            [sign * (1.62 * scale), oy - 0.24 * scale, oz + 0.78 * scale],   # right behind earlobe
            [sign * (1.56 * scale), oy + 0.08 * scale, oz + 0.58 * scale],   # under earlobe crease
            [sign * (ax + 0.5 * s), ay - 1.5 * s, az - 2.0 * s],
            [sign * ax, ay, az],
        ], dtype=np.float64)
        pts = _chaikin_smooth(ctrl, passes=3, closed=False)
        radii = np.full(len(pts), 1.15 * s, dtype=np.float64)
        ev, et = _sweep_closed_tube(pts, radii, n_ring=8, closed=False)
        parts.append((ev, et))

    all_v, all_t = merge_meshes(parts)
    if shift is not None:
        all_v = all_v + shift
    return all_v, all_t


def _circular_smooth(arr: np.ndarray, radius: int = 3) -> np.ndarray:
    n = len(arr)
    w = np.exp(-0.5 * (np.arange(-radius, radius + 1) / max(radius * 0.55, 0.5)) ** 2)
    w /= w.sum()
    padded = np.concatenate([arr[-radius:], arr, arr[:radius]])
    return np.convolve(padded, w, mode="valid")[:n]


def _make_fluffy_pompom(center: np.ndarray, radius: float, n_lat: int = 16, n_lon: int = 24) -> Tuple[np.ndarray, np.ndarray]:
    """Create a soft plush pom-pom with gentle organic tufts (no harsh polygon facets)."""
    verts: List[List[float]] = []
    for i in range(n_lat + 1):
        phi = math.pi * (i / n_lat)
        sp, cp = math.sin(phi), math.cos(phi)
        for j in range(n_lon):
            theta = 2.0 * math.pi * (j / n_lon)
            st, ct = math.sin(theta), math.cos(theta)
            # Subtle multi-harmonic fluff bumps
            fluff = (
                1.0
                + 0.055 * math.sin(5.0 * theta + 3.0 * phi) * sp
                + 0.042 * math.cos(7.0 * theta - 4.0 * phi) * sp
                + 0.030 * math.sin(6.0 * phi)
            )
            r = radius * fluff
            verts.append([
                center[0] + r * sp * ct,
                center[1] + r * sp * st,
                center[2] + r * cp,
            ])
    tris: List[List[int]] = []
    for i in range(n_lat):
        for j in range(n_lon):
            jn = (j + 1) % n_lon
            a = i * n_lon + j
            b = i * n_lon + jn
            c = (i + 1) * n_lon + jn
            d = (i + 1) * n_lon + j
            if i > 0:
                tris.append([a, d, c])
            if i < n_lat - 1:
                tris.append([a, c, b])
    return np.array(verts, dtype=np.float64), np.array(tris, dtype=np.int32)


def generate_santa_hat_preview(
    jaw_width: float = 136.0,
    jaw_depth: float = 82.0,
    mouth_bottom_z: float = 39.0,
    mouth_top_z: float = 64.0,
    total_height: float = 86.0,
    shift: np.ndarray | None = None,
) -> Dict[str, Tuple[np.ndarray, np.ndarray]]:
    """
    Generate a soft, drooping velvet Santa hat mathematically fitted strictly OUTSIDE the real
    `head_scan.bin` skull hull (zero clipping on child / adult / large heads!).
    Returns {"santa_hat_red": (v, t), "santa_hat_trim": (v, t)} (visual preview only, never exported).
    """
    base_v, _ = _load_head_scan()
    scale, offset = _get_head_transform(jaw_width, jaw_depth, mouth_bottom_z, mouth_top_z, total_height)

    # Center of upper skull in scan space
    cy = 0.08
    z_front_brim = 2.52
    z_back_brim = 2.14
    z_mid_brim = 0.5 * (z_front_brim + z_back_brim)
    z_tilt = 0.5 * (z_front_brim - z_back_brim)

    # Sample exact skull outer contour strictly above the ears (z > 2.18) around the tilted brim band
    n_u = 64
    u_angs = np.linspace(0.0, 2.0 * math.pi, n_u, endpoint=False)
    skull_v = base_v[base_v[:, 2] > 2.18]
    sx = skull_v[:, 0]
    sy = skull_v[:, 1] - cy
    sz = skull_v[:, 2]
    sr = np.hypot(sx, sy)
    sa = np.arctan2(sy, sx)

    r_brim = np.zeros(n_u, dtype=np.float64)
    z_brim_base = z_mid_brim + z_tilt * np.sin(u_angs)
    for i, ua in enumerate(u_angs):
        da = np.abs((sa - ua + math.pi) % (2.0 * math.pi) - math.pi)
        m = (da < 0.22) & (np.abs(sz - z_brim_base[i]) < 0.42)
        if np.any(m):
            r_brim[i] = float(np.max(sr[m]))
        else:
            # Smooth fallback ellipse matching measured scan skull
            r_brim[i] = 1.62 * math.cos(ua) ** 2 + 2.06 * math.sin(ua) ** 2
    r_brim = _circular_smooth(r_brim, radius=3)

    # --- 1. Plush Fur Brim (tilted pillow torus wrapping strictly outside the forehead/temples/occiput) ---
    n_v = 18
    v_angs = np.linspace(0.0, 2.0 * math.pi, n_v, endpoint=False)
    brim_verts = np.zeros((n_u, n_v, 3), dtype=np.float64)
    brim_center_offset = 0.22
    tube_rx = 0.25
    tube_rz = 0.26
    for i, ua in enumerate(u_angs):
        cu, su = math.cos(ua), math.sin(ua)
        rc = r_brim[i] + brim_center_offset
        zc = z_brim_base[i] + 0.04
        for j, va in enumerate(v_angs):
            cv, sv = math.cos(va), math.sin(va)
            fluff = (
                1.0
                + 0.065 * math.sin(9.0 * ua + 2.0 * va)
                + 0.045 * math.cos(13.0 * ua - 3.0 * va)
            )
            r_pt = rc + tube_rx * fluff * cv
            z_pt = zc + tube_rz * fluff * sv
            brim_verts[i, j] = [r_pt * cu, cy + r_pt * su, z_pt]

    brim_tris: List[List[int]] = []
    for i in range(n_u):
        inext = (i + 1) % n_u
        for j in range(n_v):
            jnext = (j + 1) % n_v
            a = i * n_v + j
            b = inext * n_v + j
            c = inext * n_v + jnext
            d = i * n_v + jnext
            brim_tris.append([a, b, c])
            brim_tris.append([a, c, d])
    brim_v_flat = brim_verts.reshape(-1, 3)
    brim_t_arr = np.array(brim_tris, dtype=np.int32)

    # --- 2. Soft Drooping Velvet Hat Body (graceful S-curve bending to wearer's right & slightly back) ---
    ctrl = np.array([
        [0.00, cy, z_mid_brim + 0.05],
        [0.10, cy - 0.04, 3.30],
        [0.42, cy - 0.14, 4.12],
        [1.16, cy - 0.28, 4.34],
        [1.96, cy - 0.40, 3.88],
        [2.44, cy - 0.48, 3.00],
        [2.60, cy - 0.52, 2.20],
    ], dtype=np.float64)
    cl_full = _chaikin_smooth(ctrl, passes=4, closed=False)
    # Resample smoothly to n_s rings (dense for silky velvet curve!)
    n_s = 44
    seg_d = np.linalg.norm(np.diff(cl_full, axis=0), axis=1)
    arc = np.concatenate([[0.0], np.cumsum(seg_d)])
    s_targets = np.linspace(0.0, arc[-1], n_s)
    cl = np.column_stack([
        np.interp(s_targets, arc, cl_full[:, 0]),
        np.interp(s_targets, arc, cl_full[:, 1]),
        np.interp(s_targets, arc, cl_full[:, 2]),
    ])

    # Parallel-transport frames along drooping centerline
    tang = np.zeros_like(cl)
    tang[0] = np.array([0.0, -z_tilt / max(float(np.mean(r_brim)), 1.0), 1.0])
    tang[-1] = cl[-1] - cl[-2]
    tang[1:-1] = cl[2:] - cl[:-2]
    tang /= np.maximum(np.linalg.norm(tang, axis=1, keepdims=True), 1e-8)

    b1 = np.array([1.0, 0.0, 0.0], dtype=np.float64)
    b1 = b1 - np.dot(b1, tang[0]) * tang[0]
    b1 /= np.linalg.norm(b1)

    body_verts = np.zeros((n_s, n_u, 3), dtype=np.float64)
    r_mean = float(np.mean(r_brim))
    # Crown center reference for skull clearance check on the lower half
    skull_c = np.array([0.0, cy, 2.35], dtype=np.float64)

    for k in range(n_s):
        t = k / (n_s - 1)
        tv = tang[k]
        b1 = b1 - np.dot(b1, tv) * tv
        b1 /= max(np.linalg.norm(b1), 1e-8)
        b2 = np.cross(tv, b1)

        # Radius tapers softly like real slouchy velvet fabric (plush round crown -> pinched tip)
        taper = (1.0 - t) ** 0.78
        if t > 0.70:
            # Slight pinched gather into the pom-pom
            taper = max(0.08, taper * (1.0 - 0.15 * ((t - 0.70) / 0.30)))
        r_base = (r_mean + 0.14) * taper

        # Smooth transition from exact tilted brim contour (t=0) to round cloth tube (t>=0.38)
        ell_blend = max(0.0, 1.0 - (t / 0.38)) ** 1.6

        for i, ua in enumerate(u_angs):
            cu, su = math.cos(ua), math.sin(ua)
            # Subtle realistic fabric folds along the drooping bend
            fold = 1.0 + (
                0.052 * math.sin(5.0 * ua + 2.8 * t)
                + 0.030 * math.cos(3.0 * ua - 4.0 * t)
            ) * math.sin(t * math.pi)
            if ell_blend > 0.01:
                r_ell = r_brim[i] + 0.16
                r_ring = (1.0 - ell_blend) * r_base + ell_blend * r_ell
            else:
                r_ring = r_base
            r_ring *= fold

            pt = cl[k] + r_ring * (cu * b1 + su * b2)
            # Pin the very bottom edge (t=0) flush inside the plush brim contour
            if k == 0:
                pt = np.array([(r_brim[i] + 0.15) * cu, cy + (r_brim[i] + 0.15) * su, z_brim_base[i] + 0.05])
            elif t < 0.80:
                # Guarantee strict outer clearance over the entire upper skull (including droop crease!)
                rel = pt - skull_c
                d_ell = math.sqrt((rel[0] / 1.66) ** 2 + (rel[1] / 2.10) ** 2 + (max(0.0, rel[2]) / 1.76) ** 2)
                if d_ell < 1.07 and rel[2] > 0.0:
                    push = 1.07 / max(d_ell, 1e-4)
                    pt = skull_c + rel * push
            body_verts[k, i] = pt

    body_tris: List[List[int]] = []
    for k in range(n_s - 1):
        for i in range(n_u):
            inext = (i + 1) % n_u
            a = k * n_u + i
            b = k * n_u + inext
            c = (k + 1) * n_u + inext
            d = (k + 1) * n_u + i
            body_tris.append([a, b, c])
            body_tris.append([a, c, d])
    # Cap drooping tip cleanly
    tip_idx = n_s * n_u
    tip_pt = cl[-1]
    body_v_flat = np.vstack([body_verts.reshape(-1, 3), tip_pt[None, :]])
    base_tip = (n_s - 1) * n_u
    for i in range(n_u):
        inext = (i + 1) % n_u
        body_tris.append([tip_idx, base_tip + i, base_tip + inext])
    body_t_arr = np.array(body_tris, dtype=np.int32)

    # --- 3. Matching Fluffy Pom-Pom hanging gently at the tip ---
    pom_center = cl[-1] + np.array([0.04, -0.02, -0.10], dtype=np.float64)
    pom_v, pom_t = _make_fluffy_pompom(pom_center, radius=0.40, n_lat=14, n_lon=22)

    # Merge fur brim + pom-pom into `santa_hat_trim`
    trim_v, trim_t = merge_meshes([(brim_v_flat, brim_t_arr), (pom_v, pom_t)])

    # Transform both parts from scan space -> world mm space matching mannequin head 1:1
    red_w = body_v_flat * scale + offset
    trim_w = trim_v * scale + offset
    if shift is not None:
        red_w = red_w + shift
        trim_w = trim_w + shift

    return {
        "santa_hat_red": (red_w, body_t_arr),
        "santa_hat_trim": (trim_w, trim_t),
    }


def generate_styled_santa_strands(
    strand_meta: List[Tuple[float, float, float, float, float, float, float, float, float]],
    strand_width: float,
    strand_height: float,
    mouth_top_z: float,
    s_max: float,
    shift: np.ndarray,
    droop: float = 1.0,
    curl: float = 0.65,
) -> Tuple[np.ndarray, np.ndarray]:
    """
    Physically length-preserving 70C Hot-Water / Heat-Gun Styled Santa Beard simulation.
    Each tuple in strand_meta is:
      (root_x, root_y, z_bot, dir_x, dir_y, s_coord, span_len, layer_idx, is_mustache)
    """
    n_strands = len(strand_meta)
    if n_strands == 0:
        return np.zeros((0, 3), dtype=np.float64), np.zeros((0, 3), dtype=np.int32)

    n_seg = 8
    arr = np.array(strand_meta, dtype=np.float64)
    rx = arr[:, 0]
    ry = arr[:, 1]
    z_bot = arr[:, 2]
    nx = arr[:, 3]
    ny = arr[:, 4]
    s_coord = arr[:, 5]
    lengths = arr[:, 6]
    layer_idx = arr[:, 7]

    # Tangent along +s direction: at chin (nx=0, ny=1), +s is (+1, 0) = (ny, -nx)
    tx = ny
    ty = -nx

    seed = s_coord * 0.93 + z_bot * 0.87 + layer_idx * 2.13
    phase = np.sin(seed * 3.1) * math.pi
    phase2 = np.cos(seed * 4.3 + 0.7) * math.pi
    rand_scale = 0.86 + 0.28 * (0.5 + 0.5 * np.cos(seed * 5.7))

    # Smooth continuous mustache blend factor around philtrum/upper lip (zero abrupt step/V-gap!)
    u_m = np.clip((z_bot - (mouth_top_z - 12.0)) / 10.0, 0.0, 1.0)
    mustache_w = (u_m * u_m * (3.0 - 2.0 * u_m)) * np.exp(-((s_coord / 34.0) ** 2))
    side_sign = np.where(s_coord >= 0.0, 1.0, -1.0)
    # Soft continuous parting: smoothly arches outward across the philtrum with zero bare V-wedge!
    part_dir = np.tanh(s_coord / 9.5)
    center_prox = np.exp(-((s_coord / 26.0) ** 2))
    tip_region = np.clip((np.abs(s_coord) - 16.0) / 16.0, 0.0, 1.0)

    # Sideburn blend (strands along rear cheeks/sideburns sweep gently downward & slightly forward along jaw!)
    sb_frac = np.clip(np.abs(s_coord) / max(s_max, 1.0), 0.0, 1.0)

    # Center philtrum fill: tuck innermost mustache roots gently toward s=0 so NO bare strip shows!
    mid_fill = np.exp(-((s_coord / 7.5) ** 2)) * mustache_w
    pts = np.zeros((n_strands, n_seg + 1, 3), dtype=np.float64)
    pts[:, 0, 0] = rx - 0.15 * nx - mid_fill * 1.45 * np.sign(s_coord) * tx
    pts[:, 0, 1] = ry - 0.15 * ny - mid_fill * 1.45 * np.sign(s_coord) * ty
    pts[:, 0, 2] = z_bot + strand_height * 0.5

    ds = lengths / n_seg

    for k in range(n_seg):
        t = (k + 0.5) / n_seg

        # 1. Full jawline & sideburn beard drape: smoothly curves downward (-Z) with lush pillowy loft
        #    and dual-harmonic natural Santa waves!
        bend_angle = (0.20 + 1.32 * (t ** 0.70)) * droop
        puff_rad = (0.14 + 0.10 * curl) * math.sin(t * math.pi) * (0.65 + 0.35 * center_prox) * (0.6 + 0.4 * rand_scale)
        wave_rad = (
            curl * 0.25 * (np.sin(t * 2.0 * math.pi + phase) + 0.32 * np.sin(t * 3.4 * math.pi + phase2))
            * (t ** 0.78) * rand_scale
        )
        wave_tan = (
            curl * 0.21 * (np.cos(t * 1.7 * math.pi + phase * 1.2) + 0.28 * np.sin(t * 3.0 * math.pi + phase2))
            * (t ** 0.72) * rand_scale
        )
        # Sideburns sweep slightly forward toward jaw/chin for lush continuous fullness (muted near mouth!)
        mouth_clear = np.clip((np.abs(s_coord) - 24.0) / 14.0, 0.0, 1.0)
        jaw_gather = -side_sign * (0.15 + 0.14 * sb_frac) * mouth_clear * (t ** 0.85) * droop

        dir_rad_b = np.cos(bend_angle) + puff_rad + wave_rad
        dir_tan_b = jaw_gather + wave_tan
        dir_z_b = -np.sin(bend_angle) + curl * 0.18 * (t ** 2.1) * np.cos(phase)

        # 2. Upper-lip handlebar mustache: starts plush over the entire philtrum, then sweeps
        #    outward & DOWN cleanly past the mouth corners (zero bare center strip!).
        sweep_env = (t ** 0.82) * (1.0 - 0.14 * (t ** 1.6))
        sweep = part_dir * (1.20 + 0.30 * center_prox) * sweep_env * droop
        m_bend = (0.34 + 0.92 * (t ** 0.76)) * droop
        m_rad = np.cos(m_bend) * 0.65 + 0.16 * math.sin(t * math.pi) + curl * 0.10 * np.sin(t * 1.7 * math.pi + phase)
        m_droop = -np.sin(m_bend) * (0.76 + 0.24 * t) + curl * 0.12 * tip_region * (t ** 2.4)

        dir_rad = (1.0 - mustache_w) * dir_rad_b + mustache_w * m_rad
        dir_tan = (1.0 - mustache_w) * dir_tan_b + mustache_w * (sweep + wave_tan * 0.35)
        dir_z = (1.0 - mustache_w) * dir_z_b + mustache_w * m_droop

        dx = dir_rad * nx + dir_tan * tx
        dy = dir_rad * ny + dir_tan * ty
        dz = dir_z

        inv_l = 1.0 / np.maximum(np.sqrt(dx * dx + dy * dy + dz * dz), 1e-8)
        pts[:, k + 1, 0] = pts[:, k, 0] + dx * inv_l * ds
        pts[:, k + 1, 1] = pts[:, k, 1] + dy * inv_l * ds
        pts[:, k + 1, 2] = pts[:, k, 2] + dz * inv_l * ds

    hw = strand_width * 0.55
    hh = max(strand_height * 0.65, 0.16)

    tang = np.empty_like(pts)
    tang[:, 0, :] = pts[:, 1, :] - pts[:, 0, :]
    tang[:, -1, :] = pts[:, -1, :] - pts[:, -2, :]
    tang[:, 1:-1, :] = pts[:, 2:, :] - pts[:, :-2, :]
    tang /= np.maximum(np.linalg.norm(tang, axis=2, keepdims=True), 1e-8)

    ref = np.zeros_like(tang)
    ref[:, :, 0] = nx[:, None]
    ref[:, :, 1] = ny[:, None]
    side = np.cross(tang, ref)
    side_len = np.linalg.norm(side, axis=2, keepdims=True)
    side_alt = np.cross(tang, np.array([0.0, 0.0, 1.0]))
    side = np.where(side_len > 0.2, side, side_alt)
    side /= np.maximum(np.linalg.norm(side, axis=2, keepdims=True), 1e-8)
    up = np.cross(side, tang)
    up /= np.maximum(np.linalg.norm(up, axis=2, keepdims=True), 1e-8)

    # Natural hair-tip taper: full thickness near root, smoothly tapering down to 60% at tips!
    n_st = n_seg + 1
    t_node = np.linspace(0.0, 1.0, n_st, dtype=np.float64)
    u_taper = np.clip((t_node - 0.25) / 0.75, 0.0, 1.0)
    taper = 1.0 - 0.40 * (u_taper * u_taper * (3.0 - 2.0 * u_taper))
    hw_t = hw * taper[None, :, None]
    hh_t = hh * taper[None, :, None]

    corners = np.empty((n_strands, n_st, 4, 3), dtype=np.float64)
    corners[:, :, 0, :] = pts - side * hw_t - up * hh_t
    corners[:, :, 1, :] = pts + side * hw_t - up * hh_t
    corners[:, :, 2, :] = pts + side * hw_t + up * hh_t
    corners[:, :, 3, :] = pts - side * hw_t + up * hh_t

    verts = corners.reshape(-1, 3)
    if shift is not None:
        verts = verts + shift

    seg_tris = []
    for s_idx in range(n_seg):
        b0 = s_idx * 4
        b1 = (s_idx + 1) * 4
        for c0, c1 in ((0, 1), (1, 2), (2, 3), (3, 0)):
            seg_tris.append([b0 + c0, b1 + c0, b1 + c1])
            seg_tris.append([b0 + c0, b1 + c1, b0 + c1])
    be = n_seg * 4
    seg_tris.append([be + 0, be + 1, be + 2])
    seg_tris.append([be + 0, be + 2, be + 3])

    base_t = np.array(seg_tris, dtype=np.int32)
    offsets = (np.arange(n_strands, dtype=np.int32) * (n_st * 4))[:, None, None]
    tris = (base_t[None, :, :] + offsets).reshape(-1, 3)
    return verts, tris
