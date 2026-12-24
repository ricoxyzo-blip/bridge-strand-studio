# -*- coding: utf-8 -*-
"""
Local FastAPI server for LCD 智能拆件工坊 (model_splitter).
Runs 100% locally on http://127.0.0.1:8788 — zero uploads to external servers.
"""

from __future__ import annotations

import json
import os
import struct
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

import manifold3d as m3d
import numpy as np
import trimesh
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from core.boolean_cut import plane_cut_manifold, split_by_labels_and_key
from core.exporter import export_bundle
from core.gk_pegs import (
    PegConfig,
    build_tolerance_test_bar,
    manifold_to_trimesh,
    place_joint_connector,
    trimesh_to_manifold,
)
from core.mesh_io import MeshBundle, PALETTE_HEX, load_model, transfer_face_labels
from core.ref_project import export_cutout_png, project_reference_colors
from segmenters.ai_plugin import list_available_ai_backends
from segmenters.auto_seg import auto_segment_figurine, segment_by_color, select_brush_region

ROOT_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(ROOT_DIR, "static")
VENDOR_DIR = os.path.join(STATIC_DIR, "vendor")
WORK_DIR = os.path.join(ROOT_DIR, "work")
UPLOAD_DIR = os.path.join(WORK_DIR, "uploads")
JOBS_DIR = os.path.join(WORK_DIR, "jobs")
DEFAULT_PRESET_DIR = r"C:\Users\Administrator\Desktop\分件"

for d in (UPLOAD_DIR, JOBS_DIR):
    os.makedirs(d, exist_ok=True)


@dataclass
class SessionState:
    sid: str
    bundle: MeshBundle
    labels: np.ndarray  # (proxy_faces,) int32
    part_names: Dict[int, str]
    part_colors: Dict[int, str]
    undo_stack: List[Dict[str, Any]] = field(default_factory=list)
    plane_cuts: List[Dict[str, Any]] = field(default_factory=list)  # ordered exact CSG plane cuts
    last_job_id: Optional[str] = None
    last_built: Optional[Dict[str, Any]] = None


SESSIONS: Dict[str, SessionState] = {}
JOBS: Dict[str, Dict[str, Any]] = {}


def _init_session(bundle: MeshBundle) -> SessionState:
    sid = uuid.uuid4().hex[:10]
    labels = np.zeros(len(bundle.proxy_faces), dtype=np.int32)
    st = SessionState(
        sid=sid,
        bundle=bundle,
        labels=labels,
        part_names={0: "整体模型"},
        part_colors={0: "#b8c0cc"},
    )
    SESSIONS[sid] = st
    return st


def _push_undo(st: SessionState) -> None:
    st.undo_stack.append({
        "labels": st.labels.copy(),
        "part_names": dict(st.part_names),
        "part_colors": dict(st.part_colors),
    })
    if len(st.undo_stack) > 20:
        st.undo_stack.pop(0)


def _session_parts_meta(st: SessionState) -> List[Dict[str, Any]]:
    uniq = sorted(set(int(x) for x in st.labels.tolist()))
    parts = []
    for u in uniq:
        cnt = int((st.labels == u).sum())
        parts.append({
            "id": u,
            "name": st.part_names.get(u, f"部位{u + 1}"),
            "color": st.part_colors.get(u, PALETTE_HEX[u % len(PALETTE_HEX)]),
            "faces": cnt,
        })
    return parts


def _get_session(sid: str) -> SessionState:
    st = SESSIONS.get(sid)
    if not st:
        raise HTTPException(status_code=404, detail="会话已过期，请重新加载模型")
    return st


def _pack_mesh_binary(verts: np.ndarray, faces: np.ndarray, face_labels: Optional[np.ndarray] = None) -> bytes:
    """Pack [n_verts, n_faces, has_labels] uint32 header + float32 verts + uint32 faces + optional int32 labels."""
    v = np.ascontiguousarray(verts, dtype=np.float32)
    f = np.ascontiguousarray(faces, dtype=np.uint32)
    has_l = 1 if face_labels is not None else 0
    header = struct.pack("<III", len(v), len(f), has_l)
    chunks = [header, v.tobytes(), f.tobytes()]
    if face_labels is not None:
        chunks.append(np.ascontiguousarray(face_labels, dtype=np.int32).tobytes())
    return b"".join(chunks)


def _session_summary(st: SessionState) -> Dict[str, Any]:
    return {
        "session_id": st.sid,
        "name": st.bundle.name,
        "file_format": st.bundle.file_format,
        "stats": st.bundle.stats,
        "has_colors": st.bundle.has_colors,
        "parts": _session_parts_meta(st),
        "plane_cuts": st.plane_cuts,
        "can_undo": len(st.undo_stack) > 0,
    }


def _recolor_and_name(labels: np.ndarray, prefix: str = "部位") -> Tuple[Dict[int, str], Dict[int, str]]:
    uniq = sorted(set(int(x) for x in labels.tolist()))
    names = {u: f"{prefix}{i + 1}" for i, u in enumerate(uniq)}
    colors = {u: PALETTE_HEX[i % len(PALETTE_HEX)] for i, u in enumerate(uniq)}
    return names, colors


app = FastAPI(title="LCD 智能拆件工坊")
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
app.mount("/vendor", StaticFiles(directory=VENDOR_DIR), name="vendor")


@app.get("/")
def index():
    return FileResponse(os.path.join(STATIC_DIR, "index.html"))


@app.get("/api/presets")
def list_presets():
    items = []
    ref_images = []
    if os.path.isdir(DEFAULT_PRESET_DIR):
        for fn in sorted(os.listdir(DEFAULT_PRESET_DIR)):
            fp = os.path.join(DEFAULT_PRESET_DIR, fn)
            low = fn.lower()
            if low.endswith((".stl", ".3mf")):
                sz = os.path.getsize(fp) / (1024 * 1024)
                items.append({
                    "name": fn,
                    "path": fp,
                    "size_mb": round(sz, 1),
                    "ext": os.path.splitext(fn)[1].lower(),
                })
            elif low.endswith((".png", ".jpg", ".jpeg", ".webp")):
                ref_images.append({
                    "name": fn,
                    "path": fp,
                    "size_kb": round(os.path.getsize(fp) / 1024.0, 1),
                })
    return {
        "folder": DEFAULT_PRESET_DIR,
        "items": items,
        "ref_images": ref_images,
        "ai_backends": list_available_ai_backends(),
    }


@app.get("/api/ref_cutout")
def get_ref_cutout(path: str):
    if not os.path.isfile(path):
        raise HTTPException(status_code=404, detail="找不到参考图")
    with open(path, "rb") as f:
        raw = f.read()
    png = export_cutout_png(raw, max_side=720)
    return Response(content=png, media_type="image/png")


@app.get("/api/ref_thumb")
def get_ref_thumb(path: str):
    if not os.path.isfile(path):
        raise HTTPException(status_code=404, detail="找不到参考图")
    return FileResponse(path)


class ProjectRefReq(BaseModel):
    ref_path: Optional[str] = None
    cam_pos: List[float]
    cam_target: List[float]
    cam_up: List[float] = [0.0, 0.0, 1.0]
    n_colors: int = 6
    offset_x: float = 0.0
    offset_y: float = 0.0
    scale_mul: float = 1.0
    min_area_ratio: float = 0.008


@app.post("/api/session/{sid}/project_ref")
def api_project_ref(sid: str, req: ProjectRefReq):
    st = _get_session(sid)
    if not req.ref_path or not os.path.isfile(req.ref_path):
        raise HTTPException(status_code=400, detail="请先选择或上传一张白底参考彩图")
    with open(req.ref_path, "rb") as f:
        img_bytes = f.read()
    t0 = time.time()
    _push_undo(st)
    try:
        face_cols, palette_hex, vis_mask = project_reference_colors(
            verts=st.bundle.proxy_verts,
            faces=st.bundle.proxy_faces,
            img_bytes=img_bytes,
            cam_pos=np.asarray(req.cam_pos, dtype=np.float64),
            cam_target=np.asarray(req.cam_target, dtype=np.float64),
            cam_up=np.asarray(req.cam_up, dtype=np.float64),
            n_colors=req.n_colors,
            offset_x=req.offset_x,
            offset_y=req.offset_y,
            scale_mul=req.scale_mul,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"参考图投影失败：{exc}")

    # Store color info on bundle so user can also re-cluster by color later
    st.bundle.proxy_face_colors = face_cols
    st.bundle.color_palette = palette_hex
    st.bundle.has_colors = True

    # Group connected same-color regions into printable parts, preserving REAL photo colors!
    labels, _ = segment_by_color(
        st.bundle.proxy_verts, st.bundle.proxy_faces, face_cols, min_area_ratio=float(req.min_area_ratio)
    )
    st.labels = labels
    uniq = sorted(set(int(x) for x in labels.tolist()))
    new_names: Dict[int, str] = {}
    new_colors: Dict[int, str] = {}
    for i, u in enumerate(uniq):
        c_votes = face_cols[labels == u]
        dom_c = int(np.bincount(c_votes).argmax()) if len(c_votes) else 0
        new_colors[u] = palette_hex[dom_c] if dom_c < len(palette_hex) else PALETTE_HEX[i % len(PALETTE_HEX)]
        new_names[u] = f"分件{i + 1}"
    st.part_names = new_names
    st.part_colors = new_colors

    res = _session_summary(st)
    res["elapsed_s"] = round(time.time() - t0, 2)
    res["palette"] = palette_hex
    res["visible_ratio"] = round(float(vis_mask.mean()), 2)
    return res


@app.post("/api/upload_ref")
async def upload_ref(file: UploadFile = File(...)):
    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in (".png", ".jpg", ".jpeg", ".webp"):
        raise HTTPException(status_code=400, detail="请上传 PNG / JPG / WebP 参考图")
    save_name = f"ref_{uuid.uuid4().hex[:8]}{ext}"
    save_path = os.path.join(UPLOAD_DIR, save_name)
    data = await file.read()
    with open(save_path, "wb") as f:
        f.write(data)
    return {"name": file.filename or save_name, "path": save_path}


class LoadLocalReq(BaseModel):
    path: str
    proxy_faces: int = 45000
    work_max_faces: int = 240000


@app.post("/api/load_local")
def load_local(req: LoadLocalReq):
    if not os.path.isfile(req.path):
        raise HTTPException(status_code=404, detail=f"找不到文件：{req.path}")
    try:
        bundle = load_model(req.path, proxy_target_faces=req.proxy_faces, work_max_faces=req.work_max_faces)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"读取模型失败：{exc}")
    st = _init_session(bundle)
    return _session_summary(st)


@app.post("/api/upload")
async def upload_model(file: UploadFile = File(...)):
    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in (".stl", ".3mf"):
        raise HTTPException(status_code=400, detail="仅支持上传 .stl 或 .3mf 文件")
    save_name = f"{uuid.uuid4().hex[:8]}_{os.path.basename(file.filename or 'model' + ext)}"
    save_path = os.path.join(UPLOAD_DIR, save_name)
    data = await file.read()
    with open(save_path, "wb") as f:
        f.write(data)
    try:
        disp = os.path.splitext(os.path.basename(file.filename or "model"))[0]
        bundle = load_model(save_path, proxy_target_faces=45000, work_max_faces=240000, display_name=disp)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"解析上传文件失败：{exc}")
    st = _init_session(bundle)
    return _session_summary(st)


@app.get("/api/session/{sid}/proxy_bin")
def get_proxy_bin(sid: str):
    st = _get_session(sid)
    payload = _pack_mesh_binary(st.bundle.proxy_verts, st.bundle.proxy_faces, st.labels)
    return Response(content=payload, media_type="application/octet-stream")


@app.get("/api/session/{sid}/labels_bin")
def get_labels_bin(sid: str):
    st = _get_session(sid)
    return Response(
        content=np.ascontiguousarray(st.labels, dtype=np.int32).tobytes(),
        media_type="application/octet-stream",
    )


class AutoSegReq(BaseModel):
    target_parts: int = 8
    crease_strength: float = 8.5


@app.post("/api/session/{sid}/auto_segment")
def api_auto_segment(sid: str, req: AutoSegReq):
    st = _get_session(sid)
    _push_undo(st)
    t0 = time.time()
    labels, n_parts = auto_segment_figurine(
        st.bundle.proxy_verts,
        st.bundle.proxy_faces,
        target_parts=max(2, min(20, req.target_parts)),
        crease_strength=float(req.crease_strength),
    )
    st.labels = labels
    st.part_names, st.part_colors = _recolor_and_name(labels, "部位")
    res = _session_summary(st)
    res["elapsed_s"] = round(time.time() - t0, 2)
    return res


@app.post("/api/session/{sid}/color_segment")
def api_color_segment(sid: str, min_area_ratio: float = 0.004):
    st = _get_session(sid)
    if not st.bundle.has_colors or st.bundle.proxy_face_colors is None:
        raise HTTPException(status_code=400, detail="当前模型不含多色信息（STL 无颜色，请使用「一键自动分部位」或「涂抹/平面切」）")
    _push_undo(st)
    labels, _ = segment_by_color(
        st.bundle.proxy_verts, st.bundle.proxy_faces, st.bundle.proxy_face_colors, min_area_ratio
    )
    st.labels = labels
    st.part_names, st.part_colors = _recolor_and_name(labels, "色块")
    return _session_summary(st)


class BrushPreviewReq(BaseModel):
    hit_face: int
    radius_mm: float = 12.0
    crease_stop: bool = True


@app.post("/api/session/{sid}/brush_preview")
def api_brush_preview(sid: str, req: BrushPreviewReq):
    st = _get_session(sid)
    if req.hit_face < 0 or req.hit_face >= len(st.bundle.proxy_faces):
        raise HTTPException(status_code=400, detail="无效面片索引")
    faces = select_brush_region(
        st.bundle.proxy_verts, st.bundle.proxy_faces, req.hit_face, req.radius_mm, req.crease_stop
    )
    return {"faces": faces.tolist()}


class BrushExtractReq(BaseModel):
    faces: List[int]
    name: Optional[str] = None


@app.post("/api/session/{sid}/brush_extract")
def api_brush_extract(sid: str, req: BrushExtractReq):
    st = _get_session(sid)
    if not req.faces:
        raise HTTPException(status_code=400, detail="选区为空")
    _push_undo(st)
    new_id = int(st.labels.max()) + 1
    idx = np.asarray(req.faces, dtype=np.int32)
    idx = idx[(idx >= 0) & (idx < len(st.labels))]
    st.labels[idx] = new_id
    st.part_names[new_id] = req.name or f"手选件{new_id + 1}"
    st.part_colors[new_id] = PALETTE_HEX[new_id % len(PALETTE_HEX)]
    # Drop any vanished part ids from metadata
    alive = set(int(x) for x in np.unique(st.labels).tolist())
    st.part_names = {k: v for k, v in st.part_names.items() if k in alive}
    st.part_colors = {k: v for k, v in st.part_colors.items() if k in alive}
    return _session_summary(st)


class MergeReq(BaseModel):
    part_ids: List[int]


@app.post("/api/session/{sid}/merge_parts")
def api_merge_parts(sid: str, req: MergeReq):
    st = _get_session(sid)
    ids = sorted(set(int(x) for x in req.part_ids))
    if len(ids) < 2:
        raise HTTPException(status_code=400, detail="请至少选择 2 个要合并的部位")
    _push_undo(st)
    target = ids[0]
    for pid in ids[1:]:
        st.labels[st.labels == pid] = target
        st.part_names.pop(pid, None)
        st.part_colors.pop(pid, None)
    return _session_summary(st)


class RenameReq(BaseModel):
    part_id: int
    name: str


@app.post("/api/session/{sid}/rename_part")
def api_rename_part(sid: str, req: RenameReq):
    st = _get_session(sid)
    st.part_names[req.part_id] = req.name.strip() or st.part_names.get(req.part_id, f"部位{req.part_id + 1}")
    return _session_summary(st)


@app.post("/api/session/{sid}/undo")
def api_undo(sid: str):
    st = _get_session(sid)
    if not st.undo_stack:
        return _session_summary(st)
    snap = st.undo_stack.pop()
    st.labels = snap["labels"]
    st.part_names = snap["part_names"]
    st.part_colors = snap["part_colors"]
    return _session_summary(st)


@app.post("/api/session/{sid}/reset_labels")
def api_reset_labels(sid: str):
    st = _get_session(sid)
    _push_undo(st)
    st.labels = np.zeros(len(st.bundle.proxy_faces), dtype=np.int32)
    st.part_names = {0: "整体模型"}
    st.part_colors = {0: "#b8c0cc"}
    st.plane_cuts.clear()
    return _session_summary(st)


class PlaneCutReq(BaseModel):
    target: str = "all"  # "all" or part id as string
    origin: List[float]
    normal: List[float]
    label: Optional[str] = None


@app.post("/api/session/{sid}/plane_cut_add")
def api_plane_cut_add(sid: str, req: PlaneCutReq):
    st = _get_session(sid)
    cid = uuid.uuid4().hex[:6]
    n = np.asarray(req.normal, dtype=np.float64)
    n /= max(float(np.linalg.norm(n)), 1e-12)
    cut = {
        "id": cid,
        "target": req.target,
        "origin": [round(float(x), 3) for x in req.origin],
        "normal": [round(float(x), 4) for x in n],
        "label": req.label or f"平面切 {len(st.plane_cuts) + 1}",
    }
    st.plane_cuts.append(cut)
    return _session_summary(st)


@app.delete("/api/session/{sid}/plane_cut/{cut_id}")
def api_plane_cut_del(sid: str, cut_id: str):
    st = _get_session(sid)
    st.plane_cuts = [c for c in st.plane_cuts if c["id"] != cut_id]
    return _session_summary(st)


class BuildReq(BaseModel):
    peg_type: str = "gk_dkey"
    radial_clearance: float = 0.15
    depth_clearance: float = 0.40
    min_wall: float = 1.50
    chamfer: float = 0.35
    glue_groove: bool = True
    pin_hole_diameter: float = 1.5
    use_high_detail_for_plane_only: bool = True


@app.post("/api/session/{sid}/build_keyed")
def api_build_keyed(sid: str, req: BuildReq):
    st = _get_session(sid)
    t0 = time.time()
    cfg = PegConfig(
        peg_type=req.peg_type,
        radial_clearance=float(req.radial_clearance),
        depth_clearance=float(req.depth_clearance),
        min_wall=float(req.min_wall),
        chamfer=float(req.chamfer),
        glue_groove=bool(req.glue_groove),
        pin_hole_diameter=float(req.pin_hole_diameter),
    )

    uniq = sorted(set(int(x) for x in st.labels.tolist()))
    parts_out: List[Dict[str, Any]] = []
    dowels_out: List[Dict[str, Any]] = []
    xrays_out: List[Dict[str, Any]] = []
    joint_reports: List[Dict[str, Any]] = []
    warnings: List[str] = []

    if len(uniq) > 1:
        # Multi-region curved seam split + LCD GK pegs on proxy (fast & clean shared caps)
        parts_out, dowels_out, xrays_out, joint_reports, w1 = split_by_labels_and_key(
            st.bundle.proxy_verts, st.bundle.proxy_faces, st.labels,
            st.part_names, st.part_colors, cfg
        )
        warnings.extend(w1)
    else:
        # Single part: keep full high-res working mesh for razor-sharp surgical plane cuts!
        tm_full = trimesh.Trimesh(st.bundle.high_verts, st.bundle.high_faces, process=True)
        parts_out = [{"id": 0, "name": "整体模型", "color": "#5b9bd5", "mesh": tm_full}]

    # Apply ordered exact CSG plane cuts on top!
    next_id = max([p.get("id", 0) for p in parts_out] + [0]) + 1
    j_counter = len(joint_reports)
    for cut in st.plane_cuts:
        orig = np.asarray(cut["origin"], dtype=np.float64)
        norm = np.asarray(cut["normal"], dtype=np.float64)
        tgt = str(cut["target"])
        new_parts_list: List[Dict[str, Any]] = []
        cut_hit = False
        for p in parts_out:
            if tgt != "all" and str(p.get("id")) != tgt and p["name"] != tgt:
                new_parts_list.append(p)
                continue
            tm_p = p["mesh"]
            try:
                m_p = trimesh_to_manifold(tm_p)
                if m_p.status() != m3d.Error.NoError:
                    new_parts_list.append(p)
                    warnings.append(f"平面切跳过非流形零件「{p['name']}」")
                    continue
                neg, pos, poly, basis = plane_cut_manifold(m_p, orig, norm)
            except Exception as exc:
                new_parts_list.append(p)
                warnings.append(f"平面切「{p['name']}」异常：{exc}")
                continue
            if neg is None or pos is None or poly is None:
                new_parts_list.append(p)
                continue
            cut_hit = True
            j_counter += 1
            name_a = f"{p['name']}_A"
            name_b = f"{p['name']}_B"
            neg_k, pos_k, dowel_m, xray_m, rep = place_joint_connector(
                neg, pos, name_a, name_b, orig, norm, poly, cfg, f"J{j_counter:02d}", seam_basis=basis
            )
            joint_reports.append(rep.__dict__)
            if dowel_m is not None:
                dowels_out.append({
                    "name": f"pin_{rep.joint_id}_{name_a}_{name_b}",
                    "color": "#d4af37",
                    "mesh": manifold_to_trimesh(dowel_m),
                })
            if xray_m is not None:
                owner_lbl = p["id"] if rep.male_owner == "a" else (next_id if rep.male_owner == "b" else None)
                xrays_out.append({
                    "joint_id": rep.joint_id,
                    "status": rep.status,
                    "owner_id": owner_lbl,
                    "mesh": manifold_to_trimesh(xray_m),
                })
            col_a = p["color"]
            col_b = PALETTE_HEX[next_id % len(PALETTE_HEX)]
            new_parts_list.append({"id": p["id"], "name": name_a, "color": col_a, "mesh": manifold_to_trimesh(neg_k)})
            new_parts_list.append({"id": next_id, "name": name_b, "color": col_b, "mesh": manifold_to_trimesh(pos_k)})
            next_id += 1
        if not cut_hit:
            warnings.append(f"「{cut['label']}」未穿过目标对象，已跳过")
        parts_out = new_parts_list

    if len(parts_out) <= 1:
        raise HTTPException(status_code=400, detail="当前只有 1 个零件，请先「一键自动分部位」、「涂抹抠件」或「添加平面切」后再生成。")

    # Export tolerance test bar sized nicely around current setting
    bar_kind = "gk_dkey" if cfg.peg_type in ("gk_dkey", "dowel") else "plug_cyl"
    bar_r = 3.0 if cfg.peg_type != "pin_hole" else max(0.75, cfg.pin_hole_diameter * 0.5)
    test_bar_tm = manifold_to_trimesh(build_tolerance_test_bar(cfg.radial_clearance, bar_r, 6.0, bar_kind))

    job_id = uuid.uuid4().hex[:10]
    job_dir = os.path.join(JOBS_DIR, job_id)
    paths = export_bundle(
        parts_out, dowels_out, test_bar_tm, joint_reports,
        st.bundle.name, job_dir, cfg.__dict__
    )

    # Compute whole-model centroid for clean radial explode offsets
    all_c = np.vstack([p["mesh"].bounds.mean(axis=0) for p in parts_out if len(p["mesh"].vertices) > 0]).mean(axis=0)
    parts_meta = []
    for i, p in enumerate(parts_out):
        tm = p["mesh"]
        c = tm.bounds.mean(axis=0) if len(tm.vertices) else all_c
        dvec = c - all_c
        dn = float(np.linalg.norm(dvec))
        dir_u = (dvec / dn).tolist() if dn > 1e-4 else [0.0, 0.0, 1.0]
        parts_meta.append({
            "idx": i,
            "id": p.get("id", i),
            "name": p["name"],
            "color": p["color"],
            "faces": int(len(tm.faces)),
            "watertight": bool(tm.is_watertight),
            "explode_dir": [round(float(x), 4) for x in dir_u],
            "explode_dist": round(min(48.0, max(12.0, dn * 0.95)), 2),
        })

    id_to_idx = {pm["id"]: pm["idx"] for pm in parts_meta}
    xrays_meta = []
    for xi, xr in enumerate(xrays_out):
        oid = xr.get("owner_id")
        xrays_meta.append({
            "idx": xi,
            "joint_id": xr.get("joint_id", ""),
            "status": xr.get("status", "ok"),
            "owner_idx": id_to_idx.get(oid, None),
        })

    JOBS[job_id] = {
        "parts": parts_out,
        "dowels": dowels_out,
        "xrays": xrays_out,
        "paths": paths,
        "parts_meta": parts_meta,
        "joints": joint_reports,
        "warnings": warnings,
    }
    st.last_job_id = job_id

    return {
        "job_id": job_id,
        "elapsed_s": round(time.time() - t0, 2),
        "parts": parts_meta,
        "dowel_count": len(dowels_out),
        "xray_count": len(xrays_out),
        "xrays_meta": xrays_meta,
        "joints": joint_reports,
        "warnings": warnings,
        "downloads": {
            "3mf": f"/api/download/{job_id}/3mf",
            "zip": f"/api/download/{job_id}/zip",
            "test_bar": f"/api/download/{job_id}/test_bar",
            "report_md": f"/api/download/{job_id}/report_md",
        },
    }


@app.get("/api/job/{job_id}/part_bin/{idx}")
def get_job_part_bin(job_id: str, idx: int):
    job = JOBS.get(job_id)
    if not job or idx < 0 or idx >= len(job["parts"]):
        raise HTTPException(status_code=404, detail="找不到分件网格")
    tm = job["parts"][idx]["mesh"]
    return Response(content=_pack_mesh_binary(tm.vertices, tm.faces), media_type="application/octet-stream")


@app.get("/api/job/{job_id}/xray_bin/{idx}")
def get_job_xray_bin(job_id: str, idx: int):
    job = JOBS.get(job_id)
    if not job or idx < 0 or idx >= len(job["xrays"]):
        raise HTTPException(status_code=404, detail="找不到桩位透视网格")
    tm = job["xrays"][idx]["mesh"]
    return Response(content=_pack_mesh_binary(tm.vertices, tm.faces), media_type="application/octet-stream")


@app.get("/api/download/{job_id}/{kind}")
def download_artifact(job_id: str, kind: str):
    job = JOBS.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="导出任务不存在")
    key_map = {"3mf": "3mf", "zip": "zip", "test_bar": "test_bar", "report_md": "md"}
    if kind not in key_map or not job["paths"].get(key_map[kind]):
        raise HTTPException(status_code=404, detail="请求的文件不存在")
    fp = job["paths"][key_map[kind]]
    if kind == "report_md":
        with open(fp, "r", encoding="utf-8") as f:
            return PlainTextResponse(f.read(), media_type="text/markdown; charset=utf-8")
    return FileResponse(fp, filename=os.path.basename(fp))


if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("PORT", "8788"))
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="info")
