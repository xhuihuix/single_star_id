<template>
  <!-- 图层开关弹出面板 -->
  <div
    v-if="store.ui.drawers.layersPopover"
    class="hud-glass fixed bottom-22 right-4 z-40 rounded-2xl p-3.5 shadow-2xl w-64 flex flex-col gap-2"
  >
    <div class="text-xs font-semibold text-ui-muted px-1">叠加图层显隐</div>
    <button
      v-for="item in layerItems"
      :key="item.key"
      type="button"
      class="btn btn-sm h-11 justify-between rounded-xl px-3"
      :class="viewOpts[item.key] ? 'btn-primary' : 'btn-ghost bg-white/5'"
      @click="toggleLayer(item.key)"
    >
      <span>{{ item.label }}</span>
      <span class="text-xs">{{ viewOpts[item.key] ? "显示" : "隐藏" }}</span>
    </button>
  </div>

  <!-- 底部拇指 Dock -->
  <nav
    class="fixed bottom-4 left-1/2 -translate-x-1/2 z-30 max-w-[96vw] flex flex-wrap items-center justify-center gap-2 pointer-events-auto"
    aria-label="主操作栏"
  >
    <!-- 左段：画布交互模式 4 选 1 分段胶囊 -->
    <div class="hud-glass rounded-2xl p-1 flex items-center gap-1">
      <button
        v-for="m in modes"
        :key="m.id"
        type="button"
        class="touch-target px-3.5 h-11 rounded-xl text-sm font-medium transition flex items-center gap-1.5 cursor-pointer"
        :class="
          store.ui.clickMode === m.id
            ? 'bg-blue-600 text-white shadow'
            : 'text-slate-300 hover:bg-white/10'
        "
        @click="store.ui.clickMode = m.id"
      >
        <component :is="m.icon" class="w-4 h-4" />
        <span>{{ m.label }}</span>
      </button>

      <button
        v-if="hasRoi"
        type="button"
        class="btn btn-ghost btn-xs h-10 px-2.5 text-sky-300"
        title="清除当前矩形 ROI"
        @click="clearRoi"
      >
        清ROI
      </button>
    </div>

    <!-- 右段：提取 / 识别 / 图层 -->
    <div class="hud-glass rounded-2xl p-1 flex items-center gap-1.5">
      <button
        type="button"
        class="btn btn-ghost h-11 rounded-xl px-3.5 text-sm"
        :class="stale?.detection ? 'border border-amber-400/70 text-amber-300' : ''"
        @click="runDetect"
      >
        提取{{ detCount !== null ? ` (${detCount})` : "" }}
      </button>

      <button
        type="button"
        class="btn btn-ghost h-11 rounded-xl px-3.5 text-sm"
        :class="stale?.recognition ? 'border border-amber-400/70 text-amber-300' : ''"
        @click="runIdentify"
      >
        识别
      </button>

      <button
        type="button"
        class="btn btn-primary h-11 rounded-xl px-4 text-sm font-semibold flex items-center gap-1.5"
        @click="runQuickPipeline"
      >
        <Sparkles class="w-4 h-4" />
        <span>一键识别</span>
      </button>

      <button
        type="button"
        class="btn btn-ghost btn-square h-11 w-11 rounded-xl"
        :class="store.ui.drawers.layersPopover ? 'text-blue-400 bg-white/10' : ''"
        title="图层显隐"
        @click="toggleLayers"
      >
        <Layers class="w-5 h-5" />
      </button>
    </div>
  </nav>
</template>

<script setup>
import { computed } from "vue";
import { Crosshair, Hand, Layers, Pin, Sparkles, SquareDashed } from "lucide-vue-next";
import {
  closeAllPopovers,
  runDetect,
  runIdentify,
  runQuickPipeline,
  store,
  updateConfig,
} from "../stores/session.js";

const modes = [
  { id: "browse", label: "浏览", icon: Hand },
  { id: "roi", label: "ROI", icon: SquareDashed },
  { id: "exclude", label: "剔除", icon: Crosshair },
  { id: "pin", label: "锁定", icon: Pin },
];

const layerItems = [
  { key: "show_roi", label: "矩形 ROI 框" },
  { key: "show_detections", label: "提取星点" },
  { key: "show_matched_lines", label: "匹配几何连线" },
  { key: "show_reprojection", label: "全视场重投影" },
  { key: "show_labels", label: "星号 / 编号标签" },
];

const viewOpts = computed(() => store.state?.config?.view || {});
const stale = computed(() => store.state?.stale || {});
const detCount = computed(() => store.state?.detection?.count ?? null);
const hasRoi = computed(() => Boolean(store.state?.config?.use_roi && store.state?.config?.roi));

function toggleLayers() {
  const next = !store.ui.drawers.layersPopover;
  closeAllPopovers();
  store.ui.drawers.layersPopover = next;
}

async function toggleLayer(key) {
  await updateConfig({ view: { [key]: !viewOpts.value[key] } });
}

async function clearRoi() {
  await updateConfig({ use_roi: false, roi: null }, "已清除矩形 ROI");
}
</script>
