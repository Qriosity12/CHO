<template>
  <div class="rail" v-if="chosen">
    <div class="rail-head">4 · 决策与交接</div>

    <div class="chosen" :style="{ borderColor: chosen.color }">
      <div class="ch-top">
        <span class="dot" :style="{ background: chosen.color }"></span>
        <span class="ch-name">{{ chosen.name }}</span>
        <span v-if="chosen.metrics.pareto" class="star">★</span>
      </div>
      <div class="ch-titer">
        {{ Math.round(chosen.metrics.final_titer) }}<span class="u">mg/L 终点 Titer</span>
      </div>
      <div class="ch-band">置信区间 [{{ lastPoint.titer_lo }} – {{ lastPoint.titer_hi }}] · {{ (chosen.metrics.confidence*100).toFixed(0) }}% {{ chosen.metrics.confidence_grade }}</div>
    </div>

    <div class="why">
      <div class="lbl">为何胜出</div>
      <div class="drivers">
        <span v-for="d in chosen.metrics.drivers" :key="d" class="drv">{{ d }}</span>
      </div>
      <ul class="facts">
        <li>扩增 <b>{{ chosen.metrics.expansion_fold }}×</b> · 风险 <b :class="riskClass">{{ (chosen.metrics.risk_score*100).toFixed(0) }}%</b> · 补料负荷 <b>{{ (chosen.metrics.feed_load*100).toFixed(0) }}%</b></li>
        <li v-if="runner">较第二名 <b>{{ runner.name }}</b>：终点 Titer <b :class="deltaTiter>=0?'pos':'neg'">{{ deltaTiter>=0?'+':'' }}{{ Math.round(deltaTiter) }}</b> mg/L</li>
        <li v-if="chosen.metrics.flags.length" class="flags">⚠ {{ chosen.metrics.flags.join(' · ') }}</li>
        <li v-if="!chosen.metrics.constraint_pass" class="viol">✗ {{ chosen.metrics.violations.join(' · ') }}</li>
        <li v-else class="ok">✓ 满足目标约束</li>
      </ul>
    </div>

    <div class="valid">
      <div class="lbl">最小验证计划</div>
      <table>
        <tr><td>主验证</td><td><b>{{ chosen.name }}</b></td></tr>
        <tr><td>匹配对照</td><td>{{ runner ? runner.name : '—' }}</td></tr>
        <tr><td>重复数</td><td>n = 3</td></tr>
        <tr><td>关键采样日</td><td>{{ samplingDays.join(', ') }}</td></tr>
        <tr><td>判别读数</td><td>Titer · VCD · Lac/Amm</td></tr>
        <tr v-if="divergenceDay"><td>可区分起点</td><td>D{{ divergenceDay }}（之前两强统计重叠）</td></tr>
        <tr v-else><td>提示</td><td class="tie">两强在收获日仍统计重叠 → 建议加重复或延长培养</td></tr>
      </table>
    </div>

    <el-button type="primary" plain class="export" @click="$emit('export', { chosen, runner })">
      <el-icon><Download /></el-icon> 导出决策与验证计划
    </el-button>
  </div>
  <div class="rail empty" v-else>点选一条策略以查看决策与交接</div>
</template>

<script setup>
import { computed } from 'vue'

const props = defineProps({ data: Object, selectedId: String })
defineEmits(['export'])

const byId = computed(() => new Map((props.data?.strategies || []).map((s) => [s.id, s])))
const chosen = computed(() => byId.value.get(props.selectedId) || byId.value.get(props.data?.best_id) || (props.data?.strategies || [])[0] || null)
const runner = computed(() => {
  if (!props.data || !chosen.value) return null
  const rest = (props.data.ranking || []).filter((id) => id !== chosen.value.id)
  return rest.length ? byId.value.get(rest[0]) : null
})
const lastPoint = computed(() => chosen.value?.trajectory[chosen.value.trajectory.length - 1] || { titer_lo: 0, titer_hi: 0 })
const deltaTiter = computed(() => runner.value ? chosen.value.metrics.final_titer - runner.value.metrics.final_titer : 0)
const divergenceDay = computed(() => props.data?.divergence_day)
const samplingDays = computed(() => {
  const h = props.data ? props.data.days[props.data.days.length - 1] : 14
  const dd = divergenceDay.value
  const set = new Set([0, 7, h])
  if (dd) { set.add(Math.max(1, dd - 1)); set.add(dd) }
  return [...set].sort((a, b) => a - b).map((d) => 'D' + d)
})
const riskClass = computed(() => chosen.value && chosen.value.metrics.risk_score > 0.3 ? 'neg' : 'pos')
</script>

<style scoped>
.rail { width: 100%; height: 100%; background: #fff; border: 1px solid #eef2f7; border-radius: 12px; padding: 12px; overflow: auto; display: flex; flex-direction: column; gap: 10px; }
.rail.empty { align-items: center; justify-content: center; color: #94a3b8; font-size: 13px; }
.rail-head { font-size: 14px; font-weight: 700; color: #0f172a; }
.chosen { background: #fff; border: 2px solid; border-radius: 10px; padding: 12px; }
.ch-top { display: flex; align-items: center; gap: 8px; }
.dot { width: 12px; height: 12px; border-radius: 50%; }
.ch-name { font-weight: 700; color: #0f172a; font-size: 14px; }
.star { color: #d97706; margin-left: auto; }
.ch-titer { font-size: 30px; font-weight: 800; color: #0f172a; margin-top: 6px; }
.ch-titer .u { font-size: 11px; font-weight: 500; color: #94a3b8; margin-left: 6px; }
.ch-band { font-size: 11.5px; color: #0284c7; margin-top: 2px; }
.lbl { font-size: 12px; font-weight: 700; color: #475569; margin-bottom: 6px; }
.drivers { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 8px; }
.drv { background: #eef2ff; color: #4338ca; border-radius: 6px; padding: 2px 8px; font-size: 12px; font-weight: 600; }
.facts { list-style: none; padding: 0; margin: 0; font-size: 12.5px; color: #334155; line-height: 1.7; }
.facts .pos { color: #16a34a; } .facts .neg { color: #dc2626; }
.facts .flags { color: #b45309; } .facts .viol { color: #dc2626; } .facts .ok { color: #16a34a; }
.valid table { width: 100%; font-size: 12px; border-collapse: collapse; }
.valid td { padding: 3px 0; vertical-align: top; color: #334155; }
.valid td:first-child { color: #94a3b8; width: 84px; }
.valid .tie { color: #b45309; }
.export { width: 100%; }
</style>
