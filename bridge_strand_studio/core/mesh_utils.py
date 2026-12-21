"""
Watertight 3D mesh construction utilities, layer-snapping math, and binary STL export.
All units are in millimeters (mm), right-handed Z-up coordinate system (print bed at Z = 0).
"""
from __future__ import annotations
import struct
import math
import numpy as np
from typing import List, Tuple, Optional


def snap_to_layer(z: float, layer_height: float, first_layer_height: float | None = None) -> float:
    """Snap a Z coordinate strictly onto the slicer layer grid."""
    h0 = first_layer_height if first_layer_height is not None else layer_height
    if z <= h0 * 0.5:
        return 0.0
    k = max(0, round((z - h0) / layer_height))
    return round(h0 + k * layer_height, 6)


def snap_pitch(pitch: float, layer_height: float) -> float:
    """Snap a vertical pitch to an exact integer multiple of layer_height."""
    steps = max(2, round(pitch / layer_height))
    return round(steps * layer_height, 6)


def make_box(xmin: float, xmax: float, ymin: float, ymax: float, zmin: float, zmax: float) -> Tuple[np.ndarray, np.ndarray]:
    """Create a watertight axis-aligned box with outward-facing CCW normals."""
    verts = np.array([
        [xmin, ymin, zmin], [xmax, ymin, zmin], [xmax, ymax, zmin], [xmin, ymax, zmin],
        [xmin, ymin, zmax], [xmax, ymin, zmax], [xmax, ymax, zmax], [xmin, ymax, zmax],
    ], dtype=np.float64)
    tris = np.array([
        [0, 2, 1], [0, 3, 2],  # bottom (-Z)
        [4, 5, 6], [4, 6, 7],  # top (+Z)
        [0, 1, 5], [0, 5, 4],  # front (-Y)
        [2, 3, 7], [2, 7, 6],  # back (+Y)
        [1, 2, 6], [1, 6, 5],  # right (+X)
        [3, 0, 4], [3, 4, 7],  # left (-X)
    ], dtype=np.int32)
    return verts, tris


def make_oriented_beam(
    p0: Tuple[float, float],
    p1: Tuple[float, float],
    width: float,
    zmin: float,
    zmax: float,
) -> Tuple[np.ndarray, np.ndarray]:
    """
    Create a watertight horizontal rectangular beam in XY from p0 to p1,
    extruded from zmin to zmax, with exact lateral width.
    """
    x0, y0 = p0
    x1, y1 = p1
    dx, dy = x1 - x0, y1 - y0
    length = math.hypot(dx, dy)
    if length < 1e-6:
        return np.zeros((0, 3), dtype=np.float64), np.zeros((0, 3), dtype=np.int32)
    nx, ny = -dy / length, dx / length
    hw = width * 0.5

    # 4 corners in XY (CCW order: p0-right, p1-right, p1-left, p0-left)
    c0 = (x0 - nx * hw, y0 - ny * hw)
    c1 = (x1 - nx * hw, y1 - ny * hw)
    c2 = (x1 + nx * hw, y1 + ny * hw)
    c3 = (x0 + nx * hw, y0 + ny * hw)

    verts = np.array([
        [c0[0], c0[1], zmin], [c1[0], c1[1], zmin], [c2[0], c2[1], zmin], [c3[0], c3[1], zmin],
        [c0[0], c0[1], zmax], [c1[0], c1[1], zmax], [c2[0], c2[1], zmax], [c3[0], c3[1], zmax],
    ], dtype=np.float64)
    tris = np.array([
        [0, 2, 1], [0, 3, 2],
        [4, 5, 6], [4, 6, 7],
        [0, 1, 5], [0, 5, 4],
        [2, 3, 7], [2, 7, 6],
        [1, 2, 6], [1, 6, 5],
        [3, 0, 4], [3, 4, 7],
    ], dtype=np.int32)
    return verts, tris


def make_beams_batch(
    starts: np.ndarray,
    ends: np.ndarray,
    width: float,
    zmins: np.ndarray,
    zmaxs: np.ndarray,
) -> Tuple[np.ndarray, np.ndarray]:
    """
    Vectorized batch creation of N horizontal rectangular beams.
    starts, ends: (N, 2) float64 arrays.
    zmins, zmaxs: (N,) float64 arrays.
    """
    n = len(starts)
    if n == 0:
        return np.zeros((0, 3), dtype=np.float64), np.zeros((0, 3), dtype=np.int32)

    d = ends - starts
    lengths = np.linalg.norm(d, axis=1, keepdims=True)
    valid = (lengths[:, 0] > 1e-6)
    starts, ends, d, lengths = starts[valid], ends[valid], d[valid], lengths[valid]
    zmins, zmaxs = zmins[valid], zmaxs[valid]
    n = len(starts)
    if n == 0:
        return np.zeros((0, 3), dtype=np.float64), np.zeros((0, 3), dtype=np.int32)

    # Left normal (-dy, dx) / L
    nx = -d[:, 1:2] / lengths
    ny = d[:, 0:1] / lengths
    norm = np.concatenate([nx, ny], axis=1) * (width * 0.5)

    c0 = starts - norm
    c1 = ends - norm
    c2 = ends + norm
    c3 = starts + norm

    # Build (N, 8, 3) vertices
    verts = np.empty((n, 8, 3), dtype=np.float64)
    verts[:, 0, :2] = c0; verts[:, 0, 2] = zmins
    verts[:, 1, :2] = c1; verts[:, 1, 2] = zmins
    verts[:, 2, :2] = c2; verts[:, 2, 2] = zmins
    verts[:, 3, :2] = c3; verts[:, 3, 2] = zmins
    verts[:, 4, :2] = c0; verts[:, 4, 2] = zmaxs
    verts[:, 5, :2] = c1; verts[:, 5, 2] = zmaxs
    verts[:, 6, :2] = c2; verts[:, 6, 2] = zmaxs
    verts[:, 7, :2] = c3; verts[:, 7, 2] = zmaxs
    verts = verts.reshape(-1, 3)

    base_tris = np.array([
        [0, 2, 1], [0, 3, 2],
        [4, 5, 6], [4, 6, 7],
        [0, 1, 5], [0, 5, 4],
        [2, 3, 7], [2, 7, 6],
        [1, 2, 6], [1, 6, 5],
        [3, 0, 4], [3, 4, 7],
    ], dtype=np.int32)
    offsets = (np.arange(n, dtype=np.int32) * 8)[:, None, None]
    tris = (base_tris[None, :, :] + offsets).reshape(-1, 3)
    return verts, tris


def make_curved_strip_wall(
    inner_pts: np.ndarray,
    outer_pts: np.ndarray,
    zmin: float,
    zmax: float,
    closed: bool = False,
) -> Tuple[np.ndarray, np.ndarray]:
    """
    Create a watertight extruded wall strip from matching inner and outer 2D polylines.
    inner_pts, outer_pts: (M, 2) ordered CCW around the wall center (so outer is to the right of forward dir,
    or inner->outer->next_outer->next_inner is CCW from top).
    We automatically verify/fix winding so normals always point outward!
    """
    m = len(inner_pts)
    if m < 2:
        return np.zeros((0, 3), dtype=np.float64), np.zeros((0, 3), dtype=np.int32)

    # Check orientation of first quad (inner[0], outer[0], outer[1], inner[1]) in XY
    a, b, c = inner_pts[0], outer_pts[0], outer_pts[1]
    cross_z = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    if cross_z < 0:
        inner_pts = inner_pts[::-1]
        outer_pts = outer_pts[::-1]

    # Vertices: 0..m-1 inner bot, m..2m-1 outer bot, 2m..3m-1 inner top, 3m..4m-1 outer top
    verts = np.zeros((4 * m, 3), dtype=np.float64)
    verts[0:m, :2] = inner_pts; verts[0:m, 2] = zmin
    verts[m:2*m, :2] = outer_pts; verts[m:2*m, 2] = zmin
    verts[2*m:3*m, :2] = inner_pts; verts[2*m:3*m, 2] = zmax
    verts[3*m:4*m, :2] = outer_pts; verts[3*m:4*m, 2] = zmax

    tris: List[List[int]] = []
    seg_count = m if closed else m - 1
    for i in range(seg_count):
        j = (i + 1) % m
        ib0, ib1 = i, j
        ob0, ob1 = m + i, m + j
        it0, it1 = 2 * m + i, 2 * m + j
        ot0, ot1 = 3 * m + i, 3 * m + j

        # Top (+Z): CCW is (it0, ot0, ot1, it1)
        tris.append([it0, ot0, ot1])
        tris.append([it0, ot1, it1])
        # Bottom (-Z): CW from top is (ib0, ib1, ob1, ob0)
        tris.append([ib0, ib1, ob1])
        tris.append([ib0, ob1, ob0])
        # Outer face (outward normal): (ob0, ob1, ot1, ot0) -> wait check cross!
        # Since (it0->ot0) x (ot0->ot1) is +Z, outer side normal points along (it0->ot0).
        # Going ob0 -> ob1 -> ot1 has (ob1-ob0) x (ot1-ob1) pointing RIGHT of forward = outward!
        # Let's verify: forward = (+y), outward = (+x), up = (+z).
        # (0,1,0) x (0,0,1) = (+1, 0, 0) = outward! YES!
        tris.append([ob0, ob1, ot1])
        tris.append([ob0, ot1, ot0])
        # Inner face (inward normal = -outward): (ib0, it0, it1, ib1)
        tris.append([ib0, it0, it1])
        tris.append([ib0, it1, ib1])

    if not closed:
        # Start cap at i=0: normal points -forward -> (ib0, ob0, ot0, it0)
        # Check: (ob0-ib0)=(+x), (ot0-ob0)=(+z) => (+x)x(+z) = (-y) = -forward! YES!
        tris.append([0, m, 3 * m])
        tris.append([0, 3 * m, 2 * m])
        # End cap at i=m-1: normal points +forward -> (ib_e, it_e, ot_e, ob_e)
        e = m - 1
        tris.append([e, 2 * m + e, 3 * m + e])
        tris.append([e, 3 * m + e, m + e])

    return verts, np.array(tris, dtype=np.int32)


def merge_meshes(parts: List[Tuple[np.ndarray, np.ndarray]]) -> Tuple[np.ndarray, np.ndarray]:
    """Concatenate multiple (verts, tris) meshes into a single mesh."""
    v_list = []
    t_list = []
    offset = 0
    for v, t in parts:
        if len(v) == 0 or len(t) == 0:
            continue
        v_list.append(np.asarray(v, dtype=np.float64))
        t_list.append(np.asarray(t, dtype=np.int32) + offset)
        offset += len(v)
    if not v_list:
        return np.zeros((0, 3), dtype=np.float64), np.zeros((0, 3), dtype=np.int32)
    return np.vstack(v_list), np.vstack(t_list)


def transform_mesh(verts: np.ndarray, matrix_4x4: np.ndarray) -> np.ndarray:
    """Apply a 4x4 affine transform to (N, 3) vertices."""
    if len(verts) == 0:
        return verts
    ones = np.ones((len(verts), 1), dtype=np.float64)
    hom = np.hstack([verts, ones])
    out = hom @ matrix_4x4.T
    return out[:, :3]


def place_on_bed(verts: np.ndarray, center_xy: bool = True) -> np.ndarray:
    """Translate vertices so Z_min = 0.0 and optionally center X and Y around 0."""
    if len(verts) == 0:
        return verts
    v = verts.copy()
    vmin = v.min(axis=0)
    vmax = v.max(axis=0)
    if center_xy:
        v[:, 0] -= 0.5 * (vmin[0] + vmax[0])
        v[:, 1] -= 0.5 * (vmin[1] + vmax[1])
    v[:, 2] -= vmin[2]
    return v


def write_binary_stl(filepath: str, verts: np.ndarray, tris: np.ndarray, header_text: str = "Bridge-Strand Studio") -> int:
    """Write a fast binary STL file with computed face normals. Returns triangle count."""
    v0 = verts[tris[:, 0]]
    v1 = verts[tris[:, 1]]
    v2 = verts[tris[:, 2]]
    normals = np.cross(v1 - v0, v2 - v0)
    norms = np.linalg.norm(normals, axis=1, keepdims=True)
    normals = np.divide(normals, np.maximum(norms, 1e-12))

    dt = np.dtype([
        ("normal", "<f4", (3,)),
        ("v0", "<f4", (3,)),
        ("v1", "<f4", (3,)),
        ("v2", "<f4", (3,)),
        ("attr", "<u2"),
    ])
    arr = np.empty(len(tris), dtype=dt)
    arr["normal"] = normals.astype(np.float32)
    arr["v0"] = v0.astype(np.float32)
    arr["v1"] = v1.astype(np.float32)
    arr["v2"] = v2.astype(np.float32)
    arr["attr"] = 0

    hdr = header_text.encode("ascii", errors="ignore")[:80].ljust(80, b"\x00")
    with open(filepath, "wb") as f:
        f.write(hdr)
        f.write(struct.pack("<I", len(tris)))
        f.write(arr.tobytes())
    return len(tris)


def mesh_to_stl_bytes(verts: np.ndarray, tris: np.ndarray, header_text: str = "Bridge-Strand Studio") -> bytes:
    """Serialize mesh directly to binary STL bytes in memory."""
    v0 = verts[tris[:, 0]]
    v1 = verts[tris[:, 1]]
    v2 = verts[tris[:, 2]]
    normals = np.cross(v1 - v0, v2 - v0)
    norms = np.linalg.norm(normals, axis=1, keepdims=True)
    normals = np.divide(normals, np.maximum(norms, 1e-12))

    dt = np.dtype([
        ("normal", "<f4", (3,)),
        ("v0", "<f4", (3,)),
        ("v1", "<f4", (3,)),
        ("v2", "<f4", (3,)),
        ("attr", "<u2"),
    ])
    arr = np.empty(len(tris), dtype=dt)
    arr["normal"] = normals.astype(np.float32)
    arr["v0"] = v0.astype(np.float32)
    arr["v1"] = v1.astype(np.float32)
    arr["v2"] = v2.astype(np.float32)
    arr["attr"] = 0

    hdr = header_text.encode("ascii", errors="ignore")[:80].ljust(80, b"\x00")
    return hdr + struct.pack("<I", len(tris)) + arr.tobytes()


def slice_mesh_segments(verts: np.ndarray, tris: np.ndarray, z: float) -> List[List[float]]:
    """Return 2D line segments [x1, y1, x2, y2] where mesh crosses plane Z."""
    z0 = verts[tris[:, 0], 2]
    z1 = verts[tris[:, 1], 2]
    z2 = verts[tris[:, 2], 2]
    below = np.stack([z0 < z, z1 < z, z2 < z], axis=1)
    cnt = below.sum(axis=1)
    idx = np.where((cnt == 1) | (cnt == 2))[0]
    segs = []
    for i in idx:
        tv = verts[tris[i]]
        pts = []
        for a, b in ((0, 1), (1, 2), (2, 0)):
            za, zb = tv[a, 2], tv[b, 2]
            if (za < z) != (zb < z):
                u = (z - za) / (zb - za)
                pts.append((tv[a, 0] + u * (tv[b, 0] - tv[a, 0]), tv[a, 1] + u * (tv[b, 1] - tv[a, 1])))
        if len(pts) == 2:
            segs.append([round(float(pts[0][0]), 3), round(float(pts[0][1]), 3),
                         round(float(pts[1][0]), 3), round(float(pts[1][1]), 3)])
    return segs
