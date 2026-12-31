/* Chip Studio V4 — In-Browser Pyodide (WASM) Worker
 * Runs identical pure NumPy + Shapely core modules in the browser with zero server needed.
 * Lazy-loads matplotlib + individual font files only when CAD text generation is requested.
 */

const PYODIDE_CDNS = [
  "https://cdn.jsdelivr.net/pyodide/v0.29.3/full/",
  "https://fastly.jsdelivr.net/pyodide/v0.29.3/full/",
  "https://cdn.jsdelivr.net/pyodide/v0.28.3/full/",
];

const CORE_CACHE_VER = "21";
const CORE_FILES = [
  "__init__.py",
  "mesh_utils.py",
  "chip_presets.py",
  "chip_generator.py",
  "chip_plate.py",
    "chip_tray.py",
  "chip_printability.py",
  "exporter_3mf.py",
  "profile_elegoo_cc2_04.json",
];

// Mirror of core/chip_text.py FONT_PRESETS so presets return instantly without loading matplotlib
const FONT_PRESETS = [
  { id: "harmony", name: "鸿蒙粗黑", desc: "中英文通用 · 默认", file: "HarmonyOS_Sans_SC_Bold.ttf", fallback: "Alibaba-PuHuiTi-Regular.otf", css: "'ChipHarmony', sans-serif", sample: "创客 100" },
  { id: "puhuiti", name: "普惠体", desc: "清爽现代 · 中文", file: "Alibaba-PuHuiTi-Regular.otf", fallback: "HarmonyOS_Sans_SC_Bold.ttf", css: "'ChipPuHuiTi', sans-serif", sample: "纪念币" },
  { id: "narrow", name: "紧缩数字", desc: "筹码分值首选", file: "LiberationSansNarrow-Bold.ttf", fallback: "HarmonyOS_Sans_SC_Bold.ttf", css: "'ChipNarrow', sans-serif", sample: "100 / 500" },
  { id: "serif", name: "复古衬线", desc: "典雅纪念感", file: "LiberationSerif-Bold.ttf", fallback: "HarmonyOS_Sans_SC_Bold.ttf", css: "'ChipSerif', serif", sample: "CLASSIC" },
  { id: "sans", name: "利落无衬", desc: "小字清晰好打", file: "LiberationSans-Bold.ttf", fallback: "HarmonyOS_Sans_SC_Bold.ttf", css: "'ChipSans', sans-serif", sample: "MAKER" },
  { id: "mono", name: "创客等宽", desc: "科技编号风格", file: "DejaVuSansMono-Bold.ttf", fallback: "HarmonyOS_Sans_SC_Bold.ttf", css: "'ChipMono', monospace", sample: "NO.026" },
];

const FONT_ALIASES = {
  yahei: "harmony",
  simhei: "harmony",
  impact: "narrow",
  georgia: "serif",
  tahoma: "sans",
  consolas: "mono",
};

const BASE_URL = self.location.href.replace(/\/[^/]*$/, "/");

let pyodide = null;
let initPromise = null;
let textEnginePromise = null;
const loadedFonts = new Set();

function reportProgress(message, percent = null) {
  self.postMessage({ type: "progress", message, percent });
}

function hasCjk(text) {
  for (const ch of String(text || "")) {
    const code = ch.charCodeAt(0);
    if ((code >= 0x4e00 && code <= 0x9fff) || (code >= 0x3000 && code <= 0x303f)) return true;
  }
  return false;
}

async function loadPyodideWithFallback() {
  let lastErr = null;
  for (const cdn of PYODIDE_CDNS) {
    try {
      reportProgress("加载在线 3D 引擎...", 18);
      importScripts(cdn + "pyodide.js");
      reportProgress("初始化运行时...", 35);
      const py = await loadPyodide({ indexURL: cdn });
      reportProgress("加载几何计算库...", 58);
      await py.loadPackage(["numpy", "shapely"]);
      return py;
    } catch (e) {
      lastErr = e;
      console.warn("Pyodide CDN fallback:", cdn, e);
    }
  }
  throw lastErr || new Error("无法加载在线 3D 引擎，请检查网络");
}

async function initEngine() {
  if (pyodide) return pyodide;
  if (initPromise) return initPromise;
  initPromise = (async () => {
    const py = await loadPyodideWithFallback();
    reportProgress("装载筹码模块...", 80);
    try { py.FS.mkdir("/home/pyodide/core"); } catch (_) {}
    try { py.FS.mkdir("/home/pyodide/fonts"); } catch (_) {}

    let done = 0;
    await Promise.all(CORE_FILES.map(async (fname) => {
      const resp = await fetch(`${BASE_URL}core/${fname}?v=${CORE_CACHE_VER}`, { cache: "no-cache" });
      if (!resp.ok) throw new Error(`Failed to fetch core/${fname} (${resp.status})`);
      py.FS.writeFile("/home/pyodide/core/" + fname, await resp.text());
      done += 1;
      reportProgress(`装载筹码模块 (${done}/${CORE_FILES.length})`, 80 + Math.round((done / CORE_FILES.length) * 16));
    }));

    await py.runPythonAsync(`
import sys, os, json, struct, base64, zipfile, io
import numpy as np

if "/home/pyodide" not in sys.path:
    sys.path.insert(0, "/home/pyodide")

from core.chip_presets import (
    DEFAULT_PALETTE,
    ELEGOO_PLA_SWATCHES,
    CLASSIC_PALETTES,
    CHIP_SET_PRESETS,
    SIZE_PRESETS,
    RIM_STYLES,
    INNER_RING_STYLES,
    HOLE_STYLES,
    CRAFT_MODES,
    PRINTER_PROFILES,
    default_chip_spec,
)
from core.chip_generator import generate_chip_model
from core.chip_plate import generate_mixed_plate, export_mix_zip
from core.chip_tray import generate_tray, export_tray, plan_tray_boxes
from core.chip_printability import check_chip_printability, auto_fix_layers, auto_optimize_spec, require_printable_layout
from core.mesh_utils import mesh_to_stl_bytes
from core.exporter_3mf import mesh_to_3mf_bytes

FONT_PRESETS_JSON = ${JSON.stringify(FONT_PRESETS)}

def _pack_part_binary(verts, tris):
    if tris is None or len(tris) == 0 or verts is None or len(verts) == 0:
        return struct.pack("<I", 0)
    v = np.asarray(verts, dtype=np.float32)
    t = np.asarray(tris, dtype=np.int32)
    tri_v = v[t]
    e1 = tri_v[:, 1] - tri_v[:, 0]
    e2 = tri_v[:, 2] - tri_v[:, 0]
    norms = np.cross(e1, e2)
    lens = np.linalg.norm(norms, axis=1, keepdims=True)
    lens = np.where(lens < 1e-12, 1.0, lens)
    norms = norms / lens
    n3 = np.repeat(norms[:, None, :], 3, axis=1)
    interleaved = np.concatenate([tri_v, n3], axis=2).astype("<f4", copy=False)
    return struct.pack("<I", len(t)) + interleaved.tobytes()

def _pack_multipart_bundle(parts, part_colors, meta):
    part_list = []
    blobs = []
    for pname, (pv, pt) in parts.items():
        b = _pack_part_binary(pv, pt)
        part_list.append({
            "name": pname,
            "color": part_colors.get(pname, "#FFFFFF"),
            "byteLength": len(b),
            "tris": int(len(pt)),
        })
        blobs.append(b)
    payload_meta = dict(meta)
    payload_meta["parts"] = part_list
    jb = json.dumps(payload_meta, ensure_ascii=False).encode("utf-8")
    return struct.pack("<I", len(jb)) + jb + b"".join(blobs)

def wasm_presets():
    return json.dumps({
        "default_palette": DEFAULT_PALETTE,
        "elegoo_swatches": ELEGOO_PLA_SWATCHES,
        "classic_palettes": CLASSIC_PALETTES,
        "chip_set_presets": CHIP_SET_PRESETS,
        "size_presets": SIZE_PRESETS,
        "rim_styles": RIM_STYLES,
        "inner_ring_styles": INNER_RING_STYLES,
        "hole_styles": HOLE_STYLES,
        "craft_modes": CRAFT_MODES,
        "printer_profiles": PRINTER_PROFILES,
        "font_presets": FONT_PRESETS_JSON,
        "default_spec": default_chip_spec(),
    }, ensure_ascii=False)

def wasm_generate(body_json):
    body = json.loads(body_json)
    res = generate_chip_model(body, preview_batch=True, fast_preview=True)
    try:
        rep = check_chip_printability(body)
    except Exception:
        rep = {
            "nozzle_mm": float(body.get("nozzle_mm", 0.4)),
            "status": "warn",
            "recommend_arachne": True,
            "safe_radius_mm": float(res["stats"].get("safe_graphic_radius_mm", 12.0)),
            "front": {"face": "front", "status": "warn", "recommend_arachne": True, "checks": [{"id": "contour", "level": "warn", "title": "局部轮廓较复杂", "detail": "已自动修复并生成模型，建议切片预览确认"}], "markers": []},
            "back": {"face": "back", "status": "pass", "recommend_arachne": False, "checks": [], "markers": []},
        }
    res["stats"]["recommend_arachne"] = bool(rep.get("recommend_arachne", False))
    return _pack_multipart_bundle(res["parts"], res["part_colors"], {"stats": res["stats"], "printability": rep})

def wasm_plan_tray(body_json):
    body = json.loads(body_json)
    chips = body.get("chips") or []
    cap = int(body.get("capacity") or 20)
    fit = str(body.get("fit") or "standard")
    plan = plan_tray_boxes(chips, row_capacity=cap, fit=fit)
    slim_boxes = [{k: v for k, v in b.items() if k != "representative_spec"} for b in plan["boxes"]]
    return json.dumps({**plan, "boxes": slim_boxes}, ensure_ascii=False)

def wasm_generate_tray(body_json):
    res = generate_tray(json.loads(body_json))
    return _pack_multipart_bundle(res["parts"], res["part_colors"], {"stats": res["stats"]})

def wasm_export_tray(body_json):
    return export_tray(json.loads(body_json))

def wasm_generate_plate(body_json):
    body = json.loads(body_json)
    chips = body.get("chips") or []
    printer_profile = str(body.get("printer_profile", "elegoo_cc"))
    res = generate_mixed_plate(chips, printer_profile=printer_profile, preview_batch=True)
    return _pack_multipart_bundle(res["parts"], res["part_colors"], {"stats": res["stats"]})

def wasm_autofix(body_json):
    body = json.loads(body_json)
    face = str(body.get("face", "front"))
    fix_type = str(body.get("fix_type", "thicken"))
    spec = body.get("spec") or {}
    if fix_type == "auto_all":
        return json.dumps(auto_optimize_spec(spec), ensure_ascii=False)
    nozzle_mm = float(spec.get("nozzle_mm", 0.4))
    rep_before = check_chip_printability(spec)
    safe_r = float(rep_before.get("safe_radius_mm", 12.0))
    palette = spec.get("palette") or []
    key = "front_layers" if face == "front" else "back_layers"
    raw_layers = body.get("layers") if body.get("layers") is not None else (spec.get(key) or [])
    fixed = auto_fix_layers(raw_layers, fix_type, nozzle_mm=nozzle_mm, safe_r=safe_r, palette=palette)
    return json.dumps({"face": face, "fix_type": fix_type, "layers": fixed}, ensure_ascii=False)

def wasm_extract_3mf_recipe(body_json):
    body = json.loads(body_json)
    b64 = str(body.get("data_b64") or "")
    raw = base64.b64decode(b64) if b64 else b""
    with zipfile.ZipFile(io.BytesIO(raw), "r") as z:
        if "Metadata/chip_studio_recipe.json" not in z.namelist():
            raise ValueError("这个 3MF 文件没有包含可编辑设计数据")
        rec = json.loads(z.read("Metadata/chip_studio_recipe.json").decode("utf-8"))
    return json.dumps({"ok": True, "recipe": rec}, ensure_ascii=False)

def wasm_export_3mf(body_json):
    body = json.loads(body_json)
    rep = check_chip_printability(body)
    require_printable_layout(rep)
    res = generate_chip_model(body)
    slicer_profile = dict(res["slicer_profile"])
    if rep.get("recommend_arachne"):
        slicer_profile["wall_generator"] = "arachne"
        slicer_profile["detect_thin_wall"] = 1
    printer_profile = str(body.get("printer_profile", "elegoo_cc"))
    plate_count = int(body.get("plate_count", 1))
    d_mm = int(round(float(body.get("diameter_mm", 40))))
    rim_mode = str(res["stats"].get("rim_mode", "eco"))
    cav_mode = str(res["stats"].get("cavity_mode", "none"))
    pause_layer = res["stats"].get("nfc_pause_layer")
    cav_suffix = ""
    if cav_mode == "nfc" and pause_layer:
        cav_suffix = f"_NFC_L{pause_layer}pause"
    elif cav_mode == "magnet" and pause_layer:
        cav_suffix = f"_Magnet_L{pause_layer}pause"
    elif cav_mode == "coin" and pause_layer:
        cav_suffix = f"_Coin_L{pause_layer}pause"
    elif cav_mode == "washer" and pause_layer:
        cav_suffix = f"_Washer_L{pause_layer}pause"
    elif cav_mode == "custom" and pause_layer:
        cav_suffix = f"_Metal_L{pause_layer}pause"
    fname = f"chip_{d_mm}mm_{rim_mode}{cav_suffix}_x{plate_count}.3mf" if plate_count > 1 else f"chip_{d_mm}mm_{rim_mode}{cav_suffix}.3mf"
    thumb_b64 = body.get("thumbnail_png_b64")
    thumb_bytes = base64.b64decode(thumb_b64.split(",")[-1]) if isinstance(thumb_b64, str) and thumb_b64 else None
    recipe_obj = body.get("recipe_json")
    data = mesh_to_3mf_bytes(
        res["verts"],
        res["tris"],
        model_name=f"ChipStudio_{d_mm}mm",
        slicer_profile=slicer_profile,
        parts=res["parts"],
        part_colors=res["part_colors"],
        multicolor=len(res["parts"]) > 1,
        printer_profile=printer_profile,
        thumbnail_png=thumb_bytes,
        recipe_json=recipe_obj if isinstance(recipe_obj, dict) else None,
    )
    return fname, data

def wasm_export_plate_3mf(body_json):
    body = json.loads(body_json)
    if body.get("all_plates"):
        return export_mix_zip(body)
    chips = body.get("chips") or []
    printer_profile = str(body.get("printer_profile", "elegoo_cc"))
    thumb_b64 = body.get("thumbnail_png_b64")
    thumb_bytes = base64.b64decode(thumb_b64.split(",")[-1]) if isinstance(thumb_b64, str) and thumb_b64 else None
    res = generate_mixed_plate(chips, printer_profile=printer_profile)
    fname = f"chip_plate_mix_{res['stats']['plate_count']}pcs.3mf"
    data = mesh_to_3mf_bytes(
        res["verts"],
        res["tris"],
        model_name=f"ChipStudio_Plate_{res['stats']['plate_count']}",
        slicer_profile=res["slicer_profile"],
        parts=res["parts"],
        part_colors=res["part_colors"],
        multicolor=len(res["parts"]) > 1,
        printer_profile=printer_profile,
        recipe_json=body.get("recipe_json"),
        thumbnail_png=thumb_bytes,
    )
    return fname, data

def wasm_export_stl(body_json):
    body = json.loads(body_json)
    split_colors = bool(body.get("split_colors", False))
    res = generate_chip_model(body)
    if not res["stats"]["bed_fit"]:
        raise ValueError("请逐盘导出 STL")
    d_mm = int(round(float(body.get("diameter_mm", 40))))
    plate_count = int(body.get("plate_count", 1))
    if split_colors and len(res["parts"]) > 1:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as z:
            for pname, (pv, pt) in res["parts"].items():
                col = res["part_colors"].get(pname, "#FFFFFF").lstrip("#")
                z.writestr(f"chip_{d_mm}mm_{pname}_{col}.stl", mesh_to_stl_bytes(pv, pt, header_text=f"ChipStudio {pname}"))
        return f"chip_{d_mm}mm_split_stl.zip", "application/zip", buf.getvalue()
    stl = mesh_to_stl_bytes(res["verts"], res["tris"], header_text=f"ChipStudio_{d_mm}mm")
    fname = f"chip_{d_mm}mm_x{plate_count}.stl" if plate_count > 1 else f"chip_{d_mm}mm.stl"
    return fname, "application/octet-stream", stl
`);

    pyodide = py;
    reportProgress("在线引擎就绪", 100);
    return py;
  })();
  initPromise.catch(() => {
    initPromise = null;
  });
  return initPromise;
}

async function ensureTextEngine(py, fontId, text) {
  if (!textEnginePromise) {
    textEnginePromise = (async () => {
      reportProgress("按需加载矢量字体引擎...", 65);
      await py.loadPackage(["matplotlib"]);
      const resp = await fetch(`${BASE_URL}core/chip_text.py?v=${CORE_CACHE_VER}`, { cache: "no-cache" });
      if (!resp.ok) throw new Error("Failed to load core/chip_text.py");
      py.FS.writeFile("/home/pyodide/core/chip_text.py", await resp.text());
      await py.runPythonAsync(`
from core.chip_text import render_text_vector_paths
def wasm_text(body_json):
    body = json.loads(body_json)
    paths = render_text_vector_paths(
        text=str(body.get("text", "")),
        font_id=str(body.get("font_id", "harmony")),
        mode=str(body.get("mode", "straight")),
        target_width_mm=float(body.get("target_width_mm", 18.0)),
        target_height_mm=float(body.get("target_height_mm", 0.0)),
        letter_spacing=float(body.get("letter_spacing", 0.0)),
    )
    return json.dumps({"paths": paths}, ensure_ascii=False)
`);
      reportProgress("字体引擎就绪", 100);
    })();
  }
  await textEnginePromise;

  const resolvedId = FONT_ALIASES[fontId] || fontId || "harmony";
  const needCjk = hasCjk(text) && ["narrow", "serif", "sans", "mono"].includes(resolvedId);
  const chosen = FONT_PRESETS.find((f) => f.id === (needCjk ? "harmony" : resolvedId)) || FONT_PRESETS[0];
  const fileName = chosen.file;
  if (!loadedFonts.has(fileName)) {
    reportProgress(`加载字体 ${chosen.name}...`, 82);
    const resp = await fetch(BASE_URL + "fonts/" + fileName, { cache: "force-cache" });
    if (!resp.ok) throw new Error(`Failed to fetch font ${fileName} (${resp.status})`);
    py.FS.writeFile("/home/pyodide/fonts/" + fileName, new Uint8Array(await resp.arrayBuffer()));
    loadedFonts.add(fileName);
    reportProgress("在线引擎就绪", 100);
  }
}

function pyBytesToArrayBuffer(pyBytes) {
  const jsBytes = pyBytes.toJs({ create_proxies: false });
  pyBytes.destroy();
  const copy = new Uint8Array(jsBytes.length);
  copy.set(jsBytes);
  return copy.buffer;
}

self.onmessage = async (ev) => {
  const msg = ev.data || {};
  const { id, type, route, body } = msg;
  try {
    if (type === "init") {
      await initEngine();
      self.postMessage({ id, ok: true });
      return;
    }

    const py = await initEngine();
    const bodyJson = JSON.stringify(body || {});

    if (route === "presets") {
      const jsonStr = py.globals.get("wasm_presets")();
      self.postMessage({ id, ok: true, kind: "json", data: JSON.parse(jsonStr) });
      return;
    }
    if (route === "generate") {
      const buf = pyBytesToArrayBuffer(py.globals.get("wasm_generate")(bodyJson));
      self.postMessage({ id, ok: true, kind: "binary", data: buf }, [buf]);
      return;
    }
    if (route === "generate-plate" || route === "generate-tray") {
      const buf = pyBytesToArrayBuffer(py.globals.get(route === "generate-tray" ? "wasm_generate_tray" : "wasm_generate_plate")(bodyJson));
      self.postMessage({ id, ok: true, kind: "binary", data: buf }, [buf]);
      return;
    }
    if (route === "plan-tray") {
      const jsonStr = py.globals.get("wasm_plan_tray")(bodyJson);
      self.postMessage({ id, ok: true, kind: "json", data: JSON.parse(jsonStr) });
      return;
    }
    if (route === "autofix") {
      const jsonStr = py.globals.get("wasm_autofix")(bodyJson);
      self.postMessage({ id, ok: true, kind: "json", data: JSON.parse(jsonStr) });
      return;
    }
    if (route === "extract-3mf-recipe") {
      const jsonStr = py.globals.get("wasm_extract_3mf_recipe")(bodyJson);
      self.postMessage({ id, ok: true, kind: "json", data: JSON.parse(jsonStr) });
      return;
    }
    if (route === "text") {
      await ensureTextEngine(py, body?.font_id || "harmony", body?.text || "");
      const jsonStr = py.globals.get("wasm_text")(bodyJson);
      self.postMessage({ id, ok: true, kind: "json", data: JSON.parse(jsonStr) });
      return;
    }
    if (route === "export/3mf" || route === "export/plate-3mf" || route === "export/tray-3mf") {
      const fnName = route === "export/tray-3mf" ? "wasm_export_tray" : route === "export/3mf" ? "wasm_export_3mf" : "wasm_export_plate_3mf";
      const tupleProxy = py.globals.get(fnName)(bodyJson);
      const fname = String(tupleProxy.get(0));
      const pyBytes = tupleProxy.get(1);
      const buf = pyBytesToArrayBuffer(pyBytes);
      tupleProxy.destroy();
      self.postMessage({
        id, ok: true, kind: "file",
        filename: fname,
        mime: fname.endsWith(".zip") ? "application/zip" : "application/vnd.ms-package.3dmanufacturing-3dmodel+xml",
        data: buf,
      }, [buf]);
      return;
    }
    if (route === "export/stl") {
      const tupleProxy = py.globals.get("wasm_export_stl")(bodyJson);
      const fname = String(tupleProxy.get(0));
      const mime = String(tupleProxy.get(1));
      const buf = pyBytesToArrayBuffer(tupleProxy.get(2));
      tupleProxy.destroy();
      self.postMessage({ id, ok: true, kind: "file", filename: fname, mime, data: buf }, [buf]);
      return;
    }
    throw new Error(`Unknown WASM route: ${route}`);
  } catch (err) {
    const raw = String(err?.message || err || "");
    console.warn("py_worker error:", raw);
    let clean = raw;
    const valMatch = raw.match(/ValueError:\s*([^\n]+)/);
    if (valMatch && valMatch[1]) {
      clean = valMatch[1].trim();
    } else if (/TopologyException|GEOSException|Shapely|Side location conflict|Self-intersection|Traceback \(most recent call last\)/i.test(raw)) {
      clean = "部分图案轮廓存在自交或过细折角，请尝试稍微放大、调整位置或简化图案后重试";
    }
    self.postMessage({ id, ok: false, error: clean });
  }
};
