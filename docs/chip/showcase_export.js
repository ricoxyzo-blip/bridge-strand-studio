/**
 * 1080x1080 shareable tabletop showcase PNG generator for Chip Studio.
 * Composites Front + Back chips side-by-side over the deep green felt tabletop with brass title & specs.
 */
export function renderShowcaseCardPng({ drawFaceFn, title, subtitle, colors = [] }) {
  const S = 1080;
  const cvs = document.createElement("canvas");
  cvs.width = S;
  cvs.height = S;
  const ctx = cvs.getContext("2d");

  // Deep felt-green studio backdrop
  const bg = ctx.createRadialGradient(S * 0.5, S * 0.44, 60, S * 0.5, S * 0.5, S * 0.72);
  bg.addColorStop(0, "#195647");
  bg.addColorStop(0.65, "#0F3B30");
  bg.addColorStop(1, "#081F1A");
  ctx.fillStyle = bg;
  ctx.fillRect(0, 0, S, S);

  // Subtle brass outer border frame
  ctx.strokeStyle = "rgba(201, 155, 59, 0.38)";
  ctx.lineWidth = 3;
  ctx.strokeRect(36, 36, S - 72, S - 72);

  // Header typography
  ctx.fillStyle = "#F4F2EC";
  ctx.font = "700 44px 'ChipHarmony', 'Microsoft YaHei', sans-serif";
  ctx.textAlign = "center";
  ctx.textBaseline = "top";
  ctx.fillText(title || "自定义多色筹码", S * 0.5, 86);

  ctx.fillStyle = "rgba(226, 193, 116, 0.9)";
  ctx.font = "600 22px 'ChipHarmony', 'Microsoft YaHei', sans-serif";
  ctx.fillText(subtitle || "40 × 3.0 mm · 筹码工坊", S * 0.5, 148);

  // Draw Front & Back crisp chips onto offscreen canvases and place with drop shadow
  const chipSize = 420;
  const drawSide = (faceKey, cx, cy, caption) => {
    const off = document.createElement("canvas");
    off.width = chipSize;
    off.height = chipSize;
    drawFaceFn(off, faceKey, chipSize);

    ctx.save();
    ctx.shadowColor = "rgba(0,0,0,0.48)";
    ctx.shadowBlur = 42;
    ctx.shadowOffsetY = 22;
    ctx.drawImage(off, cx - chipSize * 0.5, cy - chipSize * 0.5);
    ctx.restore();

    ctx.fillStyle = "rgba(244, 242, 236, 0.72)";
    ctx.font = "600 20px 'ChipHarmony', 'Microsoft YaHei', sans-serif";
    ctx.textAlign = "center";
    ctx.fillText(caption, cx, cy + chipSize * 0.5 + 26);
  };

  drawSide("front", S * 0.31, S * 0.51, "正面");
  drawSide("back", S * 0.69, S * 0.51, "背面");

  // Bottom color swatch bar
  const uniqueCols = colors.slice(0, 6);
  if (uniqueCols.length) {
    const gap = 42;
    const startX = S * 0.5 - ((uniqueCols.length - 1) * gap) * 0.5;
    uniqueCols.forEach((hex, idx) => {
      const x = startX + idx * gap;
      ctx.beginPath();
      ctx.arc(x, S - 108, 12, 0, Math.PI * 2);
      ctx.fillStyle = hex;
      ctx.fill();
      ctx.lineWidth = 2;
      ctx.strokeStyle = "rgba(255,255,255,0.45)";
      ctx.stroke();
    });
  }

  return cvs.toDataURL("image/png");
}
