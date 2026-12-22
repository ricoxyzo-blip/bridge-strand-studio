"""
Anatomical Human Head Mannequin Reference & Physical Heat-Gun / 70C Hot-Water Styled Santa Beard Simulation.
- Mannequin head aligns precisely to the U-shaped full-jawline Santa Beard (chin at y = jaw_depth,
  cheeks hugging +-jaw_width/2, ears positioned right behind the rear sideburn edge at y ~ -10mm!).
- Heat-styled strands preserve the EXACT physical length of every single bridge strand across the
  entire jawline (front chin beard + sweeping upper-lip handlebar mustache + full sideburn beard
  extending all the way back to the ears!).
"""
from __future__ import annotations
import math
import numpy as np
from typing import Tuple, List

from .mesh_utils import merge_meshes, make_cylinder, make_uv_sphere


def _u_dist(u: np.ndarray, target: float) -> np.ndarray:
    """Shortest wrapped angular distance on [-pi, pi]."""
    d = (u - target + math.pi) % (2.0 * math.pi) - math.pi
    return np.abs(d)


def generate_mannequin_head(
    jaw_width: float = 136.0,
    jaw_depth: float = 82.0,
    mouth_bottom_z: float = 40.0,
    mouth_top_z: float = 65.0,
    total_height: float = 86.0,
    shift: np.ndarray | None = None,
) -> Tuple[np.ndarray, np.ndarray]:
    """
    Generate a silky-smooth sculpted anatomical human mannequin bust aligned 1:1 to the
    full-jawline U-shaped Santa Beard:
      - Chin front sits ~3mm inside (0, +jaw_depth)
      - Cheeks / mandible sit ~2.5mm inside (+-jaw_width/2)
      - Ears sit cleanly RIGHT BEHIND the rear sideburn edge (at y ~ -12mm, x ~ +-(jaw_width/2 + 5mm))!
    """
    s = jaw_width / 136.0
    z_mouth = 0.5 * (mouth_bottom_z + mouth_top_z) - 2.0
    # Center of cranium in Y so ears sit right behind y=0 (rear of sideburns!) and front chin reaches ~jaw_depth-3
    cy_head = -12.0 * s
    cz_head = z_mouth + 76.0 * s

    n_u = 104
    n_v = 76
    u = np.linspace(0.0, 2.0 * math.pi, n_u, endpoint=False)
    v = np.linspace(-0.48 * math.pi, 0.49 * math.pi, n_v)
    U, V = np.meshgrid(u, v)

    sin_u = np.sin(U)
    cos_u = np.cos(U)
    cos_v = np.cos(V)
    sin_v = np.sin(V)

    # Head proportions matching the beard's elliptical jaw_width & jaw_depth
    rx = jaw_width * 0.51
    ry_front = jaw_depth + 9.0 * s
    ry_back = 96.0 * s
    rz_top = 104.0 * s
    rz_bot = 112.0 * s

    front_mask = np.clip(cos_u, 0.0, 1.0)
    ry = ry_back + (ry_front - ry_back) * (front_mask ** 1.15)
    rz = np.where(sin_v >= 0, rz_top, rz_bot)

    x = rx * cos_v * sin_u
    y = cy_head + ry * cos_v * cos_u
    z = cz_head + rz * sin_v

    # Sculpt natural jawline taper (narrower at chin tip, full along jaw angles under ears)
    lower = np.clip(-sin_v, 0.0, 1.0)
    jaw_taper = 1.0 - 0.24 * (lower ** 1.35) * (0.45 + 0.55 * front_mask)
    x = x * jaw_taper

    # Slight chin prominence
    ang_f = _u_dist(U, 0.0)
    chin_bump = np.exp(-((ang_f / 0.34) ** 2 + ((V + 0.90) / 0.25) ** 2))
    y = y + 7.5 * s * chin_bump

    # Align front mouth surface strictly 3.0mm INSIDE y = jaw_depth!
    front_col = 0
    mouth_row = int(np.argmin(np.abs(z[:, front_col] - z_mouth)))
    cur_mouth_y = float(y[mouth_row, front_col])
    target_mouth_y = jaw_depth - 3.5
    dy_align = target_mouth_y - cur_mouth_y
    y = y + dy_align

    # 1. Nose bridge & tip (cleanly above mustache top!)
    z_nose_tip = max(total_height + 4.5, z_mouth + 33.0 * s)
    z_nose_bridge = z_nose_tip + 28.0 * s
    nose_t = np.clip((z - (z_nose_tip - 5.0 * s)) / (35.0 * s), 0.0, 1.0)
    nose_profile = np.sin(nose_t * math.pi) ** 0.75 * (1.0 - 0.35 * nose_t)
    nose_z_mask = ((z >= z_nose_tip - 6.0 * s) & (z <= z_nose_bridge + 6.0 * s)).astype(np.float64)
    nose_width = 0.14 + 0.06 * (1.0 - nose_t)
    nose_bump = 16.5 * s * nose_profile * nose_z_mask * np.exp(-((ang_f / nose_width) ** 2))
    nose_tip_bump = 5.5 * s * np.exp(-((ang_f / 0.15) ** 2 + ((z - z_nose_tip) / (6.5 * s)) ** 2))
    y = y + nose_bump + nose_tip_bump

    # 2. Eye sockets, subtle eyeballs & brow ridge
    z_eye = z_nose_bridge - 2.0 * s
    eye_l = np.exp(-(((_u_dist(U, -0.44)) / 0.22) ** 2 + ((z - z_eye) / (10.5 * s)) ** 2))
    eye_r = np.exp(-(((_u_dist(U, +0.44)) / 0.22) ** 2 + ((z - z_eye) / (10.5 * s)) ** 2))
    y = y - 6.5 * s * (eye_l + eye_r)

    eyeball_l = np.exp(-(((_u_dist(U, -0.44)) / 0.10) ** 2 + ((z - z_eye) / (5.2 * s)) ** 2))
    eyeball_r = np.exp(-(((_u_dist(U, +0.44)) / 0.10) ** 2 + ((z - z_eye) / (5.2 * s)) ** 2))
    y = y + 3.8 * s * (eyeball_l + eyeball_r)

    z_brow = z_eye + 13.0 * s
    brow = np.exp(-((ang_f / 0.72) ** 2 + ((z - z_brow) / (7.0 * s)) ** 2))
    y = y + 4.2 * s * brow

    # 3. Cheekbones
    z_cheek = z_eye - 18.0 * s
    cheek_l = np.exp(-(((_u_dist(U, -0.78)) / 0.30) ** 2 + ((z - z_cheek) / (15.0 * s)) ** 2))
    cheek_r = np.exp(-(((_u_dist(U, +0.78)) / 0.30) ** 2 + ((z - z_cheek) / (15.0 * s)) ** 2))
    y = y + 4.0 * s * (cheek_l + cheek_r)

    # 4. Upper & lower lips aligned right behind mouth cutout
    lip_upper = np.exp(-((ang_f / 0.28) ** 2 + ((z - (z_mouth + 4.5 * s)) / (3.8 * s)) ** 2))
    lip_lower = np.exp(-((ang_f / 0.24) ** 2 + ((z - (z_mouth - 4.5 * s)) / (4.2 * s)) ** 2))
    lip_seam = np.exp(-((ang_f / 0.26) ** 2 + ((z - z_mouth) / (1.8 * s)) ** 2))
    y = y + 4.8 * s * (lip_upper + lip_lower) - 3.0 * s * lip_seam

    # Keep chin bottom neat near Z=3mm
    z_min_front = 3.0
    z = np.where((cos_u > 0.2) & (z < z_min_front), z_min_front + (z - z_min_front) * 0.15, z)

    head_verts = np.stack([x, y, z], axis=-1).reshape(-1, 3)
    tris: List[List[int]] = []
    for iv in range(n_v - 1):
        for iu in range(n_u):
            iu_next = (iu + 1) % n_u
            a = iv * n_u + iu
            b = iv * n_u + iu_next
            c = (iv + 1) * n_u + iu_next
            d = (iv + 1) * n_u + iu
            tris.append([a, c, b])
            tris.append([a, d, c])

    top_center = head_verts[-n_u:].mean(axis=0)
    bot_center = head_verts[:n_u].mean(axis=0)
    top_idx = len(head_verts)
    bot_idx = len(head_verts) + 1
    head_verts = np.vstack([head_verts, top_center, bot_center])
    for iu in range(n_u):
        iu_next = (iu + 1) % n_u
        tris.append([(n_v - 1) * n_u + iu, top_idx, (n_v - 1) * n_u + iu_next])
        tris.append([iu, iu_next, bot_idx])

    parts = [(head_verts, np.array(tris, dtype=np.int32))]

    # 5. Smooth Neck Bust
    neck_y = cy_head - 8.0 * s + dy_align
    neck_h = 74.0 * s
    nv, nt = make_cylinder(radius=43.0 * s, height=neck_h, sections=56)
    nv = nv + np.array([0.0, neck_y, 26.0 * s - neck_h * 0.5])
    parts.append((nv, nt))

    # 6. Smooth Ears positioned right behind y=0 (rear sideburn edge!)
    ear_z = z_eye - 16.0 * s
    ear_y = -11.0 * s
    base_ear_v, base_ear_t = make_uv_sphere(radius=1.0, lat_segs=18, lon_segs=28)
    for sign in (-1.0, 1.0):
        ev = base_ear_v.copy()
        ev[:, 0] = ev[:, 0] * (8.5 * s) + sign * (rx + 1.5 * s)
        ev[:, 1] = ev[:, 1] * (14.0 * s) + ear_y
        ev[:, 2] = ev[:, 2] * (24.0 * s) + ear_z
        parts.append((ev, base_ear_t.copy()))

    all_v, all_t = merge_meshes(parts)
    if shift is not None:
        all_v = all_v + shift
    return all_v, all_t


def generate_earloop_straps_preview(
    eyelet_anchor_r: Tuple[float, float, float],
    jaw_width: float = 136.0,
    total_height: float = 84.0,
    mouth_bottom_z: float = 39.0,
    mouth_top_z: float = 64.0,
    shift: np.ndarray | None = None,
) -> Tuple[np.ndarray, np.ndarray]:
    """
    Generate visual preview elastic ear-loop cords (like a comfortable mask ear-loop!)
    connecting the left & right top-rear sideburn eyelets cleanly up and around the back of both ears!
    Visual reference ONLY (never exported in printable STL/3MF).
    """
    s = jaw_width / 136.0
    z_mouth = 0.5 * (mouth_bottom_z + mouth_top_z) - 2.0
    z_nose_tip = max(total_height + 4.5, z_mouth + 33.0 * s)
    z_eye = z_nose_tip + 26.0 * s
    ear_z = z_eye - 16.0 * s
    ear_y = -11.0 * s
    ear_x = jaw_width * 0.51 + 1.5 * s
    ax, ay, az = eyelet_anchor_r

    parts = []
    for sign in (-1.0, 1.0):
        # Smooth closed 3D elastic loop: starts at eyelet -> goes up in front of ear -> hooks over top of ear
        # -> wraps smoothly behind ear -> comes under earlobe -> back to eyelet!
        ctrl = np.array([
            [sign * ax, ay, az],
            [sign * (ear_x + 2.5 * s), ear_y + 12.0 * s, ear_z + 14.0 * s],
            [sign * (ear_x + 1.0 * s), ear_y - 2.0 * s, ear_z + 27.0 * s],
            [sign * (ear_x - 3.5 * s), ear_y - 16.5 * s, ear_z + 12.0 * s],
            [sign * (ear_x - 3.5 * s), ear_y - 16.0 * s, ear_z - 14.0 * s],
            [sign * (ear_x + 0.5 * s), ear_y - 4.0 * s, ear_z - 25.0 * s],
            [sign * (ax + 1.0 * s), ay - 2.0 * s, az - 4.0 * s],
            [sign * ax, ay, az],
        ], dtype=np.float64)

        # Chaikin corner-cutting subdivision (3 passes) for silky-smooth elastic loop curve!
        pts = ctrl
        for _ in range(3):
            new_pts = [pts[0]]
            for i in range(len(pts) - 1):
                p0, p1 = pts[i], pts[i + 1]
                new_pts.append(0.75 * p0 + 0.25 * p1)
                new_pts.append(0.25 * p0 + 0.75 * p1)
            new_pts.append(pts[-1])
            pts = np.array(new_pts, dtype=np.float64)

        # Sweep a 1.6mm radius round elastic cord along pts
        r_cord = 1.4
        n_ring = 8
        n_pts = len(pts)
        tang = np.zeros_like(pts)
        tang[0] = pts[1] - pts[0]
        tang[-1] = pts[-1] - pts[-2]
        tang[1:-1] = pts[2:] - pts[:-2]
        tang /= np.maximum(np.linalg.norm(tang, axis=1, keepdims=True), 1e-8)

        # Build smooth tubular ring vertices
        ring_v = []
        angles = np.linspace(0, 2 * math.pi, n_ring, endpoint=False)
        for i in range(n_pts):
            t_v = tang[i]
            ref = np.array([1.0, 0.0, 0.0]) if abs(t_v[0]) < 0.8 else np.array([0.0, 1.0, 0.0])
            b1 = np.cross(t_v, ref)
            b1 /= max(np.linalg.norm(b1), 1e-8)
            b2 = np.cross(t_v, b1)
            for ang in angles:
                ring_v.append(pts[i] + r_cord * (math.cos(ang) * b1 + math.sin(ang) * b2))
        ring_v = np.array(ring_v, dtype=np.float64)

        tris = []
        for i in range(n_pts - 1):
            for j in range(n_ring):
                jn = (j + 1) % n_ring
                a = i * n_ring + j
                b = i * n_ring + jn
                c = (i + 1) * n_ring + jn
                d = (i + 1) * n_ring + j
                tris.append([a, b, c])
                tris.append([a, c, d])
        parts.append((ring_v, np.array(tris, dtype=np.int32)))

    all_v, all_t = merge_meshes(parts)
    if shift is not None:
        all_v = all_v + shift
    return all_v, all_t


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

    # Smooth continuous mustache blend factor around philtrum/upper lip (zero abrupt step/shelf!)
    # Covers BOTH upper philtrum AND sloped upper sides of the mouth arch so mustache sweeps cleanly around mouth!
    u_m = np.clip((z_bot - (mouth_top_z - 15.0)) / 13.0, 0.0, 1.0)
    mustache_w = (u_m * u_m * (3.0 - 2.0 * u_m)) * np.exp(-((s_coord / 35.0) ** 2))
    side_sign = np.where(s_coord >= 0.0, 1.0, -1.0)
    # Silky center-parting vector: crisp left/right divide right at philtrum without harsh kinks
    part_dir = side_sign * (0.35 + 0.65 * np.tanh(np.abs(s_coord) / 5.5))
    center_prox = np.exp(-((s_coord / 26.0) ** 2))

    # Sideburn blend (strands along rear cheeks/sideburns sweep gently downward & slightly forward along jaw!)
    sb_frac = np.clip(np.abs(s_coord) / max(s_max, 1.0), 0.0, 1.0)

    pts = np.zeros((n_strands, n_seg + 1, 3), dtype=np.float64)
    pts[:, 0, 0] = rx - 0.35 * nx
    pts[:, 0, 1] = ry - 0.35 * ny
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

        # 2. Upper-lip handlebar mustache: graceful smooth 八字 center part sweeping cleanly PAST mouth corners,
        #    arching gently outward & curling lightly at the tapered tips!
        sweep_env = (1.0 - 0.32 * (t ** 1.3)) * (0.88 + 0.24 * math.sin(t * math.pi))
        sweep = part_dir * (0.95 + 0.70 * center_prox) * sweep_env * droop
        m_bend = (0.12 + 0.94 * (t ** 0.88)) * droop
        m_rad = np.cos(m_bend) * 0.72 + 0.10 * math.sin(t * math.pi) + curl * 0.14 * np.sin(t * 1.8 * math.pi + phase)
        m_droop = -np.sin(m_bend) * (0.58 + 0.42 * t) + curl * 0.22 * (t ** 2.2)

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
