# 通用 3D 参数化生成器脚手架（`generator_kit`）

本目录是从 `bridge_strand_studio`（胡须造型工坊）实机打印并上线 GitHub Pages 验证后的**可复用底层件集合**。  
后续做新类型的 3D 打印生成器（宠物头套、流苏/圣诞树、键盘刷、收纳格、悬空画框等）时，**直接拷贝使用，不要重复造轮子**。

## 目录清单

| 文件 | 作用 | 依赖 |
| :--- | :--- | :--- |
| [core/mesh_utils.py](./core/mesh_utils.py) | 水密几何原语、层高对齐 (`snap_to_layer`/`snap_pitch`)、`make_beams_batch`、`make_curved_strip_wall`、`raycast_down_y`、`slice_mesh_segments`、`mesh_to_stl_bytes`、`load_stl_bytes`、`estimate_print_metrics` | 纯 `NumPy` |
| [core/exporter_3mf.py](./core/exporter_3mf.py) | Bambu Studio / OrcaSlicer / ElegooSlicer 兼容 `.3MF` 打包器（默认单色防误换料、可选 `multicolor` AMS 分色、`elegoo_cc` / `a1_mini` 自动居中、牺牲墙局部 `5%` 填充 + `wall_loops="2"`） | `NumPy` + 标准库 |
| [core/profile_elegoo_cc2_04.json](./core/profile_elegoo_cc2_04.json) | 真实 Elegoo CC2 0.4mm 切片基础配置 | JSON |
| [core/profile_bambu_a1m_04.json](./core/profile_bambu_a1m_04.json) | 真实 Bambu A1 mini 0.4mm 切片基础配置 | JSON |
| [web/webgl_viewer_core.js](./web/webgl_viewer_core.js) | 无 Three.js 依赖的 WebGL2 3D 视口（三点棚拍光 + 180/256mm 热床网格 + Z 轴切片预览面 + 鼠标/手机触控轨道相机） | 原生 WebGL2 |
| [web/py_worker_template.js](./web/py_worker_template.js) | Pyodide v0.27.5 纯前端 WASM Worker 模板（3 CDN 容灾、LRU 缓存、dataclass 自动转型、二进制网格传输） | Pyodide WASM |
| [web/build_pages_template.py](./web/build_pages_template.py) | 一键生成 `docs/` 静态站点（含 `.nojekyll`） | 标准库 |
| [templates/server_template.py](./templates/server_template.py) | 零依赖 `ThreadingHTTPServer` 本地开发后端（与 WASM Worker 接口 1:1 一致，前端双模无缝切换） | `NumPy` + 标准库 |
| [templates/test_suite_template.py](./templates/test_suite_template.py) | `.3MF` XML / 热床居中 / 单色 vs 多色 / 颜色写入 / 牺牲墙 `wall_loops="2"` 自动化校验函数 | 标准库 |

## 5 分钟启动新生成器清单

1. **先读两份本地规范**：
   - 工程复用与实机避坑：[../.agents/skills/parametric-3d-generator-kit/SKILL.md](../.agents/skills/parametric-3d-generator-kit/SKILL.md)
   - UI 设计与品牌差异化：[../.agents/skills/makerlab-ui-system/SKILL.md](../.agents/skills/makerlab-ui-system/SKILL.md)
2. **拷贝 `core/`、`web/`、`templates/`** 到新项目目录（例如 `e:\建模\<new_tool>\`）。
3. **写一个纯 `NumPy + Shapely` 业务模块** `core/<new_tool>.py`，返回标准字典：
   ```python
   {
       "verts": verts,          # (N, 3) float64, Z-up, 贴合 Z=0
       "tris": tris,            # (M, 3) int32, 外法线 CCW
       "parts": {...},          # 导出部件 {name: (v, t)}
       "preview_parts": {...},  # 仅预览辅助件（如参考头模/桌面），不进 STL/3MF
       "stats": {
           "triangle_count": len(tris),
           "bbox_mm": [bx, by, bz],
           "print_estimate": estimate_print_metrics(parts, layer_height=lh),
           "slicer_profile": {...},
       },
   }
   ```
4. **保持双模零漂移**：在 `server.py` 与 `web/py_worker.js` 中注册同一个 `mode` 与 `CORE_FILES` 清单。
5. **可选参考人体资产**：若新工具需要人脸比例参考，请直接从 `bridge_strand_studio/core/head_scan.bin` 引用或拷贝，并保留 Lee Perry-Smith / Infinite Realities **CC-BY 3.0** 署名。
6. **待排期点子库**：跨品类新选题见 [../bridge_strand_studio/IDEAS_BACKLOG.md](../bridge_strand_studio/IDEAS_BACKLOG.md)。
