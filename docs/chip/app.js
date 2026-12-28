/**
 * Chip Studio V4 — Tabletop Felt & Brass 4-Step Multi-Color Chip Generator
 * Clean modular architecture using bundled free fonts, Elegoo PLA swatches,
 * real rendered thumbnails, unified color slots, live 3D PiP with cutaway,
 * 50-step Undo/Redo, drag-anywhere .3MF/image import, and 1080x1080 showcase PNG.
 */
import { createStudioViewer } from "./webgl_viewer_core.js?v=20";
import { BUILTIN_ICONS } from "./icons_library.js?v=2";
import { EXTRA_ICONS } from "./icons_extra.js?v=21";
import { qrToVectorPaths } from "./qr_gen.js?v=2";
import { renderShowcaseCardPng } from "./showcase_export.js?v=15";
import {
  initBackend,
  getBackendMode,
  apiPresets,
  apiPostJson,
  apiPostBinary,
  apiDownload,
} from "./backend_client.js?v=5";
import {
  loadImageToCanvas,
  vectorizeImageData,
  textToVectorPaths,
  transformPaths,
  hexToRgb,
  rgbToHex,
} from "./vectorizer.js";

const ALL_ICONS = [...BUILTIN_ICONS, ...EXTRA_ICONS];
const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => Array.from(document.querySelectorAll(sel));
const AUTOSAVE_KEY = "chip_studio_v4_state";

let _uid = 1;
const uid = (p = "it") => `${p}_${Date.now().toString(36)}_${(_uid++).toString(36)}`;

/* ---- 9 Authentic Chip Templates (rendered as real thumbnails!) ---- */
const TEMPLATE_DEFS = [
  { id: "classic_seg", name: "经典 6 段", rim: "segments", rimCount: 6, ring: "dashes", hole: "none", paletteId: "obsidian_gold", icon: "compass", text: "MAKER", thumbTxt: "M", backQr: false },
  {
    id: "round_keyring",
    name: "圆角钥匙扣",
    rim: "five_band",
    rimCount: 5,
    rimWidth: 5.5,
    ring: "accent_bars",
    hole: "inner_hole",
    holeD: 3.2,
    edgeProfile: "round",
    chamfer: 0.6,
    groove: 0.5,
    inlayDepth: 1.2,
    paletteId: "maker_orange",
    slots: { base: 0, core: 2, rim_a: 2, rim_b: 0, inner_ring: 1 },
    icon: "infinity",
    text: "",
    backText: "MAKER",
    thumbTxt: "J",
    backQr: false,
  },
  { id: "maker_dot", name: "半圆波点", rim: "semicircle", rimCount: 12, ring: "none", hole: "outer_lug", paletteId: "maker_orange", icon: "infinity", text: "2026", thumbTxt: "26", backQr: false },
  { id: "gear_emblem", name: "细齿齿轮", rim: "gear", rimCount: 16, ring: "dots", hole: "none", paletteId: "felt_gold", icon: "crown", text: "CLUB", thumbTxt: "C", backQr: false },
  { id: "double_stripe", name: "双条纹", rim: "double_ring", rimCount: 8, ring: "solid", hole: "none", paletteId: "royal_white", icon: "star5", text: "LUCKY", thumbTxt: "L", backQr: false },
  { id: "qr_card", name: "名片码", rim: "segments", rimCount: 6, ring: "dashes", hole: "none", paletteId: "obsidian_gold", icon: "compass", text: "ELEGOO", thumbTxt: "QR", backQr: true },
  { id: "keychain", name: "紫色钥匙扣", rim: "segments", rimCount: 6, ring: "dashes", hole: "inner_hole", paletteId: "jupiter_white_purple", icon: "lotus", text: "", thumbTxt: "K", backQr: true },
  { id: "score_set", name: "计分套装", rim: "segments", rimCount: 6, ring: "dashes", hole: "none", paletteId: "tabletop_red", icon: null, text: "100", thumbTxt: "100", isSet: true, backQr: false },
  { id: "minimal", name: "简约光边", rim: "smooth", rimCount: 6, ring: "solid", hole: "none", paletteId: "silver_slate", icon: "shield", text: "", thumbTxt: "S", backQr: false },
];

const state = {
  step: 1,
  activeFace: "front",
  activeSrcTab: "icon",
  activeTemplate: "classic_seg",
  presets: null,
  spec: null,
  stats: null,
  printability: null,
  faces: { front: { items: [], selectedId: null }, back: { items: [], selectedId: null } },
  hoverItemId: null,
  iconStackMode: false,
  showCoinRef: false,
  expanded3D: false,
  showBedIn3D: false,
  textFontId: "harmony",
  txtMode: "straight",
  qrStyle: "square",
  vecImage: { imageData: null, width: 0, height: 0, mode: "color", maxColors: 4, removeBg: true, bgPickRgb: null, eyedropper: false, extractedColors: [] },
  plateQueue: [],
  viewer3d: null,
  last3dMeshes: null,
  genSeq: 0,
  regenTimer: null,
  drag2d: null,
  snapLines: { x: false, y: false },
  history: [],
  histIdx: -1,
  editingSlotIdx: -1,
};

let toastTimer = null;
function toast(msg, ms = 2400) {
  const el = $("#toastBox");
  el.textContent = msg;
  el.classList.remove("hidden");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.add("hidden"), ms);
}

/* ---- Color Helpers ---- */
function relLum(hex) {
  const [r, g, b] = hexToRgb(hex || "#1F2227").map((v) => {
    const c = v / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}
function wcagContrast(a, b) {
  const la = relLum(a), lb = relLum(b);
  return (Math.max(la, lb) + 0.05) / (Math.min(la, lb) + 0.05);
}
function hexToRgb01(hex) {
  const [r, g, b] = hexToRgb(hex);
  return [r / 255, g / 255, b / 255];
}
function nearestSlot(hexCol, pal) {
  const [r, g, b] = hexToRgb(hexCol);
  let bi = 0, bd = Infinity;
  pal.forEach((p, i) => {
    const [pr, pg, pb] = hexToRgb(p);
    const d = 0.299 * (r - pr) ** 2 + 0.587 * (g - pg) ** 2 + 0.114 * (b - pb) ** 2;
    if (d < bd) { bd = d; bi = i; }
  });
  return bi;
}
function highContrastSlot(baseSlot, pal) {
  const bLum = relLum(pal[baseSlot] || "#1F2227");
  let best = baseSlot === 0 ? Math.min(1, pal.length - 1) : 0, bestDiff = -1;
  pal.forEach((c, i) => {
    if (i === baseSlot) return;
    const d = Math.abs(relLum(c) - bLum);
    if (d > bestDiff) { bestDiff = d; best = i; }
  });
  return best;
}
function swatchName(hex) {
  const list = state.presets?.elegoo_swatches || [];
  const norm = (hex || "").toUpperCase();
  const exact = list.find((s) => s.hex.toUpperCase() === norm);
  if (exact) return exact.name;
  let best = null, bd = Infinity;
  const [r, g, b] = hexToRgb(norm);
  list.forEach((s) => {
    const [sr, sg, sb] = hexToRgb(s.hex);
    const d = Math.hypot(r - sr, g - sg, b - sb);
    if (d < bd) { bd = d; best = s; }
  });
  return bd < 72 && best ? best.name : norm;
}

function snapToRealFilament(hex) {
  const list = state.presets?.elegoo_swatches || [];
  const [r, g, b] = hexToRgb(hex || "#1F2227");
  let best = null, bd = Infinity;
  list.forEach((s) => {
    const [sr, sg, sb] = hexToRgb(s.hex);
    const d = Math.hypot(r - sr, g - sg, b - sb);
    if (d < bd) { bd = d; best = s; }
  });
  return bd < 58 && best ? best.hex : hex;
}

/* ---- Global 50-Step Undo / Redo + Autosave ---- */
function snapshot() {
  return JSON.stringify({ spec: state.spec, faces: state.faces, activeTemplate: state.activeTemplate });
}
function pushHistory() {
  if (!state.spec) return;
  const snap = snapshot();
  if (state.history[state.histIdx] === snap) return;
  state.history = state.history.slice(0, state.histIdx + 1);
  state.history.push(snap);
  if (state.history.length > 50) state.history.shift();
  state.histIdx = state.history.length - 1;
  syncUndoBtns();
  try { localStorage.setItem(AUTOSAVE_KEY, snap); } catch {}
}
function restoreSnapshot(snap) {
  try {
    const obj = JSON.parse(snap);
    state.spec = { ...state.presets.default_spec, ...obj.spec };
    state.faces = obj.faces || { front: { items: [], selectedId: null }, back: { items: [], selectedId: null } };
    state.activeTemplate = obj.activeTemplate || "classic_seg";
    syncAllUI();
    scheduleRegenerate(40);
  } catch {}
}
function doUndo() {
  if (state.histIdx <= 0) return;
  state.histIdx--;
  restoreSnapshot(state.history[state.histIdx]);
  syncUndoBtns();
  toast("已撤销");
}
function doRedo() {
  if (state.histIdx >= state.history.length - 1) return;
  state.histIdx++;
  restoreSnapshot(state.history[state.histIdx]);
  syncUndoBtns();
  toast("已重做");
}
function syncUndoBtns() {
  $("#btnUndo").disabled = state.histIdx <= 0;
  $("#btnRedo").disabled = state.histIdx >= state.history.length - 1;
}

/* ---- Geometry Helpers ---- */
const getFace = (k = state.activeFace) => state.faces[k] || (state.faces[k] = { items: [], selectedId: null });
const getSelectedItem = (k = state.activeFace) => {
  const f = getFace(k);
  return f.items.find((x) => x.id === f.selectedId) || null;
};
const defaultTf = () => ({ x: 0, y: 0, scale: 1.0, rotateDeg: 0 });

function computeBBox(layers) {
  let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
  (layers || []).forEach((lr) => (lr.paths || []).forEach((p) => (p.outer || []).forEach(([x, y]) => {
    if (x < minX) minX = x; if (x > maxX) maxX = x;
    if (y < minY) minY = y; if (y > maxY) maxY = y;
  })));
  if (!isFinite(minX)) return null;
  return { minX, minY, maxX, maxY, cx: (minX + maxX) * 0.5, cy: (minY + maxY) * 0.5, w: maxX - minX, h: maxY - minY };
}
const WARP_MODES = ["straight", "top_arc", "bot_arc", "ring"];
const WARP_LABELS = { straight: "横排", top_arc: "上弧", bot_arc: "下弧", ring: "一圈" };

function subdivideRing(ring, maxStep = 0.45) {
  if (!ring || ring.length < 3) return ring || [];
  const out = [];
  for (let i = 0; i < ring.length; i++) {
    const a = ring[i];
    const b = ring[(i + 1) % ring.length];
    const dx = b[0] - a[0], dy = b[1] - a[1];
    const dist = Math.hypot(dx, dy);
    const segs = Math.max(1, Math.min(28, Math.ceil(dist / maxStep)));
    for (let s = 0; s < segs; s++) {
      const t = s / segs;
      out.push([a[0] + dx * t, a[1] + dy * t]);
    }
  }
  return out;
}

function _polyBounds(p) {
  let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
  (p.outer || []).forEach(([x, y]) => {
    if (x < minX) minX = x; if (x > maxX) maxX = x;
    if (y < minY) minY = y; if (y > maxY) maxY = y;
  });
  return { minX, minY, maxX, maxY, cx: (minX + maxX) * 0.5, cy: (minY + maxY) * 0.5, w: maxX - minX, h: maxY - minY };
}

function warpLayersArc(layersRaw, mode, safeR = 13.7) {
  if (!mode || mode === "straight" || !layersRaw || !layersRaw.length) return layersRaw;
  const bb = computeBBox(layersRaw);
  if (!bb || bb.w < 0.2 || bb.h < 0.2) return layersRaw;

  // 1) Collect all polygons across layers with layer index, then cluster into rigid glyph groups
  //    by overlapping X-projection intervals (keeps strokes of i/j/中文汉字 together, separates E-L-E-G-∞!)
  const items = [];
  layersRaw.forEach((lr, li) => {
    (lr.paths || []).forEach((p) => {
      const pb = _polyBounds(p);
      if (isFinite(pb.minX) && pb.w > 0.01 && pb.h > 0.01) items.push({ li, p, pb });
    });
  });
  if (!items.length) return layersRaw;

  // Sort left-to-right and merge overlapping / nearly-touching X spans into rigid glyph clusters
  const sorted = [...items].sort((a, b) => a.pb.minX - b.pb.minX);
  const gapTol = Math.max(0.08, Math.min(0.28, bb.h * 0.05));
  const groups = [];
  sorted.forEach((it) => {
    const last = groups[groups.length - 1];
    if (last && it.pb.minX <= last.maxX + gapTol) {
      last.maxX = Math.max(last.maxX, it.pb.maxX);
      last.minY = Math.min(last.minY, it.pb.minY);
      last.maxY = Math.max(last.maxY, it.pb.maxY);
      last.items.push(it);
    } else {
      groups.push({ minX: it.pb.minX, maxX: it.pb.maxX, minY: it.pb.minY, maxY: it.pb.maxY, items: [it] });
    }
  });
  groups.forEach((g) => {
    g.cx = (g.minX + g.maxX) * 0.5;
    g.cy = (g.minY + g.maxY) * 0.5;
    g.w = g.maxX - g.minX;
    g.h = g.maxY - g.minY;
  });

  // Choose natural coin-inscription scale & radius (rigid letters stay exact true shape!)
  const isRigid = groups.length >= 2 && groups.every((g) => g.w <= bb.w * 0.65);
  const targetBandH = Math.max(2.6, Math.min(4.4, safeR * 0.30));
  const scale = bb.h > targetBandH ? (targetBandH / bb.h) : 1.0;
  const effH = bb.h * scale;
  const effW = bb.w * scale;
  const spread = isRigid ? 1.12 : 1.0;
  const rMid = Math.max(effH * 0.75 + 2.8, Math.min(safeR - effH * 0.5 - 0.85, safeR * 0.78));

  const rotatePt = (dx, dy, ang) => {
    const c = Math.cos(ang), s = Math.sin(ang);
    return [dx * c - dy * s, dx * s + dy * c];
  };

  // Rigid glyph placement: ZERO internal stretching, ZERO trapezoid distortion, true circles stay round!
  const placeRigidRing = (ring, g, arcScale, angleOff, isBottom) => {
    const gx = (g.cx - bb.cx) * scale * arcScale * spread;
    const gy = (g.cy - bb.cy) * scale;
    const th = (gx / rMid) + angleOff;
    const rCenter = isBottom ? (rMid - gy) : (rMid + gy);
    const ax = rCenter * Math.sin(th);
    const ay = isBottom ? (-rCenter * Math.cos(th)) : (rCenter * Math.cos(th));
    const rot = isBottom ? th : -th;
    return ring.map(([px, py]) => {
      const [rx, ry] = rotatePt((px - g.cx) * scale, (py - g.cy) * scale, rot);
      return [+(ax + rx).toFixed(4), +(ay + ry).toFixed(4)];
    });
  };

  // Fallback continuous warp only for a single fused wide silhouette (never used on ELEGOO / multi-letter logos!)
  const mapWarpRing = (ring, arcScale, angleOff, isBottom) => {
    const dense = subdivideRing(ring, 0.42);
    return dense.map(([px, py]) => {
      const lx = (px - bb.cx) * scale * arcScale;
      const ly = (py - bb.cy) * scale;
      const th = (lx / rMid) + angleOff;
      if (isBottom) {
        const r = Math.max(0.5, rMid - ly);
        return [+(r * Math.sin(th)).toFixed(4), +(-r * Math.cos(th)).toFixed(4)];
      }
      const r = Math.max(0.5, rMid + ly);
      return [+(r * Math.sin(th)).toFixed(4), +(r * Math.cos(th)).toFixed(4)];
    });
  };

  const outPathsPerLayer = layersRaw.map(() => []);

  if (mode === "ring") {
    const circ = 2 * Math.PI * rMid;
    const minGap = 2.8;
    const spanW = effW * spread;
    const repeats = Math.max(2, Math.min(4, Math.floor(circ / (spanW + minGap)) || 2));
    const maxSlotArc = (circ / repeats) - minGap;
    const arcScale = spanW > maxSlotArc ? Math.max(0.45, maxSlotArc / spanW) : 1.0;
    for (let ri = 0; ri < repeats; ri++) {
      const off = ri * ((2 * Math.PI) / repeats);
      groups.forEach((g) => {
        g.items.forEach(({ li, p }) => {
          const fn = isRigid ? (r) => placeRigidRing(r, g, arcScale, off, false) : (r) => mapWarpRing(r, arcScale, off, false);
          outPathsPerLayer[li].push({ outer: fn(p.outer), holes: (p.holes || []).map(fn) });
        });
      });
    }
    return layersRaw.map((lr, li) => ({ ...lr, paths: outPathsPerLayer[li] }));
  }

  const maxArcLen = rMid * Math.PI * 1.38;
  const spanW = effW * spread;
  const arcScale = spanW > maxArcLen ? (maxArcLen / spanW) : 1.0;
  const isBottom = mode === "bot_arc";
  groups.forEach((g) => {
    g.items.forEach(({ li, p }) => {
      const fn = isRigid ? (r) => placeRigidRing(r, g, arcScale, 0, isBottom) : (r) => mapWarpRing(r, arcScale, 0, isBottom);
      outPathsPerLayer[li].push({ outer: fn(p.outer), holes: (p.holes || []).map(fn) });
    });
  });
  return layersRaw.map((lr, li) => ({ ...lr, paths: outPathsPerLayer[li] }));
}

function getSafeRadiusEstimate() {
  if (state.stats?.safe_graphic_radius_mm) return Number(state.stats.safe_graphic_radius_mm);
  const r = Number(state.spec?.diameter_mm || 40) * 0.5;
  const rw = Number(state.spec?.rim_width_mm || 4.2);
  return Math.max(6.5, r - rw - 0.75);
}

const getItemCompiled = (it) => {
  const baseLayers = (it.type !== "text" && it.type !== "qr" && it.warp && it.warp !== "straight")
    ? warpLayersArc(it.layersRaw || [], it.warp, getSafeRadiusEstimate())
    : (it.layersRaw || []);
  return baseLayers.map((lr) => ({ slot: lr.slot, paths: transformPaths(lr.paths, it.transform || defaultTf()) }));
};

function compileFaceLayers(faceKey) {
  const face = getFace(faceKey);
  const pal = state.spec.palette;
  const maxS = Math.max(0, pal.length - 1);
  const layers = [];
  let qrMeta = null;
  face.items.filter((x) => x.visible !== false && (x.layersRaw || []).length).forEach((it) => {
    const comp = getItemCompiled(it);
    comp.forEach((lr) => layers.push({ slot: Math.max(0, Math.min(maxS, lr.slot | 0)), paths: lr.paths }));
    if (it.type === "qr" && it.meta) {
      qrMeta = { ...it.meta, module_mm: +((it.meta.module_mm || 0.8) * (it.transform?.scale || 1)).toFixed(3) };
    }
  });
  return { layers, meta: face.items.length === 1 && qrMeta ? qrMeta : qrMeta };
}

function buildPayloadSpec() {
  const f = compileFaceLayers("front");
  const b = compileFaceLayers("back");
  return {
    ...state.spec,
    front_layers: f.layers,
    back_layers: b.layers,
    front_meta: f.meta,
    back_meta: b.meta,
  };
}

/* ---- Server Text / Vector / QR Builders ---- */
async function fetchCrispText(text, fontId, mode, wMm = 18.0, hMm = 0.0, spacing = 0.0, allowWasmLazy = true) {
  const txt = String(text || "").trim();
  if (!txt) return [];
  if (getBackendMode() === "server" || allowWasmLazy) {
    try {
      const data = await apiPostJson("text", { text: txt, font_id: fontId, mode, target_width_mm: wMm, target_height_mm: hMm, letter_spacing: spacing });
      if (Array.isArray(data?.paths) && data.paths.length) return data.paths;
    } catch {}
  }
  return textToVectorPaths(txt, { bold: true, curved: mode !== "straight", arcSide: mode === "bot_arc" ? "bottom" : "top", targetSizeMm: wMm });
}

function makeIconItem(iconId, slotOverride = null) {
  const icon = ALL_ICONS.find((x) => x.id === iconId) || ALL_ICONS[0];
  const pal = state.spec.palette;
  const baseSlot = state.spec.slot_map.base ?? 0;
  const safeSlot = (c) => {
    const s = nearestSlot(c, pal);
    return s === baseSlot ? highContrastSlot(baseSlot, pal) : s;
  };
  return {
    id: uid("icon"),
    type: "icon",
    label: icon.name,
    layersRaw: icon.layers.map((lr) => ({
      slot: slotOverride !== null ? slotOverride : safeSlot(lr.color),
      label: lr.label,
      paths: lr.paths,
    })),
    meta: { kind: "icon", iconId: icon.id },
    transform: defaultTf(),
    visible: true,
  };
}

async function addTextItem(faceKey, text, mode, opts = {}) {
  const txt = String(text || "").trim();
  if (!txt) return null;
  const fontId = opts.fontId || state.textFontId;
  const isArc = mode === "top_arc" || mode === "bot_arc" || mode === "ring";
  const wMm = opts.wMm || (isArc ? 19.0 : 18.0);
  const hMm = opts.hMm || (isArc ? 0.0 : 7.0);
  const paths = await fetchCrispText(txt, fontId, mode, wMm, hMm, opts.letterSpacing || 0, opts.allowWasmLazy !== false);
  if (!paths.length) return null;
  const pal = state.spec.palette;
  const slot = opts.slot !== undefined ? opts.slot : highContrastSlot(state.spec.slot_map.base ?? 0, pal);
  const item = {
    id: opts.updateItem ? opts.updateItem.id : uid("txt"),
    type: "text",
    label: txt.slice(0, 8),
    layersRaw: [{ slot, label: txt.slice(0, 8), paths }],
    meta: { kind: "text", text: txt, font: fontId, mode, letterSpacing: opts.letterSpacing || 0 },
    transform: opts.transform ? { ...defaultTf(), ...opts.transform } : opts.updateItem ? { ...opts.updateItem.transform } : defaultTf(),
    visible: true,
  };
  const face = getFace(faceKey);
  if (opts.updateItem) {
    const idx = face.items.findIndex((x) => x.id === opts.updateItem.id);
    if (idx >= 0) face.items[idx] = item;
  } else {
    face.items.push(item);
  }
  face.selectedId = item.id;
  return item;
}

function addQrItem(faceKey, text, styleOverride = null) {
  const style = styleOverride || state.qrStyle;
  const chipD = Number(state.spec?.diameter_mm || 40);
  // Fit crisply inside the inner ring (~Ø27mm on a 40mm chip) while maximizing printable module width
  const qrBoxMm = +(Math.max(15.0, Math.min(25.0, chipD * 0.49))).toFixed(1);
  const qr = qrToVectorPaths(text, qrBoxMm, "M", 1, style);
  const pal = state.spec.palette;
  const baseSlot = state.spec.slot_map.base ?? 0;
  const qrSlot = highContrastSlot(baseSlot, pal);
  const item = {
    id: uid("qr"),
    type: "qr",
    label: "二维码",
    layersRaw: [{ slot: qrSlot, label: "二维码", paths: qr.paths }],
    meta: { kind: "qr", text, module_mm: qr.moduleMm, version: qr.version, style },
    transform: defaultTf(),
    visible: true,
  };
  const face = getFace(faceKey);
  const exIdx = face.items.findIndex((x) => x.type === "qr");
  if (exIdx >= 0) {
    item.transform = { ...face.items[exIdx].transform };
    item.id = face.items[exIdx].id;
    face.items[exIdx] = item;
  } else {
    face.items.push(item);
  }
  face.selectedId = item.id;
  updateQrReadabilityUI(qr, pal[qrSlot], pal[baseSlot]);
  return item;
}

function updateQrReadabilityUI(qr, fgHex, bgHex) {
  const note = $("#qrInfoNote");
  if (!note || !qr) return;
  const cr = wcagContrast(fgHex, bgHex);
  if (cr < 3.2) {
    note.className = "qr-status-note warn";
    note.textContent = `对比度偏低（${cr.toFixed(1)}:1），建议换深色码+象牙白底。`;
  } else if (qr.moduleMm < 0.78) {
    note.className = "qr-status-note warn";
    note.textContent = `格子偏细（${qr.moduleMm.toFixed(2)}mm），建议缩短网址或用方格样式。`;
  } else {
    note.className = "qr-status-note ok";
    note.textContent = `对比清晰（${cr.toFixed(1)}:1 · 格宽 ${qr.moduleMm.toFixed(2)}mm），打印前请手机实测。`;
  }
}

function autoArrangeFace(faceKey) {
  const face = getFace(faceKey);
  const vis = face.items.filter((x) => x.visible !== false);
  if (!vis.length) return;
  const rMm = (state.spec?.diameter_mm || 40) * 0.5;
  const rw = state.spec?.rim_width_mm || 4.2;
  const safeR = Math.max(8, rMm - rw - 0.9);

  if (vis.length === 1) {
    vis[0].transform = defaultTf();
    return;
  }
  if (vis.length === 2) {
    const graphic = vis.find((x) => x.type !== "text") || vis[0];
    const txt = vis.find((x) => x !== graphic) || vis[1];
    // Reset to measure true unscaled bboxes
    graphic.transform = { x: 0, y: 0, scale: 1, rotateDeg: 0 };
    txt.transform = { x: 0, y: 0, scale: 1, rotateDeg: 0 };
    const gb = computeBBox(graphic.layersRaw || []);
    const tb = computeBBox(txt.layersRaw || []);
    if (!gb || !tb) {
      graphic.transform = { x: 0, y: 3.6, scale: 0.6, rotateDeg: 0 };
      txt.transform = { x: 0, y: -6.9, scale: 0.88, rotateDeg: 0 };
      return;
    }
    const gcx = 0.5 * (gb.minX + gb.maxX), gcy = 0.5 * (gb.minY + gb.maxY);
    const tcx = 0.5 * (tb.minX + tb.maxX), tcy = 0.5 * (tb.minY + tb.maxY);
    const gap = Math.max(1.2, rMm * 0.08);
    // Target vertical split inside safe disc: top 60% graphic, bottom 30% text
    const maxW = safeR * 1.48;
    let tScale = Math.min(0.95, (maxW * 0.98) / Math.max(1, tb.w), (safeR * 0.36) / Math.max(1, tb.h));
    const th = tb.h * tScale;
    const tY = -(safeR * 0.50);
    const tTop = tY + th * 0.5;
    // Place graphic cleanly ABOVE text with guaranteed gap and inside safeR
    const gAvailH = Math.max(4, (safeR * 0.78) - (tTop + gap));
    const gAvailW = safeR * 1.24;
    let gScale = Math.min(0.76, gAvailH / Math.max(1, gb.h), gAvailW / Math.max(1, gb.w));
    const gh = gb.h * gScale;
    const gCenterY = tTop + gap + gh * 0.5;
    // Clamp combined bottom/top inside circle by gentle shrink if needed
    const topY = gCenterY + gh * 0.5;
    const botY = tY - th * 0.5;
    const maxCornerR = (cx, cy, hw, hh) => Math.hypot(Math.abs(cx) + hw, Math.max(Math.abs(cy + hh), Math.abs(cy - hh)));
    const cornerT = maxCornerR(0, tY, tb.w * tScale * 0.5, th * 0.5);
    const cornerG = maxCornerR(0, gCenterY, gb.w * gScale * 0.5, gh * 0.5);
    if (cornerT > safeR - 0.3) {
      const f = (safeR - 0.3) / cornerT;
      tScale *= f;
    }
    if (cornerG > safeR - 0.3 || topY > safeR - 0.5) {
      const f = Math.min((safeR - 0.3) / Math.max(1, cornerG), (safeR - 0.5 - (tTop + gap)) / Math.max(1, gh));
      gScale = Math.max(0.28, gScale * Math.min(1, f));
    }
    const finalGh = gb.h * gScale;
    const finalGy = tTop + gap + finalGh * 0.5 - gcy * gScale;
    const finalTy = (botY + tb.h * tScale * 0.5) - tcy * tScale;
    graphic.transform = { x: +(-gcx * gScale).toFixed(2), y: +finalGy.toFixed(2), scale: +gScale.toFixed(2), rotateDeg: 0 };
    txt.transform = { x: +(-tcx * tScale).toFixed(2), y: +finalTy.toFixed(2), scale: +tScale.toFixed(2), rotateDeg: 0 };
    return;
  }
  const step = 13.0 / Math.max(1, vis.length - 1);
  vis.forEach((it, i) => {
    it.transform = { x: 0, y: +(6.5 - i * step).toFixed(2), scale: 0.58, rotateDeg: 0 };
  });
}

/* ---- Crisp Reusable 2D Chip Renderer (used by stage, flip chip, thumbnails & showcase!) ---- */
function drawPolyPath(ctx, poly, toX, toY) {
  const drawRing = (ring) => {
    if (!ring || ring.length < 3) return;
    ctx.moveTo(toX(ring[0][0]), toY(ring[0][1]));
    for (let i = 1; i < ring.length; i++) ctx.lineTo(toX(ring[i][0]), toY(ring[i][1]));
    ctx.closePath();
  };
  ctx.beginPath();
  drawRing(poly.outer);
  (poly.holes || []).forEach(drawRing);
}

function drawMiniChip(canvas, opts) {
  const ctx = canvas.getContext("2d");
  const W = canvas.width, H = canvas.height;
  ctx.clearRect(0, 0, W, H);
  const cx = W * 0.5, cy = H * 0.5;
  const R = Math.min(W, H) * 0.45;
  const pal = opts.colors || ["#1F2227", "#C99B3B"];
  const sm = opts.slots || { base: 0, rim_a: 0, rim_b: 1, inner_ring: 1 };
  const cBase = pal[sm.base] || pal[0];
  const cRimA = pal[sm.rim_a] || cBase;
  const cRimB = pal[sm.rim_b] || pal[1] || "#C99B3B";
  const cRing = pal[sm.inner_ring] || cRimB;
  const rIn = R * 0.78;

  ctx.save();
  if (opts.hole === "outer_lug") {
    ctx.beginPath();
    ctx.arc(cx, cy - R * 0.88, R * 0.24, 0, Math.PI * 2);
    ctx.fillStyle = cRimA; ctx.fill();
    ctx.beginPath();
    ctx.arc(cx, cy - R * 0.88, R * 0.11, 0, Math.PI * 2);
    ctx.globalCompositeOperation = "destination-out"; ctx.fill();
    ctx.globalCompositeOperation = "source-over";
  }

  ctx.beginPath();
  ctx.arc(cx, cy, R, 0, Math.PI * 2);
  ctx.fillStyle = cRimA;
  ctx.fill();
  ctx.clip();

  const rim = opts.rim || "segments";
  ctx.fillStyle = cRimB;
  if (rim === "segments") {
    for (let i = 0; i < 6; i++) {
      const a0 = -Math.PI / 2 + i * (Math.PI / 3) - 0.18;
      ctx.beginPath(); ctx.moveTo(cx, cy); ctx.arc(cx, cy, R + 1, a0, a0 + 0.36); ctx.closePath(); ctx.fill();
    }
  } else if (rim === "five_band") {
    const step = (Math.PI * 2) / 5;
    const phase = opts.hole === "inner_hole" ? step * 0.5 : 0;
    for (let i = 0; i < 5; i++) {
      const aMid = -Math.PI / 2 + phase + i * step;
      ctx.beginPath(); ctx.moveTo(cx, cy); ctx.arc(cx, cy, R + 1, aMid - step * 0.25, aMid + step * 0.25); ctx.closePath(); ctx.fill();
    }
    if (opts.ring === "accent_bars") {
      ctx.strokeStyle = cRing;
      ctx.lineWidth = Math.max(2, (R - rIn) * 0.30);
      ctx.lineCap = "butt";
      const rb = rIn + (R - rIn) * 0.48;
      for (let i = 0; i < 5; i++) {
        const aMid = -Math.PI / 2 + phase + i * step;
        ctx.beginPath(); ctx.arc(cx, cy, rb, aMid - step * 0.12, aMid + step * 0.12); ctx.stroke();
      }
    }
  } else if (rim === "semicircle") {
    for (let i = 0; i < 12; i++) {
      const a = -Math.PI / 2 + i * (Math.PI / 6);
      ctx.beginPath(); ctx.arc(cx + Math.cos(a) * R, cy + Math.sin(a) * R, R * 0.15, 0, Math.PI * 2); ctx.fill();
    }
  } else if (rim === "gear") {
    for (let i = 0; i < 16; i++) {
      const a = -Math.PI / 2 + i * (Math.PI / 8);
      ctx.beginPath(); ctx.moveTo(cx, cy); ctx.arc(cx, cy, R + 1, a - 0.08, a + 0.08); ctx.closePath(); ctx.fill();
    }
  } else if (rim === "double_ring") {
    for (let i = 0; i < 8; i++) {
      const base = -Math.PI / 2 + i * (Math.PI / 4);
      [-0.08, 0.08].forEach((off) => {
        ctx.beginPath(); ctx.moveTo(cx, cy); ctx.arc(cx, cy, R + 1, base + off - 0.03, base + off + 0.03); ctx.closePath(); ctx.fill();
      });
    }
  }

  ctx.beginPath(); ctx.arc(cx, cy, rIn, 0, Math.PI * 2);
  ctx.fillStyle = cBase; ctx.fill();

  if (opts.groove) {
    ctx.beginPath(); ctx.arc(cx, cy, rIn, 0, Math.PI * 2);
    ctx.strokeStyle = "rgba(0,0,0,0.45)"; ctx.lineWidth = Math.max(1.2, R * 0.045); ctx.stroke();
  }

  if (opts.ring === "dashes" || opts.ring === "dashed") {
    ctx.strokeStyle = cRing; ctx.lineWidth = Math.max(1.5, R * 0.055);
    ctx.setLineDash([R * 0.12, R * 0.13]);
    ctx.beginPath(); ctx.arc(cx, cy, rIn + (R - rIn) * 0.25, 0, Math.PI * 2); ctx.stroke();
    ctx.setLineDash([]);
  } else if (opts.ring === "solid") {
    ctx.strokeStyle = cRing; ctx.lineWidth = Math.max(1.2, R * 0.04);
    ctx.beginPath(); ctx.arc(cx, cy, rIn + (R - rIn) * 0.25, 0, Math.PI * 2); ctx.stroke();
  }

  if (opts.hole === "inner_hole") {
    ctx.beginPath(); ctx.arc(cx, cy - R * 0.72, R * 0.1, 0, Math.PI * 2);
    ctx.globalCompositeOperation = "destination-out"; ctx.fill();
    ctx.globalCompositeOperation = "source-over";
  }

  if (opts.label) {
    ctx.fillStyle = cRimB === cBase ? pal[1] || "#fff" : cRimB;
    ctx.font = `700 ${Math.round(R * 0.44)}px 'ChipNarrow', 'ChipHarmony', sans-serif`;
    ctx.textAlign = "center"; ctx.textBaseline = "middle";
    ctx.fillText(opts.label, cx, cy + 1);
  }
  ctx.restore();

  // Subtle metallic bevel ring highlight
  ctx.beginPath(); ctx.arc(cx, cy, R - 1, 0, Math.PI * 2);
  ctx.strokeStyle = "rgba(255,255,255,0.22)"; ctx.lineWidth = 1.5; ctx.stroke();
}

function getChipMetrics2D(canvas, overrideSize = null) {
  const dpr = overrideSize ? 1 : Math.min(2, window.devicePixelRatio || 1);
  const w = overrideSize || Math.max(200, Math.floor(canvas.parentElement.getBoundingClientRect().width));
  const h = overrideSize || Math.max(200, Math.floor(canvas.parentElement.getBoundingClientRect().height));
  if (canvas.width !== w * dpr || canvas.height !== h * dpr) {
    canvas.width = w * dpr;
    canvas.height = h * dpr;
  }
  const d = state.spec?.diameter_mm || 40;
  const rMm = d * 0.5;
  const pad = overrideSize ? 0.88 : 0.72;
  const pxPerMm = (Math.min(w, h) * pad) / Math.max(d + 10, d * 1.15);
  const cx = w * 0.5;
  const cy = overrideSize ? h * 0.5 : h * 0.46;
  return { dpr, w, h, cx, cy, rMm, pxPerMm, toX: (x) => cx + x * pxPerMm, toY: (y) => cy - y * pxPerMm };
}

function drawChipOnCanvas(canvas, faceKey = state.activeFace, overrideSize = null) {
  if (!state.spec) return;
  const ctx = canvas.getContext("2d");
  const m = getChipMetrics2D(canvas, overrideSize);
  const { dpr, w, h, cx, cy, rMm, pxPerMm, toX, toY } = m;
  ctx.save();
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, w, h);

  const pal = state.spec.palette;
  const sm = state.spec.slot_map;
  const cBase = pal[sm.base] || pal[0];
  const cRimA = pal[sm.rim_a] || cBase;
  const cRimB = pal[sm.rim_b] || pal[1] || cBase;
  const cRing = pal[sm.inner_ring] || cRimB;
  const rInMm = Math.max(8, rMm - (state.spec.rim_width_mm || 4.2));
  const R = rMm * pxPerMm;
  const rIn = rInMm * pxPerMm;

  // Tabletop drop shadow (only on main canvas)
  if (!overrideSize) {
    ctx.save();
    ctx.beginPath(); ctx.arc(cx, cy + 6, R + 2, 0, Math.PI * 2);
    ctx.shadowColor = "rgba(0, 0, 0, 0.50)"; ctx.shadowBlur = 34; ctx.shadowOffsetY = 14;
    ctx.fillStyle = "rgba(0,0,0,0.4)"; ctx.fill();
    ctx.restore();
  }

  // Outer lug
  if (state.spec.hole_style === "outer_lug") {
    const ly = toY(rMm + 3.0);
    ctx.beginPath(); ctx.arc(cx, ly, 4.3 * pxPerMm, 0, Math.PI * 2);
    ctx.fillStyle = cRimA; ctx.fill();
    ctx.beginPath(); ctx.arc(cx, ly, (state.spec.hole_diameter_mm || 3.6) * 0.5 * pxPerMm, 0, Math.PI * 2);
    ctx.fillStyle = overrideSize ? "#0F3B30" : "#0D342B"; ctx.fill();
  }

  // Outer rim disc + patterns
  ctx.save();
  ctx.beginPath(); ctx.arc(cx, cy, R, 0, Math.PI * 2);
  ctx.fillStyle = cRimA; ctx.fill();
  ctx.clip();

  const rim = state.spec.rim_style || "segments";
  const cnt = state.spec.rim_count || 6;
  const phase = state.spec.hole_style === "inner_hole" ? Math.PI / cnt : 0;
  ctx.fillStyle = cRimB;
  if (rim === "segments") {
    const step = (Math.PI * 2) / cnt;
    for (let i = 0; i < cnt; i++) {
      const a0 = -Math.PI / 2 + phase + i * step - step * 0.18;
      ctx.beginPath(); ctx.moveTo(cx, cy); ctx.arc(cx, cy, R + 2, a0, a0 + step * 0.36); ctx.closePath(); ctx.fill();
    }
  } else if (rim === "five_band") {
    const step = (Math.PI * 2) / 5;
    const p5 = state.spec.hole_style === "inner_hole" ? step * 0.5 : 0;
    for (let i = 0; i < 5; i++) {
      const aMid = -Math.PI / 2 + p5 + i * step;
      ctx.beginPath(); ctx.moveTo(cx, cy); ctx.arc(cx, cy, R + 2, aMid - step * 0.25, aMid + step * 0.25); ctx.closePath(); ctx.fill();
    }
  } else if (rim === "semicircle") {
    const n = cnt >= 8 ? cnt : 12;
    const p2 = state.spec.hole_style === "inner_hole" ? Math.PI / n : 0;
    const spotR = Math.max(1.6, Math.min((state.spec.rim_width_mm || 4.2) * 0.88, (Math.PI * rMm / n) * 0.62)) * pxPerMm;
    for (let i = 0; i < n; i++) {
      const a = -Math.PI / 2 + p2 + i * ((Math.PI * 2) / n);
      ctx.beginPath(); ctx.arc(cx + Math.cos(a) * R, cy + Math.sin(a) * R, spotR, 0, Math.PI * 2); ctx.fill();
    }
  } else if (rim === "gear") {
    const n = cnt >= 10 ? cnt : 16;
    const step = (Math.PI * 2) / n;
    const p2 = state.spec.hole_style === "inner_hole" ? step * 0.5 : 0;
    for (let i = 0; i < n; i++) {
      const a = -Math.PI / 2 + p2 + i * step;
      ctx.beginPath();
      ctx.moveTo(cx + Math.cos(a - step * 0.24) * (rIn - 1), cy + Math.sin(a - step * 0.24) * (rIn - 1));
      ctx.lineTo(cx + Math.cos(a - step * 0.30) * (R + 2), cy + Math.sin(a - step * 0.30) * (R + 2));
      ctx.lineTo(cx + Math.cos(a + step * 0.30) * (R + 2), cy + Math.sin(a + step * 0.30) * (R + 2));
      ctx.lineTo(cx + Math.cos(a + step * 0.24) * (rIn - 1), cy + Math.sin(a + step * 0.24) * (rIn - 1));
      ctx.closePath(); ctx.fill();
    }
  } else if (rim === "double_ring") {
    const n = cnt >= 6 ? cnt : 8;
    const step = (Math.PI * 2) / n;
    for (let i = 0; i < n; i++) {
      const base = -Math.PI / 2 + i * step;
      [-step * 0.11, step * 0.11].forEach((off) => {
        ctx.beginPath(); ctx.moveTo(cx, cy); ctx.arc(cx, cy, R - 0.5, base + off - step * 0.07, base + off + step * 0.07); ctx.closePath(); ctx.fill();
      });
    }
  } else if (rim === "sunburst") {
    const n = 16, step = (Math.PI * 2) / n;
    for (let i = 0; i < n; i++) {
      const a = -Math.PI / 2 + i * step;
      ctx.beginPath();
      ctx.moveTo(cx + Math.cos(a) * rIn, cy + Math.sin(a) * rIn);
      ctx.lineTo(cx + Math.cos(a - step * 0.34) * (R + 2), cy + Math.sin(a - step * 0.34) * (R + 2));
      ctx.lineTo(cx + Math.cos(a + step * 0.34) * (R + 2), cy + Math.sin(a + step * 0.34) * (R + 2));
      ctx.closePath(); ctx.fill();
    }
  } else if (rim === "card_pips") {
    const n = 18, rm = 0.5 * (rIn + R);
    for (let i = 0; i < n; i++) {
      const a = -Math.PI / 2 + i * ((Math.PI * 2) / n);
      ctx.beginPath(); ctx.arc(cx + Math.cos(a) * rm, cy + Math.sin(a) * rm, (i % 2 === 0 ? 1.3 : 0.8) * pxPerMm, 0, Math.PI * 2); ctx.fill();
    }
  }

  // Reinforced single-color collar around inner keyring hole (skip intruding into disc when V-groove is active)
  const hasGroove = Number(state.spec.inner_groove_mm || 0) >= 0.05;
  const hyMm = rMm - Math.max(1.6, Math.min(2.4, rMm * 0.095)) - (state.spec.hole_diameter_mm || 3.6) * 0.5;
  if (state.spec.hole_style === "inner_hole" && !hasGroove) {
    const hy = toY(hyMm);
    ctx.beginPath(); ctx.arc(cx, hy, ((state.spec.hole_diameter_mm || 3.6) * 0.5 + 2.0) * pxPerMm, 0, Math.PI * 2);
    ctx.fillStyle = cRimA; ctx.fill();
  }

  // Center disc
  ctx.beginPath(); ctx.arc(cx, cy, rIn, 0, Math.PI * 2);
  ctx.fillStyle = cBase; ctx.fill();

  // Solid eyelet collar over top center edge if inner_hole is active (kept clear of V-groove)
  if (state.spec.hole_style === "inner_hole" && !hasGroove) {
    const hy = toY(hyMm);
    ctx.beginPath(); ctx.arc(cx, hy, ((state.spec.hole_diameter_mm || 3.6) * 0.5 + 1.8) * pxPerMm, 0, Math.PI * 2);
    ctx.fillStyle = cRimA; ctx.fill();
  }

  // Subtle 45-degree V-groove shading ring right at inner disc / rim seam
  if (hasGroove) {
    const gHalf = Math.min(0.65, Number(state.spec.inner_groove_mm || 0.5)) * pxPerMm;
    ctx.save();
    ctx.beginPath(); ctx.arc(cx, cy, rIn, 0, Math.PI * 2);
    ctx.strokeStyle = "rgba(0,0,0,0.42)"; ctx.lineWidth = Math.max(1.8, gHalf * 1.9); ctx.stroke();
    ctx.beginPath(); ctx.arc(cx, cy, rIn + gHalf * 0.85, 0, Math.PI * 2);
    ctx.strokeStyle = "rgba(255,255,255,0.22)"; ctx.lineWidth = 1.0; ctx.stroke();
    ctx.restore();
  }

  // Inner decorative ring (exact angle + keepout parity with 3D chip_generator.py!)
  const ir = state.spec.inner_ring_style;
  if (ir === "accent_bars") {
    const rw = state.spec.rim_width_mm || 4.2;
    const rMidMm = rInMm + rw * 0.46;
    const barW = Math.max(1.1, Math.min(1.7, rw * 0.27)) * pxPerMm;
    const nB = rim === "five_band" ? 5 : Math.min(8, cnt);
    const step = (Math.PI * 2) / nB;
    const phB = (rim === "five_band" || rim === "segments") && state.spec.hole_style === "inner_hole" ? step * 0.5 : 0;
    const spanRatio = rim === "five_band" ? 0.11 : 0.08;
    ctx.save();
    ctx.strokeStyle = cRing;
    ctx.lineWidth = barW;
    ctx.lineCap = "butt";
    for (let i = 0; i < nB; i++) {
      const aMid = -Math.PI / 2 + phB + i * step;
      if (state.spec.hole_style === "inner_hole" && Math.abs(Math.sin(aMid) + 1) < 0.08) continue;
      ctx.beginPath(); ctx.arc(cx, cy, rMidMm * pxPerMm, aMid - step * spanRatio, aMid + step * spanRatio); ctx.stroke();
    }
    ctx.restore();
  } else if (ir && ir !== "none") {
    const rw = state.spec.rim_width_mm || 4.2;
    const bandW = Math.max(0.75, Math.min(1.55, Number(state.spec.inner_ring_width_mm || 1.35), rw * 0.42));
    const rInRingMm = rInMm + 0.55;
    const rOutRingMm = rInRingMm + bandW;
    const rMidMm = 0.5 * (rInRingMm + rOutRingMm);
    const rr = rMidMm * pxPerMm;
    const hasHole = state.spec.hole_style === "inner_hole";
    const holeR = (state.spec.hole_diameter_mm || 3.6) * 0.5;
    const rad2deg = 180 / Math.PI;
    const angDiffDeg = (a, b) => Math.abs((((a - b) % 360) + 540) % 360 - 180);

    // Build rim_b angular intervals [centerDegFromTopCW, halfSpanDeg] matching chip_generator.py
    const rimIntervals = [];
    if (rim === "segments") {
      const stepD = 360 / cnt;
      const phD = hasHole ? stepD * 0.5 : 0;
      for (let i = 0; i < cnt; i++) rimIntervals.push([phD + i * stepD, stepD * 0.18]);
    } else if (rim === "five_band") {
      const stepD = 72;
      const phD = hasHole ? 36 : 0;
      for (let i = 0; i < 5; i++) rimIntervals.push([phD + i * stepD, 18]);
    } else if (rim === "semicircle") {
      const n = cnt >= 8 ? cnt : 12;
      const stepD = 360 / n;
      const phD = hasHole ? stepD * 0.5 : 0;
      const spotR = Math.max(1.6, Math.min(rw * 0.88, (Math.PI * rMm / n) * 0.62));
      const dRim = Math.max(0.1, rMm - rMidMm);
      if (spotR > dRim) {
        const hs = Math.asin(Math.min(1, Math.sqrt(spotR * spotR - dRim * dRim) / rMidMm)) * rad2deg;
        for (let i = 0; i < n; i++) rimIntervals.push([phD + i * stepD, hs]);
      }
    } else if (rim === "gear") {
      const n = cnt >= 10 ? cnt : 16;
      const stepD = 360 / n;
      const phD = hasHole ? stepD * 0.5 : 0;
      for (let i = 0; i < n; i++) rimIntervals.push([phD + i * stepD, stepD * 0.255]);
    } else if (rim === "double_ring") {
      const n = cnt >= 6 ? cnt : 8;
      const stepD = 360 / n;
      for (let i = 0; i < n; i++) {
        rimIntervals.push([i * stepD - stepD * 0.11, stepD * 0.075]);
        rimIntervals.push([i * stepD + stepD * 0.11, stepD * 0.075]);
      }
    } else if (rim === "sunburst") {
      const n = 16, stepD = 22.5;
      for (let i = 0; i < n; i++) rimIntervals.push([i * stepD, stepD * 0.12]);
    } else if (rim === "card_pips") {
      const n = 18, stepD = 20;
      const rPipMid = 0.5 * (rInMm + rMm);
      for (let i = 0; i < n; i++) {
        const dotR = Math.max(0.85, rw * (i % 2 === 0 ? 0.31 : 0.19));
        if (Math.abs(rPipMid - rMidMm) < dotR + bandW * 0.5) {
          rimIntervals.push([i * stepD, Math.atan2(dotR, rMidMm) * rad2deg]);
        }
      }
    }

    const padDeg = (0.45 / Math.max(1, rMidMm)) * rad2deg;
    const touchesKeepout = (centerDeg, halfSpanDeg) => {
      if (hasHole) {
        for (const off of [-halfSpanDeg, 0, halfSpanDeg]) {
          const ar = ((centerDeg + off) * Math.PI) / 180;
          const px = rMidMm * Math.sin(ar), py = rMidMm * Math.cos(ar);
          if (Math.hypot(px, py - hyMm) < holeR + 2.8) return true;
        }
      }
      for (const [rc, rhs] of rimIntervals) {
        if (angDiffDeg(centerDeg, rc) < halfSpanDeg + rhs + padDeg) return true;
      }
      return false;
    };

    ctx.save();
    ctx.strokeStyle = cRing;
    ctx.fillStyle = cRing;
    ctx.lineCap = "butt";
    if (ir === "dashes") {
      ctx.lineWidth = bandW * pxPerMm;
      const stepD = 360 / 12;
      for (let i = 0; i < 12; i++) {
        const midD = i * stepD + stepD * 0.5;
        if (touchesKeepout(midD, 8.2)) continue;
        const a0 = ((midD - 8.2 - 90) * Math.PI) / 180;
        const a1 = ((midD + 8.2 - 90) * Math.PI) / 180;
        ctx.beginPath(); ctx.arc(cx, cy, rr, a0, a1); ctx.stroke();
      }
    } else if (ir === "dots") {
      const dotR = Math.max(0.45, bandW * 0.46);
      const dotDeg = (dotR / Math.max(1, rMidMm)) * rad2deg;
      const stepD = 360 / 24;
      for (let i = 0; i < 24; i++) {
        const midD = i * stepD;
        if (touchesKeepout(midD, dotDeg)) continue;
        const ar = ((midD - 90) * Math.PI) / 180;
        ctx.beginPath();
        ctx.arc(cx + Math.cos(ar) * rr, cy + Math.sin(ar) * rr, dotR * pxPerMm, 0, Math.PI * 2);
        ctx.fill();
      }
    } else if (ir === "dashed") {
      ctx.lineWidth = bandW * 0.76 * pxPerMm;
      const stepD = 360 / 18;
      const hs = stepD * 0.275;
      for (let i = 0; i < 18; i++) {
        const midD = i * stepD + hs;
        if (touchesKeepout(midD, hs)) continue;
        const a0 = ((midD - hs - 90) * Math.PI) / 180;
        const a1 = ((midD + hs - 90) * Math.PI) / 180;
        ctx.beginPath(); ctx.arc(cx, cy, rr, a0, a1); ctx.stroke();
      }
    } else if (ir === "solid") {
      if (rimIntervals.length === 0 && !hasHole) {
        ctx.lineWidth = bandW * 0.78 * pxPerMm;
        ctx.beginPath(); ctx.arc(cx, cy, rr, 0, Math.PI * 2); ctx.stroke();
      } else {
        // Draw solid ring cleanly only inside non-blocked arcs
        ctx.lineWidth = bandW * 0.78 * pxPerMm;
        for (let deg = 0; deg < 360; deg += 2) {
          if (touchesKeepout(deg + 1, 1.0)) continue;
          const a0 = ((deg - 90) * Math.PI) / 180;
          const a1 = ((deg + 2.4 - 90) * Math.PI) / 180;
          ctx.beginPath(); ctx.arc(cx, cy, rr, a0, a1); ctx.stroke();
        }
      }
    }
    ctx.restore();
  }

  // Inner hole cutout
  if (state.spec.hole_style === "inner_hole") {
    const hy = toY(hyMm);
    ctx.beginPath(); ctx.arc(cx, hy, (state.spec.hole_diameter_mm || 3.6) * 0.5 * pxPerMm, 0, Math.PI * 2);
    ctx.fillStyle = "#0B2D24"; ctx.fill();
  }

  // Render face items (reverse order = exact 3D boolean priority!)
  const face = getFace(faceKey);
  const visItems = face.items.filter((x) => x.visible !== false);
  for (let idx = visItems.length - 1; idx >= 0; idx--) {
    const it = visItems[idx];
    const comp = getItemCompiled(it);
    for (let li = comp.length - 1; li >= 0; li--) {
      const lr = comp[li];
      ctx.fillStyle = pal[lr.slot] || pal[0];
      (lr.paths || []).forEach((p) => { drawPolyPath(ctx, p, toX, toY); ctx.fill("evenodd"); });
    }
  }
  ctx.restore();

  // Subtle top bevel sheen
  ctx.beginPath(); ctx.arc(cx, cy, R - 1, 0, Math.PI * 2);
  ctx.strokeStyle = "rgba(255,255,255,0.20)"; ctx.lineWidth = 1.6; ctx.stroke();

  if (overrideSize) { ctx.restore(); return; }

  // Faint dashed outline for hidden items
  face.items.filter((x) => x.visible === false).forEach((it) => {
    const bb = computeBBox(getItemCompiled(it));
    if (!bb) return;
    ctx.save();
    ctx.setLineDash([4, 4]); ctx.strokeStyle = "rgba(255,255,255,0.35)"; ctx.lineWidth = 1;
    ctx.strokeRect(toX(bb.minX), toY(bb.maxY), bb.w * pxPerMm, bb.h * pxPerMm);
    ctx.restore();
  });

  // 1-Yuan Coin reference ring (Ø25mm)
  if (state.showCoinRef) {
    ctx.save();
    ctx.setLineDash([5, 4]); ctx.strokeStyle = "rgba(226,193,116,0.75)"; ctx.lineWidth = 1.5;
    ctx.beginPath(); ctx.arc(cx, cy, 12.5 * pxPerMm, 0, Math.PI * 2); ctx.stroke();
    ctx.fillStyle = "rgba(226,193,116,0.88)"; ctx.font = "600 12px 'ChipHarmony', sans-serif";
    ctx.textAlign = "center"; ctx.fillText("1 元硬币 Ø25mm", cx, cy + 12.5 * pxPerMm + 16);
    ctx.restore();
  }

  // Safe zone ring (ONLY shown while dragging!)
  if (state.drag2d) {
    const safeR = (state.stats?.safe_graphic_radius_mm || (rInMm - 0.8)) * pxPerMm;
    ctx.save();
    ctx.setLineDash([4, 4]); ctx.strokeStyle = "rgba(226,193,116,0.5)"; ctx.lineWidth = 1.2;
    ctx.beginPath(); ctx.arc(cx, cy, safeR, 0, Math.PI * 2); ctx.stroke();
    ctx.restore();

    if (state.snapLines.x) {
      ctx.save(); ctx.strokeStyle = "rgba(226,193,116,0.7)"; ctx.lineWidth = 1;
      ctx.beginPath(); ctx.moveTo(cx, cy - R - 20); ctx.lineTo(cx, cy + R + 20); ctx.stroke(); ctx.restore();
    }
    if (state.snapLines.y) {
      ctx.save(); ctx.strokeStyle = "rgba(226,193,116,0.7)"; ctx.lineWidth = 1;
      ctx.beginPath(); ctx.moveTo(cx - R - 20, cy); ctx.lineTo(cx + R + 20, cy); ctx.stroke(); ctx.restore();
    }
  }

  // Hover highlight from element strip
  if (state.hoverItemId && state.hoverItemId !== face.selectedId) {
    const hIt = face.items.find((x) => x.id === state.hoverItemId);
    const bb = hIt ? computeBBox(getItemCompiled(hIt)) : null;
    if (bb) {
      ctx.save(); ctx.strokeStyle = "rgba(226,193,116,0.8)"; ctx.lineWidth = 1.5;
      ctx.strokeRect(toX(bb.minX) - 4, toY(bb.maxY) - 4, bb.w * pxPerMm + 8, bb.h * pxPerMm + 8);
      ctx.restore();
    }
  }

  // Selection box + 4 corner handles + rotation knob + floating inline toolbar
  const sel = getSelectedItem(faceKey);
  const inlineBar = $("#inlineElemBar");
  if (sel && sel.visible !== false && !state.expanded3D) {
    const bb = computeBBox(getItemCompiled(sel));
    if (bb) {
      const x0 = toX(bb.minX) - 5, y0 = toY(bb.maxY) - 5;
      const bw = bb.w * pxPerMm + 10, bh = bb.h * pxPerMm + 10;
      ctx.save();
      ctx.strokeStyle = "#E2C174"; ctx.lineWidth = 1.6;
      ctx.setLineDash([5, 3]); ctx.strokeRect(x0, y0, bw, bh); ctx.setLineDash([]);
      [[x0, y0], [x0 + bw, y0], [x0 + bw, y0 + bh], [x0, y0 + bh]].forEach(([hx, hy]) => {
        ctx.beginPath(); ctx.arc(hx, hy, 5.5, 0, Math.PI * 2);
        ctx.fillStyle = "#FFFFFF"; ctx.fill();
        ctx.strokeStyle = "#B8873B"; ctx.lineWidth = 2; ctx.stroke();
      });
      // Top rotation handle
      const rx = x0 + bw * 0.5, ry = y0 - 20;
      ctx.beginPath(); ctx.moveTo(rx, y0); ctx.lineTo(rx, ry); ctx.strokeStyle = "#E2C174"; ctx.lineWidth = 1.4; ctx.stroke();
      ctx.beginPath(); ctx.arc(rx, ry, 5.5, 0, Math.PI * 2); ctx.fillStyle = "#B8873B"; ctx.fill();
      ctx.restore();

      inlineBar.classList.remove("hidden");
      inlineBar.style.left = `${Math.max(158, Math.min(w - 158, rx))}px`;
      inlineBar.style.top = `${Math.max(54, y0 - 30)}px`;
      const colorDots = $("#ibColorDots");
      const curSlot = sel.layersRaw?.[0]?.slot ?? 0;
      const palKey = pal.join(",") + "|" + curSlot + "|" + sel.id;
      if (colorDots.dataset.key !== palKey) {
        colorDots.dataset.key = palKey;
        colorDots.innerHTML = pal.map((c, idx) => `<button class="mini-color-dot ${idx === curSlot ? "active" : ""}" style="background:${c}" data-cslot="${idx}" title="换成「${swatchName(c)}」" type="button"></button>`).join("");
        colorDots.querySelectorAll(".mini-color-dot").forEach((btn) => {
          btn.onclick = (ev) => {
            ev.stopPropagation();
            const target = getSelectedItem();
            if (!target) return;
            const ns = Number(btn.dataset.cslot);
            (target.layersRaw || []).forEach((lr) => { lr.slot = ns; });
            colorDots.dataset.key = "";
            pushHistory(); renderFaceItemsUI(); renderStep3UI(); draw2D(); scheduleRegenerate(40);
            toast(`已换色：${swatchName(pal[ns])}`);
          };
        });
      }
      const warpBtn = $("#ibWarp"), warpSep = $("#ibWarpSep");
      const canWarp = sel.type !== "qr";
      warpBtn.classList.toggle("hidden", !canWarp);
      warpSep.classList.toggle("hidden", !canWarp);
      if (canWarp) {
        const curMode = sel.type === "text" ? (sel.meta?.mode || "straight") : (sel.warp || "straight");
        $("#ibWarpLabel").textContent = WARP_LABELS[curMode] || "横排";
        warpBtn.classList.toggle("active", curMode !== "straight");
      }
    } else inlineBar.classList.add("hidden");
  } else inlineBar.classList.add("hidden");

  // Printability markers — keep artwork clean while editing; show on Step 4 or when user toggles issue chip!
  const rep = state.printability?.[faceKey];
  if ((state.step === 4 || state.showMarkers) && rep && Array.isArray(rep.markers)) {
    rep.markers.forEach((mk) => {
      ctx.save();
      ctx.beginPath(); ctx.arc(toX(mk.x), toY(mk.y), Math.max(5, mk.r * pxPerMm), 0, Math.PI * 2);
      ctx.fillStyle = mk.level === "fail" ? "rgba(184,58,58,0.28)" : "rgba(184,135,59,0.28)";
      ctx.fill();
      ctx.strokeStyle = mk.level === "fail" ? "#E05555" : "#E5B44C";
      ctx.lineWidth = 1.6; ctx.stroke();
      ctx.restore();
    });
  }

  // Empty prompt
  $("#emptyFacePrompt").classList.toggle("hidden", face.items.length > 0 || state.expanded3D);

  // Sync Mini Flip Chip showing the OTHER face!
  const other = faceKey === "front" ? "back" : "front";
  drawChipOnCanvas($("#flipChipMini"), other, 64);
  $("#flipChipLabel").textContent = faceKey === "front" ? "翻到背面" : "翻回正面";

  ctx.restore();
}

const draw2D = () => drawChipOnCanvas($("#canvas2d"), state.activeFace);

/* ---- 2D Drag, Corner Scale, Rotate & Snap ---- */
function bind2DInteractions() {
  const cvs = $("#canvas2d");
  cvs.addEventListener("mousedown", (e) => {
    const face = getFace();
    const m = getChipMetrics2D(cvs);
    const rect = cvs.getBoundingClientRect();
    const sx = e.clientX - rect.left, sy = e.clientY - rect.top;
    const wx = (sx - m.cx) / m.pxPerMm, wy = (m.cy - sy) / m.pxPerMm;

    const sel = getSelectedItem();
    if (sel && sel.visible !== false) {
      const bb = computeBBox(getItemCompiled(sel));
      if (bb) {
        const x0 = m.toX(bb.minX) - 5, y0 = m.toY(bb.maxY) - 5;
        const bw = bb.w * m.pxPerMm + 10, bh = bb.h * m.pxPerMm + 10;
        if (Math.hypot(sx - (x0 + bw * 0.5), sy - (y0 - 20)) <= 11) {
          state.drag2d = { mode: "rotate", item: sel, startAng: Math.atan2(wy - sel.transform.y, wx - sel.transform.x), baseRot: sel.transform.rotateDeg || 0 };
          return;
        }
        const corners = [[x0, y0], [x0 + bw, y0], [x0 + bw, y0 + bh], [x0, y0 + bh]];
        if (corners.some(([hx, hy]) => Math.hypot(sx - hx, sy - hy) <= 11)) {
          state.drag2d = { mode: "scale", item: sel, baseScale: sel.transform.scale || 1, startDist: Math.max(1, Math.hypot(wx - sel.transform.x, wy - sel.transform.y)) };
          return;
        }
      }
    }

    // Hit test items top-most first
    for (let i = face.items.length - 1; i >= 0; i--) {
      const it = face.items[i];
      if (it.visible === false) continue;
      const bb = computeBBox(getItemCompiled(it));
      if (bb && wx >= bb.minX - 1.2 && wx <= bb.maxX + 1.2 && wy >= bb.minY - 1.2 && wy <= bb.maxY + 1.2) {
        face.selectedId = it.id;
        state.drag2d = { mode: "move", item: it, startX: wx, startY: wy, baseX: it.transform.x || 0, baseY: it.transform.y || 0 };
        renderFaceItemsUI();
        draw2D();
        return;
      }
    }
    face.selectedId = null;
    renderFaceItemsUI();
    draw2D();
  });

  window.addEventListener("mousemove", (e) => {
    if (!state.drag2d) return;
    const d = state.drag2d;
    const m = getChipMetrics2D(cvs);
    const rect = cvs.getBoundingClientRect();
    const wx = (e.clientX - rect.left - m.cx) / m.pxPerMm;
    const wy = (m.cy - (e.clientY - rect.top)) / m.pxPerMm;
    if (d.mode === "move") {
      let nx = d.baseX + (wx - d.startX);
      let ny = d.baseY + (wy - d.startY);
      state.snapLines.x = false; state.snapLines.y = false;
      if (!e.shiftKey) {
        if (Math.abs(nx) < 0.7) { nx = 0; state.snapLines.x = true; }
        if (Math.abs(ny) < 0.7) { ny = 0; state.snapLines.y = true; }
      }
      d.item.transform.x = +Math.max(-14, Math.min(14, nx)).toFixed(2);
      d.item.transform.y = +Math.max(-14, Math.min(14, ny)).toFixed(2);
    } else if (d.mode === "scale") {
      const dist = Math.max(0.5, Math.hypot(wx - d.item.transform.x, wy - d.item.transform.y));
      d.item.transform.scale = +Math.max(0.25, Math.min(2.6, d.baseScale * (dist / d.startDist))).toFixed(2);
    } else if (d.mode === "rotate") {
      const ang = Math.atan2(wy - d.item.transform.y, wx - d.item.transform.x);
      let rot = d.baseRot - ((ang - d.startAng) * 180) / Math.PI;
      if (!e.shiftKey) {
        const snap = Math.round(rot / 15) * 15;
        if (Math.abs(rot - snap) < 4) rot = snap;
      }
      d.item.transform.rotateDeg = +rot.toFixed(0);
    }
    draw2D();
  });
  window.addEventListener("mouseup", () => {
    if (!state.drag2d) return;
    state.drag2d = null;
    state.snapLines.x = false; state.snapLines.y = false;
    pushHistory();
    scheduleRegenerate(90);
    draw2D();
  });
  cvs.addEventListener("wheel", (e) => {
    const sel = getSelectedItem();
    if (!sel) return;
    e.preventDefault();
    sel.transform.scale = +Math.max(0.25, Math.min(2.6, (sel.transform.scale || 1) + (e.deltaY < 0 ? 0.05 : -0.05))).toFixed(2);
    pushHistory();
    draw2D();
    scheduleRegenerate(120);
  }, { passive: false });
}

/* ---- Live 3D PiP + Full-Stage Expandable Viewer ---- */
function ensureViewer3D() {
  if (state.viewer3d) return state.viewer3d;
  state.viewer3d = createStudioViewer($("#canvas3d"), {
    printerProfile: state.spec?.printer_profile || "elegoo_cc",
  });
  state.viewer3d.setAutoSpin(false);
  state.viewer3d.setGridVisible(false);
  state.viewer3d.animateCameraTo(0.32, 0.78, 112, [0, 0, 1.5], 1);
  return state.viewer3d;
}

function uploadMeshesTo3D(meshes, centers = null) {
  ensureViewer3D();
  state.viewer3d.setBedPrinter(state.spec?.printer_profile || "elegoo_cc");
  state.viewer3d.setShadowFootprints(centers || state.stats?.chip_centers || [[0, 0, (state.spec?.diameter_mm || 40) * 0.5]]);
  state.viewer3d.setFinishStyle(state.spec?.finish_style || "matte");
  state.viewer3d.clearMeshes();
  meshes.forEach((m) => {
    state.viewer3d.setMesh(m.name, m.buffer, {
      color: hexToRgb01(m.color),
      material: { spec: 0.22, shine: 32, rim: 0.12, alpha: 1.0 },
      visible: true,
    });
  });
  state.viewer3d.setGridVisible(state.showBedIn3D);
  state.viewer3d.render();
}

function set3DCam(mode) {
  ensureViewer3D();
  const cnt = state.spec.plate_count || 1;
  const dist = cnt === 1 ? 86 : cnt <= 4 ? 165 : cnt <= 9 ? 235 : 285;
  if (mode === "front") state.viewer3d.animateCameraTo(0.0, 1.44, dist, [0, 0, 1.5], 280);
  else if (mode === "back") state.viewer3d.animateCameraTo(0.0, -1.44, dist, [0, 0, 1.5], 280);
  else state.viewer3d.animateCameraTo(0.45, 0.78, dist, [0, 0, 1.5], 280);
  ["#camIsoBtn", "#camFrontBtn", "#camBackBtn"].forEach((s) => $(s).classList.remove("active"));
  $(mode === "front" ? "#camFrontBtn" : mode === "back" ? "#camBackBtn" : "#camIsoBtn").classList.add("active");
}

function scheduleRegenerate(delay = 110) {
  clearTimeout(state.regenTimer);
  state.regenTimer = setTimeout(regenerateModel, delay);
}

async function regenerateModel() {
  const seq = ++state.genSeq;
  $("#pipSpinner").classList.remove("hidden");
  try {
    const buf = await apiPostBinary("generate", buildPayloadSpec());
    if (seq !== state.genSeq) return;
    const dv = new DataView(buf);
    const jsonLen = dv.getUint32(0, true);
    const meta = JSON.parse(new TextDecoder().decode(new Uint8Array(buf, 4, jsonLen)));
    const meshes = [];
    let off = 4 + jsonLen;
    for (const p of meta.parts || []) {
      const partBuf = buf.slice(off, off + p.byteLength);
      off += p.byteLength;
      if (p.tris > 0) meshes.push({ name: p.name, color: p.color, buffer: partBuf });
    }
    state.stats = meta.stats;
    state.printability = meta.printability;
    state.last3dMeshes = meshes;
    updateStatsUI();
    draw2D();
    uploadMeshesTo3D(meshes, meta.stats?.chip_centers || null);
  } catch (err) {
    toast(err.message || "服务未连接，请检查启动脚本");
  } finally {
    if (seq === state.genSeq) $("#pipSpinner").classList.add("hidden");
  }
}

/* ---- Stats, Printability & Honest Rim Comparison ---- */
function updateStatsUI() {
  const st = state.stats, pr = state.printability;
  if (!st) return;
  const est = st.print_estimate || {};
  const minTxt = est.estimated_minutes != null ? `${Math.max(1, Math.round(est.estimated_minutes))} 分` : "--";
  $("#expTime").textContent = minTxt;
  $("#expSwap").textContent = `${est.swap_count ?? 0} 次`;
  $("#expWeight").textContent = est.single_chip_g ? `${est.single_chip_g} g` : "--";
  $("#expWasteNote").textContent = `预计冲料废料 ${est.flush_waste_g ?? 0}g（单枚约 ${est.per_chip_waste_g ?? 0}g）· 以切片软件为准`;
  if (est.eco_swaps !== undefined && est.full_swaps !== undefined) {
    $("#ecoSwapHint").textContent = `一体防碎 · ${est.eco_swaps}次换色`;
    $("#fullSwapHint").textContent = `双色贯穿 · ${est.full_swaps}次换色`;
  }
  const rimTxt = state.spec.rim_mode === "full" ? "燕尾贯穿芯" : "整圈实心芯";
  const edgeTxt = state.spec.edge_profile === "round" ? " · 圆角V槽" : "";
  $("#stageSpecBadge").textContent = `${state.spec.diameter_mm} × ${state.spec.thickness_mm.toFixed(1)} mm${edgeTxt} · ${rimTxt}`;

  if (pr) {
    const issues = ["front", "back"].flatMap((fk) => (pr[fk]?.checks || []).filter((c) => c.level !== "pass"));
    const chip = $("#issueChipBtn");
    chip.classList.toggle("hidden", issues.length === 0);
    chip.className = `issue-chip ${pr.status}${issues.length === 0 ? " hidden" : ""}`;
    $("#issueChipText").textContent = `${issues.length} 处提醒`;

    const box = $("#checkSummaryBox");
    box.className = `check-compact ${pr.status}`;
    $("#checkSummaryText").textContent = pr.status === "pass" ? "可以直接打印" : pr.status === "warn" ? `有 ${issues.length} 处细节提醒` : `有 ${issues.length} 处需调整`;
    $("#btnOptimizeAll").classList.toggle("hidden", !issues.some((c) => c.fix));
  }

  // Internal cavity alert (NFC / Magnet / 1-Yuan Coin!)
  const cm = st.cavity_mode || "none";
  const card = $("#cavityAlertCard");
  if (cm !== "none" && st.nfc_pause_z_mm) {
    const nm = cm === "coin" ? "1 元硬币" : cm === "nfc" ? "NFC 贴纸" : "磁铁";
    const warn = cm === "magnet" ? "注意儿童误吞风险。" : cm === "coin" ? "仅作配重，请勿流通。" : "";
    card.classList.remove("hidden");
    card.innerHTML = `<div class="cavity-alert-head"><span>第 ${st.nfc_pause_layer} 层（Z=${st.nfc_pause_z_mm}mm）暂停放入${nm}</span></div><div>槽位 Ø${st.cavity_diameter_mm}×${st.cavity_height_mm}mm，已自动写入暂停指令。${warn}</div>`;
  } else card.classList.add("hidden");

  // Similar color warning
  const sim = st.similar_color_pairs || [];
  const simEl = $("#similarColorWarn");
  if (sim.length > 0) {
    simEl.classList.remove("hidden");
    simEl.innerHTML = `<span>「${swatchName(sim[0].color_a)}」与「${swatchName(sim[0].color_b)}」过于接近</span><button class="link-btn" id="btnMergeSim" type="button">合并</button>`;
    $("#btnMergeSim").onclick = () => {
      const a = sim[0].slot_a, b = sim[0].slot_b;
      state.spec.palette[b] = state.spec.palette[a];
      pushHistory(); syncAllUI(); scheduleRegenerate(40); toast("已统一相近颜色");
    };
  } else simEl.classList.add("hidden");
}

/* ---- Render UI Sections ---- */
function renderStep1UI() {
  const tg = $("#templateGrid");
  tg.innerHTML = TEMPLATE_DEFS.map((t) => `<button class="tpl-card ${state.activeTemplate === t.id ? "active" : ""}" data-tpl="${t.id}" type="button"><canvas width="116" height="116"></canvas><span>${t.name}</span></button>`).join("");
  tg.querySelectorAll(".tpl-card").forEach((btn) => {
    const t = TEMPLATE_DEFS.find((x) => x.id === btn.dataset.tpl);
    const p = (state.presets.classic_palettes || []).find((x) => x.id === t.paletteId) || state.presets.classic_palettes[0];
    drawMiniChip(btn.querySelector("canvas"), { colors: p.colors, slots: t.slots || p.slots, rim: t.rim, ring: t.ring, hole: t.hole, groove: Boolean(t.groove), label: t.thumbTxt || t.text.slice(0, 2) });
    btn.onclick = () => applyTemplate(t.id);
  });

  const sg = $("#sizePresetGrid");
  sg.innerHTML = (state.presets.size_presets || []).map((s) => `<button class="pill-btn ${Math.abs(state.spec.diameter_mm - s.diameter_mm) < 0.5 ? "active" : ""}" data-sz="${s.id}" type="button">${s.name}</button>`).join("");
  sg.querySelectorAll(".pill-btn").forEach((b) => {
    b.onclick = () => {
      const sz = state.presets.size_presets.find((x) => x.id === b.dataset.sz);
      state.spec.diameter_mm = sz.diameter_mm;
      state.spec.thickness_mm = sz.thickness_mm;
      pushHistory(); renderStep1UI(); draw2D(); scheduleRegenerate(60);
    };
  });

  $$("#rimModeGrid .mode-card").forEach((b) => {
    b.classList.toggle("active", b.dataset.rmode === (state.spec.rim_mode || "eco"));
    b.onclick = () => {
      state.spec.rim_mode = b.dataset.rmode;
      pushHistory(); renderStep1UI(); scheduleRegenerate(60);
    };
  });

  $$("#edgeProfileGrid .pill-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.ep === (state.spec.edge_profile || "chamfer"));
    b.onclick = () => {
      const isRound = b.dataset.ep === "round";
      state.spec.edge_profile = b.dataset.ep;
      state.spec.chamfer_mm = isRound ? 0.6 : 0.4;
      state.spec.inner_groove_mm = isRound ? 0.5 : 0.0;
      pushHistory(); renderStep1UI(); draw2D(); scheduleRegenerate(60);
    };
  });

  $$("#inlayDepthGrid .pill-btn").forEach((b) => {
    const curD = Number(state.spec.inlay_depth_mm || 0.8);
    b.classList.toggle("active", Math.abs(parseFloat(b.dataset.id) - curD) < 0.15);
    b.onclick = () => {
      state.spec.inlay_depth_mm = parseFloat(b.dataset.id);
      pushHistory(); renderStep1UI(); scheduleRegenerate(60);
    };
  });
}

function renderStep2UI() {
  $("#step2FaceTitle").textContent = state.activeFace === "front" ? "正面图案" : "背面图案";
  const ig = $("#iconLibGrid");
  if (!ig.childElementCount) {
    ig.innerHTML = ALL_ICONS.map((ic) => `<button class="icon-cell" data-icon="${ic.id}" title="${ic.name}" type="button">${ic.svg}</button>`).join("");
    ig.querySelectorAll(".icon-cell").forEach((b) => {
      b.onclick = () => {
        const face = getFace();
        const it = makeIconItem(b.dataset.icon);
        const sel = getSelectedItem();
        if (!state.iconStackMode && sel && (sel.type === "icon" || sel.type === "image")) {
          it.id = sel.id; it.transform = { ...sel.transform };
          face.items[face.items.indexOf(sel)] = it;
        } else {
          if (face.items.length > 0 && state.iconStackMode) it.transform = { x: 0, y: 2.8, scale: 0.58, rotateDeg: 0 };
          face.items.push(it);
        }
        face.selectedId = it.id;
        pushHistory(); renderFaceItemsUI(); draw2D(); scheduleRegenerate(60);
      };
    });
  }

  const fg = $("#fontPresetGrid");
  fg.innerHTML = (state.presets.font_presets || []).map((f) => `<button class="font-card ${state.textFontId === f.id ? "active" : ""}" data-fid="${f.id}" type="button"><b style="font-family:${f.css}">${f.sample}</b><span>${f.name}</span></button>`).join("");
  fg.querySelectorAll(".font-card").forEach((b) => {
    b.onclick = async () => {
      state.textFontId = b.dataset.fid;
      fg.querySelectorAll(".font-card").forEach((x) => x.classList.toggle("active", x === b));
      const sel = getSelectedItem();
      if (sel?.type === "text" && sel.meta?.text) {
        await addTextItem(state.activeFace, sel.meta.text, sel.meta.mode || state.txtMode, { fontId: state.textFontId, updateItem: sel });
        pushHistory(); draw2D(); scheduleRegenerate(60);
      }
    };
  });
  renderFaceItemsUI();
}

function renderFaceItemsUI() {
  const face = getFace();
  $("#faceItemsCount").textContent = `本面元素 (${face.items.length})`;
  $("#btnClearFaceQuick").classList.toggle("hidden", face.items.length === 0);
  const bar = $("#faceItemsBar");
  const pal = state.spec.palette;
  bar.innerHTML = face.items.map((it) => {
    const col = pal[it.layersRaw?.[0]?.slot ?? 0] || "#888";
    return `<div class="elem-chip ${it.id === face.selectedId ? "active" : ""}" data-id="${it.id}"><i style="background:${col}" data-cycle-color="${it.id}" title="点击切换颜色"></i><span>${it.label}</span><button data-del="${it.id}" type="button" title="删除">×</button></div>`;
  }).join("");
  bar.querySelectorAll("[data-cycle-color]").forEach((dot) => {
    dot.onclick = (e) => {
      e.stopPropagation();
      const target = face.items.find((x) => x.id === dot.dataset.cycleColor);
      if (!target || !target.layersRaw?.length) return;
      const next = ((target.layersRaw[0].slot ?? 0) + 1) % pal.length;
      target.layersRaw.forEach((lr) => { lr.slot = next; });
      pushHistory(); renderFaceItemsUI(); renderStep3UI(); draw2D(); scheduleRegenerate(40);
      toast(`已换色：${swatchName(pal[next])}`);
    };
  });
  bar.querySelectorAll(".elem-chip").forEach((el) => {
    el.onmouseenter = () => { state.hoverItemId = el.dataset.id; draw2D(); };
    el.onmouseleave = () => { state.hoverItemId = null; draw2D(); };
    el.onclick = (e) => {
      if (e.target.dataset.del) return;
      face.selectedId = el.dataset.id;
      const sel = getSelectedItem();
      $("#btnUpdateText").classList.toggle("hidden", sel?.type !== "text");
      if (sel?.type === "text" && sel.meta?.text) $("#txtGraphicInput").value = sel.meta.text;
      renderFaceItemsUI(); draw2D();
    };
  });
  bar.querySelectorAll("[data-del]").forEach((btn) => {
    btn.onclick = () => {
      face.items = face.items.filter((x) => x.id !== btn.dataset.del);
      face.selectedId = face.items[face.items.length - 1]?.id || null;
      pushHistory(); renderFaceItemsUI(); draw2D(); scheduleRegenerate(40);
    };
  });
}

function renderStep3UI() {
  const pg = $("#palettePresetsGrid");
  const curKey = state.spec.palette.join(",");
  pg.innerHTML = (state.presets.classic_palettes || []).map((p) => `<button class="pal-card ${p.colors.join(",") === curKey ? "active" : ""}" data-pid="${p.id}" type="button"><canvas width="92" height="92"></canvas><span>${p.name}</span></button>`).join("");
  pg.querySelectorAll(".pal-card").forEach((b) => {
    const p = state.presets.classic_palettes.find((x) => x.id === b.dataset.pid);
    drawMiniChip(b.querySelector("canvas"), { colors: p.colors, slots: p.slots, rim: state.spec.rim_style, ring: state.spec.inner_ring_style });
    b.onclick = () => {
      state.spec.palette = [...p.colors];
      state.spec.slot_map = { ...state.spec.slot_map, ...p.slots };
      // Re-map graphics so they stay high-contrast against the new base
      ["front", "back"].forEach((fk) => getFace(fk).items.forEach((it) => {
        if (it.type === "text" || it.type === "qr") it.layersRaw[0].slot = highContrastSlot(state.spec.slot_map.base, state.spec.palette);
        else it.layersRaw.forEach((lr) => { lr.slot = Math.min(state.spec.palette.length - 1, lr.slot); });
      }));
      pushHistory(); syncAllUI(); scheduleRegenerate(50);
    };
  });

  const pal = state.spec.palette;
  const parts = [["base", "底盘"], ["core", "中间芯"], ["rim_a", "主边"], ["rim_b", "边条"], ["inner_ring", "刻线"]];
  const pl = $("#partAssignList");
  const frontCur = state.faces.front.items[0]?.layersRaw?.[0]?.slot;
  const backCur = state.faces.back.items[0]?.layersRaw?.[0]?.slot;
  const faceRows = [];
  if (state.faces.front.items.length) faceRows.push(["__front", "正面图案", frontCur]);
  if (state.faces.back.items.length) faceRows.push(["__back", "背面图案", backCur]);
  pl.innerHTML = parts.map(([k, lbl]) => `
    <div class="part-assign-row">
      <span>${lbl}</span>
      <div class="slot-dots">
        ${pal.map((c, idx) => `<button class="slot-dot-pick ${state.spec.slot_map[k] === idx ? "active" : ""}" style="background:${c}" data-role="${k}" data-idx="${idx}" title="${swatchName(c)}" type="button"></button>`).join("")}
      </div>
    </div>`).join("") + faceRows.map(([k, lbl, cur]) => `
    <div class="part-assign-row">
      <span>${lbl}</span>
      <div class="slot-dots">
        ${pal.map((c, idx) => `<button class="slot-dot-pick ${cur === idx ? "active" : ""}" style="background:${c}" data-face-role="${k}" data-idx="${idx}" title="${swatchName(c)}" type="button"></button>`).join("")}
      </div>
    </div>`).join("");
  pl.querySelectorAll("[data-role]").forEach((b) => {
    b.onclick = () => {
      state.spec.slot_map[b.dataset.role] = Number(b.dataset.idx);
      pushHistory(); renderStep3UI(); draw2D(); scheduleRegenerate(50);
    };
  });
  pl.querySelectorAll("[data-face-role]").forEach((b) => {
    b.onclick = () => {
      const fk = b.dataset.faceRole === "__front" ? "front" : "back";
      const ns = Number(b.dataset.idx);
      getFace(fk).items.forEach((it) => (it.layersRaw || []).forEach((lr) => { lr.slot = ns; }));
      pushHistory(); renderStep3UI(); renderFaceItemsUI(); draw2D(); scheduleRegenerate(50);
    };
  });

  const rg = $("#innerRingGrid");
  rg.innerHTML = (state.presets.inner_ring_styles || []).map((r) => `<button class="pill-btn ${state.spec.inner_ring_style === r.id ? "active" : ""}" data-ir="${r.id}" type="button">${r.name}</button>`).join("");
  rg.querySelectorAll(".pill-btn").forEach((b) => {
    b.onclick = () => { state.spec.inner_ring_style = b.dataset.ir; pushHistory(); renderStep3UI(); draw2D(); scheduleRegenerate(50); };
  });
  $$("#finishModeGrid .pill-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.finish === (state.spec.finish_style || "matte"));
    b.onclick = () => {
      state.spec.finish_style = b.dataset.finish;
      state.viewer3d?.setFinishStyle(state.spec.finish_style);
      renderStep3UI();
    };
  });
}

function renderFilamentBar() {
  const strip = $("#slotStrip");
  const pal = state.spec.palette;
  strip.innerHTML = pal.map((hex, i) => {
    const fg = relLum(hex) > 0.45 ? "#1C1F23" : "#FAF8F3";
    return `<button class="slot-chip" data-slot="${i}" type="button"><span class="slot-chip-dot" style="background:${hex};color:${fg}">${i + 1}</span><span>${swatchName(hex)}</span></button>`;
  }).join("") + (pal.length < 8 ? `<button class="slot-add-btn" id="btnAddSlot" type="button">+ 加颜色</button>` : "");

  strip.querySelectorAll(".slot-chip").forEach((b) => {
    b.onclick = (e) => openSwatchPopover(Number(b.dataset.slot), e.currentTarget);
  });
  const addBtn = $("#btnAddSlot");
  if (addBtn) addBtn.onclick = () => {
    const next = (state.presets.elegoo_swatches || []).find((s) => !pal.includes(s.hex))?.hex || "#224B8A";
    state.spec.palette.push(next);
    pushHistory(); syncAllUI(); scheduleRegenerate(40);
  };
}

function openSwatchPopover(slotIdx, anchorEl) {
  state.editingSlotIdx = slotIdx;
  const pop = $("#swatchPopover");
  pop.classList.remove("hidden");
  const rect = anchorEl.getBoundingClientRect();
  pop.style.left = `${Math.max(12, Math.min(window.innerWidth - 324, rect.left))}px`;
  $("#spTitle").textContent = `修改颜色 ${slotIdx + 1}`;
  $("#spNativeColor").value = state.spec.palette[slotIdx] || "#1F2227";
  $("#spRemoveBtn").classList.toggle("hidden", state.spec.palette.length <= 2);

  const g = $("#spGrid");
  g.innerHTML = (state.presets.elegoo_swatches || []).map((s) => `<button class="sp-item" data-hex="${s.hex}" type="button"><i style="background:${s.hex}"></i><span>${s.name}</span></button>`).join("");
  g.querySelectorAll(".sp-item").forEach((b) => {
    b.onclick = () => {
      state.spec.palette[slotIdx] = b.dataset.hex;
      pop.classList.add("hidden");
      pushHistory(); syncAllUI(); scheduleRegenerate(40);
    };
  });
}

function renderStep4UI() {
  $$("#expPrinterBtns .pill-btn").forEach((b) => b.classList.toggle("active", b.dataset.printer === state.spec.printer_profile));
  $$("#nozzleBtns .pill-btn").forEach((b) => b.classList.toggle("active", Math.abs(parseFloat(b.dataset.nozzle) - state.spec.nozzle_mm) < 0.02));
  $$("#expCountBtns .pill-btn").forEach((b) => b.classList.toggle("active", Number(b.dataset.cnt) === (state.spec.plate_count || 1)));
  $$("#cavityModeBtns .pill-btn").forEach((b) => b.classList.toggle("active", b.dataset.cav === (state.spec.cavity_mode || "none")));
  $$("#holeStyleGrid .pill-btn").forEach((b) => b.classList.toggle("active", b.dataset.hole === (state.spec.hole_style || "none")));
  $$("#backPlateBtns .pill-btn").forEach((b) => b.classList.toggle("active", b.dataset.plate === (state.spec.back_plate_type || "textured_pei")));
  $("#selCraftMode").value = state.spec.craft_mode || "flush";
  const qn = state.plateQueue.length;
  $("#plateQueueCount").textContent = `看混排 (${qn})`;
  $("#btnClearPlateQueue").classList.toggle("hidden", qn === 0);
  $("#btnExportMixedPlate3MF").classList.toggle("hidden", qn === 0);
}

function syncAllUI() {
  renderStep1UI();
  renderStep2UI();
  renderStep3UI();
  renderStep4UI();
  renderFilamentBar();
  draw2D();
}

function gotoStep(n) {
  state.step = n;
  $$(".step-pill").forEach((b) => {
    const sn = Number(b.dataset.step);
    b.classList.toggle("active", sn === n);
    b.classList.toggle("done", sn < n);
  });
  [1, 2, 3, 4].forEach((i) => $(`#stepPane${i}`).classList.toggle("hidden", i !== n));
  if (n === 3) renderStep3UI();
  if (n === 4) { renderStep4UI(); updateStatsUI(); }
}

/* ---- Apply Template (supports 1-click full Scoring Set!) ---- */
async function applyTemplate(tplId) {
  const t = TEMPLATE_DEFS.find((x) => x.id === tplId) || TEMPLATE_DEFS[0];
  state.activeTemplate = t.id;

  if (t.isSet) {
    toast("正在生成 1/5/25/100/500/1000 计分套装...");
    state.plateQueue = [];
    for (const ps of state.presets.chip_set_presets || []) {
      const fPaths = await fetchCrispText(ps.value, "narrow", "straight", 18.0, 9.0);
      const sp = {
        ...structuredClone(state.presets.default_spec),
        diameter_mm: 39.0,
        thickness_mm: 3.4,
        rim_style: "segments",
        rim_mode: "eco",
        inner_ring_style: "dashes",
        hole_style: "none",
        palette: [...ps.colors],
        slot_map: { ...ps.slots },
        front_layers: [{ slot: highContrastSlot(ps.slots.base, ps.colors), paths: fPaths }],
        back_layers: [{ slot: highContrastSlot(ps.slots.base, ps.colors), paths: fPaths }],
      };
      state.plateQueue.push(sp);
    }
    state.spec = structuredClone(state.plateQueue[3]); // Show 100-value black/gold chip in preview
    const txtPaths = await fetchCrispText("100", "narrow", "straight", 18.0, 9.0);
    const valSlot = highContrastSlot(state.spec.slot_map.base, state.spec.palette);
    state.faces = {
      front: { items: [{ id: uid("txt"), type: "text", label: "100", layersRaw: [{ slot: valSlot, label: "100", paths: txtPaths }], meta: { kind: "text", text: "100", font: "narrow", mode: "straight" }, transform: defaultTf(), visible: true }], selectedId: null },
      back: { items: [{ id: uid("txt"), type: "text", label: "100", layersRaw: [{ slot: valSlot, label: "100", paths: txtPaths }], meta: { kind: "text", text: "100", font: "narrow", mode: "straight" }, transform: defaultTf(), visible: true }], selectedId: null },
    };
    pushHistory(); syncAllUI(); gotoStep(4);
    await previewMixedPlate();
    return;
  }

  const palObj = (state.presets.classic_palettes || []).find((x) => x.id === t.paletteId) || state.presets.classic_palettes[0];
  state.spec.rim_style = t.rim;
  state.spec.rim_count = t.rimCount;
  state.spec.rim_width_mm = t.rimWidth ?? 4.2;
  state.spec.inner_ring_style = t.ring;
  state.spec.hole_style = t.hole;
  state.spec.hole_diameter_mm = t.holeD ?? 3.6;
  state.spec.edge_profile = t.edgeProfile ?? "chamfer";
  state.spec.chamfer_mm = t.chamfer ?? 0.4;
  state.spec.inner_groove_mm = t.groove ?? 0.0;
  state.spec.inlay_depth_mm = t.inlayDepth ?? 0.8;
  state.spec.palette = [...palObj.colors];
  state.spec.slot_map = { ...state.spec.slot_map, ...(t.slots || palObj.slots) };
  state.spec.plate_count = 1;

  state.faces.front = { items: [], selectedId: null };
  state.faces.back = { items: [], selectedId: null };
  const frontSlot = t.rim === "five_band" ? (state.spec.slot_map.inner_ring ?? 1) : highContrastSlot(state.spec.slot_map.base, state.spec.palette);
  if (t.icon) state.faces.front.items.push(makeIconItem(t.icon, frontSlot));
  if (t.text) await addTextItem("front", t.text, "straight", { fontId: "harmony", wMm: 22.0, allowWasmLazy: false });
  if (state.faces.front.items.length > 1) autoArrangeFace("front");
  if (t.backQr) addQrItem("back", "https://elegoo.com", "square");
  else if (t.backText) await addTextItem("back", t.backText, "straight", { fontId: "harmony", wMm: 22.0, allowWasmLazy: false });
  else if (t.backIcon) state.faces.back.items.push(makeIconItem(t.backIcon, highContrastSlot(state.spec.slot_map.base, state.spec.palette)));
  else if (t.icon) state.faces.back.items.push(makeIconItem(t.icon, highContrastSlot(state.spec.slot_map.base, state.spec.palette)));
  state.faces.front.selectedId = null;
  state.faces.back.selectedId = null;

  pushHistory(); syncAllUI(); scheduleRegenerate(40);
}

/* ---- Image Vectorize + Pre-Confirm Color Strip ---- */
function applyVectorizedImage(label = "上传图片") {
  const vi = state.vecImage;
  if (!vi.imageData) return;
  const res = vectorizeImageData(vi.imageData, {
    mode: vi.mode, maxColors: vi.maxColors, smoothLevel: 1, detailLevel: 3, removeBg: vi.removeBg, bgPickRgb: vi.bgPickRgb, targetSizeMm: 24.0,
  });
  const pv = $("#vecOutPreview"), pctx = pv.getContext("2d");
  pctx.clearRect(0, 0, pv.width, pv.height);
  const toX = (x) => pv.width * 0.5 + x * 4.4, toY = (y) => pv.height * 0.5 - y * 4.4;
  for (let i = res.layers.length - 1; i >= 0; i--) {
    pctx.fillStyle = res.layers[i].color;
    (res.layers[i].paths || []).forEach((p) => { drawPolyPath(pctx, p, toX, toY); pctx.fill("evenodd"); });
  }

  let newPal = [snapToRealFilament(res.bgColor || "#F4F2EC")];
  const layerSlots = res.layers.map((lr) => {
    const snapped = snapToRealFilament(lr.color);
    const match = newPal.findIndex((p) => {
      const [r1, g1, b1] = hexToRgb(p), [r2, g2, b2] = hexToRgb(snapped);
      return Math.hypot(r1 - r2, g1 - g2, b1 - b2) < 28;
    });
    if (match >= 0) return match;
    if (newPal.length < 8) { newPal.push(snapped); return newPal.length - 1; }
    return nearestSlot(snapped, newPal);
  });
  if (vi.mode === "color" && res.layers.length >= 2) {
    state.spec.palette = newPal;
    const dark = nearestSlot("#1F2227", newPal);
    state.spec.slot_map = { ...state.spec.slot_map, base: 0, core: 0, rim_a: dark, rim_b: layerSlots.find((s) => s !== 0 && s !== dark) ?? dark, inner_ring: 0 };
  }
  const layersRaw = res.layers.map((lr, i) => ({
    slot: vi.mode === "color" ? layerSlots[i] : highContrastSlot(state.spec.slot_map.base, state.spec.palette),
    label: `色${i + 1}`,
    paths: lr.paths,
  }));

  const face = getFace();
  const prev = face.items.find((x) => x.type === "image" || x.type === "icon");
  const item = { id: prev ? prev.id : uid("img"), type: "image", label, layersRaw, meta: { kind: "image", mode: vi.mode }, transform: prev ? { ...prev.transform } : defaultTf(), visible: true };
  if (prev) {
    face.items[face.items.indexOf(prev)] = item;
  } else {
    face.items.push(item);
  }
  // Put image underneath text if coexisting, and keep contrast clean!
  const textItems = face.items.filter((x) => x.type === "text");
  if (textItems.length && face.items.length === 2) {
    const contrastSlot = highContrastSlot(state.spec.slot_map.base, state.spec.palette);
    textItems.forEach((t) => { if (t.layersRaw?.[0]) t.layersRaw[0].slot = contrastSlot; });
    autoArrangeFace(state.activeFace);
  }
  face.selectedId = item.id;

  // Render pre-confirm color confirmation strip
  const cs = $("#vecColorConfirmStrip");
  cs.innerHTML = layersRaw.map((lr, idx) => `<button class="vec-swatch-chip" data-lidx="${idx}" type="button" title="点击切换该色块所用颜色"><i style="background:${state.spec.palette[lr.slot]}"></i><span>色 ${idx + 1}</span></button>`).join("");
  cs.querySelectorAll(".vec-swatch-chip").forEach((b) => {
    b.onclick = () => {
      const idx = Number(b.dataset.lidx);
      item.layersRaw[idx].slot = (item.layersRaw[idx].slot + 1) % state.spec.palette.length;
      b.querySelector("i").style.background = state.spec.palette[item.layersRaw[idx].slot];
      pushHistory(); draw2D(); scheduleRegenerate(50);
    };
  });

  pushHistory(); renderFilamentBar(); renderFaceItemsUI(); draw2D(); scheduleRegenerate(60);
}

async function handleFileDrop(file) {
  if (!file) return;
  const low = file.name.toLowerCase();
  if (low.endsWith(".3mf")) {
    try {
      const ab = await file.arrayBuffer();
      const b64 = btoa(String.fromCharCode(...new Uint8Array(ab)));
      const data = await apiPostJson("extract-3mf-recipe", { data_b64: b64 });
      state.spec = { ...state.presets.default_spec, ...data.recipe.spec };
      state.faces = data.recipe.faces;
      pushHistory(); syncAllUI(); scheduleRegenerate(40); toast("已还原 3MF 设计");
    } catch (err) { toast(err.message); }
    return;
  }
  if (low.endsWith(".json")) {
    try {
      const data = JSON.parse(await file.text());
      state.spec = { ...state.presets.default_spec, ...(data.spec || {}) };
      if (data.faces) state.faces = data.faces;
      pushHistory(); syncAllUI(); scheduleRegenerate(40); toast("已载入配方");
    } catch { toast("配方格式有误"); }
    return;
  }
  try {
    const url = low.endsWith(".svg") ? URL.createObjectURL(new Blob([await file.text()], { type: "image/svg+xml" })) : await new Promise((r, rej) => { const fr = new FileReader(); fr.onload = () => r(fr.result); fr.onerror = rej; fr.readAsDataURL(file); });
    const loaded = await loadImageToCanvas(url, 640);
    state.vecImage = { ...state.vecImage, imageData: loaded.imageData, width: loaded.width, height: loaded.height, bgPickRgb: null };
    $("#vecSrcPreview").src = loaded.canvas.toDataURL("image/png");
    $("#vecControlsWrap").classList.remove("hidden");
    gotoStep(2);
    $$(".sub-tab").forEach((b) => b.classList.toggle("active", b.dataset.src === "upload"));
    ["Icon", "Upload", "Text", "Qr"].forEach((k) => $(`#srcPanel${k}`).classList.toggle("hidden", k !== "Upload"));
    applyVectorizedImage(file.name.replace(/\.[^.]+$/, "").slice(0, 8));
  } catch { toast("图片读取失败，请换一张 5MB 以内的 PNG/JPG"); }
}

/* ---- Export + Showcase Card + Mixed Plate ---- */
async function previewMixedPlate() {
  if (!state.plateQueue.length) return toast("请先点「+ 加入这枚」");
  $("#pip3DWrap").classList.add("expanded");
  state.expanded3D = true;
  state.showBedIn3D = true;
  $("#toggleBedBtn").classList.add("active");
  $("#pipSpinner").classList.remove("hidden");
  try {
    const buf = await apiPostBinary("generate-plate", { chips: state.plateQueue, printer_profile: state.spec.printer_profile });
    const dv = new DataView(buf);
    const jsonLen = dv.getUint32(0, true);
    const meta = JSON.parse(new TextDecoder().decode(new Uint8Array(buf, 4, jsonLen)));
    const meshes = [];
    let off = 4 + jsonLen;
    for (const p of meta.parts || []) {
      const partBuf = buf.slice(off, off + p.byteLength);
      off += p.byteLength;
      if (p.tris > 0) meshes.push({ name: p.name, color: p.color, buffer: partBuf });
    }
    uploadMeshesTo3D(meshes, meta.stats?.chip_centers || null);
    const n = state.plateQueue.length;
    state.viewer3d.animateCameraTo(0.35, 0.9, n <= 4 ? 170 : n <= 9 ? 240 : 295, [0, 0, 1.5], 340);
    toast(`已生成 ${n} 枚混排整盘`);
  } catch { toast("整盘预览失败"); }
  finally { $("#pipSpinner").classList.add("hidden"); }
}

function captureThumbnailPngB64() {
  try {
    const off = document.createElement("canvas");
    off.width = 512; off.height = 512;
    const ctx = off.getContext("2d");
    // Solid light studio backdrop so dark/black chips pop crisply in Windows Explorer & slicers!
    const bg = ctx.createRadialGradient(256, 236, 40, 256, 256, 360);
    bg.addColorStop(0, "#FFFFFF");
    bg.addColorStop(1, "#E5E0D5");
    ctx.fillStyle = bg;
    ctx.fillRect(0, 0, 512, 512);
    const chip = document.createElement("canvas");
    chip.width = 512; chip.height = 512;
    drawChipOnCanvas(chip, "front", 512);
    ctx.save();
    ctx.shadowColor = "rgba(0,0,0,0.20)";
    ctx.shadowBlur = 24;
    ctx.shadowOffsetY = 10;
    ctx.drawImage(chip, 0, 0);
    ctx.restore();
    return off.toDataURL("image/png");
  } catch { return null; }
}

function exportShowcasePng() {
  const url = renderShowcaseCardPng({
    drawFaceFn: (cvs, fk, sz) => drawChipOnCanvas(cvs, fk, sz),
    title: state.faces.front.items.find((x) => x.type === "text")?.label || "自定义多色筹码",
    subtitle: `${state.spec.diameter_mm} × ${state.spec.thickness_mm.toFixed(1)} mm · 筹码工坊`,
    colors: state.spec.palette,
  });
  const a = document.createElement("a");
  a.href = url; a.download = `chip_showcase_${state.spec.diameter_mm}mm.png`; a.click();
  toast("已下载 1080×1080 展示图");
}

async function download3MF() {
  toast("正在打包打印文件...");
  try {
    const payload = {
      ...buildPayloadSpec(),
      thumbnail_png_b64: captureThumbnailPngB64(),
      recipe_json: { app: "chip_studio", spec: state.spec, faces: state.faces },
    };
    const { blob, filename: fname } = await apiDownload("export/3mf", payload, "chip.3mf");
    const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = fname; a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1500);
    // Open Post-Export Completion Modal
    $("#doneFileName").textContent = fname;
    $("#doneColorsRow").innerHTML = state.spec.palette.map((c) => `<span class="vec-swatch-chip"><i style="background:${c}"></i><span>${swatchName(c)}</span></span>`).join("");
    $("#doneModal").classList.remove("hidden");
  } catch (err) { toast(err.message); }
}

async function downloadSTL() {
  toast("正在生成 STL...");
  const { blob, filename } = await apiDownload("export/stl", buildPayloadSpec(), `chip_${state.spec.diameter_mm}mm.stl`);
  const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = filename; a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1500);
}

/* ---- Events ---- */
function bindEvents() {
  $$(".step-pill").forEach((b) => b.onclick = () => gotoStep(Number(b.dataset.step)));
  $$("[data-goto]").forEach((b) => b.onclick = () => gotoStep(Number(b.dataset.goto)));
  $("#btnTopExport").onclick = () => gotoStep(4);
  $("#btnUndo").onclick = doUndo;
  $("#btnRedo").onclick = doRedo;
  $("#btnHelp").onclick = () => $("#helpModal").classList.remove("hidden");
  $("#btnCloseHelp").onclick = $("#btnHelpOk").onclick = () => $("#helpModal").classList.add("hidden");
  $("#btnCloseDone").onclick = $("#btnDoneOk").onclick = () => $("#doneModal").classList.add("hidden");
  $("#btnDoneShowcase").onclick = exportShowcasePng;
  $("#btnResetAll").onclick = async () => {
    localStorage.removeItem(AUTOSAVE_KEY);
    state.activeFace = "front";
    state.plateQueue = [];
    state.vecImage.imageData = null;
    $("#vecControlsWrap")?.classList.add("hidden");
    state.spec = structuredClone(state.presets.default_spec);
    $("#helpModal").classList.add("hidden");
    await applyTemplate("classic_seg");
    gotoStep(1);
    toast("已重置为默认设计（可按 Ctrl+Z 撤销）");
  };

  $("#btnCoinRef").onclick = () => { state.showCoinRef = !state.showCoinRef; $("#btnCoinRef").classList.toggle("active", state.showCoinRef); draw2D(); };
  $("#issueChipBtn").onclick = () => { state.showMarkers = !state.showMarkers; draw2D(); if (state.step !== 4) gotoStep(4); };
  $("#emptyFacePrompt").onclick = () => gotoStep(2);

  // Flip chip
  $("#btnFlipFace").onclick = () => {
    const btn = $("#btnFlipFace");
    btn.classList.add("flipping");
    setTimeout(() => {
      state.activeFace = state.activeFace === "front" ? "back" : "front";
      if ((state.spec.plate_count || 1) <= 1 && state.viewer3d) {
        state.viewer3d.animateCameraTo(0.28, state.activeFace === "back" ? -0.92 : 0.78, 112, [0, 0, 1.5], 320);
      }
      renderStep2UI(); draw2D();
      btn.classList.remove("flipping");
    }, 180);
  };

  // Inline floating toolbar
  const reorder = (dir) => {
    const f = getFace();
    const i = f.items.findIndex((x) => x.id === f.selectedId);
    const j = i + dir;
    if (i >= 0 && j >= 0 && j < f.items.length) { [f.items[i], f.items[j]] = [f.items[j], f.items[i]]; pushHistory(); renderFaceItemsUI(); draw2D(); scheduleRegenerate(40); }
  };
  $("#ibWarp").onclick = async () => {
    const s = getSelectedItem();
    if (!s || s.type === "qr") return;
    if (s.type === "text") {
      const cur = s.meta?.mode || "straight";
      const next = WARP_MODES[(WARP_MODES.indexOf(cur) + 1) % WARP_MODES.length];
      await addTextItem(state.activeFace, s.meta?.text || s.label, next, {
        fontId: s.meta?.font || state.textFontId,
        slot: s.layersRaw?.[0]?.slot,
        updateItem: s,
        transform: { ...s.transform, x: 0, y: 0, rotateDeg: 0 },
      });
      state.txtMode = next;
      $$("#txtModeBtns .pill-btn").forEach((x) => x.classList.toggle("active", x.dataset.tm === next));
      pushHistory(); draw2D(); scheduleRegenerate(40);
      toast(`已切换：${WARP_LABELS[next]}`);
      return;
    }
    const cur = s.warp || "straight";
    const next = WARP_MODES[(WARP_MODES.indexOf(cur) + 1) % WARP_MODES.length];
    s.warp = next;
    s.transform.x = 0; s.transform.y = 0; s.transform.rotateDeg = 0;
    s.transform.scale = 1.0;
    pushHistory(); draw2D(); scheduleRegenerate(40);
    toast(`已切换：${WARP_LABELS[next]}`);
  };
  $("#ibUp").onclick = () => reorder(1);
  $("#ibDown").onclick = () => reorder(-1);
  $("#ibCenter").onclick = () => { const s = getSelectedItem(); if (s) { s.transform.x = 0; s.transform.y = 0; pushHistory(); draw2D(); scheduleRegenerate(40); } };
  $("#ibDup").onclick = () => { const s = getSelectedItem(); if (s) { const c = structuredClone(s); c.id = uid(s.type); c.transform.x += 2; c.transform.y -= 2; getFace().items.push(c); getFace().selectedId = c.id; pushHistory(); renderFaceItemsUI(); draw2D(); scheduleRegenerate(40); } };
  $("#ibDel").onclick = () => { const f = getFace(); f.items = f.items.filter((x) => x.id !== f.selectedId); f.selectedId = f.items[f.items.length - 1]?.id || null; pushHistory(); renderFaceItemsUI(); draw2D(); scheduleRegenerate(40); };

  // Expand / collapse 3D PiP (instant crisp resize — zero low-res stretched frame!)
  $("#btnExpand3D").onclick = () => {
    state.expanded3D = !state.expanded3D;
    $("#pip3DWrap").classList.toggle("expanded", state.expanded3D);
    state.viewer3d?.setAutoSpin(false);
    state.viewer3d?.render();
    requestAnimationFrame(() => state.viewer3d?.render());
    draw2D();
  };
  $("#camIsoBtn").onclick = () => set3DCam("iso");
  $("#camFrontBtn").onclick = () => set3DCam("front");
  $("#camBackBtn").onclick = () => set3DCam("back");
  $("#toggleBedBtn").onclick = () => {
    state.showBedIn3D = !state.showBedIn3D;
    $("#toggleBedBtn").classList.toggle("active", state.showBedIn3D);
    state.viewer3d?.setGridVisible(state.showBedIn3D);
  };
  $("#toggleSilkBtn").onclick = () => {
    state.spec.finish_style = state.spec.finish_style === "silk" ? "matte" : "silk";
    $("#toggleSilkBtn").classList.toggle("active", state.spec.finish_style === "silk");
    state.viewer3d?.setFinishStyle(state.spec.finish_style);
  };
  $("#rngClipZ").oninput = (e) => {
    const v = parseFloat(e.target.value);
    state.viewer3d?.setClipZ(v >= 4.1 ? 999 : v);
  };

  // Step 2 sub-tabs & controls
  $$(".sub-tab").forEach((b) => {
    b.onclick = () => {
      state.activeSrcTab = b.dataset.src;
      $$(".sub-tab").forEach((x) => x.classList.toggle("active", x === b));
      ["icon", "upload", "text", "qr"].forEach((k) => $(`#srcPanel${k[0].toUpperCase() + k.slice(1)}`).classList.toggle("hidden", k !== b.dataset.src));
    };
  });
  $("#btnToggleIconStack").onclick = () => {
    state.iconStackMode = !state.iconStackMode;
    $("#btnToggleIconStack").classList.toggle("active", state.iconStackMode);
    $("#btnToggleIconStack").textContent = state.iconStackMode ? "✓ 叠放中" : "+ 叠放";
  };
  $("#btnCopyToOtherFace").onclick = () => {
    const other = state.activeFace === "front" ? "back" : "front";
    state.faces[other] = { items: structuredClone(getFace().items.map((x) => ({ ...x, id: uid(x.type) }))), selectedId: null };
    pushHistory(); draw2D(); scheduleRegenerate(40); toast("已复制到另一面");
  };
  $("#btnAutoArrange").onclick = () => { autoArrangeFace(state.activeFace); pushHistory(); draw2D(); scheduleRegenerate(40); };
  $("#btnClearFaceQuick").onclick = () => { getFace().items = []; getFace().selectedId = null; pushHistory(); renderFaceItemsUI(); draw2D(); scheduleRegenerate(40); };

  // Image upload, official brand logos & samples
  $("#imgDropzone").onclick = () => $("#imgFileInput").click();
  $("#imgFileInput").onchange = (e) => handleFileDrop(e.target.files[0]);
  $$("[data-brand-logo]").forEach((b) => {
    b.onclick = async () => {
      const url = `./logos/${b.dataset.brandLogo}?v=1`;
      const loaded = await loadImageToCanvas(url, 640);
      state.vecImage = { ...state.vecImage, imageData: loaded.imageData, width: loaded.width, height: loaded.height, mode: "silhouette", removeBg: true, bgPickRgb: null };
      $("#chkVecRemoveBg").checked = true;
      $$("#vecModeBtns .pill-btn").forEach((x) => x.classList.toggle("active", x.dataset.vmode === "silhouette"));
      $("#vecSrcPreview").src = url;
      $("#vecControlsWrap").classList.remove("hidden");
      applyVectorizedImage(b.dataset.logoLabel || "ELEGOO");
    };
  });
  $$("[data-sfilter]").forEach((fb) => {
    fb.onclick = () => {
      const cat = fb.dataset.sfilter;
      $$("[data-sfilter]").forEach((x) => x.classList.toggle("active", x === fb));
      $$("[data-sample]").forEach((card) => {
        card.classList.toggle("hidden", cat !== "all" && card.dataset.scat !== cat);
      });
    };
  });
  $$("[data-sample]").forEach((b) => {
    b.onclick = async () => {
      const url = `./samples/${b.dataset.sample}?v=2`;
      const loaded = await loadImageToCanvas(url, 640);
      state.vecImage = { ...state.vecImage, imageData: loaded.imageData, width: loaded.width, height: loaded.height, mode: "color", removeBg: true, bgPickRgb: null };
      $("#chkVecRemoveBg").checked = true;
      $$("#vecModeBtns .pill-btn").forEach((x) => x.classList.toggle("active", x.dataset.vmode === "color"));
      $("#vecSrcPreview").src = url;
      $("#vecControlsWrap").classList.remove("hidden");
      applyVectorizedImage(b.querySelector("span").textContent);
    };
  });
  $$("#vecModeBtns .pill-btn").forEach((b) => b.onclick = () => {
    state.vecImage.mode = b.dataset.vmode;
    $$("#vecModeBtns .pill-btn").forEach((x) => x.classList.toggle("active", x === b));
    applyVectorizedImage();
  });
  $("#chkVecRemoveBg").onchange = (e) => { state.vecImage.removeBg = e.target.checked; applyVectorizedImage(); };
  $("#btnClearVecPreview").onclick = () => { $("#vecControlsWrap").classList.add("hidden"); };
  $("#btnEyedropper").onclick = () => { state.vecImage.eyedropper = !state.vecImage.eyedropper; $("#btnEyedropper").textContent = state.vecImage.eyedropper ? "点原图" : "吸管"; };
  $("#vecSrcPreview").onclick = (e) => {
    if (!state.vecImage.eyedropper || !state.vecImage.imageData) return;
    const r = e.target.getBoundingClientRect();
    const x = Math.floor(((e.clientX - r.left) / r.width) * state.vecImage.width);
    const y = Math.floor(((e.clientY - r.top) / r.height) * state.vecImage.height);
    const d = state.vecImage.imageData.data, i = (y * state.vecImage.width + x) * 4;
    state.vecImage.bgPickRgb = [d[i], d[i + 1], d[i + 2]];
    state.vecImage.eyedropper = false; $("#btnEyedropper").textContent = "吸管";
    applyVectorizedImage();
  };

  // Text & QR
  $$("#txtModeBtns .pill-btn").forEach((b) => b.onclick = () => { state.txtMode = b.dataset.tm; $$("#txtModeBtns .pill-btn").forEach((x) => x.classList.toggle("active", x === b)); });
  $("#btnApplyText").onclick = async () => {
    await addTextItem(state.activeFace, $("#txtGraphicInput").value, state.txtMode);
    pushHistory(); renderFaceItemsUI(); draw2D(); scheduleRegenerate(40);
  };
  $("#btnUpdateText").onclick = async () => {
    const sel = getSelectedItem();
    if (sel?.type === "text") { await addTextItem(state.activeFace, $("#txtGraphicInput").value, state.txtMode, { updateItem: sel }); pushHistory(); renderFaceItemsUI(); draw2D(); scheduleRegenerate(40); }
  };
  $$("#qrStyleBtns .pill-btn").forEach((b) => b.onclick = () => {
    state.qrStyle = b.dataset.qstyle;
    $$("#qrStyleBtns .pill-btn").forEach((x) => x.classList.toggle("active", x === b));
    if (getFace(state.activeFace).items.some((x) => x.type === "qr")) {
      try { addQrItem(state.activeFace, $("#qrTextInput").value); pushHistory(); renderFaceItemsUI(); draw2D(); scheduleRegenerate(40); }
      catch (err) { toast(err.message); }
    }
  });
  $("#btnApplyQr").onclick = () => {
    try {
      addQrItem(state.activeFace, $("#qrTextInput").value);
      pushHistory(); renderFaceItemsUI(); draw2D(); scheduleRegenerate(40);
      toast("已添加二维码");
    } catch (err) { toast(err.message); }
  };

  // Step 4 print settings
  $$("#expPrinterBtns .pill-btn").forEach((b) => b.onclick = () => { state.spec.printer_profile = b.dataset.printer; state.viewer3d?.setBedPrinter(b.dataset.printer); pushHistory(); renderStep4UI(); scheduleRegenerate(50); });
  $$("#nozzleBtns .pill-btn").forEach((b) => b.onclick = () => { state.spec.nozzle_mm = parseFloat(b.dataset.nozzle); state.spec.layer_height_mm = state.spec.nozzle_mm === 0.2 ? 0.1 : 0.2; pushHistory(); renderStep4UI(); scheduleRegenerate(50); });
  $$("#expCountBtns .pill-btn").forEach((b) => b.onclick = () => { state.spec.plate_count = Number(b.dataset.cnt); state.showBedIn3D = state.spec.plate_count > 1; pushHistory(); renderStep4UI(); scheduleRegenerate(50); });
  $$("#cavityModeBtns .pill-btn").forEach((b) => b.onclick = () => {
    state.spec.cavity_mode = b.dataset.cav;
    state.spec.nfc_slot = b.dataset.cav === "nfc";
    if (b.dataset.cav === "coin" && state.spec.thickness_mm < 4.0) state.spec.thickness_mm = 4.0;
    pushHistory(); renderStep4UI(); scheduleRegenerate(50);
  });
  $$("#holeStyleGrid .pill-btn").forEach((b) => b.onclick = () => { state.spec.hole_style = b.dataset.hole; pushHistory(); renderStep4UI(); draw2D(); scheduleRegenerate(50); });
  $$("#backPlateBtns .pill-btn").forEach((b) => b.onclick = () => { state.spec.back_plate_type = b.dataset.plate; pushHistory(); renderStep4UI(); scheduleRegenerate(50); });
  $("#selCraftMode").onchange = (e) => { state.spec.craft_mode = e.target.value; pushHistory(); scheduleRegenerate(50); };

  $("#btnAddToPlate").onclick = () => {
    if (state.plateQueue.length >= 16) return toast("一盘最多 16 枚");
    state.plateQueue.push(structuredClone(buildPayloadSpec()));
    renderStep4UI(); toast(`已加入混排（共 ${state.plateQueue.length} 枚）`);
  };
  $("#btnClearPlateQueue").onclick = () => { state.plateQueue = []; renderStep4UI(); toast("已清空混排"); };
  $("#btnPreviewMixedPlate").onclick = previewMixedPlate;
  $("#btnExportMixedPlate3MF").onclick = async () => {
    const { blob, filename } = await apiDownload("export/plate-3mf", { chips: state.plateQueue, printer_profile: state.spec.printer_profile, thumbnail_png_b64: captureThumbnailPngB64() }, `chip_mix_${state.plateQueue.length}pcs.3mf`);
    const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = filename; a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1500);
    toast("已导出混排 .3MF");
  };
  $("#btnOptimizeAll").onclick = async () => {
    for (const fk of ["front", "back"]) {
      for (const it of getFace(fk).items) {
        if (it.type === "image" || it.type === "icon") {
          try {
            const d = await apiPostJson("autofix", { face: fk, fix_type: "smart_item", layers: it.layersRaw, spec: buildPayloadSpec() });
            if (d?.layers?.length) it.layersRaw = d.layers.map((lr, i) => ({ slot: lr.slot, label: it.layersRaw[i]?.label || `层${i + 1}`, paths: lr.paths }));
          } catch {}
        }
      }
    }
    pushHistory(); draw2D(); scheduleRegenerate(40); toast("已加粗细线");
  };
  $("#btnDownload3MF").onclick = download3MF;
  $("#btnDownloadSTL").onclick = downloadSTL;
  $("#btnExportShowcase").onclick = exportShowcasePng;

  // Swatch popover close
  $("#spClose").onclick = () => $("#swatchPopover").classList.add("hidden");
  $("#spNativeColor").oninput = (e) => {
    if (state.editingSlotIdx < 0) return;
    state.spec.palette[state.editingSlotIdx] = e.target.value.toUpperCase();
    syncAllUI(); scheduleRegenerate(60);
  };
  $("#spRemoveBtn").onclick = () => {
    const i = state.editingSlotIdx;
    if (i < 0 || state.spec.palette.length <= 2) return;
    state.spec.palette.splice(i, 1);
    Object.keys(state.spec.slot_map).forEach((k) => { state.spec.slot_map[k] = Math.min(state.spec.palette.length - 1, state.spec.slot_map[k]); });
    $("#swatchPopover").classList.add("hidden");
    pushHistory(); syncAllUI(); scheduleRegenerate(40);
  };

  // Global keyboard shortcuts (Ctrl+Z / Ctrl+Y / Arrow nudge / Delete)
  window.addEventListener("keydown", (e) => {
    const inInput = ["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement?.tagName);
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z" && !e.shiftKey) { e.preventDefault(); return doUndo(); }
    if ((e.ctrlKey || e.metaKey) && (e.key.toLowerCase() === "y" || (e.shiftKey && e.key.toLowerCase() === "z"))) { e.preventDefault(); return doRedo(); }
    if (inInput) return;
    const sel = getSelectedItem();
    if (!sel) return;
    const step = e.shiftKey ? 1.0 : 0.1;
    if (e.key === "ArrowLeft") { sel.transform.x = +(sel.transform.x - step).toFixed(2); draw2D(); scheduleRegenerate(120); }
    else if (e.key === "ArrowRight") { sel.transform.x = +(sel.transform.x + step).toFixed(2); draw2D(); scheduleRegenerate(120); }
    else if (e.key === "ArrowUp") { sel.transform.y = +(sel.transform.y + step).toFixed(2); draw2D(); scheduleRegenerate(120); }
    else if (e.key === "ArrowDown") { sel.transform.y = +(sel.transform.y - step).toFixed(2); draw2D(); scheduleRegenerate(120); }
    else if (e.key === "Delete" || e.key === "Backspace") { $("#ibDel").click(); }
  });

  // Full-page drag & drop (images, SVGs, .3MF, .json!)
  let dragDepth = 0;
  window.addEventListener("dragenter", (e) => { e.preventDefault(); dragDepth++; $("#globalDropOverlay").classList.remove("hidden"); });
  window.addEventListener("dragover", (e) => e.preventDefault());
  window.addEventListener("dragleave", () => { dragDepth = Math.max(0, dragDepth - 1); if (dragDepth === 0) $("#globalDropOverlay").classList.add("hidden"); });
  window.addEventListener("drop", (e) => { e.preventDefault(); dragDepth = 0; $("#globalDropOverlay").classList.add("hidden"); handleFileDrop(e.dataTransfer?.files?.[0]); });

  window.addEventListener("resize", () => { draw2D(); state.viewer3d?.render(); });
}

async function init() {
  const pill = $("#wasmStatusPill");
  const setStatus = (msg, pct) => {
    if (!pill) return;
    if (pct >= 100) {
      pill.classList.add("hidden");
      return;
    }
    pill.textContent = pct ? `${msg} ${pct}%` : msg;
    pill.classList.remove("hidden");
  };

  const mode = await initBackend(setStatus);
  if (mode === "wasm") setStatus("加载在线 3D 引擎...", 10);

  state.presets = await apiPresets();
  state.spec = structuredClone(state.presets.default_spec);
  bindEvents();
  bind2DInteractions();
  ensureViewer3D();

  // Restore autosave if present, otherwise load Classic 6-Segment template
  const saved = localStorage.getItem(AUTOSAVE_KEY);
  if (saved) {
    try {
      const obj = JSON.parse(saved);
      if (obj.spec && obj.faces) {
        state.spec = { ...state.presets.default_spec, ...obj.spec };
        state.faces = obj.faces;
        state.activeTemplate = obj.activeTemplate || "classic_seg";
        state.history = [saved]; state.histIdx = 0;
        syncUndoBtns(); syncAllUI(); gotoStep(1); scheduleRegenerate(40);
        return;
      }
    } catch {}
  }
  await applyTemplate("classic_seg");
  gotoStep(1);
}

init().catch((err) => {
  console.error(err);
  toast("后台服务未启动，请双击「启动筹码工坊.bat」");
});
