# 筹码工坊 V4（`chip_studio`）项目档案与经验沉淀

> **定位**：面向小白的多色桌游计分筹码 / 纪念币 / 钥匙扣参数化生成器（纯 `NumPy + Shapely` 几何内核 + 原生 WebGL2 + Elegoo CC2 / A1 mini / P1S `.3MF` 一键导出）。  
> **合规口径**：统一使用「桌游计分 / 分值 / 纪念币」等中性表述。

## 1. 快速启动与测试

- **启动本地服务**：运行 `启动筹码工坊.bat` 或 `python e:\建模\chip_studio\server.py 8770`（访问 `http://127.0.0.1:8770/`；`8765` 留给 `bridge_strand_studio`）。
- **自动化校验**：`python e:\建模\chip_studio\tests\test_chip_studio.py`
- **静态资源范围**：独立目录运行，不修改 `docs/`、`bridge_strand_studio/`、`model_splitter/`。

## 2. 已固化的核心标准（避免下次重复讨论）

| 维度 | 最终标准 | 原因 / 血泪来源 |
| :--- | :--- | :--- |
| **中间结构层** | 默认 `整圈实心芯` (`eco`)：`Z=0.80→2.20mm` 连续单色 `Ø40.0mm`；可选 `燕尾贯穿芯` (`full`)：`Ø38.2mm` 芯 + 真梯形燕尾（颈 `0.72×` / 头 `1.18×` / 深 `1.55mm`） | 无中间层的全高异色竖缝打印出来一掰就碎；`eco` 相比 `full` 换色大幅减少（默认 2 色 `8` 次 vs `15` 次） |
| **独立芯色控制** | 第 3 步开放 `底盘 / 中间芯 / 主边 / 边条 / 刻线` 5 部位分配 | 让用户能直观控制中间层颜色与强度逻辑 |
| **钥匙扣内孔加固** | `phase_shift_half=True` 避开边条 + 整条删掉碰孔刻线 + 全高 `hole_boss` 护圈 | 防止穿孔切碎边条或残留悬空碎白三角 |
| **倒角与布尔卫生** | 去掉相邻外壳的 `simplify(0.003)`；改用 `rim_b.buffer(0.02)` 互补裁切 + CNC 径向钳位倒角；WebGL 非剖切态开启 `gl.CULL_FACE` | 修复 `0.5mm` 倒折尖刺导致的法线翻转与橙黑竖缝 Z-fighting |
| **矢量与字体** | 圆形图标 `seg=96`、圆角 `seg=12`；随包 6 款免费/开源商用字体（见 `fonts/LICENSE.md`），支持 `straight/top_arc/bot_arc/ring` | 消除 `福圈` 多边形棱角；杜绝微软雅黑/Impact 等专有字体再分发风险 |
| **颜色与耗材** | 全站单一底部色槽条 + 14 个真实 Elegoo PLA 中文色卡名，传图色自动吸附 | 消除「预设圆点 + 部位 hex + 底部色槽」3 套颜色打架 |
| **内部暗槽** | `NFC`（`Ø25.4×0.8mm`）、`磁铁`（`Ø10.3×1.2mm`）、`1 元硬币配重`（`Ø25.4×1.8mm`，自动增厚至 `4.0mm`、L15 / `Z=3.0mm` 暂停）；判定带 `1e-4` 容差 | 避免浮点误差静默跳过暗槽；琥珀提醒 + XML 暂停层 + 文件名后缀 `_Coin_L15pause` 防投诉 |
| **3MF 导出质感** | 浅象牙白径向底 `Metadata/plate_1.png`；`ironing_type="top"`、`monotonicline`/`monotonic`、`infill_wall_overlap="25%"`、`initial_layer_speed="30"`、`seam_position="aligned"`、真实 `0.2mm` 喷嘴（`lh=0.1, lw=0.22`）、内嵌 `chip_studio_recipe.json` | 解决资源管理器黑方块图标、平嵌顶面质感差、`.3MF` 无法二次编辑 |
| **UI 与交互** | 原型 **C3 + E2**（牌桌深绿绒面 + 4 步向导 `1 款式 → 2 图案 → 3 颜色 → 4 打印`），`1280×860` 每步零滚动；单一主 `导出` CTA；中性切片打印板（不造假拉耳）；全局 50 步 `Ctrl+Z/Y`、`Arrow` 微调、`localStorage` 自动保存、拖拽回读 `.3MF` | 去 AI 味、零裸 Emoji、零研发黑话、正文 `>= 12px`、新手 3 分钟出文件 |

## 3. 已验证 vs 待实机验证 / 后续 Backlog

- **已验证**：`test_chip_studio.py` 全过；有符号体积与外法线检查通过；ElegooSlicer 真实切片截图确认水密多色切片；`1280×860` 浏览器 4 步零滚动、0 报错、0 404、`fonts/*` 全部 HTTP `200`。
- **已知预览瑕疵（不影响导出切片）**：拖动 3D `剖切` 滑块查看 `Z=0.8` 截面时，未封盖的剖面会看到 `core` 与背面图案共面交界处的轻微 Z-fighting 闪烁。
- **待实机验证**：
  1. CC2 实打 `eco` 与 `full` 两种边条的抗掰 / 跌落 / 叠放强度与渗色。
  2. ElegooSlicer 1.5 识别 `NFC` (L10) / `磁铁` (L12) / `硬币` (L15) 暂停层与浅底 `plate_1.png` 缩略图。
  3. 实测 10 组切片对标并校准预计时间 / 换色 / 废料公式（目标 `±20%` 内）。
  4. 实打二维码用微信 / iPhone / 安卓 3 机测试扫码率。
- **后续迭代优先级**：
  1. `jsQR` 导出前真实解码闸门（不可扫直接阻断/强提示）。
  2. 传图转矢量增强：插入前细特征标红 + 多色合并/删除确认条 + 可选 AI 徽章风重绘。
  3. WebGL `剖切` 截面封盖/微偏移，消除预览共面闪烁。
  4. 扩充图标库（`24 → 60`）、活动 CSV 批量名单、配套可叠放筹码盒 / D6 骰子 / Dealer 按钮。

> 跨项目通用 UI 与工程经验已合并至 [../AGENTS.md](../AGENTS.md)、[../.agents/skills/makerlab-ui-system/SKILL.md](../.agents/skills/makerlab-ui-system/SKILL.md) 与 [../.agents/skills/parametric-3d-generator-kit/SKILL.md](../.agents/skills/parametric-3d-generator-kit/SKILL.md)。
