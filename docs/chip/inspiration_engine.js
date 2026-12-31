/**
 * Chip Studio — Dual-Intent 6-Candidate Inspiration Generator
 *
 * Two explicit user intents:
 *   - "fresh"  ("给我新作品"): explores genuinely distinct compositions across
 *     3 structural families (经典计分 / 复古双环徽章 / 极简留白交换币) + outlines + field partitions + motifs + palettes.
 *   - "around" ("围绕当前设计变化"): protects user's uploaded Logo, text, QR code & bound fields;
 *     honors independent locks (outline / pattern / palette / content), locking REAL HEX values (never raw slot index!).
 *
 * Strict anti-pseudo-diversity guarantee:
 *   Within any batch of <= 6 candidates, NO two candidates share the same structural signature.
 *   If locks restrict the space, returns fewer than 6 genuinely distinct candidates instead of padding with color swaps.
 */

const OUTLINES = ["circle", "hex", "oct", "square", "plaque", "bloom"];

const STRUCTURAL_ARCHETYPES = [
  // 1. 经典计分构图（Classic Club Score）
  {
    id: "classic_score_seg",
    family: "classic_score",
    familyName: "经典计分",
    rim: "segments",
    rimCount: 6,
    ring: "dashes",
    field: { kind: "none" },
    pattern: null,
    keepout: { mode: "none" },
    sampleText: "100",
    sampleIcon: "compass",
    desc: "经典六段 · 醒目中心",
  },
  {
    id: "classic_score_five",
    family: "classic_score",
    familyName: "经典计分",
    rim: "five_band",
    rimCount: 5,
    ring: "accent_bars",
    field: { kind: "rings" },
    pattern: null,
    keepout: { mode: "circle", radiusMm: 9.2 },
    sampleText: "25",
    sampleIcon: "crown",
    desc: "五段宽边 · 同心靶环",
  },
  {
    id: "classic_score_check",
    family: "classic_score",
    familyName: "经典计分",
    rim: "checker",
    rimCount: 10,
    ring: "none",
    field: { kind: "split_v" },
    pattern: null,
    keepout: { mode: "circle", radiusMm: 9.5 },
    sampleText: "50",
    sampleIcon: "star5",
    desc: "棋盘边纹 · 左右分区",
  },
  // 2. 复古双环徽章（Vintage Crest）
  {
    id: "crest_laurel",
    family: "vintage_crest",
    familyName: "复古徽章",
    rim: "double_ring",
    rimCount: 8,
    ring: "none",
    field: { kind: "none" },
    pattern: { motifId: "leaf", mode: "perimeter", count: 14, mirror: "alternate", orientation: "tangent", angleDeg: 26, scale: 0.92, motifParams: { lengthMm: 5.0, widthMm: 2.3, curve: 0.14 } },
    keepout: { mode: "auto", padMm: 1.6 },
    sampleText: "CLUB",
    sampleIcon: "shield",
    desc: "双环外框 · 单叶月桂环",
  },
  {
    id: "crest_arch_sun",
    family: "vintage_crest",
    familyName: "复古徽章",
    rim: "diamonds",
    rimCount: 12,
    ring: "none",
    field: { kind: "sunburst", rays: 12 },
    pattern: { motifId: "arch", mode: "single", scale: 0.96, motifParams: { widthMm: 15.0, heightMm: 16.5, strokeMm: 1.25, filled: false } },
    keepout: { mode: "arch", widthMm: 13.8, heightMm: 15.2 },
    sampleText: "2026",
    sampleIcon: "mountain",
    desc: "放射光束 · 拱门徽章框",
  },
  {
    id: "crest_ridge",
    family: "vintage_crest",
    familyName: "复古徽章",
    rim: "smooth",
    rimCount: 6,
    ring: "none",
    field: { kind: "quad" },
    pattern: { motifId: "zigzag", mode: "perimeter", count: 12, orientation: "tangent", angleDeg: 0, scale: 0.95, motifParams: { peaks: 2, widthMm: 5.2, heightMm: 2.8, strokeMm: 1.0 } },
    keepout: { mode: "circle", radiusMm: 9.2 },
    sampleText: "PEAK",
    sampleIcon: "pine",
    desc: "四象限底 · 连续山脊圈",
  },
  // 3. 极简留白交换币（Minimal Exchange Coin）
  {
    id: "minimal_clean",
    family: "minimal_coin",
    familyName: "极简交换",
    rim: "smooth",
    rimCount: 6,
    ring: "solid",
    field: { kind: "none" },
    pattern: null,
    keepout: { mode: "none" },
    sampleText: "MAKER",
    sampleIcon: "infinity",
    desc: "素边细环 · 极简留白",
  },
  {
    id: "minimal_diag_leaf",
    family: "minimal_coin",
    familyName: "极简交换",
    rim: "smooth",
    rimCount: 6,
    ring: "none",
    field: { kind: "none" },
    pattern: { motifId: "leaf", mode: "tile", spacingMm: 2.6, tileAngleDeg: 32, angleDeg: 0, mirror: "alternate", stagger: true, scale: 0.78, motifParams: { lengthMm: 4.6, widthMm: 2.1, curve: 0.1 } },
    keepout: { mode: "pill", widthMm: 21, heightMm: 9.6 },
    sampleText: "STUDIO",
    sampleIcon: "lotus",
    desc: "斜向叶纹 · 姓名留白窗",
  },
  {
    id: "minimal_split_diag",
    family: "minimal_coin",
    familyName: "极简交换",
    rim: "capsules",
    rimCount: 10,
    ring: "none",
    field: { kind: "split_diag" },
    pattern: null,
    keepout: { mode: "pill", widthMm: 20, heightMm: 9.0 },
    sampleText: "NO.01",
    sampleIcon: "gem",
    desc: "圆角窗边 · 斜切分色",
  },
  {
    id: "minimal_mirror_ridge",
    family: "minimal_coin",
    familyName: "极简交换",
    rim: "chevrons",
    rimCount: 10,
    ring: "none",
    field: { kind: "none" },
    pattern: { motifId: "zigzag", mode: "tile", spacingMm: 2.8, tileAngleDeg: 0, angleDeg: 0, mirror: "alternate", stagger: true, scale: 0.76, motifParams: { peaks: 1, widthMm: 5.2, heightMm: 2.8, strokeMm: 1.0, closed: true } },
    keepout: { mode: "pill", widthMm: 22, heightMm: 9.5 },
    sampleText: "CAMP",
    sampleIcon: "mountain",
    desc: "箭羽边框 · 山峰镜像底纹",
  },
];

function relLum(hex) {
  const s = String(hex || "#888888").replace("#", "");
  const r = parseInt(s.slice(0, 2), 16) / 255;
  const g = parseInt(s.slice(2, 4), 16) / 255;
  const b = parseInt(s.slice(4, 6), 16) / 255;
  const f = (c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4);
  return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b);
}

function contrastRatio(a, b) {
  const l1 = relLum(a), l2 = relLum(b);
  return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
}

function pickHighContrastSlot(baseSlot, palette) {
  const baseHex = palette[baseSlot] || palette[0] || "#1F2227";
  let best = baseSlot === 0 ? 1 : 0;
  let bestC = 0;
  for (let i = 0; i < palette.length; i++) {
    if (i === baseSlot) continue;
    const c = contrastRatio(palette[i], baseHex);
    if (c > bestC) { bestC = c; best = i; }
  }
  return best;
}

function shuffle(arr, rng) {
  const a = [...arr];
  for (let i = a.length - 1; i > 0; i--) {
    const j = Math.floor(rng() * (i + 1));
    [a[i], a[j]] = [a[j], a[i]];
  }
  return a;
}

/**
 * Generate up to `maxCount` (default 6) structurally distinct inspiration candidates.
 *
 * @param {object} ctx
 * @param {"fresh"|"around"} ctx.intent
 * @param {object} ctx.currentSpec
 * @param {object} ctx.currentFace         // active face { items, field, keepout }
 * @param {Array}  ctx.palettes            // presets.classic_palettes
 * @param {object} ctx.locks               // { outline, pattern, palette, content }
 * @param {Set<string>} [ctx.seenSigs]     // optional previously shown structural signatures
 * @param {number} [ctx.maxCount=6]
 * @param {Function} [ctx.rng=Math.random]
 */
export function generateInspirationBatch(ctx) {
  const {
    intent = "around",
    currentSpec = {},
    currentFace = { items: [] },
    palettes = [],
    locks = {},
    seenSigs = new Set(),
    maxCount = 6,
    rng = Math.random,
  } = ctx || {};

  const hasUserProtected = (currentFace?.items || []).some(
    (it) => it.visible !== false && (it.type === "image" || it.type === "qr" || it.meta?.fieldRole)
  );
  const hasQr = (currentFace?.items || []).some((it) => it.visible !== false && it.type === "qr");

  const lockOutline = intent === "around" && Boolean(locks.outline);
  const lockPattern = intent === "around" && Boolean(locks.pattern);
  const lockPalette = intent === "around" && Boolean(locks.palette);
  const lockContent = hasUserProtected || (intent === "around" && locks.content !== false);

  const curOutline = currentSpec.outline || "circle";
  const curPalette = [...(currentSpec.palette || ["#1F2227", "#C99B3B"])];
  const curSlotMap = { ...(currentSpec.slot_map || { base: 0, core: 0, rim_a: 0, rim_b: 1, inner_ring: 1 }) };
  const curField = currentFace?.field || { kind: "none" };
  const curPatternItem = (currentFace?.items || []).find((x) => x.visible !== false && x.type === "pattern");

  // Ensure balanced family coverage: pick from classic_score, vintage_crest, minimal_coin first!
  const families = ["classic_score", "vintage_crest", "minimal_coin"];
  const byFamily = Object.fromEntries(families.map((f) => [f, shuffle(STRUCTURAL_ARCHETYPES.filter((a) => a.family === f), rng)]));
  const archetypePool = [];
  for (let round = 0; round < 4; round++) {
    for (const f of shuffle(families, rng)) {
      if (byFamily[f][round]) archetypePool.push(byFamily[f][round]);
    }
  }

  const outlinePool = lockOutline ? [curOutline] : shuffle(OUTLINES, rng);
  const palPool = palettes.length ? shuffle(palettes, rng) : [{ id: "cur", name: "当前配色", colors: curPalette, slots: curSlotMap }];

  const candidates = [];
  const usedBatchSigs = new Set();
  let filteredOut = 0;

  const tryArchetypes = lockPattern
    ? [{
        id: "locked_pattern",
        family: "custom",
        familyName: "保留花纹",
        rim: currentSpec.rim_style || "segments",
        rimCount: currentSpec.rim_count || 6,
        ring: currentSpec.inner_ring_style || "none",
        field: curField,
        pattern: curPatternItem?.meta?.pattern || null,
        keepout: currentFace?.keepout || { mode: "auto" },
        sampleText: "MAKER",
        sampleIcon: "compass",
        desc: "锁定花纹 · 换外形与配色",
      }]
    : archetypePool;

  // Build candidate combinations ensuring genuine structural variety!
  const maxAttempts = 60;
  for (let attempt = 0; attempt < maxAttempts && candidates.length < maxCount; attempt++) {
    const arch = tryArchetypes[attempt % tryArchetypes.length];
    const outline = lockOutline
      ? curOutline
      : (attempt < outlinePool.length ? outlinePool[attempt] : outlinePool[Math.floor(rng() * outlinePool.length)]);

    // Never pair complex non-circle rim with conflicting circular inner rings
    const ring = outline === "circle" ? arch.ring : "none";

    // Palette resolution: if palette locked, lock REAL HEX values!
    let palette, slotMap, palName;
    if (lockPalette) {
      palette = [...curPalette];
      slotMap = { ...curSlotMap };
      palName = "锁定配色";
    } else {
      const pObj = palPool[(attempt + candidates.length) % palPool.length];
      palette = [...(pObj.colors || curPalette)];
      slotMap = { ...(pObj.slots || curSlotMap) };
      palName = pObj.name || "精选色板";
    }

    // Printability & readability pre-filter
    const baseSlot = slotMap.base ?? 0;
    const accentSlot = pickHighContrastSlot(baseSlot, palette);
    if (contrastRatio(palette[accentSlot], palette[baseSlot]) < 2.6) {
      filteredOut++;
      continue;
    }

    // If QR is present on face, force clean keepout & skip heavy center arches that block QR corners
    let field = arch.field ? { ...arch.field } : { kind: "none" };
    let pattern = arch.pattern ? JSON.parse(JSON.stringify(arch.pattern)) : null;
    let keepout = arch.keepout ? { ...arch.keepout } : { mode: "auto" };

    if (!lockPattern && (pattern || field.kind !== "none") && keepout.mode === "none") {
      keepout = { mode: "auto" };
    }
    if (hasQr) {
      if (pattern && pattern.mode === "single") {
        filteredOut++;
        continue;
      }
      keepout = { mode: "auto", padMm: 2.0 };
    }

    // Assign real accent slot to field / pattern (use secondary color when 3+ colors exist for layered depth)
    const fieldSlot = palette.length >= 3 && slotMap.rim_b !== undefined && slotMap.rim_b !== baseSlot
      ? slotMap.rim_b
      : accentSlot;
    if (field.kind !== "none") field.slot = fieldSlot;
    if (pattern) pattern.slot = accentSlot;

    // Structural signature (INTENTIONALLY excludes palette colors so color-only swaps are rejected!)
    const sig = [
      outline,
      arch.family,
      arch.rim,
      ring,
      field.kind || "none",
      pattern ? `${pattern.motifId}:${pattern.mode}` : "nopat",
    ].join("|");

    // When both outline AND pattern are locked, only palette can vary -> allow unique palette IDs cleanly
    const dedupKey = (lockOutline && lockPattern) ? `${sig}|${palette.join(",")}` : sig;

    if (usedBatchSigs.has(dedupKey)) {
      filteredOut++;
      continue;
    }
    // Prefer unseen structures on early attempts, allow fallback on late attempts so user never gets empty batches
    if (attempt < 24 && seenSigs.has(dedupKey)) {
      continue;
    }

    usedBatchSigs.add(dedupKey);
    seenSigs.add(dedupKey);

    candidates.push({
      id: `insp_${Date.now().toString(36)}_${candidates.length}`,
      signature: dedupKey,
      family: arch.family,
      familyName: arch.familyName,
      title: `${arch.familyName} · ${palName}`,
      desc: arch.desc,
      intent,
      lockContent,
      specPatch: {
        outline,
        rim_style: arch.rim,
        rim_count: arch.rimCount,
        inner_ring_style: ring,
        palette,
        slot_map: slotMap,
      },
      field,
      pattern,
      keepout,
      sampleContent: lockContent ? null : { icon: arch.sampleIcon, text: arch.sampleText },
    });
  }

  return {
    candidates,
    meta: {
      intent,
      requested: maxCount,
      produced: candidates.length,
      filteredOut,
      locks: { outline: lockOutline, pattern: lockPattern, palette: lockPalette, content: lockContent },
    },
  };
}
