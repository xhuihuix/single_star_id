<template>
  <div
    v-if="store.ui.drawers.histogramPopover"
    class="hud-glass fixed top-18 right-3 z-40 w-[min(92vw,360px)] rounded-2xl p-4 shadow-2xl flex flex-col gap-4"
  >
    <div class="flex items-center justify-between">
      <span class="font-semibold text-base">直方图与对比度拉伸</span>
      <button type="button" class="btn btn-ghost btn-sm btn-circle" @click="store.ui.drawers.histogramPopover = false">✕</button>
    </div>

    <div class="h-28 w-full bg-black/40 rounded-xl p-2 border border-white/10">
      <canvas ref="chartCanvasRef"></canvas>
    </div>

    <div class="px-2 pt-2 pb-1">
      <div ref="sliderRef"></div>
    </div>

    <div class="flex items-center justify-between text-xs text-slate-300">
      <span>黑场: <strong class="text-white">{{ localLo.toFixed(1) }}%</strong></span>
      <span>白场: <strong class="text-white">{{ localHi.toFixed(1) }}%</strong></span>
    </div>

    <div class="grid grid-cols-3 gap-2">
      <button type="button" class="btn btn-sm h-10 btn-ghost bg-white/5" @click="applyPreset(2.0, 99.8)">默认 2~99.8%</button>
      <button type="button" class="btn btn-sm h-10 btn-ghost bg-white/5" @click="applyPreset(5.0, 99.5)">强拉伸</button>
      <button type="button" class="btn btn-sm h-10 btn-primary" @click="commitStretch">应用拉伸</button>
    </div>
  </div>
</template>

<script setup>
import { nextTick, onUnmounted, ref, watch } from "vue";
import { BarController, BarElement, CategoryScale, Chart, LinearScale } from "chart.js";
import noUiSlider from "nouislider";
import { store } from "../stores/session.js";

Chart.register(BarController, BarElement, CategoryScale, LinearScale);

const chartCanvasRef = ref(null);
const sliderRef = ref(null);

const localLo = ref(store.ui.stretch.loPct);
const localHi = ref(store.ui.stretch.hiPct);

let chartInstance = null;
let sliderInstance = null;

function renderChart() {
  if (!chartCanvasRef.value || !store.histogram) return;
  const counts = store.histogram.counts || [];
  chartInstance?.destroy();
  chartInstance = new Chart(chartCanvasRef.value, {
    type: "bar",
    data: {
      labels: counts.map((_, i) => i),
      datasets: [
        {
          data: counts.map((c) => Math.log10(c + 1)),
          backgroundColor: "rgba(59, 130, 246, 0.72)",
          barPercentage: 1.0,
          categoryPercentage: 1.0,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      animation: false,
      plugins: { legend: { display: false }, tooltip: { enabled: false } },
      scales: { x: { display: false }, y: { display: false } },
    },
  });
}

function initSlider() {
  if (!sliderRef.value) return;
  sliderInstance?.destroy();
  sliderInstance = noUiSlider.create(sliderRef.value, {
    start: [localLo.value, localHi.value],
    connect: true,
    step: 0.1,
    margin: 1.0,
    range: { min: 0, max: 100 },
  });
  sliderInstance.on("update", (values) => {
    localLo.value = Number(values[0]);
    localHi.value = Number(values[1]);
  });
}

watch(
  () => store.ui.drawers.histogramPopover,
  async (open) => {
    if (!open) {
      disposeControls();
      return;
    }
    localLo.value = store.ui.stretch.loPct;
    localHi.value = store.ui.stretch.hiPct;
    await nextTick();
    renderChart();
    initSlider();
  }
);

watch(
  () => store.histogram,
  () => {
    if (store.ui.drawers.histogramPopover) renderChart();
  }
);

function applyPreset(lo, hi) {
  localLo.value = lo;
  localHi.value = hi;
  sliderInstance?.set([lo, hi]);
  commitStretch();
}

function commitStretch() {
  store.ui.stretch.loPct = localLo.value;
  store.ui.stretch.hiPct = localHi.value;
  store.ui.previewRevisionKey += 1;
}

function disposeControls() {
  chartInstance?.destroy();
  sliderInstance?.destroy();
  chartInstance = null;
  sliderInstance = null;
}

onUnmounted(disposeControls);
</script>
