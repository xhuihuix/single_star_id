<template>
  <div class="relative w-full h-full overflow-hidden bg-black">
    <StarStage />
    <TopBar />
    <HistogramPopover />
    <ResultHud />
    <BottomDock />
    <ResultDrawer />
    <SetupDrawer />

    <!-- 全局忙碌遮罩 -->
    <div
      v-if="store.ui.busy.active"
      class="fixed inset-0 z-[100] bg-black/65 backdrop-blur-xs flex items-center justify-center"
    >
      <div class="hud-glass rounded-2xl px-6 py-4 flex items-center gap-3 shadow-2xl">
        <span class="loading loading-spinner loading-md text-blue-400"></span>
        <span class="text-sm font-medium">{{ store.ui.busy.text }}</span>
      </div>
    </div>

    <!-- 全局 Toast 提示 -->
    <div
      v-if="store.ui.toast.visible"
      class="pointer-events-none fixed top-18 left-1/2 -translate-x-1/2 z-[110] hud-glass rounded-2xl px-4 py-2.5 text-sm shadow-2xl border"
      :class="store.ui.toast.isError ? 'border-rose-500 text-rose-200' : 'border-blue-500 text-slate-100'"
    >
      {{ store.ui.toast.message }}
    </div>
  </div>
</template>

<script setup>
import { onMounted } from "vue";
import { initSession, store } from "./stores/session.js";
import StarStage from "./components/StarStage.vue";
import TopBar from "./components/TopBar.vue";
import BottomDock from "./components/BottomDock.vue";
import HistogramPopover from "./components/HistogramPopover.vue";
import ResultHud from "./components/ResultHud.vue";
import ResultDrawer from "./components/ResultDrawer.vue";
import SetupDrawer from "./components/SetupDrawer.vue";

onMounted(() => {
  initSession();
});
</script>
