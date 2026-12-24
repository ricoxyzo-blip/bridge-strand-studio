/* Dual-mode backend adapter for Gear Unicorn Studio.
 * - Local Python server mode (http://127.0.0.1:8790/ -> /api/health returns 200)
 * - Static GitHub Pages WASM mode (Pyodide v0.29.3 Worker -> zero server required!)
 */
(function (global) {
  "use strict";

  let mode = null; // "server" | "wasm"
  let modePromise = null;
  let worker = null;
  let msgId = 0;
  const pending = new Map();
  let progressCb = null;

  function setProgressCallback(cb) {
    progressCb = cb;
  }

  function ensureWorker() {
    if (worker) return worker;
    worker = new Worker("./py_worker.js");
    worker.onmessage = (e) => {
      const data = e.data || {};
      if (data.type === "progress") {
        if (progressCb) progressCb(data.message, data.percent);
        return;
      }
      const entry = pending.get(data.id);
      if (!entry) return;
      pending.delete(data.id);
      if (data.ok) entry.resolve(data.result);
      else entry.reject(new Error(data.error || "WASM 调用失败"));
    };
    worker.onerror = (err) => {
      for (const entry of pending.values()) {
        entry.reject(new Error(err.message || "WASM Worker 异常"));
      }
      pending.clear();
    };
    return worker;
  }

  function callWorker(action, payload) {
    return new Promise((resolve, reject) => {
      const id = ++msgId;
      pending.set(id, { resolve, reject });
      ensureWorker().postMessage({ id, action, payload });
    });
  }

  function base64ToBlob(b64, mime) {
    const bin = atob(b64);
    const bytes = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
    return new Blob([bytes], { type: mime });
  }

  async function detectMode() {
    if (mode) return mode;
    if (modePromise) return modePromise;
    modePromise = (async () => {
      const host = location.hostname || "";
      const isStaticHost =
        location.protocol === "file:" ||
        host.endsWith("github.io") ||
        host.endsWith("pages.dev") ||
        host.endsWith("vercel.app") ||
        host.endsWith("netlify.app");
      if (isStaticHost) {
        mode = "wasm";
        return mode;
      }
      const ctrl = new AbortController();
      const t = setTimeout(() => ctrl.abort(), 900);
      try {
        const res = await fetch("/api/health", { cache: "no-store", signal: ctrl.signal });
        if (res.ok) {
          const j = await res.json().catch(() => ({}));
          if (j && j.tool === "gear_unicorn_studio") {
            mode = "server";
            return mode;
          }
        }
      } catch (_) {}
      finally { clearTimeout(t); }
      mode = "wasm";
      return mode;
    })();
    return modePromise;
  }

  async function generate(params) {
    const m = await detectMode();
    if (m === "server") {
      const res = await fetch("/api/generate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ params }),
      });
      if (!res.ok) throw new Error(await res.text());
      return res.json();
    }
    return callWorker("generate", { params });
  }

  async function export3mf(params, plateIndex) {
    const m = await detectMode();
    if (m === "server") {
      const res = await fetch("/api/export_3mf", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ params, plate_index: plateIndex }),
      });
      if (!res.ok) throw new Error("导出失败");
      const blob = await res.blob();
      const cd = res.headers.get("Content-Disposition") || "";
      const match = cd.match(/filename="([^"]+)"/);
      const filename = match ? match[1] : (plateIndex ? `GearUnicorn_Plate${plateIndex}.3mf` : "GearUnicorn_AllPlates.3mf");
      return { blob, filename };
    }
    const out = await callWorker("export_3mf", { params, plate_index: plateIndex });
    return {
      blob: base64ToBlob(out.bytes_b64, "application/vnd.ms-package.3dmanufacturing-3dmodel+xml"),
      filename: out.filename,
    };
  }

  async function importRecipe(arrayBuffer) {
    const m = await detectMode();
    if (m === "server") {
      const res = await fetch("/api/import_recipe", { method: "POST", body: arrayBuffer });
      if (!res.ok) throw new Error((await res.json()).error || "导入失败");
      return res.json();
    }
    return callWorker("import_recipe", { bytes: arrayBuffer });
  }

  global.UnicornBackend = {
    detectMode,
    setProgressCallback,
    generate,
    export3mf,
    importRecipe,
  };
})(window);
