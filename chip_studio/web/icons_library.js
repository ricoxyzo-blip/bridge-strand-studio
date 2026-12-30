import { cubic, makeIcon, polyCircle, polyRoundRect } from "./icons_extra.js?v=24";

// Each side starts on the vertical axis. Mirror it exactly at the lower tip.
function mirror(side, bottom) {
  return [...side, [0, bottom], ...side.slice(1).reverse().map(([x, y]) => [-x, y])];
}

function badge(id, name, color, outer, holes = []) {
  return makeIcon(id, name, color, [{ outer, holes }]);
}

function twoTone(id, name, color, body, accent, base) {
  const main = badge(id, name, color, body);
  const trim = badge(id, name, accent, base);
  main.layers.push(...trim.layers);
  main.svg = main.svg.replace("</svg>", trim.svg.slice(trim.svg.indexOf("<path")));
  return main;
}

const loop = [
  ...cubic([2.08, 0], [3.8, 2.5], [5.1, 4.04], [6.6, 4.04]),
  ...cubic([6.6, 4.04], [9.7, 4.04], [9.7, -4.04], [6.6, -4.04], 64),
  ...cubic([6.6, -4.04], [5.1, -4.04], [3.8, -2.5], [2.08, 0]),
];
const compass = [];
for (let i = 0; i < 4; i++) {
  const a = i * Math.PI / 2;
  const quadrant = [
    ...cubic([11.05, -0.72], [11.65, -0.45], [11.65, 0.45], [11.05, 0.72], 16),
    [11.05, 0.72], [5.61, 2.99],
    ...cubic([6.44, 5.7], [6.6, 6.22], [6.22, 6.6], [5.7, 6.44], 16),
    [5.7, 6.44], [2.99, 5.61],
  ];
  for (const [x, y] of quadrant) compass.push([x * Math.cos(a) - y * Math.sin(a), x * Math.sin(a) + y * Math.cos(a)]);
}

export const BUILTIN_ICONS = [
  badge("compass", "星芒罗盘", "#C99B3B", compass, [polyCircle(0, 0, 2.55)]),
  badge("infinity", "无限 ∞", "#285CE0", mirror([
    ...cubic([0, 3.01], [2.1, 5.85], [4, 7.48], [6.6, 7.48]),
    ...cubic([6.6, 7.48], [14.25, 7.48], [14.25, -7.48], [6.6, -7.48], 96),
    ...cubic([6.6, -7.48], [4, -7.48], [2.1, -5.85], [0, -3.01]),
  ], -3.01), [loop, loop.map(([x, y]) => [-x, y])]),
  badge("spade", "黑桃 ♠", "#20242A", mirror([
    ...cubic([0, 10.8], [0.85, 7], [9.3, 3.8], [9.3, -1.5], 64),
    ...cubic([9.3, -1.5], [9.3, -5.3], [5.3, -7.05], [2.45, -5.45], 48),
    ...cubic([2.45, -5.45], [2.25, -6.2], [3, -8.2], [3.65, -9.8], 20), [3.65, -9.8],
  ], -9.8)),
  badge("heart", "红心 ♥", "#B62E2E", mirror([
    ...cubic([0, 4.28], [2.25, 11.3], [9.9, 8.7], [9.9, 3.45], 64),
    ...cubic([9.9, 3.45], [9.9, -1.2], [1.65, -5.4], [0, -9.36], 64),
  ], -9.36)),
  badge("club", "梅花 ♣", "#20242A", mirror([
    ...cubic([0, 9.25], [3.55, 9.25], [5.6, 5.62], [4.05, 2.61], 56),
    ...cubic([4.05, 2.61], [6.6, 3.05], [8.95, 1.05], [8.95, -1.6], 40),
    ...cubic([8.95, -1.6], [8.95, -5.3], [4.9, -7.1], [2.18, -5.23], 48),
    ...cubic([2.18, -5.23], [2.15, -6.2], [3, -8.25], [3.7, -10], 20), [3.7, -10],
  ], -10)),
  badge("diamond", "方块 ♦", "#B62E2E", [[0, 12], [9.4, 0], [0, -12], [-9.4, 0]]),
  twoTone("crown", "皇冠", "#C99C45", mirror([
    ...cubic([0, 9.45], [1.64, 9.45], [2.28, 7.55], [1.06, 6.54]),
    [1.06, 6.54], [4.7, 1.4], [9.1, 4.4],
    ...cubic([9.1, 4.4], [8.34, 6.53], [11.85, 7.8], [11.85, 5.25]),
    ...cubic([11.85, 5.25], [11.85, 4.55], [11.4, 4], [10.79, 3.8], 16),
    [10.79, 3.8], [9.3, -4.3],
  ], -4.3), "#20242A", polyRoundRect(0, -6.95, 19.5, 3.8, 0.55)),
  twoTone("lotus", "莲徽", "#7E64C4", mirror([
    ...cubic([0, 9.6], [1.5, 9.6], [3.2, 4.3], [2.71, 1.06]),
    ...cubic([2.71, 1.06], [5.9, 5.9], [9.7, 7.2], [8.55, 3.6]),
    ...cubic([8.55, 3.6], [7.3, -1.2], [3.6, -3.6], [0, -3.6]),
  ], -3.6), "#285CE0", [[0, -4.45], [8.75, -6.6], [0, -9.15], [-8.75, -6.6]]),
];
