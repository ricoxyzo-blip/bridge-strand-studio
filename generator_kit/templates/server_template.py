"""
Zero-dependency local HTTP server template for parametric 3D model generators.
Matches web/py_worker_template.js API 1:1 so the frontend works seamlessly in both
local dev mode (Python server) and static online mode (GitHub Pages + Pyodide WASM).
"""
from __future__ import annotations
import json
import os
import struct
import sys
import threading
import uuid
import webbrowser
from dataclasses import fields
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict
from urllib.parse import parse_qs, urlparse
import numpy as np

ROOT_DIR = os.path.dirname(os.path.abspath(__file__))
WEB_DIR = os.path.join(ROOT_DIR, "web")
sys.path.insert(0, ROOT_DIR)

from core.exporter_3mf import mesh_to_3mf_bytes
from core.mesh_utils import mesh_to_stl_bytes, slice_mesh_segments

CACHE_LOCK = threading.Lock()
MODEL_CACHE: Dict[str, Dict[str, Any]] = {}
CACHE_ORDER = []
MAX_CACHE_ITEMS = 24
_VALID_PRINTER_PROFILES = {"elegoo_cc", "a1_mini", "standard"}
SMOOTH_PARTS = {"subject", "mannequin_head"}
PART_3MF_COLORS = {
    "base": "#E2E8F0",
    "strands": "#FFFFFF",
    "sacrificial_wall": "#F59E0B",
}


def _cache_put(token: str, data: Dict[str, Any]):
    with CACHE_LOCK:
        MODEL_CACHE[token] = data
        CACHE_ORDER.append(token)
        while len(CACHE_ORDER) > MAX_CACHE_ITEMS:
            MODEL_CACHE.pop(CACHE_ORDER.pop(0), None)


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


def _pack_mesh_binary(verts: np.ndarray, tris: np.ndarray, smooth: bool = False) -> bytes:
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


def run_generator(mode: str, raw_params: Dict[str, Any]) -> Dict[str, Any]:
    """TODO: Dispatch mode -> {verts, tris, parts, preview_parts, stats}."""
    raise NotImplementedError(f"Register generator for mode={mode!r}")


class GeneratorHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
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
        qs = parse_qs(parsed.query)

        if parsed.path in ("/", "/index.html"):
            with open(os.path.join(WEB_DIR, "index.html"), "rb") as f:
                self._send_bytes(f.read(), "text/html; charset=utf-8")
            return
        if parsed.path == "/api/health":
            self._send_json({"ok": True})
            return
        if parsed.path == "/api/mesh":
            item = _cache_get((qs.get("token") or [""])[0])
            part = (qs.get("part") or ["all"])[0]
            if not item:
                self._send_json({"error": "Model token expired"}, 404)
                return
            if part == "all":
                v, t = item["verts"], item["tris"]
            elif part in item["parts"]:
                v, t = item["parts"][part]
            elif part in item.get("preview_parts", {}):
                v, t = item["preview_parts"][part]
            else:
                self._send_json({"error": f"Unknown part {part}"}, 404)
                return
            self._send_bytes(_pack_mesh_binary(v, t, smooth=(part in SMOOTH_PARTS)), "application/octet-stream")
            return
        if parsed.path == "/api/slice":
            item = _cache_get((qs.get("token") or [""])[0])
            z = float((qs.get("z") or ["0"])[0])
            if not item:
                self._send_json({"error": "Model token expired"}, 404)
                return
            segs = slice_mesh_segments(item["verts"], item["tris"], z)
            self._send_json({"z": z, "segments": segs, "min": item["bmin"][:2], "max": item["bmax"][:2]})
            return
        if parsed.path in ("/api/export/stl", "/api/export/3mf"):
            item = _cache_get((qs.get("token") or [""])[0])
            name = (qs.get("name") or ["model"])[0]
            if not item:
                self._send_json({"error": "Model token expired"}, 404)
                return
            if parsed.path.endswith("/stl"):
                data = mesh_to_stl_bytes(item["verts"], item["tris"], header_text=f"Generator: {name}")
                self._send_bytes(data, "application/sla", f"{name}.stl")
                return
            multicolor = (qs.get("multicolor") or ["0"])[0].lower() in ("1", "true", "yes")
            printer = (qs.get("printer") or ["elegoo_cc"])[0].lower()
            printer = printer if printer in _VALID_PRINTER_PROFILES else "elegoo_cc"
            color = (qs.get("color") or [""])[0].strip()
            sp = dict(item["stats"].get("slicer_profile", {}))
            if color.startswith("#") and len(color) == 7:
                sp["filament_color"] = color.upper()
            valid_parts = {k: v for k, v in (item.get("parts") or {}).items() if v is not None and len(v[0]) and len(v[1])}
            data = mesh_to_3mf_bytes(
                item["verts"], item["tris"],
                model_name=name,
                slicer_profile=sp,
                parts=valid_parts or None,
                part_colors={k: PART_3MF_COLORS.get(k, "#E2E8F0") for k in valid_parts} if multicolor else None,
                multicolor=multicolor,
                printer_profile=printer,
            )
            self._send_bytes(data, "application/vnd.ms-package.3dmanufacturing-3dmodel+xml", f"{name}.3mf")
            return
        self._send_json({"error": "Not found"}, 404)

    def do_POST(self):
        parsed = urlparse(self.path)
        if parsed.path != "/api/generate":
            self._send_json({"error": "Not found"}, 404)
            return
        length = int(self.headers.get("Content-Length", "0"))
        payload = json.loads(self.rfile.read(length).decode("utf-8"))
        try:
            result = run_generator(payload.get("mode", "default"), payload.get("params", {}))
        except Exception as e:
            self._send_json({"ok": False, "error": str(e)}, 500)
            return
        token = uuid.uuid4().hex[:12]
        v = result["verts"]
        bmin = v.min(axis=0).tolist() if len(v) else [0, 0, 0]
        bmax = v.max(axis=0).tolist() if len(v) else [0, 0, 0]
        _cache_put(token, {
            "mode": payload.get("mode", "default"),
            "verts": v,
            "tris": result["tris"],
            "parts": result.get("parts", {}),
            "preview_parts": result.get("preview_parts", {}),
            "stats": result.get("stats", {}),
            "bmin": bmin,
            "bmax": bmax,
        })
        self._send_json({
            "ok": True,
            "token": token,
            "parts": list(result.get("parts", {}).keys()),
            "preview_parts": list(result.get("preview_parts", {}).keys()),
            "stats": result.get("stats", {}),
            "bounds": {"min": bmin, "max": bmax},
        })


def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else 8765
    open_browser = "--no-browser" not in sys.argv
    httpd = ThreadingHTTPServer(("127.0.0.1", port), GeneratorHandler)
    url = f"http://127.0.0.1:{port}/"
    print(f"Serving at {url}")
    if open_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    httpd.serve_forever()


if __name__ == "__main__":
    main()
