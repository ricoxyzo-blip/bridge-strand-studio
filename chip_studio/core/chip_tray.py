"""Half-round chip racks with removable covers, calibrated lid tolerances, multi-box planning, and engraved labels."""
import base64
import io
import math
import zipfile

from core.mesh_utils import snap_to_layer

import numpy as np
from shapely import affinity
from shapely.geometry import Point, Polygon, box
from shapely.ops import unary_union

from core.chip_generator import _merge_meshes, build_chip_outline, extrude_geom, generate_chip_model
from core.exporter_3mf import mesh_to_3mf_bytes

# Seven-segment numerals keep the local and browser versions font-independent.
DIGITS = ("abcdef", "bc", "abdeg", "abcdg", "bcfg", "acdfg", "acdefg", "abc", "abcdefg", "abcdfg")
FIT_CLEARANCES = {"tight": 0.15, "standard": 0.25, "loose": 0.38}


def _label(value, x, y, scale=1.0):
    strokes = []
    s = float(scale)
    for i, char in enumerate(str(value)):
        cx = x + (i - (len(str(value)) - 1) / 2) * 4.4 * s
        segments = {
            "a": (-1.3, 2.4, 1.3, 2.4), "g": (-1.3, 0, 1.3, 0), "d": (-1.3, -2.4, 1.3, -2.4),
            "b": (1.3, 0, 1.3, 2.4), "c": (1.3, -2.4, 1.3, 0),
            "f": (-1.3, 0, -1.3, 2.4), "e": (-1.3, -2.4, -1.3, 0),
        }
        for key in DIGITS[int(char)]:
            a, b, c, d = segments[key]
            strokes.append(box(cx + (a - .45) * s, y + (b - .45) * s, cx + (c + .45) * s, y + (d + .45) * s))
    return unary_union(strokes)


def _tier(bottom, top, z0, z1, caps):
    # Shared layer interfaces are omitted. Each transition exposes just the ledge.
    verts, tris = extrude_geom(bottom, z0, z1)
    z = verts[tris, 2]
    mask = np.ptp(z, axis=1) > 0
    if caps:
        mask |= (z == z0).all(axis=1)
    if top is None:
        mask |= (z == z1).all(axis=1)
        return [(verts, tris[mask])]
    ledge = bottom.difference(top)
    v, t = extrude_geom(ledge, z0, z1)
    return [(verts, tris[mask]), (v, t[(v[t, 2] == z1).all(axis=1)])]


def _generate_clicker(body):
    """MX mechanical-switch MakerChip Fidget Clicker (experimental, 100% support-free)."""
    opts = body.get("tray") or {}
    spec = dict(body["spec"], plate_count=1, front_layers=[], back_layers=[])
    chip = generate_chip_model(spec)["stats"]
    diameter, _, thick = chip["bbox_mm"]
    chip_d = max(28.0, min(58.0, float(diameter)))
    fit = str(opts.get("fit") or "standard").lower()
    if fit not in FIT_CLEARANCES:
        fit = "standard"
    clearance = FIT_CLEARANCES[fit]
    subpart = str(opts.get("subpart") or "loaded")
    color = str(opts.get("color") or "#326C65")

    r_out = round(max(chip_d * 0.5 + 2.2, 18.5), 2)
    outer = Point(0, 0).buffer(r_out, resolution=64)
    # Standard Cherry MX switch cutout: 14.0mm nominal + 0.20mm FDM clearance = 14.2mm
    mx_cut = box(-7.1, -7.1, 7.1, 7.1)
    plate_ring = outer.difference(mx_cut)
    inner_r = round(max(12.2, r_out - 2.6), 2)
    skirt_ring = outer.difference(Point(0, 0).buffer(inner_r, resolution=64))
    base_h = 14.8
    base_layers = _tier(plate_ring, skirt_ring, 0.0, 1.6, True) + _tier(skirt_ring, None, 1.6, base_h, False)
    bv, bt = _merge_meshes(base_layers)
    bv, bidx = np.unique(bv.round(6), axis=0, return_inverse=True)
    bt = bidx.reshape(-1)[bt]

    # MX cross-stem bonding adapter cap (printed flat side down, + stem rising up, 0 overhangs!)
    cap_r = round(max(13.5, chip_d * 0.5 - 1.2), 2)
    cap_disc = Point(0, 0).buffer(cap_r, resolution=64)
    stem_pad = 0.05 if fit == "tight" else (0.12 if fit == "standard" else 0.20)
    cw_long = 4.10 + stem_pad
    cw_short = 1.30 + stem_pad
    cross = unary_union([
        box(-cw_long * 0.5, -cw_short * 0.5, cw_long * 0.5, cw_short * 0.5),
        box(-cw_short * 0.5, -cw_long * 0.5, cw_short * 0.5, cw_long * 0.5),
    ])
    hub = Point(0, 0).buffer(3.35, resolution=48).difference(cross)
    cap_h = 5.8
    cap_layers = _tier(cap_disc, hub, 0.0, 1.6, True) + _tier(hub, None, 1.6, cap_h, False)
    cv, ct = _merge_meshes(cap_layers)
    cv, cidx = np.unique(cv.round(6), axis=0, return_inverse=True)
    ct = cidx.reshape(-1)[ct]

    if subpart == "cap":
        parts = {"ScoreTray": (cv, ct)}
        colors = {"ScoreTray": color}
        bbox = [round(cap_r * 2, 2), round(cap_r * 2, 2), cap_h]
    elif subpart == "base":
        parts = {"ScoreTray": (bv, bt)}
        colors = {"ScoreTray": color}
        bbox = [round(r_out * 2, 2), round(r_out * 2, 2), base_h]
    else:
        # Assembled tabletop preview: flip base upright (plate at top), show MX stem stub + floating chip cap
        bv_up = bv.copy()
        bv_up[:, 2] = base_h - bv_up[:, 2]
        bv_up[:, 1] = -bv_up[:, 1]
        cv_up = cv.copy()
        cv_up[:, 2] = base_h + 9.2 - cv_up[:, 2]
        cv_up[:, 1] = -cv_up[:, 1]
        outline, hole, _, _ = build_chip_outline(float(spec.get("diameter_mm", 40)) / 2,
            spec.get("hole_style", "none"), float(spec.get("hole_diameter_mm", 3.6)),
            seg_res=32, outline=spec.get("outline", "circle"))
        shape = outline.difference(hole) if hole is not None else outline
        sv, st_tris = extrude_geom(shape.simplify(0.05), base_h + 9.3, base_h + 9.3 + thick)
        parts = {"ScoreTray": (bv_up, bt), "Cap": (cv_up, ct), "ChipPreview": (sv, st_tris)}
        colors = {"ScoreTray": color, "Cap": "#C99B3B", "ChipPreview": "#EFE8CC"}
        bbox = [round(r_out * 2, 2), round(r_out * 2, 2), round(base_h + 9.3 + thick, 2)]

    stats = dict(
        mode="clicker",
        subpart=subpart,
        bbox_mm=bbox,
        chip_mm=[round(chip_d, 2), round(thick, 3)],
        fit=fit,
        clearance_mm=clearance,
        mx_cutout_mm="14.2 × 14.2",
        experimental=True,
    )
    return dict(parts=parts, part_colors=colors, stats=stats)


def _generate_stand(body):
    """Minimalist 14-degree Collector Display Stand (1-slot or 3-slot terraced, support-free)."""
    opts = body.get("tray") or {}
    spec = dict(body["spec"], plate_count=1, front_layers=[], back_layers=[])
    chip = generate_chip_model(spec)["stats"]
    diameter, length, thick = chip["bbox_mm"]
    chip_d = max(28.0, min(64.0, float(diameter)))
    slots = 3 if int(opts.get("stand_slots", 1)) >= 3 else 1
    fit = str(opts.get("fit") or "standard").lower()
    if fit not in FIT_CLEARANCES:
        fit = "standard"
    clearance = FIT_CLEARANCES[fit]
    color = str(opts.get("color") or "#326C65")
    preview = bool(opts.get("preview", False))

    slot_w = round(thick + max(0.30, clearance * 1.6), 2)
    stand_w = round(max(28.0, chip_d * (0.76 if slots == 3 else 0.72)), 1)
    tilt_deg = 14.0

    def _slot_cut(cx, cy, depth_mm=10.5):
        rect = box(-slot_w * 0.5, 0.0, slot_w * 0.5, depth_mm + 4.0)
        rot = affinity.rotate(rect, -tilt_deg, origin=(0.0, 0.0))
        return affinity.translate(rot, xoff=cx, yoff=cy)

    if slots == 1:
        body_2d = Polygon([(-13.5, 0.0), (14.5, 0.0), (14.5, 14.0), (4.5, 14.5), (-13.5, 8.8)])
        profile = body_2d.buffer(-1.2).buffer(1.2)
        profile = profile.difference(_slot_cut(-1.0, 3.6, 11.0))
        slot_centers = [(-1.0, 3.6)]
        depth_mm = 28.0
        height_mm = 14.5
    else:
        step1 = Polygon([(-27.0, 0.0), (-6.0, 0.0), (-6.0, 12.5), (-27.0, 9.2)])
        step2 = Polygon([(-9.0, 0.0), (11.0, 0.0), (11.0, 21.5), (-9.0, 18.2)])
        step3 = Polygon([(8.0, 0.0), (28.0, 0.0), (28.0, 30.5), (8.0, 27.2)])
        profile = unary_union([step1, step2, step3]).buffer(-1.0).buffer(1.0)
        slot_centers = [(-17.0, 3.5), (1.0, 12.2), (18.5, 21.0)]
        cuts = unary_union([_slot_cut(cx, cy, 11.0) for cx, cy in slot_centers])
        profile = profile.difference(cuts)
        depth_mm = 55.0
        height_mm = 30.5

    # Extrude 2D side profile (x=depth, y=height) along stand width, then cyclic-swap (x,y,z)->(z,x,y)
    # Cyclic permutation has det = +1, preserving strict outward CCW normals with Z=0 flat on desk!
    v_raw, t_raw = extrude_geom(profile, -stand_w * 0.5, stand_w * 0.5)
    v = v_raw[:, [2, 0, 1]]
    verts, idx = np.unique(v.round(6), axis=0, return_inverse=True)
    tris = idx.reshape(-1)[t_raw]

    parts = {"ScoreTray": (verts, tris)}
    colors = {"ScoreTray": color}
    if preview:
        outline, hole, _, _ = build_chip_outline(float(spec.get("diameter_mm", 40)) / 2,
            spec.get("hole_style", "none"), float(spec.get("hole_diameter_mm", 3.6)),
            seg_res=28, outline=spec.get("outline", "circle"))
        shape = outline.difference(hole) if hole is not None else outline
        sv0, st0 = extrude_geom(shape.simplify(0.05), -thick * 0.5, thick * 0.5)
        # Chip initially lies in XY; map chip plane to stand XZ plane tilted back 14 deg
        rad = np.radians(tilt_deg)
        c_ang, s_ang = np.cos(rad), np.sin(rad)
        r_bottom = -outline.bounds[1]
        chip_meshes = []
        for cx, cy in slot_centers:
            # Local chip coords: X_chip -> X_stand, Y_chip -> up along tilt, Z_chip -> slot thickness
            px = sv0[:, 0]
            py_local = sv0[:, 2]
            pz_local = sv0[:, 1] + r_bottom
            y_world = cx + py_local * c_ang + pz_local * s_ang
            z_world = cy - py_local * s_ang + pz_local * c_ang
            cv = np.column_stack([px, y_world, z_world]).astype(np.float32)
            # Check orientation: (x, y, z) -> (x, z, y) flips sign, so reverse winding once
            chip_meshes.append((cv, st0[:, ::-1]))
        parts["ChipPreview"] = _merge_meshes(chip_meshes)
        colors["ChipPreview"] = "#EFE8CC"

    stats = dict(
        mode="stand",
        stand_slots=slots,
        bbox_mm=[round(stand_w, 2), round(depth_mm, 2), round(height_mm, 2)],
        chip_mm=[round(chip_d, 2), round(thick, 3)],
        slot_width_mm=slot_w,
        fit=fit,
        clearance_mm=clearance,
    )
    return dict(parts=parts, part_colors=colors, stats=stats)


def _normalize_engrave_labels(raw_labels):
    """Map arbitrary labels (including Chinese rosters or codes like NO.004) to printable 1-4 digit engravings + mapping."""
    engrave = []
    mapping = []
    for idx, raw in enumerate(raw_labels):
        txt = str(raw if raw is not None else "").strip()
        if txt.isascii() and txt.isdigit() and 1 <= len(txt) <= 4:
            code = txt
            mapped = False
        else:
            code = str(idx + 1)
            mapped = True
        engrave.append(code)
        mapping.append({"slot": idx + 1, "engrave": code, "display": txt or code, "mapped": mapped})
    return engrave, mapping


def plan_tray_boxes(chip_specs, row_capacity=20, fit="standard"):
    """Plan balanced, bed-safe physical tray boxes for a full-set manifest.

    - Groups incompatible chip geometries (outline / diameter / thickness / hole / emboss) into separate box groups.
    - Splits any SKU with qty > row_capacity across multiple rows (e.g. 35 -> 20 + 15).
    - Computes exact max_rows_per_box so lid width <= 224mm (ELEGOO CC2 safe margin).
    - Balances multi-box splits evenly (e.g. 6 rows when max=5 -> 3 + 3 instead of 5 + 1).
    - Assigns numeric slot engravings for Chinese / non-numeric labels while keeping full slot mapping.
    """
    specs = chip_specs or []
    cap = max(1, min(20, int(row_capacity or 20)))
    fit_key = str(fit or "standard").lower()
    if fit_key not in FIT_CLEARANCES:
        fit_key = "standard"
    clearance = FIT_CLEARANCES[fit_key]
    wall = 2.0
    lid_extra = round(2.0 * (wall + clearance), 2)

    groups = {}
    group_order = []
    for idx, sp in enumerate(specs):
        qty = max(1, int(sp.get("mix_qty", 1)))
        outline = str(sp.get("outline") or "circle")
        diam = round(float(sp.get("diameter_mm", 40.0)), 1)
        thick = round(float(sp.get("thickness_mm", 3.0)), 2)
        hole = str(sp.get("hole_style") or "none")
        craft = str(sp.get("craft_mode") or "flush")
        cav = str(sp.get("cavity_mode") or "none")
        gkey = (outline, diam, thick, hole, craft, cav)
        if gkey not in groups:
            probe = dict(sp, plate_count=1, front_layers=[], back_layers=[])
            st = generate_chip_model(probe)["stats"]
            bw, bl, bt = st["bbox_mm"]
            r = bw / 2.0 + 0.6
            pitch = 2.0 * r + wall
            max_rows = max(1, min(6, int((224.0 - lid_extra - wall) // pitch)))
            groups[gkey] = {
                "key": gkey,
                "label": f"{outline} {diam:g}×{bt:g}mm",
                "representative_spec": probe,
                "pitch": pitch,
                "max_rows": max_rows,
                "rows": [],
            }
            group_order.append(gkey)
        display_lbl = str(sp.get("tray_label") or sp.get("mix_name") or f"款式{idx + 1}").strip()
        sku_id = str(sp.get("sku_id") or f"sku_{idx + 1}")
        rem = qty
        part_num = 1
        while rem > 0:
            take = min(cap, rem)
            groups[gkey]["rows"].append({
                "sku_id": sku_id,
                "display_label": display_lbl,
                "qty": take,
                "part_index": part_num,
            })
            rem -= take
            part_num += 1

    boxes = []
    box_index = 1
    loaded_total = 0
    nominal_total = 0
    for gkey in group_order:
        g = groups[gkey]
        rows = g["rows"]
        total_rows = len(rows)
        max_rows = g["max_rows"]
        num_boxes = max(1, math.ceil(total_rows / max_rows))
        # Balanced distribution (e.g., 6 rows across 2 boxes -> 3 + 3; 7 rows across 2 -> 4 + 3)
        base_n, extra_n = divmod(total_rows, num_boxes)
        cursor = 0
        for bi in range(num_boxes):
            take_rows = base_n + (1 if bi < extra_n else 0)
            chunk = rows[cursor:cursor + take_rows]
            cursor += take_rows
            raw_lbls = [r["display_label"] for r in chunk]
            engrave_lbls, _ = _normalize_engrave_labels(raw_lbls)
            box_rows = []
            for si, (r_info, eng) in enumerate(zip(chunk, engrave_lbls), 1):
                box_rows.append({
                    **r_info,
                    "slot_in_box": si,
                    "engrave_label": eng,
                    "label_mapped": eng != r_info["display_label"],
                })
            box_w = round(len(box_rows) * g["pitch"] + wall, 2)
            lid_w = round(box_w + lid_extra, 2)
            loaded = sum(r["qty"] for r in box_rows)
            nom = len(box_rows) * cap
            loaded_total += loaded
            nominal_total += nom
            boxes.append({
                "box_index": box_index,
                "group_label": g["label"],
                "representative_spec": g["representative_spec"],
                "row_count": len(box_rows),
                "row_capacity": cap,
                "loaded_qty": loaded,
                "nominal_capacity": nom,
                "base_width_mm": box_w,
                "lid_width_mm": lid_w,
                "fits_cc2": lid_w <= 224.0,
                "rows": box_rows,
            })
            box_index += 1

    return {
        "group_count": len(group_order),
        "box_count": len(boxes),
        "total_rows": sum(b["row_count"] for b in boxes),
        "loaded_total": loaded_total,
        "nominal_capacity": nominal_total,
        "row_capacity": cap,
        "fit": fit_key,
        "boxes": boxes,
    }


def generate_tray(body):
    opts = body["tray"]
    mode = str(opts.get("mode") or "tray").lower()
    if mode == "clicker":
        return _generate_clicker(body)
    if mode == "stand":
        return _generate_stand(body)
    raw_labels = [str(v) for v in opts["labels"]]
    count = int(opts["capacity"])
    if not 1 <= len(raw_labels) <= 6 or not 1 <= count <= 20:
        raise ValueError("请选择 1 至 6 格，每格 1 至 20 枚")
    labels, slot_mapping = _normalize_engrave_labels(raw_labels)
    spec = dict(body["spec"], plate_count=1, front_layers=[], back_layers=[])
    chip = generate_chip_model(spec)["stats"]
    diameter, length, thick = chip["bbox_mm"]
    if spec.get("craft_mode") == "emboss":
        layer = chip["slicer_profile"]["layer_height"]
        thick = chip["body_thickness_mm"] + snap_to_layer(float(spec.get("relief_height_mm", .2)), layer)
    stack = float(opts.get("stack") or count * thick)
    if not count * 1.5 <= stack <= count * 9:
        raise ValueError("请填写一整排筹码的实测总厚度")
    wall = 2.0
    r = diameter / 2 + .6
    pitch = 2*r + wall
    width = len(labels)*pitch + wall
    span = round(stack + 1.2, 2)
    depth = span + 2*wall
    flat = spec.get("outline", "circle") != "circle"
    height = (float(spec.get("diameter_mm", 40))/2 + 1.8 if flat else r) + 2
    lid = bool(opts.get("lid", False))
    test_ring = bool(opts.get("test_ring", False))
    fit = str(opts.get("fit") or "standard").lower()
    if fit not in FIT_CLEARANCES:
        fit = "standard"
    clearance = FIT_CLEARANCES[fit]
    lid_extra = round(2 * (wall + clearance), 2)
    if width + lid_extra > 224:
        raise ValueError("含盖宽度超过 224 mm，请减少排数")
    closed_height = round(2 + length + 1.6 + 2, 2)
    xs = [(i-(len(labels)-1)/2)*pitch for i in range(len(labels))]
    if test_ring:
        # 10mm quick-print tolerance test collar (exact mating skirt + 0.35mm anti-elephant-foot lead-in).
        height = 10.0
        width = round(width + lid_extra, 2)
        depth = round(depth + lid_extra, 2)
        outer = box(-width/2, -depth/2, width/2, depth/2).buffer(-2).buffer(2)
        skirt = outer.difference(outer.buffer(-wall))
        mouth = outer.difference(outer.buffer(-(wall - 0.35)))
        layers = _tier(skirt, mouth, 0, 8.8, True)
        layers += _tier(mouth, None, 8.8, height, False)
    elif lid:
        # Print upside down. Calibrated clearance skirt overlaps end walls by 10 mm with 0.35mm mouth lead-in.
        height = round(closed_height - height + 10, 2)
        width = round(width + lid_extra, 2)
        depth = round(depth + lid_extra, 2)
        outer = box(-width/2, -depth/2, width/2, depth/2).buffer(-2).buffer(2)
        shoulder = outer.difference(outer.buffer(-(wall + 0.9)))
        skirt = outer.difference(outer.buffer(-wall))
        mouth = outer.difference(outer.buffer(-(wall - 0.35)))
        layers = _tier(outer, shoulder, 0, 2, True)
        layers += _tier(shoulder, skirt, 2, height - 10, False)
        layers += _tier(skirt, mouth, height - 10, height - 1.2, False)
        layers += _tier(mouth, None, height - 1.2, height, False)
    else:
        block = box(-width/2, 0, width/2, height)
        grooves = unary_union([box(x-r, 2, x+r, height+1) if flat else
                               Point(x, height).buffer(r, resolution=64) for x in xs])
        profile = block.difference(grooves)
        end = profile.union(block.intersection(grooves))
        # Leave a solid sill below each thumb scoop, clear of the engraving.
        scoop = min(11, height-10, r*.65)
        end = end.difference(unary_union([Point(x, height).buffer(scoop, resolution=32) for x in xs]))
        sill_h = max(9.0, height - scoop)
        lbl_scale = 1.22 if (flat and pitch >= 48 and sill_h >= 11.5) else 1.0
        lbl_y = round(min(6.4, max(4.8, sill_h * 0.48)), 2) if lbl_scale > 1.0 else 5.0
        text = unary_union([_label(label, x, lbl_y, scale=lbl_scale) for label, x in zip(labels, xs)])
        # Extrude the XZ section along the row, with a closed wall at each end.
        layers = []
        for front in (False, True):
            section = _tier(end, profile, -depth/2, -span/2, not front)
            v, t = extrude_geom(profile, -span/2, 0)
            section.append((v, t[np.ptp(v[t, 2], axis=1) > 0]))
            if front:
                v, t = extrude_geom(end.difference(text), -depth/2, 0)
                section.append((v, t[(v[t, 2] == -depth/2).all(axis=1)]))
                v, t = extrude_geom(text, -depth/2, -depth/2+.6)
                section.append((v, t[~(v[t, 2] == -depth/2).all(axis=1), ::-1]))
            v, t = _merge_meshes(section)
            v = v[:, [0, 2, 1]]
            if front:
                t = t[:, ::-1]
            else:
                v[:, 1] *= -1
            layers.append((v, t))
    v, t = _merge_meshes(layers)
    verts, idx = np.unique(v.round(6), axis=0, return_inverse=True)
    tris = idx.reshape(-1)[t]
    name = "ScoreTray"
    parts = {name: (verts, tris)}
    tray_color = str(opts.get("color") or "#326C65")
    colors = {name: tray_color}
    stats = dict(bbox_mm=[round(width, 2), round(depth, 2), round(height, 2)],
                 closed_height=closed_height, span=span, chip_mm=[diameter, round(thick, 3)],
                 lug=spec.get("hole_style") == "outer_lug", capacity=count * len(labels),
                 fit=fit, clearance_mm=clearance, slot_mapping=slot_mapping,
                 engrave_labels=labels)
    if opts.get("preview") and not lid and not test_ring:
        # Send one upright silhouette. Repeat it locally, never in the print file.
        outline, hole, _, _ = build_chip_outline(float(spec.get("diameter_mm", 40))/2,
            spec.get("hole_style", "none"), float(spec.get("hole_diameter_mm", 3.6)),
            seg_res=24, outline=spec.get("outline", "circle"))
        shape = outline.difference(hole) if hole is not None else outline
        step = stack/count
        v, t = extrude_geom(shape.simplify(.05), 0, step - min(.12, step*.05))
        v[:, 1] += 2 - outline.bounds[1]
        parts["Sample"] = (v[:, [0, 2, 1]], t[:, ::-1])
        colors["Sample"] = "#EFE8CC"
        # Face markings help identify each row even when the tray is full.
        face_z = 2 - outline.bounds[1]
        ring = Point(0, face_z).buffer(min(r*.72, 14), resolution=40)
        rim = ring.difference(ring.buffer(-.85))
        badges = []
        for x, label in zip(xs, labels):
            v, t = extrude_geom(rim.union(_label(label, 0, face_z)), -stack/2-.05, -stack/2)
            v[:, 0] += x
            badges.append((v[:, [0, 2, 1]], t[:, ::-1]))
        parts["Badges"] = _merge_meshes(badges)
        colors["Badges"] = "#FFF5D6"
        stats.update(xs=xs, spacing=step)
    return dict(parts=parts, part_colors=colors, stats=stats)


def english_box_line(box):
    rows = ", ".join(f"Slot {r['slot_in_box']} (engraving {r['engrave_label']}): {r['display_label']} x {r['qty']}" for r in box["rows"])
    return (f"Box {box['box_index']} ({box['group_label']} | Rows: {len(box['rows'])} | "
            f"{box['loaded_qty']}/{box['nominal_capacity']} chips | width with lid {box['lid_width_mm']} mm): {rows}")


def export_tray(body):
    thumb_b64 = body.get("thumbnail_png_b64")
    thumb_bytes = base64.b64decode(thumb_b64.split(",")[-1]) if isinstance(thumb_b64, str) and thumb_b64 else None
    tray_opts = body.get("tray") or {}
    mode = str(tray_opts.get("mode") or "tray").lower()
    nozzle = float(body["spec"].get("nozzle_mm", 0.4))
    if mode == "clicker":
        if tray_opts.get("set"):
            data = io.BytesIO()
            with zipfile.ZipFile(data, "w") as archive:
                for sub in ("base", "cap"):
                    archive.writestr(*export_tray(dict(body, tray=dict(tray_opts, subpart=sub, set=False))))
            return f"makerchip_clicker_{int(round(float(body['spec'].get('diameter_mm', 40))))}mm.zip", data.getvalue()
        sub = str(tray_opts.get("subpart") or "base")
        if sub == "loaded":
            sub = "base"
        result = _generate_clicker(dict(body, tray=dict(tray_opts, subpart=sub)))
        v, t = result["parts"]["ScoreTray"]
        profile = dict(nozzle_mm=nozzle, layer_height=nozzle/2, initial_layer_print_height=nozzle/2,
                       filament_color=result["part_colors"]["ScoreTray"], brim_type="no_brim", wall_loops=3,
                       sparse_infill_density="20%", ironing_type="no ironing")
        data = mesh_to_3mf_bytes(v, t, model_name=f"Clicker_{sub}", parts=result["parts"],
                                 slicer_profile=profile, recipe_json=body.get("recipe_json"),
                                 thumbnail_png=thumb_bytes)
        return f"makerchip_clicker_{sub}.3mf", data
    if mode == "stand":
        slots = 3 if int(tray_opts.get("stand_slots", 1)) >= 3 else 1
        result = _generate_stand(dict(body, tray=dict(tray_opts, preview=False)))
        v, t = result["parts"]["ScoreTray"]
        profile = dict(nozzle_mm=nozzle, layer_height=nozzle/2, initial_layer_print_height=nozzle/2,
                       filament_color=result["part_colors"]["ScoreTray"], brim_type="no_brim", wall_loops=3,
                       sparse_infill_density="15%", ironing_type="no ironing")
        data = mesh_to_3mf_bytes(v, t, model_name=f"ChipStand_{slots}", parts=result["parts"],
                                 slicer_profile=profile, recipe_json=body.get("recipe_json"),
                                 thumbnail_png=thumb_bytes)
        return f"chip_display_stand_{slots}slot.3mf", data
    if tray_opts.get("multi_box_chips"):
        chips = tray_opts["multi_box_chips"]
        if body.get("language") == "en":
            chips = [dict(sp, mix_name=sp.get("mix_name") or f"Design {i}") for i, sp in enumerate(chips, 1)]
        plan = plan_tray_boxes(chips, row_capacity=int(tray_opts.get("capacity") or 20), fit=str(tray_opts.get("fit") or "standard"))
        data = io.BytesIO()
        english = body.get("language") == "en"
        map_lines = [
            "=== Case and slot guide ===",
            f"{plan['loaded_total']} chips | Capacity: {plan['nominal_capacity']} | Boxes: {plan['box_count']}", ""
        ] if english else [
            "=== 配套收纳盒与格位对照表 ===",
            f"装入总枚数：{plan['loaded_total']} 枚 · 标准格总容量：{plan['nominal_capacity']} 枚 · 共 {plan['box_count']} 个盒",
            "",
        ]
        with zipfile.ZipFile(data, "w") as archive:
            for b in plan["boxes"]:
                eng = [r["engrave_label"] for r in b["rows"]]
                for lid_flag, suf in ((False, "base"), (True, "lid")):
                    _, raw_bytes = export_tray(dict(
                        body,
                        spec=b["representative_spec"],
                        tray=dict(tray_opts, labels=eng, capacity=b["row_capacity"], lid=lid_flag, set=False, test_ring=False, multi_box_chips=None),
                    ))
                    archive.writestr(f"box_{b['box_index']:02d}_{len(eng)}rows_{suf}.3mf", raw_bytes)
                row_txt = "、".join(f"第{r['slot_in_box']}格(刻字 {r['engrave_label']}): {r['display_label']}×{r['qty']}枚" for r in b["rows"])
                map_lines.append(english_box_line(b) if english else f"盒 {b['box_index']}（{b['group_label']} · {len(b['rows'])} 排 · 装入 {b['loaded_qty']}/{b['nominal_capacity']} 枚 · 含盖宽 {b['lid_width_mm']}mm）：{row_txt}")
            archive.writestr("tray-mapping.txt", ("\n".join(map_lines)).encode("utf-8-sig"))
        return f"chip_boxes_{plan['box_count']}x_{plan['loaded_total']}pcs.zip", data.getvalue()
    if tray_opts.get("set"):
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w") as archive:
            for lid in (False, True):
                archive.writestr(*export_tray(dict(body, tray=dict(tray_opts, lid=lid, set=False, test_ring=False))))
        return "chip_box_{}x{}.zip".format(len(tray_opts["labels"]), tray_opts["capacity"]), data.getvalue()
    result = generate_tray(dict(body, tray=dict(tray_opts, preview=False)))
    v, t = result["parts"]["ScoreTray"]
    profile = dict(nozzle_mm=nozzle, layer_height=nozzle/2, initial_layer_print_height=nozzle/2,
                   filament_color=result["part_colors"]["ScoreTray"], brim_type="no_brim", wall_loops=3,
                   sparse_infill_density="15%", ironing_type="no ironing")
    data = mesh_to_3mf_bytes(v, t, model_name="ScoreTray", parts=result["parts"],
                             slicer_profile=profile, recipe_json=body.get("recipe_json"),
                             thumbnail_png=thumb_bytes)
    if tray_opts.get("test_ring"):
        kind = "fit_test_ring"
    else:
        kind = "lid" if tray_opts.get("lid") else "tray"
    return f"{kind}_{len(tray_opts['labels'])}x{tray_opts['capacity']}.3mf", data
