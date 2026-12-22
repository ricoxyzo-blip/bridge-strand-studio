"""Comprehensive geometry, edge-case, printability, and 3MF audit across Bridge-Strand Studio."""
import io
import json
import math
import os
import sys
import zipfile
import xml.etree.ElementTree as ET
import numpy as np
import trimesh

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from shapely.affinity import translate as shp_translate
from shapely.geometry import Polygon as ShpPolygon
from shapely.ops import unary_union as shp_unary_union

from core.santa_beard import SantaBeardParams, _build_mouth_polygon_sz, generate_santa_beard
from core.grass_grid import GrassGridParams, generate_grass_grid
from core.suspended_scene import SuspendedSceneParams, generate_suspended_scene
from core.styling_jig import generate_styling_jig_kit
from core.exporter_3mf import mesh_to_3mf_bytes
from core.mesh_utils import mesh_to_stl_bytes

issues = []
M_NS = {"m": "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"}


def check_mesh(tag, v, t, check_z0=False):
    if len(v) == 0 or len(t) == 0:
        issues.append(f"[EMPTY] {tag}")
        return None
    if np.isnan(v).any() or np.isinf(v).any():
        issues.append(f"[NAN/INF] {tag}")
        return None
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
    return tm


def count_spatial_components(tm: trimesh.Trimesh, min_overlap: float = 0.05):
    """Return (topological_bodies, spatial_connected_components) using 3D overlap >= min_overlap."""
    bodies = list(tm.split(only_watertight=False))
    n = len(bodies)
    if n <= 1:
        return n, n

    parent = list(range(n))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb

    def is_aabb_box(body: trimesh.Trimesh) -> bool:
        ext = body.bounds[1] - body.bounds[0]
        box_vol = float(ext[0] * ext[1] * ext[2])
        return box_vol > 1e-6 and abs(float(body.volume) - box_vol) / box_vol < 0.01

    is_box = [is_aabb_box(b) for b in bodies]
    for i in range(n):
        bi_lo, bi_hi = bodies[i].bounds
        for j in range(i + 1, n):
            bj_lo, bj_hi = bodies[j].bounds
            ov = np.minimum(bi_hi, bj_hi) - np.maximum(bi_lo, bj_lo)
            if np.all(ov >= min_overlap):
                if is_box[i] and is_box[j]:
                    union(i, j)
                else:
                    # General fallback: test midpoint or vertices inside the overlap box
                    mid = 0.5 * (np.maximum(bi_lo, bj_lo) + np.minimum(bi_hi, bj_hi))
                    try:
                        if bool(bodies[i].contains([mid])[0]) and bool(bodies[j].contains([mid])[0]):
                            union(i, j)
                    except Exception:
                        union(i, j)

    comps = len({find(i) for i in range(n)})
    return n, comps


def flat_z_cap_area_and_tris(v: np.ndarray, t: np.ndarray, target_z: float, normal_sign: float, z_tol: float = 0.06):
    """Return (total_area, p0, p1, p2, cross_z) for flat triangles at z ≈ target_z with matching normal sign."""
    p0 = v[t[:, 0]]
    p1 = v[t[:, 1]]
    p2 = v[t[:, 2]]
    on_z = (
        (np.abs(p0[:, 2] - target_z) <= z_tol)
        & (np.abs(p1[:, 2] - target_z) <= z_tol)
        & (np.abs(p2[:, 2] - target_z) <= z_tol)
    )
    if not np.any(on_z):
        return 0.0, np.zeros((0, 3)), np.zeros((0, 3)), np.zeros((0, 3)), np.zeros((0,))
    p0, p1, p2 = p0[on_z], p1[on_z], p2[on_z]
    cz = (p1[:, 0] - p0[:, 0]) * (p2[:, 1] - p0[:, 1]) - (p1[:, 1] - p0[:, 1]) * (p2[:, 0] - p0[:, 0])
    keep = (normal_sign * cz) > 1e-6
    if not np.any(keep):
        return 0.0, np.zeros((0, 3)), np.zeros((0, 3)), np.zeros((0, 3)), np.zeros((0,))
    p0, p1, p2, cz = p0[keep], p1[keep], p2[keep], cz[keep]
    area = float(0.5 * np.sum(np.abs(cz)))
    return area, p0, p1, p2, cz


def points_covered_by_tris_xy(pts_xy: np.ndarray, p0: np.ndarray, p1: np.ndarray, p2: np.ndarray, cz: np.ndarray) -> np.ndarray:
    """Pure-NumPy vectorized check: whether each (px, py) lies inside at least one triangle."""
    if len(pts_xy) == 0:
        return np.zeros((0,), dtype=bool)
    if len(p0) == 0:
        return np.zeros((len(pts_xy),), dtype=bool)
    sgn = np.where(cz >= 0.0, 1.0, -1.0)[None, :]  # (1, T)
    px = pts_xy[:, 0:1]  # (P, 1)
    py = pts_xy[:, 1:2]
    c1 = ((p1[:, 0] - p0[:, 0])[None, :] * (py - p0[:, 1][None, :]) - (p1[:, 1] - p0[:, 1])[None, :] * (px - p0[:, 0][None, :])) * sgn
    c2 = ((p2[:, 0] - p1[:, 0])[None, :] * (py - p1[:, 1][None, :]) - (p2[:, 1] - p1[:, 1])[None, :] * (px - p1[:, 0][None, :])) * sgn
    c3 = ((p0[:, 0] - p2[:, 0])[None, :] * (py - p2[:, 1][None, :]) - (p0[:, 1] - p2[:, 1])[None, :] * (px - p2[:, 0][None, :])) * sgn
    inside = (c1 >= -1e-4) & (c2 >= -1e-4) & (c3 >= -1e-4)
    return np.any(inside, axis=1)


def check_water_arch_backplate(name: str, p: SuspendedSceneParams, fv: np.ndarray, ft: np.ndarray, sv: np.ndarray, st: np.ndarray):
    """Assert water_arch/frame has solid backplate covering [0, back_wall_thickness] and the moon footprint."""
    bt = p.back_wall_thickness
    r_in = p.frame_width * 0.5 - p.wall_thickness
    y_bot_in = -p.frame_height * 0.5 + p.wall_thickness
    y_spring = max(p.frame_height * 0.5 - p.frame_width * 0.5, y_bot_in + 10.0)
    inner_arch_area = (2.0 * r_in) * (y_spring - y_bot_in) + 0.5 * math.pi * r_in * r_in

    area_bot, b0, b1, b2, bcz = flat_z_cap_area_and_tris(fv, ft, 0.0, -1.0)
    area_top, t0, t1, t2, tcz = flat_z_cap_area_and_tris(fv, ft, bt, +1.0)

    if area_top < 0.85 * inner_arch_area:
        issues.append(
            f"[BACKPLATE_MISSING] {name}: +Z area at z={bt:.2f} is {area_top:.1f} mm^2 < 0.85 * inner_arch ({inner_arch_area:.1f})"
        )
    if area_bot < 0.85 * inner_arch_area:
        issues.append(
            f"[BACKPLATE_Z0_MISSING] {name}: -Z area at z=0 is {area_bot:.1f} mm^2 < 0.85 * inner_arch ({inner_arch_area:.1f})"
        )

    # Check ALL subject bodies resting on z=0 (boat, chimney collar, AND crescent moon!) are 100% covered by backplate
    subj_tm = trimesh.Trimesh(vertices=sv, faces=st, process=True)
    bodies = list(subj_tm.split(only_watertight=False))
    all_pts = []
    moon_body = min(bodies, key=lambda b: float(b.bounds[0, 0]))  # Crescent moon is leftmost upper-sky body
    for b in bodies:
        mv, mt = b.vertices, b.faces
        if float(mv[:, 2].min()) > 0.1:
            continue
        mp0, mp1, mp2 = mv[mt[:, 0]], mv[mt[:, 1]], mv[mt[:, 2]]
        m_on_z0 = (mp0[:, 2] <= 0.1) & (mp1[:, 2] <= 0.1) & (mp2[:, 2] <= 0.1)
        if np.any(m_on_z0):
            all_pts.append(((mp0[m_on_z0] + mp1[m_on_z0] + mp2[m_on_z0]) / 3.0)[:, :2])
        all_pts.append(mv[mv[:, 2] <= 0.1, :2])
    if not all_pts:
        issues.append(f"[SUBJECT_NO_Z0_BASE] {name}: subject has no bottom vertices at z=0")
        return
    subj_pts = np.vstack(all_pts)
    cov_bot = points_covered_by_tris_xy(subj_pts, b0, b1, b2, bcz)
    cov_top = points_covered_by_tris_xy(subj_pts, t0, t1, t2, tcz)
    pct_bot = float(np.mean(cov_bot)) * 100.0
    pct_top = float(np.mean(cov_top)) * 100.0
    print(
        f"  [Backplate] {name}: z0_area={area_bot:.1f} | z={bt:.2f}_area={area_top:.1f} "
        f"| inner_arch={inner_arch_area:.1f} | bodies={len(bodies)} moon_x=[{moon_body.bounds[0,0]:.1f},{moon_body.bounds[1,0]:.1f}] "
        f"subj_pts={len(subj_pts)} cov_z0={pct_bot:.0f}% cov_bt={pct_top:.0f}%"
    )
    if not (np.all(cov_bot) and np.all(cov_top)):
        issues.append(f"[MOON_UNSUPPORTED] {name}: subject base coverage z0={pct_bot:.1f}%, z={bt:.2f}={pct_top:.1f}%")


def check_string_art_z_gap(name: str, sv: np.ndarray, st: np.ndarray, min_gap: float = 0.80):
    """Assert every pair of consecutive crossing string-art strands has ΔZ_gap >= min_gap mm."""
    if len(sv) == 0 or len(st) == 0:
        issues.append(f"[STRING_EMPTY] {name}")
        return
    tm = trimesh.Trimesh(vertices=sv, faces=st, process=True)
    bodies = list(tm.split(only_watertight=False))
    z_bands = sorted([(float(b.bounds[0, 2]), float(b.bounds[1, 2])) for b in bodies], key=lambda pair: (pair[0], pair[1]))
    if len(z_bands) < 2:
        issues.append(f"[STRING_TOO_FEW] {name}: only {len(z_bands)} strands")
        return
    gaps = [z_bands[i + 1][0] - z_bands[i][1] for i in range(len(z_bands) - 1)]
    min_obs = min(gaps)
    print(f"  [StringGap] {name:30s}: strands={len(z_bands):3d} | min_dZ_gap={min_obs:.3f} mm")
    if min_obs < min_gap - 1e-4:
        issues.append(f"[STRING_Z_GAP_TOO_SMALL] {name}: min_dZ_gap={min_obs:.3f} mm < {min_gap:.2f} mm ({len(z_bands)} strands)")


def check_parting_plug_fit(label: str, pv: np.ndarray, pt: np.ndarray, sb_params: SantaBeardParams, comb_v: np.ndarray | None = None):
    """Assert parting_plug insert core (at z=6.0) fits strictly inside real rounded mouth_poly with zero interference."""
    mouth_poly = _build_mouth_polygon_sz(sb_params)
    if mouth_poly is None:
        issues.append(f"[MOUTH_POLY_EMPTY] {label}")
        return
    tm = trimesh.Trimesh(vertices=pv, faces=pt, process=True)
    # Cross-section cleanly cuts the insert core (above backing plate & shoulder grip ribs, below parting ridge)
    sec = tm.section(plane_origin=[0.0, 0.0, 6.0], plane_normal=[0.0, 0.0, 1.0])
    if sec is None:
        issues.append(f"[PLUG_SLICE_EMPTY] {label}: parting_plug cross-section at z=6.0 is empty")
        return
    loops = [ShpPolygon(loop[:, :2]) for loop in sec.discrete if len(loop) >= 4]
    if not loops:
        issues.append(f"[PLUG_SLICE_NO_LOOP] {label}: no closed loop at z=6.0")
        return
    plug_poly = shp_unary_union(loops).buffer(0)
    p_minx, p_miny, p_maxx, p_maxy = plug_poly.bounds
    m_minx, m_miny, m_maxx, m_maxy = mouth_poly.bounds
    plug_w = float(p_maxx - p_minx)
    mouth_w = float(m_maxx - m_minx)
    side_gap = 0.5 * (mouth_w - plug_w)

    plug_c = shp_translate(plug_poly, xoff=-0.5 * (p_minx + p_maxx), yoff=-0.5 * (p_miny + p_maxy))
    mouth_c = shp_translate(mouth_poly, xoff=-0.5 * (m_minx + m_maxx), yoff=-0.5 * (m_miny + m_maxy))

    best_diff = float("inf")
    best_clr = -1.0
    for dy in np.linspace(-2.5, 2.5, 101):
        cand = shp_translate(plug_c, yoff=float(dy))
        diff = float(cand.difference(mouth_c).area)
        if diff < best_diff:
            best_diff = diff
        if diff <= 1e-4:
            clr = float(cand.boundary.distance(mouth_c.boundary))
            if clr > best_clr:
                best_clr = clr

    print(
        f"  [PlugFit]   {label:12s} | core_w={plug_w:.2f} mm | real_mouth_w={mouth_w:.2f} mm "
        f"| side_gap={side_gap:.3f} mm | min_diff_area={best_diff:.4f} mm^2 | min_clr={best_clr:.3f} mm"
    )
    if best_diff > 1e-3:
        issues.append(
            f"[PLUG_INTERFERES_MOUTH] {label}: core_w={plug_w:.2f} > real_mouth_w={mouth_w:.2f}, "
            f"overflow_area={best_diff:.3f} mm^2"
        )
    if not (0.25 <= side_gap <= 0.70):
        issues.append(
            f"[PLUG_FIT_OUT_OF_RANGE] {label}: core_w={plug_w:.2f} mm, real_mouth_w={mouth_w:.2f} mm, "
            f"side_gap={side_gap:.3f} mm (expected [0.25, 0.70])"
        )
    if comb_v is not None and len(comb_v) > 0:
        x_gap_comb = float(comb_v[:, 0].min() - pv[:, 0].max())
        if x_gap_comb < 1.0:
            issues.append(f"[PLUG_COMB_COLLISION] {label}: gap={x_gap_comb:.2f} mm")


def check_3mf_package(tag: str, mf_bytes: bytes, expected_tris: int, multicolor: bool, printer: str, check_sac_infill: bool = False):
    """Validate 3MF XML, extruder assignments, filament slots, Elegoo CC/A1 mini settings, and local overrides."""
    with zipfile.ZipFile(io.BytesIO(mf_bytes)) as z:
        root = ET.fromstring(z.read("3D/3dmodel.model"))
        t_cnt = len(root.findall(".//m:triangle", M_NS))
        if t_cnt != expected_tris:
            issues.append(f"[3MF_TRI_MISMATCH] {tag}: {t_cnt} vs {expected_tris}")

        items = root.findall(".//m:build/m:item", M_NS)
        if not items:
            issues.append(f"[3MF_NO_BUILD_ITEM] {tag}")
        else:
            tr = items[0].attrib.get("transform", "").strip()
            expected_center = "90 90 0" if printer == "a1_mini" else "128 128 0"
            if not tr.endswith(expected_center):
                issues.append(f"[3MF_BAD_CENTER] {tag}: transform='{tr}', expected ending '{expected_center}'")

        bases = root.findall(".//m:basematerials/m:base", M_NS)
        if not multicolor and len(bases) > 1:
            issues.append(f"[3MF_UNEXPECTED_MULTISLOT] {tag}: found {len(bases)} <base> materials in single-color mode")
        if multicolor and len(bases) < 2:
            issues.append(f"[3MF_NO_MULTISLOT] {tag}: expected >=2 <base> materials in multicolor mode, got {len(bases)}")

        cfg = json.loads(z.read("Metadata/project_settings.config").decode("utf-8"))
        ms = ET.fromstring(z.read("Metadata/model_settings.config"))
        part_els = ms.findall(".//part")
        part_extruders = {}
        part_infill = {}
        for pel in part_els:
            meta = {m.attrib["key"]: m.attrib["value"] for m in pel.findall("metadata") if "key" in m.attrib and "value" in m.attrib}
            pname = meta.get("name", "")
            part_extruders[pname] = meta.get("extruder")
            if "sparse_infill_density" in meta:
                part_infill[pname] = meta["sparse_infill_density"]

        if not multicolor:
            bad_ext = {k: v for k, v in part_extruders.items() if v != "1"}
            if bad_ext:
                issues.append(f"[3MF_EXTRUDER_NOT_1] {tag}: {bad_ext}")
            if len(cfg.get("filament_colour", [])) != 1:
                issues.append(f"[3MF_FILAMENT_SLOTS] {tag}: expected 1 slot, got {cfg.get('filament_colour')}")
        else:
            if len(set(part_extruders.values())) < 2:
                issues.append(f"[3MF_MULTICOLOR_SAME_EXT] {tag}: {part_extruders}")
            if len(cfg.get("filament_colour", [])) < 2:
                issues.append(f"[3MF_MULTICOLOR_SLOTS] {tag}: {cfg.get('filament_colour')}")

        if check_sac_infill and not any(("sacrificial_wall" in k.lower() or "sacrificial wall" in k.lower() or "牺牲墙" in k) and v == "5%" for k, v in part_infill.items()):
            issues.append(f"[3MF_SAC_INFILL] {tag}: expected sacrificial_wall sparse_infill_density='5%', got {part_infill}")

        if printer == "elegoo_cc":
            exp_vals = {
                "nozzle_temperature": ["215"],
                "additional_cooling_fan_speed": ["30"],
                "wipe": ["0"],
                "textured_plate_temp": ["60"],
            }
            for k, exp_v in exp_vals.items():
                got = cfg.get(k)
                if not multicolor and got != exp_v:
                    issues.append(f"[3MF_ELEGOO_CFG] {tag}: {k}={got!r}, expected {exp_v!r}")
                elif multicolor and (not isinstance(got, list) or not got or any(x != exp_v[0] for x in got)):
                    issues.append(f"[3MF_ELEGOO_CFG_MC] {tag}: {k}={got!r}, expected all {exp_v[0]!r}")

        print(
            f"  [3MF]       {tag:28s} | mc={str(multicolor):5s} | printer={printer:9s} "
            f"| slots={len(cfg.get('filament_colour', []))} | ext={part_extruders} | local_infill={part_infill}"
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
            t_cnt = len(root.findall(".//m:triangle", M_NS))
            if t_cnt != len(res["tris"]):
                issues.append(f"[3MF_TRI_MISMATCH] santa/{name}: {t_cnt} vs {len(res['tris'])}")

    print("\n=== 2. STYLING JIG KIT ===")
    jig = generate_styling_jig_kit()
    for pk, (pv, pt) in jig["parts"].items():
        check_mesh(f"jig/{pk}", pv, pt, check_z0=True)
    check_parting_plug_fit(
        "default",
        jig["parts"]["parting_plug"][0],
        jig["parts"]["parting_plug"][1],
        SantaBeardParams(),
        comb_v=jig["parts"]["beard_comb"][0],
    )
    classic_sb = SantaBeardParams(
        jaw_width=136.0, jaw_depth=82.0, wrap_angle_deg=88.0, total_height=86.0,
        sideburn_bottom_z=34.0, sideburn_top_z=72.0, mouth_half_width=23.0,
        mouth_bottom_z=39.0, mouth_top_z=64.0,
    )
    jig_classic = generate_styling_jig_kit(
        mouth_half_width=classic_sb.mouth_half_width,
        mouth_height=classic_sb.mouth_top_z - classic_sb.mouth_bottom_z,
    )
    check_parting_plug_fit(
        "classic",
        jig_classic["parts"]["parting_plug"][0],
        jig_classic["parts"]["parting_plug"][1],
        classic_sb,
        comb_v=jig_classic["parts"]["beard_comb"][0],
    )

    print("\n=== 3. GRASS GRID EDGE CASES & 3MF PROFILES ===")
    gg_cases = [
        ("1x1_dual_gf", GrassGridParams(use_gridfinity=True, grid_x=1, grid_y=1, dual_face_to_face=True), 41.5),
        ("2x1_single_gf", GrassGridParams(use_gridfinity=True, grid_x=2, grid_y=1, dual_face_to_face=False), 83.5),
        ("3x1_single_gf", GrassGridParams(use_gridfinity=True, grid_x=3, grid_y=1, dual_face_to_face=False), 125.5),
        ("custom_rect_0.2", GrassGridParams(use_gridfinity=False, custom_width=60, custom_depth=45, layer_height=0.20, blade_width=0.42, blade_height=0.40), 60.0),
    ]
    gg_2x1_res = None
    for name, p, exp_w in gg_cases:
        res = generate_grass_grid(p)
        for pk, (pv, pt) in res["parts"].items():
            check_mesh(f"grass/{name}/{pk}", pv, pt, check_z0=(pk != "strands"))
        bv = res["parts"]["base"][0]
        actual_w = float(bv[:, 0].max() - bv[:, 0].min())
        if abs(actual_w - exp_w) > 0.05:
            issues.append(f"[GRASS_BASE_WIDTH] {name}: width={actual_w:.2f} mm, expected {exp_w:.2f} mm")
        infill = res["stats"]["slicer_profile"].get("sparse_infill_density")
        if infill != "15%":
            issues.append(f"[GRASS_INFILL] {name}: sparse_infill_density={infill!r}, expected '15%'")
        if name == "2x1_single_gf":
            gg_2x1_res = res

    if gg_2x1_res is not None:
        colors = {"base": "#15803D", "strands": "#22C55E", "sacrificial_wall": "#F59E0B"}
        prof = gg_2x1_res["stats"]["slicer_profile"]
        mf_def = mesh_to_3mf_bytes(
            gg_2x1_res["verts"], gg_2x1_res["tris"], "grass_2x1_default", prof,
            parts=gg_2x1_res["parts"], part_colors=colors, multicolor=False, printer_profile="elegoo_cc",
        )
        check_3mf_package("grass_2x1/default_elegoo", mf_def, len(gg_2x1_res["tris"]), False, "elegoo_cc", check_sac_infill=True)

        mf_mc = mesh_to_3mf_bytes(
            gg_2x1_res["verts"], gg_2x1_res["tris"], "grass_2x1_mc", prof,
            parts=gg_2x1_res["parts"], part_colors=colors, multicolor=True, printer_profile="elegoo_cc",
        )
        check_3mf_package("grass_2x1/multicolor", mf_mc, len(gg_2x1_res["tris"]), True, "elegoo_cc", check_sac_infill=True)

        mf_a1m = mesh_to_3mf_bytes(
            gg_2x1_res["verts"], gg_2x1_res["tris"], "grass_2x1_a1mini", prof,
            parts=gg_2x1_res["parts"], part_colors=colors, multicolor=False, printer_profile="a1_mini",
        )
        check_3mf_package("grass_2x1/a1_mini", mf_a1m, len(gg_2x1_res["tris"]), False, "a1_mini", check_sac_infill=True)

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
        ("string_84_hyperbola", SuspendedSceneParams(scene_type="string_art", frame_style="rect", frame_width=84, frame_height=84, frame_depth=60, string_art_chords=32, strand_width=0.42, string_pattern="hyperbola"), None),
        ("string_84_heart", SuspendedSceneParams(scene_type="string_art", frame_style="rect", frame_width=84, frame_height=84, frame_depth=60, string_art_chords=32, strand_width=0.42, string_pattern="heart"), None),
        ("string_84_star", SuspendedSceneParams(scene_type="string_art", frame_style="rect", frame_width=84, frame_height=84, frame_depth=60, string_art_chords=32, strand_width=0.42, string_pattern="star"), None),
        ("string_dense_60_d42", SuspendedSceneParams(scene_type="string_art", frame_style="rect", frame_width=84, frame_height=84, frame_depth=42, string_art_chords=60, strand_width=0.42, string_pattern="hyperbola"), None),
        ("custom_stl_water", SuspendedSceneParams(scene_type="water_suspended", frame_style="arch"), custom_stl),
        ("custom_stl_rain", SuspendedSceneParams(scene_type="rain_mushroom", frame_style="rect"), custom_stl),
    ]
    for name, p, stl_b in ss_cases:
        res = generate_suspended_scene(p, custom_stl_bytes=stl_b)
        part_tms = {}
        for pk, (pv, pt) in res["parts"].items():
            if len(pv) > 0:
                part_tms[pk] = check_mesh(f"suspended/{name}/{pk}", pv, pt, check_z0=(pk == "frame"))

        fv, ft = res["parts"]["frame"]
        sv, st = res["parts"]["strands"]

        if name == "rain_rect" and "frame" in part_tms:
            topo_n, spatial_n = count_spatial_components(part_tms["frame"], min_overlap=0.05)
            print(f"  [FrameConn] rain_rect/frame: topo_bodies={topo_n}, spatial_components={spatial_n}")
            if topo_n != 1 or spatial_n != 1:
                issues.append(f"[RAIN_RECT_DISCONNECTED] rain_rect/frame has topo={topo_n}, spatial={spatial_n} (expected 1)")

        if name == "water_arch":
            check_water_arch_backplate(name, p, fv, ft, res["parts"]["subject"][0], res["parts"]["subject"][1])

        if p.scene_type == "string_art":
            check_string_art_z_gap(name, sv, st, min_gap=0.80)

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
        sys.exit(1)


if __name__ == "__main__":
    main()
