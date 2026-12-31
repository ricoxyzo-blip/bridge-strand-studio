/**
 * Instant 60fps Browser TrueType / OpenType Vector Text Outliner powered by bundled opentype.js.
 * Eliminates ~30MB matplotlib lazy-loading in Pyodide WASM while matching core/chip_text.py
 * exact CAD coordinates (Y+ up, mm, {outer, holes}) for straight / top_arc / bot_arc / ring modes.
 */

const FONT_FILES = {
  harmony: { file: "HarmonyOS_Sans_SC_Bold.ttf", fallback: "Alibaba-PuHuiTi-Regular.otf" },
  puhuiti: { file: "Alibaba-PuHuiTi-Regular.otf", fallback: "HarmonyOS_Sans_SC_Bold.ttf" },
  narrow: { file: "LiberationSansNarrow-Bold.ttf", fallback: "HarmonyOS_Sans_SC_Bold.ttf" },
  serif: { file: "LiberationSerif-Bold.ttf", fallback: "HarmonyOS_Sans_SC_Bold.ttf" },
  sans: { file: "LiberationSans-Bold.ttf", fallback: "HarmonyOS_Sans_SC_Bold.ttf" },
  mono: { file: "DejaVuSansMono-Bold.ttf", fallback: "HarmonyOS_Sans_SC_Bold.ttf" },
};

const FONT_ALIASES = {
  yahei: "harmony",
  simhei: "harmony",
  impact: "narrow",
  georgia: "serif",
  tahoma: "sans",
  consolas: "mono",
};

const fontCache = new Map();

function hasCjk(text) {
  for (let i = 0; i < text.length; i++) {
    const code = text.charCodeAt(i);
    if ((code >= 0x4e00 && code <= 0x9fff) || (code >= 0x3000 && code <= 0x303f) || (code >= 0xff00 && code <= 0xffef)) {
      return true;
    }
  }
  return false;
}

async function loadFontFile(fileName) {
  if (!window.opentype) return null;
  if (fontCache.has(fileName)) return fontCache.get(fileName);
  const p = (async () => {
    const resp = await fetch(`./fonts/${fileName}`);
    if (!resp.ok) throw new Error(`Font fetch failed: ${fileName}`);
    const buf = await resp.arrayBuffer();
    return window.opentype.parse(buf);
  })().catch(() => {
    fontCache.delete(fileName);
    return null;
  });
  fontCache.set(fileName, p);
  return p;
}

async function resolveFont(fontId, text) {
  const aliased = FONT_ALIASES[fontId] || fontId;
  const fid = hasCjk(text) && ["narrow", "serif", "sans", "mono"].includes(aliased) ? "harmony" : aliased;
  const spec = FONT_FILES[fid] || FONT_FILES.harmony;
  const f = await loadFontFile(spec.file);
  if (f) return f;
  return loadFontFile(spec.fallback);
}

function signedArea(ring) {
  let a = 0;
  const n = ring.length;
  for (let i = 0; i < n; i++) {
    const p = ring[i], q = ring[(i + 1) % n];
    a += p[0] * q[1] - q[0] * p[1];
  }
  return a * 0.5;
}

function pointInRing(pt, ring) {
  const [x, y] = pt;
  let inside = false;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const xi = ring[i][0], yi = ring[i][1];
    const xj = ring[j][0], yj = ring[j][1];
    if (((yi > y) !== (yj > y)) && (x < ((xj - xi) * (y - yi)) / (yj - yi + 1e-12) + xi)) {
      inside = !inside;
    }
  }
  return inside;
}

function cleanRing(pts) {
  const out = [];
  for (const pt of pts) {
    const prev = out[out.length - 1];
    if (!prev || Math.hypot(pt[0] - prev[0], pt[1] - prev[1]) > 1e-3) out.push(pt);
  }
  if (out.length > 2 && Math.hypot(out[0][0] - out[out.length - 1][0], out[0][1] - out[out.length - 1][1]) <= 1e-3) {
    out.pop();
  }
  return out;
}

function flattenOpentypePath(otPath, curveSteps = 8) {
  const rings = [];
  let cur = [];
  for (const cmd of otPath.commands || []) {
    if (cmd.type === "M") {
      if (cur.length >= 3) rings.push(cur);
      cur = [[cmd.x, -cmd.y]];
    } else if (cmd.type === "L") {
      cur.push([cmd.x, -cmd.y]);
    } else if (cmd.type === "Q") {
      const p0 = cur[cur.length - 1] || [cmd.x, -cmd.y];
      const p1 = [cmd.x1, -cmd.y1], p2 = [cmd.x, -cmd.y];
      for (let s = 1; s <= curveSteps; s++) {
        const t = s / curveSteps, u = 1 - t;
        cur.push([u * u * p0[0] + 2 * u * t * p1[0] + t * t * p2[0], u * u * p0[1] + 2 * u * t * p1[1] + t * t * p2[1]]);
      }
    } else if (cmd.type === "C") {
      const p0 = cur[cur.length - 1] || [cmd.x, -cmd.y];
      const p1 = [cmd.x1, -cmd.y1], p2 = [cmd.x2, -cmd.y2], p3 = [cmd.x, -cmd.y];
      for (let s = 1; s <= curveSteps; s++) {
        const t = s / curveSteps, u = 1 - t;
        cur.push([
          u * u * u * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t * t * t * p3[0],
          u * u * u * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t * t * t * p3[1],
        ]);
      }
    } else if (cmd.type === "Z") {
      if (cur.length >= 3) rings.push(cur);
      cur = [];
    }
  }
  if (cur.length >= 3) rings.push(cur);

  // Pair exteriors and counter holes cleanly via point-in-polygon nesting parity
  const cleaned = rings
    .map(cleanRing)
    .filter((r) => r.length >= 3)
    .map((r) => ({ ring: r, area: signedArea(r), absArea: Math.abs(signedArea(r)) }))
    .filter((x) => x.absArea > 0.25)
    .sort((a, b) => b.absArea - a.absArea);

  const parents = cleaned.map(() => -1);
  for (let i = 0; i < cleaned.length; i++) {
    const sample = cleaned[i].ring[0];
    for (let j = i - 1; j >= 0; j--) {
      if (pointInRing(sample, cleaned[j].ring)) {
        parents[i] = j;
        break;
      }
    }
  }
  const depthOf = (idx) => {
    let d = 0, curIdx = parents[idx];
    while (curIdx >= 0) { d++; curIdx = parents[curIdx]; }
    return d;
  };

  const polys = new Map();
  for (let i = 0; i < cleaned.length; i++) {
    const d = depthOf(i);
    if (d % 2 === 0) {
      const r = cleaned[i].area < 0 ? [...cleaned[i].ring].reverse() : cleaned[i].ring;
      polys.set(i, { outer: r, holes: [] });
    } else {
      const pIdx = parents[i];
      if (polys.has(pIdx)) {
        const h = cleaned[i].area > 0 ? [...cleaned[i].ring].reverse() : cleaned[i].ring;
        polys.get(pIdx).holes.push(h);
      }
    }
  }
  return Array.from(polys.values());
}

function pathsBounds(paths) {
  let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
  for (const p of paths) {
    for (const [x, y] of p.outer) {
      if (x < minX) minX = x; if (x > maxX) maxX = x;
      if (y < minY) minY = y; if (y > maxY) maxY = y;
    }
  }
  if (!Number.isFinite(minX)) return null;
  return { minX, minY, maxX, maxY, w: maxX - minX, h: maxY - minY, cx: (minX + maxX) * 0.5, cy: (minY + maxY) * 0.5 };
}

function mapPaths(paths, fn) {
  return paths.map((p) => ({
    ...(p.track != null ? {track:p.track} : {}),
    outer: p.outer.map(fn),
    holes: (p.holes || []).map((h) => h.map(fn)),
  }));
}

function roundPaths(paths) {
  return mapPaths(paths, ([x, y]) => [+x.toFixed(3), +y.toFixed(3)]);
}

function glyphPolys(font, fallbackFont, ch, size = 100) {
  let useFont = font;
  const g = font.charToGlyph(ch);
  if ((!g || g.index === 0) && fallbackFont) {
    const fg = fallbackFont.charToGlyph(ch);
    if (fg && fg.index !== 0) useFont = fallbackFont;
  }
  const otPath = useFont.getPath(ch, 0, 0, size);
  const polys = flattenOpentypePath(otPath, 8);
  return polys.length ? polys : null;
}

export async function outlineTextOpentype(text, fontId = "harmony", mode = "straight", targetWidthMm = 18.0, targetHeightMm = 0.0, letterSpacing = 0.0) {
  const content = String(text || "").trim();
  if (!content || !window.opentype) return null;
  const font = await resolveFont(fontId, content);
  if (!font) return null;
  const fallbackFont = await loadFontFile("HarmonyOS_Sans_SC_Bold.ttf");
  const baseSize = 100.0;
  const cjk = /\p{Script=Han}/u.test(content);

  if (mode === "ring") {
    const chars = [...content.replace(/\n/g, " ").trim(), " ", "·", " "];
    const charGeoms = [];
    for (const ch of chars) {
      if (ch === " ") { charGeoms.push([null, 42.0]); continue; }
      const g = glyphPolys(font, fallbackFont, ch, baseSize);
      if (!g) continue;
      const bb = pathsBounds(g);
      charGeoms.push([g, Math.max(26.0, bb.w) + 20.0 + letterSpacing * 10.0, bb]);
    }
    if (!charGeoms.length) return [];
    const totalW = charGeoms.reduce((s, x) => s + x[1], 0);
    const chipArcR = Math.min(11.6, Math.max(8.5, targetWidthMm * 0.62));
    const s = Math.min(3.1 / baseSize, (2 * Math.PI * chipArcR * 0.90) / Math.max(1.0, totalW));
    const arcR = chipArcR / s;
    const placed = [];
    let curAng = 0;
    for (const [g, cw, bb] of charGeoms) {
      const da = (cw / Math.max(1.0, totalW)) * (2 * Math.PI);
      const midAng = curAng + da * 0.5;
      if (g && bb) {
        const c = Math.cos(-midAng), sn = Math.sin(-midAng);
        const px = Math.sin(midAng) * arcR, py = Math.cos(midAng) * arcR;
        placed.push(...mapPaths(g, ([x, y]) => {
          const dx = x - bb.cx, dy = y - bb.cy;
          return [(dx * c - dy * sn + px) * s, (dx * sn + dy * c + py) * s];
        }));
      }
      curAng += da;
    }
    return roundPaths(placed);
  }

  if (mode === "top_arc" || mode === "bot_arc") {
    const chars = [...content.replace(/\n/g, " ")];
    const charGeoms = [];
    for (const ch of chars) {
      if (ch === " ") { charGeoms.push([null, 32.0]); continue; }
      const g = glyphPolys(font, fallbackFont, ch, baseSize);
      if (!g) continue;
      const bb = pathsBounds(g);
      charGeoms.push([g, Math.max(24.0, bb.w) + 18.0 + letterSpacing * 10.0, bb]);
    }
    if (!charGeoms.length) return [];
    const totalW = charGeoms.reduce((s, x) => s + x[1], 0);
    const chipArcR = Math.min(11.4, Math.max(8.2, targetWidthMm * 0.60));
    const glyphHeight = Math.max(...charGeoms.map(([, , bb]) => bb?.h || 0));
    let s = targetHeightMm > 0 && glyphHeight > 0 ? targetHeightMm / glyphHeight : 3.5 / baseSize;
    let arcR = chipArcR / s;
    const naturalAngle = totalW / arcR;
    const maxAngle = Math.min(((targetHeightMm > 0 ? 116 : 150) * Math.PI) / 180, naturalAngle);
    if (naturalAngle > maxAngle) {
      s *= maxAngle / naturalAngle;
      arcR = chipArcR / s;
    }
    const placed = [];
    let curAng = -maxAngle * 0.5;
    for (const [g, cw, bb] of charGeoms) {
      const da = (cw / Math.max(1.0, totalW)) * maxAngle;
      const midAng = curAng + da * 0.5;
      if (g && bb) {
        const isTop = mode === "top_arc";
        if (cjk) for (const p of g) p.track = (isTop ? -1 : 1) * midAng / maxAngle;
        const rot = isTop ? -midAng : midAng;
        const c = Math.cos(rot), sn = Math.sin(rot);
        const px = Math.sin(midAng) * arcR;
        const py = isTop ? Math.cos(midAng) * arcR : -Math.cos(midAng) * arcR;
        placed.push(...mapPaths(g, ([x, y]) => {
          const dx = x - bb.cx, dy = y - bb.cy;
          return [(dx * c - dy * sn + px) * s, (dx * sn + dy * c + py) * s];
        }));
      }
      curAng += da;
    }
    return roundPaths(placed);
  }

  // Straight single or multi-line text
  const lines = content.split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
  if (!lines.length) return [];
  const lineGeoms = [];
  for (const ln of lines) {
    const glyphs = [];
    let cursorX = 0;
    const chars = [...ln];
    for (const [i, ch] of chars.entries()) {
      if (ch === " ") { cursorX += 34.0; continue; }
      const g = glyphPolys(font, fallbackFont, ch, baseSize);
      if (!g) continue;
      const bb = pathsBounds(g);
      if (cjk && chars.length > 1) for (const p of g) p.track = i / (chars.length - 1) - .5;
      glyphs.push(...mapPaths(g, ([x, y]) => [x + cursorX - bb.minX, y]));
      cursorX += bb.w + 8.5 + letterSpacing * 10.0;
    }
    if (!glyphs.length) continue;
    const lbb = pathsBounds(glyphs);
    lineGeoms.push(mapPaths(glyphs, ([x, y]) => [x - lbb.cx, y]));
  }
  if (!lineGeoms.length) return [];
  const stepY = baseSize * 1.18;
  const stacked = [];
  for (let i = 0; i < lineGeoms.length; i++) {
    const yOff = ((lineGeoms.length - 1) * 0.5 - i) * stepY;
    stacked.push(...mapPaths(lineGeoms[i], ([x, y]) => [x, y + yOff]));
  }
  const bb = pathsBounds(stacked);
  if (!bb || bb.w < 0.1 || bb.h < 0.1) return [];
  const maxH = targetHeightMm > 0.5 ? targetHeightMm : targetWidthMm * 0.72;
  const s = Math.min(targetWidthMm / bb.w, maxH / bb.h);
  return roundPaths(mapPaths(stacked, ([x, y]) => [(x - bb.cx) * s, (y - bb.cy) * s]));
}
