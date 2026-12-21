"""
Bambu Studio / OrcaSlicer / ElegooSlicer ready .3mf exporter!
Packages geometry + exact bridge-strand slicer settings (Arachne/Classic, layer_height,
bridge_speed, 100% fan cooling, support disabled, brim) into a standard compliant .3mf archive.
"""
from __future__ import annotations
import io
import json
import zipfile
import numpy as np
from typing import Dict, Any, Optional


CONTENT_TYPES_XML = """<?xml version="1.0" encoding="UTF-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
 <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
 <Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>
 <Default Extension="config" ContentType="text/xml"/>
 <Default Extension="png" ContentType="image/png"/>
</Types>
"""

RELS_XML = """<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
 <Relationship Target="/3D/3dmodel.model" Id="rel-1" Type="http://schemas.microsoft.com/3dmanufacturing/2015/02/3dmodel"/>
</Relationships>
"""


def _build_3dmodel_xml(verts: np.ndarray, tris: np.ndarray, model_name: str) -> bytes:
    """Serialize vertices & triangles into compact 3MF Core Specification XML."""
    # Center model around standard 256x256 Bambu/Orca build plate center (128, 128, 0)
    vmin = verts.min(axis=0)
    vmax = verts.max(axis=0)
    cx = 0.5 * (vmin[0] + vmax[0])
    cy = 0.5 * (vmin[1] + vmax[1])
    zmin = vmin[2]

    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<model unit="millimeter" xml:lang="en-US" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02" xmlns:BambuStudio="http://schemas.bambulab.com/package/2021">',
        ' <metadata name="Application">Bridge-Strand Studio</metadata>',
        f' <metadata name="Title">{model_name}</metadata>',
        ' <resources>',
        '  <object id="1" type="model">',
        '   <mesh>',
        '    <vertices>',
    ]
    # Fast string formatting
    v_shifted = verts.copy()
    v_shifted[:, 0] -= cx
    v_shifted[:, 1] -= cy
    v_shifted[:, 2] -= zmin

    lines.extend(
        f'     <vertex x="{x:.4f}" y="{y:.4f}" z="{z:.4f}"/>'
        for x, y, z in v_shifted
    )
    lines.append('    </vertices>')
    lines.append('    <triangles>')
    lines.extend(
        f'     <triangle v1="{a}" v2="{b}" v3="{c}"/>'
        for a, b, c in tris
    )
    lines.extend([
        '    </triangles>',
        '   </mesh>',
        '  </object>',
        ' </resources>',
        ' <build>',
        '  <item objectid="1" transform="1 0 0 0 1 0 0 0 1 128 128 0" printable="1"/>',
        ' </build>',
        '</model>',
    ])
    return "\n".join(lines).encode("utf-8")


def _build_project_settings(slicer_profile: Dict[str, Any]) -> bytes:
    """
    Build Bambu Studio / OrcaSlicer compatible Metadata/project_settings.config JSON
    containing all critical bridge-strand overrides!
    """
    lh = str(slicer_profile.get("layer_height", 0.20))
    ilh = str(slicer_profile.get("initial_layer_print_height", lh))
    wg = str(slicer_profile.get("wall_generator", "classic"))
    dtw = str(slicer_profile.get("detect_thin_wall", 0))
    bs = str(slicer_profile.get("bridge_speed", 45))
    sup = str(slicer_profile.get("enable_support", 0))
    brim_type = str(slicer_profile.get("brim_type", "auto_brim"))
    brim_w = str(slicer_profile.get("brim_width", 5))
    infill = str(slicer_profile.get("sparse_infill_density", "15%"))
    color = str(slicer_profile.get("filament_color", "#FFFFFF"))
    ftype = str(slicer_profile.get("filament_type", "PLA"))

    cfg = {
        "layer_height": lh,
        "initial_layer_print_height": ilh,
        "line_width": "0.42",
        "outer_wall_line_width": "0.42",
        "inner_wall_line_width": "0.45",
        "wall_generator": wg,
        "detect_thin_wall": dtw,
        "wall_loops": "2",
        "min_bead_width": "85%",
        "min_feature_size": "25%",
        "slice_closing_radius": "0.049",
        "sparse_infill_density": infill,
        "sparse_infill_pattern": "gyroid",
        "bridge_speed": bs,
        "bridge_flow": "1",
        "bridge_density": "100%",
        "thick_bridges": "0",
        "enable_overhang_speed": "1",
        "detect_overhang_wall": "1",
        "reduce_crossing_wall": "1",
        "enable_support": sup,
        "brim_type": brim_type,
        "brim_width": brim_w,
        "nozzle_diameter": ["0.4"],
        "filament_type": [ftype],
        "filament_colour": [color],
        "nozzle_temperature": ["215"],
        "fan_max_speed": ["100"],
        "overhang_fan_speed": ["100"],
        "z_hop": ["0.4"],
        "different_settings_to_system": [
            "layer_height;wall_generator;detect_thin_wall;bridge_speed;thick_bridges;reduce_crossing_wall;enable_support;brim_type;brim_width",
            "",
            "",
        ],
    }
    return json.dumps(cfg, indent=4).encode("utf-8")


def _build_model_settings(model_name: str, face_count: int) -> bytes:
    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<config>
  <object id="1">
    <metadata key="name" value="{model_name}"/>
    <metadata key="extruder" value="1"/>
    <metadata face_count="{face_count}"/>
    <part id="1" subtype="normal_part">
      <metadata key="name" value="{model_name}"/>
      <metadata key="matrix" value="1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1"/>
      <metadata key="extruder" value="1"/>
      <mesh_stat face_count="{face_count}" edges_fixed="0" degenerate_facets="0" facets_removed="0" facets_reversed="0" backwards_edges="0"/>
    </part>
  </object>
  <plate>
    <metadata key="plater_id" value="1"/>
    <metadata key="plater_name" value="{model_name}"/>
    <metadata key="locked" value="false"/>
    <model_instance>
      <metadata key="object_id" value="1"/>
      <metadata key="instance_id" value="0"/>
      <metadata key="identify_id" value="101"/>
    </model_instance>
  </plate>
</config>
"""
    return xml.encode("utf-8")


def mesh_to_3mf_bytes(
    verts: np.ndarray,
    tris: np.ndarray,
    model_name: str = "bridge_strand_model",
    slicer_profile: Optional[Dict[str, Any]] = None,
) -> bytes:
    """Create a complete Bambu/OrcaSlicer-ready .3mf file in memory."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        z.writestr("[Content_Types].xml", CONTENT_TYPES_XML)
        z.writestr("_rels/.rels", RELS_XML)
        z.writestr("3D/3dmodel.model", _build_3dmodel_xml(verts, tris, model_name))
        z.writestr("Metadata/project_settings.config", _build_project_settings(slicer_profile or {}))
        z.writestr("Metadata/model_settings.config", _build_model_settings(model_name, len(tris)))
    return buf.getvalue()


def write_3mf(
    filepath: str,
    verts: np.ndarray,
    tris: np.ndarray,
    model_name: str = "bridge_strand_model",
    slicer_profile: Optional[Dict[str, Any]] = None,
) -> int:
    """Write a complete .3mf file to disk. Returns byte size."""
    data = mesh_to_3mf_bytes(verts, tris, model_name=model_name, slicer_profile=slicer_profile)
    with open(filepath, "wb") as f:
        f.write(data)
    return len(data)
