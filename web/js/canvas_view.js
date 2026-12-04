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

    this._dragMode = null; // pan | roi_draw
    this._dragStart = { x: 0, y: 0 };
    this._offsetStart = { x: 0, y: 0 };
    this._roiDraft = null;
    this._hoverTimer = null;

    this._bindEvents();
    this.resize();
  }

  resize() {
    const rect = this.container.getBoundingClientRect();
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
    const pad = 16;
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

  _bindEvents() {
    window.addEventListener("resize", () => this.resize());

    this.canvas.addEventListener("wheel", (e) => {
      if (!this.img) return;
      e.preventDefault();
      const rect = this.canvas.getBoundingClientRect();
      const mx = e.clientX - rect.left;
      const my = e.clientY - rect.top;
      const factor = e.deltaY < 0 ? 1.18 : 1 / 1.18;
      const nextScale = Math.max(0.02, Math.min(40, this.scale * factor));
      const ix = (mx - this.offsetX) / this.scale;
      const iy = (my - this.offsetY) / this.scale;
      this.scale = nextScale;
      this.offsetX = mx - ix * this.scale;
      this.offsetY = my - iy * this.scale;
      this._notifyZoom();
      this.render();
    }, { passive: false });

    this.canvas.addEventListener("mousedown", (e) => {
      if (!this.img) return;
      const rect = this.canvas.getBoundingClientRect();
      const sx = e.clientX - rect.left;
      const sy = e.clientY - rect.top;

      if (e.button === 1 || e.button === 2 || (e.button === 0 && this.clickMode === "browse")) {
        this._dragMode = "pan";
        this._dragStart = { x: sx, y: sy };
        this._offsetStart = { x: this.offsetX, y: this.offsetY };
        this.canvas.style.cursor = "grabbing";
        return;
      }

      if (e.button === 0 && this.clickMode === "draw_roi") {
        const pt = this.screenToImage(sx, sy);
        this._dragMode = "roi_draw";
        this._dragStart = pt;
        this._roiDraft = { x0: pt.x, y0: pt.y, width: 1, height: 1 };
        return;
      }

      if (e.button === 0 && (this.clickMode === "exclude" || this.clickMode === "pin")) {
        const idx = this._pickStar(sx, sy);
        if (idx !== null && this.cb.onStarClick) {
          this.cb.onStarClick(idx, this.clickMode);
        }
      }
    });

    window.addEventListener("mousemove", (e) => {
      if (!this.img) return;
      const rect = this.canvas.getBoundingClientRect();
      const sx = e.clientX - rect.left;
      const sy = e.clientY - rect.top;

      if (this._dragMode === "pan") {
        this.offsetX = this._offsetStart.x + (sx - this._dragStart.x);
        this.offsetY = this._offsetStart.y + (sy - this._dragStart.y);
        this.render();
        return;
      }

      if (this._dragMode === "roi_draw") {
        const pt = this.screenToImage(sx, sy);
        const x0 = Math.min(this._dragStart.x, pt.x);
        const y0 = Math.min(this._dragStart.y, pt.y);
        const w = Math.max(1, Math.abs(pt.x - this._dragStart.x));
        const h = Math.max(1, Math.abs(pt.y - this._dragStart.y));
        this._roiDraft = { x0, y0, width: w, height: h };
        this.render();
        return;
      }

      if (sx >= 0 && sy >= 0 && sx <= rect.width && sy <= rect.height && this.cb.onHoverPixel) {
        const pt = this.screenToImage(sx, sy);
        clearTimeout(this._hoverTimer);
        this._hoverTimer = setTimeout(() => this.cb.onHoverPixel(pt.x, pt.y), 40);
      }
    });

    window.addEventListener("mouseup", () => {
      if (this._dragMode === "pan") {
        this._dragMode = null;
        this.setClickMode(this.clickMode);
      } else if (this._dragMode === "roi_draw") {
        this._dragMode = null;
        const finished = this._roiDraft;
        this._roiDraft = null;
        if (finished && finished.width >= 4 && finished.height >= 4 && this.cb.onRoiFinished) {
          this.cb.onRoiFinished(finished);
        }
        this.render();
      }
    });

    this.canvas.addEventListener("dblclick", () => this.resetView());
    this.canvas.addEventListener("contextmenu", (e) => e.preventDefault());
  }

  _pickStar(sx, sy) {
    const stars = this.state?.stars || [];
    let bestIdx = null;
    let bestDist = 14; // 14px 屏幕点击容差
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

    // 1. ROI 矩形框
    const activeRoi = this._roiDraft || (this.state?.config?.use_roi ? this.state?.config?.roi : null);
    if (activeRoi && (view.show_roi !== false || this._roiDraft)) {
      const tl = this.imageToScreen(activeRoi.x0 - 0.5, activeRoi.y0 - 0.5);
      ctx.save();
      ctx.strokeStyle = this._roiDraft ? "#38bdf8" : "#f59e0b";
      ctx.lineWidth = 1.6;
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
        ctx.arc(p.x, p.y, 9, 0, Math.PI * 2);
        ctx.stroke();
        if (view.show_labels) {
          ctx.fillStyle = "#86efac";
          ctx.font = "10px monospace";
          ctx.fillText(`HIP ${rs.star_id}`, p.x + 11, p.y + 3);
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
          ctx.lineWidth = 1.6;
          ctx.beginPath();
          ctx.moveTo(p.x - 5, p.y - 5);
          ctx.lineTo(p.x + 5, p.y + 5);
          ctx.moveTo(p.x + 5, p.y - 5);
          ctx.lineTo(p.x - 5, p.y + 5);
          ctx.stroke();
        } else if (s.state === "pinned") {
          ctx.strokeStyle = "#06b6d4";
          ctx.lineWidth = 1.8;
          ctx.beginPath();
          ctx.moveTo(p.x, p.y - 7);
          ctx.lineTo(p.x + 7, p.y);
          ctx.lineTo(p.x, p.y + 7);
          ctx.lineTo(p.x - 7, p.y);
          ctx.closePath();
          ctx.stroke();
        } else {
          ctx.strokeStyle = "#facc15";
          ctx.lineWidth = 1.5;
          ctx.beginPath();
          ctx.arc(p.x, p.y, 6, 0, Math.PI * 2);
          ctx.stroke();
        }

        if (this.selectedStarIdx === s.index) {
          ctx.strokeStyle = "#ec4899";
          ctx.lineWidth = 2;
          ctx.strokeRect(p.x - 10, p.y - 10, 20, 20);
        }

        if (view.show_labels) {
          ctx.fillStyle = "#fde68a";
          ctx.font = "10px monospace";
          ctx.fillText(`#${s.rank}`, p.x + 8, p.y - 6);
        }
      }
      ctx.restore();
    }
  }
}
