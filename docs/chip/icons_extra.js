/**
 * Extra precision printable vector icons for Chip Studio (mm coordinates, >= 0.8mm strokes).
 * Combined with BUILTIN_ICONS -> 24 crisp geometric icons tuned for 40mm chips!
 */
function polyCircle(cx, cy, r, seg = 96) {
  const pts = [];
  for (let i = 0; i < seg; i++) {
    const a = (i / seg) * Math.PI * 2;
    pts.push([+(cx + Math.cos(a) * r).toFixed(3), +(cy + Math.sin(a) * r).toFixed(3)]);
  }
  return pts;
}

function polyRoundRect(cx, cy, w, h, r, seg = 12) {
  const hw = w * 0.5, hh = h * 0.5, rr = Math.min(r, hw, hh);
  const corners = [
    [cx + hw - rr, cy + hh - rr, 0],
    [cx - hw + rr, cy + hh - rr, Math.PI * 0.5],
    [cx - hw + rr, cy - hh + rr, Math.PI],
    [cx + hw - rr, cy - hh + rr, Math.PI * 1.5],
  ];
  const pts = [];
  for (const [qx, qy, a0] of corners) {
    for (let i = 0; i <= seg; i++) {
      const a = a0 + (i / seg) * (Math.PI * 0.5);
      pts.push([+(qx + Math.cos(a) * rr).toFixed(3), +(qy + Math.sin(a) * rr).toFixed(3)]);
    }
  }
  return pts;
}

function polyStar(rOut, rIn, n = 5, rotDeg = 90) {
  const pts = [];
  for (let i = 0; i < n * 2; i++) {
    const r = i % 2 === 0 ? rOut : rIn;
    const a = ((rotDeg + i * (180 / n)) * Math.PI) / 180;
    pts.push([+(Math.cos(a) * r).toFixed(2), +(Math.sin(a) * r).toFixed(2)]);
  }
  return pts;
}

function polyToSvgPath(poly) {
  if (!poly.length) return "";
  return `M ${poly[0][0]} ${-poly[0][1]} ` + poly.slice(1).map((p) => `L ${p[0]} ${-p[1]}`).join(" ") + " Z";
}

function makeIcon(id, name, color, pathsArr) {
  const d = pathsArr
    .map((p) => polyToSvgPath(p.outer) + " " + (p.holes || []).map(polyToSvgPath).join(" "))
    .join(" ");
  return {
    id,
    name,
    svg: `<svg xmlns="http://www.w3.org/2000/svg" viewBox="-14 -14 28 28"><path d="${d}" fill="${color}" fill-rule="evenodd"/></svg>`,
    layers: [{ color, label: name, paths: pathsArr }],
  };
}

export const EXTRA_ICONS = [
  makeIcon("star5", "五角星", "#C99B3B", [{ outer: polyStar(11.0, 4.7, 5, 90), holes: [] }]),
  makeIcon("star_ring", "徽章星", "#C99B3B", [
    { outer: polyCircle(0, 0, 11.2, 96), holes: [polyCircle(0, 0, 8.6, 96)] },
    { outer: polyStar(7.6, 3.3, 5, 90), holes: [] },
  ]),
  makeIcon("bolt", "闪电", "#E06A26", [{
    outer: [[2.5, 11.2], [-7.5, -1.0], [-0.5, -1.0], [-3.0, -11.2], [7.5, 1.4], [0.6, 1.4]],
    holes: [],
  }]),
  makeIcon("moon", "新月", "#C99B3B", [{
    outer: [
      [1.8, 10.6], [-2.5, 9.8], [-6.4, 7.6], [-9.1, 4.0], [-10.2, -0.5],
      [-9.3, -5.0], [-6.7, -8.5], [-2.6, -10.6], [2.0, -10.8], [6.2, -9.2],
      [9.4, -6.0], [5.8, -6.6], [2.2, -5.4], [-0.7, -2.8], [-1.9, 0.8],
      [-1.0, 4.8], [1.4, 7.9], [4.9, 9.8],
    ],
    holes: [],
  }]),
  makeIcon("dice6", "骰子", "#1F2227", [{
    outer: polyRoundRect(0, 0, 19.2, 19.2, 3.8, 12),
    holes: [
      polyCircle(-4.6, 4.6, 1.9, 36),
      polyCircle(4.6, 4.6, 1.9, 36),
      polyCircle(-4.6, 0.0, 1.9, 36),
      polyCircle(4.6, 0.0, 1.9, 36),
      polyCircle(-4.6, -4.6, 1.9, 36),
      polyCircle(4.6, -4.6, 1.9, 36),
    ],
  }]),
  makeIcon("paw", "萌爪", "#B83333", [
    { outer: polyCircle(0, -3.4, 5.2, 64), holes: [] },
    { outer: polyCircle(-6.2, 3.6, 2.7, 48), holes: [] },
    { outer: polyCircle(-2.2, 7.2, 2.8, 48), holes: [] },
    { outer: polyCircle(2.6, 7.2, 2.8, 48), holes: [] },
    { outer: polyCircle(6.5, 3.4, 2.7, 48), holes: [] },
  ]),
  makeIcon("shield", "盾徽", "#224B8A", [{
    outer: [[0, 11.2], [9.2, 7.6], [8.8, -1.6], [5.4, -7.2], [0, -11.4], [-5.4, -7.2], [-8.8, -1.6], [-9.2, 7.6]],
    holes: [polyStar(4.6, 2.1, 5, 90)],
  }]),
  makeIcon("trophy", "奖杯", "#C99B3B", [
    { outer: [[-7.2, 10.2], [7.2, 10.2], [6.6, 2.5], [3.8, -1.5], [1.9, -2.5], [1.9, -6.2], [5.6, -7.0], [6.2, -9.8], [-6.2, -9.8], [-5.6, -7.0], [-1.9, -6.2], [-1.9, -2.5], [-3.8, -1.5], [-6.6, 2.5]], holes: [] },
    { outer: [[-10.2, 8.6], [-6.9, 8.6], [-6.9, 3.6], [-9.4, 3.8], [-10.4, 6.2]], holes: [] },
    { outer: [[6.9, 8.6], [10.2, 8.6], [10.4, 6.2], [9.4, 3.8], [6.9, 3.6]], holes: [] },
  ]),
  makeIcon("smile", "笑脸", "#E06A26", [{
    outer: polyCircle(0, 0, 10.8, 96),
    holes: [
      polyCircle(-3.9, 3.0, 1.6, 36),
      polyCircle(3.9, 3.0, 1.6, 36),
      [[-5.8, -1.6], [-3.9, -4.6], [-1.6, -6.0], [1.6, -6.0], [3.9, -4.6], [5.8, -1.6], [3.8, -1.2], [2.4, -3.2], [0, -4.0], [-2.4, -3.2], [-3.8, -1.2]],
    ],
  }]),
  makeIcon("hex_bolt", "螺母六角", "#6D737C", [{
    outer: polyStar(10.8, 10.8, 3, 90),
    holes: [polyCircle(0, 0, 4.4, 64)],
  }]),
  makeIcon("flame", "火焰", "#B83333", [{
    outer: [
      [0.4, 11.4], [2.9, 7.6], [5.8, 5.2], [8.2, 1.6], [8.6, -2.8],
      [7.0, -7.0], [3.6, -9.8], [0, -10.8], [-3.6, -9.8], [-7.0, -7.0],
      [-8.6, -2.8], [-7.6, 2.0], [-4.8, 5.8], [-2.4, 8.2],
    ],
    holes: [[[0, -1.6], [2.8, -4.4], [2.6, -7.0], [0, -8.2], [-2.6, -7.0], [-2.8, -4.4]]],
  }]),
  makeIcon("music", "音符", "#6F58B8", [{
    outer: [
      [-3.4, -6.0], [-3.4, 9.2], [8.8, 11.4], [8.8, -3.6], [6.2, -3.6],
      [6.2, 8.2], [-0.8, 6.9], [-0.8, -6.0],
    ],
    holes: [],
  }, { outer: polyCircle(-4.8, -6.8, 3.6, 48), holes: [] }, { outer: polyCircle(5.0, -4.6, 3.6, 48), holes: [] }]),
  makeIcon("target", "靶心", "#B83333", [
    { outer: polyCircle(0, 0, 10.8, 96), holes: [polyCircle(0, 0, 8.1, 96)] },
    { outer: polyCircle(0, 0, 5.6, 72), holes: [polyCircle(0, 0, 3.2, 64)] },
  ]),
  makeIcon("check_badge", "认证徽", "#1A5A49", [{
    outer: polyCircle(0, 0, 10.8, 96),
    holes: [[[-5.2, -0.2], [-1.8, -3.8], [5.8, 4.0], [4.0, 5.8], [-1.8, -0.2], [-3.4, 1.6]]],
  }]),
  makeIcon("gem", "宝石", "#2D8FA0", [{
    outer: [[-6.2, 7.2], [6.2, 7.2], [10.8, 1.6], [0, -10.2], [-10.8, 1.6]],
    holes: [[[-3.8, 4.4], [3.8, 4.4], [6.2, 1.6], [0, -5.2], [-6.2, 1.6]]],
  }]),
  makeIcon("lucky_ring", "福圈", "#B83333", [
    { outer: polyCircle(0, 0, 10.8, 96), holes: [polyCircle(0, 0, 7.8, 96)] },
    { outer: polyRoundRect(0, 0, 9.2, 9.2, 1.8, 12), holes: [polyRoundRect(0, 0, 5.0, 5.0, 1.0, 10)] },
  ]),
];
