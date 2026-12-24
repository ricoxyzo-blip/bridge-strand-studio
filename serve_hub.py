"""Lightweight local static server for the generator navigation hub (serves docs/).

Ensures proper MIME types on Windows (e.g. .js, .wasm, .otf, .webp) so all
browser-based WASM generators work cleanly from a single origin.
"""
from __future__ import annotations

import functools
import http.server
import mimetypes
import os
import sys
import webbrowser

ROOT = os.path.dirname(os.path.abspath(__file__))
DOCS_DIR = os.path.join(ROOT, "docs")


class HubHandler(http.server.SimpleHTTPRequestHandler):
    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-cache")
        super().end_headers()


def main() -> None:
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8760
    mimetypes.add_type("application/javascript", ".js")
    mimetypes.add_type("application/wasm", ".wasm")
    mimetypes.add_type("image/webp", ".webp")
    mimetypes.add_type("font/otf", ".otf")
    mimetypes.add_type("font/ttf", ".ttf")
    mimetypes.add_type("application/octet-stream", ".bin")

    handler = functools.partial(HubHandler, directory=DOCS_DIR)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", port), handler)
    url = f"http://127.0.0.1:{port}/hub/"
    print(f"造物工坊导航页已启动: {url}")
    print("  - 胡须造型工坊: http://127.0.0.1:{}/".format(port))
    print("  - 筹码工坊:     http://127.0.0.1:{}/chip/".format(port))
    print("  - 齿轮飞马工坊: http://127.0.0.1:{}/unicorn/".format(port))
    print("  - 智能拆件工坊: 请单独双击 model_splitter\\启动智能拆件工坊.bat (:8788)")
    print("按 Ctrl+C 停止服务。")
    if "--no-browser" not in sys.argv:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n服务已停止。")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
