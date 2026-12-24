/* Gear Unicorn Studio — Editor | Try it | Build it */
(function () {
  "use strict";

  const STORAGE_KEY = "gear_unicorn_studio_params_v1";
  const DEFAULT_PARAMS = {
    scale: 1.0,
    clearance: 0.28,
    crank_radius: 5.5,
    wing_span: 1.0,
    wheel_radius: 20.0,
    gear_backlash: 0.28,
    plate_thickness: 3.6,
    gear_thickness: 6.0,
    layer_height: 0.2,
    printer_profile: "elegoo_cc",
    color_theme: "classic",
  };

  let state = {
    params: { ...DEFAULT_PARAMS },
    design: null,
    mode: "editor",       // "editor" | "try" | "build"
    buildTab: "plates",   // "plates" | "steps" | "bom"
    activePlate: 1,       // 1..N
    activeStep: 1,        // 1..12
    stepAnim: 1.0,        // 0->1 slide-in animation for active step
    stepPlaying: false,
    stepTimer: 0,
    explode: 0.0,         // 0..1
    clipY: 24.0,          // >=24 disables clip
    // Try-it physics
    travelX: 0.0,
    velX: 0.0,
    autoRun: false,
    autoDir: 1,
    speedMul: 1.0,
    xray: false,
    followCam: true,
    // Undo/redo stack
    history: [],
    histIdx: -1,
  };

  const viewer = new UnicornViewer(document.getElementById("gl-canvas"));
  const toast = document.getElementById("loading-toast");

  window.UnicornBackend.setProgressCallback((msg, pct) => {
    showToast(pct != null && pct < 100 ? `${msg} (${pct}%)` : msg, pct == null || pct < 100);
  });

  function showToast(msg, show = true) {
    toast.textContent = msg;
    toast.classList.toggle("show", show);
  }

  // Exact 1:1 JS port of Python UnicornKinematics.solve_from_travel
  function circleIntersect(c0, r0, c1, r1, branch) {
    const dx = c1[0] - c0[0], dz = c1[1] - c0[1];
    const d = Math.hypot(dx, dz) || 1e-6;
    const a = (r0*r0 - r1*r1 + d*d) / (2*d);
    const h = Math.sqrt(Math.max(0, r0*r0 - a*a));
    const mx = c0[0] + a * dx / d;
    const mz = c0[1] + a * dz / d;
    const px = -dz / d, pz = dx / d;
    return [mx + branch * h * px, mz + branch * h * pz];
  }

  function solveKinematics(travelX, k) {
    const dthetaW = -travelX / k.wheel_r;
    const thetaG1 = k.g1_phase0 + dthetaW;
    const thetaG2 = k.g2_phase0 - (k.z1 / k.z2) * dthetaW;
    const thetaG3 = k.g3_phase0 + (k.z1 / k.z3) * dthetaW;
    const crankAng = k.crank_phase0 - (k.z1 / k.z2) * dthetaW;
    const crankTip = [
      k.g2_center[0] + k.crank_r * Math.cos(crankAng),
      k.g2_center[1] + k.crank_r * Math.sin(crankAng),
    ];
    const wingPin = circleIntersect(crankTip, k.coupler_len, k.wing_pivot, k.wing_horn_r, k.wing_branch);
    const hornAng = Math.atan2(wingPin[1] - k.wing_pivot[1], wingPin[0] - k.wing_pivot[0]);
    const wingDelta = ((hornAng - k.wing_horn_angle0 + Math.PI) % (2*Math.PI) + 2*Math.PI) % (2*Math.PI) - Math.PI;
    const couplerAng = Math.atan2(wingPin[1] - crankTip[1], wingPin[0] - crankTip[0]);

    const legSpecs = {
      FL: [k.hip_front, k.g3_center, 0.0],
      FR: [k.hip_front, k.g3_center, Math.PI],
      RL: [k.hip_rear, k.g1_center, Math.PI],
      RR: [k.hip_rear, k.g1_center, 0.0],
    };
    const legs = {};
    for (const [nm, [hip, wc, ph]] of Object.entries(legSpecs)) {
      const ang = dthetaW + ph;
      const ex = wc[0] + k.leg_ecc_r * Math.cos(ang);
      const ez = wc[1] + k.leg_ecc_r * Math.sin(ang);
      const vx = ex - hip[0], vz = ez - hip[1];
      legs[nm] = { eccX: ex, eccZ: ez, rotXZ: Math.atan2(-vx, -vz) };
    }
    return { dthetaW, thetaG1, thetaG2, thetaG3, crankAng, crankTip, wingPin, wingDelta, couplerAng, legs };
  }

  // History & persistence
  function loadSavedParams() {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      if (raw) return { ...DEFAULT_PARAMS, ...JSON.parse(raw) };
    } catch (_) {}
    return { ...DEFAULT_PARAMS };
  }

  function saveParams() {
    try { localStorage.setItem(STORAGE_KEY, JSON.stringify(state.params)); } catch (_) {}
  }

  function pushHistory(params) {
    const snap = JSON.stringify(params);
    if (state.histIdx >= 0 && state.history[state.histIdx] === snap) return;
    state.history = state.history.slice(0, state.histIdx + 1);
    state.history.push(snap);
    if (state.history.length > 50) state.history.shift();
    state.histIdx = state.history.length - 1;
    updateUndoButtons();
  }

  function updateUndoButtons() {
    document.getElementById("btn-undo").disabled = state.histIdx <= 0;
    document.getElementById("btn-redo").disabled = state.histIdx >= state.history.length - 1;
  }

  function syncControlsFromParams() {
    const p = state.params;
    const set = (id, v, txtId, txt) => {
      const el = document.getElementById(id);
      if (el) el.value = v;
      if (txtId) document.getElementById(txtId).textContent = txt;
    };
    set("inp-scale", p.scale, "val-scale", `${Number(p.scale).toFixed(2)}×`);
    set("inp-wing-span", p.wing_span, "val-wing-span", `${Number(p.wing_span).toFixed(2)}×`);
    set("inp-crank", p.crank_radius, "val-crank", `${Number(p.crank_radius).toFixed(1)} mm`);
    set("inp-clearance", p.clearance, "val-clearance", `${Number(p.clearance).toFixed(2)} mm`);
    set("inp-backlash", p.gear_backlash, "val-backlash", `${Number(p.gear_backlash).toFixed(2)} mm`);
    set("inp-plate-t", p.plate_thickness, "val-plate-t", `${Number(p.plate_thickness).toFixed(1)} mm`);

    document.querySelectorAll("#theme-grid .theme-btn").forEach((b) => {
      b.classList.toggle("active", b.dataset.theme === p.color_theme);
    });
    document.querySelectorAll("#printer-seg .seg-btn").forEach((b) => {
      b.classList.toggle("active", b.dataset.printer === p.printer_profile);
    });
  }

  // Fetch generated design from server
  let genTimer = null;
  let activeReq = 0;

  async function regenerate(recordHistory = true) {
    if (recordHistory) pushHistory(state.params);
    saveParams();
    const myReq = ++activeReq;
    showToast("正在更新三维结构与排盘…", true);
    try {
      const data = await window.UnicornBackend.generate(state.params);
      if (myReq !== activeReq) return;
      state.design = data;
      if (state.activePlate > data.plates.length) state.activePlate = 1;
      updateStatsUI();
      renderBuildLists();
      renderExportModal();
      uploadActiveScene();
      showToast("", false);
    } catch (err) {
      showToast("生成失败：" + (err.message || err), true);
    }
  }

  function scheduleRegen() {
    clearTimeout(genTimer);
    genTimer = setTimeout(() => regenerate(true), 160);
  }

  function updateStatsUI() {
    if (!state.design) return;
    const st = state.design.stats;
    document.getElementById("stat-size").textContent = `${st.bbox_mm[0]}×${st.bbox_mm[1]}×${st.bbox_mm[2]} mm`;
    document.getElementById("stat-grams").textContent = `${st.est_grams} g`;
    document.getElementById("stat-plates").textContent = `${st.plate_count} 盘`;
    document.getElementById("m-clash").textContent = `${(st.gear_overlap_g12_mm2 + st.gear_overlap_g23_mm2).toFixed(2)} mm²`;
    document.getElementById("exp-plate-count").textContent = String(st.plate_count);
  }

  // Load appropriate meshes into WebGL viewer based on current mode
  function uploadActiveScene() {
    if (!state.design) return;
    if (state.mode === "build" && state.buildTab === "plates") {
      viewer.sceneMode = 2; // neutral slicer print bed
      viewer.bedSize = state.design.stats.bed_size_mm;
      viewer.clipY = 999;
      viewer.travelX = 0;
      const pl = state.design.plates.find((p) => p.index === state.activePlate) || state.design.plates[0];
      const meshes = pl.items.map((it) => ({
        id: it.name,
        name: it.name,
        color: pl.color_hex,
        pos: [0, 0, 0],
        rot_xz: 0,
        mesh_b64: it.mesh_b64,
        roughness: pl.color_key === "black" ? 0.55 : 0.42,
      }));
      viewer.setMeshes(meshes);
      viewer.setView(0.45, 0.96, viewer.bedSize * 1.48, [0, 0, 0]);
      return;
    }

    // Assembly modes (Editor, Try-it, Build-it steps/BOM)
    viewer.sceneMode = state.mode === "try" ? 1 : 0;
    const meshes = state.design.assembly_parts.map((ap) => ({
      id: ap.id,
      name: ap.name,
      color: ap.color,
      pos: ap.pos,
      rot_xz: ap.rot_xz,
      mesh_b64: ap.mesh_b64,
      roughness: ap.color_key === "black" ? 0.58 : 0.40,
    }));
    viewer.setMeshes(meshes);
    updateAssemblyTransforms(0);
  }

  // Update every animated / exploded / highlighted part per frame
  function updateAssemblyTransforms(nowMs) {
    if (!state.design || (state.mode === "build" && state.buildTab === "plates")) return;
    const k = state.design.kinematics;
    const useTravel = state.mode === "try" ? state.travelX : 0.0;
    const pose = solveKinematics(useTravel, k);
    viewer.travelX = useTravel;
    viewer.clipY = state.mode === "editor" ? (state.clipY >= 23.5 ? 999 : state.clipY) : 999;

    const exp = state.mode === "editor" ? state.explode : 0.0;
    const inSteps = state.mode === "build" && state.buildTab === "steps";
    const pulse = 0.5 + 0.5 * Math.sin(nowMs * 0.008);

    const apById = {};
    for (const ap of state.design.assembly_parts) apById[ap.id] = ap;

    for (const it of viewer.items) {
      const ap = apById[it.id];
      if (!ap) continue;

      let px = ap.pos[0], py = ap.pos[1], pz = ap.pos[2], rot = ap.rot_xz;
      const role = ap.kin_role;

      if (role === "gear1") rot = pose.thetaG1;
      else if (role === "gear2") rot = pose.thetaG2;
      else if (role === "gear3") rot = pose.thetaG3;
      else if (role === "axle_rear" || role === "wheel_RL" || role === "wheel_RR" || role === "axle_front" || role === "wheel_FL" || role === "wheel_FR") {
        rot = pose.dthetaW;
      } else if (role === "axle_mid" || role === "crank") {
        rot = pose.crankAng;
      } else if (role === "wing") {
        rot = pose.wingDelta;
      } else if (role === "coupler") {
        px = pose.crankTip[0]; pz = pose.crankTip[1]; rot = pose.couplerAng;
      } else if (role === "crank_cap") {
        px = pose.crankTip[0]; pz = pose.crankTip[1];
      } else if (role === "wing_pin_cap") {
        px = pose.wingPin[0]; pz = pose.wingPin[1];
      } else if (role.startsWith("leg_")) {
        const ln = role.slice(4);
        rot = pose.legs[ln].rotXZ;
      } else if (role.startsWith("ecc_cap_")) {
        const ln = role.slice(8);
        px = pose.legs[ln].eccX; pz = pose.legs[ln].eccZ;
      } else if (role.startsWith("ecc_")) {
        const ln = role.slice(4);
        px = pose.legs[ln].eccX; pz = pose.legs[ln].eccZ;
      }

      // Shift whole unicorn along +X track in Try-it mode
      px += useTravel;

      // Explode offset in Editor mode
      if (exp > 0.001) {
        px += ap.explode[0] * exp * 1.1;
        py += ap.explode[1] * exp * 1.25;
        pz += ap.explode[2] * exp * 0.9;
      }

      // Visibility, slide-in & highlight for Build-it 12-step guide
      let vis = true, alpha = 1.0, hl = 0.0;
      if (inSteps) {
        if (ap.step > state.activeStep) {
          vis = false;
        } else if (ap.step === state.activeStep) {
          const ease = 1 - Math.pow(1 - Math.min(1, state.stepAnim), 3);
          const rem = 1 - ease;
          px += ap.explode[0] * rem * 0.9;
          py += ap.explode[1] * rem * 0.9;
          pz += ap.explode[2] * rem * 0.9;
          hl = 0.65 + 0.35 * pulse;
        } else {
          alpha = 0.88;
        }
      } else if (state.mode === "try" && state.xray) {
        if (ap.id === "body_left" || ap.id === "body_right" || ap.id.startsWith("leg_") || ap.id.startsWith("wheel_")) {
          alpha = 0.24;
        }
      }

      it.pos[0] = px; it.pos[1] = py; it.pos[2] = pz;
      it.rotXZ = rot;
      it.visible = vis;
      it.alpha = alpha;
      it.highlight = hl;
    }

    if (state.mode === "try") {
      document.getElementById("m-travel").textContent = `${state.travelX.toFixed(1)} mm`;
      document.getElementById("m-wing").textContent = `${(pose.wingDelta * 180 / Math.PI).toFixed(1)}°`;
      document.getElementById("m-wheel").textContent = `${((-pose.dthetaW * 180 / Math.PI) % 360).toFixed(0)}°`;
    }
  }

  // Render Build-it lists & Export modal
  function renderBuildLists() {
    if (!state.design) return;
    const plList = document.getElementById("plate-list");
    plList.innerHTML = "";
    for (const pl of state.design.plates) {
      const card = document.createElement("div");
      card.className = "plate-card" + (pl.index === state.activePlate ? " active" : "");
      card.innerHTML = `
        <div class="plate-top">
          <div class="plate-name"><span class="plate-dot" style="background:${pl.color_hex}"></span>第 ${pl.index} 盘 · ${pl.color_name}${pl.color_en ? ` (${pl.color_en})` : ""}</div>
          <span class="badge-fit">${pl.fits_bed ? "适配热床" : "超界"}</span>
        </div>
        <div class="plate-meta"><span>${pl.part_count} 件 · ${pl.footprint_mm[0]}×${pl.footprint_mm[1]} mm</span><span>${pl.est_grams} g · ~${pl.est_minutes} 分</span></div>
      `;
      card.addEventListener("click", () => {
        state.activePlate = pl.index;
        renderBuildLists();
        uploadActiveScene();
      });
      plList.appendChild(card);
    }

    // 12-Step dots + card
    const steps = state.design.assembly_steps;
    const cur = steps[state.activeStep - 1] || steps[0];
    document.getElementById("step-badge").textContent = `第 ${cur.step} / ${steps.length} 步`;
    document.getElementById("step-title").textContent = cur.title;
    document.getElementById("step-desc").textContent = cur.desc;
    document.getElementById("step-tip").textContent = "小贴士：" + cur.tip;

    const dots = document.getElementById("step-dots");
    dots.innerHTML = "";
    for (const s of steps) {
      const b = document.createElement("button");
      b.className = "step-dot" + (s.step === state.activeStep ? " active" : (s.step < state.activeStep ? " done" : ""));
      b.textContent = String(s.step);
      b.addEventListener("click", () => setAssemblyStep(s.step));
      dots.appendChild(b);
    }

    // BOM
    const bomEl = document.getElementById("bom-list");
    bomEl.innerHTML = "";
    for (const item of state.design.bom) {
      const d = document.createElement("div");
      d.className = "bom-item";
      d.innerHTML = `
        <div class="bom-top">
          <div class="bom-left"><span class="plate-dot" style="background:${item.color}"></span>${item.name}</div>
          <span>${item.qty}${item.grams > 0 ? ` · ${item.grams} g` : ""}</span>
        </div>
        <div class="bom-sub">${item.note}</div>
      `;
      bomEl.appendChild(d);
    }
  }

  function renderExportModal() {
    if (!state.design) return;
    const grid = document.getElementById("exp-plate-grid");
    grid.innerHTML = "";
    for (const pl of state.design.plates) {
      const b = document.createElement("button");
      b.className = "exp-plate-btn";
      b.innerHTML = `<span class="plate-name"><i class="plate-dot" style="background:${pl.color_hex}"></i>第${pl.index}盘 ${pl.color_name}${pl.color_en ? ` · ${pl.color_en}` : ""}</span><span>${pl.est_grams}g</span>`;
      b.addEventListener("click", () => download3MF(pl.index));
      grid.appendChild(b);
    }
  }

  function setAssemblyStep(stepNum) {
    state.activeStep = Math.max(1, Math.min(12, stepNum));
    state.stepAnim = 0.0;
    renderBuildLists();
  }

  function setMode(mode) {
    state.mode = mode;
    document.querySelectorAll(".stage-tab").forEach((b) => {
      const on = b.dataset.mode === mode;
      b.classList.toggle("active", on);
      b.setAttribute("aria-selected", on ? "true" : "false");
    });
    document.querySelectorAll(".panel").forEach((p) => {
      p.classList.toggle("active", p.dataset.panel === mode);
    });
    document.getElementById("try-dock").hidden = (mode !== "try");
    if (mode !== "try") {
      state.autoRun = false;
      state.velX = 0;
      document.getElementById("btn-auto").classList.remove("active");
      document.getElementById("auto-label").textContent = "自动巡游";
    }
    if (mode === "try") {
      viewer.setView(0.75, 0.28, 285, [state.travelX, 0, 58]);
    } else if (mode === "editor") {
      viewer.setView(0.92, 0.28, 245, [0, 0, 62]);
    } else if (mode === "build" && state.buildTab === "steps") {
      viewer.setView(0.85, 0.30, 265, [0, 0, 62]);
    }
    uploadActiveScene();
  }

  async function download3MF(plateIndex) {
    showToast("正在打包 .3MF 与浅底缩略图…", true);
    try {
      const { blob, filename } = await window.UnicornBackend.export3mf(state.params, plateIndex);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url; a.download = filename; a.click();
      setTimeout(() => URL.revokeObjectURL(url), 1500);
      closeExportModal();
      showToast("", false);
    } catch (err) {
      showToast("导出失败：" + (err.message || err), true);
    }
  }

  function exportRecipeJson() {
    const payload = JSON.stringify({ tool: "gear_unicorn_studio", version: 1, params: state.params }, null, 2);
    const blob = new Blob([payload], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url; a.download = "gear_unicorn_recipe.json"; a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1200);
  }

  // Event wiring
  document.querySelectorAll(".stage-tab").forEach((b) => b.addEventListener("click", () => setMode(b.dataset.mode)));

  document.querySelectorAll(".subtab-btn").forEach((b) => {
    b.addEventListener("click", () => {
      state.buildTab = b.dataset.buildTab;
      document.querySelectorAll(".subtab-btn").forEach((x) => x.classList.toggle("active", x === b));
      document.querySelectorAll(".build-pane").forEach((p) => p.classList.toggle("active", p.dataset.buildPane === state.buildTab));
      if (state.buildTab === "steps") {
        state.stepAnim = 0.0;
        viewer.setView(0.85, 0.30, 265, [0, 0, 62]);
      }
      uploadActiveScene();
    });
  });

  // Sliders (live labels + debounced rebuild)
  const sliderMap = [
    ["inp-scale", "scale", "val-scale", (v) => `${Number(v).toFixed(2)}×`],
    ["inp-wing-span", "wing_span", "val-wing-span", (v) => `${Number(v).toFixed(2)}×`],
    ["inp-crank", "crank_radius", "val-crank", (v) => `${Number(v).toFixed(1)} mm`],
    ["inp-clearance", "clearance", "val-clearance", (v) => `${Number(v).toFixed(2)} mm`],
    ["inp-backlash", "gear_backlash", "val-backlash", (v) => `${Number(v).toFixed(2)} mm`],
    ["inp-plate-t", "plate_thickness", "val-plate-t", (v) => `${Number(v).toFixed(1)} mm`],
  ];
  for (const [id, key, vid, fmt] of sliderMap) {
    document.getElementById(id).addEventListener("input", (e) => {
      const val = parseFloat(e.target.value);
      state.params[key] = val;
      document.getElementById(vid).textContent = fmt(val);
      scheduleRegen();
    });
  }

  document.getElementById("inp-clip").addEventListener("input", (e) => {
    const v = parseFloat(e.target.value);
    state.clipY = v;
    document.getElementById("val-clip").textContent = v >= 23.5 ? "关闭" : `Y≤${v} mm`;
  });
  document.getElementById("inp-explode").addEventListener("input", (e) => {
    const v = parseFloat(e.target.value);
    state.explode = v / 100;
    document.getElementById("val-explode").textContent = `${v}%`;
  });

  document.querySelectorAll("#theme-grid .theme-btn").forEach((b) => {
    b.addEventListener("click", () => {
      state.params.color_theme = b.dataset.theme;
      syncControlsFromParams();
      regenerate(true);
    });
  });
  document.querySelectorAll("#printer-seg .seg-btn").forEach((b) => {
    b.addEventListener("click", () => {
      state.params.printer_profile = b.dataset.printer;
      syncControlsFromParams();
      regenerate(true);
    });
  });

  // Try-it controls
  document.getElementById("btn-push").addEventListener("click", () => {
    state.autoRun = false;
    document.getElementById("btn-auto").classList.remove("active");
    document.getElementById("auto-label").textContent = "自动巡游";
    if (state.travelX > 180) state.travelX = -160;
    state.velX = 165; // crisp forward push impulse (mm/s)
  });
  document.getElementById("btn-auto").addEventListener("click", () => {
    state.autoRun = !state.autoRun;
    document.getElementById("btn-auto").classList.toggle("active", state.autoRun);
    document.getElementById("auto-label").textContent = state.autoRun ? "暂停巡游" : "自动巡游";
  });
  document.getElementById("btn-reset-pos").addEventListener("click", () => {
    state.travelX = 0; state.velX = 0;
    document.getElementById("inp-scrub").value = "0";
    viewer.cam.target[0] = 0;
  });
  document.getElementById("inp-scrub").addEventListener("input", (e) => {
    state.autoRun = false; state.velX = 0;
    document.getElementById("btn-auto").classList.remove("active");
    document.getElementById("auto-label").textContent = "自动巡游";
    state.travelX = parseFloat(e.target.value);
  });
  document.getElementById("chk-xray").addEventListener("change", (e) => { state.xray = e.target.checked; });
  document.getElementById("chk-follow").addEventListener("change", (e) => { state.followCam = e.target.checked; });
  document.querySelectorAll("#speed-seg .seg-btn").forEach((b) => {
    b.addEventListener("click", () => {
      state.speedMul = parseFloat(b.dataset.speed);
      document.querySelectorAll("#speed-seg .seg-btn").forEach((x) => x.classList.toggle("active", x === b));
    });
  });

  // Build-it step controls
  document.getElementById("btn-step-prev").addEventListener("click", () => { state.stepPlaying = false; setAssemblyStep(state.activeStep - 1); });
  document.getElementById("btn-step-next").addEventListener("click", () => { state.stepPlaying = false; setAssemblyStep(state.activeStep + 1); });
  document.getElementById("btn-step-play").addEventListener("click", () => {
    state.stepPlaying = !state.stepPlaying;
    document.getElementById("btn-step-play").textContent = state.stepPlaying ? "暂停" : "自动演示";
    if (state.stepPlaying && state.activeStep >= 12) setAssemblyStep(1);
    state.stepTimer = 0;
  });

  // Camera view pills
  document.querySelectorAll(".view-pill").forEach((b) => {
    b.addEventListener("click", () => {
      const tx = state.mode === "try" ? state.travelX : 0;
      const tz = state.mode === "build" && state.buildTab === "plates" ? 0 : 62;
      const v = b.dataset.view;
      if (v === "side") viewer.setView(0.0, 0.08, 250, [tx, 0, tz]);
      else if (v === "hero") viewer.setView(0.92, 0.28, 245, [tx, 0, tz]);
      else if (v === "top") viewer.setView(0.0, 1.42, 320, [tx, 0, tz]);
      else if (v === "rear") viewer.setView(2.35, 0.30, 260, [tx, 0, tz]);
    });
  });

  // Export modal
  const expModal = document.getElementById("export-modal");
  function openExportModal() {
    renderExportModal();
    expModal.removeAttribute("hidden");
    expModal.classList.add("open");
  }
  function closeExportModal() {
    expModal.classList.remove("open");
    expModal.setAttribute("hidden", "");
  }
  document.getElementById("btn-export-open").addEventListener("click", (e) => {
    e.stopPropagation();
    openExportModal();
  });
  document.getElementById("btn-export-close").addEventListener("click", (e) => {
    e.stopPropagation();
    closeExportModal();
  });
  expModal.addEventListener("click", (e) => { if (e.target === expModal) closeExportModal(); });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && expModal.classList.contains("open")) closeExportModal();
  });
  document.getElementById("btn-export-all").addEventListener("click", () => download3MF(null));
  document.getElementById("btn-export-recipe").addEventListener("click", exportRecipeJson);

  // Undo / Redo + keyboard shortcuts
  function applyHistory(idx) {
    state.histIdx = idx;
    state.params = JSON.parse(state.history[idx]);
    syncControlsFromParams();
    updateUndoButtons();
    regenerate(false);
  }
  document.getElementById("btn-undo").addEventListener("click", () => { if (state.histIdx > 0) applyHistory(state.histIdx - 1); });
  document.getElementById("btn-redo").addEventListener("click", () => { if (state.histIdx < state.history.length - 1) applyHistory(state.histIdx + 1); });
  window.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z" && !e.shiftKey) {
      e.preventDefault();
      if (state.histIdx > 0) applyHistory(state.histIdx - 1);
    } else if ((e.ctrlKey || e.metaKey) && (e.key.toLowerCase() === "y" || (e.shiftKey && e.key.toLowerCase() === "z"))) {
      e.preventDefault();
      if (state.histIdx < state.history.length - 1) applyHistory(state.histIdx + 1);
    }
  });

  // Drag-and-drop .3MF / .json recipe import
  const dropOverlay = document.getElementById("drop-overlay");
  window.addEventListener("dragover", (e) => { e.preventDefault(); dropOverlay.hidden = false; });
  window.addEventListener("dragleave", (e) => { if (e.target === dropOverlay) dropOverlay.hidden = true; });
  window.addEventListener("drop", async (e) => {
    e.preventDefault();
    dropOverlay.hidden = true;
    const f = e.dataTransfer.files && e.dataTransfer.files[0];
    if (!f) return;
    showToast("正在读取配方文件…", true);
    try {
      const buf = await f.arrayBuffer();
      const data = await window.UnicornBackend.importRecipe(buf);
      state.params = { ...DEFAULT_PARAMS, ...data.params };
      state.design = data;
      pushHistory(state.params);
      syncControlsFromParams();
      updateStatsUI();
      renderBuildLists();
      renderExportModal();
      uploadActiveScene();
      showToast("", false);
    } catch (err) {
      showToast("导入失败：" + (err.message || err), true);
      setTimeout(() => showToast("", false), 2500);
    }
  });

  // Resize observer
  window.addEventListener("resize", () => viewer.resize());
  new ResizeObserver(() => viewer.resize()).observe(document.querySelector(".viewport-wrap"));

  // Main animation loop
  let lastTs = performance.now();
  function frame(ts) {
    const dt = Math.min(0.05, (ts - lastTs) * 0.001);
    lastTs = ts;

    if (state.mode === "try") {
      if (state.autoRun) {
        state.travelX += state.autoDir * 68 * state.speedMul * dt;
        if (state.travelX > 190) state.autoDir = -1;
        if (state.travelX < -190) state.autoDir = 1;
        document.getElementById("inp-scrub").value = String(Math.round(state.travelX));
      } else if (Math.abs(state.velX) > 0.5) {
        state.travelX += state.velX * state.speedMul * dt;
        state.velX *= Math.pow(0.45, dt * state.speedMul);
        if (state.travelX > 220 || state.travelX < -220) {
          state.travelX = Math.max(-220, Math.min(220, state.travelX));
          state.velX *= -0.35;
        }
        document.getElementById("inp-scrub").value = String(Math.round(state.travelX));
      }
      if (state.followCam && !viewer.camGoal) {
        viewer.cam.target[0] += (state.travelX - viewer.cam.target[0]) * 0.12;
      }
    }

    if (state.mode === "build" && state.buildTab === "steps") {
      if (state.stepAnim < 1.0) state.stepAnim = Math.min(1.0, state.stepAnim + dt * 1.4);
      if (state.stepPlaying) {
        state.stepTimer += dt;
        if (state.stepTimer > 2.0) {
          state.stepTimer = 0;
          if (state.activeStep < 12) setAssemblyStep(state.activeStep + 1);
          else {
            state.stepPlaying = false;
            document.getElementById("btn-step-play").textContent = "自动演示";
          }
        }
      }
    }

    updateAssemblyTransforms(ts);
    viewer.render();
    requestAnimationFrame(frame);
  }

  // Boot
  state.params = loadSavedParams();
  syncControlsFromParams();
  regenerate(true);
  requestAnimationFrame(frame);
})();
