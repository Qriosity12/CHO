<template>
  <div class="feedtree" ref="wrap">
    <div class="ft-legend">
      <span class="lg"><i class="sw trunk"></i>共享主干(同配方/同补料)</span>
      <span class="lg"><i class="sw branch"></i>分叉(各策略颜色)</span>
      <span class="lg">边粗细 = 区段产量增益</span>
      <span class="lg">边透明 = 置信度低</span>
      <span class="lg"><i class="mk">◆</i>补料/换液事件</span>
      <span class="lg">叶=终点判决卡</span>
    </div>
    <svg ref="svg"></svg>
    <div class="ft-tip" ref="tip" v-show="tip.show" :style="{ left: tip.x + 'px', top: tip.y + 'px' }" v-html="tip.html"></div>
  </div>
</template>

<script setup>
import { ref, reactive, onMounted, onBeforeUnmount, watch, nextTick } from 'vue'
import * as d3 from 'd3'
import { stressColor, drawVerdictCap, ensureGlyphStyles } from './glyphs'

const props = defineProps({ data: Object, selectedId: String })
const emit = defineEmits(['select'])

const wrap = ref(null)
const svg = ref(null)
const tip = reactive({ show: false, x: 0, y: 0, html: '' })
const M = { top: 40, left: 70, right: 150, bottom: 28 }
const ROW_GAP = 96

let ro = null
onMounted(() => { ensureGlyphStyles(); ro = new ResizeObserver(() => render()); ro.observe(wrap.value); render() })
onBeforeUnmount(() => ro && ro.disconnect())
watch(() => [props.data, props.selectedId], () => nextTick(render), { deep: true })

function ordered() {
  if (!props.data) return []
  const byId = new Map(props.data.strategies.map((s) => [s.id, s]))
  return (props.data.ranking || []).map((id) => byId.get(id)).filter(Boolean)
}
function feedAt(s, day) {
  const p = s.trajectory[day]
  if (!p) return null
  const f = p.feed
  if (f.Feed_Glc > 0 || f.Feed_Gln > 0 || f.media_exchange_pct > 0) return f
  return null
}
function recipeKey(s) { return `${s.cell_type}|${s.medium_type}|${[...(s.factors || [])].sort().join(',')}` }
function feedSig(s, day) { const f = feedAt(s, day); return f ? `${f.Feed_Glc.toFixed(2)}/${f.Feed_Gln.toFixed(2)}/${Math.round(f.media_exchange_pct)}` : '·' }

function buildTree(strategies, horizon) {
  const feedDays = [...new Set(strategies.flatMap((s) => s.trajectory.filter((p) => feedAt(s, p.day)).map((p) => p.day)))].sort((a, b) => a - b)
  const stages = [{ day: 0, kind: 'recipe' }, ...feedDays.map((d) => ({ day: d, kind: 'feed' }))]
  let nid = 0
  const root = { id: nid++, day: 0, depth: 0, strategies: [...strategies], children: new Map(), parent: null, kind: 'root' }
  strategies.forEach((s) => {
    let cur = root
    stages.forEach((st, k) => {
      const disc = st.kind === 'recipe' ? recipeKey(s) : feedSig(s, st.day)
      let child = cur.children.get(disc)
      if (!child) { child = { id: nid++, day: st.day, depth: k + 1, strategies: [], children: new Map(), parent: cur, kind: st.kind, disc }; cur.children.set(disc, child) }
      child.strategies.push(s)
      cur = child
    })
    // leaf
    const leaf = { id: nid++, day: horizon, depth: stages.length + 1, strategies: [s], children: new Map(), parent: cur, kind: 'leaf', strategy: s }
    cur.children.set('leaf:' + s.id, leaf)
    cur = leaf
  })
  return { root, horizon }
}

function render() {
  if (!svg.value || !wrap.value) return
  const root = d3.select(svg.value); root.selectAll('*').remove()
  if (!props.data || !props.data.strategies?.length) return
  const strategies = ordered()
  const horizon = props.data.days[props.data.days.length - 1]
  const W = Math.max(720, wrap.value.clientWidth)
  const H = M.top + strategies.length * ROW_GAP + M.bottom
  root.attr('width', W).attr('height', H).attr('viewBox', `0 0 ${W} ${H}`)

  const plotL = M.left, plotR = W - M.right
  const x = d3.scaleLinear().domain([0, horizon]).range([plotL + 30, plotR])
  const maxTiter = d3.max(strategies, (s) => s.metrics.final_titer) || 1
  const rowY = new Map(strategies.map((s, i) => [s.id, M.top + i * ROW_GAP + ROW_GAP / 2 - 14]))

  // day axis
  props.data.days.forEach((d) => {
    if (d % 2 !== 0 && d !== horizon) return
    root.append('line').attr('x1', x(d)).attr('x2', x(d)).attr('y1', M.top - 8).attr('y2', H - M.bottom).attr('stroke', '#f1f5f9')
    root.append('text').attr('x', x(d)).attr('y', M.top - 14).attr('text-anchor', 'middle').attr('class', 'ft-day').text('D' + d)
  })

  const { root: troot } = buildTree(strategies, horizon)
  // assign y by post-order (mean of descendant leaf rows)
  const assignY = (n) => {
    if (n.kind === 'leaf') { n.y = rowY.get(n.strategy.id); return n.y }
    const ys = [...n.children.values()].map(assignY)
    n.y = d3.mean(ys); return n.y
  }
  assignY(troot)
  troot.x = plotL

  const edgeW = d3.scaleLinear().domain([0, maxTiter]).range([2, 13]).clamp(true)
  const widthSpan = (rep, fromDay, toDay) => Math.max(0, rep.trajectory[toDay].titer - rep.trajectory[fromDay].titer)

  // recurse: position children + draw edges/nodes
  const walk = (n) => {
    n.children.forEach((c) => {
      c.x = c.kind === 'leaf' ? x(c.day) : x(c.day)
      const rep = c.strategies[0]
      const single = c.strategies.length === 1
      const col = single ? rep.color : '#cbd5e1'
      const gain = widthSpan(rep, n.day, c.day)
      // edge
      const path = `M${n.x},${n.y} C${(n.x + c.x) / 2},${n.y} ${(n.x + c.x) / 2},${c.y} ${c.x},${c.y}`
      root.append('path').attr('d', path).attr('fill', 'none').attr('stroke', col)
        .attr('stroke-width', edgeW(gain)).attr('opacity', single ? (0.45 + 0.55 * rep.metrics.confidence) : 0.9)
        .attr('stroke-linecap', 'round')
        .on('mouseenter', (ev) => showTip(ev, `${single ? rep.name : c.strategies.length + ' 策略共享'}<div class="tl">区段 D${n.day}→D${c.day} · 产量增益 +${Math.round(gain)} mg/L</div>`))
        .on('mouseleave', hideTip)
      // node glyph (skip root)
      if (c.kind !== 'leaf') drawNode(root, c, rep, maxTiter)
      else drawLeaf(root, c, maxTiter)
      walk(c)
    })
  }
  // root marker
  root.append('circle').attr('cx', troot.x).attr('cy', troot.y).attr('r', 5).attr('fill', '#334155')
  root.append('text').attr('x', troot.x).attr('y', troot.y - 12).attr('text-anchor', 'middle').attr('class', 'ft-day').text('起始 D0')
  walk(troot)
}

function drawNode(root, n, rep, maxTiter) {
  const cum = rep.trajectory[n.day].titer
  const prev = n.day > 0 ? rep.trajectory[n.day - 1].titer : 0
  const barH = 4 + 22 * (cum / maxTiter)
  const darkH = barH * (prev / Math.max(cum, 1e-6))
  const g = root.append('g').attr('transform', `translate(${n.x},${n.y})`)
  const col = n.strategies.length === 1 ? rep.color : '#94a3b8'
  // dual-tone mini bar
  g.append('rect').attr('x', -3).attr('y', -barH).attr('width', 6).attr('height', barH).attr('fill', col).attr('opacity', 0.35)
  g.append('rect').attr('x', -3).attr('y', -darkH).attr('width', 6).attr('height', darkH).attr('fill', col).attr('opacity', 0.8)
  // feed icon
  const f = rep.trajectory[n.day].feed
  if (f.media_exchange_pct > 0) g.append('path').attr('transform', `translate(0,${-barH - 7})`).attr('d', 'M0,-5 L5,0 L0,5 L-5,0 Z').attr('fill', '#7c3aed')
  else if (f.Feed_Glc > 0 || f.Feed_Gln > 0) g.append('circle').attr('cy', -barH - 6).attr('r', 3).attr('fill', '#0d9488')
  // stress underline
  g.append('rect').attr('x', -5).attr('y', 3).attr('width', 10).attr('height', 3).attr('fill', stressColor(rep.trajectory[n.day].stress))
}

function drawLeaf(root, n, maxTiter) {
  const s = n.strategy
  drawVerdictCap(root, { x: n.x + 8, y: n.y - 28, w: M.right - 20, h: 64, m: s.metrics, color: s.color, maxTiter, before: s.before })
  root.append('rect').attr('x', n.x + 6).attr('y', n.y - 30).attr('width', M.right - 16).attr('height', 68).attr('rx', 12)
    .attr('fill', 'transparent').style('cursor', 'pointer').on('click', () => emit('select', s.id))
  root.append('text').attr('x', n.x + 14).attr('y', n.y - 34).attr('class', 'ft-leafname').attr('fill', s.color).text(s.name)
}

function showTip(ev, html) { const r = wrap.value.getBoundingClientRect(); tip.x = ev.clientX - r.left + 12; tip.y = ev.clientY - r.top + 10; tip.html = html; tip.show = true }
function hideTip() { tip.show = false }
</script>

<style scoped>
.feedtree { position: relative; width: 100%; }
svg { display: block; width: 100%; }
.ft-legend { display: flex; flex-wrap: wrap; gap: 14px; padding: 6px 10px 10px; font-size: 12px; color: #475569; }
.ft-legend .lg { display: inline-flex; align-items: center; gap: 5px; }
.ft-legend .sw { width: 18px; height: 4px; border-radius: 2px; display: inline-block; }
.ft-legend .sw.trunk { background: #cbd5e1; height: 6px; }
.ft-legend .sw.branch { background: linear-gradient(90deg,#2563eb,#db2777,#059669); height: 6px; }
.ft-legend .mk { color: #7c3aed; }
:deep(.ft-day) { font-size: 11px; fill: #64748b; }
:deep(.ft-leafname) { font-size: 11px; font-weight: 700; }
.ft-tip { position: absolute; pointer-events: none; z-index: 30; background: rgba(15,23,42,0.94); color: #f8fafc; padding: 7px 10px; border-radius: 8px; font-size: 12px; line-height: 1.5; max-width: 260px; }
.ft-tip :deep(.tl) { color: #cbd5e1; font-size: 11.5px; }
</style>
