# -*- coding: utf-8 -*-
"""
LCD Resin GK Key & Socket (桩位) Engine.

Supports:
  - gk_dkey   : Anti-rotation D-shape male peg + air/glue relief groove + lead-in chamfer (LCD GK default)
  - plug_cyl  : Cylindrical integral peg + glue groove + chamfer (ref screenshot 1)
  - dowel     : Blind sockets on both sides + separate printable dowel pin
  - pin_hole  : Tiny brass/steel rod hole (Ø1.0 / 1.5 / 2.0 mm) for thin leaves/handles
  - none      : Clean flat cut only

Safety rules:
  - Exact maximum inscribed circle via shapely.ops.polylabel (never puts a peg on the edge)
  - 3D ray-cast depth validation inside both mating solids (never pokes out the back of a thin limb/neck)
  - Auto-degrades thin interfaces with clear warning instead of piercing the shell
"""

from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Dict, List, Optional, Tuple

import manifold3d as m3d
import numpy as np
import trimesh
from shapely.geometry import Polygon
from shapely.ops import polylabel


@dataclass
class PegConfig:
    peg_type: str = "gk_dkey"  # gk_dkey | plug_cyl | dowel | pin_hole | none
    radial_clearance: float = 0.15  # LCD resin default (mm, one-sided)
    depth_clearance: float = 0.40  # Bottom relief for cured resin puddle / glue
    min_wall: float = 1.50  # Minimum wall margin around peg/socket (mm)
    chamfer: float = 0.35  # Lead-in chamfer at mouth & tip (mm)
    glue_groove: bool = True  # Relief channel to prevent 502/AB glue piston lock
    max_radius: float = 6.0  # mm
    min_radius: float = 1.0  # mm
    pin_hole_diameter: float = 1.5  # mm for pin_hole mode
    aspect_depth: float = 2.0  # depth / radius multiplier


@dataclass
class JointReport:
    joint_id: str
    part_a: str
    part_b: str
    peg_type_requested: str
    peg_type_used: str
    center: List[float]
    normal: List[float]
    inradius_mm: float
    peg_radius_mm: float
    depth_male_mm: float
    depth_female_mm: float
    radial_clearance_mm: float
    depth_clearance_mm: float
    wall_margin_mm: float
    status: str  # ok | degraded | skipped
    note: str = ""
    male_owner: str = ""  # "a" | "b" | "dowel"


def _orthonormal_basis(normal: np.ndarray) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    n = np.asarray(normal, dtype=np.float64)
    n /= max(float(np.linalg.norm(n)), 1e-12)
    ref = np.array([1.0, 0.0, 0.0]) if abs(n[0]) < 0.85 else np.array([0.0, 1.0, 0.0])
    u = np.cross(n, ref)
    u /= max(float(np.linalg.norm(u)), 1e-12)
    v = np.cross(n, u)
    v /= max(float(np.linalg.norm(v)), 1e-12)
    return u, v, n


def _frame_to_mat3x4(origin: np.ndarray, u: np.ndarray, v: np.ndarray, n: np.ndarray) -> List[List[float]]:
    """Build 3x4 affine matrix mapping local (+X=u, +Y=v, +Z=n) to world."""
    return [
        [float(u[0]), float(v[0]), float(n[0]), float(origin[0])],
        [float(u[1]), float(v[1]), float(n[1]), float(origin[1])],
        [float(u[2]), float(v[2]), float(n[2]), float(origin[2])],
    ]


def _make_2d_profile(
    radius: float,
    kind: str,
    glue_groove: bool = True,
    segments: int = 36,
) -> Polygon:
    """Create 2D cross-section polygon centered at (0, 0) in mm."""
    ang = np.linspace(0.0, 2.0 * np.pi, segments, endpoint=False)
    pts = np.stack([radius * np.cos(ang), radius * np.sin(ang)], axis=1)

    if kind == "gk_dkey":
        # Flat anti-rotation face on +Y side at y = 0.72 * r
        flat_y = 0.72 * radius
        pts[:, 1] = np.minimum(pts[:, 1], flat_y)
        poly = Polygon(pts).buffer(0)
        if glue_groove and radius >= 1.2:
            # Small air/glue relief notch on -Y side so 502/AB glue can escape
            gw = 0.28 * radius
            gd = 0.20 * radius
            notch = Polygon([
                (-gw * 0.5, -radius - 0.5),
                (gw * 0.5, -radius - 0.5),
                (gw * 0.35, -radius + gd),
                (-gw * 0.35, -radius + gd),
            ])
            poly = poly.difference(notch)
        return poly.buffer(0)

    poly = Polygon(pts).buffer(0)
    if kind == "plug_cyl" and glue_groove and radius >= 1.4:
        gw = 0.24 * radius
        gd = 0.16 * radius
        notch = Polygon([
            (-gw * 0.5, -radius - 0.5),
            (gw * 0.5, -radius - 0.5),
            (gw * 0.35, -radius + gd),
            (-gw * 0.35, -radius + gd),
        ])
        poly = poly.difference(notch)
    return poly.buffer(0)


def _extrude_profile_poly(poly: Polygon, height: float, z0: float = 0.0, scale_top: Tuple[float, float] = (1.0, 1.0)) -> m3d.Manifold:
    """Extrude a shapely Polygon (taking largest exterior ring, forced CCW for manifold3d)."""
    if poly.geom_type == "MultiPolygon":
        poly = max(poly.geoms, key=lambda g: g.area)
    coords = list(poly.exterior.coords)[:-1]
    if not poly.exterior.is_ccw:
        coords = list(reversed(coords))
    cs = m3d.CrossSection([[(float(x), float(y)) for x, y in coords]])
    m = m3d.Manifold.extrude(cs, float(height), n_divisions=1, twist_degrees=0.0, scale_top=scale_top)
    if m.volume() <= 1e-4:
        raise ValueError("Extruded peg/socket profile produced an empty manifold!")
    if abs(z0) > 1e-9:
        m = m.translate([0.0, 0.0, float(z0)])
    return m


def _build_key_solid(
    radius: float,
    length: float,
    kind: str,
    chamfer: float,
    glue_groove: bool,
    root_embed: float = 1.2,
) -> m3d.Manifold:
    """Build male peg solid extending from z = -root_embed (buried inside parent) to z = +length."""
    base_poly = _make_2d_profile(radius, kind, glue_groove=glue_groove)
    ch = min(chamfer, length * 0.28, radius * 0.25)
    body_h = max(0.4, length - ch)
    body = _extrude_profile_poly(base_poly, root_embed + body_h, z0=-root_embed)
    if ch > 0.05:
        s = max(0.55, (radius - ch * 0.85) / radius)
        tip = _extrude_profile_poly(base_poly, ch, z0=body_h, scale_top=(s, s))
        return body + tip
    return body


def _build_socket_cutter(
    radius: float,
    depth: float,
    kind: str,
    radial_clearance: float,
    depth_clearance: float,
    chamfer: float,
    glue_groove: bool,
    mouth_overcut: float = 0.6,
) -> m3d.Manifold:
    """Build female socket negative solid extending from z = -mouth_overcut into +Z."""
    # Offset profile outward by radial_clearance for true uniform wall gap
    r_hole = radius + radial_clearance
    base_poly = _make_2d_profile(r_hole, kind, glue_groove=False)
    total_depth = depth + depth_clearance
    # Straight bore extending slightly outside the cut plane (-mouth_overcut) to avoid coplanar artifacts
    bore = _extrude_profile_poly(base_poly, total_depth + mouth_overcut, z0=-mouth_overcut)
    # Flared entry chamfer at z = 0..chamfer to prevent resin edge chipping / elephant-foot binding
    ch = min(chamfer, total_depth * 0.25, radius * 0.30)
    if ch > 0.05:
        flare_poly = base_poly.buffer(ch * 0.9, join_style=2)
        if flare_poly.geom_type == "MultiPolygon":
            flare_poly = max(flare_poly.geoms, key=lambda g: g.area)
        s_in = max(0.5, r_hole / max(r_hole + ch * 0.9, 1e-6))
        flare = _extrude_profile_poly(flare_poly, ch + 0.05, z0=-0.05, scale_top=(s_in, s_in))
        bore = bore + flare
    return bore


def _ray_available_depth(
    mesh: trimesh.Trimesh,
    center: np.ndarray,
    direction: np.ndarray,
    u: np.ndarray,
    v: np.ndarray,
    sample_r: float,
    max_probe: float = 25.0,
) -> float:
    """
    Estimate safe straight depth inside `mesh` starting slightly past `center`
    going along `direction`, probing center + 4 rim offsets.
    """
    d = direction / max(float(np.linalg.norm(direction)), 1e-12)
    eps = 0.15
    origins = [
        center + d * eps,
        center + d * eps + u * sample_r,
        center + d * eps - u * sample_r,
        center + d * eps + v * sample_r,
        center + d * eps - v * sample_r,
    ]
    dirs = np.tile(d, (len(origins), 1))
    origins_arr = np.asarray(origins, dtype=np.float64)
    try:
        locs, ray_idx, _ = mesh.ray.intersects_location(
            ray_origins=origins_arr,
            ray_directions=dirs,
            multiple_hits=True,
        )
    except Exception:
        return max_probe * 0.5

    if len(locs) == 0:
        return max_probe * 0.5

    best_per_ray: List[float] = []
    for ri in range(len(origins)):
        hits = locs[ray_idx == ri]
        if len(hits) == 0:
            continue
        dists = (hits - origins_arr[ri]) @ d
        pos = dists[dists > 0.2]
        if len(pos) > 0:
            best_per_ray.append(float(pos.min()) + eps)
    if not best_per_ray:
        return max_probe * 0.5
    return min(best_per_ray)


def manifold_to_trimesh(m: m3d.Manifold) -> trimesh.Trimesh:
    out = m.to_mesh()
    verts = np.asarray(out.vert_properties[:, :3], dtype=np.float64)
    faces = np.asarray(out.tri_verts, dtype=np.int32)
    return trimesh.Trimesh(vertices=verts, faces=faces, process=False)


def trimesh_to_manifold(tm: trimesh.Trimesh) -> m3d.Manifold:
    v = np.asarray(tm.vertices, dtype=np.float32)
    f = np.asarray(tm.faces, dtype=np.uint32)
    return m3d.Manifold(m3d.Mesh(vert_properties=v, tri_verts=f))


def place_joint_connector(
    part_a_m: m3d.Manifold,
    part_b_m: m3d.Manifold,
    part_a_name: str,
    part_b_name: str,
    seam_origin: np.ndarray,
    seam_normal: np.ndarray,
    seam_poly_2d: Polygon,
    cfg: PegConfig,
    joint_id: str,
    seam_basis: Optional[Tuple[np.ndarray, np.ndarray, np.ndarray]] = None,
) -> Tuple[m3d.Manifold, m3d.Manifold, Optional[m3d.Manifold], Optional[m3d.Manifold], JointReport]:
    """
    Add mating key & socket between part_a (receives socket or dowel hole)
    and part_b (receives male peg protruding toward -normal, or dowel hole).

    seam_normal points from part_a toward part_b.

    Returns:
      (new_part_a, new_part_b, dowel_pin_world_or_None, visual_peg_xray_or_None, report)
    """
    if seam_basis is None:
        u, v, n = _orthonormal_basis(seam_normal)
    else:
        u, v, n = seam_basis

    if cfg.peg_type == "none" or seam_poly_2d.is_empty or seam_poly_2d.area < 2.0:
        rep = JointReport(
            joint_id=joint_id, part_a=part_a_name, part_b=part_b_name,
            peg_type_requested=cfg.peg_type, peg_type_used="none",
            center=seam_origin.round(3).tolist(), normal=n.round(4).tolist(),
            inradius_mm=0.0, peg_radius_mm=0.0, depth_male_mm=0.0, depth_female_mm=0.0,
            radial_clearance_mm=cfg.radial_clearance, depth_clearance_mm=cfg.depth_clearance,
            wall_margin_mm=0.0, status="skipped", note="切面过小或选择无桩",
        )
        return part_a_m, part_b_m, None, None, rep

    # Compute exact maximum inscribed circle via polylabel
    poly = seam_poly_2d.buffer(0)
    if poly.geom_type == "MultiPolygon":
        poly = max(poly.geoms, key=lambda g: g.area)
    pole = polylabel(poly, tolerance=0.05)
    inradius = float(poly.exterior.distance(pole))
    if poly.interiors:
        for hole in poly.interiors:
            inradius = min(inradius, float(hole.distance(pole)))

    world_center = seam_origin + u * float(pole.x) + v * float(pole.y)
    # Decide safe peg radius & mode
    used_type = cfg.peg_type
    note = ""
    status = "ok"

    max_safe_r = inradius - cfg.min_wall - cfg.radial_clearance
    if used_type == "pin_hole":
        r_peg = cfg.pin_hole_diameter * 0.5
        if inradius < r_peg + 0.65:
            status = "skipped"
            note = f"截面太细（内切半径 {inradius:.2f} mm），连 Ø{cfg.pin_hole_diameter:.1f} mm 铜棒孔都会穿壁"
            rep = JointReport(
                joint_id=joint_id, part_a=part_a_name, part_b=part_b_name,
                peg_type_requested=cfg.peg_type, peg_type_used="none",
                center=world_center.round(3).tolist(), normal=n.round(4).tolist(),
                inradius_mm=round(inradius, 2), peg_radius_mm=0.0,
                depth_male_mm=0.0, depth_female_mm=0.0,
                radial_clearance_mm=cfg.radial_clearance, depth_clearance_mm=cfg.depth_clearance,
                wall_margin_mm=round(inradius, 2), status=status, note=note,
            )
            return part_a_m, part_b_m, None, None, rep
    elif max_safe_r < cfg.min_radius:
        # Thin feature (leaf stem / mic handle / garbage grabber)!
        # Gracefully degrade to brass pin hole if feasible, else skip safely
        if inradius >= 1.35:
            used_type = "pin_hole"
            r_peg = 0.75 if inradius >= 1.55 else 0.50
            status = "degraded"
            note = f"截面偏细（内切半径 {inradius:.2f} mm），已自动降级为 Ø{r_peg * 2:.1f} mm 铜棒定位孔防穿模"
        else:
            status = "skipped"
            note = f"截面过细（内切半径 {inradius:.2f} mm），已跳过打桩避免捅穿（建议改粘接或保留一体）"
            rep = JointReport(
                joint_id=joint_id, part_a=part_a_name, part_b=part_b_name,
                peg_type_requested=cfg.peg_type, peg_type_used="none",
                center=world_center.round(3).tolist(), normal=n.round(4).tolist(),
                inradius_mm=round(inradius, 2), peg_radius_mm=0.0,
                depth_male_mm=0.0, depth_female_mm=0.0,
                radial_clearance_mm=cfg.radial_clearance, depth_clearance_mm=cfg.depth_clearance,
                wall_margin_mm=round(inradius, 2), status=status, note=note,
            )
            return part_a_m, part_b_m, None, None, rep
    else:
        r_peg = min(max_safe_r, inradius * 0.48, cfg.max_radius)
        r_peg = max(cfg.min_radius, r_peg)

    # Probe real 3D body depth in both halves along -n (into A) and +n (into B)
    tm_a = manifold_to_trimesh(part_a_m)
    tm_b = manifold_to_trimesh(part_b_m)
    avail_a = _ray_available_depth(tm_a, world_center, -n, u, v, r_peg * 0.85)
    avail_b = _ray_available_depth(tm_b, world_center, n, u, v, r_peg * 0.85)

    safe_depth_a = max(0.0, avail_a - cfg.min_wall - cfg.depth_clearance)
    safe_depth_b = max(0.0, avail_b - cfg.min_wall - cfg.depth_clearance)
    target_depth = float(np.clip(r_peg * cfg.aspect_depth, 2.5, 9.0))

    dowel_world: Optional[m3d.Manifold] = None
    xray_peg: Optional[m3d.Manifold] = None
    mat_to_a = _frame_to_mat3x4(world_center, u, -v, -n)  # +Z points INTO part A
    mat_to_b = _frame_to_mat3x4(world_center, u, v, n)     # +Z points INTO part B

    if used_type in ("dowel", "pin_hole"):
        d_a = min(target_depth, safe_depth_a)
        d_b = min(target_depth, safe_depth_b)
        d_each = min(d_a, d_b)
        if d_each < 1.8:
            status = "skipped"
            note = f"可用深度不足（A:{avail_a:.1f}mm / B:{avail_b:.1f}mm），跳过打桩防止穿背"
            rep = JointReport(
                joint_id=joint_id, part_a=part_a_name, part_b=part_b_name,
                peg_type_requested=cfg.peg_type, peg_type_used="none",
                center=world_center.round(3).tolist(), normal=n.round(4).tolist(),
                inradius_mm=round(inradius, 2), peg_radius_mm=0.0,
                depth_male_mm=0.0, depth_female_mm=0.0,
                radial_clearance_mm=cfg.radial_clearance, depth_clearance_mm=cfg.depth_clearance,
                wall_margin_mm=round(inradius - r_peg, 2), status=status, note=note,
            )
            return part_a_m, part_b_m, None, None, rep

        prof_kind = "gk_dkey" if used_type == "dowel" else "plug_cyl"
        clr = cfg.radial_clearance if used_type == "dowel" else min(0.10, cfg.radial_clearance)
        sock_a = _build_socket_cutter(r_peg, d_each, prof_kind, clr, cfg.depth_clearance, cfg.chamfer, False).transform(mat_to_a)
        sock_b = _build_socket_cutter(r_peg, d_each, prof_kind, clr, cfg.depth_clearance, cfg.chamfer, False).transform(mat_to_b)
        # Note: mirror Y for mat_to_a vs mat_to_b so D-flat aligns in world space!
        # Wait: because mat_to_a flipped v -> -v, D-flat (+Y) would flip! Use same (u, v) orientation by building sock_a going -Z instead!
        if used_type == "dowel":
            sock_a_local = _build_socket_cutter(r_peg, d_each, prof_kind, clr, cfg.depth_clearance, cfg.chamfer, False)
            sock_a = sock_a_local.scale([1.0, -1.0, 1.0]) if False else sock_a_local.mirror([0.0, 1.0, 0.0])
            sock_a = sock_a.transform(mat_to_a)
        new_a = part_a_m - sock_a
        new_b = part_b_m - sock_b

        if used_type == "dowel":
            # Build standalone dowel pin centered at origin in local space
            pin_len = d_each * 2.0 - 0.3  # slight total axial slack
            pin_local = _build_key_solid(r_peg, pin_len, "gk_dkey", cfg.chamfer, cfg.glue_groove, root_embed=0.0)
            pin_local = pin_local.translate([0.0, 0.0, -pin_len * 0.5])
            dowel_world = pin_local.transform(mat_to_b)
            xray_peg = dowel_world
        else:
            pin_local = _extrude_profile_poly(_make_2d_profile(r_peg, "plug_cyl", False), d_each * 2.0, z0=-d_each)
            xray_peg = pin_local.transform(mat_to_b)

        wall_margin = inradius - r_peg - clr
        rep = JointReport(
            joint_id=joint_id, part_a=part_a_name, part_b=part_b_name,
            peg_type_requested=cfg.peg_type, peg_type_used=used_type,
            center=world_center.round(3).tolist(), normal=n.round(4).tolist(),
            inradius_mm=round(inradius, 2), peg_radius_mm=round(r_peg, 2),
            depth_male_mm=round(d_each, 2), depth_female_mm=round(d_each + cfg.depth_clearance, 2),
            radial_clearance_mm=round(clr, 3), depth_clearance_mm=round(cfg.depth_clearance, 2),
            wall_margin_mm=round(wall_margin, 2), status=status, note=note,
            male_owner="dowel",
        )
        return new_a, new_b, dowel_world, xray_peg, rep

    # Integral male peg (gk_dkey or plug_cyl): protrudes from part_b into socket on part_a
    # Choose deeper side as socket receiver to maximize structural lock
    if safe_depth_a >= safe_depth_b:
        depth = min(target_depth, safe_depth_a)
        male_on_b = True
    else:
        depth = min(target_depth, safe_depth_b)
        male_on_b = False

    if depth < 1.8:
        status = "skipped"
        note = f"可用深度不足（A:{avail_a:.1f}mm / B:{avail_b:.1f}mm），跳过打桩防止穿背"
        rep = JointReport(
            joint_id=joint_id, part_a=part_a_name, part_b=part_b_name,
            peg_type_requested=cfg.peg_type, peg_type_used="none",
            center=world_center.round(3).tolist(), normal=n.round(4).tolist(),
            inradius_mm=round(inradius, 2), peg_radius_mm=0.0,
            depth_male_mm=0.0, depth_female_mm=0.0,
            radial_clearance_mm=cfg.radial_clearance, depth_clearance_mm=cfg.depth_clearance,
            wall_margin_mm=round(inradius - r_peg, 2), status=status, note=note,
        )
        return part_a_m, part_b_m, None, None, rep

    if male_on_b:
        # Peg roots in B, protrudes along -n (mat_to_a has +Z = -n, +Y = -v)
        peg_local = _build_key_solid(r_peg, depth, used_type, cfg.chamfer, cfg.glue_groove, root_embed=1.4)
        sock_local = _build_socket_cutter(r_peg, depth, used_type, cfg.radial_clearance, cfg.depth_clearance, cfg.chamfer, cfg.glue_groove)
        peg_w = peg_local.transform(mat_to_a)
        sock_w = sock_local.transform(mat_to_a)
        new_a = part_a_m - sock_w
        new_b = part_b_m + peg_w
        xray_peg = peg_w
    else:
        peg_local = _build_key_solid(r_peg, depth, used_type, cfg.chamfer, cfg.glue_groove, root_embed=1.4)
        sock_local = _build_socket_cutter(r_peg, depth, used_type, cfg.radial_clearance, cfg.depth_clearance, cfg.chamfer, cfg.glue_groove)
        peg_w = peg_local.transform(mat_to_b)
        sock_w = sock_local.transform(mat_to_b)
        new_a = part_a_m + peg_w
        new_b = part_b_m - sock_w
        xray_peg = peg_w

    wall_margin = inradius - r_peg - cfg.radial_clearance
    rep = JointReport(
        joint_id=joint_id, part_a=part_a_name, part_b=part_b_name,
        peg_type_requested=cfg.peg_type, peg_type_used=used_type,
        center=world_center.round(3).tolist(), normal=n.round(4).tolist(),
        inradius_mm=round(inradius, 2), peg_radius_mm=round(r_peg, 2),
        depth_male_mm=round(depth, 2), depth_female_mm=round(depth + cfg.depth_clearance, 2),
        radial_clearance_mm=round(cfg.radial_clearance, 3), depth_clearance_mm=round(cfg.depth_clearance, 2),
        wall_margin_mm=round(wall_margin, 2), status=status, note=note,
        male_owner="b" if male_on_b else "a",
    )
    return new_a, new_b, None, xray_peg, rep


def build_tolerance_test_bar(
    center_clearance: float = 0.15,
    peg_radius: float = 3.0,
    depth: float = 6.0,
    kind: str = "gk_dkey",
) -> m3d.Manifold:
    """
    Build an LCD resin tolerance test bar with 5 sockets around `center_clearance`
    (tactile tick notches 1..5 along front face identify each clearance slot!)
    plus 2 matching D-key test pegs standing cleanly beside it.
    """
    offsets = [-0.07, -0.03, 0.0, 0.03, 0.07]
    clearances = [max(0.04, round(center_clearance + d, 2)) for d in offsets]
    pitch = peg_radius * 2.0 + 5.0
    bar_w = pitch * len(clearances) + 4.0
    bar_d = peg_radius * 2.0 + 7.5
    bar_h = depth + 2.6

    bar = m3d.Manifold.cube([bar_w, bar_d, bar_h], center=True).translate([bar_w * 0.5, 0.0, bar_h * 0.5])

    for i, clr in enumerate(clearances):
        cx = 2.0 + pitch * (i + 0.5)
        sock = _build_socket_cutter(
            peg_radius, depth, kind, clr, 0.4, 0.35, False, mouth_overcut=0.5
        )
        # Flip socket so mouth opens upward at z = bar_h
        sock = sock.rotate([180.0, 0.0, 0.0]).translate([cx, 0.4, bar_h])
        bar = bar - sock
        # Add (i+1) tactile indicator notches on front face (-Y)
        n_ticks = i + 1
        tick_span = (n_ticks - 1) * 1.4
        for t in range(n_ticks):
            tx = cx - tick_span * 0.5 + t * 1.4
            notch = m3d.Manifold.cube([0.6, 1.4, bar_h + 0.4], center=True).translate([tx, -bar_d * 0.5, bar_h * 0.5])
            bar = bar - notch

    # Two test pegs spaced on the right side for quick trial insertion
    for p_idx in range(2):
        px = bar_w + 6.0 + p_idx * (peg_radius * 2.0 + 4.5)
        base = m3d.Manifold.cylinder(1.6, peg_radius + 1.8, peg_radius + 1.8, 32).translate([px, 0.0, 0.0])
        peg = _build_key_solid(peg_radius, depth, kind, 0.35, True, root_embed=0.6).translate([px, 0.0, 1.6])
        bar = bar + (base + peg)

    return bar
