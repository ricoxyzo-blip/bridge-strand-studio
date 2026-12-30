// Open the local Chip Studio server with playwright-cli, then run:
// playwright-cli run-code --filename=chip_studio/tests/check_editor.js
async (studio) => {
  const page = await studio.context().browser().newPage({ viewport: { width: 1280, height: 860 } });
  const check = (ok, msg) => { if (!ok) throw new Error(msg); };
  const saved = () => page.evaluate(() => JSON.parse(localStorage.getItem("chip_studio_v4_state")));
  const button = (name) => page.getByRole("button", { name, exact: true });
  const generate = async (action) => {
    const response = page.waitForResponse((r) => r.url().endsWith("/api/generate"));
    await action();
    check((await response).ok(), "3D generation failed");
    await page.locator("#pipSpinner.hidden").waitFor({ state: "attached" });
  };
  try {
    await generate(() => page.goto(studio.url()));
    const initial = await saved();
    await generate(() => page.evaluate(async () => {
      const blob = await (await fetch("./samples/sample_panda_badge.png")).blob();
      const data = new DataTransfer();
      data.items.add(new File([blob], "panda.png", { type: blob.type }));
      document.body.dispatchEvent(new ClipboardEvent("paste", { clipboardData: data, bubbles: true }));
    }));
    await page.locator("#vecControlsWrap").waitFor();
    const uploaded = await saved();
    const image = uploaded.faces.front.items[0];
    check(uploaded.faces.front.items.length === 1 && image.type === "image", "Unexpected template elements");
    check(image.meta.border, "Black ears need contrast against the default black base");
    check(JSON.stringify(initial.spec.slot_map) === JSON.stringify(uploaded.spec.slot_map), "Changed chip colors");
    check(JSON.stringify(initial.faces.back) === JSON.stringify(uploaded.faces.back), "Changed back design");
    await generate(() => button("剪影").click());
    const edited = (await saved()).faces.front.items[0];
    check(edited.meta.mode === "silhouette" && JSON.stringify(image.transform) === JSON.stringify(edited.transform), "Lost placement");
    await generate(() => page.locator("#btnUndo").click());
    const faces = JSON.stringify(uploaded.faces);
    check(JSON.stringify((await saved()).faces) === faces, "Undo did not restore the saved design");
    await button("1 款式").click();
    const cards = page.locator("#templateGrid button");
    check(await cards.count() === 13, "Expected thirteen border options");
    for (const card of await cards.all()) {
      await generate(() => card.click());
      check(JSON.stringify((await saved()).faces) === faces, "Changing the border changed the artwork");
    }
    await button("主题款").click();
    check(await cards.count() === 9, "Expected nine themes");
    for (const card of await cards.all()) {
      await generate(() => card.click());
      check(!await page.locator("#issueChipBtn").isVisible(), "Printability warning for " + await card.innerText());
    }
    await generate(() => page.evaluate(() => {
      const data = new DataTransfer();
      const svg = '<svg xmlns="http://www.w3.org/2000/svg" width="200" height="200">' +
        '<circle cx="100" cy="100" r="90" fill="#175544"/><circle cx="100" cy="100" r="40" fill="#B83333"/></svg>';
      data.items.add(new File([svg], "logo.svg", { type: "image/svg+xml" }));
      const input = document.querySelector("#imgFileInput");
      input.files = data.files;
      input.dispatchEvent(new Event("change"));
    }));
    const colors = (s) => s.faces.front.items.find((it) => it.type === "image").layersRaw.map((lr) => s.spec.palette[lr.slot]);
    const original = await saved();
    const canvas = page.locator("#canvas3d");
    const box = await canvas.boundingBox();
    const x = box.width / 2, y = box.height * 0.5;
    await page.locator("#editArtwork").click();
    await canvas.click({ position: { x: x + 84, y } });
    check((await page.locator("#regionName").innerText()).includes("色区 2"), "Missed outer ring");
    await generate(() => page.locator(".paint-swatch:not(.active)").first().click());
    const painted = await saved();
    check(colors(painted)[0] === colors(original)[0] && colors(painted)[1] !== colors(original)[1], "Wrong region changed");
    check(JSON.stringify(painted.faces.back) === JSON.stringify(original.faces.back), "Recolored back face");
    const drag = async (px, py, dx, dy) => {
      await page.mouse.move(box.x + px, box.y + py);
      await page.mouse.down();
      await page.mouse.move(box.x + px + dx, box.y + py + dy, { steps: 4 });
      await page.mouse.up();
    };
    await generate(() => drag(x, y, 24, -18));
    const moved = (await saved()).faces.front.items.find((it) => it.type === "image").transform;
    check(moved.x > 1 && moved.y > 1, "3D artwork drag missed the face");
    const overlay = page.locator("#canvas2d");
    const beforeOrbit = await overlay.getAttribute("style");
    await drag(64, 190, 45, -26);
    check(beforeOrbit === await overlay.getAttribute("style"), "Empty space rotated a locked view");
    const afterOrbit = (await saved()).faces.front.items.find((it) => it.type === "image").transform;
    check(JSON.stringify(moved) === JSON.stringify(afterOrbit), "Orbit moved the artwork");
    const angle = page.locator('input[type="number"][data-tf="rotateDeg"]');
    await generate(async () => { await angle.fill("28"); await angle.press("Tab"); });
    check((await saved()).faces.front.items.find((it) => it.type === "image").transform.rotateDeg === 28, "Lost rotation");
    await page.locator('[data-step="3"]').click();
    await generate(() => page.locator(".pal-card").nth(2).click());
    check(JSON.stringify(colors(await saved())) === JSON.stringify(colors(painted)), "Palette replaced image colors");
    await page.locator('[data-step="2"]').click();
    await generate(() => page.locator("#btnClearFaceQuick").click());
    await page.locator('[data-src="qr"]').click();
    await generate(() => page.locator("#btnApplyQr").click());
    const qr = async () => (await saved()).faces.front.items[0].transform;
    const before = await qr();
    const camera = await overlay.getAttribute("style");
    await drag(x, y, 60, -30);
    check(camera !== await overlay.getAttribute("style"), "Dragging over QR did not orbit");
    check(JSON.stringify(before) === JSON.stringify(await qr()), "Orbit moved QR");
    await page.locator("#editArtwork").click();
    await generate(() => drag(x, y, 24, -18));
    check((await qr()).x > 1, "Explicit edit could not move QR");
    await page.keyboard.press("Escape");
    check(await page.locator("#inlineElemBar").isHidden(), "Escape did not finish editing");
    await page.locator('[data-step="1"]').click();
    await page.locator('[data-group="classic"]').click();
    await generate(() => page.locator("#templateGrid button").filter({ hasText: "圆角钥匙扣" }).click());
    await page.locator('[data-step="2"]').click();
    await page.locator('[data-src="icon"]').click();
    await generate(() => page.locator('[data-icon="club"]').click());
    await page.locator('[data-step="3"]').click();
    await generate(() => page.locator("#palettePresetsGrid button").filter({ hasText: "复古咖啡" }).click());
    const colorState = await saved();
    check(colorState.faces.front.items[0].layersRaw[0].slot !== colorState.spec.slot_map.base, "Icon disappeared into base");
    await page.locator("#camFrontBtn").click();
    await page.waitForTimeout(350);
    await page.locator("#canvas3d").click();
    await page.locator('[data-part="__front"].located').waitFor({timeout: 1000});
    await page.locator('[data-part="rim_b"] .part-name').hover();
    check(await page.locator(".part-assign-row.located").count() === 1, "Multiple parts highlighted");
    check(await page.locator('[data-part="rim_b"].located').isVisible(), "Rim highlight missing");
    await button("1 款式").click();
    await page.locator("#openLibrary").click();
    await generate(() => page.locator("#libraryGrid .tpl-card").filter({hasText: "绯红 · 5"}).click());
    await generate(() => page.locator('[data-sz="common_40"]').click());
    await page.locator("#btnTopExport").click();
    check((await saved()).spec.nozzle_mm === 0.4, "Expected default nozzle");
    check(await page.locator("#checkSummaryText").innerText() === "可打印 · 图案检查通过", "Red 5 failed print check");
    check(!await page.locator("#issueChipBtn").isVisible(), "Unexpected markers on Red 5");
    return "Upload, recoloring, QR orbit, explicit editing, palette contrast and 3D part picking passed";
  } finally {
    await page.close();
  }
}
