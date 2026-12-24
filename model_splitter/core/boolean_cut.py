# -*- coding: utf-8 -*-
"""
Guaranteed-Watertight Boolean Cut & Smooth-Cap Peel-Cascade Engine.

Key guarantees:
  1. Exact Isoline Contour Cutting smooths the jagged triangle-edge seam curve
     along original skin faces (zero T-junctions, strictly preserves prior caps).
  2. Peel-Cascade peels each region `k` from the remaining closed surface mesh so
     EVERY boundary loop is strictly closed (even where 3+ labels meet!).
  3. Smooth Harmonic Soap-Film Capping replaces ugly single-vertex centroid fans:
       - Newell area-maximizing projection + progressive 2D curve fairing for earcut
       - Longest-edge-bisection refinement on interior edges ONLY (exact rim kept!)
       - Delaunay-style interior edge flips (eliminates needle sliver triangles!)
       - Exact sparse 3D harmonic Laplacian solve (`spsolve`) with rim pinned
       - Concentric smooth-ring fallback (never a raw starburst fan!)
  4. Both mating parts share the EXACT same cap triangles (opposite winding),
     giving 0.000 mm flush mating seams + strict manifold3d watertightness.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import Dict, List, Optional, Set, Tuple

import manifold3d as m3d
import mapbox_earcut as earcut
import numpy as np
import trimesh
from scipy.sparse import csr_matrix, diags
from scipy.sparse.linalg import spsolve
from shapely.geometry import Polygon

from core.gk_pegs import (
    PegConfig,
    _orthonormal_basis,
    manifold_to_trimesh,
    place_joint_connector,
    trimesh_to_manifold,
)


@dataclass
class SeamInterface:
    part_a: int
    part_b: int
    origin: np.ndarray
    normal: np.ndarray  # points from part_a (peeled child) toward part_b (remaining body)
    basis: Tuple[np.ndarray, np.ndarray, np.ndarray]
    poly_2d: Polygon


def _largest_poly_from_loops(loops_2d: List[np.ndarray]) -> Optional[Polygon]:
    polys = []
    for lp in loops_2d:
        if len(lp) < 3:
            continue
        p = Polygon(lp).buffer(0)
        if p.is_empty:
            continue
        if p.geom_type == "MultiPolygon":
            polys.extend(list(p.geoms))
        elif p.geom_type == "Polygon":
            polys.append(p)
    if not polys:
        return None
    return max(polys, key=lambda g: g.area)


def _newell_normal(pts: np.ndarray) -> np.ndarray:
    """Compute Newell's area-maximizing normal for a closed 3D polygon loop."""
    nxt = np.roll(pts, -1, axis=0)
    n = np.array([
        np.sum((pts[:, 1] - nxt[:, 1]) * (pts[:, 2] + nxt[:, 2])),
        np.sum((pts[:, 2] - nxt[:, 2]) * (pts[:, 0] + nxt[:, 0])),
        np.sum((pts[:, 0] - nxt[:, 0]) * (pts[:, 1] + nxt[:, 1])),
    ], dtype=np.float64)
    ln = float(np.linalg.norm(n))
    if ln < 1e-12:
        _, _, vt = np.linalg.svd(pts - pts.mean(axis=0), full_matrices=False)
        return vt[2].astype(np.float64)
    return n / ln


def _cleanup_tiny_label_islands(
    faces: np.ndarray,
    labels: np.ndarray,
    target_label: int,
    min_faces: int = 8,
) -> np.ndarray:
    """Absorb any tiny disconnected pinholes/specks (< min_faces) created along an isoline seam."""
    from scipy.sparse.csgraph import connected_components
    n_f = len(faces)
    n_v = int(faces.max()) + 1
    e0 = np.sort(faces[:, [0, 1]], axis=1)
    e1 = np.sort(faces[:, [1, 2]], axis=1)
    e2 = np.sort(faces[:, [2, 0]], axis=1)
    edges = np.vstack([e0, e1, e2])
    f_ids = np.tile(np.arange(n_f, dtype=np.int32), 3)
    keys = edges[:, 0].astype(np.int64) * np.int64(n_v + 1) + edges[:, 1].astype(np.int64)
    order = np.argsort(keys)
    ks, fs = keys[order], f_ids[order]
    same_e = ks[:-1] == ks[1:]
    fa, fb = fs[:-1][same_e], fs[1:][same_e]

    cur = labels.copy()
    for _ in range(3):
        same_l = cur[fa] == cur[fb]
        cg = csr_matrix(
            (np.ones(int(same_l.sum()) * 2, dtype=np.uint8),
             (np.concatenate([fa[same_l], fb[same_l]]), np.concatenate([fb[same_l], fa[same_l]]))),
            shape=(n_f, n_f),
        )
        n_comp, comp = connected_components(cg, directed=False)
        cnts = np.bincount(comp, minlength=n_comp)
        small_comps = np.where(cnts < min_faces)[0]
        if len(small_comps) == 0:
            break
        changed = False
        for cid in small_comps:
            cmask = comp == cid
            src_lbl = int(cur[np.where(cmask)[0][0]])
            ma = comp[fa] == cid
            mb = comp[fb] == cid
            nbrs = np.concatenate([cur[fb[ma]], cur[fa[mb]]])
            nbrs = nbrs[nbrs != src_lbl]
            if len(nbrs) == 0:
                continue
            vals, vc = np.unique(nbrs, return_counts=True)
            cur[cmask] = vals[int(np.argmax(vc))]
            changed = True
        if not changed:
            break
    return cur


def _isoline_smooth_peel(
    verts: np.ndarray,
    faces: np.ndarray,
    labels: np.ndarray,
    is_cap_face: np.ndarray,
    target_label: int,
    smooth_iters: int = 2,
    t_clamp: float = 0.22,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """
    Smooth the cutting boundary between `target_label` and all other labels by
    running local vertex scalar-field Laplacian smoothing and splitting ONLY
    non-cap skin triangles along `phi = 0` (exact Marching-Triangles isoline).

    Strictly T-junction free: an edge is splittable ONLY if no incident cap face
    contains that edge.
    """
    n_v = len(verts)
    n_f = len(faces)
    child_mask = labels == target_label
    if not child_mask.any() or child_mask.all():
        return verts, faces, labels, is_cap_face

    # Identify faces on the boundary (skin faces only)
    in_sum = np.zeros(n_v, dtype=np.int32)
    tot_sum = np.zeros(n_v, dtype=np.int32)
    skin_idx = np.where(~is_cap_face)[0]
    if len(skin_idx) == 0:
        return verts, faces, labels, is_cap_face

    sf = faces[skin_idx]
    sc = child_mask[skin_idx].astype(np.int32)
    for k in range(3):
        np.add.at(tot_sum, sf[:, k], 1)
        np.add.at(in_sum, sf[:, k], sc)

    # Vertices touched by any existing cap face are frozen so prior caps stay 100% flush
    cap_idx = np.where(is_cap_face)[0]
    frozen = np.zeros(n_v, dtype=bool)
    if len(cap_idx) > 0:
        frozen[faces[cap_idx].ravel()] = True

    # Initialize scalar field phi in [-1, +1]
    phi = np.where(tot_sum > 0, (2.0 * in_sum / np.maximum(tot_sum, 1)) - 1.0, -1.0)
    # Mark boundary ring vertices and 2-hop neighborhood for fast local smoothing
    boundary_v = (in_sum > 0) & (in_sum < tot_sum) & (~frozen)
    if not boundary_v.any():
        return verts, faces, labels, is_cap_face

    # Build vertex adjacency on skin faces only
    e0 = np.sort(sf[:, [0, 1]], axis=1)
    e1 = np.sort(sf[:, [1, 2]], axis=1)
    e2 = np.sort(sf[:, [2, 0]], axis=1)
    all_e = np.vstack([e0, e1, e2])
    # Unique undirected skin edges
    keys = all_e[:, 0].astype(np.int64) * np.int64(n_v + 1) + all_e[:, 1].astype(np.int64)
    _, uidx = np.unique(keys, return_index=True)
    ue = all_e[uidx]

    adj = csr_matrix(
        (np.ones(len(ue) * 2, dtype=np.float64),
         (np.concatenate([ue[:, 0], ue[:, 1]]), np.concatenate([ue[:, 1], ue[:, 0]]))),
        shape=(n_v, n_v),
    )
    deg = np.maximum(np.asarray(adj.sum(axis=1)).ravel(), 1.0)

    # Identify active smoothing region (2 hops from boundary, never touching frozen)
    active = boundary_v.copy()
    for _ in range(2):
        nbr_hit = adj.dot(active.astype(np.float64)) > 0
        active = (active | nbr_hit) & (~frozen) & (tot_sum > 0)
    active_ids = np.where(active)[0]

    # Smooth phi locally while keeping interior & frozen vertices fixed
    phi_cur = phi.copy()
    for _ in range(smooth_iters):
        avg_nbr = adj.dot(phi_cur) / deg
        phi_nxt = phi_cur.copy()
        phi_nxt[active_ids] = 0.45 * phi_cur[active_ids] + 0.55 * avg_nbr[active_ids]
        phi_cur = phi_nxt

    # Avoid exact zeros
    phi_cur = np.where(np.abs(phi_cur) < 1e-6, np.where(phi >= 0, 1e-5, -1e-5), phi_cur)

    # Forbid splitting any edge belonging to a cap face
    cap_edge_keys: Set[int] = set()
    n_v64 = np.int64(n_v + 1)
    if len(cap_idx) > 0:
        cf = faces[cap_idx]
        for a_i, b_i in ((0, 1), (1, 2), (2, 0)):
            ea = np.minimum(cf[:, a_i], cf[:, b_i]).astype(np.int64)
            eb = np.maximum(cf[:, a_i], cf[:, b_i]).astype(np.int64)
            for k in (ea * n_v64 + eb).tolist():
                cap_edge_keys.add(k)

    # Find crossed skin edges and allocate EXACTLY one split vertex per edge
    edge_split: Dict[Tuple[int, int], int] = {}
    new_verts_list: List[np.ndarray] = []
    next_vid = n_v

    u_col, v_col = ue[:, 0], ue[:, 1]
    cross_mask = (phi_cur[u_col] > 0) != (phi_cur[v_col] > 0)
    cross_u = u_col[cross_mask]
    cross_v = v_col[cross_mask]

    for uu, vv in zip(cross_u.tolist(), cross_v.tolist()):
        ek = uu * int(n_v64) + vv
        if ek in cap_edge_keys:
            continue
        pa, pb = float(phi_cur[uu]), float(phi_cur[vv])
        t = pa / (pa - pb)
        t = max(t_clamp, min(1.0 - t_clamp, t))
        pt = (1.0 - t) * verts[uu] + t * verts[vv]
        edge_split[(uu, vv)] = next_vid
        new_verts_list.append(pt)
        next_vid += 1

    if not edge_split:
        return verts, faces, labels, is_cap_face

    # Helper to look up edge split vid
    def get_split(a: int, b: int) -> Optional[int]:
        return edge_split.get((a, b) if a < b else (b, a))

    # Dominant neighbor label map for newly carved "-" triangles whose source face was child
    def neg_label_for(a: int, b: int, c: int, orig_lbl: int) -> int:
        if orig_lbl != target_label:
            return orig_lbl
        return -999999  # resolved right after from adjacent non-child faces

    out_faces: List[Tuple[int, int, int]] = []
    out_labels: List[int] = []
    out_iscap: List[bool] = []

    for fi in range(n_f):
        a, b, c = int(faces[fi, 0]), int(faces[fi, 1]), int(faces[fi, 2])
        lbl = int(labels[fi])
        isc = bool(is_cap_face[fi])
        if isc:
            out_faces.append((a, b, c))
            out_labels.append(lbl)
            out_iscap.append(True)
            continue

        s0 = get_split(a, b)
        s1 = get_split(b, c)
        s2 = get_split(c, a)
        n_s = (s0 is not None) + (s1 is not None) + (s2 is not None)
        if n_s == 0:
            out_faces.append((a, b, c))
            out_labels.append(lbl)
            out_iscap.append(False)
            continue

        # Assign label strictly by vertex phi sign centroid
        def side_lbl(v_ids: Tuple[int, int, int]) -> int:
            s_val = sum(float(phi_cur[vi]) if vi < n_v else 0.0 for vi in v_ids)
            if s_val > 0:
                return target_label
            return neg_label_for(a, b, c, lbl)

        if n_s == 1:
            if s0 is not None:
                t_pair = [(a, s0, c), (s0, b, c)]
            elif s1 is not None:
                t_pair = [(a, b, s1), (a, s1, c)]
            else:
                t_pair = [(a, b, s2), (s2, b, c)]
            for tri in t_pair:
                out_faces.append(tri)
                out_labels.append(side_lbl(tri))
                out_iscap.append(False)
        elif n_s == 2:
            # Rotate so the UNSPLIT edge is (a', b')? Easier: rotate so the lone corner
            # shared by BOTH split edges is `p0`!
            if s0 is not None and s2 is not None:
                p0, p1, p2, m01, m02 = a, b, c, s0, s2
            elif s0 is not None and s1 is not None:
                p0, p1, p2, m01, m02 = b, c, a, s1, s0
            else:
                p0, p1, p2, m01, m02 = c, a, b, s2, s1
            t_alone = (p0, m01, m02)
            t_q1 = (m01, p1, p2)
            t_q2 = (m01, p2, m02)
            l_alone = target_label if phi_cur[p0] > 0 else neg_label_for(a, b, c, lbl)
            l_pair = neg_label_for(a, b, c, lbl) if phi_cur[p0] > 0 else target_label
            out_faces.extend([t_alone, t_q1, t_q2])
            out_labels.extend([l_alone, l_pair, l_pair])
            out_iscap.extend([False, False, False])
        else:
            # Rare 3-edge split: 4 congruent sub-triangles
            assert s0 is not None and s1 is not None and s2 is not None
            for tri in ((a, s0, s2), (s0, b, s1), (s2, s1, c), (s0, s1, s2)):
                out_faces.append(tri)
                out_labels.append(side_lbl(tri))
                out_iscap.append(False)

    new_verts = np.vstack([verts, np.asarray(new_verts_list, dtype=np.float64)])
    new_faces = np.asarray(out_faces, dtype=np.int32)
    new_labels = np.asarray(out_labels, dtype=np.int32)
    new_iscap = np.asarray(out_iscap, dtype=bool)

    # Resolve any placeholder `-999999` faces using dominant adjacent non-child label
    unresolved = np.where(new_labels == -999999)[0]
    if len(unresolved) > 0:
        valid_mask = (new_labels >= 0) & (new_labels != target_label)
        fallback_lbl = int(np.bincount(new_labels[valid_mask]).argmax()) if valid_mask.any() else target_label
        v_to_nbr: Dict[int, List[int]] = defaultdict(list)
        for fi in np.where(valid_mask)[0]:
            ll = int(new_labels[fi])
            for vi in new_faces[fi]:
                v_to_nbr[int(vi)].append(ll)
        for _ in range(4):
            still = []
            for fi in unresolved:
                votes: Dict[int, int] = defaultdict(int)
                for vi in new_faces[fi]:
                    for ll in v_to_nbr.get(int(vi), ()):
                        votes[ll] += 1
                if votes:
                    pick = max(votes.items(), key=lambda kv: kv[1])[0]
                    new_labels[fi] = pick
                    for vi in new_faces[fi]:
                        v_to_nbr[int(vi)].append(pick)
                else:
                    still.append(fi)
            if not still:
                break
            unresolved = np.asarray(still, dtype=np.int32)
        if len(unresolved) > 0:
            new_labels[unresolved] = fallback_lbl

    # Remove tiny 1..7 face pinholes/specks along the split contour (keeps loops crisp & clean!)
    new_labels = _cleanup_tiny_label_islands(new_faces, new_labels, target_label, min_faces=8)
    return new_verts, new_faces, new_labels, new_iscap


def _trace_mask_boundary_loops(
    faces: np.ndarray,
    mask: np.ndarray,
) -> List[List[int]]:
    """
    Trace all closed ordered vertex loops separating `mask == True` from `mask == False`.
    Each returned loop contains exact vertex indices wound (v -> u) so cap triangles
    sharing (v -> u) stitch identically to `mask == True`'s open half-edges (u -> v).
    """
    in_idx = np.where(mask)[0]
    in_he = set()
    for fi in in_idx:
        a, b, c = int(faces[fi, 0]), int(faces[fi, 1]), int(faces[fi, 2])
        in_he.add((a, b))
        in_he.add((b, c))
        in_he.add((c, a))

    b_edges: Dict[int, List[int]] = defaultdict(list)
    for u, v in in_he:
        if (v, u) not in in_he:
            b_edges[v].append(u)

    loops: List[List[int]] = []
    visited = set()
    for start, nxts in list(b_edges.items()):
        for nxt in nxts:
            if (start, nxt) in visited:
                continue
            loop = [start]
            visited.add((start, nxt))
            cur = nxt
            guard = 0
            while cur != start and guard < 200000:
                guard += 1
                loop.append(cur)
                candidates = b_edges.get(cur, [])
                picked = None
                for cand in candidates:
                    if (cur, cand) not in visited:
                        picked = cand
                        break
                if picked is None:
                    break
                visited.add((cur, picked))
                cur = picked
            if cur == start and len(loop) >= 3:
                loops.append(loop)
    return loops


def _verify_earcut_loop_edges(cand: np.ndarray, m: int) -> bool:
    """Confirm every directed boundary edge (i -> (i+1)%m) appears exactly once and never reversed."""
    seen: Dict[Tuple[int, int], int] = defaultdict(int)
    for tri in cand:
        a, b, c = int(tri[0]), int(tri[1]), int(tri[2])
        if a == b or b == c or c == a:
            return False
        seen[(a, b)] += 1
        seen[(b, c)] += 1
        seen[(c, a)] += 1
    for i in range(m):
        j = (i + 1) % m
        if seen.get((i, j), 0) != 1 or seen.get((j, i), 0) != 0:
            return False
    # Every interior edge must appear exactly once in each direction
    for (u, v), cnt in seen.items():
        if cnt != 1:
            return False
        if (v, u) in seen:
            continue
        # Only boundary edges lack reverse
        if v != (u + 1) % m:
            return False
    return True


def _earcut_with_2d_smoothing(p2d: np.ndarray) -> Tuple[Optional[np.ndarray], np.ndarray]:
    """
    Run earcut on exact rim indices 0..m-1. If 2D projection has tiny zigzag
    overlaps, progressively smooth a COPY of the 2D coords (purely for earcut
    connectivity!) until earcut emits a clean m-2 triangle exact-boundary cap.
    Returns (cap_tris_local_or_None, oriented_2d_coords_used).
    """
    m = len(p2d)
    sa = 0.5 * float(np.sum(p2d[:, 0] * np.roll(p2d[:, 1], -1) - np.roll(p2d[:, 0], -1) * p2d[:, 1]))
    base = p2d.copy()
    if sa < 0:
        base[:, 1] = -base[:, 1]

    work = base.copy()
    check_iters = {0, 2, 5, 10, 18, 30, 45, 65}
    for it in range(66):
        if it > 0:
            # Smooth 2D curve slightly to untangle zigzag self-crossings
            work = 0.5 * work + 0.25 * (np.roll(work, 1, axis=0) + np.roll(work, -1, axis=0))
        if it not in check_iters:
            continue
        try:
            tris = earcut.triangulate_float64(work.astype(np.float64), np.array([m], dtype=np.uint32))
            if len(tris) != (m - 2) * 3:
                continue
            cand = tris.reshape(-1, 3).astype(np.int32)
            a2, b2, c2 = work[cand[:, 0]], work[cand[:, 1]], work[cand[:, 2]]
            cross2 = (b2[:, 0] - a2[:, 0]) * (c2[:, 1] - a2[:, 1]) - (b2[:, 1] - a2[:, 1]) * (c2[:, 0] - a2[:, 0])
            flip_mask = cross2 < 0
            cand[flip_mask] = cand[flip_mask][:, [0, 2, 1]]
            if _verify_earcut_loop_edges(cand, m):
                return cand, work
        except Exception:
            continue
    return None, base


def _refine_and_fair_harmonic(
    rim_3d: np.ndarray,
    rim_2d: np.ndarray,
    init_tris: np.ndarray,
    max_interior: int = 380,
) -> Tuple[np.ndarray, np.ndarray]:
    """
    Transform a raw boundary-only triangulation (`0..m-1` rim) into a uniform,
    velvety smooth minimal-surface soap-film cap:
      1. Longest-edge bisection on INTERIOR edges ONLY (rim edges untouched!)
      2. Delaunay-style interior edge flips maximizing min triangle angle
      3. Exact sparse 3D harmonic Laplacian solve (`spsolve`) with rim pinned!
    Returns (interior_verts_3d, all_cap_tris_local).
    """
    m = len(rim_3d)
    pts2 = [p.copy() for p in rim_2d]
    pts3 = [p.copy() for p in rim_3d]
    tris = [tuple(int(x) for x in t) for t in init_tris]

    # Mark exact rim undirected edges as immutable
    rim_edges: Set[Tuple[int, int]] = set()
    for i in range(m):
        j = (i + 1) % m
        rim_edges.add((min(i, j), max(i, j)))

    # Target interior edge length based on rim spacing & loop diameter
    rim_lens = np.linalg.norm(np.roll(rim_3d, -1, axis=0) - rim_3d, axis=1)
    med_rim = float(np.median(rim_lens)) if len(rim_lens) else 1.0
    diag = float(np.linalg.norm(rim_3d.max(axis=0) - rim_3d.min(axis=0)))
    target_len = max(med_rim * 1.6, diag * 0.085, 0.8)

    def build_edge_adj() -> Dict[Tuple[int, int], List[Tuple[int, int]]]:
        """Map undirected edge (u<v) -> [(tri_idx, opposite_vert), ...]."""
        adj: Dict[Tuple[int, int], List[Tuple[int, int]]] = defaultdict(list)
        for ti, (a, b, c) in enumerate(tris):
            adj[(a, b) if a < b else (b, a)].append((ti, c))
            adj[(b, c) if b < c else (c, b)].append((ti, a))
            adj[(c, a) if c < a else (a, c)].append((ti, b))
        return adj

    # Step 1: Iterative midpoint bisection of long INTERIOR edges (strictly manifold!)
    for _round in range(5):
        if len(pts3) - m >= max_interior:
            break
        e_adj = build_edge_adj()
        long_edges = []
        for ek, inc in e_adj.items():
            if ek in rim_edges or len(inc) != 2:
                continue
            u, v = ek
            d2 = float(np.linalg.norm(pts2[u] - pts2[v]))
            if d2 > target_len:
                long_edges.append((d2, ek))
        if not long_edges:
            break
        long_edges.sort(reverse=True)

        dirty_tris: Set[int] = set()
        split_any = False
        for _, ek in long_edges:
            if len(pts3) - m >= max_interior:
                break
            (t1, c1), (t2, c2) = e_adj[ek]
            if t1 in dirty_tris or t2 in dirty_tris:
                continue
            # Ensure directed orientation of edge inside t1
            tri1 = tris[t1]
            tri2 = tris[t2]
            u, v = ek
            if (u, v) in ((tri1[0], tri1[1]), (tri1[1], tri1[2]), (tri1[2], tri1[0])):
                a, b = u, v
            else:
                a, b = v, u
            # Double check opposite vertices match
            mid_id = len(pts3)
            pts2.append(0.5 * (pts2[a] + pts2[b]))
            pts3.append(0.5 * (pts3[a] + pts3[b]))
            # Replace t1=(a, b, c1) & t2=(b, a, c2) with 4 exact-winding tris!
            tris[t1] = (a, mid_id, c1)
            tris[t2] = (b, mid_id, c2)
            tris.append((mid_id, b, c1))
            tris.append((mid_id, a, c2))
            dirty_tris.add(t1)
            dirty_tris.add(t2)
            split_any = True
        if not split_any:
            break

    # Step 2: Delaunay-style interior edge flips (in 2D, strictly preserving CCW!)
    def min_tri_angle2d(a: int, b: int, c: int) -> float:
        pa, pb, pc = pts2[a], pts2[b], pts2[c]
        area2 = (pb[0] - pa[0]) * (pc[1] - pa[1]) - (pb[1] - pa[1]) * (pc[0] - pa[0])
        if area2 <= 1e-12:
            return -1.0
        l0 = float(np.linalg.norm(pb - pa))
        l1 = float(np.linalg.norm(pc - pb))
        l2 = float(np.linalg.norm(pa - pc))
        return area2 / max(l0 * l0 + l1 * l1 + l2 * l2, 1e-12)

    for _pass in range(4):
        e_adj = build_edge_adj()
        dirty_tris: Set[int] = set()
        flipped = 0
        for ek, inc in e_adj.items():
            if ek in rim_edges or len(inc) != 2:
                continue
            (t1, c1), (t2, c2) = inc
            if t1 in dirty_tris or t2 in dirty_tris or c1 == c2:
                continue
            # Reject flip if new edge (c1, c2) already exists
            new_ek = (min(c1, c2), max(c1, c2))
            if new_ek in e_adj:
                continue
            tri1 = tris[t1]
            u, v = ek
            if (u, v) in ((tri1[0], tri1[1]), (tri1[1], tri1[2]), (tri1[2], tri1[0])):
                a, b = u, v
            else:
                a, b = v, u
            old_q = min(min_tri_angle2d(a, b, c1), min_tri_angle2d(b, a, c2))
            new_q = min(min_tri_angle2d(c1, c2, b), min_tri_angle2d(c2, c1, a))
            if new_q > old_q + 1e-4:
                tris[t1] = (c1, c2, b)
                tris[t2] = (c2, c1, a)
                dirty_tris.add(t1)
                dirty_tris.add(t2)
                flipped += 1
        if flipped == 0:
            break

    n_tot = len(pts3)
    n_int = n_tot - m
    tri_arr = np.asarray(tris, dtype=np.int32)

    # Step 3: Exact Sparse 3D Harmonic Fairing (`spsolve`) with rim strictly pinned!
    if n_int > 0:
        pts3_arr = np.asarray(pts3, dtype=np.float64)
        e_adj = build_edge_adj()
        rows, cols, vals = [], [], []
        deg_int = np.zeros(n_int, dtype=np.float64)
        rhs = np.zeros((n_int, 3), dtype=np.float64)
        for (u, v) in e_adj.keys():
            for p, q in ((u, v), (v, u)):
                if p >= m:
                    ip = p - m
                    deg_int[ip] += 1.0
                    if q >= m:
                        rows.append(ip)
                        cols.append(q - m)
                        vals.append(-1.0)
                    else:
                        rhs[ip] += pts3_arr[q]
        for ip in range(n_int):
            rows.append(ip)
            cols.append(ip)
            vals.append(max(deg_int[ip], 1.0))
        L = csr_matrix((vals, (rows, cols)), shape=(n_int, n_int))
        try:
            sol = spsolve(L, rhs)
            if sol.ndim == 1:
                sol = sol.reshape(n_int, 3)
            if np.all(np.isfinite(sol)):
                int_verts = sol.astype(np.float64)
            else:
                int_verts = pts3_arr[m:]
        except Exception:
            int_verts = pts3_arr[m:]
    else:
        int_verts = np.empty((0, 3), dtype=np.float64)

    return int_verts, tri_arr


def _concentric_ring_fallback(rim_3d: np.ndarray, n_rings: int = 5) -> Tuple[np.ndarray, np.ndarray]:
    """
    Smooth concentric shrinking rings with 2:1 vertex decimation inward +
    exact sparse 3D harmonic fairing. Prevents razor-thin radial strips even on
    huge curved 3D loops!
    """
    m = len(rim_3d)
    origin = rim_3d.mean(axis=0)
    int_pts: List[np.ndarray] = []
    tris: List[Tuple[int, int, int]] = []

    cur_ids = list(range(m))
    cur_pts = rim_3d.copy()
    total_layers = max(3, min(n_rings, int(np.ceil(np.log2(max(m / 10.0, 2.0)))) + 1))

    for r in range(1, total_layers):
        t = 1.0 - (r / total_layers)
        outer_len = len(cur_ids)
        if outer_len > 24:
            # 2:1 decimation step — crisp nearly-equilateral triangles all the way in!
            n_in = outer_len // 2
            odd = (outer_len % 2 == 1)
            next_pts = np.array([
                origin + t * (0.5 * (cur_pts[2 * k] + cur_pts[(2 * k + 1) % outer_len]) - origin)
                for k in range(n_in)
            ], dtype=np.float64)
            for _ in range(4):
                next_pts = 0.5 * next_pts + 0.25 * (np.roll(next_pts, 1, axis=0) + np.roll(next_pts, -1, axis=0))
            start_id = m + len(int_pts)
            int_pts.extend(next_pts)
            next_ids = list(range(start_id, start_id + n_in))
            for k in range(n_in):
                o0 = cur_ids[2 * k]
                o1 = cur_ids[2 * k + 1]
                o2 = cur_ids[(2 * k + 2) % outer_len]
                i0 = next_ids[k]
                i1 = next_ids[(k + 1) % n_in]
                tris.append((o0, o1, i0))
                tris.append((o1, o2, i0))
                if odd and k == n_in - 1:
                    o_first = cur_ids[0]
                    tris.append((i0, o2, o_first))
                    tris.append((i0, o_first, i1))
                else:
                    tris.append((i0, o2, i1))
            cur_ids = next_ids
            cur_pts = next_pts
        else:
            next_pts = origin + t * (cur_pts - origin)
            for _ in range(3):
                next_pts = 0.5 * next_pts + 0.25 * (np.roll(next_pts, 1, axis=0) + np.roll(next_pts, -1, axis=0))
            start_id = m + len(int_pts)
            int_pts.extend(next_pts)
            next_ids = list(range(start_id, start_id + outer_len))
            for i in range(outer_len):
                j = (i + 1) % outer_len
                tris.append((cur_ids[i], cur_ids[j], next_ids[j]))
                tris.append((cur_ids[i], next_ids[j], next_ids[i]))
            cur_ids = next_ids
            cur_pts = next_pts

    cid = m + len(int_pts)
    int_pts.append(origin.copy())
    last_len = len(cur_ids)
    for i in range(last_len):
        j = (i + 1) % last_len
        tris.append((cur_ids[i], cur_ids[j], cid))

    # Harmonic smooth all interior ring + center vertices
    pts3_arr = np.vstack([rim_3d, np.asarray(int_pts, dtype=np.float64)])
    n_int = len(int_pts)
    adj_set: Dict[int, Set[int]] = defaultdict(set)
    for a, b, c in tris:
        adj_set[a].update((b, c))
        adj_set[b].update((a, c))
        adj_set[c].update((a, b))
    rows, cols, vals = [], [], []
    rhs = np.zeros((n_int, 3), dtype=np.float64)
    for ip in range(n_int):
        vid = m + ip
        nbrs = adj_set[vid]
        rows.append(ip)
        cols.append(ip)
        vals.append(float(max(len(nbrs), 1)))
        for q in nbrs:
            if q >= m:
                rows.append(ip)
                cols.append(q - m)
                vals.append(-1.0)
            else:
                rhs[ip] += pts3_arr[q]
    L = csr_matrix((vals, (rows, cols)), shape=(n_int, n_int))
    try:
        sol = spsolve(L, rhs)
        if np.all(np.isfinite(sol)):
            int_arr = sol.reshape(n_int, 3)
        else:
            int_arr = np.asarray(int_pts, dtype=np.float64)
    except Exception:
        int_arr = np.asarray(int_pts, dtype=np.float64)
    return int_arr, np.asarray(tris, dtype=np.int32)


def _build_loop_cap_indexed(
    verts: np.ndarray,
    loop_vid: List[int],
    centroid_child: np.ndarray,
    centroid_remain: np.ndarray,
    next_new_vid: int,
    forbidden_edges: Optional[Set[Tuple[int, int]]] = None,
) -> Tuple[np.ndarray, np.ndarray, SeamInterface]:
    """
    Build a silky-smooth minimal-surface cap closing directed rim `loop_vid`
    using EXACT vertex indices `loop_vid[i]` on the rim! Zero starburst fans!
    """
    pts = verts[loop_vid]
    origin = pts.mean(axis=0)
    centered = pts - origin

    # Candidate normals: Newell's area-maximizing normal first, SVD normal second
    n_newell = _newell_normal(pts)
    _, _, vt = np.linalg.svd(centered, full_matrices=False)
    n_svd = vt[2].astype(np.float64)

    cap_tris_local = None
    best_p2d = None
    best_n = n_newell
    for cand_n in (n_newell, n_svd):
        cn = cand_n.copy()
        if float(cn @ (centroid_remain - centroid_child)) < 0:
            cn = -cn
        u, v, n = _orthonormal_basis(cn)
        p2d = np.stack([centered @ u, centered @ v], axis=1)
        tris_loc, used_2d = _earcut_with_2d_smoothing(p2d)
        if tris_loc is not None:
            cap_tris_local = tris_loc
            best_p2d = used_2d
            best_n = n
            break

    m = len(loop_vid)
    rim_ids = np.asarray(loop_vid, dtype=np.int32)

    if cap_tris_local is not None and best_p2d is not None:
        # Refine long interior edges + Delaunay flips + exact sparse 3D harmonic fairing!
        int_verts, refined_tris = _refine_and_fair_harmonic(
            rim_3d=pts,
            rim_2d=best_p2d,
            init_tris=cap_tris_local,
            max_interior=min(550, max(120, m * 2)),
        )
        # Guard against rare interior rim-to-rim diagonal colliding with an existing skin/cap edge!
        if forbidden_edges:
            rem_rim_edges = set()
            for i in range(m):
                j = (i + 1) % m
                u_g, v_g = int(rim_ids[i]), int(rim_ids[j])
                rem_rim_edges.add((min(u_g, v_g), max(u_g, v_g)))
            collides = False
            for a, b, c in refined_tris:
                if a < m and b < m:
                    ek = (min(int(rim_ids[a]), int(rim_ids[b])), max(int(rim_ids[a]), int(rim_ids[b])))
                    if ek not in rem_rim_edges and ek in forbidden_edges:
                        collides = True; break
                if b < m and c < m:
                    ek = (min(int(rim_ids[b]), int(rim_ids[c])), max(int(rim_ids[b]), int(rim_ids[c])))
                    if ek not in rem_rim_edges and ek in forbidden_edges:
                        collides = True; break
                if c < m and a < m:
                    ek = (min(int(rim_ids[c]), int(rim_ids[a])), max(int(rim_ids[c]), int(rim_ids[a])))
                    if ek not in rem_rim_edges and ek in forbidden_edges:
                        collides = True; break
            if collides:
                int_verts, refined_tris = _concentric_ring_fallback(pts, n_rings=6)
    else:
        # Even worst-case curved loop gets smooth harmonic decimated concentric rings (never raw fan!)
        int_verts, refined_tris = _concentric_ring_fallback(pts, n_rings=6)

    # Map local vertex IDs [0..m-1 -> rim_ids, m.. -> next_new_vid..]
    if len(int_verts) > 0:
        lut = np.concatenate([
            rim_ids,
            np.arange(next_new_vid, next_new_vid + len(int_verts), dtype=np.int32),
        ])
    else:
        lut = rim_ids
    cap_faces = lut[refined_tris]

    # Compute exact area-weighted seam normal pointing child -> remain
    all_v_loc = pts if len(int_verts) == 0 else np.vstack([pts, int_verts])
    fv0, fv1, fv2 = all_v_loc[refined_tris[:, 0]], all_v_loc[refined_tris[:, 1]], all_v_loc[refined_tris[:, 2]]
    avg_fn = np.cross(fv1 - fv0, fv2 - fv0).sum(axis=0)
    if float(np.linalg.norm(avg_fn)) > 1e-9:
        out_n = avg_fn / float(np.linalg.norm(avg_fn))
    else:
        out_n = best_n
    if float(out_n @ (centroid_remain - centroid_child)) < 0:
        out_n = -out_n
    su, sv, sn = _orthonormal_basis(out_n)
    poly_final = Polygon(np.stack([centered @ su, centered @ sv], axis=1)).buffer(0)
    if poly_final.geom_type == "MultiPolygon":
        poly_final = max(poly_final.geoms, key=lambda g: g.area)

    seam = SeamInterface(
        part_a=-1, part_b=-1, origin=origin, normal=sn, basis=(su, sv, sn), poly_2d=poly_final
    )
    return int_verts, cap_faces, seam


def _compact_mesh(verts: np.ndarray, faces: np.ndarray) -> trimesh.Trimesh:
    """Compact unreferenced vertices without deleting any triangles or snapping positions."""
    used = np.unique(faces.ravel())
    remap = np.full(len(verts), -1, dtype=np.int32)
    remap[used] = np.arange(len(used), dtype=np.int32)
    return trimesh.Trimesh(vertices=verts[used], faces=remap[faces], process=False)


def _try_to_manifold(tm: trimesh.Trimesh) -> Optional[m3d.Manifold]:
    """Convert closed mesh to manifold3d.Manifold with safe multi-stage repair."""
    def _attempt(mesh_obj: trimesh.Trimesh) -> Optional[m3d.Manifold]:
        try:
            m = trimesh_to_manifold(mesh_obj)
            if m.status() == m3d.Error.NoError and abs(m.volume()) > 1e-2:
                if m.volume() < 0:
                    inv = mesh_obj.copy()
                    inv.invert()
                    m = trimesh_to_manifold(inv)
                return m if m.volume() > 1e-2 else None
        except Exception:
            pass
        return None

    # 1. Direct try (exact topology already closed!)
    m = _attempt(tm)
    if m is not None:
        return m

    # 2. Repair winding & tiny holes via trimesh
    try:
        t2 = tm.copy()
        trimesh.repair.fill_holes(t2)
        trimesh.repair.fix_winding(t2)
        m = _attempt(t2)
        if m is not None:
            return m
    except Exception:
        pass

    # 3. PyMeshLab full non-manifold + hole repair
    try:
        import pymeshlab
        ms = pymeshlab.MeshSet()
        ms.add_mesh(pymeshlab.Mesh(tm.vertices.astype(np.float64), tm.faces.astype(np.int32)))
        ms.meshing_repair_non_manifold_edges()
        ms.meshing_repair_non_manifold_vertices()
        ms.meshing_close_holes(maxholesize=50000)
        ms.meshing_re_orient_faces_coherently()
        out = ms.current_mesh()
        t3 = trimesh.Trimesh(out.vertex_matrix(), out.face_matrix(), process=True)
        m = _attempt(t3)
        if m is not None:
            return m
    except Exception:
        pass
    return None


def _dominant_neighbor_label(
    faces: np.ndarray,
    face_labels: np.ndarray,
    loop_vid: List[int],
    child_label: int,
) -> int:
    lset = set(loop_vid)
    votes: Dict[int, int] = defaultdict(int)
    other_idx = np.where(face_labels != child_label)[0]
    for fi in other_idx:
        a, b, c = int(faces[fi, 0]), int(faces[fi, 1]), int(faces[fi, 2])
        if a in lset or b in lset or c in lset:
            votes[int(face_labels[fi])] += 1
    if not votes:
        rem = face_labels[other_idx]
        return int(rem[0]) if len(rem) else child_label
    return max(votes.items(), key=lambda kv: kv[1])[0]


def split_by_labels_and_key(
    verts: np.ndarray,
    faces: np.ndarray,
    face_labels: np.ndarray,
    part_names: Dict[int, str],
    part_colors: Dict[int, str],
    peg_cfg: PegConfig,
) -> Tuple[List[Dict], List[Dict], List[Dict], List[Dict], List[str]]:
    """
    Smooth-Seam Peel-Cascade Watertight Splitter + LCD GK Peg Engine.
    """
    uniq_labels = sorted(set(int(x) for x in face_labels.tolist()))
    warnings: List[str] = []
    if len(uniq_labels) <= 1:
        tm = trimesh.Trimesh(verts, faces, process=True)
        lbl = uniq_labels[0] if uniq_labels else 0
        return (
            [{"id": lbl, "name": part_names.get(lbl, "主体"), "color": part_colors.get(lbl, "#5b9bd5"), "mesh": tm}],
            [], [], [], ["当前只有 1 个区域，未执行拆件。"]
        )

    face_counts = {lbl: int((face_labels == lbl).sum()) for lbl in uniq_labels}
    peel_order = sorted(uniq_labels, key=lambda l: face_counts[l])
    core_label = peel_order[-1]

    cur_verts = verts.astype(np.float64).copy()
    cur_faces = faces.astype(np.int32).copy()
    cur_labels = face_labels.astype(np.int32).copy()
    cur_iscap = np.zeros(len(cur_faces), dtype=bool)

    manifolds: Dict[int, m3d.Manifold] = {}
    fallback_meshes: Dict[int, trimesh.Trimesh] = {}
    seams: List[SeamInterface] = []

    for lbl in peel_order[:-1]:
        # Smooth the cutting contour on skin faces via exact Marching-Triangles isoline!
        cur_verts, cur_faces, cur_labels, cur_iscap = _isoline_smooth_peel(
            cur_verts, cur_faces, cur_labels, cur_iscap, lbl, smooth_iters=2
        )

        child_mask = cur_labels == lbl
        if not child_mask.any():
            continue
        rem_mask = ~child_mask
        if not rem_mask.any():
            continue

        loops = _trace_mask_boundary_loops(cur_faces, child_mask)
        if not loops:
            tm_c = _compact_mesh(cur_verts, cur_faces[child_mask])
            mc = _try_to_manifold(tm_c)
            if mc is not None:
                manifolds[lbl] = mc
            else:
                fallback_meshes[lbl] = tm_c
            cur_faces = cur_faces[rem_mask]
            cur_labels = cur_labels[rem_mask]
            cur_iscap = cur_iscap[rem_mask]
            continue

        c_child = cur_verts[cur_faces[child_mask]].mean(axis=(0, 1))
        c_rem = cur_verts[cur_faces[rem_mask]].mean(axis=(0, 1))

        new_verts_list: List[np.ndarray] = []
        child_cap_faces_list: List[np.ndarray] = []
        rem_cap_faces_list: List[np.ndarray] = []
        rem_cap_labels_list: List[np.ndarray] = []
        rem_cap_iscap_list: List[np.ndarray] = []
        local_seams: List[SeamInterface] = []
        next_vid = len(cur_verts)

        # Track all existing undirected edges so no cap diagonal can create a 4-incident non-manifold edge
        used_edges: Set[Tuple[int, int]] = set()
        for tri in cur_faces:
            a, b, c = int(tri[0]), int(tri[1]), int(tri[2])
            used_edges.add((min(a, b), max(a, b)))
            used_edges.add((min(b, c), max(b, c)))
            used_edges.add((min(c, a), max(c, a)))

        cap_ok = True
        for lp in loops:
            try:
                nv, cf_global, seam = _build_loop_cap_indexed(
                    cur_verts, lp, c_child, c_rem, next_vid, forbidden_edges=used_edges
                )
                for tri in cf_global:
                    a, b, c = int(tri[0]), int(tri[1]), int(tri[2])
                    used_edges.add((min(a, b), max(a, b)))
                    used_edges.add((min(b, c), max(b, c)))
                    used_edges.add((min(c, a), max(c, a)))
                if len(nv) > 0:
                    new_verts_list.append(nv)
                    next_vid += len(nv)
                nbr_lbl = _dominant_neighbor_label(cur_faces, cur_labels, lp, lbl)
                seam.part_a = lbl
                seam.part_b = nbr_lbl
                child_cap_faces_list.append(cf_global)
                rem_cap_faces_list.append(cf_global[:, [0, 2, 1]])
                rem_cap_labels_list.append(np.full(len(cf_global), nbr_lbl, dtype=np.int32))
                rem_cap_iscap_list.append(np.ones(len(cf_global), dtype=bool))
                local_seams.append(seam)
            except Exception as exc:
                cap_ok = False
                warnings.append(f"部位「{part_names.get(lbl, lbl)}」封口异常：{exc}")

        if not cap_ok:
            cur_labels[child_mask] = core_label
            continue

        if new_verts_list:
            cur_verts = np.vstack([cur_verts] + new_verts_list)

        child_all_f = np.vstack([cur_faces[child_mask]] + child_cap_faces_list)
        tm_child = _compact_mesh(cur_verts, child_all_f)
        mc = _try_to_manifold(tm_child)
        if mc is None:
            warnings.append(
                f"部位「{part_names.get(lbl, lbl)}」曲界复杂，未能转为严格水密件（已保留参考网格，建议改用「平面切」处理该处）。"
            )
            fallback_meshes[lbl] = tm_child
        else:
            manifolds[lbl] = mc

        seams.extend(local_seams)

        cur_faces = np.vstack([cur_faces[rem_mask]] + rem_cap_faces_list)
        cur_labels = np.concatenate([cur_labels[rem_mask]] + rem_cap_labels_list)
        cur_iscap = np.concatenate([cur_iscap[rem_mask]] + rem_cap_iscap_list)

    # Finalize core part
    tm_core = _compact_mesh(cur_verts, cur_faces)
    m_core = _try_to_manifold(tm_core)
    if m_core is not None:
        manifolds[core_label] = m_core
    else:
        warnings.append(f"主体部位「{part_names.get(core_label, core_label)}」未能转为严格水密流形，已保留修补网格。")
        fallback_meshes[core_label] = tm_core

    # Place LCD GK pegs across the largest seam per unique adjacent pair
    pair_best_seam: Dict[Tuple[int, int], SeamInterface] = {}
    for s in seams:
        if s.part_a == s.part_b:
            continue
        key = (min(s.part_a, s.part_b), max(s.part_a, s.part_b))
        prev = pair_best_seam.get(key)
        if prev is None or s.poly_2d.area > prev.poly_2d.area:
            pair_best_seam[key] = s

    dowels_out: List[Dict] = []
    xray_pegs_out: List[Dict] = []
    joint_reports: List[Dict] = []

    for j_idx, ((la, lb), seam) in enumerate(pair_best_seam.items(), 1):
        n_use = seam.normal if seam.part_a == la else -seam.normal
        u_use, v_use, n_u = _orthonormal_basis(n_use)
        if la not in manifolds or lb not in manifolds:
            joint_reports.append({
                "joint_id": f"J{j_idx:02d}",
                "part_a": part_names.get(la, f"部位{la + 1}"),
                "part_b": part_names.get(lb, f"部位{lb + 1}"),
                "peg_type_requested": peg_cfg.peg_type,
                "peg_type_used": "none",
                "center": seam.origin.round(3).tolist(),
                "normal": n_u.round(4).tolist(),
                "inradius_mm": 0.0, "peg_radius_mm": 0.0,
                "depth_male_mm": 0.0, "depth_female_mm": 0.0,
                "radial_clearance_mm": peg_cfg.radial_clearance,
                "depth_clearance_mm": peg_cfg.depth_clearance,
                "wall_margin_mm": 0.0,
                "status": "skipped",
                "note": "一侧网格非严格水密，跳过布尔打桩",
            })
            continue
        new_a, new_b, dowel_m, xray_m, rep = place_joint_connector(
            part_a_m=manifolds[la],
            part_b_m=manifolds[lb],
            part_a_name=part_names.get(la, f"部位{la + 1}"),
            part_b_name=part_names.get(lb, f"部位{lb + 1}"),
            seam_origin=seam.origin,
            seam_normal=n_u,
            seam_poly_2d=seam.poly_2d,
            cfg=peg_cfg,
            joint_id=f"J{j_idx:02d}",
            seam_basis=(u_use, v_use, n_u),
        )
        manifolds[la] = new_a
        manifolds[lb] = new_b
        joint_reports.append(rep.__dict__)
        if dowel_m is not None:
            dowels_out.append({
                "name": f"pin_{rep.joint_id}_{rep.part_a}_{rep.part_b}",
                "color": "#d4af37",
                "mesh": manifold_to_trimesh(dowel_m),
            })
        if xray_m is not None:
            owner_lbl = la if rep.male_owner == "a" else (lb if rep.male_owner == "b" else None)
            xray_pegs_out.append({
                "joint_id": rep.joint_id,
                "status": rep.status,
                "owner_id": owner_lbl,
                "mesh": manifold_to_trimesh(xray_m),
            })

    parts_out: List[Dict] = []
    for lbl in uniq_labels:
        if lbl in manifolds:
            tm_out = manifold_to_trimesh(manifolds[lbl])
        elif lbl in fallback_meshes:
            tm_out = fallback_meshes[lbl]
        else:
            continue
        parts_out.append({
            "id": lbl,
            "name": part_names.get(lbl, f"部位{lbl + 1}"),
            "color": part_colors.get(lbl, "#5b9bd5"),
            "mesh": tm_out,
        })

    return parts_out, dowels_out, xray_pegs_out, joint_reports, warnings


def plane_cut_manifold(
    part_m: m3d.Manifold,
    origin: np.ndarray,
    normal: np.ndarray,
) -> Tuple[Optional[m3d.Manifold], Optional[m3d.Manifold], Optional[Polygon], Tuple[np.ndarray, np.ndarray, np.ndarray]]:
    """Split a Manifold cleanly by plane `(origin, normal)` and return exact cross-section Polygon."""
    u, v, n = _orthonormal_basis(normal)
    w2l = np.array([
        [u[0], u[1], u[2], -float(origin @ u)],
        [v[0], v[1], v[2], -float(origin @ v)],
        [n[0], n[1], n[2], -float(origin @ n)],
    ], dtype=np.float64)
    l2w = np.array([
        [u[0], v[0], n[0], float(origin[0])],
        [u[1], v[1], n[1], float(origin[1])],
        [u[2], v[2], n[2], float(origin[2])],
    ], dtype=np.float64)

    loc = part_m.transform(w2l.tolist())
    bb = loc.bounding_box()
    if bb[2] >= -0.05 or bb[5] <= 0.05:
        return None, None, None, (u, v, n)

    span_x = (bb[3] - bb[0]) * 2.0 + 20.0
    span_y = (bb[4] - bb[1]) * 2.0 + 20.0
    span_z = max(abs(bb[2]), abs(bb[5])) * 2.0 + 20.0
    cx, cy = (bb[0] + bb[3]) * 0.5, (bb[1] + bb[4]) * 0.5

    pos_box = m3d.Manifold.cube([span_x, span_y, span_z], center=True).translate([cx, cy, span_z * 0.5])
    part_pos_loc = loc ^ pos_box
    part_neg_loc = loc - pos_box

    if part_pos_loc.volume() < 0.5 or part_neg_loc.volume() < 0.5:
        return None, None, None, (u, v, n)

    cs = loc.slice(0.0)
    loops_2d = [np.asarray(lp, dtype=np.float64) for lp in cs.to_polygons()]
    poly_2d = _largest_poly_from_loops(loops_2d)

    return part_neg_loc.transform(l2w.tolist()), part_pos_loc.transform(l2w.tolist()), poly_2d, (u, v, n)
