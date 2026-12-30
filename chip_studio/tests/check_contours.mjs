// Run with node chip_studio/tests/check_contours.mjs
import assert from "node:assert/strict";
import { vectorizeImageData } from "../web/vectorizer.js";

function trace(ink, whiteBackground = false, mode = "color") {
  const n = 640;
  const data = new Uint8ClampedArray(n * n * 4);
  for (let y = 0; y < n; y++) {
    for (let x = 0; x < n; x++) {
      const i = (y * n + x) * 4;
      if (ink(x - n / 2, y - n / 2)) data[i + 3] = 255;
      else if (whiteBackground) data.fill(255, i, i + 4);
    }
  }
  return vectorizeImageData({ width: n, height: n, data }, {
    mode, targetSizeMm: 24, smoothLevel: 2, includeBorder: true,
  });
}

const disk = (x, y) => Math.hypot(x, y) < 640 * 0.37;
const circle = trace(disk);
const points = circle.layers[0].paths[0].outer;
const reversals = points.filter(([x, y], i) => {
  const [ax, ay] = points[(i + points.length - 1) % points.length];
  const [bx, by] = points[(i + 1) % points.length];
  const cross = (x - ax) * (by - y) - (y - ay) * (bx - x);
  const dot = (x - ax) * (bx - x) + (y - ay) * (by - y);
  return Math.atan2(cross, dot) < -Math.PI / 180;
});
assert.equal(reversals.length, 0, "stair steps on circle");
const radii = circle.borderPaths[0].outer.map(([x, y]) => Math.hypot(x, y));
assert.ok(Math.max(...radii) - Math.min(...radii) < 0.05, "uneven outline");

const ring = trace((x, y) => disk(x, y) && Math.hypot(x, y) > 220, true);
assert.equal(ring.layers.length, 1, "white counter became a color");
assert.equal(ring.layers[0].paths[0].holes.length, 1, "lost inner contour");
const outline = trace(disk, false, "outline").layers[0].paths[0];
assert.equal(outline.holes.length, 1);
const radius = (r) => r.reduce((s, [x, y]) => s + Math.hypot(x, y), 0) / r.length;
const width = radius(outline.outer) - radius(outline.holes[0]);
assert.ok(width > 0.4 && width < 0.6, "unexpected line width " + width);

const diagonal = trace((x, y) => Math.abs(x) < 250 && Math.abs(y - x * 0.6) < 6);
assert.equal(diagonal.layers[0].paths.length, 1);
for (const [x, y] of diagonal.layers[0].paths[0].outer) {
  if (Math.abs(x) < 11.5) assert.ok(Math.abs(Math.abs(y + 0.6 * x) - 0.29) < 0.05);
}
console.log("Circle, border, counter, outline and diagonal passed");
