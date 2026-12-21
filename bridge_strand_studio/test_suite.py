"""End-to-end automated verification suite for Bridge-Strand Studio."""
import io
import json
import os
import struct
import sys
import threading
import urllib.request
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import server


def main():
    httpd = server.ThreadingHTTPServer(("127.0.0.1", 0), server.StudioHandler)
    port = httpd.server_address[1]
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    base_url = f"http://127.0.0.1:{port}"

    try:
        # 1. Index page
        html = urllib.request.urlopen(base_url + "/").read().decode("utf-8")
        assert "Bridge-Strand Studio" in html and "glCanvas" in html
        print(f"[PASS] GET / index.html loaded ({len(html)} bytes)")

        # 2. All 3 modes + sub-modes
        test_cases = [
            ("santa_beard", {"jaw_width": 136, "jaw_depth": 82, "beard_length_center": 42, "strand_width": 0.60}),
            ("santa_beard", {"jaw_width": 136, "jaw_depth": 82, "beard_length_center": 42, "strand_width": 0.40}),
            ("grass_grid", {"use_gridfinity": True, "grid_x": 1, "grid_y": 1, "dual_face_to_face": True}),
            ("suspended_scene", {"scene_type": "rain_mushroom", "frame_style": "rect"}),
            ("suspended_scene", {"scene_type": "water_suspended", "frame_style": "arch"}),
            ("suspended_scene", {"scene_type": "string_art", "frame_style": "rect"}),
        ]

        for mode, params in test_cases:
            req = urllib.request.Request(
                base_url + "/api/generate",
                data=json.dumps({"mode": mode, "params": params}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            res = json.loads(urllib.request.urlopen(req).read().decode("utf-8"))
            assert res["ok"], f"{mode} failed: {res}"
            tok = res["token"]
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

            # 3MF export check
            mf_b = urllib.request.urlopen(f"{base_url}/api/export/3mf?token={tok}&name=test_{mode}").read()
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
                cfg = json.loads(z.read("Metadata/project_settings.config").decode("utf-8"))
                expected_wg = "arachne" if stats["strand_section_mm"][0] <= 0.45 else "classic"
                actual_wg = cfg["wall_generator"]
                assert actual_wg == expected_wg, f"Expected {expected_wg}, got {actual_wg}"

            label = params.get("scene_type", f"w={params.get('strand_width', 'std')}")
            print(
                f"[PASS] {mode:15s} ({str(label):15s}) | tris={stats['triangle_count']:6d} "
                f"| strands={stats['strand_count']:4d} | wg={actual_wg:7s} | 3mf={len(mf_b)/1024:6.1f}KB"
            )

        # 3. Also verify output Santa Beard files on disk!
        out_dir = r"e:\建模\output"
        for fname in [
            "santa_claus_beard_classic.stl",
            "santa_claus_beard_classic.3mf",
            "santa_claus_beard_deluxe_long.stl",
            "santa_claus_beard_deluxe_long.3mf",
        ]:
            fpath = os.path.join(out_dir, fname)
            assert os.path.exists(fpath) and os.path.getsize(fpath) > 50_000, f"Missing or tiny output: {fpath}"
            print(f"[PASS] Output verified: {fpath} ({os.path.getsize(fpath)/1024:.1f} KB)")

    finally:
        httpd.shutdown()
    print("\nALL END-TO-END TESTS PASSED!")


if __name__ == "__main__":
    main()
