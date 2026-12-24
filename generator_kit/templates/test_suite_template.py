"""
Reusable end-to-end .3MF / STL / printer-centering verification helper template.
Copy into your new generator's test_suite.py and plug in your modes/params.
"""
import io
import json
import xml.etree.ElementTree as ET
import zipfile

M_NS = {"m": "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"}


def inspect_3mf(
    mf_bytes: bytes,
    expected_wg: str | None = None,
    multicolor: bool = False,
    printer: str = "elegoo_cc",
    expect_sac_infill: bool = False,
    expected_color: str | None = None,
):
    """Validate 3MF zip structure, bed centering, filament slots, and local sacrificial overrides."""
    with zipfile.ZipFile(io.BytesIO(mf_bytes)) as z:
        names = set(z.namelist())
        required = {
            "[Content_Types].xml",
            "_rels/.rels",
            "3D/3dmodel.model",
            "Metadata/project_settings.config",
            "Metadata/model_settings.config",
        }
        assert required.issubset(names), f"Missing 3MF entries: {required - names}"

        root = ET.fromstring(z.read("3D/3dmodel.model"))
        items = root.findall(".//m:build/m:item", M_NS)
        assert items, "Missing <build>/<item>"
        tr = items[0].attrib.get("transform", "").strip()
        exp_center = "90 90 0" if printer == "a1_mini" else "128 128 0"
        assert tr.endswith(exp_center), f"Expected center '{exp_center}', got transform='{tr}'"

        cfg = json.loads(z.read("Metadata/project_settings.config").decode("utf-8"))
        if expected_wg is not None:
            assert cfg["wall_generator"] == expected_wg, f"Expected wg={expected_wg}, got {cfg['wall_generator']}"
        if expected_color is not None:
            assert cfg["filament_colour"][0].upper() == expected_color.upper(), (
                f"Expected color {expected_color}, got {cfg['filament_colour']}"
            )

        ms = ET.fromstring(z.read("Metadata/model_settings.config"))
        part_exts, part_infills, part_walls = {}, {}, {}
        for pel in ms.findall(".//part"):
            meta = {m.attrib["key"]: m.attrib["value"] for m in pel.findall("metadata") if "key" in m.attrib and "value" in m.attrib}
            pname = meta.get("name", "")
            part_exts[pname] = meta.get("extruder")
            if "sparse_infill_density" in meta:
                part_infills[pname] = meta["sparse_infill_density"]
            if "wall_loops" in meta:
                part_walls[pname] = meta["wall_loops"]

        bases = root.findall(".//m:basematerials/m:base", M_NS)
        if not multicolor:
            assert len(bases) <= 1, f"Single-color 3MF should not have multi-slot basematerials: {len(bases)}"
            assert len(cfg["filament_colour"]) == 1, f"Expected 1 filament slot, got {cfg['filament_colour']}"
            assert all(v == "1" for v in part_exts.values()), f"Expected all parts extruder=1, got {part_exts}"
        else:
            assert len(bases) >= 2, f"Multicolor 3MF missing basematerials slots: {len(bases)}"
            assert len(cfg["filament_colour"]) >= 2, f"Expected >=2 filament slots, got {cfg['filament_colour']}"

        if expect_sac_infill:
            sac_keys = [k for k in part_infills if "sacrificial" in k.lower() or "牺牲墙" in k]
            assert sac_keys and part_infills[sac_keys[0]] == "5%", f"Expected sacrificial_wall 5% infill, got {part_infills}"
            assert part_walls.get(sac_keys[0]) == "2", f"Expected sacrificial_wall wall_loops='2', got {part_walls}"

        return cfg["wall_generator"], part_exts
