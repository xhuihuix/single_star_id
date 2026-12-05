/**
 * SingleStarID 后端 REST API 与 WebSocket 通信封装。
 * 与 src/single_star_id/server/app.py 契约保持一一对应。
 */

async function requestJson(url, options = {}) {
  const res = await fetch(url, {
    headers: {
      ...(options.body instanceof FormData ? {} : { "Content-Type": "application/json" }),
      ...(options.headers || {}),
    },
    ...options,
  });

  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const data = await res.json();
      detail = data.detail || data.message || detail;
    } catch {
      const text = await res.text().catch(() => "");
      if (text) detail = text;
    }
    throw new Error(detail);
  }

  const contentType = res.headers.get("content-type") || "";
  if (contentType.includes("application/json")) {
    return res.json();
  }
  return res.text();
}

export const api = {
  getState: () => requestJson("/api/state"),
  getCatalogLibrary: () => requestJson("/api/catalog/library"),

  openFramePath: (path) =>
    requestJson("/api/frame/open", {
      method: "POST",
      body: JSON.stringify({ path }),
    }),

  uploadFrameFile: (file) => {
    const fd = new FormData();
    fd.append("file", file);
    return requestJson("/api/frame/upload", {
      method: "POST",
      body: fd,
    });
  },

  previewUrl: (frameId, loPct = 2.0, hiPct = 99.8, cacheBust = Date.now()) =>
    `/api/frame/${frameId}/preview.png?lo_pct=${loPct}&hi_pct=${hiPct}&_=${cacheBust}`,

  getHistogram: (frameId, bins = 128) =>
    requestJson(`/api/frame/${frameId}/histogram?bins=${bins}`),

  getPixel: (frameId, x, y, signal) =>
    requestJson(`/api/frame/${frameId}/pixel?x=${encodeURIComponent(x)}&y=${encodeURIComponent(y)}`, {
      signal,
    }),

  updateConfig: (payload) =>
    requestJson("/api/config", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  loadCatalog: (payload) =>
    requestJson("/api/catalog/load", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  detect: (payload = null) =>
    requestJson("/api/detect", {
      method: "POST",
      body: payload ? JSON.stringify(payload) : null,
    }),

  updateStarState: (payload) =>
    requestJson("/api/stars/state", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  identify: (payload = null) =>
    requestJson("/api/identify", {
      method: "POST",
      body: payload ? JSON.stringify(payload) : null,
    }),

  startWatch: (folder, skipExisting = true) =>
    requestJson("/api/watch/start", {
      method: "POST",
      body: JSON.stringify({ folder, skip_existing: skipExisting }),
    }),

  stopWatch: () =>
    requestJson("/api/watch/stop", {
      method: "POST",
    }),

  setWatchLocked: (locked) =>
    requestJson("/api/watch/lock", { method: "POST", body: JSON.stringify({ locked }) }),

  loadLatestWatchFrame: () =>
    requestJson("/api/watch/latest", { method: "POST" }),

  pickFolder: () =>
    requestJson("/api/system/pick_folder", {
      method: "POST",
    }),

  exportPreset: () => requestJson("/api/presets/export"),

  importPreset: (payload) =>
    requestJson("/api/presets/import", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
};

export function connectEventsSocket({ onEvent, onStatusChange }) {
  let ws = null;
  let closed = false;
  let retryTimer = null;

  function connect() {
    if (closed) return;
    const proto = location.protocol === "https:" ? "wss:" : "ws:";
    const url = `${proto}//${location.host}/ws/events`;
    onStatusChange?.("connecting");
    ws = new WebSocket(url);

    ws.onopen = () => onStatusChange?.("connected");
    ws.onmessage = (ev) => {
      try {
        onEvent?.(JSON.parse(ev.data));
      } catch {
        // 忽略格式异常的心跳或非 JSON 消息
      }
    };
    ws.onclose = () => {
      onStatusChange?.("disconnected");
      if (!closed) {
        retryTimer = setTimeout(connect, 2000);
      }
    };
    ws.onerror = () => {
      ws?.close();
    };
  }

  connect();
  return () => {
    closed = true;
    clearTimeout(retryTimer);
    ws?.close();
  };
}
