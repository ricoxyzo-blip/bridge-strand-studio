---
name: parametric-3d-generator-kit
description: >-
  3D 打印参数化生成器工程规范与避坑手册（覆盖新一代 Vite + Three.js + Manifold WASM 秒开前端/平台双栖架构，
  以及存量 Python + Pyodide v0.29.3 双模脚手架，沉淀自 bridge_strand_studio 与 chip_studio V4）。
  在新建任何 3D 参数化生成器、特种 FDM 工艺/多色平嵌/批量排盘/精密卡扣模型、或涉及 .3MF 切片打包与平台接入时 MUST 先读取本 Skill，
  避免重复造轮子与重踩实机打印坑。
---

# Parametric 3D Generator Kit（工程复用与避坑手册）

在 `e:\建模` 新建 3D 打印参数化生成器时，优先采用第 1.1 节纯前端秒开 WASM + 平台/离线双栖架构；维护或扩展存量 Python 双模项目时，底层代码直接从 `e:\建模\generator_kit\` 拷贝；UI 设计同步遵循 `makerlab-ui-system` Skill。

## 1. 标准技术栈（双轨：新项目秒开 WASM 优先 + 存量 Python 双模维护）

### 1.1 新项目首选：纯前端秒开 WASM + 平台/离线双栖架构（推荐）
- **工程骨架**：`Vite + TypeScript + Vue 3`，静态相对路径挂载（`base: './'`，资源引用走 `import.meta.env.BASE_URL`）。
- **3D 渲染与外部化**：使用 `Three.js` 并在面向宿主平台发布时将其设为构建 `external`（`rollupOptions.external: ['three', /^three\//]`，由 `index.html` 的 `<script type="importmap">` 按环境映射），配合写实 PLA PBR 棚拍光（HDR 环境贴图、接触阴影、32° 法线折痕阈值、XYZ 视图操作轴）提升成品摄影质感。
- **核心几何与图形轮子（0.3 秒冷启动，彻底告别 Pyodide 重加载）**：
  - `elalish/manifold`（`Manifold WASM`，约 `1–2 MB`，C++ 级水密布尔零崩溃）；
  - `opentype.js`（轻量字体转矢量轮廓，替代几十 MB 的运行时 `matplotlib`；按需从平台素材接口或本地开源字体目录懒加载）；
  - `AngusJohnson/Clipper2`（2D 偏置与布尔防微缝尖刺）、`visioncortex/vtracer`（彩图转矢量）、`cozmo/jsQR`（二维码导出前真解码拦截）；
  - 彩图多色量化：放在 Web Worker 中执行 **Lab 空间 K-Means++ + ΔE76 合并 + 耗材色板 LUT 吸附**，不卡主线程且色槽映射准确。
- **平台 SDK 离线双栖适配**：将外部创客平台 SDK（登录、云端项目存档、真实机型列表、字体/SVG 素材库、一键唤起切片软件、埋点）封装在独立薄适配层 `platformAdapter.ts` 中——宿主环境内走原生能力，本地或静态站点打开时自动平滑降级为 `localStorage` + 本地下载 `.3MF`。
- **纯前端生产级 `.3MF` 打包（如 `fflate`）**：
  - 严格右手系 **Z-up、单位 mm、底面 `Z = 0`**，外法线逆时针 CCW；
  - 盘面校验区分**编辑态容差 `0.01 mm`** 与 **导出态四边强制留白 `> 15 mm`**（自动居中/分盘）；
  - 完整写入多盘浅底摄影棚缩略图（`Metadata/plate_N.png` + `Metadata/model_settings.config` + `[Content_Types].xml` + `_rels/.rels`），并内嵌标准模板配方 JSON（支持拖回网页重编与平台模板复用）；
  - 自主掌控 ZIP/XML 层后，可同步补齐通用导出库普遍缺失的**暗槽暂停层 XML**、**按对象逐件打印（Print by Object）减废料排布**与**干净耗材槽位**。

### 1.2 存量 Python 双模脚手架（维护 `bridge_strand_studio` / `chip_studio` / `gear_unicorn_studio`）
- **几何内核**：纯 **`NumPy + Shapely`**，严禁在核心几何模块里引入 `trimesh` / `scipy` / `open3d` 等重依赖（`.3MF` 缩略图兜底可选用 `Pillow`）。
- **网格协议**：右手系 **Z-up，单位 mm，打印底面严格 `Z = 0`**，外法线逆时针 CCW。统一返回：
  ```python
  {"verts": v, "tris": t, "parts": {...}, "preview_parts": {...}, "stats": {...}}
  ```
- **前后端二进制传输**：`<uint32 tri_count>` + 连续 `float32` 数组 `(px, py, pz, nx, ny, nz)`，零 JSON 膨胀；有机参考体开启 `smooth=True` 顶点平均法线。
- **双模运行**：本地 `server.py`（`/api/health` 探测成功 → `"server"`）与静态 GitHub Pages（Pyodide **`v0.29.3`** WASM → `"wasm"`）共用**完全相同的接口契约**。
  - **Pyodide Shapely 踩坑（血泪）**：旧版 `v0.27.5` 的 `geos-3.12.1.zip` 遇 `0.00018 mm²` 擦边微缝或 `set_precision(..., mode="valid_output")` 会触发不可捕获的 C++ `TopologyException` 导致整个 WASM 崩溃；**一律锁死 `Pyodide v0.29.3`（内置静态链接 `shapely 2.0.7`）+ OverlayNG `grid_size=0.005`（`union_all`/`difference`/`intersection`）+ 入参 `_clean_ring_pts` 去折返尖刺 + Earcut 兜底与自交（蝴蝶结）轮廓自动修复**（遇到几何异常时静默修复或降级友好提示，严禁把原始几何异常弹框甩给用户）。
  - 静态部署时字体 `@font-face` 一律用相对路径 `./fonts/...`（禁止 `/fonts/...`），无 3D 刻字需求的项目严禁打包中文字体；每次修改 `core/*.py` 或前端脚本后必须同步递增 `py_worker.js` 的 `CORE_CACHE_VER`、`backend_client.js` 的 `py_worker.js?v=` 以及 `index.html` 的 `?v=` 防浏览器旧缓存错配。
- **存量 3D 预览引擎**：沿用 `generator_kit/web/webgl_viewer_core.js` 或 `chip_studio/web/webgl_viewer_core.js`（原生 WebGL2、软接触 AO 阴影、底部补光、`clipZ` 剖切、非剖切态 `gl.CULL_FACE`）。
- **静态构建**：若有 `docs/`（如 `bridge_strand_studio`），每次修改 `core/` 或 `web/` 后必须运行 `build_pages.py` 重新打包，**禁止手改 `docs/`**。

## 2. 多色平嵌筹码 / 纪念币 / 钥匙扣铁律（沉淀自 `chip_studio` V4）

实测对照参考 STL（`3D0062_ELEGOO-maker chip-v2` 中间芯 `0.94→2.07mm`、`JupiterSR` 中间芯 `1.14→1.87mm`）及真实 ElegooSlicer 截图：

1. **必须有连续中间结构芯（防掰碎第一铁律）**：
   - 严禁让多色边条从 `Z=0 → Z=T` 整高竖直对接，PLA 异色竖直对接缝一掰就裂。
   - **默认 `整圈实心芯` (`eco`)**：`Z=0.80→2.20mm` 整盘单色连续实心圆盘（例 `Ø40.0mm`），零中层换色，换色次数大幅下降（默认 2 色筹码 `8` 次 vs 全高贯穿 `15` 次）。
   - **可选 `燕尾贯穿芯` (`full`)**：外圈 `0.90mm` 双色表皮保留全高边条，内部用 `Ø38.2mm` 实心芯 + **真梯形燕尾锚扣**（外颈 `0.72×` 窄、内头 `1.18×` 宽、吃进芯体 `1.55mm`）机械互锁。
   - 独立开放 **`中间芯` (`core`)** 颜色指定行，避免隐藏不可控。
2. **内嵌钥匙扣穿孔防破环**：
   - 启用 `inner_hole` 时自动 **`phase_shift_half=True`**（边条错开半个扇区，让 12 点钟正落纯色 `rim_a` 实体中心）；
   - 整条删除与孔/护圈相交的内圈刻线（杜绝悬空碎白三角）；
   - 挤出全高（`0→T`）单色 **`hole_boss` 护圈**。
3. **Shapely 布尔与倒角网格防锯齿/防闪烁铁律**：
   - **严禁在相邻多色外壳交界处调用 `simplify(0.003)`**——会在弧面边角产生 `0.5mm` 尖刺倒折三角形，导致 WebGL 法线翻转与黑斑 Z-fighting。
   - 相邻异色外壳用 **`rim_b.buffer(0.02)`** 做互补裁切，消除重合面；
   - 倒角放样采用精确 CNC 径向钳位 `min(rl, radius - inset)`（4 段倒角环），保证外法线严格朝外（`min_dot >= 0`）；
   - 内部暗槽可用性判定加浮点容差 **`eps = 1e-4`**（曾因 `2.0 >= 1.8 + 0.2` 浮点误差静默跳过 `coin` 暗槽）；
   - WebGL 仅在未剖切（`clipZ >= 900.0`）时开启硬件 `gl.CULL_FACE`；剖切滑块查看 `Z=0.8` 等共面交界时易产生预览 Z-fighting 闪烁（不影响导出切片），需如实标注或做剖面封盖。
4. **矢量精度与字体版权铁律**：
   - 圆形/圆角内置矢量图标必须用高分段（**`polyCircle seg=96`**、圆角 **`seg=12`**），否则放大 `2D/3D` 边缘明显呈多边形棱角。
   - **严禁随工具分发 Windows 专有字体**（微软雅黑 / Impact / Georgia 等）；统一随包携带免费商用/OFL 字体并附 `LICENSE.md`（已沉淀在 `chip_studio/fonts/`：`HarmonyOS Sans SC Bold`、`Alibaba PuHuiTi`、`Liberation Sans/Narrow/Serif`、`DejaVu Sans Mono`），同时支持 `straight / top_arc / bot_arc / ring` 排版。
5. **内部暗槽与配重（防投诉闭环）**：
   - 支持 `NFC`（`Ø25.4×0.8mm`）、`磁铁`（`Ø10.3×1.2mm`）、**`1 元硬币配重`**（`Ø25.4×1.8mm`，自动增厚到 `4.0mm`：`0.8` 底 + `2.0` 腔 + `1.2` 顶，第 15 层 `Z=3.0mm` 暂停）；
   - 自动写入 `Metadata/custom_gcode_per_layer.xml`、界面琥珀色提醒、导出文件名附带暂停层后缀（如 `_Coin_L15pause`）。
6. **生产级多色 `.3MF` 导出配置**：
   - **浅底缩略图与资源管理器兼容**：`Metadata/plate_1.png` + `plate_1_small.png` 必须用浅象牙白径向渐变摄影棚底并补齐 `_rels/.rels`（防止深色筹码在 Windows 资源管理器里显示为黑方块）；
   - **平嵌高质感参数（默认关闭熨烫！）**：**`ironing_type="no ironing"`**（实测多色平嵌开启熨烫易拖花/粘料，明确关闭）、浅色先打顺序（light-before-dark）+ 非对称冲料矩阵、`top_surface_pattern="monotonicline"`、`bottom_surface_pattern="monotonic"`、`infill_wall_overlap="25%"`、`initial_layer_speed="30"`、`initial_layer_infill_speed="40"`、`seam_position="aligned"`、`100%` `zig-zag`、`3` 墙、`5` 顶底壳、`prime_tower_width="25"`；
   - **真实 `0.2mm` 喷嘴参数**：`layer_height="0.1"`、`line_width="0.22"`（勿只改标签不改线宽/层高）；
   - **配方回读**：内嵌 `Metadata/chip_studio_recipe.json`，支持把 `.3MF` 拖回页面直接继续编辑；`Description` 使用干净的 `"Generated by ..."`；
   - **诚实估算**：单喷嘴换色时间/废料/克重需与真实切片器（如 ElegooSlicer）对标校准至 `±20%` 内。
7. **图转矢量与二维码闸门经验**：
   - `vectorizer.js` 采用 640px 处理 + 前景限幅描边补偿（trapping），消除多色拼缝白线；上传后替换现有图标并智能排版、自动吸附至最近真实耗材色卡。
   - **二维码与自动排布边界条件**：二维码导出前接入真实 `jsQR` 解码校验；**无二维码的盘面严禁误报二维码错误**（如把普通 `margin` 检查误判为二维码不可扫）；自动排版与图层统计必须排除 `type === "pattern"` 底纹层与 `editionFrame: true` 同心装饰外框，避免把文字推到留白窗外或把分值数字推到 `ROYAL CLUB` 外框下方。
8. **可组合花纹引擎 & 免前端布尔留白挖空（沉淀自 `chip_studio` V5）**：
   - 别靠堆静态模板撑丰富度：拆为 **「盘面底纹分区 × 可调基础纹样（及用户自制纹样不可变快照）× 沿任意外轮廓等弧长采样排布（环绕/同心/平铺/镜像/单体）× 安全密度上限 + 前景留白挖空」**。
   - **2D/3D 严格一致挖空法**：图层统一按 `[前景(Logo/文字/QR), 留白挖空层(baseSlot), 活花纹, 盘面分区]` 编译——后端 Shapely 正序布尔裁切、前端 2D Canvas 逆序叠加绘制，零前端布尔引擎依赖即可做到所见即所得、水密且自动避开内穿孔与二维码。
9. **整套批量复用、4 色硬件感知分盘与均衡多盒收纳（沉淀自 `chip_studio` V5）**：
   - **模板外框与可替换字段解耦**：套系模板拆为固定装饰外框 + 带 `fieldRole`（固定 / 分值 / 姓名 / 编号）的可替换文本；支持「存为我的底版（应用时深拷贝防串改）」。
   - **权威可编辑批量清单**：批量生成弹窗必须提供可逐行增删改的权威清单表（禁止静默截断）、显式确认替换目标与背面保留策略，并提供「追加 / 替换 / 取消」与一步 `Ctrl+Z` 撤销。
   - **硬件色槽上限感知分盘 + SKU 对账**：多色混排（如 CC2 4 色上限）每盘严控 `<= max_colors`（4 色）并按色系亲和分组；界面与导出 `print-list.txt` 按稳定 `sku_id` 完整对账总枚数与各款数量。
   - **均衡多盒收纳与中文名单兼容**：整套按几何兼容分组，超单盒排数上限时采用**均衡分盒**（如 `6 排 → 3+3` 而非 `5+1`），明确显示「装入枚数 / 标准容量」；收纳盒排标全面兼容中文/非数字名单（自动编号 + 导出 `tray-mapping.txt`），严禁假定标签必为数字。
   - **零门槛分享优于高门槛投稿**：普通用户不会手动提 GitHub PR/Issue 附件投稿；分享闭环优先做 URL 配方链接 + `.3MF` 内嵌配方拖回重编 + 浅底展示卡 PNG。

## 3. 桥接细丝 & 牺牲墙实机打印铁律（沉淀自 `bridge_strand_studio`）

1. **牺牲墙宁稳勿薄**：
   - 推荐厚度 **`0.65 mm`**，且必须在 `.3MF` `Metadata/model_settings.config` 的 `<part>` 级强制覆盖 **`wall_loops="2"`** 和 `sparse_infill_density="5%"`。
   - 曾因把墙减薄到 `0.46 mm` + 硬编码 `wall_loops="1"` 导致桥接丝撕脱、打出一团毛线球（真实踩坑！）。
   - 底部加**双侧锚定裙脚**（内 `1.8 mm` + 外 `3.2 mm`，2 层高）防止翘边倾倒。
2. **细丝锚定深度必须吃透壁厚**：
   - 单丝向外插入牺牲墙至少 **`0.50–0.55 mm`**（`embed_out`），向内托插入实体壁确保完全封闭不穿帮（皮肤面/正面 0 刺出）。
3. **桥接失败先查“锚定面”，别盲目缩短长度**：
   - 出现脱丝/乱丝时，先对照上一版能打出来的提交 diff（看墙厚、`wall_loops`、`embed_out`、风扇、桥接流量），不要第一反应就砍短悬空跨度。
4. **切片级默认参数（已在 `generator_kit/core/exporter_3mf.py` 固化）**：
   - `enable_support="0"`、`brim_type="auto_brim"`、`bridge_density="100%"`、`thick_bridges="0"`、`fan_max_speed="100%"`、`overhang_fan_speed="100%"`、`wipe="0"`。
   - 细丝宽度 `<= 0.45 mm` 时自动切 `wall_generator="arachne"` + `detect_thin_wall="1"`；否则用 `classic`。
   - **默认单色输出（`multicolor=False`）**：绝不默认塞多槽 `<basematerials>`（仅在筹码/钥匙扣等明确多色工具中默认多色），避免单色模型误触发换料。
5. **层高严格对齐**：所有竖直 `z` 和层距 `z_pitch` 用 `snap_to_layer()` / `snap_pitch()` 对齐到整数倍 `layer_height`。

## 4. 装配、配合公差与批量排盘铁律

1. **曲面件配曲面治具，严禁用平面近似**：
   - 对弯曲外壳做插塞/治具时，必须沿同一条 3D 曲线（弦长投影 `x(phi)`、`d(x)` 矢高）生成匹配曲面，并给 FDM **单边 `0.75 mm` 间隙 + `1.0–1.15 mm` 引导倒角**。
2. **少用细长 Z 轴分叉卡扣**：
   - FDM 沿 Z 层间容易掰断。优先采用 **45° 自支撑阶梯大面积贴合舌片**（如 `12 mm` 搭接 + `0.15 mm` 胶层间隙），兼容纳米双面胶/魔术贴/热熔胶。
3. **精密卡槽/卡扣类工具必须自带「5 分钟 3 挡公差测试小样」**：
   - 洞洞板挂扣、滑盖卡盒、旋钮轴孔、插槽件均受耗材收缩影响（例：卡槽常见 PLA 单边 `+0.15 mm` / 总 `+0.30 mm`，PETG 需放宽至 `+0.35 mm`）；一键提供紧/标准/松测试块导出并允许用户在界面反选挡位，大幅降低首打翻车率。
4. **批量整盘排产与防废料原则**：
   - 凡涉及多件差异化定制（色卡、名单牌、插牌、展架组件），优先支持多行文本/表格粘贴批量生成、自动按热床四边 `> 15 mm` 留白分页排盘；多卷不同耗材同盘打印单色件时，支持按对象逐件打印（Print by Object）预留喷头避让间距，极大降低换料废料。
5. **用户颜色选择必须贯穿导出**：
   - 预览改色时，同步把 `filament_color` / 料槽色板传给几何与打包层，准确写入 `.3MF` 的 `filament_colour` 与 MMU 槽位，绝不残留默认废槽。

## 5. 视觉验收与反自嗨规则

- **必须看最终成品外视角 + 真实切片软件截图**，不能只盯着“打印态”或“内壁”看拓扑没破面就宣布完成！
  - 例 1：底座打“透气孔/菱形槽”在成品外视角会露斑秃网格；
  - 例 2：2D 筹码预览看似正常，放大 `3D` 边缘却有 `simplify` 尖刺法线闪烁、图标多边形锯齿、或 Explorer `.3MF` 缩略图黑底。
- **有已知瑕疵就如实写明**，禁止假绿勾。
- **禁止未经验证的数值宣称**：有符号体积（外法线 CCW）、尺寸配合、壁厚、暗槽层高、`.3MF` XML 字段全部用脚本实测（参考 `generator_kit/templates/test_suite_template.py` 与 `chip_studio/tests/test_chip_studio.py`）。
- **无功能增益的参数/选项果断砍掉**，主面板坚持克制、小白一眼会用。

## 6. 跨项目可复用资产索引

- **通用底层脚手架**：`e:\建模\generator_kit\`（清单见 `generator_kit/README.md`）
- **多色筹码/文字/字体/缩略图资产**：`e:\建模\chip_studio\`（`fonts/` 6 款免费商用字体 + `LICENSE.md`、`web/vectorizer.js`、`web/showcase_export.js`、`web/icons_extra.js`、`core/exporter_3mf.py`）
- **参考人头网格**：`e:\建模\bridge_strand_studio\core\head_scan.bin`（Lee Perry-Smith / Infinite Realities，**必须保留 CC-BY 3.0 署名**）
- **UI 设计规范**：`e:\建模\.agents\skills\makerlab-ui-system\SKILL.md`
- **待做新选题池**：`e:\建模\bridge_strand_studio\IDEAS_BACKLOG.md`
