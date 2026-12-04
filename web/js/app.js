import { api, connectEventsSocket } from "./api.js";
import { StarCanvasView } from "./canvas_view.js";
import { drawHistogram } from "./histogram.js";

const $ = (id) => document.getElementById(id);

const coarsePointer = Boolean(
  (window.matchMedia && window.matchMedia("(any-pointer: coarse)").matches) ||
  navigator.maxTouchPoints > 0
);
if (coarsePointer) document.body.classList.add("touch-ui");

let currentState = null;
let currentHist = null;
let loadedFrameId = null;
let loadedFrameRevision = null;
let catalogDirty = false;
let configQueue = Promise.resolve();
let saveBadgeTimer = null;
let pixelAbort = null;

function showToast(msg, isErr = false) {
  const el = $("toast");
  el.textContent = msg;
  el.style.borderColor = isErr ? "#ef4444" : "#3b82f6";
  el.classList.remove("hidden");
  clearTimeout(showToast._t);
  showToast._t = setTimeout(() => el.classList.add("hidden"), 2800);
}

function setBusy(on, text = "处理中…") {
  $("busy-text").textContent = text;
  $("busy-overlay").classList.toggle("hidden", !on);
}

function setSaveBadge(text, cls) {
  const el = $("save-badge");
  if (!el) return;
  el.textContent = text;
  el.className = `badge ${cls}`;
}

function markSaving() {
  clearTimeout(saveBadgeTimer);
  setSaveBadge("保存中…", "badge-muted");
}

function markSaved() {
  clearTimeout(saveBadgeTimer);
  setSaveBadge("已保存", "badge-ok");
  saveBadgeTimer = setTimeout(() => setSaveBadge("参数已保存", "badge-muted"), 1500);
}

function markSaveFailed() {
  clearTimeout(saveBadgeTimer);
  setSaveBadge("保存失败", "badge-err");
}

function setCatalogDirty(dirty) {
  catalogDirty = Boolean(dirty);
  $("catalog-dirty").classList.toggle("hidden", !catalogDirty);
}

function warnIfCatalogDirty() {
  if (catalogDirty) {
    showToast("星表索引参数已修改，当前仍使用旧索引；请先点击「加载 / 重建星表索引」", true);
  }
}

function queueConfigSave(payload) {
  configQueue = configQueue
    .then(async () => {
      markSaving();
      const next = await api.updateConfig(payload);
      applyState(next);
      markSaved();
      return next;
    })
    .catch((err) => {
      markSaveFailed();
      showToast(err.message, true);
    });
  return configQueue;
}

async function flushConfigSaves() {
  await configQueue;
}

async function showPixelInfo(x, y) {
  if (!currentState?.frame) return;
  const frameId = currentState.frame.frame_id;
  pixelAbort?.abort();
  const controller = new AbortController();
  pixelAbort = controller;
  try {
    const p = await api.getPixel(frameId, x, y, { signal: controller.signal });
    if (p.inside) {
      const dn = p.dn === null ? "NaN" : Number(p.dn).toPrecision(6);
      $("status-pixel").textContent = `x=${x.toFixed(1)}, y=${y.toFixed(1)} | 像素[${p.iy}, ${p.ix}] DN=${dn}`;
    } else {
      $("status-pixel").textContent = "像素读数: —";
    }
  } catch (err) {
    if (err?.name !== "AbortError") {
      // 像素读数失败不打断主流程。
    }
  } finally {
    if (pixelAbort === controller) pixelAbort = null;
  }
}

const canvasView = new StarCanvasView($("star-canvas"), $("canvas-container"), {
  onZoomChange: (scale) => {
    const label = `${Math.round(scale * 100)}%`;
    $("status-zoom").textContent = `缩放: ${label}`;
    $("zoom-label").textContent = label;
  },
  onHoverPixel: showPixelInfo,
  onPixelProbe: showPixelInfo,
  onStarClick: async (index, mode) => {
    const action = mode === "pin" ? "toggle_pin" : "toggle_exclude";
    try {
      const next = await api.updateStarState({ index, action });
      applyState(next);
    } catch (err) {
      showToast(err.message, true);
    }
  },
  onRoiFinished: async (roi) => {
    try {
      await flushConfigSaves();
      const next = await api.updateConfig({ use_roi: true, roi });
      $("sel-click-mode").value = "browse";
      canvasView.setClickMode("browse");
      applyState(next);
      showToast("已更新矩形 ROI");
    } catch (err) {
      showToast(err.message, true);
    }
  },
});

function refreshPreviewImage(keepView = false) {
  if (!currentState?.frame) return;
  const fid = currentState.frame.frame_id;
  const lo = Number($("num-lo-pct").value || 2.0);
  const hi = Number($("num-hi-pct").value || 99.8);
  const url = `/api/frame/${fid}/preview.png?lo_pct=${lo}&hi_pct=${hi}&_=${Date.now()}`;
  canvasView.setImageUrl(url, currentState.frame.width, currentState.frame.height, keepView);
}

async function applyState(state) {
  currentState = state;
  canvasView.setState(state);

  const cfg = state.config;
  const cam = cfg.camera;
  const ci = state.camera_info || {};
  const fovText = Number.isFinite(ci.fov_diagonal_deg) ? ` | FOV ${ci.fov_diagonal_deg.toFixed(2)}°` : "";
  const scaleText = Number.isFinite(ci.pixel_scale_arcsec) ? ` | ${ci.pixel_scale_arcsec.toFixed(2)}″/px` : "";
  $("camera-summary").textContent = `${cam.name} | ${cam.width}×${cam.height} | f=${cam.focal_length_mm}mm | ${cam.pixel_size_um}µm${fovText}${scaleText}`;

  const cat = state.catalog_info;
  $("catalog-summary").textContent = `${cfg.catalog.kind.toUpperCase()} | ${cat.total_stars} 星 | 索引 ${cat.index_pairs} 对 (<= ${cat.max_mag} mag)`;
  if (!catalogDirty) {
    $("sel-catalog-kind").value = cfg.catalog.kind;
    $("mat-inputs").classList.toggle("hidden", cfg.catalog.kind !== "mat");
    $("num-idx-mag").value = cfg.catalog.index_max_mag;
    $("num-idx-ang").value = cfg.catalog.index_max_angle_deg;
  }

  $("sel-gray-mode").value = cfg.input_opts.gray_mode;
  $("chk-auto-extract").checked = cfg.input_opts.auto_extract_on_watch;
  $("chk-auto-identify").checked = cfg.input_opts.auto_identify_on_watch;

  $("chk-use-roi").checked = cfg.use_roi;
  $("roi-summary").textContent = cfg.use_roi && cfg.roi
    ? `ROI: x=${Math.round(cfg.roi.x0)}, y=${Math.round(cfg.roi.y0)}, ${Math.round(cfg.roi.width)}×${Math.round(cfg.roi.height)}`
    : "ROI: 全图";
  $("num-snr").value = cfg.detection.threshold_snr;
  $("num-min-area").value = cfg.detection.min_area_px;

  $("sel-algo").value = cfg.algorithm;
  $("num-tol").value = cfg.geometric.angle_tolerance_deg;
  $("num-max-stars").value = cfg.geometric.max_stars;
  $("num-max-patterns").value = cfg.geometric.max_patterns;

  $("chk-layer-roi").checked = cfg.view.show_roi;
  $("chk-layer-det").checked = cfg.view.show_detections;
  $("chk-layer-lines").checked = cfg.view.show_matched_lines;
  $("chk-layer-reproj").checked = cfg.view.show_reprojection;
  $("chk-layer-labels").checked = cfg.view.show_labels;

  // 热文件夹状态
  $("btn-watch-toggle").textContent = state.watch.active ? "停止监听" : "启动监听";
  if (state.watch.folder && !$("input-watch-folder").value) {
    $("input-watch-folder").value = state.watch.folder;
  }

  // 帧信息与预览刷新
  const frame = state.frame;
  $("empty-hint").classList.toggle("hidden", Boolean(frame));
  if (frame) {
    $("frame-badge").textContent = `${frame.source_name} (${frame.width}×${frame.height})`;
    $("status-source").textContent = `来源: ${frame.source_name} | ${frame.width}×${frame.height} | ${frame.dtype} | 灰度: ${frame.gray_mode}`;
    $("btn-apply-exif").disabled = !frame.exif_focal_mm;
    if (frame.exif_focal_mm) {
      $("btn-apply-exif").textContent = `应用 EXIF (${frame.exif_focal_mm.toFixed(3)}mm)`;
    } else {
      $("btn-apply-exif").textContent = "应用 EXIF 焦距";
    }
    const frameChanged = frame.frame_id !== loadedFrameId;
    const revisionChanged = frame.revision !== loadedFrameRevision;
    if (frameChanged || revisionChanged) {
      const keepView = !frameChanged;
      pixelAbort?.abort();
      $("status-pixel").textContent = "像素读数: —";
      loadedFrameId = frame.frame_id;
      loadedFrameRevision = frame.revision;
      refreshPreviewImage(keepView);
      api.getHistogram(frame.frame_id).then((h) => {
        currentHist = h;
        drawHistogram($("hist-canvas"), currentHist, Number($("num-lo-pct").value), Number($("num-hi-pct").value));
      }).catch(() => {});
    }
  } else {
    loadedFrameId = null;
    loadedFrameRevision = null;
  }

  // 星点统计与列表
  const det = state.detection;
  $("selection-summary").textContent = det
    ? `提取 ${det.count} | 可用: ${det.active_count} | 锁定: ${det.pinned_count} | 剔除: ${det.excluded_count}`
    : "可用: 0 | 锁定: 0 | 剔除: 0";

  renderStarsTable(state.stars || []);
  renderOverviewAndPairs(state.recognition, state.detection);
  updateStaleBanner(state);
}

function renderStarsTable(stars) {
  const tbody = $("stars-table").querySelector("tbody");
  tbody.innerHTML = "";
  for (const s of stars) {
    const tr = document.createElement("tr");
    if (canvasView.selectedStarIdx === s.index) tr.classList.add("selected");
    const labelMap = { active: "可用", pinned: "锁定", excluded: "剔除" };
    tr.innerHTML = `
      <td>${s.rank}</td>
      <td><span class="state-pill state-${s.state}">${labelMap[s.state] || s.state}</span></td>
      <td>${s.x.toFixed(2)}</td>
      <td>${s.y.toFixed(2)}</td>
      <td>${s.peak_snr.toFixed(1)}</td>
      <td>${s.area_px}</td>
      <td>${s.matched_star_id ?? "—"}</td>
    `;
    tr.querySelector(".state-pill").addEventListener("click", async (e) => {
      e.stopPropagation();
      const next = await api.updateStarState({ index: s.index, action: "cycle" });
      applyState(next);
    });
    tr.addEventListener("click", () => {
      canvasView.setSelectedStar(s.index);
      tbody.querySelector("tr.selected")?.classList.remove("selected");
      tr.classList.add("selected");
    });
    tr.addEventListener("dblclick", () => {
      canvasView.setSelectedStar(s.index);
      canvasView.focusOn(s.x, s.y, Math.max(canvasView.scale, 6));
    });
    tbody.appendChild(tr);
  }
}

function renderOverviewAndPairs(rec, det) {
  const ov = $("overview-content");
  const pairsBody = $("pairs-table").querySelector("tbody");
  pairsBody.innerHTML = "";

  if (!rec) {
    ov.innerHTML = `<div class="muted-text">${det ? "已完成星点提取，点击「开始几何识别」求解姿态。" : "尚未执行识别。"}</div>`;
    return;
  }

  const badge = rec.accepted
    ? `<span class="badge badge-ok">识别成功 (${rec.algo_name})</span>`
    : `<span class="badge badge-err">识别失败 (${rec.termination || "unknown"})</span>`;

  const att = rec.ra_dec_roll
    ? `
      <div class="kv-row"><span>赤经 RA</span><span class="kv-val">${rec.ra_dec_roll.ra_deg.toFixed(4)}°</span></div>
      <div class="kv-row"><span>赤纬 Dec</span><span class="kv-val">${rec.ra_dec_roll.dec_deg.toFixed(4)}°</span></div>
      <div class="kv-row"><span>滚转 Roll</span><span class="kv-val">${rec.ra_dec_roll.roll_deg.toFixed(4)}°</span></div>
    `
    : `<div class="muted-text">无有效姿态解</div>`;

  const rp = rec.reprojection;
  const rpHtml = rp
    ? `
      <div class="kv-row"><span>视场星表星数</span><span class="kv-val">${rp.total_catalog_in_fov}</span></div>
      <div class="kv-row"><span>重投影内点数</span><span class="kv-val">${rp.inlier_count}</span></div>
      <div class="kv-row"><span>RMS 残差</span><span class="kv-val">${rp.rms_px !== null ? rp.rms_px.toFixed(2) + " px" : "—"}</span></div>
    `
    : `<div class="muted-text">—</div>`;

  const t = rec.timings_s || {};
  ov.innerHTML = `
    <div class="kv-card">
      <h4>识别状态 ${badge}</h4>
      <div class="kv-row"><span>测试组合</span><span class="kv-val">${rec.patterns_tested} / ${rec.patterns_total}</span></div>
      <div class="kv-row"><span>提取耗时</span><span class="kv-val">${((t.detection_s || 0) * 1000).toFixed(1)} ms</span></div>
      <div class="kv-row"><span>匹配耗时</span><span class="kv-val">${((t.match_s || 0) * 1000).toFixed(1)} ms</span></div>
    </div>
    <div class="kv-card"><h4>光轴指向 (ICRF)</h4>${att}</div>
    <div class="kv-card"><h4>全视场重投影核验</h4>${rpHtml}</div>
  `;

  for (const p of rec.pair_details || []) {
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td>#${p.det_a}-#${p.det_b}</td>
      <td>${p.star_a}-${p.star_b}</td>
      <td>${p.obs_angle_deg.toFixed(4)}°</td>
      <td>${p.cat_angle_deg.toFixed(4)}°</td>
      <td>${p.residual_arcsec.toFixed(2)}</td>
    `;
    pairsBody.appendChild(tr);
  }
}

function updateStaleBanner(state) {
  const stale = state?.stale || {};
  const banner = $("stale-banner");
  const btn = $("btn-stale-rerun");
  if (stale.detection) {
    $("stale-text").textContent = "检测参数已变更，当前星点结果可能过期";
    btn.textContent = "重新提取";
    btn.dataset.action = "detect";
    banner.classList.remove("hidden");
  } else if (stale.recognition) {
    $("stale-text").textContent = "参数已变更，当前识别结果可能过期";
    btn.textContent = "重新识别";
    btn.dataset.action = "identify";
    banner.classList.remove("hidden");
  } else {
    banner.classList.add("hidden");
  }
}

function numField(id, fallback = NaN) {
  const raw = $(id).value.trim();
  return raw === "" ? fallback : Number(raw);
}

function optionalNumField(id) {
  const raw = $(id).value.trim();
  return raw === "" ? null : Number(raw);
}

function readCameraForm() {
  return {
    name: $("cam-name").value.trim(),
    pixel_size_um: numField("cam-pixel-um"),
    width: numField("cam-width"),
    height: numField("cam-height"),
    focal_length_mm: numField("cam-focal-mm"),
    cx_px: optionalNumField("cam-cx"),
    cy_px: optionalNumField("cam-cy"),
    ep1: numField("cam-ep1", 0),
    ep2: numField("cam-ep2", 0),
    eq1: numField("cam-eq1", 0),
    eq2: numField("cam-eq2", 0),
  };
}

function validateCameraForm(data) {
  const errors = [];
  if (!data.name) errors.push("配置名称不能为空");
  if (!Number.isInteger(data.width) || data.width < 16) errors.push("图像宽必须是 ≥ 16 的整数");
  if (!Number.isInteger(data.height) || data.height < 16) errors.push("图像高必须是 ≥ 16 的整数");
  if (!Number.isFinite(data.pixel_size_um) || data.pixel_size_um <= 0) errors.push("像元尺寸必须是正数");
  if (!Number.isFinite(data.focal_length_mm) || data.focal_length_mm <= 0) errors.push("焦距必须是正数");
  if (data.cx_px !== null && !Number.isFinite(data.cx_px)) errors.push("cx 必须是数字或留空");
  if (data.cy_px !== null && !Number.isFinite(data.cy_px)) errors.push("cy 必须是数字或留空");
  for (const [label, value] of [["ep1", data.ep1], ["ep2", data.ep2], ["eq1", data.eq1], ["eq2", data.eq2]]) {
    if (!Number.isFinite(value)) errors.push(`${label} 必须是数字`);
  }
  return errors;
}

function updateCameraReadouts() {
  const pxUm = numField("cam-pixel-um");
  const width = numField("cam-width");
  const height = numField("cam-height");
  const focal = numField("cam-focal-mm");
  if ([pxUm, width, height, focal].every(Number.isFinite) && pxUm > 0 && width > 0 && height > 0 && focal > 0) {
    const widthMm = (width * pxUm) / 1000;
    const heightMm = (height * pxUm) / 1000;
    const fov = (2 * Math.atan(0.5 * Math.hypot(widthMm, heightMm) / focal) * 180) / Math.PI;
    const scale = ((pxUm / 1000) / focal) * 206264.806;
    $("cam-fov").textContent = `${fov.toFixed(2)}°`;
    $("cam-scale").textContent = `${scale.toFixed(2)}″/px`;
  } else {
    $("cam-fov").textContent = "—";
    $("cam-scale").textContent = "—";
  }
}

function showCamError(msg) {
  const el = $("cam-error");
  el.textContent = msg;
  el.classList.remove("hidden");
}

function clearCamError() {
  const el = $("cam-error");
  el.textContent = "";
  el.classList.add("hidden");
}

function setCamHint(msg) {
  $("cam-hint").textContent = msg || "";
}

function openCameraModal() {
  const cam = currentState?.config?.camera;
  if (!cam) {
    showToast("会话尚未就绪，请稍后再试", true);
    return;
  }
  $("cam-name").value = cam.name ?? "";
  $("cam-pixel-um").value = cam.pixel_size_um ?? "";
  $("cam-width").value = cam.width ?? "";
  $("cam-height").value = cam.height ?? "";
  $("cam-focal-mm").value = cam.focal_length_mm ?? "";
  $("cam-eq1").value = cam.eq1 ?? 0;
  $("cam-cx").value = cam.cx_px ?? "";
  $("cam-cy").value = cam.cy_px ?? "";
  $("cam-ep1").value = cam.ep1 ?? 0;
  $("cam-ep2").value = cam.ep2 ?? 0;
  $("cam-eq2").value = cam.eq2 ?? 0;
  clearCamError();
  setCamHint("");
  updateCameraReadouts();
  $("camera-modal").showModal();
}

async function saveCameraForm() {
  const data = readCameraForm();
  const errors = validateCameraForm(data);
  if (errors.length) {
    showCamError(errors.join("\n"));
    return;
  }
  clearCamError();
  setCamHint("");
  const btn = $("btn-cam-save");
  const oldText = btn.textContent;
  btn.disabled = true;
  btn.textContent = "保存中…";
  try {
    await flushConfigSaves();
    const next = await api.updateConfig({ camera: data });
    applyState(next);
    $("camera-modal").close();
    showToast("相机配置已保存");
  } catch (err) {
    showCamError(err.message);
  } finally {
    btn.disabled = false;
    btn.textContent = oldText;
  }
}

function collectConfigPayload() {
  return {
    algorithm: $("sel-algo").value,
    use_roi: $("chk-use-roi").checked,
    input_opts: {
      gray_mode: $("sel-gray-mode").value,
      auto_extract_on_watch: $("chk-auto-extract").checked,
      auto_identify_on_watch: $("chk-auto-identify").checked,
    },
    detection: {
      threshold_snr: Number($("num-snr").value),
      min_area_px: Number($("num-min-area").value),
    },
    geometric: {
      angle_tolerance_deg: Number($("num-tol").value),
      max_stars: Number($("num-max-stars").value),
      max_patterns: Number($("num-max-patterns").value),
    },
    view: {
      show_roi: $("chk-layer-roi").checked,
      show_detections: $("chk-layer-det").checked,
      show_matched_lines: $("chk-layer-lines").checked,
      show_reprojection: $("chk-layer-reproj").checked,
      show_labels: $("chk-layer-labels").checked,
    },
  };
}

async function runDetect() {
  warnIfCatalogDirty();
  setBusy(true, "正在提取星点…");
  try {
    await flushConfigSaves();
    const next = await api.detect(collectConfigPayload());
    applyState(next);
    return next;
  } catch (err) {
    showToast(err.message, true);
    return null;
  } finally {
    setBusy(false);
  }
}

async function runIdentify() {
  warnIfCatalogDirty();
  setBusy(true, "正在进行几何识别…");
  try {
    await flushConfigSaves();
    const next = await api.identify(collectConfigPayload());
    applyState(next);
    if (next.recognition?.accepted) {
      showToast("几何识别成功");
    } else if (next.recognition) {
      showToast("几何识别未通过", true);
    }
    return next;
  } catch (err) {
    showToast(err.message, true);
    return null;
  } finally {
    setBusy(false);
  }
}

async function runQuick() {
  warnIfCatalogDirty();
  setBusy(true, "正在提取并识别…");
  try {
    await flushConfigSaves();
    applyState(await api.detect(collectConfigPayload()));
    const next = await api.identify(collectConfigPayload());
    applyState(next);
    if (next.recognition?.accepted) {
      showToast("提取 + 识别完成");
    } else {
      showToast("提取完成，但识别未通过", true);
    }
    return next;
  } catch (err) {
    showToast(err.message, true);
    return null;
  } finally {
    setBusy(false);
  }
}

function setDrawer(side, open) {
  if (open) {
    const other = side === "left" ? "right" : "left";
    document.body.classList.remove(`drawer-${other}-open`);
    $(`btn-toggle-${other}`)?.setAttribute("aria-expanded", "false");
  }
  document.body.classList.toggle(`drawer-${side}-open`, open);
  $(`btn-toggle-${side}`)?.setAttribute("aria-expanded", String(open));

  const anyOpen =
    document.body.classList.contains("drawer-left-open") ||
    document.body.classList.contains("drawer-right-open");
  $("drawer-backdrop").classList.toggle("hidden", !anyOpen);
}

function closeDrawers() {
  setDrawer("left", false);
  setDrawer("right", false);
}

function bindUI() {
  // Tabs
  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
      document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
      btn.classList.add("active");
      const panel = $(`tab-${btn.dataset.tab}`);
      panel.classList.add("active");
      panel.scrollTop = 0;
    });
  });

  // 抽屉式左右栏
  $("btn-toggle-left").addEventListener("click", () => {
    setDrawer("left", !document.body.classList.contains("drawer-left-open"));
  });
  $("btn-toggle-right").addEventListener("click", () => {
    setDrawer("right", !document.body.classList.contains("drawer-right-open"));
  });
  $("btn-close-left").addEventListener("click", () => setDrawer("left", false));
  $("btn-close-right").addEventListener("click", () => setDrawer("right", false));
  $("drawer-backdrop").addEventListener("click", closeDrawers);
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") closeDrawers();
  });
  window.addEventListener("resize", () => {
    if (window.innerWidth >= 1600) closeDrawers();
    else if (window.innerWidth >= 1200) setDrawer("left", false);
  });

  // 缩放控制
  $("btn-zoom-in").addEventListener("click", () => canvasView.zoomIn());
  $("btn-zoom-out").addEventListener("click", () => canvasView.zoomOut());
  $("btn-fit-view").addEventListener("click", () => canvasView.resetView());

  // 软键盘弹出时把输入控件滚到可视区域
  document.addEventListener("focusin", (e) => {
    const el = e.target;
    if (!(el instanceof HTMLElement)) return;
    if (!el.matches("input, select, textarea")) return;
    if (!document.body.classList.contains("touch-ui") && window.innerWidth > 1200) return;
    setTimeout(() => el.scrollIntoView({ block: "center", behavior: "smooth" }), 120);
  });

  $("file-upload").addEventListener("change", async (e) => {
    const file = e.target.files[0];
    if (!file) return;
    setBusy(true, "正在加载图像…");
    try {
      applyState(await api.uploadFrame(file));
      showToast(`已加载: ${file.name}`);
    } catch (err) {
      showToast(err.message, true);
    } finally {
      setBusy(false);
    }
    e.target.value = "";
  });

  $("btn-open-path").addEventListener("click", async () => {
    const path = $("input-frame-path").value.trim();
    if (!path) return;
    setBusy(true, "正在加载图像…");
    try {
      applyState(await api.openFramePath(path));
      showToast("图像已加载");
    } catch (err) {
      showToast(err.message, true);
    } finally {
      setBusy(false);
    }
  });

  $("btn-reset-view").addEventListener("click", () => canvasView.resetView());

  $("btn-watch-toggle").addEventListener("click", async () => {
    try {
      if (currentState?.watch?.active) {
        setBusy(true, "正在停止监听…");
        applyState(await api.stopWatch());
        showToast("热文件夹监听已停止");
      } else {
        const folder = $("input-watch-folder").value.trim();
        if (!folder) return showToast("请输入热文件夹路径", true);
        setBusy(true, "正在启动监听…");
        await flushConfigSaves();
        applyState(await api.updateConfig(collectConfigPayload()));
        applyState(await api.startWatch(folder));
        showToast("热文件夹监听已启动");
      }
    } catch (err) {
      showToast(err.message, true);
    } finally {
      setBusy(false);
    }
  });

  $("sel-catalog-kind").addEventListener("change", () => {
    $("mat-inputs").classList.toggle("hidden", $("sel-catalog-kind").value !== "mat");
    setCatalogDirty(true);
  });
  ["input-mat-catalog", "input-mat-index", "num-idx-mag", "num-idx-ang"].forEach((id) => {
    $(id).addEventListener("input", () => setCatalogDirty(true));
    $(id).addEventListener("change", () => setCatalogDirty(true));
  });

  $("btn-reload-catalog").addEventListener("click", async () => {
    setBusy(true, "正在加载 / 重建星表索引…");
    try {
      await flushConfigSaves();
      const payload = {
        kind: $("sel-catalog-kind").value,
        catalog_path: $("input-mat-catalog").value.trim() || null,
        index_path: $("input-mat-index").value.trim() || null,
        index_max_mag: Number($("num-idx-mag").value),
        index_max_angle_deg: Number($("num-idx-ang").value),
      };
      const next = await api.loadCatalog(payload);
      setCatalogDirty(false);
      applyState(next);
      showToast("星表与索引已更新");
    } catch (err) {
      showToast(err.message, true);
    } finally {
      setBusy(false);
    }
  });

  $("btn-draw-roi").addEventListener("click", () => {
    $("sel-click-mode").value = "browse";
    canvasView.setClickMode("draw_roi");
    if (window.innerWidth < 1200) setDrawer("left", false);
    showToast("请在图像上拖拽绘制矩形 ROI");
  });

  $("btn-clear-roi").addEventListener("click", async () => {
    try {
      await flushConfigSaves();
      applyState(await api.updateConfig({ use_roi: false, roi: null }));
    } catch (err) {
      showToast(err.message, true);
    }
  });

  $("sel-click-mode").addEventListener("change", (e) => {
    canvasView.setClickMode(e.target.value);
  });

  $("btn-reset-stars").addEventListener("click", async () => {
    try {
      applyState(await api.updateStarState({ action: "reset" }));
    } catch (err) {
      showToast(err.message, true);
    }
  });

  $("btn-export-csv").addEventListener("click", () => {
    window.location.href = "/api/stars/export_csv";
  });

  $("btn-detect").addEventListener("click", runDetect);
  $("btn-dock-detect").addEventListener("click", runDetect);

  $("btn-identify").addEventListener("click", runIdentify);
  $("btn-dock-identify").addEventListener("click", runIdentify);

  $("btn-quick-run").addEventListener("click", runQuick);
  $("btn-dock-quick").addEventListener("click", runQuick);

  // 轻量参数：修改后自动保存（change 在失焦/回车时触发，避免每次敲键都请求）
  [
    "chk-layer-roi", "chk-layer-det", "chk-layer-lines", "chk-layer-reproj", "chk-layer-labels",
    "chk-use-roi", "sel-algo", "chk-auto-extract", "chk-auto-identify",
    "num-snr", "num-min-area", "num-tol", "num-max-stars", "num-max-patterns",
  ].forEach((id) => {
    $(id).addEventListener("change", () => queueConfigSave(collectConfigPayload()));
  });

  // 灰度策略会改变当前帧的解码方式，必须单独处理并自动重新提取。
  $("sel-gray-mode").addEventListener("change", async () => {
    const prevMode = currentState?.config?.input_opts?.gray_mode;
    const hadDetection = Boolean(currentState?.detection);
    let applied = false;
    setBusy(true, "正在应用灰度策略…");
    try {
      await flushConfigSaves();
      let next = await api.updateConfig(collectConfigPayload());
      applied = true;
      applyState(next);
      if (hadDetection) {
        setBusy(true, "正在重新提取星点…");
        next = await api.detect(collectConfigPayload());
        applyState(next);
      }
      markSaved();
      const label = $("sel-gray-mode").selectedOptions[0]?.textContent || "";
      showToast(`灰度策略已应用: ${label}`);
    } catch (err) {
      if (!applied && prevMode) $("sel-gray-mode").value = prevMode;
      markSaveFailed();
      showToast(err.message, true);
    } finally {
      setBusy(false);
    }
  });

  $("btn-apply-stretch").addEventListener("click", () => {
    refreshPreviewImage(true);
    drawHistogram($("hist-canvas"), currentHist, Number($("num-lo-pct").value), Number($("num-hi-pct").value));
  });

  // 结果过期后的重新提取 / 重新识别
  $("btn-stale-rerun").addEventListener("click", async () => {
    const action = $("btn-stale-rerun").dataset.action || "identify";
    setBusy(true, action === "detect" ? "正在重新提取星点…" : "正在重新识别…");
    try {
      await flushConfigSaves();
      const next = action === "detect"
        ? await api.detect(collectConfigPayload())
        : await api.identify(collectConfigPayload());
      applyState(next);
    } catch (err) {
      showToast(err.message, true);
    } finally {
      setBusy(false);
    }
  });

  // 相机弹窗
  $("btn-open-camera-modal").addEventListener("click", openCameraModal);
  $("btn-cam-cancel").addEventListener("click", () => $("camera-modal").close());
  $("btn-cam-close").addEventListener("click", () => $("camera-modal").close());
  $("camera-modal").addEventListener("click", (e) => {
    if (e.target === $("camera-modal")) $("camera-modal").close();
  });
  $("camera-form").addEventListener("submit", (e) => {
    e.preventDefault();
    saveCameraForm();
  });
  ["cam-pixel-um", "cam-width", "cam-height", "cam-focal-mm"].forEach((id) => {
    $(id).addEventListener("input", updateCameraReadouts);
    $(id).addEventListener("change", updateCameraReadouts);
  });
  $("btn-cam-use-frame").addEventListener("click", () => {
    const f = currentState?.frame;
    if (!f) {
      setCamHint("当前没有已加载图像");
      return;
    }
    $("cam-width").value = f.width;
    $("cam-height").value = f.height;
    clearCamError();
    updateCameraReadouts();
    setCamHint(`已使用当前图像分辨率 ${f.width}×${f.height}`);
  });
  $("btn-cam-exif").addEventListener("click", () => {
    const f = currentState?.frame?.exif_focal_mm;
    if (!f) {
      setCamHint("当前图像没有可用的 EXIF 焦距");
      return;
    }
    $("cam-focal-mm").value = f;
    clearCamError();
    updateCameraReadouts();
    setCamHint(`已填入 EXIF 焦距 ${f.toFixed(3)} mm`);
  });

  $("btn-apply-exif").addEventListener("click", async () => {
    const f = currentState?.frame?.exif_focal_mm;
    if (!f) return;
    setBusy(true, "正在应用 EXIF 焦距…");
    try {
      await flushConfigSaves();
      applyState(await api.updateConfig({ camera: { focal_length_mm: f } }));
      showToast(`已应用 EXIF 焦距 ${f.toFixed(3)}mm`);
    } catch (err) {
      showToast(err.message, true);
    } finally {
      setBusy(false);
    }
  });

  $("btn-export-preset").addEventListener("click", async () => {
    const data = await api.exportPreset();
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `${data.name || "preset"}.json`;
    a.click();
  });

  $("file-preset-import").addEventListener("change", async (e) => {
    const file = e.target.files[0];
    if (!file) return;
    setBusy(true, "正在导入预设…");
    try {
      const json = JSON.parse(await file.text());
      setCatalogDirty(false);
      applyState(await api.importPreset(json));
      showToast("预设已导入");
    } catch (err) {
      showToast(err.message, true);
    } finally {
      setBusy(false);
    }
    e.target.value = "";
  });

  // 画布拖拽上传图像
  const container = $("canvas-container");
  container.addEventListener("dragover", (e) => e.preventDefault());
  container.addEventListener("drop", async (e) => {
    e.preventDefault();
    const file = e.dataTransfer?.files?.[0];
    if (!file) return;
    setBusy(true, "正在加载图像…");
    try {
      applyState(await api.uploadFrame(file));
      showToast(`已加载: ${file.name}`);
    } catch (err) {
      showToast(err.message, true);
    } finally {
      setBusy(false);
    }
  });
}

async function init() {
  bindUI();
  connectEventsSocket(
    (ev) => {
      if (ev.type === "watch_frame" && ev.state) {
        applyState(ev.state);
        showToast(`热文件夹新帧: ${ev.state.frame?.source_name || ""}`);
      } else if (ev.type === "watch_error") {
        showToast(ev.error || "热文件夹错误", true);
      }
    },
    (online) => {
      const b = $("ws-badge");
      b.textContent = online ? "WS 已连接" : "WS 断开";
      b.className = `badge ${online ? "badge-ok" : "badge-err"}`;
    }
  );
  applyState(await api.getState());
}

init();
