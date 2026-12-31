import { uiText, exportRecipe } from "./i18n.js";
/**
 * Chip Studio V4 — Tabletop Felt & Brass 4-Step Multi-Color Chip Generator
 * Clean modular architecture using bundled free fonts, Elegoo PLA swatches,
 * real rendered thumbnails, unified color slots, direct 3D editing with cutaway,
 * 50-step Undo/Redo, drag-anywhere .3MF/image import, and 1080x1080 showcase PNG.
 */
import { createStudioViewer } from "./webgl_viewer_core.js?v=31";
import { BUILTIN_ICONS } from "./icons_library.js?v=5";
import { EXTRA_ICONS } from "./icons_extra.js?v=24";
import { qrToVectorPaths } from "./qr_gen.js?v=3";
import { outlineTextOpentype } from "./font_outline.js?v=3";
import { renderShowcaseCardPng } from "./showcase_export.js?v=17";
import {
  FIELD_PARTITIONS,
  REPEAT_MODES,
  KEEPOUT_MODES,
  BASE_MOTIFS,
  buildBaseMotifPaths,
  compileMotifStudioShapes,
  compileFieldPartition,
  compilePatternItem,
  buildKeepoutLayer,
  getInnerHoleInfo,
  loadSavedMotifs,
  saveCustomMotif,
  deleteCustomMotif,
} from "./pattern_engine.js?v=2";
import { generateInspirationBatch } from "./inspiration_engine.js?v=2";
import {
  initBackend,
  getBackendMode,
  isWasmReady,
  apiPresets,
  apiPostJson,
  apiPostBinary,
  apiDownload,
} from "./backend_client.js?v=17";
import {
  loadImageToCanvas,
  vectorizeImageData,
  textToVectorPaths,
  transformPaths,
  hexToRgb,
  rgbToHex,
} from "./vectorizer.js?v=4";

import { editions, splitCasinoFrame } from "./editions.js?v=6";
const ALL_ICONS = [...BUILTIN_ICONS, ...EXTRA_ICONS];
const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => Array.from(document.querySelectorAll(sel));
const AUTOSAVE_KEY = "chip_studio_v4_state";
const MY_BASEPLATES_KEY = "chip_studio_baseplates_v1";
const FIELD_ROLE_LABELS = { "": "固定", denom: "分值", name: "姓名", code: "编号" };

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
  activeRail: "inspire",
  lastEditRail: "inspire",
  landingMode: true,
  hasDraft: false,
  inspIntent: "around",
  inspLocks: { outline: false, pattern: false, palette: false, content: true },
  inspHistory: [],
  inspSeen: new Set(),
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
  stackPreview: false,
  compareOrigActive: false,
  inlineTextTargetId: null,
  remixScope: "frame",
  accessoryMode: "tray",
  standSlots: 1,
  textFontId: "harmony",
  txtMode: "straight",
  txtFieldRole: "",
  trayPlanCache: null,
  qrStyle: "square",
  imageSources: {},
  paintIndex: 0,
  plateQueue: [],
  viewer3d: null,
  editCamera: null,
  last3dMeshes: null,
  last3dShapeKey: "",
  busyPillTimer: null,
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
function ensureFaceExtras(face) {
  if (!face) return { items: [], selectedId: null, field: { kind: "none" }, keepout: { mode: "auto" } };
  if (!Array.isArray(face.items)) face.items = [];
  if (!face.field || typeof face.field !== "object") face.field = { kind: "none" };
  if (!face.keepout || typeof face.keepout !== "object") face.keepout = { mode: "auto" };
  return face;
}

function loadRecipe(obj) {
  delete $("#txtGraphicInput").dataset.selection;
  state.spec = { ...state.presets.default_spec, ...obj.spec, printer_profile: "elegoo_cc" };
  const rawFaces = obj.faces || { front: { items: [], selectedId: null }, back: { items: [], selectedId: null } };
  state.faces = {
    front: ensureFaceExtras(rawFaces.front),
    back: ensureFaceExtras(rawFaces.back),
  };
  if (obj.tray) state.tray = obj.tray;
  state.activeTemplate = obj.activeTemplate || "classic_seg";
  state.styleGroup = templateGroup(state.activeTemplate);
  state.plateQueue = (obj.plateQueue || []).map(sp => ({ ...sp, printer_profile: "elegoo_cc" }));
  state.mixedPlate = false;
  state.imageSources = {};
  for (const key of ["front", "back"]) {
    const face = state.faces[key];
    face.items = face.items.flatMap(item => splitCasinoFrame(item, uid));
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
  const rMid = Math.max(effH * 0.75 + 2.8, Math.min(safeR - effH * 0.5 - 0.85, safeR * 0.78));

  // Edge-to-edge sequential arc layout for rigid glyph clusters:
  // Keeps adjacent visual gaps uniform (e.g. G <-> ∞) by adding a small constant curvature pad
  // instead of scaling center-to-center distances proportionally to wide glyph widths.
  let rigidSpanW = effW;
  if (isRigid) {
    const curvePad = Math.min(0.42, (effH * effH) / Math.max(8, 6 * rMid));
    let cur = 0;
    groups.forEach((g, idx) => {
      const sw = g.w * scale;
      if (idx > 0) {
        const rawGap = Math.max(0.08, (g.minX - groups[idx - 1].maxX) * scale);
        cur += rawGap + curvePad;
      }
      g.arcCx = cur + sw * 0.5;
      cur += sw;
    });
    rigidSpanW = cur;
    const halfSpan = rigidSpanW * 0.5;
    groups.forEach((g) => { g.arcCx -= halfSpan; });
  }

  const rotatePt = (dx, dy, ang) => {
    const c = Math.cos(ang), s = Math.sin(ang);
    return [dx * c - dy * s, dx * s + dy * c];
  };

  // Rigid glyph placement: ZERO internal stretching, ZERO trapezoid distortion, true circles stay round!
  const placeRigidRing = (ring, g, arcScale, angleOff, isBottom) => {
    const gx = g.arcCx * arcScale;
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
    const spanW = isRigid ? rigidSpanW : effW;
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
  const spanW = isRigid ? rigidSpanW : effW;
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

const getItemCompiled = (it, chipSpec = state.spec) => {
  if (it.type === "pattern" && it.meta?.pattern) {
    const { layers, metaInfo } = compilePatternItem(it.meta.pattern, chipSpec);
    it._lastMetaInfo = metaInfo;
    return layers;
  }
  const baseLayers = (it.type !== "text" && it.type !== "qr" && it.warp && it.warp !== "straight")
    ? warpLayersArc(it.layersRaw || [], it.warp, getSafeRadiusEstimate())
    : (it.layersRaw || []);
  return baseLayers.map((lr) => ({ slot: lr.slot, paths: transformPaths(lr.paths, it.transform || defaultTf()) }));
};

function compileFaceLayers(faceKey, chipSpec = state.spec, faceOverride = null) {
  const face = ensureFaceExtras(faceOverride || getFace(faceKey));
  const pal = chipSpec.palette;
  const maxS = Math.max(0, pal.length - 1);
  const baseSlot = Math.max(0, Math.min(maxS, chipSpec.slot_map?.base ?? 0));
  const accentSlot = highContrastSlot(baseSlot, pal);
  const layers = [];
  let qrMeta = null;

  const visItems = face.items.filter((x) => x.visible !== false);
  const fgItems = visItems.filter((x) => x.type !== "pattern");
  const patItems = visItems.filter((x) => x.type === "pattern");

  // 1) Foreground items (highest priority: Logo, Icons, Text, QR — never covered by background patterns!)
  fgItems.forEach((it) => {
    if (!(it.layersRaw || []).length) return;
    const comp = getItemCompiled(it, chipSpec);
    comp.forEach((lr, i) => {
      const layer = { slot: Math.max(0, Math.min(maxS, lr.slot | 0)), paths: lr.paths };
      if (it.type === "text" && /\p{Script=Han}/u.test(it.meta?.text || "")) {
        const {x, y, rotateDeg, scale} = it.transform || defaultTf();
        layer.cjk = {mode: it.meta.mode, x, y, rotateDeg, scale, track: it.layersRaw[i].paths.map(p => p.track || 0)};
      }
      layers.push(layer);
    });
    if (it.type === "qr" && it.meta) {
      qrMeta = {
        ...it.meta,
        slot: Math.max(0, Math.min(maxS, it.layersRaw?.[0]?.slot ?? 1)),
        module_mm: +((it.meta.module_mm || 0.8) * (it.transform?.scale || 1)).toFixed(3),
      };
    }
  });

  if (patItems.length || (face.field?.kind && face.field.kind !== "none")) {
    const keep = buildKeepoutLayer(face.keepout, chipSpec, fgItems, baseSlot, it => getItemCompiled(it, chipSpec));
    const field = compileFieldPartition(face.field, chipSpec, baseSlot, accentSlot);
    if (keep) layers.push({ ...keep, role: "window" });
    for (const it of patItems) {
      const { layers: motifs, metaInfo } = compilePatternItem(it.meta.pattern, chipSpec, keep, field);
      it._lastMetaInfo = metaInfo;
      for (const lr of motifs) layers.push({ ...lr, role: "pattern" });
    }
    for (const lr of field) layers.push({ ...lr, role: "field" });
  }

  return { layers, meta: qrMeta };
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

/* ---- Instant opentype.js + Server/WASM Fallback Text Builders ---- */
async function fetchCrispText(text, fontId, mode, wMm = 18.0, hMm = 0.0, spacing = 0.0, allowWasmLazy = true) {
  const txt = String(text || "").trim();
  if (!txt) return [];
  try {
    const otPaths = await outlineTextOpentype(txt, fontId, mode, wMm, hMm, spacing);
    if (Array.isArray(otPaths) && otPaths.length) return otPaths;
  } catch {}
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
  const prev = opts.updateItem?.meta;
  const sameMode = prev?.mode === mode;
  const wMm = opts.wMm ?? (sameMode ? prev.wMm : null) ?? (isArc ? 19.0 : 18.0);
  const hMm = opts.hMm ?? (sameMode ? prev.hMm : null) ?? (isArc ? 0.0 : 7.0);
  const letterSpacing = opts.letterSpacing ?? prev?.letterSpacing ?? 0;
  const targetFace = opts.detached ? null : getFace(faceKey);
  const paths = await fetchCrispText(txt, fontId, mode, wMm, hMm, letterSpacing, opts.allowWasmLazy !== false);
  if (targetFace && targetFace !== getFace(faceKey)) return null;
  if (!paths.length) return null;
  const pal = state.spec.palette;
  const slot = opts.slot ?? opts.updateItem?.layersRaw?.[0]?.slot ?? highContrastSlot(state.spec.slot_map.base ?? 0, pal);
  const fieldRole = opts.fieldRole !== undefined ? opts.fieldRole : (opts.updateItem?.meta?.fieldRole ?? state.txtFieldRole ?? "");
  const item = {
    id: opts.updateItem ? opts.updateItem.id : uid("txt"),
    type: "text",
    label: txt.slice(0, 8),
    layersRaw: [{ slot, label: txt.slice(0, 8), paths }],
    meta: { ...prev, kind: "text", text: txt, font: fontId, mode, wMm, hMm, letterSpacing, fieldRole },
    transform: opts.transform ? { ...defaultTf(), ...opts.transform } : opts.updateItem ? { ...opts.updateItem.transform } : defaultTf(),
    visible: true,
  };
  if (opts.detached) return item;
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
    // Always keep QR face clean so stacked icons/text can never ruin scannability
    if (!opts.keepOthers && face.items.some((x, idx) => idx !== exIdx && x.visible !== false)) {
      face.items = [...face.items.filter(x => x.visible === false && x.type !== "qr"), item];
      replacedOthers = true;
    } else {
      face.items[exIdx] = item;
    }
  } else {
    if (!opts.keepOthers && face.items.some((x) => x.visible !== false)) {
      face.items = [...face.items.filter(x => x.visible === false), item];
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

  const size = 384;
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
  const finderLocal = (r, c) => {
    if (r < 7 && c < 7) return [r, c];
    if (r < 7 && c >= qrSize - 7) return [r, c - (qrSize - 7)];
    if (r >= qrSize - 7 && c < 7) return [r - (qrSize - 7), c];
    return null;
  };
  const isDotsFinderCorner = (fl) =>
    style === "dots" && fl && ((fl[0] === 0 || fl[0] === 6) && (fl[1] === 0 || fl[1] === 6));
  for (let r = 0; r < qrSize; r++) {
    for (let c = 0; c < qrSize; c++) {
      const fl = finderLocal(r, c);
      if (isDotsFinderCorner(fl)) continue;
      const lx = -half + (c + (quietModules ?? 1) + 0.5) * modMm;
      const ly = half - (r + (quietModules ?? 1) + 0.5) * modMm;
      const expected = Boolean(grid[r][c]);
      const got = sampleIsFg(lx, ly);
      total++;
      if (got !== expected) {
        mismatched++;
        if (fl) finderBad++;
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

function autoArrangeFace(faceKey, face = getFace(faceKey), spec = state.spec) {
  const frames = face.items.filter((x) => x.visible !== false && x.meta?.editionFrame);
  for (const fr of frames) fr.transform = editionTransform(state.spec);
  const vis = face.items.filter((x) => x.visible !== false && x.type !== "pattern" && !x.meta?.editionFrame && !x.meta?.editionArc);
  if (!vis.length) return;
  const rMm = (spec?.diameter_mm || 40) * 0.5;
  const rw = spec?.rim_width_mm || 4.2;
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
  const has3d = Boolean(state.last3dMeshes?.length);
  const isSingleStage = !overrideSize && !state.mixedPlate && !state.stackPreview && !(state.step === 4 && (spec.plate_count || 1) > 1);
  const fullPreview2D = isSingleStage && (!has3d || state.previewPending);
  if (overrideSize || fullPreview2D) {
    if (fullPreview2D) {
      // Soft tabletop shadow so the 0ms instant preview feels grounded on the felt stage
      ctx.save();
      ctx.shadowColor = "rgba(0, 0, 0, 0.42)";
      ctx.shadowBlur = Math.max(14, R * 0.14);
      ctx.shadowOffsetY = Math.max(6, R * 0.06);
      if (spec.outline && spec.outline !== "circle") {
        framePath(ctx, spec.outline, cx, cy, (rMm + 1.8) * pxPerMm);
      } else {
        ctx.beginPath(); ctx.arc(cx, cy, R, 0, Math.PI * 2);
      }
      ctx.fillStyle = cRimA;
      ctx.fill();
      ctx.restore();
    }
    drawRim(ctx, spec, m, hyMm, rInMm, cBase, cRimA, cRimB, cRing);
  }

  // Only draw temporary artwork while the mesh regenerates or before first 3D lands.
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
  const srcCompare = !overrideSize && state.compareOrigActive && state.imageSources[faceKey];
  const preview = overrideSize || fullPreview2D || state.drag2d?.moved || state.previewPending;
  if (!overrideSize && (preview || srcCompare)) {
    ctx.fillStyle = cBase;
    ctx.fillRect(0, 0, w, h);
  }
  if (srcCompare && srcCompare._imgEl?.complete && srcCompare._imgEl.naturalWidth > 0) {
    const imgItem = currentImage() || face.items.find((x) => x.type === "image");
    const tf = imgItem?.transform || defaultTf();
    const bb = imgItem ? computeBBox(getItemCompiled({ ...imgItem, transform: defaultTf() })) : null;
    const imgEl = srcCompare._imgEl;
    const aspect = imgEl.naturalWidth / Math.max(1, imgEl.naturalHeight);
    const baseWmm = bb ? Math.max(6, bb.w) : 22;
    const baseHmm = bb ? Math.max(6, bb.h) : baseWmm / aspect;
    let drawW = baseWmm, drawH = baseWmm / aspect;
    if (drawH < baseHmm * 0.92) { drawH = baseHmm; drawW = drawH * aspect; }
    ctx.save();
    ctx.translate(toX(tf.x || 0), toY(tf.y || 0));
    ctx.rotate(-((tf.rotateDeg || 0) * Math.PI) / 180);
    const sc = tf.scale || 1;
    ctx.drawImage(imgEl, -drawW * 0.5 * sc * pxPerMm, -drawH * 0.5 * sc * pxPerMm, drawW * sc * pxPerMm, drawH * sc * pxPerMm);
    ctx.restore();
  } else {
    const fObj = ensureFaceExtras(face);
    const visItems = fObj.items.filter((x) => x.visible !== false);
    const fgItems = visItems.filter((x) => x.type !== "pattern");
    // Use the same masks and motif positions as the printable model.
    if (preview && (fgItems.length !== visItems.length || (fObj.field?.kind && fObj.field.kind !== "none"))) {
      for (const lr of compileFaceLayers(null, spec, fObj).layers.reverse()) {
        if (!lr.role) continue;
        ctx.fillStyle = pal[Math.min(pal.length - 1, lr.slot)] || pal[0];
        lr.paths.forEach(p => { drawPolyPath(ctx, p, toX, toY); ctx.fill("evenodd"); });
      }
    }
    // 1) Foreground items
    for (let idx = fgItems.length - 1; idx >= 0; idx--) {
      const it = fgItems[idx];
      if (!preview && it !== editing) continue;
      const comp = getItemCompiled(it, spec);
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
    ctx.textAlign = "center"; ctx.fillText(uiText("1 元硬币 Ø25mm"), cx, cy + 12.5 * pxPerMm + 16);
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

/* ---- 2D Drag, Corner Scale, Rotate, Alt-Clone & Inline Text Edit ---- */
const _hitCtx = document.createElement("canvas").getContext("2d");
function facePointFromEvent(e) {
  const surface = $("#canvas3d");
  const cvs = $("#canvas2d");
  const t = state.faceMatrix;
  if (!t) return null;
  const rect = surface.getBoundingClientRect();
  const x = e.clientX - rect.left, y = e.clientY - rect.top;
  const a = t.m11 - x * t.m14, b = t.m21 - x * t.m24, c = x * t.m44 - t.m41;
  const d = t.m12 - y * t.m14, f = t.m22 - y * t.m24, g = y * t.m44 - t.m42;
  const det = a * f - b * d;
  if (!Number.isFinite(det) || Math.abs(det) < 1e-8) return null;
  const sx = (c * f - b * g) / det;
  const sy = (a * g - c * d) / det;
  const m = getChipMetrics2D(cvs);
  return { sx, sy, wx: (sx - m.cx) / m.pxPerMm, wy: (m.cy - sy) / m.pxPerMm, m, clientRelX: x, clientRelY: y, rect };
}

function pickFaceItemAt(wx, wy, face = getFace()) {
  const sel = getSelectedItem();
  const identity = (v) => v;
  let target = null, region = -1;
  for (const it of face.items) {
    if (it.visible === false || it.type === "pattern") continue;
    const layers = getItemCompiled(it);
    const bb = computeBBox(layers);
    if (!bb || wx < bb.minX - 1.2 || wx > bb.maxX + 1.2 || wy < bb.minY - 1.2 || wy > bb.maxY + 1.2) continue;
    if (it === sel || face.items.length === 1) target ??= it;
    const hit = layers.findIndex((lr) => lr.paths.some((p) => {
      drawPolyPath(_hitCtx, p, identity, identity);
      return _hitCtx.isPointInPath(wx, wy, "evenodd");
    }));
    if (hit < 0) continue;
    target = it;
    if (it.type === "image") region = hit;
    break;
  }
  return { target, region };
}

function closeInlineTextEditor() {
  state.inlineTextTargetId = null;
  $("#inlineTextEditor")?.classList.add("hidden");
}

function openInlineTextEditor(item, stageX, stageY) {
  if (!item || item.type !== "text") return;
  const stage = $("#feltStage");
  const box = $("#inlineTextEditor");
  const input = $("#inlineTextInput");
  if (!box || !input) return;
  state.inlineTextTargetId = item.id;
  getFace().selectedId = item.id;
  const clampedX = Math.max(116, Math.min(stage.clientWidth - 116, stageX));
  const clampedY = Math.max(66, Math.min(stage.clientHeight - 96, stageY));
  box.style.left = `${clampedX}px`;
  box.style.top = `${clampedY}px`;
  input.value = item.meta?.text || item.label || "";
  box.classList.remove("hidden");
  requestAnimationFrame(() => { input.focus(); input.select(); });
}

async function commitInlineTextEditor() {
  const id = state.inlineTextTargetId;
  if (!id) return;
  const input = $("#inlineTextInput");
  const val = (input?.value || "").trim();
  closeInlineTextEditor();
  if (!val) return;
  const target = getFace().items.find((x) => x.id === id && x.type === "text");
  if (!target || val === (target.meta?.text || target.label)) return;
  $("#txtGraphicInput").value = val;
  await addTextItem(state.activeFace, val, target.meta?.mode || "straight", {
    fontId: target.meta?.font || state.textFontId,
    slot: target.layersRaw?.[0]?.slot,
    updateItem: target,
  });
  pushHistory(); renderFaceItemsUI(); draw2D(); scheduleRegenerate(40);
  toast(`文字已更新为「${val}」`);
}

function setDragReadout(text = "", snapped = false) {
  const el = $("#dragReadout");
  if (!el) return;
  el.textContent = text;
  el.classList.toggle("hidden", !text);
  el.classList.toggle("snapped", Boolean(snapped));
}

function bind2DInteractions() {
  const surface = $("#canvas3d");
  surface.addEventListener("pointerdown", (e) => {
    if (!state.editCamera) return;
    closeInlineTextEditor();
    // In layout mode even a miss must never start a camera gesture.
    e.preventDefault();
    if (e.button !== 0 || !e.isPrimary || !state.faceMatrix) return;
    const face = getFace();
    const hitPt = facePointFromEvent(e);
    if (!hitPt) return;
    const { sx, sy, wx, wy, m } = hitPt;
    const grab = () => surface.setPointerCapture(e.pointerId);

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
    let { target, region } = pickFaceItemAt(wx, wy, face);
    if (target) {
      let cloned = false;
      if (e.altKey) {
        const copy = structuredClone(target);
        copy.id = uid(target.type);
        face.items.push(copy);
        target = copy;
        cloned = true;
      }
      grab();
      face.selectedId = target.id;
      state.drag2d = { mode: "move", item: target, region, cloned, startX: wx, startY: wy, baseX: target.transform.x, baseY: target.transform.y };
      if (target !== sel || cloned) showItemControls(target);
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
    const hitPt = facePointFromEvent(e);
    if (!hitPt) return;
    const { wx, wy, m } = hitPt;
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
      const bothSnap = state.snapLines.x && state.snapLines.y;
      const prefix = d.cloned ? "复制 · " : "";
      setDragReadout(bothSnap ? `${prefix}居中对齐` : `${prefix}X ${d.item.transform.x.toFixed(1)} · Y ${d.item.transform.y.toFixed(1)} mm`, bothSnap);
    } else if (d.mode === "scale") {
      const dist = Math.max(0.5, Math.hypot(wx - d.item.transform.x, wy - d.item.transform.y));
      d.item.transform.scale = +Math.max(0.1, Math.min(3, d.baseScale * (dist / d.startDist))).toFixed(2);
      setDragReadout(`缩放 ${Math.round(d.item.transform.scale * 100)}%`, false);
    } else if (d.mode === "rotate") {
      const ang = Math.atan2(wy - d.item.transform.y, wx - d.item.transform.x);
      let rot = d.baseRot + ((ang - d.startAng) * 180) / Math.PI;
      let snapped = false;
      if (!e.shiftKey) {
        const snap = Math.round(rot / 15) * 15;
        if (Math.abs(rot - snap) < 4) { rot = snap; snapped = true; }
      }
      d.item.transform.rotateDeg = +rot.toFixed(0);
      setDragReadout(`旋转 ${d.item.transform.rotateDeg}°${snapped ? " · 15°档" : ""}`, snapped);
    }
    draw2D();
  });
  surface.addEventListener("lostpointercapture", () => {
    if (!state.drag2d) return;
    const { moved, region, item, cloned } = state.drag2d;
    if (!moved && region >= 0) {
      state.paintIndex = region;
      if (state.activeSrcTab !== "upload") showItemControls(item);
      renderImageControls();
    }
    state.drag2d = null;
    state.snapLines.x = false; state.snapLines.y = false;
    setDragReadout("");
    if (moved || cloned) { pushHistory(); scheduleRegenerate(90); }
    draw2D();
  });

  // Double-click any text directly on the 3D or 2D chip face to edit in place!
  surface.addEventListener("dblclick", (e) => {
    if (state.step === 3 || state.step === 4 || state.stackPreview || state.mixedPlate || !state.faceMatrix) return;
    const hitPt = facePointFromEvent(e);
    if (!hitPt) return;
    const { target } = pickFaceItemAt(hitPt.wx, hitPt.wy, getFace());
    if (target?.type === "text") {
      e.preventDefault();
      openInlineTextEditor(target, hitPt.clientRelX, hitPt.clientRelY);
    }
  });
}

// Map the edit handles and live artwork onto the actual chip face using WebGL's camera matrix.
function alignEditor({ mvp, pitch, dragging }) {
  const canvas = $("#canvas2d");
  const back = pitch < 0;
  if (dragging && !state.stackPreview) {
    $("#camIsoBtn").classList.add("active");
    $("#camFrontBtn").classList.remove("active");
    $("#camBackBtn").classList.remove("active");
  }
  if (dragging && !state.stackPreview && back !== (state.activeFace === "back")) {
    state.activeFace = back ? "back" : "front";
    renderStep2UI(); draw2D();
  }
  const hidden = state.stackPreview || back !== (state.activeFace === "back") || Math.abs(pitch) < 0.12 ||
    state.mixedPlate || (state.step === 4 && (state.spec.plate_count > 1 || +$("#rngClipZ").value < +$("#rngClipZ").max));
  canvas.style.visibility = hidden ? "hidden" : "";
  if (hidden) { state.faceMatrix = null; return; }
  const { w, h, pxPerMm, cx, cy } = getChipMetrics2D(canvas);
  if (w < 4 || h < 4 || !Number.isFinite(pxPerMm) || pxPerMm <= 0) { state.faceMatrix = null; return; }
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
    fitShortSide: true,
    onCameraChange: alignEditor,
    printerProfile: state.spec?.printer_profile || "elegoo_cc",
  });
  const surface = $("#canvas3d");
  let tap;
  surface.addEventListener("pointerdown", e => {
    tap = !state.editCamera && e.isPrimary && e.button === 0 ? [e.clientX, e.clientY] : null;
  });
  surface.addEventListener("pointermove", e => {
    if (tap && Math.hypot(tap[0] - e.clientX, tap[1] - e.clientY) > 4) tap = null;
  });
  surface.addEventListener("pointercancel", () => { tap = null; });
  surface.addEventListener("pointerup", e => {
    if (!tap || !e.isPrimary || e.button !== 0) return;
    tap = null;
    if (state.step === 3) {
      focusPart(state.viewer3d.pickPart(e));
      return;
    }
    // Single-click directly on a 3D face element -> enter workspace & select!
    if (state.step !== 4 && !state.stackPreview && !state.mixedPlate && state.faceMatrix) {
      const hitPt = facePointFromEvent(e);
      if (hitPt) {
        const { target } = pickFaceItemAt(hitPt.wx, hitPt.wy, getFace());
        if (target) {
          getFace().selectedId = target.id;
          showItemControls(target);
          draw2D();
        }
      }
    }
  });
  state.viewer3d.setAutoSpin(false);
  state.viewer3d.setGridVisible(false);
  set3DCam("iso", 1);
  return state.viewer3d;
}

function chipShapeKey(spec = state.spec) {
  return `${spec?.outline || "circle"}|${spec?.hole_style || "none"}|${spec?.diameter_mm || 40}`;
}

function setStageBusy(busy, text = "正在更新 3D 细节…") {
  clearTimeout(state.busyPillTimer);
  const pill = $("#stageBusyPill");
  if (!pill) return;
  if (!busy) {
    pill.classList.add("hidden");
    return;
  }
  // Only show post-boot busy pill when the cold-start WASM banner is already hidden
  const bootVisible = !$("#wasmStatusPill")?.classList.contains("hidden");
  if (bootVisible) return;
  $("#stageBusyText").textContent = text;
  state.busyPillTimer = setTimeout(() => {
    if (!$("#wasmStatusPill")?.classList.contains("hidden")) return;
    pill.classList.remove("hidden");
  }, 140);
}

function uploadMeshesTo3D(meshes, centers = null) {
  ensureViewer3D();
  if (!state.mixedPlate && !state.stackPreview && !state.editCamera && !state.showBedIn3D &&
      state.last3dShapeKey !== chipShapeKey(state.spec)) {
    set3DCam("iso", 0);
  }
  const thick = state.stats?.body_thickness_mm ?? state.spec?.thickness_mm ?? 3.0;
  state.last3dShapeKey = chipShapeKey(state.spec);
  state.viewer3d.setBedPrinter(state.spec?.printer_profile || "elegoo_cc");
  state.viewer3d.setShadowFootprints(centers || state.stats?.chip_centers || [[0, 0, (state.spec?.diameter_mm || 40) * 0.5]]);
  state.viewer3d.setFinishStyle(state.spec?.finish_style || "matte");
  state.viewer3d.setBackPlateType(state.spec?.back_plate_type || "textured_pei");
  state.viewer3d.setStackCount(state.stackPreview && !state.showBedIn3D && !state.mixedPlate ? 8 : 1, thick);
  state.viewer3d.clearMeshes();
  meshes.forEach((m) => {
    state.viewer3d.setMesh(m.name, m.buffer, {
      runs: state.stats?.part_runs?.[m.name],
      color: hexToRgb01(m.color),
      material: { spec: 0.22, shine: 32, rim: 0.12, alpha: 1.0 },
      visible: true,
    });
  });
  state.viewer3d.setMeshesVisible(true);
  $("#toggleBedBtn").classList.toggle("active", state.showBedIn3D);
  state.viewer3d.setGridVisible(state.showBedIn3D);
}

function setStackPreview(on, animate = true) {
  const allow = Boolean(on) && !state.mixedPlate && !(state.step === 4 && state.spec.plate_count > 1);
  if (allow && state.editCamera) toggleArtworkEditing();
  closeInlineTextEditor();
  state.stackPreview = allow;
  $("#stackViewBtn")?.classList.toggle("active", allow);
  const thick = state.stats?.body_thickness_mm ?? state.spec?.thickness_mm ?? 3.0;
  if (allow) {
    state.showBedIn3D = false;
    $("#toggleBedBtn")?.classList.remove("active");
    state.viewer3d?.setGridVisible(false);
    state.viewer3d?.setStackCount(8, thick);
    ["#camIsoBtn", "#camFrontBtn", "#camBackBtn"].forEach((s) => $(s)?.classList.remove("active"));
    const dist = Math.max(frameWidth(state.spec) * 2.45, 92);
    state.viewer3d?.animateCameraTo(0.42, 0.36, dist, [0, 0, thick * 3.8], animate ? 340 : 0);
    $("#viewHint").textContent = "8 枚叠放预览 · 拖动欣赏侧面边条层次";
  } else {
    state.viewer3d?.setStackCount(1, thick);
    if (!state.editCamera) $("#viewHint").textContent = "拖动转筹码 · 滚轮缩放视野";
  }
  draw2D();
}

function set3DCam(mode, duration = 280) {
  if (state.stackPreview) setStackPreview(false, false);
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
  const count = state.step !== 4 ? 1 : state.mixedPlate ? state.plateQueue.length : state.spec.plate_count || 1;
  const dist = state.step === 4 && (state.showBedIn3D || count > 1) ? 430 : frameWidth(state.spec) * 1.9;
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
  $("#mixIncludeTraysWrap")?.classList.toggle("hidden", !state.mixedPlate);
  $("#stackViewBtn")?.classList.toggle("hidden", state.step === 4 && (state.mixedPlate || state.spec.plate_count > 1));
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
      const colTxt = state.mixedPlate && mixRuns[i]?.color_count ? ` (${mixRuns[i].color_count}色)` : "";
      const last = batchRepeats.slice(0, i+1).reduce((a,b)=>a+b,0);
      const first = last - batchRepeats[i] + 1;
      b.textContent = `第 ${first === last ? first : first+"–"+last} 盘 · 每盘 ${n} 枚${colTxt}`;
      b.onclick = () => {
        if (arranging || i===batchIndex) return;
        batchIndex = i;
        if (state.mixedPlate) previewMixedPlate(true);
        else regenerateModel(true);
      };
      panel.append(b);
    });
  }
  refreshMixReconcileNote(stats);
  const label = state.mixedPlate ? "当前盘 · 打印 "+batchRepeats[batchIndex]+" 次" : "每盘 "+stats.plate_count+" 枚";
  $("#btnDownload3MF").textContent = plates>1 ? "下载"+label+" (.3MF)" : "下载打印文件 (.3MF)";
  $("#btnExportMixedPlate3MF").disabled = !stats.bed_fit;
  $("#btnExportMixedPlate3MF").classList.toggle("hidden", !state.plateQueue.length || state.mixedPlate);
  $$("#expCountBtns button").forEach(b => b.classList.toggle("active", !state.mixedPlate && +b.dataset.cnt===state.spec.plate_count));
}
function scheduleRegenerate(delay = 110) {
  startLayout();
  state.genSeq++;
  const singleView = !state.mixedPlate && !state.stackPreview && !(state.step === 4 && (state.spec?.plate_count || 1) > 1);
  state.previewPending = singleView;
  // Hide stale differently-shaped 3D silhouette during shape/outline switches so old corners never peek out
  if (singleView && state.last3dMeshes?.length && state.last3dShapeKey && state.last3dShapeKey !== chipShapeKey(state.spec)) {
    state.viewer3d?.setMeshesVisible(false);
  }
  if (state.previewPending) draw2D();
  setStageBusy(true);
  clearTimeout(state.regenTimer);
  state.regenTimer = setTimeout(regenerateModel, delay);
}

async function regenerateModel(switching = false) {
  startLayout();
  const seq = ++state.genSeq;
  $("#pipSpinner").classList.remove("hidden");
  setStageBusy(true);
  try {
    const spec = buildPayloadSpec();
    if (state.step !== 4) spec.plate_count = 1;
    else if (switching) spec.plate_count = batchSizes[batchIndex];
    const buf = await apiPostBinary("generate", spec);
    if (!buf || seq !== state.genSeq) return;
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
    state.lastGenFailed = false;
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
    uploadMeshesTo3D(meshes, meta.stats?.chip_centers || null);
    draw2D();
    return meta.printability;
  } catch (err) {
    if (seq !== state.genSeq) return;
    // Never show an old stale 3D model masquerading as the new design!
    state.lastGenFailed = true;
    state.previewPending = true;
    state.viewer3d?.setMeshesVisible(false);
    draw2D();
    const rawMsg = String(err?.message || err || "");
    const msg = /Failed to fetch|NetworkError|ERR_CONNECTION/i.test(rawMsg)
      ? "本地服务未连接，请重启「启动筹码工坊.bat」或刷新页面"
      : friendlyError(err, "模型生成遇到异常，请调整图案后重试");
    toast(msg, 4200);
  } finally {
    if (seq === state.genSeq) {
      $("#pipSpinner").classList.add("hidden");
      setStageBusy(false);
      if (!state.lastGenFailed && state.previewPending) { state.previewPending = false; draw2D(); }
    }
  }
}

/* ---- Stats, Printability & Honest Rim Comparison ---- */
function chipFootprint(spec, stats) {
  const shape = spec.outline || "circle";
  const dims = stats?.single_size_mm;
  if (dims && (shape !== "circle" || dims[0] !== dims[1])) {
    return outlines[shape] + " " + dims.map(n => n.toFixed(1)).join(" × ");
  }
  return "Ø" + spec.diameter_mm;
}

function printColors(st) {
  return [...new Set(st?.used_colors || st?.plate_colors || state.spec.palette)].sort((a, b) => relLum(b) - relLum(a));
}

function canPolish(fk) {
  return state.printability?.[fk]?.checks?.some((c) => c.fix === "thicken" || c.fix === "clean_islands") &&
    getFace(fk).items.some((it) => it.visible !== false && !it.meta?.editionFrame && (it.type === "image" || it.type === "icon"));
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
  $("#printColorOrder").textContent =
    "上料顺序  " + printColors(st).map((hex, i) => (i + 1) + " · " + swatchName(hex)).join("　");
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
  const footprint = chipFootprint(state.spec, st);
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
    const hasChinese = ["front", "back"].some(fk => getFace(fk).items.some(it =>
      it.visible !== false && it.type === "text" && /\p{Script=Han}/u.test(it.meta?.text || "")));
    details.classList.toggle("hidden", !issues.size);
    const chip = $("#issueChipBtn");
    chip.className = "issue-chip " + pr.status;
    chip.classList.toggle("hidden", !issues.size);
    state.showMarkers = false;
    syncMarkerButton();

    const blocked = st.bed_fit === false;
    const hasQrFail = ["front", "back"].some((fk) => {
      const hasQr = getFace(fk).items.some((x) => x.visible !== false && x.type === "qr");
      if (!hasQr) return false;
      const sc = verifyQrFaceScannable(fk);
      return (sc && !sc.ok) || (pr[fk]?.checks || []).some((c) => c.level === "fail" && (c.id === "qr_contrast" || c.id === "qr_size" || c.id === "margin"));
    });
    const hasQrWarn = ["front", "back"].some((fk) => {
      const hasQr = getFace(fk).items.some((x) => x.visible !== false && x.type === "qr");
      if (!hasQr) return false;
      return (pr[fk]?.checks || []).some((c) => c.level !== "pass" && (c.id === "qr_contrast" || c.id === "qr_size" || c.id === "margin"));
    });
    const hasQrIssue = hasQrFail || hasQrWarn;
    const effStatus = blocked || hasQrFail ? "fail" : pr.status;
    chip.className = "issue-chip " + effStatus;
    chip.classList.toggle("hidden", !issues.size && !hasQrFail);
    if (hasQrFail && !issues.size) {
      $("#issueChipText").textContent = "二维码被遮挡 · 去修复";
    }
    $("#checkSummaryBox").className = "check-compact " + effStatus;
    $("#checkSummaryText").textContent = blocked ? "无法打印 · 超出打印区" :
      hasQrFail ? "二维码可能扫不出 · 请点右侧修好" :
      pr.status === "pass" ? "可打印 · 图案检查通过" :
      pr.status === "warn" ? (hasChinese ? "可导出 · 已按喷嘴适配中文" : "可导出 · 有细节建议") : "请先调整标出的问题";
    $("#printDetails").classList.toggle("hidden", !issues.size);
    $("#printDetails").open = effStatus === "fail";
    $("#printDetails summary").textContent = `查看 ${issues.size} 条打印建议`;
    const canFixAny = ["front", "back"].some(canPolish) || hasQrIssue;
    $("#btnOptimizeAll").textContent = "优化并复查";
    $("#btnOptimizeAll").classList.toggle("hidden", !canFixAny);
  }

  $("#checkSummaryBox").classList.toggle("hidden", !pr);
  if (!pr) {
    $("#printDetails").classList.add("hidden");
    $("#issueChipBtn").classList.add("hidden");
    $("#issueDetails").classList.add("hidden");
  }
  showExportWarnings(st);
  if (state.step === 4 && (st.plate_count > 1 || state.mixedPlate)) {
    $("#stageSpecBadge").textContent = (state.mixedPlate ? "混排" : "本盘") + " " + st.plate_count + " 枚 · " + st.bbox_mm.slice(0,2).join(" × ") + " mm";
  }

  // Internal cavity alert (NFC / Magnet / 1-Yuan Coin / Steel Washer / Custom Metal Core)
  const cm = st.cavity_mode || "none";
  const card = $("#cavityAlertCard");
  const requested = state.spec.cavity_mode || "none";
  const cavNames = { nfc: "NFC 贴纸", coin: "1 元硬币", magnet: "磁铁", washer: "钢垫片", custom: "自定义金属芯" };
  if (state.mixedPlate) {
    const pauses = st.slicer_profile.pauses;
    card.classList.toggle("hidden", !pauses.length);
    card.textContent = pauses.map(([z, kind]) => "Z=" + z + " mm 放入" + (cavNames[kind] || kind)).join(" · ");
    $("#stageSpecBadge").textContent += " · " + st.color_count + " 色";
  } else if (requested !== "none" && (cm !== requested || st.cavity_height_mm < (state.spec[requested + "_height_mm"] || 0.8))) {
    card.classList.remove("hidden");
    card.textContent = (!st.cavity_height_mm ? "未生成夹层。" : `夹层高度只有 ${st.cavity_height_mm} mm。`) +
      "请在「款式」中减小面层厚度，或更换更厚的筹码再导出。";
  } else if (cm !== "none" && st.nfc_pause_z_mm) {
    const nm = cavNames[cm] || cm;
    const tip = cm === "nfc"
      ? "玩法：封顶打印后用手机贴近写入个人主页、Wi-Fi 或桌游规则卡。"
      : cm === "magnet"
        ? "放入前可在槽底点 1 滴胶水防晃响；注意儿童误吞风险。"
        : cm === "coin"
          ? "放入前可在槽底点 1 滴胶水防晃响；仅作配重，请勿流通。"
          : "放入前可在槽底点 1 滴胶水防晃响，手感更接近专业配重币。";
    const thickNote = st.body_thickness_mm > state.spec.thickness_mm ? `（已自动加厚至 ${st.body_thickness_mm} mm）` : "";
    card.classList.remove("hidden");
    card.innerHTML = `<div class="cavity-alert-head"><span>计划在第 ${st.nfc_pause_layer} 层（Z=${st.nfc_pause_z_mm}mm）放入${nm}</span></div><div>夹层 Ø${st.cavity_diameter_mm}×${st.cavity_height_mm}mm${thickNote}。${tip}</div>`;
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
    openInspirationStrip("around");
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
      pushHistory(); renderStep1UI(); renderPatternUI(); set3DCam("iso"); draw2D(); scheduleRegenerate(0);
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
        const hasQr = face.items.some((x) => x.visible !== false && x.type === "qr");
        const selected = getSelectedItem();
        const sel = ["icon", "image"].includes(selected?.type) ? selected : face.items.find((x) => x.type === "icon" || x.type === "image");
        if (hasQr) {
          if (!confirm(uiText("使用图标将替换本面的可见内容，包括二维码。继续吗？"))) return;
          // Never stack an icon over a QR code (destroys scannability); cleanly replace the QR face
          face.items = [...face.items.filter(x => x.visible === false), it];
          toast("已替换为新图标（如需保留二维码，请点「翻到背面」放在另一面，Ctrl+Z 可撤销）", 3200);
        } else if (!state.iconStackMode && sel && (sel.type === "icon" || sel.type === "image")) {
          if (sel.meta?.editionFrame && !confirm(uiText("替换经典外框？独立文字会保留。想保留外框，请取消后选择「叠放」。"))) return;
          it.id = sel.id; it.transform = { ...sel.transform };
          face.items[face.items.indexOf(sel)] = it;
        } else {
          if (face.items.length > 0 && state.iconStackMode) it.transform = { x: 0, y: 2.8, scale: 0.58, rotateDeg: 0 };
          face.items.push(it);
        }
        face.selectedId = it.id;
        const fgCount = face.items.filter((x) => x.visible !== false && x.type !== "pattern").length;
        if ((!state.iconStackMode || hasQr) && fgCount === 1) {
          const limit = state.spec.diameter_mm / 2 - state.spec.rim_width_mm - 0.75;
          const overflow = getItemCompiled(it).some(l => l.paths.some(p => p.outer.some(([x, y]) => Math.hypot(x, y) > limit)));
          if (overflow) fitImage(it);
        }
        if (!state.iconStackMode && fgCount === 2 && face.items.some(x => x.type === "text")) autoArrangeFace(state.activeFace);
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
  const selected = getSelectedItem();
  const editingText = selected?.type === "text";
  const choices = $("#textChoices");
  const texts = face.items.filter(it => it.visible !== false && it.type === "text");
  choices.classList.toggle("hidden", !texts.length);
  choices.replaceChildren(...texts.map(it => {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "pill-btn" + (it === selected ? " active" : "");
    const role = it.meta.fieldRole === "denom" ? "面值" : WARP_LABELS[it.meta.mode] || "文字";
    b.textContent = role + " · " + it.meta.text;
    b.title = b.textContent;
    b.onclick = () => {
      face.selectedId = it.id;
      renderFaceItemsUI();
      draw2D();
      input.select();
    };
    return b;
  }));
  $("#btnUpdateText").classList.toggle("hidden", !editingText);
  $("#btnApplyText").classList.toggle("btn-primary", !editingText);
  $("#btnApplyText").classList.toggle("btn-secondary", editingText);
  $("#btnApplyText").textContent = editingText ? "另加一段" : "添加到本面";
  const input = $("#txtGraphicInput");
  if (input.dataset.selection !== (editingText ? selected.id : "")) {
    input.dataset.selection = editingText ? selected.id : "";
    input.value = editingText ? selected.meta.text : "";
    state.txtFieldRole = editingText ? selected.meta.fieldRole || "" : "";
    if (editingText) {
      state.txtMode = selected.meta.mode || "straight";
      state.textFontId = selected.meta.font || state.textFontId;
    }
    $$("#fontPresetGrid [data-fid]").forEach(b => b.classList.toggle("active", b.dataset.fid === state.textFontId));
    $$("#txtModeBtns [data-tm]").forEach(b => b.classList.toggle("active", b.dataset.tm === state.txtMode));
    $$("#txtFieldRoleBtns [data-frole]").forEach(b => b.classList.toggle("active", b.dataset.frole === state.txtFieldRole));
  }
  renderImageControls();
  $("#faceItemsCount").textContent = `本面元素 (${face.items.length})`;
  $("#btnClearFaceQuick").classList.toggle("hidden", face.items.length === 0);
  const bar = $("#faceItemsBar");
  const pal = state.spec.palette;
  bar.innerHTML = face.items.map((it) => {
    const col = pal[it.type === "pattern" ? (it.meta?.pattern?.slot ?? 1) : (it.layersRaw?.[0]?.slot ?? 0)] || "#888";
    const roleTag = it.meta?.fieldRole && FIELD_ROLE_LABELS[it.meta.fieldRole] ? `<em class="field-role-tag">${FIELD_ROLE_LABELS[it.meta.fieldRole]}</em>` : "";
    return `<div class="elem-chip ${it.id === face.selectedId ? "active" : ""}" data-id="${it.id}"><i style="background:${col}" data-cycle-color="${it.id}" title="点击切换颜色"></i><span></span>${roleTag}<button data-del="${it.id}" type="button" title="删除">×</button></div>`;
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
      // Re-map graphics, field partition & live pattern so they stay high-contrast against the new base
      const hi = highContrastSlot(state.spec.slot_map.base, state.spec.palette);
      ["front", "back"].forEach((fk) => {
        const f = ensureFaceExtras(getFace(fk));
        if (f.field?.kind && f.field.kind !== "none") {
          f.field.slot = Math.min(palette.length - 1, f.field.slot ?? hi);
          if (palette[f.field.slot] === palette[state.spec.slot_map.base]) f.field.slot = hi;
        }
        f.items.forEach((it) => {
          if (it.type === "image") return;
          if (it.type === "pattern" && it.meta?.pattern) {
            it.meta.pattern.slot = Math.min(palette.length - 1, it.meta.pattern.slot ?? hi);
            if (palette[it.meta.pattern.slot] === palette[state.spec.slot_map.base]) it.meta.pattern.slot = hi;
            return;
          }
          if (it.type === "text" || it.type === "qr") it.layersRaw[0].slot = hi;
          else it.layersRaw.forEach((lr) => {
            lr.slot = Math.min(palette.length - 1, lr.slot);
            if (palette[lr.slot] === palette[state.spec.slot_map.base]) lr.slot = hi;
          });
        });
      });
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
        state.viewer3d.animateCameraTo(0, 0.12, frameWidth(state.spec) * 1.8, [0, 0, state.spec.thickness_mm / 2], 260);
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
      getFace(fk).items.forEach((it) => {
        if (it.type === "pattern" && it.meta?.pattern) it.meta.pattern.slot = ns;
        else (it.layersRaw || []).forEach((lr) => { lr.slot = ns; });
      });
      pushHistory(); renderStep3UI(); renderPatternUI(); renderFaceItemsUI(); draw2D(); scheduleRegenerate(50);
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
  strip.innerHTML = pal.map((hex, i) =>
    `<button class="slot-chip" data-slot="${i}" type="button"><span class="slot-chip-dot" style="background:${hex}"></span><span>${swatchName(hex)}</span></button>`
  ).join("") + (!mixed && pal.length < 8 ? `<button class="slot-add-btn" id="btnAddSlot" type="button">+ 加颜色</button>` : "");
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

function fixQrFaceAuto(faceKey) {
  const face = getFace(faceKey);
  const qrItem = face.items.find((x) => x.visible !== false && x.type === "qr");
  if (!qrItem) return false;
  let changed = false;
  // Separate non-QR items covering the QR: if the other face is empty, preserve them there!
  const others = face.items.filter((x) => x !== qrItem && x.visible !== false);
  if (others.length) {
    const otherKey = faceKey === "front" ? "back" : "front";
    const otherFace = getFace(otherKey);
    if (!otherFace.items.some((x) => x.visible !== false)) {
      otherFace.items = others.map((x) => structuredClone(x));
      otherFace.selectedId = null;
    }
    face.items = [qrItem];
    changed = true;
  }
  // Ensure highest contrast slot against base
  const pal = state.spec.palette;
  const baseSlot = state.spec.slot_map.base ?? 0;
  const bestSlot = highContrastSlot(baseSlot, pal);
  if ((qrItem.layersRaw?.[0]?.slot ?? -1) !== bestSlot) {
    qrItem.layersRaw.forEach((lr) => { lr.slot = bestSlot; });
    changed = true;
  }
  // Center & safely fit inside the current outline's printable zone
  fitImage(qrItem);
  qrItem.transform.rotateDeg = 0;
  changed = true;
  return changed;
}

function showExportWarnings(stats) {
  const warnings = [];
  let badQrFace = null;
  if (stats?.bed_fit === false) {
    const [w, h] = stats.bbox_mm;
    warnings.push("排版 " + w + " × " + h + " mm 超出可用打印区，请减少数量或分盘。");
  }
  for (const fk of state.mixedPlate ? [] : ["front", "back"]) {
    const scan = verifyQrFaceScannable(fk);
    if (scan && !scan.ok) {
      badQrFace = badQrFace || fk;
      warnings.push(`${fk === "front" ? "正面" : "背面"}二维码可能扫不出（${scan.reasons.join("、")}）`);
    }
  }
  const clipped = !state.mixedPlate && ["front", "back"].some(fk =>
    state.printability?.[fk]?.checks?.some(c => c.id === "margin" && c.level === "fail"));
  if (clipped) warnings.push("图案超出可用区域，请缩小或移动后再导出。");
  const qrBlocked = !state.mixedPlate && ["front", "back"].some(fk =>
    state.printability?.[fk]?.checks?.some(c => c.level === "fail" && ["qr_size","qr_contrast"].includes(c.id)));
  const blocked = arranging || state.lastGenFailed || !stats || stats.bed_fit === false ||
    clipped || (!state.mixedPlate && !!badQrFace) || qrBlocked;
  $("#btnDownload3MF").disabled = blocked;
  $("#btnDownloadSTL").disabled = blocked || state.mixedPlate;
  const box = $("#exportWarnings");
  box.replaceChildren();
  if (warnings.length) {
    const txt = document.createElement("span");
    txt.textContent = warnings.join("\n");
    box.append(txt);
    if (badQrFace) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "link-btn";
      btn.style.marginLeft = "8px";
      btn.textContent = "优化并复查二维码";
      btn.onclick = () => {
        $("#btnOptimizeAll").click();
      };
      box.append(btn);
    }
  }
  box.classList.toggle("hidden", !warnings.length);
}

function renderStep4UI() {
  showExportWarnings(state.stats);
  $("#toggleSilkBtn").classList.toggle("active", state.spec.finish_style === "silk");
  $$("#nozzleBtns .pill-btn").forEach((b) => b.classList.toggle("active", Math.abs(parseFloat(b.dataset.nozzle) - state.spec.nozzle_mm) < 0.02));
  $("#printQuantity").value = state.spec.plate_count || 1;
  $$("#expCountBtns .pill-btn").forEach(b => b.classList.toggle("active", !state.mixedPlate && Number(b.dataset.cnt) === state.spec.plate_count));
  const activeCav = state.spec.cavity_mode || "none";
  const isWasherFamily = activeCav === "washer" || activeCav === "custom";
  $$("#cavityModeBtns .pill-btn").forEach((b) => b.classList.toggle("active", b.dataset.cav === (isWasherFamily ? "washer" : activeCav)));
  $("#washerSubRow")?.classList.toggle("hidden", !isWasherFamily);
  if (isWasherFamily) {
    const sel = $("#washerPresetSel");
    if (sel) {
      sel.value = activeCav === "custom" ? "custom" : (Math.abs((state.spec.washer_diameter_mm || 24.4) - 30.4) < 1.0 ? "m10" : "m8");
    }
    $("#customCoreInputs")?.classList.toggle("hidden", activeCav !== "custom");
    if (activeCav === "custom") {
      if ($("#customCoreD") && document.activeElement !== $("#customCoreD")) $("#customCoreD").value = state.spec.custom_diameter_mm ?? 22.0;
      if ($("#customCoreH") && document.activeElement !== $("#customCoreH")) $("#customCoreH").value = state.spec.custom_height_mm ?? 2.0;
    }
  }
  $$("#holeStyleGrid .pill-btn").forEach((b) => b.classList.toggle("active", b.dataset.hole === (state.spec.hole_style || "none")));
  $$("#backPlateBtns .pill-btn").forEach((b) => b.classList.toggle("active", b.dataset.plate === (state.spec.back_plate_type || "textured_pei")));
  $("#selCraftMode").value = state.spec.craft_mode || "flush";
  const qn = state.plateQueue.length;
  renderMixList();
  $("#btnClearPlateQueue").classList.toggle("hidden", !state.mixedPlate || qn === 0);
  $("#btnExportMixedPlate3MF").classList.toggle("hidden", qn === 0 || state.mixedPlate);
}

const RAIL_TITLES = {
  inspire: "灵感与模板",
  shape: "外形与尺寸",
  pattern: "花纹与底纹",
  art: "图案与二维码",
  text: "文字排版",
  color: "搭配颜色",
  print: "打印与导出",
};

const RAIL_PANE_IDS = {
  inspire: "railPaneInspire",
  shape: "railPaneShape",
  pattern: "railPanePattern",
  art: "railPaneArt",
  text: "railPaneText",
  color: "railPaneColor",
  print: "stepPane4",
};

function enterLanding() {
  closeInlineTextEditor();
  if (state.editCamera) toggleArtworkEditing();
  closeInspirationStrip();
  state.landingMode = true;
  document.body.classList.add("landing-mode");
  document.body.classList.remove("print-mode");
  $("#btnBackToEdit")?.classList.add("hidden");
  $("#printModeTitle")?.classList.add("hidden");
  $("#btnTopExport")?.classList.remove("hidden");
  $("#btnContinueLast")?.classList.toggle("hidden", !state.hasDraft);
  setTimeout(() => { state.viewer3d?.render(); draw2D(); }, 20);
}

function enterWorkspace(rail = "inspire") {
  state.landingMode = false;
  document.body.classList.remove("landing-mode");
  openRail(rail, false);
}

function openRail(rail, fromTab = false) {
  if (fromTab && $("#studioRail .rail-btn.active")?.dataset.rail === rail) return;
  closeInlineTextEditor();
  closeInspirationStrip();
  const ws = $("#mainWorkspace");
  if (rail !== "print" && state.step === 4) {
    // Returning from Print Workspace to creative edit
    document.body.classList.remove("print-mode");
    $("#btnBackToEdit")?.classList.add("hidden");
    $("#printModeTitle")?.classList.add("hidden");
    $("#btnTopExport")?.classList.remove("hidden");
    if (state.showBedIn3D) { state.showBedIn3D = false; state.viewer3d?.setGridVisible(false); }
    if (state.mixedPlate || (state.spec?.plate_count || 1) > 1) {
      state.mixedPlate = false;
      scheduleRegenerate(30);
      set3DCam("iso");
    }
  }
  ws.classList.remove("panel-collapsed");
  state.landingMode = false;
  document.body.classList.remove("landing-mode");

  if (rail === "print") {
    if (state.editCamera) toggleArtworkEditing();
    closeInspirationStrip();
    document.body.classList.add("print-mode");
    $("#btnBackToEdit")?.classList.remove("hidden");
    $("#printModeTitle")?.classList.remove("hidden");
    $("#btnTopExport")?.classList.add("hidden");
    state.step = 4;
    if (state.stackPreview && ((state.spec?.plate_count || 1) > 1 || state.mixedPlate)) setStackPreview(false, false);
    if ((state.spec?.plate_count || 1) > 1 || state.mixedPlate) {
      state.showBedIn3D = true;
      scheduleRegenerate(30);
      set3DCam("iso");
    }
  } else {
    state.activeRail = rail;
    state.lastEditRail = rail;
    if (rail !== "color" && state.step === 3) focusPart(null);
    if (rail !== "art" && rail !== "text" && state.editCamera) toggleArtworkEditing();
    state.step = rail === "color" ? 3 : (rail === "art" || rail === "text" || rail === "pattern") ? 2 : 1;
  }

  $("#sidePanelTitle").textContent = RAIL_TITLES[rail] || "编辑";
  const closeLabel = rail === "print" ? "返回编辑" : "收起侧栏";
  $("#btnCloseSidePanel").title = closeLabel;
  $("#btnCloseSidePanel").setAttribute("aria-label", closeLabel);
  $$("#studioRail .rail-btn").forEach((b) => b.classList.toggle("active", b.dataset.rail === rail));
  Object.entries(RAIL_PANE_IDS).forEach(([k, id]) => {
    $(`#${id}`)?.classList.toggle("hidden", k !== rail);
  });

  state.showMarkers = false;
  syncMarkerButton();
  if (rail === "inspire" || rail === "shape") renderStep1UI();
  if (rail === "pattern") renderPatternUI();
  if (rail === "art") {
    if (currentImage()) $('[data-src="upload"]')?.click();
    renderFaceItemsUI();
  }
  if (rail === "text") renderStep2UI();
  if (rail === "color") renderStep3UI();
  if (rail === "print") { renderStep4UI(); updateStatsUI(); }
  renderFilamentBar();
  setTimeout(() => { state.viewer3d?.render(); draw2D(); }, 20);
}

function syncAllUI() {
  renderStep1UI();
  renderPatternUI();
  renderStep2UI();
  renderStep3UI();
  renderStep4UI();
  renderFilamentBar();
  draw2D();
}

function showItemControls(item) {
  if (!item) return;
  if (item.type === "text") {
    openRail("text", false);
    return;
  }
  if (item.type === "pattern") {
    openRail("pattern", false);
    return;
  }
  openRail("art", false);
  const tab = item.type === "image" ? "upload" : item.type;
  document.querySelector('[data-src="' + tab + '"]')?.click();
  $("#btnUpdateText")?.classList.add("hidden");
  if (item.type === "qr") {
    $("#qrTextInput").value = item.meta.text;
    state.qrStyle = item.meta.style || "square";
    $$("#qrStyleBtns button").forEach((b) => b.classList.toggle("active", b.dataset.qstyle === state.qrStyle));
  }
}

function toggleArtworkEditing() {
  closeInlineTextEditor();
  const saved = state.editCamera;
  if (!saved) {
    if (state.stackPreview) setStackPreview(false, false);
    if (state.landingMode) enterWorkspace("art");
    const camera = state.viewer3d.getCamera();
    state.editCamera = { ...camera, face: state.activeFace, preset: $("#viewTools .active")?.id };
    const fgFirst = getFace().items.find((x) => x.visible !== false && x.type !== "pattern");
    getFace().selectedId ??= fgFirst?.id;
    const sel = getSelectedItem();
    if (sel) showItemControls(sel);
    else openRail("art", false);
    set3DCam(state.activeFace, 0);
  } else {
    state.editCamera = null;
    setDragReadout("");
    if (saved.face === state.activeFace) {
      state.viewer3d.animateCameraTo(saved.yaw, saved.pitch, saved.dist, saved.target, 200);
      $$("#viewTools button").forEach((b) => b.classList.toggle("active", b.id === saved.preset));
    } else set3DCam("iso");
  }
  $("#feltStage").classList.toggle("editing", !!state.editCamera);
  $("#editArtwork span").textContent = saved ? "调整图案" : "完成";
  $("#editArtwork path").setAttribute("d", saved ? "M4 16 16 4a2.8 2.8 0 0 1 4 4L8 20l-5 1zM14 6l4 4" : "M4 12l5 5L20 6");
  $("#artHint").textContent = saved ? "单击筹码图案直接选中，双击文字原地修改" : "拖选框移动（Alt 复制），拉四角缩放，双击文字可改字";
  $("#viewHint").textContent = saved ? "拖动旋转模型 · 单击选中 · 双击改字" : "视角已锁定 · 点「完成」或按 Esc 退出";
  $("#canvas3d").setAttribute("aria-label", saved ? "拖动旋转模型，滚轮缩放视野" : "拖动图案，拉四角缩放，点图案选色");
  draw2D();
}

function gotoStep(n) {
  if (n === 4) return openRail("print", false);
  if (n === 3) return openRail("color", false);
  if (n === 2) return openRail("art", false);
  return openRail("inspire", false);
}

function startBlankCanvas() {
  if (state.editCamera) toggleArtworkEditing();
  if (state.stackPreview) setStackPreview(false, false);
  currentProject = null;
  state.activeTemplate = "blank";
  state.spec.rim_style = "smooth";
  state.spec.inner_ring_style = "none";
  state.faces.front = { items: [], selectedId: null, field: { kind: "none" }, keepout: { mode: "auto" } };
  state.faces.back = { items: [], selectedId: null, field: { kind: "none" }, keepout: { mode: "auto" } };
  state.imageSources = {};
  state.plateQueue = [];
  pushHistory();
  enterWorkspace("pattern");
  syncAllUI();
  set3DCam("iso");
  scheduleRegenerate(0);
  toast("已切换空白底板 · 可在「花纹」选单叶/折线/拱门，或拖入图片开始创作", 3200);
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
    const queue = [];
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
      if (state.activeTemplate !== t.id) return;
      queue.push({ ...sp, mix_name: String(ps.value) + (document.documentElement.lang === "en" ? " pts" : " 分"), mix_qty: 1 });
    }
    const txtPaths = await fetchCrispText("100", "narrow", "straight", 18.0, 9.0);
    if (state.activeTemplate !== t.id) return;
    state.plateQueue = queue;
    state.spec = structuredClone(queue[3]);
    const valSlot = highContrastSlot(state.spec.slot_map.base, state.spec.palette);
    state.faces = {
      front: { items: [{ id: uid("txt"), type: "text", label: "100", layersRaw: [{ slot: valSlot, label: "100", paths: txtPaths }], meta: { kind: "text", text: "100", font: "narrow", mode: "straight" }, transform: defaultTf(), visible: true }], selectedId: null, field: { kind: "none" }, keepout: { mode: "auto" } },
      back: { items: [{ id: uid("txt"), type: "text", label: "100", layersRaw: [{ slot: valSlot, label: "100", paths: txtPaths }], meta: { kind: "text", text: "100", font: "narrow", mode: "straight" }, transform: defaultTf(), visible: true }], selectedId: null, field: { kind: "none" }, keepout: { mode: "auto" } },
    };
    pushHistory(); syncAllUI(); gotoStep(4);
    await previewMixedPlate();
    return;
  }

  Object.assign(state.spec, templateStyle(t));
  state.spec.plate_count = 1;

  state.faces.front = { items: [], selectedId: null, field: { kind: "none" }, keepout: { mode: "auto" } };
  state.faces.back = { items: [], selectedId: null, field: { kind: "none" }, keepout: { mode: "auto" } };
  const templateFront = state.faces.front;
  const frontSlot = t.rim === "five_band" ? (state.spec.slot_map.inner_ring ?? 1) : highContrastSlot(state.spec.slot_map.base, state.spec.palette);
  if (t.art && t.denomValue && t.artFrame) {
    const makeFrame = () => ({
      ...editionItem(t, state.spec),
      label: "经典外框",
      layersRaw: structuredClone(t.artFrame),
      meta: { kind: "icon", iconId: t.id, editionFrame: true },
    });
    const dH = [0, 10.2, 9.2, 8.2, 7.2][t.denomValue.length] || 7.6;
    for (const side of ["front", "back"]) {
      const [border, top, bottom] = splitCasinoFrame(makeFrame(), uid);
      state.faces[side].items.push(border, top);
      await addTextItem(side, t.denomValue, "straight", { fontId: "narrow", slot: 1, fieldRole: "denom", wMm: 16.5, hMm: dH, allowWasmLazy: false });
      if (state.faces.front !== templateFront) return;
      state.faces[side].items.push(bottom);
    }
  } else if (t.art) {
    state.faces.front.items.push(editionItem(t,state.spec));
    state.faces.back.items.push(editionItem(t,state.spec));
  } else if (t.icon) {
    const item = makeIconItem(t.icon, frontSlot);
    if (t.group && !t.text) fitImage(item);
    state.faces.front.items.push(item);
  }
  if (t.text) {
    const caption = await addTextItem("front", t.text, "straight", { fontId: "harmony", wMm: 22.0, allowWasmLazy: false });
    if (state.faces.front !== templateFront) return;
    if (caption) caption.meta.templateCaption = true;
  }
  if (!t.artFrame && state.faces.front.items.length > 1) autoArrangeFace("front");
  if (t.backQr) addQrItem("back", "https://elegoo.com", "square");
  else if (t.backText) await addTextItem("back", t.backText, "straight", { fontId: "harmony", wMm: 22.0, allowWasmLazy: false });
  else if (t.backIcon) {
    const back = makeIconItem(t.backIcon, highContrastSlot(state.spec.slot_map.base, state.spec.palette));
    if (t.group) fitImage(back);
    state.faces.back.items.push(back);
  }
  else if (t.icon) state.faces.back.items.push(makeIconItem(t.icon, highContrastSlot(state.spec.slot_map.base, state.spec.palette)));
  if (state.faces.front !== templateFront) return;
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
  $("#btnCompareOrig")?.classList.toggle("hidden", !source || Boolean(source.error));
  $("#vecNote").textContent = source?.error || "";
  if (source) {
    if (src.src !== source.url) src.src = source.url;
    if (!source._imgEl && source.url) {
      const im = new Image();
      im.src = source.url;
      source._imgEl = im;
    }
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
  const hasQr = !existing && face.items.some((x) => x.visible !== false && x.type === "qr");
  const prev = existing || (["image", "icon", "qr"].includes(selected?.type) ? selected : face.items.find((x) => x.type === "image" || x.type === "icon" || x.type === "qr"));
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
    if (hasQr) {
      face.items = [item];
      toast("已替换为图片（如需保留二维码，请放到另一面以免遮挡，Ctrl+Z 可撤销）", 3200);
    } else if (prev) {
      face.items[face.items.indexOf(prev)] = item;
    } else {
      face.items.push(item);
    }
    if (face.items.length === 1) fitImage(item);
    else if (face.items.length === 2 && face.items.some((x) => x.type === "text")) autoArrangeFace(state.activeFace);
    else if (prev && !hasQr) item.transform = { ...prev.transform };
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
  $("#sidePanel").classList.toggle("mixed-view", state.mixedPlate);
  $("#printScope").classList.toggle("hidden", !total);
  $("#showSingle").classList.toggle("active", !state.mixedPlate);
  $("#btnPreviewMixedPlate").classList.toggle("active", state.mixedPlate);
  $("#plateQueueCount").textContent = "混排 · "+total+" 枚";
  $("#mixHeading").textContent = state.mixedPlate ? "各款总数" : "多款打印";
  $("#mixList").classList.toggle("hidden", !state.mixedPlate || !total);
  $("#btnClearPlateQueue").classList.toggle("hidden", !state.mixedPlate || !total);
  const active = state.mixedPlate ? new Map(mixRuns[batchIndex]?.items) : null;
  $$("#mixList span").forEach((el,i)=>{
    const sp = state.plateQueue[i];
    if (!sp) return;
    const desc = sp.mix_name || outlines[sp.outline || "circle"]+" "+sp.diameter_mm+"mm";
    el.textContent = desc+(active ? (active.has(i) ? " · 本盘 "+active.get(i)+" 枚" : " · 其他盘") : "");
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
function mixedChips(queue = state.plateQueue) {
  const { nozzle_mm, layer_height_mm, back_plate_type } = state.spec;
  return queue.map(sp => ({ ...sp, nozzle_mm, layer_height_mm, back_plate_type, printer_profile: "elegoo_cc" }));
}
async function previewMixedPlate(switching = false, proposed = null) {
  const queue = proposed || state.plateQueue;
  if (!queue.length) return toast("请先点「+ 加入这枚」");
  if (state.stackPreview) setStackPreview(false, false);
  startLayout();
  clearTimeout(state.regenTimer);
  const seq = ++state.genSeq;
  $("#pipSpinner").classList.remove("hidden");
  try {
    const buf = await apiPostBinary("generate-plate", { chips: switching ? selectedChips() : mixedChips(queue), printer_profile: state.spec.printer_profile });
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
    if (proposed) {
      state.plateQueue = proposed;
      pushHistory();
    }
    state.lastGenFailed = false;
    state.showBedIn3D = true;
    state.mixedPlate = true;
    state.stats = meta.stats;
    if (proposed) renderStep4UI();
    state.last3dMeshes = meshes;
    state.printability = null;
    showLayout(meta.stats, switching);
    updateStatsUI();
    uploadMeshesTo3D(meshes, meta.stats?.chip_centers || null);
    const n = meta.stats.plate_count;
    set3DCam("iso");
    toast(`当前盘共 ${n} 枚`);
    return true;
  } catch (err) {
    if (seq !== state.genSeq) return false;
    const message = friendlyError(err, "整盘预览失败");
    if (proposed) {
      if (state.mixedPlate) await previewMixedPlate();
      else scheduleRegenerate(0);
      throw new Error(message);
    }
    arranging = false;
    state.lastGenFailed = true;
    state.viewer3d?.setMeshesVisible(false);
    $("#platePlan").classList.remove("hidden");
    $("#platePlan").textContent = message;
    toast(message, 4200);
    return false;
  }
  finally { if (seq === state.genSeq) $("#pipSpinner").classList.add("hidden"); }
}

function captureThumbnailPngB64(side = "front") {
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
    drawChipOnCanvas(chip, side, 512);
    ctx.save();
    ctx.shadowColor = "rgba(0,0,0,0.20)";
    ctx.shadowBlur = 24;
    ctx.shadowOffsetY = 10;
    ctx.drawImage(chip, 0, 0);
    ctx.restore();
    return off.toDataURL("image/png");
  } catch { return null; }
}

async function exportShowcasePng() {
  const uniqueCols = printColors(state.stats);
  const rimTxt = state.spec.rim_mode === "full" ? "燕尾贯穿芯" : "整圈实心芯";
  let shareUrl = "https://ricoxyzo-blip.github.io/bridge-strand-studio/chip/";
  try {
    const built = await buildShareUrl();
    if (built?.ok && built.url.length <= 540) shareUrl = built.url;
  } catch {}
  const url = renderShowcaseCardPng({
    drawFaceFn: (cvs, fk, sz) => drawChipOnCanvas(cvs, fk, sz),
    title: state.faces.front.items.find((x) => x.type === "text" && !x.meta?.editionArc)?.label || "自定义多色筹码",
    subtitle: `${chipFootprint(state.spec, state.stats)} × ${(state.stats?.body_thickness_mm ?? state.spec.thickness_mm).toFixed(1)} mm · ${rimTxt} · ELEGOO CC2`,
    colors: uniqueCols,
    colorNames: uniqueCols.map(swatchName),
    shareUrl,
  });
  const a = document.createElement("a");
  a.href = url; a.download = `chip_postcard_${state.spec.diameter_mm}mm.png`; a.click();
  toast(shareUrl.includes("#r=") ? "已下载双面明信片（角落二维码扫码可直开同款）" : "已下载 1080×1080 双面明信片展示图");
}

function plateFilename(name) {
  if (!state.mixedPlate && state.spec.outline && state.spec.outline !== "circle" && state.stats?.single_size_mm) {
    name = name.replace(/^chip_[\d.]+mm_/, "chip_" + state.stats.single_size_mm.join("x") + "mm_");
  }
  if (batchRepeats[batchIndex]>1) return "repeat_"+batchRepeats[batchIndex]+"_"+name;
  return batchSizes.length>1 ? "plate_"+(batchIndex+1)+"_of_"+batchSizes.length+"_"+name : name;
}
let recentPrint = null;
function rememberPrint(record) {
  recentPrint = record;
  database().then(db => {
    const tx = db.transaction("recipes", "readwrite");
    tx.onabort = () => toast("对照图仅在本次打开期间可用");
    tx.objectStore("recipes").put(record, "last-print");
  }).catch(() => toast("对照图仅在本次打开期间可用"));
}

function bindPrintCompare() {
  const dlg = $("#printCompare"), input = $("#compareInput"), photo = $("#comparePhoto");
  let side, url;
  function showSide(next) {
    side = next;
    $("#compareRef").src = recentPrint[side];
    $("#compareFlip").textContent = side === "front" ? "查看背面" : "查看正面";
  }
  $("#compareDone").onclick = $("#compareRecent").onclick = () => {
    if (!recentPrint) return;
    $("#compareSource").textContent = recentPrint.name + " · " + recentPrint.date;
    showSide("front");
    dlg.showModal();
  };
  $("#compareFlip").onclick = () => showSide(side === "front" ? "back" : "front");
  $("#compareChoose").onclick = () => input.click();
  function clear() {
    if (url) URL.revokeObjectURL(url);
    url = null;
    input.value = "";
    photo.removeAttribute("src");
  }
  input.onchange = () => {
    const file = input.files[0];
    if (!file) return;
    clear();
    url = URL.createObjectURL(file);
    photo.src = url;
  };
  photo.onerror = () => { clear(); photo.alt = "无法读取，请换一张照片"; };
  dlg.onclose = clear;
}

async function download3MF() {
  if (arranging) return;
  if (state.mixedPlate) return $("#btnExportMixedPlate3MF").click();
  toast("正在打包打印文件...");
  try {
    const st = state.stats;
    const thumbB64 = captureThumbnailPngB64();
    const back = captureThumbnailPngB64("back");
    const payload = {
      ...buildPayloadSpec(), plate_count: state.stats.plate_count,
      thumbnail_png_b64: thumbB64,
      recipe_json: { ...designRecipe(), spec: { ...state.spec, plate_count: state.stats.plate_count }, plateQueue: [] },
    };
    const seq = state.genSeq;
    const { blob, filename: fname } = await apiDownload("export/3mf", payload, "chip.3mf");
    if (seq !== state.genSeq) return toast("设计已变化，请重新导出当前版本");
    const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = plateFilename(fname); a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1500);
    // Open Artisanal Print Spec Card Dialog
    const thumbImg = $("#doneThumbImg");
    if (thumbImg && thumbB64) thumbImg.src = thumbB64;
    const est = st.print_estimate || {};
    const thick = (st.body_thickness_mm ?? payload.thickness_mm ?? 3.0).toFixed(1);
    const rimTxt = payload.rim_mode === "full" ? "燕尾贯穿芯" : "整圈实心芯";
    const minTxt = est.estimated_minutes != null ? `约 ${Math.max(1, Math.round(est.estimated_minutes))} 分钟` : "--";
    const wtTxt = est.single_chip_g != null ? `约 ${est.single_chip_g} g/枚` : "";
    $("#doneSpecMeta").innerHTML = `<strong>${chipFootprint(payload, st)} × ${thick} mm · ${rimTxt}</strong><div>${minTxt}${wtTxt ? ` · ${wtTxt}` : ""}</div>`;
    $("#doneFileName").textContent = a.download;
    $("#compareDone").hidden = !thumbB64 || !back;
    if (thumbB64 && back) rememberPrint({ name: a.download, date: new Date().toLocaleString(), front: thumbB64, back });
    $("#doneWarning").textContent = $("#exportWarnings").textContent;
    const orderedColors = printColors(st);
    $("#doneColorsRow").innerHTML = orderedColors.map((c, idx) => `<span class="vec-swatch-chip"><i style="background:${c}"></i><span>${idx + 1}. ${swatchName(c)}</span></span>`).join("");
    const pauseCard = $("#donePauseCard");
    if (pauseCard) {
      const cm = st.cavity_mode || "none";
      const cavNames = { nfc: "NFC 贴纸", coin: "1 元硬币", magnet: "磁铁", washer: "钢垫片", custom: "自定义金属芯" };
      if (cm !== "none" && st.nfc_pause_z_mm) {
        const nm = cavNames[cm] || cm;
        const tip = cm === "nfc"
          ? "小贴士：封顶打印后可用手机贴近写入个人主页、Wi-Fi 或桌游规则卡；切片时请确认暂停标记生效。"
          : "小贴士：放入前可在槽底点 1 滴胶水，封顶后摇晃无异响；切片时请确认暂停标记生效。";
        pauseCard.classList.remove("hidden");
        pauseCard.innerHTML = `<div class="cavity-alert-head"><span>第 ${st.nfc_pause_layer} 层（Z=${st.nfc_pause_z_mm}mm）暂停放入${nm}</span></div><div>${tip}</div>`;
      } else {
        pauseCard.classList.add("hidden");
        pauseCard.textContent = "";
      }
    }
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
  bindPrintCompare();
  bindLibrary();
  bindTray();
  bindBatchDialog();
  bindPatternStudio();
  bindMotifStudioDialog();
  bindInspirationStrip();
  for (const button of $$("dialog .modal-close")) button.onclick = () => button.closest("dialog").close();
  for (const dlg of $$("dialog.studio-dialog")) {
    dlg.addEventListener("click", (e) => { if (e.target === dlg) dlg.close(); });
  }
  $$("#studioRail .rail-btn").forEach((b) => b.onclick = () => openRail(b.dataset.rail, true));
  $("#btnCloseSidePanel").onclick = () => {
    if (state.step === 4) return openRail(state.lastEditRail || "inspire");
    if (state.editCamera) toggleArtworkEditing();
    $("#mainWorkspace").classList.add("panel-collapsed");
    $$("#studioRail .rail-btn").forEach((b) => b.classList.remove("active"));
    setTimeout(() => { state.viewer3d?.render(); draw2D(); }, 20);
  };
  $("#btnTopExport").addEventListener("click", () => openRail("print", false));
  $("#btnBackToEdit").onclick = () => openRail(state.lastEditRail || "inspire", false);
  if ($("#saveBaseplate")) $("#saveBaseplate").onclick = () => saveCurrentBaseplate();
  if ($("#btnBatchSaveBaseplate")) $("#btnBatchSaveBaseplate").onclick = () => saveCurrentBaseplate();
  $("#btnPrintOpenTray").onclick = () => $("#openTray").click();
  $("#btnStartBlank").onclick = startBlankCanvas;
  $("#btnLandingBlank").onclick = startBlankCanvas;
  $("#btnLandingEnter").onclick = () => enterWorkspace("inspire");
  $("#btnLandingProjects").onclick = () => { enterWorkspace("inspire"); $("#openProjects").click(); };
  $("#btnLandingUpload").onclick = () => { enterWorkspace("art"); $("#imgFileInput").click(); };
  $("#btnLandingInspire").onclick = () => { enterWorkspace("inspire"); openInspirationStrip("fresh"); };
  $("#btnContinueLast").onclick = () => { enterWorkspace("inspire"); toast("已恢复上次的作品"); };
  $("#btnOpenInspireStrip").onclick = () => openInspirationStrip("around");

  $("#btnUndo").onclick = doUndo;
  $("#btnRedo").onclick = doRedo;

  // Compact topbar More dropdown menu
  const projMenuBtn = $("#btnProjectMenu"), projMenuPop = $("#projectMenuPop");
  const closeProjMenu = () => { projMenuPop?.classList.add("hidden"); projMenuBtn?.setAttribute("aria-expanded", "false"); };
  projMenuBtn.onclick = (e) => {
    e.stopPropagation();
    const open = projMenuPop.classList.toggle("hidden");
    projMenuBtn.setAttribute("aria-expanded", String(!open));
  };
  projMenuPop.addEventListener("click", () => closeProjMenu());

  // Compact Stage View dropdown menu (houses Iso/Front/Back/Stack/CoinRef/Bed/Silk/Clip)
  const viewMenuBtn = $("#btnViewMenu"), viewMenuPop = $("#viewMenuPop");
  const closeViewMenu = () => { viewMenuPop?.classList.add("hidden"); viewMenuBtn?.setAttribute("aria-expanded", "false"); };
  viewMenuBtn.onclick = (e) => {
    e.stopPropagation();
    const open = viewMenuPop.classList.toggle("hidden");
    viewMenuBtn.setAttribute("aria-expanded", String(!open));
  };

  document.addEventListener("click", (e) => {
    if (!e.target.closest("#projectMenuWrap")) closeProjMenu();
    if (!e.target.closest("#viewMenuWrap")) closeViewMenu();
  });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") { closeProjMenu(); closeViewMenu(); closeInspirationStrip(); } });

  $("#btnHelp").onclick = () => $("#helpModal").showModal();
  $("#btnCloseHelp").onclick = $("#btnHelpOk").onclick = () => $("#helpModal").close();
  $("#btnCloseDone").onclick = $("#btnDoneOk").onclick = () => $("#doneModal").close();
  $("#btnDoneShowcase").onclick = exportShowcasePng;
  $("#btnResetAll").onclick = async () => {
    if (state.editCamera) toggleArtworkEditing();
    if (state.stackPreview) setStackPreview(false, false);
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
    $("#printDetails").open = true;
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

  $("#editArtwork").onclick = () => toggleArtworkEditing();
  // Flip chip with tactile coin-flip arc in 3D view (instant in 2D edit mode)
  $("#btnFlipFace").onclick = () => {
    const targetBack = state.activeFace === "front";
    if (state.editCamera) return set3DCam(targetBack ? "back" : "front", 0);
    if (state.stackPreview) setStackPreview(false, false);
    const btn = $("#btnFlipFace");
    btn.classList.add("flipping");
    setTimeout(() => btn.classList.remove("flipping"), 440);
    state.activeFace = targetBack ? "back" : "front";
    renderStep2UI(); draw2D();
    const count = state.step !== 4 ? 1 : state.mixedPlate ? state.plateQueue.length : state.spec.plate_count || 1;
    const dist = state.step === 4 && (state.showBedIn3D || count > 1) ? 430 : frameWidth(state.spec) * 1.9;
    const thick = state.stats?.body_thickness_mm ?? state.spec.thickness_mm ?? 3.0;
    state.viewer3d?.animateCoinFlip(targetBack, dist, [0, 0, thick / 2], 440);
    ["#camIsoBtn", "#camFrontBtn", "#camBackBtn", "#stackViewBtn"].forEach((s) => $(s)?.classList.remove("active"));
    $("#camIsoBtn")?.classList.add("active");
  };

  // Inline double-click text editor actions
  $("#inlineTextOk").onclick = () => commitInlineTextEditor();
  $("#inlineTextInput").onkeydown = (e) => {
    if (e.key === "Enter") { e.preventDefault(); commitInlineTextEditor(); }
    else if (e.key === "Escape") { e.preventDefault(); closeInlineTextEditor(); }
  };
  $("#inlineTextInput").onblur = (e) => {
    if (e.relatedTarget === $("#inlineTextOk")) return;
    closeInlineTextEditor();
  };

  // Hold-to-compare original uploaded image directly on the chip face
  const stopCompareOrig = () => {
    if (!state.compareOrigActive) return;
    state.compareOrigActive = false;
    $("#btnCompareOrig")?.classList.remove("holding");
    $("#compareOrigBadge")?.classList.add("hidden");
    draw2D();
  };
  const compareBtn = $("#btnCompareOrig");
  if (compareBtn) {
    compareBtn.addEventListener("pointerdown", (e) => {
      e.preventDefault();
      if (!state.imageSources[state.activeFace]?.url) return;
      state.compareOrigActive = true;
      compareBtn.classList.add("holding");
      $("#compareOrigBadge")?.classList.remove("hidden");
      draw2D();
    });
    compareBtn.addEventListener("pointerup", stopCompareOrig);
    compareBtn.addEventListener("pointerleave", stopCompareOrig);
    compareBtn.addEventListener("pointercancel", stopCompareOrig);
    window.addEventListener("blur", stopCompareOrig);
  }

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
  $("#stackViewBtn").onclick = () => setStackPreview(!state.stackPreview);
  $("#toggleBedBtn").onclick = () => {
    if (state.stackPreview) setStackPreview(false, false);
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
    if (v < +$("#rngClipZ").max && state.stackPreview) setStackPreview(false, false);
    state.viewer3d?.setClipZ(v >= +$("#rngClipZ").max ? 999 : v);
  };

  // Artwork sub-tabs (Icons / Upload / QR — Text now has its own dedicated Rail!)
  $$(".sub-tab[data-src]").forEach((b) => {
    b.onclick = () => {
      state.activeSrcTab = b.dataset.src;
      if (b.dataset.src === "upload") renderImageControls();
      $$(".sub-tab[data-src]").forEach((x) => x.classList.toggle("active", x === b));
      ["icon", "upload", "qr"].forEach((k) => $(`#srcPanel${k[0].toUpperCase() + k.slice(1)}`)?.classList.toggle("hidden", k !== b.dataset.src));
    };
  });
  $("#btnToggleIconStack").onclick = () => {
    state.iconStackMode = !state.iconStackMode;
    $("#btnToggleIconStack").classList.toggle("active", state.iconStackMode);
    $("#btnToggleIconStack").textContent = state.iconStackMode ? "叠放已开" : "+ 叠放";
  };
  $("#btnCopyToOtherFace").onclick = () => {
    const other = state.activeFace === "front" ? "back" : "front";
    const cur = ensureFaceExtras(getFace());
    state.imageSources[other] = state.imageSources[state.activeFace] && { ...state.imageSources[state.activeFace] };
    state.faces[other] = {
      items: structuredClone(cur.items.map((x) => ({ ...x, id: uid(x.type) }))),
      selectedId: null,
      field: structuredClone(cur.field || { kind: "none" }),
      keepout: structuredClone(cur.keepout || { mode: "auto" }),
    };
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

  // Text, 3-Zone Medallion Skeletons & QR
  $$("[data-medallion]").forEach((b) => {
    b.onclick = async () => {
      const kind = b.dataset.medallion;
      const face = getFace(state.activeFace);
      const pal = state.spec.palette;
      const hiSlot = highContrastSlot(state.spec.slot_map.base ?? 0, pal);
      const mainText = ($("#txtGraphicInput").value || "").trim() || "MAKER CLUB";
      const nonText = face.items.filter((x) => x.type !== "text" && x.type !== "qr");
      let centerItem = nonText[0] || null;
      if (!centerItem && kind !== "badge") {
        centerItem = makeIconItem("compass", hiSlot);
      }
      if (kind === "tri") {
        face.items = centerItem ? [{ ...centerItem, transform: { x: 0, y: 0, scale: 0.66, rotateDeg: 0 } }] : [];
        await addTextItem(state.activeFace, mainText, "top_arc", { fontId: state.textFontId, slot: hiSlot });
        await addTextItem(state.activeFace, "EST. 2026", "bot_arc", { fontId: state.textFontId, slot: hiSlot });
        toast("已套用三段纪念币构图（双击文字可原地改字）");
      } else if (kind === "ring") {
        face.items = centerItem ? [{ ...centerItem, transform: { x: 0, y: 0, scale: 0.64, rotateDeg: 0 } }] : [];
        await addTextItem(state.activeFace, mainText, "ring", { fontId: state.textFontId, slot: hiSlot });
        toast("已套用整圈环绕构图");
      } else {
        face.items = centerItem ? [{ ...centerItem, transform: { x: 0, y: 0, scale: 1.05, rotateDeg: 0 } }] : [];
        if (!centerItem) await addTextItem(state.activeFace, mainText, "straight", { fontId: state.textFontId, slot: hiSlot });
        toast("已切为居中单徽章构图");
      }
      pushHistory(); renderFaceItemsUI(); draw2D(); scheduleRegenerate(40);
    };
  });
  $$("#txtModeBtns .pill-btn").forEach((b) => b.onclick = () => { state.txtMode = b.dataset.tm; $$("#txtModeBtns .pill-btn").forEach((x) => x.classList.toggle("active", x === b)); });
  $$("#txtFieldRoleBtns [data-frole]").forEach((b) => {
    b.onclick = () => {
      state.txtFieldRole = b.dataset.frole || "";
      $$("#txtFieldRoleBtns [data-frole]").forEach((x) => x.classList.toggle("active", x === b));
      const sel = getSelectedItem();
      if (sel?.type === "text") {
        sel.meta = { ...(sel.meta || {}), fieldRole: state.txtFieldRole };
        pushHistory(); renderFaceItemsUI();
        toast(`已将「${sel.meta.text || sel.label}」标记为：${FIELD_ROLE_LABELS[state.txtFieldRole] || "固定"}`);
      }
    };
  });
  $("#btnApplyText").onclick = async () => {
    const face = getFace(state.activeFace);
    const text = $("#txtGraphicInput").value.trim();
    if (!text) return toast("请先输入文字");
    const hadQr = face.items.some((x) => x.visible !== false && x.type === "qr");
    const hadItems = !hadQr && face.items.some((x) => x.visible !== false && x.type !== "pattern");
    if (hadQr && !confirm(uiText("添加文字将替换本面的二维码，继续吗？"))) return;
    const added = await addTextItem(state.activeFace, text, state.txtMode);
    if (!added) return toast("没有生成可用文字，原图案已保留");
    if (hadQr) {
      face.items = face.items.filter((x) => x.type !== "qr" || x.visible === false);
      toast("已替换为文字（二维码建议放到另一面以免遮挡，Ctrl+Z 可撤销）", 3200);
    }
    if (added && hadItems && !state.iconStackMode && state.txtMode === "straight") {
      autoArrangeFace(state.activeFace);
    }
    pushHistory(); renderFaceItemsUI(); draw2D(); scheduleRegenerate(40);
  };
  $("#btnUpdateText").onclick = async () => {
    if (!$("#txtGraphicInput").value.trim()) return toast("请先输入文字");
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
    if (getFace().items.some(x => x.visible !== false && x.type !== "qr") &&
        !confirm(uiText("为保证扫码，二维码将替换本面的可见图案和文字。继续吗？"))) return;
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
    if (n > 1 && state.stackPreview) setStackPreview(false, false);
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
    const c = b.dataset.cav;
    if (c === "washer") {
      const sel = $("#washerPresetSel")?.value || "m8";
      state.spec.cavity_mode = sel === "custom" ? "custom" : "washer";
      if (sel === "m8") { state.spec.washer_diameter_mm = 24.4; state.spec.washer_height_mm = 2.0; }
      else if (sel === "m10") { state.spec.washer_diameter_mm = 30.4; state.spec.washer_height_mm = 2.5; }
    } else {
      state.spec.cavity_mode = c;
    }
    state.spec.nfc_slot = state.spec.cavity_mode === "nfc";
    pushHistory(); renderStep4UI(); scheduleRegenerate(50);
  });
  $("#washerPresetSel").onchange = (e) => {
    const v = e.target.value;
    if (v === "m8") { state.spec.cavity_mode = "washer"; state.spec.washer_diameter_mm = 24.4; state.spec.washer_height_mm = 2.0; }
    else if (v === "m10") { state.spec.cavity_mode = "washer"; state.spec.washer_diameter_mm = 30.4; state.spec.washer_height_mm = 2.5; }
    else { state.spec.cavity_mode = "custom"; state.spec.custom_diameter_mm = parseFloat($("#customCoreD").value) || 22.0; state.spec.custom_height_mm = parseFloat($("#customCoreH").value) || 2.0; }
    pushHistory(); renderStep4UI(); scheduleRegenerate(50);
  };
  $("#customCoreD").onchange = $("#customCoreH").onchange = () => {
    state.spec.cavity_mode = "custom";
    state.spec.custom_diameter_mm = Math.max(8, Math.min(state.spec.diameter_mm - 5, parseFloat($("#customCoreD").value) || 22.0));
    state.spec.custom_height_mm = Math.max(0.6, Math.min(5.0, parseFloat($("#customCoreH").value) || 2.0));
    pushHistory(); renderStep4UI(); scheduleRegenerate(60);
  };
  $$("#holeStyleGrid .pill-btn").forEach((b) => b.onclick = () => { state.spec.hole_style = b.dataset.hole; pushHistory(); renderStep4UI(); renderPatternUI(); draw2D(); scheduleRegenerate(50); });
  $$("#backPlateBtns .pill-btn").forEach((b) => b.onclick = () => { state.spec.back_plate_type = b.dataset.plate; state.viewer3d?.setBackPlateType(state.spec.back_plate_type); pushHistory(); renderStep4UI(); scheduleRegenerate(50); });
  $("#selCraftMode").onchange = (e) => { state.spec.craft_mode = e.target.value; pushHistory(); scheduleRegenerate(50); };

  $("#btnAddToPlate").onclick = async () => {
    if (arranging) return toast("请等排盘检查完成");
    if (!state.mixedPlate && $("#btnDownload3MF").disabled) return toast("请先处理打印页标出的问题");
    const name = currentProject?.name || uiText(CATALOG.find(t=>t.id===state.activeTemplate)?.name || getFace("front").items[0]?.label || "自定义");
    const next = { ...structuredClone(buildPayloadSpec()), plate_count: 1,
      sku_id: uid("sku"), tray_label: name.slice(0, 12),
      mix_qty: state.spec.plate_count || 1, mix_name: name };
    try {
      if (await previewMixedPlate(false, [...state.plateQueue, next])) $("#mixList").scrollTop = $("#mixList").scrollHeight;
    } catch (err) { toast(err.message, 4200); }
  };
  $("#chkMixIncludeTrays").onchange = () => refreshMixReconcileNote(state.stats);
  $("#downloadMixZip").onclick = async () => {
    const btn = $("#downloadMixZip");
    btn.disabled = true;
    btn.textContent = "正在打包各盘与配件…";
    try {
      const includeTrays = Boolean($("#chkMixIncludeTrays")?.checked);
      const {blob,filename} = await apiDownload("export/plate-3mf", {
        all_plates:true, chips:mixedChips(),
        max_colors_per_plate: 4,
        include_trays: includeTrays,
        tray: { capacity: state.tray.capacity || 20, fit: state.tray.fit || "standard", color: state.tray.color || "#326C65" },
        thumbnail_png_b64: captureThumbnailPngB64(),
        recipe_json: {...designRecipe(true),plateQueue:[]}
      },"chip_plates.zip");
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob); a.download = filename; a.click();
      setTimeout(()=>URL.revokeObjectURL(a.href),1500);
      toast(includeTrays ? "已下载整套打印盘、对账清单与配套收纳盒 ZIP！" : "已下载整套打印盘与对账清单 ZIP！", 3200);
    } catch (err) { toast(friendlyError(err, "打包失败，请重试"), 3200); }
    finally { btn.disabled = arranging; btn.textContent = "下载全部盘和清单 · ZIP"; }
  };
  $("#btnClearPlateQueue").onclick = () => { state.plateQueue = []; state.mixedPlate = false; state.showBedIn3D = state.spec.plate_count > 1; set3DCam("iso"); pushHistory(); scheduleRegenerate(0); renderStep4UI(); toast("已清空混排"); };
  $("#showSingle").onclick = () => { if (state.mixedPlate) setQuantity(state.spec.plate_count || 1, 0); };
  $("#btnPreviewMixedPlate").onclick = () => { if (!state.mixedPlate) previewMixedPlate(); };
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
      let fixedAny = false;
      // 1) Auto-fix any QR scannability / contrast / boundary issues
      for (const fk of ["front", "back"]) {
        const sc = verifyQrFaceScannable(fk);
        const qrFail = (state.printability?.[fk]?.checks || []).some((c) => c.level !== "pass" && (c.id === "qr_contrast" || c.id === "qr_size" || c.id === "margin"));
        if ((sc && !sc.ok) || qrFail) {
          if (fixQrFaceAuto(fk)) fixedAny = true;
        }
      }
      // 2) Auto-fix fine strokes / tiny islands on icons & uploaded images
      const edits = [];
      for (const fk of ["front", "back"].filter(canPolish)) {
        for (const it of getFace(fk).items) {
          if (it.visible === false || it.meta?.editionFrame || (it.type !== "image" && it.type !== "icon")) continue;
          const scale = it.transform?.scale || 1;
          const scaled = it.layersRaw.map(lr => ({ slot: lr.slot, paths: transformPaths(lr.paths, { scale }) }));
          const d = await apiPostJson("autofix", { face: fk, fix_type: "smart_item", layers: scaled, spec: buildPayloadSpec() });
          if (d.layers.length !== it.layersRaw.length) continue;
          const layers = d.layers.map((lr, i) => ({ ...it.layersRaw[i], paths: transformPaths(lr.paths, { scale: 1 / scale }) }));
          edits.push([it, layers]);
        }
      }
      for (const [it, layers] of edits) { it.layersRaw = layers; fixedAny = true; }
      if (!fixedAny) return toast("没有可自动调整的项目，请按检查结果手动调整。");
      pushHistory(); renderFaceItemsUI(); draw2D();
      clearTimeout(state.regenTimer);
      const report = await regenerateModel();
      if (!report) return;
      const remaining = ["front", "back"].some(fk => verifyQrFaceScannable(fk)?.ok === false);
      toast(report.status === "pass" && !remaining ? "复查通过（Ctrl+Z 可撤销）" :
        "复查仍有问题，请查看下方详情（Ctrl+Z 可撤销）");
    } catch (err) { toast(friendlyError(err, "自动修复失败，已保留原图"), 3200); }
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
    const step = e.shiftKey ? 2.0 : 0.5;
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
    const f = ensureFaceExtras(getFace(side));
    const items = f.items.filter(it => it.visible !== false).map((it, i) => ({
      id: side + "_" + i, type: it.type, visible: true, transform: it.transform, warp: it.warp,
      label: it.type === "image" ? "自定义图案" : it.label,
      meta: it.type === "image" ? { kind: "image" } : it.meta,
      layersRaw: (it.layersRaw || []).map(({ slot, paths }) => ({ slot, paths })),
    }));
    faces[side] = { items, selectedId: null, field: structuredClone(f.field || { kind: "none" }), keepout: structuredClone(f.keepout || { mode: "auto" }) };
  }
  return { app: "chip_studio", spec, faces };
}

/* ---- Zero-Login Compact URL Share Link (#r=...) ---- */
function bytesToB64Url(bytes) {
  let bin = "";
  for (let i = 0; i < bytes.length; i++) bin += String.fromCharCode(bytes[i]);
  return btoa(bin).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}
function b64UrlToBytes(str) {
  const b64 = str.replace(/-/g, "+").replace(/_/g, "/") + "===".slice((str.length + 3) % 4);
  const bin = atob(b64);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}
async function compressUtf8(text) {
  const raw = new TextEncoder().encode(text);
  if (typeof CompressionStream === "function") {
    const cs = new CompressionStream("deflate-raw");
    const w = cs.writable.getWriter();
    w.write(raw); w.close();
    const buf = await new Response(cs.readable).arrayBuffer();
    return "z" + bytesToB64Url(new Uint8Array(buf));
  }
  return "p" + bytesToB64Url(raw);
}
async function decompressUtf8(token) {
  const kind = token[0];
  const bytes = b64UrlToBytes(token.slice(1));
  if (kind === "z" && typeof DecompressionStream === "function") {
    const ds = new DecompressionStream("deflate-raw");
    const w = ds.writable.getWriter();
    w.write(bytes); w.close();
    const buf = await new Response(ds.readable).arrayBuffer();
    return new TextDecoder().decode(buf);
  }
  return new TextDecoder().decode(bytes);
}

function packSharePayload() {
  const sp = state.spec;
  let hasUploadImg = false;
  const packFace = (fk) => (state.faces[fk]?.items || [])
    .filter((it) => it.visible !== false)
    .map((it) => {
      const tf = it.transform || defaultTf();
      const tArr = [+((tf.x || 0).toFixed(2)), +((tf.y || 0).toFixed(2)), +((tf.scale || 1).toFixed(2)), Math.round(tf.rotateDeg || 0)];
      const slot = it.layersRaw?.[0]?.slot ?? 1;
      if (it.type === "icon" && it.meta?.iconId && !it.meta.iconId.startsWith("art_")) {
        return { t: "i", id: it.meta.iconId, s: slot, tf: tArr, w: it.warp && it.warp !== "straight" ? it.warp : undefined };
      }
      if (it.type === "text") {
        return { t: "x", v: it.meta?.text || it.label, f: it.meta?.font || "harmony", m: it.meta?.mode || "straight", s: slot, tf: tArr };
      }
      if (it.type === "qr") {
        return { t: "q", v: it.meta?.text || "", st: it.meta?.style || "square", s: slot, tf: tArr };
      }
      hasUploadImg = true;
      return null;
    })
    .filter(Boolean);
  return {
    hasUploadImg,
    payload: {
      v: 1,
      s: {
        o: sp.outline || "circle",
        d: sp.diameter_mm,
        th: sp.thickness_mm,
        id: sp.inlay_depth_mm,
        rw: sp.rim_width_mm,
        rs: sp.rim_style,
        rm: sp.rim_mode,
        rc: sp.rim_count,
        ir: sp.inner_ring_style,
        hs: sp.hole_style,
        ep: sp.edge_profile,
        gr: sp.inner_groove_mm || 0,
        cm: sp.craft_mode || "flush",
        cav: sp.cavity_mode || "none",
        fn: sp.finish_style || "matte",
        p: sp.palette,
        sm: sp.slot_map,
      },
      f: packFace("front"),
      b: packFace("back"),
    },
  };
}

async function buildShareUrl() {
  const { hasUploadImg, payload } = packSharePayload();
  if (hasUploadImg) return { ok: false, reason: "uploaded_image" };
  const token = await compressUtf8(JSON.stringify(payload));
  const base = location.origin === "null" ? "https://ricoxyzo-blip.github.io/bridge-strand-studio/chip/" : `${location.origin}${location.pathname}`;
  const url = `${base}#r=${token}`;
  if (url.length > 3600) return { ok: false, reason: "too_long" };
  return { ok: true, url };
}

async function applySharedHash(token) {
  const data = JSON.parse(await decompressUtf8(token));
  if (!data?.s || !Array.isArray(data.s.p)) throw new Error("invalid share token");
  const s = data.s;
  state.spec = {
    ...structuredClone(state.presets.default_spec),
    outline: s.o || "circle",
    diameter_mm: Number(s.d || 40),
    thickness_mm: Number(s.th || 3.0),
    inlay_depth_mm: Number(s.id || 0.8),
    rim_width_mm: Number(s.rw || 4.2),
    rim_style: s.rs || "segments",
    rim_mode: s.rm || "eco",
    rim_count: Number(s.rc || 6),
    inner_ring_style: s.ir || "dashes",
    hole_style: s.hs || "none",
    edge_profile: s.ep || "chamfer",
    inner_groove_mm: Number(s.gr || 0),
    craft_mode: s.cm || "flush",
    cavity_mode: s.cav || "none",
    nfc_slot: s.cav === "nfc",
    finish_style: s.fn || "matte",
    palette: s.p.slice(0, 8),
    slot_map: { ...state.presets.default_spec.slot_map, ...(s.sm || {}) },
  };
  state.faces = { front: { items: [], selectedId: null }, back: { items: [], selectedId: null } };
  const restoreFace = async (fk, arr) => {
    for (const entry of arr || []) {
      const tf = { x: entry.tf?.[0] || 0, y: entry.tf?.[1] || 0, scale: entry.tf?.[2] || 1, rotateDeg: entry.tf?.[3] || 0 };
      if (entry.t === "i") {
        const it = makeIconItem(entry.id, entry.s);
        it.transform = tf;
        if (entry.w) it.warp = entry.w;
        state.faces[fk].items.push(it);
      } else if (entry.t === "x") {
        await addTextItem(fk, entry.v, entry.m || "straight", { fontId: entry.f || "harmony", slot: entry.s, transform: tf });
      } else if (entry.t === "q") {
        const qr = qrToVectorPaths(entry.v || "https://elegoo.com", +(Math.max(15, Math.min(25, state.spec.diameter_mm * 0.49))).toFixed(1), "M", 1, entry.st || "square");
        state.faces[fk].items.push({
          id: uid("qr"), type: "qr", label: "二维码",
          layersRaw: [{ slot: entry.s ?? 1, label: "二维码", paths: qr.paths }],
          meta: { kind: "qr", text: entry.v, module_mm: qr.moduleMm, version: qr.version, style: entry.st || "square", qrSize: qr.qrSize, quietModules: qr.quietModules, boxSizeMm: qr.boxSizeMm, grid: qr.grid },
          transform: tf, visible: true,
        });
      }
    }
    state.faces[fk].selectedId = null;
  };
  await restoreFace("front", data.f);
  await restoreFace("back", data.b);
  state.activeTemplate = "custom";
}

function bindSharing() {
  const dialog = $("#shareDialog"), copyBtn = $("#btnCopyShareUrl"), status = $("#shareStatus");
  const openShare = async () => {
    const recipe = publicRecipe();
    ["front", "back"].forEach((side, i) => drawChipOnCanvas(dialog.querySelectorAll("canvas")[i], side, 240, recipe.spec, recipe.faces[side]));
    const built = await buildShareUrl().catch(() => ({ ok: false, reason: "err" }));
    if (built.ok) {
      copyBtn.disabled = false;
      copyBtn.textContent = "一键复制同款分享链接";
      $("#shareNotice").textContent = "已生成精简同款链接，发到微信/群聊/小红书，点开即可直接复刻继续改。";
      copyBtn.dataset.url = built.url;
    } else {
      copyBtn.disabled = true;
      copyBtn.textContent = "含自定义传图 · 请用下方配方或 .3MF 分享";
      $("#shareNotice").textContent = "当前设计包含本地上传图片，建议点下方「下载配方文件」或直接发导出的 .3MF，对方拖进页面就能打开继续编辑。";
      copyBtn.dataset.url = "";
    }
    status.textContent = "无需登录账号，也不会上传到任何第三方服务器。";
    dialog.showModal();
  };
  $("#shareTemplate").onclick = () => { $("#library")?.close(); openShare(); };
  if ($("#openShareQuick")) $("#openShareQuick").onclick = openShare;
  copyBtn.onclick = async () => {
    const url = copyBtn.dataset.url;
    if (!url) return;
    try {
      await navigator.clipboard.writeText(url);
      copyBtn.textContent = "已复制分享链接";
      status.textContent = "链接已复制到剪贴板，发给好友点开即可直接还原同款！";
      toast("已复制同款分享链接");
    } catch {
      status.textContent = "浏览器限制了自动复制，请下载下方配方文件发送。";
    }
  };
  $("#btnSharePostcard").onclick = () => exportShowcasePng();
  $("#btnShareFile").onclick = () => {
    const recipe = exportRecipe(designRecipe());
    const blob = new Blob([JSON.stringify(recipe)], { type: "application/json;charset=utf-8" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `chip_recipe_${state.spec.diameter_mm}mm.json`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1500);
    toast("已下载配方文件，拖回本页面即可打开编辑");
  };
}

/* ---- "我的底版" Persistent Baseplate Library (Copy-on-Apply) ---- */
function loadSavedBaseplates() {
  try {
    const raw = localStorage.getItem(MY_BASEPLATES_KEY);
    const list = raw ? JSON.parse(raw) : [];
    return Array.isArray(list) ? list : [];
  } catch { return []; }
}

function saveCurrentBaseplate(customName = "") {
  const name = (customName || currentProject?.name || CATALOG.find((t) => t.id === state.activeTemplate)?.name || "我的底版").trim().slice(0, 22);
  const canvas = document.createElement("canvas");
  drawChipOnCanvas(canvas, "front", 180, state.spec);
  const bp = {
    id: uid("bp"),
    name,
    group: "我的底版",
    updated: Date.now(),
    thumb: canvas.toDataURL("image/png"),
    recipe: structuredClone({ ...designRecipe(false), plateQueue: [] }),
  };
  const list = loadSavedBaseplates();
  list.unshift(bp);
  localStorage.setItem(MY_BASEPLATES_KEY, JSON.stringify(list.slice(0, 30)));
  toast(`已保存底版「${name}」（在模板库 → 我的底版 可随时新建副本）`, 3200);
  return bp;
}

function deleteSavedBaseplate(id) {
  const list = loadSavedBaseplates().filter((b) => b.id !== id);
  localStorage.setItem(MY_BASEPLATES_KEY, JSON.stringify(list));
}

async function refreshMixReconcileNote(stats) {
  const note = $("#mixReconcileNote");
  if (!note) return;
  if (!state.mixedPlate || !state.plateQueue.length) {
    note.classList.add("hidden");
    state.trayPlanCache = null;
    return;
  }
  const reqTotal = state.plateQueue.reduce((s, sp) => s + Math.max(1, Number(sp.mix_qty || 1)), 0);
  const skuSum = stats?.sku_summary || [];
  const plannedTotal = skuSum.length ? skuSum.reduce((s, x) => s + x.planned_qty, 0) : reqTotal;
  note.classList.remove("hidden");
  if (stats?.reconciled === false || plannedTotal !== reqTotal) {
    note.textContent = `需要 ${reqTotal} 枚，实际排入 ${plannedTotal} 枚，请核对数量`;
    return;
  }
  note.textContent = `共 ${state.plateQueue.length} 款 · ${plannedTotal} 枚已排好`;
  if (!$("#chkMixIncludeTrays").checked) return;
  const seq = state.genSeq;
  try {
    const plan = await apiPostJson("plan-tray", { chips: mixedChips(), capacity: state.tray.capacity || 20, fit: state.tray.fit || "standard" });
    if (seq !== state.genSeq || !$("#chkMixIncludeTrays").checked) return;
    state.trayPlanCache = plan;
    if (!state.mixedPlate || !state.plateQueue.length) return;
    note.textContent += ` · 配 ${plan.box_count} 个收纳盒`;
  } catch {}
}

let currentProject = null;
function bindLibrary() {
  bindSharing();
  let communityLoaded = false, loading = false;
  async function loadCommunity() {
    if (communityLoaded || loading) return;
    loading = true;
    const url = "https://raw.githubusercontent.com/ricoxyzo-blip/bridge-strand-studio/main/chip_studio/web/community.json";
    const ingest = (rows) => {
      if (!Array.isArray(rows)) return;
      for (const row of rows) {
        const { faces, spec } = row?.recipe || {};
        if (!/^shared_[a-z0-9_]+$/.test(row?.id) || entries.some(t => t.id === row.id) ||
            !Array.isArray(spec?.palette) || !spec.palette.every(c => /^#[0-9a-f]{6}$/i.test(c)) ||
            !["front", "back"].every(side => Array.isArray(faces?.[side]?.items) &&
              faces[side].items.every(it => /^[a-z0-9_]+$/i.test(it.id) && Array.isArray(it.layersRaw)))) continue;
        entries.push({ ...row, group: "工坊案例" });
      }
    };
    try {
      const localRes = await fetch("./community.json").catch(() => null);
      if (localRes?.ok) ingest(await localRes.json());
      const remoteRes = await fetch(url, { signal: AbortSignal.timeout(3000) }).catch(() => null);
      if (remoteRes?.ok) ingest(await remoteRes.json());
      communityLoaded = entries.some(t => t.group === "工坊案例");
    } catch {
      communityLoaded = entries.some(t => t.group === "工坊案例");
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
    const savedBaseplates = !projects ? loadSavedBaseplates() : [];
    const list = projects ? cards : [...savedBaseplates, ...entries];
    const query = search.value.trim().toLowerCase();
    groups.replaceChildren();
    for (const key of new Set(["全部", ...(!projects ? ["我的底版", "收藏", "工坊案例"] : []), ...list.map(t => t.group)])) {
      const button = document.createElement("button");
      button.textContent = key;
      button.classList.toggle("active", key === filter);
      button.onclick = () => { filter = key;
        if (!projects && (key === "工坊案例" || (key === "收藏" && [...favorites].some(id => id.startsWith("shared_"))))) loadCommunity();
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
      const isBaseplate = t.group === "我的底版";
      btn.innerHTML = (projects || isBaseplate ? '<img alt="">' : '<canvas width="220" height="220"></canvas>') + "<span></span><small></small>";
      btn.querySelector("span").textContent = t.name;
      btn.querySelector("small").textContent = projects ? t.group + " · " + new Date(t.updated).toLocaleDateString()
        : isBaseplate ? "底版副本 · " + new Date(t.updated).toLocaleDateString()
        : t.recipe ? "工坊案例 · " + t.author : t.art ? t.group + " · 双面" : t.group + " · " + (palette?.name || "");
      if (projects || isBaseplate) btn.firstChild.src = t.thumb;
      else if (t.recipe) drawChipOnCanvas(btn.firstChild, "front", 220, t.recipe.spec, t.recipe.faces.front);
      else drawMiniChip(btn.firstChild, { ...state.spec, ...templateStyle(t) }, t);
      btn.onclick = async () => {
        if (projects || t.recipe) {
          const recipe = projects ? await projectData("recipes", t.id) : structuredClone(t.recipe);
          if (!recipe) { note.textContent = "项目读取失败"; return; }
          if (!projects) {
            recipe.plateQueue = isBaseplate ? [] : state.plateQueue;
            recipe.activeTemplate = "custom";
          }
          loadRecipe(recipe);
          currentProject = projects ? t : null;
          state.activeFace = "front";
          pushHistory(); syncAllUI(); gotoStep(1); set3DCam("iso"); scheduleRegenerate(0);
          const saveLbl = $("#saveProject span");
          if (saveLbl) saveLbl.textContent = "保存项目";
          if (isBaseplate) toast(`已从底版「${t.name}」新建副本（不会修改原底版）`, 2800);
        } else {
          state.styleGroup = templateGroup(t.id);
          currentProject = null;
          await applyTemplate(t.id);
        }
        library.close();
      };
      card.append(btn);
      if (!projects && isBaseplate) {
        const del = document.createElement("button");
        del.className = "favorite";
        del.setAttribute("aria-label", "删除底版 " + t.name);
        del.textContent = "×";
        del.onclick = () => { deleteSavedBaseplate(t.id); display(); toast(`已删除底版「${t.name}」`); };
        card.append(del);
      } else if (!projects) {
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
      empty.textContent = !projects && filter === "工坊案例" && !query ?
        (loading ? "正在读取工坊案例…" : communityLoaded ? "暂无案例。" : "案例暂时无法加载，点击「工坊案例」重试。") : projects && !cards.length ? "还没有项目。点击顶部「保存」，为当前设计命名。" :
        filter === "收藏" && !query ? "点模板右上角的星标即可收藏。" : "没有匹配的款式，试试其他关键词。";
      grid.append(empty);
    }
    grid.scrollTop = 0;
    $("#shareTemplate").hidden = projects;
    $("#compareRecent").classList.toggle("hidden", !projects || !recentPrint);
    note.textContent = !projects && filter === "工坊案例" ? "精选双面成品案例 · 套用后可自由修改并分享给好友。" : projects ? "项目仅保存在此浏览器和当前网址下。清理网站数据前请导出 3MF 备份。" :
      "选中模板会替换正反面，可撤销。保留自己的图案请使用「只换边框」。";
  }

  async function openLibrary(mine) {
    projects = mine;
    if (mine && !recentPrint) {
      const saved = await projectData("recipes", "last-print").catch(() => null);
      recentPrint ??= saved;
    }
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

function bindBatchDialog() {
  const dlg = $("#batchDialog");
  if (!dlg) return;

  let activeTab = "set";
  const drafts = { set: null, roster: [] };
  let manifestRows = [];
  let pendingQueueMode = null;

  const paletteChoices = () => {
    const cur = { id: "__keep__", name: "保持底版配色", colors: [...state.spec.palette], slots: { ...state.spec.slot_map } };
    const sets = (state.presets.chip_set_presets || []).map((p) => ({
      id: `set_${p.value}`,
      name: p.name || String(p.value),
      colors: [...p.colors],
      slots: { ...p.slots },
    }));
    const classics = (state.presets.classic_palettes || []).slice(0, 6).map((p) => ({
      id: `pal_${p.id}`,
      name: p.name,
      colors: [...p.colors],
      slots: { ...p.slots },
    }));
    return [cur, ...sets, ...classics];
  };

  function checkRowReadability(val) {
    const s = String(val || "").trim();
    if (!s) return { ok: false, text: "不能为空" };
    let units = 0;
    for (const ch of s) units += ch.charCodeAt(0) > 127 ? 1.85 : 1.0;
    const maxUnits = (Number(state.spec?.diameter_mm || 40) / 40) * 14.5;
    if (units > maxUnits) return { ok: false, text: "字过长建议缩短" };
    return { ok: true, text: "合适" };
  }

  function populateTargetSelectors() {
    drawChipOnCanvas($("#batchPreviewFront"), "front", 120, state.spec, state.faces.front);
    drawChipOnCanvas($("#batchPreviewBack"), "back", 120, state.spec, state.faces.back);
    const sel = $("#batchTargetFront");
    sel.replaceChildren();
    const frontTexts = (state.faces.front?.items || []).filter((x) => x.visible !== false && x.type === "text");
    const tagged = frontTexts.filter((x) => x.meta?.fieldRole);
    if (frontTexts.length > 1 && tagged.length !== 1) {
      sel.add(new Option("-- 请选择要替换的正面文字 --", "__pick__"));
    }
    for (const it of frontTexts) {
      const rLabel = it.meta?.fieldRole ? ` [${FIELD_ROLE_LABELS[it.meta.fieldRole]}]` : "";
      const modeLbl = it.meta?.mode && it.meta.mode !== "straight" ? ` · ${WARP_LABELS[it.meta.mode] || it.meta.mode}` : "";
      sel.add(new Option(`替换「${it.meta?.text || it.label}」${rLabel}${modeLbl}`, it.id));
    }
    sel.add(new Option("+ 保留现有全部图层，新增居中文字", "__new__"));
    if (tagged.length === 1) sel.value = tagged[0].id;
    else if (frontTexts.length === 1) sel.value = frontTexts[0].id;
    else if (frontTexts.length === 0) sel.value = "__new__";
    else sel.value = "__pick__";
    const back = $("#batchBackMode");
    const backItems = state.faces.back.items.filter(it => it.visible !== false);
    const matchBack = () => {
      const role = frontTexts.find(it => it.id === sel.value)?.meta?.fieldRole;
      const match = role && backItems.find(it => it.type === "text" && it.meta.fieldRole === role);
      back.options[1].disabled = !match;
      back.options[1].textContent = match ? "同步背面「"+match.meta.text+"」" : "背面无对应字段";
      back.options[2].disabled = backItems.some(it => it.type === "qr");
      back.value = match ? "sync" : "keep";
    };
    sel.onchange = matchBack;
    matchBack();
  }

  function renderManifestTable() {
    const tbody = $("#batchManifestBody");
    const choices = paletteChoices();
    tbody.replaceChildren();
    let totalChips = 0;
    let warnCount = 0;

    manifestRows.forEach((row, idx) => {
      const qty = Math.max(1, parseInt(row.qty, 10) || 1);
      totalChips += qty;
      const chk = checkRowReadability(row.value);
      if (!chk.ok) warnCount++;

      const tr = document.createElement("tr");
      const palSelHtml = choices.map((c) => `<option value="${c.id}" ${c.id === row.paletteKey ? "selected" : ""}>${c.name}</option>`).join("");
      tr.innerHTML = `
        <td>${idx + 1}</td>
        <td><input type="text" data-k="value" value="" aria-label="第 ${idx + 1} 行文字" /></td>
        <td><select data-k="paletteKey" aria-label="第 ${idx + 1} 行配色">${palSelHtml}</select></td>
        <td><input type="number" required min="1" step="1" data-k="qty" value="${qty}" aria-label="第 ${idx + 1} 行数量" /></td>
        <td><span class="batch-row-status ${chk.ok ? "ok" : "warn"}">${chk.text}</span></td>
        <td class="batch-row-ops">
          <button type="button" data-op="dup" title="复制一行">复制</button>
          <button type="button" data-op="del" title="删除此行">删除</button>
        </td>`;
      const valInp = tr.querySelector('[data-k="value"]');
      valInp.value = row.value;
      valInp.oninput = () => {
        row.value = valInp.value;
        const c2 = checkRowReadability(row.value);
        const badge = tr.querySelector(".batch-row-status");
        badge.className = `batch-row-status ${c2.ok ? "ok" : "warn"}`;
        badge.textContent = c2.text;
        updateManifestSummary();
      };
      tr.querySelector('[data-k="paletteKey"]').onchange = (e) => { row.paletteKey = e.target.value; };
      tr.querySelector('[data-k="qty"]').oninput = (e) => {
        const v = parseInt(e.target.value, 10);
        row.qty = Number.isSafeInteger(v) && v >= 1 ? v : 1;
        updateManifestSummary();
      };
      tr.querySelector('[data-op="dup"]').onclick = () => {
        manifestRows.splice(idx + 1, 0, { ...structuredClone(row), skuId: uid("sku") });
        renderManifestTable();
      };
      tr.querySelector('[data-op="del"]').onclick = () => {
        manifestRows.splice(idx, 1);
        renderManifestTable();
      };
      tbody.append(tr);
    });
    updateManifestSummary();
  }

  function updateManifestSummary() {
    const total = manifestRows.reduce((s, r) => s + Math.max(1, parseInt(r.qty, 10) || 1), 0);
    const bad = manifestRows.filter((r) => !checkRowReadability(r.value).ok).length;
    $("#batchManifestSummary").textContent = `整套清单 · ${manifestRows.length} 款 · 共 ${total} 枚${bad ? ` · ${bad} 行需修正` : ""}`;
    const hasExisting = state.plateQueue.length > 0;
    $("#batchQueueConflict").classList.toggle("hidden", !hasExisting);
    $("#batchNormalActions").classList.toggle("hidden", hasExisting);
    if (hasExisting) {
      const exQty = state.plateQueue.reduce((s, x) => s + (x.mix_qty || 1), 0);
      $("#batchConflictText").textContent = `现有混排已有 ${state.plateQueue.length} 款（${exQty} 枚），本次新增 ${manifestRows.length} 款（${total} 枚）：`;
    }
  }

  function parseSetIntoManifest() {
    const rawVals = ($("#batchDenoms").value || "").split(/[,，\s]+/).map((s) => s.trim()).filter(Boolean);
    const qty = Math.max(1, parseInt($("#batchSetQty").value, 10) || 20);
    const presets = state.presets.chip_set_presets || [];
    manifestRows = rawVals.map((val, idx) => {
      const matched = presets.find((p) => p.value === val) || presets[idx % Math.max(1, presets.length)];
      return {
        skuId: uid("sku"),
        value: val,
        qty,
        paletteKey: matched ? `set_${matched.value}` : "__keep__",
      };
    });
    renderManifestTable();
  }

  function parseRosterIntoManifest() {
    const lines = ($("#batchRosterInput").value || "").split(/\r?\n/).map((s) => s.trim()).filter(Boolean);
    const qty = Math.max(1, parseInt($("#batchRosterQty").value, 10) || 1);
    manifestRows = lines.map((line) => ({
      skuId: uid("sku"),
      value: line,
      qty,
      paletteKey: "__keep__",
    }));
    renderManifestTable();
  }

  async function compileFaceWithReplacement(faceKey, targetId, newText, colors, slots, origPalette, allowNew) {
    const face = ensureFaceExtras(getFace(faceKey));
    const baseSlot = slots.base ?? 0;
    const hiSlot = highContrastSlot(baseSlot, colors);
    const targetItem = targetId && targetId !== "__new__"
      ? face.items.find((x) => x.visible !== false && x.id === targetId)
      : null;

    const remapLayerSlot = (origSlot, isImage) => {
      if (isImage) {
        const origHex = origPalette[origSlot];
        if (origHex) {
          let idx = colors.findIndex((c) => c.toUpperCase() === origHex.toUpperCase());
          if (idx < 0 && colors.length < 8) idx = colors.push(origHex) - 1;
          if (idx >= 0) return idx;
          return nearestSlot(origHex, colors);
        }
      }
      const s = Math.min(colors.length - 1, Number(origSlot ?? 1));
      return colors[s] === colors[baseSlot] ? hiSlot : s;
    };

    const tempItems = [];
    for (const it of face.items) {
      if (it.visible === false) continue;
      if (targetItem && it.id === targetItem.id) {
        const fontId = it.meta?.font || state.textFontId || "harmony";
        const mode = it.meta?.mode || "straight";
        const isArc = mode === "top_arc" || mode === "bot_arc" || mode === "ring";
        // Adaptive readable sizing within target zone (never shrinks to microscopic unreadable text)
        const strLen = String(newText).length;
        const targetH = isArc ? 0.0 : (strLen <= 2 ? 9.5 : strLen <= 4 ? 8.2 : 6.4);
        const targetW = isArc ? 19.0 : Math.min(20.0, Math.max(12.0, (state.spec.diameter_mm || 40) * 0.48));
        const paths = await fetchCrispText(newText, fontId, mode, it.meta.editionArc ? it.meta.wMm : targetW,
          it.meta.editionArc ? it.meta.hMm : targetH, it.meta.letterSpacing);
        const txtSlot = remapLayerSlot(it.layersRaw?.[0]?.slot, false);
        tempItems.push({
          ...structuredClone(it),
          label: newText.slice(0, 10),
          meta: { ...it.meta, text: newText },
          layersRaw: [{ slot: txtSlot, label: newText.slice(0, 10), paths }],
        });
      } else if (it.type === "pattern") {
        const copy = structuredClone(it);
        if (copy.meta?.pattern) copy.meta.pattern.slot = remapLayerSlot(copy.meta.pattern.slot, false);
        tempItems.push(copy);
      } else {
        const copy = structuredClone(it);
        const isImg = copy.type === "image";
        for (const lr of copy.layersRaw || []) lr.slot = remapLayerSlot(lr.slot, isImg);
        tempItems.push(copy);
      }
    }

    if (!targetItem && allowNew) {
      const strLen = String(newText).length;
      const targetH = strLen <= 2 ? 9.5 : strLen <= 4 ? 8.2 : 6.4;
      const paths = await fetchCrispText(newText, state.textFontId || "harmony", "straight", 18.0, targetH);
      tempItems.unshift({
        id: uid("txt"),
        type: "text",
        label: newText.slice(0, 10),
        meta: { kind: "text", text: newText, font: state.textFontId || "harmony", mode: "straight" },
        layersRaw: [{ slot: hiSlot, label: newText.slice(0, 10), paths }],
        transform: defaultTf(),
        visible: true,
      });
    }

    const field = face.field?.kind && face.field.kind !== "none"
      ? { ...face.field, slot: remapLayerSlot(face.field.slot, false) } : { kind: "none" };
    return compileFaceLayers(faceKey, { ...state.spec, palette: colors, slot_map: slots },
      { items: tempItems, field, keepout: face.keepout });
  }

  async function executeBatch(mode) {
    const invalid = dlg.querySelector(".batch-table input:invalid, .batch-pane:not(.hidden) input:invalid");
    if (invalid) return invalid.reportValidity();
    const targetFront = $("#batchTargetFront").value;
    if (targetFront === "__pick__") return toast("正面有多段文字，请先在上方确认要替换哪一段");
    if (!manifestRows.length) return toast("清单为空，请先解析或添加至少 1 行");
    const badRow = manifestRows.find((r) => !checkRowReadability(r.value).ok);
    if (badRow) return toast(`「${badRow.value || "空行"}」未通过可读性检查（${checkRowReadability(badRow.value).text}），请修正后再生成`, 3600);

    const backMode = $("#batchBackMode").value;
    const choices = paletteChoices();
    const baseSpec = buildPayloadSpec();
    const origPalette = [...state.spec.palette];
    const buttons = ["#btnRunBatchManifest", "#btnBatchAppend", "#btnBatchReplace"].map((s) => $(s)).filter(Boolean);
    buttons.forEach((b) => { b.disabled = true; });
    const summary = $("#batchManifestSummary");
    summary.textContent = "正在生成文字并检查各款尺寸…";
    dlg.querySelector(".batch-modal-body").inert = true;
    try {
      const builtSpecs = [];
      const role = state.faces.front.items.find(it => it.id === targetFront)?.meta?.fieldRole;
      const backTagged = role && state.faces.back.items.find(x => x.visible !== false && x.type === "text" && x.meta.fieldRole === role);
      const backAnyTxt = state.faces.back.items.find(x => x.visible !== false && x.type === "text" && !x.meta.editionArc);

      for (const row of manifestRows) {
        const palObj = choices.find((c) => c.id === row.paletteKey) || choices[0];
        const colors = [...palObj.colors];
        const slots = { ...state.spec.slot_map, ...palObj.slots };
        const frontLayers = await compileFaceWithReplacement("front", targetFront, row.value, colors, slots, origPalette, targetFront === "__new__");
        let backLayers;
        if (backMode === "keep") {
          backLayers = await compileFaceWithReplacement("back", null, row.value, colors, slots, origPalette, false);
        } else if (backMode === "sync") {
          backLayers = await compileFaceWithReplacement("back", backTagged?.id || null, row.value, colors, slots, origPalette, false);
        } else {
          backLayers = await compileFaceWithReplacement("back", backTagged?.id || backAnyTxt?.id || "__new__", row.value, colors, slots, origPalette, !(backTagged || backAnyTxt));
        }
        builtSpecs.push({
          ...structuredClone(baseSpec),
          plate_count: 1,
          palette: colors,
          slot_map: slots,
          front_layers: frontLayers.layers,
          front_meta: frontLayers.meta,
          back_layers: backLayers.layers,
          back_meta: backLayers.meta,
          sku_id: row.skuId,
          mix_qty: Math.max(1, parseInt(row.qty, 10) || 1),
          mix_name: String(row.value).trim(),
          tray_label: String(row.value).trim(),
        });
      }

      const proposed = mode === "append" ? [...state.plateQueue, ...builtSpecs] : builtSpecs;
      summary.textContent = "正在按颜色和尺寸分盘…";
      if (!await previewMixedPlate(false, proposed)) return;
      dlg.close();
      const total = state.plateQueue.reduce((s, x) => s + (x.mix_qty || 1), 0);
      toast(`已排好 ${state.plateQueue.length} 款，共 ${total} 枚`);
    } catch (err) {
      $("#batchManifestSummary").textContent = friendlyError(err, "批量生成失败") + " · 已保留原队列";
    } finally {
      dlg.querySelector(".batch-modal-body").inert = false;
      buttons.forEach((b) => { b.disabled = false; });
    }
  }

  $("#openBatchDialog").onclick = () => {
    populateTargetSelectors();
    if (!manifestRows.length && activeTab === "set") parseSetIntoManifest();
    else renderManifestTable();
    dlg.showModal();
  };

  $$("#batchTabs .sub-tab").forEach((b) => {
    b.onclick = () => {
      drafts[activeTab] = manifestRows;
      activeTab = b.dataset.btab;
      manifestRows = drafts[activeTab] || [];
      renderManifestTable();
      $$("#batchTabs .sub-tab").forEach((x) => x.classList.toggle("active", x === b));
      $("#batchSetPane").classList.toggle("hidden", activeTab !== "set");
      $("#batchRosterPane").classList.toggle("hidden", activeTab !== "roster");
    };
  });

  $("#btnFillSerial12").onclick = () => {
    $("#batchRosterInput").value = Array.from({ length: 12 }, (_, i) => `NO.${String(i + 1).padStart(3, "0")}`).join("\n");
    parseRosterIntoManifest();
  };
  $("#btnFillTables10").onclick = () => {
    $("#batchRosterInput").value = Array.from({ length: 10 }, (_, i) => `${i + 1} 号桌`).join("\n");
    parseRosterIntoManifest();
  };
  $("#batchDenoms").oninput = parseSetIntoManifest;
  $("#batchRosterInput").oninput = parseRosterIntoManifest;
  $("#batchSetQty").oninput = $("#batchRosterQty").oninput = e => {
    if (!e.target.validity.valid) return;
    manifestRows.forEach(row => { row.qty = e.target.valueAsNumber; });
    renderManifestTable();
  };
  $("#btnManifestAddRow").onclick = () => {
    manifestRows.push({ skuId: uid("sku"), value: String(manifestRows.length + 1), qty: 20, paletteKey: "__keep__" });
    renderManifestTable();
  };
  $("#btnManifestUnifyQty").onclick = () => {
    const q = Math.max(1, parseInt(activeTab === "set" ? $("#batchSetQty").value : $("#batchRosterQty").value, 10) || 20);
    manifestRows.forEach((r) => { r.qty = q; });
    renderManifestTable();
    toast(`已将全部 ${manifestRows.length} 行数量统一为 ${q} 枚`);
  };

  $("#btnBatchOpenTray").onclick = () => {
    dlg.close();
    state.accessoryMode = "tray";
    $("#openTray").click();
  };
  $("#btnRunBatchManifest").onclick = () => executeBatch("replace");
  $("#btnBatchReplace").onclick = () => executeBatch("replace");
  $("#btnBatchAppend").onclick = () => executeBatch("append");
  $("#btnBatchCancelConflict").onclick = () => dlg.close();
}

function bindTray() {
  const dialog = $("#trayDialog"), canvas = $("#trayCanvas"), labels = $("#trayLabels");
  const count = $("#trayCount"), capacity = $("#trayCapacity"), stats = $("#trayStats");
  const fitSel = $("#trayFit"), colorSel = $("#trayColor"), standSlotsSel = $("#standSlots");
  const download = $("#downloadTray"), kit = $("#downloadBox"), fitRingBtn = $("#downloadFitRing");
  let viewer, seq = 0, timer;
  for (let i = 1; i <= 20; i++) capacity.add(new Option(i + " 枚", i));
  const part = $("#trayPart"), stack = $("#trayStack");

  function syncPartOptions() {
    const mode = state.accessoryMode || "tray";
    part.replaceChildren();
    if (mode === "clicker") {
      part.add(new Option("装好效果", "loaded"));
      part.add(new Option("按键底座 · 免支撑", "base"));
      part.add(new Option("MX 轴帽托盘 · 免支撑", "cap"));
    } else if (mode === "stand") {
      part.add(new Option("放上筹码效果", "loaded"));
      part.add(new Option("空展架 · 14° 免支撑", "rack"));
    } else {
      part.add(new Option("装满效果", "loaded"));
      part.add(new Option(state.spec.outline && state.spec.outline !== "circle" ? "平底分格座" : "弧槽底座", "rack"));
      part.add(new Option("上盖 · 打印朝向", "lid"));
    }
    part.value = "loaded";
  }

  function syncAccessoryModeUI() {
    const mode = state.accessoryMode || "tray";
    $$("#accessoryModeTabs .acc-tab").forEach((b) => b.classList.toggle("active", b.dataset.amode === mode));
    dialog.querySelectorAll(".tray-only").forEach((el) => el.classList.toggle("hidden", mode !== "tray"));
    dialog.querySelectorAll(".stand-only").forEach((el) => el.classList.toggle("hidden", mode !== "stand"));
    kit.classList.toggle("hidden", mode === "stand");
    download.classList.toggle("btn-primary", mode === "stand");
    download.classList.toggle("btn-secondary", mode !== "stand");
    syncPartOptions();
  }

  const body = () => {
    const mode = state.accessoryMode || "tray";
    if (mode === "clicker") {
      return { spec: state.spec, tray: { mode: "clicker", subpart: part.value, fit: fitSel.value, color: colorSel.value } };
    }
    if (mode === "stand") {
      return { spec: state.spec, tray: { mode: "stand", stand_slots: +(standSlotsSel?.value || 1), fit: fitSel.value, color: colorSel.value, preview: part.value === "loaded" } };
    }
    return { spec: state.spec, tray: { ...state.tray, mode: "tray", lid: part.value === "lid", fit: fitSel.value, color: colorSel.value } };
  };

  function populateTrayColors() {
    const cur = state.tray.color || "#326C65";
    colorSel.replaceChildren();
    const opts = [["#326C65", "牌桌深绿"]];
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
      input.maxLength = 12;
      input.value = state.tray.labels[i] ?? ["1", "5", "25", "100", "500", "1000"][i];
      input.setAttribute("aria-label", "第 " + (i + 1) + " 格标签");
      labels.append(input);
    }
  }
  function refresh() {
    const request = ++seq;
    clearTimeout(timer);
    const mode = state.accessoryMode || "tray";
    kit.disabled = download.disabled = fitRingBtn.disabled = true;
    $("#saveTray").disabled = true;

    if (mode === "clicker") {
      $("#trayTotal").textContent = "MX 机械轴按按乐 · 试验功能";
      $("#trayCaption").textContent = part.value === "loaded" ? "装好示意 · 需自备 1 颗标准 MX 机械轴" : "免支撑平放打印 · 14.2×14.2 mm 轴孔";
      kit.textContent = "下载整套 · 底座和轴帽 ZIP";
      download.textContent = part.value === "cap" ? "仅下载 MX 轴帽 3MF" : "仅下载按键底座 3MF";
      stats.textContent = "正在生成按按乐外壳…";
    } else if (mode === "stand") {
      const slots = +(standSlotsSel?.value || 1);
      $("#trayTotal").textContent = slots >= 3 ? "3 枚阶梯收藏展架" : "单枚独享展示架";
      $("#trayCaption").textContent = part.value === "loaded" ? "14° 仰角陈列示意 · 筹码不随展架导出" : "14° 仰角一体免支撑打印";
      download.textContent = "下载展示架 .3MF";
      stats.textContent = "正在生成展示架…";
    } else {
      $("#trayTotal").textContent = count.value + " 排 × " + capacity.value + " 枚 · 格位容量 " + count.value*capacity.value + " 枚";
      $("#trayCaption").textContent = part.value === "loaded" ? "分色示意 · 筹码不随盒子导出" : part.value === "lid" ? "顶面朝下免支撑 · 含 0.35 mm 防粘口导角" : "双端取筹口 · 正面凹刻格号/面值";
      kit.textContent = "下载本盒 · 底座和上盖 ZIP";
      download.textContent = part.value === "lid" ? "仅下载上盖" : "仅下载底座";
      const values = Array.from(labels.children, x => x.value.trim() || "1");
      state.tray = { labels: values, capacity: +capacity.value, stack: stack.value, fit: fitSel.value, color: colorSel.value };
      pushHistory();
      stats.textContent = "正在生成收纳盒…";
    }

    timer = setTimeout(async () => {
      try {
        const payload = body();
        if (mode === "tray") payload.tray.preview = part.value === "loaded";
        const buf = await apiPostBinary("generate-tray", payload);
        if (request !== seq || !dialog.open) return;
        const n = new DataView(buf).getUint32(0, true);
        const { stats: st, parts } = JSON.parse(new TextDecoder().decode(new Uint8Array(buf, 4, n)));
        const [w, d, h] = st.bbox_mm;
        viewer.clearMeshes();
        let offset = 4 + n;
        if (mode === "tray" && st.xs) {
          viewer.setMesh("tray", buf.slice(offset, offset + parts[0].byteLength), { color: hexToRgb01(parts[0].color) });
          offset += parts[0].byteLength;
          const sample = buf.slice(offset, offset + parts[1].byteLength);
          offset += parts[1].byteLength;
          viewer.setMesh("badges", buf.slice(offset, offset + parts[2].byteLength), { color: hexToRgb01(parts[2].color) });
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
        } else {
          for (const p of parts) {
            viewer.setMesh(p.name, buf.slice(offset, offset + p.byteLength), { color: hexToRgb01(p.color) });
            offset += p.byteLength;
          }
        }
        const shownHeight = st.xs ? st.closed_height : (mode === "stand" && part.value === "loaded" ? h + st.chip_mm[0] * 0.92 : h);
        const aspect = canvas.clientWidth / Math.max(1, canvas.clientHeight);
        const distance = Math.max((w + .35*d)*1.55/aspect, (d + shownHeight + .35*w)*1.45);
        viewer.animateCameraTo(.42, .48, distance, [0, 0, shownHeight * 0.48], 0);
        if (mode === "clicker") {
          stats.textContent = `适配 Ø${st.chip_mm[0]} mm 筹码 · 轴孔 ${st.mx_cutout_mm} mm\n尺寸 ${st.bbox_mm.join(" × ")} mm · 十字轴松紧 ${st.fit}\n试验功能：建议先单打确认机械轴手感，筹码背面点胶贴合轴帽。`;
        } else if (mode === "stand") {
          stats.textContent = `适配 Ø${st.chip_mm[0]} × ${st.chip_mm[1]} mm 筹码\n卡槽宽 ${st.slot_width_mm} mm · 展架 ${st.bbox_mm.join(" × ")} mm\n14° 仰角一体打印，无需任何支撑。`;
        } else {
          stack.placeholder = "自动 · " + (st.chip_mm[1]*state.tray.capacity).toFixed(1) + " mm";
          const mappedNote = (st.slot_mapping || []).some((m) => m.mapped)
            ? "\n格位刻号对照：" + st.slot_mapping.map((m) => `${m.engrave}→${m.display}`).join(" / ")
            : "";
          stats.textContent = (st.lug ? "挂耳朝上 · " : "") + "槽长 " + st.span + " mm（含 1.2 mm 余量）\n" +
            (part.value === "lid" ? "上盖 " : "底座 ") + st.bbox_mm.join(" × ") + " mm\n" +
            "合盖高 " + st.closed_height + " mm · 盖口单边间隙 " + (st.clearance_mm ?? 0.25) + " mm" + mappedNote;
        }
        kit.disabled = download.disabled = fitRingBtn.disabled = false;
        $("#saveTray").disabled = false;
      } catch (err) { if (request === seq) stats.textContent = friendlyError(err, "配件生成失败"); }
    }, 140);
  }

  $$("#accessoryModeTabs .acc-tab").forEach((b) => {
    b.onclick = () => {
      state.accessoryMode = b.dataset.amode;
      syncAccessoryModeUI();
      refresh();
    };
  });

  let linkedPlan = null;
  let activeBoxIdx = 0;

  async function syncQueueTrayBanner() {
    const banner = $("#trayQueueBanner");
    if (!banner) return;
    if (state.accessoryMode !== "tray" || !state.plateQueue.length) {
      banner.classList.add("hidden");
      linkedPlan = null;
      return;
    }
    try {
      linkedPlan = await apiPostJson("plan-tray", { chips: mixedChips(), capacity: +capacity.value || 20, fit: fitSel.value || "standard" });
      banner.classList.remove("hidden");
      const splitTxt = linkedPlan.boxes.map((b) => `${b.row_count}排`).join(" + ");
      $("#trayQueueSummary").textContent = `已联动整套清单：装入 ${linkedPlan.loaded_total} 枚 / 标准格容量 ${linkedPlan.nominal_capacity} 枚 · 自动均衡拆为 ${linkedPlan.box_count} 盒（${splitTxt}）`;
      const tabs = $("#trayBoxTabs");
      tabs.replaceChildren();
      linkedPlan.boxes.forEach((b, idx) => {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.classList.toggle("active", idx === activeBoxIdx);
        btn.textContent = `盒 ${b.box_index} (${b.row_count}排 · ${b.loaded_qty}枚)`;
        btn.onclick = () => {
          activeBoxIdx = idx;
          state.tray.labels = b.rows.map((r) => r.display_label);
          count.value = String(b.row_count);
          drawFields();
          syncQueueTrayBanner();
          refresh();
        };
        tabs.append(btn);
      });
    } catch {
      banner.classList.add("hidden");
    }
  }

  if ($("#btnDownloadMultiBoxZip")) {
    $("#btnDownloadMultiBoxZip").onclick = async () => {
      if (!state.plateQueue.length) return;
      const btn = $("#btnDownloadMultiBoxZip");
      btn.disabled = true; btn.textContent = "正在打包全部配套盒…";
      try {
        const file = await apiDownload("export/tray-3mf", {
          spec: state.spec,
          thumbnail_png_b64: captureTrayThumbB64(),
          recipe_json: designRecipe(true),
          tray: { mode: "tray", capacity: +capacity.value || 20, fit: fitSel.value || "standard", color: colorSel.value, multi_box_chips: mixedChips() },
        }, "chip_boxes_all.zip");
        const a = document.createElement("a");
        a.href = URL.createObjectURL(file.blob); a.download = file.filename; a.click();
        setTimeout(() => URL.revokeObjectURL(a.href), 1500);
        toast("已下载全部配套收纳盒与格位对照表 ZIP！", 3200);
      } catch (err) { stats.textContent = friendlyError(err, "多盒打包失败"); }
      finally { btn.disabled = false; btn.textContent = "下载全部配套盒与清单 ZIP"; }
    };
  }

  $("#openTray").onclick = async () => {
    const maxRows = Math.max(1, Math.min(6, Math.floor(217 / (frameWidth(state.spec) + 3.2))));
    for (const option of count.options) option.disabled = +option.value > maxRows;
    capacity.value = state.tray.capacity || 20;
    stack.value = state.tray.stack || "";
    fitSel.value = state.tray.fit || "standard";
    populateTrayColors();
    syncAccessoryModeUI();
    activeBoxIdx = 0;
    if (state.plateQueue.length && state.accessoryMode === "tray") {
      await syncQueueTrayBanner();
      if (linkedPlan?.boxes?.[0]) {
        const b0 = linkedPlan.boxes[0];
        state.tray.labels = b0.rows.map((r) => r.display_label);
        count.value = String(b0.row_count);
      } else {
        count.value = String(Math.min(maxRows, state.tray.labels.length));
      }
    } else {
      $("#trayQueueBanner")?.classList.add("hidden");
      count.value = String(Math.min(maxRows, state.tray.labels.length));
    }
    drawFields();
    dialog.showModal();
    viewer ??= createStudioViewer(canvas);
    refresh();
  };
  count.onchange = () => { drawFields(); refresh(); };
  labels.oninput = stack.oninput = part.onchange = fitSel.onchange = colorSel.onchange = refresh;
  if (standSlotsSel) standSlotsSel.onchange = refresh;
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
      const defName = payload.tray.set ? "chip_accessory.zip" : payload.tray.test_ring ? "fit_test_ring.3mf" : "accessory.3mf";
      const file = await apiDownload("export/tray-3mf", { ...payload, thumbnail_png_b64: captureTrayThumbB64(), recipe_json: designRecipe() }, defName);
      const a = document.createElement("a");
      a.href = URL.createObjectURL(file.blob); a.download = file.filename; a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 1500);
    } catch (err) { stats.textContent = friendlyError(err, "导出失败"); }
    finally { if (request === seq) kit.disabled = download.disabled = fitRingBtn.disabled = false; }
  };
}

/* ---- Composable Pattern Studio (Field Partitions + Base Motifs + Repeat Rules + Keepout) ---- */
function getActivePatternItem(faceKey = state.activeFace) {
  const f = ensureFaceExtras(getFace(faceKey));
  return f.items.find((x) => x.visible !== false && x.type === "pattern") || null;
}

function drawMotifThumb(canvas, paths, fill = "#1D4D42") {
  if (!canvas) return;
  const ctx = canvas.getContext("2d");
  const w = canvas.width, h = canvas.height;
  ctx.clearRect(0, 0, w, h);
  if (!paths || !paths.length) return;
  let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity;
  for (const p of paths) {
    for (const [x, y] of p.outer || []) {
      if (x < minX) minX = x; if (x > maxX) maxX = x;
      if (y < minY) minY = y; if (y > maxY) maxY = y;
    }
  }
  if (!isFinite(minX)) return;
  const bw = Math.max(1, maxX - minX);
  const bh = Math.max(1, maxY - minY);
  const sc = Math.min((w - 14) / bw, (h - 14) / bh);
  const cx = (minX + maxX) * 0.5;
  const cy = (minY + maxY) * 0.5;
  ctx.save();
  ctx.translate(w * 0.5, h * 0.5);
  ctx.fillStyle = fill;
  ctx.beginPath();
  for (const p of paths) {
    const addRing = (ring) => {
      if (!ring || ring.length < 3) return;
      ctx.moveTo((ring[0][0] - cx) * sc, -(ring[0][1] - cy) * sc);
      for (let i = 1; i < ring.length; i++) ctx.lineTo((ring[i][0] - cx) * sc, -(ring[i][1] - cy) * sc);
      ctx.closePath();
    };
    addRing(p.outer);
    for (const hole of p.holes || []) addRing(hole);
  }
  ctx.fill("evenodd");
  ctx.restore();
}

function defaultPatternForMotif(motifId, slot) {
  if (!["leaf", "zigzag", "arch"].includes(motifId)) {
    const bm = BASE_MOTIFS.find(m => m.id === motifId);
    return { ...defaultPatternForMotif("zigzag", slot), motifId, label: bm.name, motifParams: { ...bm.defaults } };
  }
  if (motifId === "leaf") {
    return {
      motifId: "leaf",
      label: "单叶",
      mode: "perimeter",
      count: 14,
      spacingMm: 2.2,
      scale: 1.0,
      angleDeg: 26,
      tileAngleDeg: 30,
      mirror: "alternate",
      orientation: "tangent",
      stagger: true,
      slot,
      hiddenInstances: [],
      motifParams: { ...BASE_MOTIFS[0].defaults },
    };
  }
  if (motifId === "zigzag") {
    return {
      motifId: "zigzag",
      label: "折线山脊",
      mode: "perimeter",
      count: 12,
      spacingMm: 2.4,
      scale: 1.0,
      angleDeg: 0,
      tileAngleDeg: 0,
      mirror: "none",
      orientation: "tangent",
      stagger: true,
      slot,
      hiddenInstances: [],
      motifParams: { ...BASE_MOTIFS[1].defaults },
    };
  }
  return {
    motifId: "arch",
    label: "拱门窗框",
    mode: "single",
    count: 8,
    spacingMm: 2.4,
    scale: 1.0,
    angleDeg: 0,
    tileAngleDeg: 0,
    mirror: "none",
    orientation: "upright",
    stagger: true,
    slot,
    hiddenInstances: [],
    motifParams: { ...BASE_MOTIFS[2].defaults },
  };
}

function applyPatternMotifToFace(patCfg, labelName) {
  const face = ensureFaceExtras(getFace());
  const existing = getActivePatternItem();
  if (existing) {
    existing.label = labelName || patCfg.label || "花纹";
    existing.meta = { ...(existing.meta || {}), kind: "pattern", pattern: patCfg };
  } else {
    face.items.push({
      id: uid("pat"),
      type: "pattern",
      label: labelName || patCfg.label || "花纹",
      layersRaw: [],
      meta: { kind: "pattern", pattern: patCfg },
      transform: defaultTf(),
      visible: true,
    });
  }
  // If user chose arch single frame, automatically suggest arch keepout if none set
  if (patCfg.motifId === "arch" && patCfg.mode === "single" && (!face.keepout || face.keepout.mode === "none")) {
    face.keepout = { mode: "arch" };
  }
  pushHistory();
  renderPatternUI();
  renderFaceItemsUI();
  draw2D();
  scheduleRegenerate(40);
}

function renderPatternUI() {
  if (!state.spec) return;
  const face = ensureFaceExtras(getFace());
  const pal = state.spec.palette || ["#1F2227", "#C99B3B"];
  const baseSlot = state.spec.slot_map?.base ?? 0;
  const hiSlot = highContrastSlot(baseSlot, pal);

  // 1. Field Partitions + Color Dots
  const fg = $("#fieldPartitionGrid");
  if (fg) {
    const curKind = face.field?.kind || "none";
    fg.innerHTML = FIELD_PARTITIONS.map((fp) =>
      `<button class="pill-btn ${curKind === fp.id ? "active" : ""}" data-fpart="${fp.id}" type="button">${fp.name}</button>`
    ).join("");
    fg.querySelectorAll("[data-fpart]").forEach((b) => {
      b.onclick = () => {
        const k = b.dataset.fpart;
        const curSlot = face.field?.slot !== undefined ? face.field.slot : hiSlot;
        face.field = k === "none" ? { kind: "none" } : { kind: k, slot: curSlot === baseSlot ? hiSlot : curSlot };
        pushHistory(); renderPatternUI(); draw2D(); scheduleRegenerate(40);
      };
    });
  }
  const fdots = $("#fieldColorDots");
  if (fdots) {
    const activeFieldSlot = face.field?.slot ?? hiSlot;
    fdots.innerHTML = pal.map((hex, i) =>
      `<button class="slot-dot-pick ${activeFieldSlot === i ? "active" : ""}" style="background:${hex}" data-fslot="${i}" title="${swatchName(hex)}" type="button"></button>`
    ).join("");
    fdots.querySelectorAll("[data-fslot]").forEach((b) => {
      b.onclick = () => {
        const ns = Number(b.dataset.fslot);
        if (!face.field || face.field.kind === "none") face.field = { kind: "split_v", slot: ns };
        else face.field.slot = ns;
        pushHistory(); renderPatternUI(); draw2D(); scheduleRegenerate(40);
      };
    });
  }

  // 2. Base Motif Cards (live mini-canvas previews)
  const activePatItem = getActivePatternItem();
  const pat = activePatItem?.meta?.pattern || null;
  const mg = $("#baseMotifGrid");
  if (mg) {
    mg.replaceChildren();
    for (const bm of BASE_MOTIFS) {
      const active = pat && pat.motifId === bm.id;
      const card = document.createElement("button");
      card.type = "button";
      card.className = `motif-card ${active ? "active" : ""}`;
      card.dataset.motif = bm.id;
      card.title = bm.desc;
      const cvs = document.createElement("canvas");
      cvs.width = 72; cvs.height = 56;
      const span = document.createElement("span");
      span.textContent = bm.name;
      card.append(cvs, span);
      drawMotifThumb(cvs, buildBaseMotifPaths(bm.id, bm.defaults), active ? "#1D4D42" : "#32423D");
      card.onclick = () => {
        const prevSlot = pat?.slot ?? hiSlot;
        const nextCfg = defaultPatternForMotif(bm.id, prevSlot === baseSlot ? hiSlot : prevSlot);
        applyPatternMotifToFace(nextCfg, bm.name);
      };
      mg.append(card);
    }
  }

  // 3. My Saved Motifs Library (Immutable Snapshot Apply)
  const savedMotifs = loadSavedMotifs();
  const myBar = $("#myMotifsBar"), myList = $("#myMotifsList");
  if (myBar && myList) {
    myBar.classList.toggle("hidden", savedMotifs.length === 0);
    myList.replaceChildren();
    for (const m of savedMotifs) {
      const isAct = pat && pat.motifId === "custom" && pat.savedMotifId === m.id;
      const chip = document.createElement("div");
      chip.className = `my-motif-chip ${isAct ? "active" : ""}`;
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "my-motif-apply";
      const cvs = document.createElement("canvas");
      cvs.width = 36; cvs.height = 36;
      drawMotifThumb(cvs, m.paths, "#1D4D42");
      const lbl = document.createElement("span");
      lbl.textContent = m.name;
      btn.append(cvs, lbl);
      btn.onclick = () => {
        const nextCfg = {
          ...(pat ? structuredClone(pat) : defaultPatternForMotif("leaf", hiSlot)),
          motifId: "custom",
          savedMotifId: m.id,
          label: m.name,
          motifPaths: JSON.parse(JSON.stringify(m.paths || [])),
          studioShapes: m.studioShapes ? JSON.parse(JSON.stringify(m.studioShapes)) : null,
        };
        applyPatternMotifToFace(nextCfg, m.name);
        toast(`已应用「${m.name}」（快照独立保存，后续修改库不影响本作品）`, 2600);
      };
      const del = document.createElement("button");
      del.type = "button";
      del.className = "my-motif-del";
      del.textContent = "×";
      del.title = "从我的纹样库移除";
      del.onclick = (e) => {
        e.stopPropagation();
        deleteCustomMotif(m.id);
        renderPatternUI();
        toast(`已移除「${m.name}」`);
      };
      chip.append(btn, del);
      myList.append(chip);
    }
  }

  // 4. Active Live Pattern Editor
  const box = $("#patternEditorBox");
  if (box) {
    box.classList.toggle("hidden", !pat);
    if (pat) {
      $("#activeMotifLabel").textContent = `当前单元 · ${pat.label || BASE_MOTIFS.find((b) => b.id === pat.motifId)?.name || "自造花样"}`;

      // Repeat modes
      const rg = $("#repeatModeGrid");
      if (rg) {
        rg.innerHTML = REPEAT_MODES.map((rm) =>
          `<button class="pill-btn ${pat.mode === rm.id ? "active" : ""}" data-rmode="${rm.id}" type="button">${rm.name}</button>`
        ).join("");
        rg.querySelectorAll("[data-rmode]").forEach((b) => {
          b.onclick = () => {
            pat.mode = b.dataset.rmode;
            if (pat.mode === "tile" && !pat.spacingMm) pat.spacingMm = 2.4;
            if (pat.mode === "tile" && pat.scale > 1.0) pat.scale = 0.8;
            if (pat.mode === "perimeter" && !pat.count) pat.count = 14;
            pushHistory(); renderPatternUI(); draw2D(); scheduleRegenerate(40);
          };
        });
      }

      const compiled = compilePatternItem(pat, state.spec,
        buildKeepoutLayer(face.keepout, state.spec, face.items, baseSlot, getItemCompiled),
        compileFieldPartition(face.field, state.spec, baseSlot, hiSlot));
      const info = compiled.metaInfo || {};

      const isCountMode = pat.mode === "perimeter" || pat.mode === "ring";
      const isTileMode = pat.mode === "tile";
      $("#patCountRow")?.classList.toggle("hidden", !isCountMode);
      $("#patSpacingRow")?.classList.toggle("hidden", !isTileMode);
      $("#patTileAngleRow")?.classList.toggle("hidden", !isTileMode);
      $("#patOrientWrap")?.classList.toggle("hidden", !isCountMode);

      const rngCount = $("#rngPatCount");
      if (rngCount && isCountMode) {
        rngCount.max = String(Math.max(8, Math.min(28, info.safeMaxCount || 24)));
        rngCount.value = String(Math.min(Number(pat.count || 12), Number(rngCount.max)));
        $("#valPatCount").textContent = rngCount.value;
      }
      if ($("#rngPatSpacing") && isTileMode) {
        $("#rngPatSpacing").value = String(pat.spacingMm ?? 2.2);
        $("#valPatSpacing").textContent = Number(pat.spacingMm ?? 2.2).toFixed(1);
      }
      if ($("#rngPatScale")) {
        $("#rngPatScale").value = String(pat.scale ?? 1.0);
        $("#valPatScale").textContent = `${Math.round((pat.scale ?? 1.0) * 100)}%`;
      }
      if ($("#rngPatAngle")) {
        $("#rngPatAngle").value = String(pat.angleDeg ?? 0);
        $("#valPatAngle").textContent = `${Math.round(pat.angleDeg ?? 0)}°`;
      }
      if ($("#rngPatTileAngle") && isTileMode) {
        $("#rngPatTileAngle").value = String(pat.tileAngleDeg ?? 0);
        $("#valPatTileAngle").textContent = `${Math.round(pat.tileAngleDeg ?? 0)}°`;
      }
      if ($("#selPatMirror")) $("#selPatMirror").value = pat.mirror || "none";
      if ($("#selPatOrient")) $("#selPatOrient").value = pat.orientation || "tangent";

      // Motif-specific parametric shape controls
      const spWrap = $("#motifShapeParams");
      if (spWrap) {
        spWrap.replaceChildren();
        const mp = pat.motifParams || (pat.motifParams = {});
        const addToggle = (label, checked, onChange) => {
          const lb = document.createElement("label");
          lb.className = "mini-chk";
          const inp = document.createElement("input");
          inp.type = "checkbox"; inp.checked = Boolean(checked);
          inp.onchange = () => { onChange(inp.checked); pushHistory(); renderPatternUI(); draw2D(); scheduleRegenerate(40); };
          lb.append(inp, document.createTextNode(label));
          spWrap.append(lb);
        };
        const addSelect = (label, opts, val, onChange) => {
          const lb = document.createElement("label");
          lb.className = "mini-field";
          lb.innerHTML = `<span>${label}</span>`;
          const sel = document.createElement("select");
          sel.className = "mini-select";
          for (const [v, t] of opts) sel.add(new Option(t, v));
          sel.value = String(val);
          sel.onchange = () => { onChange(sel.value); pushHistory(); renderPatternUI(); draw2D(); scheduleRegenerate(40); };
          lb.append(sel);
          spWrap.append(lb);
        };
        if (pat.motifId === "leaf") {
          addSelect("叶形", [["2.0", "修长"], ["2.5", "均衡"], ["3.4", "饱满"]], String(mp.widthMm ?? 2.5), (v) => { mp.widthMm = parseFloat(v); });
          addToggle("叶脉镂空", Boolean(mp.vein), (v) => { mp.vein = v; if (v && (mp.widthMm ?? 2.5) < 3.1) mp.widthMm = 3.2; });
        } else if (pat.motifId === "zigzag") {
          addSelect("峰数", [["1", "单峰"], ["2", "双峰"], ["3", "三峰"]], String(mp.peaks ?? 2), (v) => { mp.peaks = parseInt(v, 10); });
          addToggle("实心山峰", Boolean(mp.closed), (v) => { mp.closed = v; });
        } else if (pat.motifId === "arch") {
          addToggle("实心徽章底", Boolean(mp.filled), (v) => { mp.filled = v; });
        }
      }

      // Pattern color dots
      const pdots = $("#patColorDots");
      if (pdots) {
        pdots.innerHTML = pal.map((hex, i) =>
          `<button class="slot-dot-pick ${(pat.slot ?? 1) === i ? "active" : ""}" style="background:${hex}" data-pslot="${i}" title="${swatchName(hex)}" type="button"></button>`
        ).join("");
        pdots.querySelectorAll("[data-pslot]").forEach((b) => {
          b.onclick = () => {
            pat.slot = Number(b.dataset.pslot);
            pushHistory(); renderPatternUI(); draw2D(); scheduleRegenerate(40);
          };
        });
      }

      // Single-instance unlink toggle (12 o'clock #0 instance)
      const topBtn = $("#btnToggleTopInst");
      if (topBtn) {
        const isHidden0 = Array.isArray(pat.hiddenInstances) && pat.hiddenInstances.includes(0);
        topBtn.classList.toggle("active", isHidden0);
        topBtn.textContent = isHidden0 ? "恢复 12 点首件" : "隐藏 12 点首件";
      }

      // Guard / perimeter readout
      const guard = $("#patGuardNote");
      if (guard) {
        const msgs = [];
        if (info.clamped) msgs.push(`当前周长 ${info.perimeterMm} mm，为防相邻粘连已自动限为 ${info.safeMaxCount} 份`);
        else if (isCountMode && info.perimeterMm) msgs.push(`沿真实轮廓等距排布 ${info.instanceCount} 件（周长 ${info.perimeterMm} mm）`);
        else if (isTileMode) msgs.push(`平铺 ${info.instanceCount} 件 · 已随外形自动裁切`);
        if (state.spec.hole_style === "inner_hole") msgs.push("已自动避开顶部穿孔");
        guard.textContent = msgs.join(" · ");
        guard.classList.toggle("hidden", !msgs.length);
      }
    }
  }

  // 5. Keepout Window Mode
  const kg = $("#keepoutModeGrid");
  if (kg) {
    const curK = face.keepout?.mode || "auto";
    kg.innerHTML = KEEPOUT_MODES.map((km) =>
      `<button class="pill-btn ${curK === km.id ? "active" : ""}" data-kmode="${km.id}" type="button">${km.name}</button>`
    ).join("");
    kg.querySelectorAll("[data-kmode]").forEach((b) => {
      b.onclick = () => {
        face.keepout = { ...(face.keepout || {}), mode: b.dataset.kmode };
        pushHistory(); renderPatternUI(); draw2D(); scheduleRegenerate(40);
      };
    });
  }

  // 6. Classic Rim Borders quick grid (inside collapsed <details>)
  const bg = $("#patternBorderGrid");
  if (bg) {
    bg.innerHTML = BORDERS.map((bd) =>
      `<button class="pill-btn ${state.spec.rim_style === bd.rim && state.spec.rim_count === bd.rimCount ? "active" : ""}" data-brim="${bd.rim}" data-bcnt="${bd.rimCount}" type="button">${bd.name}</button>`
    ).join("");
    bg.querySelectorAll("[data-brim]").forEach((b) => {
      b.onclick = () => {
        state.spec.rim_style = b.dataset.brim;
        state.spec.rim_count = Number(b.dataset.bcnt);
        if (["checker", "capsules", "diamonds", "chevrons"].includes(state.spec.rim_style)) state.spec.inner_ring_style = "none";
        state.activeTemplate = "custom";
        pushHistory(); renderPatternUI(); renderStep1UI(); draw2D(); scheduleRegenerate(50);
      };
    });
  }
}

function bindPatternStudio() {
  const withPat = (fn, delay = 40, commit = false) => {
    const pat = getActivePatternItem()?.meta?.pattern;
    if (!pat) return;
    fn(pat);
    if (commit) pushHistory();
    renderPatternUI();
    draw2D();
    scheduleRegenerate(delay);
  };

  const bindRange = (id, key, valId, fmt) => {
    const el = $(id);
    if (!el) return;
    el.oninput = () => {
      const v = parseFloat(el.value);
      if ($(valId)) $(valId).textContent = fmt(v);
      withPat((p) => { p[key] = v; }, 80, false);
    };
    el.onchange = () => pushHistory();
  };
  bindRange("#rngPatCount", "count", "#valPatCount", (v) => String(Math.round(v)));
  bindRange("#rngPatSpacing", "spacingMm", "#valPatSpacing", (v) => v.toFixed(1));
  bindRange("#rngPatScale", "scale", "#valPatScale", (v) => `${Math.round(v * 100)}%`);
  bindRange("#rngPatAngle", "angleDeg", "#valPatAngle", (v) => `${Math.round(v)}°`);
  bindRange("#rngPatTileAngle", "tileAngleDeg", "#valPatTileAngle", (v) => `${Math.round(v)}°`);

  if ($("#selPatMirror")) {
    $("#selPatMirror").onchange = (e) => withPat((p) => { p.mirror = e.target.value; }, 40, true);
  }
  if ($("#selPatOrient")) {
    $("#selPatOrient").onchange = (e) => withPat((p) => { p.orientation = e.target.value; }, 40, true);
  }
  if ($("#btnToggleTopInst")) {
    $("#btnToggleTopInst").onclick = () => withPat((p) => {
      const list = Array.isArray(p.hiddenInstances) ? [...p.hiddenInstances] : [];
      const idx = list.indexOf(0);
      if (idx >= 0) list.splice(idx, 1);
      else list.push(0);
      p.hiddenInstances = list;
    }, 40, true);
  }
  if ($("#btnRemovePattern")) {
    $("#btnRemovePattern").onclick = () => {
      const face = getFace();
      face.items = face.items.filter((x) => x.type !== "pattern");
      pushHistory(); renderPatternUI(); renderFaceItemsUI(); draw2D(); scheduleRegenerate(40);
      toast("已移除活花纹");
    };
  }
  if ($("#btnSaveActiveMotif")) {
    $("#btnSaveActiveMotif").onclick = () => {
      const pat = getActivePatternItem()?.meta?.pattern;
      if (!pat) return;
      const paths = pat.motifId === "custom" && pat.motifPaths?.length
        ? pat.motifPaths
        : buildBaseMotifPaths(pat.motifId || "leaf", pat.motifParams || {});
      const baseName = pat.label || BASE_MOTIFS.find((b) => b.id === pat.motifId)?.name || "我的纹样";
      const saved = saveCustomMotif({
        name: `${baseName}·定制`,
        paths,
        studioShapes: pat.studioShapes || null,
      });
      renderPatternUI();
      toast(`已存入我的纹样库：「${saved.name}」`);
    };
  }
}

/* ---- "做自己的花样" Motif Studio Dialog ---- */
function normalizePathsToMm(paths, targetMm = 9.5) {
  let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity;
  for (const p of paths || []) {
    for (const [x, y] of p.outer || []) {
      if (x < minX) minX = x; if (x > maxX) maxX = x;
      if (y < minY) minY = y; if (y > maxY) maxY = y;
    }
  }
  if (!isFinite(minX)) return [];
  const bw = Math.max(0.5, maxX - minX), bh = Math.max(0.5, maxY - minY);
  const sc = targetMm / Math.max(bw, bh);
  const cx = (minX + maxX) * 0.5, cy = (minY + maxY) * 0.5;
  return paths.map((p) => ({
    outer: (p.outer || []).map(([x, y]) => [+((x - cx) * sc).toFixed(3), +((y - cy) * sc).toFixed(3)]),
    holes: (p.holes || []).map((h) => h.map(([x, y]) => [+((x - cx) * sc).toFixed(3), +((y - cy) * sc).toFixed(3)])),
  }));
}

function bindMotifStudioDialog() {
  const dlg = $("#motifStudioDialog");
  const cvs = $("#motifStudioCanvas");
  if (!dlg || !cvs) return;

  const KIND_NAMES = { leaf: "单叶", zigzag: "折线", arch: "拱门", circle: "圆", rect: "方块", diamond: "菱形", triangle: "三角", custom: "提取图形" };
  let shapes = [];
  let selId = null;

  const selShape = () => shapes.find((s) => s.id === selId) || null;

  function renderStudioCanvas() {
    const ctx = cvs.getContext("2d");
    const W = cvs.width, H = cvs.height;
    const spanMm = 16;
    const pxPerMm = W / spanMm;
    ctx.clearRect(0, 0, W, H);
    ctx.fillStyle = "#F8F6F1";
    ctx.fillRect(0, 0, W, H);

    // 1mm grid
    ctx.strokeStyle = "rgba(29, 77, 66, 0.08)";
    ctx.lineWidth = 1;
    for (let mm = -7; mm <= 7; mm++) {
      const p = (mm + 8) * pxPerMm;
      ctx.beginPath(); ctx.moveTo(p, 0); ctx.lineTo(p, H); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(0, p); ctx.lineTo(W, p); ctx.stroke();
    }
    // Center axes
    ctx.strokeStyle = "rgba(181, 134, 42, 0.35)";
    ctx.beginPath(); ctx.moveTo(W * 0.5, 0); ctx.lineTo(W * 0.5, H); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(0, H * 0.5); ctx.lineTo(W, H * 0.5); ctx.stroke();

    // Render compiled positive + cut geometry
    const compiled = compileMotifStudioShapes(shapes);
    ctx.save();
    ctx.translate(W * 0.5, H * 0.5);
    ctx.fillStyle = "#1D4D42";
    ctx.beginPath();
    for (const p of compiled) {
      const trace = (ring) => {
        if (!ring || ring.length < 3) return;
        ctx.moveTo(ring[0][0] * pxPerMm, -ring[0][1] * pxPerMm);
        for (let i = 1; i < ring.length; i++) ctx.lineTo(ring[i][0] * pxPerMm, -ring[i][1] * pxPerMm);
        ctx.closePath();
      };
      trace(p.outer);
      for (const h of p.holes || []) trace(h);
    }
    ctx.fill("evenodd");

    // Highlight selected shape crosshair
    const s = selShape();
    if (s) {
      ctx.strokeStyle = "#C99B3B";
      ctx.lineWidth = 1.6;
      const sx = (s.x || 0) * pxPerMm, sy = -(s.y || 0) * pxPerMm;
      ctx.beginPath();
      ctx.arc(sx, sy, 5, 0, Math.PI * 2);
      ctx.stroke();
    }
    ctx.restore();
  }

  function renderStudioList() {
    const listEl = $("#motifShapeList");
    listEl.replaceChildren();
    for (const s of shapes) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = `ms-shape-chip ${s.id === selId ? "active" : ""}`;
      btn.textContent = `${s.name || KIND_NAMES[s.kind] || s.kind}${s.op === "cut" ? " (挖空)" : ""}${s.mirrorX ? " ⇄" : ""}`;
      btn.onclick = () => { selId = s.id; syncStudioUI(); };
      listEl.append(btn);
    }
    const insp = $("#motifShapeInspector");
    const s = selShape();
    insp.classList.toggle("hidden", !s);
    if (s) {
      $("#chkMsMirror").checked = Boolean(s.mirrorX);
      $("#chkMsCut").checked = s.op === "cut";
      $("#rngMsX").value = String(s.x || 0); $("#valMsX").textContent = `${Number(s.x || 0).toFixed(1)}`;
      $("#rngMsY").value = String(s.y || 0); $("#valMsY").textContent = `${Number(s.y || 0).toFixed(1)}`;
      $("#rngMsScale").value = String(s.scale || 1); $("#valMsScale").textContent = `${Math.round((s.scale || 1) * 100)}%`;
      $("#rngMsRot").value = String(s.rotateDeg || 0); $("#valMsRot").textContent = `${Math.round(s.rotateDeg || 0)}°`;
    }
  }

  function syncStudioUI() {
    renderStudioList();
    renderStudioCanvas();
  }

  function openStudio() {
    const pat = getActivePatternItem()?.meta?.pattern;
    if (pat && Array.isArray(pat.studioShapes) && pat.studioShapes.length) {
      shapes = JSON.parse(JSON.stringify(pat.studioShapes));
      $("#motifNameInput").value = pat.label || "我的花样";
    } else {
      shapes = [
        { id: uid("ms"), kind: "leaf", name: "单叶", x: -1.8, y: 0, scale: 0.9, rotateDeg: 22, mirrorX: true, op: "add", params: { lengthMm: 5.4, widthMm: 2.5, curve: 0.14 } },
      ];
      $("#motifNameInput").value = "双叶芽";
    }
    selId = shapes[0]?.id || null;
    syncStudioUI();
    dlg.showModal();
  }

  $("#btnOpenMotifStudio").onclick = openStudio;

  $$("#motifAddBar [data-add-shape]").forEach((b) => {
    b.onclick = () => {
      const kind = b.dataset.addShape;
      const item = { id: uid("ms"), kind, name: KIND_NAMES[kind] || kind, x: 0, y: 0, scale: kind === "arch" ? 0.45 : 0.9, rotateDeg: 0, mirrorX: false, op: "add" };
      shapes.push(item);
      selId = item.id;
      syncStudioUI();
    };
  });

  $("#chkMsMirror").onchange = (e) => { const s = selShape(); if (s) { s.mirrorX = e.target.checked; if (s.mirrorX && Math.abs(s.x) < 0.2) s.x = -1.5; syncStudioUI(); } };
  $("#chkMsCut").onchange = (e) => { const s = selShape(); if (s) { s.op = e.target.checked ? "cut" : "add"; syncStudioUI(); } };
  $("#btnMsDup").onclick = () => {
    const s = selShape();
    if (!s) return;
    const copy = structuredClone(s);
    copy.id = uid("ms"); copy.y = +(Math.min(5.5, (copy.y || 0) + 1.5)).toFixed(1);
    shapes.push(copy); selId = copy.id; syncStudioUI();
  };
  $("#btnMsDel").onclick = () => {
    if (!selId) return;
    shapes = shapes.filter((s) => s.id !== selId);
    selId = shapes[shapes.length - 1]?.id || null;
    syncStudioUI();
  };

  const bindMsRange = (id, key, valId, fmt) => {
    $(id).oninput = (e) => {
      const s = selShape(); if (!s) return;
      s[key] = parseFloat(e.target.value);
      $(valId).textContent = fmt(s[key]);
      renderStudioCanvas();
    };
  };
  bindMsRange("#rngMsX", "x", "#valMsX", (v) => v.toFixed(1));
  bindMsRange("#rngMsY", "y", "#valMsY", (v) => v.toFixed(1));
  bindMsRange("#rngMsScale", "scale", "#valMsScale", (v) => `${Math.round(v * 100)}%`);
  bindMsRange("#rngMsRot", "rotateDeg", "#valMsRot", (v) => `${Math.round(v)}°`);

  // Drag selected shape directly on the 16x16mm mini-canvas
  let dragging = false;
  cvs.addEventListener("pointerdown", (e) => {
    const s = selShape(); if (!s) return;
    dragging = true; cvs.setPointerCapture(e.pointerId);
    const r = cvs.getBoundingClientRect();
    s.x = +Math.max(-5.5, Math.min(5.5, ((e.clientX - r.left) / r.width - 0.5) * 16)).toFixed(1);
    s.y = +Math.max(-5.5, Math.min(5.5, (0.5 - (e.clientY - r.top) / r.height) * 16)).toFixed(1);
    syncStudioUI();
  });
  cvs.addEventListener("pointermove", (e) => {
    if (!dragging) return;
    const s = selShape(); if (!s) return;
    const r = cvs.getBoundingClientRect();
    s.x = +Math.max(-5.5, Math.min(5.5, ((e.clientX - r.left) / r.width - 0.5) * 16)).toFixed(1);
    s.y = +Math.max(-5.5, Math.min(5.5, (0.5 - (e.clientY - r.top) / r.height) * 16)).toFixed(1);
    syncStudioUI();
  });
  cvs.addEventListener("pointerup", () => { dragging = false; });

  // Extract from current face icon/image
  $("#btnMotifExtract").onclick = () => {
    const face = getFace();
    const src = getSelectedItem() || face.items.find((x) => x.visible !== false && (x.type === "icon" || x.type === "image"));
    if (!src || !src.layersRaw?.length) return toast("当前面还没有可提取的图标或图片");
    const rawPaths = src.layersRaw.flatMap((lr) => lr.paths || []);
    const norm = normalizePathsToMm(rawPaths, 8.5);
    if (!norm.length) return toast("未能提取有效轮廓");
    const item = { id: uid("ms"), kind: "custom", name: src.label || "提取图形", paths: norm, x: 0, y: 0, scale: 1.0, rotateDeg: 0, mirrorX: false, op: "add" };
    shapes = [item];
    selId = item.id;
    $("#motifNameInput").value = `${(src.label || "图案").slice(0, 8)}花样`;
    syncStudioUI();
    toast("已从当前图案提取为原始花样单元！");
  };

  // Import monochrome PNG/SVG directly into Motif Studio
  $("#btnMotifImport").onclick = () => $("#motifFileInput").click();
  $("#motifFileInput").onchange = async (e) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    try {
      const url = await new Promise((res, rej) => { const fr = new FileReader(); fr.onload = () => res(fr.result); fr.onerror = rej; fr.readAsDataURL(file); });
      const { imageData } = await loadImageToCanvas(url, 512);
      const vec = vectorizeImageData(imageData, { mode: "silhouette", removeBg: true, maxColors: 2, targetMm: 9.0 });
      const allPaths = (vec.layers || []).flatMap((lr) => lr.paths || []);
      const norm = normalizePathsToMm(allPaths, 8.5);
      if (!norm.length) return toast("未识别出清晰图形，请用高对比单色图或 SVG");
      const baseName = file.name.replace(/\.[^.]+$/, "").slice(0, 10) || "导入花样";
      const item = { id: uid("ms"), kind: "custom", name: baseName, paths: norm, x: 0, y: 0, scale: 1.0, rotateDeg: 0, mirrorX: false, op: "add" };
      shapes = [item];
      selId = item.id;
      $("#motifNameInput").value = baseName;
      syncStudioUI();
      toast(`已导入「${baseName}」为可重复花样单元！`);
    } catch {
      toast("图片解析失败，请换一张单色 PNG 或 SVG");
    }
  };

  // Save immutable snapshot to "我的纹样" & apply immediately to active face!
  $("#btnSaveMotifStudio").onclick = () => {
    const paths = compileMotifStudioShapes(shapes);
    if (!paths.length) return toast("请至少添加一个正向形状");
    const name = ($("#motifNameInput").value || "").trim() || "我的花样";
    const saved = saveCustomMotif({ name, paths, studioShapes: shapes });
    const pal = state.spec.palette || ["#1F2227", "#C99B3B"];
    const hiSlot = highContrastSlot(state.spec.slot_map?.base ?? 0, pal);
    const prevPat = getActivePatternItem()?.meta?.pattern;
    const nextCfg = {
      ...(prevPat ? structuredClone(prevPat) : defaultPatternForMotif("leaf", hiSlot)),
      motifId: "custom",
      savedMotifId: saved.id,
      label: saved.name,
      motifPaths: JSON.parse(JSON.stringify(saved.paths)),
      studioShapes: JSON.parse(JSON.stringify(shapes)),
    };
    dlg.close();
    applyPatternMotifToFace(nextCfg, saved.name);
    toast(`已保存「${saved.name}」到我的纹样库并应用到当前面！`, 3000);
  };
}

/* ---- Dual-Intent 6-Candidate Inspiration Strip ---- */
function closeInspirationStrip() {
  $("#inspirationStrip")?.classList.add("hidden");
}

async function buildPreviewFaceForCandidate(cand, previewSpec) {
  const curFace = ensureFaceExtras(getFace());
  const pal = cand.specPatch.palette;
  const baseSlot = cand.specPatch.slot_map?.base ?? 0;
  const hiSlot = highContrastSlot(baseSlot, pal);

  // Foreground items: keep user content when lockContent=true, otherwise show sample composition
  let fgItems = [];
  if (cand.lockContent) {
    fgItems = curFace.items
      .filter((x) => x.visible !== false && x.type !== "pattern")
      .map((it) => {
        const copy = structuredClone(it);
        if (copy.type === "image") {
          // Keep user's uploaded image colors if palette locked, else map to nearest slot cleanly
          for (const lr of copy.layersRaw || []) lr.slot = Math.min(pal.length - 1, lr.slot);
        } else if (copy.type === "qr" || copy.type === "text") {
          for (const lr of copy.layersRaw || []) lr.slot = hiSlot;
        } else {
          for (const lr of copy.layersRaw || []) {
            lr.slot = Math.min(pal.length - 1, lr.slot);
            if (pal[lr.slot] === pal[baseSlot]) lr.slot = hiSlot;
          }
        }
        return copy;
      });
  } else if (cand.sampleContent) {
    if (cand.sampleContent.icon) {
      fgItems.push(makeIconItem(cand.sampleContent.icon, hiSlot));
    }
    if (cand.sampleContent.text) {
      const text = await addTextItem(state.activeFace, cand.sampleContent.text, "straight", {
        fontId: "harmony", slot: hiSlot, allowWasmLazy: false, detached: true, fieldRole: "",
      });
      if (!text) throw new Error("无法生成灵感文字");
      fgItems.push(text);
    }
    if (fgItems.length === 2) autoArrangeFace(state.activeFace, { items: fgItems }, previewSpec);
  }

  const items = [...fgItems];
  if (cand.pattern) {
    items.push({
      id: "preview_pat",
      type: "pattern",
      label: "花纹",
      layersRaw: [],
      meta: { kind: "pattern", pattern: cand.pattern },
      transform: defaultTf(),
      visible: true,
    });
  }
  return { items, selectedId: null, field: cand.field || { kind: "none" }, keepout: cand.keepout || { mode: "auto" } };
}

function applyInspirationCandidate(cand, previewFace) {
  if (!cand) return;
  const sp = cand.specPatch;
  const oldPal = [...state.spec.palette];
  const paletteLocked = cand.intent === "around" && Boolean(state.inspLocks.palette);
  const newPal = paletteLocked ? [...oldPal] : [...sp.palette];
  const baseSlot = sp.slot_map?.base ?? 0;
  const hiSlot = highContrastSlot(baseSlot, newPal);

  // Preserve uploaded image colors when in "around" mode and palette was NOT locked!
  const imgLayers = cand.lockContent && !paletteLocked
    ? Object.values(state.faces).flatMap((f) => (f.items || []).filter((it) => it.type === "image").flatMap((it) => it.layersRaw || []))
    : [];
  for (const lr of imgLayers) {
    const origHex = oldPal[lr.slot];
    if (!origHex) continue;
    let idx = newPal.findIndex((c) => c.toUpperCase() === origHex.toUpperCase());
    if (idx < 0 && newPal.length < 8) idx = newPal.push(origHex) - 1;
    if (idx < 0) idx = nearestSlot(origHex, newPal);
    lr.slot = idx;
  }

  Object.assign(state.spec, {
    outline: sp.outline,
    rim_style: sp.rim_style,
    rim_count: sp.rim_count,
    inner_ring_style: sp.inner_ring_style,
    palette: newPal,
    slot_map: { ...state.spec.slot_map, ...sp.slot_map },
  });
  state.activeTemplate = "custom";

  const face = ensureFaceExtras(getFace());
  face.field = structuredClone(cand.field || { kind: "none" });
  face.keepout = structuredClone(cand.keepout || { mode: "auto" });

  // Update pattern item without touching foreground items when lockContent=true
  face.items = face.items.filter((x) => x.type !== "pattern");
  if (!cand.lockContent) {
    face.items = structuredClone(previewFace.items.filter(it => it.type !== "pattern"));
    face.selectedId = null;
  } else {
    // Re-ensure contrast for non-image foreground elements (text/QR/icons)
    for (const it of face.items) {
      if (it.type === "image") continue;
      for (const lr of it.layersRaw || []) {
        lr.slot = Math.min(newPal.length - 1, lr.slot);
        if (it.type === "text" || it.type === "qr" || newPal[lr.slot] === newPal[baseSlot]) lr.slot = hiSlot;
      }
    }
  }

  if (cand.pattern) {
    face.items.push({
      id: uid("pat"),
      type: "pattern",
      label: BASE_MOTIFS.find((b) => b.id === cand.pattern.motifId)?.name || "活花纹",
      layersRaw: [],
      meta: { kind: "pattern", pattern: structuredClone(cand.pattern) },
      transform: defaultTf(),
      visible: true,
    });
  }

  pushHistory();
  syncAllUI();
  set3DCam("iso");
  scheduleRegenerate(30);
  toast(`已切换灵感：${cand.title}（可按 Ctrl+Z 撤销）`);
}

function fitsInspiration(face, spec) {
  const hole = getInnerHoleInfo(spec);
  const r = spec.diameter_mm / 2;
  const safe = r - spec.rim_width_mm + (spec.outline === "circle" ? -.8 : 1);
  const halfW = spec.outline === "plaque" ? frameWidth(spec) / 2 - spec.rim_width_mm - .8 : safe;
  for (const it of face.items) {
    if (it.type === "pattern" || it.visible === false) continue;
    for (const layer of getItemCompiled(it, spec)) for (const path of layer.paths) {
      for (const [x,y] of path.outer) {
        if (hole && Math.hypot(x-hole.x, y-hole.y) < hole.keepoutR) return false;
        if (spec.outline === "plaque" || spec.outline === "square") {
          if (Math.abs(x) > halfW || Math.abs(y) > safe) return false;
        } else if (Math.hypot(x,y) > safe) return false;
      }
    }
  }
  return true;
}

function renderInspirationCards(batch) {
  const wrap = $("#inspirationCards");
  if (!wrap) return;
  wrap.replaceChildren();
  const cands = batch?.candidates || [];
  if (!cands.length) {
    wrap.innerHTML = `<div class="insp-empty">当前锁定项过多，请放开 1 项锁定后再换一批</div>`;
    return;
  }
  for (const cand of cands) {
    const card = document.createElement("button");
    card.type = "button";
    card.className = "insp-card";
    card.title = `${cand.title} · ${cand.desc}`;
    const cvs = document.createElement("canvas");
    cvs.width = 128; cvs.height = 128;
    const previewSpec = { ...state.spec, ...cand.specPatch };
    card.disabled = true;
    buildPreviewFaceForCandidate(cand, previewSpec).then(previewFace => {
      if (!card.isConnected) return;
      if (!fitsInspiration(previewFace, previewSpec)) {
        card.remove();
        if (!wrap.childElementCount) wrap.textContent = "没有足够留白的款式，请缩小图案或换一批";
        return;
      }
      drawChipOnCanvas(cvs, state.activeFace, 128, previewSpec, previewFace);
      card.onclick = () => {
        applyInspirationCandidate(cand, previewFace);
        closeInspirationStrip();
      };
      card.disabled = false;
    }).catch(() => { card.remove(); if (!wrap.childElementCount) wrap.textContent = "预览失败，请换一批"; });
    const title = document.createElement("strong");
    title.textContent = cand.familyName;
    const sub = document.createElement("small");
    sub.textContent = cand.desc;
    card.append(cvs, title, sub);
    wrap.append(card);
  }
  $("#btnInspPrev")?.classList.toggle("hidden", state.inspHistory.length <= 1);
}

function refreshInspirationBatch(pushToHist = true) {
  const batch = generateInspirationBatch({
    intent: state.inspIntent,
    currentSpec: state.spec,
    currentFace: ensureFaceExtras(getFace()),
    palettes: state.presets?.classic_palettes || [],
    locks: state.inspLocks,
    seenSigs: state.inspSeen,
    maxCount: 6,
  });
  if (pushToHist) {
    state.inspHistory.push(batch);
    if (state.inspHistory.length > 10) state.inspHistory.shift();
  }
  renderInspirationCards(batch);
}

function syncInspirationControlsUI() {
  $$("#inspIntentTabs [data-intent]").forEach((b) => b.classList.toggle("active", b.dataset.intent === state.inspIntent));
  $("#inspLockChips")?.classList.toggle("hidden", state.inspIntent !== "around");
  $$("#inspLockChips [data-lock]").forEach((b) => {
    const on = Boolean(state.inspLocks[b.dataset.lock]);
    b.classList.toggle("active", on);
    b.setAttribute("aria-pressed", String(on));
  });
}

function openInspirationStrip(intent = "around") {
  if (matchMedia("(max-width: 860px)").matches) $("#btnCloseSidePanel").click();
  state.inspIntent = intent;
  const curFace = ensureFaceExtras(getFace());
  const hasProtected = curFace.items.some((x) => x.visible !== false && (x.type === "image" || x.type === "qr" || x.meta?.fieldRole));
  if (intent === "around" && hasProtected) state.inspLocks.content = true;
  $("#inspirationStrip")?.classList.remove("hidden");
  syncInspirationControlsUI();
  refreshInspirationBatch(true);
}

function bindInspirationStrip() {
  $$("#inspIntentTabs [data-intent]").forEach((b) => {
    b.onclick = () => {
      state.inspIntent = b.dataset.intent;
      syncInspirationControlsUI();
      refreshInspirationBatch(true);
    };
  });
  $$("#inspLockChips [data-lock]").forEach((b) => {
    b.onclick = () => {
      const k = b.dataset.lock;
      state.inspLocks[k] = !state.inspLocks[k];
      syncInspirationControlsUI();
      refreshInspirationBatch(true);
    };
  });
  if ($("#btnInspRefresh")) $("#btnInspRefresh").onclick = () => refreshInspirationBatch(true);
  if ($("#btnInspPrev")) {
    $("#btnInspPrev").onclick = () => {
      if (state.inspHistory.length <= 1) return;
      state.inspHistory.pop();
      renderInspirationCards(state.inspHistory[state.inspHistory.length - 1]);
    };
  }
  if ($("#btnInspClose")) $("#btnInspClose").onclick = closeInspirationStrip;
}

async function init() {
  const pill = $("#wasmStatusPill");
  const statusTxt = $("#wasmStatusText");
  const fill = $("#wasmProgressFill");
  const setStatus = (msg, pct) => {
    if (!pill) return;
    if (pct >= 100) {
      pill.classList.add("hidden");
      return;
    }
    const clamped = Math.max(8, Math.min(99, Number(pct) || 12));
    if (statusTxt) {
      statusTxt.textContent = pct
        ? `首次加载 3D 引擎 ${clamped}% · 现已可自由选款`
        : msg;
    }
    if (fill) fill.style.width = `${clamped}%`;
    pill.classList.remove("hidden");
  };

  const mode = await initBackend(setStatus);
  if (mode === "wasm" && !isWasmReady()) setStatus("首次加载 3D 引擎...", 12);

  state.presets = await apiPresets();
  state.spec = structuredClone(state.presets.default_spec);
  bindEvents();
  bind2DInteractions();
  ensureViewer3D();

  // Check for incoming shared design link (#r=...) first!
  if (location.hash.startsWith("#r=")) {
    try {
      await applySharedHash(location.hash.slice(3));
      const snap = JSON.stringify(designRecipe());
      state.history = [snap]; state.histIdx = 0;
      syncUndoBtns(); syncAllUI(); gotoStep(1); set3DCam("iso"); scheduleRegenerate(40);
      toast("已加载分享的同款筹码设计，可直接修改或打印！", 3200);
      return;
    } catch {
      toast("分享链接无效或已截断，已加载默认款式", 2800);
    }
  }

  // Restore autosave if present, otherwise load Classic 6-Segment template
  let saved = localStorage.getItem(AUTOSAVE_KEY);
  if (saved === "draft") saved = await projectData("recipes", "draft").catch(() => null);
  if (saved) {
    try {
      const obj = JSON.parse(saved);
      if (obj.spec && obj.faces) {
        loadRecipe(obj);
        state.hasDraft = true;
        let separatedQr = false;
        for (const fk of ["front", "back"]) {
          const f = getFace(fk);
          if (f.items.some((x) => x.visible !== false && x.type === "qr") && f.items.filter((x) => x.visible !== false && x.type !== "pattern").length > 1) {
            if (fixQrFaceAuto(fk)) separatedQr = true;
          }
        }
        const snap = separatedQr ? JSON.stringify(designRecipe()) : saved;
        state.history = [snap]; state.histIdx = 0;
        if (separatedQr) autosave(snap);
        syncUndoBtns(); syncAllUI(); enterLanding(); scheduleRegenerate(40);
        if (separatedQr) toast("检测到旧草稿中图标遮挡了二维码，已自动分开放到正反两面", 3600);
        return;
      }
    } catch {}
  }
  state.hasDraft = false;
  await applyTemplate("classic_seg");
  if (state.activeTemplate === "classic_seg" && document.body.classList.contains("landing-mode")) enterLanding();
}

init().catch((err) => {
  console.error(err);
  toast("后台服务未启动，请双击「启动筹码工坊.bat」");
});
