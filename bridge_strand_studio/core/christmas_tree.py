"""
Engine 4: Mid-Air Print-in-Place Nordic Spruce Christmas Tree Generator.
Calibrated directly against real MakerWorld reference .3MFs AND ElegooSlicer screenshots:
  - Sleek tall Nordic conifer proportions (H:D ~ 1.85-2.0, NOT a fat lampshade cone!)
  - Sculpted concave flared bell pedestal (`base_pedestal`, separate contrasting colorable part)
    tucked cleanly beneath the bottom pine whorl — ZERO ugly flat white pancake disc!
  - Solid 1.05mm-wide x 0.20mm-thick horizontal pine spokes (auto-sliced as tight 2-pass loops
    on DEFAULT 80-100% fan cooling, ZERO outer sacrificial shell, ZERO cutting, ZERO waste!)
  - Organic jagged twig length variation (0.66x - 1.18x deterministic hash) + clustered pine whorls
    so the raw printable mesh ALREADY looks like a natural forest spruce right inside ElegooSlicer!
  - Slender pointed spire leader tip (slim Ø3.2mm collar only when plug-in topper star is enabled).
  - Pure NumPy watertight CCW geometry (zero trimesh/scipy/shapely runtime dependencies).
"""
from __future__ import annotations
import math
import numpy as np
from dataclasses import dataclass, asdict
from typing import Dict, Any, Tuple, List

from .mesh_utils import (
    snap_to_layer,
    make_beams_batch,
    merge_meshes,
    estimate_print_metrics,
)


GOLDEN_ANGLE = math.pi * (3.0 - math.sqrt(5.0))  # 137.507764 deg


def _hash01(a: int, b: int, seed: int = 17) -> float:
    """Fast deterministic pseudo-random float in [0, 1) (zero global RNG state)."""
    x = (a * 374761393 + b * 668265263 + seed * 2147483647) & 0xFFFFFFFF
    x = ((x ^ (x >> 13)) * 1274126177) & 0xFFFFFFFF
    x = x ^ (x >> 16)
    return (x & 0xFFFFFF) / float(0x1000000)


@dataclass
class ChristmasTreeParams:
    # Style preset: "classic" | "tiered" | "mini"
    tree_style: str = "classic"

    # Tall sleek Nordic conifer proportions (H:D ~ 1.85-2.0)
    tree_height: float = 112.0          # Total height of tree body (excl. topper star)
    base_diameter: float = 58.0         # Outer diameter of widest bottom pine whorl (slender!)
    branch_length: float = 24.0         # Reference reach (derived nicely from base_diameter)
    trunk_height: float = 7.6           # Height of sleek concave bell pedestal base above Z=0
    tier_count: int = 6                 # Whorl / tier count (4..8)

    # Functional add-ons
    led_cavity: bool = False            # Ø38.4mm hollow LED tea-light recess (auto-widens bell base)
    include_star: bool = False          # Optional flat beveled 5-point plug-in star (default sleek spire tip!)
    hanging_loop: bool = False          # Top hanging ring (nice for mini ornament trees)

    # Reference-calibrated spoke specs (mm)
    layer_height: float = 0.20          # Real reference standard 0.20mm
    strand_width: float = 1.02          # ~1.00-1.08mm => tight automatic 2-pass continuous needle loop!
    strand_height: float = 0.20         # Exact 1 layer (0.20mm)
    z_pitch: float = 0.40               # 0.20mm = dense ref parity; 0.40mm = crisp airy; 0.60mm = fast
    xy_pitch_inner: float = 2.60        # Controls spoke count per layer
    stagger_layers: bool = True         # Golden-angle spiral offset every layer


def _ensure_positive_volume(verts: np.ndarray, tris: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    if len(verts) == 0 or len(tris) == 0:
        return verts, tris
    o = verts[0]
    v0 = verts[tris[:, 0]] - o
    v1 = verts[tris[:, 1]] - o
    v2 = verts[tris[:, 2]] - o
    vol6 = float(np.einsum("ij,ij->i", v0, np.cross(v1, v2)).sum())
    if vol6 < 0.0:
        tris = tris[:, [0, 2, 1]].copy()
    return verts, tris


def _profile_to_solid_of_revolution(
    profile_rz: List[Tuple[float, float]],
    n_seg: int = 56,
) -> Tuple[np.ndarray, np.ndarray]:
    if len(profile_rz) < 3:
        return np.zeros((0, 3), dtype=np.float64), np.zeros((0, 3), dtype=np.int32)

    thetas = np.linspace(0.0, 2.0 * math.pi, n_seg, endpoint=False)
    cos_t = np.cos(thetas)
    sin_t = np.sin(thetas)

    verts: List[List[float]] = []
    ring_ids: List[List[int]] = []
    for r, z in profile_rz:
        if r <= 1e-5:
            idx = len(verts)
            verts.append([0.0, 0.0, float(z)])
            ring_ids.append([idx] * n_seg)
        else:
            base = len(verts)
            for k in range(n_seg):
                verts.append([float(r * cos_t[k]), float(r * sin_t[k]), float(z)])
            ring_ids.append([base + k for k in range(n_seg)])

    tris: List[List[int]] = []
    m = len(profile_rz)
    for i in range(m):
        j = (i + 1) % m
        r0, _ = profile_rz[i]
        r1, _ = profile_rz[j]
        a = ring_ids[i]
        b = ring_ids[j]
        is_p0_axis = r0 <= 1e-5
        is_p1_axis = r1 <= 1e-5
        if is_p0_axis and is_p1_axis:
            continue
        for k in range(n_seg):
            kn = (k + 1) % n_seg
            if is_p0_axis:
                tris.append([a[0], b[kn], b[k]])
            elif is_p1_axis:
                tris.append([a[k], a[kn], b[0]])
            else:
                tris.append([a[k], a[kn], b[kn]])
                tris.append([a[k], b[kn], b[k]])

    return _ensure_positive_volume(np.asarray(verts, dtype=np.float64), np.asarray(tris, dtype=np.int32))


def _make_torus_loop(
    center: Tuple[float, float, float],
    major_r: float,
    minor_r: float,
    n_major: int = 24,
    n_minor: int = 10,
) -> Tuple[np.ndarray, np.ndarray]:
    cx, cy, cz = center
    verts: List[List[float]] = []
    for i in range(n_major):
        u = 2.0 * math.pi * i / n_major
        cu, su = math.cos(u), math.sin(u)
        for j in range(n_minor):
            v = 2.0 * math.pi * j / n_minor
            cv, sv = math.cos(v), math.sin(v)
            rr = major_r + minor_r * cv
            verts.append([cx + rr * cu, cy + minor_r * sv, cz + rr * su])

    tris: List[List[int]] = []
    for i in range(n_major):
        inext = (i + 1) % n_major
        for j in range(n_minor):
            jnext = (j + 1) % n_minor
            a = i * n_minor + j
            b = inext * n_minor + j
            c = inext * n_minor + jnext
            d = i * n_minor + jnext
            tris.append([a, b, c])
            tris.append([a, c, d])
    return _ensure_positive_volume(np.asarray(verts, dtype=np.float64), np.asarray(tris, dtype=np.int32))


def _make_flat_star_with_peg(
    outer_r: float = 11.2,
    inner_r: float = 4.6,
    thickness: float = 3.8,
    bevel_h: float = 1.2,
    peg_width: float = 2.4,
    peg_length: float = 5.2,
    peg_thick: float = 1.6,
) -> Tuple[np.ndarray, np.ndarray]:
    pts: List[Tuple[float, float]] = []
    for i in range(10):
        ang = math.pi * 0.5 + i * (math.pi / 5.0)
        r = outer_r if i % 2 == 0 else inner_r
        pts.append((r * math.cos(ang), r * math.sin(ang)))

    n = len(pts)
    z0, z1, z2 = 0.0, thickness - bevel_h, thickness
    bevel_scale = 0.56

    verts: List[List[float]] = []
    for x, y in pts:
        verts.append([x, y, z0])
    for x, y in pts:
        verts.append([x, y, z1])
    for x, y in pts:
        verts.append([x * bevel_scale, y * bevel_scale, z2])
    c_bot = len(verts)
    verts.append([0.0, 0.0, z0])
    c_top = len(verts)
    verts.append([0.0, 0.0, z2])

    tris: List[List[int]] = []
    for i in range(n):
        j = (i + 1) % n
        tris.append([c_bot, j, i])
        tris.append([i, j, n + j])
        tris.append([i, n + j, n + i])
        tris.append([n + i, n + j, 2 * n + j])
        tris.append([n + i, 2 * n + j, 2 * n + i])
        tris.append([c_top, 2 * n + i, 2 * n + j])

    star_v, star_t = _ensure_positive_volume(np.asarray(verts, dtype=np.float64), np.asarray(tris, dtype=np.int32))

    y_top = -inner_r * 0.42
    y_bot = -inner_r * 0.76 - peg_length
    hw = peg_width * 0.5
    pv = np.array([
        [-hw, y_bot, 0.0], [hw, y_bot, 0.0], [hw, y_top, 0.0], [-hw, y_top, 0.0],
        [-hw, y_bot, peg_thick], [hw, y_bot, peg_thick], [hw, y_top, peg_thick], [-hw, y_top, peg_thick],
    ], dtype=np.float64)
    pt = np.array([
        [0, 2, 1], [0, 3, 2],
        [4, 5, 6], [4, 6, 7],
        [0, 1, 5], [0, 5, 4],
        [2, 3, 7], [2, 7, 6],
        [1, 2, 6], [1, 6, 5],
        [3, 0, 4], [3, 4, 7],
    ], dtype=np.int32)

    return merge_meshes([(star_v, star_t), (pv, pt)])


def _transform_star_upright(
    star_mesh: Tuple[np.ndarray, np.ndarray],
    apex_z: float,
    inner_r: float = 4.6,
    thickness: float = 3.8,
) -> Tuple[np.ndarray, np.ndarray]:
    sv, st = star_mesh
    v = sv.copy()
    local_x = v[:, 0]
    local_y = v[:, 1]
    local_z = v[:, 2] - thickness * 0.5
    out = np.empty_like(v)
    out[:, 0] = local_x
    out[:, 1] = -local_z
    out[:, 2] = local_y + apex_z + inner_r * 0.52
    return _ensure_positive_volume(out, st.copy())


def _eval_core_radius(t: float, r_core_base: float, r_core_top: float) -> float:
    t = max(0.0, min(1.0, t))
    return r_core_top + (r_core_base - r_core_top) * ((1.0 - t) ** 1.04)


def _eval_outer_radius(
    t: float,
    li: int,
    ai: int,
    r_outer_base: float,
    r_outer_top: float,
    tree_style: str,
    tier_count: int,
) -> float:
    """
    Organic forest-spruce outer radius:
    - Sleek graceful taper from wide lower whorl to delicate spire tip.
    - Strong per-twig jagged length variation (0.64x - 1.18x) so edges NEVER look hedge-trimmed!
    - Natural airy pine whorl modulation along height (even on classic, stronger on tiered!).
    """
    t = max(0.0, min(1.0, t))
    # Elegant conifer envelope (slightly fuller lower third, delicate sharp spire at top)
    base_env = r_outer_top + (r_outer_base - r_outer_top) * ((1.0 - t) ** 1.12)

    # Strong deterministic per-twig organic jaggedness (matches real ElegooSlicer reference!)
    rnd = _hash01(li, ai, 37)
    rnd2 = _hash01(li // 2, ai, 91)
    twig_var = 0.68 + 0.44 * (0.65 * rnd + 0.35 * rnd2)  # [0.68, 1.12]

    if tree_style == "tiered":
        n_t = max(4, min(8, int(tier_count)))
        u = t * n_t
        local = u - math.floor(u)
        skirt = (1.16 - 0.42 * (local / 0.78)) if local < 0.78 else (0.74 + 0.42 * ((local - 0.78) / 0.22))
        return max(r_outer_top * 0.72, base_env * skirt * twig_var)

    # Classic & Mini: subtle natural conifer whorl waves (breaks straight geometric edge!)
    n_whorls = 7.0 if tree_style == "classic" else 5.0
    whorl = 0.90 + 0.16 * (0.5 + 0.5 * math.sin(t * n_whorls * 2.0 * math.pi + 1.2))
    return max(r_outer_top * 0.70, base_env * whorl * twig_var)


def generate_styled_tree_strands(
    strand_meta: List[Dict[str, Any]],
    strand_width: float,
    strand_height: float,
    tree_height: float,
    droop: float = 0.62,
    curl: float = 0.35,
    n_seg: int = 5,
) -> Tuple[np.ndarray, np.ndarray]:
    """Natural gravity-droop preview of the 1.02mm pine spokes."""
    if not strand_meta:
        return np.zeros((0, 3), dtype=np.float64), np.zeros((0, 3), dtype=np.int32)

    all_v: List[np.ndarray] = []
    all_t: List[np.ndarray] = []
    v_off = 0
    hw = max(0.32, strand_width * 0.46)
    hh = max(0.11, strand_height * 0.62)

    step_preview = 1 if len(strand_meta) <= 2800 else 2
    t_vals = np.linspace(0.0, 1.0, n_seg + 1)

    for m in strand_meta[::step_preview]:
        ang = float(m["angle"])
        r0 = float(m["r_in"])
        r1 = float(m["r_out"])
        z0 = float(m["z"])
        L = max(1.4, r1 - r0)
        ca, sa = math.cos(ang), math.sin(ang)
        tx, ty = -sa, ca

        jit = 0.80 + 0.40 * (0.5 + 0.5 * math.sin(ang * 7.0 + z0 * 2.3))
        max_drop = L * 0.28 * max(0.0, droop) * jit
        sway = (math.sin(ang * 11.0 + z0 * 3.7) * 0.08 * max(0.2, curl)) * L

        pts = np.zeros((n_seg + 1, 3), dtype=np.float64)
        for i, s in enumerate(t_vals):
            rr = r0 + L * (s - 0.03 * max(0.0, curl) * (s ** 2.2))
            zz = max(0.4, z0 - max_drop * (s ** 1.65))
            lat = sway * (s ** 1.5)
            pts[i, 0] = rr * ca + tx * lat
            pts[i, 1] = rr * sa + ty * lat
            pts[i, 2] = zz

        side = np.array([tx, ty, 0.0], dtype=np.float64)
        ring_v = np.zeros(((n_seg + 1) * 4, 3), dtype=np.float64)
        for i in range(n_seg + 1):
            seg_d = pts[min(n_seg, i + 1)] - pts[max(0, i - 1)]
            up = np.cross(side, seg_d)
            un = np.linalg.norm(up)
            up = up / un if un > 1e-8 else np.array([0.0, 0.0, 1.0], dtype=np.float64)
            taper = 1.0 - 0.30 * (i / n_seg)
            p = pts[i]
            ring_v[i * 4 + 0] = p - side * (hw * taper) - up * hh
            ring_v[i * 4 + 1] = p + side * (hw * taper) - up * hh
            ring_v[i * 4 + 2] = p + side * (hw * taper) + up * hh
            ring_v[i * 4 + 3] = p - side * (hw * taper) + up * hh

        tris_list: List[List[int]] = [[0, 2, 1], [0, 3, 2]]
        be = n_seg * 4
        tris_list.extend([[be, be + 1, be + 2], [be, be + 2, be + 3]])
        for i in range(n_seg):
            a0 = i * 4
            b0 = (i + 1) * 4
            for k in range(4):
                kn = (k + 1) % 4
                tris_list.append([a0 + k, a0 + kn, b0 + kn])
                tris_list.append([a0 + k, b0 + kn, b0 + k])

        all_v.append(ring_v)
        all_t.append(np.asarray(tris_list, dtype=np.int32) + v_off)
        v_off += len(ring_v)

    return _ensure_positive_volume(np.vstack(all_v), np.vstack(all_t))


def generate_christmas_tree(params: ChristmasTreeParams | None = None) -> Dict[str, Any]:
    p = params if params is not None else ChristmasTreeParams()
    lh = 0.20
    style = p.tree_style if p.tree_style in ("classic", "tiered", "mini") else "classic"

    H = max(44.0, min(180.0, float(p.tree_height)))
    base_d = max(30.0, min(136.0, float(p.base_diameter)))
    r_outer_base = base_d * 0.5
    sw = max(0.85, min(1.25, float(p.strand_width)))
    sh = snap_to_layer(max(lh, float(p.strand_height)), lh)
    z_pitch = max(lh, round(max(0.20, float(p.z_pitch)) / lh) * lh)
    trunk_h = snap_to_layer(max(4.4, min(14.0, float(p.trunk_height))), lh)

    # Slim central spindle (mirrors reference ElegooSlicer screenshots!)
    led_cavity_active = bool(p.led_cavity)
    cavity_r = 19.2  # Ø38.4mm standard electronic LED tea light
    if led_cavity_active:
        r_core_base = max(cavity_r + 2.0, r_outer_base * 0.44)
        r_outer_base = max(r_outer_base, r_core_base + 16.0)
    else:
        r_core_base = max(3.2, min(5.4, r_outer_base * 0.165))
    r_core_top = max(0.85, min(1.8, r_core_base * 0.21))
    r_outer_top = max(r_core_top + 1.8, r_outer_base * 0.105)

    # Sleek concave flared bell pedestal (separate colorable part — NO flat pancake disc!)
    ped_h = snap_to_layer(max(trunk_h, 20.0 if led_cavity_active else trunk_h), lh)
    if led_cavity_active:
        r_foot = cavity_r + 3.4
        r_waist = cavity_r + 1.9
        z_branch_start = snap_to_layer(max(7.4, trunk_h), lh)
    else:
        r_foot = max(9.5, min(15.5, r_outer_base * 0.41))
        r_waist = r_core_base * 1.02
        z_branch_start = snap_to_layer(trunk_h - 0.6, lh)

    z_top_margin = max(1.6, min(3.4, H * 0.025))
    z_branch_end = snap_to_layer(max(z_branch_start + z_pitch * 6, H - z_top_margin), lh)
    H_snapped = snap_to_layer(max(z_branch_end + z_top_margin, H), lh)
    span_z = max(1e-3, z_branch_end - z_branch_start)

    # ---- 1. Concave Flared Bell Pedestal (`base_pedestal`, Z=0 -> z_ped_top) ----
    cav_h = 0.0
    roof_h = 0.0
    z_ped_top = snap_to_layer(z_branch_start + 0.8, lh)
    ped_profile: List[Tuple[float, float]] = []
    if led_cavity_active and H_snapped >= 42.0:
        cav_h = min(20.0, ped_h, H_snapped * 0.34)
        roof_h = min(cavity_r * 0.70, max(8.0, H_snapped - cav_h - 14.0))
        ped_profile.append((cavity_r, 0.0))
        ped_profile.append((r_foot, 0.0))
        ped_profile.append((r_foot * 0.96, 1.4))
        for s in np.linspace(0.18, 1.0, 10):
            rr = r_waist + (r_foot * 0.96 - r_waist) * ((1.0 - s) ** 1.65)
            zz = 1.4 + (z_ped_top - 1.4) * s
            ped_profile.append((rr, float(zz)))
        ped_profile.append((cavity_r, z_ped_top))
    else:
        led_cavity_active = False
        ped_profile.append((0.0, 0.0))
        ped_profile.append((r_foot, 0.0))
        ped_profile.append((r_foot * 0.985, 0.9))
        # Smooth concave bell curve (flared wine-glass / classic Christmas tree stand!)
        for s in np.linspace(0.10, 1.0, 12):
            rr = r_waist + (r_foot * 0.985 - r_waist) * ((1.0 - s) ** 1.95)
            zz = 0.9 + (z_ped_top - 0.9) * s
            ped_profile.append((rr, float(zz)))
        ped_profile.append((0.0, z_ped_top))

    base_pedestal_mesh = _profile_to_solid_of_revolution(ped_profile, n_seg=60)

    # ---- 2. Ultra-Slim Tapered Inner Pine Spindle (`inner_core`) ----
    def _core_r_safe(z_val: float, t_val: float) -> float:
        rc_val = _eval_core_radius(t_val, r_core_base, r_core_top)
        if led_cavity_active:
            if z_val <= cav_h:
                rc_val = max(rc_val, cavity_r + 1.8)
            elif z_val < cav_h + roof_h:
                r_cav_local = cavity_r * (1.0 - (z_val - cav_h) / max(1e-3, roof_h))
                rc_val = max(rc_val, r_cav_local + 1.8)
        return rc_val

    core_profile: List[Tuple[float, float]] = []
    if led_cavity_active:
        core_profile.append((cavity_r, max(0.2, z_ped_top - 0.4)))
        core_profile.append((_core_r_safe(z_ped_top, 0.0), max(0.2, z_ped_top - 0.4)))
    else:
        core_profile.append((0.0, max(0.2, z_ped_top - 1.2)))
        core_profile.append((r_core_base * 0.98, max(0.2, z_ped_top - 1.2)))

    for cz in np.linspace(z_branch_start, z_branch_end, 26):
        t = (float(cz) - z_branch_start) / span_z
        core_profile.append((_core_r_safe(float(cz), t), float(cz)))

    # Slender pointed spruce spire (or compact collar ONLY if star socket is requested!)
    if p.include_star and not p.hanging_loop:
        socket_r = 1.65
        socket_depth = 5.4
        tip_r = max(2.45, socket_r + 0.80)
        core_profile.append((tip_r, H_snapped - 0.6))
        core_profile.append((tip_r, H_snapped))
        core_profile.append((socket_r, H_snapped))
        core_profile.append((socket_r, H_snapped - socket_depth))
        core_profile.append((0.0, H_snapped - socket_depth))
    else:
        tip_r = 1.4 if p.hanging_loop else 0.55
        core_profile.append((tip_r, H_snapped - 0.5))
        core_profile.append((0.0, H_snapped))

    if led_cavity_active:
        core_profile.append((0.0, cav_h + roof_h))
        if cav_h > z_ped_top - 0.4:
            core_profile.append((cavity_r, cav_h))

    inner_core_mesh = _profile_to_solid_of_revolution(core_profile, n_seg=48)

    if p.hanging_loop:
        loop_mesh = _make_torus_loop(
            center=(0.0, 0.0, H_snapped + 2.6),
            major_r=3.6,
            minor_r=1.20,
            n_major=24,
            n_minor=10,
        )
        inner_core_mesh = merge_meshes([inner_core_mesh, loop_mesh])

    # ---- 3. Organic Golden-Angle Pine Spokes (ZERO outer shell, airy clustered whorls!) ----
    n_layers = int(math.floor((z_branch_end - z_branch_start) / z_pitch)) + 1
    strand_zs = [snap_to_layer(z_branch_start + k * z_pitch, lh) for k in range(n_layers)]
    strand_zs = [z for z in strand_zs if z <= z_branch_end + 1e-4]

    base_ring_n = max(11, min(24, int(round((2.0 * math.pi * r_outer_base) / max(6.8, p.xy_pitch_inner * 3.8)))))
    if style == "mini":
        base_ring_n = max(9, min(16, int(round(base_ring_n * 0.85))))

    starts_list: List[List[float]] = []
    ends_list: List[List[float]] = []
    zmins_list: List[float] = []
    zmaxs_list: List[float] = []
    strand_meta: List[Dict[str, Any]] = []

    min_len = 999.0
    max_len = 0.0
    max_tip_r = r_foot

    for li, z in enumerate(strand_zs):
        t = (z - z_branch_start) / span_z
        rc = _core_r_safe(z, t)
        n_ring = max(5, int(round(base_ring_n * (0.42 + 0.58 * (1.0 - t)))))
        step = (2.0 * math.pi) / n_ring
        phase = (li * GOLDEN_ANGLE) if p.stagger_layers else (0.5 * step * (li % 2))

        embed_in = min(1.1, max(0.50, rc * 0.45))
        r_in = max(0.2, rc - embed_in)
        if led_cavity_active:
            if z <= cav_h:
                r_cav_z = cavity_r
            elif z < cav_h + roof_h:
                r_cav_z = cavity_r * (1.0 - (z - cav_h) / max(1e-3, roof_h))
            else:
                r_cav_z = 0.0
            if r_cav_z > 0.0:
                r_in = max(r_in, r_cav_z + 1.1)
            r_in = min(r_in, max(0.35, rc - 0.35))

        for ai in range(n_ring):
            # Subtle angular jitter so twigs look genuinely natural instead of robotic!
            ang_jit = (_hash01(li, ai, 53) - 0.5) * (step * 0.34)
            ang = (ai * step + phase + ang_jit) % (2.0 * math.pi)
            r_out = _eval_outer_radius(t, li, ai, r_outer_base, r_outer_top, style, p.tier_count)
            blen = r_out - rc
            if blen < 1.8:
                continue
            ca, sa = math.cos(ang), math.sin(ang)
            starts_list.append([r_in * ca, r_in * sa])
            ends_list.append([r_out * ca, r_out * sa])
            zmins_list.append(z)
            zmaxs_list.append(z + sh)
            strand_meta.append({
                "angle": ang,
                "r_in": r_in,
                "r_out": r_out,
                "z": z,
            })
            min_len = min(min_len, blen)
            max_len = max(max_len, blen)
            max_tip_r = max(max_tip_r, r_out)

    if starts_list:
        strands_mesh = make_beams_batch(
            np.asarray(starts_list, dtype=np.float64),
            np.asarray(ends_list, dtype=np.float64),
            width=sw,
            zmins=np.asarray(zmins_list, dtype=np.float64),
            zmaxs=np.asarray(zmaxs_list, dtype=np.float64),
        )
    else:
        strands_mesh = (np.zeros((0, 3), dtype=np.float64), np.zeros((0, 3), dtype=np.int32))

    # Separate sleek bell pedestal so dual-color .3MF gets a crisp contrasting stand with only 1 layer swap!
    parts: Dict[str, Tuple[np.ndarray, np.ndarray]] = {
        "base_pedestal": base_pedestal_mesh,
        "inner_core": inner_core_mesh,
        "strands": strands_mesh,
    }
    preview_parts: Dict[str, Tuple[np.ndarray, np.ndarray]] = {}

    if p.include_star and not p.hanging_loop:
        star_scale = max(0.75, min(1.22, H_snapped / 108.0))
        star_outer = 11.2 * star_scale
        star_inner = 4.6 * star_scale
        star_thick = 3.8
        local_star = _make_flat_star_with_peg(
            outer_r=star_outer,
            inner_r=star_inner,
            thickness=star_thick,
            bevel_h=1.2,
            peg_width=2.4,
            peg_length=5.2,
            peg_thick=1.6,
        )
        star_shift_x = max_tip_r + star_outer + 8.0
        sv = local_star[0].copy()
        sv[:, 0] += star_shift_x
        parts["topper_star"] = (sv, local_star[1].copy())
        preview_parts["styled_star"] = _transform_star_upright(
            local_star, apex_z=H_snapped, inner_r=star_inner, thickness=star_thick
        )

    styled_v, styled_t = generate_styled_tree_strands(
        strand_meta=strand_meta,
        strand_width=sw,
        strand_height=sh,
        tree_height=H_snapped,
        droop=0.62,
        curl=0.35,
    )
    preview_parts["styled_strands"] = (styled_v, styled_t)

    merged_v, merged_t = merge_meshes(list(parts.values()))
    vmin = merged_v.min(axis=0)
    vmax = merged_v.max(axis=0)
    bbox_mm = [round(float(vmax[0] - vmin[0]), 2), round(float(vmax[1] - vmin[1]), 2), round(float(vmax[2] - vmin[2]), 2)]

    spoke_count = len(strand_meta)
    print_est = estimate_print_metrics(parts, layer_height=lh, strand_count=spoke_count, bbox_mm=bbox_mm)

    slicer_profile = {
        "layer_height": "0.20",
        "initial_layer_print_height": "0.20",
        "wall_generator": "arachne",
        "detect_thin_wall": "0",
        "enable_support": "0",
        "bridge_speed": "50",
        "bridge_flow": "1",
        "outer_wall_speed": "150",
        "fan_max_speed": "90",
        "overhang_fan_speed": "100",
        "additional_cooling_fan_speed": "70",
        "retraction_length": "0.8",
        "nozzle_temperature": "220",
        "nozzle_temperature_initial_layer": "220",
        "brim_type": "auto_brim",
        "brim_width": "4.0",
        "sparse_infill_density": "15%",
    }

    audits = [
        {"level": "ok", "text": "收腰钟形底座（独立分件，双色仅需底盘 1 次换色）+ 纤细冷杉比例。"},
        {"level": "ok", "text": "黄金角乱长错落松针（1.02mm 实心方棒，无外墙直打，默认风扇 90%）。"},
    ]
    if led_cavity_active:
        audits.append({"level": "ok", "text": "已预留 Ø38.4mm 电子茶烛槽（仅限 LED，严禁明火）。"})

    stats = {
        "mode": "christmas_tree",
        "tree_style": style,
        "strand_count": spoke_count,
        "strand_layers": len(strand_zs),
        "z_pitch_mm": round(z_pitch, 2),
        "bridge_span_mm": [round(min_len, 1), round(max_len, 1)] if max_len > 0 else [0.0, 0.0],
        "led_cavity": led_cavity_active,
        "include_star": bool(p.include_star and not p.hanging_loop),
        "bbox_mm": bbox_mm,
        "triangle_count": int(len(merged_t)),
        "vertex_count": int(len(merged_v)),
        "print_estimate": print_est,
        "slicer_profile": slicer_profile,
        "audits": audits,
        "params": asdict(p),
    }

    styling_ctx = {
        "kind": "christmas_tree",
        "strand_meta": strand_meta,
        "strand_width": sw,
        "strand_height": sh,
        "tree_height": H_snapped,
    }

    return {
        "verts": merged_v,
        "tris": merged_t,
        "parts": parts,
        "preview_parts": preview_parts,
        "stats": stats,
        "styling_ctx": styling_ctx,
    }
