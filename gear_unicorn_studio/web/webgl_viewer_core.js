/* Native WebGL2 Multi-Part Animated 3D Viewer (Zero Three.js dependency).
 * Right-handed Z-up coordinate system: +X forward, +Y left, +Z up, ground plane Z = 0.
 */
(function (global) {
  "use strict";

  const VERT_SRC = `#version 300 es
  precision highp float;
  layout(location = 0) in vec3 aPos;
  layout(location = 1) in vec3 aNorm;

  uniform mat4 uViewProj;
  uniform mat4 uModel;
  uniform mat3 uNormalMat;

  out vec3 vWorldPos;
  out vec3 vWorldNorm;

  void main() {
    vec4 wp = uModel * vec4(aPos, 1.0);
    vWorldPos = wp.xyz;
    vWorldNorm = normalize(uNormalMat * aNorm);
    gl_Position = uViewProj * wp;
  }`;

  const FRAG_SRC = `#version 300 es
  precision highp float;
  in vec3 vWorldPos;
  in vec3 vWorldNorm;

  uniform vec3 uColor;
  uniform float uAlpha;
  uniform float uHighlight;
  uniform float uRoughness;
  uniform vec3 uCamPos;
  uniform float uClipY;
  uniform int uIsFloor;
  uniform int uSceneMode; // 0=studio, 1=playground, 2=bed
  uniform float uBedSize;
  uniform float uTravelX;

  out vec4 outColor;

  float hash2(vec2 p) {
    return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453123);
  }

  void main() {
    if (uIsFloor == 0 && uClipY < 90.0 && vWorldPos.y > uClipY) {
      discard;
    }

    vec3 N = normalize(vWorldNorm);
    if (!gl_FrontFacing) N = -N;
    vec3 V = normalize(uCamPos - vWorldPos);

    if (uIsFloor == 1) {
      vec3 baseCol = uColor;
      float p = vWorldPos.x;
      float q = vWorldPos.y;
      if (uSceneMode == 1) {
        // Warm wooden plank floor + sky-blue play mat
        float plankIdx = floor(q / 38.0);
        float plankSeamY = smoothstep(0.0, 0.9, abs(fract(q / 38.0) - 0.5) * 38.0 * 2.0);
        float seamXOff = mod(plankIdx * 117.0, 220.0);
        float plankSeamX = smoothstep(0.0, 1.1, abs(fract((p + seamXOff) / 220.0) - 0.5) * 220.0 * 2.0);
        float grain = sin(p * 0.045 + sin(q * 0.19) * 1.8) * 0.5 + 0.5;
        float tone = 0.88 + 0.12 * hash2(vec2(plankIdx, floor((p + seamXOff) / 220.0)));
        vec3 wood = mix(vec3(0.56, 0.39, 0.25), vec3(0.67, 0.49, 0.33), grain) * tone;
        wood *= mix(0.76, 1.0, min(plankSeamX, plankSeamY));
        baseCol = wood;
        // Soft sky-blue play mat under track
        if (abs(p) < 340.0 && abs(q) < 120.0) {
          float edge = min(340.0 - abs(p), 120.0 - abs(q));
          float matMix = smoothstep(0.0, 3.0, edge);
          float weave = 0.97 + 0.03 * sin(p * 0.6) * sin(q * 0.6);
          vec3 matCol = vec3(0.35, 0.55, 0.72) * weave;
          if (edge < 5.0 && edge > 2.2) matCol = vec3(0.28, 0.45, 0.62);
          // Subtle track center ticks every 50mm
          float tickX = abs(fract((p + 25.0) / 50.0) - 0.5) * 50.0;
          if (abs(q) < 42.0 && tickX < 0.7) {
            matCol = mix(matCol, vec3(0.78, 0.89, 0.96), 0.32);
          }
          baseCol = mix(baseCol, matCol, matMix);
        }
      } else if (uSceneMode == 2) {
        // Print bed plate (neutral slicer-style build plate, zero fake logos)
        float halfB = uBedSize * 0.5;
        if (abs(p) <= halfB && abs(q) <= halfB) {
          baseCol = vec3(0.16, 0.175, 0.195);
          float g10 = min(abs(fract((p + halfB) / 10.0) - 0.5) * 10.0,
                          abs(fract((q + halfB) / 10.0) - 0.5) * 10.0);
          float g50 = min(abs(fract((p + halfB) / 50.0) - 0.5) * 50.0,
                          abs(fract((q + halfB) / 50.0) - 0.5) * 50.0);
          float m10 = 1.0 - smoothstep(0.0, 0.32, g10);
          float m50 = 1.0 - smoothstep(0.0, 0.55, g50);
          baseCol = mix(baseCol, vec3(0.23, 0.25, 0.28), m10 * 0.55);
          baseCol = mix(baseCol, vec3(0.32, 0.35, 0.39), m50 * 0.85);
          float border = min(halfB - abs(p), halfB - abs(q));
          if (border < 1.8) baseCol = vec3(0.82, 0.36, 0.29);
        } else {
          baseCol = vec3(0.105, 0.112, 0.125);
        }
      } else {
        // Studio dark matte floor with subtle radial fade & soft grid
        float dist = length(vWorldPos.xy);
        float grid = min(abs(fract(p / 25.0 + 0.5) - 0.5) * 25.0,
                         abs(fract(q / 25.0 + 0.5) - 0.5) * 25.0);
        float gLine = 1.0 - smoothstep(0.0, 0.45, grid);
        float fade = 1.0 - smoothstep(140.0, 520.0, dist);
        baseCol = mix(vec3(0.11, 0.12, 0.138), vec3(0.19, 0.205, 0.23), gLine * 0.42 * fade);
      }

      // Soft contact AO shadow directly under the unicorn footprint
      float sx = (p - uTravelX) / 68.0;
      float sy = q / 36.0;
      float ao = exp(-(sx * sx + sy * sy) * 1.45);
      if (uSceneMode == 2) ao = 0.0;
      float dEdge = length(vWorldPos.xy);
      float fog = clamp((dEdge - 360.0) / 560.0, 0.0, 1.0);
      vec3 fogCol = (uSceneMode == 1) ? vec3(0.15, 0.17, 0.20) : vec3(0.105, 0.112, 0.125);
      vec3 lit = baseCol * (1.0 - 0.38 * ao);
      outColor = vec4(mix(lit, fogCol, fog), 1.0);
      return;
    }

    // 3-point + hemisphere studio lighting for crisp matte PLA plastic look
    vec3 L1 = normalize(vec3(0.55, 0.72, 0.85));  // warm key
    vec3 L2 = normalize(vec3(-0.65, -0.55, 0.42)); // cool fill
    vec3 L3 = normalize(vec3(-0.35, 0.55, -0.50)); // bottom rim bounce

    float diff1 = max(dot(N, L1), 0.0);
    float diff2 = max(dot(N, L2), 0.0);
    float diff3 = max(dot(N, L3), 0.0);
    float hemi = 0.5 + 0.5 * N.z;

    vec3 H1 = normalize(L1 + V);
    float specPow = mix(46.0, 14.0, uRoughness);
    float spec1 = pow(max(dot(N, H1), 0.0), specPow) * mix(0.28, 0.10, uRoughness);
    float fresnel = pow(1.0 - max(dot(N, V), 0.0), 3.0) * 0.12;

    vec3 ambient = mix(vec3(0.22, 0.22, 0.25), vec3(0.42, 0.41, 0.39), hemi);
    vec3 lightSum = ambient
      + vec3(0.95, 0.92, 0.86) * diff1 * 0.72
      + vec3(0.62, 0.72, 0.86) * diff2 * 0.30
      + vec3(0.75, 0.73, 0.68) * diff3 * 0.16;

    vec3 col = uColor * lightSum + vec3(1.0, 0.98, 0.94) * (spec1 + fresnel);

    // Gentle highlight pulse when part is active in Build-it step or hovered
    if (uHighlight > 0.01) {
      col = mix(col, mix(uColor, vec3(1.0, 0.86, 0.56), 0.55), uHighlight * 0.55);
      col += vec3(0.18, 0.11, 0.05) * uHighlight;
    }

    // Subtle gamma lift for web sRGB comfort
    outColor = vec4(col, uAlpha);
  }`;

  function compileShader(gl, type, src) {
    const s = gl.createShader(type);
    gl.shaderSource(s, src);
    gl.compileShader(s);
    if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) {
      throw new Error("Shader compile error: " + gl.getShaderInfoLog(s));
    }
    return s;
  }

  function createProgram(gl, vs, fs) {
    const p = gl.createProgram();
    gl.attachShader(p, compileShader(gl, gl.VERTEX_SHADER, vs));
    gl.attachShader(p, compileShader(gl, gl.FRAGMENT_SHADER, fs));
    gl.linkProgram(p);
    if (!gl.getProgramParameter(p, gl.LINK_STATUS)) {
      throw new Error("Program link error: " + gl.getProgramInfoLog(p));
    }
    return p;
  }

  function mat4Identity() {
    return new Float32Array([1,0,0,0, 0,1,0,0, 0,0,1,0, 0,0,0,1]);
  }

  function mat4Mul(a, b) {
    const out = new Float32Array(16);
    for (let c = 0; c < 4; c++) {
      for (let r = 0; r < 4; r++) {
        out[c*4+r] =
          a[0*4+r]*b[c*4+0] +
          a[1*4+r]*b[c*4+1] +
          a[2*4+r]*b[c*4+2] +
          a[3*4+r]*b[c*4+3];
      }
    }
    return out;
  }

  function mat4Perspective(fovRad, aspect, near, far) {
    const f = 1.0 / Math.tan(fovRad * 0.5);
    const nf = 1.0 / (near - far);
    return new Float32Array([
      f / aspect, 0, 0, 0,
      0, f, 0, 0,
      0, 0, (far + near) * nf, -1,
      0, 0, 2 * far * near * nf, 0,
    ]);
  }

  function mat4LookAt(eye, target, up) {
    let zx = eye[0] - target[0], zy = eye[1] - target[1], zz = eye[2] - target[2];
    let zl = Math.hypot(zx, zy, zz) || 1;
    zx /= zl; zy /= zl; zz /= zl;
    let xx = up[1]*zz - up[2]*zy;
    let xy = up[2]*zx - up[0]*zz;
    let xz = up[0]*zy - up[1]*zx;
    let xl = Math.hypot(xx, xy, xz) || 1;
    xx /= xl; xy /= xl; xz /= xl;
    const yx = zy*xz - zz*xy;
    const yy = zz*xx - zx*xz;
    const yz = zx*xy - zy*xx;
    return new Float32Array([
      xx, yx, zx, 0,
      xy, yy, zy, 0,
      xz, yz, zz, 0,
      -(xx*eye[0] + xy*eye[1] + xz*eye[2]),
      -(yx*eye[0] + yy*eye[1] + yz*eye[2]),
      -(zx*eye[0] + zy*eye[1] + zz*eye[2]),
      1,
    ]);
  }

  function mat4TransformXZ(tx, ty, tz, rotXZ) {
    // Matches Python xform: x' = x*cos - z*sin + tx, y' = y + ty, z' = x*sin + z*cos + tz
    const c = Math.cos(rotXZ), s = Math.sin(rotXZ);
    return new Float32Array([
      c, 0, s, 0,
      0, 1, 0, 0,
      -s, 0, c, 0,
      tx, ty, tz, 1,
    ]);
  }

  function mat3FromRotXZ(rotXZ) {
    const c = Math.cos(rotXZ), s = Math.sin(rotXZ);
    return new Float32Array([
      c, 0, s,
      0, 1, 0,
      -s, 0, c,
    ]);
  }

  function hexToRgb(hex) {
    const s = (hex || "#cccccc").replace("#", "");
    const v = s.length === 3 ? s[0]+s[0]+s[1]+s[1]+s[2]+s[2] : s;
    return [
      parseInt(v.slice(0, 2), 16) / 255,
      parseInt(v.slice(2, 4), 16) / 255,
      parseInt(v.slice(4, 6), 16) / 255,
    ];
  }

  function decodeMeshB64(b64) {
    const bin = atob(b64);
    const bytes = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
    const dv = new DataView(bytes.buffer);
    const triCount = dv.getUint32(0, true);
    const floats = new Float32Array(bytes.buffer, 4, triCount * 3 * 6);
    return { vertCount: triCount * 3, data: floats };
  }

  function buildBoxData(dx, dy, dz, ox, oy, oz) {
    const x0 = ox - dx/2, x1 = ox + dx/2;
    const y0 = oy - dy/2, y1 = oy + dy/2;
    const z0 = oz, z1 = oz + dz;
    const faces = [
      [[x0,y0,z1],[x1,y0,z1],[x1,y1,z1],[x0,y1,z1],[0,0,1]],
      [[x0,y1,z0],[x1,y1,z0],[x1,y0,z0],[x0,y0,z0],[0,0,-1]],
      [[x0,y0,z0],[x1,y0,z0],[x1,y0,z1],[x0,y0,z1],[0,-1,0]],
      [[x1,y1,z0],[x0,y1,z0],[x0,y1,z1],[x1,y1,z1],[0,1,0]],
      [[x1,y0,z0],[x1,y1,z0],[x1,y1,z1],[x1,y0,z1],[1,0,0]],
      [[x0,y1,z0],[x0,y0,z0],[x0,y0,z1],[x0,y1,z1],[-1,0,0]],
    ];
    const out = new Float32Array(36 * 6);
    let o = 0;
    for (const [a,b,c,d,n] of faces) {
      for (const p of [a,b,c, a,c,d]) {
        out[o++]=p[0]; out[o++]=p[1]; out[o++]=p[2];
        out[o++]=n[0]; out[o++]=n[1]; out[o++]=n[2];
      }
    }
    return { vertCount: 36, data: out };
  }

  class UnicornViewer {
    constructor(canvas) {
      this.canvas = canvas;
      this.gl = canvas.getContext("webgl2", { antialias: true, alpha: false, preserveDrawingBuffer: true });
      if (!this.gl) throw new Error("需要支持 WebGL2 的浏览器");
      const gl = this.gl;
      this.prog = createProgram(gl, VERT_SRC, FRAG_SRC);
      this.u = {
        uViewProj: gl.getUniformLocation(this.prog, "uViewProj"),
        uModel: gl.getUniformLocation(this.prog, "uModel"),
        uNormalMat: gl.getUniformLocation(this.prog, "uNormalMat"),
        uColor: gl.getUniformLocation(this.prog, "uColor"),
        uAlpha: gl.getUniformLocation(this.prog, "uAlpha"),
        uHighlight: gl.getUniformLocation(this.prog, "uHighlight"),
        uRoughness: gl.getUniformLocation(this.prog, "uRoughness"),
        uCamPos: gl.getUniformLocation(this.prog, "uCamPos"),
        uClipY: gl.getUniformLocation(this.prog, "uClipY"),
        uIsFloor: gl.getUniformLocation(this.prog, "uIsFloor"),
        uSceneMode: gl.getUniformLocation(this.prog, "uSceneMode"),
        uBedSize: gl.getUniformLocation(this.prog, "uBedSize"),
        uTravelX: gl.getUniformLocation(this.prog, "uTravelX"),
      };

      // Camera spherical coords around target (right-handed Z-up)
      this.cam = {
        az: 0.92,       // hero 3/4 view showing unicorn facing +X toward right
        el: 0.28,
        dist: 245,
        target: [0, 0, 62],
      };
      this.camGoal = null;
      this.sceneMode = 0; // 0=studio, 1=playground, 2=bed
      this.bedSize = 256;
      this.clipY = 999;
      this.travelX = 0;

      this.items = [];       // [{ id, vao, vertCount, color, alpha, highlight, pos, rotXZ, visible, roughness }]
      this.props = [];       // playground wooden blocks
      this._buildStaticBuffers();
      this._bindControls();
      this.resize();
      gl.enable(gl.DEPTH_TEST);
      gl.enable(gl.BLEND);
      gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);
    }

    _makeVao(data) {
      const gl = this.gl;
      const vao = gl.createVertexArray();
      const vbo = gl.createBuffer();
      gl.bindVertexArray(vao);
      gl.bindBuffer(gl.ARRAY_BUFFER, vbo);
      gl.bufferData(gl.ARRAY_BUFFER, data, gl.STATIC_DRAW);
      gl.enableVertexAttribArray(0);
      gl.vertexAttribPointer(0, 3, gl.FLOAT, false, 24, 0);
      gl.enableVertexAttribArray(1);
      gl.vertexAttribPointer(1, 3, gl.FLOAT, false, 24, 12);
      gl.bindVertexArray(null);
      return { vao, vbo };
    }

    _buildStaticBuffers() {
      // Large floor quad at Z = 0
      const s = 900;
      const floorData = new Float32Array([
        -s,-s,0, 0,0,1,  s,-s,0, 0,0,1,  s,s,0, 0,0,1,
        -s,-s,0, 0,0,1,  s,s,0, 0,0,1,  -s,s,0, 0,0,1,
      ]);
      this.floorBuf = this._makeVao(floorData);

      // Cute wooden playground blocks (tribute to Try-it scene!)
      const blocks = [
        { dx: 24, dy: 24, dz: 24, ox: 155, oy: 74, oz: 0, color: "#D96B52" },
        { dx: 20, dy: 20, dz: 36, ox: 184, oy: 66, oz: 0, color: "#E9C46A" },
        { dx: 26, dy: 26, dz: 18, ox: -145, oy: 78, oz: 0, color: "#52B788" },
        { dx: 18, dy: 18, dz: 28, ox: -120, oy: 78, oz: 0, color: "#4D96A9" },
        { dx: 28, dy: 20, dz: 16, ox: 42, oy: -82, oz: 0, color: "#F2CC8F" },
      ];
      this.props = blocks.map((b) => {
        const mesh = buildBoxData(b.dx, b.dy, b.dz, b.ox, b.oy, b.oz);
        const buf = this._makeVao(mesh.data);
        return { vao: buf.vao, vbo: buf.vbo, vertCount: mesh.vertCount, color: hexToRgb(b.color) };
      });
    }

    _disposeItems() {
      const gl = this.gl;
      for (const it of this.items) {
        if (it.vao) gl.deleteVertexArray(it.vao);
        if (it.vbo) gl.deleteBuffer(it.vbo);
      }
      this.items = [];
    }

    setMeshes(meshList) {
      this._disposeItems();
      for (const m of meshList) {
        const dec = decodeMeshB64(m.mesh_b64);
        if (dec.vertCount === 0) continue;
        const buf = this._makeVao(dec.data);
        this.items.push({
          id: m.id || m.name,
          name: m.name || m.id,
          vao: buf.vao,
          vbo: buf.vbo,
          vertCount: dec.vertCount,
          color: hexToRgb(m.color || "#F1ECE1"),
          alpha: m.alpha !== undefined ? m.alpha : 1.0,
          highlight: 0.0,
          pos: m.pos ? m.pos.slice() : [0, 0, 0],
          rotXZ: m.rot_xz || 0.0,
          visible: true,
          roughness: m.roughness !== undefined ? m.roughness : 0.45,
        });
      }
    }

    setView(az, el, dist, target) {
      this.camGoal = { az, el, dist, target: target ? target.slice() : this.cam.target.slice() };
    }

    resize() {
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const rect = this.canvas.parentElement.getBoundingClientRect();
      const w = Math.max(100, Math.floor(rect.width * dpr));
      const h = Math.max(100, Math.floor(rect.height * dpr));
      if (this.canvas.width !== w || this.canvas.height !== h) {
        this.canvas.width = w;
        this.canvas.height = h;
      }
      this.gl.viewport(0, 0, this.canvas.width, this.canvas.height);
    }

    _bindControls() {
      let dragging = false, panMode = false, lx = 0, ly = 0;
      const el = this.canvas;
      el.addEventListener("pointerdown", (e) => {
        dragging = true;
        panMode = (e.button === 2 || e.shiftKey);
        lx = e.clientX; ly = e.clientY;
        this.camGoal = null;
        el.setPointerCapture(e.pointerId);
      });
      el.addEventListener("pointermove", (e) => {
        if (!dragging) return;
        const dx = e.clientX - lx;
        const dy = e.clientY - ly;
        lx = e.clientX; ly = e.clientY;
        if (panMode) {
          const scale = this.cam.dist * 0.0014;
          const ca = Math.cos(this.cam.az), sa = Math.sin(this.cam.az);
          // Right vector in XY for camera looking from (az)
          this.cam.target[0] -= (-sa) * dx * scale;
          this.cam.target[1] -= (ca) * dx * scale;
          this.cam.target[2] += dy * scale;
        } else {
          this.cam.az -= dx * 0.007;
          this.cam.el = Math.max(0.03, Math.min(1.48, this.cam.el + dy * 0.0065));
        }
      });
      const endDrag = () => { dragging = false; };
      el.addEventListener("pointerup", endDrag);
      el.addEventListener("pointercancel", endDrag);
      el.addEventListener("contextmenu", (e) => e.preventDefault());
      el.addEventListener("wheel", (e) => {
        e.preventDefault();
        this.camGoal = null;
        const factor = Math.exp(e.deltaY * 0.001);
        this.cam.dist = Math.max(70, Math.min(680, this.cam.dist * factor));
      }, { passive: false });
    }

    render() {
      const gl = this.gl;
      if (this.camGoal) {
        const k = 0.14;
        this.cam.az += (this.camGoal.az - this.cam.az) * k;
        this.cam.el += (this.camGoal.el - this.cam.el) * k;
        this.cam.dist += (this.camGoal.dist - this.cam.dist) * k;
        for (let i = 0; i < 3; i++) this.cam.target[i] += (this.camGoal.target[i] - this.cam.target[i]) * k;
        if (Math.abs(this.camGoal.dist - this.cam.dist) < 0.3 && Math.abs(this.camGoal.az - this.cam.az) < 0.005) {
          this.camGoal = null;
        }
      }

      const bg = this.sceneMode === 1 ? [0.14, 0.16, 0.19] : [0.105, 0.112, 0.125];
      gl.clearColor(bg[0], bg[1], bg[2], 1.0);
      gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
      gl.useProgram(this.prog);

      const ce = Math.cos(this.cam.el), se = Math.sin(this.cam.el);
      const ca = Math.cos(this.cam.az), sa = Math.sin(this.cam.az);
      const eye = [
        this.cam.target[0] + this.cam.dist * ce * Math.cos(this.cam.az + Math.PI * 0.5),
        this.cam.target[1] - this.cam.dist * ce * Math.sin(this.cam.az + Math.PI * 0.5),
        this.cam.target[2] + this.cam.dist * se,
      ];
      // Clean standard spherical orbit around target:
      eye[0] = this.cam.target[0] + this.cam.dist * ce * Math.sin(this.cam.az);
      eye[1] = this.cam.target[1] - this.cam.dist * ce * Math.cos(this.cam.az);
      eye[2] = this.cam.target[2] + this.cam.dist * se;

      const aspect = this.canvas.width / Math.max(1, this.canvas.height);
      const proj = mat4Perspective(Math.PI / 4.2, aspect, 2.0, 2000.0);
      const view = mat4LookAt(eye, this.cam.target, [0, 0, 1]);
      const vp = mat4Mul(proj, view);

      gl.uniformMatrix4fv(this.u.uViewProj, false, vp);
      gl.uniform3fv(this.u.uCamPos, eye);
      gl.uniform1f(this.u.uClipY, this.clipY);
      gl.uniform1i(this.u.uSceneMode, this.sceneMode);
      gl.uniform1f(this.u.uBedSize, this.bedSize);
      gl.uniform1f(this.u.uTravelX, this.travelX);

      // Draw floor
      gl.uniform1i(this.u.uIsFloor, 1);
      gl.uniformMatrix4fv(this.u.uModel, false, mat4Identity());
      gl.uniformMatrix3fv(this.u.uNormalMat, false, mat3FromRotXZ(0));
      gl.uniform1f(this.u.uAlpha, 1.0);
      gl.uniform1f(this.u.uHighlight, 0.0);
      gl.bindVertexArray(this.floorBuf.vao);
      gl.drawArrays(gl.TRIANGLES, 0, 6);

      // Draw wooden playground blocks in Try-it mode
      gl.uniform1i(this.u.uIsFloor, 0);
      if (this.sceneMode === 1) {
        const savedClip = this.clipY;
        gl.uniform1f(this.u.uClipY, 999);
        gl.uniform1f(this.u.uRoughness, 0.72);
        for (const p of this.props) {
          gl.uniform3fv(this.u.uColor, p.color);
          gl.bindVertexArray(p.vao);
          gl.drawArrays(gl.TRIANGLES, 0, p.vertCount);
        }
        gl.uniform1f(this.u.uClipY, savedClip);
      }

      // Pass 1: opaque items
      const trans = [];
      gl.depthMask(true);
      for (const it of this.items) {
        if (!it.visible || it.alpha <= 0.01) continue;
        if (it.alpha < 0.99) {
          trans.push(it);
          continue;
        }
        this._drawItem(it);
      }

      // Pass 2: transparent / ghosted items
      if (trans.length > 0) {
        gl.depthMask(false);
        for (const it of trans) this._drawItem(it);
        gl.depthMask(true);
      }
      gl.bindVertexArray(null);
    }

    _drawItem(it) {
      const gl = this.gl;
      const m = mat4TransformXZ(it.pos[0], it.pos[1], it.pos[2], it.rotXZ);
      const nm = mat3FromRotXZ(it.rotXZ);
      gl.uniformMatrix4fv(this.u.uModel, false, m);
      gl.uniformMatrix3fv(this.u.uNormalMat, false, nm);
      gl.uniform3fv(this.u.uColor, it.color);
      gl.uniform1f(this.u.uAlpha, it.alpha);
      gl.uniform1f(this.u.uHighlight, it.highlight);
      gl.uniform1f(this.u.uRoughness, it.roughness);
      gl.bindVertexArray(it.vao);
      gl.drawArrays(gl.TRIANGLES, 0, it.vertCount);
    }
  }

  global.UnicornViewer = UnicornViewer;
})(window);
