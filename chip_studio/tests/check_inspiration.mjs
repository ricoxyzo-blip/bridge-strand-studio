import assert from "node:assert/strict";
import { BASE_MOTIFS, buildBaseMotifPaths, buildKeepoutLayer, compilePatternItem, compileFieldPartition } from "../web/pattern_engine.js";
import { generateInspirationBatch } from "../web/inspiration_engine.js";

const spec = { outline: "plaque", diameter_mm: 40, nozzle_mm: .4, slot_map: {base: 0}, palette: ["#B83333", "#E2C174"] };
const text = { type: "text", layersRaw: [{slot:1, paths:[{outer:[[-9,-9],[9,-9],[9,-5],[-9,-5]]}]}] };
const keep = buildKeepoutLayer({ mode:"circle", radiusMm:9.2 }, spec, [text], 0);
assert.ok(keep.paths.some(p => p.outer.some(([x, y]) => x > 9 && y < -9)));
assert.equal(keep.paths.length, 1);
assert.equal(buildKeepoutLayer({mode:"none"}, spec, [text], 0), null);
const fields = compileFieldPartition({ kind:"quad", slot:1 }, spec, 0, 1);
const motifs = new Set();
for (const m of BASE_MOTIFS) {
  const paths = buildBaseMotifPaths(m.id, m.defaults);
  assert.ok(paths.length && paths.every(p => p.outer.length >= 3 && p.outer.flat().every(Number.isFinite)));
  motifs.add(JSON.stringify(paths));
  const mode = m.id === "arch" ? "single" : "perimeter";
  const {layers} = compilePatternItem({motifId:m.id, mode, count:12, slot:1}, spec, keep, fields);
  assert.ok(layers.length, m.id);
}
assert.ok(motifs.size >= 9);
for (const [intent, content, protectedItem, expected] of [
  ["fresh",true,false,false], ["around",true,false,true], ["around",false,false,false], ["fresh",true,true,true],
]) {
  const currentFace = {items:[protectedItem ? {type:"qr"} : text]};
  const {candidates} = generateInspirationBatch({currentSpec:spec, currentFace, intent, locks:{content}, rng:()=>.38});
  assert.ok(candidates.length > 0);
  assert.ok(candidates.every(c => c.lockContent === expected));
}
console.log("PASS: protected text, nine distinct motifs, inspiration locks");
