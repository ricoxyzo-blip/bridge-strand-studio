"""Build static GitHub Pages bundle for Gear Unicorn Studio under e:/建模/docs/unicorn/.

NEVER touches docs/index.html, docs/chip/, docs/core/, or bridge_strand_studio/.
"""
from __future__ import annotations

import os
import shutil

ROOT = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(ROOT)
SRC_CORE = os.path.join(ROOT, "core")
SRC_WEB = os.path.join(ROOT, "web")
SRC_FONTS = os.path.join(SRC_WEB, "fonts")

OUT_DIR = os.path.join(REPO_ROOT, "docs", "unicorn")
OUT_CORE = os.path.join(OUT_DIR, "core")
OUT_FONTS = os.path.join(OUT_DIR, "fonts")

CORE_FILES = [
    "__init__.py",
    "unicorn_kinematics.py",
    "unicorn_generator.py",
    "exporter_3mf.py",
    "profile_elegoo_cc2_04.json",
    "profile_bambu_a1m_04.json",
]

WEB_FILES = [
    "index.html",
    "styles.css",
    "webgl_viewer_core.js",
    "backend_client.js",
    "py_worker.js",
    "app.js",
]


def main() -> None:
    if os.path.exists(OUT_DIR):
        shutil.rmtree(OUT_DIR)
    os.makedirs(OUT_CORE, exist_ok=True)
    os.makedirs(OUT_FONTS, exist_ok=True)

    for fname in CORE_FILES:
        shutil.copy2(os.path.join(SRC_CORE, fname), os.path.join(OUT_CORE, fname))

    for fname in WEB_FILES:
        shutil.copy2(os.path.join(SRC_WEB, fname), os.path.join(OUT_DIR, fname))

    if os.path.isdir(SRC_FONTS):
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
    print(f"Built Gear Unicorn Studio GitHub Pages bundle: {OUT_DIR}")
    print(f"Files: {total_files}, Total size: {total_bytes / (1024 * 1024):.2f} MB")


if __name__ == "__main__":
    main()
