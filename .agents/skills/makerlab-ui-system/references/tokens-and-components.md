# MakerLab 设计 Tokens 与可复用组件配方

基于实测 MUI CSS 变量（`--mui-palette-colorSystem-*`）与本仓库 `bridge_strand_studio/web/index.html` 已验证落地的样式整理。

## 1. 全局基准 Tokens

```css
:root {
  /* 品牌主色（MakerWorld 官方） */
  --ml-green: #00ae42;
  --ml-green-hover: #009c3b; /* 官方深态亦见 #007b55 */
  --ml-green-soft: rgba(0, 174, 66, 0.16);
  --ml-blue: #0e65e9;        /* AI / 工程强调色，Parametric 亦用 #007aff */
  --ml-warn: #f09a17;
  --ml-fail: #e14747;

  /* 字体与圆角 */
  --ml-font: "Open Sans", -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Microsoft YaHei", system-ui, sans-serif;
  --ml-radius-xs: 4px;
  --ml-radius-sm: 8px;
  --ml-radius-md: 12px;
  --ml-radius-lg: 14px;
  --ml-radius-xl: 16px;
  --ml-radius-pill: 999px;
}
```

## 2. 主题色板预设（按原型选用）

### 预设 A：混合工作台（推荐默认 — 花瓶 / 透光浮雕 / 胡须）
```css
--header-bg: #ffffff;
--header-border: #ebebeb;
--header-text: #1f1f1f;
--header-muted: #6e6e6e;
--stage-bg: radial-gradient(circle at 38% 42%, #4a4c50 0%, #34363a 75%, #2b2d30 100%);
--panel: #262729;
--panel-elev: #313337;
--panel-input: #1d1e20;
--surface: #333539;
--surface-hover: #3e4146;
--border: rgba(255, 255, 255, 0.085);
--border-strong: rgba(255, 255, 255, 0.16);
--text: #f3f4f6;
--text-dim: #cfd3d9;
--muted: #9aa0a9;
--accent: #00ae42;
```

### 预设 D：纯暗工程工作室（推荐参数化/拆件工坊）
```css
--bg-base: #141414;
--bg-code: #1a1a1a;
--bg-middle: #242424;
--grey-200: #333333;
--grey-300: #474747;
--text: rgba(255, 255, 255, 0.87);
--accent: #007aff; /* 若需统一品牌绿，改为 #00ae42 */
```

### 预设 C/E：浅色画布 / 向导模式（推荐标牌 / 钥匙扣 / 步骤向导）
```css
--bg-top: #ffffff;
--bg-base: #f7f7f7; /* 向导页可用 #f3f3f3 */
--card-bg: #ffffff;
--border: #ebebeb;
--grey-900: #1f1f1f;
--grey-700: #5c5c5c;
--grey-600: #858585;
--accent: #00ae42; /* AI 向导可用 #0e65e9 */
```

## 3. 标志性组件规范

1. **白顶栏 (`54px`)**：左侧放「品牌 SVG 图标 + 工具名 + 轻灰能力标签 pill（如 `免支撑 3D 打印`）」，右侧放「打印机/喷嘴选择 + 次级白按钮（指南/分享）+ 主色 `导出`/`下载` 按钮」。
2. **左悬浮竖向胶囊坞**：`top: 16px; left: 16px; gap: 10px`，每组 `background: rgba(34,35,38,0.92); backdrop-filter: blur(10px); border-radius: 12px; padding: 5px`，组内分隔「状态/工具」与「参考叠加层（头模/热床/灯效）」。
3. **右悬浮参数卡标题**：左侧 `3px` 宽、高 `14px` 的 `#00AE42` 圆角竖条 + 粗体短标题（如 `胡须定制` / `形状&表面`），右侧可放 2~3 个一键场景预设胶囊（如 `经典 / 超长 / 儿童`）。
4. **视觉化选项卡（Tile Grid）**：3~5 列等宽，圆角 `10px`，上部放 **居中对称单色/微立体 SVG 图标**，下部放 2~4 字短标签。深色面板选中态用 **`1.5px solid #ffffff`**  Crisp 白框（极具官方质感）；浅色面板选中态用 **`1.5px solid #00ae42`**。
5. **胶囊开关（Toggle Switch）**：`34×18px` 圆角胶囊，关态 `#4a4d54`，开态 `#00ae42`，白色 `14px` 圆点平滑位移动画。
6. **滑块 + 数字输入徽标**：轨道 `3px` 高，已填部分与圆点为 `#00ae42`，右侧配 `width: 52px`、`#1d1e20` 深底数字显示框（可附单位 `mm`/`°`）。
7. **折叠进阶区 (`<details>`)**：必须设置 `outline: none` 并仅在 `:focus-visible` 给极淡绿环，避免点击后出现刺眼默认橙框。
8. **视口居中避让**：当右侧有宽 `W` + 右边距 `M` 的悬浮面板时，3D canvas 容器设 `right: W + M + 4px`（如 `348 + 16 + 4 = 368px`），确保模型永远处于左侧可视区正中央。
9. **底部柔和相机条 / 视图切换**：`正视 · 侧视 · 内壁 · 俯视 · 重置`（或 `装配预览｜分盘`），不要让其中一个按钮用刺眼高亮色抢掉导出主按钮的视觉重心。
10. **导出弹窗要素（对齐官方）**：主按钮 `.3MF`（含切片配置），次按钮 `.STL`，按需附「喷嘴/机型选择」与「配件分盘按钮（如治具、挂耳钩、加长片）」。

## 4. 关键避坑记录（已踩坑沉淀）

- **JS 字典键名严格对齐**：动态渲染 SVG 选项卡时，必须校验每个选项键都有对应 SVG（避免出现部分卡片空白图标，如曾经的 `kids` / `extra` / `lush` 缺图）。
- **`1280×860` 高度预算**：若右卡包含折叠滑块，展开时仍需确保**打印信息 4 行（尺寸 / 耗材 / 时长 / 热床）**完整露在 sticky footer 上方，不被裁切。
- **不要滥用 Emoji 和警告色**：禁止把界面做成满屏橙色/红色警报或每个按钮带一个 Emoji；只在真正影响打印成败的地方（如超出 A1 mini 热床）使用 `--ml-warn`。
