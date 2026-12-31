"""
Bambu Studio / OrcaSlicer / ElegooSlicer ready .3mf exporter!
Packages geometry (single mesh OR multi-part AMS colorable assembly) + exact bridge-strand
slicer settings (Arachne/Classic, layer_height, bridge_speed, 100% fan cooling, support disabled,
brim) into a standard compliant .3mf archive.
"""
from __future__ import annotations
import copy
import io
import json
import os
import zipfile
from xml.sax.saxutils import escape as xml_escape
import numpy as np
from typing import Dict, Any, Optional, Tuple, List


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

RELS_WITH_THUMB_XML = """<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
 <Relationship Target="/3D/3dmodel.model" Id="rel-1" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>
 <Relationship Target="/Metadata/plate_1.png" Id="rel-2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/thumbnail"/>
</Relationships>
"""


PART_DISPLAY_NAMES = {
    "inner_mask": "Inner Mask (面托)",
    "strands": "Bridge Strands (桥接丝)",
    "sacrificial_wall": "Sacrificial Wall (牺牲墙)",
    "ext_spine": "Extension Spine (加长片底座)",
    "ext_strands": "Extension Strands (加长片胡丝)",
    "ext_sacrificial_wall": "Extension Sacrificial Wall (加长片牺牲墙)",
    "base": "Grid Base (底座)",
    "frame": "Scene Frame (外框)",
    "subject": "Scene Subject (主体)",
    "parting_plug": "Parting Plug (分流塞)",
    "beard_comb": "Beard Comb (顺毛梳)",
    "curl_rod": "Curl Rod (卷毛棒)",
    "slot_1": "Color 1 (颜色 1)",
    "slot_2": "Color 2 (颜色 2)",
    "slot_3": "Color 3 (颜色 3)",
    "slot_4": "Color 4 (颜色 4)",
    "slot_5": "Color 5 (颜色 5)",
    "slot_6": "Color 6 (颜色 6)",
    "slot_7": "Color 7 (颜色 7)",
    "slot_8": "Color 8 (颜色 8)",
}


def _get_slicer_identity(printer_profile: str = "elegoo_cc") -> Dict[str, Any]:
    """Return slicer/printer metadata matching real ElegooSlicer / BambuStudio 3MF exports."""
    return {
        "family": "elegoo",
        "profile_file": "profile_elegoo_cc2_04.json",
        "application": "ElegooSlicer-1.5.0",
        "client_version": "01.05.00.00",
        "client_name": "ElegooSlicer",
        "orca_version": "2.4.2",
        "cfg_version": "1.5.0",
        "printer_model": "Elegoo Centauri Carbon 2",
        "printer_settings_id": "Elegoo Centauri Carbon 2 0.4 nozzle",
        "print_settings_id": "0.20mm Standard @Elegoo CC2 0.4 nozzle",
        "filament_settings_id": "Elegoo PLA @ECC2",
        "printable_area": ["0x0", "256x0", "256x256", "0x256"],
        "bed_center": (128, 128, 0),
    }


_BASE_PROFILE_CACHE: Dict[str, Tuple[Dict[str, Any], List[str]]] = {}


def _load_base_profile(profile_file: str) -> Tuple[Dict[str, Any], List[str]]:
    if profile_file in _BASE_PROFILE_CACHE:
        base_cfg, pf_keys = _BASE_PROFILE_CACHE[profile_file]
        return copy.deepcopy(base_cfg), list(pf_keys)
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), profile_file)
    if not os.path.exists(path):
        return {}, []
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    base_cfg = data.get("config", {})
    pf_keys = data.get("_per_filament_keys", [])
    _BASE_PROFILE_CACHE[profile_file] = (base_cfg, pf_keys)
    return copy.deepcopy(base_cfg), list(pf_keys)


def _display_part_name(part_key: str) -> str:
    return PART_DISPLAY_NAMES.get(part_key, part_key)


def _normalize_hex_color(color: Optional[str], default: str = "#FFFFFF") -> str:
    if not color or not isinstance(color, str):
        return default
    c = color.strip().upper()
    if not c.startswith("#"):
        c = "#" + c
    if len(c) == 4:  # #RGB -> #RRGGBB
        c = "#" + c[1] * 2 + c[2] * 2 + c[3] * 2
    if len(c) == 9:  # #RRGGBBAA -> #RRGGBB
        c = c[:7]
    if len(c) != 7 or any(ch not in "0123456789ABCDEF" for ch in c[1:]):
        return default
    return c


def _color_luminance(hex_color: str) -> float:
    c = _normalize_hex_color(hex_color, "#FFFFFF")
    vals = []
    for i in (1, 3, 5):
        v = int(c[i:i + 2], 16) / 255.0
        vals.append(v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4)
    return 0.2126 * vals[0] + 0.7152 * vals[1] + 0.0722 * vals[2]


def _compute_flush_matrix(colors: List[str]) -> List[str]:
    """
    Luminance-aware asymmetric purge volumes (mm^3):
    - Light -> Dark needs less purge (~160-220 mm^3), saving filament.
    - Dark -> Light (e.g. Black -> White/Yellow) gets 480-680 mm^3 to prevent pigment bleed on flat inlays.
    """
    lums = [_color_luminance(c) for c in colors]
    n = len(colors)
    out: List[str] = []
    for r in range(n):
        for c in range(n):
            if r == c:
                out.append("0")
            else:
                delta = lums[c] - lums[r]  # positive means dark -> light
                if delta > 0.12:
                    vol = int(round(360 + min(1.0, delta) * 320))
                elif delta < -0.12:
                    vol = int(round(max(150, 220 + delta * 80)))
                else:
                    vol = 280
                out.append(str(vol))
    return out


def _append_mesh_xml(lines: List[str], verts: np.ndarray, tris: np.ndarray, shift_xy_z: Tuple[float, float, float]) -> None:
    cx, cy, zmin = shift_xy_z
    v_shifted = verts.astype(np.float64, copy=True)
    v_shifted[:, 0] -= cx
    v_shifted[:, 1] -= cy
    v_shifted[:, 2] -= zmin

    lines.append('   <mesh>')
    lines.append('    <vertices>')
    lines.extend(
        f'     <vertex x="{x:.6f}" y="{y:.6f}" z="{z:.6f}"/>'
        for x, y, z in v_shifted.tolist()
    )
    lines.append('    </vertices>')
    lines.append('    <triangles>')
    lines.extend(
        f'     <triangle v1="{a}" v2="{b}" v3="{c}"/>'
        for a, b, c in tris.tolist()
    )
    lines.append('    </triangles>')
    lines.append('   </mesh>')


def _get_printer_bed_center(printer_profile: str = "elegoo_cc") -> Tuple[int, int, int]:
    """Return (cx, cy, cz) build-plate center coordinates in mm."""
    return _get_slicer_identity(printer_profile)["bed_center"]


def _build_3dmodel_header(model_name: str, printer_profile: str = "elegoo_cc") -> List[str]:
    ident = _get_slicer_identity(printer_profile)
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<model unit="millimeter" xml:lang="en-US" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02" xmlns:BambuStudio="http://schemas.bambulab.com/package/2021">',
        f' <metadata name="Application">{xml_escape(ident["application"])}</metadata>',
    ]
    if ident["orca_version"]:
        lines.append(f' <metadata name="OrcaSlicer">{xml_escape(ident["orca_version"])}</metadata>')
    lines.extend([
        ' <metadata name="BambuStudio:3mfVersion">1</metadata>',
        ' <metadata name="Description">Generated by Chip Studio</metadata>',
        f' <metadata name="Title">{xml_escape(str(model_name))}</metadata>',
        ' <resources>',
    ])
    return lines


def _build_slice_info(printer_profile: str = "elegoo_cc") -> bytes:
    ident = _get_slicer_identity(printer_profile)
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<config>',
        '  <header>',
        '    <header_item key="X-BBL-Client-Type" value="slicer"/>',
        f'    <header_item key="X-BBL-Client-Version" value="{_xml_attr(ident["client_version"])}"/>',
    ]
    if ident["client_name"]:
        lines.append(f'    <header_item key="X-BBL-Client-Name" value="{_xml_attr(ident["client_name"])}"/>')
    if ident["orca_version"]:
        lines.append(f'    <header_item key="OrcaSlicer-Version" value="{_xml_attr(ident["orca_version"])}"/>')
    lines.extend([
        '  </header>',
        '</config>',
    ])
    return ("\n".join(lines) + "\n").encode("utf-8")


def _xml_attr(value: Any) -> str:
    return xml_escape(str(value), {'"': "&quot;"})


def _build_3dmodel_xml(
    verts: np.ndarray,
    tris: np.ndarray,
    model_name: str,
    printer_profile: str = "elegoo_cc",
) -> bytes:
    """Serialize a single mesh into compact 3MF Core Specification XML."""
    vmin = verts.min(axis=0)
    vmax = verts.max(axis=0)
    cx = float(0.5 * (vmin[0] + vmax[0]))
    cy = float(0.5 * (vmin[1] + vmax[1]))
    zmin = float(vmin[2])
    safe_title = _xml_attr(model_name)
    bx, by, bz = _get_printer_bed_center(printer_profile)

    lines = _build_3dmodel_header(model_name, printer_profile=printer_profile)
    lines.append(f'  <object id="1" name="{safe_title}" type="model">')
    _append_mesh_xml(lines, verts, tris, (cx, cy, zmin))
    lines.extend([
        '  </object>',
        ' </resources>',
        ' <build>',
        f'  <item objectid="1" transform="1 0 0 0 1 0 0 0 1 {bx} {by} {bz}" printable="1"/>',
        ' </build>',
        '</model>',
    ])
    return "\n".join(lines).encode("utf-8")


def _build_multipart_3dmodel_xml(
    part_entries: List[Tuple[int, str, np.ndarray, np.ndarray, Optional[int]]],
    filament_palette: List[str],
    asm_id: int,
    model_name: str,
    include_basematerials: bool = False,
    printer_profile: str = "elegoo_cc",
) -> bytes:
    """
    Serialize multiple printable parts as independent <object> meshes assembled into a single
    parent <components> assembly centered on the target build plate at Z=0.
    By default (include_basematerials=False), omits multi-slot <basematerials> so single-color
    bridge prints never trigger unwanted layer-by-layer filament changes.
    """
    all_mins = np.vstack([pv.min(axis=0) for _, _, pv, _, _ in part_entries])
    all_maxs = np.vstack([pv.max(axis=0) for _, _, pv, _, _ in part_entries])
    vmin = all_mins.min(axis=0)
    vmax = all_maxs.max(axis=0)
    shift_xy_z = (float(0.5 * (vmin[0] + vmax[0])), float(0.5 * (vmin[1] + vmax[1])), float(vmin[2]))
    safe_title = _xml_attr(model_name)
    bx, by, bz = _get_printer_bed_center(printer_profile)

    lines = _build_3dmodel_header(model_name, printer_profile=printer_profile)
    if include_basematerials and filament_palette:
        lines.append('  <basematerials id="1">')
        for slot_idx, hex_col in enumerate(filament_palette):
            lines.append(f'   <base name="AMS_{slot_idx + 1}" displaycolor="{hex_col}"/>')
        lines.append('  </basematerials>')

    for obj_id, part_name, pv, pt, pindex in part_entries:
        safe_part = _xml_attr(part_name)
        if include_basematerials and pindex is not None:
            lines.append(f'  <object id="{obj_id}" name="{safe_part}" pid="1" pindex="{pindex}" type="model">')
        else:
            lines.append(f'  <object id="{obj_id}" name="{safe_part}" type="model">')
        _append_mesh_xml(lines, pv, pt, shift_xy_z)
        lines.append('  </object>')

    lines.append(f'  <object id="{asm_id}" name="{safe_title}" type="model">')
    lines.append('   <components>')
    for obj_id, _, _, _, _ in part_entries:
        lines.append(f'    <component objectid="{obj_id}" transform="1 0 0 0 1 0 0 0 1 0 0 0"/>')
    lines.extend([
        '   </components>',
        '  </object>',
        ' </resources>',
        ' <build>',
        f'  <item objectid="{asm_id}" transform="1 0 0 0 1 0 0 0 1 {bx} {by} {bz}" printable="1"/>',
        ' </build>',
        '</model>',
    ])
    return "\n".join(lines).encode("utf-8")


def _build_project_settings(
    slicer_profile: Dict[str, Any],
    filament_palette: Optional[List[str]] = None,
    printer_profile: str = "elegoo_cc",
) -> bytes:
    """
    Build Bambu Studio / OrcaSlicer / ElegooSlicer compatible Metadata/project_settings.config JSON
    containing slicer identity fields, bridge-strand overrides, and filament palette.
    """
    ident = _get_slicer_identity(printer_profile)
    lh = str(slicer_profile.get("layer_height", 0.20))
    ilh = str(slicer_profile.get("initial_layer_print_height", lh))
    wg = str(slicer_profile.get("wall_generator", "classic"))
    dtw = str(slicer_profile.get("detect_thin_wall", 0))
    bs = str(slicer_profile.get("bridge_speed", 45))
    sup = str(slicer_profile.get("enable_support", 0))
    brim_type = str(slicer_profile.get("brim_type", "auto_brim"))
    brim_w = str(slicer_profile.get("brim_width", 5))
    infill = str(slicer_profile.get("sparse_infill_density", "15%"))
    default_color = _normalize_hex_color(str(slicer_profile.get("filament_color", "#FFFFFF")))
    ftype = str(slicer_profile.get("filament_type", "PLA"))
    is_thin = (wg == "arachne") or (str(dtw) == "1") or (float(slicer_profile.get("strand_width", 0.60)) <= 0.45)
    bridge_flow = str(slicer_profile.get("bridge_flow", "0.95" if is_thin else "1"))
    outer_wall_speed = str(slicer_profile.get("outer_wall_speed", 60))

    colors = list(filament_palette) if filament_palette else [default_color]
    n_fil = max(1, len(colors))

    cfg, per_fil_keys = _load_base_profile(ident["profile_file"])
    if cfg and n_fil > 1:
        for k in per_fil_keys:
            if k in cfg and isinstance(cfg[k], list) and len(cfg[k]) == 1:
                cfg[k] = list(cfg[k]) * n_fil
        if "filament_self_index" in cfg:
            cfg["filament_self_index"] = [str(i + 1) for i in range(n_fil)]
        if "filament_map" in cfg:
            cfg["filament_map"] = ["1"] * n_fil
        if "flush_volumes_matrix" in cfg:
            cfg["flush_volumes_matrix"] = _compute_flush_matrix(colors)
        if "flush_volumes_vector" in cfg:
            cfg["flush_volumes_vector"] = ["140"] * (2 * n_fil)

    nozzle_f = float(slicer_profile.get("nozzle_mm", 0.4))
    is_02 = abs(nozzle_f - 0.2) < 0.05
    line_w = "0.22" if is_02 else "0.42"
    init_line_w = "0.3" if is_02 else "0.5"
    inner_line_w = "0.22" if is_02 else "0.45"
    bed_type_str = "Smooth PEI Plate" if slicer_profile.get("back_plate_type") == "smooth_plate" else "Textured PEI Plate"
    ironing_type = str(slicer_profile.get("ironing_type", "no ironing"))

    overrides = {
        "from": "project",
        "name": "project_settings",
        "wall_loops": str(slicer_profile.get("wall_loops", 3)),
        "sparse_infill_pattern": str(slicer_profile.get("sparse_infill_pattern", "zig-zag")),
        "top_shell_layers": str(slicer_profile.get("top_shell_layers", 5)),
        "bottom_shell_layers": str(slicer_profile.get("bottom_shell_layers", 5)),
        "version": ident["cfg_version"],
        "printer_model": ident["printer_model"],
        "printer_variant": "0.2" if is_02 else "0.4",
        "printer_settings_id": ident["printer_settings_id"].replace("0.4 nozzle", "0.2 nozzle") if is_02 else ident["printer_settings_id"],
        "print_settings_id": ident["print_settings_id"].replace("0.20mm", "0.10mm").replace("0.4 nozzle", "0.2 nozzle") if is_02 else ident["print_settings_id"],
        "filament_settings_id": [ident["filament_settings_id"]] * n_fil,
        "printable_area": ident["printable_area"],
        "curr_bed_type": bed_type_str,
        "layer_height": lh,
        "initial_layer_print_height": ilh,
        "line_width": line_w,
        "initial_layer_line_width": init_line_w,
        "outer_wall_line_width": line_w,
        "inner_wall_line_width": inner_line_w,
        "top_surface_line_width": line_w,
        "sparse_infill_line_width": inner_line_w,
        "wall_generator": wg,
        "detect_thin_wall": dtw,
        "top_shell_thickness": "1",
        "bottom_shell_thickness": "1" if int(slicer_profile.get("bottom_shell_layers", 3)) >= 5 else "0.6",
        "ironing_type": ironing_type,
        "top_surface_pattern": "monotonicline",
        "bottom_surface_pattern": "monotonic",
        "infill_wall_overlap": "25%",
        "initial_layer_speed": "30",
        "initial_layer_infill_speed": "40",
        "seam_position": "aligned",
        "min_bead_width": "85%",
        "min_feature_size": "25%",
        "slice_closing_radius": "0.049",
        "filter_out_gap_fill": str(slicer_profile.get("filter_out_gap_fill", 0)),
        "sparse_infill_density": infill,
        "outer_wall_speed": outer_wall_speed,
        "bridge_speed": bs,
        "bridge_flow": bridge_flow,
        "bridge_density": "100%",
        "thick_bridges": "0",
        "enable_overhang_speed": "1",
        "detect_overhang_wall": "1",
        "reduce_crossing_wall": "1",
        "enable_support": sup,
        "enable_prime_tower": "1" if n_fil > 1 else "0",
        "prime_tower_width": slicer_profile.get("tower_width", "25"),
        "wipe_tower_y": [slicer_profile.get("tower_y", "227.972")],
        "wipe_tower_x": [slicer_profile.get("tower_x", "165")],
        "flush_into_infill": str(slicer_profile.get("flush_into_infill", 0)),
        "brim_type": brim_type,
        "brim_width": brim_w,
        "nozzle_diameter": ["0.2" if is_02 else "0.4"],
        "filament_type": [ftype] * n_fil,
        "filament_colour": colors,
        "default_filament_colour": colors,
        "filament_multi_colour": colors,
        "nozzle_temperature": ["215"] * n_fil,
        "nozzle_temperature_initial_layer": ["220"] * n_fil,
        "textured_plate_temp": ["60"] * n_fil,
        "textured_plate_temp_initial_layer": ["60"] * n_fil,
        "fan_max_speed": ["100"] * n_fil,
        "overhang_fan_speed": ["100"] * n_fil,
        "additional_cooling_fan_speed": ["30"] * n_fil,
        "retraction_length": ["0.8"],
        "z_hop": ["0.4"],
        "wipe": ["0"],
        "different_settings_to_system": [
            "layer_height;initial_layer_print_height;wall_generator;detect_thin_wall;outer_wall_speed;bridge_speed;bridge_flow;thick_bridges;reduce_crossing_wall;enable_support;sparse_infill_density;brim_type;brim_width;slice_closing_radius;ironing_type",
            *(["nozzle_temperature;nozzle_temperature_initial_layer;additional_cooling_fan_speed"] * n_fil),
            "wipe",
        ],
    }
    if is_02:
        overrides.update({
            "internal_solid_infill_line_width": line_w, "support_line_width": line_w,
            "min_layer_height": ["0.06"], "max_layer_height": ["0.14"],
            "retraction_length": ["0.5"], "retraction_minimum_travel": ["0.4"],
            "wipe_distance": ["0.8"], "upward_compatible_machine": [],
        })
    overrides["print_compatible_printers"] = [overrides["printer_settings_id"]]
    overrides["default_print_profile"] = overrides["print_settings_id"]
    cfg.update(overrides)
    return json.dumps(cfg, indent=4).encode("utf-8")


def _build_model_settings(
    model_name: str,
    face_count: int,
    asm_id: int = 1,
    part_specs: Optional[List[Tuple[int, str, int, int]]] = None,
    slicer_profile: Optional[Dict[str, Any]] = None,
    sacrificial_part_ids: Optional[set[int]] = None,
    printer_profile: str = "elegoo_cc",
) -> bytes:
    """
    Build Bambu Studio / OrcaSlicer / ElegooSlicer Metadata/model_settings.config.
    part_specs: optional list of (part_obj_id, part_name, part_face_count, extruder_1based).
    """
    profile = slicer_profile or {}
    sacrificial_infill = str(profile.get("sacrificial_infill_density") or "5%").strip() or "5%"
    sac_ids = sacrificial_part_ids or set()
    sac_disp = _display_part_name("sacrificial_wall")
    ext_sac_disp = _display_part_name("ext_sacrificial_wall")
    bx, by, bz = _get_printer_bed_center(printer_profile)
    safe_model = _xml_attr(model_name)
    if not part_specs:
        part_specs = [(asm_id, model_name, face_count, 1)]

    part_blocks = []
    for pid, pname, pfaces, extruder in part_specs:
        safe_part = _xml_attr(pname)
        extra_meta = ""
        if pid in sac_ids or "sacrificial_wall" in pname or pname in (sac_disp, ext_sac_disp):
            extra_meta = (
                f'      <metadata key="sparse_infill_density" value="{_xml_attr(sacrificial_infill)}"/>\n'
                f'      <metadata key="wall_loops" value="2"/>\n'
            )
        part_blocks.append(
            f'    <part id="{pid}" subtype="normal_part">\n'
            f'      <metadata key="name" value="{safe_part}"/>\n'
            f'      <metadata key="matrix" value="1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1"/>\n'
            f'      <metadata key="extruder" value="{extruder}"/>\n'
            f'{extra_meta}'
            f'      <mesh_stat face_count="{pfaces}" edges_fixed="0" degenerate_facets="0" facets_removed="0" facets_reversed="0" backwards_edges="0"/>\n'
            f'    </part>'
        )
    parts_xml = "\n".join(part_blocks)
    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<config>
  <object id="{asm_id}">
    <metadata key="name" value="{safe_model}"/>
    <metadata key="extruder" value="1"/>
    <metadata face_count="{face_count}"/>
{parts_xml}
  </object>
  <assemble>
    <assemble_item object_id="{asm_id}" instance_id="0" transform="1 0 0 0 1 0 0 0 1 {bx} {by} {bz}" offset="0 0 0"/>
  </assemble>
</config>
"""
    return xml.encode("utf-8")


def _render_3mf_thumbnail_png(
    parts: List[Tuple[str, np.ndarray, np.ndarray]],
    part_colors: Optional[Dict[str, str]],
    size: int = 512,
) -> Optional[bytes]:
    """Render a crisp top-down PNG thumbnail directly from the exported chip geometry via Pillow."""
    try:
        from PIL import Image, ImageDraw
    except Exception:
        return None
    if not parts:
        return None
    all_v = np.vstack([pv for _, pv, _ in parts])
    xmin, ymin = float(all_v[:, 0].min()), float(all_v[:, 1].min())
    xmax, ymax = float(all_v[:, 0].max()), float(all_v[:, 1].max())
    span = max(1e-3, max(xmax - xmin, ymax - ymin)) * 1.18
    cx, cy = 0.5 * (xmin + xmax), 0.5 * (ymin + ymax)
    scale = size / span

    img = Image.new("RGBA", (size, size), (243, 239, 230, 255))
    draw = ImageDraw.Draw(img)
    # Sort so top-most Z parts draw last
    for pname, pv, pt in parts:
        col_hex = _normalize_hex_color(part_colors.get(pname) if part_colors else None, "#E5E7EB")
        rgb = (int(col_hex[1:3], 16), int(col_hex[3:5], 16), int(col_hex[5:7], 16), 255)
        # Filter only upward-facing triangles near the top for fast crisp rasterization
        tri_v = pv[pt]
        e1 = tri_v[:, 1] - tri_v[:, 0]
        e2 = tri_v[:, 2] - tri_v[:, 0]
        nz = e1[:, 0] * e2[:, 1] - e1[:, 1] * e2[:, 0]
        top_tris = tri_v[nz > 1e-6]
        if len(top_tris) == 0:
            continue
        # Cap draw time on huge plates while preserving crisp silhouettes
        if len(top_tris) > 12000:
            step = max(1, len(top_tris) // 12000)
            top_tris = top_tris[::step]
        for tri in top_tris:
            pts2 = [
                ((float(p[0]) - cx) * scale + size * 0.5, size * 0.5 - (float(p[1]) - cy) * scale)
                for p in tri
            ]
            draw.polygon(pts2, fill=rgb)
    out = io.BytesIO()
    img.convert("RGB").save(out, format="PNG")
    return out.getvalue()


def mesh_to_3mf_bytes(
    verts: np.ndarray,
    tris: np.ndarray,
    model_name: str = "chip_studio_model",
    slicer_profile: Optional[Dict[str, Any]] = None,
    parts: Optional[Dict[str, Tuple[np.ndarray, np.ndarray]]] = None,
    part_colors: Optional[Dict[str, str]] = None,
    multicolor: bool = False,
    printer_profile: str = "elegoo_cc",
    thumbnail_png: Optional[bytes] = None,
    recipe_json: Optional[Dict[str, Any]] = None,
) -> bytes:
    """
    Create a complete ElegooSlicer/OrcaSlicer/BambuStudio-ready .3mf file in memory.
    When `parts` is provided, writes each non-empty printable part as an independent <object>
    assembled into a unified <components> object for per-part slicer overrides (e.g. 5% infill on
    sacrificial_wall). Defaults to single-color (extruder="1", 1 filament slot) for bridge safety;
    pass multicolor=True to emit multi-slot <basematerials> and per-part extruder assignments.
    """
    profile = slicer_profile or {}
    default_color = _normalize_hex_color(str(profile.get("filament_color", "#FFFFFF")))

    valid_parts: List[Tuple[str, np.ndarray, np.ndarray]] = []
    if parts:
        for pname, mesh_pair in parts.items():
            if not mesh_pair or len(mesh_pair) < 2:
                continue
            pv, pt = mesh_pair[0], mesh_pair[1]
            if pv is not None and pt is not None and len(pv) > 0 and len(pt) > 0:
                valid_parts.append((str(pname), pv, pt))

    if profile.get("bed_fit") is False:
        raise ValueError("排版超出 CC2 可用打印区，请减少数量或分盘")
    if valid_parts and multicolor and len(set((part_colors or {}).values())) > 1:
        lo = np.min([v[:, :2].min(axis=0) for _, v, _ in valid_parts], axis=0)
        hi = np.max([v[:, :2].max(axis=0) for _, v, _ in valid_parts], axis=0)
        width, height = hi - lo
        if len(set(part_colors.values())) >= 3:
            # Extra changes grow the tower in Y. Use the rear free area on small
            # plates and spread the purge across a wider tower on crowded ones.
            if max(width, height) <= 100:
                profile = dict(profile, tower_y="190", tower_width="45")
            else:
                profile = dict(profile, tower_x="16", tower_y="226", tower_width="80")
        elif max(width, height) > 176:
            profile = dict(profile, tower_x="16")
        if height > 176 and width <= 176:
            # Keep the narrow axis facing the tower even when the slicer recenters.
            valid_parts = [(name, np.column_stack((-v[:, 1], v[:, 0], v[:, 2])), t)
                           for name, v, t in valid_parts]

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        z.writestr("[Content_Types].xml", CONTENT_TYPES_XML)
        if valid_parts:
            filament_palette: List[str] = []
            part_entries: List[Tuple[int, str, np.ndarray, np.ndarray, Optional[int]]] = []
            part_specs: List[Tuple[int, str, int, int]] = []
            sacrificial_part_ids: set[int] = set()
            total_faces = 0

            if multicolor:
                # Order filament slots light-before-dark so first-layer fine light text/QR prints
                # crisply against the PEI plate before dark backgrounds squish against it.
                seen_cols: List[str] = []
                for pname, _, _ in valid_parts:
                    raw_col = part_colors.get(pname) if part_colors else None
                    norm_col = _normalize_hex_color(raw_col, default=default_color)
                    if norm_col not in seen_cols:
                        seen_cols.append(norm_col)
                filament_palette = sorted(seen_cols, key=lambda c: -_color_luminance(c))
                color_to_idx: Dict[str, int] = {c: i for i, c in enumerate(filament_palette)}
                for idx, (pname, pv, pt) in enumerate(valid_parts):
                    raw_col = part_colors.get(pname) if part_colors else None
                    norm_col = _normalize_hex_color(raw_col, default=default_color)
                    pindex = color_to_idx[norm_col]
                    obj_id = idx + 2  # id="1" reserved for <basematerials>
                    disp_name = _display_part_name(pname)
                    if (recipe_json or {}).get("language") == "en":
                        disp_name = disp_name.split(" (")[0]
                    if "sacrificial_wall" in pname:
                        sacrificial_part_ids.add(obj_id)
                    part_entries.append((obj_id, disp_name, pv, pt, pindex))
                    part_specs.append((obj_id, disp_name, len(pt), pindex + 1))
                    total_faces += len(pt)
                asm_id = len(valid_parts) + 2
            else:
                filament_palette = [default_color]
                for idx, (pname, pv, pt) in enumerate(valid_parts):
                    obj_id = idx + 1
                    disp_name = _display_part_name(pname)
                    if (recipe_json or {}).get("language") == "en":
                        disp_name = disp_name.split(" (")[0]
                    if "sacrificial_wall" in pname:
                        sacrificial_part_ids.add(obj_id)
                    part_entries.append((obj_id, disp_name, pv, pt, None))
                    part_specs.append((obj_id, disp_name, len(pt), 1))
                    total_faces += len(pt)
                asm_id = len(valid_parts) + 1

            thumb = thumbnail_png or _render_3mf_thumbnail_png(valid_parts, part_colors, size=512)
            z.writestr("_rels/.rels", RELS_WITH_THUMB_XML if thumb else RELS_XML)
            z.writestr(
                "3D/3dmodel.model",
                _build_multipart_3dmodel_xml(
                    part_entries,
                    filament_palette,
                    asm_id,
                    model_name,
                    include_basematerials=bool(multicolor),
                    printer_profile=printer_profile,
                ),
            )
            z.writestr(
                "Metadata/project_settings.config",
                _build_project_settings(
                    profile,
                    filament_palette=filament_palette,
                    printer_profile=printer_profile,
                ),
            )
            z.writestr(
                "Metadata/model_settings.config",
                _build_model_settings(
                    model_name,
                    total_faces,
                    asm_id=asm_id,
                    part_specs=part_specs,
                    slicer_profile=profile,
                    sacrificial_part_ids=sacrificial_part_ids,
                    printer_profile=printer_profile,
                ),
            )
            z.writestr("Metadata/slice_info.config", _build_slice_info(printer_profile=printer_profile))
            pauses = profile.get("pauses") or []
            if profile.get("pause_z_mm"):
                pauses = [(profile["pause_z_mm"], profile["cavity_mode"])]
            if pauses:
                labels = {"nfc": "NFC", "magnet": "Magnet", "coin": "Coin"}
                grouped = {}
                for z_mm, kind in pauses:
                    grouped.setdefault(round(z_mm, 2), set()).add(labels[kind])
                layers = "".join(
                    f'  <layer top_z="{z:.2f}" type="1" extruder="0" color="" extra="Insert {", ".join(sorted(kinds))}" gcode="M600"/>\n'
                    for z, kinds in sorted(grouped.items())
                )
                mode = "MultiExtruder" if len(filament_palette) > 1 else "SingleExtruder"
                pause_xml = (
                    '<?xml version="1.0" encoding="utf-8"?>\n'
                    '<custom_gcodes_per_layer>\n <plate>\n  <plate_info id="1"/>\n'
                    f'{layers}  <mode value="{mode}"/>\n </plate>\n</custom_gcodes_per_layer>\n'
                )
                z.writestr("Metadata/custom_gcode_per_layer.xml", pause_xml)
            if thumb:
                z.writestr("Metadata/plate_1.png", thumb)
                try:
                    from PIL import Image
                    im = Image.open(io.BytesIO(thumb)).resize((128, 128), Image.Resampling.LANCZOS)
                    sb = io.BytesIO()
                    im.save(sb, format="PNG")
                    z.writestr("Metadata/plate_1_small.png", sb.getvalue())
                except Exception:
                    pass
            if recipe_json is not None:
                z.writestr("Metadata/chip_studio_recipe.json", json.dumps(recipe_json, ensure_ascii=False))
        else:
            z.writestr("_rels/.rels", RELS_XML)
            z.writestr(
                "3D/3dmodel.model",
                _build_3dmodel_xml(verts, tris, model_name, printer_profile=printer_profile),
            )
            z.writestr(
                "Metadata/project_settings.config",
                _build_project_settings(profile, printer_profile=printer_profile),
            )
            z.writestr(
                "Metadata/model_settings.config",
                _build_model_settings(
                    model_name,
                    len(tris),
                    slicer_profile=profile,
                    printer_profile=printer_profile,
                ),
            )
            z.writestr("Metadata/slice_info.config", _build_slice_info(printer_profile=printer_profile))
    return buf.getvalue()


def write_3mf(
    filepath: str,
    verts: np.ndarray,
    tris: np.ndarray,
    model_name: str = "bridge_strand_model",
    slicer_profile: Optional[Dict[str, Any]] = None,
    parts: Optional[Dict[str, Tuple[np.ndarray, np.ndarray]]] = None,
    part_colors: Optional[Dict[str, str]] = None,
    multicolor: bool = False,
    printer_profile: str = "elegoo_cc",
) -> int:
    """Write a complete .3mf file to disk. Returns byte size."""
    data = mesh_to_3mf_bytes(
        verts,
        tris,
        model_name=model_name,
        slicer_profile=slicer_profile,
        parts=parts,
        part_colors=part_colors,
        multicolor=multicolor,
        printer_profile=printer_profile,
    )
    with open(filepath, "wb") as f:
        f.write(data)
    return len(data)
