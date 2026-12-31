import { uiText } from "./i18n.js";
/**
 * 1080x1080 shareable Front + Back Dual-Face Tabletop Postcard PNG generator for Chip Studio.
 * Composites Front + Back chips over velvet felt tabletop, numbered light-before-dark filament
 * swatch cards, honest specs, and an optional scannable recipe/share QR code in the corner.
 */
import { qrToVectorPaths } from "./qr_gen.js?v=3";

export function renderShowcaseCardPng({
  drawFaceFn,
  title,
  subtitle,
  colors = [],
  colorNames = [],
  shareUrl = "",
}) {
  const S = 1080;
  const cvs = document.createElement("canvas");
  cvs.width = S;
  cvs.height = S;
  const ctx = cvs.getContext("2d");

  // Rich velvet felt-green tabletop studio backdrop with subtle vignette
  const bg = ctx.createRadialGradient(S * 0.5, S * 0.42, 60, S * 0.5, S * 0.5, S * 0.74);
  bg.addColorStop(0, "#1B5B4A");
  bg.addColorStop(0.58, "#0E392E");
  bg.addColorStop(1, "#071C17");
  ctx.fillStyle = bg;
  ctx.fillRect(0, 0, S, S);

  // Subtle brass double hairline frame (postcard craftsmanship)
  ctx.strokeStyle = "rgba(201, 155, 59, 0.42)";
  ctx.lineWidth = 2.5;
  ctx.strokeRect(34, 34, S - 68, S - 68);
  ctx.strokeStyle = "rgba(201, 155, 59, 0.16)";
  ctx.lineWidth = 1;
  ctx.strokeRect(44, 44, S - 88, S - 88);

  // Top studio eyebrow + title + spec subtitle
  ctx.fillStyle = "rgba(226, 193, 116, 0.76)";
  ctx.font = "600 18px 'ChipHarmony', 'Microsoft YaHei', sans-serif";
  ctx.textAlign = "center";
  ctx.textBaseline = "top";
  ctx.fillText(uiText("ELEGOO · 筹码工坊"), S * 0.5, 66);

  ctx.fillStyle = "#F4F2EC";
  ctx.font = "700 44px 'ChipHarmony', 'Microsoft YaHei', sans-serif";
  ctx.fillText(title === "自定义多色筹码" || !title ? uiText("自定义多色筹码") : title, S * 0.5, 102);

  ctx.fillStyle = "rgba(226, 193, 116, 0.92)";
  ctx.font = "600 22px 'ChipHarmony', 'Microsoft YaHei', sans-serif";
  ctx.fillText(uiText(subtitle || "40 × 3.0 mm · 整圈实心芯"), S * 0.5, 162);

  // Draw Front & Back crisp chips onto offscreen canvases and place with deep tabletop shadow
  const chipSize = 408;
  const drawSide = (faceKey, cx, cy, caption) => {
    const off = document.createElement("canvas");
    off.width = chipSize;
    off.height = chipSize;
    drawFaceFn(off, faceKey, chipSize);

    // Subtle tabletop spotlight halo beneath chip
    const halo = ctx.createRadialGradient(cx, cy + 28, 40, cx, cy + 28, chipSize * 0.58);
    halo.addColorStop(0, "rgba(0,0,0,0.44)");
    halo.addColorStop(1, "rgba(0,0,0,0)");
    ctx.fillStyle = halo;
    ctx.beginPath();
    ctx.arc(cx, cy + 28, chipSize * 0.58, 0, Math.PI * 2);
    ctx.fill();

    ctx.save();
    ctx.shadowColor = "rgba(0,0,0,0.52)";
    ctx.shadowBlur = 38;
    ctx.shadowOffsetY = 20;
    ctx.drawImage(off, cx - chipSize * 0.5, cy - chipSize * 0.5);
    ctx.restore();

    ctx.fillStyle = "rgba(244, 242, 236, 0.78)";
    ctx.font = "600 20px 'ChipHarmony', 'Microsoft YaHei', sans-serif";
    ctx.textAlign = "center";
    ctx.fillText(document.documentElement.lang === "en" ? caption.split(" · ").pop() : caption, cx, cy + chipSize * 0.5 + 24);
  };

  drawSide("front", S * 0.305, S * 0.495, "正面 · FRONT");
  drawSide("back", S * 0.695, S * 0.495, "背面 · BACK");

  // Bottom filament recipe strip (left-aligned if QR present, centered otherwise)
  const uniqueCols = colors.slice(0, 6);
  const hasQr = Boolean(shareUrl);
  const stripY = S - 122;
  if (uniqueCols.length) {
    const pillW = 128;
    const gap = 12;
    const totalW = uniqueCols.length * pillW + (uniqueCols.length - 1) * gap;
    const startX = hasQr ? Math.max(70, (S - 230 - totalW) * 0.5) : (S - totalW) * 0.5;
    uniqueCols.forEach((hex, idx) => {
      const x = startX + idx * (pillW + gap);
      const label = colorNames[idx] || `色 ${idx + 1}`;
      ctx.fillStyle = "rgba(250, 248, 243, 0.10)";
      ctx.strokeStyle = "rgba(226, 193, 116, 0.28)";
      ctx.lineWidth = 1.2;
      ctx.beginPath();
      ctx.roundRect(x, stripY, pillW, 40, 20);
      ctx.fill();
      ctx.stroke();

      ctx.beginPath();
      ctx.arc(x + 20, stripY + 20, 10, 0, Math.PI * 2);
      ctx.fillStyle = hex;
      ctx.fill();
      ctx.lineWidth = 1.6;
      ctx.strokeStyle = "rgba(255,255,255,0.65)";
      ctx.stroke();

      ctx.fillStyle = "#F4F2EC";
      ctx.font = "600 16px 'ChipHarmony', 'Microsoft YaHei', sans-serif";
      ctx.textAlign = "left";
      ctx.textBaseline = "middle";
      ctx.fillText(uiText(label).slice(0, 10), x + 38, stripY + 21);
    });
  }

  // Optional scannable recipe/studio QR badge in bottom-right corner
  if (hasQr) {
    try {
      const qr = qrToVectorPaths(shareUrl, 100, "M", 2, "square");
      if (qr?.grid?.length) {
        const cardW = 122, cardX = S - 64 - cardW, cardY = S - 64 - cardW - 18;
        ctx.fillStyle = "#FAF8F3";
        ctx.beginPath();
        ctx.roundRect(cardX, cardY, cardW, cardW, 12);
        ctx.fill();
        const pad = 10;
        const n = qr.grid.length;
        const cell = (cardW - pad * 2) / n;
        ctx.fillStyle = "#1C1F23";
        for (let r = 0; r < n; r++) {
          for (let c = 0; c < n; c++) {
            if (qr.grid[r][c]) {
              ctx.fillRect(cardX + pad + c * cell, cardY + pad + r * cell, Math.ceil(cell), Math.ceil(cell));
            }
          }
        }
        ctx.fillStyle = "rgba(244, 242, 236, 0.72)";
        ctx.font = "600 14px 'ChipHarmony', 'Microsoft YaHei', sans-serif";
        ctx.textAlign = "center";
        ctx.textBaseline = "top";
        ctx.fillText(uiText("扫码同款创作"), cardX + cardW * 0.5, cardY + cardW + 6);
      }
    } catch {}
  }

  return cvs.toDataURL("image/png");
}
