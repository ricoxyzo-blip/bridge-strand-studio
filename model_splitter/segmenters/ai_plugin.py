# -*- coding: utf-8 -*-
"""
Pluggable AI 3D Part Segmentation Hook (M3).

The core engine only consumes a 1D int32 `face_labels` array (length = proxy_faces).
So when running locally on RTX 3060 12 GB, you can later drop in:
  - SAMesh (gtangg12/samesh, SAM2 + normals/SDF multiview lifting — ~8-12 GB VRAM)
  - PartField (nv-tlabs/PartField, ~1.16 GiB checkpoint, non-commercial only)
  - Remote 24 GB GPU running Hunyuan3D-Part (P3-SAM)
without modifying boolean cutting, LCD GK peg generation, or 3MF/STL export.
"""

from __future__ import annotations

from typing import Tuple
import numpy as np


def list_available_ai_backends() -> dict:
    """Check which optional AI segmentation backends are installed locally."""
    backends = {}
    for name in ("sam2", "samesh", "partfield", "torch"):
        try:
            __import__(name)
            backends[name] = True
        except Exception:
            backends[name] = False
    return backends


def run_ai_segment(
    proxy_verts: np.ndarray,
    proxy_faces: np.ndarray,
    backend: str = "samesh",
    target_parts: int = 8,
) -> Tuple[np.ndarray, int]:
    """Raise a clear status message until optional AI weights are installed."""
    raise RuntimeError(
        f"可选 AI 分割后端 `{backend}` 尚未安装。当前可直接用内置「智能凹缝预分割」+「平面切 / 涂抹拆件 / 合并」完成拆件。"
    )
