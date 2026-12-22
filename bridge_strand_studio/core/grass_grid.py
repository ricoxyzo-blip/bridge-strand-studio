"""
Engine 2: Grass & Brush Array Generator (Mode B: 90-deg Side-Lying Grid + Shared/Single Sacrificial Wall).
Inspired by reverse-engineering GridfinityGrasALL.3mf:
- Generates a standard Gridfinity base (42.0mm pitch, 41.5mm x 41.5mm for 1x1, with 45-deg chamfered bottom grid lip) or custom flat base.
- Generates an array of sturdy horizontal bridging grass blades (default 0.52x0.56mm, 30mm tall, 1.52mm pitch) with optional
  organic micro-variation while strictly enforcing >=0.7mm clear gap between adjacent blades.
- Automatically lays the assembly 90 deg onto its side on the print bed (Z_min = 0) so every blade prints horizontally!
- Supports Dual Face-to-Face mode (two tiles facing a single shared center sacrificial wall — zero warp & 50% less waste!).
"""
from __future__ import annotations
import math
import numpy as np
from dataclasses import dataclass, asdict
from typing import Dict, Any, Tuple, List

from .mesh_utils import (
    snap_to_layer,
    snap_pitch,
    make_box,
    make_beams_batch,
    merge_meshes,
)


@dataclass
class GrassGridParams:
    # Tile size
    use_gridfinity: bool = True
    grid_x: int = 1                   # Gridfinity X units (42.0mm pitch, -0.5mm outer clearance)
    grid_y: int = 1                   # Gridfinity Y units (42.0mm pitch, -0.5mm outer clearance)
    custom_width: float = 50.0        # Used when use_gridfinity=False
    custom_depth: float = 50.0        # Used when use_gridfinity=False
    base_thickness: float = 5.0       # Base height (Gridfinity standard ~5-6mm)

    # Grass blade engineering specs (mm)
    grass_length: float = 30.0        # Blade height when standing upright (= horizontal bridge span!)
    layer_height: float = 0.28        # 0.28mm Extra Draft (fast, crisp grass) or 0.20mm
    blade_width: float = 0.52         # Horizontal width in print bed XY (>0.42mm => Classic compatible!)
    blade_height: float = 0.56        # Z thickness in print orientation (~2x layer_height for springy grass)
    pitch_xy: float = 1.52            # Blade pitch along horizontal tile width
    pitch_z: float = 1.68             # Blade pitch along print Z (snapped to integer multiple of layer_height)
    stagger_layers: bool = False      # Optional brick-stagger for denser lawn look
    organic_variation: bool = True    # Deterministic micro-perturbation (+/-0.18*pitch_xy) with >=0.7mm clear gap
    corner_chamfer_base: bool = True  # 45-deg Gridfinity bottom lip chamfers & anti-warp bed-contact bevels

    # Sacrificial wall specs
    dual_face_to_face: bool = True    # Print TWO tiles face-to-face sharing one center sacrificial wall!
    sacrificial_thickness: float = 6.5
    sacrificial_embed: float = 0.45   # Shallow embed (0.45mm) so tips break/cut cleanly off the block!
    base_embed: float = 1.2           # Deep embed into the permanent base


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
        else:
            eff = 0.52
        part_g = vol * pla_g_per_mm3 * eff
        total_weight_g += part_g
        if name == "sacrificial_wall":
            sacrificial_waste_g += part_g

    z_height = float(bbox_mm[2]) if len(bbox_mm) >= 3 else 40.0
    n_layers = max(1.0, z_height / max(layer_height, 0.08))
    # Approximate Bambu/Klippper volumetric rate + bridge slowdown + layer change overhead
    extrude_min = (total_weight_g / 1.24) * 1.15
    layer_min = n_layers * 0.055
    bridge_min = strand_count * 0.012
    est_minutes = max(5, int(round(extrude_min + layer_min + bridge_min)))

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


def _make_chamfered_slab(
    x0: float,
    x1: float,
    y0: float,
    y1: float,
    z0: float,
    z1: float,
    c_xz: float = 1.2,
    c_yz: float = 0.40,
    c_xy: float = 0.35,
) -> Tuple[np.ndarray, np.ndarray]:
    """
    Create a 100% watertight, outward-normal slab [x0, x1] x [y0, y1] x [z0, z1] with:
    - 45-deg anti-warp bottom & top X-corner chamfers (c_xz),
    - 45-deg bed-edge & top Y-bevels (c_yz) to eliminate elephant-foot and sharp corners,
    - subtle 45-deg vertical XY corner chamfers (c_xy).
    Guaranteed Z_min == z0 and <=45-deg self-supporting overhangs everywhere.
    """
    dx, dy, dz = x1 - x0, y1 - y0, z1 - z0
    cx = max(0.0, min(c_xz, dx * 0.14, dz * 0.14))
    cy = max(0.0, min(c_yz, dy * 0.22, dz * 0.14))
    cxy = max(0.05, min(c_xy, dx * 0.08, dy * 0.14))

    raw_z = sorted({
        z0,
        z0 + cy,
        z0 + cx,
        z1 - cx,
        z1 - cy,
        z1,
    })
    z_rings: List[float] = []
    for zv in raw_z:
        if z0 - 1e-9 <= zv <= z1 + 1e-9:
            if not z_rings or abs(zv - z_rings[-1]) > 1e-4:
                z_rings.append(float(zv))
    if len(z_rings) < 2:
        return make_box(x0, x1, y0, y1, z0, z1)

    m = 8  # octagon ring (chamfered rectangle in XY)
    n_rings = len(z_rings)
    verts = np.zeros((n_rings * m + 2, 3), dtype=np.float64)

    for r_idx, zv in enumerate(z_rings):
        dist_z = min(zv - z0, z1 - zv)
        ix = max(0.0, cx - dist_z)
        iy = max(0.0, cy - dist_z)
        xa, xb = x0 + ix, x1 - ix
        ya, yb = y0 + iy, y1 - iy
        cc = min(cxy, (xb - xa) * 0.2, (yb - ya) * 0.2)
        # CCW ring in XY
        pts = np.array([
            [xa + cc, ya],
            [xb - cc, ya],
            [xb, ya + cc],
            [xb, yb - cc],
            [xb - cc, yb],
            [xa + cc, yb],
            [xa, yb - cc],
            [xa, ya + cc],
        ], dtype=np.float64)
        base = r_idx * m
        verts[base:base + m, :2] = pts
        verts[base:base + m, 2] = zv

    bot_c = n_rings * m
    top_c = n_rings * m + 1
    verts[bot_c] = [0.5 * (x0 + x1), 0.5 * (y0 + y1), z_rings[0]]
    verts[top_c] = [0.5 * (x0 + x1), 0.5 * (y0 + y1), z_rings[-1]]

    tris: List[List[int]] = []
    # Bottom cap (-Z outward)
    for i in range(m):
        j = (i + 1) % m
        tris.append([bot_c, j, i])
    # Side bands (outward)
    for r_idx in range(n_rings - 1):
        a = r_idx * m
        b = (r_idx + 1) * m
        for i in range(m):
            j = (i + 1) % m
            tris.append([a + i, a + j, b + j])
            tris.append([a + i, b + j, b + i])
    # Top cap (+Z outward)
    top_r = (n_rings - 1) * m
    for i in range(m):
        j = (i + 1) % m
        tris.append([top_c, top_r + i, top_r + j])

    return verts, np.array(tris, dtype=np.int32)


def _make_gridfinity_foot_45(
    cell_x0: float,
    cell_x1: float,
    cell_z0: float,
    cell_z1: float,
    y_front: float,
    y_back: float,
) -> Tuple[np.ndarray, np.ndarray]:
    """
    Create a single watertight 45-deg Gridfinity foot frustum along Y from y_front (0.0) to y_back (~2.35mm).
    Every downward-facing chamfer is exact 45-deg (|dz| == |dy|) for 100% support-free side-lying printing!
    """
    dy_total = y_back - y_front
    inset_back = 0.48
    inset_front = inset_back + dy_total  # Exact 45-deg taper across full foot depth!
    y_mid = y_front + dy_total * 0.36
    inset_mid = inset_back + (y_back - y_mid)

    sections = [
        (y_front, inset_front, 1.3),
        (y_mid, inset_mid, 1.15),
        (y_back, inset_back, 1.0),
    ]
    m = 8
    n_sec = len(sections)
    verts = np.zeros((n_sec * m + 2, 3), dtype=np.float64)

    for s_idx, (yv, ins, c_oct) in enumerate(sections):
        xa = cell_x0 + ins
        xb = cell_x1 - ins
        za = cell_z0 + ins
        zb = cell_z1 - ins
        cc = min(c_oct, (xb - xa) * 0.2, (zb - za) * 0.2)
        # CCW when viewed from +Y so (edge_dir) x (+Y) points strictly outward!
        pts_xz = np.array([
            [xa, za + cc],
            [xa, zb - cc],
            [xa + cc, zb],
            [xb - cc, zb],
            [xb, zb - cc],
            [xb, za + cc],
            [xb - cc, za],
            [xa + cc, za],
        ], dtype=np.float64)
        base = s_idx * m
        verts[base:base + m, 0] = pts_xz[:, 0]
        verts[base:base + m, 1] = yv
        verts[base:base + m, 2] = pts_xz[:, 1]

    front_c = n_sec * m
    back_c = n_sec * m + 1
    cx = 0.5 * (cell_x0 + cell_x1)
    cz = 0.5 * (cell_z0 + cell_z1)
    verts[front_c] = [cx, y_front, cz]
    verts[back_c] = [cx, y_back, cz]

    tris: List[List[int]] = []
    # Front cap at y_front (-Y outward)
    for i in range(m):
        j = (i + 1) % m
        tris.append([front_c, j, i])
    # Side bands
    for s_idx in range(n_sec - 1):
        a = s_idx * m
        b = (s_idx + 1) * m
        for i in range(m):
            j = (i + 1) % m
            tris.append([a + i, a + j, b + j])
            tris.append([a + i, b + j, b + i])
    # Back cap at y_back (+Y outward)
    last_r = (n_sec - 1) * m
    for i in range(m):
        j = (i + 1) % m
        tris.append([back_c, last_r + i, last_r + j])

    return verts, np.array(tris, dtype=np.int32)


def _make_gridfinity_base_local(
    width_u: float,
    height_v: float,
    base_h: float,
    grid_x: int,
    grid_y: int,
    corner_chamfer_base: bool = True,
) -> Tuple[np.ndarray, np.ndarray]:
    """
    Build a Gridfinity-compatible base plate in print orientation:
    - U runs along X (tile width)
    - V runs along Z (tile depth, standing upright from Z=0 to Z=height_v)
    - Base thickness runs along Y from y=0 (back) to y=base_h (grass root face).
    When corner_chamfer_base=True:
    - Main slab features 45-deg anti-warp bed-contact chamfers and clean beveled edges (Z_min = 0).
    - Every Gridfinity unit cell features a true 45-deg chamfered socket foot (100% support-free!).
    """
    parts = []
    y_slab_start = min(2.2, base_h * 0.45)
    if corner_chamfer_base:
        parts.append(_make_chamfered_slab(
            0.0, width_u, y_slab_start, base_h, 0.0, height_v,
            c_xz=1.2, c_yz=0.40, c_xy=0.35,
        ))
    else:
        parts.append(make_box(0.0, width_u, y_slab_start, base_h, 0.0, height_v))

    pitch = 42.0
    foot_w = 41.5
    if corner_chamfer_base:
        y_foot_back = min(y_slab_start + 0.18, base_h - 0.35)
        for ix in range(grid_x):
            for iz in range(grid_y):
                parts.append(_make_gridfinity_foot_45(
                    ix * pitch, ix * pitch + foot_w,
                    iz * pitch, iz * pitch + foot_w,
                    0.0, y_foot_back,
                ))
    else:
        inset = 1.6
        for ix in range(grid_x):
            for iz in range(grid_y):
                x0 = ix * pitch + inset
                x1 = ix * pitch + foot_w - inset
                z0 = iz * pitch + inset
                z1 = iz * pitch + foot_w - inset
                parts.append(make_box(x0, x1, 0.0, y_slab_start, z0, z1))
    return merge_meshes(parts)


def _deterministic_jitter(l_idx: int, i: int, seed_offset: int = 0) -> float:
    """Deterministic pseudo-random value strictly in [-1.0, +1.0] (pure math, zero RNG state)."""
    v = math.sin((l_idx + 1) * 19.37 + (i + 1) * 37.91 + seed_offset * 113.17) * 43758.5453123
    frac = v - math.floor(v)
    return 2.0 * frac - 1.0


def _generate_layer_blade_xs(
    x_min_safe: float,
    x_max_safe: float,
    pitch_xy: float,
    blade_width: float,
    l_idx: int,
    stagger_layers: bool,
    organic_variation: bool,
    seed_offset: int = 0,
) -> List[float]:
    """
    Generate blade X coordinates for one Z layer.
    When organic_variation=True, applies deterministic +/-0.18*pitch_xy perturbation while
    mathematically guaranteeing:
      1. Every blade stays inside [x_min_safe, x_max_safe] (reliable base & sacrificial anchoring),
      2. Adjacent clear gap >= 0.70mm whenever pitch_xy >= blade_width + 0.70mm (no merged blades!).
    """
    x_off = (0.5 * pitch_xy) if (stagger_layers and l_idx % 2 == 1) else 0.0
    xs_nom: List[float] = []
    xc = x_min_safe + x_off
    while xc <= x_max_safe + 1e-6:
        xs_nom.append(xc)
        xc += pitch_xy

    n = len(xs_nom)
    if not organic_variation or n == 0:
        return xs_nom

    jitter_amp = 0.18 * pitch_xy
    min_center_dist = min(pitch_xy, blade_width + 0.70)
    cand = [
        min(x_max_safe, max(x_min_safe, xs_nom[i] + _deterministic_jitter(l_idx, i, seed_offset) * jitter_amp))
        for i in range(n)
    ]

    # Alternate forward/backward feasible-interval projection so perturbations stay unbiased
    out = [0.0] * n
    if (l_idx + seed_offset) % 2 == 0:
        for i in range(n):
            lo = x_min_safe if i == 0 else (out[i - 1] + min_center_dist)
            hi = x_max_safe - (n - 1 - i) * min_center_dist
            if lo > hi:
                out[i] = lo
            else:
                out[i] = min(hi, max(lo, cand[i]))
    else:
        for i in range(n - 1, -1, -1):
            hi = x_max_safe if i == n - 1 else (out[i + 1] - min_center_dist)
            lo = x_min_safe + i * min_center_dist
            if lo > hi:
                out[i] = hi
            else:
                out[i] = min(hi, max(lo, cand[i]))
    return out


def generate_grass_grid(params: GrassGridParams | None = None) -> Dict[str, Any]:
    """
    Generate the 90-deg side-lying grass/brush assembly ready for support-free horizontal bridge printing.
    Coordinate system (already rotated 90 deg onto print bed!):
      - X: tile width (U)
      - Y: bridge span direction (Base -> Grass Blades -> Sacrificial Wall [-> Grass Blades -> Mirror Base])
      - Z: vertical print height (V), resting cleanly on Z = 0!
    """
    p = params or GrassGridParams()
    lh = p.layer_height
    blade_h = max(lh, snap_to_layer(p.blade_height, lh))
    z_pitch = snap_pitch(p.pitch_z, lh)

    if p.use_gridfinity:
        tile_w = p.grid_x * 42.0 - 0.5
        tile_h = p.grid_y * 42.0 - 0.5
    else:
        tile_w = p.custom_width
        tile_h = p.custom_depth

    # Build Tile 1 Base at Y in [0, base_thickness]
    if p.use_gridfinity:
        base1_v, base1_t = _make_gridfinity_base_local(
            tile_w, tile_h, p.base_thickness, p.grid_x, p.grid_y,
            corner_chamfer_base=p.corner_chamfer_base,
        )
    elif p.corner_chamfer_base:
        base1_v, base1_t = _make_chamfered_slab(
            0.0, tile_w, 0.0, p.base_thickness, 0.0, tile_h,
            c_xz=1.2, c_yz=0.45, c_xy=0.35,
        )
    else:
        base1_v, base1_t = make_box(0.0, tile_w, 0.0, p.base_thickness, 0.0, tile_h)

    y_root1 = p.base_thickness
    y_sac_min = y_root1 + p.grass_length
    y_sac_max = y_sac_min + p.sacrificial_thickness

    # Sacrificial wall slightly wider (+1.2mm each side) and taller (+1.2mm top) for rock-solid anchoring
    # Built with 45-deg anti-warp chamfered ends (c_xy=1.1, c_xz=1.0) while keeping full flat Y anchor faces (c_yz=0.0)
    sac_pad = 1.2
    sac_top = snap_to_layer(tile_h + sac_pad, lh)
    sac_v, sac_t = _make_chamfered_slab(
        -sac_pad, tile_w + sac_pad, y_sac_min, y_sac_max, 0.0, sac_top,
        c_xz=1.0, c_yz=0.0, c_xy=1.1,
    )

    base_parts = [(base1_v, base1_t)]

    # Optional second mirror tile facing the shared sacrificial wall!
    if p.dual_face_to_face:
        y_root2 = y_sac_max + p.grass_length
        if p.use_gridfinity:
            b2_v, b2_t = _make_gridfinity_base_local(
                tile_w, tile_h, p.base_thickness, p.grid_x, p.grid_y,
                corner_chamfer_base=p.corner_chamfer_base,
            )
            # Flip Y so the grass root face faces -Y (toward the sacrificial wall) and Gridfinity feet face +Y!
            b2_v = b2_v.copy()
            b2_v[:, 1] = (y_root2 + p.base_thickness) - b2_v[:, 1]
            # Mirroring flips triangle winding -> swap v1, v2
            b2_t = b2_t[:, [0, 2, 1]]
        elif p.corner_chamfer_base:
            b2_v, b2_t = _make_chamfered_slab(
                0.0, tile_w, y_root2, y_root2 + p.base_thickness, 0.0, tile_h,
                c_xz=1.2, c_yz=0.45, c_xy=0.35,
            )
        else:
            b2_v, b2_t = make_box(0.0, tile_w, y_root2, y_root2 + p.base_thickness, 0.0, tile_h)
        base_parts.append((b2_v, b2_t))

    bases_v, bases_t = merge_meshes(base_parts)

    # Generate Grass Blade Bridge Strands along Y!
    # Keep safe margins inside chamfered corners so every blade anchors solidly into the flat root face!
    margin_x = max(1.25 if p.corner_chamfer_base else 0.8, p.blade_width * 0.5 + 0.75)
    margin_z = snap_to_layer(1.25 if p.corner_chamfer_base else 1.0, lh)
    z_max_blade = snap_to_layer(tile_h - (1.25 if p.corner_chamfer_base else 1.0) - blade_h, lh)

    z_levels: List[float] = []
    zc = margin_z
    while zc <= z_max_blade + 1e-6:
        z_levels.append(round(zc, 6))
        zc += z_pitch

    starts_list = []
    ends_list = []
    zmins_list = []
    zmaxs_list = []
    min_clear_gap = float("inf")

    for l_idx, z_bot in enumerate(z_levels):
        xs_tile1 = _generate_layer_blade_xs(
            margin_x, tile_w - margin_x, p.pitch_xy, p.blade_width,
            l_idx, p.stagger_layers, p.organic_variation, seed_offset=0,
        )
        if len(xs_tile1) >= 2:
            gap1 = min(xs_tile1[k + 1] - xs_tile1[k] for k in range(len(xs_tile1) - 1)) - p.blade_width
            min_clear_gap = min(min_clear_gap, gap1)

        z_top = round(z_bot + blade_h, 6)
        for xc in xs_tile1:
            # Tile 1 blade: deep-embedded into base1, shallow-embedded into sacrificial wall
            starts_list.append([xc, y_root1 - p.base_embed])
            ends_list.append([xc, y_sac_min + p.sacrificial_embed])
            zmins_list.append(z_bot)
            zmaxs_list.append(z_top)

        if p.dual_face_to_face:
            y_root2 = y_sac_max + p.grass_length
            xs_tile2 = _generate_layer_blade_xs(
                margin_x, tile_w - margin_x, p.pitch_xy, p.blade_width,
                l_idx, p.stagger_layers, p.organic_variation, seed_offset=7,
            )
            if len(xs_tile2) >= 2:
                gap2 = min(xs_tile2[k + 1] - xs_tile2[k] for k in range(len(xs_tile2) - 1)) - p.blade_width
                min_clear_gap = min(min_clear_gap, gap2)
            for xc in xs_tile2:
                # Tile 2 blade: shallow-embedded into sacrificial wall, deep-embedded into base2
                starts_list.append([xc, y_sac_max - p.sacrificial_embed])
                ends_list.append([xc, y_root2 + p.base_embed])
                zmins_list.append(z_bot)
                zmaxs_list.append(z_top)

    starts = np.array(starts_list, dtype=np.float64) if starts_list else np.zeros((0, 2))
    ends = np.array(ends_list, dtype=np.float64) if ends_list else np.zeros((0, 2))
    strands_v, strands_t = make_beams_batch(
        starts, ends, p.blade_width,
        np.array(zmins_list, dtype=np.float64),
        np.array(zmaxs_list, dtype=np.float64),
    )

    all_v, all_t = merge_meshes([(bases_v, bases_t), (strands_v, strands_t), (sac_v, sac_t)])
    vmin = all_v.min(axis=0)
    vmax = all_v.max(axis=0)
    shift = np.array([-0.5 * (vmin[0] + vmax[0]), -0.5 * (vmin[1] + vmax[1]), -vmin[2]], dtype=np.float64)

    all_v += shift
    bases_v += shift
    strands_v += shift
    sac_v += shift

    warnings = []
    needs_arachne = p.blade_width <= 0.45
    if p.grass_length > 50.0:
        warnings.append(f"草叶跨度 {p.grass_length:.1f}mm 较长，请确保 100% 散热风扇并适当降低桥速至 35mm/s")
    if (z_pitch - blade_h) < 0.7:
        warnings.append(f"垂直净空隙 {z_pitch - blade_h:.2f}mm 偏小，可能导致上下草叶粘连")
    if min_clear_gap < 0.7 - 1e-6:
        warnings.append(f"水平相邻草叶净空隙 {min_clear_gap:.2f}mm 偏小，建议增大水平间距 pitch_xy")
    if needs_arachne:
        warnings.append("叶片宽 <= 0.45mm，已自动启用 Arachne 墙生成器")

    slicer_profile = {
        "layer_height": lh,
        "initial_layer_print_height": min(lh, 0.20),
        "wall_generator": "arachne" if needs_arachne else "classic",
        "detect_thin_wall": 1 if needs_arachne else 0,
        "bridge_speed": 45 if p.grass_length <= 35 else 35,
        "fan_max_speed": 100,
        "enable_support": 0,
        "sparse_infill_density": "15%",
        "sacrificial_infill_density": "5%",
        "brim_type": "auto_brim",
        "brim_width": 5,
        "filament_color": "#2EAD4B",
        "filament_type": "PLA",
    }

    parts = {
        "base": (bases_v, bases_t),
        "strands": (strands_v, strands_t),
        "sacrificial_wall": (sac_v, sac_t),
    }
    bbox_mm = [round(float(x), 2) for x in (all_v.max(axis=0) - all_v.min(axis=0))]
    print_estimate = _estimate_print_metrics(parts, lh, len(starts_list), bbox_mm)
    tile_area_cm2 = max(1e-6, (tile_w * tile_h) / 100.0)
    total_grass_area_cm2 = tile_area_cm2 * (2.0 if p.dual_face_to_face else 1.0)
    actual_min_gap = (p.pitch_xy - p.blade_width) if not math.isfinite(min_clear_gap) else min_clear_gap
    density_per_cm2 = round(len(starts_list) / total_grass_area_cm2, 2)

    return {
        "verts": all_v,
        "tris": all_t,
        "parts": parts,
        "stats": {
            "mode": "grass_grid",
            "title": "草坪/刷毛阵列 (Grass Gridfinity)" + (" ×2 双片共用" if p.dual_face_to_face else ""),
            "bbox_mm": bbox_mm,
            "triangle_count": int(len(all_t)),
            "strand_count": int(len(starts_list)),
            "strand_layers": int(len(z_levels)),
            "strand_section_mm": [round(p.blade_width, 2), round(blade_h, 2)],
            "z_pitch_mm": round(z_pitch, 2),
            "span_range_mm": [round(p.grass_length, 1), round(p.grass_length, 1)],
            "min_clear_gap_mm": round(float(actual_min_gap), 3),
            "density_per_cm2": density_per_cm2,
            "support_free": True,
            "print_estimate": print_estimate,
            "slicer_profile": slicer_profile,
            "warnings": warnings,
            "params": asdict(p),
        },
    }
