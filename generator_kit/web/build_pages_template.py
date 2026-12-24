"""
Template GitHub Pages bundler script.
Copies web/index.html, web/py_worker.js, and listed core/* files cleanly into docs/.
Always run this after editing web/ or core/; never edit docs/ by hand.
"""
import os
import shutil

ROOT = os.path.dirname(os.path.abspath(__file__))
SRC_APP = os.path.join(ROOT, "my_generator")  # TODO: update app folder name
DOCS_DIR = os.path.join(ROOT, "docs")
DOCS_CORE = os.path.join(DOCS_DIR, "core")

CORE_FILES = [
    "__init__.py",
    "mesh_utils.py",
    "exporter_3mf.py",
    "profile_elegoo_cc2_04.json",
    "profile_bambu_a1m_04.json",
    # TODO: add your generator modules here
]


def main():
    os.makedirs(DOCS_CORE, exist_ok=True)
    shutil.copy2(os.path.join(SRC_APP, "web", "index.html"), os.path.join(DOCS_DIR, "index.html"))
    shutil.copy2(os.path.join(SRC_APP, "web", "py_worker.js"), os.path.join(DOCS_DIR, "py_worker.js"))
    for fname in CORE_FILES:
        shutil.copy2(os.path.join(SRC_APP, "core", fname), os.path.join(DOCS_CORE, fname))
    with open(os.path.join(DOCS_DIR, ".nojekyll"), "w", encoding="utf-8") as f:
        f.write("")
    print(f"Built GitHub Pages bundle in {DOCS_DIR} ({len(CORE_FILES) + 3} files)")


if __name__ == "__main__":
    main()
