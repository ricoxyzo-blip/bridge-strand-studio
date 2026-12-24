"""Automated verification suite for Chip Studio core geometry, printability, and 3MF/STL exports."""
from __future__ import annotations
import io
import os
import sys
import zipfile
import xml.etree.ElementTree as ET

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from core.chip_presets import default_chip_spec, RIM_STYLES, INNER_RING_STYLES, HOLE_STYLES, CRAFT_MODES
from core.chip_generator import generate_chip_model
from core.chip_printability import check_chip_printability, auto_fix_layers
from core.exporter_3mf import mesh_to_3mf_bytes
from core.mesh_utils import mesh_to_stl_bytes


def rect_layer(slot: int, x0: float, y0: float, x1: float, y1: float):
    return {"slot": slot, "paths": [{"outer": [[x0, y0], [x1, y0], [x1, y1], [x0, y1]], "holes": []}]}


def main():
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
        assert '"ironing_type": "top"' in proj_cfg, "Expected top ironing enabled on flush chips"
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

    print("ALL TESTS PASSED!")


if __name__ == "__main__":
    main()
