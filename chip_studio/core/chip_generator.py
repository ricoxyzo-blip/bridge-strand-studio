"""
Parametric MakerChip / Poker Chip 3D Geometry Engine.
Pure NumPy + Shapely (zero trimesh/scipy runtime dependencies — Pyodide WASM ready).

Coordinate convention:
- Right-handed Z-up, units = mm, bottom strictly at Z = 0.
- Center of the chip disc at XY = (0, 0).
- Three Z zones aligned to layer_height (default 0.2mm):
    Bottom face inlay: [0.0, z_bot]         (default 0.0 -> 0.8mm)
    Solid core band:   [z_bot, z_top]       (default 0.8 -> 2.2mm, single color = no mid swaps)
    Top face inlay:    [z_top, T]           (default 2.2 -> 3.0mm)
- All colors on each face are boolean-mutually-exclusive (zero overlapping volumes).
- On export, geometry is grouped by physical filament slot (slot_0, slot_1, ...) so slicers
  import clean per-color objects instead of dozens of tiny shards.
"""
from __future__ import annotations
import math
from typing import Dict, Any, List, Tuple, Optional

import numpy as np
import shapely
from shapely import affinity
from shapely.geometry import (
    Polygon,
    MultiPolygon,
    Point,
    LineString,
    box,
)
from shapely.ops import unary_union, triangulate
from shapely.validation import make_valid

from core.mesh_utils import snap_to_layer, estimate_print_metrics
from core.chip_presets import DEFAULT_PALETTE, default_chip_spec


_GEOS_GRID = 0.005  # 0.005 mm (5um) snap-rounding (OverlayNG) kills grazing slivers & Pyodide TopologyException


def _clean_ring_pts(pts, tol: float = 1e-3) -> List[Tuple[float, float]]:
    """Snap coordinates to tol, strip consecutive duplicates and zero-area A->B->A spikes."""
    if not pts:
        return []
    inv = 1.0 / tol
    snapped: List[Tuple[float, float]] = []
    for p in pts:
        x = round(float(p[0]) * inv) / inv
        y = round(float(p[1]) * inv) / inv
        if not snapped or (x != snapped[-1][0] or y != snapped[-1][1]):
            snapped.append((x, y))
    if len(snapped) >= 2 and snapped[0] == snapped[-1]:
        snapped.pop()
    # Iteratively drop exact A->B->A hairpin backtrack vertices
    changed = True
    while changed and len(snapped) >= 3:
        changed = False
        out: List[Tuple[float, float]] = []
        n = len(snapped)
        for i in range(n):
            prev_p = snapped[(i - 1) % n]
            next_p = snapped[(i + 1) % n]
            if prev_p == next_p:
                changed = True
                continue
            out.append(snapped[i])
        snapped = out
    return snapped


def _repair_input(geom):
    if geom is None or geom.is_empty:
        return None
    try:
        if not geom.is_valid:
            try:
                geom = make_valid(geom)
            except Exception:
                geom = geom.buffer(0)
    except Exception:
        try:
            geom = geom.buffer(0)
        except Exception:
            return None
    return None if (geom is None or geom.is_empty) else geom


def _safe_union(geoms) -> Optional[Polygon | MultiPolygon]:
    items = [g for g in geoms if g is not None and not g.is_empty]
    if not items:
        return None
    if len(items) == 1:
        return items[0]
    try:
        res = shapely.union_all(items, grid_size=_GEOS_GRID)
    except Exception:
        repaired = [rg for g in items if (rg := _repair_input(g)) is not None]
        if not repaired:
            return None
        try:
            res = shapely.union_all(repaired, grid_size=_GEOS_GRID)
        except Exception:
            try:
                res = shapely.union_all(repaired, grid_size=0.01)
            except Exception:
                try:
                    res = unary_union(repaired)
                except Exception:
                    return repaired[0]
    return None if (res is None or res.is_empty) else res


def _safe_diff(a, b):
    if a is None or a.is_empty:
        return None
    if b is None or b.is_empty:
        return a
    try:
        return shapely.difference(a, b, grid_size=_GEOS_GRID)
    except Exception:
        ra, rb = _repair_input(a), _repair_input(b)
        if ra is None:
            return None
        if rb is None:
            return ra
        for gs in (_GEOS_GRID, 0.01, None):
            try:
                return shapely.difference(ra, rb, grid_size=gs) if gs else ra.difference(rb)
            except Exception:
                continue
        return ra


def _safe_inter(a, b):
    if a is None or a.is_empty or b is None or b.is_empty:
        return None
    try:
        return shapely.intersection(a, b, grid_size=_GEOS_GRID)
    except Exception:
        ra, rb = _repair_input(a), _repair_input(b)
        if ra is None or rb is None:
            return None
        for gs in (_GEOS_GRID, 0.01, None):
            try:
                return shapely.intersection(ra, rb, grid_size=gs) if gs else ra.intersection(rb)
            except Exception:
                continue
        return None


def _safe_intersects(a, b) -> bool:
    if a is None or a.is_empty or b is None or b.is_empty:
        return False
    try:
        return bool(a.intersects(b))
    except Exception:
        ra, rb = _repair_input(a), _repair_input(b)
        if ra is None or rb is None:
            return False
        try:
            return bool(ra.intersects(rb))
        except Exception:
            return False


def _safe_poly(geom) -> Optional[Polygon | MultiPolygon]:
    """Repair geometry into clean polygonal form (dropping lines/points) cleanly for CPython + Pyodide."""
    if geom is None or geom.is_empty:
        return None
    try:
        valid = geom.is_valid
    except Exception:
        valid = False
    if not valid:
        try:
            geom = make_valid(geom)
        except Exception:
            try:
                geom = geom.buffer(0)
            except Exception:
                return None
    polys: List[Polygon] = []

    def _collect(g):
        if g is None or g.is_empty:
            return
        gt = g.geom_type
        if gt == "Polygon":
            if g.area > 1e-6:
                polys.append(g)
        elif gt in ("MultiPolygon", "GeometryCollection"):
            for sub in g.geoms:
                _collect(sub)

    _collect(geom)
    if not polys:
        return None
    if len(polys) == 1:
        return polys[0]
    res = _safe_union(polys)
    if res is None or res.is_empty:
        return None
    return res


def _iter_polys(geom) -> List[Polygon]:
    """Yield individual Polygon instances from any polygonal geometry."""
    if geom is None or geom.is_empty:
        return []
    gt = geom.geom_type
    if gt == "Polygon":
        return [geom] if geom.area > 1e-6 else []
    if gt in ("MultiPolygon", "GeometryCollection"):
        out: List[Polygon] = []
        for g in geom.geoms:
            out.extend(_iter_polys(g))
        return out
    return []


class _EarNode:
    __slots__ = ("i", "x", "y", "prev", "next")

    def __init__(self, i: int, x: float, y: float):
        self.i = i
        self.x = x
        self.y = y
        self.prev = None
        self.next = None


def _ec_area(p: _EarNode, q: _EarNode, r: _EarNode) -> float:
    return (q.y - p.y) * (r.x - q.x) - (q.x - p.x) * (r.y - q.y)


def _ec_eq(p1: _EarNode, p2: _EarNode) -> bool:
    return p1.x == p2.x and p1.y == p2.y


def _ec_pt_in_tri(ax: float, ay: float, bx: float, by: float, cx: float, cy: float, px: float, py: float) -> bool:
    return (
        (cx - px) * (ay - py) >= (ax - px) * (cy - py)
        and (ax - px) * (by - py) >= (bx - px) * (ay - py)
        and (bx - px) * (cy - py) >= (cx - px) * (by - py)
    )


def _ec_pt_in_tri_except_first(ax: float, ay: float, bx: float, by: float, cx: float, cy: float, px: float, py: float) -> bool:
    return (not (ax == px and ay == py)) and _ec_pt_in_tri(ax, ay, bx, by, cx, cy, px, py)


def _ec_remove_node(p: _EarNode) -> None:
    p.next.prev = p.prev
    p.prev.next = p.next


def _ec_insert_node(i: int, x: float, y: float, last: Optional[_EarNode]) -> _EarNode:
    p = _EarNode(i, x, y)
    if last is None:
        p.prev = p
        p.next = p
    else:
        p.next = last.next
        p.prev = last
        last.next.prev = p
        last.next = p
    return p


def _ec_linked_list(coords: List[Tuple[float, float]], start_idx: int, want_ccw: bool) -> Optional[_EarNode]:
    n = len(coords)
    if n < 3:
        return None
    s = 0.0
    j = n - 1
    for i in range(n):
        s += (coords[i][0] - coords[j][0]) * (coords[i][1] + coords[j][1])
        j = i
    last = None
    if want_ccw == (s < 0.0):
        for k in range(n):
            last = _ec_insert_node(start_idx + k, coords[k][0], coords[k][1], last)
    else:
        for k in range(n - 1, -1, -1):
            last = _ec_insert_node(start_idx + k, coords[k][0], coords[k][1], last)
    if last is not None and _ec_eq(last, last.next):
        _ec_remove_node(last)
        last = last.next
    return last


def _ec_filter_points(start: Optional[_EarNode], end: Optional[_EarNode] = None) -> Optional[_EarNode]:
    if start is None:
        return None
    if end is None:
        end = start
    p = start
    while True:
        again = False
        if _ec_eq(p, p.next) or _ec_area(p.prev, p, p.next) == 0.0:
            _ec_remove_node(p)
            p = end = p.prev
            if p is p.next:
                break
            again = True
        else:
            p = p.next
        if not again and p is end:
            break
    return end


def _ec_sign(v: float) -> int:
    return 1 if v > 0.0 else (-1 if v < 0.0 else 0)


def _ec_on_segment(p: _EarNode, q: _EarNode, r: _EarNode) -> bool:
    return (
        min(p.x, r.x) <= q.x <= max(p.x, r.x)
        and min(p.y, r.y) <= q.y <= max(p.y, r.y)
    )


def _ec_intersects(p1: _EarNode, q1: _EarNode, p2: _EarNode, q2: _EarNode) -> bool:
    o1 = _ec_sign(_ec_area(p1, q1, p2))
    o2 = _ec_sign(_ec_area(p1, q1, q2))
    o3 = _ec_sign(_ec_area(p2, q2, p1))
    o4 = _ec_sign(_ec_area(p2, q2, q1))
    if o1 != o2 and o3 != o4:
        return True
    if o1 == 0 and _ec_on_segment(p1, p2, q1):
        return True
    if o2 == 0 and _ec_on_segment(p1, q2, q1):
        return True
    if o3 == 0 and _ec_on_segment(p2, p1, q2):
        return True
    if o4 == 0 and _ec_on_segment(p2, q1, q2):
        return True
    return False


def _ec_intersects_polygon(a: _EarNode, b: _EarNode) -> bool:
    p = a
    while True:
        if (
            p.i != a.i and p.next.i != a.i and p.i != b.i and p.next.i != b.i
            and _ec_intersects(p, p.next, a, b)
        ):
            return True
        p = p.next
        if p is a:
            break
    return False


def _ec_locally_inside(a: _EarNode, b: _EarNode) -> bool:
    if _ec_area(a.prev, a, a.next) < 0.0:
        return _ec_area(a, b, a.next) >= 0.0 and _ec_area(a, a.prev, b) >= 0.0
    return _ec_area(a, b, a.prev) < 0.0 or _ec_area(a, a.next, b) < 0.0


def _ec_middle_inside(a: _EarNode, b: _EarNode) -> bool:
    p = a
    inside = False
    px = (a.x + b.x) * 0.5
    py = (a.y + b.y) * 0.5
    while True:
        if ((p.y > py) != (p.next.y > py)) and p.next.y != p.y and (
            px < (p.next.x - p.x) * (py - p.y) / (p.next.y - p.y) + p.x
        ):
            inside = not inside
        p = p.next
        if p is a:
            break
    return inside


def _ec_is_valid_diagonal(a: _EarNode, b: _EarNode) -> bool:
    return (
        a.next.i != b.i and a.prev.i != b.i and (not _ec_intersects_polygon(a, b))
        and (
            (
                _ec_locally_inside(a, b) and _ec_locally_inside(b, a) and _ec_middle_inside(a, b)
                and (_ec_area(a.prev, a, b.prev) != 0.0 or _ec_area(a, b.prev, b) != 0.0)
            )
            or (_ec_eq(a, b) and _ec_area(a.prev, a, a.next) > 0.0 and _ec_area(b.prev, b, b.next) > 0.0)
        )
    )


def _ec_split_polygon(a: _EarNode, b: _EarNode) -> _EarNode:
    a2 = _EarNode(a.i, a.x, a.y)
    b2 = _EarNode(b.i, b.x, b.y)
    an = a.next
    bp = b.prev
    a.next = b
    b.prev = a
    a2.next = an
    an.prev = a2
    b2.next = a2
    a2.prev = b2
    bp.next = b2
    b2.prev = bp
    return b2


def _ec_sector_contains_sector(m: _EarNode, p: _EarNode) -> bool:
    return _ec_area(m.prev, m, p.prev) < 0.0 and _ec_area(p.next, m, m.next) < 0.0


def _ec_find_hole_bridge(hole: _EarNode, outer_node: _EarNode) -> Optional[_EarNode]:
    p = outer_node
    hx = hole.x
    hy = hole.y
    qx = -math.inf
    m = None
    if _ec_eq(hole, p):
        return p
    while True:
        if _ec_eq(hole, p):
            return p
        if hy <= p.y and hy >= p.next.y and p.next.y != p.y:
            x = p.x + (hy - p.y) * (p.next.x - p.x) / (p.next.y - p.y)
            if x <= hx and x > qx:
                qx = x
                m = p if p.x < p.next.x else p.next
                if x == hx:
                    return m
        p = p.next
        if p is outer_node:
            break
    if m is None:
        return None
    stop = m
    mx = m.x
    my = m.y
    tan_min = math.inf
    p = m
    while True:
        if (
            hx >= p.x >= mx and hx != p.x
            and _ec_pt_in_tri(hx if hy < my else qx, hy, mx, my, qx if hy < my else hx, hy, p.x, p.y)
        ):
            tan = abs(hy - p.y) / (hx - p.x)
            if _ec_locally_inside(p, hole) and (
                tan < tan_min
                or (tan == tan_min and (p.x > m.x or (p.x == m.x and _ec_sector_contains_sector(m, p))))
            ):
                m = p
                tan_min = tan
        p = p.next
        if p is stop:
            break
    return m


def _ec_eliminate_hole(hole: _EarNode, outer_node: _EarNode) -> _EarNode:
    bridge = _ec_find_hole_bridge(hole, outer_node)
    if bridge is None:
        return outer_node
    bridge_rev = _ec_split_polygon(bridge, hole)
    _ec_filter_points(bridge_rev, bridge_rev.next)
    res = _ec_filter_points(bridge, bridge.next)
    return res if res is not None else outer_node


def _ec_is_ear(ear: _EarNode) -> bool:
    a = ear.prev
    b = ear
    c = ear.next
    if _ec_area(a, b, c) >= 0.0:
        return False
    ax, bx, cx = a.x, b.x, c.x
    ay, by, cy = a.y, b.y, c.y
    x0 = min(ax, bx, cx)
    y0 = min(ay, by, cy)
    x1 = max(ax, bx, cx)
    y1 = max(ay, by, cy)
    p = c.next
    while p is not a:
        if (
            x0 <= p.x <= x1 and y0 <= p.y <= y1
            and _ec_pt_in_tri_except_first(ax, ay, bx, by, cx, cy, p.x, p.y)
            and _ec_area(p.prev, p, p.next) >= 0.0
        ):
            return False
        p = p.next
    return True


def _ec_cure_local(start: _EarNode, triangles: List[Tuple[int, int, int]]) -> Optional[_EarNode]:
    p = start
    while True:
        a = p.prev
        b = p.next.next
        if (
            (not _ec_eq(a, b))
            and _ec_intersects(a, p, p.next, b)
            and _ec_locally_inside(a, b)
            and _ec_locally_inside(b, a)
        ):
            triangles.append((a.i, p.i, b.i))
            _ec_remove_node(p)
            _ec_remove_node(p.next)
            p = start = b
        p = p.next
        if p is start:
            break
    return _ec_filter_points(p)


def _ec_split_earcut(start: _EarNode, triangles: List[Tuple[int, int, int]]) -> None:
    a = start
    while True:
        b = a.next.next
        while b is not a.prev:
            if a.i != b.i and _ec_is_valid_diagonal(a, b):
                c = _ec_split_polygon(a, b)
                a = _ec_filter_points(a, a.next)
                c = _ec_filter_points(c, c.next)
                _ec_earcut_linked(a, triangles, 0)
                _ec_earcut_linked(c, triangles, 0)
                return
            b = b.next
        a = a.next
        if a is start:
            break


def _ec_earcut_linked(ear: Optional[_EarNode], triangles: List[Tuple[int, int, int]], pass_num: int = 0) -> None:
    if ear is None:
        return
    stop = ear
    while ear.prev is not ear.next:
        prev = ear.prev
        nxt = ear.next
        if _ec_is_ear(ear):
            triangles.append((prev.i, ear.i, nxt.i))
            _ec_remove_node(ear)
            ear = nxt.next
            stop = nxt.next
            continue
        ear = nxt
        if ear is stop:
            if pass_num == 0:
                _ec_earcut_linked(_ec_filter_points(ear), triangles, 1)
            elif pass_num == 1:
                ear = _ec_cure_local(_ec_filter_points(ear), triangles)
                _ec_earcut_linked(ear, triangles, 2)
            elif pass_num == 2:
                _ec_split_earcut(ear, triangles)
            break


def _earcut_polygon(poly: Polygon) -> Tuple[np.ndarray, np.ndarray]:
    """
    Exact boundary-respecting 2D triangulation (Mapbox Earcut algorithm with hole bridging).
    Guarantees zero stray triangles crossing concave boundaries or holes in Pyodide (Shapely 2.0.7)
    where shapely.constrained_delaunay_triangles is unavailable.
    """
    def _clean(coords) -> List[Tuple[float, float]]:
        pts = [(float(c[0]), float(c[1])) for c in list(coords)[:-1]]
        out: List[Tuple[float, float]] = []
        for p in pts:
            if not out or (p[0] != out[-1][0] or p[1] != out[-1][1]):
                out.append(p)
        if len(out) >= 2 and out[0] == out[-1]:
            out.pop()
        return out

    ext = _clean(poly.exterior.coords)
    if len(ext) < 3:
        return np.zeros((0, 2), dtype=np.float64), np.zeros((0, 3), dtype=np.int32)
    all_pts = list(ext)
    outer_node = _ec_linked_list(ext, 0, want_ccw=True)
    if outer_node is None or outer_node.next is outer_node.prev:
        return np.zeros((0, 2), dtype=np.float64), np.zeros((0, 3), dtype=np.int32)

    # Record exact directed boundary edges (outer CCW, holes CW) to resolve any T-junctions
    boundary_edges = set()
    p0_n = outer_node
    while True:
        boundary_edges.add((p0_n.i, p0_n.next.i))
        p0_n = p0_n.next
        if p0_n is outer_node:
            break

    hole_queue: List[_EarNode] = []
    for h in poly.interiors:
        hc = _clean(h.coords)
        if len(hc) < 3:
            continue
        start_i = len(all_pts)
        all_pts.extend(hc)
        hnode = _ec_linked_list(hc, start_i, want_ccw=False)
        if hnode is None or hnode is hnode.next:
            continue
        p = hnode
        leftmost = p
        while True:
            boundary_edges.add((p.i, p.next.i))
            if p.x < leftmost.x or (p.x == leftmost.x and p.y < leftmost.y):
                leftmost = p
            p = p.next
            if p is hnode:
                break
        hole_queue.append(leftmost)

    if hole_queue:
        hole_queue.sort(key=lambda n: (n.x, n.y))
        for hn in hole_queue:
            outer_node = _ec_eliminate_hole(hn, outer_node)

    tris: List[Tuple[int, int, int]] = []
    _ec_earcut_linked(outer_node, tris, 0)
    if not tris:
        return np.zeros((0, 2), dtype=np.float64), np.zeros((0, 3), dtype=np.int32)

    pts_arr = np.asarray(all_pts, dtype=np.float64)
    # Resolve any T-junctions (collinear boundary vertices or collinear hole-bridge edges)
    # so every interior edge has an exact reverse pair and every boundary edge matches 1-to-1.
    for _ in range(16):
        dir_edges = set()
        for a, b, c in tris:
            dir_edges.add((a, b))
            dir_edges.add((b, c))
            dir_edges.add((c, a))
        unmatched = [e for e in dir_edges if (e not in boundary_edges) and ((e[1], e[0]) not in dir_edges)]
        if not unmatched:
            break
        unmatched_set = set(unmatched)
        did_split = False
        new_tris: List[Tuple[int, int, int]] = []
        for a, b, c in tris:
            hit = -1
            split_v = -1
            for ei, (u, v) in enumerate(((a, b), (b, c), (c, a))):
                if (u, v) not in unmatched_set:
                    continue
                ux, uy = all_pts[u]
                vx, vy = all_pts[v]
                dx, dy = vx - ux, vy - uy
                seg_len2 = dx * dx + dy * dy
                if seg_len2 <= 1e-12:
                    continue
                tol_cross = 1e-7 * math.sqrt(seg_len2)
                xmin, xmax = (ux, vx) if ux < vx else (vx, ux)
                ymin, ymax = (uy, vy) if uy < vy else (vy, uy)
                best_t = 2.0
                for wi, (wx, wy) in enumerate(all_pts):
                    if wi == u or wi == v:
                        continue
                    if xmin - 1e-7 <= wx <= xmax + 1e-7 and ymin - 1e-7 <= wy <= ymax + 1e-7:
                        if abs(dx * (wy - uy) - dy * (wx - ux)) <= tol_cross:
                            if (wx - ux) * (wx - vx) + (wy - uy) * (wy - vy) < -1e-10:
                                t_param = ((wx - ux) * dx + (wy - uy) * dy) / seg_len2
                                if 1e-9 < t_param < best_t:
                                    best_t = t_param
                                    split_v = wi
                if split_v >= 0:
                    hit = ei
                    break
            if hit == 0:
                new_tris.append((a, split_v, c))
                new_tris.append((split_v, b, c))
                did_split = True
            elif hit == 1:
                new_tris.append((b, split_v, a))
                new_tris.append((split_v, c, a))
                did_split = True
            elif hit == 2:
                new_tris.append((c, split_v, b))
                new_tris.append((split_v, a, b))
                did_split = True
            else:
                new_tris.append((a, b, c))
        tris = new_tris
        if not did_split:
            break

    tris_arr = np.asarray(tris, dtype=np.int32)
    p0 = pts_arr[tris_arr[:, 0]]
    p1 = pts_arr[tris_arr[:, 1]]
    p2 = pts_arr[tris_arr[:, 2]]
    cross = (p1[:, 0] - p0[:, 0]) * (p2[:, 1] - p0[:, 1]) - (p1[:, 1] - p0[:, 1]) * (p2[:, 0] - p0[:, 0])
    keep = np.abs(cross) > 1e-10
    tris_arr = tris_arr[keep]
    if len(tris_arr) == 0:
        return np.zeros((0, 2), dtype=np.float64), np.zeros((0, 3), dtype=np.int32)
    cross = cross[keep]
    flip = cross < 0.0
    if np.any(flip):
        tris_arr[flip] = tris_arr[flip][:, [0, 2, 1]]
    return pts_arr, tris_arr


def _triangulate_polygon(poly: Polygon) -> Tuple[np.ndarray, np.ndarray]:
    """
    Triangulate a 2D Shapely Polygon (possibly with holes) into CCW 2D triangles.
    Uses Shapely 2.1 constrained_delaunay_triangles when available, with an exact
    boundary-respecting Mapbox Earcut implementation for Pyodide / Shapely 2.0.
    Returns (pts_2d [V, 2], tris [F, 3]).
    """
    if poly is None or poly.is_empty or poly.area <= 1e-6:
        return np.zeros((0, 2), dtype=np.float64), np.zeros((0, 3), dtype=np.int32)

    if not poly.is_valid:
        repaired = _safe_poly(poly)
        if repaired is None:
            return np.zeros((0, 2), dtype=np.float64), np.zeros((0, 3), dtype=np.int32)
        sub_polys = _iter_polys(repaired)
        if len(sub_polys) != 1:
            vs, ts, off = [], [], 0
            for sp in sub_polys:
                v2, t2 = _triangulate_polygon(sp)
                if len(t2) > 0:
                    vs.append(v2)
                    ts.append(t2 + off)
                    off += len(v2)
            if not ts:
                return np.zeros((0, 2), dtype=np.float64), np.zeros((0, 3), dtype=np.int32)
            return np.vstack(vs), np.vstack(ts)
        poly = sub_polys[0]

    tri_polys: List[Polygon] = []
    if hasattr(shapely, "constrained_delaunay_triangles"):
        try:
            cdt = shapely.constrained_delaunay_triangles(poly)
            tri_polys = [g for g in _iter_polys(cdt) if g.area > 1e-8]
        except Exception:
            tri_polys = []

    if not tri_polys:
        try:
            return _earcut_polygon(poly)
        except Exception:
            return np.zeros((0, 2), dtype=np.float64), np.zeros((0, 3), dtype=np.int32)

    vert_map: Dict[Tuple[float, float], int] = {}
    verts: List[Tuple[float, float]] = []
    tris: List[Tuple[int, int, int]] = []

    def _vid(x: float, y: float) -> int:
        key = (round(x, 5), round(y, 5))
        idx = vert_map.get(key)
        if idx is None:
            idx = len(verts)
            vert_map[key] = idx
            verts.append((float(x), float(y)))
        return idx

    for tp in tri_polys:
        coords = list(tp.exterior.coords)
        if len(coords) < 4:
            continue
        x0, y0 = coords[0][0], coords[0][1]
        x1, y1 = coords[1][0], coords[1][1]
        x2, y2 = coords[2][0], coords[2][1]
        cross = (x1 - x0) * (y2 - y0) - (y1 - y0) * (x2 - x0)
        if abs(cross) < 1e-10:
            continue
        i0, i1, i2 = _vid(x0, y0), _vid(x1, y1), _vid(x2, y2)
        if i0 == i1 or i1 == i2 or i0 == i2:
            continue
        if cross > 0:
            tris.append((i0, i1, i2))
        else:
            tris.append((i0, i2, i1))

    if not tris:
        return np.zeros((0, 2), dtype=np.float64), np.zeros((0, 3), dtype=np.int32)
    return np.asarray(verts, dtype=np.float64), np.asarray(tris, dtype=np.int32)


def _extrude_polygon(poly: Polygon, z0: float, z1: float) -> Tuple[np.ndarray, np.ndarray]:
    """
    Build a watertight CCW extruded 3D mesh from a single 2D Polygon (with optional holes)
    spanning [z0, z1].
    """
    if z1 <= z0 + 1e-6 or poly is None or poly.is_empty or poly.area <= 1e-6:
        return np.zeros((0, 3), dtype=np.float64), np.zeros((0, 3), dtype=np.int32)

    pts2, tris2 = _triangulate_polygon(poly)
    if len(tris2) == 0:
        return np.zeros((0, 3), dtype=np.float64), np.zeros((0, 3), dtype=np.int32)

    n_cap = len(pts2)
    v_top_cap = np.column_stack([pts2, np.full(n_cap, z1, dtype=np.float64)])
    v_bot_cap = np.column_stack([pts2, np.full(n_cap, z0, dtype=np.float64)])
    t_top = tris2.copy()
    t_bot = tris2[:, [0, 2, 1]] + n_cap

    # Side walls along exterior (CCW -> outward normal) and each interior hole (CW -> outward normal)
    wall_verts_list: List[np.ndarray] = []
    wall_tris_list: List[np.ndarray] = []
    offset = 2 * n_cap

    def _add_ring_walls(ring_coords, want_ccw: bool):
        nonlocal offset
        coords = [(float(c[0]), float(c[1])) for c in ring_coords[:-1]]
        if len(coords) < 3:
            return
        # Deduplicate consecutive identical points
        cleaned: List[Tuple[float, float]] = []
        for p in coords:
            if not cleaned or (abs(p[0] - cleaned[-1][0]) > 1e-6 or abs(p[1] - cleaned[-1][1]) > 1e-6):
                cleaned.append(p)
        if len(cleaned) >= 2 and abs(cleaned[0][0] - cleaned[-1][0]) <= 1e-6 and abs(cleaned[0][1] - cleaned[-1][1]) <= 1e-6:
            cleaned.pop()
        m = len(cleaned)
        if m < 3:
            return
        # Signed area to enforce orientation
        arr = np.asarray(cleaned, dtype=np.float64)
        xs, ys = arr[:, 0], arr[:, 1]
        area2 = float(np.sum(xs * np.roll(ys, -1) - np.roll(xs, -1) * ys))
        if (area2 > 0) != want_ccw:
            arr = arr[::-1]
        bot_ring = np.column_stack([arr, np.full(m, z0, dtype=np.float64)])
        top_ring = np.column_stack([arr, np.full(m, z1, dtype=np.float64)])
        wall_verts_list.append(np.vstack([bot_ring, top_ring]))
        idx = np.arange(m, dtype=np.int32)
        nxt = (idx + 1) % m
        b0 = offset + idx
        b1 = offset + nxt
        t0 = offset + m + idx
        t1 = offset + m + nxt
        # Outward CCW for ring traveling CCW (exterior) or CW (hole): (b0, b1, t1) & (b0, t1, t0)
        q1 = np.column_stack([b0, b1, t1])
        q2 = np.column_stack([b0, t1, t0])
        wall_tris_list.append(np.vstack([q1, q2]))
        offset += 2 * m

    _add_ring_walls(list(poly.exterior.coords), want_ccw=True)
    for interior in poly.interiors:
        _add_ring_walls(list(interior.coords), want_ccw=False)

    verts = np.vstack([v_top_cap, v_bot_cap] + wall_verts_list)
    tris = np.vstack([t_top, t_bot] + wall_tris_list)
    return verts, tris


def extrude_geom(geom, z0: float, z1: float) -> Tuple[np.ndarray, np.ndarray]:
    """Extrude a Shapely Polygon/MultiPolygon into a combined watertight mesh."""
    polys = _iter_polys(geom)
    if not polys or z1 <= z0 + 1e-6:
        return np.zeros((0, 3), dtype=np.float64), np.zeros((0, 3), dtype=np.int32)
    vs: List[np.ndarray] = []
    ts: List[np.ndarray] = []
    off = 0
    for p in polys:
        v, t = _extrude_polygon(p, z0, z1)
        if len(t) == 0:
            continue
        vs.append(v)
        ts.append(t + off)
        off += len(v)
    if not ts:
        return np.zeros((0, 3), dtype=np.float64), np.zeros((0, 3), dtype=np.int32)
    return np.vstack(vs), np.vstack(ts)


def _merge_meshes(pairs: List[Tuple[np.ndarray, np.ndarray]]) -> Tuple[np.ndarray, np.ndarray]:
    vs: List[np.ndarray] = []
    ts: List[np.ndarray] = []
    off = 0
    for v, t in pairs:
        if v is None or t is None or len(v) == 0 or len(t) == 0:
            continue
        vs.append(v)
        ts.append(t + off)
        off += len(v)
    if not ts:
        return np.zeros((0, 3), dtype=np.float64), np.zeros((0, 3), dtype=np.int32)
    return np.vstack(vs), np.vstack(ts)


def _sector_polygon(r_in: float, r_out: float, a0_deg: float, a1_deg: float, steps: int = 16) -> Polygon:
    """Annular sector between r_in and r_out from a0_deg to a1_deg."""
    a0 = math.radians(a0_deg)
    a1 = math.radians(a1_deg)
    ang = np.linspace(a0, a1, max(3, steps))
    outer = [(r_out * math.cos(a), r_out * math.sin(a)) for a in ang]
    inner = [(r_in * math.cos(a), r_in * math.sin(a)) for a in ang[::-1]]
    return Polygon(outer + inner)


def build_chip_outline(
    radius: float,
    hole_style: str = "inner_hole",
    hole_diameter: float = 3.6,
    seg_res: int = 48,
    outline: str = "circle",
    preview: bool = False,
) -> Tuple[Polygon, Optional[Polygon], Tuple[float, float] | None, float]:
    """
    Build the 2D outer chip silhouette, hole geometry, hole center, and safe inner radius offset.
    Returns (outer_poly, hole_poly, hole_center, extra_top_y).
    """
    c_res = min(seg_res, 28) if preview else seg_res
    if outline == "circle":
        disc = Point(0.0, 0.0).buffer(radius, resolution=c_res)
    else:
        # Frame surrounds the unscaled circular artwork and its inlaid accents.
        radius += 1.8
        corner = radius * .22
        if outline in ("square", "plaque"):
            w = radius * (1.48 if outline == "plaque" else 1)
            disc = box(-w+corner, -radius+corner, w-corner, radius-corner).buffer(corner, resolution=12 if preview else 28)
        elif outline in ("hex", "oct"):
            n = 6 if outline == "hex" else 8
            a = (radius-corner)/math.cos(math.pi/n)
            phase = math.pi/2 + math.pi/n
            disc = Polygon([(a*math.cos(phase+i*math.tau/n), a*math.sin(phase+i*math.tau/n))
                            for i in range(n)]).buffer(corner, resolution=10 if preview else 20)
        elif outline == "bloom":
            n_bloom = 112 if preview else 224
            ang = np.arange(n_bloom) * math.tau/n_bloom
            r = radius * (1.07 + .07*np.cos(8*ang))
            disc = Polygon(np.column_stack([r*np.cos(ang), r*np.sin(ang)]))
            radius *= 1.14
        else:
            raise ValueError("未知筹码外形")
    hole_r = max(1.0, min(3.5, hole_diameter * 0.5))
    hole_res = 16 if preview else 28

    if hole_style == "inner_hole":
        # Centered inside top rim area, preserving >= 1.8mm outer wall above hole
        wall_top = max(1.6, min(2.4, radius * 0.095))
        hy = radius - wall_top - hole_r
        hole_poly = Point(0.0, hy).buffer(hole_r, resolution=hole_res)
        return _safe_poly(disc), _safe_poly(hole_poly), (0.0, hy), 0.0

    if hole_style == "outer_lug":
        # Reinforced top keyring lug similar to ELEGOO MakerChip v2 (+~6.7mm for D=40)
        lug_outer_r = hole_r + 2.5
        hy = radius + hole_r + 0.6
        lug_circle = Point(0.0, hy).buffer(lug_outer_r, resolution=18 if preview else 32)
        # Smooth neck bridging disc and lug so no weak notch occurs
        neck_w = lug_outer_r * 1.92
        neck = box(-neck_w * 0.5, radius - 3.0, neck_w * 0.5, hy)
        outer_raw = _safe_union([disc, lug_circle, neck])
        q_lug = 6 if preview else 12
        outer = _safe_poly(outer_raw.buffer(0.6, quad_segs=q_lug).buffer(-0.6, quad_segs=q_lug)) if outer_raw is not None else _safe_poly(disc)
        hole_poly = Point(0.0, hy).buffer(hole_r, resolution=hole_res)
        extra_y = (hy + lug_outer_r) - radius
        return outer, _safe_poly(hole_poly), (0.0, hy), max(0.0, extra_y)

    return _safe_poly(disc), None, None, 0.0


def _framed_rim(frame, outer, width, style, count, ring, ring_width, hole, preview=False):
    """Lay ornaments out by distance along the perimeter, starting at top centre."""
    q_buf = 6 if preview else 12
    center = frame.buffer(-width, quad_segs=q_buf)
    try:
        band = outer.difference(center)
    except Exception:
        band = _safe_poly(_safe_diff(outer, center))
    count = {"five_band": 8, "sunburst": 16, "card_pips": 18}.get(style, count)
    if style == "semicircle" and count < 8:
        count = 12
    if style == "gear" and count < 10:
        count = 16
    count = max(4, min(24, count))
    tracks = {}

    def xy(u, depth):
        if depth not in tracks:
            line = frame.buffer(-depth).exterior
            start = line.project(Point(0, frame.bounds[3]-depth), normalized=True)
            tracks[depth] = line, start
        line, start = tracks[depth]
        pt = line.interpolate((start+u/count) % 1, normalized=True)
        return pt.x, pt.y

    def bar(u, half, d0, d1, inside=None):
        # Keep end cuts perpendicular along straight sides of a long plaque.
        if frame.bounds[2] > 1.3*frame.bounds[3]:
            x,y = xy(u,0)
            straight = abs(x) < frame.bounds[2]-.22*frame.bounds[3] if abs(y) > frame.bounds[3]-.01 else False
            vertical = abs(y) < .78*frame.bounds[3] and abs(x) > frame.bounds[2]-.01
            span = frame.length/count
            if straight or vertical:
                reach = (frame.bounds[2] if straight else frame.bounds[3]) - .22*frame.bounds[3]
                if abs(x if straight else y) + half*span <= reach:
                    def side(offset, depth):
                        return (x+offset*span,y-math.copysign(1,y)*depth) if straight else (x-math.copysign(1,x)*depth,y+offset*span)
                    tip = half if inside is None else inside
                    return Polygon([side(-half,d0),side(half,d0),side(tip,d1),side(-tip,d1)])

        steps = max(3, int(frame.length/count * half * (2.4 if preview else 4.0)))
        a = np.linspace(-1, 1, steps+1)
        return Polygon([xy(u+i*half, d0) for i in a] +
                       [xy(u-i*(half if inside is None else inside), d1) for i in a])

    accents, ticks = [], []
    keep = hole.buffer(1.85, quad_segs=q_buf) if hole is not None else None
    q_cap = 4 if preview else 8
    for i in range(count):
        u = i + (.5 if hole is not None else 0)
        mid = width/2
        if style == "semicircle":
            accents.append(Point(xy(u, 0)).buffer(min(width-.75, frame.length/count*.32), resolution=16 if preview else 32))
        elif style == "card_pips":
            accents.append(Point(xy(u, mid)).buffer(min(mid-.4, 1.25 if i%2 else .8), resolution=12 if preview else 24))
        elif style == "double_ring":
            accents.extend(bar(u+j, .07, .6, width-.6) for j in (-.12,.12))
        elif style == "checker":
            # Leave a printable web instead of joining opposite squares at one vertex.
            accents.extend((bar(u-.25,.25,-.45,mid-.3), bar(u+.25,.25,mid+.3,width+.45)))
        elif style == "capsules":
            accents.append(bar(u,.34,.6,width-.6).buffer(-.42, quad_segs=q_cap).buffer(.42, quad_segs=q_cap))
        elif style in ("diamonds", "chevrons"):
            points = [(-.35, mid), (0,.55), (.35,mid), (0,width-.55)] if style == "diamonds" else [
                (-.34,.6), (.07,.6), (.34,mid), (.07,width-.6), (-.34,width-.6), (-.10,mid)]
            accents.append(Polygon([xy(u+j,d) for j,d in points]))
        elif style == "sunburst":
            accents.append(bar(u,.31,-.5,width-.65,.035))
        elif style != "smooth":
            half = {"gear": .30, "five_band": .25}.get(style,.18)
            accents.append(bar(u,half,-.45,width+.45,.24 if style == "gear" else half))
        v = u if ring == "accent_bars" else u+.5
        h = min(.7, width*.15)
        if ring == "dots":
            ticks.extend(Point(xy(v+j,mid)).buffer(h, resolution=8 if preview else 16) for j in (-.085,.085))
        elif ring == "dashed":
            ticks.extend(bar(v+j,.06,mid-h,mid+h) for j in (-.095,.095))
        elif ring in ("accent_bars", "dashes"):
            ticks.append(bar(v,.115,mid-h,mid+h))
    if ring == "solid":
        ticks = [frame.buffer(-width*.45).difference(frame.buffer(-width*.45-min(ring_width,width*.32)))]
    if accents:
        u_acc = _safe_union(accents)
        try:
            accent = band.intersection(u_acc)
        except Exception:
            accent = _safe_poly(_safe_inter(band, u_acc))
    else:
        accent = None
    if keep is not None:
        ticks = [_safe_diff(g, keep) for g in ticks] if ring == "solid" else [g for g in ticks if not _safe_intersects(g, keep)]
    tick = _safe_poly(_safe_inter(_safe_union(ticks), band)) if ticks else None
    if accent is not None:
        try:
            # Clip both colors against the original cutter. Reusing the clipped
            # accent leaves near-zero slivers along curved plaque corners.
            rim_a_out = band.difference(u_acc)
        except Exception:
            rim_a_out = _safe_poly(_safe_diff(band, accent))
    else:
        rim_a_out = band
    return center, rim_a_out, accent, tick


def build_rim_patterns(
    outer_poly: Polygon,
    radius: float,
    rim_width: float,
    rim_style: str = "segments",
    rim_count: int = 6,
    seg_res: int = 48,
    phase_shift_half: bool = False,
) -> Tuple[Optional[Polygon | MultiPolygon], Optional[Polygon | MultiPolygon], float]:
    """
    Generate mutually exclusive rim band geometries:
    - rim_a: primary outer ring area (minus rim_b)
    - rim_b: contrasting accent spots/segments/teeth on outer ring
    When phase_shift_half=True (used for inner_hole keyrings), offsets accent blocks by half
    a sector so the 12 o'clock keyring hole sits dead-center inside a solid rim_a block!
    """
    r_inner = max(8.0, radius - max(2.2, min(8.0, rim_width)))
    disc_outer = Point(0.0, 0.0).buffer(radius + 0.5, resolution=seg_res)
    disc_inner = Point(0.0, 0.0).buffer(r_inner, resolution=seg_res)
    rim_ring = _safe_poly(_safe_diff(outer_poly, disc_inner))

    count = max(4, min(24, int(rim_count or 6)))
    accents: List[Polygon] = []

    if rim_style == "segments":
        step = 360.0 / count
        span = step * 0.36
        phase = step * 0.5 if phase_shift_half else 0.0
        for i in range(count):
            ang = 90.0 + phase + i * step
            accents.append(_sector_polygon(r_inner - 0.05, radius + 0.5, ang - span * 0.5, ang + span * 0.5, steps=18))

    elif rim_style == "five_band":
        # Classic 10-division wide rim (5 primary + 5 contrast blocks, 36 deg each)
        cnt = 5
        step = 360.0 / cnt
        span = step * 0.50
        phase = step * 0.5 if phase_shift_half else 0.0
        for i in range(cnt):
            ang = 90.0 + phase + i * step
            accents.append(_sector_polygon(r_inner - 0.05, radius + 0.5, ang - span * 0.5, ang + span * 0.5, steps=22))

    elif rim_style == "semicircle":
        cnt = count if count >= 8 else 12
        step = 360.0 / cnt
        phase = step * 0.5 if phase_shift_half else 0.0
        spot_r = max(1.6, min(rim_width * 0.88, (math.pi * radius / cnt) * 0.62))
        for i in range(cnt):
            ang = math.radians(90.0 + phase + i * step)
            cx = radius * math.cos(ang)
            cy = radius * math.sin(ang)
            accents.append(Point(cx, cy).buffer(spot_r, resolution=24))

    elif rim_style == "gear":
        cnt = count if count >= 10 else 16
        step = 360.0 / cnt
        phase = step * 0.5 if phase_shift_half else 0.0
        for i in range(cnt):
            ang = 90.0 + phase + i * step
            # Trapezoidal gear tooth (narrower inside, slightly wider outside)
            w_in = math.radians(step * 0.24)
            w_out = math.radians(step * 0.30)
            ca = math.radians(ang)
            pts = [
                ((r_inner - 0.05) * math.cos(ca - w_in), (r_inner - 0.05) * math.sin(ca - w_in)),
                ((radius + 0.5) * math.cos(ca - w_out), (radius + 0.5) * math.sin(ca - w_out)),
                ((radius + 0.5) * math.cos(ca + w_out), (radius + 0.5) * math.sin(ca + w_out)),
                ((r_inner - 0.05) * math.cos(ca + w_in), (r_inner - 0.05) * math.sin(ca + w_in)),
            ]
            accents.append(Polygon(pts))

    elif rim_style == "double_ring":
        # Casino double-stripe radial bars + thin outer ring
        cnt = count if count >= 6 else 8
        step = 360.0 / cnt
        bar_w = math.radians(step * 0.14)
        gap_w = math.radians(step * 0.22)
        for i in range(cnt):
            base_a = 90.0 + i * step
            for offset_deg in (-math.degrees(gap_w) * 0.5, math.degrees(gap_w) * 0.5):
                a_mid = base_a + offset_deg
                half_deg = math.degrees(bar_w) * 0.5
                accents.append(_sector_polygon(r_inner + 0.5, radius - 0.5, a_mid - half_deg, a_mid + half_deg, steps=8))

    elif rim_style == "sunburst":
        # Dynamic triangular sunburst rays radiating outward (eye-catching when spinning!)
        cnt = 16
        step = 360.0 / cnt
        for i in range(cnt):
            ang = math.radians(90.0 + (i + (0.5 if phase_shift_half else 0)) * step)
            half_out = math.radians(step * 0.34)
            pts = [
                ((r_inner + 0.15) * math.cos(ang), (r_inner + 0.15) * math.sin(ang)),
                ((radius + 0.5) * math.cos(ang - half_out), (radius + 0.5) * math.sin(ang - half_out)),
                ((radius + 0.5) * math.cos(ang + half_out), (radius + 0.5) * math.sin(ang + half_out)),
            ]
            accents.append(Polygon(pts))

    elif rim_style in ("diamonds", "capsules", "chevrons", "checker"):
        # Define one repeat in local tangent/radius coordinates, then rotate it.
        mid = (r_inner + radius) / 2
        height = min(rim_width * 0.34, (radius - r_inner) / 2 - 0.6)
        width = math.pi * mid / count * 0.69
        if rim_style == "diamonds":
            unit = Polygon([(0, mid + height), (width, mid), (0, mid - height), (-width, mid)])
        elif rim_style == "capsules":
            unit = box(-width, mid - height, width, mid + height)
            corner = min(width, height) * 0.88
            q_c = 5 if seg_res <= 32 else 8
            unit = unit.buffer(-corner, quad_segs=q_c).buffer(corner, quad_segs=q_c)
        elif rim_style == "chevrons":
            unit = Polygon([(-width, mid + height), (width * 0.22, mid + height),
                            (width, mid), (width * 0.22, mid - height),
                            (-width, mid - height), (-width * 0.22, mid)])
        else:
            step = 360 / count
            unit = _safe_union([_sector_polygon(r_inner - 0.05, mid-.3, 90 - step / 2, 90),
                                _sector_polygon(mid+.3, radius + 0.5, 90, 90 + step / 2)])
        for i in range(count):
            angle = (i + (0.5 if phase_shift_half else 0)) * 360 / count
            accents.append(affinity.rotate(unit, angle, origin=(0, 0)))

    elif rim_style == "card_pips":
        # Alternating large/small dice-pip dots around the outer rim ring (playful tabletop vibe!)
        cnt = 18
        r_mid = 0.5 * (r_inner + radius)
        for i in range(cnt):
            ang = math.radians(90.0 + i * (360.0 / cnt))
            dot_r = max(0.85, rim_width * (0.31 if i % 2 == 0 else 0.19))
            accents.append(Point(r_mid * math.cos(ang), r_mid * math.sin(ang)).buffer(dot_r, resolution=20))

    # "smooth" leaves accents empty -> pure clean single-color ring

    if accents:
        raw_b = _safe_poly(_safe_union(accents))
        if outer_poly.bounds[3] > radius + 0.01 and raw_b is not None:
            raw_b = _safe_poly(_safe_inter(raw_b, Point(0, 0).buffer(radius, resolution=seg_res)))
        rim_b = _safe_poly(_safe_inter(raw_b, rim_ring)) if raw_b is not None else None
        rim_a = _safe_poly(_safe_diff(rim_ring, raw_b)) if raw_b is not None else rim_ring
    else:
        rim_b = None
        rim_a = rim_ring
    return rim_a, rim_b, r_inner


def build_inner_ring_pattern(
    r_inner_rim: float,
    ring_style: str = "dashes",
    ring_width: float = 1.4,
    hole_poly: Optional[Polygon] = None,
    rim_b: Optional[Polygon | MultiPolygon] = None,
    rim_width: float = 4.2,
) -> Tuple[Optional[Polygon | MultiPolygon], float]:
    """
    Build inner decorative ring (dashes, dots, dashed, solid, or none) inlaid INSIDE the dark
    rim band (just like real poker chips & the physical JupiterSR keyring sample — high contrast
    white dashes embedded inside the black rim, freeing up maximum center space for graphics/QR!).
    Returns (ring_geom, graphic_safe_radius).
    """
    if ring_style == "none":
        return None, max(6.0, r_inner_rim - 0.8)

    # Place band neatly along the inner track of the outer rim band
    band_w = max(0.75, min(1.55, float(ring_width or 1.25), rim_width * 0.42))
    r_in = r_inner_rim + 0.55
    r_out = r_in + band_w
    r_mid = 0.5 * (r_in + r_out)
    safe_r = max(6.0, r_inner_rim - 0.75)

    geoms: List[Polygon] = []
    if ring_style == "accent_bars":
        # Curved accent bars inlaid centered INSIDE each rim_b contrast block
        r_mid_band = r_inner_rim + rim_width * 0.46
        bar_hw = max(0.55, min(0.85, rim_width * 0.135))
        b_in = max(r_inner_rim + 0.65, r_mid_band - bar_hw)
        b_out = min(r_inner_rim + rim_width - 0.65, r_mid_band + bar_hw)
        if b_out > b_in + 0.25 and rim_b is not None:
            for pb in _iter_polys(rim_b):
                if pb.area < 4.0:
                    continue
                # Extract angular bounds of this rim_b block
                angs = []
                for px, py in list(pb.exterior.coords)[:-1]:
                    rr = math.hypot(px, py)
                    if rr >= r_inner_rim + 0.2:
                        angs.append(math.degrees(math.atan2(py, px)))
                if len(angs) < 2:
                    continue
                vecs = [(math.cos(math.radians(a)), math.sin(math.radians(a))) for a in angs]
                mid_a = math.degrees(math.atan2(sum(v[1] for v in vecs), sum(v[0] for v in vecs)))
                diffs = [((a - mid_a + 180.0) % 360.0) - 180.0 for a in angs]
                mid_a += (min(diffs) + max(diffs)) / 2
                span = max(diffs) - min(diffs)
                bar_half = max(3.5, min(9.5, span * 0.22))
                sec = _sector_polygon(b_in, b_out, mid_a - bar_half, mid_a + bar_half, steps=10)
                if hole_poly is not None and sec.intersects(hole_poly.buffer(2.4)):
                    continue
                # Keep inside rim_b with clean margin
                clipped = _safe_poly(_safe_inter(sec, pb.buffer(-0.45)))
                if clipped is not None:
                    geoms.extend(_iter_polys(clipped))
        else:
            # Graceful fallback when rim_b is empty (e.g. smooth rim)
            n_bars = 5
            step = 360.0 / n_bars
            for i in range(n_bars):
                a_center = 90.0 + i * step + step * 0.5
                sec = _sector_polygon(b_in, max(b_in + 0.8, b_out), a_center - 7.5, a_center + 7.5, steps=10)
                if hole_poly is not None and sec.intersects(hole_poly.buffer(2.4)):
                    continue
                geoms.append(sec)
        ring_geom = _safe_poly(_safe_union(geoms)) if geoms else None
        return ring_geom, safe_r

    if ring_style in ("dashes", "dashed", "dots") and rim_b is not None:
        # Place one mark in each actual gap, including the gap crossing zero degrees.
        arcs = []
        for block in _iter_polys(rim_b):
            center = math.degrees(math.atan2(block.centroid.y, block.centroid.x)) % 360
            offsets = [(math.degrees(math.atan2(y, x)) - center + 180) % 360 - 180
                       for x, y in block.exterior.coords]
            arcs.append((center + min(offsets), center + max(offsets)))
        arcs.sort()
        for i, (_, end) in enumerate(arcs):
            start = arcs[(i + 1) % len(arcs)][0] + (360 if i == len(arcs) - 1 else 0)
            mid = (end + start) / 2
            half = min(8.2, (start - end) * 0.27)
            if half <= 1.5:
                continue
            if hole_poly is not None and abs((mid - 90 + 180) % 360 - 180) < 0.1 and start - end >= 34:
                # A centered bore splits a wide band into two equal shoulders.
                dist = (start - end) / 2 - math.degrees(1.1 / r_mid)
                for sign in (-1, 1):
                    a = mid + sign * dist
                    ang = math.radians(a)
                    geoms.append(Point(r_mid * math.cos(ang), r_mid * math.sin(ang)).buffer(0.5, resolution=24))
                continue
            if ring_style == "dots":
                dot_r = max(0.45, band_w * 0.46)
                spacing = math.degrees((dot_r + 0.35) / r_mid)
                offsets = [-half, half] if half >= spacing else [0]
                for offset in offsets:
                    ang = math.radians(mid + offset)
                    geoms.append(Point(r_mid * math.cos(ang), r_mid * math.sin(ang)).buffer(dot_r, resolution=24))
            elif ring_style == "dashed" and half >= 4:
                for sign in (-1, 1):
                    a = mid + sign * half * 0.78
                    geoms.append(_sector_polygon(r_in + band_w * 0.12, r_out - band_w * 0.12,
                                                 a - half * 0.52, a + half * 0.52, steps=10))
            else:
                geoms.append(_sector_polygon(r_in, r_out, mid - half, mid + half, steps=12))
    elif ring_style == "dashes":
        # Pairs of crisp short dashes sitting cleanly on the dark rim segments (JupiterSR signature)
        n_groups = 12
        step = 360.0 / n_groups
        for i in range(n_groups):
            a_center = 90.0 + i * step + step * 0.5
            geoms.append(_sector_polygon(r_in, r_out, a_center - 8.2, a_center + 8.2, steps=10))
    elif ring_style == "dots":
        n_dots = 24
        dot_r = max(0.45, band_w * 0.46)
        for i in range(n_dots):
            ang = math.radians(90.0 + i * (360.0 / n_dots))
            geoms.append(Point(r_mid * math.cos(ang), r_mid * math.sin(ang)).buffer(dot_r, resolution=16))
    elif ring_style == "dashed":
        n_seg = 18
        step = 360.0 / n_seg
        for i in range(n_seg):
            a0 = 90.0 + i * step
            geoms.append(_sector_polygon(r_in + band_w * 0.12, r_out - band_w * 0.12, a0, a0 + step * 0.55, steps=10))
    elif ring_style == "solid":
        outer = Point(0.0, 0.0).buffer(r_out, resolution=48)
        inner = Point(0.0, 0.0).buffer(r_in + band_w * 0.22, resolution=48)
        solid_ring = _safe_diff(outer, inner)
        if hole_poly is not None:
            solid_ring = _safe_diff(solid_ring, hole_poly.buffer(2.0))
        return _safe_poly(solid_ring), safe_r

    # Keep complete marks clear of the reinforced collar and contrasting edge.
    if hole_poly is not None:
        hole_keepout = hole_poly.buffer(1.85)
        geoms = [g for g in geoms if not _safe_intersects(g, hole_keepout)]
    if rim_b is not None:
        rb_keepout = rim_b.buffer(0.45)
        geoms = [g for g in geoms if not _safe_intersects(g, rb_keepout)]
    ring_geom = _safe_poly(_safe_union(geoms)) if geoms else None
    return ring_geom, safe_r


def _strengthen_text(geom, nozzle):
    # Reject offsets that join separate strokes or close counters.
    width = 2 * geom.area / max(geom.length, 1e-6)
    grow = min(nozzle * .14, (nozzle * 1.45 - width) / 2)
    holes = sorted(len(p.interiors) for p in _iter_polys(geom))
    while grow >= .01:
        enlarged = _safe_poly(geom.buffer(grow, resolution=4))
        if enlarged is not None and sorted(len(p.interiors) for p in _iter_polys(enlarged)) == holes:
            return enlarged
        grow /= 2
    return geom


def layers_to_shapely(layers: List[Dict[str, Any]], nozzle=0.0, safe_r=13.0) -> List[Tuple[int, Polygon | MultiPolygon]]:
    """
    Convert frontend serialized graphic layers into [(slot_index, Shapely Polygon/MultiPolygon)].
    Repairs self-intersecting outer/hole rings safely before boolean operations.
    """
    out: List[Tuple[int, Polygon | MultiPolygon]] = []
    lettering = {}
    foreground = set()
    if not layers:
        return out
    for layer in layers:
        slot = int(layer.get("slot", 1))
        paths = layer.get("paths") or []
        polys: List[Polygon] = []
        text = layer.get("cjk") if nozzle else None
        tracks = text.get("track", []) if text else []

        for index, p in enumerate(paths):
            outer = _clean_ring_pts(p.get("outer") or [], tol=_GEOS_GRID)
            if len(outer) < 3:
                continue
            holes = []
            for h_raw in (p.get("holes") or []):
                hc = _clean_ring_pts(h_raw, tol=_GEOS_GRID)
                if len(hc) >= 3:
                    holes.append(hc)
            try:
                poly = Polygon(outer, holes)
                if index < len(tracks) and tracks[index]:
                    shift = max(-.5, min(.5, tracks[index])) * nozzle * 1.2
                    if text.get("mode") == "straight":
                        angle = math.radians(text.get("rotateDeg") or 0)
                        poly = affinity.translate(poly, shift * math.cos(angle), shift * math.sin(angle))
                    else:
                        origin = (text.get("x") or 0, text.get("y") or 0)
                        poly = affinity.rotate(poly, shift / 10, origin=origin, use_radians=True)
                if poly.is_valid:
                    fixed = _safe_poly(poly)
                else:
                    # Repair exterior & holes independently so self-intersections never corrupt or throw
                    ext_poly = _safe_poly(Polygon(outer))
                    if ext_poly is None:
                        fixed = None
                    elif holes:
                        hole_polys = []
                        for hc in holes:
                            hp = _safe_poly(Polygon(hc))
                            if hp is not None:
                                hole_polys.append(hp)
                        hole_u = _safe_poly(_safe_union(hole_polys)) if hole_polys else None
                        fixed = _safe_poly(_safe_diff(ext_poly, hole_u)) if hole_u is not None else ext_poly
                    else:
                        fixed = ext_poly
                if fixed is not None:
                    polys.extend(_iter_polys(fixed))
            except Exception:
                continue
        if polys:
            merged = _safe_poly(_safe_union(polys))
            if merged is not None:
                if text:
                    lettering[len(out)] = text
                if layer.get("role") not in ("window", "field", "pattern"):
                    foreground.add(len(out))
                out.append((slot, merged))
    for i, text in lettering.items():
        slot, g = out[i]
        mode = text.get("mode")
        pivot = (text.get("x") or 0, text.get("y") or 0)
        factor = 1.
        if nozzle >= .39 and mode == "straight":
            x, y, right, top = g.bounds
            factor = max(1., min(1.5, 6.5/(top-y), 24/(right-x)))
        elif nozzle >= .39 and mode in ("top_arc", "bot_arc") and len(set(text.get("track", []))) <= 3:
            # Open the arc toward the centre, leaving room for the border.
            angle = math.radians(text.get("rotateDeg") or 0)
            r = 13.2 * (text.get("scale") or 1) * (1 if mode == "top_arc" else -1)
            pivot = (pivot[0]-r*math.sin(angle), pivot[1]+r*math.cos(angle))
            factor = 1.5
        zone = Point(0, 0).buffer(safe_r, resolution=48)
        for fraction in (1., .65, .35, 0.):
            k = 1 + (factor-1)*fraction
            candidate = _strengthen_text(affinity.scale(g, k, k, origin=pivot), nozzle)
            if zone.covers(candidate) and all(candidate.distance(out[j][1]) >= nozzle*.75 for j in foreground if j != i):
                out[i] = (slot, candidate)
                break
            if factor == 1:
                break
    return out


def _pack_rows(boxes, gap, max_height):
    """Minimise shelf height over row breaks and 90 degree orientations."""
    n = len(boxes)
    if n == 1:
        return [(0., 0., False)]
    sizes = [(x1-x0, y1-y0) for x0,y0,x1,y1 in boxes]
    side = math.isqrt(n)
    if side*side == n and len(set(boxes)) == 1:
        w,h = sizes[0]
        if side*(w+gap)-gap <= 224 and side*(h+gap)-gap <= max_height:
            x0,y0,x1,y1 = boxes[0]
            mid = (side-1)/2
            return [((i%side-mid)*(w+gap)-(x0+x1)/2, (mid-i//side)*(h+gap)-(y0+y1)/2, False)
                    for i in range(n)]
    best = None
    for order in (list(range(n)), sorted(range(n), key=lambda i: -max(sizes[i])),
                  sorted(range(n), key=lambda i: -min(sizes[i]))):
        dp = [(0., [])] + [(math.inf, []) for _ in sizes]
        for i in range(n):
            for rotate in (False, True):
                row, width, height = [], -gap, 0.
                for j in range(i, n):
                    k = order[j]
                    w,h = sizes[k]
                    if rotate:
                        w,h = h,w
                    width += w+gap
                    if width > 224:
                        break
                    row.append((k, width-w/2, rotate))
                    height = max(height,h)
                    total = dp[i][0] + (gap if i else 0) + height
                    if total < dp[j+1][0]:
                        dp[j+1] = total, dp[i][1]+[(width,height,row.copy())]
        total, rows = dp[n]
        if best is None or total < best[0]:
            best = total, rows
    total, rows = best
    if total > max_height:
        return None
    result = [None]*n
    y = total/2
    for width,height,row in rows:
        for k,x,rotate in row:
            x0,y0,x1,y1 = boxes[k]
            cx,cy = (x0+x1)/2, (y0+y1)/2
            if rotate:
                cx,cy = -cy,cx
            result[k] = (x-width/2-cx, y-height/2-cy, rotate)
        y -= height+gap
    return result


def repeat_plan(bounds, quantity, colors, gap=4.):
    """Count upright and rotated rows, then balance the job into at most two file variants."""
    x0,y0,x1,y1 = bounds
    w,h = x1-x0+gap, y1-y0+gap
    width, height = 224+gap, (176 if colors > 1 else 224)+gap
    capacity = max(rows*int(width//w) + int((height-rows*h)//w)*int(width//h)
                   for rows in range(int(height//h)+1))
    if capacity < 1:
        raise ValueError("单枚尺寸超出打印区")
    plates = (quantity+capacity-1)//capacity
    small, extra = divmod(quantity, plates)
    runs = [(small+1, extra), (small, plates-extra)] if extra else [(small, plates)]
    return runs, _pack_rows([bounds]*runs[0][0], gap, height-gap)


def place_chip(vertices, placement):
    x,y,rotate = placement
    out = vertices.copy()
    if rotate:
        out[:,0],out[:,1] = -vertices[:,1],vertices[:,0]
    out[:,0] += x
    out[:,1] += y
    return out


def plate_fits(bbox, colors):
    # Keep 16 mm margins and stop at Y=216 before the CC2 prime tower brim.
    return max(bbox[:2]) <= 224 and (colors <= 1 or bbox[1] <= 176)


def cc2_minutes(volume_cm3, swaps, nozzle_mm, layer_height):
    # Fallback for profiles outside the measured CC2 PLA samples.
    flow = 1.8 if nozzle_mm == 0.2 else 3.4  # effective mm³/s at 0.20 mm
    extrusion = volume_cm3 * 1000 / (60 * flow) * (0.2 / layer_height)
    return round(5 + extrusion + swaps * 1.4)


def generate_chip_model(spec: Dict[str, Any], *, preview_batch=False, fast_preview=False) -> Dict[str, Any]:
    """
    Generate the complete parametric MakerChip 3D model, grouped by filament slot for clean
    multi-color .3MF export and WebGL2 preview.

    Returns standard generator_kit dict:
      { "verts", "tris", "parts", "part_colors", "slot_palette", "stats", "face_geoms" }
    """
    cfg = default_chip_spec()
    cfg.update(spec or {})

    lh = max(0.08, min(0.32, float(cfg.get("layer_height_mm", 0.2))))
    nozzle_mm = float(cfg.get("nozzle_mm", 0.4))
    if nozzle_mm not in (0.2, 0.4):
        raise ValueError("CC2 仅支持工坊中的 0.2 或 0.4 mm 喷嘴配置")
    if nozzle_mm == 0.2 and float(cfg.get("layer_height_mm", 0.2)) > 0.14:
        lh = 0.10
    diameter = max(24.0, min(80.0, float(cfg.get("diameter_mm", 40.0))))
    radius = diameter * 0.5
    cavity_mode = str(cfg.get("cavity_mode", "none"))
    if cavity_mode == "none" and cfg.get("nfc_slot"):
        cavity_mode = "nfc"
    heavy_slot = cavity_mode in ("coin", "washer", "custom")
    raw_t = float(cfg.get("thickness_mm", 3.0))
    total_t = snap_to_layer(max(4.0 if heavy_slot else 2.0, min(8.0, raw_t)), lh)
    inlay_d = snap_to_layer(max(0.4, min(total_t * 0.42, float(cfg.get("inlay_depth_mm", 0.8)))), lh)
    active_cav_d = active_cav_h = 0.0
    if cavity_mode != "none":
        if cavity_mode not in ("nfc", "magnet", "coin", "washer", "custom"):
            raise ValueError("未知夹层类型")
        active_cav_d = float(cfg.get(cavity_mode + "_diameter_mm", 24.4))
        height = float(cfg.get(cavity_mode + "_height_mm", 2.0))
        if not 4.0 <= active_cav_d < diameter - 4.0 or not 0.4 <= height <= 6.0:
            raise ValueError("夹层尺寸超出筹码安全壁厚范围（请至少保留单边 2mm 实体壁）")
        active_cav_h = math.ceil(height / lh - 1e-7) * lh
        total_t = max(total_t, snap_to_layer(2 * inlay_d + active_cav_h + lh, lh))
    z_bot = inlay_d
    z_top = total_t - inlay_d

    rim_width = max(2.2, min(radius * 0.42, float(cfg.get("rim_width_mm", 4.2))))
    rim_style = str(cfg.get("rim_style", "segments"))
    rim_mode = str(cfg.get("rim_mode", "eco")).lower()
    if rim_mode not in ("eco", "full"):
        rim_mode = "eco"
    rim_count = int(cfg.get("rim_count", 6))
    inner_ring_style = str(cfg.get("inner_ring_style", "dashes"))
    inner_ring_w = float(cfg.get("inner_ring_width_mm", 1.35))
    hole_style = str(cfg.get("hole_style", "none"))
    hole_d = float(cfg.get("hole_diameter_mm", 3.6))
    craft_mode = str(cfg.get("craft_mode", "flush"))
    relief_h = snap_to_layer(max(0.2, min(0.4, float(cfg.get("relief_height_mm", 0.2)))), lh)
    back_plate_type = str(cfg.get("back_plate_type", "textured_pei"))
    edge_profile = str(cfg.get("edge_profile", "chamfer")).lower()
    if edge_profile not in ("chamfer", "round"):
        edge_profile = "chamfer"
    raw_chamfer = float(cfg.get("chamfer_mm", 0.6 if edge_profile == "round" else 0.4))
    chamfer_mm = max(0.0, min(0.85, raw_chamfer))
    raw_groove = float(cfg.get("inner_groove_mm", 0.0))
    groove_d = max(0.0, min(0.65, raw_groove, inlay_d * 0.58))
    groove_hw = groove_d  # strict 45-degree self-supporting V-groove
    plate_count = int(cfg.get("plate_count", 1))
    if plate_count < 1 or plate_count != cfg.get("plate_count", 1):
        raise ValueError("数量必须为正整数")

    palette = list(cfg.get("palette") or DEFAULT_PALETTE)
    if len(palette) < 2:
        palette = list(DEFAULT_PALETTE)
    n_slots = len(palette)

    slot_map = dict(default_chip_spec()["slot_map"])
    slot_map.update(cfg.get("slot_map") or {})

    def _clamp_slot(s: Any) -> int:
        try:
            idx = int(s)
        except Exception:
            idx = 0
        return max(0, min(n_slots - 1, idx))

    s_base = _clamp_slot(slot_map.get("base", 0))
    s_core = _clamp_slot(slot_map.get("core", s_base))
    s_rim_a = _clamp_slot(slot_map.get("rim_a", 1))
    s_rim_b = _clamp_slot(slot_map.get("rim_b", min(2, n_slots - 1)))
    s_ring = _clamp_slot(slot_map.get("inner_ring", s_base))

    # 1. Outer silhouette & hole
    seg_res_main = 28 if fast_preview else 48
    outer_poly, hole_poly, hole_center, extra_top_y = build_chip_outline(
        radius, hole_style, hole_d, seg_res=seg_res_main, outline=cfg.get("outline", "circle"), preview=fast_preview
    )
    body_2d = _safe_poly(_safe_diff(outer_poly, hole_poly)) if hole_poly is not None else outer_poly

    # 2. Rim + inner decorative ring
    framed = cfg.get("outline", "circle") != "circle"
    if framed:
        frame = build_chip_outline(radius, "none", seg_res=seg_res_main, outline=cfg["outline"], preview=fast_preview)[0]
        seam, rim_a, rim_b, inner_ring = _framed_rim(
            frame, outer_poly, rim_width, rim_style, rim_count, inner_ring_style, inner_ring_w, hole_poly, preview=fast_preview)
        r_inner_rim = radius - rim_width
        safe_r = r_inner_rim + 1.0
    else:
        seam = Point(0, 0).buffer(max(8, radius-min(8, rim_width)), resolution=seg_res_main)
        # Shift rim accents by half a sector when inner_hole is active so 12 o'clock sits cleanly in solid rim_a!
        rim_a, rim_b, r_inner_rim = build_rim_patterns(
            outer_poly,
            radius,
            rim_width,
            rim_style,
            rim_count,
            seg_res=seg_res_main,
            phase_shift_half=hole_poly is not None,
        )
    hole_reinforced = False
    hole_boss = None
    if hole_poly is not None:
        # Solid single-color eyelet boss around inner_hole (prevents 2-color seams & white slivers inside hole!)
        if hole_style == "inner_hole":
            collar = Point(hole_center[0], hole_center[1]).buffer(hole_d * 0.5 + 1.8, resolution=32)
            # When V-groove is active and rim is wide enough, keep the collar strictly inside the rim band
            # so the 360-degree inner V-groove remains completely unbroken and factory-clean!
            if not framed and groove_d >= 0.05 and (hole_center[1] - hole_d * 0.5) >= r_inner_rim + 0.15:
                rim_keep = Point(0.0, 0.0).buffer(r_inner_rim + groove_hw, resolution=64)
                collar = _safe_poly(_safe_diff(collar, rim_keep)) or collar
            hole_boss = _safe_poly(_safe_diff(_safe_inter(collar, outer_poly), hole_poly))
            if rim_b is not None:
                recovered = _safe_poly(_safe_inter(rim_b, collar))
                if recovered is not None:
                    rim_a = _safe_poly(_safe_union([rim_a, recovered])) if rim_a is not None else recovered
                rim_b = _safe_poly(_safe_diff(rim_b, collar))
            hole_reinforced = True
        rim_a = _safe_poly(_safe_diff(rim_a, hole_poly)) if rim_a is not None else None
        rim_b = _safe_poly(_safe_diff(rim_b, hole_poly)) if rim_b is not None else None

    if not framed:
        inner_ring, safe_r = build_inner_ring_pattern(
            r_inner_rim,
            inner_ring_style,
            inner_ring_w,
            hole_poly=hole_poly,
            rim_b=rim_b,
            rim_width=rim_width,
        )
    # Cut inner decorative dashes cleanly out of BOTH rim_a and rim_b so zero volume overlaps
    # (supports both classic dashes in rim_a AND accent_bars inlaid inside rim_b!)
    if inner_ring is not None:
        ring_cut = inner_ring
        rim_a_face = _safe_poly(_safe_diff(rim_a, ring_cut)) if rim_a is not None else None
        rim_b_face = _safe_poly(_safe_diff(rim_b, ring_cut)) if rim_b is not None else None
    else:
        rim_a_face = rim_a
        rim_b_face = rim_b
    center_domain = _safe_poly(seam)
    if hole_boss is not None:
        # Carve hole boss out of center_domain so the entire keyring eyelet wall is 100% solid rim_a!
        center_domain = _safe_poly(_safe_diff(center_domain, hole_boss))
        rim_a_face = _safe_poly(_safe_union([g for g in (rim_a_face, _safe_poly(_safe_diff(hole_boss, rim_b)) if rim_b else hole_boss) if g is not None]))
    if hole_poly is not None:
        center_domain = _safe_poly(_safe_diff(center_domain, hole_poly))

    # Helper to resolve one face's mutually exclusive color polygons
    def _compose_face(raw_layers: List[Dict[str, Any]], mirror_x: bool = False):
        parsed = layers_to_shapely(raw_layers, nozzle_mm, safe_r)
        # Keep graphics inside center safe area (minus hole)
        g_bound = seam.buffer(-max(.2, groove_hw if groove_d >= .05 else .2)) if framed else Point(0.0, 0.0).buffer(safe_r + 0.65, resolution=48)
        if framed and hole_boss is not None:
            g_bound = _safe_diff(g_bound, hole_boss.buffer(.1))
        if hole_poly is not None:
            g_bound = _safe_poly(_safe_diff(g_bound, hole_poly.buffer(0.45)))

        slot_geoms: Dict[int, List[Polygon]] = {}
        placed = None
        for slot_idx, geom in parsed:
            si = _clamp_slot(slot_idx)
            # Back face viewed from below needs X-mirroring so text/QR reads right when flipped
            g = affinity.scale(geom, xfact=-1.0, yfact=1.0, origin=(0.0, 0.0)) if mirror_x else geom
            g = _safe_poly(_safe_inter(g, g_bound))
            if g is None:
                continue
            if placed is not None:
                g = _safe_poly(_safe_diff(g, placed))
            if g is None:
                continue
            slot_geoms.setdefault(si, []).extend(_iter_polys(g))
            placed = _safe_poly(_safe_union([placed, g])) if placed is not None else g

        # Unify per slot
        final_graphics: Dict[int, Polygon | MultiPolygon] = {}
        for si, plist in slot_geoms.items():
            u = _safe_poly(_safe_union(plist))
            if u is not None:
                final_graphics[si] = u

        # Base fill inside center (everything not taken by graphics)
        bg = center_domain
        if placed is not None:
            bg = _safe_poly(_safe_diff(bg, placed))
        return final_graphics, bg, placed

    front_graphics, front_bg, front_union = _compose_face(cfg.get("front_layers") or [], mirror_x=False)
    back_graphics, back_bg, back_union = _compose_face(cfg.get("back_layers") or [], mirror_x=True)

    # 3. Extrude per physical slot on a single chip
    slot_meshes: Dict[int, List[Tuple[np.ndarray, np.ndarray]]] = {i: [] for i in range(n_slots)}

    # Keep the existing per-filament mesh order and label its triangle runs for picking.
    runs = {}
    def _store(slot_idx, v, t, role):
        slot_meshes[slot_idx].append((v, t))
        if plate_count == 1:
            runs.setdefault(f"slot_{slot_idx + 1}", []).append((role, len(t)))

    def _add(slot_idx: int, geom, z0: float, z1: float, role: str):
        if geom is None or z1 <= z0 + 1e-6:
            return
        v, t = extrude_geom(geom, z0, z1)
        if len(t) > 0:
            _store(slot_idx, v, t, role)

    # --- True Parametric Smooth Beveled Rim (zero stair-stepping, zero missing caps!) ---
    def _build_beveled_rim_mesh(geom, z_start: float, z_end: float, edge_side: str) -> Tuple[np.ndarray, np.ndarray]:
        if geom is None or z_end <= z_start + 1e-6:
            return np.zeros((0, 3), dtype=np.float64), np.zeros((0, 3), dtype=np.int32)
        h_seg = z_end - z_start
        if chamfer_mm < 0.08 or h_seg < chamfer_mm * 1.15:
            return extrude_geom(geom, z_start, z_end)

        c_h = min(chamfer_mm, h_seg * 0.48)
        if edge_profile == "round":
            # True quarter-circle rounded fillet (5 smooth steps on export; 2 crisp steps on interactive preview)
            r_fillet = min(chamfer_mm, h_seg * 0.48)
            n_f = 2 if fast_preview else 5
            thetas = [math.pi * 0.5 * (k / float(n_f)) for k in range(n_f + 1)]
            if edge_side == "bottom":
                z_levels = [z_start + r_fillet * (1.0 - math.cos(th)) for th in thetas] + [z_end]
                insets = [r_fillet * (1.0 - math.sin(th)) for th in thetas] + [0.0]
            else:
                z_levels = [z_start] + [z_end - r_fillet * (1.0 - math.cos(th)) for th in reversed(thetas)]
                insets = [0.0] + [r_fillet * (1.0 - math.sin(th)) for th in reversed(thetas)]
        elif fast_preview:
            if edge_side == "bottom":
                z_levels = [z_start, z_start + c_h, z_end]
                insets = [chamfer_mm * 0.88, 0.0, 0.0]
            else:
                z_levels = [z_start, z_end - c_h, z_end]
                insets = [0.0, 0.0, chamfer_mm * 0.88]
        elif edge_side == "bottom":
            z_levels = [z_start, z_start + c_h * 0.28, z_start + c_h * 0.64, z_start + c_h, z_end]
            insets = [chamfer_mm * 0.92, chamfer_mm * 0.56, chamfer_mm * 0.22, 0.0, 0.0]
        else:
            z_levels = [z_start, z_end - c_h, z_end - c_h * 0.64, z_end - c_h * 0.28, z_end]
            insets = [0.0, 0.0, chamfer_mm * 0.22, chamfer_mm * 0.56, chamfer_mm * 0.92]

        is_framed_outline = cfg.get("outline", "circle") != "circle"

        def _ring_shift_factor(xy: np.ndarray) -> np.ndarray:
            r = np.hypot(xy[:, 0], xy[:, 1])
            if is_framed_outline:
                distance = shapely.distance(shapely.points(xy), outer_poly.exterior)
                weight = np.clip(1.0 - distance, 0.0, 1.0)
            else:
                weight = np.clip((r - radius + 1.0), 0.0, 1.0)
            if hole_style == "outer_lug":
                weight *= np.where(xy[:, 1] > 0, np.clip((np.abs(xy[:, 0]) - hole_d / 2 - 2.5) / 1.5, 0, 1), 1)
            return weight / np.maximum(r, 1e-6)

        def _shift_ring_xy(xy: np.ndarray, inset: float, factor: Optional[np.ndarray] = None) -> np.ndarray:
            if inset <= 1e-6:
                return xy.copy()
            if factor is None:
                factor = _ring_shift_factor(xy)
            return xy * (1.0 - inset * factor)[:, None]

        def _cap_poly_from_ring(poly_base: Polygon, inset: float) -> Optional[Polygon]:
            if inset <= 1e-6:
                return poly_base
            ext = _shift_ring_xy(np.asarray(list(poly_base.exterior.coords)[:-1], dtype=np.float64), inset)
            holes = [
                _shift_ring_xy(np.asarray(list(h.coords)[:-1], dtype=np.float64), inset)
                for h in poly_base.interiors
            ]
            try:
                cp = Polygon(ext, holes)
                if not cp.is_valid:
                    cp = cp.buffer(0)
                if cp.is_empty or cp.geom_type != "Polygon" or cp.area <= 1e-4:
                    return None
                return cp
            except Exception:
                return None

        vs_all: List[np.ndarray] = []
        ts_all: List[np.ndarray] = []
        v_off = 0

        for poly in _iter_polys(geom):
            pb = _cap_poly_from_ring(poly, insets[0])
            pt_g = _cap_poly_from_ring(poly, insets[-1])
            v2b, t2b = _triangulate_polygon(pb) if pb is not None else (np.zeros((0, 2)), np.zeros((0, 3), dtype=np.int32))
            v2t, t2t = _triangulate_polygon(pt_g) if pt_g is not None else (np.zeros((0, 2)), np.zeros((0, 3), dtype=np.int32))

            # Safety guard: NEVER drop a cap face! Fall back to clean vertical extrusion if bevel cap fails.
            if len(t2b) == 0 or len(t2t) == 0:
                v, t = _extrude_polygon(poly, z_start, z_end)
                if len(t) > 0:
                    vs_all.append(v)
                    ts_all.append(t + v_off)
                    v_off += len(v)
                continue

            vs_all.append(np.column_stack([v2b, np.full(len(v2b), z_levels[0])]))
            ts_all.append(t2b[:, [0, 2, 1]] + v_off)
            v_off += len(v2b)

            vs_all.append(np.column_stack([v2t, np.full(len(v2t), z_levels[-1])]))
            ts_all.append(t2t + v_off)
            v_off += len(v2t)

            # Continuous lofted side walls across all Z levels (true smooth beveled surface!)
            def _loft_ring(coords, want_ccw: bool):
                nonlocal v_off
                raw = [(float(c[0]), float(c[1])) for c in coords[:-1]]
                cleaned: List[Tuple[float, float]] = []
                for p in raw:
                    if not cleaned or (abs(p[0] - cleaned[-1][0]) > 1e-6 or abs(p[1] - cleaned[-1][1]) > 1e-6):
                        cleaned.append(p)
                if len(cleaned) >= 2 and abs(cleaned[0][0] - cleaned[-1][0]) <= 1e-6 and abs(cleaned[0][1] - cleaned[-1][1]) <= 1e-6:
                    cleaned.pop()
                m = len(cleaned)
                if m < 3:
                    return
                arr = np.asarray(cleaned, dtype=np.float64)
                xs, ys = arr[:, 0], arr[:, 1]
                area2 = float(np.sum(xs * np.roll(ys, -1) - np.roll(xs, -1) * ys))
                if (area2 > 0) != want_ccw:
                    arr = arr[::-1]

                rings_3d = []
                ring_fac = _ring_shift_factor(arr) if any(ins > 1e-6 for ins in insets) else None
                for z_val, ins in zip(z_levels, insets):
                    r_xy = _shift_ring_xy(arr, ins, ring_fac)
                    rings_3d.append(np.column_stack([r_xy, np.full(m, z_val, dtype=np.float64)]))
                vs_all.append(np.vstack(rings_3d))
                idx = np.arange(m, dtype=np.int32)
                nxt = (idx + 1) % m
                # Adjacent colors traverse their shared edge in opposite directions.
                # Pick the same physical diagonal on both non-planar bevel quads.
                x, y = np.round(arr, 5).T
                forward = ((x < x[nxt]) | ((x == x[nxt]) & (y < y[nxt])))[:, None]
                for li in range(len(z_levels) - 1):
                    b0 = v_off + li * m + idx
                    b1 = v_off + li * m + nxt
                    t0 = v_off + (li + 1) * m + idx
                    t1 = v_off + (li + 1) * m + nxt
                    first = np.where(forward, np.column_stack([b0, b1, t1]), np.column_stack([b0, b1, t0]))
                    second = np.where(forward, np.column_stack([b0, t1, t0]), np.column_stack([b1, t1, t0]))
                    ts_all.append(np.vstack([first, second]))
                v_off += len(z_levels) * m

            _loft_ring(list(poly.exterior.coords), want_ccw=True)
            for h in poly.interiors:
                _loft_ring(list(h.coords), want_ccw=False)

        if not ts_all:
            return np.zeros((0, 3), dtype=np.float64), np.zeros((0, 3), dtype=np.int32)
        return np.vstack(vs_all), np.vstack(ts_all)

    def _add_beveled(slot_idx: int, geom, z_start: float, z_end: float, side: str, role: str):
        if geom is None or z_end <= z_start + 1e-6:
            return
        v, t = _build_beveled_rim_mesh(geom, z_start, z_end, side)
        if len(t) > 0:
            _store(slot_idx, v, t, role)

    # --- Optional 45-deg self-supporting V-groove ring along inner disc / rim seam ---
    def _build_vgroove_strip(geom, z0: float, z1: float, side: str, r_mid: float, hw: float, depth: float, is_inner_side: bool):
        """Extrude a thin annular strip [r_mid - hw, r_mid] or [r_mid, r_mid + hw] with exact V-slope on the exposed face."""
        if geom is None or hw < 0.05 or depth < 0.05:
            return np.zeros((0, 3), dtype=np.float64), np.zeros((0, 3), dtype=np.int32)
        v, t = extrude_geom(geom, z0, z1)
        if len(t) == 0:
            return v, t
        rr = r_mid + shapely.distance(shapely.points(v[:, :2]), seam.exterior) if framed else np.hypot(v[:, 0], v[:, 1])
        # Normalized slope weight: 1.0 right at seam r_mid -> 0.0 at r_mid ± hw
        w = np.clip(1.0 - np.abs(rr - r_mid) / max(1e-6, hw), 0.0, 1.0)
        if side == "top":
            face_mask = v[:, 2] >= (z1 - 1e-4)
            v[face_mask, 2] = z1 - depth * w[face_mask]
        else:
            face_mask = v[:, 2] <= (z0 + 1e-4)
            v[face_mask, 2] = z0 + depth * w[face_mask]
        return v, t

    def _add_rim_with_optional_groove(slot_idx: int, geom, z_start: float, z_end: float, side: str, role: str):
        if geom is None or z_end <= z_start + 1e-6:
            return
        if groove_d < 0.05:
            _add_beveled(slot_idx, geom, z_start, z_end, side, role)
            return
        r_g_out = r_inner_rim + groove_hw
        disc_g_out = seam.buffer(groove_hw) if framed else Point(0.0, 0.0).buffer(r_g_out, resolution=64)
        strip_g = _safe_poly(_safe_inter(geom, disc_g_out))
        outer_part = _safe_poly(_safe_diff(geom, disc_g_out))
        # Preserve flat solid eyelet collar wall only if hole actually cuts into the groove ring
        if hole_poly is not None and strip_g is not None and hole_poly.distance(Point(0.0, 0.0)) < r_g_out + 0.05:
            hk = hole_poly.buffer(0.45)
            collar_keep = _safe_poly(_safe_inter(strip_g, hk))
            if collar_keep is not None:
                strip_g = _safe_poly(_safe_diff(strip_g, hk))
                _add(slot_idx, collar_keep, z_start, z_end, role)
        if outer_part is not None:
            _add_beveled(slot_idx, outer_part, z_start, z_end, side, role)
        if strip_g is not None:
            v, t = _build_vgroove_strip(strip_g, z_start, z_end, side, r_inner_rim, groove_hw, groove_d, is_inner_side=False)
            if len(t) > 0:
                _store(slot_idx, v, t, role)

    def _add_bg_with_optional_groove(slot_idx: int, bg_geom, z_start: float, z_end: float, side: str):
        if bg_geom is None or z_end <= z_start + 1e-6:
            return
        if groove_d < 0.05:
            _add(slot_idx, bg_geom, z_start, z_end, "base")
            return
        r_g_in = max(4.0, r_inner_rim - groove_hw)
        disc_g_in = seam.buffer(-groove_hw) if framed else Point(0.0, 0.0).buffer(r_g_in, resolution=64)
        inner_flat = _safe_poly(_safe_inter(bg_geom, disc_g_in))
        strip_g = _safe_poly(_safe_diff(bg_geom, disc_g_in))
        if inner_flat is not None:
            _add(slot_idx, inner_flat, z_start, z_end, "base")
        if strip_g is not None:
            v, t = _build_vgroove_strip(strip_g, z_start, z_end, side, r_inner_rim, groove_hw, groove_d, is_inner_side=True)
            if len(t) > 0:
                _store(slot_idx, v, t, "base")

    # --- P0-1 True Monolithic Interlocked Structural Core + Eco / Full Rim Mode ---
    # Top & Bottom inlay rim bands (always show 2-tone chamfered/rounded stripes on top & bottom bevels)
    _add_rim_with_optional_groove(s_rim_b, rim_b_face, 0.0, z_bot, "bottom", "rim_b")
    _add_rim_with_optional_groove(s_rim_b, rim_b_face, z_top, total_t, "top", "rim_b")
    _add_rim_with_optional_groove(s_rim_a, rim_a_face, 0.0, z_bot, "bottom", "rim_a")
    _add_rim_with_optional_groove(s_rim_a, rim_a_face, z_top, total_t, "top", "rim_a")
    _add(s_ring, inner_ring, 0.0, z_bot, "inner_ring")
    _add(s_ring, inner_ring, z_top, total_t, "inner_ring")

    # Middle core band [z_bot, z_top]:
    #   - "eco" (default): ONE continuous solid monolithic disc spanning 0 -> R (0 mid-layer swaps!)
    #   - "full": continuous interlocked solid core spanning 0 -> R - 0.95mm (2 walls inside edge!)
    #             while outer 0.95mm rim skin displays true full-height stripes AND keys into core.
    if rim_mode == "full" and rim_b is not None:
        core_outer_r = max(r_inner_rim + 1.0, radius - 0.90)
        core_base_disc = frame.buffer(-.9) if framed else _safe_poly(Point(0.0, 0.0).buffer(core_outer_r, resolution=48))
        if hole_poly is not None:
            core_base_disc = _safe_poly(_safe_diff(core_base_disc, hole_poly))
        if hole_boss is not None:
            core_base_disc = _safe_poly(_safe_diff(core_base_disc, hole_boss))
        rim_skin_zone = _safe_poly(_safe_diff(body_2d, core_base_disc))
        # Outer visible stripe skin on [radius-0.90, radius]
        rim_b_skin = _safe_poly(_safe_inter(rim_skin_zone, rim_b)) if rim_skin_zone is not None else None
        # Build TRUE trapezoidal dovetail anchors inside the solid core (narrow neck -> wider head!)
        # Physically locks every outer stripe into the core so it CANNOT pull out or shatter!
        dovetail_geoms: List[Polygon] = []
        r_neck_in = max(r_inner_rim - 0.1, core_outer_r - 0.55)
        r_head_in = max(r_inner_rim - 0.8, core_outer_r - 1.55)
        for poly_b in _iter_polys(rim_b_skin):
            if poly_b.area < 0.35:
                continue
            if framed:
                anchor = _safe_inter(poly_b.buffer(.5), core_base_disc)
                if anchor is not None:
                    dovetail_geoms.append(anchor)
                continue
            # Estimate angular span of this rim_b block
            angs = []
            for px, py in list(poly_b.exterior.coords)[:-1]:
                if math.hypot(px, py) >= core_outer_r - 0.15:
                    angs.append(math.degrees(math.atan2(py, px)))
            if len(angs) < 2:
                continue
            # Unwrap angles around mean vector
            vecs = [(math.cos(math.radians(a)), math.sin(math.radians(a))) for a in angs]
            mid_a = math.degrees(math.atan2(sum(v[1] for v in vecs), sum(v[0] for v in vecs)))
            diffs = [((a - mid_a + 180.0) % 360.0) - 180.0 for a in angs]
            half_span = max(3.0, min(18.0, max(abs(min(diffs)), abs(max(diffs))) * 0.68))
            a_neck = half_span * 0.72
            a_head = half_span * 1.18
            # Trapezoidal dovetail polygon: narrow at outer neck -> wide inside core!
            pts_dt = [
                (core_outer_r * math.cos(math.radians(mid_a - a_neck)), core_outer_r * math.sin(math.radians(mid_a - a_neck))),
                (r_neck_in * math.cos(math.radians(mid_a - a_neck)), r_neck_in * math.sin(math.radians(mid_a - a_neck))),
                (r_head_in * math.cos(math.radians(mid_a - a_head)), r_head_in * math.sin(math.radians(mid_a - a_head))),
                (r_head_in * math.cos(math.radians(mid_a + a_head)), r_head_in * math.sin(math.radians(mid_a + a_head))),
                (r_neck_in * math.cos(math.radians(mid_a + a_neck)), r_neck_in * math.sin(math.radians(mid_a + a_neck))),
                (core_outer_r * math.cos(math.radians(mid_a + a_neck)), core_outer_r * math.sin(math.radians(mid_a + a_neck))),
            ]
            dt_poly = _safe_poly(Polygon(pts_dt))
            if dt_poly is not None:
                if hole_boss is not None:
                    dt_poly = _safe_poly(_safe_diff(dt_poly, hole_boss))
                if dt_poly is not None:
                    dovetail_geoms.append(dt_poly)
        dovetail_union = _safe_poly(_safe_union(dovetail_geoms)) if dovetail_geoms else None
        # Ensure zero overlap with solid_core_2d & zero razor-needle outer spikes
        rim_b_cut = rim_b
        rim_a_skin = _safe_poly(_safe_diff(rim_skin_zone, rim_b_cut)) if (rim_skin_zone is not None and rim_b_cut is not None) else rim_skin_zone
        if hole_boss is not None:
            rim_a_skin = _safe_poly(_safe_union([g for g in (rim_a_skin, hole_boss) if g is not None]))
        solid_core_2d = _safe_poly(_safe_diff(core_base_disc, dovetail_union)) if dovetail_union is not None else core_base_disc
        rim_b_core = _safe_poly(_safe_union([g for g in (rim_b_skin, dovetail_union) if g is not None]))
        _add(s_rim_a, rim_a_skin, z_bot, z_top, "rim_a")
        _add(s_rim_b, rim_b_core, z_bot, z_top, "rim_b")
        core_diameter_mm = round(core_outer_r * 2.0, 1)
    else:
        # "eco": full edge-to-edge monolithic core spanning the ENTIRE chip cross-section!
        solid_core_2d = _safe_poly(_safe_diff(body_2d, hole_boss)) if hole_boss is not None else body_2d
        if hole_boss is not None:
            _add(s_rim_a, hole_boss, z_bot, z_top, "rim_a")
        core_diameter_mm = round(diameter, 1)

    # Cut optional internal cavity (NFC / Magnet / 1-Yuan Coin Counterweight) out of solid_core_2d
    if active_cav_d > 0.0 and active_cav_h > 0.0:
        cav_z0 = snap_to_layer(z_bot + 0.5 * ((z_top - z_bot) - active_cav_h), lh)
        cav_z1 = snap_to_layer(cav_z0 + active_cav_h, lh)
        cav_hole = Point(0.0, 0.0).buffer(active_cav_d * 0.5, resolution=40)
        if not solid_core_2d.contains(cav_hole.buffer(nozzle_mm)):
            raise ValueError("夹层与挂孔或边纹冲突，请改用外挂孔或更大直径")
        core_ring = _safe_poly(_safe_diff(solid_core_2d, cav_hole))
        _add(s_core, solid_core_2d, z_bot, cav_z0, "core")
        _add(s_core, core_ring, cav_z0, cav_z1, "core")
        _add(s_core, solid_core_2d, cav_z1, z_top, "core")
        nfc_pause_z = round(cav_z1, 2)
    else:
        _add(s_core, solid_core_2d, z_bot, z_top, "core")
        nfc_pause_z = None

    # --- Top (front) face center + graphics according to craft_mode ---
    if craft_mode == "emboss":
        # Flush inlay base + raised embossed top for tactile / filament-swap appeal
        _add_bg_with_optional_groove(s_base, front_bg, z_top, total_t, "top")
        for si, g in front_graphics.items():
            _add(si, g, z_top, total_t + relief_h, "__front")
        # Keep bottom face strictly flush on the print bed for perfect first-layer adhesion
        _add_bg_with_optional_groove(s_base, back_bg, 0.0, z_bot, "bottom")
        for si, g in back_graphics.items():
            _add(si, g, 0.0, z_bot, "__back")
    elif craft_mode == "deboss":
        # Carved recess on top (and optionally bottom shallow recess)
        deb_z_top = max(z_top + lh, total_t - relief_h)
        _add_bg_with_optional_groove(s_base, front_bg, z_top, total_t, "top")
        for si, g in front_graphics.items():
            _add(si, g, z_top, deb_z_top, "__front")
        deb_z_bot = min(z_bot - lh, relief_h)
        _add_bg_with_optional_groove(s_base, back_bg, 0.0, z_bot, "bottom")
        if deb_z_bot > 0.05:
            for si, g in back_graphics.items():
                _add(si, g, deb_z_bot, z_bot, "__back")
    else:
        # Flush inlay (default recommended — flat both sides, classic casino chip feel)
        _add_bg_with_optional_groove(s_base, front_bg, z_top, total_t, "top")
        for si, g in front_graphics.items():
            _add(si, g, z_top, total_t, "__front")
        _add_bg_with_optional_groove(s_base, back_bg, 0.0, z_bot, "bottom")
        for si, g in back_graphics.items():
            _add(si, g, 0.0, z_bot, "__back")

    # 4. Merge per slot & optionally tile multiple identical chips onto the plate
    single_slot_parts: Dict[int, Tuple[np.ndarray, np.ndarray]] = {}
    for si, pairs in slot_meshes.items():
        v, t = _merge_meshes(pairs)
        if len(t) > 0:
            single_slot_parts[si] = (v, t)

    colors = len({palette[si] for si in single_slot_parts})
    x0, y0, x1, y1 = outer_poly.bounds
    single_size = [round(x1 - x0, 2), round(y1 - y0, 2)]
    plate_runs, offsets = repeat_plan(outer_poly.bounds, plate_count, colors)
    fits_one = len(offsets) == plate_count
    plate_count = len(offsets)

    parts: Dict[str, Tuple[np.ndarray, np.ndarray]] = {}
    part_colors: Dict[str, str] = {}
    used_slots: List[int] = []

    for si in sorted(single_slot_parts.keys()):
        sv, st = single_slot_parts[si]
        if len(offsets) == 1:
            pv, pt = sv, st
        else:
            tiled: List[Tuple[np.ndarray, np.ndarray]] = []
            for placement in offsets:
                tiled.append((place_chip(sv, placement), st))
            pv, pt = _merge_meshes(tiled)
        pname = f"slot_{si + 1}"
        parts[pname] = (pv, pt)
        part_colors[pname] = palette[si]
        used_slots.append(si)

    all_v, all_t = _merge_meshes(list(parts.values()))
    if len(all_v) > 0:
        bmin = all_v.min(axis=0)
        bmax = all_v.max(axis=0)
        bbox = [round(float(bmax[0] - bmin[0]), 2), round(float(bmax[1] - bmin[1]), 2), round(float(bmax[2] - bmin[2]), 2)]
    else:
        bbox = [0.0, 0.0, 0.0]

    # Honest realistic filament swap & print time estimates (single-nozzle purge overhead!)
    n_bot_layers = max(1, int(round(z_bot / lh)))
    n_top_layers = max(1, int(round((total_t - z_top) / lh)))
    n_core_layers = max(0, int(round((z_top - z_bot) / lh)))
    bot_colors = {s_rim_a if rim_a else s_base, s_rim_b if rim_b else s_base, s_ring if inner_ring else s_base, s_base} | set(back_graphics.keys())
    top_colors = {s_rim_a if rim_a else s_base, s_rim_b if rim_b else s_base, s_ring if inner_ring else s_base, s_base} | set(front_graphics.keys())
    n_bot_colors = max(1, len(bot_colors))
    n_top_colors = max(1, len(top_colors))
    full_core_colors = {s_rim_a if rim_a else s_core, s_rim_b if rim_b else s_core, s_core}
    n_core_colors = 1 if rim_mode == "eco" else max(1, len(full_core_colors))
    extra_emboss_layers = max(0, int(round(relief_h / lh))) if craft_mode == "emboss" else 0

    eco_swaps = max(
        0,
        n_bot_layers * max(0, n_bot_colors - 1)
        + (1 if (n_core_layers > 0 and s_core not in bot_colors) else 0)
        + max(0, n_top_layers - 1) * max(0, n_top_colors - 1)
        + (1 if n_top_colors > 1 else 0),
    )
    full_swaps = max(
        0,
        n_bot_layers * max(0, n_bot_colors - 1)
        + n_core_layers * max(0, len(full_core_colors) - 1)
        + max(0, n_top_layers - 1) * max(0, n_top_colors - 1)
        + (1 if n_top_colors > 1 else 0),
    )
    est_swaps = eco_swaps if rim_mode == "eco" else full_swaps
    if extra_emboss_layers > 0 and len(front_graphics) > 0:
        est_swaps += 1

    print_est = estimate_print_metrics(parts, layer_height=lh)
    # ElegooSlicer 1.5.3.5, 40 mm PLA, flush eco, 1/4 copies, circle/plaque.
    # Per-layer colour changes scale with inks, not the number of copies.
    sampled = (nozzle_mm == .4 and abs(lh - .2) < .001 and craft_mode == "flush"
               and rim_mode == "eco" and cavity_mode == "none" and colors in (2, 3)
               and cfg.get("outline", "circle") in ("circle", "plaque")
               and abs(radius - 20) < .01 and abs(total_t - 3) < .01
               and abs(inlay_d - .8) < .01 and 1 <= plate_count <= 4)
    if sampled and n_bot_colors == n_top_colors == 3:
        est_swaps = eco_swaps = (n_bot_layers + n_top_layers) * 2
    flush_waste_g = round(est_swaps * (.54 if sampled else .45), 1)
    per_chip_waste_g = round(flush_waste_g / max(1, plate_count), 2)
    print_est["estimated_minutes"] = cc2_minutes(print_est["volume_cm3"], est_swaps, nozzle_mm, lh)
    if sampled:
        print_est["estimated_minutes"] = round(5 + 1.72 * print_est["volume_cm3"]
                                               + 1.85 * est_swaps + 5 * (plate_count - 1))
    print_est["swap_count"] = est_swaps
    print_est["eco_swaps"] = eco_swaps
    print_est["full_swaps"] = full_swaps
    print_est["flush_waste_g"] = flush_waste_g
    print_est["per_chip_waste_g"] = per_chip_waste_g
    # Rough finished chip weight (PLA solid + optional 1-yuan coin / steel washer / metal core)
    vol_g = print_est["weight_g"] / plate_count
    if cavity_mode == "coin":
        insert_g = 6.1
    elif cavity_mode in ("washer", "custom") and active_cav_d > 0 and active_cav_h > 0:
        # Steel washer (~78% fill due to center bore) vs solid metal slug (~7.8 g/cm3)
        fill_factor = 0.78 if cavity_mode == "washer" else 0.95
        insert_g = (math.pi * (active_cav_d * 0.5) ** 2 * active_cav_h / 1000.0) * 7.8 * fill_factor
    else:
        insert_g = 0.0
    print_est["single_chip_g"] = round(vol_g + insert_g, 1)
    print_est["total_filament_g"] = round(vol_g * plate_count + flush_waste_g, 1)

    # Bed fit check
    bed_size = 256.0
    bed_fit = (preview_batch or fits_one) and plate_fits(bbox, colors)

    # Check if similar colors exist across used slots
    def _hex_to_rgb(h: str) -> Tuple[int, int, int]:
        s = h.lstrip("#")
        if len(s) != 6:
            return (128, 128, 128)
        return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))

    similar_pairs: List[Dict[str, Any]] = []
    for i in range(len(used_slots)):
        for j in range(i + 1, len(used_slots)):
            sa, sb = used_slots[i], used_slots[j]
            ra, ga, ba = _hex_to_rgb(palette[sa])
            rb, gb, bb = _hex_to_rgb(palette[sb])
            dist = math.sqrt((ra - rb) ** 2 + (ga - gb) ** 2 + (ba - bb) ** 2)
            if dist < 28.0:
                similar_pairs.append({
                    "slot_a": sa,
                    "slot_b": sb,
                    "color_a": palette[sa],
                    "color_b": palette[sb],
                    "distance": round(dist, 1),
                })

    pause_layer = (int(round(nfc_pause_z / lh)) + 1) if nfc_pause_z is not None else None
    pause_z_top = round(nfc_pause_z + lh, 2) if nfc_pause_z is not None else None
    slicer_profile = {
        "bed_fit": bed_fit,
        "layer_height": lh,
        "initial_layer_print_height": lh,
        "nozzle_mm": nozzle_mm,
        "wall_generator": "arachne" if abs(nozzle_mm - 0.2) < 0.05 else "classic",
        "detect_thin_wall": 1 if abs(nozzle_mm - 0.2) < 0.05 else 0,
        "enable_support": 0,
        "brim_type": "no_brim",
        "sparse_infill_density": "100%",
        "sparse_infill_pattern": "zig-zag",
        "wall_loops": 3,
        "top_shell_layers": 5,
        "bottom_shell_layers": 5,
        "ironing_type": "no ironing",
        "back_plate_type": back_plate_type,
        "filament_color": palette[s_base],
        "filament_type": "PLA",
        "strand_width": 0.22 if abs(nozzle_mm - 0.2) < 0.05 else 0.60,
        "pause_z_mm": pause_z_top,
        "pause_layer": pause_layer,
        "cavity_mode": cavity_mode,
        "flush_into_infill": 0,  # safe default so dark swaps don't bleed under light tops
    }

    return {
        "verts": all_v,
        "tris": all_t,
        "parts": parts,
        "part_colors": part_colors,
        "slot_palette": [palette[si] for si in sorted(single_slot_parts.keys())],
        "used_slots": used_slots,
        "stats": {
            "triangle_count": int(len(all_t)),
            "single_size_mm": single_size,
            "used_colors": list(dict.fromkeys(part_colors.values())),
            "bbox_mm": bbox,
            "bed_size_mm": bed_size,
            "bed_fit": bed_fit,
            "plate_count": plate_count,
            "plate_runs": plate_runs,
            "chip_centers": [[round(float(ox), 2), round(float(oy), 2), round(float(radius), 2)] for ox, oy, _ in offsets],
            "safe_graphic_radius_mm": round(safe_r, 2),
            "r_inner_rim_mm": round(r_inner_rim, 2),
            "rim_mode": rim_mode,
            "core_diameter_mm": core_diameter_mm,
            "hole_reinforced": hole_reinforced,
            "hole_center_mm": list(hole_center) if hole_center else None,
            "hole_diameter_mm": round(hole_d, 2) if hole_poly is not None else 0.0,
            "part_runs": runs,
            "body_thickness_mm": round(total_t, 2),
            "core_z_mm": [round(z_bot, 2), round(z_top, 2)],
            "nfc_pause_z_mm": pause_z_top,
            "nfc_pause_layer": pause_layer,
            "cavity_diameter_mm": round(active_cav_d, 1),
            "cavity_height_mm": round(active_cav_h, 2),
            "cavity_mode": cavity_mode,
            "ironing_enabled": False,
            "back_plate_type": back_plate_type,
            "chamfer_mm": round(chamfer_mm, 2),
            "edge_profile": edge_profile,
            "inner_groove_mm": round(groove_d, 2),
            "inlay_depth_mm": round(inlay_d, 2),
            "color_count": len(used_slots),
            "n_bot_colors": n_bot_colors,
            "n_top_colors": n_top_colors,
            "similar_color_pairs": similar_pairs,
            "print_estimate": print_est,
            "slicer_profile": slicer_profile,
        },
        "slicer_profile": slicer_profile,
    }
