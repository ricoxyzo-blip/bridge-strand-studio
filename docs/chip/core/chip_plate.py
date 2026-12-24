"""
Multi-chip mix-and-match build-plate arranger for Chip Studio.
Arranges up to 16 DIFFERENT custom chips onto a single Elegoo CC2 (256mm) or Bambu A1 mini (180mm)
build plate, merging identical hex colors across chips into shared AMS/ECC2 filament slots so the
whole plate shares purge-tower waste (saving 80%+ filament per chip!).
"""
from __future__ import annotations
import math
from typing import Dict, Any, List, Tuple

import numpy as np

from core.chip_generator import generate_chip_model, compute_plate_positions, _merge_meshes
from core.mesh_utils import estimate_print_metrics


def _norm_hex(col: str) -> str:
    s = (col or "#FFFFFF").strip().upper()
    if not s.startswith("#"):
        s = "#" + s
    return s[:7] if len(s) >= 7 else "#FFFFFF"


def generate_mixed_plate(
    chip_specs: List[Dict[str, Any]],
    printer_profile: str = "elegoo_cc",
    gap_mm: float = 4.0,
) -> Dict[str, Any]:
    """
    Generate a single build plate containing multiple distinct chip specs arranged in a neat grid.
    Merges identical colors into unified slot parts for clean slicer import.
    """
    specs = [s for s in (chip_specs or []) if isinstance(s, dict)][:16]
    if not specs:
        raise ValueError("打印盘为空，请先加入至少 1 枚筹码")

    # Build each chip individually at origin (force plate_count=1 per spec)
    built: List[Dict[str, Any]] = []
    max_w = 40.0
    max_h = 40.0
    max_lh = 0.2
    for sp in specs:
        one = dict(sp)
        one["plate_count"] = 1
        one["printer_profile"] = printer_profile
        res = generate_chip_model(one)
        built.append(res)
        bx, by, _ = res["stats"]["bbox_mm"]
        max_w = max(max_w, float(bx))
        max_h = max(max_h, float(by))
        max_lh = float(one.get("layer_height_mm", 0.2))

    offsets = compute_plate_positions(len(built), max_w + gap_mm, max_h + gap_mm)

    # Merge identical colors across ALL chips on the plate into unified slot meshes
    color_groups: Dict[str, List[Tuple[np.ndarray, np.ndarray]]] = {}
    color_order: List[str] = []
    max_swaps = 0
    for res, (ox, oy) in zip(built, offsets):
        est = res["stats"].get("print_estimate") or {}
        max_swaps = max(max_swaps, int(est.get("swap_count", 0)))
        for pname, (pv, pt) in res["parts"].items():
            if len(pt) == 0:
                continue
            hex_c = _norm_hex(res["part_colors"].get(pname, "#FFFFFF"))
            if hex_c not in color_groups:
                color_groups[hex_c] = []
                color_order.append(hex_c)
            tv = pv.copy()
            tv[:, 0] += ox
            tv[:, 1] += oy
            color_groups[hex_c].append((tv, pt))

    parts: Dict[str, Tuple[np.ndarray, np.ndarray]] = {}
    part_colors: Dict[str, str] = {}
    for idx, hex_c in enumerate(color_order):
        mv, mt = _merge_meshes(color_groups[hex_c])
        if len(mt) > 0:
            pname = f"slot_{idx + 1}"
            parts[pname] = (mv, mt)
            part_colors[pname] = hex_c

    all_v, all_t = _merge_meshes(list(parts.values()))
    if len(all_v) > 0:
        bmin = all_v.min(axis=0)
        bmax = all_v.max(axis=0)
        bbox = [round(float(bmax[0] - bmin[0]), 2), round(float(bmax[1] - bmin[1]), 2), round(float(bmax[2] - bmin[2]), 2)]
    else:
        bbox = [0.0, 0.0, 0.0]

    bed_size = 180.0 if printer_profile == "a1_mini" else 256.0
    bed_fit = (bbox[0] <= bed_size - 6.0) and (bbox[1] <= bed_size - 6.0)

    print_est = estimate_print_metrics(parts, layer_height=max_lh)
    # Estimate shared purge swaps conservatively using distinct colors on the plate
    n_colors = max(1, len(parts))
    est_swaps = max(max_swaps, (n_colors - 1) * 12) if n_colors > 1 else 0
    flush_waste_g = round(est_swaps * 0.35, 1)
    print_est["swap_count"] = est_swaps
    print_est["flush_waste_g"] = flush_waste_g
    print_est["per_chip_waste_g"] = round(flush_waste_g / max(1, len(built)), 2)

    slicer_profile = {
        "layer_height": max_lh,
        "initial_layer_print_height": max_lh,
        "wall_generator": "arachne",
        "detect_thin_wall": 1,
        "enable_support": 0,
        "brim_type": "no_brim",
        "sparse_infill_density": "100%",
        "sparse_infill_pattern": "zig-zag",
        "wall_loops": 3,
        "top_shell_layers": 5,
        "bottom_shell_layers": 5,
        "filament_color": color_order[0] if color_order else "#FFFFFF",
        "filament_type": "PLA",
        "strand_width": 0.60,
    }

    return {
        "verts": all_v,
        "tris": all_t,
        "parts": parts,
        "part_colors": part_colors,
        "slot_palette": color_order,
        "slicer_profile": slicer_profile,
        "stats": {
            "triangle_count": int(len(all_t)),
            "bbox_mm": bbox,
            "bed_size_mm": bed_size,
            "bed_fit": bed_fit,
            "plate_count": len(built),
            "chip_centers": [
                [
                    round(float(ox), 2),
                    round(float(oy), 2),
                    round(float(max(r["stats"]["bbox_mm"][0], r["stats"]["bbox_mm"][1]) * 0.5), 2),
                ]
                for r, (ox, oy) in zip(built, offsets)
            ],
            "color_count": len(parts),
            "print_estimate": print_est,
            "slicer_profile": slicer_profile,
            "recommend_arachne": True,
        },
    }
