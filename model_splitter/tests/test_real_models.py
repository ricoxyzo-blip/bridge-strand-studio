# -*- coding: utf-8 -*-
"""Headless end-to-end verification on real 桔宝 STL + plane cut + tolerance test bar."""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np
import manifold3d as m3d
import trimesh

from core.mesh_io import load_model, PALETTE_HEX
from core.gk_pegs import PegConfig, build_tolerance_test_bar, manifold_to_trimesh, trimesh_to_manifold
from core.boolean_cut import split_by_labels_and_key, plane_cut_manifold
from core.gk_pegs import place_joint_connector
from core.exporter import export_bundle
from segmenters.auto_seg import auto_segment_figurine

SAMPLE_DIR = r"C:\Users\Administrator\Desktop\分件"
OUT_ROOT = r"e:\建模\model_splitter\work\selftest"
os.makedirs(OUT_ROOT, exist_ok=True)


def test_tolerance_bar():
    t0 = time.time()
    bar = build_tolerance_test_bar(center_clearance=0.15, peg_radius=3.0, depth=6.0, kind="gk_dkey")
    tm = manifold_to_trimesh(bar)
    out = os.path.join(OUT_ROOT, "LCD_tolerance_test_bar.stl")
    tm.export(out)
    assert tm.is_watertight, "Test bar must be watertight!"
    print(f"[OK] tolerance_test_bar: faces={len(tm.faces):,} watertight={tm.is_watertight} vol={tm.volume/1000:.2f}cm3 ({time.time()-t0:.2f}s)")
    return tm


def test_plane_cut_pipeline(stl_path):
    print(f"\n=== TEST PLANE CUT: {os.path.basename(stl_path)} ===")
    t0 = time.time()
    bundle = load_model(stl_path, proxy_target_faces=40000, work_max_faces=180000)
    print(f"  loaded in {time.time()-t0:.2f}s | stats={bundle.stats}")

    tm = trimesh.Trimesh(bundle.high_verts, bundle.high_faces, process=True)
    m = trimesh_to_manifold(tm)
    assert m.status() == m3d.Error.NoError, f"Input not manifold: {m.status()}"

    # Cut horizontally at ~50% height (neck area of 手持麦克风的桔宝 150mm -> ~62mm)
    h = bundle.stats["dims_mm"][2]
    cut_z = h * 0.42  # neck cut!
    neg, pos, poly, basis = plane_cut_manifold(m, np.array([0.0, 0.0, cut_z]), np.array([0.0, 0.0, 1.0]))
    assert neg is not None and pos is not None and poly is not None, "Plane cut failed!"
    print(f"  neck cut at z={cut_z:.1f}mm | cross-section area={poly.area:.1f}mm2 | valid={poly.is_valid}")

    cfg = PegConfig(peg_type="gk_dkey", radial_clearance=0.15, depth_clearance=0.40, min_wall=1.50)
    neg_k, pos_k, dowel, xray, rep = place_joint_connector(
        neg, pos, "身体腿脚", "头部帽子",
        np.array([0.0, 0.0, cut_z]), np.array([0.0, 0.0, 1.0]),
        poly, cfg, "J01", seam_basis=basis,
    )
    print(f"  joint J01: {rep}")
    t_neg = manifold_to_trimesh(neg_k)
    t_pos = manifold_to_trimesh(pos_k)
    assert t_neg.is_watertight and t_pos.is_watertight, "Keyed halves must be watertight!"

    # Also test hat cut at ~66% height on upper part!
    cut_hat_z = h * 0.68
    low_h, hi_h, poly2, basis2 = plane_cut_manifold(pos_k, np.array([0.0, 0.0, cut_hat_z]), np.array([0.0, 0.0, 1.0]))
    parts = [
        {"name": "身体腿脚", "color": "#5b9bd5", "mesh": t_neg},
    ]
    j_reps = [rep.__dict__]
    if low_h is not None and hi_h is not None and poly2 is not None:
        low_hk, hi_hk, _, _, rep2 = place_joint_connector(
            low_h, hi_h, "脸部", "橘子帽",
            np.array([0.0, 0.0, cut_hat_z]), np.array([0.0, 0.0, 1.0]),
            poly2, cfg, "J02", seam_basis=basis2,
        )
        print(f"  joint J02: {rep2}")
        j_reps.append(rep2.__dict__)
        parts.append({"name": "脸部", "color": "#f4c29f", "mesh": manifold_to_trimesh(low_hk)})
        parts.append({"name": "橘子帽", "color": "#ef6f5e", "mesh": manifold_to_trimesh(hi_hk)})
    else:
        parts.append({"name": "头部帽子", "color": "#ef6f5e", "mesh": t_pos})

    bar = manifold_to_trimesh(build_tolerance_test_bar(0.15, 3.0, 6.0, "gk_dkey"))
    paths = export_bundle(parts, [], bar, j_reps, bundle.name + "_planecut", os.path.join(OUT_ROOT, "planecut"), cfg.__dict__)
    print(f"  [OK] exported plane cut bundle: {paths}")
    return bundle


def test_auto_seg_and_split(bundle):
    print(f"\n=== TEST AUTO SEG + CURVED SPLIT: {bundle.name} ===")
    t0 = time.time()
    labels, n_parts = auto_segment_figurine(bundle.proxy_verts, bundle.proxy_faces, target_parts=7, crease_strength=8.5)
    print(f"  auto_seg done in {time.time()-t0:.2f}s | parts={n_parts} | face counts={[int((labels==i).sum()) for i in range(n_parts)]}")

    names = {i: f"部位{i+1}" for i in range(n_parts)}
    cols = {i: PALETTE_HEX[i % len(PALETTE_HEX)] for i in range(n_parts)}
    cfg = PegConfig(peg_type="gk_dkey", radial_clearance=0.15, depth_clearance=0.40, min_wall=1.50)

    t1 = time.time()
    parts, dowels, xrays, j_reps, warns = split_by_labels_and_key(
        bundle.proxy_verts, bundle.proxy_faces, labels, names, cols, cfg
    )
    print(f"  split_by_labels_and_key done in {time.time()-t1:.2f}s | parts={len(parts)} joints={len(j_reps)} warnings={len(warns)}")
    for w in warns:
        print("   WARN:", w)
    for p in parts:
        tm = p["mesh"]
        print(f"   part {p['name']}: faces={len(tm.faces):,} watertight={tm.is_watertight} vol={tm.volume/1000 if tm.is_watertight else -1:.2f}cm3")
    for j in j_reps:
        print(f"   joint {j['joint_id']} {j['part_a']}<->{j['part_b']}: status={j['status']} type={j['peg_type_used']} inr={j['inradius_mm']} r={j['peg_radius_mm']} depth={j['depth_male_mm']}/{j['depth_female_mm']} note={j['note']}")

    bar = manifold_to_trimesh(build_tolerance_test_bar(0.15, 3.0, 6.0, "gk_dkey"))
    paths = export_bundle(parts, dowels, bar, j_reps, bundle.name + "_autoseg", os.path.join(OUT_ROOT, "autoseg"), cfg.__dict__)
    print(f"  [OK] exported autoseg bundle: {paths}")
    return labels, parts


if __name__ == "__main__":
    test_tolerance_bar()
    stl = os.path.join(SAMPLE_DIR, "手持麦克风的桔宝_3D (1).stl")
    b = test_plane_cut_pipeline(stl)
    test_auto_seg_and_split(b)
