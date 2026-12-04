<template>
  <aside
    v-if="rec || det"
    class="hud-glass fixed top-18 right-3 z-20 w-72 rounded-2xl p-3.5 shadow-xl flex flex-col gap-2.5 transition-opacity"
    :class="isStale ? 'opacity-85 border-amber-400/60' : ''"
  >
    <div class="flex items-center justify-between">
      <div class="flex items-center gap-2">
        <span
          class="w-2.5 h-2.5 rounded-full"
          :class="rec?.accepted ? 'bg-emerald-400' : rec ? 'bg-rose-400' : 'bg-amber-400'"
        ></span>
        <span class="font-semibold text-sm">
          {{ rec ? (rec.accepted ? `识别成功 · ${rec.algo_name}` : `未匹配 · ${rec.algo_name}`) : "已提取星点" }}
        </span>
      </div>
      <button
        type="button"
        class="btn btn-ghost btn-xs"
        @click="collapsed = !collapsed"
      >
        {{ collapsed ? "展开" : "收起" }}
      </button>
    </div>

    <template v-if="!collapsed">
      <!-- 过期提示一键重算 -->
      <button
        v-if="isStale"
        type="button"
        class="btn btn-sm h-10 bg-amber-500/20 border-amber-400/60 text-amber-200 rounded-xl"
        @click="stale.detection ? runQuickPipeline() : runIdentify()"
      >
        参数已变更 · 点此重算
      </button>

      <!-- 核心姿态与内点指标 -->
      <div v-if="rec?.accepted && rec.ra_dec_roll" class="grid grid-cols-3 gap-1.5 text-center bg-black/35 rounded-xl p-2">
        <div>
          <div class="text-[11px] text-ui-muted">RA (°)</div>
          <div class="font-mono text-sm font-semibold">{{ rec.ra_dec_roll.ra_deg.toFixed(2) }}</div>
        </div>
        <div>
          <div class="text-[11px] text-ui-muted">Dec (°)</div>
          <div class="font-mono text-sm font-semibold">{{ rec.ra_dec_roll.dec_deg.toFixed(2) }}</div>
        </div>
        <div>
          <div class="text-[11px] text-ui-muted">Roll (°)</div>
          <div class="font-mono text-sm font-semibold">{{ rec.ra_dec_roll.roll_deg.toFixed(2) }}</div>
        </div>
      </div>

      <div class="flex items-center justify-between text-xs text-slate-300 px-1">
        <span v-if="rec?.reprojection">
          内点 <strong class="text-emerald-400">{{ rec.reprojection.inlier_count }}</strong> / {{ rec.reprojection.total_catalog_in_fov }}
        </span>
        <span v-else-if="det">
          可用 {{ det.active_count }} · 锁定 {{ det.pinned_count }} · 剔除 {{ det.excluded_count }}
        </span>
        <span v-if="rec?.reprojection?.rms_px != null">RMS {{ rec.reprojection.rms_px.toFixed(2) }} px</span>
      </div>

      <button
        type="button"
        class="btn btn-sm h-10 rounded-xl bg-white/10 hover:bg-white/15 border-0 text-xs justify-between"
        @click="store.ui.drawers.results = true"
      >
        <span>查看星点与角距明细</span>
        <span>↗</span>
      </button>
    </template>
  </aside>
</template>

<script setup>
import { computed, ref } from "vue";
import { runIdentify, runQuickPipeline, store } from "../stores/session.js";

const collapsed = ref(false);
const rec = computed(() => store.state?.recognition || null);
const det = computed(() => store.state?.detection || null);
const stale = computed(() => store.state?.stale || {});
const isStale = computed(() => Boolean(stale.value.detection || stale.value.recognition));
</script>
