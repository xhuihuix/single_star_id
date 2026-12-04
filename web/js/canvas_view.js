export class StarCanvasView {
  constructor(canvas, container, callbacks) {
    this.canvas = canvas;
    this.container = container;
    this.ctx = canvas.getContext("2d");
    this.cb = callbacks || {};

    this.img = null;
    this.imgW = 0;
    this.imgH = 0;
    this.scale = 1;
    this.offsetX = 0;
    this.offsetY = 0;

    this.state = null;
    this.clickMode = "browse"; // browse | exclude | pin | draw_roi
    this.selectedStarIdx = null;

    this.coarse = Boolean(
      (window.matchMedia && window.matchMedia("(any-pointer: coarse)").matches) ||
      document.body.classList.contains("touch-ui")
    );
    this.markerScale = this.coarse ? 1.35 : 1;

    this._pointers = new Map();
    this._drags = null; // pan | roi_draw | gesture
    this._dragStart = { x: 0, y: 0 };
    this._offsetStart = { x: 0, y: 0 };
    this._roiStart = null;
    this._roiDraft = null;
    this._gesture = null;
    this._tap = null;
    this._hoverTimer = null;
    this._renderPending = false;

    this._bindEvents();
    this.resize();
  }

  resize() {
    const rect = this.container.getBoundingClientRect();
    if (!rect.width || !rect.height) return;
    const dpr = window.devicePixelRatio || 1;
    this.canvas.width = Math.max(1, Math.floor(rect.width * dpr));
    this.canvas.height = Math.max(1, Math.floor(rect.height * dpr));
    this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    this.render();
  }

  setImageUrl(url, width, height, keepView = false) {
    const image = new Image();
    image.onload = () => {
      const sizeChanged = this.imgW !== width || this.imgH !== height;
      this.img = image;
      this.imgW = width;
      this.imgH = height;
      if (!keepView || sizeChanged) {
        this.resetView();
      } else {
        this.render();
      }
    };
    image.src = url;
  }

  setState(state) {
    this.state = state;
    this.render();
  }

  setClickMode(mode) {
    this.clickMode = mode;
    this.canvas.style.cursor = mode === "browse" ? "grab" : "crosshair";
  }

  setSelectedStar(index) {
    this.selectedStarIdx = index;
    this.render();
  }

  resetView() {
    if (!this.imgW || !this.imgH) return;
    const rect = this.container.getBoundingClientRect();
    const pad = this.coarse ? 20 : 16;
    const sx = (rect.width - pad * 2) / this.imgW;
    const sy = (rect.height - pad * 2) / this.imgH;
    this.scale = Math.max(0.02, Math.min(sx, sy));
    this.offsetX = (rect.width - this.imgW * this.scale) / 2 + 0.5 * this.scale;
    this.offsetY = (rect.height - this.imgH * this.scale) / 2 + 0.5 * this.scale;
    this._notifyZoom();
    this.render();
  }

  focusOn(imgX, imgY, targetScale = null) {
    const rect = this.container.getBoundingClientRect();
    if (targetScale !== null) this.scale = targetScale;
    else this.scale = Math.max(this.scale, 4.0);
    this.offsetX = rect.width / 2 - imgX * this.scale;
    this.offsetY = rect.height / 2 - imgY * this.scale;
    this._notifyZoom();
    this.render();
  }

  zoomIn() {
    this.zoomBy(1.25);
  }

  zoomOut() {
    this.zoomBy(1 / 1.25);
  }

  zoomBy(factor, screenX = null, screenY = null) {
    if (!this.imgW || !this.imgH) return;
    const rect = this.container.getBoundingClientRect();
    const ax = screenX === null ? rect.width / 2 : screenX;
    const ay = screenY === null ? rect.height / 2 : screenY;
    const anchor = this.screenToImage(ax, ay);
    const nextScale = Math.max(0.02, Math.min(40, this.scale * factor));
    this.scale = nextScale;
    this.offsetX = ax - anchor.x * nextScale;
    this.offsetY = ay - anchor.y * nextScale;
    this._notifyZoom();
    this.render();
  }

  screenToImage(sx, sy) {
    return {
      x: (sx - this.offsetX) / this.scale,
      y: (sy - this.offsetY) / this.scale,
    };
  }

  imageToScreen(ix, iy) {
    return {
      x: ix * this.scale + this.offsetX,
      y: iy * this.scale + this.offsetY,
    };
  }

  _notifyZoom() {
    if (this.cb.onZoomChange) this.cb.onZoomChange(this.scale);
  }

  _requestRender() {
    if (this._renderPending) return;
    this._renderPending = true;
    requestAnimationFrame(() => {
      this._renderPending = false;
      this.render();
    });
  }

  _localPoint(e) {
    const rect = this.canvas.getBoundingClientRect();
    return {
      x: e.clientX - rect.left,
      y: e.clientY - rect.top,
    };
  }

  _insideImage(x, y) {
    return x >= 0 && y >= 0 && x <= this.imgW && y <= this.imgH;
  }

  _clampRoi(roi) {
    const x0 = Math.max(0, Math.min(this.imgW, roi.x0));
    const y0 = Math.max(0, Math.min(this.imgH, roi.y0));
    const x1 = Math.max(0, Math.min(this.imgW, roi.x0 + roi.width));
    const y1 = Math.max(0, Math.min(this.imgH, roi.y0 + roi.height));
    return {
      x0: Math.min(x0, x1),
      y0: Math.min(y0, y1),
      width: Math.max(1, Math.abs(x1 - x0)),
      height: Math.max(1, Math.abs(y1 - y0)),
    };
  }

  _bindEvents() {
    if (window.ResizeObserver) {
      this._resizeObserver = new ResizeObserver(() => this.resize());
      this._resizeObserver.observe(this.container);
    } else {
      window.addEventListener("resize", () => this.resize());
    }

    this.canvas.addEventListener("pointerdown", (e) => this._onPointerDown(e));
    this.canvas.addEventListener("pointermove", (e) => this._onPointerMove(e));
    this.canvas.addEventListener("pointerup", (e) => this._onPointerUp(e));
    this.canvas.addEventListener("pointercancel", (e) => this._onPointerCancel(e));
    this.canvas.addEventListener("lostpointercapture", (e) => this._onLostPointerCapture(e));
    this.canvas.addEventListener("pointerleave", () => {
      clearTimeout(this._hoverTimer);
    });

    this.canvas.addEventListener("wheel", (e) => {
      if (!this.img) return;
      e.preventDefault();
      const p = this._localPoint(e);
      const factor = e.deltaY < 0 ? 1.18 : 1 / 1.18;
      this.zoomBy(factor, p.x, p.y);
    }, { passive: false });

    this.canvas.addEventListener("dblclick", () => this.resetView());
    this.canvas.addEventListener("contextmenu", (e) => e.preventDefault());
  }

  _onPointerDown(e) {
    if (!this.img) return;
    if (e.pointerType === "mouse" && ![0, 1, 2].includes(e.button)) return;

    e.preventDefault();
    try {
      this.canvas.setPointerCapture(e.pointerId);
    } catch (_) {}

    const p = this._localPoint(e);
    this._pointers.set(e.pointerId, {
      x: p.x,
      y: p.y,
      pointerType: e.pointerType,
      button: e.button,
    });

    if (this._pointers.size >= 2) {
      this._beginGesture();
      return;
    }

    const touchLike = e.pointerType !== "mouse";

    if (e.button === 1 || e.button === 2 || (e.button === 0 && this.clickMode === "browse")) {
      this._startPan(p);
      this._startTap(p, e.pointerId, e.pointerType);
      return;
    }

    if (e.button === 0 && this.clickMode === "draw_roi") {
      const ip = this.screenToImage(p.x, p.y);
      this._drags = "roi_draw";
      this._roiStart = { x: ip.x, y: ip.y };
      this._roiDraft = this._clampRoi({ x0: ip.x, y0: ip.y, width: 0, height: 0 });
      this._tap = null;
      this._requestRender();
      return;
    }

    if (e.button === 0 && (this.clickMode === "exclude" || this.clickMode === "pin")) {
      if (touchLike) this._startPan(p);
      this._startTap(p, e.pointerId, e.pointerType);
    }
  }

  _startPan(p) {
    this._drags = "pan";
    this._dragStart = { x: p.x, y: p.y };
    this._offsetStart = { x: this.offsetX, y: this.offsetY };
    this.canvas.style.cursor = "grabbing";
  }

  _startTap(p, pointerId, pointerType) {
    this._tap = {
      pointerId,
      pointerType,
      x: p.x,
      y: p.y,
      time: performance.now(),
      moved: false,
    };
  }

  _beginGesture() {
    const points = Array.from(this._pointers.values()).slice(0, 2);
    if (points.length < 2) return;
    const mid = {
      x: (points[0].x + points[1].x) / 2,
      y: (points[0].y + points[1].y) / 2,
    };
    const dist = Math.max(1, Math.hypot(
      points[0].x - points[1].x,
      points[0].y - points[1].y
    ));
    this._gesture = {
      startDist: dist,
      startScale: this.scale,
      anchor: this.screenToImage(mid.x, mid.y),
    };
    this._drags = "gesture";
    this._tap = null;
    this._roiDraft = null;
    this.canvas.style.cursor = "grabbing";
  }

  _onPointerMove(e) {
    if (!this.img) return;
    const p = this._localPoint(e);
    const tracked = this._pointers.get(e.pointerId);
    if (tracked) {
      tracked.x = p.x;
      tracked.y = p.y;
    }

    if (this._gesture && this._pointers.size >= 2) {
      e.preventDefault();
      const points = Array.from(this._pointers.values()).slice(0, 2);
      const mid = {
        x: (points[0].x + points[1].x) / 2,
        y: (points[0].y + points[1].y) / 2,
      };
      const dist = Math.max(1, Math.hypot(
        points[0].x - points[1].x,
        points[0].y - points[1].y
      ));
      const nextScale = Math.max(
        0.02,
        Math.min(40, this._gesture.startScale * (dist / this._gesture.startDist))
      );
      this.scale = nextScale;
      this.offsetX = mid.x - this._gesture.anchor.x * nextScale;
      this.offsetY = mid.y - this._gesture.anchor.y * nextScale;
      this._notifyZoom();
      this._requestRender();
      return;
    }

    if (this._drags === "pan") {
      e.preventDefault();
      const dx = p.x - this._dragStart.x;
      const dy = p.y - this._dragStart.y;
      if (this._tap && Math.hypot(dx, dy) > 10) this._tap.moved = true;
      this.offsetX = this._offsetStart.x + dx;
      this.offsetY = this._offsetStart.y + dy;
      this._requestRender();
      return;
    }

    if (this._drags === "roi_draw") {
      e.preventDefault();
      const ip = this.screenToImage(p.x, p.y);
      this._roiDraft = this._clampRoi({
        x0: this._roiStart.x,
        y0: this._roiStart.y,
        width: ip.x - this._roiStart.x,
        height: ip.y - this._roiStart.y,
      });
      this._requestRender();
      return;
    }

    if (
      this._pointers.size === 0 &&
      (e.pointerType === "mouse" || e.pointerType === "pen") &&
      p.x >= 0 && p.y >= 0 &&
      p.x <= this.canvas.clientWidth && p.y <= this.canvas.clientHeight
    ) {
      const ip = this.screenToImage(p.x, p.y);
      if (!this._insideImage(ip.x, ip.y)) return;
      clearTimeout(this._hoverTimer);
      this._hoverTimer = setTimeout(() => {
        if (this.cb.onHoverPixel) this.cb.onHoverPixel(ip.x, ip.y);
      }, 100);
    }
  }

  _onPointerUp(e) {
    const p = this._localPoint(e);
    const drag = this._drags;
    const tap = this._tap;

    this._pointers.delete(e.pointerId);
    try {
      this.canvas.releasePointerCapture(e.pointerId);
    } catch (_) {}

    if (this._gesture) {
      if (this._pointers.size < 2) {
        this._gesture = null;
        this._drags = null;
        this._tap = null;
        this.setClickMode(this.clickMode);
        this._requestRender();
      }
      return;
    }

    if (drag === "roi_draw") {
      const finished = this._roiDraft;
      this._roiDraft = null;
      this._drags = null;
      if (
        finished &&
        finished.width * this.scale >= 12 &&
        finished.height * this.scale >= 12 &&
        this.cb.onRoiFinished
      ) {
        this.cb.onRoiFinished(finished);
      }
      this._requestRender();
      return;
    }

    if (drag === "pan") {
      this._drags = null;
      this.setClickMode(this.clickMode);
      if (tap && !tap.moved && performance.now() - tap.time < 350) {
        this._handleTap(p, tap.pointerType);
      }
      this._tap = null;
      this._requestRender();
      return;
    }

    if (tap && !tap.moved && performance.now() - tap.time < 350) {
      this._handleTap(p, tap.pointerType);
    }
    this._tap = null;
  }

  _onPointerCancel(e) {
    this._pointers.delete(e.pointerId);
    if (this._pointers.size === 0) {
      this._drags = null;
      this._gesture = null;
      this._tap = null;
      this._roiDraft = null;
      this.setClickMode(this.clickMode);
      this._requestRender();
    }
  }

  _onLostPointerCapture(e) {
    this._pointers.delete(e.pointerId);
    if (this._pointers.size === 0) {
      this._gesture = null;
      this._drags = null;
      this._tap = null;
      this._roiDraft = null;
      this.setClickMode(this.clickMode);
      this._requestRender();
    }
  }

  _handleTap(p, pointerType) {
    const tolerance = pointerType === "mouse" ? 14 : (this.coarse ? 28 : 26);

    if (this.clickMode === "exclude" || this.clickMode === "pin") {
      const idx = this._pickStar(p.x, p.y, tolerance);
      if (idx !== null && this.cb.onStarClick) {
        this.cb.onStarClick(idx, this.clickMode);
        return;
      }
    }

    const ip = this.screenToImage(p.x, p.y);
    if (!this._insideImage(ip.x, ip.y)) return;

    if (this.cb.onPixelProbe) {
      this.cb.onPixelProbe(ip.x, ip.y);
    } else if (this.cb.onHoverPixel) {
      this.cb.onHoverPixel(ip.x, ip.y);
    }
  }

  _pickStar(sx, sy, tolerance = 14) {
    const stars = this.state?.stars || [];
    let bestIdx = null;
    let bestDist = tolerance;
    for (const s of stars) {
      const p = this.imageToScreen(s.x, s.y);
      const d = Math.hypot(p.x - sx, p.y - sy);
      if (d <= bestDist) {
        bestDist = d;
        bestIdx = s.index;
      }
    }
    return bestIdx;
  }

  render() {
    const rect = this.container.getBoundingClientRect();
    const ctx = this.ctx;
    ctx.clearRect(0, 0, rect.width, rect.height);
    if (!this.img) return;

    ctx.save();
    ctx.imageSmoothingEnabled = this.scale < 3;
    // 严格遵守 (-0.5, -0.5) 半像素中心对齐
    const origin = this.imageToScreen(-0.5, -0.5);
    ctx.drawImage(this.img, origin.x, origin.y, this.imgW * this.scale, this.imgH * this.scale);
    ctx.restore();

    const view = this.state?.config?.view || {};
    const stars = this.state?.stars || [];
    const rec = this.state?.recognition || null;
    const ms = this.markerScale;

    // 1. ROI 矩形框
    const activeRoi = this._roiDraft || (this.state?.config?.use_roi ? this.state?.config?.roi : null);
    if (activeRoi && (view.show_roi !== false || this._roiDraft)) {
      const tl = this.imageToScreen(activeRoi.x0 - 0.5, activeRoi.y0 - 0.5);
      ctx.save();
      ctx.strokeStyle = this._roiDraft ? "#38bdf8" : "#f59e0b";
      ctx.lineWidth = this._roiDraft ? 2.2 : 1.6;
      ctx.setLineDash([6, 4]);
      ctx.strokeRect(tl.x, tl.y, activeRoi.width * this.scale, activeRoi.height * this.scale);
      ctx.restore();
    }

    // 2. 绿色全视场重投影星点
    if (rec?.reprojection?.stars && view.show_reprojection !== false) {
      ctx.save();
      ctx.strokeStyle = "#22c55e";
      ctx.lineWidth = 1.4;
      for (const rs of rec.reprojection.stars) {
        const p = this.imageToScreen(rs.x, rs.y);
        ctx.beginPath();
        ctx.arc(p.x, p.y, 9 * ms, 0, Math.PI * 2);
        ctx.stroke();
        if (view.show_labels) {
          ctx.fillStyle = "#86efac";
          ctx.font = `${Math.round(10 * ms)}px monospace`;
          ctx.fillText(`HIP ${rs.star_id}`, p.x + 11 * ms, p.y + 3);
        }
      }
      ctx.restore();
    }

    // 3. 橙色种子星几何连线
    if (rec?.accepted && rec.matched_detection_indices?.length >= 3 && view.show_matched_lines !== false) {
      const pts = rec.matched_detection_indices.map((i) => stars[i]).filter(Boolean);
      ctx.save();
      ctx.strokeStyle = "#fb923c";
      ctx.lineWidth = 1.8;
      for (let i = 0; i < pts.length; i++) {
        for (let j = i + 1; j < pts.length; j++) {
          const a = this.imageToScreen(pts[i].x, pts[i].y);
          const b = this.imageToScreen(pts[j].x, pts[j].y);
          ctx.beginPath();
          ctx.moveTo(a.x, a.y);
          ctx.lineTo(b.x, b.y);
          ctx.stroke();
        }
      }
      ctx.restore();
    }

    // 4. 提取星点三态散点层
    if (stars.length > 0 && view.show_detections !== false) {
      ctx.save();
      for (const s of stars) {
        const p = this.imageToScreen(s.x, s.y);
        if (s.state === "excluded") {
          ctx.strokeStyle = "#ef4444";
          ctx.lineWidth = 1.8;
          ctx.beginPath();
          ctx.moveTo(p.x - 5 * ms, p.y - 5 * ms);
          ctx.lineTo(p.x + 5 * ms, p.y + 5 * ms);
          ctx.moveTo(p.x + 5 * ms, p.y - 5 * ms);
          ctx.lineTo(p.x - 5 * ms, p.y + 5 * ms);
          ctx.stroke();
        } else if (s.state === "pinned") {
          ctx.strokeStyle = "#06b6d4";
          ctx.lineWidth = 2;
          ctx.beginPath();
          ctx.moveTo(p.x, p.y - 7 * ms);
          ctx.lineTo(p.x + 7 * ms, p.y);
          ctx.lineTo(p.x, p.y + 7 * ms);
          ctx.lineTo(p.x - 7 * ms, p.y);
          ctx.closePath();
          ctx.stroke();
        } else {
          ctx.strokeStyle = "#facc15";
          ctx.lineWidth = 1.7;
          ctx.beginPath();
          ctx.arc(p.x, p.y, 6 * ms, 0, Math.PI * 2);
          ctx.stroke();
        }

        if (this.selectedStarIdx === s.index) {
          ctx.strokeStyle = "#ec4899";
          ctx.lineWidth = 2.2;
          ctx.strokeRect(p.x - 10 * ms, p.y - 10 * ms, 20 * ms, 20 * ms);
        }

        if (view.show_labels) {
          ctx.fillStyle = "#fde68a";
          ctx.font = `${Math.round(10 * ms)}px monospace`;
          ctx.fillText(`#${s.rank}`, p.x + 8 * ms, p.y - 6 * ms);
        }
      }
      ctx.restore();
    }
  }
}
