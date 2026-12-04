<template>
  <header class="fixed top-3 left-3 right-3 z-30 flex items-center justify-between gap-2 pointer-events-none">
    <!-- 左侧：品牌 + 相机联机/导图 -->
    <div class="flex items-center gap-2 pointer-events-auto">
      <div class="hud-glass rounded-2xl px-3.5 h-12 flex items-center gap-2.5">
        <span
          class="w-2.5 h-2.5 rounded-full"
          :class="{
            'bg-emerald-400 shadow-[0_0_8px_#34d399]': store.wsStatus === 'connected',
            'bg-amber-400 animate-pulse': store.wsStatus === 'connecting',
            'bg-rose-500': store.wsStatus === 'disconnected',
          }"
        ></span>
        <span class="font-bold tracking-wide text-sm sm:text-base">SingleStarID</span>
      </div>

      <!-- 相机联机/导图入口 -->
      <button
        type="button"
        class="hud-glass touch-target rounded-2xl px-3.5 h-12 flex items-center gap-2 text-sm font-medium cursor-pointer"
        :class="watch?.active ? 'border-emerald-500/60 text-emerald-300' : ''"
        @click="toggleWatchPopover"
      >
        <Camera class="w-4 h-4" />
        <span>{{ watch?.active ? "联机监听中" : "导图 / 联机" }}</span>
      </button>

      <!-- 锁定当前帧（防止相机连拍打断看图） -->
      <button
        v-if="watch?.active"
        type="button"
        class="hud-glass touch-target rounded-2xl px-3 h-12 flex items-center gap-1.5 text-xs font-medium cursor-pointer"
        :class="watch.locked ? 'border-amber-400/70 text-amber-300' : 'text-slate-300'"
        :aria-pressed="watch.locked"
        aria-label="锁定当前帧"
        @click="toggleWatchLock"
      >
        <Lock v-if="watch.locked" class="w-4 h-4" />
        <Unlock v-else class="w-4 h-4" />
        <span class="hidden md:inline">{{ watch.locked ? "已锁定视图" : "跟随新图" }}</span>
      </button>

      <!-- 后台新图待切换提示 -->
      <button
        v-if="watch?.pending"
        type="button"
        class="btn btn-sm h-11 rounded-2xl bg-amber-500 text-black font-semibold border-0"
        @click="applyPendingWatchFrame"
      >
        切到最新帧
      </button>
    </div>

    <!-- 中间：当前帧与 EXIF 快捷校准 -->
    <div v-if="frame" class="hidden lg:flex items-center gap-2 pointer-events-auto">
      <div class="hud-glass rounded-2xl px-4 h-12 flex items-center gap-2 text-xs text-slate-300">
        <span class="font-medium text-white truncate max-w-48">{{ frame.source_name }}</span>
        <span>· {{ frame.width }}×{{ frame.height }}</span>
        <span>· {{ frame.gray_mode }}</span>
      </div>
      <button
        v-if="showExifApply"
        type="button"
        class="btn btn-sm h-11 rounded-2xl bg-blue-600/80 hover:bg-blue-500 text-white border-0"
        @click="applyExifFocal"
      >
        应用 EXIF {{ frame.exif_focal_mm.toFixed(2) }}mm
      </button>
    </div>

    <!-- 右侧：直方图、红光夜视、设备设置 -->
    <div class="flex items-center gap-2 pointer-events-auto">
      <button
        type="button"
        class="hud-glass touch-target rounded-2xl px-3 h-12 flex items-center gap-1.5 text-sm cursor-pointer"
        :class="store.ui.drawers.histogramPopover ? 'border-blue-400 text-blue-300' : ''"
        @click="toggleHistogram"
      >
        <SlidersHorizontal class="w-4 h-4" />
        <span class="hidden sm:inline">拉伸</span>
      </button>

      <button
        type="button"
        class="hud-glass touch-target rounded-2xl px-3 h-12 flex items-center gap-1.5 text-sm cursor-pointer"
        :class="store.ui.nightRedMode ? 'border-red-500 text-red-400' : ''"
        title="天文红光护眼模式"
        @click="toggleNightRedMode"
      >
        <Eye class="w-4 h-4" />
        <span class="hidden sm:inline">红光</span>
      </button>

      <button
        type="button"
        class="hud-glass touch-target rounded-2xl px-3.5 h-12 flex items-center gap-1.5 text-sm font-medium cursor-pointer"
        @click="store.ui.drawers.setup = true"
      >
        <Settings class="w-4 h-4" />
        <span>设备与参数</span>
      </button>
    </div>
  </header>

  <!-- 导图 / 热文件夹浮窗 -->
  <div
    v-if="store.ui.drawers.watchPopover"
    class="hud-glass fixed top-18 left-3 z-40 w-[min(92vw,380px)] rounded-2xl p-4 shadow-2xl flex flex-col gap-3"
  >
    <div class="flex items-center justify-between">
      <span class="font-semibold text-base">相机导图与热文件夹</span>
      <button type="button" class="btn btn-ghost btn-sm btn-circle" @click="store.ui.drawers.watchPopover = false">✕</button>
    </div>

    <label class="btn btn-outline btn-sm h-11 rounded-xl justify-start gap-2">
      <FolderOpen class="w-4 h-4" />
      <span>从平板选择本地星图文件…</span>
      <input type="file" accept=".tif,.tiff,.png,.jpg,.jpeg" class="hidden" @change="handleFileUpload" />
    </label>

    <div class="divider my-0 text-xs text-ui-muted">或联机监听相机输出目录</div>

    <div class="flex gap-2">
      <input
        v-model="folderInput"
        type="text"
        placeholder="相机热文件夹路径 (如 EOS Utility)"
        class="input input-bordered input-sm h-11 flex-1 bg-black/50 text-sm"
      />
      <button type="button" class="btn btn-sm h-11 px-3" @click="pickNativeFolder" title="调起系统文件夹选择框">
        浏览
      </button>
    </div>

    <!-- 最近使用的热文件夹 -->
    <div v-if="store.ui.recentFolders.length" class="flex flex-wrap gap-1.5">
      <button
        v-for="rf in store.ui.recentFolders"
        :key="rf"
        type="button"
        class="badge badge-outline h-7 px-2.5 text-xs cursor-pointer truncate max-w-full"
        @click="folderInput = rf"
      >
        {{ rf }}
      </button>
    </div>

    <div class="flex flex-col gap-2 text-sm">
      <label class="flex items-center justify-between cursor-pointer">
        <span>新图到达自动提取星点</span>
        <input
          type="checkbox"
          class="toggle toggle-sm toggle-primary"
          :checked="inputOpts.auto_extract_on_watch"
          @change="updateConfig({ input_opts: { auto_extract_on_watch: $event.target.checked } })"
        />
      </label>
      <label class="flex items-center justify-between cursor-pointer">
        <span>新图到达自动执行识别</span>
        <input
          type="checkbox"
          class="toggle toggle-sm toggle-primary"
          :checked="inputOpts.auto_identify_on_watch"
          @change="updateConfig({ input_opts: { auto_identify_on_watch: $event.target.checked } })"
        />
      </label>
    </div>

    <button
      v-if="!watch?.active"
      type="button"
      class="btn btn-primary h-12 rounded-xl"
      @click="startWatchFolder(folderInput)"
    >
      启动热文件夹监听
    </button>
    <button
      v-else
      type="button"
      class="btn btn-error btn-outline h-12 rounded-xl"
      @click="stopWatchFolder"
    >
      停止监听
    </button>
  </div>
</template>

<script setup>
import { computed, ref, watch as vueWatch } from "vue";
import { Camera, Eye, FolderOpen, Lock, Settings, SlidersHorizontal, Unlock } from "lucide-vue-next";
import { api } from "../api/client.js";
import {
  applyPendingWatchFrame,
  closeAllPopovers,
  openLocalFile,
  showToast,
  startWatchFolder,
  stopWatchFolder,
  store,
  toggleNightRedMode,
  toggleWatchLock,
  updateConfig,
} from "../stores/session.js";

const folderInput = ref("");

const frame = computed(() => store.state?.frame || null);
const watch = computed(() => store.state?.watch || null);
const inputOpts = computed(
  () =>
    store.state?.config?.input_opts || {
      auto_extract_on_watch: true,
      auto_identify_on_watch: false,
    }
);

const showExifApply = computed(() => {
  const exif = frame.value?.exif_focal_mm;
  const cur = store.state?.config?.camera?.focal_length_mm;
  return Boolean(exif && cur && Math.abs(exif - cur) > 0.05);
});

vueWatch(
  () => watch.value?.folder,
  (val) => {
    if (val && !folderInput.value) folderInput.value = val;
  },
  { immediate: true }
);

function toggleWatchPopover() {
  const next = !store.ui.drawers.watchPopover;
  closeAllPopovers();
  store.ui.drawers.watchPopover = next;
}

function toggleHistogram() {
  const next = !store.ui.drawers.histogramPopover;
  closeAllPopovers();
  store.ui.drawers.histogramPopover = next;
}

async function pickNativeFolder() {
  try {
    const res = await api.pickFolder();
    if (!res.cancelled && res.folder) {
      folderInput.value = res.folder;
    }
  } catch (err) {
    showToast(err.message, true);
  }
}

function handleFileUpload(e) {
  const file = e.target.files?.[0];
  if (file) {
    openLocalFile(file);
    store.ui.drawers.watchPopover = false;
  }
  e.target.value = "";
}

async function applyExifFocal() {
  if (!frame.value?.exif_focal_mm) return;
  await updateConfig(
    { camera: { focal_length_mm: frame.value.exif_focal_mm } },
    `已应用 EXIF 焦距 ${frame.value.exif_focal_mm.toFixed(3)}mm`
  );
}
</script>
