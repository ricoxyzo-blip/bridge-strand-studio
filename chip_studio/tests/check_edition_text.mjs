import assert from "node:assert/strict";
import { editions, splitCasinoFrame } from "../web/editions.js";

let id = 0;
const uid = () => String(++id);
const classic = editions.filter(t => t.artFrame);
assert.deepEqual(classic.map(t => t.denomValue), ["1", "5", "25", "100", "500", "1000"]);
for (const t of classic) {
  const frame = { meta: { editionFrame: true }, layersRaw: structuredClone(t.artFrame),
    transform: { scale: 0.96, x: 1, y: 0, rotateDeg: 12 }, visible: true };
  frame.layersRaw[0].slot = 3;
  const parts = splitCasinoFrame(frame, uid);
  const [border, top, bottom] = parts;
  assert.deepEqual(border.layersRaw, [frame.layersRaw[1]]);
  assert.deepEqual([top.meta.text, bottom.meta.text], ["ROYAL", "CLUB"]);
  assert.deepEqual([top.meta.mode, bottom.meta.mode], ["top_arc", "bot_arc"]);
  assert.deepEqual([...top.layersRaw[0].paths, ...bottom.layersRaw[0].paths], frame.layersRaw[0].paths);
  assert.notEqual(top.id, bottom.id);
  for (const arc of [top, bottom]) {
    assert.equal(arc.type, "text");
    assert.equal(arc.layersRaw[0].slot, 3);
    assert.deepEqual(arc.transform, frame.transform);
    assert.notEqual(arc.transform, frame.transform);
  }
  const restored = JSON.parse(JSON.stringify(parts));
  assert.deepEqual(restored.flatMap(it => splitCasinoFrame(it, uid)), parts);
  frame.layersRaw[0].paths.pop();
  assert.deepEqual(splitCasinoFrame(frame, uid), [frame]);
}
console.log("PASS: 6 denominations, unchanged paths, independent arcs, legacy and custom frames");
