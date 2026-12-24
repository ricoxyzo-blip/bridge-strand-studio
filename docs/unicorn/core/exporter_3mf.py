"""ElegooSlicer / OrcaSlicer / Bambu Studio compatible multi-plate & single-plate .3MF exporter.

Features:
- Generates real single-color plates (zero AMS purge waste) OR a single multi-plate .3MF project
- Generates light ivory studio radial-gradient PNG thumbnails (prevents dark Explorer squares)
- Embeds Metadata/gear_unicorn_recipe.json for drag-and-drop reload in the web studio
- Clean zero-support FDM defaults (0.20mm layer height, 3-4 wall loops, 20% gyroid infill)
"""
from __future__ import annotations

import copy
import io
import json
import math
import os
import zipfile
from typing import Any, Dict, List, Optional, Tuple
from xml.sax.saxutils import escape as xml_escape

import numpy as np

try:
    from PIL import Image, ImageDraw
    _HAS_PIL = True
except ImportError:
    _HAS_PIL = False


CONTENT_TYPES_XML = """<?xml version="1.0" encoding="UTF-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
 <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
 <Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>
 <Default Extension="png" ContentType="image/png"/>
 <Default Extension="gcode" ContentType="text/x.gcode"/>
</Types>
"""

RELS_XML = """<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
 <Relationship Target="/3D/3dmodel.model" Id="rel-1" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>
</Relationships>
"""


def _xml_attr(value: Any) -> str:
    return xml_escape(str(value), {'"': "&quot;"})


def _get_slicer_identity(printer_profile: str = "elegoo_cc") -> Dict[str, Any]:
    prof = (printer_profile or "elegoo_cc").strip().lower()
    if prof == "a1_mini":
        return {
            "family": "bambu",
            "profile_file": "profile_bambu_a1m_04.json",
            "application": "BambuStudio-02.00.00.00",
            "client_version": "02.00.00.00",
            "client_name": None,
            "orca_version": None,
            "cfg_version": "02.00.00.00",
            "printer_model": "Bambu Lab A1 mini",
            "printer_settings_id": "Bambu Lab A1 mini 0.4 nozzle",
            "print_settings_id": "0.20mm Standard @BBL A1M",
            "filament_settings_id": "Bambu PLA Basic @BBL A1M",
            "printable_area": ["0x0", "180x0", "180x180", "0x180"],
            "bed_size": 180.0,
            "bed_center": (90.0, 90.0, 0.0),
        }
    return {
        "family": "elegoo",
        "profile_file": "profile_elegoo_cc2_04.json",
        "application": "ElegooSlicer-2.3.1",
        "client_version": "02.03.01.00",
        "client_name": "ElegooSlicer",
        "orca_version": "2.3.1",
        "cfg_version": "2.3.1",
        "printer_model": "Elegoo Centauri Carbon 2",
        "printer_settings_id": "Elegoo Centauri Carbon 2 0.4 nozzle",
        "print_settings_id": "0.20mm Standard @Elegoo CC2 0.4 nozzle",
        "filament_settings_id": "Elegoo PLA Matte @ECC2",
        "printable_area": ["0x0", "256x0", "256x256", "0x256"],
        "bed_size": 256.0,
        "bed_center": (128.0, 128.0, 0.0),
    }


def _load_base_profile(profile_file: str) -> Tuple[Dict[str, Any], List[str]]:
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), profile_file)
    if not os.path.exists(path):
        return {}, []
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return copy.deepcopy(data.get("config", {})), list(data.get("_per_filament_keys", []))


def _hex_to_rgb(hx: str) -> Tuple[int, int, int]:
    s = (hx or "#D94F3D").strip().lstrip("#")
    if len(s) == 3:
        s = "".join(c * 2 for c in s)
    if len(s) != 6:
        return (217, 79, 61)
    return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))


def render_studio_thumbnail(
    items: List[Dict[str, Any]],
    color_hex: str,
    size: int = 256,
    is_assembly: bool = False,
) -> Optional[bytes]:
    """Render a crisp shallow-ivory studio radial-gradient PNG thumbnail via Pillow."""
    if not _HAS_PIL or not items:
        return None
    img = Image.new("RGB", (size, size), (245, 241, 234))
    px = img.load()
    cx = cy = size * 0.5
    max_d = size * 0.72
    for y in range(size):
        for x in range(size):
            d = min(1.0, math.hypot(x - cx, y - cy) / max_d)
            r = int(250 - 24 * d * d)
            g = int(247 - 26 * d * d)
            b = int(241 - 28 * d * d)
            px[x, y] = (r, g, b)

    draw = ImageDraw.Draw(img)

    # Isometric-ish projection camera
    az = math.radians(-38.0 if is_assembly else -32.0)
    el = math.radians(22.0 if is_assembly else 52.0)
    ca, sa = math.cos(az), math.sin(az)
    ce, se = math.cos(el), math.sin(el)

    def proj_batch(v: np.ndarray) -> np.ndarray:
        x1 = v[:, 0] * ca - v[:, 1] * sa
        y1 = v[:, 0] * sa + v[:, 1] * ca
        z1 = v[:, 2]
        sx = x1
        sy = -(y1 * se + z1 * ce)
        depth = y1 * ce - z1 * se
        return np.column_stack([sx, sy, depth])

    # Collect triangles across all items
    all_tris = []
    all_pts = []
    for it in items:
        v = np.asarray(it["verts"], dtype=np.float64)
        t = np.asarray(it["tris"], dtype=np.int32)
        if len(v) == 0 or len(t) == 0:
            continue
        p = proj_batch(v)
        all_pts.append(p[:, :2])
        col_rgb = _hex_to_rgb(it.get("color", color_hex))
        all_tris.append((p, v, t, col_rgb))
    if not all_pts:
        return None
    pts_cat = np.vstack(all_pts)
    pmin = pts_cat.min(axis=0)
    pmax = pts_cat.max(axis=0)
    span = max(float(pmax[0] - pmin[0]), float(pmax[1] - pmin[1]), 1.0)
    sc = (size * 0.78) / span
    mid = 0.5 * (pmin + pmax)

    # Painter's algorithm sorted by depth
    light = np.array([-0.42, -0.58, 0.70])
    light /= np.linalg.norm(light)
    draw_list = []
    for p, v, t, base_rgb in all_tris:
        v0, v1, v2 = v[t[:, 0]], v[t[:, 1]], v[t[:, 2]]
        n = np.cross(v1 - v0, v2 - v0)
        ln = np.linalg.norm(n, axis=1, keepdims=True)
        n = np.divide(n, np.maximum(ln, 1e-9))
        shade = 0.42 + 0.58 * np.clip(n @ light, 0.0, 1.0)
        # Keep triangle count snappy for fast thumbnail generation
        step = 1 if len(t) <= 2200 else max(1, len(t) // 2200)
        for idx in range(0, len(t), step):
            a, b, c = t[idx]
            d = (p[a, 2] + p[b, 2] + p[c, 2]) / 3.0
            sh = float(shade[idx])
            col = (
                max(0, min(255, int(base_rgb[0] * sh))),
                max(0, min(255, int(base_rgb[1] * sh))),
                max(0, min(255, int(base_rgb[2] * sh))),
            )
            poly_xy = [
                (cx + (p[a, 0] - mid[0]) * sc, cy + (p[a, 1] - mid[1]) * sc),
                (cx + (p[b, 0] - mid[0]) * sc, cy + (p[b, 1] - mid[1]) * sc),
                (cx + (p[c, 0] - mid[0]) * sc, cy + (p[c, 1] - mid[1]) * sc),
            ]
            draw_list.append((d, poly_xy, col))

    draw_list.sort(key=lambda x: x[0], reverse=True)
    for _d, poly_xy, col in draw_list:
        draw.polygon(poly_xy, fill=col)

    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def _mesh_xml_block(verts: np.ndarray, tris: np.ndarray) -> List[str]:
    lines = ["   <mesh>", "    <vertices>"]
    lines.extend(
        f'     <vertex x="{x:.4f}" y="{y:.4f}" z="{z:.4f}"/>'
        for x, y, z in verts.tolist()
    )
    lines.append("    </vertices>")
    lines.append("    <triangles>")
    lines.extend(
        f'     <triangle v1="{a}" v2="{b}" v3="{c}"/>'
        for a, b, c in tris.tolist()
    )
    lines.append("    </triangles>")
    lines.append("   </mesh>")
    return lines


def _build_slice_info(printer_profile: str = "elegoo_cc") -> bytes:
    ident = _get_slicer_identity(printer_profile)
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        "<config>",
        "  <header>",
        '    <header_item key="X-BBL-Client-Type" value="slicer"/>',
        f'    <header_item key="X-BBL-Client-Version" value="{_xml_attr(ident["client_version"])}"/>',
    ]
    if ident["client_name"]:
        lines.append(f'    <header_item key="X-BBL-Client-Name" value="{_xml_attr(ident["client_name"])}"/>')
    if ident["orca_version"]:
        lines.append(f'    <header_item key="OrcaSlicer-Version" value="{_xml_attr(ident["orca_version"])}"/>')
    lines.extend(["  </header>", "</config>"])
    return ("\n".join(lines) + "\n").encode("utf-8")


def _build_project_settings(
    printer_profile: str,
    filament_colors: List[str],
    layer_height: float = 0.20,
    wall_loops: int = 3,
    infill_pct: int = 20,
) -> bytes:
    ident = _get_slicer_identity(printer_profile)
    base_cfg, pf_keys = _load_base_profile(ident["profile_file"])
    n = max(1, len(filament_colors))
    cfg = copy.deepcopy(base_cfg) if base_cfg else {}

    # Expand per-filament keys cleanly for multi-color plate info
    for k in pf_keys:
        if k in cfg and isinstance(cfg[k], list) and len(cfg[k]) > 0:
            cfg[k] = [cfg[k][0]] * n

    cfg["from"] = "project"
    cfg["version"] = ident["cfg_version"]
    cfg["printer_model"] = ident["printer_model"]
    cfg["printer_settings_id"] = ident["printer_settings_id"]
    cfg["print_settings_id"] = ident["print_settings_id"]
    cfg["printable_area"] = ident["printable_area"]
    cfg["filament_settings_id"] = [ident["filament_settings_id"]] * n
    cfg["filament_colour"] = list(filament_colors)
    cfg["default_filament_colour"] = list(filament_colors)
    cfg["layer_height"] = f"{layer_height:.2f}"
    cfg["initial_layer_print_height"] = f"{layer_height:.2f}"
    cfg["wall_loops"] = str(int(wall_loops))
    cfg["sparse_infill_density"] = f"{int(infill_pct)}%"
    cfg["sparse_infill_pattern"] = "gyroid"
    cfg["enable_support"] = "0"
    cfg["brim_type"] = "auto_brim"
    cfg["top_shell_layers"] = "4"
    cfg["bottom_shell_layers"] = "4"
    cfg["seam_position"] = "aligned"
    cfg["fuzzy_skin"] = "none"
    cfg["single_extruder_multi_material"] = "0"
    return (json.dumps(cfg, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def export_single_plate_3mf(
    plate: Dict[str, Any],
    printer_profile: str = "elegoo_cc",
    layer_height: float = 0.20,
    recipe: Optional[Dict[str, Any]] = None,
) -> bytes:
    """Export one color-grouped plate as a clean single-color .3MF archive (zero purge waste)."""
    ident = _get_slicer_identity(printer_profile)
    cx, cy, _cz = ident["bed_center"]
    color_hex = plate["color_hex"]
    title = f"GearUnicorn_Plate{plate['index']}_{plate['color_key']}"
    items = plate["items"]

    # Build 3dmodel.model with each printed part as an individual object (centered on bed)
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<model unit="millimeter" xml:lang="en-US" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02" xmlns:BambuStudio="http://schemas.bambulab.com/package/2021">',
        f' <metadata name="Application">{xml_escape(ident["application"])}</metadata>',
    ]
    if ident["orca_version"]:
        lines.append(f' <metadata name="OrcaSlicer">{xml_escape(ident["orca_version"])}</metadata>')
    lines.extend([
        ' <metadata name="BambuStudio:3mfVersion">1</metadata>',
        ' <metadata name="Description">Generated by Gear Unicorn Studio</metadata>',
        f' <metadata name="Title">{xml_escape(title)}</metadata>',
        " <resources>",
    ])

    obj_ids: List[Tuple[int, str, Tuple[float, float]]] = []
    # Merge items into one build object OR keep separate objects for easy slicer arranging
    for i, it in enumerate(items, start=1):
        v = np.asarray(it["verts"], dtype=np.float64)
        t = np.asarray(it["tris"], dtype=np.int32)
        vmin = v.min(axis=0)
        vmax = v.max(axis=0)
        # Keep local mesh centered in XY, resting at Z=0
        ocx = 0.5 * (vmin[0] + vmax[0])
        ocy = 0.5 * (vmin[1] + vmax[1])
        vl = v.copy()
        vl[:, 0] -= ocx
        vl[:, 1] -= ocy
        vl[:, 2] -= vmin[2]
        lines.append(f'  <object id="{i}" name="{_xml_attr(it["name"])}" type="model">')
        lines.extend(_mesh_xml_block(vl, t))
        lines.append("  </object>")
        obj_ids.append((i, it["name"], (cx + ocx, cy + ocy)))

    lines.append(" </resources>")
    lines.append(" <build>")
    for oid, _nm, (px, py) in obj_ids:
        lines.append(f'  <item objectid="{oid}" transform="1 0 0 0 1 0 0 0 1 {px:.4f} {py:.4f} 0" printable="1"/>')
    lines.append(" </build>")
    lines.append("</model>")
    model_xml = ("\n".join(lines) + "\n").encode("utf-8")

    # model_settings.config (Elegoo/Orca/Bambu object names & gear wall boost)
    cfg_lines = ['<?xml version="1.0" encoding="UTF-8"?>', "<config>"]
    for oid, nm, (px, py) in obj_ids:
        is_gear = "gear" in nm
        cfg_lines.extend([
            f'  <object id="{oid}">',
            f'    <metadata key="name" value="{_xml_attr(nm)}"/>',
            '    <metadata key="extruder" value="1"/>',
            f'    <metadata key="wall_loops" value="{"4" if is_gear else "3"}"/>',
            f'    <metadata key="sparse_infill_density" value="{"30%" if is_gear else "20%"}"/>',
            f'    <part id="{oid}" subtype="normal_part">',
            f'      <metadata key="name" value="{_xml_attr(nm)}"/>',
            f'      <metadata key="matrix" value="1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1"/>',
            '    </part>',
            "  </object>",
        ])
    cfg_lines.extend([
        "  <plate>",
        '    <metadata key="plater_id" value="1"/>',
        f'    <metadata key="plater_name" value="{_xml_attr(plate["title"])}"/>',
        '    <metadata key="locked" value="false"/>',
        '    <metadata key="thumbnail_file" value="Metadata/plate_1.png"/>',
        '    <metadata key="thumbnail_no_light_file" value="Metadata/plate_1_small.png"/>',
    ])
    for oid, _nm, _p in obj_ids:
        cfg_lines.extend([
            "    <model_instance>",
            f'      <metadata key="object_id" value="{oid}"/>',
            '      <metadata key="instance_id" value="0"/>',
            '      <metadata key="identify_id" value="1"/>',
            "    </model_instance>",
        ])
    cfg_lines.extend(["  </plate>", "</config>"])
    model_settings_xml = ("\n".join(cfg_lines) + "\n").encode("utf-8")

    # Package ZIP
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", CONTENT_TYPES_XML)
        zf.writestr("_rels/.rels", RELS_XML)
        zf.writestr("3D/3dmodel.model", model_xml)
        zf.writestr("Metadata/slice_info.config", _build_slice_info(printer_profile))
        zf.writestr("Metadata/model_settings.config", model_settings_xml)
        zf.writestr(
            "Metadata/project_settings.config",
            _build_project_settings(
                printer_profile,
                [color_hex],
                layer_height=layer_height,
                wall_loops=4 if plate["color_key"] == "green" else 3,
                infill_pct=30 if plate["color_key"] == "green" else 20,
            ),
        )
        thumb = render_studio_thumbnail(items, color_hex, size=256, is_assembly=False)
        if thumb:
            zf.writestr("Metadata/plate_1.png", thumb)
        thumb_sm = render_studio_thumbnail(items, color_hex, size=128, is_assembly=False)
        if thumb_sm:
            zf.writestr("Metadata/plate_1_small.png", thumb_sm)
        if recipe is not None:
            zf.writestr(
                "Metadata/gear_unicorn_recipe.json",
                json.dumps(recipe, ensure_ascii=False, indent=2).encode("utf-8"),
            )
    return buf.getvalue()


def export_all_plates_3mf(
    design: Dict[str, Any],
    printer_profile: Optional[str] = None,
) -> bytes:
    """Export all 5 color plates into a single BambuStudio/OrcaSlicer/ElegooSlicer multi-plate .3MF!

    Each color sits on its own virtual plate arranged cleanly in a grid so a single-nozzle
    printer can print plate-by-plate with ZERO purge waste.
    """
    prof = printer_profile or design["params"].get("printer_profile", "elegoo_cc")
    ident = _get_slicer_identity(prof)
    bed_sz = ident["bed_size"]
    cx, cy, _cz = ident["bed_center"]
    gap = bed_sz + 36.0
    lh = float(design["params"].get("layer_height", 0.20))

    plates = design["plates"]
    filament_colors = [pl["color_hex"] for pl in plates]

    # Grid layout for virtual plates in slicer (3 columns x 2 rows)
    plate_offsets = [
        (0.0, 0.0),
        (gap, 0.0),
        (2.0 * gap, 0.0),
        (0.0, -gap),
        (gap, -gap),
    ]

    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<model unit="millimeter" xml:lang="en-US" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02" xmlns:BambuStudio="http://schemas.bambulab.com/package/2021">',
        f' <metadata name="Application">{xml_escape(ident["application"])}</metadata>',
    ]
    if ident["orca_version"]:
        lines.append(f' <metadata name="OrcaSlicer">{xml_escape(ident["orca_version"])}</metadata>')
    lines.extend([
        ' <metadata name="BambuStudio:3mfVersion">1</metadata>',
        ' <metadata name="Description">Generated by Gear Unicorn Studio (5 Color Plates)</metadata>',
        ' <metadata name="Title">GearUnicorn_AllPlates</metadata>',
        " <resources>",
    ])

    oid = 0
    build_entries: List[Tuple[int, int, str, str, float, float, int]] = []
    # (oid, plate_idx, name, color_key, px, py, extruder_1idx)
    for p_idx, pl in enumerate(plates):
        ox_p, oy_p = plate_offsets[p_idx % len(plate_offsets)]
        for it in pl["items"]:
            oid += 1
            v = np.asarray(it["verts"], dtype=np.float64)
            t = np.asarray(it["tris"], dtype=np.int32)
            vmin = v.min(axis=0)
            vmax = v.max(axis=0)
            ocx = 0.5 * (vmin[0] + vmax[0])
            ocy = 0.5 * (vmin[1] + vmax[1])
            vl = v.copy()
            vl[:, 0] -= ocx
            vl[:, 1] -= ocy
            vl[:, 2] -= vmin[2]
            lines.append(f'  <object id="{oid}" name="{_xml_attr(it["name"])}" type="model">')
            lines.extend(_mesh_xml_block(vl, t))
            lines.append("  </object>")
            build_entries.append((oid, p_idx + 1, it["name"], pl["color_key"], cx + ox_p + ocx, cy + oy_p + ocy, p_idx + 1))

    lines.append(" </resources>")
    lines.append(" <build>")
    for e_oid, _pi, _nm, _ck, px, py, _ext in build_entries:
        lines.append(f'  <item objectid="{e_oid}" transform="1 0 0 0 1 0 0 0 1 {px:.4f} {py:.4f} 0" printable="1"/>')
    lines.append(" </build>")
    lines.append("</model>")
    model_xml = ("\n".join(lines) + "\n").encode("utf-8")

    # model_settings.config with 5 plates
    cfg_lines = ['<?xml version="1.0" encoding="UTF-8"?>', "<config>"]
    for e_oid, _pi, nm, ck, _px, _py, ext in build_entries:
        is_gear = "gear" in nm
        cfg_lines.extend([
            f'  <object id="{e_oid}">',
            f'    <metadata key="name" value="{_xml_attr(nm)}"/>',
            f'    <metadata key="extruder" value="{ext}"/>',
            f'    <metadata key="wall_loops" value="{"4" if is_gear else "3"}"/>',
            f'    <metadata key="sparse_infill_density" value="{"30%" if is_gear else "20%"}"/>',
            f'    <part id="{e_oid}" subtype="normal_part">',
            f'      <metadata key="name" value="{_xml_attr(nm)}"/>',
            '      <metadata key="matrix" value="1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1"/>',
            "    </part>",
            "  </object>",
        ])
    for p_idx, pl in enumerate(plates):
        pid_1 = p_idx + 1
        cfg_lines.extend([
            "  <plate>",
            f'    <metadata key="plater_id" value="{pid_1}"/>',
            f'    <metadata key="plater_name" value="{_xml_attr(pl["title"])}"/>',
            '    <metadata key="locked" value="false"/>',
            f'    <metadata key="thumbnail_file" value="Metadata/plate_{pid_1}.png"/>',
            f'    <metadata key="thumbnail_no_light_file" value="Metadata/plate_{pid_1}_small.png"/>',
        ])
        for e_oid, pi, _nm, _ck, _px, _py, _ext in build_entries:
            if pi == pid_1:
                cfg_lines.extend([
                    "    <model_instance>",
                    f'      <metadata key="object_id" value="{e_oid}"/>',
                    '      <metadata key="instance_id" value="0"/>',
                    '      <metadata key="identify_id" value="1"/>',
                    "    </model_instance>",
                ])
        cfg_lines.append("  </plate>")
    cfg_lines.append("</config>")
    model_settings_xml = ("\n".join(cfg_lines) + "\n").encode("utf-8")

    # Package ZIP with per-plate shallow-ivory thumbnails + embedded recipe JSON
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", CONTENT_TYPES_XML)
        zf.writestr("_rels/.rels", RELS_XML)
        zf.writestr("3D/3dmodel.model", model_xml)
        zf.writestr("Metadata/slice_info.config", _build_slice_info(prof))
        zf.writestr("Metadata/model_settings.config", model_settings_xml)
        zf.writestr(
            "Metadata/project_settings.config",
            _build_project_settings(prof, filament_colors, layer_height=lh),
        )
        for p_idx, pl in enumerate(plates):
            pid_1 = p_idx + 1
            t_big = render_studio_thumbnail(pl["items"], pl["color_hex"], size=256, is_assembly=False)
            t_sm = render_studio_thumbnail(pl["items"], pl["color_hex"], size=128, is_assembly=False)
            if t_big:
                zf.writestr(f"Metadata/plate_{pid_1}.png", t_big)
            if t_sm:
                zf.writestr(f"Metadata/plate_{pid_1}_small.png", t_sm)
        recipe = {"tool": "gear_unicorn_studio", "version": 1, "params": design["params"]}
        zf.writestr(
            "Metadata/gear_unicorn_recipe.json",
            json.dumps(recipe, ensure_ascii=False, indent=2).encode("utf-8"),
        )
    return buf.getvalue()
