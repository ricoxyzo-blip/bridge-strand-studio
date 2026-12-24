/**
 * Reusable WebGL2 Studio Viewport Core (extracted from bridge_strand_studio).
 * Zero dependencies (no Three.js needed):
 * - Three-point neutral studio Blinn-Phong + Fresnel rim lighting with soft roll-off
 * - 180x180mm (A1 mini) & 256x256mm (CC2 / Standard) print-bed reference frames + XY axes
 * - Translucent Z-slice preview plane synced with slice slider
 * - Smooth cubic-eased orbit camera presets + desktop mouse & mobile touch pinch-zoom
 * - Zero-copy Float32 binary mesh loader matching pack_mesh_binary() (<uint32 tris> + interleaved pos/norm)
 */

export function createStudioViewer(canvas, options = {}) {
  const gl = canvas.getContext("webgl2", { antialias: true, alpha: false, preserveDrawingBuffer: false });
  if (!gl) throw new Error("WebGL2 is required for 3D preview");

  const clearColor = options.clearColor || [0.210, 0.195, 0.180, 1.0];
  const onCameraChange = options.onCameraChange || null;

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
out vec4 fragColor;
void main() {
  vec3 n = normalize(vNorm);
  vec3 v = normalize(uEyePos - vPos);
  if (!gl_FrontFacing) n = -n;

  float hemi = n.z * 0.5 + 0.5;
  vec3 ambient = mix(vec3(0.18, 0.18, 0.18), vec3(0.32, 0.33, 0.36), hemi);

  vec3 lKey = normalize(vec3(0.55, 0.72, 0.86));
  float diffKey = max(dot(n, lKey), 0.0);
  vec3 hKey = normalize(lKey + v);
  float specKey = pow(max(dot(n, hKey), 0.0), uShininess) * uSpecStrength;
  vec3 keyCol = vec3(1.00, 0.99, 0.97);

  vec3 lFill = normalize(vec3(-0.78, 0.36, 0.32));
  float diffFill = max(dot(n, lFill), 0.0);
  vec3 fillCol = vec3(0.84, 0.86, 0.90);

  vec3 lRim = normalize(vec3(-0.46, -0.82, 0.56));
  float diffRim = max(dot(n, lRim), 0.0);
  float fresnel = pow(1.0 - max(dot(n, v), 0.0), 3.0);
  vec3 rimCol = vec3(0.82, 0.85, 0.90);

  vec3 diffuse = ambient + keyCol * (diffKey * 0.74) + fillCol * (diffFill * 0.28) + rimCol * (diffRim * 0.24);
  vec3 spec = keyCol * specKey + rimCol * (fresnel * uRimStrength);
  vec3 col = uColor * diffuse + spec;
  col = col / (vec3(1.0) + col * 0.18) * 1.15;
  fragColor = vec4(clamp(col, 0.0, 1.0), uAlpha);
}`;

  const GRID_VS = `#version 300 es
layout(location=0) in vec3 aPos;
uniform mat4 uMVP;
void main() { gl_Position = uMVP * vec4(aPos, 1.0); }`;

  const GRID_FS = `#version 300 es
precision mediump float;
uniform vec4 uColor;
out vec4 fragColor;
void main() { fragColor = uColor; }`;

  function compileProg(vs, fs) {
    const s1 = gl.createShader(gl.VERTEX_SHADER);
    gl.shaderSource(s1, vs);
    gl.compileShader(s1);
    if (!gl.getShaderParameter(s1, gl.COMPILE_STATUS)) throw new Error("VS: " + gl.getShaderInfoLog(s1));
    const s2 = gl.createShader(gl.FRAGMENT_SHADER);
    gl.shaderSource(s2, fs);
    gl.compileShader(s2);
    if (!gl.getShaderParameter(s2, gl.COMPILE_STATUS)) throw new Error("FS: " + gl.getShaderInfoLog(s2));
    const p = gl.createProgram();
    gl.attachShader(p, s1);
    gl.attachShader(p, s2);
    gl.linkProgram(p);
    if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error("Link: " + gl.getProgramInfoLog(p));
    return p;
  }

  const progMesh = compileProg(VS_SRC, FS_SRC);
  const progGrid = compileProg(GRID_VS, GRID_FS);

  const meshLocs = {
    uMVP: gl.getUniformLocation(progMesh, "uMVP"),
    uColor: gl.getUniformLocation(progMesh, "uColor"),
    uAlpha: gl.getUniformLocation(progMesh, "uAlpha"),
    uEyePos: gl.getUniformLocation(progMesh, "uEyePos"),
    uSpecStrength: gl.getUniformLocation(progMesh, "uSpecStrength"),
    uShininess: gl.getUniformLocation(progMesh, "uShininess"),
    uRimStrength: gl.getUniformLocation(progMesh, "uRimStrength"),
  };
  const gridLocs = {
    uMVP: gl.getUniformLocation(progGrid, "uMVP"),
    uColor: gl.getUniformLocation(progGrid, "uColor"),
  };

  function makeStaticLineLayer(coords, color) {
    const vbo = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, vbo);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(coords), gl.STATIC_DRAW);
    return { vbo, count: coords.length / 3, color, mode: gl.LINES };
  }

  function makePlateOutlineCoords(half, z, cornerTick) {
    const c = [
      -half, -half, z,  half, -half, z,
       half, -half, z,  half,  half, z,
       half,  half, z, -half,  half, z,
      -half,  half, z, -half, -half, z,
    ];
    const t = cornerTick;
    const i = half - 2.2;
    c.push(
      -i, -i, z, -i + t, -i, z,  -i, -i, z, -i, -i + t, z,
       i, -i, z,  i - t, -i, z,   i, -i, z,  i, -i + t, z,
       i,  i, z,  i - t,  i, z,   i,  i, z,  i,  i - t, z,
      -i,  i, z, -i + t,  i, z,  -i,  i, z, -i,  i - t, z
    );
    return c;
  }

  const minor = [], major = [], half = 128;
  for (let i = -120; i <= 120; i += 10) {
    const arr = (i % 50 === 0) ? major : minor;
    arr.push(i, -half, 0, i, half, 0, -half, i, 0, half, i, 0);
  }
  const gridLayers = [
    makeStaticLineLayer(minor, [0.22, 0.24, 0.27, 0.42]),
    makeStaticLineLayer(major, [0.32, 0.34, 0.38, 0.62]),
    makeStaticLineLayer(makePlateOutlineCoords(90, 0.06, 10), [0.35, 0.62, 0.49, 0.78]),
    makeStaticLineLayer(makePlateOutlineCoords(128, 0.06, 12), [0.37, 0.55, 0.74, 0.74]),
    makeStaticLineLayer([0, 0, 0.14, 38, 0, 0.14, 38, 0, 0.14, 34, 2, 0.14, 38, 0, 0.14, 34, -2, 0.14], [0.78, 0.34, 0.30, 0.85]),
    makeStaticLineLayer([0, 0, 0.14, 0, 38, 0.14, 0, 38, 0.14, 2, 34, 0.14, 0, 38, 0.14, -2, 34, 0.14], [0.35, 0.65, 0.45, 0.85]),
  ];
  const slicePlaneQuadVbo = gl.createBuffer();
  const slicePlaneLineVbo = gl.createBuffer();

  // Minimal 4x4 matrix math (column-major)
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
      x[0], y[0], z[0], 0,
      x[1], y[1], z[1], 0,
      x[2], y[2], z[2], 0,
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

  let camYaw = -0.65;
  let camPitch = 0.42;
  let camDist = 220;
  let camTarget = [0, 0, 40];
  let camAnimRaf = null;
  let showBedGrid = true;
  let slicePlane = null; // { z, bounds: { min: [x,y,z], max: [x,y,z] } }
  let meshes = []; // [{ name, vbo, count, color, material, visible, translucent }]

  function cancelAnim() {
    if (camAnimRaf !== null) { cancelAnimationFrame(camAnimRaf); camAnimRaf = null; }
  }

  function animateCameraTo(targetYaw, targetPitch, targetDist, targetCenter, durationMs = 340) {
    cancelAnim();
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
    const existing = meshes.find(m => m.name === name);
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
      name,
      vbo,
      count: triCount * 3,
      color: meta.color || [0.82, 0.84, 0.88],
      material: meta.material || { spec: 0.25, shine: 32, rim: 0.12, alpha: 1.0 },
      visible: meta.visible !== undefined ? meta.visible : true,
      translucent: !!(meta.material && meta.material.alpha < 0.99),
    };
    meshes.push(entry);
    return entry;
  }

  function clearMeshes() {
    for (const m of meshes) gl.deleteBuffer(m.vbo);
    meshes = [];
  }

  function render() {
    const dpr = window.devicePixelRatio || 1;
    const w = canvas.clientWidth, h = canvas.clientHeight;
    if (w <= 0 || h <= 0) return;
    if (canvas.width !== Math.floor(w * dpr) || canvas.height !== Math.floor(h * dpr)) {
      canvas.width = Math.floor(w * dpr);
      canvas.height = Math.floor(h * dpr);
    }
    gl.viewport(0, 0, canvas.width, canvas.height);
    gl.clearColor(clearColor[0], clearColor[1], clearColor[2], clearColor[3]);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    gl.enable(gl.DEPTH_TEST);
    gl.depthMask(true);
    gl.enable(gl.BLEND);
    gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);

    const eye = [
      camTarget[0] + camDist * Math.cos(camPitch) * Math.sin(camYaw),
      camTarget[1] - camDist * Math.cos(camPitch) * Math.cos(camYaw),
      camTarget[2] + camDist * Math.sin(camPitch),
    ];
    const proj = mat4Persp(Math.PI / 4, canvas.width / Math.max(1, canvas.height), 0.5, 2200);
    const view = mat4LookAt(eye, camTarget, [0, 0, 1]);
    const mvp = mat4Mul(proj, view);

    if (showBedGrid) {
      gl.useProgram(progGrid);
      gl.uniformMatrix4fv(gridLocs.uMVP, false, mvp);
      gl.enableVertexAttribArray(0);
      gl.disableVertexAttribArray(1);
      for (const layer of gridLayers) {
        gl.uniform4fv(gridLocs.uColor, layer.color);
        gl.bindBuffer(gl.ARRAY_BUFFER, layer.vbo);
        gl.vertexAttribPointer(0, 3, gl.FLOAT, false, 0, 0);
        gl.drawArrays(layer.mode, 0, layer.count);
      }
    }

    gl.useProgram(progMesh);
    gl.uniformMatrix4fv(meshLocs.uMVP, false, mvp);
    gl.uniform3fv(meshLocs.uEyePos, eye);

    const sorted = [...meshes].sort((a, b) => (a.translucent ? 1 : 0) - (b.translucent ? 1 : 0));
    for (const m of sorted) {
      if (!m.count || !m.visible) continue;
      const mat = m.material;
      gl.depthMask(mat.alpha >= 0.99);
      gl.uniform3fv(meshLocs.uColor, m.color);
      gl.uniform1f(meshLocs.uAlpha, mat.alpha);
      gl.uniform1f(meshLocs.uSpecStrength, mat.spec);
      gl.uniform1f(meshLocs.uShininess, mat.shine);
      gl.uniform1f(meshLocs.uRimStrength, mat.rim);
      gl.bindBuffer(gl.ARRAY_BUFFER, m.vbo);
      gl.enableVertexAttribArray(0);
      gl.vertexAttribPointer(0, 3, gl.FLOAT, false, 24, 0);
      gl.enableVertexAttribArray(1);
      gl.vertexAttribPointer(1, 3, gl.FLOAT, false, 24, 12);
      gl.drawArrays(gl.TRIANGLES, 0, m.count);
    }
    gl.depthMask(true);

    if (slicePlane && slicePlane.bounds) {
      const pad = 8.0;
      const x0 = slicePlane.bounds.min[0] - pad, x1 = slicePlane.bounds.max[0] + pad;
      const y0 = slicePlane.bounds.min[1] - pad, y1 = slicePlane.bounds.max[1] + pad;
      const z = slicePlane.z;
      const quad = new Float32Array([x0, y0, z, x1, y0, z, x1, y1, z, x0, y0, z, x1, y1, z, x0, y1, z]);
      const border = new Float32Array([x0, y0, z, x1, y0, z, x1, y1, z, x0, y1, z]);
      gl.useProgram(progGrid);
      gl.uniformMatrix4fv(gridLocs.uMVP, false, mvp);
      gl.depthMask(false);
      gl.enableVertexAttribArray(0);
      gl.disableVertexAttribArray(1);
      gl.bindBuffer(gl.ARRAY_BUFFER, slicePlaneQuadVbo);
      gl.bufferData(gl.ARRAY_BUFFER, quad, gl.DYNAMIC_DRAW);
      gl.vertexAttribPointer(0, 3, gl.FLOAT, false, 0, 0);
      gl.uniform4f(gridLocs.uColor, 0.78, 0.34, 0.25, 0.12);
      gl.drawArrays(gl.TRIANGLES, 0, 6);
      gl.bindBuffer(gl.ARRAY_BUFFER, slicePlaneLineVbo);
      gl.bufferData(gl.ARRAY_BUFFER, border, gl.DYNAMIC_DRAW);
      gl.vertexAttribPointer(0, 3, gl.FLOAT, false, 0, 0);
      gl.uniform4f(gridLocs.uColor, 0.85, 0.42, 0.32, 0.82);
      gl.drawArrays(gl.LINE_LOOP, 0, 4);
      gl.depthMask(true);
    }
    if (onCameraChange) onCameraChange({ yaw: camYaw, pitch: camPitch, dist: camDist, target: [...camTarget] });
  }

  // Orbit + pan + pinch-zoom controls
  let dragging = false, dragBtn = 0, lastX = 0, lastY = 0;
  let touchMode = null, touchLastDist = 0;

  canvas.addEventListener("mousedown", (e) => { cancelAnim(); dragging = true; dragBtn = e.button; lastX = e.clientX; lastY = e.clientY; });
  window.addEventListener("mouseup", () => { dragging = false; });
  window.addEventListener("mousemove", (e) => {
    if (!dragging) return;
    const dx = e.clientX - lastX, dy = e.clientY - lastY;
    lastX = e.clientX; lastY = e.clientY;
    if (dragBtn === 0) {
      camYaw -= dx * 0.008;
      camPitch = Math.max(-1.45, Math.min(1.45, camPitch + dy * 0.008));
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
    camDist = Math.max(40, Math.min(650, camDist * (1 + e.deltaY * 0.001)));
    render();
  }, { passive: false });
  canvas.addEventListener("touchstart", (e) => {
    cancelAnim();
    if (e.touches.length === 1) {
      touchMode = "orbit";
      lastX = e.touches[0].clientX; lastY = e.touches[0].clientY;
    } else if (e.touches.length === 2) {
      touchMode = "pinch";
      touchLastDist = Math.hypot(e.touches[0].clientX - e.touches[1].clientX, e.touches[0].clientY - e.touches[1].clientY);
    }
  }, { passive: true });
  canvas.addEventListener("touchmove", (e) => {
    e.preventDefault();
    if (touchMode === "orbit" && e.touches.length === 1) {
      const dx = e.touches[0].clientX - lastX, dy = e.touches[0].clientY - lastY;
      lastX = e.touches[0].clientX; lastY = e.touches[0].clientY;
      camYaw -= dx * 0.009;
      camPitch = Math.max(-1.45, Math.min(1.45, camPitch + dy * 0.009));
      render();
    } else if (touchMode === "pinch" && e.touches.length === 2) {
      const d = Math.hypot(e.touches[0].clientX - e.touches[1].clientX, e.touches[0].clientY - e.touches[1].clientY);
      if (touchLastDist > 0) {
        camDist = Math.max(40, Math.min(650, camDist * (touchLastDist / Math.max(10, d))));
        render();
      }
      touchLastDist = d;
    }
  }, { passive: false });
  canvas.addEventListener("touchend", () => { touchMode = null; });
  window.addEventListener("resize", render);

  return {
    gl,
    setMesh,
    clearMeshes,
    getMeshes: () => meshes,
    setGridVisible: (v) => { showBedGrid = !!v; render(); },
    setSlicePlane: (z, bounds) => { slicePlane = z === null ? null : { z, bounds }; render(); },
    animateCameraTo,
    render,
  };
}
