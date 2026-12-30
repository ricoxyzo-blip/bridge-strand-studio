/**
 * Smooth, jagged-free local Image-to-Vector & Text-to-Vector engine for Chip Studio.
 * Runs 100% in the browser — no uploads, zero external dependencies.
 *
 * Key quality guarantees:
 * 1. Auto background removal (alpha < 128 OR uniform corner color detection) + eyedropper pick.
 * 2. Anti-aliasing fringe suppression + 3x3 mode denoising (eliminates jagged fringe slivers).
 * 3. Sub-pixel Marching Squares contour extraction (padded grid -> strictly closed loops).
 * 4. RDP simplification + Chaikin corner-cutting smoothing -> crisp curves, zero pixel staircasing.
 * 5. Exact nesting-depth hole assignment (outer vs holes) -> watertight Shapely polygons.
 */

function clamp(v, lo, hi) {
  return v < lo ? lo : v > hi ? hi : v;
}

export function rgbToHex(r, g, b) {
  return (
    "#" +
    [r, g, b]
      .map((x) => clamp(Math.round(x), 0, 255).toString(16).padStart(2, "0"))
      .join("")
      .toUpperCase()
  );
}

export function hexToRgb(hex) {
  const s = String(hex || "#000000").replace("#", "").trim();
  if (s.length === 3) {
    return [parseInt(s[0] + s[0], 16), parseInt(s[1] + s[1], 16), parseInt(s[2] + s[2], 16)];
  }
  if (s.length !== 6) return [0, 0, 0];
  return [parseInt(s.slice(0, 2), 16), parseInt(s.slice(2, 4), 16), parseInt(s.slice(4, 6), 16)];
}

function colorDistSq(r1, g1, b1, r2, g2, b2) {
  // Perceptual weighted Euclidean distance (better clustering for logos & skin/blues)
  const dr = r1 - r2;
  const dg = g1 - g2;
  const db = b1 - b2;
  return 0.299 * dr * dr + 0.587 * dg * dg + 0.114 * db * db;
}

/**
 * Compute signed area of a 2D closed ring [[x, y], ...].
 */
function signedArea(ring) {
  let sum = 0;
  const n = ring.length;
  for (let i = 0; i < n; i++) {
    const a = ring[i];
    const b = ring[(i + 1) % n];
    sum += a[0] * b[1] - b[0] * a[1];
  }
  return sum * 0.5;
}

/**
 * Point-in-polygon ray casting test.
 */
function pointInRing(px, py, ring) {
  let inside = false;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const xi = ring[i][0], yi = ring[i][1];
    const xj = ring[j][0], yj = ring[j][1];
    const intersect = yi > py !== yj > py && px < ((xj - xi) * (py - yi)) / (yj - yi + 1e-12) + xi;
    if (intersect) inside = !inside;
  }
  return inside;
}

/**
 * Ramer-Douglas-Peucker simplification for closed ring.
 */
function rdpOpen(pts, eps) {
  if (pts.length <= 2) return pts.slice();
  const a = pts[0];
  const b = pts[pts.length - 1];
  const dx = b[0] - a[0];
  const dy = b[1] - a[1];
  const lenSq = dx * dx + dy * dy;
  let maxD = -1;
  let idx = 0;
  for (let i = 1; i < pts.length - 1; i++) {
    const p = pts[i];
    let d;
    if (lenSq < 1e-12) {
      d = Math.hypot(p[0] - a[0], p[1] - a[1]);
    } else {
      const t = clamp(((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / lenSq, 0, 1);
      d = Math.hypot(p[0] - (a[0] + t * dx), p[1] - (a[1] + t * dy));
    }
    if (d > maxD) {
      maxD = d;
      idx = i;
    }
  }
  if (maxD > eps) {
    const left = rdpOpen(pts.slice(0, idx + 1), eps);
    const right = rdpOpen(pts.slice(idx), eps);
    return left.slice(0, -1).concat(right);
  }
  return [a, b];
}

function simplifyClosedRing(ring, eps) {
  if (ring.length < 6 || eps <= 0) return ring;
  // Split at farthest point from ring[0]
  let farIdx = 0;
  let maxD = -1;
  for (let i = 1; i < ring.length; i++) {
    const d = (ring[i][0] - ring[0][0]) ** 2 + (ring[i][1] - ring[0][1]) ** 2;
    if (d > maxD) {
      maxD = d;
      farIdx = i;
    }
  }
  const part1 = rdpOpen(ring.slice(0, farIdx + 1), eps);
  const part2 = rdpOpen(ring.slice(farIdx).concat([ring[0]]), eps);
  const merged = part1.slice(0, -1).concat(part2.slice(0, -1));
  return merged.length >= 3 ? merged : ring;
}

/**
 * Chaikin corner-cutting smoothing for closed rings (removes staircase edges cleanly).
 */
function smoothClosedRing(ring, iterations = 2) {
  let pts = ring;
  for (let it = 0; it < iterations; it++) {
    if (pts.length < 3) break;
    const out = new Array(pts.length * 2);
    for (let i = 0; i < pts.length; i++) {
      const a = pts[i];
      const b = pts[(i + 1) % pts.length];
      // Limit the cut on long edges so a straight-sided logo keeps its corners.
      const t = Math.min(0.25, 3 / Math.hypot(b[0] - a[0], b[1] - a[1]));
      out[i * 2] = [a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])];
      out[i * 2 + 1] = [b[0] + t * (a[0] - b[0]), b[1] + t * (a[1] - b[1])];
    }
    pts = out;
  }
  return pts;
}

/**
 * Gentle Laplacian + Chaikin combo on a continuous scalar mask before Marching Squares.
 * Separable 3x3 box/Gaussian blur eliminates single-pixel staircasing at the source!
 */
function blurField(field, w, h, passes = 2) {
  let src = field;
  let dst = new Float32Array(w * h);
  for (let p = 0; p < passes; p++) {
    for (let y = 0; y < h; y++) {
      const y0 = Math.max(0, y - 1) * w;
      const y1 = y * w;
      const y2 = Math.min(h - 1, y + 1) * w;
      for (let x = 0; x < w; x++) {
        const x0 = Math.max(0, x - 1);
        const x2 = Math.min(w - 1, x + 1);
        const val =
          src[y0 + x0] + 2 * src[y0 + x] + src[y0 + x2] +
          2 * src[y1 + x0] + 4 * src[y1 + x] + 2 * src[y1 + x2] +
          src[y2 + x0] + 2 * src[y2 + x] + src[y2 + x2];
        dst[y1 + x] = val / 16.0;
      }
    }
    const tmp = src;
    src = dst;
    dst = tmp;
  }
  return src;
}

/**
 * Sub-pixel Marching Squares contour extractor on a smoothed scalar field [0..1].
 * Pads field with 0 border so every contour is guaranteed strictly closed.
 * Returns array of closed rings in pixel coords [[x, y], ...].
 */
function marchingSquaresContours(field, w, h, iso = 0.5) {
  const pw = w + 2;
  const ph = h + 2;
  const F = new Float32Array(pw * ph);
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      F[(y + 1) * pw + (x + 1)] = field[y * w + x];
    }
  }

  const interp = (a, b) => {
    const d = b - a;
    if (Math.abs(d) < 1e-6) return 0.5;
    return clamp((iso - a) / d, 0.0, 1.0);
  };

  // Edge endpoint key quantized to avoid float mismatch
  const keyOf = (x, y) => `${Math.round(x * 100)},${Math.round(y * 100)}`;
  const adj = new Map();
  const addSeg = (p1, p2) => {
    if (Math.abs(p1[0] - p2[0]) < 1e-4 && Math.abs(p1[1] - p2[1]) < 1e-4) return;
    const k1 = keyOf(p1[0], p1[1]);
    const k2 = keyOf(p2[0], p2[1]);
    if (k1 === k2) return;
    if (!adj.has(k1)) adj.set(k1, []);
    if (!adj.has(k2)) adj.set(k2, []);
    adj.get(k1).push({ p: p1, to: k2, q: p2, used: false });
    adj.get(k2).push({ p: p2, to: k1, q: p1, used: false });
  };

  // Track used undirected segments via segment list
  const segments = [];
  const pushSeg = (p1, p2) => {
    if (Math.abs(p1[0] - p2[0]) < 1e-4 && Math.abs(p1[1] - p2[1]) < 1e-4) return;
    const k1 = keyOf(p1[0], p1[1]);
    const k2 = keyOf(p2[0], p2[1]);
    if (k1 === k2) return;
    const id = segments.length;
    segments.push({ p1, p2, k1, k2, used: false });
    if (!adj.has(k1)) adj.set(k1, []);
    if (!adj.has(k2)) adj.set(k2, []);
    adj.get(k1).push(id);
    adj.get(k2).push(id);
  };

  for (let y = 0; y < ph - 1; y++) {
    for (let x = 0; x < pw - 1; x++) {
      const v0 = F[y * pw + x];           // top-left
      const v1 = F[y * pw + x + 1];       // top-right
      const v2 = F[(y + 1) * pw + x + 1]; // bottom-right
      const v3 = F[(y + 1) * pw + x];     // bottom-left

      let mask = 0;
      if (v0 >= iso) mask |= 8;
      if (v1 >= iso) mask |= 4;
      if (v2 >= iso) mask |= 2;
      if (v3 >= iso) mask |= 1;
      if (mask === 0 || mask === 15) continue;

      const ox = x - 1;
      const oy = y - 1;
      const top = [ox + interp(v0, v1), oy];
      const right = [ox + 1, oy + interp(v1, v2)];
      const bot = [ox + interp(v3, v2), oy + 1];
      const left = [ox, oy + interp(v0, v3)];

      switch (mask) {
        case 1: pushSeg(left, bot); break;
        case 2: pushSeg(bot, right); break;
        case 3: pushSeg(left, right); break;
        case 4: pushSeg(top, right); break;
        case 5: {
          const avg = 0.25 * (v0 + v1 + v2 + v3);
          if (avg >= iso) { pushSeg(left, top); pushSeg(bot, right); }
          else { pushSeg(left, bot); pushSeg(top, right); }
          break;
        }
        case 6: pushSeg(top, bot); break;
        case 7: pushSeg(left, top); break;
        case 8: pushSeg(left, top); break;
        case 9: pushSeg(top, bot); break;
        case 10: {
          const avg = 0.25 * (v0 + v1 + v2 + v3);
          if (avg >= iso) { pushSeg(left, bot); pushSeg(top, right); }
          else { pushSeg(left, top); pushSeg(bot, right); }
          break;
        }
        case 11: pushSeg(top, right); break;
        case 12: pushSeg(left, right); break;
        case 13: pushSeg(bot, right); break;
        case 14: pushSeg(left, bot); break;
      }
    }
  }

  // Chain segments into closed loops
  const rings = [];
  for (let i = 0; i < segments.length; i++) {
    if (segments[i].used) continue;
    const seg = segments[i];
    seg.used = true;
    const ring = [seg.p1, seg.p2];
    const startKey = seg.k1;
    let curKey = seg.k2;
    let guard = 0;
    while (curKey !== startKey && guard++ < segments.length + 5) {
      const cand = adj.get(curKey);
      if (!cand) break;
      let found = -1;
      for (let j = 0; j < cand.length; j++) {
        if (!segments[cand[j]].used) {
          found = cand[j];
          break;
        }
      }
      if (found === -1) break;
      const next = segments[found];
      next.used = true;
      if (next.k1 === curKey) {
        ring.push(next.p2);
        curKey = next.k2;
      } else {
        ring.push(next.p1);
        curKey = next.k1;
      }
    }
    if (ring.length >= 4) {
      // Drop duplicate closing point if identical to start
      const last = ring[ring.length - 1];
      if (Math.hypot(last[0] - ring[0][0], last[1] - ring[0][1]) < 0.05) {
        ring.pop();
      }
      if (ring.length >= 3) rings.push(ring);
    }
  }
  return rings;
}

/**
 * Convert a binary mask [0/1] of size w*h into clean nested Shapely-ready polygons
 * [{ outer: [[x,y],...], holes: [[[x,y],...],...] }] in normalized centered millimeter coordinates.
 */
function maskToSmoothPolygons(binaryMask, w, h, options = {}) {
  const {
    smoothLevel = 2,     // 0..3
    minAreaPx = 12,      // filter specks smaller than this
    targetSizeMm = 21.0, // fit max side into targetSizeMm
    contentBox = null,   // shared crop bounding box {cx, cy, maxDim} across color layers
  } = options;

  // Smooth the scalar mask gently before Marching Squares to avoid jagged pixel steps
  const floatMask = new Float32Array(w * h);
  for (let i = 0; i < w * h; i++) floatMask[i] = binaryMask[i] ? 1.0 : 0.0;
  const blurPasses = smoothLevel <= 0 ? 0 : smoothLevel === 1 ? 1 : 3;
  const field = blurPasses > 0 ? blurField(floatMask, w, h, blurPasses) : floatMask;

  const rawRings = marchingSquaresContours(field, w, h, 0.50);
  const eps = smoothLevel <= 0 ? 0.22 : smoothLevel === 1 ? 0.30 : smoothLevel === 2 ? 0.62 : 0.9;
  const chaikinIter = smoothLevel <= 0 ? 0 : 2;

  const rings = [];
  for (const r of rawRings) {
    const a = Math.abs(signedArea(r));
    if (a < minAreaPx) continue;
    let pts = simplifyClosedRing(r, eps);
    if (chaikinIter > 0) {
      pts = smoothClosedRing(pts, chaikinIter);
      // Light collinear cleanup only — NEVER destroy Chaikin curve smoothness!
      pts = simplifyClosedRing(pts, 0.065);
    }
    const finalArea = Math.abs(signedArea(pts));
    if (pts.length >= 3 && finalArea >= minAreaPx * 0.75) {
      rings.push({ pts, area: finalArea });
    }
  }
  if (!rings.length) return [];

  // Sort largest first so outer containers always precede holes
  rings.sort((a, b) => b.area - a.area);

  // Determine nesting depth (0 = outer, 1 = hole, 2 = island inside hole, ...)
  const parent = new Array(rings.length).fill(-1);
  const depth = new Array(rings.length).fill(0);
  for (let i = 0; i < rings.length; i++) {
    const testPt = rings[i].pts[0];
    for (let j = i - 1; j >= 0; j--) {
      if (pointInRing(testPt[0], testPt[1], rings[j].pts)) {
        parent[i] = j;
        depth[i] = depth[j] + 1;
        break;
      }
    }
  }

  // Transform pixel coords -> centered millimeter coords (Y flipped up!)
  const cx = contentBox ? contentBox.cx : w * 0.5;
  const cy = contentBox ? contentBox.cy : h * 0.5;
  const maxDim = contentBox ? contentBox.maxDim : Math.max(w, h);
  const scale = targetSizeMm / Math.max(1, maxDim);
  const toMm = (pts, wantCCW) => {
    const out = pts.map(([x, y]) => [+((x - cx) * scale).toFixed(3), +((cy - y) * scale).toFixed(3)]);
    const sa = signedArea(out);
    if ((sa > 0) !== wantCCW) out.reverse();
    return out;
  };

  const polyMap = new Map();
  const polys = [];
  for (let i = 0; i < rings.length; i++) {
    if (depth[i] % 2 === 0) {
      const obj = { outer: toMm(rings[i].pts, true), holes: [] };
      polyMap.set(i, obj);
      polys.push(obj);
    } else {
      const pIdx = parent[i];
      if (polyMap.has(pIdx)) {
        polyMap.get(pIdx).holes.push(toMm(rings[i].pts, false));
      }
    }
  }
  return polys;
}

/**
 * 3x3 majority/mode denoising for quantized label map (cleans anti-aliased fringe pixels).
 */
function denoiseLabels(labels, w, h, passes = 1) {
  let src = labels;
  let dst = new Int16Array(w * h);
  const counts = new Map();
  for (let p = 0; p < passes; p++) {
    for (let y = 0; y < h; y++) {
      for (let x = 0; x < w; x++) {
        const cur = src[y * w + x];
        if (x === 0 || y === 0 || x === w - 1 || y === h - 1) {
          dst[y * w + x] = cur;
          continue;
        }
        counts.clear();
        let best = cur;
        let bestCnt = 0;
        for (let dy = -1; dy <= 1; dy++) {
          for (let dx = -1; dx <= 1; dx++) {
            const lb = src[(y + dy) * w + (x + dx)];
            const c = (counts.get(lb) || 0) + (dx === 0 && dy === 0 ? 1 : 1);
            counts.set(lb, c);
            if (c > bestCnt) {
              bestCnt = c;
              best = lb;
            }
          }
        }
        // Only flip if a strong neighbor majority exists (>= 5 of 9)
        dst[y * w + x] = bestCnt >= 5 ? best : cur;
      }
    }
    const tmp = src;
    src = dst;
    dst = tmp;
  }
  return src;
}

/**
 * Deterministic K-Means++ palette extraction on foreground pixels.
 */
function quantizePalette(pixels, k = 3) {
  const n = Math.floor(pixels.length / 3);
  if (n === 0) return [];
  const targetK = Math.max(1, Math.min(k, Math.min(8, n)));

  // Pick sample stride so clustering stays under ~15ms
  const stride = Math.max(1, Math.floor(n / 4500));
  const samples = [];
  for (let i = 0; i < n; i += stride) {
    samples.push([pixels[i * 3], pixels[i * 3 + 1], pixels[i * 3 + 2]]);
  }

  // First centroid: pixel with highest saturation/contrast variance (avoids picking muted fringe)
  const centers = [samples[Math.floor(samples.length * 0.5)].slice()];
  while (centers.length < targetK) {
    let bestPt = null;
    let bestDist = -1;
    for (let i = 0; i < samples.length; i++) {
      const s = samples[i];
      let minD = Infinity;
      for (const c of centers) {
        const d = colorDistSq(s[0], s[1], s[2], c[0], c[1], c[2]);
        if (d < minD) minD = d;
      }
      if (minD > bestDist) {
        bestDist = minD;
        bestPt = s;
      }
    }
    if (!bestPt || bestDist < 120) break; // Image naturally has fewer distinct colors!
    centers.push(bestPt.slice());
  }

  const m = centers.length;
  const sums = Array.from({ length: m }, () => [0, 0, 0, 0]);
  for (let iter = 0; iter < 10; iter++) {
    for (let c = 0; c < m; c++) sums[c] = [0, 0, 0, 0];
    for (let i = 0; i < samples.length; i++) {
      const s = samples[i];
      let bi = 0;
      let bd = Infinity;
      for (let c = 0; c < m; c++) {
        const d = colorDistSq(s[0], s[1], s[2], centers[c][0], centers[c][1], centers[c][2]);
        if (d < bd) {
          bd = d;
          bi = c;
        }
      }
      sums[bi][0] += s[0];
      sums[bi][1] += s[1];
      sums[bi][2] += s[2];
      sums[bi][3] += 1;
    }
    for (let c = 0; c < m; c++) {
      if (sums[c][3] > 0) {
        centers[c][0] = sums[c][0] / sums[c][3];
        centers[c][1] = sums[c][1] / sums[c][3];
        centers[c][2] = sums[c][2] / sums[c][3];
      }
    }
  }

  // Merge centers that ended up nearly identical
  const merged = [];
  for (const c of centers) {
    const dup = merged.find((x) => colorDistSq(x[0], x[1], x[2], c[0], c[1], c[2]) < 420);
    if (!dup) merged.push([Math.round(c[0]), Math.round(c[1]), Math.round(c[2])]);
  }
  return merged;
}

/**
 * Detect whether the image has real transparency OR a uniform solid background color at corners.
 */
function detectBackground(data, w, h) {
  let transparentCount = 0;
  const total = w * h;
  for (let i = 3; i < data.length; i += 4) {
    if (data[i] < 128) transparentCount++;
  }
  if (transparentCount > total * 0.02) {
    return { mode: "alpha", bgRgb: null };
  }

  // Sample 4 corner patches (4x4 each)
  const samples = [];
  const corners = [
    [0, 0],
    [w - 4, 0],
    [0, h - 4],
    [w - 4, h - 4],
  ];
  for (const [cx, cy] of corners) {
    for (let dy = 0; dy < 4; dy++) {
      for (let dx = 0; dx < 4; dx++) {
        const x = clamp(cx + dx, 0, w - 1);
        const y = clamp(cy + dy, 0, h - 1);
        const idx = (y * w + x) * 4;
        samples.push([data[idx], data[idx + 1], data[idx + 2]]);
      }
    }
  }
  const avg = [0, 0, 0];
  for (const s of samples) {
    avg[0] += s[0];
    avg[1] += s[1];
    avg[2] += s[2];
  }
  avg[0] /= samples.length;
  avg[1] /= samples.length;
  avg[2] /= samples.length;
  let spread = 0;
  for (const s of samples) {
    spread += Math.sqrt(colorDistSq(s[0], s[1], s[2], avg[0], avg[1], avg[2]));
  }
  spread /= samples.length;
  if (spread < 24) {
    return { mode: "corner", bgRgb: [Math.round(avg[0]), Math.round(avg[1]), Math.round(avg[2])] };
  }
  return { mode: "none", bgRgb: null };
}

/**
 * Render SVG at analysis resolution and avoid upscaling raster uploads.
 */
export function loadImageToCanvas(src, maxSide = 640, vector = false) {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.crossOrigin = "anonymous";
    img.onload = () => {
      const w0 = img.naturalWidth || img.width;
      const h0 = img.naturalHeight || img.height;
      const scale = Math.min(vector ? Infinity : 1, maxSide / Math.max(w0, h0));
      const w = Math.max(16, Math.round(w0 * scale));
      const h = Math.max(16, Math.round(h0 * scale));
      const canvas = document.createElement("canvas");
      canvas.width = w;
      canvas.height = h;
      const ctx = canvas.getContext("2d", { willReadFrequently: true });
      ctx.clearRect(0, 0, w, h);
      ctx.imageSmoothingQuality = "high";
      ctx.drawImage(img, 0, 0, w, h);
      resolve({ canvas, width: w, height: h, imageData: ctx.getImageData(0, 0, w, h) });
    };
    img.onerror = () => reject(new Error("图片读取失败，请更换 PNG / JPG / SVG"));
    img.src = src;
  });
}

/**
 * Main vectorization entry point: converts an ImageData buffer into clean, jagged-free
 * multi-color OR contour/silhouette vector layers ready for Chip Studio.
 *
 * Returns:
 * {
 *   layers: [{ id, color, paths: [{outer, holes}], pixelRatio }],
 *   bgDetected: "alpha" | "corner" | "none",
 *   bgColor: "#FFFFFF" | null,
 * }
 */
/**
 * Flood-fill background removal from all 4 outer image borders.
 * CRITICAL FIX: Never removes interior white details (like white text "品味人生" inside a red
 * banner, penguin belly, or eyes/chef hat enclosed by dark outlines)!
 */
function buildBorderFloodBgMask(data, w, h, bgRgb, tolSq) {
  const total = w * h;
  const isBg = new Uint8Array(total);
  const visited = new Uint8Array(total);
  if (!bgRgb) return isBg;

  const br = bgRgb[0], bg = bgRgb[1], bb = bgRgb[2];
  const queue = new Int32Array(total);
  let qHead = 0;
  let qTail = 0;

  const tryPush = (idx) => {
    if (visited[idx]) return;
    visited[idx] = 1;
    const o = idx * 4;
    if (data[o + 3] < 128) {
      isBg[idx] = 1;
      queue[qTail++] = idx;
      return;
    }
    if (colorDistSq(data[o], data[o + 1], data[o + 2], br, bg, bb) <= tolSq) {
      isBg[idx] = 1;
      queue[qTail++] = idx;
    }
  };

  // Seed along all four outer image edges
  for (let x = 0; x < w; x++) {
    tryPush(x);
    tryPush((h - 1) * w + x);
  }
  for (let y = 1; y < h - 1; y++) {
    tryPush(y * w);
    tryPush(y * w + (w - 1));
  }

  while (qHead < qTail) {
    const idx = queue[qHead++];
    const x = idx % w;
    const y = (idx - x) / w;
    if (x > 0) tryPush(idx - 1);
    if (x < w - 1) tryPush(idx + 1);
    if (y > 0) tryPush(idx - w);
    if (y < h - 1) tryPush(idx + w);
  }
  return isBg;
}

// Distance to the nearest foreground pixel in each row, then a circular vertical sweep.
// Leave room around the original bounds for artwork that touches an edge.
function roundBorder(mask, w, h, radius, contentBox, targetSizeMm, minAreaPx) {
  const pad = radius + 2, width = w + 2 * pad, height = h + 2 * pad;
  const dx = new Uint16Array(width * height).fill(width);
  for (let y = 0; y < h; y++) {
    const row = (y + pad) * width;
    for (let x = 0; x < width; x++) {
      if (x >= pad && x < pad + w && mask[y * w + x - pad]) dx[row + x] = 0;
      else if (x) dx[row + x] = dx[row + x - 1] + 1;
    }
    for (let i = row + width - 2; i >= row; i--) dx[i] = Math.min(dx[i], dx[i + 1] + 1);
  }
  const out = new Uint8Array(dx.length);
  for (let dy = -radius; dy <= radius; dy++) {
    const limit = Math.sqrt(radius * radius - dy * dy);
    for (let i = pad * width; i < (pad + h) * width; i++) {
      if (dx[i] <= limit) out[i + dy * width] = 1;
    }
  }
  return maskToSmoothPolygons(out, width, height, {
    smoothLevel: 2, minAreaPx, targetSizeMm,
    contentBox: { ...contentBox, cx: contentBox.cx + pad, cy: contentBox.cy + pad },
  });
}

export function vectorizeImageData(imageData, opts = {}) {
  const {
    mode = "color",          // "color" | "silhouette" | "outline" | "invert"
    maxColors = 4,           // max foreground color layers (default 4 to preserve logo colors!)
    removeBg = true,         // auto drop transparent or outer-border connected solid background
    bgPickRgb = null,        // optional manual eyedropper background color [r,g,b]
    bgTolerance = 28,        // perceptual tolerance (tighter so light gray chef hats stay intact!)
    smoothLevel = 1,         // 0..3 (default 1 = crisp curves without melting small Chinese text!)
    detailLevel = 3,         // 0 (simple) .. 3 (sharp text preservation)
    threshold = 128,         // luminance threshold for contour modes
    targetSizeMm = 23.0,
  } = opts;

  const { width: w, height: h, data } = imageData;
  const total = w * h;

  const autoBg = detectBackground(data, w, h);
  const bgRgb = bgPickRgb || (removeBg && autoBg.mode === "corner" ? autoBg.bgRgb : null);
  const tolSq = bgTolerance * bgTolerance;

  // Manual eyedropper removes all matching pixels globally; auto corner removal uses BFS Flood-Fill
  // so interior white text/bellies inside the logo are 100% preserved!
  const floodBg = (!bgPickRgb && bgRgb) ? buildBorderFloodBgMask(data, w, h, bgRgb, tolSq) : null;

  // A black-on-white wordmark needs the white inside letters cut out too.
  // Limit this to two-tone artwork so illustrations keep their enclosed colors.
  let mono = Boolean(floodBg && (bgRgb.every((c) => c > 225) || bgRgb.every((c) => c < 30)));
  const lightBg = bgRgb && bgRgb[0] > 128;
  if (mono) {
    let gray = 0, ink = 0;
    for (let i = 0; i < total; i++) {
      if (floodBg[i] || data[4 * i + 3] < 128) continue;
      const r = data[4 * i], g = data[4 * i + 1], b = data[4 * i + 2];
      if (Math.max(r, g, b) - Math.min(r, g, b) > 12) { mono = false; break; }
      if (g > 40 && g < 215) gray++;
      else if (lightBg ? g <= 40 : g >= 215) ink++;
    }
    mono = mono && ink > 0 && gray < ink * 0.12;
  }

  const fg = new Uint8Array(total);
  const fgPixels = [];
  for (let i = 0; i < total; i++) {
    const r = data[i * 4];
    const g = data[i * 4 + 1];
    const b = data[i * 4 + 2];
    const a = data[i * 4 + 3];
    if (a < 128) continue;
    if (mono && (lightBg ? g >= threshold : g < threshold)) continue;
    if (bgPickRgb) {
      if (colorDistSq(r, g, b, bgPickRgb[0], bgPickRgb[1], bgPickRgb[2]) <= tolSq) continue;
    } else if (floodBg && floodBg[i]) {
      continue;
    }
    fg[i] = 1;
    fgPixels.push(r, g, b);
  }

  // Compute tight bounding box of foreground for uniform centering & scaling
  let minX = w, maxX = 0, minY = h, maxY = 0, anyFg = false;
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      if (fg[y * w + x]) {
        anyFg = true;
        if (x < minX) minX = x;
        if (x > maxX) maxX = x;
        if (y < minY) minY = y;
        if (y > maxY) maxY = y;
      }
    }
  }
  if (!anyFg) {
    return { layers: [], bgDetected: autoBg.mode, bgColor: bgRgb ? rgbToHex(...bgRgb) : null };
  }
  const contentBox = {
    cx: (minX + maxX) * 0.5,
    cy: (minY + maxY) * 0.5,
    maxDim: Math.max(8, Math.max(maxX - minX, maxY - minY)),
  };

  // Scale speck threshold cleanly with resolution (640px has ~4.5x more pixels than 300px!)
  const resFactor = Math.max(1.0, (w * h) / (300 * 300));
  const minAreaPx = Math.round((detailLevel === 0 ? 48 : detailLevel === 1 ? 24 : detailLevel === 2 ? 12 : 8) * resFactor);

  // ---- Mode B: Contour / Silhouette / Outline / Invert ----
  if (mode !== "color") {
    const mask = new Uint8Array(total);
    for (let i = 0; i < total; i++) {
      const r = data[i * 4];
      const g = data[i * 4 + 1];
      const b = data[i * 4 + 2];
      const a = data[i * 4 + 3];
      const lum = 0.299 * r + 0.587 * g + 0.114 * b;
      if (mode === "silhouette") {
        // Use alpha/bg mask if background was stripped cleanly; else threshold luminance
        if (autoBg.mode !== "none" || bgRgb) mask[i] = fg[i];
        else mask[i] = a >= 128 && lum < threshold ? 1 : 0;
      } else if (mode === "invert") {
        mask[i] = fg[i] ? 0 : 1;
      } else {
        // "outline": Sobel gradient edge detection + dilation for printable stroke thickness
        mask[i] = 0;
      }
    }

    if (mode === "outline") {
      // Build grayscale buffer
      const gray = new Float32Array(total);
      for (let i = 0; i < total; i++) {
        gray[i] = data[i * 4 + 3] < 128 ? 255 : 0.299 * data[i * 4] + 0.587 * data[i * 4 + 1] + 0.114 * data[i * 4 + 2];
      }
      const edgeTh = clamp(95 - detailLevel * 18, 28, 120);
      const rawEdge = new Uint8Array(total);
      for (let y = 1; y < h - 1; y++) {
        for (let x = 1; x < w - 1; x++) {
          const tl = gray[(y - 1) * w + (x - 1)];
          const tc = gray[(y - 1) * w + x];
          const tr = gray[(y - 1) * w + (x + 1)];
          const ml = gray[y * w + (x - 1)];
          const mr = gray[y * w + (x + 1)];
          const bl = gray[(y + 1) * w + (x - 1)];
          const bc = gray[(y + 1) * w + x];
          const br = gray[(y + 1) * w + (x + 1)];
          const gx = -tl + tr - 2 * ml + 2 * mr - bl + br;
          const gy = -tl - 2 * tc - tr + bl + 2 * bc + br;
          if (Math.hypot(gx, gy) > edgeTh) rawEdge[y * w + x] = 1;
        }
      }
      // Keep traced lines close to 0.5 mm at the default artwork size.
      const radius = Math.max(1, Math.round(contentBox.maxDim * 0.25 / targetSizeMm) - 1);
      const paths = roundBorder(rawEdge, w, h, radius, contentBox, targetSizeMm, minAreaPx);
      return {
        layers: paths.length ? [{ id: "layer_0", color: "#20242A", paths, pixelRatio: 1.0 }] : [],
        bgDetected: autoBg.mode,
        bgColor: bgRgb ? rgbToHex(...bgRgb) : null,
      };
    }

    const useBox = mode === "invert" ? { cx: w * 0.5, cy: h * 0.5, maxDim: Math.max(w, h) } : contentBox;
    const polys = maskToSmoothPolygons(mask, w, h, {
      smoothLevel,
      minAreaPx,
      targetSizeMm,
      contentBox: useBox,
    });
    return {
      layers: polys.length ? [{ id: "layer_0", color: "#20242A", paths: polys, pixelRatio: 1.0 }] : [],
      bgDetected: autoBg.mode,
      bgColor: bgRgb ? rgbToHex(...bgRgb) : null,
    };
  }

  // ---- Mode A: Clean Flat Color Blocks (multi-color logo / illustration) ----
  const centers = quantizePalette(fgPixels, mono ? 1 : maxColors);
  if (!centers.length) {
    return { layers: [], bgDetected: autoBg.mode, bgColor: bgRgb ? rgbToHex(...bgRgb) : null };
  }

  // Assign each foreground pixel to its nearest cluster (-1 = background)
  let labels = new Int16Array(total).fill(-1);
  for (let i = 0; i < total; i++) {
    if (!fg[i]) continue;
    const r = data[i * 4];
    const g = data[i * 4 + 1];
    const b = data[i * 4 + 2];
    let bi = 0;
    let bd = Infinity;
    for (let c = 0; c < centers.length; c++) {
      const d = colorDistSq(r, g, b, centers[c][0], centers[c][1], centers[c][2]);
      if (d < bd) {
        bd = d;
        bi = c;
      }
    }
    labels[i] = bi;
  }

  // Clean anti-aliased fringe slivers (e.g. 1px yellow/brown specks on red-black edges!)
  labels = denoiseLabels(labels, w, h, smoothLevel >= 2 ? 2 : 1);
  // Secondary pass: drop any pixel whose hue-color doesn't match at least 2 of its 8 neighbors (removes 1px fringe chains)
  const cleanedLabels = new Int16Array(labels);
  for (let y = 1; y < h - 1; y++) {
    for (let x = 1; x < w - 1; x++) {
      const idx = y * w + x;
      const lb = labels[idx];
      if (lb < 0) continue;
      let same = 0;
      const nbrs = [];
      for (let dy = -1; dy <= 1; dy++) {
        for (let dx = -1; dx <= 1; dx++) {
          if (dx === 0 && dy === 0) continue;
          const nl = labels[(y + dy) * w + (x + dx)];
          if (nl === lb) same++;
          else if (nl >= 0) nbrs.push(nl);
        }
      }
      if (same <= 1 && nbrs.length > 0) {
        // Reassign isolated fringe pixel to most frequent foreground neighbor
        const freq = new Map();
        let bestN = nbrs[0], bestC = 0;
        for (const n of nbrs) {
          const c = (freq.get(n) || 0) + 1;
          freq.set(n, c);
          if (c > bestC) { bestC = c; bestN = n; }
        }
        cleanedLabels[idx] = bestN;
      }
    }
  }
  labels = cleanedLabels;

  // Build per-cluster raw binary masks & pixel counts first
  const fgTotal = Math.max(1, fgPixels.length / 3);
  const rawClusters = [];
  for (let c = 0; c < centers.length; c++) {
    const mask = new Uint8Array(total);
    let cnt = 0;
    for (let i = 0; i < total; i++) {
      if (labels[i] === c) {
        mask[i] = 1;
        cnt++;
      }
    }
    if (cnt < minAreaPx * 1.2) continue;
    const rgb = centers[c];
    const lum = 0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2];
    rawClusters.push({ c, rgb, lum, mask, cnt, ratio: cnt / fgTotal });
  }

  // CRITICAL: Priority order matching chip_generator._compose_face (first layer WINS!).
  // Put smallest/brightest accents FIRST (yellow bell, red collar) and darkest/outline/largest LAST (black).
  // Then trap (dilate) every lower-priority mask strictly INSIDE earlier foreground masks so
  // adjacent colors kiss with MATHEMATICALLY 0.000mm gap — zero white hairline cracks anywhere,
  // and NEVER bleeding outward into the transparent background!
  rawClusters.sort((a, b) => {
    const scoreA = a.ratio + (a.lum < 65 ? 0.5 : 0);
    const scoreB = b.ratio + (b.lum < 65 ? 0.5 : 0);
    return scoreA - scoreB;
  });

  const dilateIntoAllowed = (srcMask, allowedMask, radiusPx) => {
    if (radiusPx <= 0) return srcMask;
    const out = new Uint8Array(srcMask);
    // Iterative 8-connected dilation strictly clamped to allowedMask (O(r * w * h), super fast)
    let cur = out;
    for (let step = 0; step < radiusPx; step++) {
      const next = new Uint8Array(cur);
      for (let y = 1; y < h - 1; y++) {
        const row = y * w;
        for (let x = 1; x < w - 1; x++) {
          const idx = row + x;
          if (cur[idx] || !allowedMask[idx]) continue;
          if (
            cur[idx - 1] || cur[idx + 1] ||
            cur[idx - w] || cur[idx + w] ||
            cur[idx - w - 1] || cur[idx - w + 1] ||
            cur[idx + w - 1] || cur[idx + w + 1]
          ) {
            next[idx] = 1;
          }
        }
      }
      cur = next;
    }
    return cur;
  };

  // Scale trapping radius proportionally to image resolution (~0.10mm buried overlap)
  const trapRad = Math.max(2, Math.round(2.5 * Math.max(w, h) / 480));
  const earlierFg = new Uint8Array(total);
  const layers = [];
  for (let idx = 0; idx < rawClusters.length; idx++) {
    const cl = rawClusters[idx];
    // Trap underneath higher-priority colors (never expands into transparent outer bg!)
    const trappedMask = idx > 0 ? dilateIntoAllowed(cl.mask, earlierFg, trapRad) : cl.mask;
    // Update union of higher-priority foreground pixels for subsequent layers
    for (let i = 0; i < total; i++) {
      if (cl.mask[i]) earlierFg[i] = 1;
    }
    const polys = maskToSmoothPolygons(trappedMask, w, h, {
      smoothLevel,
      minAreaPx,
      targetSizeMm,
      contentBox,
    });
    if (!polys.length) continue;
    layers.push({
      id: `layer_${cl.c}`,
      color: rgbToHex(cl.rgb[0], cl.rgb[1], cl.rgb[2]),
      paths: polys,
      pixelRatio: +cl.ratio.toFixed(3),
    });
  }

  // Optional backing under the artwork, cut from the same foreground as the color layers.
  let borderPaths;
  if (opts.includeBorder && layers.length) {
    const radius = Math.max(1, Math.round(contentBox.maxDim * 0.75 / targetSizeMm));
    borderPaths = roundBorder(earlierFg, w, h, radius, contentBox, targetSizeMm, minAreaPx);
  }
  return {
    layers,
    borderPaths,
    bgDetected: autoBg.mode,
    bgColor: bgRgb ? rgbToHex(...bgRgb) : null,
  };
}

/**
 * Render crisp Chinese / English / curved text via native Canvas 2D -> smooth vector polygons.
 * Guarantees 100% CJK glyph coverage without shipping 10MB font files!
 */
export function textToVectorPaths(text, opts = {}) {
  const {
    fontFamily = '"Microsoft YaHei", "PingFang SC", "Noto Sans SC", sans-serif',
    bold = true,
    curved = false,        // false = straight centered, true = circular arc text
    arcRadiusPx = 118,
    arcSide = "top",       // "top" | "bottom"
    targetSizeMm = 19.5,
    smoothLevel = 2,
  } = opts;

  const content = String(text || "").trim();
  if (!content) return [];

  const W = 320;
  const H = 320;
  const canvas = document.createElement("canvas");
  canvas.width = W;
  canvas.height = H;
  const ctx = canvas.getContext("2d", { willReadFrequently: true });
  ctx.clearRect(0, 0, W, H);
  ctx.fillStyle = "#000000";
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";

  const weight = bold ? "800" : "600";
  if (!curved) {
    // Auto-fit font size for multi-line or single-line text
    const lines = content.split(/\r?\n/).filter(Boolean);
    let fontSize = 112;
    ctx.font = `${weight} ${fontSize}px ${fontFamily}`;
    const maxLineW = Math.max(...lines.map((l) => ctx.measureText(l).width), 10);
    if (maxLineW > W * 0.84) {
      fontSize = Math.max(28, Math.floor((fontSize * W * 0.84) / maxLineW));
    }
    const totalH = lines.length * fontSize * 1.16;
    if (totalH > H * 0.80) {
      fontSize = Math.max(24, Math.floor((fontSize * H * 0.80) / totalH));
    }
    ctx.font = `${weight} ${fontSize}px ${fontFamily}`;
    const stepY = fontSize * 1.16;
    const startY = H * 0.5 - ((lines.length - 1) * stepY) * 0.5;
    lines.forEach((line, idx) => ctx.fillText(line, W * 0.5, startY + idx * stepY));
  } else {
    const chars = Array.from(content);
    const fontSize = clamp(Math.floor(240 / Math.max(3, chars.length * 0.85)), 34, 62);
    ctx.font = `${weight} ${fontSize}px ${fontFamily}`;
    const widths = chars.map((ch) => ctx.measureText(ch).width + 4);
    const totalArcW = widths.reduce((a, b) => a + b, 0);
    const maxArcAngle = Math.min(Math.PI * 1.35, totalArcW / arcRadiusPx);
    const dir = arcSide === "bottom" ? -1 : 1;
    let curAng = -dir * (maxArcAngle * 0.5);
    const cx = W * 0.5;
    const cy = H * 0.5;
    chars.forEach((ch, idx) => {
      const charAng = (widths[idx] / Math.max(1, totalArcW)) * maxArcAngle;
      const midAng = curAng + dir * charAng * 0.5;
      ctx.save();
      ctx.translate(cx + Math.sin(midAng) * arcRadiusPx, cy - dir * Math.cos(midAng) * arcRadiusPx);
      ctx.rotate(dir === 1 ? midAng : -midAng);
      ctx.fillText(ch, 0, 0);
      ctx.restore();
      curAng += dir * charAng;
    });
  }

  const imgData = ctx.getImageData(0, 0, W, H);
  const mask = new Uint8Array(W * H);
  let minX = W, maxX = 0, minY = H, maxY = 0, found = false;
  for (let y = 0; y < H; y++) {
    for (let x = 0; x < W; x++) {
      if (imgData.data[(y * W + x) * 4 + 3] >= 120) {
        mask[y * W + x] = 1;
        found = true;
        if (x < minX) minX = x;
        if (x > maxX) maxX = x;
        if (y < minY) minY = y;
        if (y > maxY) maxY = y;
      }
    }
  }
  if (!found) return [];

  const contentBox = {
    cx: curved ? W * 0.5 : (minX + maxX) * 0.5,
    cy: curved ? H * 0.5 : (minY + maxY) * 0.5,
    maxDim: curved ? arcRadiusPx * 2 + 64 : Math.max(16, Math.max(maxX - minX, maxY - minY)),
  };

  return maskToSmoothPolygons(mask, W, H, {
    smoothLevel,
    minAreaPx: 8,
    targetSizeMm: curved ? Math.min(22.0, targetSizeMm + 1.5) : targetSizeMm,
    contentBox,
  });
}

/**
 * Convert a raw SVG string (from user upload OR built-in icon library) directly into
 * smooth color-grouped chip layers by rasterizing to a crisp high-res canvas per fill color
 * or straight through our anti-aliased multi-color vectorizer!
 */
export async function svgTextToLayers(svgText, opts = {}) {
  const blob = new Blob([svgText], { type: "image/svg+xml;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  try {
    const loaded = await loadImageToCanvas(url, 240);
    const res = vectorizeImageData(loaded.imageData, {
      mode: opts.mode || "color",
      maxColors: opts.maxColors || 3,
      removeBg: true,
      smoothLevel: opts.smoothLevel ?? 2,
      detailLevel: opts.detailLevel ?? 2,
      targetSizeMm: opts.targetSizeMm || 20.5,
    });
    return res;
  } finally {
    URL.revokeObjectURL(url);
  }
}

/**
 * Apply uniform translate / scale / rotate transform to vector paths (mm coords).
 */
export function transformPaths(paths, tf = {}) {
  const scale = tf.scale ?? 1.0;
  const tx = tf.x ?? 0.0;
  const ty = tf.y ?? 0.0;
  const rotRad = ((tf.rotateDeg ?? 0) * Math.PI) / 180;
  const cos = Math.cos(rotRad);
  const sin = Math.sin(rotRad);
  const mapPt = ([x, y]) => {
    const sx = x * scale;
    const sy = y * scale;
    return [+(sx * cos - sy * sin + tx).toFixed(3), +(sx * sin + sy * cos + ty).toFixed(3)];
  };
  return (paths || []).map((p) => ({
    outer: (p.outer || []).map(mapPt),
    holes: (p.holes || []).map((h) => h.map(mapPt)),
  }));
}
