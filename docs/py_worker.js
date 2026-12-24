/* Bridge-Strand Studio — In-Browser Pyodide (WebAssembly) 3D CAD Worker
 * Runs the exact same Python core/ modules (NumPy + Shapely/GEOS) directly in the visitor's browser
 * for 100% serverless, free-forever GitHub Pages hosting with zero cold-starts or server limits.
 */

const PYODIDE_CDNS = [
  "https://cdn.jsdelivr.net/pyodide/v0.27.5/full/",
  "https://fastly.jsdelivr.net/pyodide/v0.27.5/full/",
  "https://unpkg.com/pyodide@0.27.5/",
];

const CORE_FILES = [
  "__init__.py",
  "mesh_utils.py",
  "head_and_styling.py",
  "styling_jig.py",
  "ear_hook.py",
  "santa_beard.py",
  "beard_extension.py",
  "christmas_tree.py",
  "grass_grid.py",
  "suspended_scene.py",
  "exporter_3mf.py",
  "profile_elegoo_cc2_04.json",
  "profile_bambu_a1m_04.json",
  "head_scan.bin",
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
      reportProgress("正在加载 NumPy & Shapely CAD 引擎（首次约 5-10 秒，后续秒开）...", 55);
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
    reportProgress("正在装载桥接细丝 3D 生成模块...", 78);
    try { py.FS.mkdir("/home/pyodide/core"); } catch (_) {}

    const base = self.location.href.replace(/\/[^/]*$/, "/");
    let loadedCount = 0;
    await Promise.all(CORE_FILES.map(async (fname) => {
      const resp = await fetch(base + "core/" + fname, { cache: "no-cache" });
      if (!resp.ok) throw new Error("Failed to load core/" + fname + " (" + resp.status + ")");
      if (fname.endsWith(".bin")) {
        const buf = new Uint8Array(await resp.arrayBuffer());
        py.FS.writeFile("/home/pyodide/core/" + fname, buf);
      } else {
        const text = await resp.text();
        py.FS.writeFile("/home/pyodide/core/" + fname, text);
      }
      loadedCount += 1;
      const pct = 78 + Math.round((loadedCount / CORE_FILES.length) * 14);
      reportProgress(`正在装载 3D 内核模块 (${loadedCount}/${CORE_FILES.length})...`, pct);
    }));

    reportProgress("正在编译 CAD 几何管线...", 94);
    await py.runPythonAsync(`
import sys, os, json, uuid, struct, base64, inspect
from dataclasses import fields
import numpy as np

if "/home/pyodide" not in sys.path:
    sys.path.insert(0, "/home/pyodide")

from core.santa_beard import SantaBeardParams, generate_santa_beard
from core.beard_extension import generate_beard_extension
from core.christmas_tree import ChristmasTreeParams, generate_christmas_tree, generate_styled_tree_strands
from core.head_and_styling import generate_styled_santa_strands
from core.styling_jig import generate_styling_jig_kit
from core.ear_hook import generate_ear_hook_kit
from core.grass_grid import GrassGridParams, generate_grass_grid
from core.suspended_scene import SuspendedSceneParams, generate_suspended_scene
from core.mesh_utils import mesh_to_stl_bytes, slice_mesh_segments
from core.exporter_3mf import mesh_to_3mf_bytes

MODEL_CACHE = {}
CACHE_ORDER = []
MAX_CACHE_ITEMS = 8

def _cache_put(token, data):
    MODEL_CACHE[token] = data
    CACHE_ORDER.append(token)
    while len(CACHE_ORDER) > MAX_CACHE_ITEMS:
        old = CACHE_ORDER.pop(0)
        MODEL_CACHE.pop(old, None)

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

PART_3MF_COLORS = {
    "inner_mask": "#E2E8F0",
    "inner_core": "#2D6A4F",
    "topper_star": "#EAB308",
    "base": "#15803D",
    "frame": "#2563EB",
    "subject": "#FACC15",
    "strands": "#FFFFFF",
    "sacrificial_wall": "#F59E0B",
    "parting_plug": "#F97316",
    "beard_comb": "#38BDF8",
    "curl_rod": "#A855F7",
}

MODE_PART_3MF_COLORS = {
    "santa_beard": {
        "inner_mask": "#E2E8F0",
        "strands": "#FFFFFF",
        "sacrificial_wall": "#F59E0B",
        "ext_spine": "#E2E8F0",
        "ext_strands": "#FFFFFF",
        "ext_sacrificial_wall": "#F59E0B",
    },
    "christmas_tree": {
        "base_pedestal": "#6B4423",
        "inner_core": "#2D6A4F",
        "strands": "#40916C",
        "topper_star": "#EAB308",
    },
    "grass_grid": {
        "base": "#15803D",
        "strands": "#22C55E",
        "sacrificial_wall": "#F59E0B",
    },
    "suspended_scene": {
        "frame": "#2563EB",
        "subject": "#FACC15",
        "strands": "#38BDF8",
    },
    "styling_jig": {
        "parting_plug": "#F97316",
        "beard_comb": "#38BDF8",
        "curl_rod": "#A855F7",
    },
    "ear_hooks": {
        "ear_hook_right": "#C84B31",
        "ear_hook_left": "#C84B31",
    },
}

def _export_3mf_compat(verts, tris, model_name, slicer_profile, parts=None, mode=None, multicolor=False, printer_profile="elegoo_cc"):
    sig_params = inspect.signature(mesh_to_3mf_bytes).parameters
    kwargs = {
        "model_name": model_name,
        "slicer_profile": slicer_profile,
    }
    if "multicolor" in sig_params:
        kwargs["multicolor"] = bool(multicolor)
    if "printer_profile" in sig_params:
        kwargs["printer_profile"] = str(printer_profile or "elegoo_cc")
    if parts and "parts" in sig_params:
        valid_parts = {
            k: v for k, v in parts.items()
            if v is not None and len(v[0]) > 0 and len(v[1]) > 0
        }
        if valid_parts:
            kwargs["parts"] = valid_parts
            if "part_colors" in sig_params:
                palette = MODE_PART_3MF_COLORS.get(mode or "", PART_3MF_COLORS)
                kwargs["part_colors"] = {
                    k: palette.get(k, PART_3MF_COLORS.get(k, "#E2E8F0"))
                    for k in valid_parts
                }
    return mesh_to_3mf_bytes(verts, tris, **kwargs)

def _pack_mesh_binary(verts, tris, smooth=False):
    if len(tris) == 0 or len(verts) == 0:
        return struct.pack("<I", 0)
    v0 = verts[tris[:, 0]]
    v1 = verts[tris[:, 1]]
    v2 = verts[tris[:, 2]]
    face_n = np.cross(v1 - v0, v2 - v0)

    out = np.empty((len(tris), 3, 6), dtype=np.float32)
    out[:, 0, 0:3] = v0
    out[:, 1, 0:3] = v1
    out[:, 2, 0:3] = v2

    if smooth:
        v_norm = np.zeros((len(verts), 3), dtype=np.float64)
        np.add.at(v_norm, tris[:, 0], face_n)
        np.add.at(v_norm, tris[:, 1], face_n)
        np.add.at(v_norm, tris[:, 2], face_n)
        v_norm /= np.maximum(np.linalg.norm(v_norm, axis=1, keepdims=True), 1e-12)
        out[:, 0, 3:6] = v_norm[tris[:, 0]]
        out[:, 1, 3:6] = v_norm[tris[:, 1]]
        out[:, 2, 3:6] = v_norm[tris[:, 2]]
    else:
        norms = np.linalg.norm(face_n, axis=1, keepdims=True)
        normals = np.divide(face_n, np.maximum(norms, 1e-12))
        out[:, 0, 3:6] = normals
        out[:, 1, 3:6] = normals
        out[:, 2, 3:6] = normals

    return struct.pack("<I", len(tris)) + out.tobytes()

def api_generate(payload_json):
    payload = json.loads(payload_json)
    mode = payload.get("mode", "santa_beard")
    raw_params = payload.get("params", {})
    custom_stl_b64 = payload.get("custom_stl_b64")
    custom_stl_bytes = None
    if custom_stl_b64:
        if "," in custom_stl_b64:
            custom_stl_b64 = custom_stl_b64.split(",", 1)[1]
        custom_stl_bytes = base64.b64decode(custom_stl_b64)

    if mode == "santa_beard":
        p = _coerce_dataclass(SantaBeardParams, raw_params)
        result = generate_santa_beard(p)
    elif mode == "christmas_tree":
        p = _coerce_dataclass(ChristmasTreeParams, raw_params)
        result = generate_christmas_tree(p)
    elif mode == "grass_grid":
        p = _coerce_dataclass(GrassGridParams, raw_params)
        result = generate_grass_grid(p)
    elif mode == "suspended_scene":
        p = _coerce_dataclass(SuspendedSceneParams, raw_params)
        result = generate_suspended_scene(p, custom_stl_bytes=custom_stl_bytes)
    else:
        return json.dumps({"ok": False, "error": f"Unknown mode: {mode}"})

    token = uuid.uuid4().hex[:12]
    all_v = result["verts"]
    bmin = all_v.min(axis=0).tolist() if len(all_v) else [0, 0, 0]
    bmax = all_v.max(axis=0).tolist() if len(all_v) else [0, 0, 0]
    entry = {
        "mode": mode,
        "verts": result["verts"],
        "tris": result["tris"],
        "parts": result["parts"],
        "preview_parts": result.get("preview_parts", {}),
        "styling_ctx": result.get("styling_ctx") or result.get("styling_context"),
        "stats": result["stats"],
        "bmin": bmin,
        "bmax": bmax,
    }
    _cache_put(token, entry)
    return json.dumps({
        "ok": True,
        "token": token,
        "mode": mode,
        "parts": list(result["parts"].keys()),
        "preview_parts": list(entry["preview_parts"].keys()),
        "stats": result["stats"],
        "bounds": {"min": bmin, "max": bmax},
    }, ensure_ascii=False)

def api_mesh(token, part):
    item = MODEL_CACHE.get(token)
    if not item:
        raise KeyError("Model token expired")
    if part in ("parting_plug", "beard_comb", "curl_rod"):
        if "jig_parts" not in item:
            pdict = item.get("stats", {}).get("params", {})
            mw = float(pdict.get("mouth_half_width", 23.0))
            mbz = float(pdict.get("mouth_bottom_z", 39.0))
            mtz = float(pdict.get("mouth_top_z", 64.0))
            item["jig_parts"] = generate_styling_jig_kit(
                mouth_half_width=mw,
                mouth_height=max(16.0, mtz - mbz),
                mouth_bottom_z=mbz,
                mouth_top_z=mtz,
                total_height=float(pdict.get("total_height", 84.0)),
                jaw_width=float(pdict.get("jaw_width", 136.0)),
                jaw_depth=float(pdict.get("jaw_depth", 82.0)),
                wrap_angle_deg=float(pdict.get("wrap_angle_deg", 88.0)),
                inner_wall_thickness=float(pdict.get("inner_wall_thickness", 2.0)),
            )["parts"]
        v, t = item["jig_parts"][part]
    elif part == "all":
        v, t = item["verts"], item["tris"]
    elif part in item["parts"]:
        v, t = item["parts"][part]
    elif part in item.get("preview_parts", {}):
        v, t = item["preview_parts"][part]
    else:
        raise KeyError(f"Unknown part: {part}")
    return _pack_mesh_binary(v, t, smooth=(part in ("mannequin_head", "santa_hat_red", "santa_hat_trim", "ear_straps", "subject")))

def api_restyle(token, droop, curl, part="styled_strands"):
    item = MODEL_CACHE.get(token)
    ctx = item.get("styling_ctx") if item else None
    if not ctx:
        raise KeyError("No styling context")
    if ctx.get("kind") == "christmas_tree":
        sv, st = generate_styled_tree_strands(
            strand_meta=ctx["strand_meta"],
            strand_width=ctx["strand_width"],
            strand_height=ctx["strand_height"],
            tree_height=ctx["tree_height"],
            droop=float(droop),
            curl=float(curl),
        )
        item["preview_parts"]["styled_strands"] = (sv, st)
        return _pack_mesh_binary(sv, st)
    if part == "ext_styled_preview" and ctx.get("ext_ctx"):
        ectx = ctx["ext_ctx"]
        ev, et = generate_styled_santa_strands(
            strand_meta=ectx["strand_meta"],
            strand_width=ctx["strand_width"],
            strand_height=ctx["strand_height"],
            mouth_top_z=999.0,
            s_max=ctx["s_max"],
            shift=ectx["shift"],
            droop=float(droop),
            curl=float(curl),
        )
        item["preview_parts"]["ext_styled_preview"] = (ev, et)
        return _pack_mesh_binary(ev, et)
    sv, st = generate_styled_santa_strands(
        strand_meta=ctx["strand_meta"],
        strand_width=ctx["strand_width"],
        strand_height=ctx["strand_height"],
        mouth_top_z=ctx["mouth_top_z"],
        s_max=ctx["s_max"],
        shift=ctx["shift"],
        droop=float(droop),
        curl=float(curl),
    )
    item["preview_parts"]["styled_strands"] = (sv, st)
    return _pack_mesh_binary(sv, st)

def api_export_extension(token, fmt, multicolor=False, printer_profile="elegoo_cc"):
    item = MODEL_CACHE.get(token)
    if item and item.get("styling_ctx") and "params" in item["styling_ctx"]:
        bp = item["styling_ctx"]["params"]
    else:
        bp = SantaBeardParams(enable_extension=True)
    ext = generate_beard_extension(bp)
    if fmt == "stl":
        return mesh_to_stl_bytes(ext["verts"], ext["tris"], header_text="Santa Beard Chin Extension")
    return _export_3mf_compat(
        ext["verts"], ext["tris"],
        model_name="santa_beard_extension",
        slicer_profile=ext["stats"]["slicer_profile"],
        parts=ext.get("parts"),
        mode="santa_beard",
        multicolor=multicolor,
        printer_profile=printer_profile,
    )

def api_slice(token, z):
    item = MODEL_CACHE.get(token)
    if not item:
        raise KeyError("Model token expired")
    segs = slice_mesh_segments(item["verts"], item["tris"], float(z))
    return json.dumps({
        "z": float(z),
        "segments": segs,
        "min": item["bmin"][:2],
        "max": item["bmax"][:2],
    })

def api_export(token, fmt, name, multicolor=False, printer_profile="elegoo_cc", filament_color=""):
    item = MODEL_CACHE.get(token)
    if not item:
        raise KeyError("Model token expired")
    if fmt == "stl":
        return mesh_to_stl_bytes(item["verts"], item["tris"], header_text=f"Bridge-Strand Studio: {name}")
    sp = dict(item["stats"].get("slicer_profile", {}))
    if isinstance(filament_color, str) and filament_color.startswith("#") and len(filament_color) == 7:
        sp["filament_color"] = filament_color.upper()
    return _export_3mf_compat(
        item["verts"], item["tris"],
        model_name=name,
        slicer_profile=sp,
        parts=item.get("parts"),
        mode=item.get("mode") or item["stats"].get("mode"),
        multicolor=multicolor,
        printer_profile=printer_profile,
    )

def api_export_ear_hooks(token, fmt, multicolor=False, printer_profile="elegoo_cc"):
    jw, hr, wt = 136.0, 2.80, 2.00
    item = MODEL_CACHE.get(token)
    if item:
        pdict = item.get("stats", {}).get("params", {})
        jw = float(pdict.get("jaw_width", 136.0))
        hr = float(pdict.get("strap_hole_radius", 2.80))
        wt = float(pdict.get("inner_wall_thickness", 2.00))
    hooks = generate_ear_hook_kit(jaw_width=jw, strap_hole_radius=hr, inner_wall_thickness=wt)
    if fmt == "stl":
        return mesh_to_stl_bytes(hooks["verts"], hooks["tris"], header_text="Santa Beard Printable Ear Hooks")
    return _export_3mf_compat(
        hooks["verts"], hooks["tris"],
        model_name="santa_beard_ear_hooks",
        slicer_profile=hooks["stats"]["slicer_profile"],
        parts=hooks.get("parts"),
        mode="ear_hooks",
        multicolor=multicolor,
        printer_profile=printer_profile,
    )

def api_export_jig(token, fmt, multicolor=False, printer_profile="elegoo_cc"):
    jig_kw = dict(mouth_half_width=23.0, mouth_height=25.0)
    item = MODEL_CACHE.get(token)
    if item:
        pdict = item.get("stats", {}).get("params", {})
        mw = float(pdict.get("mouth_half_width", 23.0))
        mbz = float(pdict.get("mouth_bottom_z", 39.0))
        mtz = float(pdict.get("mouth_top_z", 64.0))
        jig_kw = dict(
            mouth_half_width=mw,
            mouth_height=max(16.0, mtz - mbz),
            mouth_bottom_z=mbz,
            mouth_top_z=mtz,
            total_height=float(pdict.get("total_height", 84.0)),
            jaw_width=float(pdict.get("jaw_width", 136.0)),
            jaw_depth=float(pdict.get("jaw_depth", 82.0)),
            wrap_angle_deg=float(pdict.get("wrap_angle_deg", 88.0)),
            inner_wall_thickness=float(pdict.get("inner_wall_thickness", 2.0)),
        )
    jig = generate_styling_jig_kit(**jig_kw)
    if fmt == "stl":
        return mesh_to_stl_bytes(jig["verts"], jig["tris"], header_text="Santa Beard 70C Styling Jig")
    return _export_3mf_compat(
        jig["verts"], jig["tris"],
        model_name="santa_beard_styling_jig",
        slicer_profile=jig["stats"]["slicer_profile"],
        parts=jig.get("parts"),
        mode="styling_jig",
        multicolor=multicolor,
        printer_profile=printer_profile,
    )
`);
    pyodide = py;
    reportProgress("引擎就绪，正在生成 3D 模型...", 100);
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
  // Slice into a dedicated transferable ArrayBuffer
  return u8.buffer.slice(u8.byteOffset, u8.byteOffset + u8.byteLength);
}

self.onmessage = async (ev) => {
  const { id, action, args } = ev.data;
  try {
    const py = await initEngine();
    if (action === "init") {
      self.postMessage({ id, ok: true, result: { ready: true } });
      return;
    }
    if (action === "generate") {
      const fn = py.globals.get("api_generate");
      const jsonStr = fn(JSON.stringify(args));
      fn.destroy();
      self.postMessage({ id, ok: true, result: JSON.parse(jsonStr) });
    } else if (action === "mesh") {
      const fn = py.globals.get("api_mesh");
      const res = fn(args.token, args.part);
      fn.destroy();
      const buf = pyBytesToArrayBuffer(res);
      self.postMessage({ id, ok: true, result: buf }, [buf]);
    } else if (action === "restyle") {
      const fn = py.globals.get("api_restyle");
      const res = fn(args.token, args.droop, args.curl, args.part || "styled_strands");
      fn.destroy();
      const buf = pyBytesToArrayBuffer(res);
      self.postMessage({ id, ok: true, result: buf }, [buf]);
    } else if (action === "export_extension") {
      const fn = py.globals.get("api_export_extension");
      const res = fn(args.token, args.fmt || "3mf", !!args.multicolor, args.printer_profile || "elegoo_cc");
      fn.destroy();
      const buf = pyBytesToArrayBuffer(res);
      self.postMessage({ id, ok: true, result: buf }, [buf]);
    } else if (action === "slice") {
      const fn = py.globals.get("api_slice");
      const jsonStr = fn(args.token, args.z);
      fn.destroy();
      self.postMessage({ id, ok: true, result: JSON.parse(jsonStr) });
    } else if (action === "export") {
      const fn = py.globals.get("api_export");
      const res = fn(args.token, args.fmt, args.name, !!args.multicolor, args.printer_profile || "elegoo_cc", args.filament_color || "");
      fn.destroy();
      const buf = pyBytesToArrayBuffer(res);
      self.postMessage({ id, ok: true, result: buf }, [buf]);
    } else if (action === "export_ear_hooks") {
      const fn = py.globals.get("api_export_ear_hooks");
      const res = fn(args.token, args.fmt || "3mf", !!args.multicolor, args.printer_profile || "elegoo_cc");
      fn.destroy();
      const buf = pyBytesToArrayBuffer(res);
      self.postMessage({ id, ok: true, result: buf }, [buf]);
    } else if (action === "export_jig") {
      const fn = py.globals.get("api_export_jig");
      const res = fn(args.token, args.fmt || "3mf", !!args.multicolor, args.printer_profile || "elegoo_cc");
      fn.destroy();
      const buf = pyBytesToArrayBuffer(res);
      self.postMessage({ id, ok: true, result: buf }, [buf]);
    } else {
      throw new Error("Unknown worker action: " + action);
    }
  } catch (err) {
    self.postMessage({ id, ok: false, error: String(err && err.message ? err.message : err) });
  }
};
