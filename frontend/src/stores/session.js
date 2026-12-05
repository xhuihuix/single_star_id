import { reactive } from "vue";
import { api, connectEventsSocket } from "../api/client.js";

const RECENT_FOLDERS_KEY = "ssid_recent_watch_folders_v2";
const NIGHT_RED_KEY = "ssid_night_red_mode_v2";

function loadRecentFolders() {
  try {
    const raw = localStorage.getItem(RECENT_FOLDERS_KEY);
    return Array.isArray(JSON.parse(raw)) ? JSON.parse(raw) : [];
  } catch {
    return [];
  }
}

function saveRecentFolder(folder) {
  if (!folder) return;
  const next = [folder, ...loadRecentFolders().filter((f) => f !== folder)].slice(0, 5);
  localStorage.setItem(RECENT_FOLDERS_KEY, JSON.stringify(next));
  store.ui.recentFolders = next;
}

export const store = reactive({
  state: null,
  catalogLibrary: { catalogs: [], indexes: [] },
  histogram: null,
  wsStatus: "connecting", // connecting | connected | disconnected

  ui: {
    clickMode: "browse", // browse | roi | exclude | pin
    nightRedMode: localStorage.getItem(NIGHT_RED_KEY) === "1",
    recentFolders: loadRecentFolders(),

    stretch: {
      loPct: 2.0,
      hiPct: 99.8,
    },
    previewRevisionKey: 0,

    selectedStarIdx: null,
    focusRequest: null, // { x, y, ts }

    pixelReadout: null,
    zoomPercent: 100,

    drawers: {
      setup: false,
      results: false,
      watchPopover: false,
      histogramPopover: false,
      layersPopover: false,
    },

    busy: {
      active: false,
      text: "处理中…",
    },

    toast: {
      visible: false,
      message: "",
      isError: false,
    },
  },
});

let toastTimer = null;
let disconnectWs = null;
let lastFrameKey = "";

export function showToast(message, isError = false) {
  store.ui.toast.message = message;
  store.ui.toast.isError = isError;
  store.ui.toast.visible = true;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    store.ui.toast.visible = false;
  }, 3000);
}

export function setBusy(active, text = "处理中…") {
  store.ui.busy.active = active;
  store.ui.busy.text = text;
}

export function toggleNightRedMode() {
  store.ui.nightRedMode = !store.ui.nightRedMode;
  localStorage.setItem(NIGHT_RED_KEY, store.ui.nightRedMode ? "1" : "0");
  document.documentElement.setAttribute(
    "data-theme",
    store.ui.nightRedMode ? "night-red" : "oled-dark"
  );
}

export function applyBackendState(nextState) {
  store.state = nextState;
  if (nextState?.catalog_library) store.catalogLibrary = nextState.catalog_library;
  const f = nextState?.frame;
  const key = f ? `${f.frame_id}:${f.revision}` : "";
  if (key && key !== lastFrameKey) {
    lastFrameKey = key;
    store.ui.previewRevisionKey += 1;
    store.ui.selectedStarIdx = null;
    store.ui.pixelReadout = null;
    store.histogram = null;
    api
      .getHistogram(f.frame_id)
      .then((h) => {
        if (key === lastFrameKey) store.histogram = h;
      })
      .catch(() => {});
  } else if (!key) {
    lastFrameKey = "";
    store.histogram = null;
  }
}

export async function initSession() {
  document.documentElement.setAttribute(
    "data-theme",
    store.ui.nightRedMode ? "night-red" : "oled-dark"
  );

  try {
    const s = await api.getState();
    applyBackendState(s);
  } catch (err) {
    showToast(`初始化失败: ${err.message}`, true);
  }

  disconnectWs?.();
  disconnectWs = connectEventsSocket({
    onStatusChange: (status) => {
      store.wsStatus = status;
    },
    onEvent: (ev) => {
      if (ev.type === "watch_frame" && ev.state) {
        applyBackendState(ev.state);
        showToast(`已自动载入新帧: ${ev.state.frame?.source_name || ""}`);
      } else if (ev.type === "watch_pending" && store.state?.watch?.locked) {
        store.state.watch.pending = true;
        showToast("相机已传回新图，可从顶栏切换");
      } else if (ev.type === "watch_error") {
        showToast(`热文件夹监听异常: ${ev.error || "未知错误"}`, true);
      }
    },
  });
}

export async function applyPendingWatchFrame() {
  try {
    applyBackendState(await api.loadLatestWatchFrame());
  } catch (err) {
    showToast(err.message, true);
  }
}

export async function toggleWatchLock() {
  try {
    applyBackendState(await api.setWatchLocked(!store.state?.watch?.locked));
  } catch (err) {
    showToast(err.message, true);
  }
}

export async function openLocalFile(file) {
  if (!file) return;
  setBusy(true, `正在导入 ${file.name}…`);
  try {
    const next = await api.uploadFrameFile(file);
    applyBackendState(next);
    showToast(`已加载 ${file.name}`);
  } catch (err) {
    showToast(err.message, true);
  } finally {
    setBusy(false);
  }
}

export async function openServerPath(path) {
  if (!path?.trim()) return;
  setBusy(true, "正在打开星图…");
  try {
    const next = await api.openFramePath(path.trim());
    applyBackendState(next);
    showToast(`已打开 ${next.frame?.source_name || ""}`);
  } catch (err) {
    showToast(err.message, true);
  } finally {
    setBusy(false);
  }
}

export async function updateConfig(payload, toastText = null) {
  try {
    const next = await api.updateConfig(payload);
    applyBackendState(next);
    if (toastText) showToast(toastText);
    return next;
  } catch (err) {
    showToast(err.message, true);
    throw err;
  }
}

export async function runDetect() {
  if (!store.state?.frame) {
    showToast("请先导入或打开一张星图", true);
    return;
  }
  setBusy(true, "正在提取星点…");
  try {
    const next = await api.detect();
    applyBackendState(next);
    showToast(`提取完成：共 ${next.detection?.count ?? 0} 颗星点`);
  } catch (err) {
    showToast(err.message, true);
  } finally {
    setBusy(false);
  }
}

export async function runIdentify() {
  if (!store.state?.frame) {
    showToast("请先导入或打开一张星图", true);
    return;
  }
  setBusy(true, "正在执行几何识别…");
  try {
    const next = await api.identify();
    applyBackendState(next);
    if (next.recognition?.accepted) {
      showToast(`识别成功：内点 ${next.recognition.reprojection?.inlier_count ?? "-"} 颗`);
    } else {
      showToast("未匹配到有效天区，可尝试调整容差或剔除假星", true);
    }
  } catch (err) {
    showToast(err.message, true);
  } finally {
    setBusy(false);
  }
}

export async function runQuickPipeline() {
  if (!store.state?.frame) {
    showToast("请先导入或打开一张星图", true);
    return;
  }
  setBusy(true, "正在提取星点并识别…");
  try {
    await api.detect();
    const next = await api.identify();
    applyBackendState(next);
    if (next.recognition?.accepted) {
      showToast(`一键识别成功：内点 ${next.recognition.reprojection?.inlier_count ?? "-"} 颗`);
    } else {
      showToast("提取完成，但未匹配到有效天区", true);
    }
  } catch (err) {
    showToast(err.message, true);
  } finally {
    setBusy(false);
  }
}

export async function toggleStarState(index, action) {
  try {
    const next = await api.updateStarState({ index, action });
    applyBackendState(next);
  } catch (err) {
    showToast(err.message, true);
  }
}

export async function startWatchFolder(folder) {
  if (!folder?.trim()) {
    showToast("请输入或选择相机热文件夹路径", true);
    return;
  }
  try {
    const next = await api.startWatch(folder.trim(), true);
    applyBackendState(next);
    saveRecentFolder(folder.trim());
    showToast("已启动相机热文件夹监听");
  } catch (err) {
    showToast(err.message, true);
  }
}

export async function stopWatchFolder() {
  try {
    const next = await api.stopWatch();
    applyBackendState(next);
    showToast("已停止热文件夹监听");
  } catch (err) {
    showToast(err.message, true);
  }
}

export function closeAllPopovers() {
  store.ui.drawers.watchPopover = false;
  store.ui.drawers.histogramPopover = false;
  store.ui.drawers.layersPopover = false;
}
