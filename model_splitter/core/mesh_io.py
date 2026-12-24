# -*- coding: utf-8 -*-
"""Fast STL / 3MF loader, Bambu paint_color decoder, cleanup & QEM proxy builder."""

from __future__ import annotations

import os
import re
import struct
import zipfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

import numpy as np
import pymeshlab
import trimesh
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

PALETTE_HEX = [
    "#ef6f5e", "#5b9bd5", "#6abf7b", "#f0b44c",
    "#9b7ed9", "#4ab8b8", "#e87ca8", "#8d99ae",
    "#c9a26b", "#5c7cfa", "#94d82d", "#ff8787",
    "#66d9e8", "#ffa94d", "#b197fc", "#74c0fc",
]


@dataclass
class MeshBundle:
    """Loaded and cleaned model with optional color/extruder info and light proxy."""
    name: str
    source_path: str
    file_format: str  # 'stl' | '3mf'
    high_verts: np.ndarray  # (V, 3) float64 mm
    high_faces: np.ndarray  # (F, 3) int32
    proxy_verts: np.ndarray  # (Vp, 3) float64 mm
    proxy_faces: np.ndarray  # (Fp, 3) int32
    proxy_face_colors: Optional[np.ndarray] = None  # (Fp,) int32 color/extruder slot
    high_face_colors: Optional[np.ndarray] = None  # (F,) int32 color/extruder slot
    color_palette: List[str] = field(default_factory=list)
    has_colors: bool = False
    stats: Dict = field(default_factory=dict)


def _remove_tiny_shells(
    verts: np.ndarray,
    faces: np.ndarray,
    min_ratio: float = 0.002,
    min_faces: int = 50,
) -> Tuple[np.ndarray, np.ndarray, int]:
    """Drop tiny disconnected noise specks while keeping legitimate separate parts."""
    n_verts = len(verts)
    if n_verts == 0 or len(faces) == 0:
        return verts, faces, 0
    row = np.concatenate([faces[:, 0], faces[:, 1], faces[:, 2]])
    col = np.concatenate([faces[:, 1], faces[:, 2], faces[:, 0]])
    g = coo_matrix((np.ones(len(row), dtype=np.uint8), (row, col)), shape=(n_verts, n_verts))
    n_comp, labels = connected_components(g, directed=False)
    if n_comp <= 1:
        return verts, faces, 0

    face_comp = labels[faces[:, 0]]
    counts = np.bincount(face_comp, minlength=n_comp)
    biggest = int(counts.max())
    thresh = max(min_faces, int(biggest * min_ratio))
    keep_comp = counts >= thresh
    if not keep_comp.any():
        keep_comp[int(np.argmax(counts))] = True
    removed = int((~keep_comp).sum())
    if removed == 0:
        return verts, faces, 0

    keep_faces = faces[keep_comp[face_comp]]
    used = np.unique(keep_faces.ravel())
    remap = np.full(n_verts, -1, dtype=np.int32)
    remap[used] = np.arange(len(used), dtype=np.int32)
    return verts[used], remap[keep_faces], removed


def _decode_paint_color_root(hex_str: str) -> int:
    """
    Decode the dominant extruder slot (1-based, 0 = unpainted) from a Bambu/Prusa
    TriangleSelector `paint_color` / `mmu_segmentation` hex string.

    Spec (PrusaSlicer src/libslic3r/TriangleSelector.cpp):
    Stream is read right-to-left in 4-bit nibbles.
      low 2 bits = split_sides (0 = leaf)
      if leaf:
        high 2 bits = state (0=none, 1=extruder1, 2=extruder2, 3=next nibble + 3)
      if split_sides > 0: recursively traverse (split_sides + 1) children.
    """
    if not hex_str:
        return 0
    s = hex_str.strip()
    if not s:
        return 0
    # Convert hex chars to right-to-left nibbles
    nibbles: List[int] = []
    for ch in reversed(s):
        try:
            nibbles.append(int(ch, 16))
        except ValueError:
            return 0
    idx = 0
    votes: Dict[int, float] = {}

    def walk(weight: float) -> None:
        nonlocal idx
        if idx >= len(nibbles):
            return
        nib = nibbles[idx]
        idx += 1
        split_sides = nib & 0x03
        if split_sides == 0:
            code = (nib >> 2) & 0x03
            if code == 3:
                if idx < len(nibbles):
                    ext = nibbles[idx] + 3
                    idx += 1
                else:
                    ext = 3
            else:
                ext = code
            if ext > 0:
                votes[ext] = votes.get(ext, 0.0) + weight
        else:
            n_children = split_sides + 1
            for _ in range(n_children):
                walk(weight / n_children)

    walk(1.0)
    if not votes:
        return 0
    return max(votes.items(), key=lambda kv: kv[1])[0]


def _parse_local_tag(tag: str) -> str:
    return tag.split("}", 1)[1] if "}" in tag else tag


def _load_3mf(path: str) -> Tuple[np.ndarray, np.ndarray, Optional[np.ndarray], List[str], Dict]:
    """Load 3MF including Bambu/Orca production extension objects, paint_color & colorgroups."""
    all_verts: List[np.ndarray] = []
    all_faces: List[np.ndarray] = []
    all_colors: List[np.ndarray] = []
    palette: List[str] = []
    extruder_map: Dict[str, int] = {}
    filament_colors: List[str] = []
    has_any_color = False

    with zipfile.ZipFile(path, "r") as zf:
        names = set(zf.namelist())
        # Parse Bambu/Orca Metadata/model_settings.config for per-object/part extruder
        if "Metadata/model_settings.config" in names:
            try:
                cfg_root = ET.fromstring(zf.read("Metadata/model_settings.config"))
                for obj_el in cfg_root.findall(".//object"):
                    oid = obj_el.attrib.get("id", "")
                    for md in obj_el.findall("./metadata"):
                        if md.attrib.get("key") == "extruder":
                            extruder_map[oid] = int(md.attrib.get("value", "1"))
            except Exception:
                pass
        if "Metadata/project_settings.config" in names:
            try:
                import json
                ps = json.loads(zf.read("Metadata/project_settings.config").decode("utf-8", "ignore"))
                cols = ps.get("filament_colour") or ps.get("filament_color") or []
                if isinstance(cols, list):
                    filament_colors = [c for c in cols if isinstance(c, str) and c.startswith("#")]
            except Exception:
                pass

        model_files = sorted(n for n in names if n.lower().endswith(".model"))
        if not model_files:
            raise ValueError("3MF 文件内未找到 .model 几何定义")

        # Load every model file containing mesh objects
        objects: Dict[Tuple[str, str], Tuple[np.ndarray, np.ndarray, np.ndarray]] = {}
        color_groups: Dict[str, List[str]] = {}
        base_materials: Dict[str, List[str]] = {}
        build_items: List[Tuple[str, str, np.ndarray]] = []  # (model_path, oid, 4x4)
        components_map: Dict[Tuple[str, str], List[Tuple[str, str, np.ndarray]]] = {}

        def parse_transform(t_str: Optional[str]) -> np.ndarray:
            mat = np.eye(4, dtype=np.float64)
            if not t_str:
                return mat
            vals = [float(x) for x in t_str.strip().split()]
            if len(vals) == 12:
                # 3MF row-vector affine matrix: m00 m01 m02 m10 m11 m12 m20 m21 m22 m30 m31 m32
                mat[0, :3] = vals[0:3]
                mat[1, :3] = vals[3:6]
                mat[2, :3] = vals[6:9]
                mat[3, :3] = vals[9:12]
                return mat.T
            return mat

        for mf in model_files:
            root = ET.fromstring(zf.read(mf))
            # Color groups & base materials
            for el in root.iter():
                lt = _parse_local_tag(el.tag)
                if lt == "colorgroup":
                    gid = el.attrib.get("id", "")
                    cols = [c.attrib.get("color", "#888888")[:7] for c in el if _parse_local_tag(c.tag) == "color"]
                    color_groups[f"{mf}:{gid}"] = cols
                elif lt == "basematerials":
                    gid = el.attrib.get("id", "")
                    cols = [c.attrib.get("displaycolor", "#888888")[:7] for c in el if _parse_local_tag(c.tag) == "base"]
                    base_materials[f"{mf}:{gid}"] = cols

            # Objects
            for obj in root.iter():
                if _parse_local_tag(obj.tag) != "object":
                    continue
                oid = obj.attrib.get("id", "")
                default_pid = obj.attrib.get("pid")
                default_pindex = int(obj.attrib.get("pindex", "0")) if default_pid else 0
                comps = []
                for child in obj:
                    ct = _parse_local_tag(child.tag)
                    if ct == "components":
                        for c in child:
                            if _parse_local_tag(c.tag) == "component":
                                cid = c.attrib.get("objectid", "")
                                cpath = mf
                                for ak, av in c.attrib.items():
                                    if _parse_local_tag(ak) == "path" and av:
                                        cpath = av.lstrip("/")
                                comps.append((cpath, cid, parse_transform(c.attrib.get("transform"))))
                    elif ct == "mesh":
                        vs: List[List[float]] = []
                        fs: List[List[int]] = []
                        cs: List[int] = []
                        obj_ext = extruder_map.get(oid, 0)
                        for mc in child:
                            mt = _parse_local_tag(mc.tag)
                            if mt == "vertices":
                                for v in mc:
                                    vs.append([float(v.attrib["x"]), float(v.attrib["y"]), float(v.attrib["z"])])
                            elif mt == "triangles":
                                for t in mc:
                                    fs.append([int(t.attrib["v1"]), int(t.attrib["v2"]), int(t.attrib["v3"])])
                                    paint = t.attrib.get("paint_color")
                                    if paint is None:
                                        for ak, av in t.attrib.items():
                                            if _parse_local_tag(ak) == "mmu_segmentation":
                                                paint = av
                                                break
                                    if paint:
                                        ext = _decode_paint_color_root(paint)
                                        cs.append(ext if ext > 0 else obj_ext)
                                        if ext > 0:
                                            has_any_color = True
                                    elif "pid" in t.attrib and "p1" in t.attrib:
                                        pid_k = f"{mf}:{t.attrib['pid']}"
                                        pidx = int(t.attrib["p1"])
                                        hex_c = None
                                        if pid_k in color_groups and pidx < len(color_groups[pid_k]):
                                            hex_c = color_groups[pid_k][pidx]
                                        elif pid_k in base_materials and pidx < len(base_materials[pid_k]):
                                            hex_c = base_materials[pid_k][pidx]
                                        if hex_c:
                                            if hex_c not in palette:
                                                palette.append(hex_c)
                                            cs.append(palette.index(hex_c) + 1)
                                            has_any_color = True
                                        else:
                                            cs.append(obj_ext)
                                    elif default_pid:
                                        pid_k = f"{mf}:{default_pid}"
                                        hex_c = None
                                        if pid_k in color_groups and default_pindex < len(color_groups[pid_k]):
                                            hex_c = color_groups[pid_k][default_pindex]
                                        elif pid_k in base_materials and default_pindex < len(base_materials[pid_k]):
                                            hex_c = base_materials[pid_k][default_pindex]
                                        if hex_c:
                                            if hex_c not in palette:
                                                palette.append(hex_c)
                                            cs.append(palette.index(hex_c) + 1)
                                            has_any_color = True
                                        else:
                                            cs.append(obj_ext)
                                    else:
                                        cs.append(obj_ext)
                        if vs and fs:
                            objects[(mf, oid)] = (
                                np.asarray(vs, dtype=np.float64),
                                np.asarray(fs, dtype=np.int32),
                                np.asarray(cs, dtype=np.int32),
                            )
                if comps:
                    components_map[(mf, oid)] = comps

            # Build items (usually in 3D/3dmodel.model)
            if mf.lower().endswith("3dmodel.model"):
                for el in root.iter():
                    if _parse_local_tag(el.tag) == "item":
                        oid = el.attrib.get("objectid", "")
                        ipath = mf
                        for ak, av in el.attrib.items():
                            if _parse_local_tag(ak) == "path" and av:
                                ipath = av.lstrip("/")
                        build_items.append((ipath, oid, parse_transform(el.attrib.get("transform"))))

        v_offset = 0

        def emit_obj(mpath: str, oid: str, xform: np.ndarray, depth: int = 0) -> None:
            nonlocal v_offset
            if depth > 8:
                return
            key = (mpath, oid)
            if key in objects:
                vs, fs, cs = objects[key]
                hom = np.hstack([vs, np.ones((len(vs), 1), dtype=np.float64)])
                vs_t = (xform @ hom.T).T[:, :3]
                all_verts.append(vs_t)
                all_faces.append(fs + v_offset)
                all_colors.append(cs)
                v_offset += len(vs)
            if key in components_map:
                for cpath, cid, cx in components_map[key]:
                    emit_obj(cpath, cid, xform @ cx, depth + 1)

        if build_items:
            for ipath, oid, ix in build_items:
                emit_obj(ipath, oid, ix)
        else:
            for (mpath, oid) in objects:
                emit_obj(mpath, oid, np.eye(4, dtype=np.float64))

    if not all_verts:
        raise ValueError("3MF 文件内未解析到有效三角网格")

    verts = np.vstack(all_verts)
    faces = np.vstack(all_faces)
    colors = np.concatenate(all_colors)
    # Normalize color indices to 0-based palette
    if has_any_color:
        uniq = sorted(set(int(x) for x in colors.tolist()))
        remap = {u: i for i, u in enumerate(uniq)}
        out_cols = np.array([remap[int(x)] for x in colors], dtype=np.int32)
        if not palette:
            for u in uniq:
                if u > 0 and (u - 1) < len(filament_colors):
                    palette.append(filament_colors[u - 1])
                else:
                    palette.append(PALETTE_HEX[u % len(PALETTE_HEX)])
        meta_palette = palette
        if len(uniq) <= 1:
            has_any_color = False
    else:
        out_cols = None
        meta_palette = []

    return verts, faces, out_cols, meta_palette, {"color_slots": len(meta_palette)}


def _load_stl(path: str) -> Tuple[np.ndarray, np.ndarray]:
    """Load binary or ASCII STL and weld identical vertices cleanly."""
    mesh = trimesh.load(path, force="mesh", process=True)
    if not isinstance(mesh, trimesh.Trimesh) or len(mesh.faces) == 0:
        raise ValueError("STL 文件为空或无法解析为三角网格")
    return np.asarray(mesh.vertices, dtype=np.float64), np.asarray(mesh.faces, dtype=np.int32)


def decimate_mesh(
    verts: np.ndarray,
    faces: np.ndarray,
    target_faces: int,
) -> Tuple[np.ndarray, np.ndarray]:
    """Edge-collapse decimation preserving topology & sharp silhouette features."""
    if len(faces) <= target_faces:
        return verts.copy(), faces.copy()
    ms = pymeshlab.MeshSet()
    ms.add_mesh(pymeshlab.Mesh(verts.astype(np.float64), faces.astype(np.int32)))
    ms.meshing_decimation_quadric_edge_collapse(
        targetfacenum=int(target_faces),
        preserveboundary=True,
        preservenormal=True,
        preservetopology=True,
        qualitythr=0.3,
        planarquadric=True,
    )
    out = ms.current_mesh()
    return (
        np.asarray(out.vertex_matrix(), dtype=np.float64),
        np.asarray(out.face_matrix(), dtype=np.int32),
    )


def transfer_face_labels(
    src_verts: np.ndarray,
    src_faces: np.ndarray,
    src_labels: np.ndarray,
    dst_verts: np.ndarray,
    dst_faces: np.ndarray,
) -> np.ndarray:
    """Transfer per-face labels from proxy to high-res (or vice versa) via face centroid KD-tree."""
    from scipy.spatial import cKDTree
    src_c = src_verts[src_faces].mean(axis=1)
    dst_c = dst_verts[dst_faces].mean(axis=1)
    tree = cKDTree(src_c)
    _, nn = tree.query(dst_c, workers=-1)
    return src_labels[nn].astype(np.int32)


def normalize_to_build_plate(verts: np.ndarray) -> np.ndarray:
    """Center X/Y at origin and rest bottom Z at 0 mm."""
    v = verts.copy()
    mn = v.min(axis=0)
    mx = v.max(axis=0)
    v[:, 0] -= (mn[0] + mx[0]) * 0.5
    v[:, 1] -= (mn[1] + mx[1]) * 0.5
    v[:, 2] -= mn[2]
    return v


def load_model(
    path: str,
    proxy_target_faces: int = 50000,
    work_max_faces: int = 400000,
    display_name: Optional[str] = None,
) -> MeshBundle:
    """Load STL or 3MF, drop tiny noise shells, center on plate, build light proxy."""
    ext = os.path.splitext(path)[1].lower()
    name = display_name or os.path.splitext(os.path.basename(path))[0]
    high_colors: Optional[np.ndarray] = None
    palette: List[str] = []
    has_colors = False
    extra = {}

    if ext == ".3mf":
        verts, faces, high_colors, palette, extra = _load_3mf(path)
        has_colors = high_colors is not None and len(palette) > 1
        fmt = "3mf"
    elif ext == ".stl":
        verts, faces = _load_stl(path)
        fmt = "stl"
    else:
        raise ValueError(f"暂仅支持 .stl / .3mf 格式，收到：{ext}")

    orig_faces = len(faces)
    # Remove floating noise specks (keep any real part >= 0.2% of largest shell or >= 50 faces)
    if not has_colors:
        verts, faces, removed_shells = _remove_tiny_shells(verts, faces)
    else:
        removed_shells = 0

    verts = normalize_to_build_plate(verts)

    # Check raw health using trimesh (skip expensive operations if huge)
    tm = trimesh.Trimesh(vertices=verts, faces=faces, process=False)
    is_wt = bool(tm.is_watertight)
    is_wind = bool(tm.is_winding_consistent)
    if not is_wind and is_wt:
        trimesh.repair.fix_normals(tm)
        verts = np.asarray(tm.vertices, dtype=np.float64)
        faces = np.asarray(tm.faces, dtype=np.int32)

    # Optionally cap working high-res mesh for fast high-detail boolean/export
    if work_max_faces > 0 and len(faces) > work_max_faces:
        work_v, work_f = decimate_mesh(verts, faces, work_max_faces)
        if has_colors and high_colors is not None:
            work_c = transfer_face_labels(verts, faces, high_colors, work_v, work_f)
        else:
            work_c = None
        decimated_for_work = True
    else:
        work_v, work_f, work_c = verts, faces, high_colors
        decimated_for_work = False

    # Build fast proxy for 60 fps browser interaction & snappy segmentation
    if len(work_f) > proxy_target_faces:
        proxy_v, proxy_f = decimate_mesh(work_v, work_f, proxy_target_faces)
        if has_colors and work_c is not None:
            proxy_c = transfer_face_labels(work_v, work_f, work_c, proxy_v, proxy_f)
        else:
            proxy_c = None
    else:
        proxy_v, proxy_f, proxy_c = work_v.copy(), work_f.copy(), (work_c.copy() if work_c is not None else None)

    mn = work_v.min(axis=0)
    mx = work_v.max(axis=0)
    dims = mx - mn
    vol_cm3 = abs(float(trimesh.Trimesh(vertices=proxy_v, faces=proxy_f, process=False).volume)) / 1000.0

    # Detect thin features hint
    stats = {
        "orig_faces": int(orig_faces),
        "work_faces": int(len(work_f)),
        "proxy_faces": int(len(proxy_f)),
        "work_verts": int(len(work_v)),
        "removed_noise_shells": int(removed_shells),
        "watertight": is_wt,
        "winding_consistent": is_wind,
        "decimated_for_work": decimated_for_work,
        "bbox_min_mm": [round(float(x), 2) for x in mn],
        "bbox_max_mm": [round(float(x), 2) for x in mx],
        "dims_mm": [round(float(x), 2) for x in dims],
        "volume_cm3": round(vol_cm3, 2),
        "has_colors": has_colors,
        **extra,
    }
    return MeshBundle(
        name=name,
        source_path=path,
        file_format=fmt,
        high_verts=work_v,
        high_faces=work_f,
        proxy_verts=proxy_v,
        proxy_faces=proxy_f,
        proxy_face_colors=proxy_c,
        high_face_colors=work_c,
        color_palette=palette,
        has_colors=has_colors,
        stats=stats,
    )
