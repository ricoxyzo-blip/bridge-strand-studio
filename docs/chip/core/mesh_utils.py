"""
Watertight 3D mesh construction utilities, layer-snapping math, and binary STL export.
All units are in millimeters (mm), right-handed Z-up coordinate system (print bed at Z = 0).
"""
from __future__ import annotations
import struct
import math
import numpy as np
from typing import List, Tuple, Optional, Dict, Any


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


def make_centered_box(extents: Tuple[float, float, float]) -> Tuple[np.ndarray, np.ndarray]:
    """Create a watertight box centered at the origin with given (ex, ey, ez) extents."""
    ex, ey, ez = float(extents[0]), float(extents[1]), float(extents[2])
    return make_box(-ex * 0.5, ex * 0.5, -ey * 0.5, ey * 0.5, -ez * 0.5, ez * 0.5)


def rotate_verts(verts: np.ndarray, angle_rad: float, axis: Tuple[float, float, float]) -> np.ndarray:
    """Rotate (N, 3) vertices around an arbitrary axis through the origin (Rodrigues formula)."""
    if len(verts) == 0:
        return verts
    ax = np.asarray(axis, dtype=np.float64)
    norm = float(np.linalg.norm(ax))
    if norm < 1e-12:
        return verts.copy()
    kx, ky, kz = ax / norm
    c = math.cos(angle_rad)
    s = math.sin(angle_rad)
    t = 1.0 - c
    R = np.array([
        [t * kx * kx + c,      t * kx * ky - s * kz, t * kx * kz + s * ky],
        [t * kx * ky + s * kz, t * ky * ky + c,      t * ky * kz - s * kx],
        [t * kx * kz - s * ky, t * ky * kz + s * kx, t * kz * kz + c     ],
    ], dtype=np.float64)
    return verts @ R.T


def make_cylinder(radius: float, height: float, sections: int = 36) -> Tuple[np.ndarray, np.ndarray]:
    """Create a watertight Z-aligned cylinder centered at origin with outward normals."""
    n = max(8, int(sections))
    theta = np.linspace(0.0, 2.0 * math.pi, n, endpoint=False)
    cx = radius * np.cos(theta)
    cy = radius * np.sin(theta)
    hz = height * 0.5

    verts = np.zeros((2 * n + 2, 3), dtype=np.float64)
    verts[0:n, 0] = cx; verts[0:n, 1] = cy; verts[0:n, 2] = -hz
    verts[n:2*n, 0] = cx; verts[n:2*n, 1] = cy; verts[n:2*n, 2] = hz
    bot_c = 2 * n
    top_c = 2 * n + 1
    verts[bot_c] = [0.0, 0.0, -hz]
    verts[top_c] = [0.0, 0.0, hz]

    tris: List[List[int]] = []
    for i in range(n):
        j = (i + 1) % n
        # Side wall (outward)
        tris.append([i, j, n + j])
        tris.append([i, n + j, n + i])
        # Top cap (+Z)
        tris.append([top_c, n + i, n + j])
        # Bottom cap (-Z)
        tris.append([bot_c, j, i])
    return verts, np.array(tris, dtype=np.int32)


def make_uv_sphere(radius: float = 1.0, lat_segs: int = 20, lon_segs: int = 32) -> Tuple[np.ndarray, np.ndarray]:
    """Create a watertight unit/scaled UV sphere centered at origin with outward normals."""
    n_lat = max(6, int(lat_segs))
    n_lon = max(8, int(lon_segs))
    n_rings = n_lat - 1
    verts = np.zeros((2 + n_rings * n_lon, 3), dtype=np.float64)
    verts[0] = [0.0, 0.0, -radius]  # South pole
    verts[1] = [0.0, 0.0, radius]   # North pole

    theta = np.linspace(0.0, 2.0 * math.pi, n_lon, endpoint=False)
    cos_t = np.cos(theta)
    sin_t = np.sin(theta)
    for r in range(n_rings):
        phi = -0.5 * math.pi + math.pi * (r + 1) / n_lat
        rho = radius * math.cos(phi)
        z = radius * math.sin(phi)
        base = 2 + r * n_lon
        verts[base:base + n_lon, 0] = rho * cos_t
        verts[base:base + n_lon, 1] = rho * sin_t
        verts[base:base + n_lon, 2] = z

    tris: List[List[int]] = []
    # South pole cap (-Z outward)
    r0 = 2
    for i in range(n_lon):
        j = (i + 1) % n_lon
        tris.append([0, r0 + j, r0 + i])
    # Middle latitude bands
    for r in range(n_rings - 1):
        a = 2 + r * n_lon
        b = 2 + (r + 1) * n_lon
        for i in range(n_lon):
            j = (i + 1) % n_lon
            tris.append([a + i, a + j, b + j])
            tris.append([a + i, b + j, b + i])
    # North pole cap (+Z outward)
    rl = 2 + (n_rings - 1) * n_lon
    for i in range(n_lon):
        j = (i + 1) % n_lon
        tris.append([1, rl + i, rl + j])
    return verts, np.array(tris, dtype=np.int32)


def load_stl_bytes(data: bytes) -> Tuple[np.ndarray, np.ndarray]:
    """Pure-NumPy STL parser supporting both Binary and ASCII STL files."""
    if len(data) >= 84:
        n_tris = struct.unpack("<I", data[80:84])[0]
        if 84 + n_tris * 50 == len(data) and n_tris > 0:
            dt = np.dtype([
                ("normal", "<f4", (3,)),
                ("v0", "<f4", (3,)),
                ("v1", "<f4", (3,)),
                ("v2", "<f4", (3,)),
                ("attr", "<u2"),
            ])
            arr = np.frombuffer(data, dtype=dt, count=n_tris, offset=84)
            verts = np.empty((n_tris, 3, 3), dtype=np.float64)
            verts[:, 0, :] = arr["v0"]
            verts[:, 1, :] = arr["v1"]
            verts[:, 2, :] = arr["v2"]
            verts = verts.reshape(-1, 3)
            tris = np.arange(n_tris * 3, dtype=np.int32).reshape(-1, 3)
            return verts, tris

    # Fallback: ASCII STL
    pts = []
    for raw_line in data.decode("utf-8", errors="ignore").splitlines():
        s = raw_line.strip()
        if s.lower().startswith("vertex "):
            toks = s.split()
            if len(toks) >= 4:
                pts.append([float(toks[1]), float(toks[2]), float(toks[3])])
    n_tris = len(pts) // 3
    if n_tris == 0:
        raise ValueError("Invalid or empty STL file")
    verts = np.array(pts[:n_tris * 3], dtype=np.float64)
    tris = np.arange(n_tris * 3, dtype=np.int32).reshape(-1, 3)
    return verts, tris


def raycast_down_y(verts: np.ndarray, tris: np.ndarray, origins: np.ndarray) -> dict:
    """
    Exact vectorized pure-NumPy ray-triangle first-hit along -Y direction [0, -1, 0].
    Global AABB prefiltering + chunked vectorized barycentric intersection for fast Pyodide/CPU execution.
    Returns {ray_index: highest_hit_y} for all rays hitting any triangle at y <= origin_y.
    """
    if len(tris) == 0 or len(origins) == 0:
        return {}
    origins = np.asarray(origins, dtype=np.float64)
    ox_all = origins[:, 0]
    oy_all = origins[:, 1]
    oz_all = origins[:, 2]

    v0 = verts[tris[:, 0]]
    v1 = verts[tris[:, 1]]
    v2 = verts[tris[:, 2]]

    x0, y0, z0 = v0[:, 0], v0[:, 1], v0[:, 2]
    x1, y1, z1 = v1[:, 0], v1[:, 1], v1[:, 2]
    x2, y2, z2 = v2[:, 0], v2[:, 1], v2[:, 2]

    # Global ray-bundle AABB prefilter before determinant math
    min_x = np.minimum(np.minimum(x0, x1), x2) - 1e-7
    max_x = np.maximum(np.maximum(x0, x1), x2) + 1e-7
    min_z = np.minimum(np.minimum(z0, z1), z2) - 1e-7
    max_z = np.maximum(np.maximum(z0, z1), z2) + 1e-7
    min_y = np.minimum(np.minimum(y0, y1), y2)

    r_min_x, r_max_x = float(ox_all.min()), float(ox_all.max())
    r_min_z, r_max_z = float(oz_all.min()), float(oz_all.max())
    r_max_y = float(oy_all.max())

    e1x, e1z = x1 - x0, z1 - z0
    e2x, e2z = x2 - x0, z2 - z0
    det = e1x * e2z - e1z * e2x

    valid = (
        (np.abs(det) > 1e-12)
        & (max_x >= r_min_x)
        & (min_x <= r_max_x)
        & (max_z >= r_min_z)
        & (min_z <= r_max_z)
        & (min_y <= r_max_y + 1e-6)
    )
    if not np.any(valid):
        return {}

    x0, y0, z0 = x0[valid], y0[valid], z0[valid]
    y1, y2 = y1[valid], y2[valid]
    e1x, e1z = e1x[valid], e1z[valid]
    e2x, e2z = e2x[valid], e2z[valid]
    inv_det = 1.0 / det[valid]
    min_x, max_x = min_x[valid], max_x[valid]
    min_z, max_z = min_z[valid], max_z[valid]

    hits: Dict[int, float] = {}
    n_rays = len(origins)
    chunk_size = 128
    for start in range(0, n_rays, chunk_size):
        end = min(start + chunk_size, n_rays)
        ox = ox_all[start:end, None]
        oz = oz_all[start:end, None]
        in_box = (
            (ox >= min_x[None, :])
            & (ox <= max_x[None, :])
            & (oz >= min_z[None, :])
            & (oz <= max_z[None, :])
        )
        ri, ti = np.nonzero(in_box)
        if len(ri) == 0:
            continue
        r_abs = start + ri
        dx = ox_all[r_abs] - x0[ti]
        dz = oz_all[r_abs] - z0[ti]
        invd = inv_det[ti]
        u = (dx * e2z[ti] - dz * e2x[ti]) * invd
        v = (e1x[ti] * dz - e1z[ti] * dx) * invd
        inside = (u >= -1e-7) & (v >= -1e-7) & (u + v <= 1.0 + 1e-7)
        if not np.any(inside):
            continue
        ri_in = ri[inside]
        ti_in = ti[inside]
        ui = u[inside]
        vi = v[inside]
        y_hit = (1.0 - ui - vi) * y0[ti_in] + ui * y1[ti_in] + vi * y2[ti_in]
        below = y_hit <= oy_all[start + ri_in] + 1e-6
        if not np.any(below):
            continue
        local_max = np.full(end - start, -np.inf, dtype=np.float64)
        np.maximum.at(local_max, ri_in[below], y_hit[below])
        for idx_local in np.nonzero(np.isfinite(local_max))[0]:
            hits[int(start + idx_local)] = float(local_max[idx_local])
    return hits


def slice_mesh_segments(verts: np.ndarray, tris: np.ndarray, z: float) -> List[List[float]]:
    """Return 2D line segments [x1, y1, x2, y2] where mesh crosses plane Z (fully vectorized NumPy)."""
    if len(verts) == 0 or len(tris) == 0:
        return []
    z_arr = verts[:, 2]
    z0 = z_arr[tris[:, 0]]
    z1 = z_arr[tris[:, 1]]
    z2 = z_arr[tris[:, 2]]
    b0 = z0 < z
    b1 = z1 < z
    b2 = z2 < z
    cnt = b0.astype(np.int8) + b1.astype(np.int8) + b2.astype(np.int8)
    mask = (cnt == 1) | (cnt == 2)
    if not np.any(mask):
        return []

    t_hit = tris[mask]
    cnt_hit = cnt[mask]
    below_hit = np.stack([b0[mask], b1[mask], b2[mask]], axis=1)

    # Every crossing triangle has exactly 1 lone vertex on one side of plane Z and 2 on the other
    lone_is_below = (cnt_hit == 1)[:, None]
    lone_col = np.argmax(below_hit == lone_is_below, axis=1)
    rows = np.arange(len(t_hit))

    va = verts[t_hit[rows, lone_col]]
    vb = verts[t_hit[rows, (lone_col + 1) % 3]]
    vc = verts[t_hit[rows, (lone_col + 2) % 3]]

    za = va[:, 2]
    u1 = (z - za) / (vb[:, 2] - za)
    u2 = (z - za) / (vc[:, 2] - za)

    p1 = va[:, :2] + u1[:, None] * (vb[:, :2] - va[:, :2])
    p2 = va[:, :2] + u2[:, None] * (vc[:, :2] - va[:, :2])

    segs = np.round(np.hstack([p1, p2]), 3)
    return segs.tolist()


def compute_mesh_volume_mm3(verts: np.ndarray, tris: np.ndarray) -> float:
    """Compute exact enclosed volume (mm^3) of a watertight mesh via signed tetrahedra."""
    if len(verts) == 0 or len(tris) == 0:
        return 0.0
    v = np.asarray(verts, dtype=np.float64)
    t = np.asarray(tris, dtype=np.int32)
    origin = v[0]
    v0 = v[t[:, 0]] - origin
    v1 = v[t[:, 1]] - origin
    v2 = v[t[:, 2]] - origin
    signed_vol6 = float(np.einsum("ij,ij->i", v0, np.cross(v1, v2)).sum())
    return abs(signed_vol6) / 6.0


def estimate_print_metrics(
    parts_dict: Dict[str, Tuple[np.ndarray, np.ndarray]],
    layer_height: float = 0.20,
    strand_count: int = 0,
    bbox_mm: Optional[List[float]] = None,
) -> Dict[str, Any]:
    """
    Estimate PLA volume (cm^3), print weight (g), sacrificial waste (g), print duration (min),
    and build-plate compatibility from printable mesh parts (pure NumPy).
    """
    PLA_DENSITY = 1.24  # g/cm^3
    lh = max(0.08, float(layer_height or 0.20))

    total_vol_mm3 = 0.0
    total_weight_g = 0.0
    sacrificial_waste_g = 0.0
    solid_vol_mm3 = 0.0
    infill_vol_mm3 = 0.0
    strand_vol_mm3 = 0.0

    all_mins = []
    all_maxs = []

    for name, mesh_pair in (parts_dict or {}).items():
        if not mesh_pair or len(mesh_pair) < 2:
            continue
        pv, pt = mesh_pair[0], mesh_pair[1]
        if pv is None or pt is None or len(pv) == 0 or len(pt) == 0:
            continue
        vol_mm3 = compute_mesh_volume_mm3(pv, pt)
        total_vol_mm3 += vol_mm3
        all_mins.append(pv.min(axis=0))
        all_maxs.append(pv.max(axis=0))

        key = str(name).lower()
        if key.startswith("slot_"):
            fill_factor = 1.0
            solid_vol_mm3 += vol_mm3
        elif "strand" in key:
            fill_factor = 1.0
            strand_vol_mm3 += vol_mm3
        elif "sacrificial" in key:
            fill_factor = 1.0
            solid_vol_mm3 += vol_mm3
        elif "inner_mask" in key or "mask" in key:
            # Thin ~2mm curved shell: 2 wall loops from both faces -> ~90% solid material
            fill_factor = 0.90
            solid_vol_mm3 += vol_mm3 * fill_factor
        elif any(k in key for k in ("plug", "comb", "rod")):
            # Compact ergonomic styling tools (2 walls + 15% gyroid infill)
            fill_factor = 0.62
            infill_vol_mm3 += vol_mm3 * fill_factor
        else:
            # Bulk parts (frames, bases, subjects): 2 walls + top/bottom shells + 15% infill
            fill_factor = 0.48
            infill_vol_mm3 += vol_mm3 * fill_factor

        part_weight_g = (vol_mm3 * fill_factor / 1000.0) * PLA_DENSITY
        total_weight_g += part_weight_g
        if "sacrificial" in key:
            sacrificial_waste_g += part_weight_g

    if bbox_mm is not None and len(bbox_mm) >= 3:
        bx, by, bz = float(bbox_mm[0]), float(bbox_mm[1]), float(bbox_mm[2])
    elif all_mins:
        vmin = np.min(np.vstack(all_mins), axis=0)
        vmax = np.max(np.vstack(all_maxs), axis=0)
        bx, by, bz = float(vmax[0] - vmin[0]), float(vmax[1] - vmin[1]), float(vmax[2] - vmin[2])
    else:
        bx, by, bz = 0.0, 0.0, 0.0

    max_xy = max(bx, by)
    if max_xy <= 256.0 and bz <= 256.0:
        plate_fit = "Standard (256mm)"
    else:
        plate_fit = "Large (>256mm)"

    # Bambu/OrcaSlicer-calibrated volumetric rate model (mm^3/s) scaled by layer height
    lh_scale = (lh / 0.20) ** 0.72
    wall_rate = 9.5 * lh_scale
    infill_rate = 12.5 * lh_scale
    strand_rate = 4.2 * lh_scale

    extrude_sec = (
        solid_vol_mm3 / max(wall_rate, 0.5)
        + infill_vol_mm3 / max(infill_rate, 0.5)
        + strand_vol_mm3 / max(strand_rate, 0.4)
    )
    n_layers = bz / lh if bz > 0 else 0.0
    travel_and_layer_sec = float(strand_count) * 0.55 + n_layers * 1.1
    prep_sec = 240.0  # Heat-up, auto bed leveling, purge line (~4 min)
    estimated_minutes = max(5, int(round((extrude_sec + travel_and_layer_sec + prep_sec) / 60.0)))

    return {
        "volume_cm3": round(total_vol_mm3 / 1000.0, 2),
        "weight_g": round(total_weight_g, 1),
        "sacrificial_waste_g": round(sacrificial_waste_g, 1),
        "estimated_minutes": estimated_minutes,
        "plate_fit": plate_fit,
    }
