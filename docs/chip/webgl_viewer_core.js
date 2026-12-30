/**
 * Chip Studio WebGL2 Viewport Core (zero external dependencies):
 * - Deep felt-green / dark charcoal tabletop studio cyclorama (no fake invented hardware pull tab!)
 * - Neutral slicer-style build plate shown ONLY for multi-chip plates (or toggled on), exact size:
 *     Elegoo CC2 (256x256mm), clean Chinese labels
 * - Soft contact AO shadows underneath every chip footprint
 * - PLA Matte vs Silk metallic lighting modes + bottom inspection bounce lighting
 * - Z-clip cutaway plane so users can slice open and inspect the solid core & NFC/magnet/coin pocket!
 * - Optional gentle auto-turntable for the live 3D PiP mini window
 */

function createNeutralBedTextureCanvas(bedMm, labelTitle) {
  const S = 1024;
  const cvs = document.createElement("canvas");
  cvs.width = S;
  cvs.height = S;
  const ctx = cvs.getContext("2d");

  ctx.fillStyle = "#262b30";
  ctx.fillRect(0, 0, S, S);

  // Subtle matte grain (neutral slicer look — honest & crisp)
  const img = ctx.getImageData(0, 0, S, S);
  const d = img.data;
  let seed = 48271;
  const rand = () => {
    seed = (seed * 1664525 + 1013904223) >>> 0;
    return seed / 4294967296;
  };
  for (let i = 0; i < d.length; i += 4) {
    const g = (rand() - 0.5) * 14;
    d[i] = Math.max(0, Math.min(255, d[i] + g));
    d[i + 1] = Math.max(0, Math.min(255, d[i + 1] + g));
    d[i + 2] = Math.max(0, Math.min(255, d[i + 2] + g));
  }
  ctx.putImageData(img, 0, 0);

  const half = bedMm * 0.5;
  const toX = (x) => ((x + half) / bedMm) * S;
  const toY = (y) => ((half - y) / bedMm) * S;
  const margin = 4;
  const xMin = -half + margin;
  const xMax = half - margin;

  ctx.lineWidth = 1;
  for (let mm = -Math.floor(half / 10) * 10; mm <= half; mm += 10) {
    if (Math.abs(mm) > half - 2) continue;
    const major = Math.abs(mm) % 50 === 0;
    ctx.strokeStyle = major ? "rgba(220, 226, 232, 0.24)" : "rgba(210, 218, 226, 0.08)";
    const px = Math.round(toX(mm)) + 0.5;
    ctx.beginPath(); ctx.moveTo(px, toY(xMax)); ctx.lineTo(px, toY(xMin)); ctx.stroke();
    const py = Math.round(toY(mm)) + 0.5;
    ctx.beginPath(); ctx.moveTo(toX(xMin), py); ctx.lineTo(toX(xMax), py); ctx.stroke();
  }

  const bx0 = toX(xMin), by0 = toY(xMax), bw = toX(xMax) - bx0, bh = toY(xMin) - by0;
  ctx.strokeStyle = "rgba(201, 155, 59, 0.52)";
  ctx.lineWidth = 2.5;
  ctx.strokeRect(bx0, by0, bw, bh);

  // Clean coordinate ticks along top & left borders
  ctx.fillStyle = "rgba(218, 224, 232, 0.42)";
  ctx.font = "600 17px 'Consolas', sans-serif";
  ctx.textAlign = "center";
  ctx.textBaseline = "top";
  for (let val = 50; val < bedMm; val += 50) {
    ctx.fillText(String(val), toX(val - half), by0 + 10);
  }
  ctx.textAlign = "left";
  ctx.textBaseline = "middle";
  for (let val = 50; val < bedMm; val += 50) {
    ctx.fillText(String(val), bx0 + 10, toY(val - half));
  }

  // Unified Chinese front label strip (no overlap, honest neutral slicer aesthetic)
  ctx.textAlign = "left";
  ctx.textBaseline = "bottom";
  ctx.fillStyle = "rgba(244, 242, 236, 0.72)";
  ctx.font = "700 22px 'Microsoft YaHei', sans-serif";
  ctx.fillText(labelTitle, bx0 + 18, by0 + bh - 12);

  ctx.textAlign = "right";
  ctx.fillStyle = "rgba(226, 193, 116, 0.72)";
  ctx.font = "600 18px 'Microsoft YaHei', sans-serif";
  ctx.fillText("前侧", bx0 + bw - 18, by0 + bh - 13);

  return cvs;
}

export function createStudioViewer(canvas, options = {}) {
  const gl = canvas.getContext("webgl2", { antialias: true, alpha: false, preserveDrawingBuffer: true });
  if (!gl) throw new Error("WebGL2 is required for 3D preview");

  const onCameraChange = options.onCameraChange || null;

  // 1. Felt-green tabletop studio cyclorama background
  const BG_VS = `#version 300 es
out vec2 vUv;
void main() {
  vec2 pos = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2);
  vUv = pos;
  gl_Position = vec4(pos * 2.0 - 1.0, 0.9999, 1.0);
}`;
  const BG_FS = `#version 300 es
precision mediump float;
in vec2 vUv;
uniform int uMode; // 0 = felt tabletop, 1 = neutral slate
out vec4 fragColor;
void main() {
  vec2 d = (vUv - vec2(0.5, 0.54)) * vec2(1.15, 1.35);
  float r = clamp(length(d), 0.0, 1.0);
  vec3 cCenter = (uMode == 0) ? vec3(0.095, 0.305, 0.245) : vec3(0.220, 0.235, 0.255);
  vec3 cEdge   = (uMode == 0) ? vec3(0.032, 0.115, 0.095) : vec3(0.105, 0.115, 0.130);
  fragColor = vec4(mix(cCenter, cEdge, smoothstep(0.0, 1.0, r)), 1.0);
}`;

  // 2. Main 3D mesh shader with Z-clip cutaway & PLA matte/silk finish + bottom inspection bounce
  const VS_SRC = `#version 300 es
layout(location=0) in vec3 aPos;
layout(location=1) in vec3 aNorm;
uniform mat4 uMVP;
out vec3 vNorm;
out vec3 vPos;
void main() {
  vNorm = aNorm;
  vPos = aPos;
  gl_Position = uMVP * vec4(aPos, 1.0);
}`;
  const FS_SRC = `#version 300 es
precision highp float;
in vec3 vNorm;
in vec3 vPos;
uniform vec3 uColor;
uniform float uAlpha;
uniform vec3 uEyePos;
uniform float uSpecStrength;
uniform float uShininess;
uniform float uRimStrength;
uniform float uClipZ;
uniform float uPartCode;
uniform float uSilkBoost;
out vec4 fragColor;
void main() {
  if (vPos.z > uClipZ) discard;
  if (uPartCode > 0.0) { fragColor = vec4(uPartCode, 0.0, 1.0, 1.0); return; }
  vec3 n = normalize(vNorm);
  vec3 v = normalize(uEyePos - vPos);
  if (!gl_FrontFacing) n = -n;

  float underMode = smoothstep(0.5, -1.5, uEyePos.z);
  float hemi = n.z * 0.5 + 0.5;
  vec3 ambientTop = mix(vec3(0.20, 0.20, 0.20), vec3(0.36, 0.36, 0.38), hemi);
  vec3 ambientBot = mix(vec3(0.34, 0.34, 0.36), vec3(0.22, 0.22, 0.24), hemi);
  vec3 ambient = mix(ambientTop, ambientBot, underMode);

  float keySignZ = mix(1.0, -1.0, underMode);
  vec3 lKey = normalize(vec3(0.55, 0.68, 0.88 * keySignZ));
  float diffKey = max(dot(n, lKey), 0.0);
  vec3 hKey = normalize(lKey + v);
  float specKey = pow(max(dot(n, hKey), 0.0), uShininess) * (uSpecStrength + uSilkBoost * 0.28);
  vec3 keyCol = vec3(1.00, 0.98, 0.94);

  vec3 lFill = normalize(vec3(-0.78, 0.36, 0.34 * keySignZ));
  float diffFill = max(dot(n, lFill), 0.0);
  vec3 fillCol = vec3(0.84, 0.88, 0.90);

  vec3 lRim = normalize(vec3(-0.42, -0.82, 0.58 * keySignZ));
  float diffRim = max(dot(n, lRim), 0.0);
  float fresnel = pow(1.0 - max(dot(n, v), 0.0), 3.0);
  vec3 rimCol = vec3(0.88, 0.85, 0.78);

  vec3 diffuse = ambient + keyCol * (diffKey * 0.72) + fillCol * (diffFill * 0.28) + rimCol * (diffRim * 0.22);
  vec3 specTint = mix(keyCol, mix(uColor, vec3(1.0), 0.45), uSilkBoost);
  vec3 spec = specTint * specKey + rimCol * (fresnel * (uRimStrength + uSilkBoost * 0.16));
  vec3 col = uColor * diffuse + spec;
  col = col / (vec3(1.0) + col * 0.16) * 1.14;
  fragColor = vec4(clamp(col, 0.0, 1.0), uAlpha);
}`;

  const BED_VS = `#version 300 es
layout(location=0) in vec3 aPos;
layout(location=1) in vec2 aUv;
uniform mat4 uMVP;
out vec2 vUv;
void main() {
  vUv = aUv;
  gl_Position = uMVP * vec4(aPos, 1.0);
}`;
  const BED_FS = `#version 300 es
precision mediump float;
in vec2 vUv;
uniform sampler2D uTex;
out vec4 fragColor;
void main() {
  fragColor = vec4(texture(uTex, vUv).rgb, 1.0);
}`;

  const SHD_VS = `#version 300 es
layout(location=0) in vec3 aPos;
layout(location=1) in vec2 aLocal;
uniform mat4 uMVP;
out vec2 vLocal;
void main() {
  vLocal = aLocal;
  gl_Position = uMVP * vec4(aPos, 1.0);
}`;
  const SHD_FS = `#version 300 es
precision mediump float;
in vec2 vLocal;
uniform float uAlphaScale;
out vec4 fragColor;
void main() {
  float r = length(vLocal);
  float a = (1.0 - smoothstep(0.60, 1.0, r)) * uAlphaScale;
  if (a <= 0.004) discard;
  fragColor = vec4(0.01, 0.02, 0.015, a);
}`;

  const LINE_VS = `#version 300 es
layout(location=0) in vec3 aPos;
uniform mat4 uMVP;
void main() { gl_Position = uMVP * vec4(aPos, 1.0); }`;
  const LINE_FS = `#version 300 es
precision mediump float;
uniform vec4 uColor;
out vec4 fragColor;
void main() { fragColor = uColor; }`;

  function compileProg(vs, fs) {
    const s1 = gl.createShader(gl.VERTEX_SHADER);
    gl.shaderSource(s1, vs); gl.compileShader(s1);
    if (!gl.getShaderParameter(s1, gl.COMPILE_STATUS)) throw new Error("VS: " + gl.getShaderInfoLog(s1));
    const s2 = gl.createShader(gl.FRAGMENT_SHADER);
    gl.shaderSource(s2, fs); gl.compileShader(s2);
    if (!gl.getShaderParameter(s2, gl.COMPILE_STATUS)) throw new Error("FS: " + gl.getShaderInfoLog(s2));
    const p = gl.createProgram();
    gl.attachShader(p, s1); gl.attachShader(p, s2); gl.linkProgram(p);
    if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error("Link: " + gl.getProgramInfoLog(p));
    return p;
  }

  const progBg = compileProg(BG_VS, BG_FS);
  const progMesh = compileProg(VS_SRC, FS_SRC);
  const progBed = compileProg(BED_VS, BED_FS);
  const progShd = compileProg(SHD_VS, SHD_FS);
  const progLine = compileProg(LINE_VS, LINE_FS);

  const bgModeLoc = gl.getUniformLocation(progBg, "uMode");
  const meshLocs = {
    uMVP: gl.getUniformLocation(progMesh, "uMVP"),
    uColor: gl.getUniformLocation(progMesh, "uColor"),
    uAlpha: gl.getUniformLocation(progMesh, "uAlpha"),
    uEyePos: gl.getUniformLocation(progMesh, "uEyePos"),
    uSpecStrength: gl.getUniformLocation(progMesh, "uSpecStrength"),
    uShininess: gl.getUniformLocation(progMesh, "uShininess"),
    uRimStrength: gl.getUniformLocation(progMesh, "uRimStrength"),
    uPartCode: gl.getUniformLocation(progMesh, "uPartCode"),
    uClipZ: gl.getUniformLocation(progMesh, "uClipZ"),
    uSilkBoost: gl.getUniformLocation(progMesh, "uSilkBoost"),
  };
  const bedLocs = { uMVP: gl.getUniformLocation(progBed, "uMVP"), uTex: gl.getUniformLocation(progBed, "uTex") };
  const shdLocs = { uMVP: gl.getUniformLocation(progShd, "uMVP"), uAlphaScale: gl.getUniformLocation(progShd, "uAlphaScale") };
  const lineLocs = { uMVP: gl.getUniformLocation(progLine, "uMVP"), uColor: gl.getUniformLocation(progLine, "uColor") };

  const bedTopVbo = gl.createBuffer();
  const bedSideVbo = gl.createBuffer();
  const bedFrameVbo = gl.createBuffer();
  const bedTex = gl.createTexture();
  const shadowVbo = gl.createBuffer();
  let shadowVertCount = 0;
  let currentPrinterKey = "";
  const anisoExt = gl.getExtension("EXT_texture_filter_anisotropic");

  function setBedPrinter(printerProfile = "elegoo_cc", skipRender = false) {
    const key = "elegoo_cc";
    if (key === currentPrinterKey) return;
    currentPrinterKey = key;
    const bedMm = 256;
    const half = bedMm * 0.5;
    const label = "Elegoo CC2 · 256×256 mm";
    const zTop = -0.04;
    const zBot = -1.64;

    const topSq = new Float32Array([
      -half, -half, zTop, 0, 0,
       half, -half, zTop, 1, 0,
       half,  half, zTop, 1, 1,
      -half, -half, zTop, 0, 0,
       half,  half, zTop, 1, 1,
      -half,  half, zTop, 0, 1,
    ]);
    gl.bindBuffer(gl.ARRAY_BUFFER, bedTopVbo);
    gl.bufferData(gl.ARRAY_BUFFER, topSq, gl.STATIC_DRAW);

    const pts = [[-half, half], [-half, -half], [half, -half], [half, half]];
    const side = [];
    const frame = [];
    for (let i = 0; i < 4; i++) {
      const p0 = pts[i], p1 = pts[(i + 1) % 4];
      const dx = p1[0] - p0[0], dy = p1[1] - p0[1];
      const len = Math.hypot(dx, dy) || 1;
      const nx = dy / len, ny = -dx / len;
      side.push(
        p0[0], p0[1], zTop, nx, ny, 0.1,  p0[0], p0[1], zBot, nx, ny, 0.1,  p1[0], p1[1], zBot, nx, ny, 0.1,
        p0[0], p0[1], zTop, nx, ny, 0.1,  p1[0], p1[1], zBot, nx, ny, 0.1,  p1[0], p1[1], zTop, nx, ny, 0.1
      );
      frame.push(p0[0], p0[1], 0, p1[0], p1[1], 0);
    }
    gl.bindBuffer(gl.ARRAY_BUFFER, bedSideVbo);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(side), gl.STATIC_DRAW);
    gl.bindBuffer(gl.ARRAY_BUFFER, bedFrameVbo);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(frame), gl.STATIC_DRAW);

    const cvs = createNeutralBedTextureCanvas(bedMm, label);
    gl.bindTexture(gl.TEXTURE_2D, bedTex);
    gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, true);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, cvs);
    gl.generateMipmap(gl.TEXTURE_2D);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    if (anisoExt) gl.texParameterf(gl.TEXTURE_2D, anisoExt.TEXTURE_MAX_ANISOTROPY_EXT, Math.min(8, gl.getParameter(anisoExt.MAX_TEXTURE_MAX_ANISOTROPY_EXT)));
    if (!skipRender) render();
  }

  function setShadowFootprints(centers) {
    const arr = [];
    const z = -0.015;
    (centers || []).forEach((it) => {
      const cx = it[0] || 0, cy = it[1] || 0, r = (it[2] || 20) * 1.35;
      const sx = cx - r * 0.05, sy = cy - r * 0.05;
      arr.push(
        sx - r, sy - r, z, -1, -1,  sx + r, sy - r, z, 1, -1,  sx + r, sy + r, z, 1, 1,
        sx - r, sy - r, z, -1, -1,  sx + r, sy + r, z, 1, 1,   sx - r, sy + r, z, -1, 1
      );
    });
    gl.bindBuffer(gl.ARRAY_BUFFER, shadowVbo);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(arr), gl.DYNAMIC_DRAW);
    shadowVertCount = arr.length / 5;
  }

  // Math helpers
  const sub3 = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
  const dot3 = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
  const cross3 = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
  const norm3 = (a) => { const l = Math.hypot(a[0], a[1], a[2]) || 1; return [a[0] / l, a[1] / l, a[2] / l]; };
  function mat4Persp(fovRad, aspect, near, far) {
    const f = 1 / Math.tan(fovRad / 2), nf = 1 / (near - far);
    return new Float32Array([f / aspect, 0, 0, 0, 0, f, 0, 0, 0, 0, (far + near) * nf, -1, 0, 0, 2 * far * near * nf, 0]);
  }
  function mat4LookAt(eye, tgt, up) {
    const z = norm3(sub3(eye, tgt));
    const x = norm3(cross3(up, z));
    const y = cross3(z, x);
    return new Float32Array([
      x[0], y[0], z[0], 0, x[1], y[1], z[1], 0, x[2], y[2], z[2], 0,
      -dot3(x, eye), -dot3(y, eye), -dot3(z, eye), 1,
    ]);
  }
  function mat4Mul(a, b) {
    const o = new Float32Array(16);
    for (let c = 0; c < 4; c++)
      for (let r = 0; r < 4; r++)
        o[c * 4 + r] = a[r] * b[c * 4] + a[4 + r] * b[c * 4 + 1] + a[8 + r] * b[c * 4 + 2] + a[12 + r] * b[c * 4 + 3];
    return o;
  }

  let camYaw = 0.45, camPitch = 0.85, camDist = 86;
  let camTarget = [0, 0, 1.5];
  let camAnimRaf = null;
  let showBedGrid = false;
  let bgMode = 0; // 0 = felt tabletop, 1 = slate plate studio
  let clipZ = 999.0;
  let finishStyle = "matte";
  let autoSpin = false;
  let hovering = false;
  let dragging = false;
  let spinRaf = null;
  let meshes = [];

  function cancelAnim() { if (camAnimRaf !== null) { cancelAnimationFrame(camAnimRaf); camAnimRaf = null; } }

  function animateCameraTo(targetYaw, targetPitch, targetDist, targetCenter, durationMs = 300) {
    cancelAnim();
    if (!durationMs) {
      camYaw = targetYaw; camPitch = targetPitch; camDist = targetDist; camTarget = [...targetCenter];
      render();
      return;
    }
    const sYaw = camYaw, sPitch = camPitch, sDist = camDist, sCenter = [...camTarget];
    let dYaw = (targetYaw - sYaw) % (Math.PI * 2);
    if (dYaw > Math.PI) dYaw -= Math.PI * 2;
    if (dYaw < -Math.PI) dYaw += Math.PI * 2;
    const t0 = performance.now();
    function step(now) {
      const u = Math.min(1, (now - t0) / Math.max(1, durationMs));
      const e = 1 - Math.pow(1 - u, 3);
      camYaw = sYaw + dYaw * e;
      camPitch = sPitch + (targetPitch - sPitch) * e;
      camDist = sDist + (targetDist - sDist) * e;
      camTarget = [
        sCenter[0] + (targetCenter[0] - sCenter[0]) * e,
        sCenter[1] + (targetCenter[1] - sCenter[1]) * e,
        sCenter[2] + (targetCenter[2] - sCenter[2]) * e,
      ];
      render();
      if (u < 1) camAnimRaf = requestAnimationFrame(step);
      else camAnimRaf = null;
    }
    camAnimRaf = requestAnimationFrame(step);
  }

  function setMesh(name, arrayBuffer, meta = {}) {
    const triCount = new Uint32Array(arrayBuffer, 0, 1)[0];
    const floats = new Float32Array(arrayBuffer, 4);
    const existing = meshes.find((m) => m.name === name);
    if (existing) {
      gl.bindBuffer(gl.ARRAY_BUFFER, existing.vbo);
      gl.bufferData(gl.ARRAY_BUFFER, floats, gl.STATIC_DRAW);
      existing.count = triCount * 3;
      Object.assign(existing, meta);
      return existing;
    }
    const vbo = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, vbo);
    gl.bufferData(gl.ARRAY_BUFFER, floats, gl.STATIC_DRAW);
    const entry = {
      name, vbo, count: triCount * 3, runs: meta.runs,
      color: meta.color || [0.82, 0.84, 0.88],
      material: meta.material || { spec: 0.22, shine: 32, rim: 0.12, alpha: 1.0 },
      visible: meta.visible !== undefined ? meta.visible : true,
    };
    meshes.push(entry);
    return entry;
  }

  function clearMeshes() {
    // The background uses gl_VertexID and runs before the new mesh buffers are bound.
    gl.disableVertexAttribArray(0);
    gl.disableVertexAttribArray(1);
    for (const m of meshes) gl.deleteBuffer(m.vbo);
    meshes = [];
  }

  const roles = ["base", "core", "rim_a", "rim_b", "inner_ring", "__front", "__back"];
  let highlight = null, picking = false;

  function pickPart(e) {
    const rect = canvas.getBoundingClientRect();
    const pixel = new Uint8Array(4);
    picking = true;
    render();
    gl.readPixels(Math.floor((e.clientX - rect.left) * canvas.width / rect.width),
      canvas.height - 1 - Math.floor((e.clientY - rect.top) * canvas.height / rect.height),
      1, 1, gl.RGBA, gl.UNSIGNED_BYTE, pixel);
    picking = false;
    render();
    return pixel[2] === 255 && pixel[1] === 0 ? roles[Math.round(pixel[0] / 30) - 1] : null;
  }

  function render() {
    const dpr = 2;
    const w = canvas.clientWidth, h = canvas.clientHeight;
    if (w <= 0 || h <= 0) return;
    if (canvas.width !== Math.floor(w * dpr) || canvas.height !== Math.floor(h * dpr)) {
      canvas.width = Math.floor(w * dpr);
      canvas.height = Math.floor(h * dpr);
    }
    gl.viewport(0, 0, canvas.width, canvas.height);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);

    gl.disable(gl.DEPTH_TEST);
    gl.depthMask(false);
    gl.disable(gl.BLEND);
    gl.useProgram(progBg);
    gl.uniform1i(bgModeLoc, showBedGrid ? 1 : bgMode);
    gl.drawArrays(gl.TRIANGLES, 0, 3);

    gl.enable(gl.DEPTH_TEST);
    gl.depthMask(true);
    gl.enable(gl.BLEND);
    gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);

    const eye = [
      camTarget[0] + camDist * Math.cos(camPitch) * Math.sin(camYaw),
      camTarget[1] - camDist * Math.cos(camPitch) * Math.cos(camYaw),
      camTarget[2] + camDist * Math.sin(camPitch),
    ];
    const proj = mat4Persp(Math.PI / 4, canvas.width / Math.max(1, canvas.height), 2.0, 1200);
    const view = mat4LookAt(eye, camTarget, [0, 0, 1]);
    const mvp = mat4Mul(proj, view);
    const fromAbove = eye[2] > 0.2;

    if (showBedGrid) {
      if (fromAbove) {
        gl.useProgram(progMesh);
        gl.uniformMatrix4fv(meshLocs.uMVP, false, mvp);
        gl.uniform3fv(meshLocs.uEyePos, eye);
        gl.uniform1f(meshLocs.uClipZ, 999.0);
        gl.uniform1f(meshLocs.uSilkBoost, 0.0);
        gl.uniform3f(meshLocs.uColor, 0.14, 0.16, 0.18);
        gl.uniform1f(meshLocs.uAlpha, 1.0);
        gl.uniform1f(meshLocs.uSpecStrength, 0.18);
        gl.uniform1f(meshLocs.uShininess, 24.0);
        gl.uniform1f(meshLocs.uRimStrength, 0.10);
        gl.bindBuffer(gl.ARRAY_BUFFER, bedSideVbo);
        gl.enableVertexAttribArray(0); gl.vertexAttribPointer(0, 3, gl.FLOAT, false, 24, 0);
        gl.enableVertexAttribArray(1); gl.vertexAttribPointer(1, 3, gl.FLOAT, false, 24, 12);
        gl.drawArrays(gl.TRIANGLES, 0, 24);

        gl.useProgram(progBed);
        gl.uniformMatrix4fv(bedLocs.uMVP, false, mvp);
        gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, bedTex);
        gl.uniform1i(bedLocs.uTex, 0);
        gl.bindBuffer(gl.ARRAY_BUFFER, bedTopVbo);
        gl.enableVertexAttribArray(0); gl.vertexAttribPointer(0, 3, gl.FLOAT, false, 20, 0);
        gl.enableVertexAttribArray(1); gl.vertexAttribPointer(1, 2, gl.FLOAT, false, 20, 12);
        gl.drawArrays(gl.TRIANGLES, 0, 6);
      } else {
        gl.useProgram(progLine);
        gl.uniformMatrix4fv(lineLocs.uMVP, false, mvp);
        gl.uniform4f(lineLocs.uColor, 0.72, 0.76, 0.80, 0.25);
        gl.bindBuffer(gl.ARRAY_BUFFER, bedFrameVbo);
        gl.enableVertexAttribArray(0); gl.vertexAttribPointer(0, 3, gl.FLOAT, false, 0, 0);
        gl.disableVertexAttribArray(1);
        gl.drawArrays(gl.LINES, 0, 8);
      }
    }

    // Soft contact AO shadow discs (works on BOTH tabletop & build plate!)
    if (fromAbove && shadowVertCount > 0) {
      gl.depthMask(false);
      gl.useProgram(progShd);
      gl.uniformMatrix4fv(shdLocs.uMVP, false, mvp);
      gl.uniform1f(shdLocs.uAlphaScale, showBedGrid ? 0.44 : 0.36);
      gl.bindBuffer(gl.ARRAY_BUFFER, shadowVbo);
      gl.enableVertexAttribArray(0); gl.vertexAttribPointer(0, 3, gl.FLOAT, false, 20, 0);
      gl.enableVertexAttribArray(1); gl.vertexAttribPointer(1, 2, gl.FLOAT, false, 20, 12);
      gl.drawArrays(gl.TRIANGLES, 0, shadowVertCount);
      gl.depthMask(true);
    }

    gl.useProgram(progMesh);
    gl.uniformMatrix4fv(meshLocs.uMVP, false, mvp);
    gl.uniform3fv(meshLocs.uEyePos, eye);
    gl.uniform1f(meshLocs.uClipZ, clipZ);
    gl.uniform1f(meshLocs.uSilkBoost, finishStyle === "silk" ? 1.0 : 0.0);

    // Backface culling eliminates 100% of internal coplanar radial seam Z-fighting on watertight chips!
    const useCull = clipZ >= 900.0;
    if (useCull) {
      gl.enable(gl.CULL_FACE);
      gl.cullFace(gl.BACK);
    } else {
      gl.disable(gl.CULL_FACE);
    }

    for (const m of meshes) {
      if (!m.count || !m.visible) continue;
      const mat = m.material;
      gl.uniform3fv(meshLocs.uColor, m.color);
      gl.uniform1f(meshLocs.uAlpha, mat.alpha);
      gl.uniform1f(meshLocs.uSpecStrength, finishStyle === "silk" ? 0.42 : mat.spec);
      gl.uniform1f(meshLocs.uShininess, finishStyle === "silk" ? 56.0 : mat.shine);
      gl.uniform1f(meshLocs.uRimStrength, mat.rim);
      gl.bindBuffer(gl.ARRAY_BUFFER, m.vbo);
      gl.enableVertexAttribArray(0); gl.vertexAttribPointer(0, 3, gl.FLOAT, false, 24, 0);
      gl.enableVertexAttribArray(1); gl.vertexAttribPointer(1, 3, gl.FLOAT, false, 24, 12);
      if ((!highlight && !picking) || !m.runs) {
        gl.drawArrays(gl.TRIANGLES, 0, m.count);
        continue;
      }
      let offset = 0;
      for (const [role, triangles] of m.runs) {
        if (picking) gl.uniform1f(meshLocs.uPartCode, (roles.indexOf(role) + 1) * 30 / 255);
        else gl.uniform3fv(meshLocs.uColor, role === highlight ? [1, 0.68, 0.08] : m.color.map(c => c * 0.38));
        gl.drawArrays(gl.TRIANGLES, offset, triangles * 3);
        offset += triangles * 3;
      }
      if (picking) gl.uniform1f(meshLocs.uPartCode, 0);
    }
    gl.disable(gl.CULL_FACE);
    if (onCameraChange) onCameraChange({ mvp, dragging, yaw: camYaw, pitch: camPitch, dist: camDist, target: [...camTarget] });
  }

  function startSpinLoop() {
    if (spinRaf !== null) return;
    let last = performance.now();
    const tick = (now) => {
      if (!autoSpin) { spinRaf = null; return; }
      const dt = Math.min(0.05, (now - last) / 1000);
      last = now;
      if (!hovering && !dragging && !camAnimRaf) {
        camYaw += dt * 0.06;
        render();
      }
      spinRaf = requestAnimationFrame(tick);
    };
    spinRaf = requestAnimationFrame(tick);
  }

  let dragBtn = 0, lastX = 0, lastY = 0;
  canvas.addEventListener("mouseenter", () => { hovering = true; });
  canvas.addEventListener("mouseleave", () => { hovering = false; });
  canvas.addEventListener("pointerdown", (e) => { if (e.defaultPrevented || !e.isPrimary) return; canvas.setPointerCapture(e.pointerId); cancelAnim(); dragging = true; dragBtn = e.button; lastX = e.clientX; lastY = e.clientY; });
  canvas.addEventListener("lostpointercapture", () => { dragging = false; });
  canvas.addEventListener("pointermove", (e) => {
    if (!dragging || !e.isPrimary) return;
    const dx = e.clientX - lastX, dy = e.clientY - lastY;
    lastX = e.clientX; lastY = e.clientY;
    if (dragBtn === 0) {
      camYaw -= dx * 0.008;
      camPitch = Math.max(-1.569, Math.min(1.569, camPitch + dy * 0.008));
    } else {
      camTarget[2] += dy * 0.25;
      camTarget[0] -= dx * 0.25 * Math.cos(camYaw);
    }
    render();
  });
  canvas.addEventListener("contextmenu", (e) => e.preventDefault());
  canvas.addEventListener("wheel", (e) => {
    e.preventDefault();
    cancelAnim();
    camDist = Math.max(28, Math.min(680, camDist * (1 + e.deltaY * 0.001)));
    render();
  }, { passive: false });
  window.addEventListener("resize", render);

  setBedPrinter(options.printerProfile || "elegoo_cc", true);

  return {
    gl,
    setMesh,
    clearMeshes,
    pickPart,
    highlightPart: (role) => { if (highlight !== role) { highlight = role; render(); } },
    getMeshes: () => meshes,
    setBedPrinter: (p) => setBedPrinter(p, false),
    setShadowFootprints,
    setGridVisible: (v) => { showBedGrid = !!v; render(); },
    setClipZ: (z) => { clipZ = z === null || z === undefined ? 999.0 : Number(z); render(); },
    setFinishStyle: (s) => { finishStyle = s === "silk" ? "silk" : "matte"; render(); },
    setAutoSpin: (v) => { autoSpin = !!v; if (autoSpin) startSpinLoop(); },
    getCamera: () => ({ yaw: camYaw, pitch: camPitch, dist: camDist, target: [...camTarget] }),
    animateCameraTo,
    render,
  };
}
