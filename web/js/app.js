import { api, connectEventsSocket } from "./api.js";
import { StarCanvasView } from "./canvas_view.js";
import { drawHistogram } from "./histogram.js";

const $ = (id) => document.getElementById(id);

let currentState = null;
let currentHist = null;
let loadedFrameId = null;

function showToast(msg, isErr = false) {
  const el = $("toast");
  el.textContent = msg;
  el.style.borderColor = isErr ? "#ef4444" : "#3b82f6";
  el.classList.remove("hidden");
  clearTimeout(showToast._t);
  showToast._t = setTimeout(() => el.classList.add("hidden"), 2800);
}

const canvasView = new StarCanvasView($("star-canvas"), $("canvas-container"), {
  onZoomChange: (scale) => {
    $("status-zoom").textContent = `缩放: ${Math.round(scale * 100)}%`;
  },
  onHoverPixel: async (x, y) => {
    if (!currentState?.frame) return;
    try {
      const p = await api.getPixel(currentState.frame.frame_id, x, y);
      if (p.inside) {
        const dn = p.dn === null ? "NaN" : Number(p.dn).toPrecision(6);
        $("status-pixel").textContent = `x=${x.toFixed(1)}, y=${y.toFixed(1)} | 像素[${p.iy}, ${p.ix}] DN=${dn}`;
      } else {
        $("status-pixel").textContent = "鼠标像素读数: —";
      }
    } catch (_) {}
  },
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
  $("camera-summary").textContent = `${cam.name} | ${cam.width}×${cam.height} | f=${cam.focal_length_mm}mm | ${cam.pixel_size_um}um`;

  const cat = state.catalog_info;
  $("catalog-summary").textContent = `${cfg.catalog.kind.toUpperCase()} | ${cat.total_stars} 星 | 索引 ${cat.index_pairs} 对 (<= ${cat.max_mag} mag)`;
  $("sel-catalog-kind").value = cfg.catalog.kind;
  $("mat-inputs").classList.toggle("hidden", cfg.catalog.kind !== "mat");
  $("num-idx-mag").value = cfg.catalog.index_max_mag;
  $("num-idx-ang").value = cfg.catalog.index_max_angle_deg;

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
    $("status-source").textContent = `来源: ${frame.source_name} | ${frame.width}×${frame.height} | ${frame.dtype}`;
    $("btn-apply-exif").disabled = !frame.exif_focal_mm;
    if (frame.exif_focal_mm) {
      $("btn-apply-exif").textContent = `应用 EXIF (${frame.exif_focal_mm.toFixed(1)}mm)`;
    } else {
      $("btn-apply-exif").textContent = "应用 EXIF 焦距";
    }
    if (frame.frame_id !== loadedFrameId) {
      loadedFrameId = frame.frame_id;
      refreshPreviewImage(false);
      api.getHistogram(frame.frame_id).then((h) => {
        currentHist = h;
        drawHistogram($("hist-canvas"), currentHist, Number($("num-lo-pct").value), Number($("num-hi-pct").value));
      }).catch(() => {});
    }
  }

  // 星点统计与列表
  const det = state.detection;
  $("selection-summary").textContent = det
    ? `提取 ${det.count} | 可用: ${det.active_count} | 锁定: ${det.pinned_count} | 剔除: ${det.excluded_count}`
    : "可用: 0 | 锁定: 0 | 剔除: 0";

  renderStarsTable(state.stars || []);
  renderOverviewAndPairs(state.recognition, state.detection);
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

function bindUI() {
  // Tabs
  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
      document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
      btn.classList.add("active");
      $(`tab-${btn.dataset.tab}`).classList.add("active");
    });
  });

  $("file-upload").addEventListener("change", async (e) => {
    const file = e.target.files[0];
    if (!file) return;
    try {
      applyState(await api.uploadFrame(file));
      showToast(`已加载: ${file.name}`);
    } catch (err) {
      showToast(err.message, true);
    }
    e.target.value = "";
  });

  $("btn-open-path").addEventListener("click", async () => {
    const path = $("input-frame-path").value.trim();
    if (!path) return;
    try {
      applyState(await api.openFramePath(path));
      showToast("图像已加载");
    } catch (err) {
      showToast(err.message, true);
    }
  });

  $("btn-reset-view").addEventListener("click", () => canvasView.resetView());

  $("btn-watch-toggle").addEventListener("click", async () => {
    try {
      if (currentState?.watch?.active) {
        applyState(await api.stopWatch());
        showToast("热文件夹监听已停止");
      } else {
        const folder = $("input-watch-folder").value.trim();
        if (!folder) return showToast("请输入热文件夹路径", true);
        applyState(await api.updateConfig(collectConfigPayload()));
        applyState(await api.startWatch(folder));
        showToast("热文件夹监听已启动");
      }
    } catch (err) {
      showToast(err.message, true);
    }
  });

  $("sel-catalog-kind").addEventListener("change", () => {
    $("mat-inputs").classList.toggle("hidden", $("sel-catalog-kind").value !== "mat");
  });

  $("btn-reload-catalog").addEventListener("click", async () => {
    try {
      const payload = {
        kind: $("sel-catalog-kind").value,
        catalog_path: $("input-mat-catalog").value.trim() || null,
        index_path: $("input-mat-index").value.trim() || null,
        index_max_mag: Number($("num-idx-mag").value),
        index_max_angle_deg: Number($("num-idx-ang").value),
      };
      applyState(await api.loadCatalog(payload));
      showToast("星表与索引已更新");
    } catch (err) {
      showToast(err.message, true);
    }
  });

  $("btn-draw-roi").addEventListener("click", () => {
    $("sel-click-mode").value = "browse";
    canvasView.setClickMode("draw_roi");
    showToast("请在图像上按住左键拖拽绘制矩形 ROI");
  });

  $("btn-clear-roi").addEventListener("click", async () => {
    applyState(await api.updateConfig({ use_roi: false, roi: null }));
  });

  $("sel-click-mode").addEventListener("change", (e) => {
    canvasView.setClickMode(e.target.value);
  });

  $("btn-reset-stars").addEventListener("click", async () => {
    applyState(await api.updateStarState({ action: "reset" }));
  });

  $("btn-export-csv").addEventListener("click", () => {
    window.location.href = "/api/stars/export_csv";
  });

  $("btn-detect").addEventListener("click", async () => {
    try {
      applyState(await api.detect(collectConfigPayload()));
    } catch (err) {
      showToast(err.message, true);
    }
  });

  $("btn-identify").addEventListener("click", async () => {
    try {
      applyState(await api.identify(collectConfigPayload()));
    } catch (err) {
      showToast(err.message, true);
    }
  });

  $("btn-quick-run").addEventListener("click", async () => {
    try {
      await api.detect(collectConfigPayload());
      applyState(await api.identify(collectConfigPayload()));
    } catch (err) {
      showToast(err.message, true);
    }
  });

  // 图层开关实时生效
  ["chk-layer-roi", "chk-layer-det", "chk-layer-lines", "chk-layer-reproj", "chk-layer-labels", "chk-use-roi",
   "sel-gray-mode", "chk-auto-extract", "chk-auto-identify"].forEach((id) => {
    $(id).addEventListener("change", async () => {
      applyState(await api.updateConfig(collectConfigPayload()));
    });
  });

  $("btn-apply-stretch").addEventListener("click", () => {
    refreshPreviewImage(true);
    drawHistogram($("hist-canvas"), currentHist, Number($("num-lo-pct").value), Number($("num-hi-pct").value));
  });

  // 相机弹窗
  $("btn-open-camera-modal").addEventListener("click", () => {
    const cam = currentState?.config?.camera;
    if (!cam) return;
    $("cam-name").value = cam.name;
    $("cam-pixel-um").value = cam.pixel_size_um;
    $("cam-width").value = cam.width;
    $("cam-height").value = cam.height;
    $("cam-focal-mm").value = cam.focal_length_mm;
    $("cam-eq1").value = cam.eq1;
    $("camera-modal").showModal();
  });
  $("btn-cam-cancel").addEventListener("click", () => $("camera-modal").close());
  $("camera-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      applyState(await api.updateConfig({
        camera: {
          name: $("cam-name").value,
          pixel_size_um: Number($("cam-pixel-um").value),
          width: Number($("cam-width").value),
          height: Number($("cam-height").value),
          focal_length_mm: Number($("cam-focal-mm").value),
          eq1: Number($("cam-eq1").value),
        },
      }));
      $("camera-modal").close();
      showToast("相机配置已更新");
    } catch (err) {
      showToast(err.message, true);
    }
  });

  $("btn-apply-exif").addEventListener("click", async () => {
    const f = currentState?.frame?.exif_focal_mm;
    if (!f) return;
    applyState(await api.updateConfig({ camera: { focal_length_mm: f } }));
    showToast(`已应用 EXIF 焦距 ${f.toFixed(1)}mm`);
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
    try {
      const json = JSON.parse(await file.text());
      applyState(await api.importPreset(json));
      showToast("预设已导入");
    } catch (err) {
      showToast(err.message, true);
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
    try {
      applyState(await api.uploadFrame(file));
      showToast(`已加载: ${file.name}`);
    } catch (err) {
      showToast(err.message, true);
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
