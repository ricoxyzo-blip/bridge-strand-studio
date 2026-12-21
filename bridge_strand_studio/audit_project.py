"""Comprehensive geometry, edge-case, printability, and 3MF audit across Bridge-Strand Studio."""
import io
import os
import sys
import zipfile
import xml.etree.ElementTree as ET
import numpy as np
import trimesh

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from core.santa_beard import SantaBeardParams, generate_santa_beard
from core.grass_grid import GrassGridParams, generate_grass_grid
from core.suspended_scene import SuspendedSceneParams, generate_suspended_scene
from core.styling_jig import generate_styling_jig_kit
from core.exporter_3mf import mesh_to_3mf_bytes
from core.mesh_utils import mesh_to_stl_bytes

issues = []


def check_mesh(tag, v, t, check_z0=False):
    if len(v) == 0 or len(t) == 0:
        issues.append(f"[EMPTY] {tag}")
        return
    if np.isnan(v).any() or np.isinf(v).any():
        issues.append(f"[NAN/INF] {tag}")
        return
    tm = trimesh.Trimesh(vertices=v, faces=t, process=True)
    zmin = float(v[:, 2].min())
    if not tm.is_watertight:
        issues.append(f"[NOT_WATERTIGHT] {tag} (vol={tm.volume:.1f})")
    if not tm.is_winding_consistent:
        issues.append(f"[BAD_WINDING] {tag}")
    if tm.volume <= 0:
        issues.append(f"[NON_POS_VOL] {tag} (vol={tm.volume:.1f})")
    if check_z0 and abs(zmin) > 1e-3:
        issues.append(f"[Z_NOT_ZERO] {tag} zmin={zmin:.4f}")
    print(
        f"  {'OK' if (tm.is_watertight and tm.is_winding_consistent and tm.volume > 0) else '!!'} "
        f"{tag:34s} | wt={str(tm.is_watertight):5s} | wind={str(tm.is_winding_consistent):5s} "
        f"| vol={tm.volume:9.1f} | z=[{zmin:6.2f},{v[:,2].max():6.2f}]"
    )


def main():
    print("=== 1. SANTA BEARD EDGE CASES ===")
    sb_cases = [
        ("classic", SantaBeardParams()),
        ("kids", SantaBeardParams(jaw_width=114, jaw_depth=70, wrap_angle_deg=86, total_height=74, sideburn_bottom_z=28, beard_length_center=34, beard_length_cheek=15)),
        ("no_mouth_no_straps", SantaBeardParams(mouth_enabled=False, strap_holes=False, comfort_edge_bevel=False)),
        ("arachne_0.4", SantaBeardParams(strand_width=0.40, pre_sweep_mustache=False)),
        ("min_sliders", SantaBeardParams(jaw_width=106, jaw_depth=64, wrap_angle_deg=60, total_height=68, sideburn_bottom_z=16, beard_length_center=20, beard_length_cheek=12)),
        ("max_sliders", SantaBeardParams(jaw_width=156, jaw_depth=98, wrap_angle_deg=92, total_height=108, sideburn_bottom_z=44, beard_length_center=56, beard_length_cheek=32)),
    ]
    for name, p in sb_cases:
        res = generate_santa_beard(p)
        for pk, (pv, pt) in res["parts"].items():
            check_mesh(f"santa/{name}/{pk}", pv, pt, check_z0=(pk != "strands"))
        mf = mesh_to_3mf_bytes(res["verts"], res["tris"], name, res["stats"]["slicer_profile"])
        with zipfile.ZipFile(io.BytesIO(mf)) as z:
            root = ET.fromstring(z.read("3D/3dmodel.model"))
            ns = {"m": "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"}
            t_cnt = len(root.findall(".//m:triangle", ns))
            expected_t = len(res["tris"])
            if t_cnt != expected_t:
                issues.append(f"[3MF_TRI_MISMATCH] santa/{name}: {t_cnt} vs {expected_t}")

    print("\n=== 2. STYLING JIG KIT ===")
    jig = generate_styling_jig_kit()
    for pk, (pv, pt) in jig["parts"].items():
        check_mesh(f"jig/{pk}", pv, pt, check_z0=True)

    print("\n=== 3. GRASS GRID EDGE CASES ===")
    gg_cases = [
        ("1x1_dual_gf", GrassGridParams(use_gridfinity=True, grid_x=1, grid_y=1, dual_face_to_face=True)),
        ("2x1_single_gf", GrassGridParams(use_gridfinity=True, grid_x=2, grid_y=1, dual_face_to_face=False)),
        ("custom_rect_0.2", GrassGridParams(use_gridfinity=False, custom_width=60, custom_depth=45, layer_height=0.20, blade_width=0.42, blade_height=0.40)),
    ]
    for name, p in gg_cases:
        res = generate_grass_grid(p)
        for pk, (pv, pt) in res["parts"].items():
            check_mesh(f"grass/{name}/{pk}", pv, pt, check_z0=(pk != "strands"))

    print("\n=== 4. SUSPENDED SCENE EDGE CASES ===")
    box_tm = trimesh.creation.box(extents=[20, 20, 20])
    custom_stl = mesh_to_stl_bytes(box_tm.vertices, box_tm.faces)

    ss_cases = [
        ("rain_rect", SuspendedSceneParams(scene_type="rain_mushroom", frame_style="rect"), None),
        ("rain_arch", SuspendedSceneParams(scene_type="rain_mushroom", frame_style="arch"), None),
        ("water_arch", SuspendedSceneParams(scene_type="water_suspended", frame_style="arch"), None),
        ("water_rect", SuspendedSceneParams(scene_type="water_suspended", frame_style="rect"), None),
        ("string_rect", SuspendedSceneParams(scene_type="string_art", frame_style="rect"), None),
        ("string_arch", SuspendedSceneParams(scene_type="string_art", frame_style="arch"), None),
        ("custom_stl_water", SuspendedSceneParams(scene_type="water_suspended", frame_style="arch"), custom_stl),
        ("custom_stl_rain", SuspendedSceneParams(scene_type="rain_mushroom", frame_style="rect"), custom_stl),
    ]
    for name, p, stl_b in ss_cases:
        res = generate_suspended_scene(p, custom_stl_bytes=stl_b)
        for pk, (pv, pt) in res["parts"].items():
            if len(pv) > 0:
                check_mesh(f"suspended/{name}/{pk}", pv, pt, check_z0=(pk == "frame"))
        fv = res["parts"]["frame"][0]
        sv = res["parts"]["strands"][0]
        if len(sv) > 0:
            if (
                sv[:, 0].min() < fv[:, 0].min() - 0.1
                or sv[:, 0].max() > fv[:, 0].max() + 0.1
                or sv[:, 1].min() < fv[:, 1].min() - 0.1
                or sv[:, 1].max() > fv[:, 1].max() + 0.1
            ):
                issues.append(
                    f"[STRAND_OUTSIDE_FRAME] suspended/{name}: frame XY=[{fv[:,0].min():.1f}..{fv[:,0].max():.1f}, "
                    f"{fv[:,1].min():.1f}..{fv[:,1].max():.1f}], strands XY=[{sv[:,0].min():.1f}..{sv[:,0].max():.1f}, "
                    f"{sv[:,1].min():.1f}..{sv[:,1].max():.1f}]"
                )
            if p.frame_style == "arch":
                r_out = p.frame_width * 0.5
                y_top = float(fv[:, 1].max())
                y_spring = y_top - r_out
                above = sv[sv[:, 1] > y_spring]
                if len(above) > 0:
                    dists = np.hypot(above[:, 0], above[:, 1] - y_spring)
                    if dists.max() > r_out + 0.2:
                        issues.append(
                            f"[STRAND_PIERCES_ARCH] suspended/{name}: max_r={dists.max():.2f} > arch_r_out={r_out:.2f}!"
                        )

    print("\n================ AUDIT SUMMARY ================")
    if not issues:
        print("ZERO ISSUES FOUND!")
    else:
        print(f"FOUND {len(issues)} REAL ISSUES:")
        for it in issues:
            print("  !", it)


if __name__ == "__main__":
    main()
