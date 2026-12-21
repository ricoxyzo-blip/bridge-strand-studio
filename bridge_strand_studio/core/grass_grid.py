"""
Engine 2: Grass & Brush Array Generator (Mode B: 90-deg Side-Lying Grid + Shared/Single Sacrificial Wall).
Inspired by reverse-engineering GridfinityGrasALL.3mf:
- Generates a standard Gridfinity base (41.5mm x 41.5mm per unit, with chamfered bottom grid lip) or custom flat base.
- Generates an array of sturdy horizontal bridging grass blades (default 0.50x0.50mm, 30mm tall, 1.52mm pitch).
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
    grid_x: int = 1                   # Gridfinity X units (1 unit = 41.5mm)
    grid_y: int = 1                   # Gridfinity Y units (1 unit = 41.5mm)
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

    # Sacrificial wall specs
    dual_face_to_face: bool = True    # Print TWO tiles face-to-face sharing one center sacrificial wall!
    sacrificial_thickness: float = 6.5
    sacrificial_embed: float = 0.45   # Shallow embed (0.45mm) so tips break/cut cleanly off the block!
    base_embed: float = 1.2           # Deep embed into the permanent base


def _make_gridfinity_base_local(width_u: float, height_v: float, base_h: float, grid_x: int, grid_y: int) -> Tuple[np.ndarray, np.ndarray]:
    """
    Build a Gridfinity-compatible base plate in print orientation:
    - U runs along X (tile width)
    - V runs along Z (tile depth, standing upright from Z=0 to Z=height_v)
    - Base thickness runs along Y from y=0 (back) to y=base_h (grass root face).
    Includes stepped Gridfinity foot grooves on the back face (y=0..2.2mm) so it seats cleanly in Gridfinity grids!
    """
    parts = []
    # Main solid upper slab of base: y from 2.2 to base_h
    parts.append(make_box(0.0, width_u, 2.2, base_h, 0.0, height_v))
    # Individual Gridfinity unit feet (slightly inset by 1.6mm per cell to sit in 42mm grid sockets)
    unit = 41.5
    inset = 1.6
    for ix in range(grid_x):
        for iz in range(grid_y):
            x0 = ix * unit + inset
            x1 = (ix + 1) * unit - inset
            z0 = iz * unit + inset
            z1 = (iz + 1) * unit - inset
            parts.append(make_box(x0, x1, 0.0, 2.2, z0, z1))
    return merge_meshes(parts)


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
        tile_w = p.grid_x * 41.5
        tile_h = p.grid_y * 41.5
    else:
        tile_w = p.custom_width
        tile_h = p.custom_depth

    # Build Tile 1 Base at Y in [0, base_thickness]
    if p.use_gridfinity:
        base1_v, base1_t = _make_gridfinity_base_local(tile_w, tile_h, p.base_thickness, p.grid_x, p.grid_y)
    else:
        base1_v, base1_t = make_box(0.0, tile_w, 0.0, p.base_thickness, 0.0, tile_h)

    y_root1 = p.base_thickness
    y_sac_min = y_root1 + p.grass_length
    y_sac_max = y_sac_min + p.sacrificial_thickness

    # Sacrificial wall slightly wider (+1.2mm each side) and taller (+1.2mm top) for rock-solid anchoring
    sac_pad = 1.2
    sac_top = snap_to_layer(tile_h + sac_pad, lh)
    sac_v, sac_t = make_box(-sac_pad, tile_w + sac_pad, y_sac_min, y_sac_max, 0.0, sac_top)

    base_parts = [(base1_v, base1_t)]

    # Optional second mirror tile facing the shared sacrificial wall!
    if p.dual_face_to_face:
        y_root2 = y_sac_max + p.grass_length
        if p.use_gridfinity:
            b2_v, b2_t = _make_gridfinity_base_local(tile_w, tile_h, p.base_thickness, p.grid_x, p.grid_y)
            # Flip Y so the grass root face faces -Y (toward the sacrificial wall) and Gridfinity feet face +Y!
            b2_v = b2_v.copy()
            b2_v[:, 1] = (y_root2 + p.base_thickness) - b2_v[:, 1]
            # Mirroring flips triangle winding -> swap v1, v2
            b2_t = b2_t[:, [0, 2, 1]]
        else:
            b2_v, b2_t = make_box(0.0, tile_w, y_root2, y_root2 + p.base_thickness, 0.0, tile_h)
        base_parts.append((b2_v, b2_t))

    bases_v, bases_t = merge_meshes(base_parts)

    # Generate Grass Blade Bridge Strands along Y!
    margin_x = max(0.8, p.blade_width)
    margin_z = snap_to_layer(1.0, lh)
    z_max_blade = snap_to_layer(tile_h - 1.0 - blade_h, lh)

    z_levels: List[float] = []
    zc = margin_z
    while zc <= z_max_blade + 1e-6:
        z_levels.append(round(zc, 6))
        zc += z_pitch

    starts_list = []
    ends_list = []
    zmins_list = []
    zmaxs_list = []

    for l_idx, z_bot in enumerate(z_levels):
        x_off = (0.5 * p.pitch_xy) if (p.stagger_layers and l_idx % 2 == 1) else 0.0
        xc = margin_x + x_off
        while xc <= tile_w - margin_x + 1e-6:
            # Tile 1 blade: embedded into base1, shallow-embedded into sacrificial wall
            starts_list.append([xc, y_root1 - p.base_embed])
            ends_list.append([xc, y_sac_min + p.sacrificial_embed])
            zmins_list.append(z_bot)
            zmaxs_list.append(round(z_bot + blade_h, 6))

            if p.dual_face_to_face:
                # Tile 2 blade: shallow-embedded into sacrificial wall, deep-embedded into base2
                y_root2 = y_sac_max + p.grass_length
                starts_list.append([xc, y_sac_max - p.sacrificial_embed])
                ends_list.append([xc, y_root2 + p.base_embed])
                zmins_list.append(z_bot)
                zmaxs_list.append(round(z_bot + blade_h, 6))
            xc += p.pitch_xy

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
        "sparse_infill_density": "5%",
        "brim_type": "auto_brim",
        "brim_width": 5,
        "filament_color": "#2EAD4B",
        "filament_type": "PLA",
    }

    return {
        "verts": all_v,
        "tris": all_t,
        "parts": {
            "base": (bases_v, bases_t),
            "strands": (strands_v, strands_t),
            "sacrificial_wall": (sac_v, sac_t),
        },
        "stats": {
            "mode": "grass_grid",
            "title": "草坪/刷毛阵列 (Grass Gridfinity)" + (" ×2 双片共用" if p.dual_face_to_face else ""),
            "bbox_mm": [round(float(x), 2) for x in (all_v.max(axis=0) - all_v.min(axis=0))],
            "triangle_count": int(len(all_t)),
            "strand_count": int(len(starts_list)),
            "strand_layers": int(len(z_levels)),
            "strand_section_mm": [round(p.blade_width, 2), round(blade_h, 2)],
            "z_pitch_mm": round(z_pitch, 2),
            "span_range_mm": [round(p.grass_length, 1), round(p.grass_length, 1)],
            "support_free": True,
            "slicer_profile": slicer_profile,
            "warnings": warnings,
            "params": asdict(p),
        },
    }
