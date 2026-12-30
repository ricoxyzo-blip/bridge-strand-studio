/**
 * Lightweight, dependency-free QR Code generator (Byte mode, Versions 1-8, ECC L/M/Q).
 * Produces exact module grid + vector rectangles for crisp, scannable 3D-printed chips.
 * Works fully offline (no external API or CDN required).
 */

const GF_EXP = new Uint8Array(512);
const GF_LOG = new Uint8Array(256);
(() => {
  let x = 1;
  for (let i = 0; i < 255; i++) {
    GF_EXP[i] = x;
    GF_LOG[x] = i;
    x <<= 1;
    if (x & 0x100) x ^= 0x11d;
  }
  for (let i = 255; i < 512; i++) GF_EXP[i] = GF_EXP[i - 255];
})();

function gfMul(a, b) {
  return a === 0 || b === 0 ? 0 : GF_EXP[GF_LOG[a] + GF_LOG[b]];
}

function rsPoly(degree) {
  let p = [1];
  for (let i = 0; i < degree; i++) {
    const next = new Array(p.length + 1).fill(0);
    const root = GF_EXP[i];
    for (let j = 0; j < p.length; j++) {
      next[j] ^= p[j];
      next[j + 1] ^= gfMul(p[j], root);
    }
    p = next;
  }
  return p;
}

function rsEncode(data, ecCount) {
  const gen = rsPoly(ecCount);
  const res = new Uint8Array(ecCount);
  for (let i = 0; i < data.length; i++) {
    const factor = data[i] ^ res[0];
    res.copyWithin(0, 1);
    res[ecCount - 1] = 0;
    for (let j = 0; j < ecCount; j++) {
      res[j] ^= gfMul(gen[j + 1], factor);
    }
  }
  return res;
}

// Version specs: [totalDataCodewords, ecPerBlock, numBlocksGroup1, dataPerBlock1, numBlocksGroup2, dataPerBlock2]
// For ECC levels L (1), M (0), Q (3)
const QR_SPECS = {
  M: [
    null,
    [16, 10, 1, 16, 0, 0],     // V1 (21x21)
    [28, 16, 1, 28, 0, 0],     // V2 (25x25)
    [44, 26, 1, 44, 0, 0],     // V3 (29x29)
    [64, 18, 2, 32, 0, 0],     // V4 (33x33)
    [86, 24, 2, 43, 0, 0],     // V5 (37x37)
    [108, 16, 4, 27, 0, 0],    // V6 (41x41)
    [124, 18, 4, 31, 0, 0],    // V7 (45x45)
    [154, 22, 2, 38, 2, 39],   // V8 (49x49)
  ],
  L: [
    null,
    [19, 7, 1, 19, 0, 0],
    [34, 10, 1, 34, 0, 0],
    [55, 15, 1, 55, 0, 0],
    [80, 20, 1, 80, 0, 0],
    [108, 26, 1, 108, 0, 0],
    [136, 18, 2, 68, 0, 0],
    [156, 20, 2, 78, 0, 0],
    [194, 24, 2, 97, 0, 0],
  ],
  Q: [
    null,
    [13, 13, 1, 13, 0, 0],
    [22, 22, 1, 22, 0, 0],
    [34, 18, 2, 17, 0, 0],
    [48, 26, 2, 24, 0, 0],
    [62, 18, 2, 15, 2, 16],
    [76, 24, 4, 19, 0, 0],
    [88, 18, 2, 14, 4, 15],
    [110, 22, 4, 18, 2, 19],
  ],
};

const ECC_BITS = { L: 1, M: 0, Q: 3, H: 2 };

const ALIGN_POS = [
  [],
  [],
  [6, 18],
  [6, 22],
  [6, 26],
  [6, 30],
  [6, 34],
  [6, 22, 38],
  [6, 24, 42],
];

function bchFormat(ecLevel, mask) {
  const data = (ECC_BITS[ecLevel] << 3) | mask;
  let d = data << 10;
  const g = 0x537;
  for (let i = 14; i >= 10; i--) {
    if (d & (1 << i)) d ^= g << (i - 10);
  }
  return ((data << 10) | d) ^ 0x5412;
}

function bchVersion(ver) {
  let d = ver << 12;
  const g = 0x1f25;
  for (let i = 17; i >= 12; i--) {
    if (d & (1 << i)) d ^= g << (i - 12);
  }
  return (ver << 12) | d;
}

function makeBitWriter() {
  const bytes = [];
  let bitBuf = 0;
  let bitLen = 0;
  return {
    push(val, len) {
      for (let i = len - 1; i >= 0; i--) {
        bitBuf = (bitBuf << 1) | ((val >>> i) & 1);
        bitLen++;
        if (bitLen === 8) {
          bytes.push(bitBuf);
          bitBuf = 0;
          bitLen = 0;
        }
      }
    },
    finish(targetLen) {
      const rem = targetLen * 8 - (bytes.length * 8 + bitLen);
      const term = Math.min(4, Math.max(0, rem));
      if (term > 0) this.push(0, term);
      if (bitLen > 0) this.push(0, 8 - bitLen);
      let pad = 0xec;
      while (bytes.length < targetLen) {
        bytes.push(pad);
        pad = pad === 0xec ? 0x11 : 0xec;
      }
      return Uint8Array.from(bytes.slice(0, targetLen));
    },
  };
}

function pickVersion(byteLen, ecc) {
  const table = QR_SPECS[ecc] || QR_SPECS.M;
  for (let v = 1; v < table.length; v++) {
    const cap = table[v][0];
    // Byte mode header: 4 bits mode + 8 bits len (versions 1-9)
    const totalBitsNeeded = 12 + byteLen * 8;
    if (totalBitsNeeded <= cap * 8) return v;
  }
  return -1;
}

function maskFn(id, r, c) {
  switch (id) {
    case 0: return (r + c) % 2 === 0;
    case 1: return r % 2 === 0;
    case 2: return c % 3 === 0;
    case 3: return (r + c) % 3 === 0;
    case 4: return (Math.floor(r / 2) + Math.floor(c / 3)) % 2 === 0;
    case 5: return ((r * c) % 2) + ((r * c) % 3) === 0;
    case 6: return (((r * c) % 2) + ((r * c) % 3)) % 2 === 0;
    default: return (((r + c) % 2) + ((r * c) % 3)) % 2 === 0;
  }
}

function penaltyScore(grid, size) {
  let score = 0;
  for (let r = 0; r < size; r++) {
    let run = 1;
    for (let c = 1; c < size; c++) {
      if (grid[r][c] === grid[r][c - 1]) run++;
      else {
        if (run >= 5) score += 3 + (run - 5);
        run = 1;
      }
    }
    if (run >= 5) score += 3 + (run - 5);
  }
  for (let c = 0; c < size; c++) {
    let run = 1;
    for (let r = 1; r < size; r++) {
      if (grid[r][c] === grid[r - 1][c]) run++;
      else {
        if (run >= 5) score += 3 + (run - 5);
        run = 1;
      }
    }
    if (run >= 5) score += 3 + (run - 5);
  }
  for (let r = 0; r < size - 1; r++) {
    for (let c = 0; c < size - 1; c++) {
      const v = grid[r][c];
      if (grid[r][c + 1] === v && grid[r + 1][c] === v && grid[r + 1][c + 1] === v) score += 3;
    }
  }
  return score;
}

export function encodeQR(text, ecc = "M") {
  const safeText = String(text || "").trim();
  if (!safeText) throw new Error("请输入二维码内容");
  const utf8 = new TextEncoder().encode(safeText);
  const chosenEcc = QR_SPECS[ecc] ? ecc : "M";
  const ver = pickVersion(utf8.length, chosenEcc);
  if (ver < 0) throw new Error("内容太长（筹码面积有限），请精简文字或使用短链接");

  const [dataTotal, ecPerBlk, b1, d1, b2, d2] = QR_SPECS[chosenEcc][ver];
  const bw = makeBitWriter();
  bw.push(0b0100, 4); // byte mode
  bw.push(utf8.length, 8);
  for (let i = 0; i < utf8.length; i++) bw.push(utf8[i], 8);
  const data = bw.finish(dataTotal);

  const dataBlocks = [];
  const ecBlocks = [];
  let off = 0;
  for (let i = 0; i < b1; i++) {
    const blk = data.slice(off, off + d1);
    off += d1;
    dataBlocks.push(blk);
    ecBlocks.push(rsEncode(blk, ecPerBlk));
  }
  for (let i = 0; i < b2; i++) {
    const blk = data.slice(off, off + d2);
    off += d2;
    dataBlocks.push(blk);
    ecBlocks.push(rsEncode(blk, ecPerBlk));
  }

  const stream = [];
  const maxD = Math.max(d1, d2);
  for (let i = 0; i < maxD; i++) {
    for (const blk of dataBlocks) if (i < blk.length) stream.push(blk[i]);
  }
  for (let i = 0; i < ecPerBlk; i++) {
    for (const blk of ecBlocks) stream.push(blk[i]);
  }

  const size = ver * 4 + 17;
  const base = Array.from({ length: size }, () => new Int8Array(size).fill(-1));
  const reserved = Array.from({ length: size }, () => new Uint8Array(size));

  const setFixed = (r, c, val) => {
    if (r >= 0 && r < size && c >= 0 && c < size) {
      base[r][c] = val ? 1 : 0;
      reserved[r][c] = 1;
    }
  };

  const drawFinder = (r0, c0) => {
    for (let dr = -1; dr <= 7; dr++) {
      for (let dc = -1; dc <= 7; dc++) {
        const r = r0 + dr;
        const c = c0 + dc;
        if (r < 0 || r >= size || c < 0 || c >= size) continue;
        const inBox = dr >= 0 && dr <= 6 && dc >= 0 && dc <= 6;
        const dark = inBox && (dr === 0 || dr === 6 || dc === 0 || dc === 6 || (dr >= 2 && dr <= 4 && dc >= 2 && dc <= 4));
        setFixed(r, c, dark);
      }
    }
  };

  drawFinder(0, 0);
  drawFinder(0, size - 7);
  drawFinder(size - 7, 0);

  // Alignment patterns
  const pos = ALIGN_POS[ver] || [];
  for (let i = 0; i < pos.length; i++) {
    for (let j = 0; j < pos.length; j++) {
      if ((i === 0 && j === 0) || (i === 0 && j === pos.length - 1) || (i === pos.length - 1 && j === 0)) continue;
      const cr = pos[i];
      const cc = pos[j];
      for (let dr = -2; dr <= 2; dr++) {
        for (let dc = -2; dc <= 2; dc++) {
          const dark = Math.abs(dr) === 2 || Math.abs(dc) === 2 || (dr === 0 && dc === 0);
          setFixed(cr + dr, cc + dc, dark);
        }
      }
    }
  }

  // Timing patterns
  for (let i = 8; i < size - 8; i++) {
    setFixed(6, i, i % 2 === 0);
    setFixed(i, 6, i % 2 === 0);
  }
  // Dark module
  setFixed(size - 8, 8, true);

  // Reserve format info cells
  for (let i = 0; i < 9; i++) {
    reserved[8][i] = 1;
    reserved[i][8] = 1;
  }
  for (let i = 0; i < 8; i++) {
    reserved[8][size - 1 - i] = 1;
    reserved[size - 1 - i][8] = 1;
  }

  // Reserve version info for >= 7
  if (ver >= 7) {
    const vb = bchVersion(ver);
    for (let i = 0; i < 18; i++) {
      const bit = (vb >>> i) & 1;
      const r = Math.floor(i / 3);
      const c = size - 11 + (i % 3);
      setFixed(r, c, bit);
      setFixed(c, r, bit);
    }
  }

  // Place data bits zig-zag
  let bitIdx = 0;
  let up = true;
  for (let col = size - 1; col > 0; col -= 2) {
    if (col === 6) col--;
    for (let step = 0; step < size; step++) {
      const r = up ? size - 1 - step : step;
      for (let dc = 0; dc < 2; dc++) {
        const c = col - dc;
        if (reserved[r][c]) continue;
        let bit = 0;
        if (bitIdx < stream.length * 8) {
          bit = (stream[bitIdx >>> 3] >>> (7 - (bitIdx & 7))) & 1;
          bitIdx++;
        }
        base[r][c] = bit;
      }
    }
    up = !up;
  }

  // Try masks 0..7 and pick lowest penalty
  let bestMask = 0;
  let bestScore = Infinity;
  let bestGrid = null;
  for (let m = 0; m < 8; m++) {
    const g = base.map((row) => new Int8Array(row));
    for (let r = 0; r < size; r++) {
      for (let c = 0; c < size; c++) {
        if (!reserved[r][c] && maskFn(m, r, c)) g[r][c] ^= 1;
      }
    }
    const fmt = bchFormat(chosenEcc, m);
    for (let i = 0; i < 15; i++) {
      const bit = (fmt >>> i) & 1;
      // Vertical top-left / bottom-left
      if (i < 6) g[i][8] = bit;
      else if (i < 8) g[i + 1][8] = bit;
      else g[size - 15 + i][8] = bit;
      // Horizontal top-right / top-left
      if (i < 8) g[8][size - 1 - i] = bit;
      else if (i < 9) g[8][7] = bit;
      else g[8][14 - i] = bit;
    }
    g[size - 8][8] = 1;
    const sc = penaltyScore(g, size);
    if (sc < bestScore) {
      bestScore = sc;
      bestMask = m;
      bestGrid = g;
    }
  }

  return { size, version: ver, ecc: chosenEcc, mask: bestMask, grid: bestGrid };
}

function makeCirclePoly(cx, cy, r, segs = 12) {
  const pts = [];
  for (let i = 0; i < segs; i++) {
    const a = (i * Math.PI * 2) / segs;
    pts.push([+(cx + Math.cos(a) * r).toFixed(3), +(cy + Math.sin(a) * r).toFixed(3)]);
  }
  return { outer: pts, holes: [] };
}

function makeRoundedRectPoly(x0, y0, x1, y1, r) {
  const rr = Math.max(0.01, Math.min(r, (x1 - x0) * 0.45, (y1 - y0) * 0.45));
  const pts = [];
  const corners = [
    [x1 - rr, y1 - rr, 0],
    [x0 + rr, y1 - rr, Math.PI * 0.5],
    [x0 + rr, y0 + rr, Math.PI],
    [x1 - rr, y0 + rr, Math.PI * 1.5],
  ];
  for (const [cx, cy, a0] of corners) {
    for (let s = 0; s <= 3; s++) {
      const a = a0 + (s * Math.PI * 0.5) / 3;
      pts.push([+(cx + Math.cos(a) * rr).toFixed(3), +(cy + Math.sin(a) * rr).toFixed(3)]);
    }
  }
  return { outer: pts, holes: [] };
}

function makeDiamondPoly(cx, cy, rx, ry) {
  return {
    outer: [
      [+cx.toFixed(3), +(cy + ry).toFixed(3)],
      [+(cx + rx).toFixed(3), +cy.toFixed(3)],
      [+cx.toFixed(3), +(cy - ry).toFixed(3)],
      [+(cx - rx).toFixed(3), +cy.toFixed(3)],
    ],
    holes: [],
  };
}

function isFinderCell(r, c, size) {
  return (r < 7 && c < 7) || (r < 7 && c >= size - 7) || (r >= size - 7 && c < 7);
}

/**
 * Convert encoded QR matrix to millimeter-coordinate vector shapes with 4 fun styles:
 *   - "square"  : classic crisp merged spans (fastest scan)
 *   - "dots"    : playful bubble dots + sleek rounded finder eyes!
 *   - "rounded" : Apple/designer squircle blocks + rounded finder eyes!
 *   - "diamond" : luxury casino diamond pips + rounded finder eyes!
 */
export function qrToVectorPaths(text, boxSizeMm = 17.5, ecc = "M", quietModules = 2, style = "square") {
  // Support both positional args and an options object for safety
  if (boxSizeMm && typeof boxSizeMm === "object") {
    const opts = boxSizeMm;
    boxSizeMm = Number(opts.boxSizeMm ?? opts.targetSizeMm ?? 19.6);
    ecc = opts.ecc || "M";
    quietModules = opts.quietModules ?? 1;
    style = opts.style || "square";
  }
  const cleanText = String(text || "").trim();
  if (!cleanText) throw new Error("请输入二维码内容或网址");
  const qr = encodeQR(cleanText, ecc);
  const totalMods = qr.size + quietModules * 2;
  const modMm = boxSizeMm / totalMods;
  const half = boxSizeMm * 0.5;
  const paths = [];
  const pad = Math.min(0.028, modMm * 0.045);

  if (style === "square") {
    for (let r = 0; r < qr.size; r++) {
      let c = 0;
      while (c < qr.size) {
        if (!qr.grid[r][c]) { c++; continue; }
        const start = c;
        while (c < qr.size && qr.grid[r][c]) c++;
        const x0 = -half + (start + quietModules) * modMm - pad;
        const x1 = -half + (c + quietModules) * modMm + pad;
        const yTop = half - (r + quietModules) * modMm + pad;
        const yBot = half - (r + 1 + quietModules) * modMm - pad;
        paths.push({
          outer: [
            [+x0.toFixed(3), +yBot.toFixed(3)],
            [+x1.toFixed(3), +yBot.toFixed(3)],
            [+x1.toFixed(3), +yTop.toFixed(3)],
            [+x0.toFixed(3), +yTop.toFixed(3)],
          ],
          holes: [],
        });
      }
    }
  } else {
    // Sleek custom rounded-frame finder eyes (guaranteed crisp phone lock-on!)
    const finderOrigins = [
      [0, 0],
      [0, qr.size - 7],
      [qr.size - 7, 0],
    ];
    for (const [fr, fc] of finderOrigins) {
      const fx0 = -half + (fc + quietModules) * modMm;
      const fx1 = fx0 + 7 * modMm;
      const fy1 = half - (fr + quietModules) * modMm;
      const fy0 = fy1 - 7 * modMm;
      const outerR = style === "dots" ? modMm * 1.9 : modMm * 1.3;
      const outerShape = makeRoundedRectPoly(fx0, fy0, fx1, fy1, outerR);
      const holeShape = makeRoundedRectPoly(fx0 + modMm, fy0 + modMm, fx1 - modMm, fy1 - modMm, Math.max(0.15, outerR * 0.55));
      // Reverse hole winding for clean Shapely interior hole
      outerShape.holes = [holeShape.outer.slice().reverse()];
      paths.push(outerShape);

      // Center pupil dot / rounded square / diamond!
      const px0 = fx0 + 2 * modMm;
      const px1 = fx0 + 5 * modMm;
      const py0 = fy0 + 2 * modMm;
      const py1 = fy0 + 5 * modMm;
      const pcx = 0.5 * (px0 + px1);
      const pcy = 0.5 * (py0 + py1);
      if (style === "dots") {
        paths.push(makeCirclePoly(pcx, pcy, modMm * 1.5, 28));
      } else if (style === "diamond") {
        paths.push(makeDiamondPoly(pcx, pcy, modMm * 1.55, modMm * 1.55));
      } else {
        paths.push(makeRoundedRectPoly(px0, py0, px1, py1, modMm * 0.72));
      }
    }

    // Styled data modules (skipping the 3 finder areas already drawn!)
    for (let r = 0; r < qr.size; r++) {
      for (let c = 0; c < qr.size; c++) {
        if (isFinderCell(r, c, qr.size) || !qr.grid[r][c]) continue;
        const x0 = -half + (c + quietModules) * modMm;
        const yTop = half - (r + quietModules) * modMm;
        const cx = x0 + 0.5 * modMm;
        const cy = yTop - 0.5 * modMm;
        if (style === "dots") {
          // Generous 0.49x module radius -> crisp printable polka dots that stay scannable!
          paths.push(makeCirclePoly(cx, cy, modMm * 0.49, 20));
        } else if (style === "diamond") {
          paths.push(makeDiamondPoly(cx, cy, modMm * 0.56, modMm * 0.56));
        } else {
          // "rounded" squircle with gentle overlap so neighbors fuse firmly
          paths.push(makeRoundedRectPoly(x0 - pad * 0.4, yTop - modMm - pad * 0.4, x0 + modMm + pad * 0.4, yTop + pad * 0.4, modMm * 0.30));
        }
      }
    }
  }

  return {
    paths,
    grid: qr.grid,
    quietModules,
    qrSize: qr.size,
    version: qr.version,
    ecc: qr.ecc,
    moduleMm: +modMm.toFixed(3),
    boxSizeMm,
    style,
  };
}
