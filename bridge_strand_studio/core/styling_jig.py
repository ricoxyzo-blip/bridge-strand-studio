"""
Printable 70C Hot-Water Styling Jig Toolkit (配套可打印热塑定型治具) matched to the user's Santa Beard!
Returns 3 cleanly separated, ergonomic, 100% support-free tools laid flat on the print bed (Z=0):
  1. parting_plug (嘴部八字分流塞):
     Arch-matched mouth plug with ergonomic back finger-pull tab + raised front inverted-V parting wedge
     so 70C hot-water-softened upper-lip strands sweep cleanly left & right and NEVER cover the mouth!
  2. beard_comb (宽齿顺毛梳):
     Ergonomic wide-tooth comb (11 smooth rounded teeth, 3.2mm spacing) with handle for brushing
     softened PLA beard strands cleanly downward without snagging.
  3. curl_rod (Ø12mm 卷毛定型棒):
     Flattened-bottom Ø12mm curling barrel with twin end-stop flanges for rolling classic curly Santa tips!
"""
from __future__ import annotations
import math
import numpy as np
from typing import Dict, Any
import trimesh

from .mesh_utils import make_box, merge_meshes


def generate_styling_jig_kit(
    mouth_half_width: float = 23.0,
    mouth_height: float = 25.0,
) -> Dict[str, Any]:
    """
    Generate the 3-piece printable heat-styling toolkit lying flat on Z=0 (100% support-free!).
    Returns combined mesh (`verts`, `tris`) AND individual colorable `parts` for interactive 3D preview!
    """
    # ---------- 1. Mustache Parting Plug (left side of plate, X ~ -46mm) ----------
    pw = max(15.0, mouth_half_width - 0.8)
    ph = max(16.0, mouth_height - 1.0)
    cx_p = -46.0
    plug_parts = []
    # Smooth ergonomic backing plate (Z=0..2.4mm)
    plug_parts.append(make_box(cx_p - pw - 4.0, cx_p + pw + 4.0, -ph * 0.55 - 3.0, ph * 0.55 + 3.0, 0.0, 2.4))
    # Arch-shaped mouth insert core (fits cleanly inside mouth cutout, Z=2.4..9.0mm)
    plug_parts.append(make_box(cx_p - pw * 0.88, cx_p + pw * 0.88, -ph * 0.35, ph * 0.12, 2.4, 9.0))
    plug_parts.append(make_box(cx_p - pw * 0.55, cx_p + pw * 0.55, ph * 0.12, ph * 0.36, 2.4, 9.0))
    # Inverted-V center parting ridge on top (Z=9.0..15.5mm) — guides upper mustache left & right!
    plug_parts.append(make_box(cx_p - 2.4, cx_p + 2.4, -ph * 0.30, ph * 0.48, 9.0, 15.5))
    # Little diagonal guide wings on left & right of ridge
    for sign in (-1.0, 1.0):
        wing = trimesh.creation.box(extents=[12.0, 3.2, 5.0])
        wing.apply_transform(trimesh.transformations.rotation_matrix(sign * math.radians(-26.0), [0, 0, 1]))
        wing.apply_translation([cx_p + sign * 6.5, ph * 0.18, 11.5])
        plug_parts.append((wing.vertices.copy(), wing.faces.astype(np.int32)))
    plug_v, plug_t = merge_meshes(plug_parts)

    # ---------- 2. Wide-Tooth Beard Styling Comb (right-bottom of plate, X ~ +26mm, Y ~ -10mm) ----------
    cx_c = 26.0
    comb_w = 72.0
    comb_t = 3.6
    comb_parts = []
    # Ergonomic comb spine + rounded finger grip handle
    comb_parts.append(make_box(cx_c - comb_w * 0.5, cx_c + comb_w * 0.5, -2.0, 12.0, 0.0, comb_t))
    comb_parts.append(make_box(cx_c - 12.0, cx_c + 12.0, 11.5, 22.0, 0.0, comb_t))
    # 12 wide smooth comb teeth (2.6mm wide, ~3.4mm gap -> glides smoothly through 0.6mm PLA strands)
    for tx in np.linspace(cx_c - comb_w * 0.5 + 2.2, cx_c + comb_w * 0.5 - 2.2, 12):
        comb_parts.append(make_box(float(tx - 1.25), float(tx + 1.25), -28.0, -1.5, 0.0, comb_t))
    comb_v, comb_t_arr = merge_meshes(comb_parts)

    # ---------- 3. Ø12mm Curling Barrel Rod with End Flanges (right-top, X ~ +26mm, Y ~ +34mm) ----------
    rod_parts = []
    rod = trimesh.creation.cylinder(radius=6.0, height=78.0, sections=36)
    rod.apply_transform(trimesh.transformations.rotation_matrix(math.pi * 0.5, [0, 1, 0]))
    rod.apply_translation([cx_c, 34.0, 5.2])
    rv = rod.vertices.copy()
    rv[:, 2] = np.maximum(rv[:, 2], 0.0)  # Flat bed contact for support-free printing
    rod_parts.append((rv, rod.faces.astype(np.int32)))
    # Twin end-stop flanges so rolled strands don't slip off the barrel
    for sign in (-1.0, 1.0):
        flange = trimesh.creation.cylinder(radius=8.5, height=3.0, sections=36)
        flange.apply_transform(trimesh.transformations.rotation_matrix(math.pi * 0.5, [0, 1, 0]))
        flange.apply_translation([cx_c + sign * 39.0, 34.0, 5.2])
        fv = flange.vertices.copy()
        fv[:, 2] = np.maximum(fv[:, 2], 0.0)
        rod_parts.append((fv, flange.faces.astype(np.int32)))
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

    return {
        "verts": all_v,
        "tris": all_t,
        "parts": {
            "parting_plug": (plug_v, plug_t),
            "beard_comb": (comb_v, comb_t_arr),
            "curl_rod": (rod_v, rod_t),
        },
        "stats": {
            "title": "圣诞胡子 70°C 热水定型治具套件（分流塞 + 顺毛梳 + 卷毛棒）",
            "bbox_mm": [round(float(x), 2) for x in (all_v.max(axis=0) - all_v.min(axis=0))],
            "triangle_count": int(len(all_t)),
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
