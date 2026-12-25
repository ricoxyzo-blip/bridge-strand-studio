# Workspace Guidelines (`e:\建模`)

## 生成器工程与 UI 规范（强制前置阅读）

当你在本工作区**新建、重构、优化或审查任何 3D/2D 参数化生成器**（包括 `bridge_strand_studio`、`model_splitter`、`chip_studio` 以及后续新增的任何工具）时，**必须先读取**：

- **UI 设计系统**：[.agents/skills/makerlab-ui-system/SKILL.md](./.agents/skills/makerlab-ui-system/SKILL.md)
- **工程复用与避坑手册**：[.agents/skills/parametric-3d-generator-kit/SKILL.md](./.agents/skills/parametric-3d-generator-kit/SKILL.md)（并直接复用 [`generator_kit/`](./generator_kit/README.md) 中的底层模块与模板，避免重复造轮子）
- **团队选型、复盘与实操分享手册**：[guides/generator_guide.md](./guides/generator_guide.md)（配套 10 页提纲：[guides/generator_sharing_ppt_outline.md](./guides/generator_sharing_ppt_outline.md)）

### 立项前第 0 步（先判路子 + 先拆标杆与开源轮子）

动手前先判断需求该走哪条路（**人工建模固定 `.3MF` / 轻参数化 OpenSCAD·Fusion / 独立网页生成器 / AI + 固定底座**），能用大中小 3 个静态 `.3MF` 或半天轻参数化解决的，不强做网页生成器。确需做生成器时：
- 先拆 2–3 个高打印量标杆（重点看评论区翻车点），再按自家机器与场景修改重写；
- 优先复用成熟开源轮子（`Manifold`、`Clipper2`、`vtracer`、`jsQR`、`opentype.js`、`BOSL2`），避免无 3D 刻字的项目往 `docs/` 打包十几 MB 中文字体，Pyodide 统一锁死 `v0.29.3`。

### 开工前一次对齐清单（避免重复讨论）

新建生成器动手前，必须先一次性确认并写清以下 **5 条核心基准**（不拍脑袋硬做）：
1. **成品核心定义**：它拿在手里像什么？最怕哪种物理失效？（例：筹码必须有连续中间芯不断裂；桥接细丝必须锚定墙体）。
2. **默认机器 / 喷嘴 / 耗材**：默认打印机配置（如 Elegoo CC2 0.4mm）、单色 vs 多色槽数上限、真实耗材色卡名。
3. **结构与工艺默认值**：壁厚 / 层高对齐、表面工艺（平嵌可叠放 / 微凸 / 凹刻）、暗槽暂停（NFC / 磁铁 / 硬币配重）。
4. **UI 原型与品牌皮肤**：按决策矩阵选 1 主 + 1 辅（花瓶混合风 / 透光浮雕停靠风 / 2D+3D 小窗风 / 纯暗工程分盘风 / 浅色向导风 / 深色导航工坊风），禁止套模板硬上或抄拓竹绿白皮。
5. **验收口径**：几何水密 + 外法线 + 真实切片截图（非仅网页预览）+ `1280×860` 零滚动首屏 + 实机打印确认。

### 跨项目强制红线

- **去 AI 味 & 小白友好**：零裸 Emoji UI 图标、正文 `>= 12px`、零研发术语（禁用 `Arachne`/`布尔`/`槽位`/`象脚` 等直露面向用户）、单一色槽体系、每项功能只留 1 个入口、全屏只留 1 个主 `导出` CTA。
- **不造假写实**：热床/打印板用中性切片样式或实拍核验过的真实板形，严禁凭想象编造拉耳/丝印。
- **字体版权合规**：严禁再分发微软雅黑 / Impact / Georgia 等 Windows 专有系统字体；随工具分发的字体必须开源/免费商用并附 `LICENSE.md`（可复用 `chip_studio/fonts/`）。
- **定位合规**：涉及桌游/筹码类工具统一使用「桌游计分 / 分值 / 纪念币」等中性表述，避免敏感词。
- **必备体验基线**：全局撤销/重做（`Ctrl+Z/Y`）、`localStorage` 自动保存、拖拽回读 `.3MF` 内嵌配方、3MF 浅底缩略图防资源管理器黑底。

## 构建与推送约束

- **静态同步**：修改 `bridge_strand_studio/web/` 或 `bridge_strand_studio/core/` 后，必须运行 `python e:\建模\build_pages.py` 重新生成 `docs/`，**禁止直接手改 `docs/`**。
- **范围隔离**：修改 `chip_studio/` 时勿动 `docs/`、`bridge_strand_studio/`、`model_splitter/`（反之亦然）。
- **几何依赖**：核心几何模块（`core/*.py`）保持纯 `NumPy + Shapely`（缩略图渲染等导出辅助可选用 `Pillow`），禁止引入 `trimesh`/`scipy` 运行时依赖。
- **经验归档与多机同步**：每次完成一个生成器或踩出重要经验后，主动将结论合并进 `AGENTS.md` 与 `.agents/skills/`；按用户常驻授权，可仅针对 `AGENTS.md` 与 `.agents/` 提交并推送至 `origin main`，方便多台电脑拉取阅读（提交前须确认无密钥/隐私信息）。
- **业务代码发布闸门**：除上述经验文档外，涉及业务代码、`docs/` 或新项目的 `git commit` / `git push` 未经用户明确指令（例如「上传」），一律禁止执行。
- **Shell 环境**：Windows PowerShell 5.1，禁止使用 `&&` / `||`；复杂 Python 检查优先写 `.py` 脚本而非内联引号转义。
