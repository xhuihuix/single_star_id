<template>
  <div
    ref="containerRef"
    class="relative w-full h-full overflow-hidden bg-black"
    @dragover.prevent="isDragOver = true"
    @dragleave="isDragOver = false"
    @drop.prevent="handleDrop"
  >
    <!-- 空状态：相机联机 / 导入引导 -->
    <div
      v-if="!frame"
      class="absolute inset-0 z-10 flex flex-col items-center justify-center p-6 pointer-events-none"
    >
      <div class="max-w-xl w-full grid grid-cols-1 sm:grid-cols-2 gap-4 pointer-events-auto">
        <button
          type="button"
          class="hud-glass rounded-2xl p-6 text-left hover:border-blue-400/60 active:scale-[0.98] transition flex flex-col gap-3 cursor-pointer"
          @click="store.ui.drawers.watchPopover = true"
        >
          <div class="w-12 h-12 rounded-xl bg-blue-500/20 text-blue-400 flex items-center justify-center">
            <Camera class="w-6 h-6" />
          </div>
          <div class="text-lg font-semibold">连接相机热文件夹</div>
          <p class="text-sm text-ui-muted leading-relaxed">
            配合 EOS Utility 等联机软件，相机拍摄后自动导入平板并提取识别。
          </p>
        </button>

        <label
          class="hud-glass rounded-2xl p-6 text-left hover:border-emerald-400/60 active:scale-[0.98] transition flex flex-col gap-3 cursor-pointer"
        >
          <div class="w-12 h-12 rounded-xl bg-emerald-500/20 text-emerald-400 flex items-center justify-center">
            <FolderOpen class="w-6 h-6" />
          </div>
          <div class="text-lg font-semibold">从平板导入星图</div>
          <p class="text-sm text-ui-muted leading-relaxed">
            支持 16-bit TIFF、PNG、JPEG，或直接将星图文件拖入画布。
          </p>
          <input
            type="file"
            accept=".tif,.tiff,.png,.jpg,.jpeg"
            class="hidden"
            @change="handleFileSelect"
          />
        </label>
      </div>
    </div>

    <!-- 拖拽高亮遮罩 -->
    <div
      v-if="isDragOver"
      class="absolute inset-0 z-30 border-4 border-dashed border-blue-400 bg-blue-950/30 flex items-center justify-center pointer-events-none"
    >
      <div class="hud-glass px-6 py-4 rounded-2xl text-lg font-semibold">释放以导入星图</div>
    </div>

    <!-- Konva 全屏画布 -->
    <v-stage
      v-if="stageWidth > 0 && stageHeight > 0"
      ref="stageRef"
      class="touch-none"
      :config="stageConfig"
      @wheel="handleWheel"
      @touchstart="handleTouchStart"
      @touchmove="handleTouchMove"
      @touchend="handleTouchEnd"
      @touchcancel="cancelTouch"
      @mousedown="handleMouseDown"
      @mousemove="handleMouseMove"
      @mouseup="handleMouseUp"
      @dblclick="fitView"
    >
      <!-- 1. 底层星图图像 -->
      <v-layer :config="{ imageSmoothingEnabled: false }">
        <v-image
          v-if="loadedImage"
          :config="{
            image: loadedImage,
            x: 0,
            y: 0,
            width: frame?.width || 0,
            height: frame?.height || 0,
            listening: false,
          }"
        />
      </v-layer>

      <!-- 2. ROI 矩形与 Konva Transformer 手柄 -->
      <v-layer v-if="viewOpts.show_roi">
        <v-rect
          v-if="roiDraft"
          :config="{
            x: roiDraft.x0,
            y: roiDraft.y0,
            width: roiDraft.width,
            height: roiDraft.height,
            stroke: '#38bdf8',
            strokeWidth: strokePx(2),
            dash: [strokePx(6), strokePx(4)],
            listening: false,
          }"
        />
        <v-rect
          v-else-if="activeRoi"
          ref="roiRectRef"
          :config="{
            x: activeRoi.x0,
            y: activeRoi.y0,
            width: activeRoi.width,
            height: activeRoi.height,
            stroke: '#38bdf8',
            strokeWidth: strokePx(2),
            fill: 'rgba(56, 189, 248, 0.06)',
            draggable: clickMode === 'roi',
            name: 'roi-rect',
          }"
          @dragend="commitRoiFromNode"
          @transformend="commitRoiFromNode"
        />
        <v-transformer
          v-if="clickMode === 'roi' && activeRoi"
          ref="roiTransformerRef"
          :config="{
            rotateEnabled: false,
            keepRatio: false,
            enabledAnchors: ['top-left', 'top-right', 'bottom-left', 'bottom-right'],
            flipEnabled: false,
            anchorSize: markerPx(24),
            anchorCornerRadius: markerPx(6),
            anchorStroke: '#38bdf8',
            anchorFill: '#0f172a',
            borderStroke: '#38bdf8',
            ignoreStroke: true,
          }"
        />
      </v-layer>

      <!-- 3. 匹配几何连线 -->
      <v-layer v-if="viewOpts.show_matched_lines && matchedSegments.length">
        <v-line
          v-for="(seg, idx) in matchedSegments"
          :key="'seg-' + idx"
          :config="{
            points: seg,
            stroke: '#f59e0b',
            strokeWidth: strokePx(2),
            opacity: 0.9,
            listening: false,
          }"
        />
      </v-layer>

      <!-- 4. 全视场重投影绿色圆圈 -->
      <v-layer v-if="viewOpts.show_reprojection && reprojStars.length">
        <v-circle
          v-for="rs in reprojStars"
          :key="'rp-' + rs.star_id"
          :config="{
            x: rs.x,
            y: rs.y,
            radius: markerPx(10),
            stroke: '#22c55e',
            strokeWidth: strokePx(1.6),
            listening: false,
          }"
        />
      </v-layer>

      <!-- 5. 提取星点三态标注与点击交互 -->
      <v-layer v-if="viewOpts.show_detections && stars.length">
        <v-group
          v-for="s in stars"
          :key="'star-' + s.index"
          :config="{ x: s.x, y: s.y }"
          @click="onStarTap(s, $event)"
          @tap="onStarTap(s, $event)"
        >
          <!-- 透明大触控热区，便于手指点选 -->
          <v-circle :config="{ radius: markerPx(18), fill: 'rgba(0,0,0,0.001)' }" />

          <!-- 选中高亮粉框 -->
          <v-rect
            v-if="selectedStarIdx === s.index"
            :config="{
              x: -markerPx(14),
              y: -markerPx(14),
              width: markerPx(28),
              height: markerPx(28),
              stroke: '#ec4899',
              strokeWidth: strokePx(2),
            }"
          />

          <!-- 可用：黄色圆圈 -->
          <v-circle
            v-if="s.state === 'active'"
            :config="{
              radius: markerPx(8),
              stroke: '#facc15',
              strokeWidth: strokePx(1.8),
            }"
          />

          <!-- 锁定：青色菱形 -->
          <v-regular-polygon
            v-else-if="s.state === 'pinned'"
            :config="{
              sides: 4,
              radius: markerPx(10),
              stroke: '#06b6d4',
              strokeWidth: strokePx(2),
            }"
          />

          <!-- 剔除：红色叉 -->
          <template v-else>
            <v-line
              :config="{
                points: [-markerPx(6), -markerPx(6), markerPx(6), markerPx(6)],
                stroke: '#ef4444',
                strokeWidth: strokePx(2),
              }"
            />
            <v-line
              :config="{
                points: [markerPx(6), -markerPx(6), -markerPx(6), markerPx(6)],
                stroke: '#ef4444',
                strokeWidth: strokePx(2),
              }"
            />
          </template>

          <!-- 可选编号/星号标签 -->
          <v-text
            v-if="viewOpts.show_labels"
            :config="{
              x: markerPx(10),
              y: -markerPx(8),
              text: s.matched_star_id ? `#${s.rank} (${s.matched_star_id})` : `#${s.rank}`,
              fontSize: markerPx(12),
              fill: '#e2e8f0',
              listening: false,
            }"
          />
        </v-group>
      </v-layer>
    </v-stage>

    <!-- 浏览模式下点击星点弹出的迷你气泡菜单 -->
    <div
      v-if="starPopover"
      class="hud-glass fixed z-40 rounded-2xl p-3 shadow-2xl w-56 flex flex-col gap-2"
      :style="{ left: `${starPopover.screenX}px`, top: `${starPopover.screenY}px` }"
    >
      <div class="flex items-center justify-between text-xs text-slate-300">
        <span class="font-semibold text-sm text-white">星点 #{{ starPopover.star.rank }}</span>
        <span>SNR {{ starPopover.star.peak_snr.toFixed(1) }}</span>
      </div>
      <div v-if="starPopover.star.matched_star_id" class="text-xs text-emerald-400">
        匹配星号: {{ starPopover.star.matched_star_id }}
      </div>
      <div class="grid grid-cols-3 gap-1.5 pt-1">
        <button
          type="button"
          class="btn btn-xs h-10 bg-cyan-600/30 border-cyan-500/40 text-cyan-200"
          @click="handlePopoverAction('toggle_pin')"
        >
          {{ starPopover.star.state === 'pinned' ? '取消锁定' : '锁定' }}
        </button>
        <button
          type="button"
          class="btn btn-xs h-10 bg-rose-600/30 border-rose-500/40 text-rose-200"
          @click="handlePopoverAction('toggle_exclude')"
        >
          {{ starPopover.star.state === 'excluded' ? '恢复' : '剔除' }}
        </button>
        <button
          type="button"
          class="btn btn-xs h-10 bg-slate-700/60 border-slate-500/40 text-slate-200"
          @click="focusStar(starPopover.star)"
        >
          放大
        </button>
      </div>
    </div>

    <!-- 左下角极简信息浮标 -->
    <div
      v-if="frame"
      class="hud-glass fixed left-3 bottom-20 sm:bottom-5 z-20 rounded-xl px-3 py-1.5 text-xs text-slate-300 flex items-center gap-3 pointer-events-none"
    >
      <span>缩放 {{ store.ui.zoomPercent }}%</span>
      <span v-if="store.ui.pixelReadout">{{ store.ui.pixelReadout }}</span>
    </div>
  </div>
</template>

<script setup>
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from "vue";
import Konva from "konva";
import { Camera, FolderOpen } from "lucide-vue-next";
import { api } from "../api/client.js";
import { openLocalFile, store, toggleStarState, updateConfig } from "../stores/session.js";

const containerRef = ref(null);
const stageRef = ref(null);
const roiRectRef = ref(null);
const roiTransformerRef = ref(null);

const stageWidth = ref(0);
const stageHeight = ref(0);
const stagePos = ref({ x: 0, y: 0 });
const stageScale = ref(1);

const loadedImage = ref(null);
const isDragOver = ref(false);
const roiDraft = ref(null);
const starPopover = ref(null);

let drawingRoiStart = null;
let lastTouchCenter = null;
let lastTouchDist = 0;
let panStart = null;
let pixelAbort = null;
let resizeObserver = null;
let previewRequest = 0;
let loadedFrameId = null;

Konva.hitOnDragEnabled = true;

const frame = computed(() => store.state?.frame || null);
const viewOpts = computed(
  () =>
    store.state?.config?.view || {
      show_roi: true,
      show_detections: true,
      show_matched_lines: true,
      show_reprojection: true,
      show_labels: false,
    }
);
const stars = computed(() => store.state?.stars || []);
const reprojStars = computed(() => store.state?.recognition?.reprojection?.stars || []);
const activeRoi = computed(() =>
  store.state?.config?.use_roi ? store.state?.config?.roi : null
);
const clickMode = computed(() => store.ui.clickMode);
const selectedStarIdx = computed(() => store.ui.selectedStarIdx);

const matchedSegments = computed(() => {
  const rec = store.state?.recognition;
  if (!rec?.accepted || !rec.matched_detection_indices?.length) return [];
  const idxSet = rec.matched_detection_indices;
  const byIndex = new Map(stars.value.map((s) => [s.index, s]));
  const pts = idxSet.map((i) => byIndex.get(i)).filter(Boolean);
  const segs = [];
  for (let i = 0; i < pts.length; i++) {
    for (let j = i + 1; j < pts.length; j++) {
      segs.push([pts[i].x, pts[i].y, pts[j].x, pts[j].y]);
    }
  }
  return segs;
});

const stageConfig = computed(() => ({
  width: stageWidth.value,
  height: stageHeight.value,
  x: stagePos.value.x,
  y: stagePos.value.y,
  scaleX: stageScale.value,
  scaleY: stageScale.value,
}));

function strokePx(px) {
  return px / Math.max(0.05, stageScale.value);
}

function markerPx(px) {
  return px / Math.max(0.05, stageScale.value);
}

function fitView() {
  if (!frame.value || !stageWidth.value || !stageHeight.value) return;
  const pad = 28;
  const sx = (stageWidth.value - pad * 2) / frame.value.width;
  const sy = (stageHeight.value - pad * 2) / frame.value.height;
  const s = Math.max(0.02, Math.min(sx, sy));
  stageScale.value = s;
  stagePos.value = {
    x: (stageWidth.value - frame.value.width * s) / 2,
    y: (stageHeight.value - frame.value.height * s) / 2,
  };
  store.ui.zoomPercent = Math.round(s * 100);
}

function loadPreview() {
  const request = ++previewRequest;
  if (!frame.value) {
    loadedImage.value = null;
    loadedFrameId = null;
    return;
  }
  const frameId = frame.value.frame_id;
  const url = api.previewUrl(
    frame.value.frame_id,
    store.ui.stretch.loPct,
    store.ui.stretch.hiPct,
    store.ui.previewRevisionKey
  );
  const img = new Image();
  img.onload = () => {
    if (request !== previewRequest) return;
    const newFrame = frameId !== loadedFrameId;
    loadedFrameId = frameId;
    loadedImage.value = img;
    if (newFrame) fitView();
  };
  img.src = url;
}

watch(
  () => [frame.value?.frame_id, frame.value?.revision, store.ui.previewRevisionKey],
  ([frameId, revision], previous) => {
    starPopover.value = null;
    if (frameId !== previous?.[0] || revision !== previous?.[1]) pixelAbort?.abort();
    loadPreview();
  },
  { immediate: true }
);

watch(
  () => [clickMode.value, activeRoi.value],
  async () => {
    await nextTick();
    const tr = roiTransformerRef.value?.getNode?.();
    const rect = roiRectRef.value?.getNode?.();
    if (tr && rect) {
      tr.nodes([rect]);
      tr.getLayer()?.batchDraw();
    }
  }
);

watch(
  () => store.ui.focusRequest,
  (req) => {
    if (!req || !stageWidth.value || !stageHeight.value) return;
    const targetScale = Math.max(stageScale.value, 3.5);
    stageScale.value = targetScale;
    stagePos.value = {
      x: stageWidth.value / 2 - req.x * targetScale,
      y: stageHeight.value / 2 - req.y * targetScale,
    };
    store.ui.zoomPercent = Math.round(targetScale * 100);
  }
);

function handleWheel(e) {
  e.evt.preventDefault();
  const stage = stageRef.value?.getStage();
  if (!stage) return;
  const oldScale = stageScale.value;
  const pointer = stage.getPointerPosition();
  if (!pointer) return;
  const factor = e.evt.deltaY < 0 ? 1.16 : 1 / 1.16;
  const nextScale = Math.max(0.02, Math.min(40, oldScale * factor));
  const pointTo = {
    x: (pointer.x - stagePos.value.x) / oldScale,
    y: (pointer.y - stagePos.value.y) / oldScale,
  };
  stageScale.value = nextScale;
  stagePos.value = {
    x: pointer.x - pointTo.x * nextScale,
    y: pointer.y - pointTo.y * nextScale,
  };
  store.ui.zoomPercent = Math.round(nextScale * 100);
}

function getTouchPair(touches) {
  const rect = containerRef.value.getBoundingClientRect();
  const p1 = { x: touches[0].clientX - rect.left, y: touches[0].clientY - rect.top };
  const p2 = { x: touches[1].clientX - rect.left, y: touches[1].clientY - rect.top };
  return {
    center: { x: (p1.x + p2.x) / 2, y: (p1.y + p2.y) / 2 },
    dist: Math.hypot(p2.x - p1.x, p2.y - p1.y),
  };
}

function handleTouchStart(e) {
  starPopover.value = null;
  if (e.evt.touches.length === 2) {
    cancelTouch();
    const { center, dist } = getTouchPair(e.evt.touches);
    lastTouchCenter = center;
    lastTouchDist = dist;
  } else if (e.evt.touches.length === 1) {
    startCanvasGesture(e);
  }
}

function handleTouchMove(e) {
  if (e.evt.touches.length === 2) {
    e.evt.preventDefault();
    const { center, dist } = getTouchPair(e.evt.touches);
    if (!lastTouchCenter || !lastTouchDist) {
      lastTouchCenter = center;
      lastTouchDist = dist;
      return;
    }
    const oldScale = stageScale.value;
    const nextScale = Math.max(0.02, Math.min(40, oldScale * (dist / lastTouchDist)));
    const pointTo = {
      x: (lastTouchCenter.x - stagePos.value.x) / oldScale,
      y: (lastTouchCenter.y - stagePos.value.y) / oldScale,
    };
    stageScale.value = nextScale;
    stagePos.value = {
      x: center.x - pointTo.x * nextScale,
      y: center.y - pointTo.y * nextScale,
    };
    store.ui.zoomPercent = Math.round(nextScale * 100);
    lastTouchCenter = center;
    lastTouchDist = dist;
  } else if (e.evt.touches.length === 1 && drawingRoiStart) {
    updateRoiDraft();
  } else if (e.evt.touches.length === 1 && panStart) {
    movePan();
  }
}

function handleTouchEnd() {
  if (!lastTouchCenter && !drawingRoiStart && !panStart?.moved) {
    const pt = pointerToImage();
    if (pt) probePixel(pt.x, pt.y);
  }
  lastTouchCenter = null;
  lastTouchDist = 0;
  if (drawingRoiStart) finishRoiDraft();
  panStart = null;
}

function cancelTouch() {
  lastTouchCenter = null;
  lastTouchDist = 0;
  drawingRoiStart = null;
  roiDraft.value = null;
  panStart = null;
}

function handleMouseDown(e) {
  starPopover.value = null;
  if (e.evt.button === 0) startCanvasGesture(e);
}

function startCanvasGesture(e) {
  const stage = stageRef.value?.getStage();
  if (frame.value && clickMode.value === "browse" && e.target === stage) {
    const pointer = stage.getPointerPosition();
    if (pointer) panStart = { pointer: { ...pointer }, position: stagePos.value, moved: false };
  }
  if (clickMode.value === "roi" && !activeRoi.value) {
    const pt = pointerToImage();
    if (pt) {
      drawingRoiStart = pt;
      roiDraft.value = { x0: pt.x, y0: pt.y, width: 1, height: 1 };
    }
  }
}

function movePan() {
  const pointer = stageRef.value?.getStage()?.getPointerPosition();
  if (!pointer || !panStart) return;
  const dx = pointer.x - panStart.pointer.x;
  const dy = pointer.y - panStart.pointer.y;
  if (!panStart.moved && Math.hypot(dx, dy) < 3) return;
  panStart.moved = true;
  stagePos.value = { x: panStart.position.x + dx, y: panStart.position.y + dy };
}

function handleMouseMove() {
  if (drawingRoiStart) {
    updateRoiDraft();
    return;
  }
  if (panStart) {
    movePan();
    return;
  }
  const pt = pointerToImage();
  if (pt && frame.value && pt.x >= 0 && pt.y >= 0 && pt.x <= frame.value.width && pt.y <= frame.value.height) {
    probePixel(pt.x, pt.y);
  }
}

function handleMouseUp() {
  if (drawingRoiStart) finishRoiDraft();
  panStart = null;
}

function pointerToImage() {
  const stage = stageRef.value?.getStage();
  const pos = stage?.getPointerPosition();
  if (!pos) return null;
  return {
    x: (pos.x - stage.x()) / stage.scaleX(),
    y: (pos.y - stage.y()) / stage.scaleY(),
  };
}

function updateRoiDraft() {
  const pt = pointerToImage();
  if (!pt || !drawingRoiStart) return;
  roiDraft.value = {
    x0: Math.min(drawingRoiStart.x, pt.x),
    y0: Math.min(drawingRoiStart.y, pt.y),
    width: Math.max(4, Math.abs(pt.x - drawingRoiStart.x)),
    height: Math.max(4, Math.abs(pt.y - drawingRoiStart.y)),
  };
}

async function finishRoiDraft() {
  const draft = roiDraft.value;
  drawingRoiStart = null;
  roiDraft.value = null;
  if (!draft || draft.width < 8 || draft.height < 8) return;
  await updateConfig({ use_roi: true, roi: draft }, "已更新矩形 ROI");
}

async function commitRoiFromNode(e) {
  const node = e.target;
  const roi = {
    x0: node.x(),
    y0: node.y(),
    width: Math.max(8, node.width() * node.scaleX()),
    height: Math.max(8, node.height() * node.scaleY()),
  };
  node.scaleX(1);
  node.scaleY(1);
  node.width(roi.width);
  node.height(roi.height);
  await updateConfig({ use_roi: true, roi });
}

async function onStarTap(star, evt) {
  if (clickMode.value === "roi") return;
  evt.cancelBubble = true;
  store.ui.selectedStarIdx = star.index;
  if (clickMode.value === "exclude") {
    await toggleStarState(star.index, "toggle_exclude");
    return;
  }
  if (clickMode.value === "pin") {
    await toggleStarState(star.index, "toggle_pin");
    return;
  }
  // 浏览模式下弹出触控气泡菜单
  const rect = containerRef.value.getBoundingClientRect();
  const screenX = Math.min(
    rect.width - 236,
    Math.max(12, star.x * stageScale.value + stagePos.value.x + 14)
  );
  const screenY = Math.min(
    rect.height - 160,
    Math.max(64, star.y * stageScale.value + stagePos.value.y - 20)
  );
  starPopover.value = { star, screenX, screenY };
}

async function handlePopoverAction(action) {
  if (!starPopover.value) return;
  const idx = starPopover.value.star.index;
  starPopover.value = null;
  await toggleStarState(idx, action);
}

function focusStar(star) {
  starPopover.value = null;
  store.ui.focusRequest = { x: star.x, y: star.y, ts: Date.now() };
}

async function probePixel(x, y) {
  if (!frame.value) return;
  pixelAbort?.abort();
  pixelAbort = new AbortController();
  try {
    const p = await api.getPixel(frame.value.frame_id, x, y, pixelAbort.signal);
    if (p.inside) {
      store.ui.pixelReadout = `[${p.ix}, ${p.iy}] DN=${Number(p.dn).toFixed(0)}`;
    }
  } catch {
    // 忽略中止错误
  }
}

function handleFileSelect(e) {
  const file = e.target.files?.[0];
  if (file) openLocalFile(file);
  e.target.value = "";
}

function handleDrop(e) {
  isDragOver.value = false;
  const file = e.dataTransfer?.files?.[0];
  if (file) openLocalFile(file);
}

onMounted(() => {
  resizeObserver = new ResizeObserver((entries) => {
    const rect = entries[0]?.contentRect;
    if (!rect) return;
    stageWidth.value = rect.width;
    stageHeight.value = rect.height;
  });
  if (containerRef.value) resizeObserver.observe(containerRef.value);
});

onUnmounted(() => {
  resizeObserver?.disconnect();
  pixelAbort?.abort();
});
</script>
