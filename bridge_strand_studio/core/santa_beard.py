"""
Engine 1: Wearable Full-Jawline Santa Claus Beard Generator (Mode A: Sacrificial Wall + Bridge Strands).

Ergonomic Wearable Upgrades:
- Top-Rear Ear-Loop Eyelet Tabs: Positioned right at the upper-rear corner of each sideburn
  directly in front of the ears (pulls upward & backward like an ergonomic mask ear-loop so the
  mustache stays snug under the nose without sliding down; kept completely clear of hair strands!).
- Skin-Friendly Comfort Inner Surface:
  * Smooth 3-step inner edge chamfer/bevel around the mouth cutout, nose-base relief curve,
    cheekbones, and sideburns so hard PLA edges NEVER scratch lips or facial skin!
  * Gentle philtrum/nose-base dip at top center so it sits comfortably beneath the nose.
  * Guaranteed >= 0.8mm completely sealed, silky-smooth inner skin-facing surface (zero strand tips
    ever poke through the inside!).
- True U-shaped semi-elliptical full jawline wrapping all the way back to the ears, 100% support-free
  (rear jawline sweeps up at <=43 deg; 45-deg self-supporting Gothic mustache mouth arch; teardrop eyelets).
- Pre-swept 16-deg upper-lip Santa mustache + sculpted chin-to-sideburn hair length profile.
"""
from __future__ import annotations
import math
import numpy as np
from dataclasses import dataclass, asdict
from typing import Dict, Any, Tuple, List
import shapely
from shapely.geometry import Polygon, Point, box
from shapely.ops import snap as shapely_snap
from shapely.prepared import prep

from .mesh_utils import (
    snap_to_layer,
    snap_pitch,
    make_beams_batch,
    make_curved_strip_wall,
    merge_meshes,
    estimate_print_metrics,
)
from .head_and_styling import (
    generate_mannequin_head,
    generate_styled_santa_strands,
    generate_santa_hat_preview,
)
from .ear_hook import generate_ear_hook_preview


@dataclass
class SantaBeardParams:
    # Beard style preset: "santa" | "mustache" | "goatee" | "viking" | "stubble"
    beard_style: str = "santa"
    # Mounting method: "ear_loop" | "tape_strip" (removes ear tabs for invisible skin-tape mounting)
    mount_style: str = "ear_loop"

    # True anatomical U-shaped elliptical jawline dimensions (mm)
    jaw_width: float = 136.0           # Inner width between left & right sideburns at ears (adult ~136, kids ~114)
    jaw_depth: float = 82.0            # Inner depth from ear-front back edge (y=0) to chin front (y=jaw_depth)
    wrap_angle_deg: float = 88.0       # Ellipse wrap half-angle (88 deg reaches all the way back to ears!)
    total_height: float = 84.0         # Chin bottom (Z=0) to under-nose height
    sideburn_bottom_z: float = 34.0    # Bottom of rear sideburn under ear (sweeps up at <=43 deg -> support-free!)
    sideburn_top_z: float = 72.0       # Top of cheek/sideburn line running straight back to ear
    inner_wall_thickness: float = 2.0  # Comfortable rigid shell (allows 0.6mm smooth skin-side comfort bevel!)
    comfort_edge_bevel: bool = True    # Chamfer/round the skin-facing inner edges around mouth & face rim!

    # Mouth cutout & Mustache (mm)
    mouth_enabled: bool = True
    mouth_half_width: float = 23.0     # Generous 46mm wide smiling mouth opening for speaking & breathing
    mouth_bottom_z: float = 39.0       # Lower lip Z height
    mouth_top_z: float = 64.0          # Peak of 45-deg self-supporting mustache arch
    pre_sweep_mustache: bool = True    # Pre-angle upper-lip strands outward ~16 deg + center philtrum part!

    # Top-Rear Ear-Loop Eyelet Tabs (positioned right at upper-rear sideburn corner in front of ears!)
    strap_holes: bool = True
    strap_hole_radius: float = 2.8     # 5.6mm teardrop hole for standard mask elastic cord / ribbon

    # Beard hair length profile (mm)
    beard_length_center: float = 42.0  # Longest lush Santa chin beard
    beard_length_cheek: float = 18.0   # Tapered natural sideburn length at ears

    # Strand engineering specs (mm)
    layer_height: float = 0.20
    strand_width: float = 0.60         # 0.60mm = Classic & Arachne universal; 0.40mm = Arachne ultra-fine
    strand_height: float = 0.20        # Exact 1 layer height
    z_pitch: float = 1.40              # Vertical pitch (snapped to integer multiple of layer_height)
    xy_pitch_inner: float = 2.40       # Strand spacing along inner jawline arc
    stagger_layers: bool = True        # Alternate half-pitch shift between Z layers for 2x fullness!
    mustache_dense: bool = True        # Extra dense upper-lip mustache

    # Sacrificial wall specs (mm)
    sacrificial_wall_thickness: float = 0.65
    sacrificial_foot_brim: bool = True
    sacrificial_foot_width: float = 3.2

    # Optional snap-fit lower chin beard extension curtain (printed separately, 0 glue, 0 support!)
    enable_extension: bool = False
    extension_length: float = 58.0


class EllipticalJawCurve:
    """
    Smooth U-shaped elliptical jawline curve parameterized by exact arc length s in [-S_max, +S_max]:
      x(phi) = a * sin(phi)
      y(phi) = b * cos(phi)
    """
    def __init__(self, jaw_width: float, jaw_depth: float, wrap_angle_deg: float):
        self.a = jaw_width * 0.5
        self.b = jaw_depth
        self.wrap_rad = math.radians(min(max(wrap_angle_deg, 45.0), 95.0))

        n = 1001
        self._phis = np.linspace(-self.wrap_rad, self.wrap_rad, n)
        xs = self.a * np.sin(self._phis)
        ys = self.b * np.cos(self._phis)
        ds = np.hypot(np.diff(xs), np.diff(ys))
        s_cum = np.concatenate([[0.0], np.cumsum(ds)])
        self._ss = s_cum - s_cum[n // 2]
        self.s_max = float(self._ss[-1])

    def phi_from_s(self, s: np.ndarray | float) -> np.ndarray:
        return np.interp(s, self._ss, self._phis)

    def eval_phi(self, phi: np.ndarray) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        sin_p = np.sin(phi)
        cos_p = np.cos(phi)
        x = self.a * sin_p
        y = self.b * cos_p
        nx = self.b * sin_p
        ny = self.a * cos_p
        nl = np.maximum(np.hypot(nx, ny), 1e-12)
        return x, y, nx / nl, ny / nl

    def eval_s(self, s: np.ndarray) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        """
        Evaluate (x, y, nx, ny) at arc length s.
        For |s| > s_max (e.g. rear ear-loop tab protruding slightly past sideburn), smoothly extrapolate
        linearly along the exact end tangent instead of clamping! Prevents squashing/tearing ear tabs!
        """
        s_arr = np.asarray(s, dtype=np.float64)
        s_clamped = np.clip(s_arr, -self.s_max, self.s_max)
        phi = self.phi_from_s(s_clamped)
        x, y, nx, ny = self.eval_phi(phi)

        # Unit tangent along +s direction is (ny, -nx)
        # (Check at phi=0: n=(0,1) -> t=(1,0)=+X; at phi=+pi/2: n=(1,0) -> t=(0,-1)=-Y backward!)
        excess_pos = np.maximum(0.0, s_arr - self.s_max)
        excess_neg = np.minimum(0.0, s_arr + self.s_max)
        excess = excess_pos + excess_neg
        if np.any(excess != 0.0):
            tx = ny
            ty = -nx
            x = x + excess * tx
            y = y + excess * ty
        return x, y, nx, ny


def _beard_length_at_phi(phi: np.ndarray | float, p: SantaBeardParams) -> np.ndarray | float:
    style = getattr(p, "beard_style", "santa") or "santa"
    wrap_rad = math.radians(max(p.wrap_angle_deg, 10.0))
    u = np.minimum(1.0, np.abs(phi) / wrap_rad)
    blend = 0.5 * (1.0 + np.cos(math.pi * u))
    if style == "mustache":
        # Handlebar flare: fuller mid-wings (|u| ~ 0.35..0.75), slightly shorter right at center philtrum
        wing = np.exp(-(((u - 0.52) / 0.30) ** 2))
        base = p.beard_length_cheek + (p.beard_length_center - p.beard_length_cheek) * (0.35 + 0.65 * wing)
        return np.maximum(8.0, base)
    if style == "goatee":
        # Steeply pointed center chin tuft tapering sharply toward narrow sides
        return p.beard_length_cheek + (p.beard_length_center - p.beard_length_cheek) * (blend ** 2.15)
    if style == "viking":
        # Twin braided tail peaks flanking a center part (|u| ~ 0.24)
        twin = 0.16 * np.exp(-(((u - 0.24) / 0.16) ** 2))
        return p.beard_length_cheek + (p.beard_length_center - p.beard_length_cheek) * np.minimum(1.08, (blend ** 0.95) + twin)
    if style == "stubble":
        # Crisp, even short-trimmed full jawline stubble
        return p.beard_length_cheek + (p.beard_length_center - p.beard_length_cheek) * (blend ** 0.70)
    return p.beard_length_cheek + (p.beard_length_center - p.beard_length_cheek) * (blend ** 1.05)


def _build_mouth_polygon_sz(p: SantaBeardParams) -> Polygon | None:
    """Build the smooth 45-deg self-supporting Gothic mustache mouth cutout in (s, z) coordinates."""
    if not p.mouth_enabled:
        return None
    s_mw = p.mouth_half_width
    z_bot_c = p.mouth_bottom_z
    z_corner = z_bot_c + 6.0
    z_peak = max(p.mouth_top_z, z_corner + s_mw * 0.92)
    z_peak = min(z_peak, p.total_height - 10.5)

    mouth_pts: List[Tuple[float, float]] = []
    for k in range(33):
        u = -1.0 + 2.0 * (k / 32.0)
        mouth_pts.append((u * s_mw, z_bot_c + (z_corner - z_bot_c) * (u * u)))
    for k in range(1, 25):
        t = k / 24.0
        mouth_pts.append((s_mw * (1.0 - t), z_corner + (z_peak - z_corner) * (t ** 0.92)))
    for k in range(1, 24):
        t = k / 24.0
        mouth_pts.append((-s_mw * t, z_corner + (z_peak - z_corner) * ((1.0 - t) ** 0.92)))

    mouth_poly = Polygon(mouth_pts).buffer(-2.2, join_style=1).buffer(2.2, join_style=1, quad_segs=14)
    return None if mouth_poly.is_empty else mouth_poly


def _build_mask_polygon_sz(p: SantaBeardParams, curve: EllipticalJawCurve) -> Tuple[Polygon, Tuple[float, float]]:
    """
    Build the exact CAD-smooth 2D unwrapped full-jawline mask polygon in 1:1 metric (s, z) coordinates.
    Returns (poly, (eyelet_s, eyelet_z)) so ear-loop preview cords connect to the EXACT eyelet center!
    """
    s_max = curve.s_max
    style = getattr(p, "beard_style", "santa") or "santa"
    if style == "mustache":
        # Pure upper-lip sculpted wing banner lying 100% flat on Z=0 (zero chin coverage, support-free!)
        # Gentle downward smile center rim and raised outer handlebar wing tips
        def z_top_m(s: float) -> float:
            a_s = abs(s)
            u = min(1.0, a_s / max(s_max, 1.0))
            philtrum = 2.4 * math.exp(-((a_s / 10.0) ** 2))
            cheek_drop = 6.0 * (u ** 1.8)
            return max(12.0, p.total_height - philtrum - cheek_drop)

        outer_pts_m: List[Tuple[float, float]] = [(-s_max * 0.92, 0.0), (s_max * 0.92, 0.0)]
        # Smooth angled wings up to rear elastic tabs (<=43 deg support-free!)
        outer_pts_m.append((s_max, min(6.5, p.total_height * 0.25)))
        z_ear_m = z_top_m(s_max)
        outer_pts_m.append((s_max, max(8.0, z_ear_m - 3.5)))
        for k in range(81):
            u = 1.0 - 2.0 * (k / 80.0)
            s = u * s_max
            zt = z_top_m(s)
            ed = s_max - abs(s)
            if ed < 3.5:
                d = (3.5 - ed) / 3.5
                zt -= 3.5 * (1.0 - math.sqrt(max(0.0, 1.0 - d * d)))
            outer_pts_m.append((s, zt))
        outer_pts_m.append((-s_max, min(6.5, p.total_height * 0.25)))
        poly = Polygon(outer_pts_m).buffer(0)

        eyelet_s = s_max - 3.0
        eyelet_z = max(8.0, z_ear_m * 0.52)
        use_ears = p.strap_holes and p.strap_hole_radius >= 1.0 and (getattr(p, "mount_style", "ear_loop") != "tape_strip")
        if use_ears:
            r = min(p.strap_hole_radius, 2.5)
            ring_wall = 3.2
            eyelet_s = s_max + 0.5
            eyelet_z = min(z_ear_m - r - ring_wall * 0.8, max(r + ring_wall * 0.8 + 1.0, z_ear_m * 0.55))
            r_boss = r + ring_wall
            for sign in (-1.0, 1.0):
                cx = sign * eyelet_s
                td_pts = [(cx + r * math.cos(math.radians(135.0 + 270.0 * (k / 36.0))), eyelet_z + r * math.sin(math.radians(135.0 + 270.0 * (k / 36.0)))) for k in range(37)]
                td_pts.append((cx, eyelet_z + r * math.sqrt(2.0)))
                td_poly = Polygon(td_pts).buffer(0)
                boss_poly = td_poly.buffer(ring_wall, join_style=1, quad_segs=16)
                poly = poly.union(boss_poly).difference(td_poly)
        poly = poly.simplify(0.015, preserve_topology=True).buffer(0)
        if poly.geom_type == "MultiPolygon":
            poly = max(poly.geoms, key=lambda g: g.area)
        return poly, (eyelet_s, eyelet_z)

    eff_sb_top = min(p.sideburn_top_z, p.total_height - 10.0)
    z_sb_bot = max(0.0, min(p.sideburn_bottom_z, eff_sb_top - 18.0))
    s_bevel_run = z_sb_bot * 0.90
    s_flat = max(24.0, s_max - s_bevel_run)

    # Ergonomic top contour:
    # - Gentle nose-base comfort relief dip right at center philtrum (s=0)
    # - Smooth cheek line sweeping cleanly back to eff_sb_top at ears (never exceeds total_height!)
    def z_top_at(s: float) -> float:
        a_s = abs(s)
        u = min(1.0, a_s / 52.0)
        sm = u * u * (3.0 - 2.0 * u)
        temple_lift = 2.5 * max(0.0, (a_s - 55.0) / max(s_max - 55.0, 1.0)) ** 1.35
        nose_relief = 2.8 * math.exp(-((a_s / 13.0) ** 2))
        return min(p.total_height, p.total_height - nose_relief - (p.total_height - eff_sb_top) * sm + temple_lift)

    outer_pts: List[Tuple[float, float]] = [(-s_flat, 0.0), (s_flat, 0.0)]

    # Right rear jawline sweep at <=43 deg (100% support-free!)
    if s_max > s_flat + 0.5 and z_sb_bot > 0.5:
        for k in range(1, 21):
            t = k / 20.0
            p0 = (s_flat, 0.0)
            p1 = (s_flat + (s_max - s_flat) * 0.52, z_sb_bot * 0.48)
            p2 = (s_max, z_sb_bot)
            sx = (1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t ** 2 * p2[0]
            sz = (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t ** 2 * p2[1]
            outer_pts.append((sx, sz))
    else:
        outer_pts.append((s_max, 0.0))

    z_top_ear = z_top_at(s_max)
    r_corner = 4.5
    outer_pts.append((s_max, z_top_ear - r_corner))

    # Top contour from right ear (+s_max) to left ear (-s_max)
    for k in range(101):
        u = 1.0 - 2.0 * (k / 100.0)
        s = u * s_max
        zt = z_top_at(s)
        edge_dist = s_max - abs(s)
        if edge_dist < r_corner:
            d = (r_corner - edge_dist) / r_corner
            zt -= r_corner * (1.0 - math.sqrt(max(0.0, 1.0 - d * d)))
        outer_pts.append((s, zt))

    outer_pts.append((-s_max, z_sb_bot))
    if s_max > s_flat + 0.5 and z_sb_bot > 0.5:
        for k in range(1, 20):
            t = k / 20.0
            p0 = (-s_max, z_sb_bot)
            p1 = (-(s_flat + (s_max - s_flat) * 0.52), z_sb_bot * 0.48)
            p2 = (-s_flat, 0.0)
            sx = (1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t ** 2 * p2[0]
            sz = (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t ** 2 * p2[1]
            outer_pts.append((sx, sz))

    poly = Polygon(outer_pts).buffer(0)

    # Top-Rear Reinforced Ear-Loop Eyelet Tabs!
    # Smoothly protrudes slightly past s_max along exact end-tangent (NO clamping!), using an exact
    # Minkowski offset around the entire teardrop hole so solid ring thickness is >= 4.0mm (> 3.8mm)
    # 360 deg around the hole (including the top 45-deg teardrop apex!).
    eyelet_s = s_max - 4.0
    eyelet_z = z_top_ear - 7.5
    use_ears = p.strap_holes and p.strap_hole_radius >= 1.0 and (getattr(p, "mount_style", "ear_loop") != "tape_strip")
    if use_ears:
        r = p.strap_hole_radius
        ring_wall = 4.0  # Guaranteed >= 3.8mm solid wall around every point of the teardrop hole
        eyelet_s = s_max + 0.5
        eyelet_z = min(z_top_ear - 7.5, p.total_height - (r * math.sqrt(2.0) + ring_wall + 0.4))
        eyelet_z = max(eyelet_z, z_sb_bot + r + ring_wall + 2.0)
        r_boss = r + ring_wall
        for sign in (-1.0, 1.0):
            cx = sign * eyelet_s
            td_pts: List[Tuple[float, float]] = []
            for k in range(37):
                ang = math.radians(135.0 + 270.0 * (k / 36.0))
                td_pts.append((cx + r * math.cos(ang), eyelet_z + r * math.sin(ang)))
            td_pts.append((cx, eyelet_z + r * math.sqrt(2.0)))
            td_poly = Polygon(td_pts).buffer(0)

            # Exact Minkowski offset guarantees >= 4.0mm wall thickness even at the teardrop peak!
            boss_poly = td_poly.buffer(ring_wall, join_style=1, quad_segs=16)
            gusset_bot_z = max(z_sb_bot + 1.0, eyelet_z - r_boss - 10.5)
            gusset_pts = [
                (sign * (eyelet_s + r_boss * 0.78), eyelet_z - r_boss * 0.52),
                (sign * (s_max - 4.0), gusset_bot_z),
                (sign * (s_max - 8.5), eyelet_z + r_boss * 0.65),
                (sign * eyelet_s, eyelet_z + r * math.sqrt(2.0) + ring_wall * 0.85),
            ]
            tab_poly = boss_poly.union(Polygon(gusset_pts).buffer(0))
            poly = poly.union(tab_poly)

            # Cut clean self-supporting teardrop eyelet hole strictly inside the boss!
            poly = poly.difference(td_poly)

    # Subtract generous smooth smiling mouth cutout (45-deg self-supporting Gothic mustache arch!)
    mouth_poly = _build_mouth_polygon_sz(p)
    if mouth_poly is not None:
        poly = poly.difference(mouth_poly)

    # Subtract 3 hidden 45-deg self-supporting chin snap-slots when separate extension piece is enabled!
    if getattr(p, "enable_extension", False):
        from .beard_extension import build_extension_slot_polys
        for slot_poly in build_extension_slot_polys(p, s_max):
            poly = poly.difference(slot_poly)

    poly = poly.simplify(0.015, preserve_topology=True).buffer(0)
    if poly.geom_type == "MultiPolygon":
        poly = max(poly.geoms, key=lambda g: g.area)
    return poly, (eyelet_s, eyelet_z)


def _ring_area(pts: List[Tuple[float, float]]) -> float:
    a = 0.0
    n = len(pts)
    for i in range(n):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % n]
        a += x0 * y1 - x1 * y0
    return 0.5 * a


def _pt_in_tri(px: float, py: float, ax: float, ay: float, bx: float, by: float, cx: float, cy: float) -> bool:
    c1 = (bx - ax) * (py - ay) - (by - ay) * (px - ax)
    c2 = (cx - bx) * (py - by) - (cy - by) * (px - bx)
    c3 = (ax - cx) * (py - cy) - (ay - cy) * (px - cx)
    return (c1 >= -1e-11) and (c2 >= -1e-11) and (c3 >= -1e-11)


def _clean_ring(coords: List[Tuple[float, float]], want_ccw: bool) -> List[Tuple[float, float]]:
    pts = [(float(p[0]), float(p[1])) for p in coords[:-1]]
    out: List[Tuple[float, float]] = []
    for p in pts:
        if not out or abs(p[0] - out[-1][0]) > 1e-9 or abs(p[1] - out[-1][1]) > 1e-9:
            out.append(p)
    while len(out) > 1 and abs(out[0][0] - out[-1][0]) <= 1e-9 and abs(out[0][1] - out[-1][1]) <= 1e-9:
        out.pop()
    if len(out) < 3:
        return []
    area = _ring_area(out)
    if (want_ccw and area < 0) or (not want_ccw and area > 0):
        out.reverse()
    return out


def _seg_intersect_proper(a, b, c, d) -> bool:
    def cross(o, p, q):
        return (p[0] - o[0]) * (q[1] - o[1]) - (p[1] - o[1]) * (q[0] - o[0])
    d1, d2 = cross(a, b, c), cross(a, b, d)
    d3, d4 = cross(c, d, a), cross(c, d, b)
    return ((d1 > 1e-11 and d2 < -1e-11) or (d1 < -1e-11 and d2 > 1e-11)) and (
        (d3 > 1e-11 and d4 < -1e-11) or (d3 < -1e-11 and d4 > 1e-11)
    )


def _merge_hole(outer: List[Tuple[float, float]], hole: List[Tuple[float, float]]) -> List[Tuple[float, float]]:
    """Bridge a CW hole ring cleanly into a CCW outer ring using rightmost-vertex visibility."""
    h_idx = max(range(len(hole)), key=lambda i: (hole[i][0], hole[i][1]))
    hp = hole[h_idx]
    # Try outer vertices ordered by distance from hp (preferring x >= hp[0])
    cand_indices = sorted(
        range(len(outer)),
        key=lambda i: (0 if outer[i][0] >= hp[0] - 1e-9 else 1, (outer[i][0] - hp[0]) ** 2 + (outer[i][1] - hp[1]) ** 2),
    )
    n_out = len(outer)
    n_h = len(hole)
    best_i = cand_indices[0]
    for oi in cand_indices:
        op = outer[oi]
        blocked = False
        for k in range(n_out):
            if k == oi or (k + 1) % n_out == oi:
                continue
            if _seg_intersect_proper(hp, op, outer[k], outer[(k + 1) % n_out]):
                blocked = True
                break
        if blocked:
            continue
        for k in range(n_h):
            if k == h_idx or (k + 1) % n_h == h_idx:
                continue
            if _seg_intersect_proper(hp, op, hole[k], hole[(k + 1) % n_h]):
                blocked = True
                break
        if not blocked:
            best_i = oi
            break
    hole_rot = hole[h_idx:] + hole[:h_idx]
    return outer[:best_i + 1] + hole_rot + [hole_rot[0], outer[best_i]] + outer[best_i + 1:]


def _earclip_polygon(g: Polygon) -> List[Tuple[Tuple[float, float], Tuple[float, float], Tuple[float, float]]]:
    """Exact boundary-preserving ear-clipping triangulator (Shapely 2.0 / Pyodide fallback)."""
    outer = _clean_ring(list(g.exterior.coords), want_ccw=True)
    if len(outer) < 3:
        return []
    holes = []
    for ring in g.interiors:
        h = _clean_ring(list(ring.coords), want_ccw=False)
        if len(h) >= 3:
            holes.append(h)
    holes.sort(key=lambda h: max(p[0] for p in h), reverse=True)
    pts = outer
    for h in holes:
        pts = _merge_hole(pts, h)

    tris: List[Tuple[Tuple[float, float], Tuple[float, float], Tuple[float, float]]] = []
    idx = list(range(len(pts)))
    guard = 0
    max_guard = len(pts) * len(pts) + 50
    while len(idx) > 3 and guard < max_guard:
        guard += 1
        m = len(idx)
        # First remove any exact collinear/zero-area vertex safely
        dropped_collinear = False
        for i in range(m):
            a, b, c = pts[idx[(i - 1) % m]], pts[idx[i]], pts[idx[(i + 1) % m]]
            cross = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
            if abs(cross) <= 1e-11:
                idx.pop(i)
                dropped_collinear = True
                break
        if dropped_collinear:
            continue

        # Delaunay-like quality-maximizing ear selection (eliminates tall skinny needle fans!)
        best_ear_i = None
        best_quality = -1.0
        for i in range(m):
            ia, ib, ic = idx[(i - 1) % m], idx[i], idx[(i + 1) % m]
            a, b, c = pts[ia], pts[ib], pts[ic]
            cross = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
            if cross <= 1e-11:
                continue
            has_inside = False
            for j in range(m):
                ij = idx[j]
                if ij == ia or ij == ib or ij == ic:
                    continue
                p = pts[ij]
                if (abs(p[0] - a[0]) < 1e-9 and abs(p[1] - a[1]) < 1e-9) or \
                   (abs(p[0] - b[0]) < 1e-9 and abs(p[1] - b[1]) < 1e-9) or \
                   (abs(p[0] - c[0]) < 1e-9 and abs(p[1] - c[1]) < 1e-9):
                    continue
                if _pt_in_tri(p[0], p[1], a[0], a[1], b[0], b[1], c[0], c[1]):
                    has_inside = True
                    break
            if not has_inside:
                ab2 = (b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2
                bc2 = (c[0] - b[0]) ** 2 + (c[1] - b[1]) ** 2
                ca2 = (a[0] - c[0]) ** 2 + (a[1] - c[1]) ** 2
                quality = cross / max(ab2 + bc2 + ca2, 1e-12)
                if quality > best_quality:
                    best_quality = quality
                    best_ear_i = i

        if best_ear_i is not None:
            ia, ib, ic = idx[(best_ear_i - 1) % m], idx[best_ear_i], idx[(best_ear_i + 1) % m]
            tris.append((pts[ia], pts[ib], pts[ic]))
            idx.pop(best_ear_i)
        else:
            # Degenerate numerical tie-breaker: clip smallest positive-cross vertex
            best_i = None
            best_c = float("inf")
            for i in range(m):
                a, b, c = pts[idx[(i - 1) % m]], pts[idx[i]], pts[idx[(i + 1) % m]]
                cr = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
                if cr > 0 and cr < best_c:
                    best_c = cr
                    best_i = i
            if best_i is None:
                break
            a, b, c = pts[idx[(best_i - 1) % m]], pts[idx[best_i]], pts[idx[(best_i + 1) % m]]
            tris.append((a, b, c))
            idx.pop(best_i)
    if len(idx) == 3:
        a, b, c = pts[idx[0]], pts[idx[1]], pts[idx[2]]
        if abs((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])) > 1e-11:
            tris.append((a, b, c))
    return tris


_USE_SHAPELY_CDT = hasattr(shapely, "constrained_delaunay_triangles")


def _triangulate_poly_strips(
    poly_sz: Polygon,
    s_cuts: np.ndarray,
    min_z: float,
    max_z: float,
    vert_map: Dict[Tuple[int, int], int],
    verts_2d: List[Tuple[float, float]],
) -> List[Tuple[int, int, int]]:
    """Triangulate a 2D Shapely polygon/multipolygon across strip cuts, sharing vertices via vert_map."""
    tris_2d: List[Tuple[int, int, int]] = []

    def get_vid(x: float, y: float) -> int:
        key = (int(round(x * 100000)), int(round(y * 100000)))
        vid = vert_map.get(key)
        if vid is None:
            vid = len(verts_2d)
            vert_map[key] = vid
            verts_2d.append((x, y))
        return vid

    for i in range(len(s_cuts) - 1):
        slab = poly_sz.intersection(box(float(s_cuts[i]), min_z - 1.0, float(s_cuts[i + 1]), max_z + 1.0))
        if slab.is_empty:
            continue
        geoms = list(slab.geoms) if slab.geom_type in ("MultiPolygon", "GeometryCollection") else [slab]
        for g in geoms:
            if g.geom_type != "Polygon" or g.area < 1e-6:
                continue
            if _USE_SHAPELY_CDT:
                cdt = shapely.constrained_delaunay_triangles(g)
                raw_tris = [list(tp.exterior.coords)[:3] for tp in cdt.geoms if len(tp.exterior.coords) >= 3]
            else:
                raw_tris = _earclip_polygon(g)
            for coords in raw_tris:
                (x0, y0), (x1, y1), (x2, y2) = coords[0], coords[1], coords[2]
                cross = (x1 - x0) * (y2 - y0) - (y1 - y0) * (x2 - x0)
                if abs(cross) < 1e-8:
                    continue
                if cross < 0:
                    (x1, y1), (x2, y2) = (x2, y2), (x1, y1)
                a, b, c = get_vid(x0, y0), get_vid(x1, y1), get_vid(x2, y2)
                if a != b and b != c and c != a:
                    tris_2d.append((a, b, c))
    return tris_2d


def _extrude_polygon_along_curve(
    poly_sz: Polygon,
    curve: EllipticalJawCurve,
    wall_thickness: float,
    strip_step_mm: float = 2.6,
    comfort_bevel: bool = True,
) -> Tuple[np.ndarray, np.ndarray]:
    """
    Extrude a smooth 2D metric (s, z) Shapely polygon along an arbitrary smooth 2D jaw curve
    with exact outward normal offset `wall_thickness`.

    TRUE CAD 45-deg Skin-Comfort Chamfer (zero creases, zero tilted interior faces!):
    - Splits the skin-facing side into two exact topological sub-regions:
      1) `poly_inner` (inset 0.55mm from all edges EXCEPT Z=0 bed contact): lies strictly flat at offset=0.0!
      2) `poly_bevel = poly_sz.difference(poly_inner)`: a dedicated 0.55mm-wide perimeter chamfer collar
         sloping smoothly at 45 deg from offset=0.0 (on inner rim) to offset=0.55 (on outer rim)!
    - Outer face lies strictly flat at offset=wall_thickness, joined seamlessly to the chamfer rim!
    """
    min_s, min_z, max_s, max_z = poly_sz.bounds
    n_strips = max(24, int(math.ceil((max_s - min_s) / strip_step_mm)))
    s_cuts = np.linspace(min_s - 1e-4, max_s + 1e-4, n_strips + 1)

    vert_map: Dict[Tuple[int, int], int] = {}
    verts_2d: List[Tuple[float, float]] = []

    bevel_w = min(0.55, wall_thickness * 0.28) if comfort_bevel else 0.0
    if bevel_w > 0.05:
        # Extend flat Z=0 bottom downward before inward buffering so Z=0 stays 100% full width!
        z0_slice = poly_sz.intersection(box(min_s - 1.0, -0.05, max_s + 1.0, 0.25))
        if not z0_slice.is_empty:
            z0_min_s, _, z0_max_s, _ = z0_slice.bounds
            extended = poly_sz.union(box(z0_min_s, -2.5, z0_max_s, 0.15)).buffer(0)
        else:
            extended = poly_sz
        poly_inner = extended.buffer(-bevel_w, join_style=1, quad_segs=10).intersection(box(min_s - 1.0, 0.0, max_s + 1.0, max_z + 1.0)).simplify(0.015, preserve_topology=True).buffer(0)
        poly_bevel = poly_sz.difference(poly_inner).buffer(0)
        poly_bevel = shapely_snap(poly_bevel, poly_inner, 1e-3).buffer(0)
        # Triangulate BOTH regions using shared vertex map so their seam is 100% shared & watertight!
        tris_inner = _triangulate_poly_strips(poly_inner, s_cuts, min_z, max_z, vert_map, verts_2d)
        tris_bevel = _triangulate_poly_strips(poly_bevel, s_cuts, min_z, max_z, vert_map, verts_2d)
        tris_2d = tris_inner + tris_bevel
    else:
        poly_inner = poly_sz
        tris_inner = _triangulate_poly_strips(poly_sz, s_cuts, min_z, max_z, vert_map, verts_2d)
        tris_2d = tris_inner

    n2d = len(verts_2d)
    if n2d == 0 or not tris_2d:
        return np.zeros((0, 3), dtype=np.float64), np.zeros((0, 3), dtype=np.int32)

    directed_edges = set()
    for a, b, c in tris_2d:
        directed_edges.add((a, b))
        directed_edges.add((b, c))
        directed_edges.add((c, a))

    boundary_edges = [(u, v) for (u, v) in directed_edges if (v, u) not in directed_edges]
    boundary_verts = set()
    for u, v in boundary_edges:
        boundary_verts.add(u)
        boundary_verts.add(v)

    inner_verts = set()
    for a, b, c in tris_inner:
        inner_verts.add(a)
        inner_verts.add(b)
        inner_verts.add(c)

    v2 = np.array(verts_2d, dtype=np.float64)
    s_col = v2[:, 0]
    z_col = v2[:, 1]
    ix, iy, nx, ny = curve.eval_s(s_col)

    # STRICT ISOLATION: ONLY outer-rim bevel vertices (NEVER any vertex of tris_inner!) lift by bevel_w!
    # Guarantees 100.0% of poly_inner triangles lie strictly flush at offset = 0.0 (ZERO vertical ridges/creases!).
    inner_offset = np.zeros(n2d, dtype=np.float64)
    if bevel_w > 0.05:
        for vid in boundary_verts:
            if vid not in inner_verts and z_col[vid] > 0.05:
                inner_offset[vid] = bevel_w

    verts_3d = np.empty((2 * n2d, 3), dtype=np.float64)
    verts_3d[:n2d, 0] = ix + inner_offset * nx
    verts_3d[:n2d, 1] = iy + inner_offset * ny
    verts_3d[:n2d, 2] = z_col
    verts_3d[n2d:, 0] = ix + wall_thickness * nx
    verts_3d[n2d:, 1] = iy + wall_thickness * ny
    verts_3d[n2d:, 2] = z_col

    tris_3d: List[Tuple[int, int, int]] = []
    for a, b, c in tris_2d:
        tris_3d.append((a, b, c))
        tris_3d.append((a + n2d, c + n2d, b + n2d))

    for u, v in boundary_edges:
        ui, vi = u, v
        uo, vo = u + n2d, v + n2d
        tris_3d.append((ui, uo, vo))
        tris_3d.append((ui, vo, vi))

    return verts_3d, np.array(tris_3d, dtype=np.int32)


def _ray_intersect_polyline(
    ox: float, oy: float, dx: float, dy: float,
    poly_xy: np.ndarray,
) -> Tuple[float, float, float] | None:
    p1 = poly_xy[:-1]
    p2 = poly_xy[1:]
    v1x = ox - p1[:, 0]
    v1y = oy - p1[:, 1]
    v2x = p2[:, 0] - p1[:, 0]
    v2y = p2[:, 1] - p1[:, 1]
    denom = dx * v2y - dy * v2x
    valid = np.abs(denom) > 1e-9
    if not np.any(valid):
        return None
    t_arr = (v2x[valid] * v1y[valid] - v2y[valid] * v1x[valid]) / denom[valid]
    u_arr = (dx * v1y[valid] - dy * v1x[valid]) / denom[valid]
    hits = (t_arr > 0.5) & (u_arr >= -1e-4) & (u_arr <= 1.0 + 1e-4)
    if not np.any(hits):
        return None
    t_hit = float(np.min(t_arr[hits]))
    return (ox + t_hit * dx, oy + t_hit * dy, t_hit)


def _make_contoured_strip_wall(
    inner_xy: np.ndarray,
    outer_xy: np.ndarray,
    z_bot: float,
    z_top_arr: np.ndarray,
) -> Tuple[np.ndarray, np.ndarray]:
    """Build a watertight open-strip curved wall whose top edge follows per-station height `z_top_arr`."""
    n = len(inner_xy)
    z_top = np.asarray(z_top_arr, dtype=np.float64)
    verts = np.zeros((4 * n, 3), dtype=np.float64)
    verts[0:n, :2] = inner_xy
    verts[0:n, 2] = z_bot
    verts[n:2 * n, :2] = outer_xy
    verts[n:2 * n, 2] = z_bot
    verts[2 * n:3 * n, :2] = inner_xy
    verts[2 * n:3 * n, 2] = z_top
    verts[3 * n:4 * n, :2] = outer_xy
    verts[3 * n:4 * n, 2] = z_top

    tris: List[List[int]] = []
    for i in range(n - 1):
        ib0, ib1 = i, i + 1
        ob0, ob1 = n + i, n + i + 1
        it0, it1 = 2 * n + i, 2 * n + i + 1
        ot0, ot1 = 3 * n + i, 3 * n + i + 1
        tris.append([ib0, ob0, ob1])
        tris.append([ib0, ob1, ib1])
        tris.append([it0, ot1, ot0])
        tris.append([it0, it1, ot1])
        tris.append([ib0, ib1, it1])
        tris.append([ib0, it1, it0])
        tris.append([ob0, ot1, ob1])
        tris.append([ob0, ot0, ot1])
    tris.append([0, 2 * n, 3 * n])
    tris.append([0, 3 * n, n])
    e = n - 1
    tris.append([e, n + e, 3 * n + e])
    tris.append([e, 3 * n + e, 2 * n + e])

    tris_arr = np.array(tris, dtype=np.int32)
    v0, v1, v2 = verts[tris_arr[:, 0]], verts[tris_arr[:, 1]], verts[tris_arr[:, 2]]
    signed_vol = float(np.sum(np.einsum("ij,ij->i", v0, np.cross(v1, v2))) / 6.0)
    if signed_vol < 0.0:
        tris_arr = tris_arr[:, [0, 2, 1]].copy()
    return verts, tris_arr


def _smooth_wall_envelope(z_pts: np.ndarray, lh: float) -> np.ndarray:
    """Smooth printable upper contour strictly >= local strand max + 0.6mm."""
    n = len(z_pts)
    w = 3
    dil = np.empty(n, dtype=np.float64)
    for i in range(n):
        dil[i] = z_pts[max(0, i - w):min(n, i + w + 1)].max()
    k = np.array([1.0, 2.0, 3.0, 2.0, 1.0])
    k /= k.sum()
    padded = np.pad(dil, (2, 2), mode="edge")
    sm = np.convolve(padded, k, mode="valid")
    out = np.maximum(sm, z_pts)
    out = np.round((out + 0.6) / lh) * lh
    return np.maximum(out, 6.0)


def generate_santa_beard(params: SantaBeardParams | None = None) -> Dict[str, Any]:
    """
    Generate the complete ergonomic full-jawline Santa Claus Beard mesh
    + aligned mannequin head + elastic ear-loop strap preview + heat-styled beard preview!
    """
    p = params or SantaBeardParams()
    lh = p.layer_height
    strand_h = max(lh, snap_to_layer(p.strand_height, lh))
    z_pitch = snap_pitch(p.z_pitch, lh)

    # 1. Elliptical jawline curve + smooth CAD inner mask with skin-friendly bevel & top-rear ear-loop tabs
    curve = EllipticalJawCurve(p.jaw_width, p.jaw_depth, p.wrap_angle_deg)
    mask_poly, (eyelet_s, eyelet_z) = _build_mask_polygon_sz(p, curve)
    mask_v, mask_t = _extrude_polygon_along_curve(
        mask_poly, curve, p.inner_wall_thickness, strip_step_mm=2.0, comfort_bevel=p.comfort_edge_bevel
    )

    # Strand root zone: inset 1.4mm from outer rims + clean >=1.9mm lip safety margin around mouth!
    root_zone = mask_poly.buffer(-1.4)
    mouth_poly = _build_mouth_polygon_sz(p)
    if mouth_poly is not None:
        root_zone = root_zone.difference(mouth_poly.buffer(1.9, join_style=1, quad_segs=12))
    use_ears = p.strap_holes and (getattr(p, "mount_style", "ear_loop") != "tape_strip")
    if use_ears:
        # Exclude a clean keep-out zone around both reinforced ear-loop tabs so cord threads effortlessly!
        for sign in (-1.0, 1.0):
            root_zone = root_zone.difference(Point(sign * eyelet_s, eyelet_z).buffer(p.strap_hole_radius + 5.2))
    root_zone_prep = prep(root_zone if not root_zone.is_empty else mask_poly)

    # 2. Pre-build 3 break-away panel polylines (0.65mm sturdy double-perimeter wall) so we can cast rays first
    #    and contour each panel's top edge tightly to the actual highest strand hitting each station!
    sac_wrap_rad = math.radians(min(p.wrap_angle_deg + 0.5, 92.0))
    sac_phis_full = np.linspace(-sac_wrap_rad, sac_wrap_rad, 180)
    sx_f, sy_f, snx_f, sny_f = curve.eval_phi(sac_phis_full)
    sac_lens_f = _beard_length_at_phi(sac_phis_full, p)
    sac_offset_f = p.inner_wall_thickness + sac_lens_f
    sac_in_full = np.column_stack([sx_f + sac_offset_f * snx_f, sy_f + sac_offset_f * sny_f])

    z_start = snap_to_layer(1.4, lh)
    z_end = snap_to_layer(p.total_height - 1.2, lh)
    z_levels: List[float] = []
    z_cur = z_start
    while z_cur <= z_end + 1e-6:
        z_levels.append(round(z_cur, 6))
        z_cur += z_pitch

    if sac_wrap_rad > 1.02:
        phi_split = min(0.72, sac_wrap_rad * 0.50)
        half_gap_rad = 0.011
        phi_ranges = [
            (-sac_wrap_rad, -phi_split - half_gap_rad),
            (-phi_split + half_gap_rad, phi_split - half_gap_rad),
            (phi_split + half_gap_rad, sac_wrap_rad),
        ]
    else:
        phi_ranges = [(-sac_wrap_rad, sac_wrap_rad)]

    panel_specs = []
    panel_polylines: List[np.ndarray] = []
    panel_end_meta: List[Tuple[int, int, np.ndarray]] = []  # (panel_idx, station_idx, xy)
    for p_idx, (pa, pb) in enumerate(phi_ranges):
        n_seg_p = max(24, int(round(120 * (pb - pa) / max(2.0 * sac_wrap_rad, 0.1))))
        p_phis = np.linspace(pa, pb, n_seg_p)
        px, py, pnx, pny = curve.eval_phi(p_phis)
        plens = _beard_length_at_phi(p_phis, p)
        poff = p.inner_wall_thickness + plens
        pin_xy = np.column_stack([px + poff * pnx, py + poff * pny])
        t_vec = np.gradient(pin_xy, axis=0)
        t_unit = t_vec / np.maximum(np.linalg.norm(t_vec, axis=1, keepdims=True), 1e-12)
        pn = np.column_stack([-t_unit[:, 1], t_unit[:, 0]])
        if pn[len(pn) // 2, 1] < 0 and abs(0.5 * (pa + pb)) < 0.8:
            pn = -pn
        elif np.dot(pn[len(pn) // 2], np.array([pnx[len(pn) // 2], pny[len(pn) // 2]])) < 0:
            pn = -pn
        pout_xy = pin_xy + p.sacrificial_wall_thickness * pn
        panel_specs.append((pin_xy, pout_xy, pn))
        panel_polylines.append(pin_xy)
        panel_end_meta.append((p_idx, 0, pin_xy[0]))
        panel_end_meta.append((p_idx, n_seg_p - 1, pin_xy[-1]))
    panel_end_arr = np.array([m[2] for m in panel_end_meta], dtype=np.float64)
    panel_max_z = [np.zeros(len(spec[0]), dtype=np.float64) for spec in panel_specs]

    # 3. Full-Jawline Bridge Hair Strands (guaranteed >=0.9mm sealed inner skin wall!)
    embed_in = min(1.0, p.inner_wall_thickness - 0.9)
    embed_out = min(0.55, max(0.35, p.sacrificial_wall_thickness - 0.10))

    starts_list = []
    ends_list = []
    zmins_list = []
    zmaxs_list = []
    spans_list = []
    strand_meta = []

    s_max = curve.s_max
    for layer_idx, z_bot in enumerate(z_levels):
        z_mid = z_bot + strand_h * 0.5
        z_top_s = round(z_bot + strand_h, 6)
        in_mustache_band = (z_mid >= p.mouth_top_z - 2.0)
        step_s = p.xy_pitch_inner * (0.80 if (in_mustache_band and p.mustache_dense) else 1.0)
        offset_s = (0.5 * step_s) if (p.stagger_layers and (layer_idx % 2 == 1)) else 0.0

        n_half = int(math.floor((s_max - 1.0) / step_s))
        for k in range(-n_half, n_half + 1):
            s_val = k * step_s + offset_s
            if abs(s_val) > s_max - 1.0:
                continue
            is_center_mustache = in_mustache_band and (abs(s_val) < 34.0)
            style_cur = getattr(p, "beard_style", "santa") or "santa"
            if p.pre_sweep_mustache and is_center_mustache and abs(s_val) < 1.3:
                continue
            # Viking twin-braid center fork split below lower lip so strands naturally divide into 2 tails!
            if style_cur == "viking" and z_mid < max(18.0, p.mouth_bottom_z * 0.85) and abs(s_val) < 3.2:
                continue
            if not root_zone_prep.contains(Point(s_val, z_mid)):
                continue

            rx, ry, rnx, rny = curve.eval_s(np.array([s_val]))
            rx, ry, rnx, rny = float(rx[0]), float(ry[0]), float(rnx[0]), float(rny[0])
            ox = rx + p.inner_wall_thickness * rnx
            oy = ry + p.inner_wall_thickness * rny

            dx, dy = rnx, rny
            if p.pre_sweep_mustache and is_center_mustache:
                sign_s = 1.0 if s_val >= 0 else -1.0
                sweep_rad = sign_s * math.radians(16.0) * math.cos(0.5 * math.pi * min(1.0, abs(s_val) / 34.0))
                c_sw, s_sw = math.cos(sweep_rad), math.sin(sweep_rad)
                dx = c_sw * rnx + s_sw * rny
                dy = c_sw * rny - s_sw * rnx

            hit = None
            hit_pidx = -1
            best_t = 1e9
            for p_idx, p_xy in enumerate(panel_polylines):
                h = _ray_intersect_polyline(ox, oy, dx, dy, p_xy)
                if h is not None and h[2] < best_t:
                    hit = h
                    hit_pidx = p_idx
                    best_t = h[2]
            if hit is None:
                h_full = _ray_intersect_polyline(ox, oy, dx, dy, sac_in_full)
                if h_full is None:
                    continue
                fx, fy, _ = h_full
                d2 = np.sum((panel_end_arr - np.array([fx, fy])) ** 2, axis=1)
                idx_near = int(np.argmin(d2))
                if d2[idx_near] > 16.0:
                    continue
                hit_pidx, hit_st, near_xy = panel_end_meta[idx_near]
                hx, hy = float(near_xy[0]), float(near_xy[1])
                span_len = float(math.hypot(hx - ox, hy - oy))
                dx = (hx - ox) / max(span_len, 1e-8)
                dy = (hy - oy) / max(span_len, 1e-8)
                if z_top_s > panel_max_z[hit_pidx][hit_st]:
                    panel_max_z[hit_pidx][hit_st] = z_top_s
            else:
                hx, hy, span_len = hit
                pxy = panel_specs[hit_pidx][0]
                d2_s = np.sum((pxy - np.array([hx, hy])) ** 2, axis=1)
                hit_st = int(np.argmin(d2_s))
                if z_top_s > panel_max_z[hit_pidx][hit_st]:
                    panel_max_z[hit_pidx][hit_st] = z_top_s

            starts_list.append([ox - embed_in * dx, oy - embed_in * dy])
            ends_list.append([hx + embed_out * dx, hy + embed_out * dy])
            zmins_list.append(z_bot)
            zmaxs_list.append(z_top_s)
            spans_list.append(span_len)
            strand_meta.append((ox, oy, z_bot, dx, dy, s_val, span_len, float(layer_idx), 1.0 if is_center_mustache else 0.0))

    # Build the 3 contoured, end-trimmed, zero-waste sacrificial wall panels!
    sac_parts = []
    for p_idx, (pin_xy, pout_xy, pn) in enumerate(panel_specs):
        z_raw = panel_max_z[p_idx]
        active = np.where(z_raw > 0.0)[0]
        if len(active) == 0:
            continue
        i0 = max(0, int(active[0]) - 1)
        i1 = min(len(z_raw), int(active[-1]) + 2)
        sub_in = pin_xy[i0:i1]
        sub_out = pout_xy[i0:i1]
        sub_n = pn[i0:i1]
        sub_z = z_raw[i0:i1].copy()
        # Fill interior unhit stations by linear interpolation before smoothing
        if np.any(sub_z <= 0.0):
            good = np.where(sub_z > 0.0)[0]
            sub_z = np.interp(np.arange(len(sub_z)), good, sub_z[good])
        z_top_env = _smooth_wall_envelope(sub_z, lh)
        pw_v, pw_t = _make_contoured_strip_wall(sub_in, sub_out, 0.0, z_top_env)
        sac_parts.append((pw_v, pw_t))
        if p.sacrificial_foot_brim and p.sacrificial_foot_width > 0.5:
            foot_in_xy = sub_out - 0.18 * sub_n
            foot_out_xy = sub_out + p.sacrificial_foot_width * sub_n
            foot_v, foot_t = make_curved_strip_wall(foot_in_xy, foot_out_xy, 0.0, round(2 * lh, 6), closed=False)
            sac_parts.append((foot_v, foot_t))
    sac_v, sac_t = merge_meshes(sac_parts)

    starts = np.array(starts_list, dtype=np.float64) if starts_list else np.zeros((0, 2))
    ends = np.array(ends_list, dtype=np.float64) if ends_list else np.zeros((0, 2))
    strands_v, strands_t = make_beams_batch(
        starts, ends, p.strand_width,
        np.array(zmins_list, dtype=np.float64),
        np.array(zmaxs_list, dtype=np.float64),
    )

    # Combine printable parts & center cleanly on print bed (Z_min = 0)
    all_v, all_t = merge_meshes([(mask_v, mask_t), (strands_v, strands_t), (sac_v, sac_t)])
    vmin = all_v.min(axis=0)
    vmax = all_v.max(axis=0)
    shift = np.array([
        -0.5 * (vmin[0] + vmax[0]),
        -0.5 * (vmin[1] + vmax[1]),
        -vmin[2],
    ], dtype=np.float64)

    all_v = all_v + shift
    mask_v = mask_v + shift
    strands_v = strands_v + shift
    sac_v = sac_v + shift

    bbox_size = (all_v.max(axis=0) - all_v.min(axis=0)).tolist()
    min_span = float(min(spans_list)) if spans_list else 0.0
    max_span = float(max(spans_list)) if spans_list else 0.0

    warnings = []
    needs_arachne = p.strand_width <= 0.45
    if max_span > 60.0:
        warnings.append(f"最大桥接跨度 {max_span:.1f}mm > 60mm，请确保 100% 散热风扇与干燥 PLA 耗材")
    if (z_pitch - strand_h) < 0.8:
        warnings.append(f"垂直净空隙 {z_pitch - strand_h:.2f}mm < 0.80mm，丝层间可能有垂坠粘连风险")
    if (p.xy_pitch_inner - p.strand_width) < 0.8:
        warnings.append(f"同层内弧净空隙 {p.xy_pitch_inner - p.strand_width:.2f}mm < 0.80mm，可能并丝")
    if needs_arachne:
        warnings.append("单丝宽 <= 0.45mm，切片必须启用 Arachne 墙生成器（导出 .3mf 已自动配置）")

    slicer_profile = {
        "layer_height": lh,
        "initial_layer_print_height": lh,
        "strand_width": round(p.strand_width, 2),
        "wall_generator": "arachne" if needs_arachne else "classic",
        "detect_thin_wall": 1 if needs_arachne else 0,
        "outer_wall_speed": 60,
        "bridge_speed": 45 if max_span <= 42 else 35,
        "bridge_flow": 0.95 if needs_arachne else 1.0,
        "fan_max_speed": 100,
        "enable_support": 0,
        "brim_type": "outer_only" if not p.sacrificial_foot_brim else "auto_brim",
        "brim_width": 5,
        "filament_color": "#FFFFFF",
        "filament_type": "PLA",
    }

    # Visual-only preview overlays (NEVER exported to STL/3MF!)
    head_v, head_t = generate_mannequin_head(
        jaw_width=p.jaw_width,
        jaw_depth=p.jaw_depth,
        mouth_bottom_z=p.mouth_bottom_z,
        mouth_top_z=p.mouth_top_z,
        total_height=p.total_height,
        shift=shift,
    )
    # Compute 3D position of the right top-rear eyelet so elastic ear-loop cord preview connects right to it!
    ex_r, ey_r, enx_r, eny_r = curve.eval_s(np.array([eyelet_s]))
    eyelet_anchor_r = (
        float(ex_r[0] + p.inner_wall_thickness * 0.5 * enx_r[0]),
        float(ey_r[0] + p.inner_wall_thickness * 0.5 * eny_r[0]),
        float(eyelet_z),
    )
    straps_v, straps_t = generate_ear_hook_preview(
        eyelet_anchor_r=eyelet_anchor_r,
        jaw_width=p.jaw_width,
        jaw_depth=p.jaw_depth,
        total_height=p.total_height,
        mouth_bottom_z=p.mouth_bottom_z,
        mouth_top_z=p.mouth_top_z,
        strap_hole_radius=p.strap_hole_radius,
        inner_wall_thickness=p.inner_wall_thickness,
        shift=shift,
    )
    style_cur = getattr(p, "beard_style", "santa") or "santa"
    show_hat = (style_cur == "santa")
    hat_parts = generate_santa_hat_preview(
        jaw_width=p.jaw_width,
        jaw_depth=p.jaw_depth,
        mouth_bottom_z=p.mouth_bottom_z,
        mouth_top_z=p.mouth_top_z,
        total_height=p.total_height,
        shift=shift,
    ) if show_hat else None
    styled_v, styled_t = generate_styled_santa_strands(
        strand_meta=strand_meta,
        strand_width=p.strand_width,
        strand_height=strand_h,
        mouth_top_z=p.mouth_top_z,
        s_max=s_max,
        shift=shift,
        droop=1.0,
        curl=0.65,
    )

    # Measure actual CAD-verified ear-loop ring thickness & mouth safety margin for diagnostics
    ear_loop_ring_mm = 0.0
    if p.strap_holes and p.strap_hole_radius >= 1.0:
        ext_ring = mask_poly.exterior
        eyelet_holes = [ring for ring in mask_poly.interiors if abs(abs(ring.centroid.x) - eyelet_s) < 3.5]
        if eyelet_holes:
            ear_loop_ring_mm = round(
                min(ext_ring.distance(Point(pt)) for ring in eyelet_holes for pt in ring.coords), 2
            )
    mouth_margin_mm = 0.0
    if mouth_poly is not None and strand_meta:
        mouth_margin_mm = round(
            min(mouth_poly.distance(Point(m[5], m[2] + strand_h * 0.5)) for m in strand_meta), 2
        )

    parts_dict = {
        "inner_mask": (mask_v, mask_t),
        "strands": (strands_v, strands_t),
        "sacrificial_wall": (sac_v, sac_t),
    }
    print_estimate = estimate_print_metrics(
        parts_dict,
        layer_height=lh,
        strand_count=len(spans_list),
        bbox_mm=bbox_size,
    )

    preview_parts = {
        "mannequin_head": (head_v, head_t),
        "styled_strands": (styled_v, styled_t),
    }
    if style_cur != "mustache" and (p.strap_holes and getattr(p, "mount_style", "ear_loop") != "tape_strip"):
        preview_parts["ear_straps"] = (straps_v, straps_t)
    if hat_parts is not None:
        preview_parts["santa_hat_red"] = hat_parts["santa_hat_red"]
        preview_parts["santa_hat_trim"] = hat_parts["santa_hat_trim"]
    ext_stats = None
    ext_styling_ctx = None
    if getattr(p, "enable_extension", False):
        from .beard_extension import generate_beard_extension, EXT_SPINE_HEIGHT
        ext_res = generate_beard_extension(p, main_shift=shift)
        preview_parts.update(ext_res["assembled_parts"])
        ext_stats = ext_res["stats"]
        ext_styling_ctx = {
            "strand_meta": ext_res["strand_meta"],
            "shift": np.array([shift[0], shift[1], shift[2] - EXT_SPINE_HEIGHT], dtype=np.float64),
        }

    return {
        "verts": all_v,
        "tris": all_t,
        "parts": parts_dict,
        "preview_parts": preview_parts,
        "styling_ctx": {
            "strand_meta": strand_meta,
            "strand_width": p.strand_width,
            "strand_height": strand_h,
            "mouth_top_z": p.mouth_top_z,
            "s_max": s_max,
            "shift": shift,
            "params": p,
            "ext_ctx": ext_styling_ctx,
        },
        "stats": {
            "mode": "santa_beard",
            "title": "圣诞老人全包裹络腮大胡子 (Full Santa Beard)",
            "bbox_mm": [round(x, 2) for x in bbox_size],
            "triangle_count": int(len(all_t)),
            "strand_count": int(len(spans_list)),
            "strand_layers": int(len(z_levels)),
            "strand_section_mm": [round(p.strand_width, 2), round(strand_h, 2)],
            "z_pitch_mm": round(z_pitch, 2),
            "span_range_mm": [round(min_span, 1), round(max_span, 1)],
            "support_free": True,
            "ear_loop_ring_mm": ear_loop_ring_mm,
            "mouth_margin_mm": mouth_margin_mm,
            "print_estimate": print_estimate,
            "extension_stats": ext_stats,
            "slicer_profile": slicer_profile,
            "warnings": warnings,
            "params": asdict(p),
        },
    }
