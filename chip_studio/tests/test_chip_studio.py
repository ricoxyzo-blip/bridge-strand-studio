"""Automated verification suite for Chip Studio core geometry, printability, and 3MF/STL exports."""
from __future__ import annotations
import io
import json
import os
import sys
import zipfile
import xml.etree.ElementTree as ET

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from core.chip_presets import default_chip_spec, RIM_STYLES, INNER_RING_STYLES, HOLE_STYLES, CRAFT_MODES
from core.chip_generator import layers_to_shapely
from core.chip_generator import generate_chip_model, _pack_rows, repeat_plan, _framed_rim, build_chip_outline, build_rim_patterns, build_inner_ring_pattern
from core.chip_plate import generate_mixed_plate, mixed_runs, export_mix_zip
from core.chip_printability import check_chip_printability, auto_fix_layers
from core.exporter_3mf import mesh_to_3mf_bytes
from core.mesh_utils import mesh_to_stl_bytes


def rect_layer(slot: int, x0: float, y0: float, x1: float, y1: float):
    return {"slot": slot, "paths": [{"outer": [[x0, y0], [x1, y0], [x1, y1], [x0, y1]], "holes": []}]}


def main():
    # One stroke per character: nozzle changes must always start from the source.
    strokes = rect_layer(1, -1, -2, -.7, 2)
    strokes["paths"] += rect_layer(1, .7, -2, 1, 2)["paths"]
    strokes["cjk"] = dict(mode="straight", track=[-.5, .5])
    def lettering(nozzle):
        return layers_to_shapely([strokes], nozzle)[0][1]
    fine, coarse = lettering(.2), lettering(.4)
    assert coarse.area > fine.area and len(coarse.geoms) == 2
    assert coarse.geoms[0].distance(coarse.geoms[1]) > fine.geoms[0].distance(fine.geoms[1])
    assert lettering(.2).equals(fine)
    neighbour = rect_layer(1, 1.7, -2, 2, 2)
    a, b = layers_to_shapely([strokes, neighbour], .4)
    assert a[1].distance(b[1]) >= .3
    assert b[1].equals(layers_to_shapely([neighbour])[0][1])

    bad = dict(default_chip_spec(), front_layers=[rect_layer(1, 14, 1, 21, 3)])
    for run, reason in [
        (lambda: export_mix_zip({"chips": [default_chip_spec(), bad]}), "第 2 款"),
        (lambda: mixed_runs([(-20, -20, 20, 20)], [1], [set("abcde")]), "5 色"),
    ]:
        try:
            run()
        except ValueError as exc:
            assert reason in str(exc), str(exc)
        else:
            raise AssertionError(reason)

    # An oversized decorative fill is expected. A real overflow on top is not.
    plaque = dict(default_chip_spec(), outline="plaque")
    decor = [dict(rect_layer(0, -14, -10, 14, 10), role="window"),
             dict(rect_layer(1, -33, -33, 0, 0), role="field"),
             dict(rect_layer(1, 29, 0, 31, 2), role="pattern")]
    for left, expected in [(0, "pass"), (31, "fail")]:
        plaque["front_layers"] = [rect_layer(1, left, -6, left+5, -3), *decor]
        checks = check_chip_printability(plaque)["front"]["checks"]
        assert next(c["level"] for c in checks if c["id"] == "margin") == expected
    plaque["front_layers"] = decor
    stats = generate_chip_model(plaque)["stats"]
    assert stats["single_size_mm"] == [64.53, 43.6]
    assert len(stats["used_colors"]) == stats["color_count"]
    print("1) Testing all rim / inner-ring / hole / craft combinations...")
    for rs in RIM_STYLES:
        spec = default_chip_spec()
        spec["rim_style"] = rs["id"]
        spec["front_layers"] = [rect_layer(3, -5, -3, 5, 3)]
        spec["back_layers"] = [rect_layer(2, -4, -4, 4, 4)]
        res = generate_chip_model(spec)
        assert len(res["tris"]) > 500, f"rim={rs['id']} produced too few tris"
        assert abs(res["verts"][:, 2].min()) < 1e-4, f"rim={rs['id']} bottom not at Z=0"
        assert abs(res["stats"]["bbox_mm"][2] - 3.0) < 0.02, f"rim={rs['id']} height mismatch"
    print("   PASS: 5 rim styles")

    for ir in INNER_RING_STYLES:
        spec = default_chip_spec()
        spec["inner_ring_style"] = ir["id"]
        res = generate_chip_model(spec)
        assert len(res["tris"]) > 300
    print("   PASS: 5 inner-ring styles")

    for hs in HOLE_STYLES:
        spec = default_chip_spec()
        spec["hole_style"] = hs["id"]
        res = generate_chip_model(spec)
        if hs["id"] == "outer_lug":
            assert res["stats"]["bbox_mm"][1] > 44.0, f"outer_lug expected taller Y, got {res['stats']['bbox_mm']}"
        else:
            assert abs(res["stats"]["bbox_mm"][0] - 40.0) < 0.3
            assert abs(res["stats"]["bbox_mm"][1] - 40.0) < 0.3
    print("   PASS: 3 hole styles (inner_hole, outer_lug, none)")

    for cm in CRAFT_MODES:
        spec = default_chip_spec()
        spec["craft_mode"] = cm["id"]
        spec["front_layers"] = [rect_layer(3, -5, -5, 5, 5)]
        res = generate_chip_model(spec)
        if cm["id"] == "emboss":
            assert res["stats"]["bbox_mm"][2] >= 3.19, f"emboss expected raised Z, got {res['stats']['bbox_mm']}"
        else:
            assert abs(res["stats"]["bbox_mm"][2] - 3.0) < 0.02
    print("   PASS: 3 craft modes (flush, emboss, deboss)")

    print("1b) Testing eco vs full solid core, keyring collar & 1-yuan coin cavity...")
    sp_eco = default_chip_spec(); sp_eco["rim_mode"] = "eco"; sp_eco["front_layers"] = [rect_layer(1, -5, -5, 5, 5)]
    sp_full = default_chip_spec(); sp_full["rim_mode"] = "full"; sp_full["front_layers"] = [rect_layer(1, -5, -5, 5, 5)]
    r_eco = generate_chip_model(sp_eco)
    r_full = generate_chip_model(sp_full)
    assert r_eco["stats"]["core_diameter_mm"] >= 39.8, r_eco["stats"]["core_diameter_mm"]
    assert r_full["stats"]["core_diameter_mm"] >= 37.5, r_full["stats"]["core_diameter_mm"]
    assert r_eco["stats"]["print_estimate"]["eco_swaps"] < r_full["stats"]["print_estimate"]["full_swaps"], (r_eco["stats"]["print_estimate"], r_full["stats"]["print_estimate"])
    sp_hole = default_chip_spec(); sp_hole["hole_style"] = "inner_hole"; sp_hole["rim_style"] = "segments"
    r_hole = generate_chip_model(sp_hole)
    assert r_hole["stats"]["hole_reinforced"], "Expected reinforced single-color collar around inner_hole"
    sp_coin = default_chip_spec(); sp_coin["cavity_mode"] = "coin"
    r_coin = generate_chip_model(sp_coin)
    assert r_coin["stats"]["bbox_mm"][2] >= 3.99, f"coin should auto-bump thickness >= 4.0mm, got {r_coin['stats']['bbox_mm']}"
    assert r_coin["stats"]["cavity_mode"] == "coin" and r_coin["stats"]["nfc_pause_layer"] is not None
    print(f"   PASS: eco swaps={r_eco['stats']['print_estimate']['eco_swaps']} < full swaps={r_full['stats']['print_estimate']['full_swaps']}, hole_reinforced=True, coin pause L{r_coin['stats']['nfc_pause_layer']}")

    print("1c) Testing bundled free fonts & ring circular text...")
    from core.chip_text import FONT_PRESETS, render_text_vector_paths
    for fp in FONT_PRESETS:
        p = render_text_vector_paths("100", font_id=fp["id"], mode="straight", target_width_mm=16.0)
        assert len(p) > 0, f"Bundled font {fp['id']} failed to render"
    p_ring = render_text_vector_paths("ELEGOO MAKER 2026", font_id="harmony", mode="ring", target_width_mm=19.0)
    assert len(p_ring) >= 8, f"Expected ring text polygons, got {len(p_ring)}"
    print(f"   PASS: all {len(FONT_PRESETS)} bundled free fonts & ring mode render cleanly")

    print("1d) Testing round fillet + V-groove + five_band + accent_bars + 1.2/0.6/1.2 preset...")
    sp_ref = default_chip_spec()
    sp_ref.update({
        "diameter_mm": 40.0,
        "thickness_mm": 3.0,
        "inlay_depth_mm": 1.2,
        "rim_width_mm": 5.5,
        "rim_style": "five_band",
        "rim_count": 5,
        "rim_mode": "eco",
        "inner_ring_style": "accent_bars",
        "hole_style": "inner_hole",
        "hole_diameter_mm": 3.2,
        "edge_profile": "round",
        "chamfer_mm": 0.6,
        "inner_groove_mm": 0.5,
        "palette": ["#1F2227", "#E06A26", "#F4F2EC"],
        "slot_map": {"base": 0, "core": 2, "rim_a": 2, "rim_b": 0, "inner_ring": 1},
        "front_layers": [rect_layer(1, -6, -6, 6, 6)],
        "back_layers": [rect_layer(2, -7, -3, 7, 3)],
    })
    r_ref = generate_chip_model(sp_ref)
    assert r_ref["stats"]["core_z_mm"] == [1.2, 1.8], r_ref["stats"]["core_z_mm"]
    assert r_ref["stats"]["edge_profile"] == "round"
    assert abs(r_ref["stats"]["inner_groove_mm"] - 0.5) < 1e-4
    assert r_ref["stats"]["hole_reinforced"]
    for pn, (pv, pt) in r_ref["parts"].items():
        v0, v1, v2 = pv[pt[:, 0]], pv[pt[:, 1]], pv[pt[:, 2]]
        vol = float(np.sum(np.einsum("ij,ij->i", v0, np.cross(v1, v2))) / 6.0)
        assert vol > 0.0, f"five_band round+groove part {pn} has non-positive volume {vol}"
    print(f"   PASS: five_band round+groove (core={r_ref['stats']['core_z_mm']}, parts={len(r_ref['parts'])}, positive volume)")

    print("2) Testing NFC internal cavity & batch tiling (1/4/8/12)...")
    spec_nfc = default_chip_spec()
    spec_nfc["nfc_slot"] = True
    res_nfc = generate_chip_model(spec_nfc)
    assert res_nfc["stats"]["nfc_pause_z_mm"] is not None
    assert 1.0 <= res_nfc["stats"]["nfc_pause_z_mm"] <= 2.2

    for cnt in (1, 4, 8, 12):
        sp = default_chip_spec()
        sp["plate_count"] = cnt
        r = generate_chip_model(sp)
        assert r["stats"]["bed_fit"], f"plate_count={cnt} should fit CC2 256mm bed"
    print("   PASS: NFC cavity & batch tiling fit CC2 256x256mm")

    print("3) Testing printability checker & one-click auto-fix...")
    # Thin stroke (0.28mm wide < 0.50mm CC2 first-layer threshold) + tiny speck (< 0.5mm^2) + overflow
    bad_spec = default_chip_spec()
    bad_spec["front_layers"] = [
        {"slot": 3, "paths": [
            {"outer": [[-6, 0], [6, 0], [6, 0.28], [-6, 0.28]], "holes": []},   # thin line
            {"outer": [[2, 2], [2.4, 2], [2.4, 2.4], [2, 2.4]], "holes": []},  # 0.16 mm^2 speck
        ]}
    ]
    bad_spec["back_layers"] = [rect_layer(3, -15, -15, 15, 15)]  # exceeds safe_r
    rep = check_chip_printability(bad_spec)
    assert rep["status"] == "fail", f"Expected fail, got {rep['status']}"
    assert rep["recommend_arachne"], "Expected recommend_arachne=True on thin stroke"
    f_ids = {c["id"]: c["level"] for c in rep["front"]["checks"]}
    assert f_ids["stroke"] == "fail", f"Expected stroke fail, got {f_ids}"
    assert f_ids["island"] == "fail", f"Expected island fail, got {f_ids}"
    b_ids = {c["id"]: c["level"] for c in rep["back"]["checks"]}
    assert b_ids["margin"] == "fail", f"Expected margin fail, got {b_ids}"

    # Apply one-click auto-fix: clean_islands + thicken + fit_safe
    fixed_front = auto_fix_layers(bad_spec["front_layers"], "clean_islands", nozzle_mm=0.4, safe_r=rep["safe_radius_mm"])
    fixed_front = auto_fix_layers(fixed_front, "thicken", nozzle_mm=0.4, safe_r=rep["safe_radius_mm"])
    fixed_back = auto_fix_layers(bad_spec["back_layers"], "fit_safe", nozzle_mm=0.4, safe_r=rep["safe_radius_mm"])
    fixed_spec = dict(bad_spec, front_layers=fixed_front, back_layers=fixed_back)
    rep2 = check_chip_printability(fixed_spec)
    f2_ids = {c["id"]: c["level"] for c in rep2["front"]["checks"]}
    b2_ids = {c["id"]: c["level"] for c in rep2["back"]["checks"]}
    assert f2_ids["island"] == "pass", f"Expected island pass after fix, got {f2_ids}"
    assert f2_ids["stroke"] != "fail", f"Expected stroke no longer fail after thicken, got {f2_ids}"
    assert b2_ids["margin"] == "pass", f"Expected margin pass after fit_safe, got {b2_ids}"
    print("   PASS: printability detection & one-click auto-fix")

    print("4) Testing multicolor .3MF & .STL export integrity...")
    exp_spec = default_chip_spec()
    exp_spec["front_layers"] = [rect_layer(3, -6, -4, 6, 4)]
    exp_spec["back_layers"] = [rect_layer(2, -5, -5, 5, 5)]
    exp_spec["plate_count"] = 4
    model = generate_chip_model(exp_spec)
    slicer_prof = dict(model["slicer_profile"], wall_generator="arachne", detect_thin_wall=1)
    b3mf = mesh_to_3mf_bytes(
        model["verts"],
        model["tris"],
        model_name="ChipStudio_Test",
        slicer_profile=slicer_prof,
        parts=model["parts"],
        part_colors=model["part_colors"],
        multicolor=True,
        printer_profile="elegoo_cc",
        recipe_json={"app": "chip_studio", "test": True},
    )
    assert len(b3mf) > 4000
    with zipfile.ZipFile(io.BytesIO(b3mf), "r") as z:
        names = set(z.namelist())
        assert "3D/3dmodel.model" in names
        assert "Metadata/project_settings.config" in names
        assert "Metadata/model_settings.config" in names
        assert "Metadata/plate_1.png" in names, "Missing 3MF thumbnail plate_1.png"
        assert "Metadata/chip_studio_recipe.json" in names, "Missing embedded recipe JSON"
        model_xml = z.read("3D/3dmodel.model").decode("utf-8")
        assert "<basematerials" in model_xml, "Missing multicolor <basematerials>"
        assert "Generated by Chip Studio" in model_xml, "Stale generator description"
        ET.fromstring(model_xml)
        proj_cfg = z.read("Metadata/project_settings.config").decode("utf-8")
        assert '"arachne"' in proj_cfg, "Expected Arachne wall_generator in 3MF config"
        assert '"ironing_type": "no ironing"' in proj_cfg, "Expected ironing disabled in 3MF config"
        assert "Elegoo Centauri Carbon 2" in proj_cfg

    # Verify real 0.2mm nozzle slicer profile override
    sp02 = dict(exp_spec, nozzle_mm=0.2, layer_height_mm=0.1)
    m02 = generate_chip_model(sp02)
    b02 = mesh_to_3mf_bytes(m02["verts"], m02["tris"], slicer_profile=m02["slicer_profile"], parts=m02["parts"], part_colors=m02["part_colors"], multicolor=True)
    with zipfile.ZipFile(io.BytesIO(b02), "r") as z:
        cfg02 = z.read("Metadata/project_settings.config").decode("utf-8")
        assert '"layer_height": "0.1"' in cfg02 and '"line_width": "0.22"' in cfg02, "Expected real 0.2mm nozzle settings"

    bstl = mesh_to_stl_bytes(model["verts"], model["tris"], header_text="ChipTest")
    assert len(bstl) == 84 + 50 * len(model["tris"])
    print(f"   PASS: 3MF ({len(b3mf)/1024:.1f} KB, 4 colors, CC2 centered, Arachne) & STL ({len(bstl)/1024:.1f} KB)")

    disc, _, _, _ = build_chip_outline(20, "none", 3.6)
    _, accents, inner = build_rim_patterns(disc, 20, 4.2, "segments", 8)
    marks, _ = build_inner_ring_pattern(inner, "dashed", 1.35, rim_b=accents)
    assert len(marks.geoms) == 16 and marks.disjoint(accents)
    lug, bore, _, _ = build_chip_outline(20, "outer_lug", 3.6)
    _, spots, _ = build_rim_patterns(lug, 20, 4.2, "semicircle", 12, phase_shift_half=True)
    assert spots.distance(bore) > 0.5
    pierced, bore, _, _ = build_chip_outline(20, "inner_hole", 3.2)
    _, blocks, inner = build_rim_patterns(pierced, 20, 5.5, "five_band", 5, phase_shift_half=True)
    for style, count in (("dots", 10), ("dashes", 6), ("dashed", 10)):
        marks, _ = build_inner_ring_pattern(inner, style, 1.35, bore, blocks, 5.5)
        assert len(marks.geoms) == count and marks.distance(bore) > 1.8
    single = generate_chip_model(default_chip_spec())
    for name, (_, triangles) in single["parts"].items():
        assert sum(n for _, n in single["stats"]["part_runs"][name]) == len(triangles)
    mass = single["stats"]["print_estimate"]["single_chip_g"]
    assert 4.4 < mass < 4.9

    for nozzle in (0.2, 0.4):
        specs = [dict(default_chip_spec(), nozzle_mm=nozzle, layer_height_mm=nozzle / 2,
                      inlay_depth_mm=1.2, cavity_mode=kind) for kind in ("nfc", "magnet", "coin", "coin")]
        for sp in specs:
            st = generate_chip_model(sp)["stats"]
            assert st["cavity_height_mm"] >= sp[sp["cavity_mode"] + "_height_mm"]
        plate = generate_mixed_plate(specs)
        data = mesh_to_3mf_bytes(plate["verts"], plate["tris"], parts=plate["parts"],
                                 part_colors=plate["part_colors"], multicolor=True,
                                 slicer_profile=plate["slicer_profile"])
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            cfg = json.loads(z.read("Metadata/project_settings.config"))
            assert cfg["nozzle_diameter"] == [str(nozzle)]
            assert cfg["print_settings_id"].endswith(f"{nozzle} nozzle")
            xml = ET.fromstring(z.read("Metadata/custom_gcode_per_layer.xml"))
            layers = xml.findall("plate/layer")
            assert len(layers) == 3 and all(layer.get("gcode") == "M600" for layer in layers)
    assert not generate_chip_model(dict(diameter_mm=50, plate_count=16))["stats"]["bed_fit"]

    def check_layout(boxes, placements):
        assert len(boxes) == len(placements)
        occupied = []
        for (x0,y0,x1,y1), (x,y,turned) in zip(boxes, placements):
            if turned:
                x0,y0,x1,y1 = -y1,x0,-y0,x1
            l,b,r,t = x0+x,y0+y,x1+x,y1+y
            assert max(abs(l),abs(r)) <= 112.001 and max(abs(b),abs(t)) <= 88.001
            for left,bottom,right,top in occupied:
                assert max(l-right,left-r,b-top,bottom-t) >= 3.999
            occupied.append((l,b,r,t))

    boxes = []
    for shape in ("circle","square","plaque","hex","oct","bloom"):
        for d in (39,40,50):
            for hole in ("none","inner_hole","outer_lug"):
                bounds = build_chip_outline(d/2,hole,outline=shape)[0].bounds
                boxes.append(bounds)
                for n in (1,2,3,4,7,9,11,16,17,25,100,10001):
                    runs, layout = repeat_plan(bounds,n,3)
                    assert sum(size*copies for size,copies in runs) == n
                    for size,copies in runs:
                        check_layout([bounds]*size, repeat_plan(bounds,size,3)[1])
    for qty in ([1]*len(boxes), [31,27,12], [10001,10000]):
        counts = [0]*len(qty)
        for plan in mixed_runs(boxes[:len(qty)],qty,[{"red","white"}]*len(qty)):
            batch = []
            for i,n in plan["items"]:
                counts[i] += plan["repeat"]*n
                batch.extend([boxes[i]]*n)
            check_layout(batch, _pack_rows(batch,4,176))
        assert counts == list(qty)
    for bad in (0,-1,1.5,True):
        try:
            mixed_runs(boxes[:1],[bad],[{"red"}])
        except ValueError:
            continue
        raise AssertionError("Invalid mix quantity accepted")
    specs = [dict(outline="plaque",mix_qty=12),dict(diameter_mm=39,mix_qty=9),
             dict(outline="hex",diameter_mm=50,hole_style="outer_lug",mix_qty=7)]
    for i,sp in enumerate(specs):
        sp["mix_name"] = str(i)
    _, archive = export_mix_zip(dict(chips=specs))
    counts = [0,0,0]
    with zipfile.ZipFile(io.BytesIO(archive)) as z:
        for name in z.namelist():
            if name.endswith(".3mf"):
                repeat = int(name.split("_print_")[1].split("x")[0])
                with zipfile.ZipFile(io.BytesIO(z.read(name))) as project:
                    recipe = json.loads(project.read("Metadata/chip_studio_recipe.json"))
                    for sp in recipe["plateQueue"]:
                        counts[int(sp["mix_name"])] += sp["mix_qty"]*repeat
    assert counts == [12,9,7]
    for n, expected in [(16,[(8,2)]),(25,[(9,1),(8,2)]),(100,[(10,10)])]:
        batch = generate_chip_model(dict(outline="plaque",hole_style="none",plate_count=n), preview_batch=True)
        assert batch["stats"]["bed_fit"] and batch["stats"]["plate_runs"] == expected
        direct = generate_chip_model(dict(outline="plaque",hole_style="none",plate_count=expected[0][0]))
        assert np.array_equal(batch["verts"], direct["verts"])
    from core.chip_tray import generate_tray, export_tray
    for outline in ("hex", "oct", "square", "plaque", "bloom"):
        frame, bore, _, _ = build_chip_outline(20, "outer_lug", 3.6, outline=outline)
        assert frame.is_valid and frame.contains(bore)
        plain = build_chip_outline(20, "none", outline=outline)[0]
        for style in ("five_band", "semicircle", "segments", "gear", "double_ring", "sunburst",
                      "diamonds", "capsules", "chevrons", "checker", "card_pips"):
            center, primary, accent, ticks = _framed_rim(plain, plain, 4.2, style, 12, "accent_bars", 1.4, None)
            assert abs(center.area+primary.area+accent.area-plain.area) < .001, (outline, style)
            assert accent.is_valid and accent.bounds[2] > .75*plain.bounds[2], (outline, style)
            assert ticks.is_valid and ticks.bounds[2] > .70*plain.bounds[2], (outline, style)
            if outline == "plaque":
                assert center.bounds[2] > 27 and center.bounds[3] > 17

        spec = dict(outline=outline, diameter_mm=40, hole_style="outer_lug", plate_count=4)
        result = generate_chip_model(spec)
        w = frame.bounds[2] - frame.bounds[0]
        assert result["stats"]["bbox_mm"][0] > 2*w
        opts = dict(labels=[1, 5, 10], capacity=20)
        rack = generate_tray(dict(spec=spec, tray=opts))
        assert rack["stats"]["bbox_mm"][0] > 3*w
        cover = generate_tray(dict(spec=spec, tray=dict(opts, lid=True)))
        assert cover["stats"]["bbox_mm"][0] > rack["stats"]["bbox_mm"][0]

    for n in range(2, 7):
        for lid in (False, True):
            opts = dict(labels=[1,5,25,100,500,1000][:n], capacity=20, lid=lid, stack=66)
            rack = generate_tray(dict(spec=dict(diameter_mm=32 if n == 6 else 40, craft_mode="emboss"), tray=opts))
            v, t = rack["parts"]["ScoreTray"]
            assert rack["stats"]["capacity"] == n*20 and rack["stats"]["span"] == 67.2
            edges = t[:, [[0,1],[1,2],[2,0]]].reshape(-1,2)
            _, counts = np.unique(np.sort(edges), axis=0, return_counts=True)
            assert np.all(counts == 2), (n, lid, np.unique(counts, return_counts=True))
            assert set(map(tuple, edges)) == set(map(tuple, edges[:, ::-1]))
            a,b,c = v[t].transpose(1,0,2)
            assert (a * np.cross(b,c)).sum() > 0

    body = dict(spec=dict(diameter_mm=40, hole_style="none", thickness_mm=3),
                tray=dict(labels=[1, 5, 25, 100, 500], capacity=20, preview=True, set=True))
    tray = generate_tray(body)
    lid = generate_tray(dict(body, tray=dict(body["tray"], lid=True)))
    w, d, h = tray["stats"]["bbox_mm"]
    assert tray["stats"]["span"] == 61.2
    assert lid["stats"]["bbox_mm"] == [round(w+4.5, 2), round(d+4.5, 2), round(45.6-h+10, 2)]
    assert lid["stats"]["clearance_mm"] == 0.25
    # Verify tight / loose tolerances & 5-minute fit test ring watertight manifold
    for fit_name, exp_clr in (("tight", 0.15), ("standard", 0.25), ("loose", 0.38)):
        ring = generate_tray(dict(body, tray=dict(body["tray"], test_ring=True, fit=fit_name)))
        assert ring["stats"]["clearance_mm"] == exp_clr and ring["stats"]["bbox_mm"][2] == 10.0
        rv, rt = ring["parts"]["ScoreTray"]
        re = rt[:, [[0, 1], [1, 2], [2, 0]]].reshape(-1, 2)
        _, rc = np.unique(np.sort(re), axis=0, return_counts=True)
        assert np.all(rc == 2), f"Fit test ring non-manifold for {fit_name}"
        assert set(map(tuple, re)) == set(map(tuple, re[:, ::-1]))
    assert len(tray["stats"]["xs"]) == 5 and tray["stats"]["spacing"] == 3
    assert set(tray["parts"]) == {"ScoreTray", "Sample", "Badges"}
    _, data = export_tray(body)
    with zipfile.ZipFile(io.BytesIO(data)) as kit:
        assert sorted(kit.namelist()) == ["lid_5x20.3mf", "tray_5x20.3mf"]
        for name in kit.namelist():
            with zipfile.ZipFile(io.BytesIO(kit.read(name))) as part:
                model = ET.fromstring(part.read("3D/3dmodel.model"))
                assert len(model.findall(".//{*}mesh")) == 1
                assert "metadata/thumbnail" in part.read("_rels/.rels").decode("utf-8")

    # 5) Regression: Pyodide Shapely 2.0.7 fallback (exact Earcut) & self-intersecting contours
    print("5) Testing Pyodide Earcut fallback (no CDT) & self-intersecting contour repair...")
    import core.chip_generator as _cg
    orig_cdt = getattr(_cg.shapely, "constrained_delaunay_triangles", None)
    try:
        if orig_cdt is not None:
            delattr(_cg.shapely, "constrained_delaunay_triangles")
        # Concave text + holes + disc background + self-intersecting bowtie contour
        text_paths = render_text_vector_paths("MAKER 100", font_id="harmony", target_width_mm=22.0)
        bowtie = {"outer": [[-4, -4], [4, 4], [4, -4], [-4, 4]], "holes": []}
        res_ec = generate_chip_model({
            "front_layers": [{"slot": 1, "paths": text_paths}, {"slot": 1, "paths": [bowtie]}],
            "back_layers": [{"slot": 1, "paths": text_paths}],
        })
        rep_ec = check_chip_printability({
            "front_layers": [{"slot": 1, "paths": text_paths}, {"slot": 1, "paths": [bowtie]}],
        })
        assert rep_ec["status"] in ("pass", "warn", "fail")
        for pname, (pv, pt) in res_ec["parts"].items():
            assert len(pt) > 0, f"Empty earcut part {pname}"
            a, b, c = pv[pt].transpose(1, 0, 2)
            vol = float((a * np.cross(b, c)).sum()) / 6.0
            assert vol > 0.0, f"Non-positive volume in earcut part {pname}: {vol}"
        # Watertight manifold check on tray under Earcut fallback!
        rack_ec = generate_tray(dict(spec=dict(diameter_mm=40), tray=dict(labels=[1, 5, 25], capacity=10)))
        v, t = rack_ec["parts"]["ScoreTray"]
        edges = t[:, [[0, 1], [1, 2], [2, 0]]].reshape(-1, 2)
        _, counts = np.unique(np.sort(edges), axis=0, return_counts=True)
        assert np.all(counts == 2), "Tray non-manifold under Earcut fallback!"
        assert set(map(tuple, edges)) == set(map(tuple, edges[:, ::-1]))
        print("   PASS: Pyodide Earcut fallback (exact watertight meshes) & bowtie repair")
    finally:
        if orig_cdt is not None:
            setattr(_cg.shapely, "constrained_delaunay_triangles", orig_cdt)

    # 6) Verify Stage 1 3MF quality gates: light-before-dark slot order, asymmetric flush matrix, _rels thumbnail
    print("6) Testing 3MF light-before-dark ordering, asymmetric flush matrix, and thumbnail rels...")
    res_bw = generate_chip_model({
        "palette": ["#1F2227", "#F4F2EC"],
        "slot_map": {"base": 0, "core": 0, "rim_a": 0, "rim_b": 1, "inner_ring": 1},
    })
    mf_bw = mesh_to_3mf_bytes(
        res_bw["verts"], res_bw["tris"], parts=res_bw["parts"], part_colors=res_bw["part_colors"],
        multicolor=True, slicer_profile=res_bw["slicer_profile"],
    )
    with zipfile.ZipFile(io.BytesIO(mf_bw)) as z:
        assert "metadata/thumbnail" in z.read("_rels/.rels").decode("utf-8")
        assert "Metadata/plate_1.png" in z.namelist()
        cfg_bw = json.loads(z.read("Metadata/project_settings.config"))
        assert cfg_bw["filament_colour"] == ["#F4F2EC", "#1F2227"], cfg_bw["filament_colour"]
        fm = [int(x) for x in cfg_bw["flush_volumes_matrix"]]
        assert fm[0] == 0 and fm[3] == 0 and fm[1] < 240 and fm[2] >= 500, fm
    print("   PASS: 3MF light-before-dark, asymmetric flush matrix & Explorer thumbnail rels")

    # 7) Stage 3: Steel washer / custom metal core cavities + MX Clicker & Collector Display Stand
    print("7) Testing washer/custom cavities and Clicker/Stand watertight accessories...")
    for cav_cfg in (
        {"cavity_mode": "washer", "washer_diameter_mm": 24.4, "washer_height_mm": 2.0},
        {"cavity_mode": "washer", "washer_diameter_mm": 30.4, "washer_height_mm": 2.5},
        {"cavity_mode": "custom", "custom_diameter_mm": 22.0, "custom_height_mm": 2.2},
    ):
        cw = generate_chip_model({**cav_cfg, "diameter_mm": 40.0})
        assert cw["stats"]["cavity_mode"] == cav_cfg["cavity_mode"]
        assert cw["stats"]["nfc_pause_layer"] is not None and cw["stats"]["nfc_pause_layer"] >= 14
        assert cw["stats"]["body_thickness_mm"] >= 4.0

    def _assert_manifold(v, t, label):
        assert len(t) > 0, f"Empty mesh: {label}"
        edges = t[:, [[0, 1], [1, 2], [2, 0]]].reshape(-1, 2)
        _, counts = np.unique(np.sort(edges), axis=0, return_counts=True)
        assert np.all(counts == 2), f"{label} non-manifold! bad={(counts != 2).sum()}"
        assert set(map(tuple, edges)) == set(map(tuple, edges[:, ::-1])), f"{label} inconsistent winding"
        a, b, c = v[t].transpose(1, 0, 2)
        vol = float((a * np.cross(b, c)).sum()) / 6.0
        assert vol > 0.0, f"{label} non-positive signed volume: {vol}"

    for outline, style in (("plaque", "five_band"), ("plaque", "checker"), ("circle", "checker")):
        for fast in (True, False):
            sample = generate_chip_model(dict(default_chip_spec(), outline=outline, rim_style=style,
                rim_count=12, edge_profile="round", chamfer_mm=.4, inner_ring_style="none"), fast_preview=fast)
            for key, (v, faces) in sample["parts"].items():
                start = 0
                for role, size in sample["stats"]["part_runs"][key]:
                    if role in ("rim_a", "rim_b"):
                        vertices, indices = np.unique(v[faces[start:start+size]].reshape(-1, 3), axis=0, return_inverse=True)
                        _assert_manifold(vertices, indices.reshape(-1, 3), (outline, style, fast, role))
                    start += size

    # Verify both CPython CDT and Pyodide Earcut fallback on Clicker (base & cap) + Stand (1 & 3 slots)
    for use_earcut in (False, True):
        saved_cdt = getattr(_cg.shapely, "constrained_delaunay_triangles", None)
        if use_earcut and saved_cdt is not None:
            delattr(_cg.shapely, "constrained_delaunay_triangles")
        try:
            tag = "earcut" if use_earcut else "cdt"
            for sub in ("base", "cap"):
                ck = generate_tray(dict(spec=dict(diameter_mm=40), tray=dict(mode="clicker", subpart=sub, fit="standard")))
                _assert_manifold(*ck["parts"]["ScoreTray"], f"clicker_{sub}_{tag}")
            for sl in (1, 3):
                st_res = generate_tray(dict(spec=dict(diameter_mm=40), tray=dict(mode="stand", stand_slots=sl, preview=False)))
                _assert_manifold(*st_res["parts"]["ScoreTray"], f"stand_{sl}_{tag}")
        finally:
            if use_earcut and saved_cdt is not None:
                setattr(_cg.shapely, "constrained_delaunay_triangles", saved_cdt)

    ck_zip_name, ck_zip_bytes = export_tray(dict(spec=dict(diameter_mm=40), tray=dict(mode="clicker", set=True)))
    assert ck_zip_name.endswith(".zip")
    with zipfile.ZipFile(io.BytesIO(ck_zip_bytes)) as z:
        assert len(z.namelist()) == 2 and all(n.endswith(".3mf") for n in z.namelist())
    st_name, st_bytes = export_tray(dict(spec=dict(diameter_mm=40), tray=dict(mode="stand", stand_slots=3)))
    assert st_name == "chip_display_stand_3slot.3mf" and len(st_bytes) > 2000
    print("   PASS: washer/custom cavities + Clicker & 1/3-slot Display Stand (2-manifold CDT & Earcut)")

    # 8) Stage 1 Full-Set Reuse & Reconciliation: 4-color plating, 100->115 Hero Demo, balanced 3+3 trays & Chinese roster
    print("8) Testing 4-color auto-plating, 100->115 Hero Demo reconciliation, balanced multi-box trays & Chinese roster...")
    from core.chip_presets import CHIP_SET_PRESETS
    from core.chip_tray import plan_tray_boxes

    def _hero_chips(qtys):
        out = []
        for val, q in zip(("1", "5", "25", "100", "500"), qtys):
            ps = next(p for p in CHIP_SET_PRESETS if p["value"] == val)
            sp = default_chip_spec()
            sp.update(palette=list(ps["colors"]), slot_map=dict(ps["slots"]),
                      sku_id=f"denom_{val}", mix_name=f"{val} 分", tray_label=val, mix_qty=q)
            out.append(sp)
        return out

    hero100 = _hero_chips([20, 20, 20, 20, 20])
    mp100 = generate_mixed_plate(hero100, preview_batch=True, max_colors_per_plate=4)["stats"]
    assert mp100["reconciled"] and sum(s["planned_qty"] for s in mp100["sku_summary"]) == 100
    assert all(r["color_count"] <= 4 for r in mp100["mix_runs"]), mp100["mix_runs"]

    hero115 = _hero_chips([20, 20, 35, 20, 20])
    mp115 = generate_mixed_plate(hero115, preview_batch=True, max_colors_per_plate=4)["stats"]
    assert mp115["reconciled"] and sum(s["planned_qty"] for s in mp115["sku_summary"]) == 115
    assert all(r["color_count"] <= 4 for r in mp115["mix_runs"]), mp115["mix_runs"]

    tp115 = plan_tray_boxes(hero115, row_capacity=20, fit="standard")
    assert tp115["loaded_total"] == 115 and tp115["nominal_capacity"] == 120
    assert tp115["box_count"] == 2 and [b["row_count"] for b in tp115["boxes"]] == [3, 3]
    assert all(b["fits_cc2"] for b in tp115["boxes"])

    _, full_zip = export_mix_zip({"chips": hero115, "max_colors_per_plate": 4, "include_trays": True, "tray": {"capacity": 20, "fit": "standard"}})
    with zipfile.ZipFile(io.BytesIO(full_zip), "r") as zf:
        znames = zf.namelist()
        assert "print-list.txt" in znames and "trays/tray-mapping.txt" in znames
        assert any("box_01_3rows_base.3mf" in n for n in znames) and any("box_02_3rows_lid.3mf" in n for n in znames)
        assert "目标 35 枚 / 排盘合计 35 枚 (OK)" in zf.read("print-list.txt").decode("utf-8-sig")

    cn_rack = generate_tray({"spec": default_chip_spec(), "tray": {"mode": "tray", "labels": ["张伟", "李娜", "王磊", "NO.004"], "capacity": 5}})
    assert cn_rack["stats"]["engrave_labels"] == ["1", "2", "3", "4"]
    assert [m["display"] for m in cn_rack["stats"]["slot_mapping"]] == ["张伟", "李娜", "王磊", "NO.004"]
    print("   PASS: 4-color plating, 100->115 reconciliation, balanced 3+3 trays & Chinese roster mapping")

    print("ALL TESTS PASSED!")


if __name__ == "__main__":
    main()
