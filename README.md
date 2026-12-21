---
title: Bridge-Strand Studio
emoji: 🧵
colorFrom: blue
colorTo: green
sdk: docker
app_port: 7860
pinned: false
---

# Bridge-Strand Studio — FDM 桥接细丝 / 悬空丝 3D 模型生成器

🚀 **在线直接使用（免安装、永久免费、纯浏览器 3D 引擎）：**
👉 **https://ricoxyzo-blip.github.io/bridge-strand-studio/**

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/ricoxyzo-blip/bridge-strand-studio)

基于 FDM 水平无支撑桥接（Horizontal Bridging）工艺的在线 / 本地 3D 参数化模型生成器，支持实时 WebGL2 3D 预览（桌面鼠标 + 手机触屏）、Z 轴逐层切片透视、人体参考头模与 70°C 热水定型效果模拟，以及一键导出水密 `.STL` 与预配置 Bambu Studio / OrcaSlicer / ElegooSlicer 参数的 `.3MF` 工程文件。

## 一键上线部署（永久免费 24 小时公网分享）

- **方式 1：Render 一键部署（推荐，2 分钟出公网 HTTPS 链接）**
  直接点击上方 **Deploy to Render** 按钮（或打开 `https://render.com/deploy?repo=https://github.com/ricoxyzo-blip/bridge-strand-studio`），用 GitHub 授权后点 **Apply**，自动按 `render.yaml` + `Dockerfile` 构建上线。
- **方式 2：Hugging Face Spaces（免费 2 核 16GB RAM，无休眠延迟）**
  在 [Hugging Face Spaces](https://huggingface.co/new-space) 新建 **Docker** 类型 Space，直接导入或推送本仓库即可自动构建为 `https://<你的用户名>-bridge-strand-studio.hf.space`。
- **方式 3：Railway / Zeabur / 自有云服务器**
  直接连接本 GitHub 仓库或运行 `docker build -t bridge-strand-studio . && docker run -p 7860:7860 bridge-strand-studio`。

## 本地运行
- Windows 双击：`启动模型生成器.bat`
- 命令行：
  ```bash
  pip install -r bridge_strand_studio/requirements.txt
  python bridge_strand_studio/server.py 8765
  ```

## 三大内置创作引擎
1. **🎅 胡须 / 毛发模式（`bridge_strand_studio/core/santa_beard.py`）**
   - 真人体 U 形椭圆全包裹络腮圣诞大胡子，CAD 解析平滑曲线 + GEOS 约束三角剖分（零锯齿、100% 水密、零支撑）。
   - 耳前顶角加厚水滴挂耳绳扣（360° 封闭加厚环）、内侧 `0.55 mm` 独立 CAD 亲肤防磨倒角、鼻下避让凹槽与 `≥ 0.9 mm` 光滑封闭内壁。
   - 内置 1:1 人体参考头模 + 挂耳松紧绳示意 + 真实丝长 70°C 热水定型模拟，以及一键导出配套 **三件套定型治具（嘴部八字分流塞 + 宽齿顺毛梳 + Ø12mm 卷毛棒）**。
2. **🌿 草坪 / 刷毛阵列模式（`bridge_strand_studio/core/grass_grid.py`）**
   - 支持标准 Gridfinity 底座或自定义矩形底座，自动 90° 侧躺排版，支持双片面对面共用中间牺牲墙（省料防翘）。
3. **🌧️ 框内悬空丝景模式（`bridge_strand_studio/core/suspended_scene.py`）**
   - 支持矩形与拱形水密闭框，内置雨幕 + 蘑菇射线遮挡避雨、水面分层穿透悬浮（支持上传自定义 `.STL` 主体自动缩放悬浮）、以及多层几何弦艺。

## 自带测试与全量几何审计
```bash
python bridge_strand_studio/audit_project.py
python bridge_strand_studio/test_suite.py
```
