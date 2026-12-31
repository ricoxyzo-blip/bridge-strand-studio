import { exportRecipe } from "./i18n.js";
/**
 * Dual-mode backend adapter for Chip Studio V4.
 * - Local Python server mode (http://127.0.0.1:8770/ -> /api/health returns 200)
 * - Static GitHub Pages WASM mode (Pyodide Worker -> zero server required!)
 *
 * Also embeds instant preset defaults so the 2D felt tabletop UI paints at millisecond 0
 * while Pyodide warms up in the background.
 */

let mode = "unknown"; // "server" | "wasm"
let worker = null;
let wasmReady = false;
let msgId = 0;
const pending = new Map();
let progressCb = null;
let genInFlight = false;
let genQueued = null;

// Instant presets mirror (synced identically with server.py /api/presets)
export const STATIC_PRESETS_FALLBACK = {
  default_palette: ["#1F2227", "#C99B3B"],
  elegoo_swatches: [
    { id: "ivory_white", name: "象牙白", hex: "#F4F2EC", finish: "matte" },
    { id: "obsidian_black", name: "曜石黑", hex: "#1F2227", finish: "matte" },
    { id: "brass_gold", name: "黄铜金", hex: "#C99B3B", finish: "silk" },
    { id: "china_red", name: "中国红", hex: "#B83333", finish: "matte" },
    { id: "felt_green", name: "复古绿", hex: "#1A5A49", finish: "matte" },
    { id: "royal_blue", name: "藏蓝", hex: "#224B8A", finish: "matte" },
    { id: "maker_orange", name: "活力橙", hex: "#E06A26", finish: "matte" },
    { id: "violet", name: "星云紫", hex: "#6F58B8", finish: "matte" },
    { id: "sky_cyan", name: "湖水青", hex: "#2D8FA0", finish: "matte" },
    { id: "lemon_yellow", name: "明黄", hex: "#E5BE3A", finish: "matte" },
    { id: "sakura_pink", name: "樱花粉", hex: "#DE859C", finish: "matte" },
    { id: "silk_silver", name: "丝绸银", hex: "#AEB4BC", finish: "silk" },
    { id: "warm_brown", name: "复古棕", hex: "#7A5238", finish: "matte" },
    { id: "stone_gray", name: "浅岩灰", hex: "#6D737C", finish: "matte" },
  ],
  classic_palettes: [
    { id: "obsidian_gold", name: "黑金纪念", desc: "2 色 · 高对比", colors: ["#1F2227", "#C99B3B"], slots: { base: 0, core: 0, rim_a: 0, rim_b: 1, inner_ring: 1 } },
    { id: "felt_gold", name: "墨绿黄铜", desc: "2 色 · 牌桌经典", colors: ["#1A5A49", "#E2C174"], slots: { base: 0, core: 0, rim_a: 0, rim_b: 1, inner_ring: 1 } },
    { id: "royal_white", name: "藏蓝象牙", desc: "2 色 · 扫码超稳", colors: ["#224B8A", "#F4F2EC"], slots: { base: 0, core: 0, rim_a: 0, rim_b: 1, inner_ring: 1 } },
    { id: "tabletop_red", name: "红白黑", desc: "3 色 · 桌游经典", colors: ["#F4F2EC", "#B83333", "#1F2227"], slots: { base: 0, core: 0, rim_a: 1, rim_b: 2, inner_ring: 0 } },
    { id: "jupiter_white_purple", name: "白蓝紫", desc: "4 色 · 撞色钥匙扣", colors: ["#F4F2EC", "#1F2227", "#6F58B8", "#224B8A"], slots: { base: 0, core: 0, rim_a: 1, rim_b: 2, inner_ring: 0 } },
    { id: "maker_orange", name: "黑橙创客", desc: "3 色 · 展会周边", colors: ["#1F2227", "#E06A26", "#F4F2EC"], slots: { base: 0, core: 0, rim_a: 0, rim_b: 1, inner_ring: 2 } },
    { id: "spring_fest", name: "新春红金", desc: "2 色 · 节日纪念", colors: ["#B83333", "#E2C174"], slots: { base: 0, core: 0, rim_a: 0, rim_b: 1, inner_ring: 1 } },
    { id: "silver_slate", name: "银灰极简", desc: "2 色 · 商务名片", colors: ["#1F2227", "#AEB4BC"], slots: { base: 0, core: 0, rim_a: 0, rim_b: 1, inner_ring: 1 } },
    { id: "mint_cream", name: "湖青奶油", desc: "3 色 · 清新马卡龙", colors: ["#F4F2EC", "#2D8FA0", "#1F2227"], slots: { base: 0, core: 0, rim_a: 1, rim_b: 2, inner_ring: 0 } },
    { id: "vintage_brown", name: "复古咖啡", desc: "3 色 · 咖啡馆风", colors: ["#F4F2EC", "#7A5238", "#C99B3B"], slots: { base: 0, core: 0, rim_a: 1, rim_b: 2, inner_ring: 0 } },
    { id: "sakura_club", name: "樱粉曜石", desc: "3 色 · 萌系周边", colors: ["#F4F2EC", "#DE859C", "#1F2227"], slots: { base: 0, core: 0, rim_a: 1, rim_b: 2, inner_ring: 0 } },
    { id: "montecarlo_blue", name: "蒙特蓝金", desc: "3 色 · 经典计分", colors: ["#F4F2EC", "#224B8A", "#C99B3B"], slots: { base: 0, core: 0, rim_a: 1, rim_b: 2, inner_ring: 0 } },
  ],
  chip_set_presets: [
    { value: "1", name: "1 分白", colors: ["#F4F2EC", "#224B8A", "#1F2227"], slots: { base: 0, core: 0, rim_a: 1, rim_b: 2, inner_ring: 0 } },
    { value: "5", name: "5 分红", colors: ["#F4F2EC", "#B83333", "#1F2227"], slots: { base: 0, core: 0, rim_a: 1, rim_b: 2, inner_ring: 0 } },
    { value: "25", name: "25 分绿", colors: ["#F4F2EC", "#1A5A49", "#1F2227"], slots: { base: 0, core: 0, rim_a: 1, rim_b: 2, inner_ring: 0 } },
    { value: "100", name: "100 分黑", colors: ["#F4F2EC", "#1F2227", "#C99B3B"], slots: { base: 0, core: 0, rim_a: 1, rim_b: 2, inner_ring: 0 } },
    { value: "500", name: "500 分紫", colors: ["#F4F2EC", "#6F58B8", "#1F2227"], slots: { base: 0, core: 0, rim_a: 1, rim_b: 2, inner_ring: 0 } },
    { value: "1000", name: "1000 分黄", colors: ["#1F2227", "#E5BE3A", "#B83333"], slots: { base: 0, core: 0, rim_a: 1, rim_b: 2, inner_ring: 0 } },
  ],
  size_presets: [
    { id: "std_39", name: "标准 39mm", desc: "39 × 3.3 mm", diameter_mm: 39.0, thickness_mm: 3.4 },
    { id: "common_40", name: "常用 40mm", desc: "40 × 3.0 mm", diameter_mm: 40.0, thickness_mm: 3.0 },
    { id: "large_50", name: "大号 50mm", desc: "50 × 3.6 mm", diameter_mm: 50.0, thickness_mm: 3.6 },
  ],
  font_presets: [
    { id: "harmony", name: "鸿蒙粗黑", desc: "中英文通用 · 默认", file: "HarmonyOS_Sans_SC_Bold.ttf", fallback: "Alibaba-PuHuiTi-Regular.otf", css: "'ChipHarmony', sans-serif", sample: "创客 100" },
    { id: "puhuiti", name: "普惠体", desc: "清爽现代 · 中文", file: "Alibaba-PuHuiTi-Regular.otf", fallback: "HarmonyOS_Sans_SC_Bold.ttf", css: "'ChipPuHuiTi', sans-serif", sample: "纪念币" },
    { id: "narrow", name: "紧缩数字", desc: "筹码分值首选", file: "LiberationSansNarrow-Bold.ttf", fallback: "HarmonyOS_Sans_SC_Bold.ttf", css: "'ChipNarrow', sans-serif", sample: "100 / 500" },
    { id: "serif", name: "复古衬线", desc: "典雅纪念感", file: "LiberationSerif-Bold.ttf", fallback: "HarmonyOS_Sans_SC_Bold.ttf", css: "'ChipSerif', serif", sample: "CLASSIC" },
    { id: "sans", name: "利落无衬", desc: "小字清晰好打", file: "LiberationSans-Bold.ttf", fallback: "HarmonyOS_Sans_SC_Bold.ttf", css: "'ChipSans', sans-serif", sample: "MAKER" },
    { id: "mono", name: "创客等宽", desc: "科技编号风格", file: "DejaVuSansMono-Bold.ttf", fallback: "HarmonyOS_Sans_SC_Bold.ttf", css: "'ChipMono', monospace", sample: "NO.026" },
  ],
  default_spec: {
    diameter_mm: 40.0,
    thickness_mm: 3.0,
    layer_height_mm: 0.2,
    nozzle_mm: 0.4,
    inlay_depth_mm: 0.8,
    chamfer_mm: 0.4,
    rim_style: "segments",
    rim_count: 6,
    rim_width_mm: 3.8,
    rim_mode: "eco",
    inner_ring_style: "dashes",
    inner_ring_width_mm: 1.35,
    hole_style: "none",
    hole_diameter_mm: 4.5,
    craft_mode: "flush",
    relief_height_mm: 0.2,
    cavity_mode: "none",
    nfc_slot: false,
    nfc_diameter_mm: 25.4,
    nfc_height_mm: 0.8,
    magnet_slot: false,
    magnet_diameter_mm: 10.3,
    magnet_height_mm: 1.2,
    coin_diameter_mm: 25.4,
    coin_height_mm: 1.9,
    washer_diameter_mm: 24.4,
    washer_height_mm: 2.0,
    custom_diameter_mm: 22.0,
    custom_height_mm: 2.0,
    plate_count: 1,
    printer_profile: "elegoo_cc",
    back_plate_type: "textured_pei",
    finish_style: "matte",
    palette: ["#1F2227", "#C99B3B"],
    slot_map: { base: 0, core: 0, rim_a: 0, rim_b: 1, inner_ring: 1 },
    front_layers: [],
    back_layers: [],
    front_meta: {},
    back_meta: {},
  },
};

function resetWorker() {
  if (worker) {
    try { worker.terminate(); } catch (_) {}
    worker = null;
  }
  wasmReady = false;
  genInFlight = false;
  if (genQueued) {
    genQueued.resolve(null);
    genQueued = null;
  }
  for (const job of pending.values()) {
    job.reject(new Error("在线引擎已重启，请重试"));
  }
  pending.clear();
}

function isFatalPyodideError(msg) {
  const s = String(msg || "");
  return s.includes("fatally failed") || s.includes("TopologyException") || s.includes("table index is out of bounds") || s.includes("memory access out of bounds");
}

function ensureWorker() {
  if (worker) return worker;
  worker = new Worker("./py_worker.js?v=19");
  worker.onmessage = (ev) => {
    const msg = ev.data || {};
    if (msg.type === "progress") {
      if (progressCb) progressCb(msg.message, msg.percent);
      return;
    }
    const job = pending.get(msg.id);
    if (!job) return;
    pending.delete(msg.id);
    if (msg.ok) {
      job.resolve(msg);
    } else {
      const errMsg = msg.error || "WASM 调用失败";
      if (isFatalPyodideError(errMsg)) {
        resetWorker();
      }
      job.reject(new Error(errMsg));
    }
  };
  worker.onerror = (err) => {
    console.error("py_worker error:", err);
    if (progressCb) progressCb("在线引擎异常，正在自动恢复", null);
    resetWorker();
  };
  return worker;
}

function callWorker(route, body, type = "api") {
  const w = ensureWorker();
  const id = ++msgId;
  return new Promise((resolve, reject) => {
    pending.set(id, { resolve, reject });
    w.postMessage({ id, type, route, body });
  });
}

export function getBackendMode() {
  return mode;
}

export function isWasmReady() {
  return mode === "server" || wasmReady;
}

function isLocalDevHost() {
  const h = (typeof location !== "undefined" && location.hostname) || "";
  return !h || h === "localhost" || h === "127.0.0.1" || h === "[::1]" || h.startsWith("192.168.") || h.startsWith("10.");
}

export async function initBackend(onProgress) {
  progressCb = onProgress || null;
  // On public static hosts (e.g. GitHub Pages), skip the local server probe to save 0.5-1.2s on cold boot!
  if (isLocalDevHost()) {
    try {
      const ctrl = new AbortController();
      const timer = setTimeout(() => ctrl.abort(), 900);
      const resp = await fetch("./api/health", { cache: "no-store", signal: ctrl.signal });
      clearTimeout(timer);
      if (resp.ok) {
        const data = await resp.json();
        if (data?.ok) {
          mode = "server";
          wasmReady = true;
          return "server";
        }
      }
    } catch (_) {}
  }

  mode = "wasm";
  ensureWorker();
  // Warm up in background so 2D felt tabletop UI paints at millisecond 0
  callWorker("init", null, "init").then(() => {
    wasmReady = true;
  }).catch((e) => {
    console.warn("WASM warmup error:", e);
    if (progressCb) progressCb("引擎加载失败，请刷新重试", null);
  });
  return "wasm";
}

export async function apiPresets() {
  if (mode === "server") {
    const res = await fetch("./api/presets", { cache: "no-store" });
    if (res.ok) return res.json();
  }
  return structuredClone(STATIC_PRESETS_FALLBACK);
}

export async function apiPostJson(route, body) {
  if (mode === "server") {
    const res = await fetch(`./api/${route}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body || {}),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data?.error || `请求失败 (${res.status})`);
    return data;
  }
  const resp = await callWorker(route, body);
  return resp.data;
}

function runCoalescedGenerate(body) {
  return new Promise((resolve, reject) => {
    const exec = (reqBody, reqResolve, reqReject) => {
      genInFlight = true;
      callWorker("generate", reqBody)
        .then((resp) => { wasmReady = true; reqResolve(resp.data); })
        .catch(reqReject)
        .finally(() => {
          genInFlight = false;
          if (genQueued) {
            const next = genQueued;
            genQueued = null;
            exec(next.body, next.resolve, next.reject);
          }
        });
    };
    if (!genInFlight) {
      exec(body, resolve, reject);
    } else {
      // Latest-wins coalescing: rapid clicks never pile up stale WASM jobs!
      if (genQueued) genQueued.resolve(null);
      genQueued = { body, resolve, reject };
    }
  });
}

export async function apiPostBinary(route, body) {
  if (mode === "server") {
    const res = await fetch(`./api/${route}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body || {}),
    });
    if (!res.ok) throw new Error(`请求失败 (${res.status})`);
    return res.arrayBuffer();
  }
  if (route === "generate") {
    return runCoalescedGenerate(body);
  }
  const resp = await callWorker(route, body);
  return resp.data;
}

export async function apiDownload(route, body, fallbackName) {
  if (document.documentElement.lang === "en") body = {
    ...body, language: "en",
    recipe_json: exportRecipe(body.recipe_json)
  };
  if (mode === "server") {
    const res = await fetch(`./api/${route}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body || {}),
    });
    if (!res.ok) throw new Error(`导出失败 (${res.status})`);
    const blob = await res.blob();
    const fname = ((res.headers.get("Content-Disposition") || "").match(/filename="([^"]+)"/) || [])[1] || fallbackName;
    return { blob, filename: fname };
  }
  const resp = await callWorker(route, body);
  return {
    blob: new Blob([resp.data], { type: resp.mime || "application/octet-stream" }),
    filename: resp.filename || fallbackName,
  };
}
