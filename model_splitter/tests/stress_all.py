# -*- coding: utf-8 -*-
import os, sys, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from core.mesh_io import load_model, PALETTE_HEX
from core.gk_pegs import PegConfig
from core.boolean_cut import split_by_labels_and_key
from segmenters.auto_seg import auto_segment_figurine

d = r"C:\Users\Administrator\Desktop\分件"
for fn in ["可爱橘宝玩偶_3D.stl", "公益使者桔宝_3D.stl", "橙子头裁缝小人_3D.stl"]:
    t0 = time.time()
    b = load_model(os.path.join(d, fn), proxy_target_faces=40000, work_max_faces=200000)
    t_load = time.time() - t0
    t1 = time.time()
    lbls, np_cnt = auto_segment_figurine(b.proxy_verts, b.proxy_faces, target_parts=8)
    t_seg = time.time() - t1
    names = {i: f"部位{i + 1}" for i in range(np_cnt)}
    cols = {i: PALETTE_HEX[i % len(PALETTE_HEX)] for i in range(np_cnt)}
    t2 = time.time()
    parts, dowels, xrays, jreps, warns = split_by_labels_and_key(
        b.proxy_verts, b.proxy_faces, lbls, names, cols, PegConfig()
    )
    t_cut = time.time() - t2
    wt_ok = sum(1 for p in parts if p["mesh"].is_watertight)
    j_ok = sum(1 for j in jreps if j["status"] == "ok")
    j_deg = sum(1 for j in jreps if j["status"] == "degraded")
    vol_sum = sum(abs(p["mesh"].volume) / 1000.0 for p in parts if p["mesh"].is_watertight)
    nrm = b.stats["removed_noise_shells"]
    ov = b.stats["volume_cm3"]
    print(f"=== {fn} ===")
    print(f"  load={t_load:.1f}s seg={t_seg:.1f}s cut={t_cut:.1f}s | noise_rm={nrm} | wt={wt_ok}/{len(parts)} | pegs_ok={j_ok} deg={j_deg} total={len(jreps)} | warns={len(warns)} | vol={vol_sum:.1f}/{ov:.1f}cm3")
    for w in warns[:3]:
        print("  WARN:", w)
