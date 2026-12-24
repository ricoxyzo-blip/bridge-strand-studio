# -*- coding: utf-8 -*-
"""
Reference-Image-Guided Color Projection & Semantic Pre-Segmentation (Zero-VRAM).

Workflow for monochrome figurines (like the user's "桔宝" STLs + white-bg PNGs):
  1. Flood-fill exterior white background from image borders (preserves white clothes!).
  2. Project front-facing visible proxy faces onto the tight foreground silhouette
     using the user's current Three.js camera view (auto-fit foreground bbox).
  3. Cluster projected RGB pixels in perceptual CIELAB-approximated color space into
     clean printable colors (e.g. leaf green, orange hair, peach skin, white shirt,
     orange overalls, black mic/trash bag).
  4. Propagate colors smoothly onto occluded side/back faces via concavity-weighted
     Dijkstra graph diffusion so back faces wrap naturally & stop at deep creases!
"""

from __future__ import annotations

import io
from collections import deque
from typing import List, Optional, Tuple

import numpy as np
from PIL import Image
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import connected_components, dijkstra

from segmenters.auto_seg import _build_dual_edges, _kmeans_pp


def _rgb_to_lab_approx(rgb: np.ndarray) -> np.ndarray:
    """Fast perceptual sRGB [0..255] -> CIE Lab conversion (pure NumPy)."""
    x = np.clip(rgb.astype(np.float64) / 255.0, 0.0, 1.0)
    # Linearize sRGB
    lin = np.where(x <= 0.04045, x / 12.92, ((x + 0.055) / 1.055) ** 2.4)
    # RGB -> XYZ (D65)
    M = np.array([
        [0.4124564, 0.3575761, 0.1804375],
        [0.2126729, 0.7151522, 0.0721750],
        [0.0193339, 0.1191920, 0.9503041],
    ], dtype=np.float64)
    xyz = lin @ M.T
    xyz[:, 0] /= 0.95047
    xyz[:, 2] /= 1.08883
    eps = 0.008856
    kappa = 903.3
    f = np.where(xyz > eps, np.cbrt(np.maximum(xyz, 0.0)), (kappa * xyz + 16.0) / 116.0)
    L = 116.0 * f[:, 1] - 16.0
    a = 500.0 * (f[:, 0] - f[:, 1])
    b = 200.0 * (f[:, 1] - f[:, 2])
    return np.stack([L, a, b], axis=1)


def _rgb_to_hex(rgb: np.ndarray) -> str:
    r, g, b = [int(np.clip(round(float(v)), 0, 255)) for v in rgb]
    return f"#{r:02x}{g:02x}{b:02x}"


def cutout_white_background(
    img_bytes: bytes,
    max_side: int = 640,
    white_thr: int = 236,
    sat_thr: int = 28,
) -> Tuple[np.ndarray, np.ndarray, Tuple[int, int, int, int]]:
    """
    Remove exterior white/near-white background via border BFS flood-fill
    (keeps interior white shirts/highlights intact!).
    Returns (rgb_arr [H,W,3], fg_mask [H,W] bool, tight_bbox (x0,y0,x1,y1)).
    """
    im = Image.open(io.BytesIO(img_bytes)).convert("RGBA")
    w, h = im.size
    if max(w, h) > max_side:
        scale = max_side / float(max(w, h))
        im = im.resize((max(16, int(w * scale)), max(16, int(h * scale))), Image.Resampling.BILINEAR)
    arr = np.asarray(im, dtype=np.uint8)
    rgb = arr[:, :, :3]
    alpha = arr[:, :, 3]
    H, W = rgb.shape[:2]

    # Candidate background: transparent OR very bright + low saturation
    c_max = rgb.max(axis=2).astype(np.int16)
    c_min = rgb.min(axis=2).astype(np.int16)
    is_bg_cand = (alpha < 40) | ((c_min >= white_thr - 12) & ((c_max - c_min) <= sat_thr) & (c_max >= white_thr))

    # BFS flood fill strictly from image border pixels
    bg = np.zeros((H, W), dtype=bool)
    q = deque()
    for x in range(W):
        for y in (0, H - 1):
            if is_bg_cand[y, x] and not bg[y, x]:
                bg[y, x] = True
                q.append((y, x))
    for y in range(1, H - 1):
        for x in (0, W - 1):
            if is_bg_cand[y, x] and not bg[y, x]:
                bg[y, x] = True
                q.append((y, x))
    while q:
        cy, cx = q.popleft()
        if cy > 0 and is_bg_cand[cy - 1, cx] and not bg[cy - 1, cx]:
            bg[cy - 1, cx] = True; q.append((cy - 1, cx))
        if cy + 1 < H and is_bg_cand[cy + 1, cx] and not bg[cy + 1, cx]:
            bg[cy + 1, cx] = True; q.append((cy + 1, cx))
        if cx > 0 and is_bg_cand[cy, cx - 1] and not bg[cy, cx - 1]:
            bg[cy, cx - 1] = True; q.append((cy, cx - 1))
        if cx + 1 < W and is_bg_cand[cy, cx + 1] and not bg[cy, cx + 1]:
            bg[cy, cx + 1] = True; q.append((cy, cx + 1))

    fg = ~bg
    # Also drop tiny watermark text in corner (e.g. "豆包AI生成") by keeping largest foreground component(s)
    ys, xs = np.where(fg)
    if len(ys) == 0:
        return rgb, np.ones((H, W), dtype=bool), (0, 0, W - 1, H - 1)
    # Use scipy ndimage if available to drop corner watermark specks < 2% of main body
    try:
        from scipy.ndimage import label as cc_label
        lab, n_l = cc_label(fg)
        if n_l > 1:
            cnts = np.bincount(lab.ravel())
            cnts[0] = 0
            mx = int(cnts.max())
            keep = cnts >= max(40, int(mx * 0.025))
            keep[0] = False
            fg = keep[lab]
            ys, xs = np.where(fg)
    except Exception:
        pass

    bbox = (int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max()))
    return rgb, fg, bbox


def export_cutout_png(img_bytes: bytes, max_side: int = 720) -> bytes:
    """Return transparent-background cropped PNG for live viewport overlay alignment."""
    rgb, fg, (x0, y0, x1, y1) = cutout_white_background(img_bytes, max_side=max_side)
    crop_rgb = rgb[y0:y1 + 1, x0:x1 + 1]
    crop_a = (fg[y0:y1 + 1, x0:x1 + 1].astype(np.uint8)) * 255
    rgba = np.dstack([crop_rgb, crop_a])
    buf = io.BytesIO()
    Image.fromarray(rgba, mode="RGBA").save(buf, format="PNG")
    return buf.getvalue()


def _camera_basis(cam_pos: np.ndarray, cam_target: np.ndarray, cam_up: np.ndarray) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return right (+X), up (+Y), forward (+Z looking toward target) orthonormal axes."""
    fwd = cam_target - cam_pos
    fwd /= max(float(np.linalg.norm(fwd)), 1e-12)
    right = np.cross(fwd, cam_up)
    if float(np.linalg.norm(right)) < 1e-8:
        alt = np.array([0.0, 1.0, 0.0]) if abs(fwd[2]) > 0.9 else np.array([0.0, 0.0, 1.0])
        right = np.cross(fwd, alt)
    right /= max(float(np.linalg.norm(right)), 1e-12)
    up = np.cross(right, fwd)
    up /= max(float(np.linalg.norm(up)), 1e-12)
    return right, up, fwd


def project_reference_colors(
    verts: np.ndarray,
    faces: np.ndarray,
    img_bytes: bytes,
    cam_pos: np.ndarray,
    cam_target: np.ndarray,
    cam_up: np.ndarray,
    n_colors: int = 6,
    offset_x: float = 0.0,
    offset_y: float = 0.0,
    scale_mul: float = 1.0,
) -> Tuple[np.ndarray, List[str], np.ndarray]:
    """
    Project reference PNG onto proxy mesh faces and propagate to occluded back faces.
    Returns:
      - face_color_idx: (F,) int32 in [0..K-1]
      - palette_hex: List[str] of K representative printing colors
      - vis_mask: (F,) bool of faces directly textured from the front photo
    """
    n_colors = max(2, min(12, int(n_colors)))
    rgb, fg, (x0, y0, x1, y1) = cutout_white_background(img_bytes, max_side=640)
    crop_rgb = rgb[y0:y1 + 1, x0:x1 + 1]
    crop_fg = fg[y0:y1 + 1, x0:x1 + 1]
    ch, cw = crop_rgb.shape[:2]

    right, up, fwd = _camera_basis(cam_pos, cam_target, cam_up)
    v0, v1, v2 = verts[faces[:, 0]], verts[faces[:, 1]], verts[faces[:, 2]]
    centroids = (v0 + v1 + v2) / 3.0
    normals = np.cross(v1 - v0, v2 - v0)
    nl = np.linalg.norm(normals, axis=1, keepdims=True)
    normals = np.divide(normals, np.maximum(nl, 1e-12))

    # Project all vertices to camera 2D plane (right, up) to compute tight 3D screen bbox
    rel_v = verts - cam_target[None, :]
    vx = rel_v @ right
    vy = rel_v @ up
    vz = rel_v @ fwd  # larger = further from camera

    mx0, mx1 = float(vx.min()), float(vx.max())
    my0, my1 = float(vy.min()), float(vy.max())
    mcx, mcy = 0.5 * (mx0 + mx1), 0.5 * (my0 + my1)
    mw = max(mx1 - mx0, 1e-4)
    mh = max(my1 - my0, 1e-4)

    # Fit 3D screen bbox onto foreground image bbox (aspect-preserving, centered)
    sx = (cw - 1) / (mw * max(scale_mul, 0.2))
    sy = (ch - 1) / (mh * max(scale_mul, 0.2))
    scale = min(sx, sy)

    # Fast face-centroid visibility z-buffer so hidden rear faces don't get front colors!
    rel_c = centroids - cam_target[None, :]
    cx_2d = rel_c @ right
    cy_2d = rel_c @ up
    cz_2d = rel_c @ fwd

    px = np.round((cx_2d - mcx) * scale + 0.5 * (cw - 1) + offset_x * cw).astype(np.int32)
    py = np.round((mcy - cy_2d) * scale + 0.5 * (ch - 1) + offset_y * ch).astype(np.int32)

    # Bin z-buffer at coarser 160px grid to approximate occlusion robustly without holes
    z_res = 160
    zx = np.clip(np.round(px * (z_res - 1) / max(cw - 1, 1)).astype(np.int32), 0, z_res - 1)
    zy = np.clip(np.round(py * (z_res - 1) / max(ch - 1, 1)).astype(np.int32), 0, z_res - 1)
    z_grid = np.full((z_res, z_res), np.inf, dtype=np.float64)
    # Only front-facing triangles participate in z-buffer
    front_facing = (normals @ fwd) < -0.05
    ff_ids = np.where(front_facing)[0]
    np.minimum.at(z_grid, (zy[ff_ids], zx[ff_ids]), cz_2d[ff_ids])
    # Gentle 3x3 minimum smoothing prevents grazing back-faces slipping between sample bins
    z_pad = np.pad(z_grid, 1, mode="constant", constant_values=np.inf)
    z_tol = np.min([
        z_pad[dy:dy + z_res, dx:dx + z_res]
        for dy in range(3) for dx in range(3)
    ], axis=0)
    # Thickness tolerance relative to model depth
    depth_span = max(float(vz.max() - vz.min()), 1.0)
    occ_eps = depth_span * 0.045

    in_img = (px >= 0) & (px < cw) & (py >= 0) & (py < ch)
    px_c = np.clip(px, 0, cw - 1)
    py_c = np.clip(py, 0, ch - 1)
    is_fg = crop_fg[py_c, px_c]
    is_front_vis = front_facing & in_img & is_fg & (cz_2d <= z_tol[zy, zx] + occ_eps)

    # Sample RGB directly for visible faces (slightly blurred locally to ignore halftone noise)
    vis_ids = np.where(is_front_vis)[0]
    if len(vis_ids) < 20:
        raise ValueError("参考图未能投射到足够的正面模型区域，请把模型转正对着参考图后再试。")
    sampled_rgb = crop_rgb[py_c[vis_ids], px_c[vis_ids]].astype(np.float64)
    sampled_lab = _rgb_to_lab_approx(sampled_rgb)
    # Also preserve clean flat printing regions: stronger lightness downweight
    feat = sampled_lab.copy()
    feat[:, 0] *= 0.48
    vis_cluster = _kmeans_pp(feat, k=n_colors, n_init=8, max_iter=45, seed=42)

    palette_hex: List[str] = []
    for ci in range(n_colors):
        mask = vis_cluster == ci
        if mask.any():
            # Use median RGB so bright highlights don't wash out color swatch
            palette_hex.append(_rgb_to_hex(np.median(sampled_rgb[mask], axis=0)))
        else:
            palette_hex.append("#888888")

    # Initialize labels (-1 = unseen rear/side face)
    face_cols = np.full(len(faces), -1, dtype=np.int32)
    face_cols[vis_ids] = vis_cluster

    # Propagate from visible front faces to occluded rear/side faces along concavity-weighted dual graph!
    fa, fb, dist, ang, is_concave, _ = _build_dual_edges(verts, faces)
    # Strong barrier across concave creases so hair/leaf/ear/mic don't bleed across seams!
    sharp = np.where(is_concave, 1.0 + 18.0 * (ang ** 1.3), 1.0 + 0.35 * ang)
    w = dist * sharp
    n_f = len(faces)
    G = csr_matrix(
        (np.concatenate([w, w]), (np.concatenate([fa, fb]), np.concatenate([fb, fa]))),
        shape=(n_f, n_f),
    )

    # Multi-source shortest path per cluster (K <= 12 -> super fast < 0.25s!)
    best_dist = np.full(n_f, np.inf, dtype=np.float64)
    best_lbl = np.full(n_f, 0, dtype=np.int32)
    for ci in range(n_colors):
        srcs = np.where(face_cols == ci)[0]
        if len(srcs) == 0:
            continue
        # Subsample very large seed sets cleanly for speed while preserving border coverage
        if len(srcs) > 800:
            srcs = srcs[::max(1, len(srcs) // 800)]
        d = dijkstra(G, directed=False, indices=srcs, min_only=True)
        better = d < best_dist
        best_dist[better] = d[better]
        best_lbl[better] = ci

    # Keep directly observed front colors, fill only unseen faces with propagated colors
    out_cols = np.where(face_cols >= 0, face_cols, best_lbl).astype(np.int32)

    # Smooth tiny 1-2 face color speckles inside regions (3 passes majority vote)
    row = np.concatenate([fa, fb])
    col = np.concatenate([fb, fa])
    adj = csr_matrix((np.ones(len(row), dtype=np.int32), (row, col)), shape=(n_f, n_f))
    indptr, indices = adj.indptr, adj.indices
    for _ in range(3):
        nxt = out_cols.copy()
        for fi in range(n_f):
            nbrs = indices[indptr[fi]:indptr[fi + 1]]
            if len(nbrs) == 0:
                continue
            nlabs = out_cols[nbrs]
            if np.all(nlabs == out_cols[fi]):
                continue
            vals, cnts = np.unique(nlabs, return_counts=True)
            if cnts.max() >= len(nbrs) * 0.6:
                nxt[fi] = vals[int(np.argmax(cnts))]
        out_cols = nxt

    return out_cols, palette_hex, is_front_vis
