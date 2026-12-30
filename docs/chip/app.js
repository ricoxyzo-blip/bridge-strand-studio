/**
 * Chip Studio V4 — Tabletop Felt & Brass 4-Step Multi-Color Chip Generator
 * Clean modular architecture using bundled free fonts, Elegoo PLA swatches,
 * real rendered thumbnails, unified color slots, direct 3D editing with cutaway,
 * 50-step Undo/Redo, drag-anywhere .3MF/image import, and 1080x1080 showcase PNG.
 */
import { createStudioViewer } from "./webgl_viewer_core.js?v=27";
import { BUILTIN_ICONS } from "./icons_library.js?v=5";
import { EXTRA_ICONS } from "./icons_extra.js?v=24";
import { qrToVectorPaths } from "./qr_gen.js?v=3";
import { renderShowcaseCardPng } from "./showcase_export.js?v=15";
import {
  initBackend,
  getBackendMode,
  apiPresets,
  apiPostJson,
  apiPostBinary,
  apiDownload,
} from "./backend_client.js?v=10";
import {
  loadImageToCanvas,
  vectorizeImageData,
  textToVectorPaths,
  transformPaths,
  hexToRgb,
  rgbToHex,
} from "./vectorizer.js?v=4";

import { editions } from "./editions.js?v=3";
const ALL_ICONS = [...BUILTIN_ICONS, ...EXTRA_ICONS];
const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => Array.from(document.querySelectorAll(sel));
const AUTOSAVE_KEY = "chip_studio_v4_state";

let _uid = 1;
const uid = (p = "it") => `${p}_${Date.now().toString(36)}_${(_uid++).toString(36)}`;

/* ---- Chip templates ---- */
const TEMPLATE_DEFS = [
  { id: "classic_seg", name: "经典 6 段", rim: "segments", rimCount: 6, ring: "dashes", hole: "none", paletteId: "obsidian_gold", icon: "compass", text: "MAKER", backQr: false },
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
    backQr: false,
  },
  { id: "maker_dot", name: "半圆波点", rim: "semicircle", rimCount: 12, ring: "none", hole: "outer_lug", paletteId: "maker_orange", icon: "infinity", text: "2026", backQr: false },
  { id: "gear_emblem", name: "细齿齿轮", rim: "gear", rimCount: 16, ring: "dots", hole: "none", paletteId: "felt_gold", icon: "crown", text: "CLUB", backQr: false },
  { id: "double_stripe", name: "双条纹", rim: "double_ring", rimCount: 8, ring: "solid", hole: "none", paletteId: "royal_white", icon: "star5", text: "LUCKY", backQr: false },
  { id: "qr_card", name: "名片码", rim: "segments", rimCount: 6, ring: "dashes", hole: "none", paletteId: "obsidian_gold", icon: "compass", text: "ELEGOO", backQr: true },
  { id: "keychain", name: "紫色钥匙扣", rim: "segments", rimCount: 6, ring: "dashes", hole: "inner_hole", paletteId: "jupiter_white_purple", icon: "lotus", text: "", backQr: true },
  { id: "score_set", name: "计分套装", rim: "segments", rimCount: 6, ring: "dashes", hole: "none", paletteId: "tabletop_red", icon: null, text: "100", isSet: true, backQr: false },
  { id: "minimal", name: "简约光边", rim: "smooth", rimCount: 6, ring: "solid", hole: "none", paletteId: "silver_slate", icon: "shield", text: "", backQr: false },
];

const THEMES = [
  { id: "solar", name: "金色日芒", rim: "sunburst", rimCount: 16, ring: "none", paletteId: "spring_fest", icon: "lucky_ring" },
  { id: "pet", name: "萌爪名牌", rim: "card_pips", rimCount: 18, ring: "none", paletteId: "sakura_club", icon: "paw", hole: "outer_lug" },
  { id: "orbit", name: "深蓝星轨", rim: "smooth", rimCount: 6, ring: "dots", paletteId: "royal_white", icon: "target" },
  { id: "sprint", name: "烈焰齿轮", rim: "gear", rimCount: 12, ring: "none", paletteId: "maker_orange", icon: "flame", slots: { base: 0, core: 0, rim_a: 1, rim_b: 0, inner_ring: 2 } },
  { id: "dice", name: "薄荷骰子", rim: "segments", rimCount: 8, ring: "dashed", paletteId: "mint_cream", icon: "dice6" },
  { id: "champion", name: "打卡奖章", rim: "double_ring", rimCount: 10, ring: "none", paletteId: "felt_gold", icon: "check_badge" },
  { id: "music", name: "唱片挂饰", rim: "five_band", rimCount: 5, ring: "accent_bars", paletteId: "montecarlo_blue", icon: "music", hole: "inner_hole", slots: { base: 1, core: 1, rim_a: 1, rim_b: 0, inner_ring: 2 } },
  { id: "coffee", name: "焦糖笑脸", rim: "semicircle", rimCount: 10, ring: "none", paletteId: "vintage_brown", icon: "smile" },
  { id: "gem", name: "紫晶徽章", rim: "sunburst", rimCount: 16, ring: "none", paletteId: "jupiter_white_purple", icon: "gem", slots: { base: 2, core: 2, rim_a: 2, rim_b: 0, inner_ring: 0 } },
];

const COLLECTION = [
  ["桌游计分", "红心一分", "heart", "diamonds", 12, "tabletop_red", "1"],
  ["桌游计分", "黑桃五分", "spade", "checker", 10, "silver_slate", "5"],
  ["桌游计分", "方块二十五", "diamond", "double_ring", 10, "spring_fest", "25"],
  ["桌游计分", "梅花一百", "club", "capsules", 12, "felt_gold", "100"],
  ["桌游计分", "王冠五百", "crown", "five_band", 5, "obsidian_gold", "500"],
  ["桌游计分", "千分之星", "star5", "sunburst", 16, "royal_white", "1000"],
  ["赛事奖章", "终点方格", "trophy", "checker", 12, "obsidian_gold"],
  ["赛事奖章", "速度之光", "bolt", "chevrons", 12, "maker_orange"],
  ["赛事奖章", "正中靶心", "target", "capsules", 8, "tabletop_red"],
  ["赛事奖章", "破纪录", "star_ring", "diamonds", 10, "mint_cream"],
  ["赛事奖章", "冲线时刻", "flag", "segments", 10, "felt_gold", "FINISH"],
  ["赛事奖章", "巅峰纪念", "mountain", "chevrons", 10, "royal_white"],
  ["自然纹样", "月影星河", "moon", "card_pips", 18, "montecarlo_blue"],
  ["自然纹样", "青莲水纹", "lotus", "semicircle", 12, "mint_cream"],
  ["自然纹样", "雪落松林", "pine", "diamonds", 14, "felt_gold"],
  ["自然纹样", "落日山丘", "mountain", "sunburst", 16, "spring_fest"],
  ["自然纹样", "花开四季", "flower", "capsules", 10, "sakura_club"],
  ["自然纹样", "暖阳日记", "smile", "checker", 8, "vintage_brown"],
  ["随身挂饰", "航海罗盘", "compass", "diamonds", 12, "royal_white"],
  ["随身挂饰", "风向标", "plane", "chevrons", 10, "mint_cream"],
  ["随身挂饰", "修理工坊", "hex_bolt", "gear", 16, "silver_slate"],
  ["随身挂饰", "晚安月亮", "moon", "capsules", 10, "obsidian_gold"],
  ["随身挂饰", "宠物徽章", "paw", "checker", 8, "vintage_brown"],
  ["随身挂饰", "心愿花牌", "flower", "semicircle", 10, "sakura_club"],
  ["街机乐园", "投币开局", "dice6", "checker", 12, "maker_orange", "PLAY", "star5"],
  ["街机乐园", "额外生命", "heart", "capsules", 8, "spring_fest", "+1", "heart"],
  ["街机乐园", "无限续关", "infinity", "chevrons", 12, "montecarlo_blue", null, "dice6"],
  ["街机乐园", "宝石商店", "gem", "diamonds", 10, "mint_cream", "50", "crown"],
  ["街机乐园", "暴击之火", "flame", "sunburst", 14, "tabletop_red", null, "target"],
  ["街机乐园", "守护之盾", "shield", "double_ring", 10, "silver_slate", null, "gem"],
  ["活动兑换", "现场演出", "music", "capsules", 12, "royal_white", "LIVE", "star_ring"],
  ["活动兑换", "入场通行", "check_badge", "checker", 10, "felt_gold", "PASS", "flag"],
  ["活动兑换", "幸运抽奖", "lucky_ring", "sunburst", 12, "spring_fest", null, "gem"],
  ["活动兑换", "贵宾席", "crown", "diamonds", 12, "obsidian_gold", "VIP", "shield"],
  ["活动兑换", "派对邀请", "smile", "segments", 8, "sakura_club", null, "music"],
  ["活动兑换", "公益义卖", "paw", "semicircle", 12, "mint_cream", null, "heart"],
  ["旅行纪念", "夜航", "plane", "segments", 8, "montecarlo_blue", null, "moon"],
  ["旅行纪念", "森林营地", "pine", "double_ring", 10, "felt_gold", "CAMP", "flame"],
  ["旅行纪念", "山野徒步", "mountain", "capsules", 10, "vintage_brown", null, "compass"],
  ["旅行纪念", "星空露营", "moon", "diamonds", 12, "royal_white", null, "pine"],
  ["旅行纪念", "春游花市", "flower", "sunburst", 14, "sakura_club", null, "heart"],
  ["旅行纪念", "北境远征", "compass", "chevrons", 12, "silver_slate", null, "mountain"],
].map(([group, name, icon, rim, rimCount, paletteId, text, backIcon]) => ({
  id: "collection_" + icon + "_" + rim, group, name, icon, rim, rimCount, paletteId, text, backIcon,
  ring: "none", hole: group === "随身挂饰" ? "outer_lug" : "none",
  edgeProfile: "round", chamfer: 0.4,
}));
const CATALOG = [...editions, ...TEMPLATE_DEFS, ...THEMES, ...COLLECTION];
const highlights = ["art_100","art_5","art_25","art_ridge","art_night","art_panda","art_cat","art_orbit","art_bloom"].map(id=>editions.find(t=>t.id===id));

const BORDERS = [
  ["diamonds", 12, "菱格"], ["capsules", 12, "圆角窗"], ["chevrons", 12, "箭羽"], ["checker", 10, "棋盘格"],
  ["segments", 6, "六段"], ["segments", 10, "十段"], ["five_band", 5, "宽边"],
  ["semicircle", 12, "半圆"], ["gear", 16, "齿轮"], ["double_ring", 8, "双条"],
  ["sunburst", 16, "放射"], ["card_pips", 18, "大小圆点"], ["smooth", 6, "素边"],
].map(([rim, rimCount, name]) => ({ rim, rimCount, name }));

const state = {
  styleGroup: "featured",
  tray: { labels: ["1", "5", "25", "100", "500"], capacity: 20 },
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
  mixedPlate: false,
  showBedIn3D: false,
  textFontId: "harmony",
  txtMode: "straight",
  qrStyle: "square",
  imageSources: {},
  paintIndex: 0,
  plateQueue: [],
  viewer3d: null,
  editCamera: null,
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
function friendlyError(err, fallback = "操作未完成，请重试") {
  const raw = String(err?.message || err || "").trim();
  if (!raw) return fallback;
  const valMatch = raw.match(/ValueError:\s*([^\n]+)/);
  if (valMatch && valMatch[1]) return valMatch[1].trim();
  if (/Traceback|GEOSException|TopologyException|Shapely|PythonError|Side location conflict|Self-intersection/i.test(raw)) {
    return "部分图案轮廓存在自交或过细折角，请稍微放大或简化图案后重试";
  }
  return raw.split("\n")[0].slice(0, 80);
}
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
  return bd < 64 && best ? best.hex : hex;
}

/* ---- Global 50-Step Undo / Redo + Autosave ---- */
function designRecipe(mixed = false) {
  const { spec, faces, activeTemplate, plateQueue } = state;
  return { app: "chip_studio", spec, faces, activeTemplate, plateQueue, mixed, tray: state.tray };
}
function snapshot() {
  return JSON.stringify(designRecipe());
}
function loadRecipe(obj) {
  state.spec = { ...state.presets.default_spec, ...obj.spec, printer_profile: "elegoo_cc" };
  state.faces = obj.faces || { front: { items: [], selectedId: null }, back: { items: [], selectedId: null } };
  if (obj.tray) state.tray = obj.tray;
  state.activeTemplate = obj.activeTemplate || "classic_seg";
  state.styleGroup = templateGroup(state.activeTemplate);
  state.plateQueue = (obj.plateQueue || []).map(sp => ({ ...sp, printer_profile: "elegoo_cc" }));
  state.mixedPlate = false;
  state.imageSources = {};
  for (const key of ["front", "back"]) {
    const face = state.faces[key];
    const item = face.items.find(it => it.type === "image" && it.meta?.sourcePng);
    const url = item?.meta.sourcePng;
    if (!url?.startsWith("data:image/png;base64,")) continue;
    loadImageToCanvas(url, 1280).then(({ imageData }) => {
      if (state.faces[key] !== face || state.imageSources[key]) return;
      state.imageSources[key] = { sourceId: item.meta.sourceId, label: item.label, url, imageData };
      if (state.activeFace === key) renderImageControls();
    }).catch(() => toast("原图无法读取，保留现有轮廓"));
  }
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
  autosave(snap);
}
function restoreSnapshot(snap) {
  try {
    const obj = JSON.parse(snap);
    loadRecipe(obj);
    syncAllUI();
    scheduleRegenerate(40);
    autosave(snap);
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

function addQrItem(faceKey, text, styleOverride = null, opts = {}) {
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
    meta: {
      kind: "qr", text, module_mm: qr.moduleMm, version: qr.version, style,
      qrSize: qr.qrSize, quietModules: qr.quietModules, boxSizeMm: qr.boxSizeMm, grid: qr.grid,
    },
    transform: defaultTf(),
    visible: true,
  };
  const face = getFace(faceKey);
  const exIdx = face.items.findIndex((x) => x.type === "qr");
  let replacedOthers = false;
  if (exIdx >= 0) {
    item.transform = { ...face.items[exIdx].transform };
    item.id = face.items[exIdx].id;
    face.items[exIdx] = item;
  } else {
    if (!state.iconStackMode && !opts.keepOthers && face.items.some((x) => x.visible !== false)) {
      face.items = [item];
      replacedOthers = true;
    } else {
      face.items.push(item);
    }
  }
  face.selectedId = item.id;
  const scan = verifyQrFaceScannable(faceKey);
  updateQrReadabilityUI(qr, pal[qrSlot], pal[baseSlot], scan);
  return { item, replacedOthers, scan };
}

function verifyQrFaceScannable(faceKey) {
  const face = getFace(faceKey);
  const qrItem = face.items.find((x) => x.visible !== false && x.type === "qr");
  if (!qrItem) return null;
  let { grid, qrSize, quietModules, boxSizeMm, text, style } = qrItem.meta || {};
  if (!grid && text) {
    try {
      const rebuilt = qrToVectorPaths(text, boxSizeMm || 19.6, "M", quietModules ?? 1, style || "square");
      grid = rebuilt.grid; qrSize = rebuilt.qrSize; quietModules = rebuilt.quietModules; boxSizeMm = rebuilt.boxSizeMm;
      qrItem.meta.grid = grid; qrItem.meta.qrSize = qrSize; qrItem.meta.quietModules = quietModules; qrItem.meta.boxSizeMm = boxSizeMm;
    } catch { return null; }
  }
  if (!grid || !qrSize) return null;

  const size = 256;
  const off = document.createElement("canvas");
  off.width = size; off.height = size;
  drawChipOnCanvas(off, faceKey, size, state.spec, face);
  const ctx = off.getContext("2d");
  const imgData = ctx.getImageData(0, 0, size, size).data;
  const m = getChipMetrics2D(off, size, state.spec);

  const pal = state.spec.palette;
  const baseHex = pal[state.spec.slot_map.base ?? 0] || "#F4F2EC";
  const qrHex = pal[qrItem.layersRaw?.[0]?.slot ?? 1] || "#1F2227";
  const contrast = wcagContrast(qrHex, baseHex);
  const qrLum = relLum(qrHex), baseLum = relLum(baseHex);
  const midLum = (qrLum + baseLum) * 0.5;
  const darkIsFg = qrLum < baseLum;

  const tf = qrItem.transform || defaultTf();
  const s = tf.scale || 1;
  const rad = ((tf.rotateDeg || 0) * Math.PI) / 180;
  const cos = Math.cos(rad), sin = Math.sin(rad);
  const totalMods = qrSize + (quietModules ?? 1) * 2;
  const modMm = (boxSizeMm || 19.6) / totalMods;
  const half = (boxSizeMm || 19.6) * 0.5;

  function sampleIsFg(lx, ly) {
    const wx = lx * s * cos - ly * s * sin + (tf.x || 0);
    const wy = lx * s * sin + ly * s * cos + (tf.y || 0);
    const px = Math.round(m.toX(wx));
    const py = Math.round(m.toY(wy));
    if (px < 0 || px >= size || py < 0 || py >= size) return null;
    const idx = (py * size + px) * 4;
    const lum = relLum(rgbToHex(imgData[idx], imgData[idx + 1], imgData[idx + 2]));
    return darkIsFg ? lum < midLum : lum > midLum;
  }

  let total = 0, mismatched = 0, finderBad = 0;
  const isFinder = (r, c) =>
    (r < 7 && c < 7) || (r < 7 && c >= qrSize - 7) || (r >= qrSize - 7 && c < 7);
  for (let r = 0; r < qrSize; r++) {
    for (let c = 0; c < qrSize; c++) {
      const lx = -half + (c + (quietModules ?? 1) + 0.5) * modMm;
      const ly = half - (r + (quietModules ?? 1) + 0.5) * modMm;
      const expected = Boolean(grid[r][c]);
      const got = sampleIsFg(lx, ly);
      total++;
      if (got !== expected) {
        mismatched++;
        if (isFinder(r, c)) finderBad++;
      }
    }
  }
  const errRate = total ? mismatched / total : 1;
  const effModMm = modMm * s;
  const minModMm = (state.spec.nozzle_mm || 0.4) <= 0.25 ? 0.30 : 0.55;
  const reasons = [];
  if (contrast < 3.2) reasons.push(`反差偏低（${contrast.toFixed(1)}:1）`);
  if (finderBad > 2) reasons.push("定位角被其他图案或边界遮挡");
  else if (errRate > 0.06) reasons.push(`约 ${Math.round(errRate * 100)}% 码块被遮挡或裁切`);
  if (effModMm < minModMm) reasons.push(`格宽 ${effModMm.toFixed(2)}mm 过细`);
  return {
    ok: reasons.length === 0,
    contrast,
    effModMm,
    errRate,
    finderBad,
    reasons,
  };
}

function updateQrReadabilityUI(qr, fgHex, bgHex, scan = null) {
  const note = $("#qrInfoNote");
  if (!note || !qr) return;
  if (scan && !scan.ok) {
    note.className = "qr-status-note warn";
    note.textContent = `当前二维码可能无法扫码：${scan.reasons.join("；")}。`;
    return;
  }
  const cr = wcagContrast(fgHex, bgHex);
  const effMod = scan?.effModMm ?? qr.moduleMm;
  if (cr < 3.2) {
    note.className = "qr-status-note warn";
    note.textContent = `对比度偏低（${cr.toFixed(1)}:1），建议换深色码+象牙白底。`;
  } else if (effMod < 0.78) {
    note.className = "qr-status-note warn";
    note.textContent = `格子偏细（${effMod.toFixed(2)}mm），建议缩短网址或用方格样式。`;
  } else {
    note.className = "qr-status-note ok";
    note.textContent = `扫码像素校验通过（反差 ${cr.toFixed(1)}:1 · 格宽 ${effMod.toFixed(2)}mm）。`;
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
    if (vis[0].type === "image" || vis[0].type === "icon") fitImage(vis[0]);
    else vis[0].transform = defaultTf();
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

function editionTransform(spec) {
  return {...defaultTf(),scale:(spec.diameter_mm/2 - spec.rim_width_mm - 1.05)/14.1};
}
function editionItem(t, spec) {
  return {id:uid("art"), type:"icon", label:t.name, meta:{kind:"icon",iconId:t.id},
    transform:editionTransform(spec), layersRaw:structuredClone(t.art), visible:true};
}

function drawMiniChip(canvas, spec, template = null) {
  if (template?.art) return drawChipOnCanvas(canvas,"front",canvas.width,spec,{items:[{layersRaw:template.art,transform:editionTransform(spec)}]});
  const size = canvas.width;
  const icon = ALL_ICONS.find((ic) => ic.id === template?.icon);
  const slot = template?.rim === "five_band" ? spec.slot_map.inner_ring : highContrastSlot(spec.slot_map.base, spec.palette);
  const label = template?.text;
  const items = icon ? [{
    layersRaw: icon.layers.map((lr) => ({ ...lr, slot })),
    transform: label ? { ...defaultTf(), y: 3.8, scale: 0.72 } : defaultTf(),
  }] : [];
  drawChipOnCanvas(canvas, "front", size, spec, { items });
  if (label) {
    const ctx = canvas.getContext("2d");
    ctx.fillStyle = spec.palette[slot];
    ctx.textAlign = "center"; ctx.textBaseline = "middle";
    ctx.font = `700 ${size * (icon ? 0.12 : 0.2)}px 'ChipHarmony', sans-serif`;
    ctx.fillText(label, size / 2, size * (icon ? 0.645 : 0.5), size * 0.46);
  }
}

const outlines = { circle: "圆形", hex: "六角", oct: "八角", square: "圆方", plaque: "长牌", bloom: "花瓣" };
function frameWidth(spec) {
  const d = Number(spec.diameter_mm || 40);
  return !spec.outline || spec.outline === "circle" ? d :
    (d + 3.6) * ({ hex: 1.121, plaque: 1.48, bloom: 1.14 }[spec.outline] || 1);
}
function frameTrack(shape, r, inset=0) {
  const pts = [], lengths = [];
  let total = 0;
  const add = (x,y) => {
    const prev = pts.at(-1);
    if (prev) total += Math.hypot(x-prev[0],y-prev[1]);
    pts.push([x,y]); lengths.push(total);
  };
  if (shape === "bloom" || shape === "circle") {
    for (let i=0; i<=256; i++) {
      const t=i*Math.PI/128, a=r*(shape === "circle" ? 1 : 1.07+.07*Math.cos(8*t))-inset;
      add(a*Math.sin(t),-a*Math.cos(t));
    }
  } else {
    const n = shape === "hex" ? 6 : shape === "oct" ? 8 : 4;
    const corner = Math.max(0,.22*r-inset), h=r-inset-corner;
    add(0,-r+inset);
    for (let i=0; i<n; i++) {
      const t=(2*i+1)*Math.PI/n, a=h/Math.cos(Math.PI/n);
      const x=a*Math.sin(t)+(shape === "plaque" ? Math.sign(Math.sin(t))*.48*r : 0);
      for (let j=0; j<=12; j++) {
        const u=(i+j/12)*2*Math.PI/n;
        add(x+corner*Math.sin(u),-a*Math.cos(t)-corner*Math.cos(u));
      }
    }
    add(0,-r+inset);
  }
  return {pts, total, at(t) {
    const d=(t-Math.floor(t))*total;
    let i=1;
    while (lengths[i]<d) i++;
    const k=(d-lengths[i-1])/(lengths[i]-lengths[i-1] || 1);
    return pts[i].map((c,j)=>pts[i-1][j]*(1-k)+c*k);
  }};
}
function framePath(ctx, shape, x, y, r, inset=0) {
  ctx.beginPath?.();
  for (const [a,b] of frameTrack(shape,r,inset).pts) ctx.lineTo(x+a,y+b);
  ctx.closePath();
}
function drawFrame(ctx, spec, m, hy, base, primary, accent, mark) {
  const { cx,cy,rMm,pxPerMm } = m, r=rMm+1.8, w=spec.rim_width_mm, shape=spec.outline;
  const style=spec.rim_style, ring=spec.inner_ring_style;
  const n=({five_band:8,card_pips:18,sunburst:16})[style] || spec.rim_count;
  const outer=frameTrack(shape,r), inner=frameTrack(shape,r,w);
  const pos=(u,d) => {
    const a=outer.at(u/n), b=inner.at(u/n);
    return a.map((v,i)=>v+(b[i]-v)*d);
  };
  function dot([x,y],rad,color) {
    ctx.beginPath(); ctx.arc(x,y,rad,0,Math.PI*2); ctx.fillStyle=color; ctx.fill();
  }
  function stripe(u,h,d,e,color,tip=h) {
    ctx.beginPath();
    for (let i=-12;i<=12;i++) ctx.lineTo(...pos(u+h*i/12,d));
    for (let i=12;i>=-12;i--) ctx.lineTo(...pos(u+tip*i/12,e));
    ctx.closePath(); ctx.fillStyle=color; ctx.fill();
  }
  ctx.save(); ctx.translate(cx,cy); ctx.scale(pxPerMm,pxPerMm);
  framePath(ctx,shape,0,0,r); ctx.fillStyle=primary; ctx.fill(); ctx.clip();
  for (let i=0;i<n;i++) {
    const u=i+(spec.hole_style==="none"?0:.5);
    if (style==="semicircle") dot(pos(u,0), Math.min(w-.75,outer.total/n*.32),accent);
    else if (style==="card_pips") dot(pos(u,.5),i%2?1.25:.8,accent);
    else if (style==="double_ring") for (const j of [-.12,.12]) stripe(u+j,.07,.14,.86,accent);
    else if (style==="checker") { stripe(u-.25,.25,0,.5,accent); stripe(u+.25,.25,.5,1,accent); }
    else if (style==="diamonds") { stripe(u,.35,.5,.13,accent,0); stripe(u,.35,.5,.87,accent,0); }
    else if (style==="chevrons") {
      ctx.beginPath();
      for (const [j,d] of [[-.34,.14],[.07,.14],[.34,.5],[.07,.86],[-.34,.86],[-.1,.5]]) ctx.lineTo(...pos(u+j,d));
      ctx.fillStyle=accent; ctx.fill();
    } else if (style==="capsules") stripe(u,.34,.14,.86,accent);
    else if (style==="sunburst") stripe(u,.31,0,.85,accent,.035);
    else if (style==="gear") stripe(u,.3,0,1,accent,.24);
    else if (style!=="smooth") stripe(u,style==="five_band"?.25:.18,0,1,accent);
    const v=ring==="accent_bars"?u:u+.5;
    if (ring==="dots") for (const j of [-.085,.085]) dot(pos(v+j,.5),.65,mark);
    if (ring==="dashed") for (const j of [-.095,.095]) stripe(v+j,.06,.35,.65,mark);
    if (["accent_bars","dashes"].includes(ring)) stripe(v,.115,.35,.65,mark);
  }
  if (ring==="solid") {
    framePath(ctx,shape,0,0,r,w*.6); ctx.strokeStyle=mark; ctx.lineWidth=spec.inner_ring_width_mm; ctx.stroke();
  }
  framePath(ctx,shape,0,0,r,w); ctx.fillStyle=base; ctx.fill();
  if (spec.hole_style==="inner_hole") {
    dot([0,-hy],spec.hole_diameter_mm/2+1.8,primary);
    dot([0,-hy],spec.hole_diameter_mm/2,"#0B2D24");
  }
  ctx.restore();
}

function getChipMetrics2D(canvas, overrideSize = null, spec = state.spec) {
  const dpr = overrideSize ? 1 : 2;
  const w = overrideSize || Math.max(200, Math.floor(canvas.parentElement.getBoundingClientRect().width));
  const h = overrideSize || Math.max(200, Math.floor(canvas.parentElement.getBoundingClientRect().height));
  if (canvas.width !== w * dpr || canvas.height !== h * dpr) {
    canvas.width = w * dpr;
    canvas.height = h * dpr;
  }
  const d = spec?.diameter_mm || 40;
  const rMm = d * 0.5;
  const pad = overrideSize ? 0.88 : 0.72;
  const pxPerMm = (Math.min(w, h) * pad) / Math.max(d + 10, frameWidth(spec) * 1.1);
  const cx = w * 0.5;
  const cy = overrideSize ? h * 0.5 : h * 0.46;
  return { dpr, w, h, cx, cy, rMm, pxPerMm, toX: (x) => cx + x * pxPerMm, toY: (y) => cy - y * pxPerMm };
}

function drawRim(ctx, spec, m, hyMm, rInMm, cBase, cRimA, cRimB, cRing) {
  const { cx, cy, rMm, pxPerMm, toX, toY } = m;
  const R = rMm * pxPerMm, rIn = rInMm * pxPerMm;
  const framed = spec.outline && spec.outline !== "circle";

  // Outer lug
  if (spec.hole_style === "outer_lug") {
    const ly = toY((framed ? (rMm+1.8)*(spec.outline === "bloom" ? 1.14 : 1) : rMm) + spec.hole_diameter_mm/2 + .6);
    ctx.beginPath(); ctx.arc(cx, ly, 4.3 * pxPerMm, 0, Math.PI * 2);
    ctx.fillStyle = cRimA; ctx.fill();
    ctx.beginPath(); ctx.arc(cx, ly, (spec.hole_diameter_mm || 3.6) * 0.5 * pxPerMm, 0, Math.PI * 2);
    ctx.fillStyle = "#0F3B30"; ctx.fill();
  }

  if (framed) return drawFrame(ctx,spec,m,hyMm,cBase,cRimA,cRimB,cRing);
  // Outer rim disc + patterns
  ctx.save();
  ctx.beginPath(); ctx.arc(cx, cy, R, 0, Math.PI * 2);
  ctx.fillStyle = cRimA; ctx.fill();
  ctx.clip();

  const rim = spec.rim_style || "segments";
  const cnt = spec.rim_count || 6;
  const shiftRim = ["inner_hole", "outer_lug"].includes(spec.hole_style);
  const phase = shiftRim ? Math.PI / cnt : 0;
  ctx.fillStyle = cRimB;
  if (rim === "segments") {
    const step = (Math.PI * 2) / cnt;
    for (let i = 0; i < cnt; i++) {
      const a0 = -Math.PI / 2 + phase + i * step - step * 0.18;
      ctx.beginPath(); ctx.moveTo(cx, cy); ctx.arc(cx, cy, R + 2, a0, a0 + step * 0.36); ctx.closePath(); ctx.fill();
    }
  } else if (rim === "five_band") {
    const step = (Math.PI * 2) / 5;
    const p5 = shiftRim ? step * 0.5 : 0;
    for (let i = 0; i < 5; i++) {
      const aMid = -Math.PI / 2 + p5 + i * step;
      ctx.beginPath(); ctx.moveTo(cx, cy); ctx.arc(cx, cy, R + 2, aMid - step * 0.25, aMid + step * 0.25); ctx.closePath(); ctx.fill();
    }
  } else if (rim === "semicircle") {
    const n = cnt >= 8 ? cnt : 12;
    const p2 = shiftRim ? Math.PI / n : 0;
    const spotR = Math.max(1.6, Math.min((spec.rim_width_mm || 4.2) * 0.88, (Math.PI * rMm / n) * 0.62)) * pxPerMm;
    for (let i = 0; i < n; i++) {
      const a = -Math.PI / 2 + p2 + i * ((Math.PI * 2) / n);
      ctx.beginPath(); ctx.arc(cx + Math.cos(a) * R, cy + Math.sin(a) * R, spotR, 0, Math.PI * 2); ctx.fill();
    }
  } else if (rim === "gear") {
    const n = cnt >= 10 ? cnt : 16;
    const step = (Math.PI * 2) / n;
    const p2 = shiftRim ? step * 0.5 : 0;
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
      const a = -Math.PI / 2 + (i + (shiftRim ? 0.5 : 0)) * step;
      ctx.beginPath();
      ctx.moveTo(cx + Math.cos(a) * rIn, cy + Math.sin(a) * rIn);
      ctx.lineTo(cx + Math.cos(a - step * 0.34) * (R + 2), cy + Math.sin(a - step * 0.34) * (R + 2));
      ctx.lineTo(cx + Math.cos(a + step * 0.34) * (R + 2), cy + Math.sin(a + step * 0.34) * (R + 2));
      ctx.closePath(); ctx.fill();
    }
  } else if (["diamonds", "capsules", "chevrons", "checker"].includes(rim)) {
    const mid = (rIn + R) / 2, h = (R - rIn) * 0.34, w = Math.PI * mid / cnt * 0.69;
    const step = Math.PI * 2 / cnt;
    for (let i = 0; i < cnt; i++) {
      ctx.save();
      ctx.translate(cx, cy);
      ctx.rotate((i + (shiftRim ? 0.5 : 0)) * step);
      if (rim === "checker") {
        for (const [r0, r1, a] of [[rIn, mid, -Math.PI / 2], [mid, R, -Math.PI / 2 - step / 2]]) {
          ctx.beginPath();
          ctx.arc(0, 0, r1, a, a + step / 2);
          ctx.arc(0, 0, r0, a + step / 2, a, true);
          ctx.closePath(); ctx.fill();
        }
      } else {
        ctx.translate(0, -mid);
        ctx.beginPath();
        if (rim === "capsules") ctx.roundRect(-w, -h, 2 * w, 2 * h, Math.min(w, h) * 0.88);
        else {
          const pts = rim === "diamonds" ? [[0, -h], [w, 0], [0, h], [-w, 0]]
            : [[-w, -h], [w * 0.22, -h], [w, 0], [w * 0.22, h], [-w, h], [-w * 0.22, 0]];
          pts.forEach(([x, y]) => ctx.lineTo(x, y));
          ctx.closePath();
        }
        ctx.fill();
      }
      ctx.restore();
    }
  } else if (rim === "card_pips") {
    const n = 18, rm = 0.5 * (rIn + R);
    for (let i = 0; i < n; i++) {
      const a = -Math.PI / 2 + i * ((Math.PI * 2) / n);
      ctx.beginPath(); ctx.arc(cx + Math.cos(a) * rm, cy + Math.sin(a) * rm, (i % 2 === 0 ? 1.3 : 0.8) * pxPerMm, 0, Math.PI * 2); ctx.fill();
    }
  }

  // Reinforced single-color collar around inner keyring hole (skip intruding into disc when V-groove is active)
  const hasGroove = Number(spec.inner_groove_mm || 0) >= 0.05;
  if (spec.hole_style === "inner_hole" && !hasGroove) {
    const hy = toY(hyMm);
    ctx.beginPath(); ctx.arc(cx, hy, ((spec.hole_diameter_mm || 3.6) * 0.5 + 2.0) * pxPerMm, 0, Math.PI * 2);
    ctx.fillStyle = cRimA; ctx.fill();
  }

  // Center disc
  ctx.beginPath(); ctx.arc(cx, cy, rIn, 0, Math.PI * 2);
  ctx.fillStyle = cBase; ctx.fill();

  // Solid eyelet collar over top center edge if inner_hole is active (kept clear of V-groove)
  if (spec.hole_style === "inner_hole" && !hasGroove) {
    const hy = toY(hyMm);
    ctx.beginPath(); ctx.arc(cx, hy, ((spec.hole_diameter_mm || 3.6) * 0.5 + 1.8) * pxPerMm, 0, Math.PI * 2);
    ctx.fillStyle = cRimA; ctx.fill();
  }

  // Subtle 45-degree V-groove shading ring right at inner disc / rim seam
  if (hasGroove) {
    const gHalf = Math.min(0.65, Number(spec.inner_groove_mm || 0.5)) * pxPerMm;
    ctx.save();
    ctx.beginPath(); ctx.arc(cx, cy, rIn, 0, Math.PI * 2);
    ctx.strokeStyle = "rgba(0,0,0,0.42)"; ctx.lineWidth = Math.max(1.8, gHalf * 1.9); ctx.stroke();
    ctx.beginPath(); ctx.arc(cx, cy, rIn + gHalf * 0.85, 0, Math.PI * 2);
    ctx.strokeStyle = "rgba(255,255,255,0.22)"; ctx.lineWidth = 1.0; ctx.stroke();
    ctx.restore();
}

  // Inner decorative ring (exact angle + keepout parity with 3D chip_generator.py!)
  const ir = spec.inner_ring_style;
  if (ir === "accent_bars") {
    const rw = spec.rim_width_mm || 4.2;
    const rMidMm = rInMm + rw * 0.46;
    const barW = Math.max(1.1, Math.min(1.7, rw * 0.27)) * pxPerMm;
    const nB = rim === "five_band" ? 5 : cnt;
    const step = (Math.PI * 2) / nB;
    const phB = shiftRim && !["double_ring", "card_pips"].includes(rim) ? step * 0.5 : 0;
    const spanRatio = rim === "five_band" ? 0.11 : 0.08;
    ctx.save();
    ctx.strokeStyle = cRing;
    ctx.lineWidth = barW;
    ctx.lineCap = "butt";
    for (let i = 0; i < nB; i++) {
      const aMid = -Math.PI / 2 + phB + i * step;
      if (spec.hole_style === "inner_hole" && Math.abs(Math.sin(aMid) + 1) < 0.08) continue;
      ctx.beginPath(); ctx.arc(cx, cy, rMidMm * pxPerMm, aMid - step * spanRatio, aMid + step * spanRatio); ctx.stroke();
    }
    ctx.restore();
  } else if (ir && ir !== "none") {
    const rw = spec.rim_width_mm || 4.2;
    const bandW = Math.max(0.75, Math.min(1.55, Number(spec.inner_ring_width_mm || 1.35), rw * 0.42));
    const rInRingMm = rInMm + 0.55;
    const rOutRingMm = rInRingMm + bandW;
    const rMidMm = 0.5 * (rInRingMm + rOutRingMm);
    const rr = rMidMm * pxPerMm;
    const hasHole = spec.hole_style === "inner_hole";
    const holeR = (spec.hole_diameter_mm || 3.6) * 0.5;
    const rad2deg = 180 / Math.PI;
    const angDiffDeg = (a, b) => Math.abs((((a - b) % 360) + 540) % 360 - 180);

    // Build rim_b angular intervals [centerDegFromTopCW, halfSpanDeg] matching chip_generator.py
    const rimIntervals = [];
    if (rim === "segments") {
      const stepD = 360 / cnt;
      const phD = shiftRim ? stepD * 0.5 : 0;
      for (let i = 0; i < cnt; i++) rimIntervals.push([phD + i * stepD, stepD * 0.18]);
    } else if (rim === "five_band") {
      const stepD = 72;
      const phD = shiftRim ? 36 : 0;
      for (let i = 0; i < 5; i++) rimIntervals.push([phD + i * stepD, 18]);
    } else if (rim === "semicircle") {
      const n = cnt >= 8 ? cnt : 12;
      const stepD = 360 / n;
      const phD = shiftRim ? stepD * 0.5 : 0;
      const spotR = Math.max(1.6, Math.min(rw * 0.88, (Math.PI * rMm / n) * 0.62));
      const dRim = Math.max(0.1, rMm - rMidMm);
      if (spotR > dRim) {
        const hs = Math.asin(Math.min(1, Math.sqrt(spotR * spotR - dRim * dRim) / rMidMm)) * rad2deg;
        for (let i = 0; i < n; i++) rimIntervals.push([phD + i * stepD, hs]);
      }
    } else if (rim === "gear") {
      const n = cnt >= 10 ? cnt : 16;
      const stepD = 360 / n;
      const phD = shiftRim ? stepD * 0.5 : 0;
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
      for (let i = 0; i < n; i++) rimIntervals.push([(i + (shiftRim ? 0.5 : 0)) * stepD, stepD * 0.12]);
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
          if (Math.hypot(px, py - hyMm) < holeR + 1.85) return true;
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
    if (["dashes", "dashed", "dots"].includes(ir) && rimIntervals.length) {
      ctx.lineWidth = bandW * pxPerMm;
      rimIntervals.forEach(([center, half], i) => {
        const [next, width] = rimIntervals[(i + 1) % rimIntervals.length];
        const end = center + half;
        const start = next - width + (i === rimIntervals.length - 1 ? 360 : 0);
        const mid = (end + start) / 2, span = Math.min(8.2, (start - end) * 0.27);
        if (span <= 1.5) return;
        if (hasHole && angDiffDeg(mid, 0) < 0.1 && start - end >= 34) {
          for (const sign of [-1, 1]) {
            const a = mid + sign * ((start - end) / 2 - 1.1 / rMidMm * rad2deg);
            const rad = (a - 90) / rad2deg;
            if (touchesKeepout(a, 0.5 / rMidMm * rad2deg)) continue;
            ctx.beginPath();
            ctx.arc(cx + rr * Math.cos(rad), cy + rr * Math.sin(rad), 0.5 * pxPerMm, 0, Math.PI * 2);
            ctx.fill();
          }
          return;
        }
        if (ir === "dots") {
          const dot = Math.max(0.45, bandW * 0.46);
          const offsets = span >= (dot + 0.35) / rMidMm * rad2deg ? [-span, span] : [0];
          for (const off of offsets) {
            if (touchesKeepout(mid + off, dot / rMidMm * rad2deg)) continue;
            const a = (mid + off - 90) / rad2deg;
            ctx.beginPath();
            ctx.arc(cx + rr * Math.cos(a), cy + rr * Math.sin(a), dot * pxPerMm, 0, 2 * Math.PI);
            ctx.fill();
          }
          return;
        }
        const split = ir === "dashed" && span >= 4;
        const halfWidth = split ? span * 0.52 : span;
        ctx.lineWidth = bandW * pxPerMm * (split ? 0.76 : 1);
        for (const off of split ? [-0.78 * span, 0.78 * span] : [0]) {
          if (touchesKeepout(mid + off, halfWidth)) continue;
          ctx.beginPath();
          ctx.arc(cx, cy, rr, (mid + off - halfWidth - 90) / rad2deg, (mid + off + halfWidth - 90) / rad2deg);
          ctx.stroke();
        }
      });
    } else if (ir === "dashes") {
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
      if (!hasHole) {
        ctx.lineWidth = bandW * 0.78 * pxPerMm;
        ctx.beginPath(); ctx.arc(cx, cy, rr, 0, Math.PI * 2); ctx.stroke();
      } else {
        rimIntervals.length = 0;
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
  if (spec.hole_style === "inner_hole") {
    const hy = toY(hyMm);
    ctx.beginPath(); ctx.arc(cx, hy, (spec.hole_diameter_mm || 3.6) * 0.5 * pxPerMm, 0, Math.PI * 2);
    ctx.fillStyle = "#0B2D24"; ctx.fill();
  }

  ctx.restore();
}

function drawChipOnCanvas(canvas, faceKey = state.activeFace, overrideSize = null, spec = state.spec, face = getFace(faceKey)) {
  if (!spec) return;
  const ctx = canvas.getContext("2d");
  const m = getChipMetrics2D(canvas, overrideSize, spec);
  const { dpr, w, h, cx, cy, rMm, pxPerMm, toX, toY } = m;
  ctx.save();
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, w, h);

  const pal = spec.palette;
  const sm = spec.slot_map;
  const cBase = pal[sm.base] || pal[0];
  const cRimA = pal[sm.rim_a] || cBase;
  const cRimB = pal[sm.rim_b] || pal[1] || cBase;
  const cRing = pal[sm.inner_ring] || cRimB;
  const rInMm = Math.max(8, rMm - (spec.rim_width_mm || 4.2));
  const R = rMm * pxPerMm;

  const top = spec.outline && spec.outline !== "circle" ? (rMm+1.8)*(spec.outline === "bloom" ? 1.14 : 1) : rMm;
  const hyMm = top - Math.max(1.6, Math.min(2.4, top * 0.095)) - (spec.hole_diameter_mm || 3.6) * 0.5;
  if (overrideSize) drawRim(ctx, spec, m, hyMm, rInMm, cBase, cRimA, cRimB, cRing);

  // Only draw temporary artwork while the mesh regenerates.
  ctx.save();
  // Same graphic boundary as the model. Clip holes separately where they cross the rim.
  ctx.beginPath();
  const clipR = rInMm - (spec.inner_ring_style === "none" ? 0.15 : 0.1);
  const framed = spec.outline && spec.outline !== "circle";
  if (framed) framePath(ctx,spec.outline,cx,cy,(rMm+1.8)*pxPerMm,(spec.rim_width_mm+.2)*pxPerMm);
  else ctx.arc(cx, cy, clipR * pxPerMm, 0, Math.PI * 2);
  const inBounds = framed && !overrideSize ? new Path2D() : null;
  if (inBounds) framePath(inBounds,spec.outline,cx,cy,(rMm+1.8)*pxPerMm,(spec.rim_width_mm+.2)*pxPerMm);
  ctx.clip();
  if (spec.hole_style === "inner_hole") {
    ctx.beginPath(); ctx.rect(0, 0, w, h);
    ctx.arc(cx, toY(hyMm), ((spec.hole_diameter_mm || 3.6) * 0.5 + 0.45) * pxPerMm, 0, Math.PI * 2);
    ctx.clip("evenodd");
  }
  // Render face items (reverse order = exact 3D boolean priority!)
  const editing = !overrideSize && state.step === 2 && state.activeSrcTab === "upload" && currentImage();
  let clipped = false;
  const preview = overrideSize || state.drag2d?.moved || state.previewPending;
  if (!overrideSize && preview) {
    ctx.fillStyle = cBase;
    ctx.fillRect(0, 0, w, h);
  }
  const visItems = face.items.filter((x) => x.visible !== false);
  for (let idx = visItems.length - 1; idx >= 0; idx--) {
    const it = visItems[idx];
    if (!preview && it !== editing) continue;
    const comp = getItemCompiled(it);
    if (it === editing) {
      clipped = comp.some((lr) => lr.paths.some((p) => p.outer.some(([x, y]) =>
        (inBounds ? !ctx.isPointInPath(inBounds,toX(x)*dpr,toY(y)*dpr) : Math.hypot(x, y) > clipR) || (spec.hole_style === "inner_hole" && Math.hypot(x, y - hyMm) < spec.hole_diameter_mm / 2 + 0.45))));
    }
    if (!preview) continue;
    for (let li = comp.length - 1; li >= 0; li--) {
      const lr = comp[li];
      ctx.fillStyle = pal[lr.slot] || pal[0];
      (lr.paths || []).forEach((p) => { drawPolyPath(ctx, p, toX, toY); ctx.fill("evenodd"); });
    }
  }
  ctx.restore();

  if (editing && !state.imageSources[faceKey]?.error) {
    const lowContrast = editing.layersRaw.every((lr) => wcagContrast(pal[lr.slot], cBase) < 1.4);
    $("#vecNote").textContent = clipped ? "部分图案超出可印范围，点「适应版面」可完整放入。"
      : lowContrast ? "图案和底色太接近，可换个颜色或加描边。" : "";
  }

  if (overrideSize) {
    if (framed) { ctx.restore(); return; }
    ctx.beginPath(); ctx.arc(cx, cy, R - 1, 0, Math.PI * 2);
    ctx.strokeStyle = "rgba(255,255,255,0.20)"; ctx.lineWidth = 1.6; ctx.stroke();

    ctx.restore(); return;
  }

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
    if (framed) framePath(ctx,spec.outline,cx,cy,(rMm+1.8)*pxPerMm,(spec.rim_width_mm+.8)*pxPerMm);
    else { ctx.beginPath(); ctx.arc(cx, cy, safeR, 0, Math.PI * 2); }
    ctx.stroke();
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
  if (sel && sel.visible !== false && state.editCamera) {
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
      inlineBar.style.left = "50%";
      inlineBar.style.top = w < 820 || sel.type !== "image" ? "94px" : "54px";
      const colorDots = $("#ibColorDots");
      colorDots.classList.toggle("hidden", sel.type === "image");
      $("#ibColorSep").classList.toggle("hidden", sel.type === "image");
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

  const rep = state.printability?.[faceKey];
  if (state.showMarkers && rep?.markers?.length) {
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
  $("#emptyFacePrompt").classList.toggle("hidden", face.items.length > 0 || state.step === 4);

  // Sync Mini Flip Chip showing the OTHER face!
  const other = faceKey === "front" ? "back" : "front";
  drawChipOnCanvas($("#flipChipMini"), other, 64);
  $("#flipChipLabel").textContent = faceKey === "front" ? "翻到背面" : "翻回正面";

  ctx.restore();
}

function draw2D() {
  drawChipOnCanvas($("#canvas2d"), state.activeFace);
  if (state.step === 2 && state.activeSrcTab === "upload") syncTransformFields();
}

/* ---- 2D Drag, Corner Scale, Rotate & Snap ---- */
function bind2DInteractions() {
  const cvs = $("#canvas2d");
  const surface = $("#canvas3d");
  function point(e) {
    const rect = surface.getBoundingClientRect();
    const x = e.clientX - rect.left, y = e.clientY - rect.top;
    // Solve the perspective divide on the active face plane.
    const t = state.faceMatrix;
    const a = t.m11 - x * t.m14, b = t.m21 - x * t.m24, c = x * t.m44 - t.m41;
    const d = t.m12 - y * t.m14, f = t.m22 - y * t.m24, g = y * t.m44 - t.m42;
    const det = a * f - b * d;
    return [(c * f - b * g) / det, (a * g - c * d) / det];
  }
  const hitCtx = document.createElement("canvas").getContext("2d");
  const identity = (v) => v;
  surface.addEventListener("pointerdown", (e) => {
    if (!state.editCamera) return;
    // In layout mode even a miss must never start a camera gesture.
    e.preventDefault();
    if (e.button !== 0 || !e.isPrimary || !state.faceMatrix) return;
    const face = getFace();
    const m = getChipMetrics2D(cvs);
    const [sx, sy] = point(e);
    const grab = () => surface.setPointerCapture(e.pointerId);
    const wx = (sx - m.cx) / m.pxPerMm, wy = (m.cy - sy) / m.pxPerMm;

    const sel = getSelectedItem();
    if (sel && sel.visible !== false && state.editCamera) {
      const bb = computeBBox(getItemCompiled(sel));
      if (bb) {
        const x0 = m.toX(bb.minX) - 5, y0 = m.toY(bb.maxY) - 5;
        const bw = bb.w * m.pxPerMm + 10, bh = bb.h * m.pxPerMm + 10;
        if (Math.hypot(sx - (x0 + bw * 0.5), sy - (y0 - 20)) <= 11) {
          grab();
          state.drag2d = { mode: "rotate", item: sel, startAng: Math.atan2(wy - sel.transform.y, wx - sel.transform.x), baseRot: sel.transform.rotateDeg || 0 };
          return;
        }
        const corners = [[x0, y0], [x0 + bw, y0], [x0 + bw, y0 + bh], [x0, y0 + bh]];
        if (corners.some(([hx, hy]) => Math.hypot(sx - hx, sy - hy) <= 11)) {
          grab();
          state.drag2d = { mode: "scale", item: sel, baseScale: sel.transform.scale || 1, startDist: Math.max(1, Math.hypot(wx - sel.transform.x, wy - sel.transform.y)) };
          return;
        }
      }
    }

    // Earlier layers cover later ones. Prefer visible ink over empty bounding boxes.
    let target = null, region = -1;
    for (const it of face.items) {
      if (it.visible === false) continue;
      const layers = getItemCompiled(it);
      const bb = computeBBox(layers);
      if (!bb || wx < bb.minX - 1.2 || wx > bb.maxX + 1.2 || wy < bb.minY - 1.2 || wy > bb.maxY + 1.2) continue;
      if (it === sel || face.items.length === 1) target ??= it;
      const hit = layers.findIndex((lr) => lr.paths.some((p) => {
        drawPolyPath(hitCtx, p, identity, identity);
        return hitCtx.isPointInPath(wx, wy, "evenodd");
      }));
      if (hit < 0) continue;
      target = it;
      if (it.type === "image") region = hit;
      break;
    }
    if (target) {
      grab();
      face.selectedId = target.id;
      state.drag2d = { mode: "move", item: target, region, startX: wx, startY: wy, baseX: target.transform.x, baseY: target.transform.y };
      if (target !== sel) showItemControls(target);
      renderFaceItemsUI(); draw2D();
      return;
    }
    face.selectedId = null;
    renderFaceItemsUI();
    draw2D();
  });

  surface.addEventListener("pointermove", (e) => {
    if (!state.drag2d || !e.isPrimary) return;
    const d = state.drag2d;
    const m = getChipMetrics2D(cvs);
    if (!state.faceMatrix) return;
    const [sx, sy] = point(e);
    const wx = (sx - m.cx) / m.pxPerMm, wy = (m.cy - sy) / m.pxPerMm;
    if (!d.moved && d.mode === "move" && Math.hypot(wx - d.startX, wy - d.startY) * m.pxPerMm < 3) return;
    d.moved = true;
    if (d.mode === "move") {
      let nx = d.baseX + (wx - d.startX);
      let ny = d.baseY + (wy - d.startY);
      state.snapLines.x = false; state.snapLines.y = false;
      if (!e.shiftKey) {
        if (Math.abs(nx) < 0.7) { nx = 0; state.snapLines.x = true; }
        if (Math.abs(ny) < 0.7) { ny = 0; state.snapLines.y = true; }
      }
      d.item.transform.x = +Math.max(-40, Math.min(40, nx)).toFixed(2);
      d.item.transform.y = +Math.max(-40, Math.min(40, ny)).toFixed(2);
    } else if (d.mode === "scale") {
      const dist = Math.max(0.5, Math.hypot(wx - d.item.transform.x, wy - d.item.transform.y));
      d.item.transform.scale = +Math.max(0.1, Math.min(3, d.baseScale * (dist / d.startDist))).toFixed(2);
    } else if (d.mode === "rotate") {
      const ang = Math.atan2(wy - d.item.transform.y, wx - d.item.transform.x);
      let rot = d.baseRot + ((ang - d.startAng) * 180) / Math.PI;
      if (!e.shiftKey) {
        const snap = Math.round(rot / 15) * 15;
        if (Math.abs(rot - snap) < 4) rot = snap;
      }
      d.item.transform.rotateDeg = +rot.toFixed(0);
    }
    draw2D();
  });
  surface.addEventListener("lostpointercapture", () => {
    if (!state.drag2d) return;
    const { moved, region, item } = state.drag2d;
    if (!moved && region >= 0) {
      state.paintIndex = region;
      if (state.activeSrcTab !== "upload") showItemControls(item);
      renderImageControls();
    }
    state.drag2d = null;
    state.snapLines.x = false; state.snapLines.y = false;
    if (moved) { pushHistory(); scheduleRegenerate(90); }
    draw2D();
  });
}

// Map the edit handles and live artwork onto the actual chip face using WebGL's camera matrix.
function alignEditor({ mvp, pitch, dragging }) {
  const canvas = $("#canvas2d");
  const back = pitch < 0;
  if (dragging) {
    $("#camIsoBtn").classList.add("active");
    $("#camFrontBtn").classList.remove("active");
    $("#camBackBtn").classList.remove("active");
  }
  if (dragging && back !== (state.activeFace === "back")) {
    state.activeFace = back ? "back" : "front";
    renderStep2UI(); draw2D();
  }
  const hidden = back !== (state.activeFace === "back") || Math.abs(pitch) < 0.12 ||
    state.mixedPlate || (state.step === 4 && (state.spec.plate_count > 1 || +$("#rngClipZ").value < +$("#rngClipZ").max));
  canvas.style.visibility = hidden ? "hidden" : "";
  if (hidden) { state.faceMatrix = null; return; }
  const { w, h, pxPerMm, cx, cy } = getChipMetrics2D(canvas);
  const z = back ? 0 : (state.stats?.body_thickness_mm ?? state.spec.thickness_mm);
  const t = new DOMMatrix().translate(w / 2, h / 2).scale(w / 2, -h / 2)
    .multiply(new DOMMatrix(mvp)).translate(0, 0, z)
    .scale((back ? -1 : 1) / pxPerMm, -1 / pxPerMm).translate(-cx, -cy);
  t.m13 = t.m23 = t.m43 = 0;
  state.faceMatrix = t;
  canvas.style.transform = t.toString();
}

function ensureViewer3D() {
  if (state.viewer3d) return state.viewer3d;
  state.viewer3d = createStudioViewer($("#canvas3d"), {
    onCameraChange: alignEditor,
    printerProfile: state.spec?.printer_profile || "elegoo_cc",
  });
  const surface = $("#canvas3d");
  let tap;
  surface.addEventListener("pointerdown", e => {
    tap = state.step === 3 && e.isPrimary && e.button === 0 ? [e.clientX, e.clientY] : null;
  });
  surface.addEventListener("pointermove", e => {
    if (tap && Math.hypot(tap[0] - e.clientX, tap[1] - e.clientY) > 4) tap = null;
  });
  surface.addEventListener("pointerup", e => {
    if (tap && state.step === 3) focusPart(state.viewer3d.pickPart(e));
    tap = null;
  });
  state.viewer3d.setAutoSpin(false);
  state.viewer3d.setGridVisible(false);
  set3DCam("iso", 1);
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
      runs: state.stats?.part_runs?.[m.name],
      color: hexToRgb01(m.color),
      material: { spec: 0.22, shine: 32, rim: 0.12, alpha: 1.0 },
      visible: true,
    });
  });
  $("#toggleBedBtn").classList.toggle("active", state.showBedIn3D);
  state.viewer3d.setGridVisible(state.showBedIn3D);
}

function set3DCam(mode, duration = 280) {
  const back = mode === "back" || (mode === "iso" && state.activeFace === "back");
  const face = back ? "back" : "front";
  if (state.activeFace !== face) {
    state.activeFace = face;
    if (state.editCamera) {
      getFace().selectedId ??= getFace().items[0]?.id;
      showItemControls(getSelectedItem());
      duration = 0;
    }
    renderStep2UI(); draw2D();
  }
  const canvas = $("#canvas3d");
  const aspect = Math.max(1, canvas.clientHeight / canvas.clientWidth);
  const count = state.step !== 4 ? 1 : state.mixedPlate ? state.plateQueue.length : state.spec.plate_count || 1;
  const dist = aspect * (state.step === 4 && (state.showBedIn3D || count > 1) ? 430 : frameWidth(state.spec) * 1.9);
  const tilt = mode === "iso" ? 1.03 : 1.569;
  state.viewer3d.animateCameraTo(back ? Math.PI : 0, back ? -tilt : tilt, dist, [0, 0, (state.stats?.body_thickness_mm ?? state.spec.thickness_mm) / 2], duration);
  ["#camIsoBtn", "#camFrontBtn", "#camBackBtn"].forEach((s) => $(s).classList.remove("active"));
  $(mode === "front" ? "#camFrontBtn" : mode === "back" ? "#camBackBtn" : "#camIsoBtn").classList.add("active");
}

let mixRuns = [], batchSizes = [], batchRepeats = [], batchIndex = 0, arranging = false;
function startLayout() {
  arranging = true;
  for (const id of ["btnDownload3MF","btnDownloadSTL","btnExportMixedPlate3MF","downloadMixZip"]) $("#"+id).disabled = true;
}
function selectedChips() {
  const chips = mixedChips();
  return mixRuns[batchIndex].items.map(([i,n])=>({...chips[i],mix_qty:n}));
}
function showLayout(stats, switching) {
  arranging = false;
  if (!switching) {
    batchIndex = 0;
    mixRuns = stats.mix_runs || [];
    batchSizes = state.mixedPlate ? mixRuns.map(r=>r.items.reduce((s,[,n])=>s+n,0)) : stats.plate_runs.map(r=>r[0]);
    batchRepeats = state.mixedPlate ? mixRuns.map(r=>r.repeat) : stats.plate_runs.map(r=>r[1]);
  }
  $("#downloadMixZip").classList.toggle("hidden", !state.mixedPlate);
  $("#downloadMixZip").disabled = !stats.bed_fit;
  updateMixLabels();
  renderFilamentBar();
  const panel = $("#platePlan");
  const total = batchSizes.reduce((sum,n,i)=>sum+n*batchRepeats[i],0);
  const plates = batchRepeats.reduce((a,b)=>a+b,0);
  panel.classList.toggle("hidden", total <= 1);
  panel.replaceChildren();
  if (total>1) {
    const title = document.createElement("strong");
    title.textContent = total+" 枚 · "+plates+" 盘";
    panel.append(title);
    if (plates===1) panel.append("已自动排好");
    else if (batchSizes.length===1) panel.append("每盘 "+stats.plate_count+" 枚，同一文件打印 "+plates+" 次");
    else batchSizes.forEach((n,i) => {
      const b = document.createElement("button");
      b.classList.toggle("active",i===batchIndex);
      b.textContent = state.mixedPlate ? "方案"+(i+1)+" · "+n+"枚 × "+batchRepeats[i] : n+" 枚 × "+batchRepeats[i]+" 盘";
      b.onclick = () => {
        if (arranging || i===batchIndex) return;
        batchIndex = i;
        if (state.mixedPlate) previewMixedPlate(true);
        else regenerateModel(true);
      };
      panel.append(b);
    });
  }
  const label = state.mixedPlate ? "方案 "+(batchIndex+1) : "每盘 "+stats.plate_count+" 枚";
  $("#btnDownload3MF").textContent = plates>1 ? "下载"+label+" (.3MF)" : "下载打印文件 (.3MF)";
  $("#btnExportMixedPlate3MF").disabled = !stats.bed_fit;
  $("#btnExportMixedPlate3MF").classList.toggle("hidden", !state.plateQueue.length || state.mixedPlate);
  $$("#expCountBtns button").forEach(b => b.classList.toggle("active", !state.mixedPlate && +b.dataset.cnt===state.spec.plate_count));
}
function scheduleRegenerate(delay = 110) {
  startLayout();
  state.genSeq++;
  state.previewPending = state.step === 2;
  if (state.previewPending) draw2D();
  clearTimeout(state.regenTimer);
  state.regenTimer = setTimeout(regenerateModel, delay);
}

async function regenerateModel(switching = false) {
  startLayout();
  const seq = ++state.genSeq;
  $("#pipSpinner").classList.remove("hidden");
  try {
    const spec = buildPayloadSpec();
    if (state.step !== 4) spec.plate_count = 1;
    else if (switching) spec.plate_count = batchSizes[batchIndex];
    const buf = await apiPostBinary("generate", spec);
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
    state.previewPending = false;
    if (state.mixedPlate) {
      state.mixedPlate = false;
      state.showBedIn3D = state.step === 4 && state.spec.plate_count > 1;
      set3DCam("iso");
    }
    state.stats = meta.stats;
    state.printability = meta.printability;
    showLayout(meta.stats, switching);
    state.last3dMeshes = meshes;
    updateStatsUI();
    draw2D();
    uploadMeshesTo3D(meshes, meta.stats?.chip_centers || null);
  } catch (err) {
    toast(friendlyError(err, "模型生成遇到异常，请调整图案后重试"), 3600);
  } finally {
    if (seq === state.genSeq) {
      $("#pipSpinner").classList.add("hidden");
      if (state.previewPending) { state.previewPending = false; draw2D(); }
    }
  }
}

/* ---- Stats, Printability & Honest Rim Comparison ---- */
function canPolish(fk) {
  return state.printability?.[fk]?.checks?.some((c) => c.fix === "thicken" || c.fix === "clean_islands") &&
    getFace(fk).items.some((it) => it.visible !== false && (it.type === "image" || it.type === "icon"));
}

function syncMarkerButton() {
  const locate = state.step === 4 && !state.mixedPlate && state.spec.plate_count <= 1 &&
    ["front", "back"].some(fk => state.printability?.[fk]?.markers?.length);
  $("#issueChipText").textContent = !locate ? "查看打印建议" : state.showMarkers ? "隐藏标记" : "定位细节";
  $("#issueChipBtn").title = $("#issueChipText").textContent;
  return locate;
}

function updateStatsUI() {
  const st = state.stats, pr = state.printability;
  if (!st) return;
  const est = st.print_estimate || {};
  const minTxt = est.estimated_minutes != null ? `${Math.max(1, Math.round(est.estimated_minutes))} 分` : "--";
  $("#expTime").textContent = "约 " + minTxt;
  $("#expSwap").textContent = `${est.swap_count ?? 0} 次`;
  $("#expWeight").nextElementSibling.textContent = state.mixedPlate ? "本盘模型用料" : "单枚约重";
  $("#expWeight").textContent = (state.mixedPlate ? est.weight_g : est.single_chip_g) + " g";
  $("#expWasteNote").textContent = `预计冲料废料 ${est.flush_waste_g ?? 0}g（单枚约 ${est.per_chip_waste_g ?? 0}g）· 以切片软件为准`;
  if (est.eco_swaps !== undefined && est.full_swaps !== undefined) {
    $("#ecoSwapHint").textContent = `一体防碎 · ${est.eco_swaps}次换色`;
    $("#fullSwapHint").textContent = `双色贯穿 · ${est.full_swaps}次换色`;
  }
  const rimTxt = state.spec.rim_mode === "full" ? "燕尾贯穿芯" : "整圈实心芯";
  const edgeTxt = state.spec.edge_profile === "round" ? " · 圆角V槽" : "";
  const footprint = state.spec.outline && state.spec.outline !== "circle" ?
    outlines[state.spec.outline] + " " + frameWidth(state.spec).toFixed(1) + " × " + ((state.spec.diameter_mm+3.6)*(state.spec.outline === "bloom" ? 1.14 : 1)).toFixed(1) : state.spec.diameter_mm;
  $("#stageSpecBadge").textContent = `${footprint} × ${(state.stats?.body_thickness_mm ?? state.spec.thickness_mm).toFixed(1)} mm${edgeTxt} · ${rimTxt}`;

  if (pr) {
    const issues = new Map();
    const details = $("#issueDetails");
    details.replaceChildren();
    for (const fk of ["front", "back"]) {
      for (const c of pr[fk]?.checks || []) {
        if (c.level === "pass") continue;
        let message = c.title + "，" + c.detail;
        if (c.level === "warn" && c.id === "stroke" && c.fix === "thicken")
          message = "细线可能断开，建议放大图案或加粗笔画";
        if (c.level === "warn" && c.id === "gap")
          message = "相邻笔画可能粘连，建议增大间距";
        issues.set(message, issues.has(message) ? "正反面" : fk === "front" ? "正面" : "背面");
      }
    }
    for (const [message, side] of issues) {
      const row = document.createElement("div");
      row.textContent = side + " · " + message;
      details.append(row);
    }
    details.classList.toggle("hidden", !issues.size);
    const chip = $("#issueChipBtn");
    chip.className = "issue-chip " + pr.status;
    chip.classList.toggle("hidden", !issues.size);
    state.showMarkers = false;
    syncMarkerButton();

    const blocked = st.bed_fit === false;
    $("#checkSummaryBox").className = "check-compact " + (blocked ? "fail" : pr.status);
    $("#checkSummaryText").textContent = blocked ? "无法打印 · 超出打印区" :
      pr.status === "pass" ? "可打印 · 图案检查通过" :
      pr.status === "warn" ? "可打印 · 部分细节可能丢失" : "建议先修复 · 图案可能不完整";
    $("#btnOptimizeAll").classList.toggle("hidden", !["front", "back"].some(canPolish));
  }

  $("#checkSummaryBox").classList.toggle("hidden", !pr);
  if (!pr) {
    $("#issueChipBtn").classList.add("hidden");
    $("#issueDetails").classList.add("hidden");
  }
  showExportWarnings(st);
  if (state.step === 4 && (st.plate_count > 1 || state.mixedPlate)) {
    $("#stageSpecBadge").textContent = (state.mixedPlate ? "混排" : "本盘") + " " + st.plate_count + " 枚 · " + st.bbox_mm.slice(0,2).join(" × ") + " mm";
  }

  // Internal cavity alert (NFC / Magnet / 1-Yuan Coin!)
  const cm = st.cavity_mode || "none";
  const card = $("#cavityAlertCard");
  const requested = state.spec.cavity_mode || "none";
  if (state.mixedPlate) {
    const pauses = st.slicer_profile.pauses;
    card.classList.toggle("hidden", !pauses.length);
    card.textContent = pauses.map(([z, kind]) => "Z=" + z + " mm 放入" + ({ nfc: "NFC", coin: "硬币", magnet: "磁铁" })[kind]).join(" · ");
    $("#stageSpecBadge").textContent += " · " + st.color_count + " 色";
  } else if (requested !== "none" && (cm !== requested || st.cavity_height_mm < state.spec[requested + "_height_mm"])) {
    card.classList.remove("hidden");
    card.textContent = (!st.cavity_height_mm ? "未生成夹层。" : `夹层高度只有 ${st.cavity_height_mm} mm。`) +
      "请在「款式」中减小面层厚度，或更换更厚的筹码再导出。";
  } else if (cm !== "none" && st.nfc_pause_z_mm) {
    const nm = cm === "coin" ? "1 元硬币" : cm === "nfc" ? "NFC 贴纸" : "磁铁";
    const warn = cm === "magnet" ? "注意儿童误吞风险。" : cm === "coin" ? "仅作配重，请勿流通。" : "";
    card.classList.remove("hidden");
    card.innerHTML = `<div class="cavity-alert-head"><span>计划在第 ${st.nfc_pause_layer} 层（Z=${st.nfc_pause_z_mm}mm）放入${nm}</span></div><div>夹层 Ø${st.cavity_diameter_mm}×${st.cavity_height_mm}mm。请在切片预览中核实暂停，缺失时手动添加。${warn}</div>`;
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
function templateGroup(id) {
  if (id === "custom") return "rim";
  if (editions.some(t=>t.id===id)) return "featured";
  if (COLLECTION.some(t => t.id === id)) return "theme";
  return THEMES.some((t) => t.id === id) ? "theme" : "classic";
}

function templateStyle(t) {
  const p = state.presets.classic_palettes.find((x) => x.id === t.paletteId);
  return {
    rim_style: t.rim, rim_count: t.rimCount, rim_width_mm: t.rimWidth ?? 4.2,
    inner_ring_style: t.ring, hole_style: t.hole || "none", hole_diameter_mm: t.holeD ?? 3.6,
    edge_profile: t.edgeProfile ?? "chamfer", chamfer_mm: t.chamfer ?? 0.4,
    inner_groove_mm: t.groove ?? 0, inlay_depth_mm: t.inlayDepth ?? 0.8,
    palette: [...(t.colors || p.colors)], slot_map: { ...(t.slots || p.slots) },
  };
}

function renderStep1UI() {
  const tg = $("#templateGrid");
  const rimOnly = state.styleGroup === "rim";
  const featured = COLLECTION.find(t => t.id === state.activeTemplate);
  const themes = featured ? [featured, ...THEMES] : THEMES;
  const activeArt = editions.find(t=>t.id===state.activeTemplate);
  const picks = activeArt && !highlights.includes(activeArt) ? [activeArt,...highlights.slice(0,8)] : highlights;
  const entries = rimOnly ? BORDERS : state.styleGroup === "featured" ? picks : state.styleGroup === "theme" ? themes : TEMPLATE_DEFS;
  $$("#styleTabs button").forEach((b) => {
    b.classList.toggle("active", b.dataset.group === state.styleGroup);
    b.onclick = () => { state.styleGroup = b.dataset.group; renderStep1UI(); };
  });
  tg.replaceChildren();
  for (const t of entries) {
    const selected = rimOnly ? state.spec.rim_style === t.rim && state.spec.rim_count === t.rimCount : state.activeTemplate === t.id;
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = selected ? "tpl-card active" : "tpl-card";
    btn.setAttribute("aria-pressed", selected);
    btn.innerHTML = `<canvas width="160" height="160"></canvas><span>${t.name}</span>`;
    const style = rimOnly ? { rim_style: t.rim, rim_count: t.rimCount } : templateStyle(t);
    if (rimOnly && ["checker", "capsules", "diamonds", "chevrons"].includes(t.rim)) style.inner_ring_style = "none";
    if (rimOnly) drawChipOnCanvas(btn.firstChild, state.activeFace, 160, { ...state.spec, ...style });
    else drawMiniChip(btn.firstChild, { ...state.spec, ...style }, t);
    btn.onclick = () => {
      if (!rimOnly) return applyTemplate(t.id);
      Object.assign(state.spec, style);
      state.activeTemplate = "custom";
      pushHistory(); renderStep1UI(); draw2D(); scheduleRegenerate(60);
    };
    tg.append(btn);
  }

  $("#remix").onclick = () => {
    const pick = items => items[Math.floor(Math.random()*items.length)];
    const border = pick(BORDERS.filter(t => t.rim !== state.spec.rim_style));
    state.spec.outline = pick(Object.keys(outlines).filter(k => k !== (state.spec.outline || "circle")));
    state.spec.rim_style = border.rim;
    state.spec.rim_count = border.rimCount;
    state.spec.inner_ring_style = "none";
    state.activeTemplate = "custom";
    pushHistory(); syncAllUI(); set3DCam("iso"); scheduleRegenerate(0);
  };
  const shapes = $("#outlineGrid");
  shapes.replaceChildren();
  for (const [shape, name] of Object.entries(outlines)) {
    const b = document.createElement("button");
    b.dataset.shape = shape;
    b.setAttribute("aria-pressed", (state.spec.outline || "circle") === shape);
    const icon = document.createElement("canvas");
    icon.width = 64; icon.height = 50;
    const ctx = icon.getContext("2d");
    ctx.fillStyle = "#21594e"; framePath(ctx, shape, 32, 25, 19); ctx.fill();
    ctx.fillStyle = "#fff"; framePath(ctx, "circle", 32, 25, 12); ctx.fill();
    b.append(icon, name);
    b.onclick = () => {
      state.spec.outline = shape;
      pushHistory(); renderStep1UI(); set3DCam("iso"); scheduleRegenerate(0);
    };
    shapes.append(b);
  }
  const sizeLabel = s => {
    const outline = state.spec.outline;
    if (!outline || outline === "circle") return s.name;
    const height = (s.diameter_mm+3.6)*(outline === "bloom" ? 1.14 : 1);
    return frameWidth({ ...s, outline }).toFixed(1) + " × " + height.toFixed(1);
  };
  const sg = $("#sizePresetGrid");
  sg.innerHTML = (state.presets.size_presets || []).map((s) => `<button class="pill-btn ${Math.abs(state.spec.diameter_mm - s.diameter_mm) < 0.5 ? "active" : ""}" data-sz="${s.id}" type="button">${sizeLabel(s)}</button>`).join("");
  sg.querySelectorAll(".pill-btn").forEach((b) => {
    b.onclick = () => {
      const sz = state.presets.size_presets.find((x) => x.id === b.dataset.sz);
      const ratio = editionTransform({...state.spec, diameter_mm:sz.diameter_mm}).scale/editionTransform(state.spec).scale;
      for (const face of Object.values(state.faces)) {
        for (const item of face.items) {
          if (item.type==="icon" && item.meta?.iconId?.startsWith("art_")) item.transform.scale *= ratio;
        }
      }
      state.spec.diameter_mm = sz.diameter_mm;
      state.spec.thickness_mm = sz.thickness_mm;
      set3DCam("iso");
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
  $("#btnCopyToOtherFace").textContent = state.activeFace === "front" ? "复制到背面" : "复制到正面";
  $("#step2FaceTitle").textContent = state.activeFace === "front" ? "正面图案" : "背面图案";
  const ig = $("#iconLibGrid");
  if (!ig.childElementCount) {
    ig.innerHTML = ALL_ICONS.map((ic) => `<button class="icon-cell" data-icon="${ic.id}" title="${ic.name}" type="button">${ic.svg}</button>`).join("");
    ig.querySelectorAll(".icon-cell").forEach((b) => {
      b.onclick = () => {
        const face = getFace();
        const it = makeIconItem(b.dataset.icon);
        const selected = getSelectedItem();
        const sel = ["icon", "image"].includes(selected?.type) ? selected : face.items.find((x) => x.type === "icon" || x.type === "image");
        if (!state.iconStackMode && sel && (sel.type === "icon" || sel.type === "image")) {
          it.id = sel.id; it.transform = { ...sel.transform };
          face.items[face.items.indexOf(sel)] = it;
        } else {
          if (face.items.length > 0 && state.iconStackMode) it.transform = { x: 0, y: 2.8, scale: 0.58, rotateDeg: 0 };
          face.items.push(it);
        }
        face.selectedId = it.id;
        if (!state.iconStackMode && face.items.length === 1) {
          const limit = state.spec.diameter_mm / 2 - state.spec.rim_width_mm - 0.75;
          const overflow = getItemCompiled(it).some(l => l.paths.some(p => p.outer.some(([x, y]) => Math.hypot(x, y) > limit)));
          if (overflow) fitImage(it);
        }
        if (!state.iconStackMode && face.items.length === 2 && face.items.some(x => x.type === "text")) autoArrangeFace(state.activeFace);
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
  renderImageControls();
  $("#faceItemsCount").textContent = `本面元素 (${face.items.length})`;
  $("#btnClearFaceQuick").classList.toggle("hidden", face.items.length === 0);
  const bar = $("#faceItemsBar");
  const pal = state.spec.palette;
  bar.innerHTML = face.items.map((it) => {
    const col = pal[it.layersRaw?.[0]?.slot ?? 0] || "#888";
    return `<div class="elem-chip ${it.id === face.selectedId ? "active" : ""}" data-id="${it.id}"><i style="background:${col}" data-cycle-color="${it.id}" title="点击切换颜色"></i><span></span><button data-del="${it.id}" type="button" title="删除">×</button></div>`;
  }).join("");
  bar.querySelectorAll(".elem-chip span").forEach((el, i) => { el.textContent = face.items[i].label.slice(0, 14); });
  bar.querySelectorAll("[data-cycle-color]").forEach((dot) => {
    dot.onclick = (e) => {
      e.stopPropagation();
      const target = face.items.find((x) => x.id === dot.dataset.cycleColor);
      if (!target || !target.layersRaw?.length) return;
      if (target.type === "image") {
        face.selectedId = target.id;
        $('[data-src="upload"]').click();
        renderFaceItemsUI(); draw2D();
        return;
      }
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
      showItemControls(sel);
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

function partDiagram(role) {
  const amber = "#bb7007", grey = "#c9cecc";
  if (role === "core") return '<svg viewBox="0 0 28 28" aria-hidden="true"><rect x="1" y="7" width="26" height="14" rx="4" fill="#c9cecc"/><path d="M1 14H27" stroke="#bb7007" stroke-width="5"/></svg>';
  const art = role === "__front" ? '<path d="M14 7l2 4 5 1-3.5 3.5.7 5-4.2-2.4-4.2 2.4.7-5L7 12l5-1Z" fill="#bb7007"/>'
    : role === "__back" ? '<path d="M10 10h8v8h-8z" stroke="#bb7007" stroke-width="3" fill="none"/>' : "";
  return `<svg viewBox="0 0 28 28" aria-hidden="true">
    <circle cx="14" cy="14" r="10.9" stroke="${role === "rim_a" ? amber : grey}" stroke-width="5" fill="${role === "base" ? amber : "#fafaf7"}"/>
    <circle cx="14" cy="14" r="10.9" stroke="${role === "rim_b" ? amber : "#eef0ee"}" stroke-width="5" stroke-dasharray="4.2 7.21" fill="none"/>
    ${role === "inner_ring" ? '<circle cx="14" cy="14" r="10.9" stroke="#bb7007" stroke-width="2.5" stroke-dasharray="3 2.71" fill="none"/>' : ""}
    ${art}</svg>`;
}

let partTimer;
function focusPart(role, hover = false) {
  clearTimeout(partTimer);
  const row = Array.from($("#partAssignList").children).find(r => r.dataset.part === role);
  $$(".part-assign-row").forEach(r => r.classList.toggle("located", r === row));
  state.viewer3d?.highlightPart(row ? role : null);
  if (!row || hover) return;
  row.scrollIntoView({ block: "nearest" });
  partTimer = setTimeout(() => focusPart(null), 1400);
}

function renderStep3UI() {
  const pg = $("#palettePresetsGrid");
  pg.innerHTML = (state.presets.classic_palettes || []).map((p) => `<button class="pal-card ${p.colors.every((c, i) => c === state.spec.palette[i]) ? "active" : ""}" data-pid="${p.id}" type="button"><canvas width="92" height="92"></canvas><span>${p.name}</span></button>`).join("");
  pg.querySelectorAll(".pal-card").forEach((b) => {
    const p = state.presets.classic_palettes.find((x) => x.id === b.dataset.pid);
    drawMiniChip(b.querySelector("canvas"), { ...state.spec, palette: p.colors, slot_map: p.slots });
    b.onclick = () => {
      const palette = [...p.colors];
      const layers = Object.values(state.faces).flatMap((face) =>
        face.items.filter((it) => it.type === "image").flatMap((it) => it.layersRaw));
      const slots = layers.map((lr) => {
        const color = state.spec.palette[lr.slot];
        if (!palette.includes(color)) palette.push(color);
        return palette.indexOf(color);
      });
      if (palette.length > 8) return toast("保留图片原色会超过 8 色，请先合并部分色区。");
      layers.forEach((lr, i) => { lr.slot = slots[i]; });
      state.spec.palette = palette;
      state.spec.slot_map = { ...state.spec.slot_map, ...p.slots };
      // Re-map graphics so they stay high-contrast against the new base
      ["front", "back"].forEach((fk) => getFace(fk).items.forEach((it) => {
        if (it.type === "image") return;
        if (it.type === "text" || it.type === "qr") it.layersRaw[0].slot = highContrastSlot(state.spec.slot_map.base, state.spec.palette);
        else it.layersRaw.forEach((lr) => {
          lr.slot = Math.min(palette.length - 1, lr.slot);
          if (palette[lr.slot] === palette[state.spec.slot_map.base]) lr.slot = highContrastSlot(state.spec.slot_map.base, palette);
        });
      }));
      pushHistory(); syncAllUI(); scheduleRegenerate(50);
    };
  });

  const pal = state.spec.palette;
  const parts = [["base", "中心底色"], ["core", "侧面夹层"], ["rim_a", "外圈底色"]];
  if (state.spec.rim_style !== "smooth") parts.push(["rim_b", "外圈色块"]);
  if (state.spec.inner_ring_style !== "none") parts.push(["inner_ring", "外圈刻度"]);
  const pl = $("#partAssignList");
  const frontCur = state.faces.front.items[0]?.layersRaw?.[0]?.slot;
  const backCur = state.faces.back.items[0]?.layersRaw?.[0]?.slot;
  const faceRows = [];
  if (state.faces.front.items.length) faceRows.push(["__front", "正面图案", frontCur]);
  if (state.faces.back.items.length) faceRows.push(["__back", "背面图案", backCur]);
  pl.innerHTML = parts.map(([k, lbl]) => `
    <div class="part-assign-row" data-part="${k}">
      <button type="button" class="part-name">${partDiagram(k)}${lbl}</button>
      <div class="slot-dots">
        ${pal.map((c, idx) => `<button class="slot-dot-pick ${state.spec.slot_map[k] === idx ? "active" : ""}" style="background:${c}" data-role="${k}" data-idx="${idx}" title="${swatchName(c)}" type="button"></button>`).join("")}
      </div>
    </div>`).join("") + faceRows.map(([k, lbl, cur]) => `
    <div class="part-assign-row" data-part="${k}">
      <button type="button" class="part-name">${partDiagram(k)}${lbl}</button>
      <div class="slot-dots">
        ${getFace(k.slice(2)).items.some((it) => it.type === "image")
          ? '<button class="link-btn" type="button" data-face-role="' + k + '">分区配色 →</button>'
          : pal.map((c, idx) => `<button class="slot-dot-pick ${cur === idx ? "active" : ""}" style="background:${c}" data-face-role="${k}" data-idx="${idx}" title="${swatchName(c)}" type="button"></button>`).join("")}
      </div>
    </div>`).join("");
  for (const row of pl.children) {
    const role = row.dataset.part;
    row.querySelector(".part-name").onpointerenter = e => { if (e.pointerType === "mouse") focusPart(role, true); };
    row.querySelector(".part-name").onpointerleave = () => focusPart(null);
    row.querySelector(".part-name").onclick = () => {
      if (role.startsWith("__")) set3DCam(role.slice(2));
      else if (role !== "core" && Math.abs(state.viewer3d.getCamera().pitch) < 0.3) set3DCam("iso");
      if (role === "core") {
        const aspect = Math.max(1, $("#canvas3d").clientHeight / $("#canvas3d").clientWidth);
        state.viewer3d.animateCameraTo(0, 0.12, aspect * frameWidth(state.spec) * 1.8, [0, 0, state.spec.thickness_mm / 2], 260);
      }
      focusPart(role);
    };
  }
  pl.querySelectorAll("[data-role]").forEach((b) => {
    b.onclick = () => {
      focusPart(null);
      state.spec.slot_map[b.dataset.role] = Number(b.dataset.idx);
      pushHistory(); renderStep3UI(); draw2D(); scheduleRegenerate(50);
    };
  });
  pl.querySelectorAll("[data-face-role]").forEach((b) => {
    b.onclick = () => {
      focusPart(null);
      const fk = b.dataset.faceRole === "__front" ? "front" : "back";
      if (b.dataset.idx === undefined) {
        set3DCam(fk);
        getFace().selectedId = getFace().items.find((it) => it.type === "image").id;
        renderStep2UI();
        gotoStep(2);
        return;
      }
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
      pushHistory();
      state.viewer3d?.setFinishStyle(state.spec.finish_style);
      renderStep3UI();
    };
  });
}

function renderFilamentBar() {
  const strip = $("#slotStrip");
  const mixed = state.mixedPlate && state.stats?.plate_colors;
  $(".fb-label").textContent = mixed ? "本盘用色" : "全局配色";
  const pal = mixed || state.spec.palette;
  strip.innerHTML = pal.map((hex, i) => {
    const fg = relLum(hex) > 0.45 ? "#1C1F23" : "#FAF8F3";
    return `<button class="slot-chip" data-slot="${i}" type="button"><span class="slot-chip-dot" style="background:${hex};color:${fg}">${i + 1}</span><span>${swatchName(hex)}</span></button>`;
  }).join("") + (!mixed && pal.length < 8 ? `<button class="slot-add-btn" id="btnAddSlot" type="button">+ 加颜色</button>` : "");

  strip.querySelectorAll(".slot-chip").forEach((b) => {
    if (mixed) b.disabled = true;
    else b.onclick = (e) => openSwatchPopover(Number(b.dataset.slot), e.currentTarget);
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

function showExportWarnings(stats) {
  const warnings = [];
  if (stats?.body_thickness_mm > state.spec.thickness_mm) {
    warnings.push("已为夹层自动加厚至 " + stats.body_thickness_mm + " mm");
  }
  if (stats?.bed_fit === false) {
    const [w, h] = stats.bbox_mm;
    warnings.push("排版 " + w + " × " + h + " mm 超出可用打印区，请减少数量或分盘。");
  }
  for (const fk of ["front", "back"]) {
    const scan = verifyQrFaceScannable(fk);
    if (scan && !scan.ok) {
      warnings.push(`${fk === "front" ? "正面" : "背面"}二维码可能无法扫码：${scan.reasons.join("；")}，请先调整再打印。`);
    }
  }
  $("#btnDownload3MF").disabled = arranging || stats?.bed_fit === false;
  $("#btnDownloadSTL").disabled = Boolean(arranging || state.mixedPlate || stats?.bed_fit === false);
  const box = $("#exportWarnings");
  box.textContent = warnings.join("\n");
  box.classList.toggle("hidden", !warnings.length);
}

function renderStep4UI() {
  showExportWarnings(state.stats);
  $("#toggleSilkBtn").classList.toggle("active", state.spec.finish_style === "silk");
  $$("#nozzleBtns .pill-btn").forEach((b) => b.classList.toggle("active", Math.abs(parseFloat(b.dataset.nozzle) - state.spec.nozzle_mm) < 0.02));
  $("#printQuantity").value = state.spec.plate_count || 1;
  $$("#expCountBtns .pill-btn").forEach(b => b.classList.toggle("active", !state.mixedPlate && Number(b.dataset.cnt) === state.spec.plate_count));
  $$("#cavityModeBtns .pill-btn").forEach((b) => b.classList.toggle("active", b.dataset.cav === (state.spec.cavity_mode || "none")));
  $$("#holeStyleGrid .pill-btn").forEach((b) => b.classList.toggle("active", b.dataset.hole === (state.spec.hole_style || "none")));
  $$("#backPlateBtns .pill-btn").forEach((b) => b.classList.toggle("active", b.dataset.plate === (state.spec.back_plate_type || "textured_pei")));
  $("#selCraftMode").value = state.spec.craft_mode || "flush";
  const qn = state.plateQueue.length;
  renderMixList();
  $("#btnClearPlateQueue").classList.toggle("hidden", qn === 0);
  $("#btnExportMixedPlate3MF").classList.toggle("hidden", qn === 0 || state.mixedPlate);
}

function syncAllUI() {
  renderStep1UI();
  renderStep2UI();
  renderStep3UI();
  renderStep4UI();
  renderFilamentBar();
  draw2D();
}

function showItemControls(item) {
  if (!item) return;
  const tab = item.type === "image" ? "upload" : item.type;
  document.querySelector('[data-src="' + tab + '"]')?.click();
  $("#btnUpdateText").classList.toggle("hidden", item.type !== "text");
  if (item.type === "text") $("#txtGraphicInput").value = item.meta.text;
  if (item.type === "qr") {
    $("#qrTextInput").value = item.meta.text;
    state.qrStyle = item.meta.style || "square";
    $$("#qrStyleBtns button").forEach((b) => b.classList.toggle("active", b.dataset.qstyle === state.qrStyle));
  }
}

function toggleArtworkEditing() {
  const saved = state.editCamera;
  if (!saved) {
    const camera = state.viewer3d.getCamera();
    state.editCamera = { ...camera, face: state.activeFace, preset: $("#viewTools .active")?.id };
    getFace().selectedId ??= getFace().items[0]?.id;
    gotoStep(2);
    showItemControls(getSelectedItem());
    set3DCam(state.activeFace, 0);
  } else {
    state.editCamera = null;
    if (saved.face === state.activeFace) {
      state.viewer3d.animateCameraTo(saved.yaw, saved.pitch, saved.dist, saved.target, 200);
      $$("#viewTools button").forEach((b) => b.classList.toggle("active", b.id === saved.preset));
    } else set3DCam("iso");
  }
  $("#feltStage").classList.toggle("editing", !!state.editCamera);
  $("#editArtwork span").textContent = saved ? "调整图案" : "完成";
  $("#editArtwork path").setAttribute("d", saved ? "M4 16 16 4a2.8 2.8 0 0 1 4 4L8 20l-5 1zM14 6l4 4" : "M4 12l5 5L20 6");
  $("#artHint").textContent = saved ? "点画布下方「调整图案」可移动、缩放和选色" : "拖选框移动，拉四角缩放，点图案选色";
  $("#viewHint").textContent = saved ? "拖动转筹码 · 滚轮缩放视野" : "视角已锁定 · 按 Esc 完成";
  $("#canvas3d").setAttribute("aria-label", saved ? "拖动转筹码，滚轮缩放视野" : "拖动图案，拉四角缩放，点图案选色");
  draw2D();
}

function gotoStep(n) {
  if (state.step === 3 && n !== 3) focusPart(null);
  if (n !== 2 && state.editCamera) toggleArtworkEditing();
  $("#editArtwork").classList.toggle("hidden", n === 4);
  $("#btnTopExport").classList.toggle("hidden", n === 4);
  const changePlate = (state.step === 4) !== (n === 4) && (state.spec.plate_count > 1 || state.mixedPlate || arranging);
  state.step = n;
  state.showMarkers = false;
  syncMarkerButton();
  $("#expanded3DTools").classList.toggle("hidden", n !== 4);

  if (n !== 4 && state.showBedIn3D) { state.showBedIn3D = false; state.viewer3d.setGridVisible(false); }
  if (n !== 4 && +$("#rngClipZ").value < +$("#rngClipZ").max) {
    $("#rngClipZ").value = $("#rngClipZ").max;
    state.viewer3d.setClipZ(null);
  }
  if (changePlate) {
    state.mixedPlate = false;
    state.showBedIn3D = n === 4;
    scheduleRegenerate(30);
    set3DCam("iso");
  }
  $$(".step-pill").forEach((b) => {
    const sn = Number(b.dataset.step);
    b.classList.toggle("active", sn === n);
    b.classList.toggle("done", sn < n);
  });
  [1, 2, 3, 4].forEach((i) => $(`#stepPane${i}`).classList.toggle("hidden", i !== n));
  if (n === 1) {
    if (getFace().items.some((it) => it.type === "image")) state.styleGroup = "rim";
    renderStep1UI();
  }
  if (n === 2) {
    if (currentImage()) $('[data-src="upload"]').click();
    renderFaceItemsUI();
  }
  if (n === 3) renderStep3UI();
  if (n === 4) { renderStep4UI(); updateStatsUI(); }
  draw2D();
}

/* ---- Apply Template (supports 1-click full Scoring Set!) ---- */
async function applyTemplate(tplId) {
  const t = CATALOG.find((x) => x.id === tplId) || TEMPLATE_DEFS[0];
  currentProject = null;
  state.activeTemplate = t.id;
  state.activeFace = "front";
  set3DCam("iso");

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
      state.plateQueue.push({ ...sp, mix_name: String(ps.value)+" 分", mix_qty: 1 });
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

  Object.assign(state.spec, templateStyle(t));
  state.spec.plate_count = 1;

  state.faces.front = { items: [], selectedId: null };
  state.faces.back = { items: [], selectedId: null };
  const frontSlot = t.rim === "five_band" ? (state.spec.slot_map.inner_ring ?? 1) : highContrastSlot(state.spec.slot_map.base, state.spec.palette);
  if (t.art) {
    state.faces.front.items.push(editionItem(t,state.spec));
    state.faces.back.items.push(editionItem(t,state.spec));
  } else if (t.icon) {
    const item = makeIconItem(t.icon, frontSlot);
    if (t.group && !t.text) fitImage(item);
    state.faces.front.items.push(item);
  }
  if (t.text) {
    const caption = await addTextItem("front", t.text, "straight", { fontId: "harmony", wMm: 22.0, allowWasmLazy: false });
    if (caption) caption.meta.templateCaption = true;
  }
  if (state.faces.front.items.length > 1) autoArrangeFace("front");
  if (t.backQr) addQrItem("back", "https://elegoo.com", "square");
  else if (t.backText) await addTextItem("back", t.backText, "straight", { fontId: "harmony", wMm: 22.0, allowWasmLazy: false });
  else if (t.backIcon) {
    const back = makeIconItem(t.backIcon, highContrastSlot(state.spec.slot_map.base, state.spec.palette));
    if (t.group) fitImage(back);
    state.faces.back.items.push(back);
  }
  else if (t.icon) state.faces.back.items.push(makeIconItem(t.icon, highContrastSlot(state.spec.slot_map.base, state.spec.palette)));
  state.faces.front.selectedId = null;
  state.faces.back.selectedId = null;

  pushHistory(); syncAllUI(); scheduleRegenerate(40);
}

/* ---- Image placement and color controls ---- */
function fitImage(item) {
  const rotateDeg = item.transform.rotateDeg || 0;
  const layers = getItemCompiled({ ...item, transform: { ...defaultTf(), rotateDeg } });
  const bb = computeBBox(layers);
  if (!bb) return;
  const spec = state.spec;
  const radius = spec.diameter_mm / 2;
  const safeR = radius - (spec.rim_width_mm || 4.2) - 1.1;
  const holeY = radius - Math.max(1.6, Math.min(2.4, radius * 0.095)) - spec.hole_diameter_mm / 2;
  let scale = 1.4;
  for (const layer of layers) {
    for (const path of layer.paths) {
      for (const [x, y] of path.outer) {
        scale = Math.min(scale, safeR / Math.hypot(x - bb.cx, y - bb.cy));
        if (spec.hole_style === "inner_hole" && y > bb.cy) {
          scale = Math.min(scale, (holeY - spec.hole_diameter_mm / 2 - 2.1) / (y - bb.cy));
        }
      }
    }
  }
  item.transform = { x: -bb.cx * scale, y: -bb.cy * scale, scale, rotateDeg };
}

function currentImage() {
  const selected = getSelectedItem();
  return selected?.type === "image" ? selected : getFace().items.find((it) => it.type === "image");
}

function syncTransformFields() {
  const item = currentImage();
  if (!item) return;
  for (const field of $$("#imageAdjust [data-tf]")) {
    if (field === document.activeElement && field.type === "number") continue;
    const key = field.dataset.tf;
    const val = item.transform[key];
    field.value = key === "scale" ? Math.round(val * 100) : key === "rotateDeg" ? (Math.abs(val) <= 180 ? val : ((val % 360 + 540) % 360) - 180) : +val.toFixed(2);
  }
}

function paintRegion(item, color) {
  const layer = item.layersRaw[state.paintIndex];
  const pal = state.spec.palette;
  if (color === pal[layer.slot]) return;
  let slot = pal.indexOf(color);
  if (slot < 0) {
    const used = new Set(Object.values(state.spec.slot_map));
    for (const face of Object.values(state.faces)) {
      for (const it of face.items) for (const lr of it.layersRaw) if (lr !== layer) used.add(lr.slot);
    }
    slot = pal.findIndex((c, i) => !used.has(i) && item.meta.addedColors?.includes(c));
    if (slot >= 0) {
      pal[slot] = color;
    } else {
      if (pal.length >= 8) return toast("已有 8 种颜色，请选用底栏已有的颜色，或先删除一种。");
      slot = pal.push(color) - 1;
    }
    if (!item.meta.addedColors?.includes(color)) (item.meta.addedColors ??= []).push(color);
  }
  layer.slot = slot;
  getFace().selectedId = item.id;
  pushHistory(); renderFilamentBar(); renderFaceItemsUI(); draw2D(); scheduleRegenerate(50);
}

function renderImageControls() {
  const vi = state.imageSources[state.activeFace];
  const item = currentImage();
  const source = vi && (vi.error || item?.meta?.sourceId === vi.sourceId) ? vi : null;
  const hidden = !item && !source?.error;
  $("#vecControlsWrap").classList.toggle("hidden", Boolean(hidden));
  if (hidden) return;
  $("#traceSettings").classList.toggle("hidden", !source);
  $("#imageAdjust").classList.toggle("hidden", !item || Boolean(source?.error));
  $("#imagePaint").classList.toggle("hidden", !item || Boolean(source?.error));
  $("#imageName").textContent = source?.label || item.label;
  $("#imageInfo").textContent = source ? `${source.imageData.width} × ${source.imageData.height} px` : "已保存的图案 · 换图可重新提取轮廓";
  const src = $("#vecSrcPreview");
  src.classList.toggle("hidden", !source);
  $("#vecNote").textContent = source?.error || "";
  if (source) {
    if (src.src !== source.url) src.src = source.url;
    src.classList.toggle("picking", Boolean(source.eyedropper));
    $("#btnEyedropper").textContent = source.eyedropper ? "点原图去底" : "选背景色";
    const settings = source.error ? source : item.meta;
    $("#chkVecRemoveBg").checked = settings.removeBg;
    $("#chkVecBorder").checked = settings.border;
    $("#outlineOption").classList.toggle("hidden", settings.mode !== "color");
    $("#vecColorLimit").classList.toggle("hidden", settings.mode !== "color");
    $("#vecColorLimit").value = settings.maxColors;
    $$("#vecModeBtns button").forEach((b) => b.classList.toggle("active", b.dataset.vmode === settings.mode));
    if (source.error) return;
  }
  syncTransformFields();
  const pal = state.spec.palette;
  const layers = item.layersRaw;
  state.paintIndex = Math.min(state.paintIndex, layers.length - 1);
  const layer = layers[state.paintIndex];
  const regionName = layer.label === "描边" ? "描边" : `色区 ${state.paintIndex + 1}`;
  $("#regionName").textContent = `${regionName} · ${swatchName(pal[layer.slot])}`;
  const original = $("#useSourceColor");
  original.classList.toggle("hidden", !layer.sourceColor || item.meta.mode !== "color");
  original.title = layer.sourceColor || "";
  original.onclick = () => paintRegion(item, layer.sourceColor);
  const cap = $("#imageColorCount");
  if (cap) cap.textContent = `已用 ${pal.length}/8 色`;
  const strip = $("#imageRegions");
  strip.replaceChildren();
  layers.forEach((lr, index) => {
    const b = document.createElement("button");
    b.type = "button";
    b.className = lr === layer ? "region active" : "region";
    b.title = lr.label === "描边" ? "描边" : `色区 ${index + 1}`;
    b.setAttribute("aria-pressed", lr === layer);
    b.innerHTML = '<canvas width="144" height="144"></canvas><i></i>';
    b.lastChild.style.background = pal[lr.slot];
    const ctx = b.firstChild.getContext("2d");
    // Show the visible part of each color, including knockout holes, in the same order as export.
    for (let i = layers.length - 1; i >= 0; i--) {
      ctx.fillStyle = i === index ? "#155544" : "#CFD7D4";
      for (const p of layers[i].paths) {
        drawPolyPath(ctx, p, (x) => 72 + x * 5, (y) => 72 - y * 5);
        ctx.fill("evenodd");
      }
    }
    b.onclick = () => {
      state.paintIndex = index;
      getFace().selectedId = item.id;
      renderImageControls(); draw2D();
    };
    strip.append(b);
  });
  const choices = $("#imageColors");
  choices.replaceChildren();
  const inUse = [...new Set(pal)];
  const extras = state.presets.elegoo_swatches.map((s) => s.hex).filter((c) => !inUse.includes(c));
  const addSwatch = (c, tag) => {
    const b = document.createElement("button");
    b.type = "button";
    b.title = tag ? `${swatchName(c)}（${tag}）` : swatchName(c);
    b.className = c === pal[layer.slot] ? "paint-swatch active" : "paint-swatch";
    b.style.background = c;
    b.onclick = () => paintRegion(item, c);
    choices.append(b);
  };
  inUse.forEach((c) => addSwatch(c, "已在筹码中，零新增换色"));
  if (extras.length) {
    const sep = document.createElement("div");
    sep.className = "image-color-sep";
    choices.append(sep);
    extras.forEach((c) => addSwatch(c, "新增一卷耗材"));
  }
  const custom = document.createElement("label");
  custom.className = "custom-paint";
  custom.title = "自定义颜色";
  custom.innerHTML = '<input type="color" aria-label="自定义色区颜色" />';
  custom.firstChild.value = pal[layer.slot];
  custom.firstChild.onchange = (e) => paintRegion(item, e.target.value.toUpperCase());
  choices.append(custom);
}

function applyVectorizedImage(changes = {}) {
  const vi = state.imageSources[state.activeFace];
  const face = getFace();
  const existing = currentImage()?.meta?.sourceId === vi.sourceId ? currentImage() : null;
  const { mode, maxColors, removeBg, bgPickRgb, border } = { ...(vi.error || !existing ? vi : existing.meta), ...changes };
  const settings = { mode, maxColors, removeBg, bgPickRgb, border };
  const pal = state.spec.palette;
  const base = state.spec.slot_map.base;
  const res = vectorizeImageData(vi.imageData, {
    ...settings, smoothLevel: 2, detailLevel: 3, targetSizeMm: 24,
    includeBorder: border !== false,
  });
  if (!res.layers.length) {
    Object.assign(vi, settings, { error: "没有识别到图案，原设计已保留。试试关闭去底或切换模式。" });
    renderImageControls();
    return;
  }
  vi.error = "";

  const selected = getSelectedItem();
  const prev = existing || (["image", "icon"].includes(selected?.type) ? selected : face.items.find((x) => x.type === "image" || x.type === "icon"));
  // Reclaim only colors added by the replaced image and unused anywhere else.
  const used = new Set(Object.values(state.spec.slot_map));
  for (const side of Object.values(state.faces)) {
    for (const it of side.items) if (it !== prev) it.layersRaw.forEach((lr) => used.add(lr.slot));
  }
  if (existing) existing.layersRaw.forEach((lr) => used.add(lr.slot));
  while (pal.length > 2 && !used.has(pal.length - 1) && prev?.meta?.addedColors?.includes(pal.at(-1))) pal.pop();
  const contrast = highContrastSlot(base, pal);
  const oldLength = pal.length;
  const layersRaw = res.layers.map((lr, i) => {
    let slot = contrast;
    if (mode === "color") {
      const color = snapToRealFilament(lr.color);
      if (!pal.includes(color) && pal.length < 8) pal.push(color);
      slot = nearestSlot(color, pal);
    }
    return { slot, label: `色${i + 1}`, sourceColor: lr.color, paths: lr.paths };
  });
  if (layersRaw.every((lr) => wcagContrast(pal[lr.slot], pal[base]) < 1.4)) layersRaw.forEach((lr) => { lr.slot = contrast; });
  if (mode === "color") {
    settings.border = border ?? layersRaw.some((lr) => wcagContrast(pal[lr.slot], pal[base]) < 1.4);
    if (settings.border && res.borderPaths?.length) layersRaw.push({ slot: contrast, label: "描边", paths: res.borderPaths });
  }
  if (existing && existing.meta.mode === mode) {
    for (const layer of layersRaw) {
      const old = existing.layersRaw.find((lr) => layer.sourceColor ? lr.sourceColor === layer.sourceColor : lr.label === "描边");
      if (old) layer.slot = old.slot;
    }
  }
  const addedColors = [...new Set([...(existing?.meta.addedColors || []), ...pal.slice(oldLength)])];
  const meta = { kind: "image", sourceId: vi.sourceId, sourcePng: vi.url, addedColors, ...settings };
  if (existing) {
    Object.assign(existing, { layersRaw, meta });
    face.selectedId = existing.id;
  } else {
    const item = { id: uid("img"), type: "image", label: vi.label, layersRaw, meta, transform: defaultTf(), visible: true };
    face.items = face.items.filter((x) => !x.meta?.templateCaption);
    state.paintIndex = 0;
    if (prev) face.items[face.items.indexOf(prev)] = item;
    else face.items.push(item);
    if (face.items.length === 1) fitImage(item);
    else if (face.items.length === 2 && face.items.some((x) => x.type === "text")) autoArrangeFace(state.activeFace);
    else if (prev) item.transform = { ...prev.transform };
    face.selectedId = item.id;
  }
  pushHistory(); renderFilamentBar(); renderFaceItemsUI(); draw2D(); scheduleRegenerate(60);
}

async function insertImage(url, label, mode = "color", vector = false) {
  const faceKey = state.activeFace;
  const face = getFace();
  const loaded = await loadImageToCanvas(url, vector ? 1280 : 800, vector);
  if (state.activeFace !== faceKey || face !== getFace()) return;
  state.imageSources[faceKey] = {
    sourceId: uid("src"), imageData: loaded.imageData, url: loaded.canvas.toDataURL("image/png"),
    label, mode, maxColors: 4, removeBg: true, bgPickRgb: null,
  };
  gotoStep(2);
  $('[data-src="upload"]').click();
  applyVectorizedImage();
}

async function handleFileDrop(file) {
  if (!file) return;
  const low = file.name.toLowerCase();
  if (low.endsWith(".3mf")) {
    try {
      const b64 = await new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(reader.result.split(",")[1]);
        reader.onerror = () => reject(reader.error);
        reader.readAsDataURL(file);
      });
      const data = await apiPostJson("extract-3mf-recipe", { data_b64: b64 });
      currentProject = null;
      loadRecipe(data.recipe);
      pushHistory(); syncAllUI();
      if (data.recipe.mixed && state.plateQueue.length) {
        gotoStep(4);
        await previewMixedPlate();
      } else scheduleRegenerate(40);
      toast("已还原 3MF 设计");
    } catch (err) { toast(err.message); }
    return;
  }
  if (low.endsWith(".json")) {
    try {
      const data = JSON.parse(await file.text());
      currentProject = null;
      loadRecipe(data);
      pushHistory(); syncAllUI(); scheduleRegenerate(40); toast("已载入配方");
    } catch { toast("配方格式有误"); }
    return;
  }
  try {
    const url = URL.createObjectURL(low.endsWith(".svg") ? file.slice(0, file.size, "image/svg+xml") : file);
    try {
      await insertImage(url, file.name, "color", low.endsWith(".svg"));
    } finally {
      URL.revokeObjectURL(url);
    }
  } catch { toast("图片读取失败，请选择 PNG、JPG、WebP 或 SVG 文件"); }
}

/* ---- Export + Showcase Card + Mixed Plate ---- */
function updateMixLabels() {
  const total = state.plateQueue.reduce((sum,sp)=>sum+(sp.mix_qty || 1),0);
  $("#plateQueueCount").textContent = total ? "混排 "+total+" 枚" : "看混排";
  const active = state.mixedPlate ? new Map(mixRuns[batchIndex]?.items) : null;
  $$("#mixList span").forEach((el,i)=>{
    const sp = state.plateQueue[i];
    if (!sp) return;
    const desc = sp.mix_name || outlines[sp.outline || "circle"]+" "+sp.diameter_mm+"mm";
    el.textContent = (i+1)+". "+desc+(active ? " · 本盘 "+(active.get(i)||0) : "");
    el.title = el.textContent;
  });
}
function renderMixList() {
  const list = $("#mixList");
  const scroll = list.scrollTop;
  list.classList.toggle("hidden", !state.plateQueue.length);
  list.replaceChildren();
  state.plateQueue.forEach((sp,i)=>{
    const row = document.createElement("label");
    row.innerHTML = '<canvas></canvas><span></span><input type="number" min="1" required step="1" inputmode="numeric"><button type="button">×</button>';
    drawChipOnCanvas(row.firstChild,"front",120,sp,{items:[{layersRaw:sp.front_layers || [],transform:defaultTf()}]});
    const input = row.querySelector("input");
    input.value = sp.mix_qty || 1;
    input.setAttribute("aria-label","第"+(i+1)+"款数量");
    input.oninput = () => {
      clearTimeout(state.regenTimer);
      state.genSeq++;
      startLayout();
      const n = input.valueAsNumber;
      if (!Number.isSafeInteger(n) || n<1) {
        $("#pipSpinner").classList.add("hidden");
        $("#platePlan").classList.remove("hidden");
        $("#platePlan").textContent = "每款请输入大于 0 的整数";
        return;
      }
      sp.mix_qty = n;
      pushHistory(); updateMixLabels();
      state.regenTimer = setTimeout(()=>previewMixedPlate(),320);
    };
    input.onblur = () => {
      if (!Number.isSafeInteger(input.valueAsNumber) || input.valueAsNumber<1) {
        input.value = sp.mix_qty || 1;
        input.oninput();
      }
    };
    row.lastChild.setAttribute("aria-label","移除第"+(i+1)+"款");
    row.lastChild.onclick = () => {
      state.plateQueue.splice(i,1);
      if (!state.plateQueue.length) return $("#btnClearPlateQueue").click();
      pushHistory(); renderStep4UI(); previewMixedPlate();
    };
    list.append(row);
  });
  list.scrollTop = scroll;
  updateMixLabels();
}
function mixedChips() {
  const { nozzle_mm, layer_height_mm, back_plate_type } = state.spec;
  return state.plateQueue.map(sp => ({ ...sp, nozzle_mm, layer_height_mm, back_plate_type, printer_profile: "elegoo_cc" }));
}
async function previewMixedPlate(switching = false) {
  if (!state.plateQueue.length) return toast("请先点「+ 加入这枚」");
  startLayout();
  clearTimeout(state.regenTimer);
  const seq = ++state.genSeq;
  state.showBedIn3D = true;
  $("#toggleBedBtn").classList.add("active");
  $("#pipSpinner").classList.remove("hidden");
  try {
    const buf = await apiPostBinary("generate-plate", { chips: switching ? selectedChips() : mixedChips(), printer_profile: state.spec.printer_profile });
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
    if (state.step !== 4 || state.genSeq !== seq) return;
    state.mixedPlate = true;
    state.stats = meta.stats;
    state.last3dMeshes = meshes;
    state.printability = null;
    showLayout(meta.stats, switching);
    updateStatsUI();
    uploadMeshesTo3D(meshes, meta.stats?.chip_centers || null);
    const n = meta.stats.plate_count;
    set3DCam("iso");
    toast(`当前盘共 ${n} 枚`);
  } catch (err) { toast(friendlyError(err, "整盘预览失败"), 3200); }
  finally { if (seq === state.genSeq) $("#pipSpinner").classList.add("hidden"); }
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
    subtitle: `${state.spec.diameter_mm} × ${(state.stats?.body_thickness_mm ?? state.spec.thickness_mm).toFixed(1)} mm · 筹码工坊`,
    colors: state.spec.palette,
  });
  const a = document.createElement("a");
  a.href = url; a.download = `chip_showcase_${state.spec.diameter_mm}mm.png`; a.click();
  toast("已下载 1080×1080 展示图");
}

function plateFilename(name) {
  if (batchRepeats[batchIndex]>1) return "repeat_"+batchRepeats[batchIndex]+"_"+name;
  return batchSizes.length>1 ? "plate_"+(batchIndex+1)+"_of_"+batchSizes.length+"_"+name : name;
}
async function download3MF() {
  if (arranging) return;
  if (state.mixedPlate) return $("#btnExportMixedPlate3MF").click();
  toast("正在打包打印文件...");
  try {
    const payload = {
      ...buildPayloadSpec(), plate_count: state.stats.plate_count,
      thumbnail_png_b64: captureThumbnailPngB64(),
      recipe_json: { ...designRecipe(), spec: { ...state.spec, plate_count: state.stats.plate_count }, plateQueue: [] },
    };
    const { blob, filename: fname } = await apiDownload("export/3mf", payload, "chip.3mf");
    const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = plateFilename(fname); a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1500);
    // Open Post-Export Completion Dialog (display exact light-before-dark slicer load order)
    $("#doneFileName").textContent = plateFilename(fname);
    $("#doneWarning").textContent = $("#exportWarnings").textContent;
    const orderedColors = [...new Set(state.spec.palette)].sort((a, b) => relLum(b) - relLum(a));
    $("#doneColorsRow").innerHTML = orderedColors.map((c, idx) => `<span class="vec-swatch-chip"><i style="background:${c}"></i><span>${idx + 1}. ${swatchName(c)}</span></span>`).join("");
    $("#doneModal").showModal();
  } catch (err) { toast(friendlyError(err, "导出失败，请重试"), 3200); }
}

async function downloadSTL() {
  toast("正在生成 STL...");
  const { blob, filename } = await apiDownload("export/stl", { ...buildPayloadSpec(), plate_count: state.stats.plate_count }, `chip_${state.spec.diameter_mm}mm.stl`);
  const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = plateFilename(filename); a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1500);
}

/* ---- Events ---- */
function bindEvents() {
  bindLibrary();
  bindTray();
  for (const button of $$("dialog .modal-close")) button.onclick = () => button.closest("dialog").close();
  for (const dlg of $$("dialog.studio-dialog")) {
    dlg.addEventListener("click", (e) => { if (e.target === dlg) dlg.close(); });
  }
  $$(".step-pill").forEach((b) => b.onclick = () => gotoStep(Number(b.dataset.step)));
  $$("[data-goto]").forEach((b) => b.onclick = () => gotoStep(Number(b.dataset.goto)));
  $("#btnTopExport").onclick = () => gotoStep(4);
  $("#btnUndo").onclick = doUndo;
  $("#btnRedo").onclick = doRedo;

  // Compact topbar Project dropdown menu (prevents narrow-viewport clipping)
  const projMenuBtn = $("#btnProjectMenu"), projMenuPop = $("#projectMenuPop");
  const closeProjMenu = () => { projMenuPop.classList.add("hidden"); projMenuBtn.setAttribute("aria-expanded", "false"); };
  projMenuBtn.onclick = (e) => {
    e.stopPropagation();
    const open = projMenuPop.classList.toggle("hidden");
    projMenuBtn.setAttribute("aria-expanded", String(!open));
  };
  projMenuPop.addEventListener("click", () => closeProjMenu());
  document.addEventListener("click", (e) => { if (!e.target.closest("#projectMenuWrap")) closeProjMenu(); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeProjMenu(); });

  $("#btnHelp").onclick = () => $("#helpModal").showModal();
  $("#btnCloseHelp").onclick = $("#btnHelpOk").onclick = () => $("#helpModal").close();
  $("#btnCloseDone").onclick = $("#btnDoneOk").onclick = () => $("#doneModal").close();
  $("#btnDoneShowcase").onclick = exportShowcasePng;
  $("#btnResetAll").onclick = async () => {
    if (state.editCamera) toggleArtworkEditing();
    localStorage.removeItem(AUTOSAVE_KEY);
    set3DCam("front");
    state.plateQueue = [];
    state.imageSources = {};
    $("#vecControlsWrap")?.classList.add("hidden");
    state.spec = structuredClone(state.presets.default_spec);
    if ($("#helpModal").open) $("#helpModal").close();
    state.styleGroup = "classic";
    await applyTemplate("classic_seg");
    gotoStep(1);
    toast("已重置为默认设计（可按 Ctrl+Z 撤销）");
  };

  $("#btnCoinRef").onclick = () => { state.showCoinRef = !state.showCoinRef; $("#btnCoinRef").classList.toggle("active", state.showCoinRef); draw2D(); };
  $("#issueChipBtn").onclick = () => {
    if (state.step !== 4) gotoStep(4);
    if (!syncMarkerButton()) return $("#issueDetails").scrollIntoView({ block: "nearest" });
    state.showMarkers = !state.showMarkers;
    if (state.showMarkers) {
      const fk = state.activeFace;
      set3DCam(state.printability[fk]?.markers?.length ? fk : fk === "front" ? "back" : "front", 0);
    }
    syncMarkerButton();
    draw2D();
  };
  $("#emptyFacePrompt").onclick = () => gotoStep(2);

  $("#editArtwork").onclick = toggleArtworkEditing;
  // Flip chip
  $("#btnFlipFace").onclick = () => set3DCam(state.activeFace === "front" ? "back" : "front");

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
  $("#ibUp").onclick = () => reorder(-1);
  $("#ibDown").onclick = () => reorder(1);
  $("#ibCenter").onclick = () => { const s = getSelectedItem(); if (s) { s.transform.x = 0; s.transform.y = 0; pushHistory(); draw2D(); scheduleRegenerate(40); } };
  $("#ibDup").onclick = () => { const s = getSelectedItem(); if (s) { const c = structuredClone(s); c.id = uid(s.type); c.transform.x += 2; c.transform.y -= 2; getFace().items.push(c); getFace().selectedId = c.id; pushHistory(); renderFaceItemsUI(); draw2D(); scheduleRegenerate(40); } };
  $("#ibDel").onclick = () => { const f = getFace(); f.items = f.items.filter((x) => x.id !== f.selectedId); f.selectedId = f.items[f.items.length - 1]?.id || null; pushHistory(); renderFaceItemsUI(); draw2D(); scheduleRegenerate(40); };

  // View presets and print inspection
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
    pushHistory();
    $("#toggleSilkBtn").classList.toggle("active", state.spec.finish_style === "silk");
    state.viewer3d?.setFinishStyle(state.spec.finish_style);
  };
  $("#rngClipZ").oninput = (e) => {
    const v = parseFloat(e.target.value);
    state.viewer3d?.setClipZ(v >= +$("#rngClipZ").max ? 999 : v);
  };

  // Step 2 sub-tabs & controls
  $$(".sub-tab[data-src]").forEach((b) => {
    b.onclick = () => {
      state.activeSrcTab = b.dataset.src;
      if (b.dataset.src === "upload") renderImageControls();
      $$(".sub-tab[data-src]").forEach((x) => x.classList.toggle("active", x === b));
      ["icon", "upload", "text", "qr"].forEach((k) => $(`#srcPanel${k[0].toUpperCase() + k.slice(1)}`).classList.toggle("hidden", k !== b.dataset.src));
    };
  });
  $("#btnToggleIconStack").onclick = () => {
    state.iconStackMode = !state.iconStackMode;
    $("#btnToggleIconStack").classList.toggle("active", state.iconStackMode);
    $("#btnToggleIconStack").textContent = state.iconStackMode ? "叠放已开" : "+ 叠放";
  };
  $("#btnCopyToOtherFace").onclick = () => {
    const other = state.activeFace === "front" ? "back" : "front";
    state.imageSources[other] = state.imageSources[state.activeFace] && { ...state.imageSources[state.activeFace] };
    state.faces[other] = { items: structuredClone(getFace().items.map((x) => ({ ...x, id: uid(x.type) }))), selectedId: null };
    pushHistory(); draw2D(); scheduleRegenerate(40); toast("已复制到另一面");
  };
  $("#btnAutoArrange").onclick = () => { autoArrangeFace(state.activeFace); pushHistory(); draw2D(); scheduleRegenerate(40); };
  $("#btnClearFaceQuick").onclick = () => { getFace().items = []; getFace().selectedId = null; pushHistory(); renderFaceItemsUI(); draw2D(); scheduleRegenerate(40); };

  // Image upload, official brand logos & samples
  $("#quickUpload").onclick = $("#replaceImage").onclick = $("#imgDropzone").onclick = () => $("#imgFileInput").click();
  $("#imgFileInput").onchange = (e) => {
    handleFileDrop(e.target.files[0]);
    e.target.value = "";
  };
  window.addEventListener("paste", (e) => {
    if (e.target.closest("input, textarea, [contenteditable]")) return;
    const file = Array.from(e.clipboardData.files).find((f) => f.type.startsWith("image/"));
    if (!file) return;
    e.preventDefault();
    handleFileDrop(file);
  });
  $$("[data-brand-logo]").forEach((b) => {
    b.onclick = () => insertImage(`./logos/${b.dataset.brandLogo}?v=1`, b.dataset.logoLabel, "silhouette");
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
    b.onclick = () => insertImage(`./samples/${b.dataset.sample}?v=2`, b.querySelector("span").textContent);
  });
  $$("#vecModeBtns button").forEach((b) => b.onclick = () => applyVectorizedImage({ mode: b.dataset.vmode }));
  $("#vecColorLimit").onchange = (e) => applyVectorizedImage({ maxColors: +e.target.value });
  for (const field of $$("#imageAdjust [data-tf]")) {
    field.oninput = () => {
      if (field.value === "") return;
      const item = currentImage();
      getFace().selectedId = item.id;
      const key = field.dataset.tf;
      const val = Math.max(+field.min, Math.min(+field.max, field.valueAsNumber));
      item.transform[key] = key === "scale" ? val / 100 : val;
      draw2D(); scheduleRegenerate(150);
    };
    field.onchange = () => { field.blur(); syncTransformFields(); pushHistory(); };
    field.onblur = () => { if (field.value === "") syncTransformFields(); };
  }
  $("#resetImage").onclick = () => {
    const item = currentImage();
    item.transform = defaultTf(); item.warp = "straight";
    pushHistory(); draw2D(); scheduleRegenerate(50);
  };
  $("#chkVecBorder").onchange = (e) => applyVectorizedImage({ border: e.target.checked });
  $("#chkVecRemoveBg").onchange = (e) => applyVectorizedImage({ removeBg: e.target.checked, bgPickRgb: null });
  $("#btnClearVecPreview").onclick = () => {
    $("#vecControlsWrap").classList.add("hidden");
  };
  $("#btnFitImage").onclick = () => {
    const item = currentImage();
    fitImage(item);
    getFace().selectedId = item.id;
    pushHistory(); renderFaceItemsUI(); draw2D(); scheduleRegenerate(40);
  };
  $("#btnEyedropper").onclick = () => {
    const vi = state.imageSources[state.activeFace];
    vi.eyedropper = !vi.eyedropper;
    renderImageControls();
  };
  $("#vecSrcPreview").onclick = (e) => {
    const vi = state.imageSources[state.activeFace];
    if (!vi.eyedropper) return;
    const r = e.target.getBoundingClientRect();
    const { width, height, data } = vi.imageData;
    const scale = Math.min(r.width / width, r.height / height);
    const x = Math.floor((e.clientX - r.left - r.width / 2) / scale + width / 2);
    const y = Math.floor((e.clientY - r.top - r.height / 2) / scale + height / 2);
    if (x < 0 || x >= width || y < 0 || y >= height) return;
    const i = (y * width + x) * 4;
    vi.eyedropper = false;
    applyVectorizedImage({ removeBg: true, bgPickRgb: Array.from(data.slice(i, i + 3)) });
  };

  // Text & QR
  $$("#txtModeBtns .pill-btn").forEach((b) => b.onclick = () => { state.txtMode = b.dataset.tm; $$("#txtModeBtns .pill-btn").forEach((x) => x.classList.toggle("active", x === b)); });
  $("#btnApplyText").onclick = async () => {
    const face = getFace(state.activeFace);
    const hadItems = face.items.some((x) => x.visible !== false);
    const added = await addTextItem(state.activeFace, $("#txtGraphicInput").value, state.txtMode);
    if (added && hadItems && !state.iconStackMode && state.txtMode === "straight") {
      autoArrangeFace(state.activeFace);
    }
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
      catch (err) { toast(friendlyError(err, "二维码生成失败"), 3200); }
    }
  });
  $("#btnApplyQr").onclick = () => {
    try {
      const { replacedOthers, scan } = addQrItem(state.activeFace, $("#qrTextInput").value);
      pushHistory(); renderFaceItemsUI(); draw2D(); scheduleRegenerate(40);
      if (scan && !scan.ok) toast(`二维码已添加，注意：${scan.reasons[0]}`, 3400);
      else toast(replacedOthers ? "已替换为二维码以确保可扫（Ctrl+Z 可恢复原图案）" : "已添加二维码，扫码校验通过", 2800);
    } catch (err) { toast(friendlyError(err, "二维码生成失败"), 3200); }
  };

  // Step 4 print settings
  $$("#nozzleBtns .pill-btn").forEach((b) => b.onclick = () => { state.spec.nozzle_mm = parseFloat(b.dataset.nozzle); state.spec.layer_height_mm = state.spec.nozzle_mm === 0.2 ? 0.1 : 0.2; pushHistory(); renderStep4UI(); if (state.mixedPlate) previewMixedPlate(); else scheduleRegenerate(50); });
  const quantity = $("#printQuantity");
  function setQuantity(n, delay) {
    state.mixedPlate = false;
    state.spec.plate_count = n;
    state.showBedIn3D = n>1;
    set3DCam("iso"); pushHistory(); renderStep4UI(); scheduleRegenerate(delay);
  }
  quantity.oninput = () => {
    const n = quantity.valueAsNumber;
    if (Number.isSafeInteger(n) && n>0) return setQuantity(n,300);
    clearTimeout(state.regenTimer);
    state.genSeq++;
    startLayout();
    $("#pipSpinner").classList.add("hidden");
    $("#platePlan").classList.remove("hidden");
    $("#platePlan").textContent = "请输入大于 0 的整数";
  };
  quantity.onblur = () => {
    if (!Number.isSafeInteger(quantity.valueAsNumber) || quantity.valueAsNumber<1) setQuantity(state.spec.plate_count,0);
  };
  quantity.onkeydown = e => { if (e.key==="Enter") quantity.blur(); };
  $$("#expCountBtns .pill-btn").forEach(b => b.onclick = () => setQuantity(+b.dataset.cnt,50));
  $$("#cavityModeBtns .pill-btn").forEach((b) => b.onclick = () => {
    state.spec.cavity_mode = b.dataset.cav;
    state.spec.nfc_slot = b.dataset.cav === "nfc";
    pushHistory(); renderStep4UI(); scheduleRegenerate(50);
  });
  $$("#holeStyleGrid .pill-btn").forEach((b) => b.onclick = () => { state.spec.hole_style = b.dataset.hole; pushHistory(); renderStep4UI(); draw2D(); scheduleRegenerate(50); });
  $$("#backPlateBtns .pill-btn").forEach((b) => b.onclick = () => { state.spec.back_plate_type = b.dataset.plate; pushHistory(); renderStep4UI(); scheduleRegenerate(50); });
  $("#selCraftMode").onchange = (e) => { state.spec.craft_mode = e.target.value; pushHistory(); scheduleRegenerate(50); };

  $("#btnAddToPlate").onclick = () => {
    const name = currentProject?.name || CATALOG.find(t=>t.id===state.activeTemplate)?.name || getFace("front").items[0]?.label || "自定义";
    state.plateQueue.push({ ...structuredClone(buildPayloadSpec()), plate_count: 1,
      mix_qty: state.spec.plate_count || 1, mix_name: name });
    pushHistory();
    renderStep4UI();
    $("#mixList").scrollTop = $("#mixList").scrollHeight;
    previewMixedPlate();
  };
  $("#downloadMixZip").onclick = async () => {
    const btn = $("#downloadMixZip");
    btn.disabled = true;
    btn.textContent = "正在打包各盘…";
    try {
      const {blob,filename} = await apiDownload("export/plate-3mf", {
        all_plates:true, chips:mixedChips(),
        thumbnail_png_b64: captureThumbnailPngB64(),
        recipe_json: {...designRecipe(true),plateQueue:[]}
      },"chip_plates.zip");
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob); a.download = filename; a.click();
      setTimeout(()=>URL.revokeObjectURL(a.href),1500);
    } catch (err) { toast(friendlyError(err, "打包失败，请重试"), 3200); }
    finally { btn.disabled = arranging; btn.textContent = "下载全部盘和清单 · ZIP"; }
  };
  $("#btnClearPlateQueue").onclick = () => { state.plateQueue = []; state.mixedPlate = false; state.showBedIn3D = state.spec.plate_count > 1; set3DCam("iso"); pushHistory(); scheduleRegenerate(0); renderStep4UI(); toast("已清空混排"); };
  $("#btnPreviewMixedPlate").onclick = () => previewMixedPlate();
  $("#btnExportMixedPlate3MF").onclick = async () => {
    try {
      if (!state.mixedPlate) {
        await previewMixedPlate();
        if (!state.mixedPlate || arranging || batchSizes.length>1) return;
      }
      const chips = selectedChips();
      const { blob, filename } = await apiDownload("export/plate-3mf", { chips, printer_profile: "elegoo_cc", thumbnail_png_b64: captureThumbnailPngB64(), recipe_json: { ...designRecipe(true), plateQueue: chips } }, `chip_mix_${state.plateQueue.length}pcs.3mf`);
      const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = plateFilename(filename); a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 1500);
      toast("已导出混排 .3MF");
    } catch (err) { toast(friendlyError(err, "导出混排失败，请重试"), 3200); }
  };
  $("#btnOptimizeAll").onclick = async () => {
    try {
      const edits = [];
      for (const fk of ["front", "back"].filter(canPolish)) {
        for (const it of getFace(fk).items) {
          if (it.visible === false || (it.type !== "image" && it.type !== "icon")) continue;
          const scale = it.transform?.scale || 1;
          const scaled = it.layersRaw.map(lr => ({ slot: lr.slot, paths: transformPaths(lr.paths, { scale }) }));
          const d = await apiPostJson("autofix", { face: fk, fix_type: "smart_item", layers: scaled, spec: buildPayloadSpec() });
          if (d.layers.length !== it.layersRaw.length) continue;
          const layers = d.layers.map((lr, i) => ({ ...it.layersRaw[i], paths: transformPaths(lr.paths, { scale: 1 / scale }) }));
          edits.push([it, layers]);
        }
      }
      if (!edits.length) return toast("已保留原图，建议手动放大图案再检查。");
      for (const [it, layers] of edits) it.layersRaw = layers;
      pushHistory(); renderFaceItemsUI(); draw2D(); scheduleRegenerate(40); toast("已处理细节，请复查轮廓和内孔。");
    } catch (err) { toast(friendlyError(err, "处理失败，已保留原图"), 3200); }
  };
  $("#btnDownload3MF").onclick = download3MF;
  $("#btnDownloadSTL").onclick = downloadSTL;
  $("#btnExportShowcase").onclick = exportShowcasePng;

  // Swatch popover close
  $("#spClose").onclick = () => $("#swatchPopover").classList.add("hidden");
  $("#spNativeColor").onchange = pushHistory;
  $("#spNativeColor").oninput = (e) => {
    if (state.editingSlotIdx < 0) return;
    state.spec.palette[state.editingSlotIdx] = e.target.value.toUpperCase();
    syncAllUI(); scheduleRegenerate(60);
  };
  $("#spRemoveBtn").onclick = () => {
    const i = state.editingSlotIdx;
    if (i < 0 || state.spec.palette.length <= 2) return;
    state.spec.palette.splice(i, 1);
    const remap = (slot) => slot > i ? slot - 1 : Math.min(slot, state.spec.palette.length - 1);
    Object.keys(state.spec.slot_map).forEach((k) => { state.spec.slot_map[k] = remap(state.spec.slot_map[k]); });
    for (const face of Object.values(state.faces)) {
      for (const item of face.items) for (const lr of item.layersRaw) lr.slot = remap(lr.slot);
    }
    $("#swatchPopover").classList.add("hidden");
    pushHistory(); syncAllUI(); scheduleRegenerate(40);
  };

  // Global keyboard shortcuts (Ctrl+Z / Ctrl+Y / Arrow nudge / Delete)
  window.addEventListener("keydown", (e) => {
    if (document.querySelector("dialog[open]")) return;
    const inInput = ["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement?.tagName);
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z" && !e.shiftKey) { e.preventDefault(); return doUndo(); }
    if ((e.ctrlKey || e.metaKey) && (e.key.toLowerCase() === "y" || (e.shiftKey && e.key.toLowerCase() === "z"))) { e.preventDefault(); return doRedo(); }
    if (e.key === "Escape" && state.editCamera && !state.drag2d) return toggleArtworkEditing();
    if (inInput || !state.editCamera) return;
    const sel = getSelectedItem();
    if (!sel || state.step === 4) return;
    const step = e.shiftKey ? 1.0 : 0.1;
    if (e.key === "ArrowLeft") { sel.transform.x = +(sel.transform.x - step).toFixed(2); draw2D(); scheduleRegenerate(120); }
    else if (e.key === "ArrowRight") { sel.transform.x = +(sel.transform.x + step).toFixed(2); draw2D(); scheduleRegenerate(120); }
    else if (e.key === "ArrowUp") { sel.transform.y = +(sel.transform.y + step).toFixed(2); draw2D(); scheduleRegenerate(120); }
    else if (e.key === "ArrowDown") { sel.transform.y = +(sel.transform.y - step).toFixed(2); draw2D(); scheduleRegenerate(120); }
    else if (e.key === "Delete" || e.key === "Backspace") { $("#ibDel").click(); }
    if (e.key.startsWith("Arrow")) { e.preventDefault(); pushHistory(); }
  });

  // Full-page drag & drop (images, SVGs, .3MF, .json!)
  let dragDepth = 0;
  window.addEventListener("dragenter", (e) => { e.preventDefault(); dragDepth++; $("#globalDropOverlay").classList.remove("hidden"); });
  window.addEventListener("dragover", (e) => e.preventDefault());
  window.addEventListener("dragleave", () => { dragDepth = Math.max(0, dragDepth - 1); if (dragDepth === 0) $("#globalDropOverlay").classList.add("hidden"); });
  window.addEventListener("drop", (e) => { e.preventDefault(); dragDepth = 0; $("#globalDropOverlay").classList.add("hidden"); handleFileDrop(e.dataTransfer?.files?.[0]); });

  window.addEventListener("resize", () => { draw2D(); state.viewer3d?.render(); });
}

// Project thumbnails are separate so browsing a library never loads every source image.
let projectDB;
function database() {
  if (!projectDB) projectDB = new Promise((resolve, reject) => {
    const req = indexedDB.open("chip-studio-projects", 1);
    req.onupgradeneeded = () => {
      req.result.createObjectStore("cards", { keyPath: "id" });
      req.result.createObjectStore("recipes");
    };
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
  return projectDB;
}

async function projectData(store, id) {
  const db = await database();
  return new Promise((resolve, reject) => {
    const source = db.transaction(store).objectStore(store);
    const req = id ? source.get(id) : source.getAll();
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

async function storeProject(card, recipe) {
  const db = await database();
  await new Promise((resolve, reject) => {
    const tx = db.transaction(["cards", "recipes"], "readwrite");
    tx.objectStore("recipes").put(recipe, card.id);
    if (card.id !== "draft") tx.objectStore("cards").put(card);
    tx.oncomplete = resolve;
    tx.onabort = () => reject(tx.error);
  });
}

function autosave(snap) {
  try {
    localStorage.setItem(AUTOSAVE_KEY, snap);
  } catch {
    storeProject({ id: "draft" }, snap).then(() => {
      if (state.history[state.histIdx] === snap) localStorage.setItem(AUTOSAVE_KEY, "draft");
    }).catch(() => toast("自动保存失败，请下载 3MF 备份"));
  }
}

// Only visible, editable geometry belongs in a public template.
function publicRecipe() {
  const spec = {};
  for (const key of Object.keys(state.presets.default_spec).concat("outline")) {
    if (["front_layers", "back_layers", "accessory_meta", "plate_count"].includes(key)) continue;
    spec[key] = state.spec[key];
  }
  spec.plate_count = 1;
  const faces = {};
  for (const side of ["front", "back"]) {
    const items = getFace(side).items.filter(it => it.visible !== false).map((it, i) => ({
      id: side + "_" + i, type: it.type, visible: true, transform: it.transform, warp: it.warp,
      label: it.type === "image" ? "自定义图案" : it.label,
      meta: it.type === "image" ? { kind: "image" } : it.meta,
      layersRaw: it.layersRaw.map(({ slot, paths }) => ({ slot, paths })),
    }));
    faces[side] = { items, selectedId: null };
  }
  return { app: "chip_studio", spec, faces };
}

function bindSharing() {
  const dialog = $("#shareDialog"), form = $("#shareForm"), link = $("#shareLink"), copy = $("#shareCopy"), status = $("#shareStatus");
  let shareText = "";
  $("#shareTemplate").onclick = () => {
    form.reset(); link.hidden = true; copy.hidden = true; shareText = "";
    $("#shareName").value = currentProject?.name || "";
    const recipe = publicRecipe();
    ["front", "back"].forEach((side,i) => drawChipOnCanvas(form.querySelectorAll("canvas")[i], side, 240, recipe.spec, recipe.faces[side]));
    const qr = Object.values(recipe.faces).some(f => f.items.some(it => it.type === "qr"));
    $("#shareNotice").textContent = (qr ? "含二维码，扫码内容也会公开。 " : "") +
      "只包含上图两面的可见图案和筹码参数，不含原图、隐藏图层、混排和收纳盒。";
    status.textContent = "点击准备后会自动下载备份，并复制可粘贴到 GitHub 的投稿内容。";
    dialog.showModal();
  };
  form.oninput = () => { link.hidden = true; copy.hidden = true; shareText = ""; status.textContent = "名称变更后需要重新准备投稿内容。"; };
  form.onsubmit = e => {
    e.preventDefault();
    const name = $("#shareName").value.trim();
    if (!name) return;
    const entry = { id: uid("shared"), name, author: $("#shareAuthor").value.trim() || "匿名", recipe: publicRecipe() };
    shareText = JSON.stringify(entry);
    const file = new Blob([shareText], { type: "text/plain;charset=utf-8" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(file); a.download = entry.id + ".txt"; a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1500);
    copy.hidden = false;
    copy.textContent = "已复制 · 再复制一次";
    navigator.clipboard?.writeText(shareText).then(() => {
      copy.textContent = "已复制投稿内容";
      status.textContent = "已下载备份并复制内容。打开 GitHub 后粘贴到正文即可。";
    }).catch(() => {
      status.textContent = "文件已下载。点击“复制投稿内容”后，再粘贴到 GitHub 正文。";
    });
    link.href = "https://github.com/ricoxyzo-blip/bridge-strand-studio/issues/new?" + new URLSearchParams({
      title: "[筹码模板] " + name, body: "请将 Chip Studio 投稿内容粘贴到这里。\n\n确认你拥有作品的公开权，并允许社区收录后再提交。"
    });
    link.hidden = false;
  };
  copy.onclick = async () => {
    if (!shareText) return;
    try { await navigator.clipboard.writeText(shareText); copy.textContent = "已复制投稿内容"; status.textContent = "已复制。打开 GitHub 后粘贴到正文即可。"; }
    catch { status.textContent = "浏览器阻止了复制，请使用已下载的投稿文件作为附件。"; }
  };
}

let currentProject = null;
function bindLibrary() {
  bindSharing();
  let communityLoaded = false, loading = false;
  async function loadCommunity() {
    if (communityLoaded || loading) return;
    loading = true;
    const url = "https://raw.githubusercontent.com/ricoxyzo-blip/bridge-strand-studio/main/chip_studio/web/community.json";
    try {
      let res = await fetch(url, { signal: AbortSignal.timeout(4000) }).catch(() => null);
      if (!res?.ok) res = await fetch("./community.json");
      if (!res.ok) throw Error();
      const rows = await res.json();
      for (const row of rows) {
        const { faces, spec } = row?.recipe || {};
        if (!/^shared_[a-z0-9_]+$/.test(row?.id) || entries.some(t => t.id === row.id) ||
            !Array.isArray(spec?.palette) || !spec.palette.every(c => /^#[0-9a-f]{6}$/i.test(c)) ||
            !["front", "back"].every(side => Array.isArray(faces?.[side]?.items) &&
              faces[side].items.every(it => /^[a-z0-9_]+$/i.test(it.id) && Array.isArray(it.layersRaw)))) continue;
        entries.push({ ...row, group: "社区" });
      }
      communityLoaded = true;
    } catch {
      communityLoaded = false;
    } finally {
      loading = false;
      if (!projects && library.open) display();
    }
  }
  const library = $("#library"), save = $("#saveDialog"), grid = $("#libraryGrid");
  const search = $("#librarySearch"), groups = $("#libraryGroups"), note = $("#libraryNote");
  let cards = [], projects = false, filter = "全部";
  const favorites = new Set(JSON.parse(localStorage.getItem("chip-favorites") || "[]"));
  const entries = CATALOG.map(t => ({ ...t, group: t.group || (THEMES.includes(t) ? "主题款" : "经典款") }));
  $("#openLibrary span").textContent = entries.length + " 款 · 分类与收藏 →";

  function display() {
    const list = projects ? cards : entries;
    const query = search.value.trim().toLowerCase();
    groups.replaceChildren();
    for (const key of new Set(["全部", ...(!projects ? ["收藏", "社区"] : []), ...list.map(t => t.group)])) {
      const button = document.createElement("button");
      button.textContent = key;
      button.classList.toggle("active", key === filter);
      button.onclick = () => { filter = key;
        if (!projects && (key === "社区" || (key === "收藏" && [...favorites].some(id => id.startsWith("shared_"))))) loadCommunity();
        display(); };
      groups.append(button);
    }
    grid.replaceChildren();
    for (const t of list) {
      if (filter !== "全部" && !(filter === "收藏" && !projects ? favorites.has(t.id) : t.group === filter)) continue;
      const icon = ALL_ICONS.find(i => i.id === t.icon);
      const palette = state.presets.classic_palettes.find(p => p.id === t.paletteId);
      if (![t.name, t.group, icon?.name, palette?.name, t.text, t.author].join(" ").toLowerCase().includes(query)) continue;
      const card = document.createElement("article");
      const btn = document.createElement("button");
      btn.className = "tpl-card";
      btn.innerHTML = (projects ? '<img alt="">' : '<canvas width="220" height="220"></canvas>') + "<span></span><small></small>";
      btn.querySelector("span").textContent = t.name;
      btn.querySelector("small").textContent = projects ? t.group + " · " + new Date(t.updated).toLocaleDateString() : t.recipe ? "社区 · " + t.author : t.art ? t.group + " · 双面" : t.group + " · " + palette.name;
      if (projects) btn.firstChild.src = t.thumb;
      else if (t.recipe) drawChipOnCanvas(btn.firstChild, "front", 220, t.recipe.spec, t.recipe.faces.front);
      else drawMiniChip(btn.firstChild, { ...state.spec, ...templateStyle(t) }, t);
      btn.onclick = async () => {
        if (projects || t.recipe) {
          const recipe = projects ? await projectData("recipes", t.id) : structuredClone(t.recipe);
          if (!recipe) { note.textContent = "项目读取失败"; return; }
          if (!projects) {
            recipe.plateQueue = state.plateQueue;
            recipe.activeTemplate = "custom";
          }
          loadRecipe(recipe);
          currentProject = projects ? t : null;
          state.activeFace = "front";
          pushHistory(); syncAllUI(); gotoStep(1); set3DCam("iso"); scheduleRegenerate(0);
          const saveLbl = $("#saveProject span");
          if (saveLbl) saveLbl.textContent = "保存项目";
        } else {
          state.styleGroup = templateGroup(t.id);
          currentProject = null;
          await applyTemplate(t.id);
        }
        library.close();
      };
      card.append(btn);
      if (!projects) {
        const fav = document.createElement("button");
        fav.className = "favorite";
        fav.setAttribute("aria-label", "收藏 " + t.name);
        const isFav = favorites.has(t.id);
        fav.setAttribute("aria-pressed", isFav);
        fav.innerHTML = `<svg viewBox="0 0 24 24" fill="${isFav ? "currentColor" : "none"}" stroke="currentColor" stroke-width="2" stroke-linejoin="round"><polygon points="12 2.8 14.9 8.7 21.4 9.6 16.7 14.2 17.8 20.7 12 17.6 6.2 20.7 7.3 14.2 2.6 9.6 9.1 8.7 12 2.8"/></svg>`;
        fav.onclick = () => {
          if (favorites.has(t.id)) favorites.delete(t.id); else favorites.add(t.id);
          localStorage.setItem("chip-favorites", JSON.stringify([...favorites]));
          const scroll = grid.scrollTop;
          display(); grid.scrollTop = scroll;
        };
        card.append(fav);
      }
      grid.append(card);
    }
    if (!grid.children.length) {
      const empty = document.createElement("p");
      empty.textContent = !projects && filter === "社区" && !query ?
        (loading ? "正在读取社区模板…" : communityLoaded ? "还没有收录作品，欢迎投稿当前设计。" : "社区库暂时无法连接，点击「社区」重试。") : projects && !cards.length ? "还没有项目。点击顶部「保存」，为当前设计命名。" :
        filter === "收藏" && !query ? "点模板右上角的星标即可收藏。" : "没有匹配的款式，试试其他关键词。";
      grid.append(empty);
    }
    grid.scrollTop = 0;
    $("#shareTemplate").hidden = projects;
    note.textContent = !projects && filter === "社区" ? "经审核收录的公开作品 · 套用后可修改并保存为自己的项目。" : projects ? "项目仅保存在此浏览器和当前网址下。清理网站数据前请导出 3MF 备份。" :
      "选中模板会替换正反面，可撤销。保留自己的图案请使用「只换边框」。";
  }

  async function openLibrary(mine) {
    projects = mine;
    search.value = "";
    filter = "全部";
    $("#libraryTitle").textContent = mine ? "我的项目" : "模板库";
    if (mine) {
      try { cards = (await projectData("cards")).sort((a, b) => b.updated - a.updated); }
      catch { return toast("无法访问浏览器项目，请检查网站存储权限"); }
    }
    display();
    library.showModal();
  }
  search.oninput = display;
  $("#openLibrary").onclick = () => openLibrary(false);
  $("#openProjects").onclick = () => openLibrary(true);
  $("#saveProject").onclick = async () => {
    const template = entries.find(t => t.id === state.activeTemplate);
    $("#projectName").value = currentProject?.name || template?.name || "我的筹码";
    $("#projectGroup").value = currentProject?.group || template?.group || "自定义";
    $("#saveCopy").hidden = !currentProject;
    $("#saveNote").textContent = currentProject ? "保存会更新当前项目，也可以另存一份。" : "保存在当前浏览器，包含正反面、原图、混排和收纳盒设置。";
    save.showModal();
    $("#projectName").select();
    const all = await projectData("cards").catch(() => []);
    $("#knownGroups").replaceChildren(...[...new Set(all.map(c => c.group))].map(g => new Option(g, g)));
  };
  async function saveCurrent(copy) {
    const name = $("#projectName").value.trim();
    if (!name) { $("#saveNote").textContent = "请输入项目名称"; return; }
    const canvas = document.createElement("canvas");
    drawChipOnCanvas(canvas, "front", 220, state.spec);
    const card = { id: (!copy && currentProject?.id) || uid("project"), name,
      group: $("#projectGroup").value.trim() || "自定义", updated: Date.now(), thumb: canvas.toDataURL() };
    try {
      await storeProject(card, designRecipe(state.mixedPlate));
      currentProject = card;
      save.close();
      toast("已保存到我的项目 · " + name);
    } catch { $("#saveNote").textContent = "项目未保存，请检查浏览器存储空间或下载 3MF 备份。"; }
  }
  $("#saveForm").onsubmit = e => { e.preventDefault(); saveCurrent(false); };
  $("#saveCopy").onclick = () => saveCurrent(true);
}

function bindTray() {
  const dialog = $("#trayDialog"), canvas = $("#trayCanvas"), labels = $("#trayLabels");
  const count = $("#trayCount"), capacity = $("#trayCapacity"), stats = $("#trayStats");
  const fitSel = $("#trayFit"), colorSel = $("#trayColor");
  const download = $("#downloadTray"), kit = $("#downloadBox"), fitRingBtn = $("#downloadFitRing");
  let viewer, seq = 0, timer;
  for (let i = 1; i <= 20; i++) capacity.add(new Option(i + " 枚", i));
  const part = $("#trayPart"), stack = $("#trayStack");
  const body = () => ({ spec: state.spec, tray: { ...state.tray, lid: part.value === "lid", fit: fitSel.value, color: colorSel.value } });
  function populateTrayColors() {
    const cur = state.tray.color || "#326C65";
    colorSel.replaceChildren();
    const opts = [["#326C65", "牌桌深绿（默认）"]];
    for (const hex of [...new Set(state.spec.palette || [])]) {
      if (!opts.some(([h]) => h.toUpperCase() === hex.toUpperCase())) opts.push([hex, swatchName(hex)]);
    }
    for (const [hex, name] of opts) colorSel.add(new Option(name, hex));
    colorSel.value = opts.some(([h]) => h === cur) ? cur : "#326C65";
  }
  function captureTrayThumbB64() {
    try {
      viewer?.render();
      const off = document.createElement("canvas");
      off.width = 512; off.height = 512;
      const ctx = off.getContext("2d");
      const bg = ctx.createRadialGradient(256, 236, 40, 256, 256, 360);
      bg.addColorStop(0, "#FFFFFF"); bg.addColorStop(1, "#E5E0D5");
      ctx.fillStyle = bg; ctx.fillRect(0, 0, 512, 512);
      const cw = canvas.width || 512, ch = canvas.height || 512;
      const sc = Math.min(440 / cw, 440 / ch);
      const dw = cw * sc, dh = ch * sc;
      ctx.drawImage(canvas, (512 - dw) * 0.5, (512 - dh) * 0.5, dw, dh);
      return off.toDataURL("image/png");
    } catch { return null; }
  }
  function drawFields() {
    labels.replaceChildren();
    labels.style.gridTemplateColumns = "repeat(" + (count.value === "4" ? 2 : Math.min(3, +count.value)) + ",1fr)";
    for (let i = 0; i < +count.value; i++) {
      const input = document.createElement("input");
      input.maxLength = 4; input.inputMode = "numeric";
      input.value = state.tray.labels[i] ?? ["1", "5", "25", "100", "500", "1000"][i];
      input.setAttribute("aria-label", "第 " + (i + 1) + " 格面值");
      labels.append(input);
    }
  }
  function refresh() {
    const request = ++seq;
    clearTimeout(timer);
    kit.disabled = download.disabled = fitRingBtn.disabled = true;
    $("#trayTotal").textContent = count.value + " 排 × " + capacity.value + " 枚 · 共 " + count.value*capacity.value + " 枚";
    $("#trayCaption").textContent = part.value === "loaded" ? "分色示意 · 筹码不随盒子导出" : part.value === "lid" ? "顶面朝下免支撑 · 含 0.35 mm 防粘口导角" : "双端取筹口 · 正面凹刻面值";
    $("#saveTray").disabled = true;
    const values = Array.from(labels.children, x => x.value.trim());
    if (values.some(x => !/^\d{1,4}$/.test(x))) {
      stats.textContent = "每格请输入 1 至 4 位数字。"; return;
    }
    download.textContent = part.value === "lid" ? "仅下载上盖" : "仅下载底座";
    state.tray = { labels: values, capacity: +capacity.value, stack: stack.value, fit: fitSel.value, color: colorSel.value };
    pushHistory();
    stats.textContent = "正在生成收纳盒…";
    timer = setTimeout(async () => {
      try {
        const payload = body();
        payload.tray.preview = part.value === "loaded";
        const buf = await apiPostBinary("generate-tray", payload);
        if (request !== seq || !dialog.open) return;
        const n = new DataView(buf).getUint32(0, true);
        const { stats: st, parts } = JSON.parse(new TextDecoder().decode(new Uint8Array(buf, 4, n)));
        const [w, d, h] = st.bbox_mm;
        viewer.clearMeshes();
        const start = 4 + n;
        viewer.setMesh("tray", buf.slice(start, start + parts[0].byteLength), { color: hexToRgb01(parts[0].color) });
        if (st.xs) {
          const offset = start + parts[0].byteLength;
          const sample = buf.slice(offset, offset + parts[1].byteLength);
          viewer.setMesh("badges", buf.slice(offset + parts[1].byteLength), { color: hexToRgb01(parts[2].color) });
          const colors = ["#4378B8","#C54447","#36A27B","#353B48","#9372C2","#D69539"];
          st.xs.forEach((x, i) => {
            const row = new ArrayBuffer(4 + (sample.byteLength-4)*state.tray.capacity);
            new Uint32Array(row)[0] = parts[1].tris * state.tray.capacity;
            for (let j=0; j<state.tray.capacity; j++) {
              const points = new Float32Array(row, 4+j*(sample.byteLength-4), (sample.byteLength-4)/4);
              points.set(new Float32Array(sample, 4));
              for (let k=0; k<points.length; k+=6) {
                points[k] += x;
                points[k+1] += (j-state.tray.capacity/2)*st.spacing;
              }
            }
            viewer.setMesh("row"+i, row, {color:hexToRgb01(colors[i])});
          });
        }
        const shownHeight = st.xs ? st.closed_height : h;
        const aspect = canvas.clientWidth / canvas.clientHeight;
        const distance = Math.max((w + .3*d)*1.45/aspect, (d + shownHeight + .25*w)*1.35);
        viewer.animateCameraTo(.26, .60, distance, [0, 0, shownHeight/2], 0);
        stack.placeholder = "自动 · " + (st.chip_mm[1]*state.tray.capacity).toFixed(1) + " mm";
        stats.textContent = (st.lug ? "挂耳朝上 · " : "") + "槽长 " + st.span + " mm（含 1.2 mm 余量）\n" +
          (part.value === "lid" ? "上盖 " : "底座 ") + st.bbox_mm.join(" × ") + " mm\n" +
          "合盖高 " + st.closed_height + " mm · 盖口单边间隙 " + (st.clearance_mm ?? 0.25) + " mm";
        kit.disabled = download.disabled = fitRingBtn.disabled = false;
        $("#saveTray").disabled = false;
      } catch (err) { if (request === seq) stats.textContent = friendlyError(err, "收纳盒生成失败"); }
    }, 160);
  }
  $("#openTray").onclick = () => {
    const maxRows = Math.floor(217 / (frameWidth(state.spec) + 3.2));
    for (const option of count.options) option.disabled = +option.value > maxRows;
    count.value = Math.min(maxRows, state.tray.labels.length);
    part.options[1].text = state.spec.outline && state.spec.outline !== "circle" ? "平底分格座" : "弧槽底座";
    capacity.value = state.tray.capacity;
    stack.value = state.tray.stack || "";
    fitSel.value = state.tray.fit || "standard";
    populateTrayColors();
    part.value = "loaded";
    drawFields();
    dialog.showModal();
    viewer ??= createStudioViewer(canvas);
    refresh();
  };
  count.onchange = () => { drawFields(); refresh(); };
  labels.oninput = stack.oninput = part.onchange = fitSel.onchange = colorSel.onchange = refresh;
  capacity.onchange = () => { stack.value = ""; refresh(); };
  dialog.onclose = () => { clearTimeout(timer); seq++; };
  $("#saveTray").onclick = () => { dialog.close(); $("#saveProject").click(); };
  download.onclick = kit.onclick = fitRingBtn.onclick = async e => {
    kit.disabled = download.disabled = fitRingBtn.disabled = true;
    const request = seq;
    try {
      const payload = body();
      payload.tray.set = e.currentTarget === kit;
      payload.tray.test_ring = e.currentTarget === fitRingBtn;
      const defName = payload.tray.set ? "chip_box.zip" : payload.tray.test_ring ? "fit_test_ring.3mf" : "tray.3mf";
      const file = await apiDownload("export/tray-3mf", { ...payload, thumbnail_png_b64: captureTrayThumbB64(), recipe_json: designRecipe() }, defName);
      const a = document.createElement("a");
      a.href = URL.createObjectURL(file.blob); a.download = file.filename; a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 1500);
    } catch (err) { stats.textContent = friendlyError(err, "导出失败"); }
    finally { if (request === seq) kit.disabled = download.disabled = fitRingBtn.disabled = false; }
  };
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
  let saved = localStorage.getItem(AUTOSAVE_KEY);
  if (saved === "draft") saved = await projectData("recipes", "draft").catch(() => null);
  if (saved) {
    try {
      const obj = JSON.parse(saved);
      if (obj.spec && obj.faces) {
        loadRecipe(obj);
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
