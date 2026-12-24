/* Gear Unicorn Studio — In-Browser Pyodide v0.29.3 (WASM) Worker
 * Runs identical pure NumPy + Shapely core modules with zero server needed.
 */

const PYODIDE_CDNS = [
  "https://cdn.jsdelivr.net/pyodide/v0.29.3/full/",
  "https://fastly.jsdelivr.net/pyodide/v0.29.3/full/",
  "https://cdn.jsdelivr.net/pyodide/v0.28.3/full/",
];

const CORE_FILES = [
  "__init__.py",
  "unicorn_kinematics.py",
  "unicorn_generator.py",
  "exporter_3mf.py",
  "profile_elegoo_cc2_04.json",
  "profile_bambu_a1m_04.json",
];

const BASE_URL = self.location.href.replace(/\/[^/]*$/, "/");

let pyodide = null;
let initPromise = null;

function reportProgress(message, percent = null) {
  self.postMessage({ type: "progress", message, percent });
}

async function loadPyodideWithFallback() {
  let lastErr = null;
  for (const cdn of PYODIDE_CDNS) {
    try {
      reportProgress("正在加载在线 3D 引擎…", 16);
      importScripts(cdn + "pyodide.js");
      reportProgress("正在初始化运行时…", 34);
      const py = await loadPyodide({ indexURL: cdn });
      reportProgress("正在加载几何内核 (NumPy + Shapely)…", 54);
      await py.loadPackage(["numpy", "shapely"]);
      try {
        reportProgress("正在加载缩略图模块…", 70);
        await py.loadPackage(["pillow"]);
      } catch (pe) {
        console.warn("Pillow optional load skipped:", pe);
      }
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
    reportProgress("正在装载齿轮飞马模块…", 82);
    try { py.FS.mkdir("/home/pyodide/core"); } catch (_) {}

    let done = 0;
    await Promise.all(CORE_FILES.map(async (fname) => {
      const resp = await fetch(BASE_URL + "core/" + fname, { cache: "no-cache" });
      if (!resp.ok) throw new Error(`Failed to fetch core/${fname} (${resp.status})`);
      py.FS.writeFile("/home/pyodide/core/" + fname, await resp.text());
      done += 1;
      reportProgress(`正在装载齿轮飞马模块 (${done}/${CORE_FILES.length})`, 82 + Math.round((done / CORE_FILES.length) * 14));
    }));

    await py.runPythonAsync(`
import sys, json, struct, base64, zipfile, io
import numpy as np

if "/home/pyodide" not in sys.path:
    sys.path.insert(0, "/home/pyodide")

from core.unicorn_generator import UnicornDesignParams, build_unicorn_design
from core.exporter_3mf import export_all_plates_3mf, export_single_plate_3mf

def _pack_mesh_b64(verts, tris):
    v = np.asarray(verts, dtype=np.float32)
    t = np.asarray(tris, dtype=np.int32)
    if len(t) == 0:
        return base64.b64encode(struct.pack("<I", 0)).decode("ascii")
    p0, p1, p2 = v[t[:, 0]], v[t[:, 1]], v[t[:, 2]]
    fn = np.cross(p1 - p0, p2 - p0)
    ln = np.linalg.norm(fn, axis=1, keepdims=True)
    fn = np.divide(fn, np.maximum(ln, 1e-8))
    buf = np.empty((len(t), 3, 6), dtype=np.float32)
    buf[:, 0, :3] = p0
    buf[:, 1, :3] = p1
    buf[:, 2, :3] = p2
    buf[:, 0, 3:] = fn
    buf[:, 1, 3:] = fn
    buf[:, 2, 3:] = fn
    return base64.b64encode(struct.pack("<I", len(t)) + buf.tobytes()).decode("ascii")

def _params_from_dict(d):
    valid = set(UnicornDesignParams.__dataclass_fields__.keys())
    kw = {}
    for k, v in (d or {}).items():
        if k not in valid:
            continue
        if k in ("printer_profile", "color_theme"):
            kw[k] = str(v)
        else:
            try:
                kw[k] = float(v)
            except (TypeError, ValueError):
                pass
    if "scale" in kw: kw["scale"] = max(0.75, min(1.25, kw["scale"]))
    if "clearance" in kw: kw["clearance"] = max(0.12, min(0.50, kw["clearance"]))
    if "crank_radius" in kw: kw["crank_radius"] = max(3.8, min(7.0, kw["crank_radius"]))
    if "wing_span" in kw: kw["wing_span"] = max(0.75, min(1.30, kw["wing_span"]))
    if "gear_backlash" in kw: kw["gear_backlash"] = max(0.12, min(0.50, kw["gear_backlash"]))
    if "plate_thickness" in kw: kw["plate_thickness"] = max(2.8, min(4.8, kw["plate_thickness"]))
    return UnicornDesignParams(**kw)

def _serialize_design(design):
    asm_out = []
    for ap in design["assembly_parts"]:
        asm_out.append({
            "id": ap["id"],
            "name": ap["name"],
            "color_key": ap["color_key"],
            "color": ap["color"],
            "pos": ap["pos"],
            "rot_xz": ap["rot_xz"],
            "step": ap["step"],
            "explode": ap["explode"],
            "kin_role": ap["kin_role"],
            "mesh_b64": _pack_mesh_b64(ap["verts"], ap["tris"]),
        })
    plates_out = []
    for pl in design["plates"]:
        items_out = [{
            "name": it["name"],
            "size_mm": it["size_mm"],
            "bbox_2d": it["bbox_2d"],
            "mesh_b64": _pack_mesh_b64(it["verts"], it["tris"]),
        } for it in pl["items"]]
        plates_out.append({
            "index": pl["index"],
            "color_key": pl["color_key"],
            "color_name": pl["color_name"],
            "color_en": pl.get("color_en", ""),
            "series": pl.get("series", "ELEGOO PLA Matte"),
            "color_hex": pl["color_hex"],
            "title": pl["title"],
            "part_count": pl["part_count"],
            "footprint_mm": pl["footprint_mm"],
            "fits_bed": pl["fits_bed"],
            "est_grams": pl["est_grams"],
            "est_minutes": pl["est_minutes"],
            "items": items_out,
        })
    return {
        "params": design["params"],
        "palette": design["palette"],
        "kinematics": design["kinematics"],
        "assembly_parts": asm_out,
        "plates": plates_out,
        "assembly_steps": design["assembly_steps"],
        "bom": design["bom"],
        "stats": design["stats"],
    }

def rpc_generate(params_json):
    params = _params_from_dict(json.loads(params_json))
    design = build_unicorn_design(params)
    return json.dumps(_serialize_design(design), ensure_ascii=False)

def rpc_export_3mf(params_json, plate_index):
    params = _params_from_dict(json.loads(params_json))
    design = build_unicorn_design(params)
    if plate_index is None or int(plate_index) <= 0:
        data = export_all_plates_3mf(design)
        fname = f"GearUnicorn_AllPlates_{params.printer_profile}.3mf"
    else:
        pi = int(plate_index)
        pl = next((x for x in design["plates"] if x["index"] == pi), None)
        if pl is None:
            raise ValueError(f"Plate {pi} not found")
        data = export_single_plate_3mf(
            pl,
            printer_profile=params.printer_profile,
            layer_height=params.layer_height,
            recipe={"tool": "gear_unicorn_studio", "version": 1, "params": design["params"]},
        )
        fname = f"GearUnicorn_Plate{pi}_{pl['color_key']}.3mf"
    return (fname, base64.b64encode(data).decode("ascii"))

def rpc_import_recipe(raw_b64):
    raw = base64.b64decode(raw_b64)
    if raw[:2] == b"PK":
        with zipfile.ZipFile(io.BytesIO(raw), "r") as zf:
            if "Metadata/gear_unicorn_recipe.json" not in zf.namelist():
                raise ValueError("该 .3MF 不包含齿轮飞马工坊配方")
            rec = json.loads(zf.read("Metadata/gear_unicorn_recipe.json").decode("utf-8"))
    else:
        rec = json.loads(raw.decode("utf-8"))
    params = _params_from_dict(rec.get("params", rec))
    design = build_unicorn_design(params)
    return json.dumps(_serialize_design(design), ensure_ascii=False)
`);

    pyodide = py;
    reportProgress("在线 3D 引擎已就绪", 100);
    return py;
  })();
  return initPromise;
}

function bytesToBase64(bytes) {
  let bin = "";
  const chunk = 0x8000;
  for (let i = 0; i < bytes.length; i += chunk) {
    bin += String.fromCharCode.apply(null, bytes.subarray(i, i + chunk));
  }
  return btoa(bin);
}

self.onmessage = async (e) => {
  const { id, action, payload } = e.data || {};
  try {
    const py = await initEngine();
    if (action === "generate") {
      py.globals.set("_p_json", JSON.stringify(payload.params || {}));
      const resJson = py.runPython("rpc_generate(_p_json)");
      self.postMessage({ id, ok: true, result: JSON.parse(resJson) });
      return;
    }
    if (action === "export_3mf") {
      py.globals.set("_p_json", JSON.stringify(payload.params || {}));
      py.globals.set("_p_idx", payload.plate_index == null ? null : Number(payload.plate_index));
      const out = py.runPython("rpc_export_3mf(_p_json, _p_idx)");
      const fname = out.get(0);
      const b64 = out.get(1);
      out.destroy();
      self.postMessage({ id, ok: true, result: { filename: fname, bytes_b64: b64 } });
      return;
    }
    if (action === "import_recipe") {
      const b64 = bytesToBase64(new Uint8Array(payload.bytes));
      py.globals.set("_r_b64", b64);
      const resJson = py.runPython("rpc_import_recipe(_r_b64)");
      self.postMessage({ id, ok: true, result: JSON.parse(resJson) });
      return;
    }
    throw new Error("Unknown worker action: " + action);
  } catch (err) {
    self.postMessage({ id, ok: false, error: err && err.message ? err.message : String(err) });
  }
};
