<template>
  <div v-if="store.ui.drawers.setup" class="fixed inset-0 z-50 flex justify-end bg-black/55 backdrop-blur-xs">
    <div class="flex-1" @click="store.ui.drawers.setup = false"></div>
    <aside class="hud-glass w-full max-w-md h-full flex flex-col border-l border-white/15">
      <div class="flex items-center justify-between p-4 border-b border-white/10">
        <span class="font-semibold text-lg">设备与识别参数</span>
        <button type="button" class="btn btn-ghost btn-sm btn-circle" @click="store.ui.drawers.setup = false">✕</button>
      </div>

      <div class="flex-1 overflow-y-auto p-4 flex flex-col gap-5">
        <!-- 1. 灰度策略 -->
        <section class="flex flex-col gap-2">
          <h4 class="text-xs font-semibold text-ui-muted uppercase tracking-wider">灰度解码策略（切换即时生效）</h4>
          <div class="grid grid-cols-4 gap-1.5">
            <button
              v-for="gm in grayModes"
              :key="gm.id"
              type="button"
              class="btn btn-sm h-11 rounded-xl"
              :class="inputOpts.gray_mode === gm.id ? 'btn-primary' : 'btn-ghost bg-white/5'"
              @click="updateConfig({ input_opts: { gray_mode: gm.id } }, `已切换灰度: ${gm.label}`)"
            >
              {{ gm.label }}
            </button>
          </div>
        </section>

        <!-- 2. 算法与高频参数（触控步进器 + 预设） -->
        <section class="flex flex-col gap-3 bg-white/5 rounded-2xl p-3.5 border border-white/10">
          <h4 class="text-xs font-semibold text-ui-muted uppercase tracking-wider">提取与几何识别</h4>

          <div class="grid grid-cols-2 gap-2">
            <button
              v-for="al in ['Triangle', 'Pyramid']"
              :key="al"
              type="button"
              class="btn btn-sm h-11 rounded-xl"
              :class="cfg.algorithm === al ? 'btn-primary' : 'btn-ghost bg-black/40'"
              @click="updateConfig({ algorithm: al })"
            >
              {{ al }}
            </button>
          </div>

          <!-- 角距容差步进器 -->
          <div class="flex flex-col gap-1.5">
            <div class="flex items-center justify-between text-xs text-slate-300">
              <span>角距容差 [deg]</span>
              <div class="flex gap-1">
                <button
                  v-for="preset in [0.02, 0.03, 0.05]"
                  :key="preset"
                  type="button"
                  class="badge badge-sm h-6 cursor-pointer"
                  :class="Math.abs(geo.angle_tolerance_deg - preset) < 1e-4 ? 'badge-primary' : 'badge-outline'"
                  @click="updateConfig({ geometric: { angle_tolerance_deg: preset } })"
                >
                  {{ preset }}°
                </button>
              </div>
            </div>
            <div class="flex items-center gap-2">
              <button type="button" class="btn btn-sm h-11 w-12" @click="stepGeo('angle_tolerance_deg', -0.005, 0.001)">−</button>
              <input
                type="number"
                step="any"
                min="0.001"
                class="input input-bordered input-sm h-11 flex-1 text-center font-mono bg-black/50"
                :value="geo.angle_tolerance_deg"
                @change="updateConfig({ geometric: { angle_tolerance_deg: Number($event.target.value) } })"
              />
              <button type="button" class="btn btn-sm h-11 w-12" @click="stepGeo('angle_tolerance_deg', 0.005, 0.001)">+</button>
            </div>
          </div>

          <!-- SNR 阈值步进器 -->
          <div class="flex flex-col gap-1.5">
            <div class="flex items-center justify-between text-xs text-slate-300">
              <span>提取 SNR 阈值</span>
              <div class="flex gap-1">
                <button
                  v-for="preset in [3.5, 4.0, 5.0, 6.0]"
                  :key="preset"
                  type="button"
                  class="badge badge-sm h-6 cursor-pointer"
                  :class="Math.abs(detCfg.threshold_snr - preset) < 1e-4 ? 'badge-primary' : 'badge-outline'"
                  @click="updateConfig({ detection: { threshold_snr: preset } })"
                >
                  {{ preset }}
                </button>
              </div>
            </div>
            <div class="flex items-center gap-2">
              <button type="button" class="btn btn-sm h-11 w-12" @click="stepDet('threshold_snr', -0.5, 0.5)">−</button>
              <input
                type="number"
                step="any"
                min="0.5"
                class="input input-bordered input-sm h-11 flex-1 text-center font-mono bg-black/50"
                :value="detCfg.threshold_snr"
                @change="updateConfig({ detection: { threshold_snr: Number($event.target.value) } })"
              />
              <button type="button" class="btn btn-sm h-11 w-12" @click="stepDet('threshold_snr', 0.5, 0.5)">+</button>
            </div>
          </div>

          <div class="grid grid-cols-2 gap-2">
            <label class="flex flex-col gap-1 text-xs">
              <span class="text-ui-muted">最小面积 [px]</span>
              <input
                type="number"
                step="1"
                min="1"
                class="input input-bordered input-sm h-11 bg-black/50 font-mono"
                :value="detCfg.min_area_px"
                @change="updateConfig({ detection: { min_area_px: Number($event.target.value) } })"
              />
            </label>
            <label class="flex flex-col gap-1 text-xs">
              <span class="text-ui-muted">最大星数 (0=不限)</span>
              <input
                type="number"
                step="1"
                min="0"
                class="input input-bordered input-sm h-11 bg-black/50 font-mono"
                :value="geo.max_stars"
                @change="updateConfig({ geometric: { max_stars: Number($event.target.value) } })"
              />
            </label>
          </div>
        </section>

        <!-- 3. 相机内参 -->
        <section class="flex flex-col gap-3 bg-white/5 rounded-2xl p-3.5 border border-white/10">
          <div class="flex items-center justify-between">
            <h4 class="text-xs font-semibold text-ui-muted uppercase tracking-wider">相机内参</h4>
            <span class="text-xs text-blue-300 font-mono">
              FOV {{ camInfo.fov_diagonal_deg?.toFixed(2) ?? "—" }}° · {{ camInfo.pixel_scale_arcsec?.toFixed(2) ?? "—" }}"/px
            </span>
          </div>

          <div v-if="camError" class="alert alert-error py-2 text-xs">{{ camError }}</div>

          <div class="grid grid-cols-2 gap-2 text-xs">
            <label class="flex flex-col gap-1">
              <span class="text-ui-muted">配置名称</span>
              <input v-model="camForm.name" type="text" class="input input-bordered input-sm h-11 bg-black/50" />
            </label>
            <label class="flex flex-col gap-1">
              <span class="text-ui-muted">焦距 [mm]</span>
              <input v-model.number="camForm.focal_length_mm" type="number" step="any" class="input input-bordered input-sm h-11 bg-black/50 font-mono" />
            </label>
            <label class="flex flex-col gap-1">
              <span class="text-ui-muted">像元尺寸 [um]</span>
              <input v-model.number="camForm.pixel_size_um" type="number" step="any" class="input input-bordered input-sm h-11 bg-black/50 font-mono" />
            </label>
            <label class="flex flex-col gap-1">
              <span class="text-ui-muted">径向畸变 eq1</span>
              <input v-model.number="camForm.eq1" type="number" step="any" class="input input-bordered input-sm h-11 bg-black/50 font-mono" />
            </label>
            <label class="flex flex-col gap-1">
              <span class="text-ui-muted">宽 [px]</span>
              <input v-model.number="camForm.width" type="number" step="1" class="input input-bordered input-sm h-11 bg-black/50 font-mono" />
            </label>
            <label class="flex flex-col gap-1">
              <span class="text-ui-muted">高 [px]</span>
              <input v-model.number="camForm.height" type="number" step="1" class="input input-bordered input-sm h-11 bg-black/50 font-mono" />
            </label>
          </div>

          <details class="rounded-xl border border-white/10 bg-black/20 px-3">
            <summary class="cursor-pointer py-3 text-sm">高级参数</summary>
            <div class="grid grid-cols-2 gap-2 pb-3 text-xs">
              <label v-for="field in advancedCameraFields" :key="field.key" class="flex min-w-0 flex-col gap-1">
                <span class="text-ui-muted">{{ field.label }}</span>
                <input
                  v-model.number="camForm[field.key]"
                  type="number"
                  step="any"
                  inputmode="decimal"
                  :placeholder="field.placeholder"
                  class="input input-bordered input-sm h-11 w-full bg-black/50 font-mono"
                />
              </label>
            </div>
          </details>

          <div class="flex gap-2">
            <button
              v-if="store.state?.frame"
              type="button"
              class="btn btn-xs h-9 flex-1 btn-ghost bg-black/40"
              @click="useFrameSize"
            >
              用当前图尺寸
            </button>
            <button
              v-if="store.state?.frame?.exif_focal_mm"
              type="button"
              class="btn btn-xs h-9 flex-1 btn-ghost bg-black/40"
              @click="camForm.focal_length_mm = store.state.frame.exif_focal_mm"
            >
              读 EXIF 焦距
            </button>
            <button type="button" class="btn btn-xs h-9 flex-1 btn-primary" @click="saveCamera">
              保存相机
            </button>
          </div>
        </section>

        <!-- 4. 星表与索引 -->
        <section class="flex flex-col gap-3 bg-white/5 rounded-2xl p-3.5 border border-white/10">
          <div class="flex items-center justify-between">
            <h4 class="text-xs font-semibold text-ui-muted uppercase tracking-wider">星表与索引</h4>
            <span class="text-xs text-slate-300">{{ catInfo.total_stars }} 星 / {{ catInfo.index_pairs }} 对</span>
          </div>

          <div class="grid grid-cols-2 gap-2">
            <button
              v-for="mode in catalogModes"
              :key="mode.kind"
              type="button"
              class="btn btn-sm h-11 rounded-xl"
              :class="[
                catForm.kind === mode.kind ? 'btn-primary' : 'btn-ghost bg-black/40',
                { 'col-span-2': mode.kind === 'binary' },
              ]"
              @click="selectCatalogMode(mode.kind)"
            >
              {{ mode.label }}
            </button>
          </div>

          <template v-if="catForm.kind === 'binary'">
            <label class="flex flex-col gap-1 text-xs">
              <span class="text-ui-muted">星表 (.scat)</span>
              <select v-model="catForm.catalog_path" class="select select-bordered select-sm h-11 w-full bg-black/50" @change="changeBinaryCatalog">
                <option :value="null" disabled>选择星表</option>
                <option v-if="catForm.catalog_path && !store.catalogLibrary.catalogs.some(file => file.path === catForm.catalog_path)" :value="catForm.catalog_path">
                  {{ catForm.catalog_path }}
                </option>
                <option v-for="file in store.catalogLibrary.catalogs" :key="file.path" :value="file.path" :title="file.path">{{ file.name }}</option>
              </select>
            </label>
            <label class="flex flex-col gap-1 text-xs">
              <span class="text-ui-muted">角距特征库 (.sidx)</span>
              <select v-model="catForm.index_path" class="select select-bordered select-sm h-11 w-full bg-black/50" @change="changeBinaryIndex">
                <option :value="null">从当前星表实时构建</option>
                <option v-if="catForm.index_path && !selectedBinaryIndex" :value="catForm.index_path">{{ catForm.index_path }}</option>
                <option v-for="file in store.catalogLibrary.indexes" :key="file.path" :value="file.path" :title="file.path">
                  {{ file.name }}（{{ file.build_params.catalog_max_mag }} 等 / {{ angleDegrees(file.build_params.max_pair_angle_rad) }}°）
                </option>
              </select>
            </label>
            <button type="button" class="btn btn-xs h-9 btn-ghost bg-black/40" :disabled="refreshingLibrary" @click="refreshCatalogLibrary">
              刷新资源列表
            </button>
          </template>

          <details v-if="catForm.kind !== 'synthetic'" :open="catForm.kind === 'mat'">
            <summary class="cursor-pointer text-xs text-ui-muted">手动输入路径</summary>
            <div class="mt-2 grid gap-2">
              <input :value="catForm.catalog_path" @input="catForm.catalog_path = $event.target.value || null; changeBinaryCatalog()" type="text" aria-label="星表路径" :placeholder="catForm.kind === 'binary' ? '.scat 星表路径' : '.mat 星表路径'" class="input input-bordered input-sm h-11 w-full bg-black/50" />
              <input :value="catForm.index_path" @input="catForm.index_path = $event.target.value || null; changeBinaryIndex()" type="text" aria-label="星对索引路径" :placeholder="catForm.kind === 'binary' ? '.sidx 星对索引路径（可选）' : '.mat 星对索引路径（可选）'" class="input input-bordered input-sm h-11 w-full bg-black/50" />
            </div>
          </details>

          <div class="grid grid-cols-2 gap-2 text-xs">
            <label class="flex flex-col gap-1">
              <span class="text-ui-muted">极限星等</span>
              <input v-model.number="catForm.index_max_mag" :disabled="!!catForm.index_path" type="number" step="any" class="input input-bordered input-sm h-11 bg-black/50 font-mono" @input="catalogDirty = true" />
            </label>
            <label class="flex flex-col gap-1">
              <span class="text-ui-muted">最大角距 [deg]</span>
              <input v-model.number="catForm.index_max_angle_deg" :disabled="!!catForm.index_path" type="number" step="any" class="input input-bordered input-sm h-11 bg-black/50 font-mono" @input="catalogDirty = true" />
            </label>
          </div>

          <button
            type="button"
            class="btn btn-sm h-11 rounded-xl"
            :class="catalogDirty ? 'btn-warning text-black' : 'btn-secondary'"
            :disabled="catForm.kind !== 'synthetic' && !catForm.catalog_path?.trim()"
            @click="reloadCatalog"
          >
            {{ catForm.index_path ? "加载星表与索引" : "加载星表并构建索引" }}
          </button>
        </section>

        <!-- 5. 预设导入导出 -->
        <section class="flex gap-2 pb-4">
          <button type="button" class="btn btn-sm h-11 flex-1 btn-ghost bg-white/5" @click="exportPreset">导出预设 JSON</button>
          <label class="btn btn-sm h-11 flex-1 btn-ghost bg-white/5">
            导入预设 JSON
            <input type="file" accept=".json" class="hidden" @change="importPreset" />
          </label>
        </section>
      </div>
    </aside>
  </div>
</template>

<script setup>
import { computed, reactive, ref, watch } from "vue";
import { api } from "../api/client.js";
import { applyBackendState, setBusy, showToast, store, updateConfig } from "../stores/session.js";

const grayModes = [
  { id: "green", label: "Green" },
  { id: "luminance", label: "Luma" },
  { id: "red", label: "Red" },
  { id: "blue", label: "Blue" },
];

const cfg = computed(() => store.state?.config || {});
const geo = computed(() => cfg.value.geometric || { angle_tolerance_deg: 0.03, max_stars: 50 });
const detCfg = computed(() => cfg.value.detection || { threshold_snr: 4.0, min_area_px: 2 });
const inputOpts = computed(() => cfg.value.input_opts || { gray_mode: "green" });
const camInfo = computed(() => store.state?.camera_info || {});
const catInfo = computed(() => store.state?.catalog_info || {});

const camError = ref("");
const catalogDirty = ref(false);
const refreshingLibrary = ref(false);
const catalogModes = [
  { kind: "binary", label: "二进制星表 (.scat/.sidx)" },
  { kind: "synthetic", label: "内置合成星表" },
  { kind: "mat", label: "MATLAB (.mat)" },
];

const advancedCameraFields = [
  { key: "cx_px", label: "主点 cx [px]", placeholder: "自动居中" },
  { key: "cy_px", label: "主点 cy [px]", placeholder: "自动居中" },
  { key: "ep1", label: "切向畸变 ep1", placeholder: "0" },
  { key: "ep2", label: "切向畸变 ep2", placeholder: "0" },
  { key: "eq2", label: "高阶径向畸变 eq2", placeholder: "0" },
];

const camForm = reactive({
  name: "",
  focal_length_mm: 18,
  pixel_size_um: 3.72,
  width: 6000,
  height: 4000,
  eq1: 0,
  cx_px: null,
  cy_px: null,
  ep1: 0,
  ep2: 0,
  eq2: 0,
});

const catForm = reactive({
  kind: "binary",
  catalog_path: null,
  index_path: null,
  index_max_mag: 5.5,
  index_max_angle_deg: 30,
});

const selectedBinaryIndex = computed(() =>
  store.catalogLibrary.indexes.find((file) => file.path === catForm.index_path)
);

function angleDegrees(radians) {
  return Number((radians * 180 / Math.PI).toFixed(4));
}

function selectCatalogMode(kind) {
  if (kind === catForm.kind) return;
  if (kind === cfg.value.catalog?.kind) {
    Object.assign(catForm, cfg.value.catalog);
  } else {
    catForm.kind = kind;
    catForm.catalog_path = kind === "binary" ? store.catalogLibrary.catalogs[0]?.path ?? null : null;
    catForm.index_path = null;
  }
  catalogDirty.value = true;
}

function changeBinaryCatalog() {
  if (catForm.kind === "binary") catForm.index_path = null;
  catalogDirty.value = true;
}

function changeBinaryIndex() {
  const params = selectedBinaryIndex.value?.build_params;
  if (params && catForm.kind === "binary") {
    catForm.index_max_mag = params.catalog_max_mag;
    catForm.index_max_angle_deg = angleDegrees(params.max_pair_angle_rad);
  }
  catalogDirty.value = true;
}

async function refreshCatalogLibrary() {
  refreshingLibrary.value = true;
  try {
    store.catalogLibrary = await api.getCatalogLibrary();
  } catch (err) {
    showToast(err.message, true);
  } finally {
    refreshingLibrary.value = false;
  }
}

watch(
  () => store.ui.drawers.setup,
  (open) => {
    if (!open || !store.state?.config) return;
    Object.assign(camForm, store.state.config.camera);
    Object.assign(catForm, store.state.config.catalog);
    camError.value = "";
    catalogDirty.value = false;
  }
);

async function stepGeo(field, delta, min) {
  const next = Math.max(min, Number((Number(geo.value[field]) + delta).toFixed(4)));
  await updateConfig({ geometric: { [field]: next } });
}

async function stepDet(field, delta, min) {
  const next = Math.max(min, Number((Number(detCfg.value[field]) + delta).toFixed(2)));
  await updateConfig({ detection: { [field]: next } });
}

function useFrameSize() {
  if (!store.state?.frame) return;
  camForm.width = store.state.frame.width;
  camForm.height = store.state.frame.height;
}

async function saveCamera() {
  camError.value = "";
  if (camForm.width < 16 || camForm.height < 16 || camForm.focal_length_mm <= 0 || camForm.pixel_size_um <= 0) {
    camError.value = "分辨率需 >= 16，焦距与像元尺寸必须大于 0";
    return;
  }
  try {
    const camera = {
      ...camForm,
      cx_px: camForm.cx_px === "" ? null : camForm.cx_px,
      cy_px: camForm.cy_px === "" ? null : camForm.cy_px,
      ep1: camForm.ep1 === "" ? 0 : camForm.ep1,
      ep2: camForm.ep2 === "" ? 0 : camForm.ep2,
      eq1: camForm.eq1 === "" ? 0 : camForm.eq1,
      eq2: camForm.eq2 === "" ? 0 : camForm.eq2,
    };
    const next = await updateConfig({ camera }, "相机参数已保存");
    Object.assign(camForm, next.config.camera);
  } catch (err) {
    camError.value = err.message;
  }
}

async function reloadCatalog() {
  setBusy(true, catForm.index_path ? "正在加载星表与索引…" : "正在加载星表并构建索引…");
  try {
    const next = await api.loadCatalog({
      ...catForm,
      catalog_path: catForm.catalog_path?.trim() || null,
      index_path: catForm.index_path?.trim() || null,
    });
    applyBackendState(next);
    Object.assign(catForm, next.config.catalog);
    catalogDirty.value = false;
    showToast("星表索引已就绪");
  } catch (err) {
    showToast(err.message, true);
  } finally {
    setBusy(false);
  }
}

async function exportPreset() {
  try {
    const data = await api.exportPreset();
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = "single_star_id_preset.json";
    a.click();
    URL.revokeObjectURL(a.href);
  } catch (err) {
    showToast(err.message, true);
  }
}

async function importPreset(e) {
  const file = e.target.files?.[0];
  if (!file) return;
  try {
    const json = JSON.parse(await file.text());
    const next = await api.importPreset(json);
    applyBackendState(next);
    Object.assign(catForm, next.config.catalog);
    catalogDirty.value = false;
    showToast("预设已导入并生效");
  } catch (err) {
    showToast(err.message, true);
  } finally {
    e.target.value = "";
  }
}
</script>
