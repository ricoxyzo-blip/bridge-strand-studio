"""End-to-end automated verification suite for Bridge-Strand Studio."""
import io
import json
import os
import struct
import sys
import threading
import urllib.request
import xml.etree.ElementTree as ET
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import server

M_NS = {"m": "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"}


def inspect_3mf(mf_b: bytes, expected_wg: str | None, multicolor: bool, printer: str, expect_sac_infill: bool = False):
    with zipfile.ZipFile(io.BytesIO(mf_b)) as z:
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

        ms = ET.fromstring(z.read("Metadata/model_settings.config"))
        part_exts = {}
        part_infills = {}
        for pel in ms.findall(".//part"):
            meta = {m.attrib["key"]: m.attrib["value"] for m in pel.findall("metadata") if "key" in m.attrib and "value" in m.attrib}
            pname = meta.get("name", "")
            part_exts[pname] = meta.get("extruder")
            if "sparse_infill_density" in meta:
                part_infills[pname] = meta["sparse_infill_density"]

        bases = root.findall(".//m:basematerials/m:base", M_NS)
        if not multicolor:
            assert len(bases) <= 1, f"Single-color 3MF should not have multi-slot basematerials: {len(bases)}"
            assert len(cfg["filament_colour"]) == 1, f"Expected 1 filament slot, got {cfg['filament_colour']}"
            assert all(v == "1" for v in part_exts.values()), f"Expected all parts extruder=1, got {part_exts}"
            if printer == "elegoo_cc":
                assert cfg.get("nozzle_temperature") == ["215"], f"nozzle_temperature={cfg.get('nozzle_temperature')}"
                assert cfg.get("additional_cooling_fan_speed") == ["30"], f"additional_cooling_fan_speed={cfg.get('additional_cooling_fan_speed')}"
                assert cfg.get("wipe") == ["0"], f"wipe={cfg.get('wipe')}"
                assert cfg.get("textured_plate_temp") == ["60"], f"textured_plate_temp={cfg.get('textured_plate_temp')}"
        else:
            assert len(bases) >= 2, f"Multicolor 3MF missing basematerials slots: {len(bases)}"
            assert len(cfg["filament_colour"]) >= 2, f"Expected >=2 filament slots, got {cfg['filament_colour']}"
            assert len(set(part_exts.values())) >= 2, f"Expected distinct extruders in multicolor mode, got {part_exts}"

        if expect_sac_infill:
            assert any(("sacrificial_wall" in k.lower() or "sacrificial wall" in k.lower() or "牺牲墙" in k) and v == "5%" for k, v in part_infills.items()), (
                f"Expected sacrificial_wall local sparse_infill_density='5%', got {part_infills}"
            )
        return cfg["wall_generator"], part_exts


def main():
    httpd = server.ThreadingHTTPServer(("127.0.0.1", 0), server.StudioHandler)
    port = httpd.server_address[1]
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    base_url = f"http://127.0.0.1:{port}"

    try:
        # 1. Index page
        html = urllib.request.urlopen(base_url + "/").read().decode("utf-8")
        assert ("胡须造型工坊" in html or "圣诞胡须生成器" in html or "Bridge-Strand Studio" in html) and "glCanvas" in html
        print(f"[PASS] GET / index.html loaded ({len(html)} bytes)")

        # 2. All 3 modes + sub-modes (including string_art heart & star)
        test_cases = [
            ("santa_beard", {"jaw_width": 136, "jaw_depth": 82, "beard_length_center": 42, "strand_width": 0.60}, True),
            ("santa_beard", {"jaw_width": 136, "jaw_depth": 82, "beard_length_center": 42, "strand_width": 0.40}, True),
            ("grass_grid", {"use_gridfinity": True, "grid_x": 1, "grid_y": 1, "dual_face_to_face": True}, True),
            ("suspended_scene", {"scene_type": "rain_mushroom", "frame_style": "rect"}, False),
            ("suspended_scene", {"scene_type": "water_suspended", "frame_style": "arch"}, False),
            ("suspended_scene", {"scene_type": "string_art", "frame_style": "rect", "frame_width": 84, "frame_height": 84, "frame_depth": 60, "string_art_chords": 32, "strand_width": 0.42, "string_pattern": "hyperbola"}, False),
            ("suspended_scene", {"scene_type": "string_art", "frame_style": "rect", "frame_width": 84, "frame_height": 84, "frame_depth": 60, "string_art_chords": 32, "strand_width": 0.42, "string_pattern": "heart"}, False),
            ("suspended_scene", {"scene_type": "string_art", "frame_style": "rect", "frame_width": 84, "frame_height": 84, "frame_depth": 60, "string_art_chords": 32, "strand_width": 0.42, "string_pattern": "star"}, False),
        ]

        last_santa_tok = None
        for mode, params, has_sac in test_cases:
            req = urllib.request.Request(
                base_url + "/api/generate",
                data=json.dumps({"mode": mode, "params": params}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            res = json.loads(urllib.request.urlopen(req).read().decode("utf-8"))
            assert res["ok"], f"{mode} failed: {res}"
            tok = res["token"]
            if mode == "santa_beard" and last_santa_tok is None:
                last_santa_tok = tok
            stats = res["stats"]

            # Fetch binary mesh for every part
            total_tris_bin = 0
            for part in res["parts"]:
                b = urllib.request.urlopen(f"{base_url}/api/mesh?token={tok}&part={part}").read()
                tc = struct.unpack("<I", b[:4])[0]
                assert len(b) == 4 + tc * 3 * 6 * 4, f"Binary size mismatch for {part}"
                total_tris_bin += tc
            assert total_tris_bin == stats["triangle_count"]

            # Slice check
            sl = json.loads(urllib.request.urlopen(f"{base_url}/api/slice?token={tok}&z=12.1").read().decode("utf-8"))
            assert isinstance(sl["segments"], list) and len(sl["segments"]) > 0

            # STL export check
            stl_b = urllib.request.urlopen(f"{base_url}/api/export/stl?token={tok}&name=test_{mode}").read()
            stl_tris = struct.unpack("<I", stl_b[80:84])[0]
            assert stl_tris == stats["triangle_count"] and len(stl_b) == 84 + stl_tris * 50

            expected_wg = "arachne" if stats["strand_section_mm"][0] <= 0.45 else "classic"

            # Default 3MF export: single-color + elegoo_cc centered at 128 128 0
            mf_b = urllib.request.urlopen(f"{base_url}/api/export/3mf?token={tok}&name=test_{mode}").read()
            actual_wg, _ = inspect_3mf(mf_b, expected_wg, multicolor=False, printer="elegoo_cc", expect_sac_infill=has_sac)

            # Multicolor 3MF export check (?multicolor=1)
            mf_mc = urllib.request.urlopen(f"{base_url}/api/export/3mf?token={tok}&name=test_{mode}_mc&multicolor=1").read()
            inspect_3mf(mf_mc, expected_wg, multicolor=True, printer="elegoo_cc", expect_sac_infill=has_sac)

            # A1 mini centering check (?printer=a1_mini)
            mf_a1m = urllib.request.urlopen(f"{base_url}/api/export/3mf?token={tok}&name=test_{mode}_a1m&printer=a1_mini").read()
            inspect_3mf(mf_a1m, expected_wg, multicolor=False, printer="a1_mini", expect_sac_infill=has_sac)

            label = params.get("string_pattern") or params.get("scene_type") or f"w={params.get('strand_width', 'std')}"
            print(
                f"[PASS] {mode:15s} ({str(label):15s}) | tris={stats['triangle_count']:6d} "
                f"| strands={stats['strand_count']:4d} | wg={actual_wg:7s} | 3mf={len(mf_b)/1024:6.1f}KB"
            )

        # 3. Styling jig export endpoint (default + a1_mini)
        jig_def = urllib.request.urlopen(f"{base_url}/api/export/jig?token={last_santa_tok}").read()
        inspect_3mf(jig_def, None, multicolor=False, printer="elegoo_cc")
        jig_a1m = urllib.request.urlopen(f"{base_url}/api/export/jig?token={last_santa_tok}&printer=a1_mini").read()
        inspect_3mf(jig_a1m, None, multicolor=False, printer="a1_mini")
        print(f"[PASS] /api/export/jig default & a1_mini verified ({len(jig_def)/1024:.1f} KB)")

        # 4. Verify output Santa Beard & Jig files on disk!
        out_dir = r"e:\建模\output"
        for fname in [
            "santa_claus_beard_classic.stl",
            "santa_claus_beard_classic.3mf",
            "santa_claus_beard_deluxe_long.stl",
            "santa_claus_beard_deluxe_long.3mf",
            "santa_beard_styling_jig.stl",
            "santa_beard_styling_jig.3mf",
        ]:
            fpath = os.path.join(out_dir, fname)
            assert os.path.exists(fpath) and os.path.getsize(fpath) > 10_000, f"Missing or tiny output: {fpath}"
            if fname.endswith(".3mf"):
                with open(fpath, "rb") as f:
                    inspect_3mf(f.read(), None, multicolor=False, printer="elegoo_cc", expect_sac_infill=("beard_" in fname and "styling_jig" not in fname))
            print(f"[PASS] Output verified: {fpath} ({os.path.getsize(fpath)/1024:.1f} KB)")

    finally:
        httpd.shutdown()
    print("\nALL END-TO-END TESTS PASSED!")


if __name__ == "__main__":
    main()
