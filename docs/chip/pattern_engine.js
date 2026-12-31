/**
 * Chip Studio — Composable Motif, Repeat-Rule, Field-Partition & Keepout Engine
 *
 * Strictly separates three concepts:
 *   1. Primitive / Motif  (editable basic unit: zigzag, leaf, arch, or user-built/extracted/imported unit)
 *   2. Arrangement Rule   (single, ring, perimeter equal-arc-length, mirror, staggered tile)
 *   3. Keepout Mask       (base-color quiet-zone window around text/QR/nameplate + hanging-hole avoidance)
 *
 * Outputs pure 2D polygon layers ({ slot, paths }) shared identically by 2D canvas preview
 * and 3D Shapely extrusion (zero mismatch, guaranteed watertight boolean subtraction in 3D).
 */

import { transformPaths } from "./vectorizer.js?v=4";

export const MY_MOTIFS_KEY = "chip_studio_my_motifs_v1";

export const FIELD_PARTITIONS = [
  { id: "none", name: "纯色留白" },
  { id: "split_v", name: "左右对半" },
  { id: "split_h", name: "上下对半" },
  { id: "split_diag", name: "斜切对半" },
  { id: "quad", name: "四象限" },
  { id: "sunburst", name: "放射光束" },
  { id: "rings", name: "同心靶环" },
];

export const REPEAT_MODES = [
  { id: "perimeter", name: "沿边" },
  { id: "ring", name: "环绕" },
  { id: "tile", name: "平铺" },
  { id: "mirror", name: "镜像" },
  { id: "single", name: "单放" },
];

export const KEEPOUT_MODES = [
  { id: "auto", name: "自动避字/码" },
  { id: "pill", name: "姓名横窗" },
  { id: "circle", name: "中央圆窗" },
  { id: "arch", name: "拱门留白" },
  { id: "none", name: "不挖空" },
];

export const BASE_MOTIFS = [
  {
    id: "leaf",
    name: "单叶",
    category: "植物徽饰",
    desc: "沿边交替镜像即成月桂环，平铺即成叶纹暗底",
    defaults: { lengthMm: 5.4, widthMm: 2.5, curve: 0.14, vein: false },
  },
  {
    id: "zigzag",
    name: "折线山脊",
    category: "几何线形",
    desc: "连续折峰或山脊纹，沿边可拼连续锯齿/山脉圈",
    defaults: { peaks: 2, widthMm: 5.6, heightMm: 3.1, strokeMm: 1.05, closed: false },
  },
  {
    id: "arch",
    name: "拱门窗框",
    category: "版面骨架",
    desc: "圆顶拱门内框或实心徽章底，适合放分值与图标",
    defaults: { widthMm: 15.5, heightMm: 17.0, strokeMm: 1.3, filled: false },
  },
  { id: "bezel", name: "环扣", desc: "中空圆环，保留中心底色", defaults: {} },
  { id: "facet", name: "菱晶", desc: "圆角菱形刻面", defaults: {} },
  { id: "cross", name: "十字", desc: "等臂十字纹", defaults: {} },
  { id: "wave", name: "波浪", desc: "等宽连续波峰", defaults: {} },
  { id: "fan", name: "扇贝", desc: "五瓣扇形轮廓", defaults: {} },
  { id: "burst", name: "星芒", desc: "四向内弧星芒", defaults: {} },
];

/* ---- Geometry Primitives ---- */

function roundPt(x, y) {
  return [+x.toFixed(3), +y.toFixed(3)];
}

export function makeCirclePoly(cx, cy, r, seg = 64) {
  const pts = [];
  for (let i = 0; i < seg; i++) {
    const a = (i / seg) * Math.PI * 2;
    pts.push(roundPt(cx + Math.cos(a) * r, cy + Math.sin(a) * r));
  }
  return pts;
}

export function makeRoundRectPoly(cx, cy, w, h, r, seg = 10) {
  const hw = Math.max(0.5, w * 0.5);
  const hh = Math.max(0.5, h * 0.5);
  const rr = Math.max(0, Math.min(r, hw * 0.98, hh * 0.98));
  if (rr < 0.05) {
    return [
      roundPt(cx - hw, cy - hh),
      roundPt(cx + hw, cy - hh),
      roundPt(cx + hw, cy + hh),
      roundPt(cx - hw, cy + hh),
    ];
  }
  const corners = [
    [cx + hw - rr, cy - hh + rr, -Math.PI * 0.5],
    [cx + hw - rr, cy + hh - rr, 0],
    [cx - hw + rr, cy + hh - rr, Math.PI * 0.5],
    [cx - hw + rr, cy - hh + rr, Math.PI],
  ];
  const pts = [];
  for (const [qx, qy, a0] of corners) {
    for (let i = 0; i <= seg; i++) {
      const a = a0 + (i / seg) * (Math.PI * 0.5);
      pts.push(roundPt(qx + Math.cos(a) * rr, qy + Math.sin(a) * rr));
    }
  }
  return pts;
}

function cubicPts(p0, p1, p2, p3, steps = 20) {
  const out = [];
  for (let i = 0; i <= steps; i++) {
    const t = i / steps;
    const u = 1 - t;
    out.push([
      u * u * u * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t * t * t * p3[0],
      u * u * u * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t * t * t * p3[1],
    ]);
  }
  return out;
}

function offsetPolylinePolygon(pts, halfW) {
  if (!pts || pts.length < 2) return [];
  const n = pts.length;
  const left = [];
  const right = [];
  for (let i = 0; i < n; i++) {
    let nx = 0, ny = 0;
    if (i === 0) {
      const dx = pts[1][0] - pts[0][0], dy = pts[1][1] - pts[0][1];
      const len = Math.hypot(dx, dy) || 1;
      nx = -dy / len; ny = dx / len;
    } else if (i === n - 1) {
      const dx = pts[n - 1][0] - pts[n - 2][0], dy = pts[n - 1][1] - pts[n - 2][1];
      const len = Math.hypot(dx, dy) || 1;
      nx = -dy / len; ny = dx / len;
    } else {
      const dx1 = pts[i][0] - pts[i - 1][0], dy1 = pts[i][1] - pts[i - 1][1];
      const l1 = Math.hypot(dx1, dy1) || 1;
      const n1x = -dy1 / l1, n1y = dx1 / l1;
      const dx2 = pts[i + 1][0] - pts[i][0], dy2 = pts[i + 1][1] - pts[i][1];
      const l2 = Math.hypot(dx2, dy2) || 1;
      const n2x = -dy2 / l2, n2y = dx2 / l2;
      let bx = n1x + n2x, by = n1y + n2y;
      const bl = Math.hypot(bx, by);
      if (bl < 1e-4) {
        nx = n1x; ny = n1y;
      } else {
        bx /= bl; by /= bl;
        const dot = Math.max(0.42, bx * n1x + by * n1y); // clamp miter length
        nx = bx / dot; ny = by / dot;
      }
    }
    left.push(roundPt(pts[i][0] + nx * halfW, pts[i][1] + ny * halfW));
    right.push(roundPt(pts[i][0] - nx * halfW, pts[i][1] - ny * halfW));
  }
  return [...left, ...right.reverse()];
}

/**
 * Build printable 2D vector paths for a base motif.
 * Coordinates are in mm, centered around (0, 0).
 */
export function buildBaseMotifPaths(motifId, params = {}) {
  if (motifId === "bezel") return [{ outer: makeCirclePoly(0, 0, 2.15), holes: [makeCirclePoly(0, 0, 1.1).reverse()] }];
  if (motifId === "facet") return [{ outer: roundedPolyContour([[0,-1.9],[2.8,0],[0,1.9],[-2.8,0]], 0.35), holes: [] }];
  if (motifId === "cross") return [{ outer: [[-.7,-2.1],[.7,-2.1],[.7,-.7],[2.1,-.7],[2.1,.7],[.7,.7],[.7,2.1],[-.7,2.1],[-.7,.7],[-2.1,.7],[-2.1,-.7],[-.7,-.7]], holes: [] }];
  if (motifId === "wave") {
    const wave = Array.from({length: 49}, (_, i) => roundPt(i / 8 - 3, .85 * Math.sin(i * Math.PI / 24)));
    return [{ outer: offsetPolylinePolygon(wave, .52), holes: [] }];
  }
  if (motifId === "fan") {
    const outer = [[-.7,-1.8],[.7,-1.8]];
    for (let i = 0; i <= 80; i++) {
      const a = .52 + (Math.PI - 1.04) * i / 80;
      const r = 3.1 + .4 * Math.sin(i * Math.PI / 16) ** 2;
      outer.push(roundPt(r * Math.cos(a), r * Math.sin(a) - 1.5));
    }
    return [{ outer, holes: [] }];
  }
  if (motifId === "burst") {
    const outer = Array.from({length: 96}, (_, i) => {
      const a = i * Math.PI / 48, r = 1.15 + 1.25 * Math.cos(2 * a) ** 4;
      return roundPt(r * Math.cos(a), r * Math.sin(a));
    });
    return [{ outer, holes: [] }];
  }
  if (motifId === "leaf") {
    const L = Math.max(2.4, Math.min(14.0, Number(params.lengthMm ?? 5.4)));
    const W = Math.max(1.2, Math.min(8.0, Number(params.widthMm ?? 2.5)));
    const curve = Math.max(-0.5, Math.min(0.5, Number(params.curve ?? 0.14)));
    const hL = L * 0.5;
    const hW = W * 0.5;
    const bend = curve * L * 0.35;
    const right = cubicPts([0, -hL], [hW * 1.15 + bend * 0.5, -hL * 0.32], [hW * 0.92 + bend, hL * 0.42], [bend * 0.45, hL], 18);
    const left = cubicPts([bend * 0.45, hL], [-hW * 0.92 + bend * 0.4, hL * 0.42], [-hW * 1.15 + bend * 0.1, -hL * 0.32], [0, -hL], 18);
    const outer = [...right, ...left.slice(1, -1)].map(([x, y]) => roundPt(x, y));
    const holes = [];
    // Only cut a central vein when wall thickness on both sides remains >= 0.72mm (printable on 0.4mm nozzle)
    if (params.vein && W >= 3.0 && L >= 4.5) {
      const vw = Math.max(0.45, Math.min(0.75, W * 0.18));
      const vl = L * 0.46;
      holes.push(makeRoundRectPoly(bend * 0.25, 0, vw, vl, vw * 0.48, 6));
    }
    return [{ outer, holes }];
  }

  if (motifId === "zigzag") {
    const peaks = Math.max(1, Math.min(3, Math.round(Number(params.peaks ?? 2))));
    const W = Math.max(2.6, Math.min(14.0, Number(params.widthMm ?? 5.6)));
    const H = Math.max(1.5, Math.min(8.5, Number(params.heightMm ?? 3.1)));
    const stroke = Math.max(0.75, Math.min(2.2, Number(params.strokeMm ?? 1.05)));
    if (params.closed) {
      // Closed twin-peak mountain silhouette
      const pts = [];
      const segs = peaks * 2;
      for (let i = 0; i <= segs; i++) {
        const x = -W * 0.5 + (W * i) / segs;
        const y = i % 2 === 1 ? H * 0.5 : -H * 0.35;
        pts.push(roundPt(x, y));
      }
      pts.push(roundPt(W * 0.5, -H * 0.5));
      pts.push(roundPt(-W * 0.5, -H * 0.5));
      return [{ outer: pts, holes: [] }];
    }
    const pts = [];
    const segs = peaks * 2;
    for (let i = 0; i <= segs; i++) {
      const x = -W * 0.5 + (W * i) / segs;
      const y = i % 2 === 1 ? H * 0.5 : -H * 0.5;
      pts.push([x, y]);
    }
    return [{ outer: offsetPolylinePolygon(pts, stroke * 0.5), holes: [] }];
  }

  if (motifId === "arch") {
    const W = Math.max(6.0, Math.min(30.0, Number(params.widthMm ?? 15.5)));
    const H = Math.max(7.0, Math.min(30.0, Number(params.heightMm ?? 17.0)));
    const stroke = Math.max(0.8, Math.min(3.0, Number(params.strokeMm ?? 1.3)));
    const archPoly = (w, h) => {
      const hw = w * 0.5;
      const hh = h * 0.5;
      const r = Math.min(hw, h * 0.55);
      const cy = hh - r;
      const pts = [roundPt(-hw, -hh), roundPt(hw, -hh)];
      const steps = 28;
      for (let i = 0; i <= steps; i++) {
        const a = (i / steps) * Math.PI;
        pts.push(roundPt(Math.cos(a) * r, cy + Math.sin(a) * r));
      }
      return pts;
    };
    const outer = archPoly(W, H);
    if (params.filled || W - stroke * 2 < 2.5 || H - stroke * 2 < 2.5) {
      return [{ outer, holes: [] }];
    }
    const inner = archPoly(W - stroke * 2, H - stroke * 2).reverse();
    return [{ outer, holes: [inner] }];
  }

  // Fallback diamond primitive
  return [{ outer: [[0, 2.5], [2.0, 0], [0, -2.5], [-2.0, 0]], holes: [] }];
}

/**
 * Compile a custom Motif Studio composition (array of sub-shapes on a 16x16mm mini-canvas)
 * into printable 2D paths. Supports positive shapes ("add"), holes ("cut"), and mirrorX.
 */
export function compileMotifStudioShapes(shapes = []) {
  const solids = [];
  const holes = [];

  const buildUnit = (sh) => {
    const kind = sh.kind || "leaf";
    let basePaths = [];
    if (kind === "leaf" || kind === "zigzag" || kind === "arch") {
      basePaths = buildBaseMotifPaths(kind, sh.params || {});
    } else if (kind === "circle") {
      basePaths = [{ outer: makeCirclePoly(0, 0, Number(sh.r ?? 2.2), 36), holes: [] }];
    } else if (kind === "rect") {
      basePaths = [{ outer: makeRoundRectPoly(0, 0, Number(sh.w ?? 4.2), Number(sh.h ?? 2.0), Number(sh.r ?? 0.5), 8), holes: [] }];
    } else if (kind === "diamond") {
      const hw = Number(sh.w ?? 3.6) * 0.5, hh = Number(sh.h ?? 5.0) * 0.5;
      basePaths = [{ outer: [roundPt(0, hh), roundPt(hw, 0), roundPt(0, -hh), roundPt(-hw, 0)], holes: [] }];
    } else if (kind === "triangle") {
      const hw = Number(sh.w ?? 4.4) * 0.5, hh = Number(sh.h ?? 4.0) * 0.5;
      basePaths = [{ outer: [roundPt(0, hh), roundPt(hw, -hh), roundPt(-hw, -hh)], holes: [] }];
    } else if (kind === "custom" && Array.isArray(sh.paths)) {
      basePaths = sh.paths;
    }
    const tf = { x: Number(sh.x || 0), y: Number(sh.y || 0), scale: Number(sh.scale || 1), rotateDeg: Number(sh.rotateDeg || 0) };
    const placed = transformPaths(basePaths, tf);
    if (!sh.mirrorX || Math.abs(tf.x) < 0.05) return placed;
    const mirrored = placed.map((p) => ({
      outer: p.outer.map(([x, y]) => roundPt(-x, y)).reverse(),
      holes: (p.holes || []).map((h) => h.map(([x, y]) => roundPt(-x, y)).reverse()),
    }));
    return [...placed, ...mirrored];
  };

  for (const sh of shapes) {
    if (sh.visible === false) continue;
    const paths = buildUnit(sh);
    if (sh.op === "cut") {
      for (const p of paths) holes.push(p.outer);
    } else {
      solids.push(...paths);
    }
  }
  // Attach cut holes to the largest solid polygon so single-layer preview & extrusion cleanly punch out holes
  if (holes.length && solids.length) {
    solids[0] = { outer: solids[0].outer, holes: [...(solids[0].holes || []), ...holes] };
  }
  return solids;
}

/* ---- Exact Perimeter Resampling for All 6 Outlines ---- */

function polyBBox(paths) {
  let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity;
  for (const p of paths || []) {
    for (const [x, y] of p.outer || []) {
      if (x < minX) minX = x;
      if (x > maxX) maxX = x;
      if (y < minY) minY = y;
      if (y > maxY) maxY = y;
    }
  }
  if (!isFinite(minX)) return { minX: -2, maxX: 2, minY: -2, maxY: 2, w: 4, h: 4 };
  return { minX, maxX, minY, maxY, w: maxX - minX, h: maxY - minY };
}

function roundedPolyContour(verts, cornerR, arcSeg = 8) {
  const n = verts.length;
  const pts = [];
  for (let i = 0; i < n; i++) {
    const prev = verts[(i - 1 + n) % n];
    const curr = verts[i];
    const next = verts[(i + 1) % n];
    const v1x = prev[0] - curr[0], v1y = prev[1] - curr[1];
    const v2x = next[0] - curr[0], v2y = next[1] - curr[1];
    const l1 = Math.hypot(v1x, v1y) || 1;
    const l2 = Math.hypot(v2x, v2y) || 1;
    const u1x = v1x / l1, u1y = v1y / l1;
    const u2x = v2x / l2, u2y = v2y / l2;
    const dot = Math.max(-0.999, Math.min(0.999, u1x * u2x + u1y * u2y));
    const halfAng = Math.acos(dot) * 0.5;
    const tanH = Math.tan(halfAng);
    const dist = Math.min(l1 * 0.45, l2 * 0.45, cornerR / Math.max(0.15, tanH));
    const effR = dist * tanH;
    const pStart = [curr[0] + u1x * dist, curr[1] + u1y * dist];
    const pEnd = [curr[0] + u2x * dist, curr[1] + u2y * dist];
    const bx = u1x + u2x, by = u1y + u2y;
    const bl = Math.hypot(bx, by) || 1;
    const cDist = effR / Math.max(0.15, Math.sin(halfAng));
    const cx = curr[0] + (bx / bl) * cDist;
    const cy = curr[1] + (by / bl) * cDist;
    let a0 = Math.atan2(pStart[1] - cy, pStart[0] - cx);
    let a1 = Math.atan2(pEnd[1] - cy, pEnd[0] - cx);
    let da = a1 - a0;
    while (da <= -Math.PI) da += Math.PI * 2;
    while (da > Math.PI) da -= Math.PI * 2;
    for (let s = 0; s <= arcSeg; s++) {
      const a = a0 + (da * s) / arcSeg;
      pts.push([cx + Math.cos(a) * effR, cy + Math.sin(a) * effR]);
    }
  }
  return pts;
}

/**
 * Sample the exact closed perimeter track (in mm, Y-up) at `insetMm` inside the chip outer edge.
 * Matches build_chip_outline() in core/chip_generator.py across all 6 outlines!
 */
export function sampleOutlineTrack(spec, insetMm = 5.5) {
  const outline = spec?.outline || "circle";
  const rBase = Number(spec?.diameter_mm || 40) * 0.5;

  if (outline === "circle") {
    const r = Math.max(4.5, rBase - insetMm);
    const seg = 160;
    const pts = [];
    for (let i = 0; i < seg; i++) {
      // Start at 12 o'clock (0, +r) and traverse clockwise for intuitive top-centered symmetry
      const a = Math.PI * 0.5 - (i / seg) * Math.PI * 2;
      pts.push([Math.cos(a) * r, Math.sin(a) * r]);
    }
    return pts;
  }

  const rOuter = rBase + 1.8;
  const cornerOuter = rOuter * 0.22;

  if (outline === "square" || outline === "plaque") {
    const wOut = rOuter * (outline === "plaque" ? 1.48 : 1.0);
    const hOut = rOuter;
    const w = Math.max(5.0, wOut - insetMm);
    const h = Math.max(5.0, hOut - insetMm);
    const c = Math.max(1.2, cornerOuter - insetMm * 0.55);
    // Start top-center clockwise
    const corners = [
      [w, h], [w, -h], [-w, -h], [-w, h],
    ];
    const poly = roundedPolyContour(corners, c, 12);
    // Rotate array so index 0 is closest to (0, +h)
    return rotateTrackToTopCenter(poly);
  }

  if (outline === "hex" || outline === "oct") {
    const n = outline === "hex" ? 6 : 8;
    const rIn = Math.max(5.0, rOuter - insetMm);
    const c = Math.max(1.0, cornerOuter - insetMm * 0.55);
    const aRad = rIn / Math.cos(Math.PI / n);
    const phase = Math.PI * 0.5 + Math.PI / n;
    const verts = [];
    for (let i = 0; i < n; i++) {
      const a = phase - (i * Math.PI * 2) / n;
      verts.push([aRad * Math.cos(a), aRad * Math.sin(a)]);
    }
    return rotateTrackToTopCenter(roundedPolyContour(verts, c, 10));
  }

  if (outline === "bloom") {
    const seg = 180;
    const pts = [];
    for (let i = 0; i < seg; i++) {
      const a = Math.PI * 0.5 - (i / seg) * Math.PI * 2;
      const r = Math.max(5.0, rOuter * (1.07 + 0.07 * Math.cos(8 * a)) - insetMm);
      pts.push([Math.cos(a) * r, Math.sin(a) * r]);
    }
    return pts;
  }

  return sampleOutlineTrack({ ...spec, outline: "circle" }, insetMm);
}

function rotateTrackToTopCenter(pts) {
  if (!pts.length) return pts;
  let best = 0, bestScore = Infinity;
  for (let i = 0; i < pts.length; i++) {
    const [x, y] = pts[i];
    if (y <= 0) continue;
    const sc = Math.abs(x) - y * 0.01;
    if (sc < bestScore) { bestScore = sc; best = i; }
  }
  return [...pts.slice(best), ...pts.slice(0, best)];
}

function resampleClosedTrack(pts, count, offsetFrac = 0) {
  const n = pts.length;
  if (n < 3 || count < 1) return { samples: [], totalLen: 0 };
  const cum = [0];
  for (let i = 1; i <= n; i++) {
    const a = pts[i - 1], b = pts[i % n];
    cum.push(cum[i - 1] + Math.hypot(b[0] - a[0], b[1] - a[1]));
  }
  const totalLen = cum[n];
  if (totalLen < 1e-4) return { samples: [], totalLen: 0 };

  const sampleAt = (sRaw) => {
    let s = ((sRaw % totalLen) + totalLen) % totalLen;
    let lo = 0, hi = n - 1;
    while (lo < hi) {
      const mid = (lo + hi + 1) >> 1;
      if (cum[mid] <= s) lo = mid; else hi = mid - 1;
    }
    const segLen = Math.max(1e-6, cum[lo + 1] - cum[lo]);
    const t = (s - cum[lo]) / segLen;
    const p0 = pts[lo], p1 = pts[(lo + 1) % n];
    return [p0[0] + (p1[0] - p0[0]) * t, p0[1] + (p1[1] - p0[1]) * t];
  };

  const eps = Math.min(0.6, totalLen / Math.max(48, count * 6));
  const samples = [];
  for (let i = 0; i < count; i++) {
    const s = ((i / count) + offsetFrac) * totalLen;
    const p = sampleAt(s);
    const pPrev = sampleAt(s - eps);
    const pNext = sampleAt(s + eps);
    const tx = pNext[0] - pPrev[0], ty = pNext[1] - pPrev[1];
    const tl = Math.hypot(tx, ty) || 1;
    const ux = tx / tl, uy = ty / tl;
    // Outward normal for clockwise closed track: (+uy, -ux) -> verify away from origin
    let nx = -uy, ny = ux;
    if (nx * p[0] + ny * p[1] < 0) { nx = -nx; ny = -ny; }
    const tangentDeg = (Math.atan2(uy, ux) * 180) / Math.PI;
    const normalDeg = (Math.atan2(ny, nx) * 180) / Math.PI;
    samples.push({ x: p[0], y: p[1], tangentDeg, normalDeg });
  }
  return { samples, totalLen };
}

/* ---- Field Partitions (盘面底纹 / 分区) ---- */

export function compileFieldPartition(fieldSpec, chipSpec, baseSlot, accentSlot) {
  const kind = fieldSpec?.kind || "none";
  if (kind === "none") return [];
  const slot = fieldSpec?.slot !== undefined ? Number(fieldSpec.slot) : accentSlot;
  if (slot === baseSlot) return [];
  const rBase = Number(chipSpec?.diameter_mm || 40) * 0.5;
  const extent = rBase * 1.65; // safely spans plaque/bloom; clipped cleanly by outline & rim in both 2D and 3D!
  const rot = Number(fieldSpec?.angleDeg || 0);
  const paths = [];

  if (kind === "split_v") {
    paths.push({ outer: [[0, -extent], [extent, -extent], [extent, extent], [0, extent]], holes: [] });
  } else if (kind === "split_h") {
    paths.push({ outer: [[-extent, 0], [extent, 0], [extent, extent], [-extent, extent]], holes: [] });
  } else if (kind === "split_diag") {
    paths.push({ outer: [[-extent, -extent], [extent, -extent], [extent, extent]], holes: [] });
  } else if (kind === "quad") {
    paths.push({ outer: [[-extent, 0], [0, 0], [0, extent], [-extent, extent]], holes: [] });
    paths.push({ outer: [[0, -extent], [extent, -extent], [extent, 0], [0, 0]], holes: [] });
  } else if (kind === "sunburst") {
    const rays = Math.max(6, Math.min(20, Math.round(Number(fieldSpec?.rays || 12))));
    const step = (Math.PI * 2) / rays;
    for (let i = 0; i < rays; i++) {
      const a0 = i * step;
      const a1 = a0 + step * 0.48;
      paths.push({
        outer: [
          [0, 0],
          roundPt(Math.cos(a0) * extent, Math.sin(a0) * extent),
          roundPt(Math.cos((a0 + a1) * 0.5) * extent * 1.04, Math.sin((a0 + a1) * 0.5) * extent * 1.04),
          roundPt(Math.cos(a1) * extent, Math.sin(a1) * extent),
        ],
        holes: [],
      });
    }
  } else if (kind === "rings") {
    const rIn = Math.max(6.0, rBase - Number(chipSpec?.rim_width_mm || 4.2) - 1.2);
    const bandW = Math.max(1.2, rIn * 0.16);
    const radii = [rIn * 0.84, rIn * 0.48];
    for (const rr of radii) {
      if (rr - bandW < 1.2) continue;
      paths.push({
        outer: makeCirclePoly(0, 0, rr, 72),
        holes: [makeCirclePoly(0, 0, rr - bandW, 64).reverse()],
      });
    }
  }

  const finalPaths = Math.abs(rot) > 0.1 ? transformPaths(paths, { rotateDeg: rot }) : paths;
  return finalPaths.length ? [{ slot, label: "盘面分区", paths: finalPaths }] : [];
}

/* ---- Main Pattern Compiler (Motif + Arrangement + Keepout) ---- */

export function getInnerHoleInfo(spec) {
  if (spec?.hole_style !== "inner_hole") return null;
  const rMm = Number(spec?.diameter_mm || 40) * 0.5;
  const outline = spec?.outline || "circle";
  const top = outline !== "circle" ? (rMm + 1.8) * (outline === "bloom" ? 1.14 : 1) : rMm;
  const holeR = Math.max(1.0, Math.min(3.5, Number(spec?.hole_diameter_mm || 3.6) * 0.5));
  const hy = top - Math.max(1.6, Math.min(2.4, top * 0.095)) - holeR;
  return { x: 0, y: hy, keepoutR: holeR + 2.4 };
}

/**
 * Compile a live pattern item (Motif + Repeat Rule) into printable polygon layers.
 * Returns { layers, metaInfo: { instanceCount, safeMaxCount, clamped, perimeterMm } }.
 */
export function compilePatternItem(patternCfg, chipSpec, keep = null, field = []) {
  const cfg = patternCfg || {};
  const mode = cfg.mode || "perimeter";
  const slot = Number(cfg.slot ?? 1);
  const scale = Math.max(0.35, Math.min(2.8, Number(cfg.scale ?? 1.0)));
  const angleDeg = Number(cfg.angleDeg ?? 0);
  const mirror = cfg.mirror || "none"; // "none" | "alternate" | "flip_x"
  const orientation = cfg.orientation || "tangent"; // "tangent" | "inward" | "upright"
  const offsetDeg = Number(cfg.offsetDeg ?? 0);
  const hiddenSet = new Set(cfg.hiddenInstances || []);
  const unlinkedMap = cfg.unlinkedInstances || {};

  // Resolve master unit paths (either live parametric base motif or immutable user motif snapshot)
  let rawUnit = [];
  if (cfg.motifId === "custom" && Array.isArray(cfg.motifPaths) && cfg.motifPaths.length) {
    rawUnit = cfg.motifPaths;
  } else if (Array.isArray(cfg.studioShapes) && cfg.studioShapes.length) {
    rawUnit = compileMotifStudioShapes(cfg.studioShapes);
  } else {
    rawUnit = buildBaseMotifPaths(cfg.motifId || "leaf", cfg.motifParams || {});
  }
  if (!rawUnit.length) {
    return { layers: [], metaInfo: { instanceCount: 0, safeMaxCount: 0, clamped: false, perimeterMm: 0 } };
  }

  const unitScaled = Math.abs(scale - 1) > 1e-3 ? transformPaths(rawUnit, { scale }) : rawUnit;
  const ubb = polyBBox(unitScaled);
  const unitSpan = Math.max(1.8, Math.max(ubb.w, ubb.h));
  const holeInfo = getInnerHoleInfo(chipSpec);

  const flipX = (paths) =>
    paths.map((p) => ({
      outer: p.outer.map(([x, y]) => roundPt(-x, y)).reverse(),
      holes: (p.holes || []).map((h) => h.map(([x, y]) => roundPt(-x, y)).reverse()),
    }));
  const unitMirrored = flipX(unitScaled);

  const outPaths = [];
  const inverse = [];
  const windows = (keep?.paths || []).map(p => ({...polyBBox([p]), ring: p.outer}));
  const baseSlot = chipSpec.slot_map?.base ?? 0;
  const matching = field.filter(lr => lr.slot === slot).flatMap(lr => lr.paths);
  function inside([x, y], ring) {
    let hit = false;
    for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
      const [a, b] = ring[i], [c, d] = ring[j];
      if ((b > y) !== (d > y) && x < (c - a) * (y - b) / (d - b) + a) hit = !hit;
    }
    return hit;
  }
  let safeMaxCount = 24;
  let clamped = false;
  let perimeterMm = 0;
  let totalGenerated = 0;

  const emitInstance = (idx, x, y, rotDeg, isMirrored = false) => {
    if (hiddenSet.has(idx)) return;
    const ov = unlinkedMap[String(idx)];
    const px = x + Number(ov?.dx || 0);
    const py = y + Number(ov?.dy || 0);
    const pr = rotDeg + Number(ov?.dRot || 0);
    const ps = Number(ov?.scale || 1);
    if (holeInfo && Math.hypot(px - holeInfo.x, py - holeInfo.y) < holeInfo.keepoutR + unitSpan * 0.35) {
      return;
    }
    const src = isMirrored ? unitMirrored : unitScaled;
    const placed = transformPaths(src, { x: px, y: py, rotateDeg: pr, scale: ps });
    // Reserve whole repeated units near lettering. Invert units on a matching field.
    let target = outPaths;
    if (mode !== "single" && (windows.length || matching.length)) {
      const b = polyBBox(placed);
      const gap = (chipSpec.nozzle_mm || .4) * 1.25;
      if (windows.some(w => b.minX < w.maxX + gap && b.maxX > w.minX - gap &&
          b.minY < w.maxY + gap && b.maxY > w.minY - gap &&
          (inside([px, py], w.ring) || placed.some(p => p.outer.some(pt => inside(pt, w.ring))) ||
           w.ring.some(([x,y]) => x >= b.minX-gap && x <= b.maxX+gap && y >= b.minY-gap && y <= b.maxY+gap)))) return;
      if (matching.length) {
        const samples = [[px, py]];
        for (const x of [b.minX - gap, b.maxX + gap]) {
          for (const y of [b.minY - gap, b.maxY + gap]) samples.push([x, y]);
        }
        const onFill = samples.map(pt => matching.some(p => inside(pt, p.outer) &&
          !(p.holes || []).some(h => inside(pt, h))));
        if (onFill.some(Boolean) && !onFill.every(Boolean)) return;
        if (onFill[0]) target = inverse;
      }
    }
    target.push(...placed);
    totalGenerated++;
  };

  if (mode === "single") {
    emitInstance(0, 0, 0, angleDeg, mirror === "flip_x");
  } else if (mode === "mirror") {
    const style = cfg.mirrorStyle || "lr"; // "lr" | "tb" | "quad"
    const rMm = Number(chipSpec?.diameter_mm || 40) * 0.5;
    const spread = Math.max(3.5, Math.min(rMm * 0.58, Number(cfg.spreadMm ?? 7.5)));
    if (style === "lr") {
      emitInstance(0, -spread, 0, angleDeg, false);
      emitInstance(1, spread, 0, -angleDeg, true);
    } else if (style === "tb") {
      emitInstance(0, 0, spread, angleDeg, false);
      emitInstance(1, 0, -spread, angleDeg + 180, false);
    } else {
      emitInstance(0, -spread * 0.82, spread * 0.82, angleDeg, false);
      emitInstance(1, spread * 0.82, spread * 0.82, -angleDeg, true);
      emitInstance(2, -spread * 0.82, -spread * 0.82, 180 - angleDeg, true);
      emitInstance(3, spread * 0.82, -spread * 0.82, 180 + angleDeg, false);
    }
  } else if (mode === "ring" || mode === "perimeter") {
    const rimW = Number(chipSpec?.rim_width_mm || 4.2);
    const defaultInset = rimW + Math.max(2.2, ubb.h * 0.55 + 1.0);
    const insetMm = Math.max(rimW + 1.2, Number(cfg.insetMm ?? defaultInset));
    const trackSpec = mode === "ring" ? { ...chipSpec, outline: "circle" } : chipSpec;
    const trackPts = sampleOutlineTrack(trackSpec, insetMm);
    const pre = resampleClosedTrack(trackPts, 1, 0);
    perimeterMm = +pre.totalLen.toFixed(1);

    // Minimum FDM-printable clearance guard (0.85mm gap so 0.4mm nozzle never fuses adjacent motifs)
    const minPitch = Math.max(2.2, ubb.w * 0.82 + 0.85);
    safeMaxCount = Math.max(4, Math.min(28, Math.floor(perimeterMm / minPitch)));
    const reqCount = Math.max(4, Math.round(Number(cfg.count ?? 12)));
    const count = Math.min(reqCount, safeMaxCount);
    clamped = reqCount > safeMaxCount;

    const { samples } = resampleClosedTrack(trackPts, count, offsetDeg / 360);
    for (let i = 0; i < samples.length; i++) {
      const sp = samples[i];
      const altFlip = mirror === "alternate" && i % 2 === 1;
      let baseRot = 0;
      if (orientation === "tangent") baseRot = sp.tangentDeg;
      else if (orientation === "inward") baseRot = sp.normalDeg + 90;
      else baseRot = 0; // upright
      const rot = baseRot + (altFlip ? -angleDeg : angleDeg);
      emitInstance(i, sp.x, sp.y, rot, altFlip || mirror === "flip_x");
    }
  } else if (mode === "tile") {
    const rMm = Number(chipSpec?.diameter_mm || 40) * 0.5;
    const outline = chipSpec?.outline || "circle";
    const spanX = outline === "plaque" ? (rMm + 1.8) * 1.48 : rMm + 3.0;
    const spanY = rMm + 3.0;
    const spacing = Math.max(0.9, Math.min(8.0, Number(cfg.spacingMm ?? 2.2)));
    const stepX = Math.max(2.8, ubb.w + spacing);
    const stepY = Math.max(2.8, ubb.h + spacing);
    const stagger = cfg.stagger !== false;
    const tileRotRad = ((Number(cfg.tileAngleDeg ?? 0)) * Math.PI) / 180;
    const cR = Math.cos(tileRotRad), sR = Math.sin(tileRotRad);
    const maxR = Math.hypot(spanX, spanY) + unitSpan;
    const cols = Math.min(12, Math.ceil(maxR / stepX));
    const rows = Math.min(12, Math.ceil(maxR / stepY));
    let idx = 0;
    for (let r = -rows; r <= rows; r++) {
      const rowShift = stagger && (r & 1) ? stepX * 0.5 : 0;
      const rowMir = mirror === "alternate" && (r & 1) !== 0;
      for (let c = -cols; c <= cols; c++) {
        const lx = c * stepX + rowShift;
        const ly = r * stepY;
        const wx = lx * cR - ly * sR;
        const wy = lx * sR + ly * cR;
        if (Math.abs(wx) > spanX || Math.abs(wy) > spanY) continue;
        emitInstance(idx++, wx, wy, angleDeg + Number(cfg.tileAngleDeg ?? 0), rowMir || mirror === "flip_x");
        if (idx >= 120) break;
      }
      if (idx >= 120) break;
    }
    safeMaxCount = 120;
  }

  return {
    layers: [{ slot, label: cfg.label || "花纹", paths: outPaths },
      { slot: baseSlot, label: "反色花纹", paths: inverse }].filter(lr => lr.paths.length),
    metaInfo: {
      instanceCount: totalGenerated,
      safeMaxCount,
      clamped,
      perimeterMm,
    },
  };
}

/**
 * Build a crisp base-color Keepout Window polygon so background patterns / partitions
 * never collide with names, logos, or QR quiet zones!
 */
export function buildKeepoutLayer(keepoutCfg, chipSpec, faceItems, baseSlot, getCompiledFn) {
  const mode = keepoutCfg?.mode || "auto";
  if (mode === "none") return null;
  const rMm = Number(chipSpec?.diameter_mm || 40) * 0.5;
  const outline = chipSpec?.outline || "circle";
  const pad = Math.max(1.0, Math.min(4.0, Number(keepoutCfg?.padMm ?? 1.8)));
  const paths = [];

  if (mode === "pill") {
    const w = Math.max(10, Math.min(outline === "plaque" ? rMm * 2.1 : rMm * 1.45, Number(keepoutCfg?.widthMm ?? (outline === "plaque" ? 30 : 21))));
    const h = Math.max(5.5, Math.min(rMm * 1.1, Number(keepoutCfg?.heightMm ?? 9.5)));
    paths.push({ outer: makeRoundRectPoly(0, Number(keepoutCfg?.yMm || 0), w, h, h * 0.48, 12), holes: [] });
  } else if (mode === "arch") {
    const w = Math.max(9, Math.min(rMm * 1.35, Number(keepoutCfg?.widthMm ?? 15.5)));
    const h = Math.max(10, Math.min(rMm * 1.35, Number(keepoutCfg?.heightMm ?? 17.0)));
    paths.push(...buildBaseMotifPaths("arch", { widthMm: w, heightMm: h, filled: true }));
  }
  // A decorative window is a minimum. Protect transformed artwork beyond its edges too.
  const circleY = Number(keepoutCfg?.yMm || 0);
  let radius = Math.max(4.5, Math.min(rMm * .72, Number(keepoutCfg?.radiusMm ?? 9.5)));
  for (const it of faceItems || []) {
    if (it.visible === false || it.type === "pattern") continue;
    const compiled = getCompiledFn ? getCompiledFn(it) : it.layersRaw;
    const contours = (compiled || []).flatMap((lr) => lr.paths || []);
    if (!contours.length) continue;
    if (mode === "circle" && it.type !== "qr") {
      for (const path of contours) for (const [x,y] of path.outer) {
        radius = Math.max(radius, Math.hypot(x, y - circleY) + pad);
      }
      continue;
    }
    const bb = polyBBox(contours);
    if (!bb || bb.w < 0.5) continue;
    const cx = (bb.minX + bb.maxX) * 0.5;
    const cy = (bb.minY + bb.maxY) * 0.5;
    const p = it.type === "qr" ? Math.max(4 * (it.meta?.module_mm || .8) * (it.transform?.scale || 1), pad) : pad;
    paths.push({
      outer: makeRoundRectPoly(cx, cy, bb.w + p * 2, bb.h + p * 2, it.type === "qr" ? 0 : p, 10),
      holes: [],
    });
  }
  if (mode === "circle") paths.push({ outer: makeCirclePoly(0, circleY, radius, 144), holes: [] });
  return paths.length ? { slot: baseSlot, label: "留白窗", paths } : null;
}

/* ---- "我的纹样" Persistent Library (Immutable Snapshot Storage) ---- */

export function loadSavedMotifs() {
  try {
    const raw = localStorage.getItem(MY_MOTIFS_KEY);
    const list = raw ? JSON.parse(raw) : [];
    return Array.isArray(list) ? list : [];
  } catch {
    return [];
  }
}

export function saveCustomMotif(motifObj) {
  const list = loadSavedMotifs();
  const snapshot = {
    id: motifObj.id || `motif_${Date.now().toString(36)}`,
    name: String(motifObj.name || "我的纹样").trim().slice(0, 18),
    createdAt: Date.now(),
    // Immutable deep clone of paths so editing library never mutates old projects!
    paths: JSON.parse(JSON.stringify(motifObj.paths || [])),
    studioShapes: motifObj.studioShapes ? JSON.parse(JSON.stringify(motifObj.studioShapes)) : null,
  };
  const idx = list.findIndex((m) => m.id === snapshot.id);
  if (idx >= 0) list[idx] = snapshot;
  else list.unshift(snapshot);
  localStorage.setItem(MY_MOTIFS_KEY, JSON.stringify(list.slice(0, 40)));
  return snapshot;
}

export function deleteCustomMotif(id) {
  const list = loadSavedMotifs().filter((m) => m.id !== id);
  localStorage.setItem(MY_MOTIFS_KEY, JSON.stringify(list));
  return list;
}
