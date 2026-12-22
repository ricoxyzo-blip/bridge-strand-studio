"""
Build static GitHub Pages bundle under e:/建模/docs/ from bridge_strand_studio/.
Copies index.html, py_worker.js, and core/*.py cleanly with zero drift.
"""
import os
import shutil

ROOT = os.path.dirname(os.path.abspath(__file__))
SRC_STUDIO = os.path.join(ROOT, "bridge_strand_studio")
DOCS_DIR = os.path.join(ROOT, "docs")
DOCS_CORE = os.path.join(DOCS_DIR, "core")

CORE_FILES = [
    "__init__.py",
    "mesh_utils.py",
    "head_and_styling.py",
    "styling_jig.py",
    "ear_hook.py",
    "santa_beard.py",
    "beard_extension.py",
    "grass_grid.py",
    "suspended_scene.py",
    "exporter_3mf.py",
    "profile_elegoo_cc2_04.json",
    "profile_bambu_a1m_04.json",
    "head_scan.bin",
]


def main():
    os.makedirs(DOCS_CORE, exist_ok=True)
    shutil.copy2(os.path.join(SRC_STUDIO, "web", "index.html"), os.path.join(DOCS_DIR, "index.html"))
    shutil.copy2(os.path.join(SRC_STUDIO, "web", "py_worker.js"), os.path.join(DOCS_DIR, "py_worker.js"))
    for fname in CORE_FILES:
        shutil.copy2(os.path.join(SRC_STUDIO, "core", fname), os.path.join(DOCS_CORE, fname))
    with open(os.path.join(DOCS_DIR, ".nojekyll"), "w", encoding="utf-8") as f:
        f.write("")
    print(f"Built GitHub Pages bundle in {DOCS_DIR} ({len(CORE_FILES) + 3} files)")


if __name__ == "__main__":
    main()
