<template>
  <div class="titerstrip" ref="wrap">
    <!-- compact legend -->
    <div class="ts-legend">
      <span class="lg"><i class="sw spine"></i>预测Titer曲线</span>
      <span class="lg"><i class="sw band"></i>置信区间(随时间发散)</span>
      <span class="lg"><i class="sw gain"></i>当日产量增量</span>
      <span class="lg"><i class="mk glc"></i>葡萄糖补料</span>
      <span class="lg"><i class="mk gln"></i>谷氨酰胺补料</span>
      <span class="lg"><i class="mk exch"></i>换液</span>
      <span class="lg"><i class="sw heat"></i>代谢压力(Lac+Amm)</span>
      <span class="lg"><i class="mk star">★</i>Pareto最优</span>
      <span class="lg curtain-lg"><i class="sw curtain"></i>可区分起始日</span>
    </div>
    <svg ref="svg"></svg>
    <div class="ts-tip" ref="tip" v-show="tip.show" :style="{ left: tip.x + 'px', top: tip.y + 'px' }" v-html="tip.html"></div>
  </div>
</template>

<script setup>
import { ref, reactive, onMounted, onBeforeUnmount, watch, nextTick } from 'vue'
import * as d3 from 'd3'
import { stressColor, drawVerdictCap, ensureGlyphStyles } from './glyphs'

const props = defineProps({
  data: { type: Object, default: null },       // compare response
  selectedId: { type: String, default: '' },    // pinned strategy
  editId: { type: String, default: '' },         // strategy currently in what-if edit mode
})
const emit = defineEmits(['select', 'enter-edit', 'feed-edit'])

const wrap = ref(null)
const svg = ref(null)
const tip = reactive({ show: false, x: 0, y: 0, html: '' })

// layout constants
const M = { top: 42, left: 200, right: 148, bottom: 18 }
const ROW_H = 98
const SPINE_PAD = 9
const SPINE_H = 64
const HEAT_H = 9

let ro = null
onMounted(() => {
  ensureGlyphStyles()
  ro = new ResizeObserver(() => render())
  ro.observe(wrap.value)
  render()
})
onBeforeUnmount(() => { if (ro) ro.disconnect() })
watch(() => [props.data, props.selectedId, props.editId], () => nextTick(render), { deep: true })

function orderedStrategies() {
  if (!props.data) return []
  const rank = props.data.ranking || []
  const byId = new Map(props.data.strategies.map((s) => [s.id, s]))
  const ordered = rank.map((id) => byId.get(id)).filter(Boolean)
  // append any not in ranking (defensive)
  props.data.strategies.forEach((s) => { if (!rank.includes(s.id)) ordered.push(s) })
  return ordered
}

function feedMarks(s) {
  return s.trajectory
    .filter((p) => p.feed.Feed_Glc > 0 || p.feed.Feed_Gln > 0 || p.feed.media_exchange_pct > 0 || p.feed.sampling)
    .map((p) => ({ day: p.day, ...p.feed, titer: p.titer }))
}

function eventsFromStrategy(s) {
  return feedMarks(s).map((m) => ({
    day: m.day, Feed_Glc: m.Feed_Glc, Feed_Gln: m.Feed_Gln,
    Feed_BRvol: 0, media_exchange_pct: m.media_exchange_pct, sampling: m.sampling,
  }))
}

function render() {
  if (!svg.value || !wrap.value) return
  const root = d3.select(svg.value)
  root.selectAll('*').remove()
  if (!props.data || !props.data.strategies?.length) return

  const strategies = orderedStrategies()
  const days = props.data.days
  const horizon = days[days.length - 1]
  const W = Math.max(720, wrap.value.clientWidth)
  const H = M.top + strategies.length * ROW_H + M.bottom
  root.attr('width', W).attr('height', H).attr('viewBox', `0 0 ${W} ${H}`)

  const plotL = M.left
  const plotR = W - M.right
  const x = d3.scaleLinear().domain([0, horizon]).range([plotL, plotR])

  // shared titer domain across all rows for comparability
  const yMax = d3.max(strategies, (s) => d3.max(s.trajectory, (p) => p.titer_hi)) * 1.08 || 1
  const maxTiter = d3.max(strategies, (s) => s.metrics.final_titer) || 1

  // ---- top day axis ----
  const axis = root.append('g').attr('class', 'ts-axis')
  axis.append('line').attr('x1', plotL).attr('x2', plotR).attr('y1', M.top - 10).attr('y2', M.top - 10).attr('stroke', '#e2e8f0')
  days.forEach((d) => {
    const show = d % 2 === 0 || d === horizon
    axis.append('line').attr('x1', x(d)).attr('x2', x(d)).attr('y1', M.top - 13).attr('y2', M.top - 7).attr('stroke', show ? '#94a3b8' : '#e2e8f0')
    if (show) axis.append('text').attr('x', x(d)).attr('y', M.top - 18).attr('text-anchor', 'middle').attr('class', 'ts-daylab').text('D' + d)
  })
  // faint vertical day gridlines down the whole chart
  days.forEach((d) => {
    if (d % 2 !== 0 && d !== horizon) return
    root.append('line').attr('x1', x(d)).attr('x2', x(d)).attr('y1', M.top - 6).attr('y2', H - M.bottom)
      .attr('stroke', '#f1f5f9').attr('stroke-width', 1)
  })

  // ---- divergence curtain (drawn across all rows) ----
  const dd = props.data.divergence_day
  if (dd != null && dd >= 1 && dd <= horizon) {
    const cg = root.append('g').attr('class', 'ts-curtain')
    cg.append('rect').attr('x', x(dd)).attr('y', M.top - 6).attr('width', plotR - x(dd)).attr('height', H - M.bottom - (M.top - 6))
      .attr('fill', '#0ea5e9').attr('opacity', 0.05)
    cg.append('line').attr('x1', x(dd)).attr('x2', x(dd)).attr('y1', M.top - 6).attr('y2', H - M.bottom)
      .attr('stroke', '#0ea5e9').attr('stroke-width', 1.5).attr('stroke-dasharray', '4 3').attr('opacity', 0.7)
    cg.append('text').attr('x', x(dd) + 4).attr('y', M.top - 24).attr('class', 'ts-curtain-lab')
      .text(`可区分 · D${dd}`)
  }

  // ---- harvest marker at the last day ----
  root.append('line').attr('x1', x(horizon)).attr('x2', x(horizon)).attr('y1', M.top - 6).attr('y2', H - M.bottom)
    .attr('stroke', '#cbd5e1').attr('stroke-width', 1.2).attr('stroke-dasharray', '2 2')
  root.append('text').attr('x', x(horizon)).attr('y', H - M.bottom + 12).attr('text-anchor', 'end').attr('class', 'ts-daylab').text('收获')

  // ---- rows ----
  strategies.forEach((s, i) => drawRow(root, s, i, { x, yMax, plotL, plotR, horizon, maxTiter, W }))
}

function drawRow(root, s, i, ctx) {
  const { x, yMax, plotL, plotR, horizon, maxTiter, W } = ctx
  const rowTop = M.top + i * ROW_H
  const spineTop = rowTop + SPINE_PAD
  const base = spineTop + SPINE_H            // y for titer = 0
  const y = d3.scaleLinear().domain([0, yMax]).range([base, spineTop])
  const color = s.color || '#2563eb'
  const isSel = s.id === props.selectedId
  const isEdit = s.id === props.editId
  const m = s.metrics
  const traj = s.trajectory

  const g = root.append('g').attr('class', 'ts-row').attr('data-id', s.id)

  // selection / row background
  g.append('rect').attr('x', 4).attr('y', rowTop).attr('width', W - 8).attr('height', ROW_H - 6).attr('rx', 8)
    .attr('fill', isSel ? color : '#ffffff').attr('fill-opacity', isSel ? 0.05 : 0)
    .attr('stroke', isEdit ? '#f59e0b' : (isSel ? color : '#eef2f7')).attr('stroke-width', isEdit ? 2 : 1)
    .attr('stroke-dasharray', isEdit ? '5 3' : null)

  // clickable hit area -> select
  g.append('rect').attr('x', plotL).attr('y', rowTop).attr('width', plotR - plotL).attr('height', ROW_H - 6)
    .attr('fill', 'transparent').style('cursor', 'pointer')
    .on('click', () => emit('select', s.id))

  // ===== confidence band (front-and-center): corridor lo..hi =====
  const bandArea = d3.area().x((p) => x(p.day)).y0((p) => y(p.titer_lo)).y1((p) => y(p.titer_hi)).curve(d3.curveMonotoneX)
  g.append('path').datum(traj).attr('d', bandArea).attr('fill', color).attr('opacity', 0.18)
  // crisp lo/hi boundaries make the fanning legible
  const lineLo = d3.line().x((p) => x(p.day)).y((p) => y(p.titer_lo)).curve(d3.curveMonotoneX)
  const lineHi = d3.line().x((p) => x(p.day)).y((p) => y(p.titer_hi)).curve(d3.curveMonotoneX)
  g.append('path').datum(traj).attr('d', lineLo).attr('fill', 'none').attr('stroke', color).attr('stroke-width', 0.8).attr('opacity', 0.4).attr('stroke-dasharray', '3 2')
  g.append('path').datum(traj).attr('d', lineHi).attr('fill', 'none').attr('stroke', color).attr('stroke-width', 0.8).attr('opacity', 0.4).attr('stroke-dasharray', '3 2')

  // ===== dual-tone cumulative fill (dark) + daily-gain skin (light) =====
  // prevTiter(d) = yesterday's titer (0 at D0): dark fill goes baseline -> prevTiter, light fill prevTiter -> titer
  const withPrev = traj.map((p, k) => ({ ...p, prev: k === 0 ? 0 : traj[k - 1].titer }))
  const darkArea = d3.area().x((p) => x(p.day)).y0(base).y1((p) => y(p.prev)).curve(d3.curveMonotoneX)
  const lightArea = d3.area().x((p) => x(p.day)).y0((p) => y(p.prev)).y1((p) => y(p.titer)).curve(d3.curveMonotoneX)
  g.append('path').datum(withPrev).attr('d', darkArea).attr('fill', color).attr('opacity', 0.34)
  g.append('path').datum(withPrev).attr('d', lightArea).attr('fill', color).attr('opacity', 0.72)
  // thin boundary between cumulative (dark) and daily-gain (light) clarifies the dual-tone
  const prevLine = d3.line().x((p) => x(p.day)).y((p) => y(p.prev)).curve(d3.curveMonotoneX)
  g.append('path').datum(withPrev).attr('d', prevLine).attr('fill', 'none').attr('stroke', '#ffffff').attr('stroke-width', 0.7).attr('opacity', 0.5)

  // ===== "before" overlay (what-if): faint dashed parent spine =====
  if (s.before && s.before.length) {
    const beforeLine = d3.line().x((p) => x(p.day)).y((p) => y(p.titer)).curve(d3.curveMonotoneX)
    g.append('path').datum(s.before).attr('d', beforeLine).attr('fill', 'none')
      .attr('stroke', '#64748b').attr('stroke-width', 1.4).attr('stroke-dasharray', '5 4').attr('opacity', 0.7)
  }

  // ===== spine (titer curve), opacity fades where confidence low =====
  const spine = d3.line().x((p) => x(p.day)).y((p) => y(p.titer)).curve(d3.curveMonotoneX)
  g.append('path').datum(traj).attr('d', spine).attr('fill', 'none').attr('stroke', color)
    .attr('stroke-width', 2.4).attr('opacity', 0.5 + 0.5 * (m.confidence || 0.7)).attr('stroke-linecap', 'round')

  // ===== metabolic-stress heat-lane (under the ribbon) =====
  const laneY = base + 6
  const cellW = (x(1) - x(0))
  g.append('g').selectAll('rect.heat').data(traj.slice(1)).enter().append('rect')
    .attr('x', (p) => x(p.day) - cellW).attr('y', laneY).attr('width', cellW + 0.6).attr('height', HEAT_H)
    .attr('fill', (p) => stressColor(p.stress)).attr('opacity', 0.85)
  g.append('text').attr('x', plotL - 4).attr('y', laneY + HEAT_H - 1).attr('text-anchor', 'end').attr('class', 'ts-lane-lab').text('压力')

  // ===== feed-event marks on the spine (draggable in edit mode) =====
  const marks = feedMarks(s)
  const feedScale = d3.scaleLinear().domain([0, 0.7]).range([0, 26]).clamp(true)
  const markG = g.append('g').attr('class', 'ts-marks')
  marks.forEach((mk) => {
    const cx = x(mk.day)
    const cy = y(mk.titer)
    const mg = markG.append('g').attr('transform', `translate(${cx},${cy})`).attr('class', 'ts-mark')
      .style('cursor', isEdit ? 'grab' : 'pointer')
    if (mk.media_exchange_pct > 0) {
      mg.append('path').attr('d', 'M0,-6 L6,0 L0,6 L-6,0 Z').attr('fill', '#7c3aed').attr('stroke', '#fff').attr('stroke-width', 1)
    }
    if (mk.Feed_Glc > 0) {
      const h = feedScale(mk.Feed_Glc)
      mg.append('line').attr('y1', 0).attr('y2', -h).attr('stroke', '#0d9488').attr('stroke-width', 2.4)
      mg.append('path').attr('transform', `translate(0,${-h})`).attr('d', 'M0,-5 L4,1 L-4,1 Z').attr('fill', '#0d9488')
    }
    if (mk.Feed_Gln > 0) {
      const h = feedScale(mk.Feed_Gln * 2.2)
      mg.append('line').attr('y1', 0).attr('y2', h).attr('stroke', '#db2777').attr('stroke-width', 2.4)
      mg.append('path').attr('transform', `translate(0,${h})`).attr('d', 'M0,5 L4,-1 L-4,-1 Z').attr('fill', '#db2777')
    }
    if (mk.sampling) {
      mg.append('circle').attr('r', 3.2).attr('fill', 'none').attr('stroke', '#475569').attr('stroke-width', 1.4)
    }
    // hover tooltip on the mark
    mg.on('mouseenter', (ev) => showFeedTip(ev, s, mk))
      .on('mouseleave', hideTip)

    if (isEdit) attachDrag(mg, s, mk, ctx, y, rowTop)
  })

  // ===== hover capture for per-day crosshair tooltip =====
  g.append('rect').attr('x', plotL).attr('y', spineTop - 4).attr('width', plotR - plotL).attr('height', SPINE_H + 8)
    .attr('fill', 'transparent').style('pointer-events', isEdit ? 'none' : 'all')
    .on('mousemove', (ev) => showDayTip(ev, s, ctx))
    .on('mouseleave', hideTip)

  // ===== left gutter: identity + medium chip + edit affordance =====
  drawGutter(g, s, rowTop, color, isEdit)

  // ===== right gutter: verdict cap (shared glyph) =====
  drawVerdictCap(g, { x: W - M.right + 10, y: rowTop + 12, w: M.right - 22, h: ROW_H - 30, m, color, maxTiter, before: s.before })
}

function drawGutter(g, s, rowTop, color, isEdit) {
  const m = s.metrics
  const gx = 12
  const cy = rowTop + 6
  const gg = g.append('g')
  gg.append('rect').attr('x', gx).attr('y', cy + 4).attr('width', 8).attr('height', ROW_H - 24).attr('rx', 3).attr('fill', color)
  gg.append('text').attr('x', gx + 16).attr('y', cy + 18).attr('class', 'ts-name').text(s.name)
  gg.append('text').attr('x', gx + 16).attr('y', cy + 36).attr('class', 'ts-sub')
    .text(`${cellLabel(s.cell_type)} · ${s.medium_type}`)
  // factor chip
  gg.append('text').attr('x', gx + 16).attr('y', cy + 52).attr('class', 'ts-sub2')
    .text((s.factors && s.factors.length) ? s.factors.join(' + ') : '无外加因子')
  // confidence pill
  const conf = m.confidence
  const cgrade = m.confidence_grade
  const pill = gg.append('g').attr('transform', `translate(${gx + 16},${cy + 60})`)
  pill.append('rect').attr('width', 96).attr('height', 16).attr('rx', 8)
    .attr('fill', conf >= 0.78 ? '#dcfce7' : (conf >= 0.6 ? '#fef9c3' : '#fee2e2'))
  pill.append('text').attr('x', 6).attr('y', 12).attr('class', 'ts-pill')
    .attr('fill', conf >= 0.78 ? '#166534' : (conf >= 0.6 ? '#854d0e' : '#991b1b'))
    .text(`置信 ${(conf * 100).toFixed(0)}% · ${cgrade}`)
  // edit button
  const eb = gg.append('g').attr('transform', `translate(${gx + 120},${cy + 60})`).style('cursor', 'pointer')
    .on('click', (ev) => { ev.stopPropagation(); emit('enter-edit', s.id) })
  eb.append('rect').attr('width', 52).attr('height', 16).attr('rx', 8)
    .attr('fill', isEdit ? '#f59e0b' : '#f1f5f9').attr('stroke', isEdit ? '#d97706' : '#cbd5e1')
  eb.append('text').attr('x', 26).attr('y', 12).attr('text-anchor', 'middle').attr('class', 'ts-editbtn')
    .attr('fill', isEdit ? '#fff' : '#475569').text(isEdit ? '调试中' : '✎ 微调')
}

// ---------- interaction: drag a feed mark (what-if) ----------
function attachDrag(mg, s, mk, ctx, y, rowTop) {
  const { x, horizon } = ctx
  const drag = d3.drag()
    .on('start', function () { d3.select(this).style('cursor', 'grabbing'); hideTip() })
    .on('drag', function (ev) {
      // horizontal -> day (snap), vertical -> dose (Glc primary)
      const day = Math.max(1, Math.min(horizon, Math.round(x.invert(ev.x))))
      mk._day = day
      const dy = ev.y - y(mk.titer)
      mk._glcDelta = -dy * 0.006
      d3.select(this).attr('transform', `translate(${x(day)},${ev.y})`)
    })
    .on('end', function () {
      d3.select(this).style('cursor', 'grab')
      const events = eventsFromStrategy(s)
      // apply the edit to the matching event (by original day)
      const target = events.find((e) => e.day === mk.day) || { day: mk.day, Feed_Glc: 0, Feed_Gln: 0, media_exchange_pct: 0, sampling: false }
      if (!events.includes(target)) events.push(target)
      if (mk._day != null) target.day = mk._day
      if (mk._glcDelta != null) target.Feed_Glc = Math.max(0, +(target.Feed_Glc + mk._glcDelta).toFixed(3))
      emit('feed-edit', { id: s.id, events })
    })
  mg.call(drag)
}

// ---------- tooltips ----------
function tipPos(ev) {
  const r = wrap.value.getBoundingClientRect()
  return { x: ev.clientX - r.left + 14, y: ev.clientY - r.top + 12 }
}
function showDayTip(ev, s, ctx) {
  const { x, horizon } = ctx
  const day = Math.max(0, Math.min(horizon, Math.round(x.invert(ev.offsetX))))
  const p = s.trajectory[day]
  if (!p) return
  const pos = tipPos(ev)
  tip.x = pos.x; tip.y = pos.y; tip.show = true
  tip.html = `<b style="color:${s.color}">${s.name}</b> · <b>D${day}</b>`
    + `<div class="tl">Titer <b>${p.titer}</b> mg/L <span class="ci">[${p.titer_lo}–${p.titer_hi}]</span></div>`
    + `<div class="tl">VCD ${p.VCD} · Glc ${p.Glc} · Gln ${p.Gln}</div>`
    + `<div class="tl">Lac ${p.Lac} · Amm ${p.Amm} · 压力 ${(p.stress * 100).toFixed(0)}%</div>`
    + ((p.feed.Feed_Glc || p.feed.Feed_Gln || p.feed.media_exchange_pct) ? `<div class="tl feed">补料 Glc ${p.feed.Feed_Glc} / Gln ${p.feed.Feed_Gln}${p.feed.media_exchange_pct ? ' · 换液 ' + p.feed.media_exchange_pct + '%' : ''}</div>` : '')
}
function showFeedTip(ev, s, mk) {
  const pos = tipPos(ev)
  tip.x = pos.x; tip.y = pos.y; tip.show = true
  tip.html = `<b style="color:${s.color}">${s.name}</b> · 补料事件 <b>D${mk.day}</b>`
    + `<div class="tl">Glc ${mk.Feed_Glc} · Gln ${mk.Feed_Gln}${mk.media_exchange_pct ? ' · 换液 ' + mk.media_exchange_pct + '%' : ''}</div>`
    + (props.editId === s.id ? `<div class="tl edit">可拖动：横向改天 · 纵向改剂量</div>` : '')
}
function hideTip() { tip.show = false }

function cellLabel(ct) {
  const map = { NK: 'NK', CIK: 'CIK', Nkt: 'NKT', DC: 'DC', 'DC-CIK': 'DC-CIK' }
  return map[ct] || ct
}
</script>

<style scoped>
.titerstrip { position: relative; width: 100%; }
svg { display: block; width: 100%; font-family: inherit; }
.ts-legend { display: flex; flex-wrap: wrap; gap: 14px; padding: 6px 10px 10px; font-size: 12px; color: #475569; }
.ts-legend .lg { display: inline-flex; align-items: center; gap: 5px; }
.ts-legend .sw { width: 16px; height: 10px; border-radius: 2px; display: inline-block; }
.ts-legend .sw.spine { background: #2563eb; height: 3px; }
.ts-legend .sw.band { background: rgba(37,99,235,0.22); }
.ts-legend .sw.gain { background: rgba(37,99,235,0.62); }
.ts-legend .sw.heat { background: linear-gradient(90deg,#16a34a,#f59e0b,#dc2626); }
.ts-legend .sw.curtain { background: rgba(14,165,233,0.25); border-left: 2px dashed #0ea5e9; }
.ts-legend .mk { font-size: 12px; color: #0d9488; }
.ts-legend .mk.gln { color: #db2777; }
.ts-legend .mk.exch { color: #7c3aed; }
.ts-legend .mk.star { color: #d97706; }
.ts-legend .mk.glc::before { content: '▲'; }
.ts-legend .mk.gln::before { content: '▼'; }
.ts-legend .mk.exch::before { content: '◆'; }

:deep(.ts-daylab) { font-size: 11px; fill: #64748b; }
:deep(.ts-name) { font-size: 13px; font-weight: 700; fill: #0f172a; }
:deep(.ts-sub) { font-size: 11px; fill: #475569; }
:deep(.ts-sub2) { font-size: 10.5px; fill: #94a3b8; }
:deep(.ts-pill) { font-size: 10px; font-weight: 600; }
:deep(.ts-editbtn) { font-size: 10px; font-weight: 600; }
:deep(.ts-lane-lab) { font-size: 9px; fill: #94a3b8; }
:deep(.ts-titer) { font-size: 22px; font-weight: 800; }
:deep(.ts-unit) { font-size: 9px; fill: #94a3b8; }
:deep(.ts-fold) { font-size: 10px; fill: #475569; }
:deep(.ts-delta) { font-size: 13px; font-weight: 700; }
:deep(.ts-star) { font-size: 10px; font-weight: 700; fill: #d97706; }
:deep(.ts-curtain-lab) { font-size: 11px; font-weight: 700; fill: #0284c7; }

.ts-tip {
  position: absolute; pointer-events: none; z-index: 30;
  background: rgba(15,23,42,0.94); color: #f8fafc; padding: 8px 10px; border-radius: 8px;
  font-size: 12px; line-height: 1.5; max-width: 280px; box-shadow: 0 6px 20px rgba(0,0,0,0.25);
}
.ts-tip :deep(.tl) { color: #cbd5e1; font-size: 11.5px; }
.ts-tip :deep(.ci) { color: #7dd3fc; }
.ts-tip :deep(.feed) { color: #5eead4; }
.ts-tip :deep(.edit) { color: #fcd34d; }
</style>
