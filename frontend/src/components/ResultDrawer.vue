<template>
  <div v-if="store.ui.drawers.results" class="fixed inset-0 z-50 flex justify-end bg-black/50 backdrop-blur-xs">
    <div class="flex-1" @click="store.ui.drawers.results = false"></div>
    <aside class="hud-glass w-full max-w-lg h-full flex flex-col border-l border-white/15">
      <div class="flex items-center justify-between p-4 border-b border-white/10">
        <div class="flex items-center gap-2">
          <span class="font-semibold text-lg">识别与星点明细</span>
          <a
            href="/api/stars/export_csv"
            download="detections.csv"
            class="btn btn-ghost btn-xs h-8 text-blue-300"
          >
            导出 CSV
          </a>
        </div>
        <button type="button" class="btn btn-ghost btn-sm btn-circle" @click="store.ui.drawers.results = false">✕</button>
      </div>

      <div class="tabs tabs-box m-3 bg-black/40 p-1 rounded-xl">
        <button
          type="button"
          class="tab flex-1 h-10 rounded-lg"
          :class="activeTab === 'stars' ? 'tab-active bg-blue-600 text-white' : ''"
          @click="activeTab = 'stars'"
        >
          星点列表 ({{ stars.length }})
        </button>
        <button
          type="button"
          class="tab flex-1 h-10 rounded-lg"
          :class="activeTab === 'pairs' ? 'tab-active bg-blue-600 text-white' : ''"
          @click="activeTab = 'pairs'"
        >
          匹配角距 ({{ pairs.length }})
        </button>
      </div>

      <!-- 星点列表 -->
      <div v-if="activeTab === 'stars'" class="flex-1 overflow-y-auto px-3 pb-4">
        <div class="flex items-center gap-2 mb-2 text-xs text-ui-muted">
          <span>排序：</span>
          <button type="button" class="btn btn-xs" :class="sortKey === 'rank' ? 'btn-primary' : 'btn-ghost'" @click="sortKey = 'rank'">默认</button>
          <button type="button" class="btn btn-xs" :class="sortKey === 'peak_snr' ? 'btn-primary' : 'btn-ghost'" @click="sortKey = 'peak_snr'">SNR ↓</button>
          <button type="button" class="btn btn-xs" :class="sortKey === 'area_px' ? 'btn-primary' : 'btn-ghost'" @click="sortKey = 'area_px'">面积 ↓</button>
        </div>

        <table class="table table-sm w-full">
          <thead class="sticky top-0 bg-[#0c101a] text-slate-300">
            <tr>
              <th>#</th>
              <th>状态</th>
              <th>SNR</th>
              <th>坐标</th>
              <th>星号</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="s in sortedStars"
              :key="s.index"
              class="hover:bg-white/10 cursor-pointer h-12"
              :class="store.ui.selectedStarIdx === s.index ? 'bg-pink-500/20' : ''"
              @click="focusStarRow(s)"
            >
              <td class="font-mono">{{ s.rank }}</td>
              <td>
                <button
                  type="button"
                  class="badge badge-sm h-7 px-2 cursor-pointer"
                  :class="{
                    'badge-warning': s.state === 'active',
                    'badge-info': s.state === 'pinned',
                    'badge-error': s.state === 'excluded',
                  }"
                  @click.stop="toggleStarState(s.index, 'cycle')"
                >
                  {{ stateLabel(s.state) }}
                </button>
              </td>
              <td class="font-mono">{{ s.peak_snr.toFixed(1) }}</td>
              <td class="font-mono text-xs">{{ s.x.toFixed(0) }}, {{ s.y.toFixed(0) }}</td>
              <td class="font-mono text-emerald-400">{{ s.matched_star_id ?? "—" }}</td>
            </tr>
          </tbody>
        </table>
      </div>

      <!-- 匹配角距明细 -->
      <div v-else class="flex-1 overflow-y-auto px-3 pb-4">
        <table class="table table-sm w-full">
          <thead class="sticky top-0 bg-[#0c101a] text-slate-300">
            <tr>
              <th>观测对</th>
              <th>星号对</th>
              <th>观测/星表 (°)</th>
              <th>残差 (")</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(p, idx) in pairs" :key="idx" class="h-11">
              <td class="font-mono">#{{ p.det_a }}-{{ p.det_b }}</td>
              <td class="font-mono">{{ p.star_a }}-{{ p.star_b }}</td>
              <td class="font-mono text-xs">{{ p.obs_angle_deg.toFixed(4) }} / {{ p.cat_angle_deg.toFixed(4) }}</td>
              <td class="font-mono text-amber-300">{{ p.residual_arcsec.toFixed(2) }}"</td>
            </tr>
          </tbody>
        </table>
      </div>
    </aside>
  </div>
</template>

<script setup>
import { computed, ref } from "vue";
import { store, toggleStarState } from "../stores/session.js";

const activeTab = ref("stars");
const sortKey = ref("rank");

const stars = computed(() => store.state?.stars || []);
const pairs = computed(() => store.state?.recognition?.pair_details || []);

const sortedStars = computed(() => {
  const list = [...stars.value];
  if (sortKey.value === "peak_snr") return list.sort((a, b) => b.peak_snr - a.peak_snr);
  if (sortKey.value === "area_px") return list.sort((a, b) => b.area_px - a.area_px);
  return list.sort((a, b) => a.rank - b.rank);
});

function stateLabel(st) {
  return { active: "可用", pinned: "锁定", excluded: "剔除" }[st] || st;
}

function focusStarRow(s) {
  store.ui.selectedStarIdx = s.index;
  store.ui.focusRequest = { x: s.x, y: s.y, ts: Date.now() };
}
</script>
