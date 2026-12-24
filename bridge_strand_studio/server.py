"""
Bridge-Strand Studio — Local Web 3D Parametric Model Generator Server.
Zero external web framework dependencies (uses Python stdlib ThreadingHTTPServer).
Supports:
  - Mode A: Wearable Santa Claus Beard / Hairizer (sacrificial wall + radial bridge strands)
  - Mode B: Gridfinity / Custom Grass & Brush Array (90-deg side-lying + dual shared sacrificial wall)
  - Mode C: Framed Suspended Scene (Rain Curtain with raycast occlusion / Water Suspension + STL import / String Art)
  - Real-time Z-layer slice inspector
  - One-click binary .STL and Bambu/OrcaSlicer-ready .3MF export
"""
from __future__ import annotations
import base64
import inspect
import json
import os
import struct
import sys
import threading
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs
from dataclasses import fields
from typing import Dict, Any
import numpy as np

ROOT_DIR = os.path.dirname(os.path.abspath(__file__))
WEB_DIR = os.path.join(ROOT_DIR, "web")
sys.path.insert(0, ROOT_DIR)

from core.santa_beard import SantaBeardParams, generate_santa_beard
from core.beard_extension import generate_beard_extension
from core.head_and_styling import generate_styled_santa_strands
from core.styling_jig import generate_styling_jig_kit
from core.ear_hook import generate_ear_hook_kit
from core.christmas_tree import ChristmasTreeParams, generate_christmas_tree, generate_styled_tree_strands
from core.grass_grid import GrassGridParams, generate_grass_grid
from core.suspended_scene import SuspendedSceneParams, generate_suspended_scene
from core.mesh_utils import mesh_to_stl_bytes, slice_mesh_segments
from core.exporter_3mf import mesh_to_3mf_bytes

# Thread-safe in-memory LRU cache supporting multiple simultaneous online users
CACHE_LOCK = threading.Lock()
MODEL_CACHE: Dict[str, Dict[str, Any]] = {}
CACHE_ORDER = []
MAX_CACHE_ITEMS = 24
MAX_UPLOAD_BYTES = 16 * 1024 * 1024  # 16 MB safety cap for custom STL uploads


def _cache_put(token: str, data: Dict[str, Any]):
    with CACHE_LOCK:
        MODEL_CACHE[token] = data
        CACHE_ORDER.append(token)
        while len(CACHE_ORDER) > MAX_CACHE_ITEMS:
            old = CACHE_ORDER.pop(0)
            MODEL_CACHE.pop(old, None)


def _cache_get(token: str):
    with CACHE_LOCK:
        return MODEL_CACHE.get(token)


def _coerce_dataclass(cls, raw: Dict[str, Any]):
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


# AMS multi-part hex colors for Bambu Studio / OrcaSlicer 3MF import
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


_VALID_PRINTER_PROFILES = {"elegoo_cc", "a1_mini", "standard"}


def _parse_export_options(qs: Dict[str, Any]) -> tuple[bool, str]:
    raw_mc = (qs.get("multicolor") or ["0"])[0].strip().lower()
    multicolor = raw_mc in ("1", "true", "yes")
    raw_printer = (qs.get("printer") or ["elegoo_cc"])[0].strip().lower()
    printer_profile = raw_printer if raw_printer in _VALID_PRINTER_PROFILES else "elegoo_cc"
    return multicolor, printer_profile


def _export_3mf_compat(
    verts: np.ndarray,
    tris: np.ndarray,
    model_name: str,
    slicer_profile: Dict[str, Any],
    parts: Dict[str, Any] | None = None,
    mode: str | None = None,
    multicolor: bool = False,
    printer_profile: str = "elegoo_cc",
) -> bytes:
    """Call mesh_to_3mf_bytes with defensive multi-part / AMS color / printer profile detection."""
    sig_params = inspect.signature(mesh_to_3mf_bytes).parameters
    kwargs: Dict[str, Any] = {
        "model_name": model_name,
        "slicer_profile": slicer_profile,
    }
    if "multicolor" in sig_params:
        kwargs["multicolor"] = bool(multicolor)
    if "printer_profile" in sig_params:
        kwargs["printer_profile"] = printer_profile if printer_profile in _VALID_PRINTER_PROFILES else "elegoo_cc"
    if parts and "parts" in sig_params:
        valid_parts = {
            k: v for k, v in parts.items()
            if v is not None and len(v[0]) > 0 and len(v[1]) > 0
        }
        if valid_parts:
            kwargs["parts"] = valid_parts
            if multicolor and "part_colors" in sig_params:
                palette = MODE_PART_3MF_COLORS.get(mode or "", PART_3MF_COLORS)
                kwargs["part_colors"] = {
                    k: palette.get(k, PART_3MF_COLORS.get(k, "#E2E8F0"))
                    for k in valid_parts
                }
    return mesh_to_3mf_bytes(verts, tris, **kwargs)


def _pack_mesh_binary(verts: np.ndarray, tris: np.ndarray, smooth: bool = False) -> bytes:
    """
    Pack unindexed triangle positions + normals (flat or smooth vertex-averaged) as Float32 binary:
    Header: <uint32 tri_count>
    Payload: tri_count * 3 vertices * 6 floats (px, py, pz, nx, ny, nz)
    """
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
        # Area-weighted smooth vertex normals!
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


class StudioHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        # Quiet clean logs
        sys.stderr.write(f"[Studio] {self.address_string()} - {format % args}\n")

    def _send_json(self, obj: Any, status: int = 200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_bytes(self, data: bytes, content_type: str, filename: str | None = None):
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)

        if path == "/" or path == "/index.html":
            idx_path = os.path.join(WEB_DIR, "index.html")
            with open(idx_path, "rb") as f:
                self._send_bytes(f.read(), "text/html; charset=utf-8")
            return

        if path.startswith("/assets/"):
            assets_root = os.path.realpath(os.path.join(WEB_DIR, "assets"))
            rel = path[len("/assets/"):].lstrip("/\\")
            target = os.path.realpath(os.path.join(assets_root, rel))
            if target.startswith(assets_root + os.sep) and os.path.isfile(target):
                ext = os.path.splitext(target)[1].lower()
                mime_map = {
                    ".webp": "image/webp",
                    ".png": "image/png",
                    ".jpg": "image/jpeg",
                    ".jpeg": "image/jpeg",
                    ".svg": "image/svg+xml",
                }
                with open(target, "rb") as f:
                    self._send_bytes(f.read(), mime_map.get(ext, "application/octet-stream"))
                return
            self._send_json({"error": "Asset not found"}, 404)
            return

        if path == "/api/health":
            self._send_json({"ok": True, "service": "Bridge-Strand Studio"})
            return

        if path == "/api/mesh":
            token = (qs.get("token") or [""])[0]
            part = (qs.get("part") or ["all"])[0]
            item = _cache_get(token)
            if not item:
                self._send_json({"error": "Model token expired"}, 404)
                return
            if part == "all":
                v, t = item["verts"], item["tris"]
            elif part in item["parts"]:
                v, t = item["parts"][part]
            elif part in item.get("preview_parts", {}):
                v, t = item["preview_parts"][part]
            elif part in ("parting_plug", "beard_comb", "curl_rod"):
                jig = item.get("jig_cache")
                if jig is None:
                    jig_kw: Dict[str, Any] = dict(mouth_half_width=23.0, mouth_height=25.0)
                    if "styling_ctx" in item and "params" in item["styling_ctx"]:
                        bp = item["styling_ctx"]["params"]
                        jig_kw = dict(
                            mouth_half_width=bp.mouth_half_width,
                            mouth_height=max(16.0, bp.mouth_top_z - bp.mouth_bottom_z),
                            mouth_bottom_z=bp.mouth_bottom_z,
                            mouth_top_z=bp.mouth_top_z,
                            total_height=bp.total_height,
                            jaw_width=bp.jaw_width,
                            jaw_depth=bp.jaw_depth,
                            wrap_angle_deg=bp.wrap_angle_deg,
                            inner_wall_thickness=bp.inner_wall_thickness,
                        )
                    jig = generate_styling_jig_kit(**jig_kw)
                    item["jig_cache"] = jig
                v, t = jig["parts"][part]
            else:
                self._send_json({"error": f"Unknown part {part}"}, 404)
                return
            self._send_bytes(_pack_mesh_binary(v, t, smooth=(part in ("mannequin_head", "santa_hat_red", "santa_hat_trim", "ear_straps", "subject"))), "application/octet-stream")
            return

        if path == "/api/restyle":
            token = (qs.get("token") or [""])[0]
            droop = float((qs.get("droop") or ["1.0"])[0])
            curl = float((qs.get("curl") or ["0.65"])[0])
            part_req = (qs.get("part") or ["styled_strands"])[0]
            item = _cache_get(token)
            if not item or "styling_ctx" not in item:
                self._send_json({"error": "Styling context unavailable"}, 404)
                return
            ctx = item["styling_ctx"]
            if ctx.get("kind") == "christmas_tree":
                sv, st = generate_styled_tree_strands(
                    strand_meta=ctx["strand_meta"],
                    strand_width=ctx["strand_width"],
                    strand_height=ctx["strand_height"],
                    tree_height=ctx["tree_height"],
                    droop=droop,
                    curl=curl,
                )
                item["preview_parts"]["styled_strands"] = (sv, st)
                self._send_bytes(_pack_mesh_binary(sv, st), "application/octet-stream")
                return
            if part_req == "ext_styled_preview" and ctx.get("ext_ctx"):
                ectx = ctx["ext_ctx"]
                ev, et = generate_styled_santa_strands(
                    strand_meta=ectx["strand_meta"],
                    strand_width=ctx["strand_width"],
                    strand_height=ctx["strand_height"],
                    mouth_top_z=999.0,
                    s_max=ctx["s_max"],
                    shift=ectx["shift"],
                    droop=droop,
                    curl=curl,
                )
                item["preview_parts"]["ext_styled_preview"] = (ev, et)
                self._send_bytes(_pack_mesh_binary(ev, et), "application/octet-stream")
                return
            sv, st = generate_styled_santa_strands(
                strand_meta=ctx["strand_meta"],
                strand_width=ctx["strand_width"],
                strand_height=ctx["strand_height"],
                mouth_top_z=ctx["mouth_top_z"],
                s_max=ctx["s_max"],
                shift=ctx["shift"],
                droop=droop,
                curl=curl,
            )
            item["preview_parts"]["styled_strands"] = (sv, st)
            self._send_bytes(_pack_mesh_binary(sv, st), "application/octet-stream")
            return

        if path == "/api/export/extension":
            token = (qs.get("token") or [""])[0]
            multicolor, printer_profile = _parse_export_options(qs)
            item = _cache_get(token)
            if item and "styling_ctx" in item and "params" in item["styling_ctx"]:
                bp = item["styling_ctx"]["params"]
            else:
                bp = SantaBeardParams(enable_extension=True)
            ext = generate_beard_extension(bp)
            mf_bytes = _export_3mf_compat(
                ext["verts"], ext["tris"],
                model_name="santa_beard_extension",
                slicer_profile=ext["stats"]["slicer_profile"],
                parts=ext.get("parts"),
                mode="santa_beard",
                multicolor=multicolor,
                printer_profile=printer_profile,
            )
            self._send_bytes(mf_bytes, "model/3mf", filename="santa_beard_extension.3mf")
            return

        if path == "/api/export/ear_hooks":
            token = (qs.get("token") or [""])[0]
            multicolor, printer_profile = _parse_export_options(qs)
            jw, hr, wt = 136.0, 2.80, 2.00
            item = _cache_get(token)
            if item and "styling_ctx" in item and "params" in item["styling_ctx"]:
                bp = item["styling_ctx"]["params"]
                jw = bp.jaw_width
                hr = bp.strap_hole_radius
                wt = bp.inner_wall_thickness
            hooks = generate_ear_hook_kit(
                jaw_width=jw,
                strap_hole_radius=hr,
                inner_wall_thickness=wt,
            )
            mf_bytes = _export_3mf_compat(
                hooks["verts"], hooks["tris"],
                model_name="santa_beard_ear_hooks",
                slicer_profile=hooks["stats"]["slicer_profile"],
                parts=hooks.get("parts"),
                mode="ear_hooks",
                multicolor=multicolor,
                printer_profile=printer_profile,
            )
            self._send_bytes(mf_bytes, "model/3mf", filename="santa_beard_ear_hooks.3mf")
            return

        if path == "/api/export/jig":
            token = (qs.get("token") or [""])[0]
            multicolor, printer_profile = _parse_export_options(qs)
            item = _cache_get(token)
            jig_kw: Dict[str, Any] = dict(mouth_half_width=23.0, mouth_height=25.0)
            if item and "styling_ctx" in item and "params" in item["styling_ctx"]:
                bp = item["styling_ctx"]["params"]
                jig_kw = dict(
                    mouth_half_width=bp.mouth_half_width,
                    mouth_height=max(16.0, bp.mouth_top_z - bp.mouth_bottom_z),
                    mouth_bottom_z=bp.mouth_bottom_z,
                    mouth_top_z=bp.mouth_top_z,
                    total_height=bp.total_height,
                    jaw_width=bp.jaw_width,
                    jaw_depth=bp.jaw_depth,
                    wrap_angle_deg=bp.wrap_angle_deg,
                    inner_wall_thickness=bp.inner_wall_thickness,
                )
            jig = generate_styling_jig_kit(**jig_kw)
            mf_bytes = _export_3mf_compat(
                jig["verts"], jig["tris"],
                model_name="santa_beard_styling_jig",
                slicer_profile=jig["stats"]["slicer_profile"],
                parts=jig.get("parts"),
                mode="styling_jig",
                multicolor=multicolor,
                printer_profile=printer_profile,
            )
            self._send_bytes(mf_bytes, "model/3mf", filename="santa_beard_styling_jig.3mf")
            return

        if path == "/api/slice":
            token = (qs.get("token") or [""])[0]
            z_val = float((qs.get("z") or ["1.5"])[0])
            item = _cache_get(token)
            if not item:
                self._send_json({"error": "Model token expired"}, 404)
                return
            segs = slice_mesh_segments(item["verts"], item["tris"], z_val)
            vmin = item["verts"].min(axis=0).tolist()
            vmax = item["verts"].max(axis=0).tolist()
            self._send_json({"z": z_val, "segments": segs, "min": vmin, "max": vmax})
            return

        if path == "/api/export/stl":
            token = (qs.get("token") or [""])[0]
            name = (qs.get("name") or ["bridge_strand_model"])[0]
            safe_name = "".join(c for c in name if c.isalnum() or c in ("-", "_", ".")).strip(".") or "model"
            while ".." in safe_name:
                safe_name = safe_name.replace("..", ".")
            item = _cache_get(token)
            if not item:
                self._send_json({"error": "Model token expired"}, 404)
                return
            stl_bytes = mesh_to_stl_bytes(item["verts"], item["tris"], header_text=f"Bridge-Strand Studio - {safe_name}")
            self._send_bytes(stl_bytes, "application/sla", filename=f"{safe_name}.stl")
            return

        if path == "/api/export/3mf":
            token = (qs.get("token") or [""])[0]
            name = (qs.get("name") or ["bridge_strand_model"])[0]
            multicolor, printer_profile = _parse_export_options(qs)
            safe_name = "".join(c for c in name if c.isalnum() or c in ("-", "_", ".")).strip(".") or "model"
            while ".." in safe_name:
                safe_name = safe_name.replace("..", ".")
            item = _cache_get(token)
            if not item:
                self._send_json({"error": "Model token expired"}, 404)
                return
            sp = dict(item["stats"].get("slicer_profile", {}))
            raw_col = (qs.get("color") or [""])[0].strip()
            if raw_col.startswith("#") and len(raw_col) == 7:
                sp["filament_color"] = raw_col.upper()
            mf_bytes = _export_3mf_compat(
                item["verts"], item["tris"],
                model_name=safe_name,
                slicer_profile=sp,
                parts=item.get("parts"),
                mode=item["stats"].get("mode"),
                multicolor=multicolor,
                printer_profile=printer_profile,
            )
            self._send_bytes(mf_bytes, "model/3mf", filename=f"{safe_name}.3mf")
            return

        self._send_json({"error": "Not found"}, 404)

    def do_POST(self):
        parsed = urlparse(self.path)
        if parsed.path != "/api/generate":
            self._send_json({"error": "Not found"}, 404)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length > MAX_UPLOAD_BYTES:
                self._send_json({"ok": False, "error": "上传文件超过 16MB 限制"}, 413)
                return
            raw_body = self.rfile.read(length)
            payload = json.loads(raw_body.decode("utf-8"))
            mode = payload.get("mode", "santa_beard")
            raw_params = payload.get("params", {})

            if mode == "santa_beard":
                p = _coerce_dataclass(SantaBeardParams, raw_params)
                res = generate_santa_beard(p)
            elif mode == "christmas_tree":
                p = _coerce_dataclass(ChristmasTreeParams, raw_params)
                res = generate_christmas_tree(p)
            elif mode == "grass_grid":
                p = _coerce_dataclass(GrassGridParams, raw_params)
                res = generate_grass_grid(p)
            elif mode == "suspended_scene":
                p = _coerce_dataclass(SuspendedSceneParams, raw_params)
                stl_b64 = payload.get("custom_stl_b64")
                stl_bytes = base64.b64decode(stl_b64) if stl_b64 else None
                res = generate_suspended_scene(p, custom_stl_bytes=stl_bytes)
            else:
                self._send_json({"error": f"Unknown mode: {mode}"}, 400)
                return

            token = uuid.uuid4().hex[:12]
            _cache_put(token, res)
            part_names = list(res["parts"].keys())
            preview_names = list(res.get("preview_parts", {}).keys())
            vmin = res["verts"].min(axis=0).tolist()
            vmax = res["verts"].max(axis=0).tolist()
            self._send_json({
                "ok": True,
                "token": token,
                "parts": part_names,
                "preview_parts": preview_names,
                "bounds": {"min": vmin, "max": vmax},
                "stats": res["stats"],
            })
        except Exception as e:
            import traceback
            traceback.print_exc()
            self._send_json({"ok": False, "error": str(e)}, 500)


def run_server(port: int = 8765, open_browser: bool = True, host: str | None = None):
    bind_host = host or os.environ.get("HOST") or ("0.0.0.0" if os.environ.get("PORT") else "127.0.0.1")
    server = None
    chosen_port = port
    # In cloud mode (PORT env set), bind strictly to the assigned port; locally auto-fallback if busy
    candidates = [port] if os.environ.get("PORT") else list(range(port, port + 15))
    for candidate in candidates:
        try:
            server = ThreadingHTTPServer((bind_host, candidate), StudioHandler)
            chosen_port = candidate
            break
        except OSError:
            continue
    if server is None:
        raise RuntimeError(f"Could not bind {bind_host}:{port}")
    url = f"http://127.0.0.1:{chosen_port}" if bind_host in ("127.0.0.1", "0.0.0.0") else f"http://{bind_host}:{chosen_port}"
    print(f"============================================================")
    print(f"  Bridge-Strand Studio 3D Model Generator")
    print(f"  Listening on: {bind_host}:{chosen_port} ({url})")
    print(f"  Press Ctrl+C to stop.")
    print(f"============================================================")
    if open_browser and bind_host == "127.0.0.1":
        try:
            webbrowser.open(url)
        except Exception:
            pass
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down Bridge-Strand Studio.")
        server.server_close()


if __name__ == "__main__":
    no_open = "--no-browser" in sys.argv
    pos_args = [a for a in sys.argv[1:] if not a.startswith("-")]
    env_port = os.environ.get("PORT")
    p = int(pos_args[0]) if pos_args else (int(env_port) if env_port else 8765)
    run_server(port=p, open_browser=not no_open)
