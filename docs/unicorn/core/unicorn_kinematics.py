"""Exact gear-train, four-bar wing linkage, and galloping-leg kinematics.

All coordinates in right-handed XZ plane (X = forward, Z = up, ground Z = 0),
in millimeters (mm). Pure NumPy + Shapely; zero heavy dependencies.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, asdict
from typing import Dict, List, Tuple, Any

import numpy as np
from shapely.geometry import Polygon


def _involute_point(base_r: float, t: float) -> Tuple[float, float]:
    """Single point on an involute curve at roll parameter t (radians)."""
    return (
        base_r * (math.cos(t) + t * math.sin(t)),
        base_r * (math.sin(t) - t * math.cos(t)),
    )


def build_spur_gear_polygon(
    teeth: int,
    module: float = 2.0,
    pressure_angle_deg: float = 20.0,
    backlash: float = 0.25,
    addendum_factor: float = 0.90,
    dedendum_factor: float = 1.25,
    involute_steps: int = 8,
    root_steps: int = 2,
) -> Polygon:
    """Build a clean, watertight 2D involute spur gear polygon centered at (0, 0).

    Tooth #0 centerline points strictly along +X (angle = 0 rad).
    backlash (mm) thins each tooth along the pitch circle for smooth FDM meshing.
    """
    z = int(teeth)
    m = float(module)
    alpha = math.radians(pressure_angle_deg)
    r_p = 0.5 * m * z
    r_b = r_p * math.cos(alpha)
    r_a = r_p + addendum_factor * m
    r_f = max(1.0, r_p - dedendum_factor * m)

    # Half angular tooth thickness at pitch circle (minus half backlash)
    s_p = 0.5 * math.pi * m - 0.5 * backlash
    half_tooth_ang = 0.5 * s_p / r_p
    inv_alpha = math.tan(alpha) - alpha
    half_base_ang = half_tooth_ang + inv_alpha

    # Parameter range on involute curve
    t_start = 0.0
    if r_f > r_b:
        t_start = math.sqrt((r_f / r_b) ** 2 - 1.0)
    t_end = math.sqrt(max(0.0, (r_a / r_b) ** 2 - 1.0))

    # Build one tooth pitch (from valley-start to valley-end) around +X
    pitch_ang = 2.0 * math.pi / z
    pts: List[Tuple[float, float]] = []

    for i in range(z):
        theta_c = i * pitch_ang

        # Lower flank (ascending from root to tip on -angle side of tooth)
        flank_lo: List[Tuple[float, float]] = []
        if r_f < r_b:
            ang_lo = theta_c - half_base_ang
            flank_lo.append((r_f * math.cos(ang_lo), r_f * math.sin(ang_lo)))
        for k in range(involute_steps + 1):
            t = t_start + (t_end - t_start) * (k / involute_steps)
            r = r_b * math.sqrt(1.0 + t * t)
            phi = t - math.atan(t)
            ang = theta_c - half_base_ang + phi
            flank_lo.append((r * math.cos(ang), r * math.sin(ang)))

        # Upper flank (descending from tip to root on +angle side of tooth)
        flank_hi: List[Tuple[float, float]] = []
        for k in range(involute_steps, -1, -1):
            t = t_start + (t_end - t_start) * (k / involute_steps)
            r = r_b * math.sqrt(1.0 + t * t)
            phi = t - math.atan(t)
            ang = theta_c + half_base_ang - phi
            flank_hi.append((r * math.cos(ang), r * math.sin(ang)))
        if r_f < r_b:
            ang_hi = theta_c + half_base_ang
            flank_hi.append((r_f * math.cos(ang_hi), r_f * math.sin(ang_hi)))

        pts.extend(flank_lo)
        pts.extend(flank_hi)

        # Root arc to next tooth start
        next_theta_c = (i + 1) * pitch_ang
        a0 = theta_c + half_base_ang
        a1 = next_theta_c - half_base_ang
        if a1 > a0 + 1e-4:
            for k in range(1, root_steps + 1):
                a = a0 + (a1 - a0) * (k / (root_steps + 1))
                pts.append((r_f * math.cos(a), r_f * math.sin(a)))

    poly = Polygon(pts)
    if not poly.is_valid:
        poly = poly.buffer(0)
    return poly


def circle_intersect(
    c0: Tuple[float, float],
    r0: float,
    c1: Tuple[float, float],
    r1: float,
    branch: int = 1,
) -> Tuple[float, float]:
    """Return one intersection of two circles in 2D.

    branch = +1 picks the left-of-(c0->c1) intersection; -1 picks right-of-(c0->c1).
    """
    dx = c1[0] - c0[0]
    dz = c1[1] - c0[1]
    d = math.hypot(dx, dz)
    if d < 1e-8:
        raise ValueError("Coincident centers in linkage solver")
    # Clamp slight numerical drift
    a = (r0 * r0 - r1 * r1 + d * d) / (2.0 * d)
    h_sq = r0 * r0 - a * a
    if h_sq < -1e-6:
        raise ValueError(f"No circle intersection: d={d:.3f}, r0={r0:.3f}, r1={r1:.3f}")
    h = math.sqrt(max(0.0, h_sq))
    mx = c0[0] + a * dx / d
    mz = c0[1] + a * dz / d
    px = -dz / d
    pz = dx / d
    return (mx + branch * h * px, mz + branch * h * pz)


@dataclass
class UnicornKinematicsParams:
    scale: float = 1.0
    wheel_radius: float = 20.0
    wheel_half_base: float = 28.0  # rear at -28, front at +28 -> wheelbase 56mm
    gear_module: float = 2.0
    gear_z1: int = 15  # rear wheel drive gear
    gear_z2: int = 18  # middle wing-drive gear
    gear_z3: int = 15  # front wheel gear
    gear_backlash: float = 0.28
    crank_radius: float = 5.5       # wing drive crank arm radius (4.0..7.0)
    coupler_length: float = 30.0    # cream connecting rod length
    wing_horn_radius: float = 13.0  # pivot->linkage pin distance on wing
    wing_pivot_dx: float = 6.0      # offset forward from middle gear X
    wing_pivot_dz: float = 30.5     # offset up from middle gear Z
    hip_dz: float = 28.5            # hip pivot height above wheel center
    leg_ecc_radius: float = 6.5     # eccentric pin radius on wheel face


class UnicornKinematics:
    """Exact coupled kinematics for rolling wheels, 3-gear train, flapping wings & galloping legs."""

    def __init__(self, params: UnicornKinematicsParams | None = None):
        p = params or UnicornKinematicsParams()
        self.p = p
        s = p.scale
        self.scale = s
        self.wheel_r = p.wheel_radius * s
        self.wheelbase_half = p.wheel_half_base * s
        self.module = p.gear_module * s
        self.z1, self.z2, self.z3 = p.gear_z1, p.gear_z2, p.gear_z3
        self.backlash = p.gear_backlash * s

        # Exact pitch radii & centers
        self.rp1 = 0.5 * self.module * self.z1
        self.rp2 = 0.5 * self.module * self.z2
        self.rp3 = 0.5 * self.module * self.z3

        d12 = self.rp1 + self.rp2
        if d12 <= self.wheelbase_half + 1.0:
            raise ValueError("Gear center distance d12 too short for wheelbase")
        dz_mid = math.sqrt(d12 * d12 - self.wheelbase_half * self.wheelbase_half)

        self.g1_center = (-self.wheelbase_half, self.wheel_r)
        self.g3_center = (+self.wheelbase_half, self.wheel_r)
        self.g2_center = (0.0, self.wheel_r + dz_mid)

        # Compute exact tooth phasing so tooth #0 of G1 sits squarely in a valley of G2,
        # and G2 meshes cleanly into G3.
        ang12 = math.atan2(self.g2_center[1] - self.g1_center[1], self.g2_center[0] - self.g1_center[0])
        ang23 = math.atan2(self.g3_center[1] - self.g2_center[1], self.g3_center[0] - self.g2_center[0])
        self.g1_phase0 = ang12
        self.g2_phase0 = ang12 + math.pi + math.pi / self.z2
        pitch2 = 2.0 * math.pi / self.z2
        pitch3 = 2.0 * math.pi / self.z3
        frac2 = ((ang23 - self.g2_phase0) / pitch2) % 1.0
        # Complementary phase: if G2 has tooth at ang23 (frac2=0), G3 needs valley at ang23+pi (offset 0.5).
        # As G2's tooth shifts CCW by +frac2 pitch, contact moves CW along G3 by +frac2 pitch!
        self.g3_phase0 = (ang23 + math.pi) + (0.5 + frac2) * pitch3

        # Wing four-bar linkage (in XZ plane)
        self.crank_r = p.crank_radius * s
        self.coupler_len = p.coupler_length * s
        self.wing_horn_r = p.wing_horn_radius * s
        self.wing_pivot = (
            self.g2_center[0] + p.wing_pivot_dx * s,
            self.g2_center[1] + p.wing_pivot_dz * s,
        )

        # Check Grashof condition
        ground = math.hypot(
            self.wing_pivot[0] - self.g2_center[0],
            self.wing_pivot[1] - self.g2_center[1],
        )
        links = sorted([self.crank_r, self.coupler_len, self.wing_horn_r, ground])
        if links[0] + links[3] >= links[1] + links[2] - 0.5:
            raise ValueError(
                f"Wing 4-bar linkage is not a strict Grashof crank-rocker: {links}"
            )
        self.ground_len = ground

        # Leg pivots & eccentric crank pins (initialize before calling solve_from_travel)
        self.hip_dz = p.hip_dz * s
        self.leg_ecc_r = p.leg_ecc_radius * s
        self.hip_rear = (self.g1_center[0], self.g1_center[1] + self.hip_dz)
        self.hip_front = (self.g3_center[0], self.g3_center[1] + self.hip_dz)

        # Neutral crank angle and wing base angle so wing rest pose looks heroic & backward-swept
        self.crank_phase0 = math.radians(-105.0)
        self.wing_branch = 1  # rear/left of (crank_tip -> wing_pivot) gives rear-sweeping rod
        st0 = self.solve_from_travel(0.0)
        self.wing_horn_angle0 = st0["wing_horn_angle"]
        self.wing_base_angle = math.radians(15.0)  # nominal tilt of wing body at neutral

        # Sweep full cycle to record wing swing bounds & leg slot bounds
        wing_angles = []
        leg_dists = []
        for k in range(72):
            dist = (k / 72.0) * (2.0 * math.pi * self.wheel_r * (self.z2 / self.z1))
            st = self.solve_from_travel(dist)
            wing_angles.append(st["wing_delta_deg"])
            leg_dists.append(st["legs"]["FL"]["pin_dist"])
        self.wing_swing_deg_min = min(wing_angles)
        self.wing_swing_deg_max = max(wing_angles)
        self.leg_slot_min = min(leg_dists) - 0.6 * s
        self.leg_slot_max = max(leg_dists) + 0.6 * s

    def solve_from_travel(self, travel_x: float) -> Dict[str, Any]:
        """Compute exact world-space pose of every moving part for forward travel travel_x (mm)."""
        # Moving forward (+X) makes wheels roll clockwise in XZ (dtheta < 0)
        dtheta_w = -travel_x / self.wheel_r
        theta_g1 = self.g1_phase0 + dtheta_w
        theta_g2 = self.g2_phase0 - (self.z1 / self.z2) * dtheta_w
        theta_g3 = self.g3_phase0 + (self.z1 / self.z3) * dtheta_w

        # Wing crank tip driven by middle gear G2
        crank_ang = self.crank_phase0 - (self.z1 / self.z2) * dtheta_w
        crank_tip = (
            self.g2_center[0] + self.crank_r * math.cos(crank_ang),
            self.g2_center[1] + self.crank_r * math.sin(crank_ang),
        )
        # Solve wing horn pin B by intersecting circle(crank_tip, coupler) & circle(wing_pivot, wing_horn_r)
        wing_pin = circle_intersect(
            crank_tip,
            self.coupler_len,
            self.wing_pivot,
            self.wing_horn_r,
            branch=self.wing_branch,
        )
        horn_ang = math.atan2(wing_pin[1] - self.wing_pivot[1], wing_pin[0] - self.wing_pivot[0])
        wing_angle0 = getattr(self, "wing_horn_angle0", horn_ang)
        wing_delta = (horn_ang - wing_angle0 + math.pi) % (2.0 * math.pi) - math.pi
        coupler_ang = math.atan2(wing_pin[1] - crank_tip[1], wing_pin[0] - crank_tip[0])

        # 4 legs in realistic diagonal trot phase: FL=0°, RR=0°, FR=180°, RL=180°
        leg_phases = {
            "FL": (self.hip_front, self.g3_center, 0.0),
            "FR": (self.hip_front, self.g3_center, math.pi),
            "RL": (self.hip_rear, self.g1_center, math.pi),
            "RR": (self.hip_rear, self.g1_center, 0.0),
        }
        legs: Dict[str, Dict[str, float]] = {}
        for name, (hip, wc, ph) in leg_phases.items():
            ecc_ang = dtheta_w + ph
            px = wc[0] + self.leg_ecc_r * math.cos(ecc_ang)
            pz = wc[1] + self.leg_ecc_r * math.sin(ecc_ang)
            vx = px - hip[0]
            vz = pz - hip[1]
            # Leg local -Z points straight down; angle around +Y (right-handed XZ):
            # rotating (0, -r) by angle beta around +Y gives (-r*sin(beta), -r*cos(beta)) ->
            # so beta = atan2(-vx, -vz).
            leg_rot_y = math.atan2(-vx, -vz)
            legs[name] = {
                "ecc_x": px,
                "ecc_z": pz,
                "ecc_ang": ecc_ang,
                "pin_dist": math.hypot(vx, vz),
                "leg_rot_y": leg_rot_y,
                "leg_swing_deg": math.degrees(leg_rot_y),
            }

        return {
            "travel_x": travel_x,
            "wheel_angle": dtheta_w,
            "theta_g1": theta_g1,
            "theta_g2": theta_g2,
            "theta_g3": theta_g3,
            "crank_ang": crank_ang,
            "crank_tip": crank_tip,
            "wing_pin": wing_pin,
            "wing_horn_angle": horn_ang,
            "wing_delta_rad": wing_delta,
            "wing_delta_deg": math.degrees(wing_delta),
            "coupler_ang": coupler_ang,
            "legs": legs,
        }

    def export_js_params(self) -> Dict[str, Any]:
        """Serialize exact kinematic constants so WebGL Try-it & Build-it match 1:1."""
        return {
            "scale": self.scale,
            "wheel_r": self.wheel_r,
            "wheelbase_half": self.wheelbase_half,
            "module": self.module,
            "z1": self.z1,
            "z2": self.z2,
            "z3": self.z3,
            "g1_center": list(self.g1_center),
            "g2_center": list(self.g2_center),
            "g3_center": list(self.g3_center),
            "g1_phase0": self.g1_phase0,
            "g2_phase0": self.g2_phase0,
            "g3_phase0": self.g3_phase0,
            "crank_r": self.crank_r,
            "crank_phase0": self.crank_phase0,
            "coupler_len": self.coupler_len,
            "wing_horn_r": self.wing_horn_r,
            "wing_pivot": list(self.wing_pivot),
            "wing_branch": self.wing_branch,
            "wing_horn_angle0": self.wing_horn_angle0,
            "wing_swing_range_deg": [round(self.wing_swing_deg_min, 2), round(self.wing_swing_deg_max, 2)],
            "hip_dz": self.hip_dz,
            "hip_rear": list(self.hip_rear),
            "hip_front": list(self.hip_front),
            "leg_ecc_r": self.leg_ecc_r,
            "leg_slot_range": [round(self.leg_slot_min, 2), round(self.leg_slot_max, 2)],
            "params": asdict(self.p),
        }
