# -*- coding: utf-8 -*-
"""
Zero-VRAM Concavity-Affinity Spectral Figurine Segmenter + 3MF Color Segmenter.

Uses Normalized Spectral Clustering (Laplacian eigenmaps) over a concavity-weighted
dual face graph so cuts snap globally onto the deepest narrowest concave grooves
(leaf stem, bangs/hat rim, neck, sleeve/armpit, pants cuffs, boots, props) rather
than chopping smooth round heads/hats into arbitrary Voronoi wedges.
"""

from __future__ import annotations

from typing import List, Tuple

import numpy as np
from scipy.sparse import csr_matrix, diags
from scipy.sparse.csgraph import connected_components, dijkstra
from scipy.sparse.linalg import eigsh
from scipy.spatial import cKDTree

from core.mesh_io import decimate_mesh


def _build_dual_edges(
    verts: np.ndarray,
    faces: np.ndarray,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Return (fa, fb, dist, ang, is_concave, centroids) for all interior undirected edges."""
    n_f = len(faces)
    v0, v1, v2 = verts[faces[:, 0]], verts[faces[:, 1]], verts[faces[:, 2]]
    centroids = (v0 + v1 + v2) / 3.0
    normals = np.cross(v1 - v0, v2 - v0)
    nl = np.linalg.norm(normals, axis=1, keepdims=True)
    normals = np.divide(normals, np.maximum(nl, 1e-12))

    e0 = np.sort(faces[:, [0, 1]], axis=1)
    e1 = np.sort(faces[:, [1, 2]], axis=1)
    e2 = np.sort(faces[:, [2, 0]], axis=1)
    edges = np.vstack([e0, e1, e2])
    f_ids = np.tile(np.arange(n_f, dtype=np.int32), 3)

    n_v = np.int64(len(verts) + 1)
    keys = edges[:, 0].astype(np.int64) * n_v + edges[:, 1].astype(np.int64)
    order = np.argsort(keys)
    keys_s = keys[order]
    f_s = f_ids[order]

    same = keys_s[:-1] == keys_s[1:]
    fa = f_s[:-1][same]
    fb = f_s[1:][same]

    diff = centroids[fb] - centroids[fa]
    dist = np.maximum(np.linalg.norm(diff, axis=1), 1e-5)
    cos_a = np.clip(np.einsum("ij,ij->i", normals[fa], normals[fb]), -1.0, 1.0)
    ang = np.arccos(cos_a)
    conc_dot = np.einsum("ij,ij->i", normals[fa] - normals[fb], diff)
    is_concave = conc_dot > 0.0
    return fa, fb, dist, ang, is_concave, centroids


def _build_dual_graph(
    verts: np.ndarray,
    faces: np.ndarray,
    concave_boost: float = 10.0,
    convex_boost: float = 0.6,
) -> Tuple[csr_matrix, np.ndarray, List[np.ndarray]]:
    """Distance graph with high barrier across concave creases (used by smart brush)."""
    fa, fb, dist, ang, is_concave, centroids = _build_dual_edges(verts, faces)
    sharp = np.where(is_concave, 1.0 + concave_boost * (ang ** 1.35), 1.0 + convex_boost * ang)
    w = dist * sharp
    n_f = len(faces)
    graph = csr_matrix(
        (np.concatenate([w, w]), (np.concatenate([fa, fb]), np.concatenate([fb, fa]))),
        shape=(n_f, n_f),
    )
    return graph, centroids, [fa, fb]


def _kmeans_pp(X: np.ndarray, k: int, n_init: int = 8, max_iter: int = 40, seed: int = 42) -> np.ndarray:
    """Fast pure-numpy k-means++ clustering."""
    rng = np.random.default_rng(seed)
    n = len(X)
    k = max(2, min(k, n))
    best_labels = None
    best_inertia = np.inf

    for _ in range(n_init):
        # k-means++ initialization
        centers = np.empty((k, X.shape[1]), dtype=np.float64)
        first = int(rng.integers(0, n))
        centers[0] = X[first]
        min_d2 = np.sum((X - centers[0]) ** 2, axis=1)
        for ci in range(1, k):
            s = float(min_d2.sum())
            if s <= 1e-12:
                centers[ci] = X[int(rng.integers(0, n))]
            else:
                probs = min_d2 / s
                nxt = int(rng.choice(n, p=probs))
                centers[ci] = X[nxt]
            d2 = np.sum((X - centers[ci]) ** 2, axis=1)
            min_d2 = np.minimum(min_d2, d2)

        labels = np.zeros(n, dtype=np.int32)
        for _it in range(max_iter):
            # Assign
            dists = np.linalg.norm(X[:, None, :] - centers[None, :, :], axis=2)
            new_labels = np.argmin(dists, axis=1).astype(np.int32)
            if np.array_equal(new_labels, labels):
                break
            labels = new_labels
            for ci in range(k):
                mask = labels == ci
                if mask.any():
                    centers[ci] = X[mask].mean(axis=0)
        inertia = float(np.sum((X - centers[labels]) ** 2))
        if inertia < best_inertia:
            best_inertia = inertia
            best_labels = labels.copy()
    return best_labels if best_labels is not None else np.zeros(n, dtype=np.int32)


def _split_disconnected_and_merge_small(
    labels: np.ndarray,
    fa: np.ndarray,
    fb: np.ndarray,
    n_f: int,
    min_ratio: float = 0.015,
    smooth_iters: int = 3,
) -> np.ndarray:
    """Smooth 1-triangle boundary zigzags, separate disjoint shells of same label, merge crumbs."""
    cur = labels.copy()
    row = np.concatenate([fa, fb])
    col = np.concatenate([fb, fa])
    adj = csr_matrix((np.ones(len(row), dtype=np.int32), (row, col)), shape=(n_f, n_f))
    indptr, indices = adj.indptr, adj.indices

    # Iterative boundary smoothing (snaps jagged 1-triangle tongues into creases!)
    if smooth_iters > 0:
        for _ in range(max(smooth_iters, 6)):
            changed = 0
            nxt = cur.copy()
            for fi in range(n_f):
                nbrs = indices[indptr[fi]:indptr[fi + 1]]
                if len(nbrs) == 0:
                    continue
                nlabs = cur[nbrs]
                if np.all(nlabs == cur[fi]):
                    continue
                vals, cnts = np.unique(nlabs, return_counts=True)
                best_i = int(np.argmax(cnts))
                if cnts[best_i] >= len(nbrs) * 0.58 and vals[best_i] != cur[fi]:
                    nxt[fi] = vals[best_i]
                    changed += 1
            cur = nxt
            if changed == 0:
                break

    # Ensure each label is a single connected patch (avoids weird fragmented labels)
    same = cur[fa] == cur[fb]
    cg = csr_matrix(
        (np.ones(int(same.sum()) * 2, dtype=np.uint8),
         (np.concatenate([fa[same], fb[same]]), np.concatenate([fb[same], fa[same]]))),
        shape=(n_f, n_f),
    )
    _, cur = connected_components(cg, directed=False)
    cur = cur.astype(np.int32)

    # Merge ALL tiny disconnected regions into their largest-border neighbor
    min_cnt = max(45, int(n_f * min_ratio))
    guard = 0
    while guard < 5000:
        guard += 1
        uniq, cnts = np.unique(cur, return_counts=True)
        small = uniq[cnts < min_cnt]
        if len(small) == 0 or len(uniq) <= 2:
            break
        sid = int(small[np.argmin(cnts[cnts < min_cnt])])
        ma = cur[fa] == sid
        mb = cur[fb] == sid
        nbrs = np.concatenate([cur[fb[ma]], cur[fa[mb]]])
        nbrs = nbrs[nbrs != sid]
        if len(nbrs) == 0:
            break
        vals, vcnts = np.unique(nbrs, return_counts=True)
        cur[cur == sid] = vals[int(np.argmax(vcnts))]
    return cur


def _sort_labels_top_down(labels: np.ndarray, centroids: np.ndarray) -> np.ndarray:
    uniq = np.unique(labels)
    order = sorted(uniq, key=lambda u: -float(centroids[labels == u, 2].mean()))
    remap = {int(u): i for i, u in enumerate(order)}
    out = np.empty_like(labels)
    for u, i in remap.items():
        out[labels == u] = i
    return out


def auto_segment_figurine(
    proxy_verts: np.ndarray,
    proxy_faces: np.ndarray,
    target_parts: int = 8,
    crease_strength: float = 8.5,
    seg_work_faces: int = 12000,
) -> Tuple[np.ndarray, int]:
    """
    Segment a single-shell figurine using Concavity-Affinity Spectral Clustering
    (Normalized Cuts). Cuts snap naturally onto necks, collars, cuffs, hat brims,
    and leaf stems while keeping smooth domes intact!
    """
    target_parts = max(2, min(18, int(target_parts)))
    if len(proxy_faces) > seg_work_faces:
        sv, sf = decimate_mesh(proxy_verts, proxy_faces, seg_work_faces)
    else:
        sv, sf = proxy_verts, proxy_faces

    n_f = len(sf)
    fa, fb, dist, ang, is_concave, centroids = _build_dual_edges(sv, sf)

    # Concavity-based edge affinity (Katz-Tal / Normalized Cut):
    # Smooth or convex edges have high affinity (~1.0 -> stay together!).
    # Deep concave grooves have near-zero affinity (~0.01 -> prime cut seam!).
    # Scale angle sensitivity by crease_strength slider.
    eta = np.where(is_concave, 1.0, 0.04)
    ang_cost = eta * (ang ** 1.0)
    sigma_a = max(0.04, float(np.percentile(ang_cost[is_concave], 68)) * (5.5 / max(crease_strength, 2.0))) if is_concave.any() else 0.25
    aff = np.maximum(1e-4, np.exp(-np.square(ang_cost / sigma_a)))

    W = csr_matrix(
        (np.concatenate([aff, aff]), (np.concatenate([fa, fb]), np.concatenate([fb, fa]))),
        shape=(n_f, n_f),
    )
    deg = np.asarray(W.sum(axis=1)).ravel()
    deg_inv_sqrt = 1.0 / np.sqrt(np.maximum(deg, 1e-12))
    D_is = diags(deg_inv_sqrt)
    # Normalized affinity matrix A = D^{-1/2} W D^{-1/2} -> largest eigenvectors = smoothest cuts!
    A = D_is @ W @ D_is

    k_eig = min(target_parts, max(2, n_f - 2))
    try:
        vals, vecs = eigsh(A, k=k_eig, which="LA", tol=1e-3, maxiter=1500)
        # Keep top eigenvectors sorted descending
        order = np.argsort(-vals)
        U = vecs[:, order]
        # Row-normalize for Ng-Jordan-Weiss spectral clustering
        norms = np.linalg.norm(U, axis=1, keepdims=True)
        U = np.divide(U, np.maximum(norms, 1e-12))
        labels = _kmeans_pp(U, k=target_parts, n_init=8, max_iter=50, seed=42)
    except Exception:
        # Fallback if graph disconnected/degenerate
        labels = _kmeans_pp(centroids, k=target_parts, n_init=6, max_iter=40, seed=42)

    labels = _split_disconnected_and_merge_small(labels, fa, fb, n_f, min_ratio=0.014, smooth_iters=6)
    labels = _merge_down_to_target(labels, fa, fb, ang, is_concave, target_parts)
    labels = _sort_labels_top_down(labels, centroids)

    if len(sf) != len(proxy_faces):
        pc = proxy_verts[proxy_faces].mean(axis=1)
        tree = cKDTree(centroids)
        _, nn = tree.query(pc, workers=-1)
        proxy_labels = labels[nn].astype(np.int32)
        pfa, pfb, _, pang, pconc, pcent = _build_dual_edges(proxy_verts, proxy_faces)
        proxy_labels = _split_disconnected_and_merge_small(proxy_labels, pfa, pfb, len(proxy_faces), min_ratio=0.010, smooth_iters=6)
        proxy_labels = _merge_down_to_target(proxy_labels, pfa, pfb, pang, pconc, target_parts)
        proxy_labels = _sort_labels_top_down(proxy_labels, pcent)
        return proxy_labels, int(proxy_labels.max()) + 1
    return labels, int(labels.max()) + 1


def _merge_down_to_target(
    labels: np.ndarray,
    fa: np.ndarray,
    fb: np.ndarray,
    ang: np.ndarray,
    is_concave: np.ndarray,
    target_parts: int,
) -> np.ndarray:
    """
    Greedily merge excess parts until `num_parts <= target_parts`, always merging
    the pair separated by the SMOOTHEST (least concave!) boundary first.
    So smooth dome halves glue back together while deep neck/leaf/boot seams stay cut!
    """
    cur = labels.copy()
    conc_score = np.where(is_concave, ang, ang * 0.1)
    guard = 0
    while guard < 200:
        guard += 1
        uniq = np.unique(cur)
        if len(uniq) <= target_parts:
            break
        diff_mask = cur[fa] != cur[fb]
        if not diff_mask.any():
            break
        la, lb = cur[fa[diff_mask]], cur[fb[diff_mask]]
        sc = conc_score[diff_mask]
        pair_sum = {}
        pair_cnt = {}
        for a, b, s in zip(la.tolist(), lb.tolist(), sc.tolist()):
            k = (a, b) if a < b else (b, a)
            pair_sum[k] = pair_sum.get(k, 0.0) + s
            pair_cnt[k] = pair_cnt.get(k, 0) + 1
        # Choose pair with lowest mean concavity across its shared border (prefer merging smaller piece)
        counts = {int(u): int((cur == u).sum()) for u in uniq}
        best_pair = min(
            pair_cnt.keys(),
            key=lambda k: (pair_sum[k] / pair_cnt[k]) * (1.0 + 0.0001 * min(counts[k[0]], counts[k[1]])),
        )
        # Merge smaller into larger
        keep, drop = (best_pair[0], best_pair[1]) if counts[best_pair[0]] >= counts[best_pair[1]] else (best_pair[1], best_pair[0])
        cur[cur == drop] = keep
    return cur


def segment_by_color(
    proxy_verts: np.ndarray,
    proxy_faces: np.ndarray,
    proxy_face_colors: np.ndarray,
    min_area_ratio: float = 0.004,
) -> Tuple[np.ndarray, int]:
    """Group painted 3MF faces into connected same-color regions, merging tiny decorative speckles."""
    n_f = len(proxy_faces)
    v0, v1, v2 = proxy_verts[proxy_faces[:, 0]], proxy_verts[proxy_faces[:, 1]], proxy_verts[proxy_faces[:, 2]]
    areas = 0.5 * np.linalg.norm(np.cross(v1 - v0, v2 - v0), axis=1)
    total_area = float(areas.sum())
    centroids = (v0 + v1 + v2) / 3.0
    fa, fb, _, _, _, _ = _build_dual_edges(proxy_verts, proxy_faces)

    same_col = proxy_face_colors[fa] == proxy_face_colors[fb]
    cg = csr_matrix(
        (np.ones(int(same_col.sum()) * 2, dtype=np.uint8),
         (np.concatenate([fa[same_col], fb[same_col]]), np.concatenate([fb[same_col], fa[same_col]]))),
        shape=(n_f, n_f),
    )
    n_comp, labels = connected_components(cg, directed=False)

    thresh_area = total_area * float(min_area_ratio)
    guard = 0
    while guard < 5000:
        guard += 1
        comp_area = np.bincount(labels, weights=areas, minlength=n_comp)
        present = np.unique(labels)
        small = [int(u) for u in present if comp_area[u] < thresh_area]
        if not small or len(present) <= 1:
            break
        sid = min(small, key=lambda u: comp_area[u])
        ma = labels[fa] == sid
        mb = labels[fb] == sid
        nbrs = np.concatenate([labels[fb[ma]], labels[fa[mb]]])
        nbrs = nbrs[nbrs != sid]
        if len(nbrs) == 0:
            break
        vals, cnts = np.unique(nbrs, return_counts=True)
        labels[labels == sid] = vals[int(np.argmax(cnts))]

    labels = _sort_labels_top_down(labels.astype(np.int32), centroids)
    return labels, int(labels.max()) + 1


def select_brush_region(
    proxy_verts: np.ndarray,
    proxy_faces: np.ndarray,
    hit_face: int,
    radius_mm: float = 12.0,
    crease_stop: bool = True,
) -> np.ndarray:
    """Smart crease-snapping brush selection starting from `hit_face`."""
    graph, centroids, _ = _build_dual_graph(
        proxy_verts, proxy_faces, concave_boost=12.0 if crease_stop else 0.0, convex_boost=0.4
    )
    d = dijkstra(graph, directed=False, indices=int(hit_face), limit=float(radius_mm * 1.15))
    euclid = np.linalg.norm(centroids - centroids[int(hit_face)], axis=1)
    selected = np.isfinite(d) & (euclid <= float(radius_mm * 1.35))
    return np.where(selected)[0].astype(np.int32)
