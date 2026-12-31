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
from core.chip_printability import check_chip_printability, require_printable_layout
from core.exporter_3mf import mesh_to_3mf_bytes


def _norm_hex(col: str) -> str:
    s = (col or "#FFFFFF").strip().upper()
    if not s.startswith("#"):
        s = "#" + s
    return s[:7] if len(s) >= 7 else "#FFFFFF"


def mixed_runs(boxes, quantities, colors, gap=4., max_colors=4):
    """Fill each plate respecting both build-bed geometry and per-plate color-slot limit (CC2=4).

    Groups compatible designs by shared color affinity so multi-denomination sets never cram
    5-7 colors onto a single 4-spool plate, while reusing identical plate layouts via repeat counts.
    """
    remaining = list(quantities)
    if any(type(n) is not int or n < 1 for n in remaining):
        raise ValueError("每款数量必须是正整数")
    cap_colors = max(1, min(4, int(max_colors or 4)))
    for i, inks in enumerate(colors):
        if len(inks) > cap_colors:
            raise ValueError(f"第 {i+1} 款单独就需要 {len(inks)} 色，请先合并到 {cap_colors} 色以内")
    runs = []
    while any(remaining):
        counts = {}
        active = [i for i, n in enumerate(remaining) if n]
        # Start each new plate with the remaining SKU that shares the most colors with other remaining SKUs
        if len(active) > 1:
            active.sort(key=lambda i: (-len(colors[i]), i))
        plate_inks = set()
        while active:
            again = []
            # Order candidates so designs reusing already-loaded plate colors get packed first
            ordered = sorted(active, key=lambda idx: (len(colors[idx] - plate_inks), idx))
            for i in ordered:
                trial_inks = plate_inks | colors[i]
                # Enforce hardware color limit whenever plate already has >=1 SKU
                if counts and len(trial_inks) > cap_colors:
                    continue
                trial = {**counts, i: counts.get(i, 0) + 1}
                parts = [boxes[k] for k, n in trial.items() for _ in range(n)]
                if _pack_rows(parts, gap, 176 if len(trial_inks) > 1 else 224) is None:
                    continue
                counts = trial
                plate_inks = trial_inks
                if counts[i] < remaining[i]:
                    again.append(i)
            active = again
        if not counts:
            raise ValueError("单枚外形超过打印区")
        times = min(remaining[i] // n for i, n in counts.items())
        runs.append(dict(
            items=sorted(counts.items()),
            repeat=times,
            colors=sorted(plate_inks),
            color_count=len(plate_inks),
            exceeds_max_colors=len(plate_inks) > cap_colors,
        ))
        for i, n in counts.items():
            remaining[i] -= times * n
    return runs


def reconcile_mix_runs(specs, runs):
    """Build per-SKU reconciliation verifying planned_qty == requested_qty by stable sku_id."""
    totals = [0] * len(specs)
    for run in runs:
        rep = int(run["repeat"])
        for idx, n in run["items"]:
            totals[idx] += int(n) * rep
    summary = []
    for idx, sp in enumerate(specs):
        req = int(sp.get("mix_qty", 1))
        planned = totals[idx]
        summary.append({
            "index": idx,
            "sku_id": str(sp.get("sku_id") or f"sku_{idx + 1}"),
            "name": str(sp.get("mix_name") or f"款式 {idx + 1}"),
            "requested_qty": req,
            "planned_qty": planned,
            "matched": planned == req,
        })
    return summary


def generate_mixed_plate(
    chip_specs: List[Dict[str, Any]],
    printer_profile: str = "elegoo_cc",
    gap_mm: float = 4.0,
    preview_batch: bool = False,
    max_colors_per_plate: int = 4,
) -> Dict[str, Any]:
    """
    Generate a single build plate containing multiple distinct chip specs arranged in a neat grid.
    Merges identical colors into unified slot parts for clean slicer import, while splitting plates
    so no single plate exceeds `max_colors_per_plate` (default 4 for ELEGOO CC2).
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
    for index, sp in enumerate(specs, 1):
        one = {k: v for k, v in sp.items() if k not in ("mix_qty", "mix_name", "sku_id", "tray_label")}
        one["plate_count"] = 1
        one["printer_profile"] = printer_profile
        key = json.dumps(one, sort_keys=True)
        if key not in cache:
            label = f"第 {index} 款「{str(sp.get('mix_name') or '自定义')[:20]}」"
            require_printable_layout(check_chip_printability(one), label)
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
    plans = mixed_runs(boxes, [int(sp.get("mix_qty", 1)) for sp in specs], colors, gap_mm, max_colors=max_colors_per_plate)
    sku_summary = reconcile_mix_runs(specs, plans)
    if not preview_batch and (len(plans) > 1 or plans[0]["repeat"] > 1):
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
            "sku_summary": sku_summary,
            "max_colors_per_plate": int(max_colors_per_plate),
            "reconciled": all(s["matched"] for s in sku_summary),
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
    """One file per distinct plate (respecting 4-color limit), SKU reconciliation manifest, and optional matched tray boxes."""
    chips = body["chips"]
    if body.get("language") == "en":
        chips = [dict(sp, mix_name=sp.get("mix_name") or f"Design {i}") for i, sp in enumerate(chips, 1)]
    max_colors = max(1, min(4, int(body.get("max_colors_per_plate") or 4)))
    include_trays = bool(body.get("include_trays", False))
    tray_fit = str((body.get("tray") or {}).get("fit") or "standard")
    tray_color = str((body.get("tray") or {}).get("color") or "#326C65")
    row_capacity = int((body.get("tray") or {}).get("capacity") or 20)
    thumb_b64 = body.get("thumbnail_png_b64")
    thumb_bytes = base64.b64decode(thumb_b64.split(",")[-1]) if isinstance(thumb_b64, str) and thumb_b64 else None

    plan_stats = generate_mixed_plate(chips, preview_batch=True, max_colors_per_plate=max_colors)["stats"]
    plans = plan_stats["mix_runs"]
    sku_summary = plan_stats["sku_summary"]

    buf = io.BytesIO()
    english = body.get("language") == "en"
    manifest = [
        "=== Chip Studio | Print checklist ===",
        f"ELEGOO CC2 | Up to {max_colors} colors per plate",
        f"Designs: {len(sku_summary)} | Chips: {sum(s['requested_qty'] for s in sku_summary)} | Plates: {sum(p['repeat'] for p in plans)}",
        "", "Plate schedule",
    ] if english else [
        "=== 筹码工坊 · 整套打印与对账清单 ===",
        f"单盘色槽上限：{max_colors} 色（ELEGOO CC2）",
        f"总款式：{len(sku_summary)} 款 · 总枚数：{sum(s['requested_qty'] for s in sku_summary)} 枚 · 共 {sum(p['repeat'] for p in plans)} 盘",
        "",
        "【分盘打印计划】",
    ]
    with zipfile.ZipFile(buf, "w") as archive:
        for number, plan in enumerate(plans, 1):
            group = [dict(chips[i], mix_qty=n) for i, n in plan["items"]]
            res = generate_mixed_plate(group, max_colors_per_plate=max_colors)
            qty = res["stats"]["plate_count"]
            n_col = res["stats"]["color_count"]
            filename = f"plate_{number:02d}_{qty}pcs_{n_col}col_print_{plan['repeat']}x.3mf"
            recipe = dict(body.get("recipe_json") or {}, mixed=True, plateQueue=group)
            data = mesh_to_3mf_bytes(res["verts"], res["tris"], parts=res["parts"],
                model_name=f"ChipStudio_Plate_{number}", slicer_profile=res["slicer_profile"],
                part_colors=res["part_colors"], multicolor=len(res["parts"]) > 1,
                recipe_json=recipe, thumbnail_png=thumb_bytes)
            archive.writestr(filename, data)
            items_txt = "、".join(f"[{chips[i].get('sku_id') or f'sku_{i+1}'}] {chips[i].get('mix_name','')} × {n}" for i, n in plan["items"])
            cols_txt = ", ".join(res["stats"]["plate_colors"])
            manifest.append(f"{filename} | Print x{plan['repeat']} | {n_col} colors ({cols_txt}) | Per plate: " + items_txt.replace("、", ", ") if english else f"{filename}  |  打印 {plan['repeat']} 次  |  {n_col} 色 ({cols_txt})  |  每盘：{items_txt}")

        manifest.append("")
        manifest.append("Quantity check" if english else "【逐款数量对账】")
        for s in sku_summary:
            ok_mark = "OK" if s["matched"] else "MISMATCH"
            manifest.append(f"  - [{s['sku_id']}] {s['name']}: requested {s['requested_qty']} / planned {s['planned_qty']} ({ok_mark})" if english else f"  - [{s['sku_id']}] {s['name']}: 目标 {s['requested_qty']} 枚 / 排盘合计 {s['planned_qty']} 枚 ({ok_mark})")

        if include_trays:
            from core.chip_tray import plan_tray_boxes, export_tray, english_box_line
            tray_plan = plan_tray_boxes(chips, row_capacity=row_capacity, fit=tray_fit)
            manifest.append("")
            manifest.append("Cases" if english else "【配套收纳盒方案】")
            summary = f"{tray_plan['loaded_total']} chips | Capacity: {tray_plan['nominal_capacity']} | Boxes: {len(tray_plan['boxes'])}"
            manifest.append(summary if english else f"装入总枚数：{tray_plan['loaded_total']} 枚 · 标准格总容量：{tray_plan['nominal_capacity']} 枚 · 共 {len(tray_plan['boxes'])} 个盒")
            tray_map_lines = ["Case and slot guide", summary, f"{row_capacity} chips per row", ""] if english else [
                "=== 配套收纳盒与格位对照表 ===",
                f"装入总枚数：{tray_plan['loaded_total']} 枚",
                f"标准格总容量：{tray_plan['nominal_capacity']} 枚（每排标准 {row_capacity} 枚）",
                "",
            ]
            for b in tray_plan["boxes"]:
                box_idx = b["box_index"]
                box_spec = b["representative_spec"]
                engrave_labels = [r["engrave_label"] for r in b["rows"]]
                for lid_flag, suffix in ((False, "base"), (True, "lid")):
                    _, t_bytes = export_tray({
                        "spec": box_spec,
                        "thumbnail_png_b64": thumb_b64,
                        "recipe_json": body.get("recipe_json"),
                        "tray": {
                            "mode": "tray",
                            "labels": engrave_labels,
                            "capacity": b["row_capacity"],
                            "fit": tray_fit,
                            "color": tray_color,
                            "lid": lid_flag,
                            "set": False,
                            "test_ring": False,
                        },
                    })
                    t_name = f"trays/box_{box_idx:02d}_{len(engrave_labels)}rows_{suffix}.3mf"
                    archive.writestr(t_name, t_bytes)
                rows_desc = "、".join(
                    f"第{r['slot_in_box']}格(刻字 {r['engrave_label']}): {r['display_label']} × {r['qty']}枚"
                    for r in b["rows"]
                )
                line = english_box_line(b) if english else f"盒 {box_idx}（{b['group_label']} · {len(b['rows'])} 排 · 装入 {b['loaded_qty']}/{b['nominal_capacity']} 枚 · 含盖宽 {b['lid_width_mm']}mm）：{rows_desc}"
                manifest.append("  " + line)
                tray_map_lines.append(line)
            archive.writestr("trays/tray-mapping.txt", ("\n".join(tray_map_lines)).encode("utf-8-sig"))

        archive.writestr("print-list.txt", ("\n".join(manifest)).encode("utf-8-sig"))
    return "chip_plates.zip", buf.getvalue()
