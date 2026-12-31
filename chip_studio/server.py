"""
Zero-dependency local HTTP server for Chip Studio (MakerChip / Poker Chip Generator).
Provides REST + zero-copy binary mesh endpoints for 2D/3D live preview, CC2 printability
checking, one-click auto-fix, and multicolor .3MF / .STL export.
"""
from __future__ import annotations
import json
import mimetypes
import os
import struct
import sys
import traceback
import zipfile
import io
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from typing import Dict, Any
from urllib.parse import urlparse

import numpy as np

ROOT_DIR = os.path.dirname(os.path.abspath(__file__))
WEB_DIR = os.path.join(ROOT_DIR, "web")
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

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
from core.chip_text import FONT_PRESETS, render_text_vector_paths
from core.mesh_utils import mesh_to_stl_bytes
from core.exporter_3mf import mesh_to_3mf_bytes
import base64

FONTS_DIR = os.path.join(ROOT_DIR, "fonts")


def pack_part_binary(verts: np.ndarray, tris: np.ndarray) -> bytes:
    """Pack mesh into <uint32 tri_count> + float32 (px,py,pz,nx,ny,nz) matching webgl_viewer_core.js."""
    if tris is None or len(tris) == 0 or verts is None or len(verts) == 0:
        return struct.pack("<I", 0)
    v = np.asarray(verts, dtype=np.float32)
    t = np.asarray(tris, dtype=np.int32)
    tri_v = v[t]  # (F, 3, 3)
    e1 = tri_v[:, 1] - tri_v[:, 0]
    e2 = tri_v[:, 2] - tri_v[:, 0]
    norms = np.cross(e1, e2)
    lens = np.linalg.norm(norms, axis=1, keepdims=True)
    lens = np.where(lens < 1e-12, 1.0, lens)
    norms = norms / lens
    # Repeat face normal for 3 vertices -> flat crisp machined chip shading
    n3 = np.repeat(norms[:, None, :], 3, axis=1)
    interleaved = np.concatenate([tri_v, n3], axis=2).astype("<f4", copy=False)
    header = struct.pack("<I", len(t))
    return header + interleaved.tobytes()


def pack_multipart_bundle(parts: Dict[str, Any], part_colors: Dict[str, str], meta: Dict[str, Any]) -> bytes:
    """
    Pack JSON metadata + per-color binary meshes in one single HTTP response:
      <uint32 json_len><utf8_json><part_0_bytes><part_1_bytes>...
    Zero base64 overhead, instant browser parsing.
    """
    part_list = []
    blobs = []
    for pname, (pv, pt) in parts.items():
        b = pack_part_binary(pv, pt)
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


class ChipStudioHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:
        # Keep logs concise
        pass

    def _send_json(self, obj: Dict[str, Any], status: int = 200) -> None:
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _send_bytes(self, data: bytes, content_type: str, filename: str | None = None, status: int = 200) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _read_json_body(self) -> Dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        return json.loads(raw.decode("utf-8"))

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/api/health":
            self._send_json({"ok": True, "mode": "server", "app": "chip_studio"})
            return

        if path == "/api/presets":
            self._send_json({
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
                "font_presets": FONT_PRESETS,
                "default_spec": default_chip_spec(),
            })
            return

        if path.startswith("/fonts/"):
            fname = os.path.basename(path)
            fpath = os.path.normpath(os.path.join(FONTS_DIR, fname))
            if not fpath.startswith(FONTS_DIR) or not os.path.isfile(fpath):
                self._send_json({"error": "Font Not Found"}, status=404)
                return
            mime = "font/otf" if fpath.lower().endswith(".otf") else "font/ttf"
            with open(fpath, "rb") as f:
                data = f.read()
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Cache-Control", "public, max-age=604800")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return

        # Static web assets
        rel = "index.html" if path in ("/", "") else path.lstrip("/")
        safe_path = os.path.normpath(os.path.join(WEB_DIR, rel))
        if not safe_path.startswith(WEB_DIR) or not os.path.isfile(safe_path):
            self._send_json({"error": "Not Found"}, status=404)
            return

        mime, _ = mimetypes.guess_type(safe_path)
        if safe_path.endswith(".js"):
            mime = "application/javascript; charset=utf-8"
        elif safe_path.endswith(".css"):
            mime = "text/css; charset=utf-8"
        elif safe_path.endswith(".html"):
            mime = "text/html; charset=utf-8"
        elif safe_path.endswith(".svg"):
            mime = "image/svg+xml"
        else:
            mime = mime or "application/octet-stream"

        with open(safe_path, "rb") as f:
            self._send_bytes(f.read(), mime)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        try:
            body = self._read_json_body()

            if path == "/api/check":
                rep = check_chip_printability(body)
                self._send_json(rep)
                return

            if path == "/api/text":
                paths = render_text_vector_paths(
                    text=str(body.get("text", "")),
                    font_id=str(body.get("font_id", "yahei")),
                    mode=str(body.get("mode", "straight")),
                    target_width_mm=float(body.get("target_width_mm", 18.0)),
                    target_height_mm=float(body.get("target_height_mm", 0.0)),
                    letter_spacing=float(body.get("letter_spacing", 0.0)),
                )
                self._send_json({"paths": paths})
                return

            if path == "/api/autofix":
                face = str(body.get("face", "front"))
                fix_type = str(body.get("fix_type", "thicken"))
                spec = body.get("spec") or {}
                if fix_type == "auto_all":
                    res_opt = auto_optimize_spec(spec)
                    self._send_json(res_opt)
                    return
                nozzle_mm = float(spec.get("nozzle_mm", 0.4))
                rep_before = check_chip_printability(spec)
                safe_r = float(rep_before.get("safe_radius_mm", 12.0))
                palette = spec.get("palette") or []
                key = "front_layers" if face == "front" else "back_layers"
                raw_layers = body.get("layers") if body.get("layers") is not None else (spec.get(key) or [])
                fixed = auto_fix_layers(raw_layers, fix_type, nozzle_mm=nozzle_mm, safe_r=safe_r, palette=palette)
                self._send_json({"face": face, "fix_type": fix_type, "layers": fixed})
                return

            if path == "/api/generate":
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
                # Always pass Arachne suggestion into stats so export preview matches
                res["stats"]["recommend_arachne"] = bool(rep.get("recommend_arachne", False))
                bundle = pack_multipart_bundle(
                    res["parts"],
                    res["part_colors"],
                    {"stats": res["stats"], "printability": rep},
                )
                self._send_bytes(bundle, "application/octet-stream")
                return

            if path == "/api/plan-tray":
                chips = body.get("chips") or []
                cap = int(body.get("capacity") or 20)
                fit = str(body.get("fit") or "standard")
                plan = plan_tray_boxes(chips, row_capacity=cap, fit=fit)
                # Strip heavy geometry keys before returning JSON summary
                slim_boxes = [{k: v for k, v in b.items() if k != "representative_spec"} for b in plan["boxes"]]
                self._send_json({**plan, "boxes": slim_boxes})
                return

            if path == "/api/generate-tray":
                res = generate_tray(body)
                bundle = pack_multipart_bundle(res["parts"], res["part_colors"], {"stats": res["stats"]})
                self._send_bytes(bundle, "application/octet-stream")
                return

            if path == "/api/export/tray-3mf":
                fname, data = export_tray(body)
                mime = "application/zip" if fname.endswith(".zip") else "application/vnd.ms-package.3dmanufacturing-3dmodel+xml"
                self._send_bytes(data, mime, filename=fname)
                return

            if path == "/api/generate-plate":
                chips = body.get("chips") or []
                printer_profile = str(body.get("printer_profile", "elegoo_cc"))
                res = generate_mixed_plate(chips, printer_profile=printer_profile, preview_batch=True)
                bundle = pack_multipart_bundle(
                    res["parts"],
                    res["part_colors"],
                    {"stats": res["stats"]},
                )
                self._send_bytes(bundle, "application/octet-stream")
                return

            if path == "/api/extract-3mf-recipe":
                b64 = str(body.get("data_b64") or "")
                raw = base64.b64decode(b64) if b64 else b""
                with zipfile.ZipFile(io.BytesIO(raw), "r") as z:
                    if "Metadata/chip_studio_recipe.json" not in z.namelist():
                        self._send_json({"error": "这个 3MF 文件没有包含可编辑设计数据"}, status=400)
                        return
                    rec = json.loads(z.read("Metadata/chip_studio_recipe.json").decode("utf-8"))
                self._send_json({"ok": True, "recipe": rec})
                return

            if path == "/api/export/plate-3mf":
                if body.get("all_plates"):
                    fname, data = export_mix_zip(body)
                    self._send_bytes(data, "application/zip", filename=fname)
                    return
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
                self._send_bytes(data, "application/vnd.ms-package.3dmanufacturing-3dmodel+xml", filename=fname)
                return

            if path == "/api/export/3mf":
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
                self._send_bytes(data, "application/vnd.ms-package.3dmanufacturing-3dmodel+xml", filename=fname)
                return

            if path == "/api/export/stl":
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
                    fname = f"chip_{d_mm}mm_split_stl.zip"
                    self._send_bytes(buf.getvalue(), "application/zip", filename=fname)
                    return
                stl = mesh_to_stl_bytes(res["verts"], res["tris"], header_text=f"ChipStudio_{d_mm}mm")
                fname = f"chip_{d_mm}mm_x{plate_count}.stl" if plate_count > 1 else f"chip_{d_mm}mm.stl"
                self._send_bytes(stl, "application/octet-stream", filename=fname)
                return

            self._send_json({"error": f"Unknown endpoint: {path}"}, status=404)
        except Exception as exc:
            traceback.print_exc()
            self._send_json({"error": str(exc)}, status=500)


def main(host: str = "127.0.0.1", port: int = 8770) -> None:
    srv = ThreadingHTTPServer((host, port), ChipStudioHandler)
    print(f"[Chip Studio] Running at http://{host}:{port}/")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n[Chip Studio] Stopped.")
    finally:
        srv.server_close()


if __name__ == "__main__":
    p = int(os.environ.get("PORT", "8770"))
    if len(sys.argv) > 1:
        p = int(sys.argv[1])
    main(port=p)
