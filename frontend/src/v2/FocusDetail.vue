<template>
  <div class="focus" ref="wrap">
    <div class="f-head" v-if="s">
      <span class="dot" :style="{ background: s.color }"></span>
      <b>{{ s.name }}</b>
    </div>
    <svg ref="svg" v-show="s"></svg>
    <div class="f-stats" v-if="s">
      <div><i>终点Titer</i><b>{{ Math.round(s.metrics.final_titer) }}</b><span>mg/L</span></div>
      <div><i>扩增</i><b>{{ s.metrics.expansion_fold }}</b><span>×</span></div>
      <div><i>置信</i><b>{{ (s.metrics.confidence*100).toFixed(0) }}</b><span>%{{ s.metrics.confidence_grade }}</span></div>
      <div><i>峰值Lac</i><b :class="{ warn: s.metrics.max_lac>18 }">{{ s.metrics.max_lac }}</b></div>
      <div><i>峰值Amm</i><b :class="{ warn: s.metrics.max_amm>4 }">{{ s.metrics.max_amm }}</b></div>
      <div><i>补料负荷</i><b>{{ (s.metrics.feed_load*100).toFixed(0) }}</b><span>%</span></div>
    </div>
    <div v-if="!s" class="empty">点选一条策略查看放射轨迹</div>
  </div>
</template>

<script setup>
import { ref, onMounted, onBeforeUnmount, watch, nextTick, computed } from 'vue'
import * as d3 from 'd3'
import { stressColor, drawMiniDonut, ensureGlyphStyles } from './glyphs'

const props = defineProps({ data: Object, selectedId: String })
const wrap = ref(null)
const svg = ref(null)
let ro = null

const s = computed(() => {
  if (!props.data) return null
  return props.data.strategies.find((x) => x.id === props.selectedId)
    || props.data.strategies.find((x) => x.id === props.data.best_id)
    || props.data.strategies[0] || null
})

onMounted(() => { ensureGlyphStyles(); ro = new ResizeObserver(() => render()); ro.observe(wrap.value); render() })
onBeforeUnmount(() => ro && ro.disconnect())
watch(() => [props.data, props.selectedId], () => nextTick(render), { deep: true })

function render() {
  if (!svg.value || !wrap.value) return
  const root = d3.select(svg.value); root.selectAll('*').remove()
  if (!s.value) return
  const W = Math.max(180, wrap.value.clientWidth)
  const H = 150
  root.attr('width', W).attr('height', H).attr('viewBox', `0 0 ${W} ${H}`)
  const horizon = props.data.days[props.data.days.length - 1]
  const maxTiter = d3.max(props.data.strategies, (d) => d.metrics.final_titer) || 1
  const cx = W / 2, cy = H / 2 + 2, R = 54
  const g = root.append('g').attr('transform', `translate(${cx},${cy})`)
  // day ring guides
  ;[0.5, 1].forEach((f) => g.append('circle').attr('r', R * f).attr('fill', 'none').attr('stroke', '#eef2f7'))
  const st = s.value
  for (let d = 1; d <= horizon; d++) {
    const p = st.trajectory[d]
    const ang = (d / horizon) * 2 * Math.PI - Math.PI / 2
    const len = R * (p.titer / maxTiter)
    const ex = Math.cos(ang) * len, ey = Math.sin(ang) * len
    g.append('line').attr('x2', ex).attr('y2', ey).attr('stroke', stressColor(p.stress)).attr('stroke-width', 2.6).attr('opacity', 0.92)
    // confidence outer bead ∝ band width
    const bw = (p.titer_hi - p.titer_lo) / Math.max(maxTiter, 1)
    g.append('circle').attr('cx', Math.cos(ang) * (R + 5)).attr('cy', Math.sin(ang) * (R + 5)).attr('r', 0.8 + 6 * bw).attr('fill', st.color).attr('opacity', 0.22)
    if (p.feed.media_exchange_pct > 0) g.append('path').attr('transform', `translate(${ex},${ey})`).attr('d', 'M0,-4 L4,0 L0,4 L-4,0 Z').attr('fill', '#7c3aed')
    else if (p.feed.Feed_Glc > 0 || p.feed.Feed_Gln > 0) g.append('circle').attr('cx', ex).attr('cy', ey).attr('r', 2.4).attr('fill', '#0d9488')
    if (d === horizon || d === 1 || d % 7 === 0) g.append('text').attr('x', Math.cos(ang) * (R + 14)).attr('y', Math.sin(ang) * (R + 14) + 3).attr('text-anchor', 'middle').attr('class', 'f-day').text('D' + d)
  }
  drawMiniDonut(g, 0, 0, st.metrics.verdict, 5)
}
</script>

<style scoped>
.focus { display: flex; flex-direction: column; height: 100%; min-height: 0; }
.f-head { display: flex; align-items: center; gap: 6px; font-size: 12.5px; color: #0f172a; margin-bottom: 2px; }
.f-head .dot { width: 10px; height: 10px; border-radius: 50%; }
svg { display: block; width: 100%; }
.f-stats { display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 4px 8px; margin-top: 4px; }
.f-stats > div { display: flex; align-items: baseline; gap: 3px; font-size: 11px; }
.f-stats i { color: #94a3b8; font-style: normal; min-width: 40px; }
.f-stats b { color: #0f172a; font-size: 13px; }
.f-stats b.warn { color: #dc2626; }
.f-stats span { color: #94a3b8; font-size: 10px; }
:deep(.f-day) { font-size: 9px; fill: #94a3b8; }
.empty { color: #94a3b8; font-size: 12px; text-align: center; padding: 30px 0; }
</style>
