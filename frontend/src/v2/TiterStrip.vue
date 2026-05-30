<template>
  <div class="titerstrip" ref="wrap">
    <!-- compact legend -->
    <div class="ts-legend">
      <span class="lg"><i class="sw spine"></i>预测Titer</span>
      <span class="lg"><i class="sw band"></i>置信区间(随时间发散)</span>
      <span class="lg"><i class="sw gain"></i>当日增量</span>
      <span class="lg"><i class="mk glc"></i>葡萄糖</span>
      <span class="lg"><i class="mk gln"></i>谷氨酰胺</span>
      <span class="lg"><i class="mk exch"></i>换液</span>
      <span class="lg"><i class="sw heat"></i>代谢压力</span>
      <span class="lg"><i class="mk warn">⚠</i>代谢阈值事件</span>
      <span class="lg"><i class="mk lead">▲</i>领先反超</span>
      <span class="lg"><i class="sw phase"></i>生长相带</span>
      <span class="lg curtain-lg"><i class="sw curtain"></i>可区分起始日</span>
      <span class="lg" v-if="goal>0"><i class="sw goal"></i>目标Titer</span>
    </div>
    <!-- comparison-basis control (Gleicher: superposition vs explicit difference) -->
    <div class="ts-controls">
      <span class="cl">对比基准</span>
      <div class="seg">
        <button :class="{ on: !deltaMode }" @click="deltaMode = false">绝对值</button>
        <button :class="{ on: deltaMode }" @click="deltaMode = true">Δ vs 基准</button>
      </div>
      <span class="ch" v-if="deltaMode">基准 = <b>{{ refName }}</b> · 绿=更优 / 红=更差 · 灰带=差异置信区间(不含0则显著)</span>
      <span class="ch" v-else>叠加视图看形状；切到 Δ 看精确差异与显著性</span>
    </div>
    <!-- auto-generated insights -->
    <div class="ts-insights" v-if="insights.length">
      <span v-for="(it, i) in insights" :key="i" class="ins" :class="it.kind">{{ it.text }}</span>
    </div>
    <svg ref="svg"></svg>
    <div class="ts-tip" v-show="tip.show" :style="{ left: tip.x + 'px', top: tip.y + 'px' }" v-html="tip.html"></div>
    <!-- synchronized comparison cursor: ranked panel at the hovered day -->
    <div class="ts-rank" v-show="cur.show" :style="{ left: cur.x + 'px', top: cur.y + 'px' }">
      <div class="rk-head">D{{ cur.day }} · 当日排名</div>
      <div v-for="r in cur.rows" :key="r.id" class="rk-row" :class="{ me: r.id === selectedId }">
        <span class="sw" :style="{ background: r.color }"></span>
        <span class="nm">{{ r.name }}</span>
        <span class="vbar"><i :style="{ width: r.barPct + '%', background: r.color }"></i></span>
        <span class="val">{{ Math.round(r.titer) }}</span>
        <span class="dl" :class="{ neg: r.delta < 0 }">{{ r.delta === 0 ? '领先' : (r.delta > 0 ? '+' + Math.round(r.delta) : Math.round(r.delta)) }}</span>
      </div>
      <div class="rk-foot" :class="cur.distinct ? 'ok' : 'tie'">{{ cur.distinct ? '✓ 前二置信区间已分离' : '≈ 前二置信区间重叠 · 暂不可区分' }}</div>
    </div>
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted, onBeforeUnmount, watch, nextTick } from 'vue'
import * as d3 from 'd3'
import { stressColor, drawVerdictCap, ensureGlyphStyles } from './glyphs'

const props = defineProps({
  data: { type: Object, default: null },
  selectedId: { type: String, default: '' },
  editId: { type: String, default: '' },
  goal: { type: Number, default: 0 },           // target titer line
})
const emit = defineEmits(['select', 'enter-edit', 'feed-edit'])

const wrap = ref(null)
const svg = ref(null)
const tip = reactive({ show: false, x: 0, y: 0, html: '' })
const cur = reactive({ show: false, x: 0, y: 0, day: 0, rows: [], distinct: true })
const insights = ref([])
const deltaMode = ref(false)
const refName = ref('')

const M = { top: 60, left: 200, right: 148, bottom: 18 }
const ROW_H = 98
const SPINE_PAD = 9
const SPINE_H = 64
const HEAT_H = 9

// render-scoped shared state for the comparison cursor
let layouts = []       // [{ s, rowTop, y, base }]
let cursorLayer = null
let cctx = null        // { x, days, horizon, plotTop, plotBot, maxTiter }

let ro = null
onMounted(() => {
  ensureGlyphStyles()
  if (typeof window !== 'undefined' && window.location.search.includes('delta')) deltaMode.value = true
  ro = new ResizeObserver(() => render())
  ro.observe(wrap.value)
  render()
})
onBeforeUnmount(() => { if (ro) ro.disconnect() })
watch(() => [props.data, props.selectedId, props.editId, props.goal, deltaMode.value], () => nextTick(render), { deep: true })

function orderedStrategies() {
  if (!props.data) return []
  const rank = props.data.ranking || []
  const byId = new Map(props.data.strategies.map((s) => [s.id, s]))
  const ordered = rank.map((id) => byId.get(id)).filter(Boolean)
  props.data.strategies.forEach((s) => { if (!rank.includes(s.id)) ordered.push(s) })
  return ordered
}
function feedMarks(s) {
  return s.trajectory.filter((p) => p.feed.Feed_Glc > 0 || p.feed.Feed_Gln > 0 || p.feed.media_exchange_pct > 0 || p.feed.sampling)
    .map((p) => ({ day: p.day, ...p.feed, titer: p.titer }))
}
function eventsFromStrategy(s) {
  return feedMarks(s).map((m) => ({ day: m.day, Feed_Glc: m.Feed_Glc, Feed_Gln: m.Feed_Gln, Feed_BRvol: 0, media_exchange_pct: m.media_exchange_pct, sampling: m.sampling }))
}

function render() {
  if (!svg.value || !wrap.value) return
  const root = d3.select(svg.value)
  root.selectAll('*').remove()
  layouts = []
  if (!props.data || !props.data.strategies?.length) { insights.value = []; return }

  const strategies = orderedStrategies()
  const days = props.data.days
  const horizon = days[days.length - 1]
  const W = Math.max(720, wrap.value.clientWidth)
  const H = M.top + strategies.length * ROW_H + M.bottom
  root.attr('width', W).attr('height', H).attr('viewBox', `0 0 ${W} ${H}`)

  const plotL = M.left, plotR = W - M.right
  const x = d3.scaleLinear().domain([0, horizon]).range([plotL, plotR])
  const yMax = (d3.max(strategies, (s) => d3.max(s.trajectory, (p) => p.titer_hi)) || 1) * 1.08
  const maxTiter = d3.max(strategies, (s) => s.metrics.final_titer) || 1
  const plotTop = M.top - 6, plotBot = H - M.bottom

  // ---- growth-phase background bands (behind everything) ----
  drawPhaseBands(root, strategies, days, x, plotTop, plotBot)

  // ---- day axis + gridlines ----
  const axis = root.append('g')
  axis.append('line').attr('x1', plotL).attr('x2', plotR).attr('y1', M.top - 10).attr('y2', M.top - 10).attr('stroke', '#e2e8f0')
  days.forEach((d) => {
    const show = d % 2 === 0 || d === horizon
    axis.append('line').attr('x1', x(d)).attr('x2', x(d)).attr('y1', M.top - 13).attr('y2', M.top - 7).attr('stroke', show ? '#94a3b8' : '#e2e8f0')
    if (show) axis.append('text').attr('x', x(d)).attr('y', M.top - 18).attr('text-anchor', 'middle').attr('class', 'ts-daylab').text('D' + d)
  })
  days.forEach((d) => {
    if (d % 2 !== 0 && d !== horizon) return
    root.append('line').attr('x1', x(d)).attr('x2', x(d)).attr('y1', plotTop).attr('y2', plotBot).attr('stroke', '#f1f5f9')
  })

  // ---- divergence curtain ----
  const dd = props.data.divergence_day
  if (dd != null && dd >= 1 && dd <= horizon) {
    const cg = root.append('g')
    cg.append('rect').attr('x', x(dd)).attr('y', plotTop).attr('width', plotR - x(dd)).attr('height', plotBot - plotTop).attr('fill', '#0ea5e9').attr('opacity', 0.05)
    cg.append('line').attr('x1', x(dd)).attr('x2', x(dd)).attr('y1', plotTop).attr('y2', plotBot).attr('stroke', '#0ea5e9').attr('stroke-width', 1.5).attr('stroke-dasharray', '4 3').attr('opacity', 0.7)
    cg.append('text').attr('x', x(dd) + 4).attr('y', M.top - 30).attr('class', 'ts-curtain-lab').text(`可区分 · D${dd}`)
  }

  // ---- leader-change (overtake) markers ----
  const changes = drawLeaderChanges(root, strategies, days, x, plotTop, plotBot)

  // ---- difference-mode baseline (Gleicher explicit encoding) ----
  const ref = strategies.find((s) => s.id === props.selectedId) || strategies.find((s) => s.id === props.data.best_id) || strategies[0]
  refName.value = ref ? ref.name : ''
  let deltaMax = 1
  if (deltaMode.value && ref) {
    deltaMax = (d3.max(strategies, (s) => d3.max(s.trajectory, (p, d) => Math.abs(p.titer - ref.trajectory[d].titer))) || 1) * 1.15
  }

  // ---- rows ----
  const ctx = { x, yMax, plotL, plotR, horizon, maxTiter, W, days, deltaMode: deltaMode.value, ref, deltaMax }
  strategies.forEach((s, i) => drawRow(root, s, i, ctx))

  // ---- pinned strategy ghost overlay (only in absolute mode) ----
  if (!deltaMode.value) drawGhostOverlay(root, strategies, x)

  // ---- cursor layer (topmost) + context ----
  cursorLayer = root.append('g').attr('class', 'ts-cursor').style('pointer-events', 'none')
  cctx = { x, days, horizon, plotTop, plotBot, maxTiter }
  root.on('mouseleave', hideCursor)

  insights.value = buildInsights(strategies, days, horizon, changes, dd)
}

function drawPhaseBands(root, strategies, days, x, top, bot) {
  const horizon = days[days.length - 1]
  const avg = days.map((d) => d3.mean(strategies, (s) => s.trajectory[d].VCD))
  const g = days.map((d, i) => (i === 0 ? 0 : (avg[i] - avg[i - 1]) / Math.max(avg[i - 1], 1e-6)))
  let lagEnd = days.findIndex((d, i) => i >= 1 && g[i] >= 0.12)
  if (lagEnd < 1) lagEnd = 2
  let statStart = days.findIndex((d, i) => i > lagEnd && g[i] < 0.06)
  if (statStart <= lagEnd) statStart = Math.max(lagEnd + 1, horizon - 3)
  lagEnd = Math.min(lagEnd, horizon - 2); statStart = Math.min(Math.max(statStart, lagEnd + 1), horizon)
  const segs = [
    { a: 0, b: lagEnd, label: '迟滞期', fill: '#f8fafc' },
    { a: lagEnd, b: statStart, label: '对数生长期', fill: '#f1f5f9' },
    { a: statStart, b: horizon, label: '平台 / 收获期', fill: '#f8fafc' },
  ].filter((s) => s.b > s.a)
  const layer = root.append('g')
  segs.forEach((seg, i) => {
    layer.append('rect').attr('x', x(seg.a)).attr('y', top).attr('width', x(seg.b) - x(seg.a)).attr('height', bot - top).attr('fill', seg.fill).attr('opacity', 0.7)
    if (i > 0) layer.append('line').attr('x1', x(seg.a)).attr('x2', x(seg.a)).attr('y1', top).attr('y2', bot).attr('stroke', '#e2e8f0').attr('stroke-dasharray', '2 3')
    layer.append('text').attr('x', (x(seg.a) + x(seg.b)) / 2).attr('y', M.top - 44).attr('text-anchor', 'middle').attr('class', 'ts-phase-lab').text(seg.label)
  })
}

function drawLeaderChanges(root, strategies, days, x, top, bot) {
  const leaderByDay = days.map((d) => strategies.reduce((a, b) => (b.trajectory[d].titer > a.trajectory[d].titer ? b : a)))
  const changes = []
  for (let i = 1; i < days.length; i++) {
    if (leaderByDay[i].id !== leaderByDay[i - 1].id) changes.push({ day: days[i], from: leaderByDay[i - 1], to: leaderByDay[i] })
  }
  const layer = root.append('g')
  changes.forEach((c) => {
    layer.append('line').attr('x1', x(c.day)).attr('x2', x(c.day)).attr('y1', top).attr('y2', bot).attr('stroke', '#a855f7').attr('stroke-width', 1).attr('stroke-dasharray', '2 4').attr('opacity', 0.4)
  })
  return changes
}

function drawRow(root, s, i, ctx) {
  const { x, yMax, plotL, plotR, horizon, maxTiter, W } = ctx
  const rowTop = M.top + i * ROW_H
  const spineTop = rowTop + SPINE_PAD
  const base = spineTop + SPINE_H
  const y = d3.scaleLinear().domain([0, yMax]).range([base, spineTop])
  const yD = d3.scaleLinear().domain([-ctx.deltaMax, ctx.deltaMax]).range([base, spineTop])
  const dval = (p) => p.titer - (ctx.ref ? ctx.ref.trajectory[p.day].titer : 0)
  const yv = ctx.deltaMode ? (p) => yD(dval(p)) : (p) => y(p.titer)
  const color = s.color || '#2563eb'
  const isSel = s.id === props.selectedId
  const isEdit = s.id === props.editId
  const m = s.metrics
  const traj = s.trajectory
  layouts.push({ s, rowTop, y, base, yv })

  const g = root.append('g').attr('class', 'ts-row').attr('data-id', s.id)
  g.append('rect').attr('x', 4).attr('y', rowTop).attr('width', W - 8).attr('height', ROW_H - 6).attr('rx', 8)
    .attr('fill', isSel ? color : '#ffffff').attr('fill-opacity', isSel ? 0.05 : 0)
    .attr('stroke', isEdit ? '#f59e0b' : (isSel ? color : '#eef2f7')).attr('stroke-width', isEdit ? 2 : 1).attr('stroke-dasharray', isEdit ? '5 3' : null)

  if (ctx.deltaMode) {
    drawDelta(g, s, traj, ctx, { yD, base, spineTop, plotL, plotR, x })
  } else {
    // graded confidence band — outer (light) + inner ~50% (darker)
    const outerArea = d3.area().x((p) => x(p.day)).y0((p) => y(p.titer_lo)).y1((p) => y(p.titer_hi)).curve(d3.curveMonotoneX)
    g.append('path').datum(traj).attr('d', outerArea).attr('fill', color).attr('opacity', 0.12)
    const innerPts = traj.map((p) => ({ day: p.day, lo: p.titer_q1 != null ? p.titer_q1 : p.titer - 0.5 * (p.titer - p.titer_lo), hi: p.titer_q3 != null ? p.titer_q3 : p.titer + 0.5 * (p.titer_hi - p.titer) }))
    const innerArea = d3.area().x((p) => x(p.day)).y0((p) => y(p.lo)).y1((p) => y(p.hi)).curve(d3.curveMonotoneX)
    g.append('path').datum(innerPts).attr('d', innerArea).attr('fill', color).attr('opacity', 0.20)
    const lineLo = d3.line().x((p) => x(p.day)).y((p) => y(p.titer_lo)).curve(d3.curveMonotoneX)
    const lineHi = d3.line().x((p) => x(p.day)).y((p) => y(p.titer_hi)).curve(d3.curveMonotoneX)
    g.append('path').datum(traj).attr('d', lineLo).attr('fill', 'none').attr('stroke', color).attr('stroke-width', 0.8).attr('opacity', 0.4).attr('stroke-dasharray', '3 2')
    g.append('path').datum(traj).attr('d', lineHi).attr('fill', 'none').attr('stroke', color).attr('stroke-width', 0.8).attr('opacity', 0.4).attr('stroke-dasharray', '3 2')

    // dual-tone cumulative fill
    const withPrev = traj.map((p, k) => ({ ...p, prev: k === 0 ? 0 : traj[k - 1].titer }))
    const darkArea = d3.area().x((p) => x(p.day)).y0(base).y1((p) => y(p.prev)).curve(d3.curveMonotoneX)
    const lightArea = d3.area().x((p) => x(p.day)).y0((p) => y(p.prev)).y1((p) => y(p.titer)).curve(d3.curveMonotoneX)
    g.append('path').datum(withPrev).attr('d', darkArea).attr('fill', color).attr('opacity', 0.34)
    g.append('path').datum(withPrev).attr('d', lightArea).attr('fill', color).attr('opacity', 0.72)
    const prevLine = d3.line().x((p) => x(p.day)).y((p) => y(p.prev)).curve(d3.curveMonotoneX)
    g.append('path').datum(withPrev).attr('d', prevLine).attr('fill', 'none').attr('stroke', '#ffffff').attr('stroke-width', 0.7).attr('opacity', 0.5)

    // target titer line
    if (props.goal > 0 && props.goal <= yMax) {
      g.append('line').attr('x1', plotL).attr('x2', plotR).attr('y1', y(props.goal)).attr('y2', y(props.goal)).attr('stroke', '#ef4444').attr('stroke-width', 0.9).attr('stroke-dasharray', '6 3').attr('opacity', 0.5)
      if (i === 0) g.append('text').attr('x', plotR - 2).attr('y', y(props.goal) - 3).attr('text-anchor', 'end').attr('class', 'ts-goal-lab').text(`目标 ${props.goal}`)
    }
    // "before" overlay (what-if)
    if (s.before && s.before.length) {
      const beforeLine = d3.line().x((p) => x(p.day)).y((p) => y(p.titer)).curve(d3.curveMonotoneX)
      g.append('path').datum(s.before).attr('d', beforeLine).attr('fill', 'none').attr('stroke', '#64748b').attr('stroke-width', 1.4).attr('stroke-dasharray', '5 4').attr('opacity', 0.7)
    }
    // spine
    const spine = d3.line().x((p) => x(p.day)).y((p) => y(p.titer)).curve(d3.curveMonotoneX)
    g.append('path').datum(traj).attr('d', spine).attr('fill', 'none').attr('stroke', color).attr('stroke-width', 2.4).attr('opacity', 0.5 + 0.5 * (m.confidence || 0.7)).attr('stroke-linecap', 'round')
  }

  // metabolic-stress heat-lane
  const laneY = base + 6
  const cellW = (x(1) - x(0))
  g.append('g').selectAll('rect.heat').data(traj.slice(1)).enter().append('rect')
    .attr('x', (p) => x(p.day) - cellW).attr('y', laneY).attr('width', cellW + 0.6).attr('height', HEAT_H).attr('fill', (p) => stressColor(p.stress)).attr('opacity', 0.85)
  g.append('text').attr('x', plotL - 4).attr('y', laneY + HEAT_H - 1).attr('text-anchor', 'end').attr('class', 'ts-lane-lab').text('压力')

  // metabolic threshold event glyphs (earliest crossing of each kind)
  drawThresholdEvents(g, traj, x, yv)

  // feed-event marks
  const marks = feedMarks(s)
  const feedScale = d3.scaleLinear().domain([0, 0.7]).range([0, 26]).clamp(true)
  const markG = g.append('g')
  marks.forEach((mk) => {
    const mg = markG.append('g').attr('transform', `translate(${x(mk.day)},${yv(mk)})`).style('cursor', isEdit ? 'grab' : 'pointer')
    if (mk.media_exchange_pct > 0) mg.append('path').attr('d', 'M0,-6 L6,0 L0,6 L-6,0 Z').attr('fill', '#7c3aed').attr('stroke', '#fff').attr('stroke-width', 1)
    if (mk.Feed_Glc > 0) { const h = feedScale(mk.Feed_Glc); mg.append('line').attr('y1', 0).attr('y2', -h).attr('stroke', '#0d9488').attr('stroke-width', 2.4); mg.append('path').attr('transform', `translate(0,${-h})`).attr('d', 'M0,-5 L4,1 L-4,1 Z').attr('fill', '#0d9488') }
    if (mk.Feed_Gln > 0) { const h = feedScale(mk.Feed_Gln * 2.2); mg.append('line').attr('y1', 0).attr('y2', h).attr('stroke', '#db2777').attr('stroke-width', 2.4); mg.append('path').attr('transform', `translate(0,${h})`).attr('d', 'M0,5 L4,-1 L-4,-1 Z').attr('fill', '#db2777') }
    if (mk.sampling) mg.append('circle').attr('r', 3.2).attr('fill', 'none').attr('stroke', '#475569').attr('stroke-width', 1.4)
    if (isEdit) { mg.on('mouseenter', (ev) => showFeedTip(ev, s, mk)).on('mouseleave', hideTip); attachDrag(mg, s, mk, ctx, yv) }
  })

  // hit area -> comparison cursor + click select (disabled in edit so drag works)
  g.append('rect').attr('x', plotL).attr('y', rowTop).attr('width', plotR - plotL).attr('height', ROW_H - 6)
    .attr('fill', 'transparent').style('cursor', 'pointer').style('pointer-events', isEdit ? 'none' : 'all')
    .on('mousemove', (ev) => updateCursor(ev)).on('click', () => emit('select', s.id))

  drawGutter(g, s, rowTop, color, isEdit)
  drawVerdictCap(g, { x: W - M.right + 10, y: rowTop + 12, w: M.right - 22, h: ROW_H - 30, m, color, maxTiter, before: s.before })
}

function drawThresholdEvents(g, traj, x, y) {
  const evs = []
  const firstGlc = traj.find((p) => p.Glc < 1.0 && p.day > 0)
  if (firstGlc) evs.push({ day: firstGlc.day, titer: firstGlc.titer, sym: '▽', col: '#0d9488', title: '葡萄糖接近耗竭' })
  const firstAmm = traj.find((p) => p.Amm > 4.0)
  if (firstAmm) evs.push({ day: firstAmm.day, titer: firstAmm.titer, sym: '⚠', col: '#dc2626', title: '氨累积风险' })
  const firstLac = traj.find((p) => p.Lac > 18.0)
  if (firstLac) evs.push({ day: firstLac.day, titer: firstLac.titer, sym: '◆', col: '#f59e0b', title: '乳酸偏高' })
  evs.forEach((e) => {
    g.append('text').attr('x', x(e.day)).attr('y', y(e.titer) - 9).attr('text-anchor', 'middle').attr('class', 'ts-thr').attr('fill', e.col).text(e.sym)
      .append('title').text(`D${e.day} ${e.title}`)
  })
}

function drawDelta(g, s, traj, ctx, geo) {
  const { yD, base, spineTop, plotL, plotR, x } = geo
  const color = s.color || '#2563eb'
  const ref = ctx.ref
  const zero = yD(0)
  g.append('line').attr('x1', plotL).attr('x2', plotR).attr('y1', zero).attr('y2', zero).attr('stroke', '#94a3b8').attr('stroke-width', 1).attr('opacity', 0.6)
  g.append('text').attr('x', plotL - 4).attr('y', zero + 3).attr('text-anchor', 'end').attr('class', 'ts-lane-lab').text(s.id === ref.id ? '基准' : 'Δ')
  if (s.id === ref.id) return  // baseline row is flat at 0
  const dpts = traj.map((p, d) => {
    const r = ref.trajectory[d]
    const se1 = (p.titer_hi - p.titer_lo) / (2 * 1.645)
    const se2 = (r.titer_hi - r.titer_lo) / (2 * 1.645)
    const half = 1.96 * Math.sqrt(se1 * se1 + se2 * se2)
    const dv = p.titer - r.titer
    return { day: p.day, dv, lo: dv - half, hi: dv + half }
  })
  const ci = d3.area().x((p) => x(p.day)).y0((p) => yD(p.lo)).y1((p) => yD(p.hi)).curve(d3.curveMonotoneX)
  g.append('path').datum(dpts).attr('d', ci).attr('fill', '#64748b').attr('opacity', 0.14)
  const safe = String(s.id).replace(/[^a-zA-Z0-9_-]/g, '')
  const id1 = `tspos-${safe}`, id2 = `tsneg-${safe}`
  const defs = g.append('defs')
  defs.append('clipPath').attr('id', id1).append('rect').attr('x', plotL).attr('y', spineTop).attr('width', plotR - plotL).attr('height', Math.max(0, zero - spineTop))
  defs.append('clipPath').attr('id', id2).append('rect').attr('x', plotL).attr('y', zero).attr('width', plotR - plotL).attr('height', Math.max(0, base - zero))
  const full = d3.area().x((p) => x(p.day)).y0(zero).y1((p) => yD(p.dv)).curve(d3.curveMonotoneX)
  g.append('path').datum(dpts).attr('d', full).attr('fill', '#16a34a').attr('opacity', 0.42).attr('clip-path', `url(#${id1})`)
  g.append('path').datum(dpts).attr('d', full).attr('fill', '#dc2626').attr('opacity', 0.42).attr('clip-path', `url(#${id2})`)
  const line = d3.line().x((p) => x(p.day)).y((p) => yD(p.dv)).curve(d3.curveMonotoneX)
  g.append('path').datum(dpts).attr('d', line).attr('fill', 'none').attr('stroke', color).attr('stroke-width', 2).attr('opacity', 0.92)
}

function drawGhostOverlay(root, strategies, x) {
  if (!props.selectedId) return
  const sel = strategies.find((s) => s.id === props.selectedId)
  if (!sel) return
  const layer = root.append('g').style('pointer-events', 'none')
  layouts.forEach((L) => {
    if (L.s.id === props.selectedId) return
    const line = d3.line().x((p) => x(p.day)).y((p) => L.y(p.titer)).curve(d3.curveMonotoneX)
    layer.append('path').datum(sel.trajectory).attr('d', line).attr('fill', 'none').attr('stroke', sel.color).attr('stroke-width', 1.3).attr('stroke-dasharray', '2 3').attr('opacity', 0.55)
  })
}

// ---- comparison cursor ----
function updateCursor(ev) {
  if (!cctx || props.editId) return
  const day = Math.max(0, Math.min(cctx.horizon, Math.round(cctx.x.invert(ev.offsetX))))
  cursorLayer.selectAll('*').remove()
  cursorLayer.append('line').attr('x1', cctx.x(day)).attr('x2', cctx.x(day)).attr('y1', cctx.plotTop).attr('y2', cctx.plotBot).attr('stroke', '#0f172a').attr('stroke-width', 1).attr('opacity', 0.45)
  layouts.forEach((L) => {
    const p = L.s.trajectory[day]
    cursorLayer.append('circle').attr('cx', cctx.x(day)).attr('cy', L.yv(p)).attr('r', 3).attr('fill', L.s.color).attr('stroke', '#fff').attr('stroke-width', 1)
  })
  const rows = layouts.map((L) => ({ id: L.s.id, name: L.s.name, color: L.s.color, p: L.s.trajectory[day] }))
    .sort((a, b) => b.p.titer - a.p.titer)
  const lead = rows[0]
  const r = wrap.value.getBoundingClientRect()
  let distinct = true
  if (rows.length >= 2) distinct = !(rows[0].p.titer_lo <= rows[1].p.titer_hi && rows[1].p.titer_lo <= rows[0].p.titer_hi)
  cur.day = day
  cur.distinct = distinct
  cur.rows = rows.map((rw) => ({ id: rw.id, name: rw.name, color: rw.color, titer: rw.p.titer, delta: rw.p.titer - lead.p.titer, barPct: Math.round(100 * rw.p.titer / Math.max(cctx.maxTiter, 1)) }))
  cur.x = Math.min(ev.clientX - r.left + 16, r.width - 220)
  cur.y = Math.min(ev.clientY - r.top + 12, r.height - 40)
  cur.show = true
}
function hideCursor() { cur.show = false; if (cursorLayer) cursorLayer.selectAll('*').remove() }

// ---- auto insights ----
function buildInsights(strategies, days, horizon, changes, dd) {
  const out = []
  const final = strategies.map((s) => ({ s, t: s.trajectory[horizon].titer })).sort((a, b) => b.t - a.t)
  if (final.length >= 2) out.push({ kind: 'good', text: `收获日 ${final[0].s.name} 领先第二名 ${Math.round(final[0].t - final[1].t)} mg/L` })
  out.push(dd ? { kind: 'info', text: `两强策略 D${dd} 起置信区间分离、可区分` } : { kind: 'warn', text: '两强到收获仍重叠 · 建议加重复/延长培养' })
  if (changes && changes.length) { const c = changes[changes.length - 1]; out.push({ kind: 'info', text: `${c.to.name} 在 D${c.day} 反超 ${c.from.name}` }) }
  // earliest metabolic risk across cohort
  let risk = null
  strategies.forEach((s) => {
    const a = s.trajectory.find((p) => p.Amm > 4.0); const gdep = s.trajectory.find((p) => p.Glc < 1.0 && p.day > 0)
    if (a && (!risk || a.day < risk.day)) risk = { day: a.day, text: `${s.name} D${a.day} 氨累积风险` }
    if (gdep && (!risk || gdep.day < risk.day)) risk = { day: gdep.day, text: `${s.name} D${gdep.day} 葡萄糖接近耗竭` }
  })
  if (risk) out.push({ kind: 'warn', text: risk.text })
  return out.filter(Boolean)
}

function drawGutter(g, s, rowTop, color, isEdit) {
  const m = s.metrics; const gx = 12; const cy = rowTop + 6
  const gg = g.append('g')
  gg.append('rect').attr('x', gx).attr('y', cy + 4).attr('width', 8).attr('height', ROW_H - 24).attr('rx', 3).attr('fill', color)
  gg.append('text').attr('x', gx + 16).attr('y', cy + 18).attr('class', 'ts-name').text(s.name)
  gg.append('text').attr('x', gx + 16).attr('y', cy + 36).attr('class', 'ts-sub').text(`${cellLabel(s.cell_type)} · ${s.medium_type}`)
  gg.append('text').attr('x', gx + 16).attr('y', cy + 52).attr('class', 'ts-sub2').text((s.factors && s.factors.length) ? s.factors.join(' + ') : '无外加因子')
  const conf = m.confidence
  const pill = gg.append('g').attr('transform', `translate(${gx + 16},${cy + 60})`)
  pill.append('rect').attr('width', 96).attr('height', 16).attr('rx', 8).attr('fill', conf >= 0.78 ? '#dcfce7' : (conf >= 0.6 ? '#fef9c3' : '#fee2e2'))
  pill.append('text').attr('x', 6).attr('y', 12).attr('class', 'ts-pill').attr('fill', conf >= 0.78 ? '#166534' : (conf >= 0.6 ? '#854d0e' : '#991b1b')).text(`置信 ${(conf * 100).toFixed(0)}% · ${m.confidence_grade}`)
  const eb = gg.append('g').attr('transform', `translate(${gx + 120},${cy + 60})`).style('cursor', 'pointer').on('click', (ev) => { ev.stopPropagation(); emit('enter-edit', s.id) })
  eb.append('rect').attr('width', 52).attr('height', 16).attr('rx', 8).attr('fill', isEdit ? '#f59e0b' : '#f1f5f9').attr('stroke', isEdit ? '#d97706' : '#cbd5e1')
  eb.append('text').attr('x', 26).attr('y', 12).attr('text-anchor', 'middle').attr('class', 'ts-editbtn').attr('fill', isEdit ? '#fff' : '#475569').text(isEdit ? '调试中' : '✎ 微调')
}

function attachDrag(mg, s, mk, ctx, y) {
  const { x, horizon } = ctx
  const drag = d3.drag()
    .on('start', function () { d3.select(this).style('cursor', 'grabbing'); hideTip() })
    .on('drag', function (ev) {
      const day = Math.max(1, Math.min(horizon, Math.round(x.invert(ev.x)))); mk._day = day
      mk._glcDelta = -(ev.y - y(mk)) * 0.006
      d3.select(this).attr('transform', `translate(${x(day)},${ev.y})`)
    })
    .on('end', function () {
      d3.select(this).style('cursor', 'grab')
      const events = eventsFromStrategy(s)
      const target = events.find((e) => e.day === mk.day) || { day: mk.day, Feed_Glc: 0, Feed_Gln: 0, media_exchange_pct: 0, sampling: false }
      if (!events.includes(target)) events.push(target)
      if (mk._day != null) target.day = mk._day
      if (mk._glcDelta != null) target.Feed_Glc = Math.max(0, +(target.Feed_Glc + mk._glcDelta).toFixed(3))
      emit('feed-edit', { id: s.id, events })
    })
  mg.call(drag)
}

function tipPos(ev) { const r = wrap.value.getBoundingClientRect(); return { x: ev.clientX - r.left + 14, y: ev.clientY - r.top + 12 } }
function showFeedTip(ev, s, mk) {
  const pos = tipPos(ev); tip.x = pos.x; tip.y = pos.y; tip.show = true
  tip.html = `<b style="color:${s.color}">${s.name}</b> · 补料 <b>D${mk.day}</b><div class="tl">Glc ${mk.Feed_Glc} · Gln ${mk.Feed_Gln}${mk.media_exchange_pct ? ' · 换液 ' + mk.media_exchange_pct + '%' : ''}</div><div class="tl edit">可拖动：横向改天 · 纵向改剂量</div>`
}
function hideTip() { tip.show = false }
function cellLabel(ct) { return ({ NK: 'NK', CIK: 'CIK', Nkt: 'NKT', DC: 'DC', 'DC-CIK': 'DC-CIK' })[ct] || ct }
</script>

<style scoped>
.titerstrip { position: relative; width: 100%; }
svg { display: block; width: 100%; font-family: inherit; }
.ts-legend { display: flex; flex-wrap: wrap; gap: 12px; padding: 4px 10px 6px; font-size: 11.5px; color: #475569; }
.ts-legend .lg { display: inline-flex; align-items: center; gap: 5px; }
.ts-legend .sw { width: 16px; height: 10px; border-radius: 2px; display: inline-block; }
.ts-legend .sw.spine { background: #2563eb; height: 3px; }
.ts-legend .sw.band { background: rgba(37,99,235,0.22); }
.ts-legend .sw.gain { background: rgba(37,99,235,0.62); }
.ts-legend .sw.heat { background: linear-gradient(90deg,#16a34a,#f59e0b,#dc2626); }
.ts-legend .sw.phase { background: #f1f5f9; border: 1px solid #e2e8f0; }
.ts-legend .sw.curtain { background: rgba(14,165,233,0.25); border-left: 2px dashed #0ea5e9; }
.ts-legend .sw.goal { background: repeating-linear-gradient(90deg,#ef4444,#ef4444 4px,transparent 4px,transparent 7px); }
.ts-legend .mk { font-size: 12px; }
.ts-legend .mk.glc { color: #0d9488; } .ts-legend .mk.glc::before { content: '▲'; }
.ts-legend .mk.gln { color: #db2777; } .ts-legend .mk.gln::before { content: '▼'; }
.ts-legend .mk.exch { color: #7c3aed; } .ts-legend .mk.exch::before { content: '◆'; }
.ts-legend .mk.warn { color: #dc2626; }
.ts-legend .mk.lead { color: #a855f7; }

.ts-controls { display: flex; align-items: center; gap: 8px; padding: 0 10px 6px; font-size: 11.5px; color: #475569; }
.ts-controls .cl { color: #94a3b8; }
.ts-controls .seg { display: inline-flex; border: 1px solid #cbd5e1; border-radius: 7px; overflow: hidden; }
.ts-controls .seg button { border: none; background: #fff; color: #475569; font-size: 11px; padding: 3px 10px; cursor: pointer; border-right: 1px solid #e2e8f0; }
.ts-controls .seg button:last-child { border-right: none; }
.ts-controls .seg button.on { background: #2563eb; color: #fff; font-weight: 600; }
.ts-controls .ch { color: #94a3b8; }
.ts-controls .ch b { color: #475569; }
.ts-insights { display: flex; flex-wrap: wrap; gap: 8px; padding: 0 10px 8px; }
.ts-insights .ins { font-size: 11.5px; padding: 2px 9px; border-radius: 10px; }
.ts-insights .ins::before { content: '💡 '; }
.ts-insights .good { background: #ecfdf5; color: #047857; }
.ts-insights .info { background: #eff6ff; color: #1d4ed8; }
.ts-insights .warn { background: #fffbeb; color: #b45309; }
.ts-insights .warn::before { content: '⚠ '; }

:deep(.ts-daylab) { font-size: 11px; fill: #64748b; }
:deep(.ts-phase-lab) { font-size: 11px; fill: #94a3b8; font-weight: 600; }
:deep(.ts-name) { font-size: 13px; font-weight: 700; fill: #0f172a; }
:deep(.ts-sub) { font-size: 11px; fill: #475569; }
:deep(.ts-sub2) { font-size: 10.5px; fill: #94a3b8; }
:deep(.ts-pill) { font-size: 10px; font-weight: 600; }
:deep(.ts-editbtn) { font-size: 10px; font-weight: 600; }
:deep(.ts-lane-lab) { font-size: 9px; fill: #94a3b8; }
:deep(.ts-thr) { font-size: 12px; font-weight: 700; cursor: default; }
:deep(.ts-curtain-lab) { font-size: 11px; font-weight: 700; fill: #0284c7; }
:deep(.ts-goal-lab) { font-size: 10px; font-weight: 600; fill: #ef4444; }

.ts-tip, .ts-rank { position: absolute; pointer-events: none; z-index: 30; background: rgba(15,23,42,0.95); color: #f8fafc; padding: 8px 10px; border-radius: 8px; font-size: 12px; line-height: 1.5; box-shadow: 0 6px 20px rgba(0,0,0,0.25); }
.ts-tip { max-width: 280px; }
.ts-tip :deep(.tl) { color: #cbd5e1; font-size: 11.5px; }
.ts-tip :deep(.edit) { color: #fcd34d; }
.ts-rank { width: 210px; }
.rk-head { font-size: 11px; color: #94a3b8; margin-bottom: 4px; }
.rk-row { display: grid; grid-template-columns: 10px 1fr 34px 30px 30px; align-items: center; gap: 5px; padding: 1px 0; font-size: 11.5px; }
.rk-row.me { font-weight: 700; }
.rk-row .sw { width: 9px; height: 9px; border-radius: 50%; }
.rk-row .nm { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.rk-row .vbar { background: rgba(255,255,255,0.12); border-radius: 3px; height: 7px; overflow: hidden; }
.rk-row .vbar i { display: block; height: 100%; }
.rk-row .val { text-align: right; }
.rk-row .dl { text-align: right; color: #86efac; font-size: 10.5px; }
.rk-row .dl.neg { color: #fca5a5; }
.rk-foot { margin-top: 5px; font-size: 10.5px; }
.rk-foot.ok { color: #86efac; } .rk-foot.tie { color: #fcd34d; }
</style>
