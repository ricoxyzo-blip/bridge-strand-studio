"""Zero-dependency local HTTP server for Gear Unicorn Studio.

Endpoints:
- GET  /api/health
- POST /api/generate       -> returns compact JSON metadata + base64 binary mesh pack
- POST /api/export_3mf     -> downloads multi-plate or single-plate .3MF
- POST /api/import_recipe  -> parses uploaded .3MF or .json recipe back into params
- Static serving of ./web/
"""
from __future__ import annotations

import base64
import io
import json
import mimetypes
import os
import struct
import sys
import zipfile
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, Tuple

import numpy as np

ROOT = os.path.dirname(os.path.abspath(__file__))
WEB_DIR = os.path.join(ROOT, "web")
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from core.unicorn_generator import UnicornDesignParams, build_unicorn_design
from core.exporter_3mf import export_all_plates_3mf, export_single_plate_3mf


def _pack_mesh_b64(verts: np.ndarray, tris: np.ndarray) -> str:
    """Encode triangle soup with flat face normals as <uint32 tri_count> + float32[tri*3*6]."""
    v = np.asarray(verts, dtype=np.float32)
    t = np.asarray(tris, dtype=np.int32)
    if len(t) == 0:
        return base64.b64encode(struct.pack("<I", 0)).decode("ascii")
    p0 = v[t[:, 0]]
    p1 = v[t[:, 1]]
    p2 = v[t[:, 2]]
    fn = np.cross(p1 - p0, p2 - p0)
    ln = np.linalg.norm(fn, axis=1, keepdims=True)
    fn = np.divide(fn, np.maximum(ln, 1e-8))
    # (T, 3, 6): position + face normal per corner
    buf = np.empty((len(t), 3, 6), dtype=np.float32)
    buf[:, 0, :3] = p0
    buf[:, 1, :3] = p1
    buf[:, 2, :3] = p2
    buf[:, 0, 3:] = fn
    buf[:, 1, 3:] = fn
    buf[:, 2, 3:] = fn
    raw = struct.pack("<I", len(t)) + buf.tobytes()
    return base64.b64encode(raw).decode("ascii")


def _params_from_dict(d: Dict[str, Any]) -> UnicornDesignParams:
    valid = {f for f in UnicornDesignParams.__dataclass_fields__}
    kw: Dict[str, Any] = {}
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
    # Clamp safely
    if "scale" in kw:
        kw["scale"] = max(0.75, min(1.25, kw["scale"]))
    if "clearance" in kw:
        kw["clearance"] = max(0.12, min(0.50, kw["clearance"]))
    if "crank_radius" in kw:
        kw["crank_radius"] = max(3.8, min(7.0, kw["crank_radius"]))
    if "wing_span" in kw:
        kw["wing_span"] = max(0.75, min(1.30, kw["wing_span"]))
    if "gear_backlash" in kw:
        kw["gear_backlash"] = max(0.12, min(0.50, kw["gear_backlash"]))
    if "plate_thickness" in kw:
        kw["plate_thickness"] = max(2.8, min(4.8, kw["plate_thickness"]))
    return UnicornDesignParams(**kw)


def _serialize_design(design: Dict[str, Any]) -> Dict[str, Any]:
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
        items_out = []
        for it in pl["items"]:
            items_out.append({
                "name": it["name"],
                "size_mm": it["size_mm"],
                "bbox_2d": it["bbox_2d"],
                "mesh_b64": _pack_mesh_b64(it["verts"], it["tris"]),
            })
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


class StudioHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=WEB_DIR, **kwargs)

    def log_message(self, fmt: str, *args) -> None:
        # Concise server logs
        pass

    def _send_json(self, code: int, obj: Any) -> None:
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _read_body(self) -> bytes:
        n = int(self.headers.get("Content-Length", "0"))
        return self.rfile.read(n) if n > 0 else b""

    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def do_GET(self) -> None:
        path = self.path.split("?", 1)[0]
        if path == "/api/health":
            self._send_json(200, {"status": "ok", "tool": "gear_unicorn_studio"})
            return
        if path == "/":
            self.path = "/index.html"
        return super().do_GET()

    def do_POST(self) -> None:
        path = self.path.split("?", 1)[0]
        try:
            raw = self._read_body()
            if path == "/api/generate":
                payload = json.loads(raw.decode("utf-8")) if raw else {}
                params = _params_from_dict(payload.get("params", payload))
                design = build_unicorn_design(params)
                self._send_json(200, _serialize_design(design))
                return

            if path == "/api/export_3mf":
                payload = json.loads(raw.decode("utf-8")) if raw else {}
                params = _params_from_dict(payload.get("params", {}))
                plate_index = payload.get("plate_index")  # None or 1..N
                design = build_unicorn_design(params)
                if plate_index is None or int(plate_index) <= 0:
                    data = export_all_plates_3mf(design)
                    fname = f"GearUnicorn_AllPlates_{params.printer_profile}.3mf"
                else:
                    pi = int(plate_index)
                    pl = next((x for x in design["plates"] if x["index"] == pi), None)
                    if pl is None:
                        self._send_json(404, {"error": f"Plate {pi} not found"})
                        return
                    data = export_single_plate_3mf(
                        pl,
                        printer_profile=params.printer_profile,
                        layer_height=params.layer_height,
                        recipe={"tool": "gear_unicorn_studio", "version": 1, "params": design["params"]},
                    )
                    fname = f"GearUnicorn_Plate{pi}_{pl['color_key']}.3mf"
                self.send_response(200)
                self.send_header("Content-Type", "application/vnd.ms-package.3dmanufacturing-3dmodel+xml")
                self.send_header("Content-Disposition", f'attachment; filename="{fname}"')
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return

            if path == "/api/import_recipe":
                # Accept raw .3mf or .json bytes
                if raw[:2] == b"PK":
                    with zipfile.ZipFile(io.BytesIO(raw), "r") as zf:
                        if "Metadata/gear_unicorn_recipe.json" not in zf.namelist():
                            self._send_json(400, {"error": "该 .3MF 不包含齿轮飞马工坊配方"})
                            return
                        rec = json.loads(zf.read("Metadata/gear_unicorn_recipe.json").decode("utf-8"))
                else:
                    rec = json.loads(raw.decode("utf-8"))
                params = _params_from_dict(rec.get("params", rec))
                design = build_unicorn_design(params)
                self._send_json(200, _serialize_design(design))
                return

            self._send_json(404, {"error": "Unknown API endpoint"})
        except Exception as exc:
            self._send_json(500, {"error": str(exc)})


def main() -> None:
    port = int(os.environ.get("PORT", "8790"))
    server = ThreadingHTTPServer(("127.0.0.1", port), StudioHandler)
    print(f"Gear Unicorn Studio running at http://127.0.0.1:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
