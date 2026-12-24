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


PART_DISPLAY_NAMES = {
    "inner_mask": "Inner Mask (面托)",
    "base_pedestal": "Tree Stand Base (钟形底座)",
    "inner_core": "Tree Core (树芯)",
    "topper_star": "Topper Star (顶星)",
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
}


def _get_slicer_identity(printer_profile: str = "elegoo_cc") -> Dict[str, Any]:
    """Return slicer/printer metadata matching real ElegooSlicer / BambuStudio 3MF exports."""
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
            "bed_center": (90, 90, 0),
        }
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


def _append_mesh_xml(lines: List[str], verts: np.ndarray, tris: np.ndarray, shift_xy_z: Tuple[float, float, float]) -> None:
    cx, cy, zmin = shift_xy_z
    v_shifted = verts.astype(np.float64, copy=True)
    v_shifted[:, 0] -= cx
    v_shifted[:, 1] -= cy
    v_shifted[:, 2] -= zmin

    lines.append('   <mesh>')
    lines.append('    <vertices>')
    lines.extend(
        f'     <vertex x="{x:.4f}" y="{y:.4f}" z="{z:.4f}"/>'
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
        ' <metadata name="Description">Generated by Bridge-Strand Studio</metadata>',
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
    fan_max = str(slicer_profile.get("fan_max_speed", "100"))
    oh_fan = str(slicer_profile.get("overhang_fan_speed", "100"))
    aux_fan = str(slicer_profile.get("additional_cooling_fan_speed", "30"))
    retract_len = str(slicer_profile.get("retraction_length", "0.8"))
    nozzle_temp = str(slicer_profile.get("nozzle_temperature", "215"))
    nozzle_temp_init = str(slicer_profile.get("nozzle_temperature_initial_layer", "220"))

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
            cfg["flush_volumes_matrix"] = ["0" if r == c else "280" for r in range(n_fil) for c in range(n_fil)]
        if "flush_volumes_vector" in cfg:
            cfg["flush_volumes_vector"] = ["140"] * (2 * n_fil)

    overrides = {
        "from": "project",
        "name": "project_settings",
        "version": ident["cfg_version"],
        "printer_model": ident["printer_model"],
        "printer_variant": "0.4",
        "printer_settings_id": ident["printer_settings_id"],
        "print_settings_id": ident["print_settings_id"],
        "filament_settings_id": [ident["filament_settings_id"]] * n_fil,
        "printable_area": ident["printable_area"],
        "curr_bed_type": "Textured PEI Plate",
        "layer_height": lh,
        "initial_layer_print_height": ilh,
        "line_width": "0.42",
        "initial_layer_line_width": "0.5",
        "outer_wall_line_width": "0.42",
        "inner_wall_line_width": "0.45",
        "top_surface_line_width": "0.42",
        "sparse_infill_line_width": "0.45",
        "wall_generator": wg,
        "detect_thin_wall": dtw,
        "wall_loops": "2",
        "top_shell_layers": "5",
        "bottom_shell_layers": "3",
        "top_shell_thickness": "1",
        "bottom_shell_thickness": "0.6",
        "min_bead_width": "85%",
        "min_feature_size": "25%",
        "slice_closing_radius": "0.049",
        "filter_out_gap_fill": "1",
        "sparse_infill_density": infill,
        "sparse_infill_pattern": "gyroid",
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
        "brim_type": brim_type,
        "brim_width": brim_w,
        "nozzle_diameter": ["0.4"],
        "filament_type": [ftype] * n_fil,
        "filament_colour": colors,
        "default_filament_colour": colors,
        "filament_multi_colour": colors,
        "nozzle_temperature": [nozzle_temp] * n_fil,
        "nozzle_temperature_initial_layer": [nozzle_temp_init] * n_fil,
        "textured_plate_temp": ["60"] * n_fil,
        "textured_plate_temp_initial_layer": ["60"] * n_fil,
        "fan_max_speed": [fan_max] * n_fil,
        "overhang_fan_speed": [oh_fan] * n_fil,
        "additional_cooling_fan_speed": [aux_fan] * n_fil,
        "retraction_length": [retract_len],
        "z_hop": ["0.4"],
        "wipe": ["0"],
        "different_settings_to_system": [
            "layer_height;initial_layer_print_height;wall_generator;detect_thin_wall;outer_wall_speed;bridge_speed;bridge_flow;thick_bridges;reduce_crossing_wall;enable_support;sparse_infill_density;brim_type;brim_width;slice_closing_radius",
            *(["nozzle_temperature;nozzle_temperature_initial_layer;additional_cooling_fan_speed"] * n_fil),
            "wipe",
        ],
    }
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
    filament_count: int = 1,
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
    filament_maps = " ".join(["1"] * max(1, filament_count))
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
  <plate>
    <metadata key="plater_id" value="1"/>
    <metadata key="plater_name" value="{safe_model}"/>
    <metadata key="locked" value="false"/>
    <metadata key="filament_map_mode" value="Auto For Flush"/>
    <metadata key="filament_maps" value="{filament_maps}"/>
    <model_instance>
      <metadata key="object_id" value="{asm_id}"/>
      <metadata key="instance_id" value="0"/>
      <metadata key="identify_id" value="101"/>
    </model_instance>
  </plate>
  <assemble>
    <assemble_item object_id="{asm_id}" instance_id="0" transform="1 0 0 0 1 0 0 0 1 {bx} {by} {bz}" offset="0 0 0"/>
  </assemble>
</config>
"""
    return xml.encode("utf-8")


def mesh_to_3mf_bytes(
    verts: np.ndarray,
    tris: np.ndarray,
    model_name: str = "bridge_strand_model",
    slicer_profile: Optional[Dict[str, Any]] = None,
    parts: Optional[Dict[str, Tuple[np.ndarray, np.ndarray]]] = None,
    part_colors: Optional[Dict[str, str]] = None,
    multicolor: bool = False,
    printer_profile: str = "elegoo_cc",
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

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        z.writestr("[Content_Types].xml", CONTENT_TYPES_XML)
        z.writestr("_rels/.rels", RELS_XML)
        if valid_parts:
            filament_palette: List[str] = []
            part_entries: List[Tuple[int, str, np.ndarray, np.ndarray, Optional[int]]] = []
            part_specs: List[Tuple[int, str, int, int]] = []
            sacrificial_part_ids: set[int] = set()
            total_faces = 0

            if multicolor:
                color_to_idx: Dict[str, int] = {}
                for idx, (pname, pv, pt) in enumerate(valid_parts):
                    raw_col = part_colors.get(pname) if part_colors else None
                    norm_col = _normalize_hex_color(raw_col, default=default_color)
                    if norm_col not in color_to_idx:
                        color_to_idx[norm_col] = len(filament_palette)
                        filament_palette.append(norm_col)
                    pindex = color_to_idx[norm_col]
                    obj_id = idx + 2  # id="1" reserved for <basematerials>
                    disp_name = _display_part_name(pname)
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
                    if "sacrificial_wall" in pname:
                        sacrificial_part_ids.add(obj_id)
                    part_entries.append((obj_id, disp_name, pv, pt, None))
                    part_specs.append((obj_id, disp_name, len(pt), 1))
                    total_faces += len(pt)
                asm_id = len(valid_parts) + 1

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
                    filament_count=len(filament_palette),
                ),
            )
            z.writestr("Metadata/slice_info.config", _build_slice_info(printer_profile=printer_profile))
        else:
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
