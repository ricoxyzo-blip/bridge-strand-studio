# -*- coding: utf-8 -*-
"""Export watertight STL zip, colored assembly 3MF, tolerance test bar & Markdown/JSON report."""

from __future__ import annotations

import io
import json
import os
import zipfile
from typing import Dict, List, Optional

import trimesh
import numpy as np


def _hex_to_3mf_color(hex_str: str) -> str:
    h = hex_str.lstrip("#")
    if len(h) == 6:
        return f"#{h.upper()}FF"
    return "#CCCCCCFF"


def export_colored_3mf(
    parts: List[Dict],  # [{"name": str, "mesh": trimesh.Trimesh, "color": "#rrggbb"}]
    out_path: str,
) -> None:
    """
    Write a standards-compliant multi-object colored 3MF archive that opens cleanly
    in Bambu Studio, OrcaSlicer, PrusaSlicer, Chitubox, and Lychee Slicer while
    preserving exact assembly coordinates and distinct per-part display colors.
    """
    content_types = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">\n'
        '  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>\n'
        '  <Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>\n'
        '</Types>\n'
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n'
        '  <Relationship Target="/3D/3dmodel.model" Id="rel0" '
        'Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>\n'
        '</Relationships>\n'
    )

    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<model unit="millimeter" xml:lang="zh-CN" '
        'xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02" '
        'xmlns:m="http://schemas.microsoft.com/3dmanufacturing/material/2015/02">',
        '  <metadata name="Title">Model Splitter Assembly</metadata>',
        '  <resources>',
        '    <basematerials id="1">',
    ]
    for p in parts:
        nm = p["name"].replace('"', "'").replace("&", "&amp;")
        lines.append(f'      <base name="{nm}" displaycolor="{_hex_to_3mf_color(p["color"])}"/>')
    lines.append('    </basematerials>')

    obj_ids = []
    for idx, p in enumerate(parts):
        oid = idx + 2
        obj_ids.append(oid)
        tm: trimesh.Trimesh = p["mesh"]
        v = np.asarray(tm.vertices, dtype=np.float64)
        f = np.asarray(tm.faces, dtype=np.int32)
        nm = p["name"].replace('"', "'").replace("&", "&amp;")
        lines.append(f'    <object id="{oid}" name="{nm}" type="model" pid="1" pindex="{idx}">')
        lines.append('      <mesh>')
        lines.append('        <vertices>')
        v_strs = [f'          <vertex x="{x:.4f}" y="{y:.4f}" z="{z:.4f}"/>' for x, y, z in v]
        lines.extend(v_strs)
        lines.append('        </vertices>')
        lines.append('        <triangles>')
        f_strs = [f'          <triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in f]
        lines.extend(f_strs)
        lines.append('        </triangles>')
        lines.append('      </mesh>')
        lines.append('    </object>')

    lines.append('  </resources>')
    lines.append('  <build>')
    for oid in obj_ids:
        lines.append(f'    <item objectid="{oid}"/>')
    lines.append('  </build>')
    lines.append('</model>\n')

    with zipfile.ZipFile(out_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=3) as zf:
        zf.writestr("[Content_Types].xml", content_types.encode("utf-8"))
        zf.writestr("_rels/.rels", rels.encode("utf-8"))
        zf.writestr("3D/3dmodel.model", "\n".join(lines).encode("utf-8"))


def export_bundle(
    parts: List[Dict],
    dowels: List[Dict],
    test_bar: Optional[trimesh.Trimesh],
    joint_reports: List[Dict],
    source_name: str,
    out_dir: str,
    peg_cfg: Dict,
) -> Dict[str, str]:
    """Write colored 3MF, STL zip, test bar STL, and Markdown/JSON audit report."""
    os.makedirs(out_dir, exist_ok=True)
    path_3mf = os.path.join(out_dir, f"{source_name}_分件装配版.3mf")
    path_zip = os.path.join(out_dir, f"{source_name}_分件STL包.zip")
    path_bar = os.path.join(out_dir, f"LCD公差测试销条_{peg_cfg.get('radial_clearance', 0.15):.2f}mm.stl")
    path_json = os.path.join(out_dir, "split_report.json")
    path_md = os.path.join(out_dir, "split_report.md")

    export_colored_3mf(parts + dowels, path_3mf)

    with zipfile.ZipFile(path_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=3) as zf:
        for i, p in enumerate(parts, 1):
            buf = io.BytesIO()
            p["mesh"].export(buf, file_type="stl")
            safe_name = f"{i:02d}_{p['name']}.stl".replace("/", "_").replace("\\", "_")
            zf.writestr(safe_name, buf.getvalue())
        for j, d in enumerate(dowels, 1):
            buf = io.BytesIO()
            d["mesh"].export(buf, file_type="stl")
            safe_name = f"dowel_{j:02d}_{d['name']}.stl".replace("/", "_").replace("\\", "_")
            zf.writestr(safe_name, buf.getvalue())
        if test_bar is not None:
            buf = io.BytesIO()
            test_bar.export(buf, file_type="stl")
            zf.writestr("00_LCD_tolerance_test_bar.stl", buf.getvalue())

    if test_bar is not None:
        test_bar.export(path_bar, file_type="stl")

    part_summaries = []
    for p in parts:
        tm: trimesh.Trimesh = p["mesh"]
        dims = tm.bounds[1] - tm.bounds[0] if len(tm.vertices) else np.zeros(3)
        part_summaries.append({
            "name": p["name"],
            "color": p["color"],
            "faces": int(len(tm.faces)),
            "watertight": bool(tm.is_watertight),
            "volume_cm3": round(abs(float(tm.volume)) / 1000.0, 2) if tm.is_watertight else 0.0,
            "dims_mm": [round(float(x), 2) for x in dims],
        })

    report = {
        "source": source_name,
        "peg_config": peg_cfg,
        "part_count": len(parts),
        "dowel_count": len(dowels),
        "parts": part_summaries,
        "joints": joint_reports,
    }
    with open(path_json, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)

    md_lines = [
        f"# 拆件体检报告：{source_name}",
        "",
        f"- **零件数量**：{len(parts)} 件（含独立插销 {len(dowels)} 根）",
        f"- **默认桩型**：`{peg_cfg.get('peg_type')}` | **单边径向间隙**：`{peg_cfg.get('radial_clearance')} mm` | **防顶死底隙**：`{peg_cfg.get('depth_clearance')} mm` | **最小壁厚保护**：`{peg_cfg.get('min_wall')} mm`",
        "",
        "## 零件清单",
        "| 零件 | 面数 | 水密 | 体积 (cm³) | 尺寸 (mm) |",
        "| :--- | ---: | :---: | ---: | :--- |",
    ]
    for ps in part_summaries:
        md_lines.append(
            f"| {ps['name']} | {ps['faces']:,} | {'✅' if ps['watertight'] else '⚠️'} | "
            f"{ps['volume_cm3']} | {ps['dims_mm'][0]}×{ps['dims_mm'][1]}×{ps['dims_mm'][2]} |"
        )
    md_lines += [
        "",
        "## 桩位明细",
        "| 接口 | 类型（实际） | 内切半径 | 桩半径 | 公/母深 (mm) | 最小壁厚余量 | 状态 | 备注 |",
        "| :--- | :--- | ---: | ---: | :--- | ---: | :---: | :--- |",
    ]
    for jr in joint_reports:
        badge = "✅" if jr["status"] == "ok" else ("⚠️降级" if jr["status"] == "degraded" else "⏭️跳过")
        md_lines.append(
            f"| {jr['part_a']} ↔ {jr['part_b']} | `{jr['peg_type_used']}` | {jr['inradius_mm']} | "
            f"{jr['peg_radius_mm']} | {jr['depth_male_mm']}/{jr['depth_female_mm']} | "
            f"{jr['wall_margin_mm']} | {badge} | {jr['note']} |"
        )
    md_lines += [
        "",
        "> 建议：LCD 树脂正式打印前，先用压缩包内 `00_LCD_tolerance_test_bar.stl` 试打测试销条（前侧 1–5 条刻槽对应围绕当前公差的 5 档间隙），确认插拔手感后再量产主件。",
    ]
    with open(path_md, "w", encoding="utf-8") as f:
        f.write("\n".join(md_lines) + "\n")

    return {
        "3mf": path_3mf,
        "zip": path_zip,
        "test_bar": path_bar if test_bar is not None else "",
        "json": path_json,
        "md": path_md,
    }
