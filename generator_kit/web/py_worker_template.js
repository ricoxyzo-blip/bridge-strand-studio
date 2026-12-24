/* Reusable In-Browser Pyodide (WASM) 3D CAD Worker Template.
 * Copy to <your_app>/web/py_worker.js, then customize:
 *   1. CORE_FILES list
 *   2. Imports & dispatch map in api_generate()
 *   3. PART_3MF_COLORS / SMOOTH_PARTS
 *
 * Works identically to templates/server_template.py for seamless dual-mode hosting
 * (local Python dev server + free zero-backend GitHub Pages WASM deploy).
 */

const PYODIDE_CDNS = [
  "https://cdn.jsdelivr.net/pyodide/v0.27.5/full/",
  "https://fastly.jsdelivr.net/pyodide/v0.27.5/full/",
  "https://unpkg.com/pyodide@0.27.5/",
];

// TODO: add your own core/*.py modules here
const CORE_FILES = [
  "__init__.py",
  "mesh_utils.py",
  "exporter_3mf.py",
  "profile_elegoo_cc2_04.json",
  "profile_bambu_a1m_04.json",
  // "my_generator.py",
];

let pyodide = null;
let initPromise = null;

function reportProgress(msg, percent = null) {
  self.postMessage({ type: "progress", message: msg, percent });
}

async function loadPyodideWithFallback() {
  let lastErr = null;
  for (const baseUrl of PYODIDE_CDNS) {
    try {
      reportProgress("正在加载在线 3D 几何内核 (Python WASM)...", 15);
      importScripts(baseUrl + "pyodide.js");
      reportProgress("正在初始化 WebAssembly 运行时...", 32);
      const py = await loadPyodide({ indexURL: baseUrl });
      reportProgress("正在加载 NumPy & Shapely CAD 引擎...", 55);
      await py.loadPackage(["numpy", "shapely"]);
      return py;
    } catch (e) {
      lastErr = e;
      console.warn("Pyodide CDN fallback:", baseUrl, e);
    }
  }
  throw lastErr || new Error("无法加载在线 Python 引擎，请检查网络连接");
}

async function initEngine() {
  if (pyodide) return pyodide;
  if (initPromise) return initPromise;
  initPromise = (async () => {
    const py = await loadPyodideWithFallback();
    reportProgress("正在装载 3D 生成模块...", 78);
    try { py.FS.mkdir("/home/pyodide/core"); } catch (_) {}

    const base = self.location.href.replace(/\/[^/]*$/, "/");
    let loaded = 0;
    await Promise.all(CORE_FILES.map(async (fname) => {
      const resp = await fetch(base + "core/" + fname, { cache: "no-cache" });
      if (!resp.ok) throw new Error("Failed to load core/" + fname + " (" + resp.status + ")");
      if (fname.endsWith(".bin")) {
        py.FS.writeFile("/home/pyodide/core/" + fname, new Uint8Array(await resp.arrayBuffer()));
      } else {
        py.FS.writeFile("/home/pyodide/core/" + fname, await resp.text());
      }
      loaded += 1;
      reportProgress(`正在装载 3D 内核模块 (${loaded}/${CORE_FILES.length})...`, 78 + Math.round((loaded / CORE_FILES.length) * 14));
    }));

    await py.runPythonAsync(`
import sys, json, uuid, struct, base64, inspect
from dataclasses import fields
import numpy as np

if "/home/pyodide" not in sys.path:
    sys.path.insert(0, "/home/pyodide")

from core.mesh_utils import mesh_to_stl_bytes, slice_mesh_segments
from core.exporter_3mf import mesh_to_3mf_bytes
# TODO: import your generator dataclass + function:
# from core.my_generator import MyParams, generate_my_model

MODEL_CACHE = {}
CACHE_ORDER = []
MAX_CACHE_ITEMS = 8
SMOOTH_PARTS = {"subject", "mannequin_head"}
PART_3MF_COLORS = {
    "base": "#E2E8F0",
    "strands": "#FFFFFF",
    "sacrificial_wall": "#F59E0B",
}

def _cache_put(token, data):
    MODEL_CACHE[token] = data
    CACHE_ORDER.append(token)
    while len(CACHE_ORDER) > MAX_CACHE_ITEMS:
        MODEL_CACHE.pop(CACHE_ORDER.pop(0), None)

def _coerce_dataclass(cls, raw):
    kwargs = {}
    valid = {f.name: f for f in fields(cls)}
    for k, v in (raw or {}).items():
        if k not in valid:
            continue
        default_val = getattr(cls, k, None)
        try:
            if isinstance(default_val, bool):
                kwargs[k] = bool(v) if isinstance(v, bool) else str(v).lower() in ("1", "true", "yes")
            elif isinstance(default_val, int):
                kwargs[k] = int(round(float(v)))
            elif isinstance(default_val, float):
                kwargs[k] = float(v)
            else:
                kwargs[k] = v
        except Exception:
            pass
    return cls(**kwargs)

def _pack_mesh_binary(verts, tris, smooth=False):
    if len(tris) == 0 or len(verts) == 0:
        return struct.pack("<I", 0)
    v0, v1, v2 = verts[tris[:, 0]], verts[tris[:, 1]], verts[tris[:, 2]]
    face_n = np.cross(v1 - v0, v2 - v0)
    out = np.empty((len(tris), 3, 6), dtype=np.float32)
    out[:, 0, 0:3], out[:, 1, 0:3], out[:, 2, 0:3] = v0, v1, v2
    if smooth:
        v_norm = np.zeros((len(verts), 3), dtype=np.float64)
        np.add.at(v_norm, tris[:, 0], face_n)
        np.add.at(v_norm, tris[:, 1], face_n)
        np.add.at(v_norm, tris[:, 2], face_n)
        v_norm /= np.maximum(np.linalg.norm(v_norm, axis=1, keepdims=True), 1e-12)
        out[:, 0, 3:6], out[:, 1, 3:6], out[:, 2, 3:6] = v_norm[tris[:, 0]], v_norm[tris[:, 1]], v_norm[tris[:, 2]]
    else:
        norms = np.linalg.norm(face_n, axis=1, keepdims=True)
        normals = np.divide(face_n, np.maximum(norms, 1e-12))
        out[:, 0, 3:6] = out[:, 1, 3:6] = out[:, 2, 3:6] = normals
    return struct.pack("<I", len(tris)) + out.tobytes()

def api_generate(payload_json):
    payload = json.loads(payload_json)
    mode = payload.get("mode", "default")
    raw_params = payload.get("params", {})
    # TODO: dispatch mode -> result dict {verts, tris, parts, preview_parts, stats}
    raise NotImplementedError(f"Register generator for mode='{mode}'")

def api_mesh(token, part):
    item = MODEL_CACHE.get(token)
    if not item:
        raise KeyError("Model token expired")
    if part == "all":
        v, t = item["verts"], item["tris"]
    elif part in item["parts"]:
        v, t = item["parts"][part]
    elif part in item.get("preview_parts", {}):
        v, t = item["preview_parts"][part]
    else:
        raise KeyError(f"Unknown part: {part}")
    return _pack_mesh_binary(v, t, smooth=(part in SMOOTH_PARTS))

def api_slice(token, z):
    item = MODEL_CACHE.get(token)
    if not item:
        raise KeyError("Model token expired")
    segs = slice_mesh_segments(item["verts"], item["tris"], float(z))
    return json.dumps({"z": float(z), "segments": segs, "min": item["bmin"][:2], "max": item["bmax"][:2]})

def api_export(token, fmt, name, multicolor=False, printer_profile="elegoo_cc", filament_color=""):
    item = MODEL_CACHE.get(token)
    if not item:
        raise KeyError("Model token expired")
    if fmt == "stl":
        return mesh_to_stl_bytes(item["verts"], item["tris"], header_text=f"Generator: {name}")
    sp = dict(item["stats"].get("slicer_profile", {}))
    if isinstance(filament_color, str) and filament_color.startswith("#") and len(filament_color) == 7:
        sp["filament_color"] = filament_color.upper()
    valid_parts = {k: v for k, v in (item.get("parts") or {}).items() if v is not None and len(v[0]) and len(v[1])}
    return mesh_to_3mf_bytes(
        item["verts"], item["tris"],
        model_name=name,
        slicer_profile=sp,
        parts=valid_parts or None,
        part_colors={k: PART_3MF_COLORS.get(k, "#E2E8F0") for k in valid_parts} if multicolor else None,
        multicolor=bool(multicolor),
        printer_profile=str(printer_profile or "elegoo_cc"),
    )
`);
    pyodide = py;
    reportProgress("引擎就绪", 100);
    return py;
  })();
  try {
    return await initPromise;
  } catch (err) {
    initPromise = null;
    throw err;
  }
}

function pyBytesToArrayBuffer(pyObj) {
  const u8 = pyObj.toJs({ create_proxies: false });
  pyObj.destroy();
  return u8.buffer.slice(u8.byteOffset, u8.byteOffset + u8.byteLength);
}

self.onmessage = async (ev) => {
  const { id, action, args } = ev.data;
  try {
    const py = await initEngine();
    if (action === "init") {
      self.postMessage({ id, ok: true, result: { ready: true } });
    } else if (action === "generate") {
      const fn = py.globals.get("api_generate");
      const out = JSON.parse(fn(JSON.stringify(args)));
      fn.destroy();
      self.postMessage({ id, ok: true, result: out });
    } else if (action === "mesh") {
      const fn = py.globals.get("api_mesh");
      const buf = pyBytesToArrayBuffer(fn(args.token, args.part));
      fn.destroy();
      self.postMessage({ id, ok: true, result: buf }, [buf]);
    } else if (action === "slice") {
      const fn = py.globals.get("api_slice");
      const out = JSON.parse(fn(args.token, args.z));
      fn.destroy();
      self.postMessage({ id, ok: true, result: out });
    } else if (action === "export") {
      const fn = py.globals.get("api_export");
      const buf = pyBytesToArrayBuffer(fn(args.token, args.fmt, args.name, !!args.multicolor, args.printer_profile || "elegoo_cc", args.filament_color || ""));
      fn.destroy();
      self.postMessage({ id, ok: true, result: buf }, [buf]);
    } else {
      throw new Error("Unknown worker action: " + action);
    }
  } catch (err) {
    self.postMessage({ id, ok: false, error: String(err && err.message ? err.message : err) });
  }
};
