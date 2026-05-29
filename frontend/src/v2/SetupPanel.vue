<template>
  <div class="setup">
    <!-- LEFT: biological context form -->
    <div class="ctx-col">
      <div class="block-title">1 · 培养背景</div>
      <el-form label-position="top" size="small" class="ctx-form">
        <el-form-item label="默认细胞类型">
          <el-select v-model="ctx.cell_type" @change="onDefaultCell">
            <el-option v-for="c in options.cell_types" :key="c.value" :label="c.label" :value="c.value" />
          </el-select>
        </el-form-item>
        <el-form-item label="默认培养基">
          <el-select v-model="ctx.medium_type" filterable>
            <el-option-group v-for="grp in mediaGroups" :key="grp.label" :label="grp.label">
              <el-option v-for="m in grp.items" :key="m.value" :label="m.label" :value="m.value" />
            </el-option-group>
          </el-select>
        </el-form-item>
        <el-form-item label="默认外加因子">
          <el-select v-model="ctx.factors" multiple collapse-tags collapse-tags-tooltip placeholder="可多选">
            <el-option v-for="f in options.factors" :key="f" :label="f" :value="f" />
          </el-select>
        </el-form-item>

        <el-form-item label="培养基照片">
          <div class="photo-row">
            <el-upload :auto-upload="false" :show-file-list="false" accept="image/*" :on-change="onPhoto">
              <el-button size="small" plain><el-icon><Picture /></el-icon> 上传照片</el-button>
            </el-upload>
            <img v-if="ctx.photo" :src="ctx.photo" class="photo-thumb" @click="ctx.photo = ''" title="点击移除" />
          </div>
        </el-form-item>

        <el-form-item>
          <el-checkbox v-model="ctx.unifyInit">统一起始基础状态</el-checkbox>
        </el-form-item>
        <div v-if="ctx.unifyInit" class="init-grid">
          <div><label>VCD₀</label><el-input-number v-model="ctx.VCD0" :min="0.1" :max="5" :step="0.1" size="small" controls-position="right" /></div>
          <div><label>Glc₀</label><el-input-number v-model="ctx.Glc0" :min="1" :max="30" :step="0.5" size="small" controls-position="right" /></div>
          <div><label>Gln₀</label><el-input-number v-model="ctx.Gln0" :min="0.5" :max="12" :step="0.5" size="small" controls-position="right" /></div>
        </div>

        <div class="block-title sub">目标与约束</div>
        <el-form-item label="目标终点 Titer (mg/L)">
          <el-input-number v-model="ctx.titer_goal" :min="0" :max="2000" :step="10" size="small" controls-position="right" style="width:100%" />
        </el-form-item>
        <el-form-item :label="`最大补料负荷  ${ctx.max_feed_load.toFixed(2)}`">
          <el-slider v-model="ctx.max_feed_load" :min="0.2" :max="1" :step="0.05" />
        </el-form-item>
        <el-form-item label="预测周期 (天)">
          <el-input-number v-model="ctx.horizon" :min="7" :max="28" :step="1" size="small" controls-position="right" style="width:100%" />
        </el-form-item>
        <el-form-item>
          <el-checkbox v-model="ctx.use_trained_model">使用已训练动态模型（若已训练，否则自动回退规则预测）</el-checkbox>
        </el-form-item>
      </el-form>
    </div>

    <!-- RIGHT: strategy tray -->
    <div class="tray-col">
      <div class="tray-head">
        <div class="block-title">2 · 候选策略 <span class="cnt">{{ cohort.length }}</span></div>
        <div>
          <el-button size="small" plain @click="loadDemo"><el-icon><MagicStick /></el-icon> 加载示例三组</el-button>
          <el-button size="small" type="primary" plain @click="addStrategy" :disabled="cohort.length >= 8"><el-icon><Plus /></el-icon> 添加策略</el-button>
        </div>
      </div>

      <div class="tray-body">
        <div v-if="!cohort.length" class="empty">还没有候选策略 — 点「加载示例三组」或「添加策略」开始。</div>
        <div v-for="(s, i) in cohort" :key="s.id" class="scard" :style="{ borderLeftColor: s.color }">
          <div class="scard-top">
            <span class="dot" :style="{ background: s.color }"></span>
            <input class="sname" v-model="s.name" />
            <el-button class="rm" text @click="removeStrategy(i)"><el-icon><Close /></el-icon></el-button>
          </div>
          <div class="scard-grid">
            <el-select v-model="s.cell_type" size="small" @change="() => onCellChange(s)">
              <el-option v-for="c in options.cell_types" :key="c.value" :label="c.label" :value="c.value" />
            </el-select>
            <el-select v-model="s.medium_type" size="small" filterable>
              <el-option-group v-for="grp in mediaGroups" :key="grp.label" :label="grp.label">
                <el-option v-for="m in grp.items" :key="m.value" :label="m.label" :value="m.value" />
              </el-option-group>
            </el-select>
            <el-select v-model="s.template" size="small" @change="() => onTemplateChange(s)">
              <el-option v-for="t in options.templates" :key="t.value" :label="t.label" :value="t.value" />
            </el-select>
            <el-select v-model="s.factors" multiple collapse-tags size="small" placeholder="因子">
              <el-option v-for="f in options.factors" :key="f" :label="f" :value="f" />
            </el-select>
          </div>
        </div>
      </div>

      <div class="tray-foot">
        <el-button type="primary" size="large" :disabled="!cohort.length" :loading="loading" @click="runCompare" class="go">
          <el-icon><DataAnalysis /></el-icon> 预测并对比 ({{ cohort.length }} 组 · {{ ctx.horizon }} 天)
        </el-button>
      </div>
    </div>
  </div>
</template>

<script setup>
import { reactive, ref, computed } from 'vue'

const props = defineProps({ options: { type: Object, required: true }, loading: Boolean })
const emit = defineEmits(['compare'])

const ctx = reactive({
  cell_type: 'NK',
  medium_type: 'RPMI-1640',
  factors: [...(props.options.cell_types?.find((c) => c.value === 'NK')?.default_factors || [])],
  photo: '',
  unifyInit: false, VCD0: 0.8, Glc0: 8, Gln0: 3,
  titer_goal: 350, max_feed_load: 0.9, horizon: 14, use_trained_model: false,
})

const cohort = ref([])

const mediaGroups = computed(() => {
  const g = { 专用培养基: [], 通用培养基: [] }
  ;(props.options.media || []).forEach((m) => { (g[m.class] || (g[m.class] = [])).push(m) })
  return Object.entries(g).filter(([, items]) => items.length).map(([label, items]) => ({ label, items }))
})

const palette = props.options.palette || ['#2563eb', '#db2777', '#059669', '#d97706', '#7c3aed', '#0891b2', '#dc2626', '#65a30d']
const templateLabel = (v) => props.options.templates.find((t) => t.value === v)?.label || v
const templateEvents = (v) => (props.options.templates.find((t) => t.value === v)?.events || []).map((e) => ({ ...e }))
const mediumShort = (m) => (m || '').replace('专用无血清培养基', '专用基').replace('专用培养基', '专用基').replace('共培养基', '共基')

function defaultName(cell, medium, tpl) {
  return `${cell} · ${mediumShort(medium)} · ${templateLabel(tpl)}`
}
function onDefaultCell(v) {
  const c = props.options.cell_types.find((x) => x.value === v)
  if (c) { ctx.medium_type = c.default_medium; ctx.factors = [...c.default_factors] }
}
function makeStrategy(spec) {
  const i = cohort.value.length
  const tpl = spec.template || 'standard'
  return {
    id: `arm-${Date.now()}-${i}`,
    name: spec.name || defaultName(spec.cell_type, spec.medium_type, tpl),
    color: spec.color || palette[i % palette.length],
    cell_type: spec.cell_type, medium_type: spec.medium_type,
    factors: [...(spec.factors || [])], template: tpl,
    feed_events: spec.feed_events ? spec.feed_events.map((e) => ({ ...e })) : templateEvents(tpl),
    parent_id: null,
  }
}
function addStrategy() {
  cohort.value.push(makeStrategy({ cell_type: ctx.cell_type, medium_type: ctx.medium_type, factors: ctx.factors, template: 'standard' }))
}
function removeStrategy(i) { cohort.value.splice(i, 1) }
function onCellChange(s) {
  const c = props.options.cell_types.find((x) => x.value === s.cell_type)
  if (c) { s.medium_type = c.default_medium; s.factors = [...c.default_factors] }
  s.name = defaultName(s.cell_type, s.medium_type, s.template)
}
function onTemplateChange(s) {
  s.feed_events = templateEvents(s.template)
  s.name = defaultName(s.cell_type, s.medium_type, s.template)
}
function loadDemo() {
  cohort.value = (props.options.demo_cohort || []).map((d, i) => ({
    id: d.id, name: d.name, color: d.color || palette[i % palette.length],
    cell_type: d.cell_type, medium_type: d.medium_type, factors: [...d.factors],
    template: d.template, feed_events: d.feed_events.map((e) => ({ ...e })), parent_id: null,
  }))
}
function onPhoto(file) {
  const reader = new FileReader()
  reader.onload = (e) => { ctx.photo = e.target.result }
  reader.readAsDataURL(file.raw)
}
function runCompare() {
  const init = ctx.unifyInit ? { VCD: ctx.VCD0, Glc: ctx.Glc0, Gln: ctx.Gln0 } : null
  const strategies = cohort.value.map((s) => ({ ...s, initial_state: init }))
  emit('compare', {
    payload: { horizon_days: ctx.horizon, strategies, titer_goal: ctx.titer_goal || null, max_feed_load: ctx.max_feed_load, use_trained_model: ctx.use_trained_model },
    cohort: cohort.value, context: { ...ctx },
  })
}

defineExpose({ loadDemo })
</script>

<style scoped>
.setup { display: grid; grid-template-columns: 320px 1fr; gap: 18px; height: 100%; }
.block-title { font-size: 14px; font-weight: 700; color: #0f172a; margin: 2px 0 10px; }
.block-title.sub { margin-top: 12px; font-size: 13px; color: #334155; }
.block-title .cnt { background: #2563eb; color: #fff; border-radius: 10px; padding: 0 8px; font-size: 12px; margin-left: 4px; }
.ctx-col { background: #f8fafc; border: 1px solid #eef2f7; border-radius: 12px; padding: 14px; overflow: auto; }
.ctx-form :deep(.el-form-item) { margin-bottom: 12px; }
.photo-row { display: flex; align-items: center; gap: 10px; }
.photo-thumb { width: 44px; height: 44px; border-radius: 8px; object-fit: cover; border: 2px solid #cbd5e1; cursor: pointer; }
.init-grid { display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 8px; margin-bottom: 10px; }
.init-grid label { font-size: 11px; color: #64748b; display: block; margin-bottom: 2px; }
.init-grid :deep(.el-input-number) { width: 100%; }

.tray-col { display: flex; flex-direction: column; min-height: 0; }
.tray-head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px; }
.tray-body { flex: 1; overflow: auto; display: flex; flex-direction: column; gap: 10px; padding-right: 4px; }
.empty { color: #94a3b8; font-size: 13px; padding: 40px; text-align: center; border: 1px dashed #e2e8f0; border-radius: 12px; }
.scard { background: #fff; border: 1px solid #eef2f7; border-left: 4px solid; border-radius: 10px; padding: 10px 12px; }
.scard-top { display: flex; align-items: center; gap: 8px; margin-bottom: 8px; }
.dot { width: 12px; height: 12px; border-radius: 50%; flex: none; }
.sname { border: none; outline: none; font-size: 13px; font-weight: 600; color: #0f172a; flex: 1; background: transparent; }
.sname:focus { background: #f1f5f9; border-radius: 4px; }
.rm { margin-left: auto; color: #94a3b8; }
.scard-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }
.tray-foot { padding-top: 12px; }
.go { width: 100%; }
</style>
