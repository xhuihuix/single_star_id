export async function reqJson(url, options = {}) {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const err = await res.json();
      if (err && err.detail) detail = err.detail;
    } catch (_) {}
    throw new Error(detail);
  }
  return res.json();
}

export const api = {
  getState: () => reqJson("/api/state"),
  openFramePath: (path) => reqJson("/api/frame/open", { method: "POST", body: JSON.stringify({ path }) }),
  uploadFrame: async (file) => {
    const fd = new FormData();
    fd.append("file", file);
    const res = await fetch("/api/frame/upload", { method: "POST", body: fd });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.detail || `HTTP ${res.status}`);
    }
    return res.json();
  },
  getHistogram: (frameId) => reqJson(`/api/frame/${frameId}/histogram`),
  getPixel: (frameId, x, y, options = {}) => reqJson(`/api/frame/${frameId}/pixel?x=${encodeURIComponent(x)}&y=${encodeURIComponent(y)}`, options),
  updateConfig: (payload) => reqJson("/api/config", { method: "POST", body: JSON.stringify(payload) }),
  loadCatalog: (payload) => reqJson("/api/catalog/load", { method: "POST", body: JSON.stringify(payload) }),
  detect: (payload = null) => reqJson("/api/detect", { method: "POST", body: payload ? JSON.stringify(payload) : null }),
  updateStarState: (payload) => reqJson("/api/stars/state", { method: "POST", body: JSON.stringify(payload) }),
  identify: (payload = null) => reqJson("/api/identify", { method: "POST", body: payload ? JSON.stringify(payload) : null }),
  startWatch: (folder) => reqJson("/api/watch/start", { method: "POST", body: JSON.stringify({ folder }) }),
  stopWatch: () => reqJson("/api/watch/stop", { method: "POST", body: "{}" }),
  exportPreset: () => reqJson("/api/presets/export"),
  importPreset: (data) => reqJson("/api/presets/import", { method: "POST", body: JSON.stringify(data) }),
};

export function connectEventsSocket(onEvent, onStatusChange) {
  let ws = null;
  let closed = false;

  function connect() {
    if (closed) return;
    const proto = location.protocol === "https:" ? "wss:" : "ws:";
    ws = new WebSocket(`${proto}//${location.host}/ws/events`);
    ws.onopen = () => onStatusChange(true);
    ws.onmessage = (ev) => {
      try {
        onEvent(JSON.parse(ev.data));
      } catch (_) {}
    };
    ws.onclose = () => {
      onStatusChange(false);
      if (!closed) setTimeout(connect, 1500);
    };
    ws.onerror = () => ws.close();
  }

  connect();
  return () => {
    closed = true;
    if (ws) ws.close();
  };
}
