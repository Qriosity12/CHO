<template>
  <div class="orbit" ref="wrap">
    <div class="ob-legend" v-if="!compact">
      <span class="lg">X = 终点 Titer · Y = 低补料成本</span>
      <span class="lg"><i class="sw size"></i>点大小 = 扩增倍数</span>
      <span class="lg"><i class="sw ring"></i>环厚 = 置信度</span>
      <span class="lg"><i class="sw pareto"></i>Pareto 前沿</span>
      <span class="lg">悬停/选中 → 放射"月相"轨迹</span>
      <span class="lg">框选一片 → 回溯共同补料配方</span>
    </div>
    <svg ref="svg"></svg>
    <div class="ob-tip" ref="tip" v-show="tip.show" :style="{ left: tip.x + 'px', top: tip.y + 'px' }" v-html="tip.html"></div>
    <div class="ob-lasso" v-if="lassoInfo" :style="{ left: lassoInfo.x + 'px', top: lassoInfo.y + 'px' }">
      <div class="lh">框选 {{ lassoInfo.names.length }} 组</div>
      <div class="lr" v-for="r in lassoInfo.shared" :key="r">{{ r }}</div>
    </div>
  </div>
</template>

<script setup>
import { ref, reactive, onMounted, onBeforeUnmount, watch, nextTick } from 'vue'
import * as d3 from 'd3'
import { stressColor, drawMiniDonut, ensureGlyphStyles } from './glyphs'

const props = defineProps({ data: Object, selectedId: String, compact: Boolean })
const emit = defineEmits(['select'])

const wrap = ref(null)
const svg = ref(null)
const tip = reactive({ show: false, x: 0, y: 0, html: '' })
const lassoInfo = ref(null)
let ro = null

onMounted(() => { ensureGlyphStyles(); ro = new ResizeObserver(() => render()); ro.observe(wrap.value); render() })
onBeforeUnmount(() => ro && ro.disconnect())
watch(() => [props.data, props.selectedId], () => nextTick(render), { deep: true })

function render() {
  if (!svg.value || !wrap.value) return
  const root = d3.select(svg.value); root.selectAll('*').remove()
  lassoInfo.value = null
  if (!props.data || !props.data.strategies?.length) return
  const S = props.data.strategies
  const horizon = props.data.days[props.data.days.length - 1]
  const M = props.compact ? { top: 16, left: 44, right: 16, bottom: 30 } : { top: 36, left: 64, right: 40, bottom: 48 }
  const W = Math.max(props.compact ? 220 : 640, wrap.value.clientWidth)
  const H = props.compact ? Math.max(170, wrap.value.clientHeight || 200) : Math.max(420, wrap.value.clientHeight || 460)
  root.attr('width', W).attr('height', H).attr('viewBox', `0 0 ${W} ${H}`)

  const titer = (s) => s.metrics.final_titer
  const costGood = (s) => 1 - s.metrics.feed_load
  const x = d3.scaleLinear().domain(d3.extent(S, titer)).nice().range([M.left, W - M.right])
  const y = d3.scaleLinear().domain([0, 1]).range([H - M.bottom, M.top])
  const size = d3.scaleSqrt().domain([0, d3.max(S, (s) => s.metrics.expansion_fold) || 1]).range([5, 22])
  const maxTiter = d3.max(S, titer) || 1

  // axes
  root.append('line').attr('x1', M.left).attr('x2', W - M.right).attr('y1', H - M.bottom).attr('y2', H - M.bottom).attr('stroke', '#cbd5e1')
  root.append('line').attr('x1', M.left).attr('x2', M.left).attr('y1', M.top).attr('y2', H - M.bottom).attr('stroke', '#cbd5e1')
  x.ticks(5).forEach((t) => {
    root.append('line').attr('x1', x(t)).attr('x2', x(t)).attr('y1', H - M.bottom).attr('y2', H - M.bottom + 4).attr('stroke', '#cbd5e1')
    root.append('text').attr('x', x(t)).attr('y', H - M.bottom + 16).attr('text-anchor', 'middle').attr('class', 'ob-tick').text(Math.round(t))
  })
  if (!props.compact) root.append('text').attr('x', (M.left + W - M.right) / 2).attr('y', H - 8).attr('text-anchor', 'middle').attr('class', 'ob-axlab').text('终点 Titer (mg/L) →')
  ;[0, 0.5, 1].forEach((t) => {
    root.append('text').attr('x', M.left - 8).attr('y', y(t) + 3).attr('text-anchor', 'end').attr('class', 'ob-tick').text(t.toFixed(1))
  })
  if (!props.compact) root.append('text').attr('transform', `translate(16,${(M.top + H - M.bottom) / 2}) rotate(-90)`).attr('text-anchor', 'middle').attr('class', 'ob-axlab').text('低补料成本 (1−负荷) →')

  // Pareto frontier
  const pareto = S.filter((s) => s.metrics.pareto).sort((a, b) => titer(a) - titer(b))
  if (pareto.length > 1) {
    const lp = d3.line().x((s) => x(titer(s))).y((s) => y(costGood(s))).curve(d3.curveStepAfter)
    root.append('path').datum(pareto).attr('d', lp).attr('fill', 'none').attr('stroke', '#94a3b8').attr('stroke-dasharray', '5 4').attr('opacity', 0.7)
    root.append('text').attr('x', x(titer(pareto[pareto.length - 1]))).attr('y', y(costGood(pareto[pareto.length - 1])) - 14).attr('class', 'ob-tick').attr('fill', '#64748b').text('Pareto 前沿')
  }

  // brush / lasso → back-propagate shared feed recipe.
  // Appended BEFORE the dots so the brush overlay sits underneath and dots stay clickable;
  // brushing starts from empty space, dot clicks/hovers pass through.
  const brush = d3.brush().extent([[M.left, M.top], [W - M.right, H - M.bottom]])
    .on('end', (ev) => {
      if (!ev.selection) { lassoInfo.value = null; return }
      const [[x0, y0], [x1, y1]] = ev.selection
      const picked = S.filter((s) => { const cx = x(titer(s)), cy = y(costGood(s)); return cx >= x0 && cx <= x1 && cy >= y0 && cy <= y1 })
      if (!picked.length) { lassoInfo.value = null; return }
      lassoInfo.value = { x: Math.min(x1 + 8, W - 180), y: y0, names: picked.map((s) => s.name), shared: sharedTraits(picked) }
    })
  root.append('g').attr('class', 'brush').call(brush)

  const moonLayer = root.append('g').attr('class', 'moon-layer')

  // dots
  S.forEach((s) => {
    const cx = x(titer(s)), cy = y(costGood(s))
    const g = root.append('g').attr('transform', `translate(${cx},${cy})`).style('cursor', 'pointer')
    // confidence ring
    g.append('circle').attr('r', size(s.metrics.expansion_fold) + 4).attr('fill', 'none')
      .attr('stroke', s.color).attr('stroke-width', 1 + 4 * s.metrics.confidence).attr('opacity', 0.35)
    g.append('circle').attr('r', size(s.metrics.expansion_fold)).attr('fill', s.color).attr('opacity', s.id === props.selectedId ? 1 : 0.82)
      .attr('stroke', s.id === props.selectedId ? '#0f172a' : '#fff').attr('stroke-width', s.id === props.selectedId ? 2 : 1)
    g.on('click', () => emit('select', s.id))
      .on('mouseenter', (ev) => { showTip(ev, s); if (!props.compact) drawMoon(moonLayer, s, cx, cy, horizon, maxTiter) })
      .on('mouseleave', () => { hideTip(); if (!props.compact) { if (s.id !== props.selectedId) moonLayer.selectAll('*').remove(); if (props.selectedId) repinMoon(moonLayer, S, x, y, titer, costGood, horizon, maxTiter) } })
    if (!props.compact || s.id === props.selectedId) {
      g.append('text').attr('y', -size(s.metrics.expansion_fold) - 6).attr('text-anchor', 'middle').attr('class', 'ob-name').attr('fill', s.color)
        .text(props.compact ? s.name.split(' ')[0] : s.name)
    }
  })

  // pinned moon for the selected strategy (full mode only; compact uses the Focus panel)
  if (!props.compact) repinMoon(moonLayer, S, x, y, titer, costGood, horizon, maxTiter)
}

function repinMoon(layer, S, x, y, titer, costGood, horizon, maxTiter) {
  layer.selectAll('*').remove()
  const s = S.find((d) => d.id === props.selectedId)
  if (s) drawMoon(layer, s, x(titer(s)), y(costGood(s)), horizon, maxTiter)
}

function drawMoon(layer, s, cx, cy, horizon, maxTiter) {
  layer.selectAll('*').remove()
  const R = 40
  const g = layer.append('g').attr('transform', `translate(${cx},${cy})`).style('pointer-events', 'none')
  g.append('circle').attr('r', R + 8).attr('fill', '#fff').attr('opacity', 0.92).attr('stroke', s.color).attr('stroke-width', 1)
  for (let d = 1; d <= horizon; d++) {
    const p = s.trajectory[d]
    const ang = (d / horizon) * 2 * Math.PI - Math.PI / 2
    const len = R * (p.titer / maxTiter)
    const ex = Math.cos(ang) * len, ey = Math.sin(ang) * len
    g.append('line').attr('x1', 0).attr('y1', 0).attr('x2', ex).attr('y2', ey).attr('stroke', stressColor(p.stress)).attr('stroke-width', 2.4).attr('opacity', 0.9)
    // confidence outer tick: bead size ∝ band width
    const bw = (p.titer_hi - p.titer_lo) / Math.max(maxTiter, 1)
    if (p.feed.Feed_Glc > 0 || p.feed.media_exchange_pct > 0) g.append('circle').attr('cx', ex).attr('cy', ey).attr('r', 2.6).attr('fill', p.feed.media_exchange_pct > 0 ? '#7c3aed' : '#0d9488')
    const ox = Math.cos(ang) * (R + 5), oy = Math.sin(ang) * (R + 5)
    g.append('circle').attr('cx', ox).attr('cy', oy).attr('r', 1 + 6 * bw).attr('fill', s.color).attr('opacity', 0.25)
  }
  drawMiniDonut(g, 0, 0, s.metrics.verdict, 5)
  g.append('text').attr('y', R + 20).attr('text-anchor', 'middle').attr('class', 'ob-name').attr('fill', s.color).text(`${s.name} · ${Math.round(s.metrics.final_titer)}mg/L`)
}

function sharedTraits(picked) {
  const out = []
  const cells = [...new Set(picked.map((s) => s.cell_type))]
  const media = [...new Set(picked.map((s) => s.medium_type))]
  if (cells.length === 1) out.push(`共同细胞: ${cells[0]}`)
  if (media.length === 1) out.push(`共同培养基: ${media[0]}`)
  const avgFeed = d3.mean(picked, (s) => s.metrics.feed_load)
  const avgTiter = d3.mean(picked, (s) => s.metrics.final_titer)
  out.push(`平均补料负荷 ${(avgFeed * 100).toFixed(0)}% · 平均Titer ${Math.round(avgTiter)}`)
  if (!out.length) out.push('无显著共性')
  return out
}

function showTip(ev, s) {
  const r = wrap.value.getBoundingClientRect()
  tip.x = ev.clientX - r.left + 12; tip.y = ev.clientY - r.top + 10; tip.show = true
  tip.html = `<b style="color:${s.color}">${s.name}</b>`
    + `<div class="tl">Titer ${Math.round(s.metrics.final_titer)} · 扩增 ${s.metrics.expansion_fold}× · 置信 ${(s.metrics.confidence*100).toFixed(0)}%</div>`
    + `<div class="tl">补料负荷 ${(s.metrics.feed_load*100).toFixed(0)}% · 风险 ${(s.metrics.risk_score*100).toFixed(0)}%${s.metrics.pareto ? ' · ★Pareto' : ''}</div>`
}
function hideTip() { tip.show = false }
</script>

<style scoped>
.orbit { position: relative; width: 100%; height: 100%; }
svg { display: block; width: 100%; }
.ob-legend { display: flex; flex-wrap: wrap; gap: 14px; padding: 6px 10px 8px; font-size: 12px; color: #475569; }
.ob-legend .sw { width: 14px; height: 14px; border-radius: 50%; display: inline-block; vertical-align: middle; }
.ob-legend .sw.size { background: #94a3b8; }
.ob-legend .sw.ring { background: #fff; border: 3px solid #2563eb; }
.ob-legend .sw.pareto { width: 16px; height: 4px; border-radius: 2px; background: repeating-linear-gradient(90deg,#94a3b8,#94a3b8 4px,transparent 4px,transparent 7px); }
:deep(.ob-tick) { font-size: 11px; fill: #64748b; }
:deep(.ob-axlab) { font-size: 12px; fill: #475569; font-weight: 600; }
:deep(.ob-name) { font-size: 11px; font-weight: 700; }
.ob-tip, .ob-lasso { position: absolute; pointer-events: none; z-index: 30; background: rgba(15,23,42,0.94); color: #f8fafc; padding: 7px 10px; border-radius: 8px; font-size: 12px; line-height: 1.5; max-width: 240px; }
.ob-tip :deep(.tl) { color: #cbd5e1; font-size: 11.5px; }
.ob-lasso { background: #fff; color: #0f172a; border: 1px solid #cbd5e1; box-shadow: 0 6px 18px rgba(0,0,0,0.12); }
.ob-lasso .lh { font-weight: 700; margin-bottom: 4px; }
.ob-lasso .lr { font-size: 11.5px; color: #475569; }
</style>
