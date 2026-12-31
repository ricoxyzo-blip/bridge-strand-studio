"""
Build static GitHub Pages bundle for Chip Studio V4 under e:/建模/docs/chip/.
NEVER touches docs/index.html, docs/py_worker.js, docs/core/*, or bridge_strand_studio/.
"""
from __future__ import annotations
import os
import shutil

ROOT = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(ROOT)
SRC_CORE = os.path.join(ROOT, "core")
SRC_WEB = os.path.join(ROOT, "web")
SRC_FONTS = os.path.join(ROOT, "fonts")

OUT_DIR = os.path.join(REPO_ROOT, "docs", "chip")
OUT_CORE = os.path.join(OUT_DIR, "core")
OUT_FONTS = os.path.join(OUT_DIR, "fonts")

CORE_FILES = [
    "__init__.py",
    "mesh_utils.py",
    "chip_presets.py",
    "chip_generator.py",
    "chip_plate.py",
    "chip_tray.py",
    "chip_printability.py",
    "chip_text.py",
    "exporter_3mf.py",
    "profile_elegoo_cc2_04.json",
]

WEB_FILES = [
    "index.html",
    "styles.css",
    "app.js",
    "i18n.js",
    "locale_en.js",
    "community.json",
    "backend_client.js",
    "py_worker.js",
    "webgl_viewer_core.js",
    "icons_library.js",
    "icons_extra.js",
    "editions.js",
    "qr_gen.js",
    "font_outline.js",
    "vectorizer.js",
    "showcase_export.js",
    "pattern_engine.js",
    "inspiration_engine.js",
]

WEB_DIRS = ["logos", "samples", "vendor"]


def main() -> None:
    if os.path.exists(OUT_DIR):
        shutil.rmtree(OUT_DIR)
    os.makedirs(OUT_CORE, exist_ok=True)
    os.makedirs(OUT_FONTS, exist_ok=True)

    for fname in CORE_FILES:
        shutil.copy2(os.path.join(SRC_CORE, fname), os.path.join(OUT_CORE, fname))

    for fname in WEB_FILES:
        shutil.copy2(os.path.join(SRC_WEB, fname), os.path.join(OUT_DIR, fname))

    for dname in WEB_DIRS:
        src_d = os.path.join(SRC_WEB, dname)
        dst_d = os.path.join(OUT_DIR, dname)
        if os.path.isdir(src_d):
            shutil.copytree(src_d, dst_d)

    for fname in os.listdir(SRC_FONTS):
        src_f = os.path.join(SRC_FONTS, fname)
        if os.path.isfile(src_f):
            shutil.copy2(src_f, os.path.join(OUT_FONTS, fname))

    total_files = 0
    total_bytes = 0
    for dp, _, fns in os.walk(OUT_DIR):
        for fn in fns:
            total_files += 1
            total_bytes += os.path.getsize(os.path.join(dp, fn))
    print(f"Built Chip Studio GitHub Pages bundle: {OUT_DIR}")
    print(f"Files: {total_files}, Total size: {total_bytes / (1024 * 1024):.2f} MB")


if __name__ == "__main__":
    main()
