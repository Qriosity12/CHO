<template>
  <div class="lab">
    <!-- slim toolbar: recommendation + divergence insight (left) · actions (right) -->
    <div class="toolbar">
      <div class="tl-left" v-if="result && best">
        <span class="lbl">推荐</span>
        <span class="dot" :style="{ background: best.color }"></span>
        <b>{{ best.name }}</b>
        <span class="big">{{ Math.round(best.metrics.final_titer) }}<i>mg/L</i></span>
        <span class="div" :class="{ tie: !result.divergence_day }">
          {{ result.divergence_day ? `两强在 D${result.divergence_day} 后可区分` : '两强到收获仍重叠 · 建议加重复' }}
        </span>
        <span class="mode">{{ result.meta.trained_used ? '训练模型' : '机理模型' }}</span>
      </div>
      <div class="tl-left muted" v-else>{{ loading ? '预测计算中…' : '加载中…' }}</div>

      <div class="tl-right">
        <span v-if="editId" class="editchip">调试中 · {{ editingName }} <button @click="editId=''">完成</button></span>
        <el-button size="small" :loading="loading" @click="predictNow"><el-icon><Refresh /></el-icon> 重算</el-button>
        <el-button size="small" plain @click="exportFigure"><el-icon><Download /></el-icon> 导出图</el-button>
        <el-button size="small" plain @click="exportReport"><el-icon><Document /></el-icon> 报告</el-button>
      </div>
    </div>

    <!-- single-screen coordinated layout -->
    <div class="cmv" v-if="options">
      <!-- LEFT: input / control -->
      <section class="panel ctrl">
        <ControlRail :options="options" :cohort="cohort" :ctx="ctx" :selected-id="selectedId" :edit-id="editId"
          @select="onSelect" @edit="onEnterEdit" @add="onAdd" @remove="onRemove" @load-demo="onLoadDemo" @predict="schedulePredict" />
      </section>

      <!-- CENTER: hero (predicted comparison) over culture-photo timeline -->
      <div class="centercol">
        <section class="panel hero" ref="heroPanel">
          <div class="phead">策略对比 · 两周产量预测<span class="hint">点选任一策略联动全局 · 点 ✎ 后拖动补料点做 What-if</span></div>
          <TiterStrip :data="displayData" :selected-id="selectedId" :edit-id="editId" :goal="ctx.titer_goal || 0"
            @select="onSelect" @enter-edit="onEnterEdit" @feed-edit="onFeedEdit" />
        </section>
        <section class="panel film">
          <CultureFilmstrip :strategy="selectedCohort" :days="days" />
        </section>
      </div>

      <!-- RIGHT: overview + focus + decision -->
      <div class="rightcol">
        <section class="panel">
          <div class="phead sm">结果总览<span class="hint">产量×成本 · 框选回溯共性</span></div>
          <OutcomeOrbit :data="displayData" :selected-id="selectedId" compact @select="onSelect" />
        </section>
        <section class="panel">
          <div class="phead sm">焦点 · 放射轨迹</div>
          <FocusDetail :data="displayData" :selected-id="selectedId" />
        </section>
        <section class="panel deco">
          <HandoffRail :data="displayData" :selected-id="selectedId" @export="onExportPlan" />
        </section>
      </div>
    </div>
    <div v-else class="loading-opts">加载选项中…</div>
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted, nextTick } from 'vue'
import { ElMessage } from 'element-plus'
import ControlRail from './ControlRail.vue'
import TiterStrip from './TiterStrip.vue'
import OutcomeOrbit from './OutcomeOrbit.vue'
import FocusDetail from './FocusDetail.vue'
import CultureFilmstrip from './CultureFilmstrip.vue'
import HandoffRail from './HandoffRail.vue'
import { fetchOptions, compareStrategies, toRequestStrategy } from './api'
import { downloadSvg } from './glyphs'

const options = ref(null)
const heroPanel = ref(null)
const loading = ref(false)
const result = ref(null)
const cohort = reactive([])
const ctx = reactive({ cell_type: 'NK', medium_type: 'RPMI-1640', factors: [], photo: '', titer_goal: 350, max_feed_load: 0.9, horizon: 14, use_trained_model: false,
  weights: { expansion: 0.25, titer: 0.35, safety: 0.20, medium_fit: 0.10, feed_cost: 0.10 } })
const selectedId = ref('')
const editId = ref('')
const beforeMap = reactive({})
let forkSeq = 0
let palette = []

// Original per-day culture photos + morphology (from the legacy ExperimentTimeline / public/images).
const SAMPLE_PHOTOS = {
  0: { photo: '/images/day0.jpg', morph: { 颜色: '淡黄', 汇合度: '20%', 圆度: '0.93', 光泽: '亮', 大小: '13μm', 形态: '球形' }, note: '接种初期，细胞分散均匀' },
  1: { photo: '/images/day1.jpg', morph: { 颜色: '淡黄', 汇合度: '35%', 圆度: '0.91', 光泽: '亮', 大小: '14μm', 形态: '球形' }, note: '细胞状态良好' },
  2: { photo: '/images/day2.jpg', morph: { 颜色: '淡黄', 汇合度: '55%', 圆度: '0.90', 光泽: '较亮', 大小: '15μm', 形态: '球形' }, note: '增殖旺盛' },
  3: { photo: '/images/day3.jpg', morph: { 颜色: '黄', 汇合度: '75%', 圆度: '0.89', 光泽: '较亮', 大小: '15μm', 形态: '轻微聚集' }, note: '开始出现少量聚集' },
  4: { photo: '/images/day4.jpg', morph: { 颜色: '橙黄', 汇合度: '85%', 圆度: '0.87', 光泽: '暗淡', 大小: '16μm', 形态: '轻微聚集' }, note: '需关注聚集情况' },
  5: { photo: '/images/day5.jpg', morph: { 颜色: '黄', 汇合度: '90%', 圆度: '0.85', 光泽: '暗', 大小: '16μm', 形态: '聚集明显' }, note: '传代后细胞重新分散' },
}
const samplePhotos = () => JSON.parse(JSON.stringify(SAMPLE_PHOTOS))

onMounted(async () => {
  try {
    options.value = await fetchOptions()
    palette = options.value.palette || ['#2563eb', '#db2777', '#059669', '#d97706', '#7c3aed', '#0891b2']
    const nk = options.value.cell_types.find((c) => c.value === 'NK')
    if (nk) ctx.factors = [...nk.default_factors]
    onLoadDemo() // always land on a populated, complete system (no wizard)
  } catch (e) { ElMessage.error('加载失败：' + (e.message || e)) }
})

const displayData = computed(() => {
  if (!result.value) return null
  return { ...result.value, strategies: result.value.strategies.map((s) => (beforeMap[s.id] ? { ...s, before: beforeMap[s.id] } : s)) }
})
const best = computed(() => result.value?.strategies.find((s) => s.id === result.value.best_id) || null)
const editingName = computed(() => cohort.find((s) => s.id === editId.value)?.name || '')
const days = computed(() => (result.value ? result.value.days : Array.from({ length: ctx.horizon + 1 }, (_, i) => i)))
const selectedCohort = computed(() => cohort.find((s) => s.id === selectedId.value) || cohort.find((s) => s.id === result.value?.best_id) || cohort[0] || null)

// ---- strategy builders ----
const tplEvents = (v) => (options.value.templates.find((t) => t.value === v)?.events || []).map((e) => ({ ...e }))
const tLabel = (v) => options.value.templates.find((t) => t.value === v)?.label || v
const mShort = (m) => (m || '').replace('专用无血清培养基', '专用基').replace('专用培养基', '专用基').replace('共培养基', '共基')
function makeStrategy(spec) {
  const i = cohort.length
  const tpl = spec.template || 'standard'
  return {
    id: `arm-${Date.now()}-${i}`, name: spec.name || `${spec.cell_type} · ${mShort(spec.medium_type)} · ${tLabel(tpl)}`,
    color: spec.color || palette[i % palette.length], cell_type: spec.cell_type, medium_type: spec.medium_type,
    factors: [...(spec.factors || [])], template: tpl, feed_events: spec.feed_events ? spec.feed_events.map((e) => ({ ...e })) : tplEvents(tpl), parent_id: null,
  }
}

// ---- prediction (debounced live re-predict) ----
function reqPayload() {
  return { horizon_days: ctx.horizon, strategies: cohort.map(toRequestStrategy), titer_goal: ctx.titer_goal || null, max_feed_load: ctx.max_feed_load, use_trained_model: ctx.use_trained_model, objective_weights: { ...ctx.weights } }
}
async function predictNow() {
  if (!cohort.length) { result.value = null; return }
  loading.value = true
  try {
    const res = await compareStrategies(reqPayload())
    result.value = res
    if (!res.strategies.some((s) => s.id === selectedId.value)) selectedId.value = res.best_id
  } catch (e) { ElMessage.error('预测失败：' + (e.response?.data?.detail || e.message || e)) }
  finally { loading.value = false }
}
let timer = null
function schedulePredict() { clearTimeout(timer); timer = setTimeout(predictNow, 220) }

// ---- coordination handlers ----
function onSelect(id) { selectedId.value = id }
function onEnterEdit(id) { editId.value = editId.value === id ? '' : id }
function onAdd() { cohort.push(makeStrategy({ cell_type: ctx.cell_type, medium_type: ctx.medium_type, factors: ctx.factors, template: 'standard' })); schedulePredict() }
function onRemove(id) {
  const i = cohort.findIndex((s) => s.id === id)
  if (i >= 0) cohort.splice(i, 1)
  delete beforeMap[id]
  if (selectedId.value === id) selectedId.value = ''
  if (editId.value === id) editId.value = ''
  schedulePredict()
}
function onLoadDemo() {
  cohort.splice(0, cohort.length)
  ;(options.value.demo_cohort || []).forEach((d, i) => cohort.push({
    id: d.id, name: d.name, color: d.color || palette[i % palette.length], cell_type: d.cell_type, medium_type: d.medium_type,
    factors: [...d.factors], template: d.template, feed_events: d.feed_events.map((e) => ({ ...e })), parent_id: null,
    photos: samplePhotos(), // seed with the original per-day culture photos
  }))
  Object.keys(beforeMap).forEach((k) => delete beforeMap[k])
  forkSeq = 0; editId.value = ''
  predictNow()
}
async function onFeedEdit({ id, events }) {
  const strat = cohort.find((s) => s.id === id)
  if (!strat) return
  if (!strat.parent_id) {
    const forkId = `${id}-f${++forkSeq}`
    const parent = result.value.strategies.find((s) => s.id === id)
    beforeMap[forkId] = parent ? parent.trajectory.map((p) => ({ day: p.day, titer: p.titer })) : null
    cohort.push({ ...strat, id: forkId, name: `${strat.name} ◇调试`, parent_id: id, feed_events: events.map((e) => ({ ...e })) })
    editId.value = forkId; selectedId.value = forkId
  } else {
    strat.feed_events = events.map((e) => ({ ...e }))
  }
  predictNow()
}

// ---- exports ----
function exportFigure() {
  const el = heroPanel.value && heroPanel.value.querySelector('svg')
  if (!el) return
  downloadSvg(el, `titerstrip-${Date.now()}.svg`)
  ElMessage.success('已导出主视图 SVG 矢量图')
}
function onExportPlan({ chosen, runner }) { exportReport(chosen, runner) }
function exportReport(chosenArg, runnerArg) {
  const r = result.value; if (!r) return
  const chosen = (chosenArg && chosenArg.metrics) ? chosenArg : (r.strategies.find((s) => s.id === selectedId.value) || best.value)
  const rest = (r.ranking || []).filter((id) => id !== chosen.id)
  const runner = (runnerArg && runnerArg.metrics) ? runnerArg : (rest.length ? r.strategies.find((s) => s.id === rest[0]) : null)
  const h = r.days[r.days.length - 1]
  const L = []
  L.push(`# 细胞培养策略决策报告\n`)
  L.push(`- 预测周期：${h} 天 · 模式：${r.meta.prediction_mode}`)
  L.push(`\n## 决策\n`)
  L.push(`- **主验证**：${chosen.name} — 终点 Titer ${Math.round(chosen.metrics.final_titer)} mg/L（置信 ${(chosen.metrics.confidence*100).toFixed(0)}% ${chosen.metrics.confidence_grade}，扩增 ${chosen.metrics.expansion_fold}×，风险 ${(chosen.metrics.risk_score*100).toFixed(0)}%）`)
  L.push(`- **为何胜出**：${chosen.metrics.drivers.join('、')}`)
  if (runner) L.push(`- **匹配对照**：${runner.name}（Δ终点Titer ${Math.round(chosen.metrics.final_titer - runner.metrics.final_titer)} mg/L）`)
  L.push(r.divergence_day ? `- **可区分起点**：D${r.divergence_day}` : `- **提示**：两强到收获日仍统计重叠，建议加重复或延长培养`)
  L.push(`\n## 候选排名\n`)
  r.ranking.forEach((id, i) => { const s = r.strategies.find((x) => x.id === id); L.push(`${i+1}. ${s.name} — Titer ${Math.round(s.metrics.final_titer)} · 置信 ${(s.metrics.confidence*100).toFixed(0)}% · ${s.metrics.pareto ? 'Pareto' : '非Pareto'} · 扩增 ${s.metrics.expansion_fold}×`) })
  L.push(`\n## 最小验证计划\n- 重复 n=3\n- 关键采样日：D0, ${r.divergence_day ? 'D'+Math.max(1,r.divergence_day-1)+', D'+r.divergence_day+', ' : ''}D7, D${h}\n- 判别读数：Titer、VCD、Lac/Amm`)
  const blob = new Blob([L.join('\n')], { type: 'text/markdown;charset=utf-8' })
  const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = `decision-${Date.now()}.md`; a.click(); URL.revokeObjectURL(a.href)
  ElMessage.success('已导出决策与验证计划')
}
</script>

<style scoped>
.lab { display: flex; flex-direction: column; height: 100%; min-height: 0; background: #f1f5f9; }
.toolbar { display: flex; align-items: center; justify-content: space-between; padding: 6px 12px; background: #fff; border-bottom: 1px solid #e2e8f0; flex: none; }
.tl-left { display: flex; align-items: center; gap: 10px; font-size: 13px; color: #334155; }
.tl-left.muted { color: #94a3b8; }
.tl-left .lbl { color: #94a3b8; font-size: 12px; }
.tl-left .dot { width: 11px; height: 11px; border-radius: 50%; }
.tl-left .big { font-size: 17px; font-weight: 800; color: #0f172a; }
.tl-left .big i { font-size: 10px; font-weight: 500; color: #94a3b8; font-style: normal; margin-left: 2px; }
.tl-left .div { color: #0284c7; background: #f0f9ff; padding: 2px 8px; border-radius: 8px; font-size: 12px; }
.tl-left .div.tie { color: #b45309; background: #fffbeb; }
.tl-left .mode { color: #64748b; font-size: 11px; border: 1px solid #e2e8f0; border-radius: 6px; padding: 1px 6px; }
.tl-right { display: flex; align-items: center; gap: 8px; }
.editchip { font-size: 12px; color: #92400e; background: #fffbeb; border: 1px solid #fde68a; border-radius: 6px; padding: 2px 8px; }
.editchip button { border: none; background: #f59e0b; color: #fff; border-radius: 4px; padding: 0 6px; margin-left: 4px; cursor: pointer; }

.cmv { flex: 1; min-height: 0; display: grid; grid-template-columns: 274px minmax(0, 1fr) 338px; gap: 10px; padding: 10px; }
.panel { background: #fff; border: 1px solid #eef2f7; border-radius: 12px; padding: 10px; min-height: 0; overflow: auto; }
.centercol { display: flex; flex-direction: column; gap: 10px; min-height: 0; }
.centercol .hero { flex: 1.05 1 0; overflow: auto; }
.centercol .film { flex: 0.95 1 0; min-height: 0; overflow: hidden; }
.phead { font-size: 13px; font-weight: 700; color: #0f172a; margin-bottom: 4px; }
.phead.sm { font-size: 12px; }
.phead .hint { font-weight: 400; color: #94a3b8; font-size: 11px; margin-left: 8px; }
.rightcol { display: grid; grid-template-rows: minmax(150px, 0.85fr) minmax(196px, 1fr) minmax(190px, 1.05fr); gap: 10px; min-height: 0; }
.rightcol .panel { padding: 10px; }
.panel.deco { padding: 0; border: none; background: transparent; overflow: visible; }
.loading-opts { padding: 40px; text-align: center; color: #94a3b8; }
</style>
