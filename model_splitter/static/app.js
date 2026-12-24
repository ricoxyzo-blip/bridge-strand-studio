import * as THREE from 'three';
import { OrbitControls } from '/vendor/OrbitControls.js';

const $ = (id) => document.getElementById(id);

const REF_HINTS = {
  '手持麦克风': '8d69bcd6',
  '可爱橘宝': 'f9fc818a',
  '公益使者': '3dea8046',
  '裁缝小人': 'df517815',
};

const SVG_EYE = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M2 12s3.8-7 10-7 10 7 10 7-3.8 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/></svg>`;

const state = {
  sid: null,
  summary: null,
  mode: 'edit',      // edit | preview
  tab: 'model',      // model | split | peg
  tool: 'select',    // select | knife | brush
  pegType: 'gk_dkey',
  xrayOn: false,
  wireOn: false,
  meshObj: null,
  geomRaw: null,
  bbox: new THREE.Box3(),
  selectedPartId: null,
  mergePicks: new Set(),
  brushedFaces: new Set(),
  isBrushing: false,
  builtGroup: new THREE.Group(),
  xrayGroup: new THREE.Group(),
  builtParts: [],
  xrayItems: [],
  lastJob: null,
  // Reference image
  refImages: [],
  selectedRefPath: null,
  overlayOn: false,
  // Knife drag cut
  pendingCut: null, // { origin: Vector3, normal: Vector3, label: string }
  knifeDragging: false,
  knifeStart: null,
  planeHelper: null,
};

// ===== Three.js Z-up Studio Scene =====
const canvas = $('canvas3d');
const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true });
renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
renderer.outputColorSpace = THREE.SRGBColorSpace;
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 1.08;

const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(36, 1, 0.5, 4000);
camera.up.set(0, 0, 1);
camera.position.set(140, -250, 130);

const controls = new OrbitControls(camera, canvas);
controls.enableDamping = true;
controls.dampingFactor = 0.08;
controls.target.set(0, 0, 60);

// Clean 3-point product photography lighting
scene.add(new THREE.HemisphereLight(0xf3f6ff, 0x262a34, 0.92));
const keyLight = new THREE.DirectionalLight(0xffffff, 1.15);
keyLight.position.set(150, -220, 260);
scene.add(keyLight);
const rimLight = new THREE.DirectionalLight(0x9bc4ff, 0.55);
rimLight.position.set(-200, 180, 160);
scene.add(rimLight);
const fillLight = new THREE.DirectionalLight(0xfff0dd, 0.35);
fillLight.position.set(100, 200, -50);
scene.add(fillLight);

// Subtle build plate grid
const grid = new THREE.GridHelper(220, 22, 0x3b4456, 0x252b37);
grid.rotation.x = Math.PI / 2;
scene.add(grid);

scene.add(state.builtGroup);
scene.add(state.xrayGroup);

// Glowing blue cut plane preview
{
  const pGeo = new THREE.PlaneGeometry(160, 160);
  const pMat = new THREE.MeshBasicMaterial({
    color: 0x3b82f6, transparent: true, opacity: 0.28, side: THREE.DoubleSide, depthWrite: false,
  });
  const pm = new THREE.Mesh(pGeo, pMat);
  const frame = new THREE.LineSegments(
    new THREE.EdgesGeometry(pGeo),
    new THREE.LineBasicMaterial({ color: 0x93c5fd })
  );
  pm.add(frame);
  pm.visible = false;
  pm.renderOrder = 25;
  scene.add(pm);
  state.planeHelper = pm;
}

const raycaster = new THREE.Raycaster();
const pointer = new THREE.Vector2();

function resize() {
  const rect = canvas.parentElement.getBoundingClientRect();
  camera.aspect = rect.width / Math.max(rect.height, 1);
  camera.updateProjectionMatrix();
  renderer.setSize(rect.width, rect.height, false);
}
window.addEventListener('resize', resize);
resize();

(function animate() {
  requestAnimationFrame(animate);
  controls.update();
  renderer.render(scene, camera);
})();

// ===== Helpers =====
function showLoading(text) {
  $('loadingText').textContent = text;
  $('hudLoading').classList.add('show');
}
function hideLoading() { $('hudLoading').classList.remove('show'); }
function setHint(text) { $('hudHint').textContent = text; }
function hexToRgb01(hex) {
  const c = new THREE.Color(hex || '#b8c0cc');
  return [c.r, c.g, c.b];
}

function switchTab(name) {
  state.tab = name;
  document.querySelectorAll('.ptab').forEach((b) => b.classList.toggle('active', b.dataset.tab === name));
  document.querySelectorAll('.tab-body').forEach((el) => el.classList.toggle('active', el.id === `tab-${name}`));
}
document.querySelectorAll('.ptab').forEach((b) => {
  b.onclick = () => switchTab(b.dataset.tab);
});

function setMode(m) {
  state.mode = m;
  $('modeEditBtn').classList.toggle('active', m === 'edit');
  $('modePreviewBtn').classList.toggle('active', m === 'preview');
  $('modeEditBtn').setAttribute('aria-selected', String(m === 'edit'));
  $('modePreviewBtn').setAttribute('aria-selected', String(m === 'preview'));
  if (state.meshObj) state.meshObj.visible = (m === 'edit');
  state.builtGroup.visible = (m === 'preview');
  state.xrayGroup.visible = (m === 'preview' && state.xrayOn);
  $('explodeBar').classList.toggle('hidden', m !== 'preview');
  $('hudHint').classList.toggle('hidden', m === 'preview' || (state.mergePicks.size > 0 && state.tool === 'select'));
  $('mergeBar').classList.toggle('hidden', m === 'preview' || state.mergePicks.size === 0);
  $('knifeSvg').classList.toggle('hidden', m !== 'edit' || state.tool !== 'knife');
  if (m === 'preview') {
    state.planeHelper.visible = false;
    $('refOverlay').classList.add('hidden');
  } else {
    if (state.overlayOn && state.selectedRefPath) $('refOverlay').classList.remove('hidden');
    if (state.pendingCut) showPendingPlane();
  }
}

$('modeEditBtn').onclick = () => setMode('edit');
$('modePreviewBtn').onclick = () => { if (state.lastJob) setMode('preview'); };

function parseBinaryMesh(buf) {
  const dv = new DataView(buf);
  const nv = dv.getUint32(0, true);
  const nf = dv.getUint32(4, true);
  const hasL = dv.getUint32(8, true);
  let off = 12;
  const verts = new Float32Array(buf, off, nv * 3); off += nv * 3 * 4;
  const faces = new Uint32Array(buf, off, nf * 3); off += nf * 3 * 4;
  const labels = hasL ? new Int32Array(buf, off, nf) : null;
  return { nv, nf, verts, faces, labels };
}

function buildNonIndexedGeo(verts, faces) {
  const pos = new Float32Array(faces.length * 3);
  for (let i = 0; i < faces.length; i++) {
    const vi = faces[i] * 3;
    pos[i * 3] = verts[vi];
    pos[i * 3 + 1] = verts[vi + 1];
    pos[i * 3 + 2] = verts[vi + 2];
  }
  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.BufferAttribute(pos, 3));
  geo.computeVertexNormals();
  return geo;
}

function recolorProxy() {
  if (!state.meshObj || !state.geomRaw || !state.summary) return;
  const { nf, labels } = state.geomRaw;
  const cmap = new Map();
  for (const p of state.summary.parts) cmap.set(p.id, hexToRgb01(p.color));
  let attr = state.meshObj.geometry.getAttribute('color');
  if (!attr) {
    attr = new THREE.BufferAttribute(new Float32Array(nf * 9), 3);
    state.meshObj.geometry.setAttribute('color', attr);
  }
  const arr = attr.array;
  for (let f = 0; f < nf; f++) {
    const pid = labels[f];
    let rgb = cmap.get(pid) || [0.72, 0.76, 0.82];
    if (state.brushedFaces.has(f)) {
      rgb = [0.98, 0.36, 0.28];
    } else if (state.mergePicks.has(pid)) {
      rgb = [0.32, 0.68, 1.0];
    } else if (state.selectedPartId !== null && pid === state.selectedPartId) {
      rgb = [Math.min(1, rgb[0] * 1.15 + 0.08), Math.min(1, rgb[1] * 1.15 + 0.08), Math.min(1, rgb[2] * 1.15 + 0.08)];
    }
    const base = f * 9;
    arr[base] = arr[base + 3] = arr[base + 6] = rgb[0];
    arr[base + 1] = arr[base + 4] = arr[base + 7] = rgb[1];
    arr[base + 2] = arr[base + 5] = arr[base + 8] = rgb[2];
  }
  attr.needsUpdate = true;
}

// ===== Camera Views =====
function fitCameraToBox(box, dir = [0.42, -1.75, 0.42]) {
  if (box.isEmpty()) return;
  const size = new THREE.Vector3();
  const center = new THREE.Vector3();
  box.getSize(size); box.getCenter(center);
  const maxD = Math.max(size.x, size.y, size.z, 40);
  controls.target.copy(center);
  camera.position.set(center.x + dir[0] * maxD, center.y + dir[1] * maxD, center.z + dir[2] * maxD);
  controls.update();
}
$('camFront').onclick = () => fitCameraToBox(state.bbox, [0, -2.0, 0.02]);
$('camSide').onclick = () => fitCameraToBox(state.bbox, [2.0, 0, 0.04]);
$('camBack').onclick = () => fitCameraToBox(state.bbox, [0, 2.0, 0.04]);
$('btnFit').onclick = () => fitCameraToBox(state.bbox, [0.42, -1.75, 0.42]);

// ===== UI Sync =====
function enableControls(summary) {
  const ok = !!summary;
  ['btnAutoSeg', 'toolKnife', 'toolBrush', 'btnBuild', 'btnReset'].forEach((id) => { $(id).disabled = !ok; });
  $('btnColorSeg').disabled = !(ok && summary.has_colors);
  $('btnUndo').disabled = !(ok && summary.can_undo);
  $('btnProjectRef').disabled = !(ok && state.selectedRefPath);
  $('btnToggleOverlay').disabled = !(ok && state.selectedRefPath);
}

function updateMergeBar() {
  const n = state.mergePicks.size;
  $('mergeCountTxt').textContent = `已选 ${n} 件`;
  $('btnDoMerge').disabled = n < 2;
  if (state.mode === 'edit') {
    $('mergeBar').classList.toggle('hidden', n === 0);
    $('hudHint').classList.toggle('hidden', n > 0);
  }
}

function renderPartsList(parts, builtMetaMap = null) {
  $('partCount').textContent = String(parts.length);
  const el = $('partList');
  if (!parts.length) { el.innerHTML = '<div class="empty-tip">暂无分件</div>'; return; }
  el.innerHTML = '';
  parts.forEach((p) => {
    const row = document.createElement('div');
    const isSel = state.selectedPartId === p.id;
    const isMerge = state.mergePicks.has(p.id);
    row.className = 'part-row' + (isSel ? ' selected' : '') + (isMerge ? ' merge-pick' : '');
    const bm = builtMetaMap ? builtMetaMap.get(p.idx) : null;
    const badge = bm
      ? (bm.watertight ? '<span class="chip ok">水密</span>' : '<span class="chip warn">待修</span>')
      : `<span class="muted-xs">${(p.faces / 1000).toFixed(1)}k</span>`;
    row.innerHTML =
      `<div class="swatch" style="background:${p.color}"></div>` +
      `<div class="pname-txt" title="双击改名">${p.name}</div>` +
      badge +
      `<button class="eye-btn" title="显示/隐藏">${SVG_EYE}</button>`;
    const eye = row.querySelector('.eye-btn');
    eye.onclick = (e) => {
      e.stopPropagation();
      if (state.mode === 'preview' && state.builtParts[p.idx]) {
        const bp = state.builtParts[p.idx];
        bp.mesh.visible = !bp.mesh.visible;
        eye.classList.toggle('off', !bp.mesh.visible);
      }
    };
    row.onclick = () => {
      if (state.mode === 'edit' && state.tool === 'select') {
        toggleMergePick(p.id);
      } else {
        state.selectedPartId = state.selectedPartId === p.id ? null : p.id;
        recolorProxy();
        renderPartsList(parts, builtMetaMap);
      }
    };
    row.ondblclick = async () => {
      if (state.mode !== 'edit') return;
      const nm = prompt('给这个零件起个名字（如：绿叶 / 橙头 / 脸 / 身体 / 麦克风）：', p.name);
      if (nm && nm.trim()) {
        const res = await fetch(`/api/session/${state.sid}/rename_part`, {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ part_id: p.id, name: nm.trim() }),
        });
        renderSummary(await res.json());
      }
    };
    el.appendChild(row);
  });
}

function renderSummary(summary) {
  state.summary = summary;
  enableControls(summary);
  const st = summary.stats;
  $('modelInfo').classList.remove('hidden');
  $('modelInfo').innerHTML =
    `<strong>${summary.name}</strong><br>` +
    `尺寸 <strong>${st.dims_mm[0]} × ${st.dims_mm[1]} × ${st.dims_mm[2]} mm</strong> · ${st.volume_cm3} cm³<br>` +
    `原 ${(st.orig_faces / 10000).toFixed(1)} 万面 · ${st.watertight ? '<span style="color:var(--ok)">水密良好</span>' : '<span style="color:var(--warn)">将自动补面</span>'}` +
    (summary.has_colors ? ' · <span style="color:#93c5fd">已带颜色</span>' : '');

  // Plane cut target selector
  const sel = $('selCutTarget');
  const prev = sel.value;
  sel.innerHTML = `<option value="all">整件模型</option>` +
    summary.parts.map((p) => `<option value="${p.id}">${p.name}</option>`).join('');
  if ([...sel.options].some((o) => o.value === prev)) sel.value = prev;

  // Render recorded plane cuts
  const cuts = summary.plane_cuts || [];
  $('planeCutList').innerHTML = cuts.map((c) =>
    `<div class="cut-tag"><span>${c.label}</span><button class="btn small ghost" data-delcut="${c.id}" style="padding:1px 6px;">删</button></div>`
  ).join('');
  $('planeCutList').querySelectorAll('[data-delcut]').forEach((btn) => {
    btn.onclick = async () => {
      const res = await fetch(`/api/session/${state.sid}/plane_cut/${btn.dataset.delcut}`, { method: 'DELETE' });
      renderSummary(await res.json());
    };
  });

  renderPartsList(summary.parts, null);
  recolorProxy();
}

// ===== Presets & Reference Images =====
function renderRefThumbs() {
  const row = $('refThumbList');
  row.innerHTML = '';
  state.refImages.forEach((im) => {
    const div = document.createElement('div');
    div.className = 'ref-thumb' + (state.selectedRefPath === im.path ? ' active' : '');
    div.title = im.name;
    div.innerHTML = `<img src="/api/ref_thumb?path=${encodeURIComponent(im.path)}" alt="" />`;
    div.onclick = () => selectRefImage(im.path);
    row.appendChild(div);
  });
}

function selectRefImage(path) {
  state.selectedRefPath = path;
  renderRefThumbs();
  enableControls(state.summary);
  $('refOverlayImg').src = `/api/ref_cutout?path=${encodeURIComponent(path)}`;
  if (state.overlayOn && state.mode === 'edit') $('refOverlay').classList.remove('hidden');
}

function autoMatchRef(modelName) {
  for (const [kw, key] of Object.entries(REF_HINTS)) {
    if (modelName.includes(kw)) {
      const match = state.refImages.find((r) => r.name.includes(key));
      if (match) { selectRefImage(match.path); return; }
    }
  }
}

async function loadPresets() {
  const res = await fetch('/api/presets');
  const data = await res.json();
  state.refImages = data.ref_images || [];
  renderRefThumbs();
  const list = $('presetList');
  if (!data.items.length) {
    list.innerHTML = '<div class="empty-tip">桌面未找到模型，请直接拖入</div>';
    return;
  }
  list.innerHTML = '';
  data.items.forEach((it) => {
    const div = document.createElement('div');
    div.className = 'preset-item';
    div.dataset.path = it.path;
    div.innerHTML = `<span class="pname" title="${it.name}">${it.name}</span><span class="pmeta">${it.size_mb}MB</span>`;
    div.onclick = () => loadLocalPath(it.path, div);
    list.appendChild(div);
  });
}

async function fetchProxyAndShow(summary) {
  const binRes = await fetch(`/api/session/${summary.session_id}/proxy_bin`);
  const parsed = parseBinaryMesh(await binRes.arrayBuffer());
  state.geomRaw = parsed;
  if (state.meshObj) {
    scene.remove(state.meshObj);
    state.meshObj.geometry.dispose();
    state.meshObj.material.dispose();
  }
  clearBuiltGroup();
  state.lastJob = null;
  $('modePreviewBtn').disabled = true;
  $('btnOpenExport').disabled = true;
  $('btnOpenBar').disabled = true;

  const geo = buildNonIndexedGeo(parsed.verts, parsed.faces);
  const mat = new THREE.MeshStandardMaterial({
    vertexColors: true, roughness: 0.50, metalness: 0.04, wireframe: state.wireOn,
  });
  state.meshObj = new THREE.Mesh(geo, mat);
  scene.add(state.meshObj);
  geo.computeBoundingBox();
  state.bbox.copy(geo.boundingBox);
  state.selectedPartId = null;
  state.mergePicks.clear();
  state.brushedFaces.clear();
  state.pendingCut = null;
  state.planeHelper.visible = false;
  updateMergeBar();

  renderSummary(summary);
  fitCameraToBox(state.bbox, [0, -2.0, 0.04]);
  setMode('edit');
  switchTab('split');
  autoMatchRef(summary.name);
  setHint('点左侧「一键按图分色」或「沿凹缝拆」，也可以直接用「画线切」手动切！');
}

async function loadLocalPath(path, itemEl) {
  showLoading('正在读取并优化网格（大模型首次约需 30–60 秒）...');
  try {
    document.querySelectorAll('.preset-item').forEach((e) => e.classList.toggle('active', e === itemEl));
    const res = await fetch('/api/load_local', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ path }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || '读取失败');
    state.sid = data.session_id;
    await fetchProxyAndShow(data);
  } catch (e) { alert(e.message); }
  finally { hideLoading(); }
}

async function uploadFile(file) {
  if (!file) return;
  showLoading(`正在导入 ${file.name}...`);
  try {
    const fd = new FormData(); fd.append('file', file);
    const res = await fetch('/api/upload', { method: 'POST', body: fd });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || '导入失败');
    state.sid = data.session_id;
    await fetchProxyAndShow(data);
  } catch (e) { alert(e.message); }
  finally { hideLoading(); }
}

$('fileInput').onchange = (e) => uploadFile(e.target.files[0]);
const dz = $('dropzone');
dz.addEventListener('dragover', (e) => { e.preventDefault(); dz.classList.add('drag'); });
dz.addEventListener('dragleave', () => dz.classList.remove('drag'));
dz.addEventListener('drop', (e) => { e.preventDefault(); dz.classList.remove('drag'); uploadFile(e.dataTransfer.files[0]); });

// Upload custom reference PNG
$('refInput').onchange = async (e) => {
  const f = e.target.files[0];
  if (!f) return;
  const fd = new FormData(); fd.append('file', f);
  const res = await fetch('/api/upload_ref', { method: 'POST', body: fd });
  const data = await res.json();
  if (res.ok) {
    state.refImages.unshift({ name: data.name, path: data.path });
    selectRefImage(data.path);
  } else { alert(data.detail || '参考图上传失败'); }
};

$('btnToggleOverlay').onclick = () => {
  state.overlayOn = !state.overlayOn;
  $('btnToggleOverlay').classList.toggle('active', state.overlayOn);
  if (state.overlayOn && state.selectedRefPath && state.mode === 'edit') {
    $('refOverlay').classList.remove('hidden');
    setHint('把模型转到和半透明参考图重合，然后点「一键按图分色」');
  } else {
    $('refOverlay').classList.add('hidden');
  }
};

$('rngRefColors').oninput = () => { $('lblRefColors').textContent = $('rngRefColors').value; };
$('btnProjectRef').onclick = async () => {
  if (!state.sid || !state.selectedRefPath) return;
  showLoading('正在按当前视角将彩图颜色投射到模型并分色拆件...');
  try {
    const res = await fetch(`/api/session/${state.sid}/project_ref`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        ref_path: state.selectedRefPath,
        cam_pos: [camera.position.x, camera.position.y, camera.position.z],
        cam_target: [controls.target.x, controls.target.y, controls.target.z],
        cam_up: [camera.up.x, camera.up.y, camera.up.z],
        n_colors: Number($('rngRefColors').value),
        min_area_ratio: 0.012,
      }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || '投影分色失败');
    state.overlayOn = false;
    $('btnToggleOverlay').classList.remove('active');
    $('refOverlay').classList.add('hidden');
    await refreshLabels(data);
    setHint(`按图分色完成（${data.elapsed_s}s，分出 ${data.parts.length} 件）！把想合在一起的零件直接点选合并即可`);
  } catch (e) { alert(e.message); }
  finally { hideLoading(); }
};

// ===== Segmentation & Label Sync =====
async function refreshLabels(summary) {
  const lRes = await fetch(`/api/session/${state.sid}/labels_bin`);
  state.geomRaw.labels = new Int32Array(await lRes.arrayBuffer());
  state.brushedFaces.clear();
  state.mergePicks.clear();
  updateMergeBar();
  renderSummary(summary);
}

$('rngTargetParts').oninput = () => { $('lblTargetParts').textContent = $('rngTargetParts').value; };
$('btnAutoSeg').onclick = async () => {
  showLoading('正在沿凹缝智能拆件...');
  try {
    const res = await fetch(`/api/session/${state.sid}/auto_segment`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ target_parts: Number($('rngTargetParts').value) }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || '拆件失败');
    await refreshLabels(data);
    setHint(`自动拆成 ${data.parts.length} 件（${data.elapsed_s}s）。直接点击模型可多选合并！`);
  } catch (e) { alert(e.message); }
  finally { hideLoading(); }
};

$('btnColorSeg').onclick = async () => {
  showLoading('正在按模型已有颜色拆组...');
  try {
    const res = await fetch(`/api/session/${state.sid}/color_segment`, { method: 'POST' });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || '分色失败');
    await refreshLabels(data);
  } catch (e) { alert(e.message); }
  finally { hideLoading(); }
};

// ===== Tools =====
function setTool(t) {
  state.tool = t;
  document.querySelectorAll('[data-tool]').forEach((b) => b.classList.toggle('active', b.dataset.tool === t));
  $('subKnife').classList.toggle('hidden', t !== 'knife');
  $('subBrush').classList.toggle('hidden', t !== 'brush');
  $('knifeSvg').classList.toggle('hidden', state.mode !== 'edit' || t !== 'knife');
  if (t !== 'knife') {
    state.pendingCut = null;
    state.planeHelper.visible = false;
    $('btnConfirmKnife').disabled = true;
    $('btnCancelKnife').disabled = true;
  }
  controls.enabled = (t !== 'knife');
  if (t === 'knife') setHint('按住左键直接在模型上画一条线，松手即预览切面（右键可旋转视角）');
  else if (t === 'brush') setHint('左键点击或拖动涂抹想独立拆出的细节，再点「拆成新件」');
  else setHint('点击模型上的零件即可选中合并；拖动旋转视角');
}
document.querySelectorAll('[data-tool]').forEach((b) => { b.onclick = () => setTool(b.dataset.tool); });

function toggleMergePick(pid) {
  if (state.mergePicks.has(pid)) state.mergePicks.delete(pid);
  else state.mergePicks.add(pid);
  updateMergeBar();
  recolorProxy();
  if (state.summary) renderPartsList(state.summary.parts, null);
}

$('btnDoMerge').onclick = async () => {
  if (state.mergePicks.size < 2) return;
  const res = await fetch(`/api/session/${state.sid}/merge_parts`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ part_ids: [...state.mergePicks] }),
  });
  await refreshLabels(await res.json());
  setHint('已合并所选零件！');
};
$('btnCancelMerge').onclick = () => {
  state.mergePicks.clear();
  updateMergeBar();
  recolorProxy();
  if (state.summary) renderPartsList(state.summary.parts, null);
};

// ===== Direct 3D Knife Line Drawing =====
function showPendingPlane() {
  if (!state.pendingCut) { state.planeHelper.visible = false; return; }
  const sz = new THREE.Vector3(); state.bbox.getSize(sz);
  const span = Math.max(sz.x, sz.y, sz.z, 60) * 1.15;
  state.planeHelper.position.copy(state.pendingCut.origin);
  state.planeHelper.quaternion.setFromUnitVectors(new THREE.Vector3(0, 0, 1), state.pendingCut.normal);
  state.planeHelper.scale.set(span / 160, span / 160, 1);
  state.planeHelper.visible = true;
  $('btnConfirmKnife').disabled = false;
  $('btnCancelKnife').disabled = false;
}

const kSvg = $('knifeSvg');
const kLine = $('knifeLine');
const kDotA = $('knifeDotA');
const kDotB = $('knifeDotB');

function hideKnifeLine() {
  kLine.setAttribute('x1', '0'); kLine.setAttribute('y1', '0');
  kLine.setAttribute('x2', '0'); kLine.setAttribute('y2', '0');
  kDotA.setAttribute('r', '0'); kDotB.setAttribute('r', '0');
}
hideKnifeLine();

kSvg.addEventListener('pointerdown', (e) => {
  if (e.button === 2) {
    // Allow right-click orbit seamlessly while in knife tool!
    controls.enabled = true;
    kSvg.style.pointerEvents = 'none';
    setTimeout(() => { window.addEventListener('pointerup', () => {
      if (state.tool === 'knife') { controls.enabled = false; kSvg.style.pointerEvents = 'auto'; }
    }, { once: true }); }, 0);
    return;
  }
  if (e.button !== 0 || state.tool !== 'knife' || !state.meshObj) return;
  const r = kSvg.getBoundingClientRect();
  state.knifeDragging = true;
  state.knifeStart = { x: e.clientX - r.left, y: e.clientY - r.top };
  kLine.setAttribute('x1', state.knifeStart.x); kLine.setAttribute('y1', state.knifeStart.y);
  kLine.setAttribute('x2', state.knifeStart.x); kLine.setAttribute('y2', state.knifeStart.y);
  kDotA.setAttribute('cx', state.knifeStart.x); kDotA.setAttribute('cy', state.knifeStart.y); kDotA.setAttribute('r', '5');
  kDotB.setAttribute('cx', state.knifeStart.x); kDotB.setAttribute('cy', state.knifeStart.y); kDotB.setAttribute('r', '5');
});

kSvg.addEventListener('pointermove', (e) => {
  if (!state.knifeDragging || !state.knifeStart) return;
  const r = kSvg.getBoundingClientRect();
  const x = e.clientX - r.left, y = e.clientY - r.top;
  kLine.setAttribute('x2', x); kLine.setAttribute('y2', y);
  kDotB.setAttribute('cx', x); kDotB.setAttribute('cy', y);
});

kSvg.addEventListener('pointerup', (e) => {
  if (!state.knifeDragging || !state.knifeStart) return;
  state.knifeDragging = false;
  const r = kSvg.getBoundingClientRect();
  const ax = state.knifeStart.x, ay = state.knifeStart.y;
  const bx = e.clientX - r.left, by = e.clientY - r.top;
  hideKnifeLine();
  const dx = bx - ax, dy = -(by - ay);
  if (Math.hypot(dx, dy) < 12) return;

  // Build exact plane orthogonal to drawn screen line + camera sightline!
  const camFwd = new THREE.Vector3(); camera.getWorldDirection(camFwd);
  const camRight = new THREE.Vector3().crossVectors(camFwd, camera.up).normalize();
  const camUp = new THREE.Vector3().crossVectors(camRight, camFwd).normalize();
  const lineDir = new THREE.Vector3()
    .addScaledVector(camRight, dx)
    .addScaledVector(camUp, dy)
    .normalize();
  const normal = new THREE.Vector3().crossVectors(lineDir, camFwd).normalize();

  // Midpoint origin: raycast mesh if hit, else intersect plane through model center
  const mx = (((ax + bx) * 0.5) / r.width) * 2 - 1;
  const my = -(((ay + by) * 0.5) / r.height) * 2 + 1;
  raycaster.setFromCamera(new THREE.Vector2(mx, my), camera);
  let origin = new THREE.Vector3();
  const hits = raycaster.intersectObject(state.meshObj, false);
  if (hits.length) {
    origin.copy(hits[0].point);
  } else {
    const center = new THREE.Vector3(); state.bbox.getCenter(center);
    const refPlane = new THREE.Plane().setFromNormalAndCoplanarPoint(camFwd.clone().negate(), center);
    if (!raycaster.ray.intersectPlane(refPlane, origin)) origin.copy(center);
  }
  state.pendingCut = { origin, normal, label: `画线切 ${((state.summary?.plane_cuts?.length || 0) + 1)}` };
  showPendingPlane();
  setHint('切面已预览！点击左侧「确认切开」（或按回车键）生效');
});

kSvg.addEventListener('contextmenu', (e) => e.preventDefault());

// 1-click quick cut presets (neck / waist / base)
document.querySelectorAll('[data-quickcut]').forEach((btn) => {
  btn.onclick = () => {
    if (!state.meshObj) return;
    const mn = state.bbox.min, mx = state.bbox.max;
    const cx = (mn.x + mx.x) * 0.5, cy = (mn.y + mx.y) * 0.5;
    const map = { neck: [0.43, '颈部平切'], waist: [0.28, '腰部平切'], base: [0.09, '脚底平切'] };
    const [ratio, label] = map[btn.dataset.quickcut];
    state.pendingCut = {
      origin: new THREE.Vector3(cx, cy, mn.z + (mx.z - mn.z) * ratio),
      normal: new THREE.Vector3(0, 0, 1),
      label,
    };
    showPendingPlane();
    setHint(`已定位「${label}」，点「确认切开」或按回车保存`);
  };
});

$('btnConfirmKnife').onclick = async () => {
  if (!state.pendingCut || !state.sid) return;
  const res = await fetch(`/api/session/${state.sid}/plane_cut_add`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      target: $('selCutTarget').value,
      origin: [state.pendingCut.origin.x, state.pendingCut.origin.y, state.pendingCut.origin.z],
      normal: [state.pendingCut.normal.x, state.pendingCut.normal.y, state.pendingCut.normal.z],
      label: state.pendingCut.label,
    }),
  });
  state.pendingCut = null;
  state.planeHelper.visible = false;
  $('btnConfirmKnife').disabled = true;
  $('btnCancelKnife').disabled = true;
  renderSummary(await res.json());
  setHint('已记下一刀！继续画下一刀，或点左下角「生成带桩分件」看效果');
};
$('btnCancelKnife').onclick = () => {
  state.pendingCut = null;
  state.planeHelper.visible = false;
  $('btnConfirmKnife').disabled = true;
  $('btnCancelKnife').disabled = true;
};
window.addEventListener('keydown', (e) => {
  if (e.key === 'Enter' && state.pendingCut && state.mode === 'edit') $('btnConfirmKnife').click();
});

// ===== Canvas Click & Smart Brush =====
function hitFaceAt(e) {
  if (!state.meshObj || state.mode !== 'edit') return null;
  const r = canvas.getBoundingClientRect();
  pointer.x = ((e.clientX - r.left) / r.width) * 2 - 1;
  pointer.y = -((e.clientY - r.top) / r.height) * 2 + 1;
  raycaster.setFromCamera(pointer, camera);
  const hits = raycaster.intersectObject(state.meshObj, false);
  return hits.length ? hits[0].faceIndex : null;
}

$('rngBrushR').oninput = () => { $('lblBrushR').textContent = $('rngBrushR').value + 'mm'; };
let lastBrushT = 0;
async function runBrush(fi) {
  const now = performance.now();
  if (now - lastBrushT < 110) return;
  lastBrushT = now;
  const res = await fetch(`/api/session/${state.sid}/brush_preview`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ hit_face: fi, radius_mm: Number($('rngBrushR').value), crease_stop: $('chkCreaseStop').checked }),
  });
  const data = await res.json();
  data.faces.forEach((f) => state.brushedFaces.add(f));
  recolorProxy();
}

canvas.addEventListener('pointerdown', (e) => {
  if (e.button !== 0 || state.mode !== 'edit' || !state.meshObj) return;
  if (state.tool === 'brush') {
    const fi = hitFaceAt(e);
    if (fi !== null) { state.isBrushing = true; controls.enabled = false; runBrush(fi); }
  }
});
canvas.addEventListener('pointermove', (e) => {
  if (state.isBrushing && state.tool === 'brush') {
    const fi = hitFaceAt(e);
    if (fi !== null) runBrush(fi);
  }
});
window.addEventListener('pointerup', () => {
  if (state.isBrushing) { state.isBrushing = false; if (state.tool !== 'knife') controls.enabled = true; }
});
let downXY = [0, 0];
canvas.addEventListener('mousedown', (e) => { downXY = [e.clientX, e.clientY]; });
canvas.addEventListener('mouseup', (e) => {
  if (e.button !== 0 || state.mode !== 'edit' || state.tool !== 'select') return;
  if (Math.hypot(e.clientX - downXY[0], e.clientY - downXY[1]) > 5) return;
  const fi = hitFaceAt(e);
  if (fi !== null && state.geomRaw?.labels) {
    const pid = state.geomRaw.labels[fi];
    if ((state.summary?.parts?.length || 0) > 1) toggleMergePick(pid);
  }
});

$('btnExtractBrush').onclick = async () => {
  if (!state.brushedFaces.size) return;
  const res = await fetch(`/api/session/${state.sid}/brush_extract`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ faces: [...state.brushedFaces] }),
  });
  await refreshLabels(await res.json());
  setHint('已拆出新零件！');
};
$('btnClearBrush').onclick = () => { state.brushedFaces.clear(); recolorProxy(); };

$('btnUndo').onclick = async () => {
  const res = await fetch(`/api/session/${state.sid}/undo`, { method: 'POST' });
  await refreshLabels(await res.json());
};
$('btnReset').onclick = async () => {
  const res = await fetch(`/api/session/${state.sid}/reset_labels`, { method: 'POST' });
  await refreshLabels(await res.json());
};

// ===== Tab 3: Peg Config =====
document.querySelectorAll('#pegGrid .tile').forEach((el) => {
  el.onclick = () => {
    state.pegType = el.dataset.peg;
    document.querySelectorAll('#pegGrid .tile').forEach((x) => x.classList.toggle('active', x === el));
  };
});
document.querySelectorAll('#fitPresets .seg-btn').forEach((b) => {
  b.onclick = () => {
    const v = b.dataset.clr;
    $('rngClr').value = v;
    $('lblClr').textContent = Number(v).toFixed(2);
    document.querySelectorAll('#fitPresets .seg-btn').forEach((x) => x.classList.toggle('active', x === b));
  };
});
$('rngClr').oninput = () => {
  const v = Number($('rngClr').value).toFixed(2);
  $('lblClr').textContent = v;
  document.querySelectorAll('#fitPresets .seg-btn').forEach((x) => x.classList.toggle('active', x.dataset.clr === v));
};
$('rngDepthClr').oninput = () => { $('lblDepthClr').textContent = Number($('rngDepthClr').value).toFixed(2); };
$('rngMinWall').oninput = () => { $('lblMinWall').textContent = Number($('rngMinWall').value).toFixed(2); };
$('rngPinDia').oninput = () => { $('lblPinDia').textContent = Number($('rngPinDia').value).toFixed(1); };

// ===== Build & Explode Preview =====
function clearBuiltGroup() {
  state.builtParts.forEach((bp) => { bp.mesh.geometry.dispose(); bp.mat.dispose(); });
  state.builtParts = []; state.builtGroup.clear();
  state.xrayItems = [];
  state.xrayGroup.children.forEach((c) => { c.geometry?.dispose(); c.material?.dispose(); });
  state.xrayGroup.clear();
}

function updateExplode() {
  const f = Number($('rngExplode').value) / 100;
  for (const bp of state.builtParts) {
    bp.mesh.position.set(
      bp.dir[0] * bp.dist * f,
      bp.dir[1] * bp.dist * f,
      bp.dir[2] * bp.dist * f,
    );
  }
  for (const xr of state.xrayItems) {
    if (xr.ownerIdx !== null && state.builtParts[xr.ownerIdx]) {
      xr.mesh.position.copy(state.builtParts[xr.ownerIdx].mesh.position);
    } else {
      xr.mesh.position.set(0, 0, 0);
    }
  }
}

function updateXray() {
  for (const bp of state.builtParts) {
    bp.mat.transparent = state.xrayOn;
    bp.mat.opacity = state.xrayOn ? 0.32 : 1.0;
    bp.mat.depthWrite = !state.xrayOn;
    bp.mat.needsUpdate = true;
  }
  state.xrayGroup.visible = (state.mode === 'preview' && state.xrayOn);
  $('btnXray').classList.toggle('active', state.xrayOn);
  $('btnToggleXrayInline').classList.toggle('active', state.xrayOn);
}

$('btnBuild').onclick = async () => {
  showLoading('正在顺滑封口并生成防呆桩位...');
  try {
    const res = await fetch(`/api/session/${state.sid}/build_keyed`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        peg_type: state.pegType,
        radial_clearance: Number($('rngClr').value),
        depth_clearance: Number($('rngDepthClr').value),
        min_wall: Number($('rngMinWall').value),
        glue_groove: $('chkGlueGroove').checked,
        pin_hole_diameter: Number($('rngPinDia').value),
      }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || '生成失败');
    state.lastJob = data;

    clearBuiltGroup();
    const metaMap = new Map();
    for (const pm of data.parts) {
      metaMap.set(pm.idx, pm);
      const bRes = await fetch(`/api/job/${data.job_id}/part_bin/${pm.idx}`);
      const parsed = parseBinaryMesh(await bRes.arrayBuffer());
      const geo = buildNonIndexedGeo(parsed.verts, parsed.faces);
      const mat = new THREE.MeshStandardMaterial({
        color: pm.color, roughness: 0.46, metalness: 0.04, wireframe: state.wireOn,
      });
      const mesh = new THREE.Mesh(geo, mat);
      state.builtGroup.add(mesh);
      state.builtParts.push({ mesh, mat, dir: pm.explode_dir, dist: pm.explode_dist });
    }

    const xmetas = data.xrays_meta || [];
    for (let xi = 0; xi < data.xray_count; xi++) {
      const xRes = await fetch(`/api/job/${data.job_id}/xray_bin/${xi}`);
      const parsed = parseBinaryMesh(await xRes.arrayBuffer());
      const geo = buildNonIndexedGeo(parsed.verts, parsed.faces);
      const mat = new THREE.MeshStandardMaterial({
        color: 0xfacc15, emissive: 0xa16207, emissiveIntensity: 0.65,
        roughness: 0.28, metalness: 0.12,
        depthTest: false, transparent: true, opacity: 0.92, side: THREE.DoubleSide,
      });
      const xm = new THREE.Mesh(geo, mat);
      xm.renderOrder = 60;
      state.xrayGroup.add(xm);
      const ownerIdx = (xmetas[xi] && xmetas[xi].owner_idx !== undefined) ? xmetas[xi].owner_idx : null;
      state.xrayItems.push({ mesh: xm, ownerIdx });
    }

    // Export modal links
    $('dl3mf').href = data.downloads['3mf'];
    $('dlZip').href = data.downloads['zip'];
    $('dlBar').href = data.downloads['test_bar'];
    $('dlReport').href = data.downloads['report_md'];
    const wtCnt = data.parts.filter((p) => p.watertight).length;
    const okPegs = data.joints.filter((j) => j.status === 'ok').length;
    $('builtSummaryChip').textContent = `${wtCnt}/${data.parts.length} 水密 · ${okPegs} 桩`;
    $('exportSummary').textContent = `共 ${data.parts.length} 个分件（${wtCnt} 个水密）· ${okPegs} 个有效桩位 · 耗时 ${data.elapsed_s}s`;

    // Joint details inside Tab 3
    $('jointCount').textContent = String(data.joints.length);
    $('jointList').innerHTML = data.joints.map((j) => {
      const cls = j.status === 'ok' ? 'ok' : (j.status === 'degraded' ? 'warn' : 'err');
      const txt = j.status === 'ok' ? '正常' : (j.status === 'degraded' ? '降级' : '跳过');
      return `<div class="joint-row">` +
        `<div class="jh"><span>${j.joint_id} ${j.part_a} ↔ ${j.part_b}</span><span class="chip ${cls}">${txt}</span></div>` +
        `<div class="jn">${j.peg_type_used} · 桩径 Ø${(j.peg_radius_mm * 2).toFixed(1)}mm · 间隙 ${j.radial_clearance_mm}mm · 壁厚 ${j.wall_margin_mm}mm</div>` +
        (j.note ? `<div class="jn" style="color:var(--warn);margin-top:2px;">${j.note}</div>` : '') +
        `</div>`;
    }).join('');
    if (data.warnings?.length) {
      $('warnBox').classList.remove('hidden');
      $('warnBox').innerHTML = data.warnings.map((w) => `• ${w}`).join('<br>');
    } else {
      $('warnBox').classList.add('hidden');
    }

    renderPartsList(data.parts, metaMap);
    $('modePreviewBtn').disabled = false;
    $('btnOpenExport').disabled = false;
    $('btnOpenBar').disabled = false;
    setMode('preview');
    $('rngExplode').value = '48';
    updateExplode();
    updateXray();
    fitCameraToBox(state.bbox.clone().expandByScalar(32), [0.55, -1.75, 0.45]);
  } catch (e) { alert(e.message); }
  finally { hideLoading(); }
};

$('rngExplode').oninput = updateExplode;
$('btnXray').onclick = () => { state.xrayOn = !state.xrayOn; updateXray(); };
$('btnToggleXrayInline').onclick = () => { state.xrayOn = !state.xrayOn; updateXray(); };
$('btnWire').onclick = () => {
  state.wireOn = !state.wireOn;
  $('btnWire').classList.toggle('active', state.wireOn);
  if (state.meshObj) state.meshObj.material.wireframe = state.wireOn;
  state.builtParts.forEach((bp) => { bp.mat.wireframe = state.wireOn; });
};
$('btnShowJoints').onclick = () => switchTab('peg');

// Export modal
$('btnOpenExport').onclick = () => { if (state.lastJob) $('exportModal').classList.remove('hidden'); };
$('btnOpenBar').onclick = () => { if (state.lastJob) $('exportModal').classList.remove('hidden'); };
$('btnCloseExport').onclick = () => $('exportModal').classList.add('hidden');
$('exportModal').addEventListener('click', (e) => { if (e.target.id === 'exportModal') $('exportModal').classList.add('hidden'); });

loadPresets();
