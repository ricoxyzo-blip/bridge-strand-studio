"""Pack mixed chip designs and merge shared filament colors per plate."""
from __future__ import annotations
import base64
import json
import io
import zipfile
from typing import Dict, Any, List, Tuple

import numpy as np

from core.chip_generator import generate_chip_model, _pack_rows, place_chip, _merge_meshes, plate_fits, cc2_minutes
from core.mesh_utils import estimate_print_metrics
from core.exporter_3mf import mesh_to_3mf_bytes


def _norm_hex(col: str) -> str:
    s = (col or "#FFFFFF").strip().upper()
    if not s.startswith("#"):
        s = "#" + s
    return s[:7] if len(s) >= 7 else "#FFFFFF"


def mixed_runs(boxes, quantities, colors, gap=4.):
    """Fill a plate cyclically across designs, then reuse its layout while stock permits."""
    remaining = list(quantities)
    if any(type(n) is not int or n < 1 for n in remaining):
        raise ValueError("每款数量必须是正整数")
    runs = []
    while any(remaining):
        counts = {}
        active = [i for i,n in enumerate(remaining) if n]
        while active:
            again = []
            for i in active:
                trial = {**counts, i: counts.get(i,0)+1}
                parts = [boxes[k] for k,n in trial.items() for _ in range(n)]
                inks = set().union(*(colors[k] for k in trial))
                if _pack_rows(parts, gap, 176 if len(inks)>1 else 224) is None:
                    continue
                counts = trial
                if counts[i] < remaining[i]:
                    again.append(i)
            active = again
        if not counts:
            raise ValueError("单枚外形超过打印区")
        times = min(remaining[i]//n for i,n in counts.items())
        runs.append(dict(items=list(counts.items()), repeat=times))
        for i,n in counts.items():
            remaining[i] -= times*n
    return runs


def generate_mixed_plate(
    chip_specs: List[Dict[str, Any]],
    printer_profile: str = "elegoo_cc",
    gap_mm: float = 4.0,
    preview_batch: bool = False,
) -> Dict[str, Any]:
    """
    Generate a single build plate containing multiple distinct chip specs arranged in a neat grid.
    Merges identical colors into unified slot parts for clean slicer import.
    """
    specs = chip_specs or []
    if gap_mm < 0:
        raise ValueError("间距不能为负数")
    if not specs:
        raise ValueError("打印盘为空，请先加入至少 1 枚筹码")

    # Build each chip individually at origin (force plate_count=1 per spec)
    built: List[Dict[str, Any]] = []
    boxes = []
    cache = {}
    for sp in specs:
        one = {k:v for k,v in sp.items() if k not in ("mix_qty","mix_name")}
        one["plate_count"] = 1
        one["printer_profile"] = printer_profile
        key = json.dumps(one, sort_keys=True)
        if key not in cache:
            cache[key] = generate_chip_model(one)
        res = cache[key]
        built.append(res)
        xy = res["verts"][:, :2]
        boxes.append((*xy.min(axis=0), *xy.max(axis=0)))
        profile = res["slicer_profile"]
        first = built[0]["slicer_profile"]
        if any(profile[k] != first[k] for k in ("nozzle_mm", "layer_height", "back_plate_type")):
            raise ValueError("同一盘必须统一喷嘴、层高和打印板")

    max_lh = first["layer_height"]

    colors = [{_norm_hex(c) for c in res["part_colors"].values()} for res in built]
    plans = mixed_runs(boxes, [sp.get("mix_qty",1) for sp in specs], colors, gap_mm)
    if not preview_batch and (len(plans)>1 or plans[0]["repeat"]>1):
        raise ValueError("混排需要分盘，请先预览混排")
    ids = [i for i,n in plans[0]["items"] for _ in range(n)]
    inks = set().union(*(colors[i] for i in ids))
    offsets = _pack_rows([boxes[i] for i in ids], gap_mm, 176 if len(inks)>1 else 224)
    built = [built[i] for i in ids]
    pauses = {(p["pause_z_mm"], p["cavity_mode"]) for p in
              (res["slicer_profile"] for res in built) if p["pause_z_mm"]}

    # Merge identical colors across ALL chips on the plate into unified slot meshes
    color_groups: Dict[str, List[Tuple[np.ndarray, np.ndarray]]] = {}
    color_order: List[str] = []
    color_layers = set()
    for res, placement in zip(built, offsets):
        st = res["stats"]
        n = round(st["body_thickness_mm"] / max_lh)
        depth = round(st["inlay_depth_mm"] / max_lh)
        if st["rim_mode"] == "full":
            color_layers.update(range(n))
        else:
            color_layers.update(range(depth))
            color_layers.update(range(n - depth, n))
        for pname, (pv, pt) in res["parts"].items():
            if len(pt) == 0:
                continue
            hex_c = _norm_hex(res["part_colors"].get(pname, "#FFFFFF"))
            if hex_c not in color_groups:
                color_groups[hex_c] = []
                color_order.append(hex_c)
            tv = place_chip(pv, placement)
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

    bed_size = 256.0
    bed_fit = plate_fits(bbox, len(parts))

    print_est = estimate_print_metrics(parts, layer_height=max_lh)
    # Estimate shared purge swaps conservatively using distinct colors on the plate
    n_colors = max(1, len(parts))
    est_swaps = (n_colors - 1) * len(color_layers)
    print_est["estimated_minutes"] = cc2_minutes(print_est["volume_cm3"], est_swaps, first["nozzle_mm"], max_lh)
    flush_waste_g = round(est_swaps * 0.45, 1)
    print_est["swap_count"] = est_swaps
    print_est["flush_waste_g"] = flush_waste_g
    print_est["per_chip_waste_g"] = round(flush_waste_g / max(1, len(built)), 2)

    slicer_profile = {
        **first,
        "bed_fit": bed_fit,
        "pauses": sorted(pauses),
        "pause_z_mm": None,
        "pause_layer": None,
        "cavity_mode": "mixed",
        "filament_color": color_order[0],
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
            "mix_runs": plans,
            "chip_centers": [
                [
                    round(float(ox), 2),
                    round(float(oy), 2),
                    round(float(max(r["stats"]["bbox_mm"][0], r["stats"]["bbox_mm"][1]) * 0.5), 2),
                ]
                for r, (ox, oy, _) in zip(built, offsets)
            ],
            "color_count": len(parts),
            "plate_colors": color_order,
            "print_estimate": print_est,
            "slicer_profile": slicer_profile,
            "recommend_arachne": True,
        },
    }

def export_mix_zip(body):
    """One file per distinct plate, with a manifest of the required repeats."""
    chips = body["chips"]
    thumb_b64 = body.get("thumbnail_png_b64")
    thumb_bytes = base64.b64decode(thumb_b64.split(",")[-1]) if isinstance(thumb_b64, str) and thumb_b64 else None
    plans = generate_mixed_plate(chips, preview_batch=True)["stats"]["mix_runs"]
    buf = io.BytesIO()
    manifest = []
    with zipfile.ZipFile(buf, "w") as archive:
        for number, plan in enumerate(plans, 1):
            group = [dict(chips[i], mix_qty=n) for i,n in plan["items"]]
            res = generate_mixed_plate(group)
            qty = res["stats"]["plate_count"]
            filename = f"plate_{number:02d}_{qty}pcs_print_{plan['repeat']}x.3mf"
            recipe = dict(body.get("recipe_json") or {}, mixed=True, plateQueue=group)
            data = mesh_to_3mf_bytes(res["verts"], res["tris"], parts=res["parts"],
                model_name=f"ChipStudio_Plate_{number}", slicer_profile=res["slicer_profile"],
                part_colors=res["part_colors"], multicolor=len(res["parts"])>1,
                recipe_json=recipe, thumbnail_png=thumb_bytes)
            archive.writestr(filename, data)
            items = "、".join(f"{i+1}号 {chips[i].get('mix_name','')} × {n}" for i,n in plan["items"])
            manifest.append(f"{filename}   打印 {plan['repeat']} 次；每盘 {items}")
        archive.writestr("print-list.txt", ("\n".join(manifest)).encode("utf-8-sig"))
    return "chip_plates.zip", buf.getvalue()
