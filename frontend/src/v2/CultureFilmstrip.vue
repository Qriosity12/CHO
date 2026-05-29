<template>
  <div class="film">
    <div class="fhead">
      培养照片 · 时序形态
      <span class="who" v-if="strategy"><span class="dot" :style="{ background: strategy.color }"></span>{{ strategy.name }}</span>
      <span class="hint">每个时间点上传细胞/培养基照片 — 直接看图判读</span>
    </div>

    <!-- per-day thumbnail strip, aligned to D0..D14 -->
    <div class="strip" v-if="strategy">
      <div v-for="d in days" :key="d" class="cell" :class="{ on: d===focusDay, has: !!photoOf(d) }" @click="focusDay = d">
        <div class="thumb" :style="photoOf(d) ? { backgroundImage: `url(${photoOf(d)})` } : {}">
          <span v-if="!photoOf(d)" class="ph">＋</span>
          <span v-if="morphOf(d)" class="md" :style="{ background: confluenceColor(d) }"></span>
        </div>
        <div class="dlab">D{{ d }}</div>
      </div>
    </div>

    <!-- focused-day: large preview + morphology record -->
    <div class="focus" v-if="strategy">
      <div class="big" @click="pick(focusDay)">
        <img v-if="photoOf(focusDay)" :src="photoOf(focusDay)" />
        <div v-else class="big-empty"><el-icon><Picture /></el-icon><div>点击上传 D{{ focusDay }} 培养照片</div></div>
        <div class="big-day">D{{ focusDay }}</div>
      </div>
      <div class="morph">
        <div class="m-top">
          <b>D{{ focusDay }} 形态记录</b>
          <el-button size="small" plain @click="pick(focusDay)"><el-icon><Upload /></el-icon>{{ photoOf(focusDay) ? '替换' : '上传' }}照片</el-button>
        </div>
        <div class="m-grid">
          <label>颜色<input v-model="rec.颜色" @input="commit" placeholder="淡黄" /></label>
          <label>汇合度<input v-model="rec.汇合度" @input="commit" placeholder="55%" /></label>
          <label>圆度<input v-model="rec.圆度" @input="commit" placeholder="0.90" /></label>
          <label>光泽<input v-model="rec.光泽" @input="commit" placeholder="亮" /></label>
          <label>大小<input v-model="rec.大小" @input="commit" placeholder="15μm" /></label>
          <label>形态<input v-model="rec.形态" @input="commit" placeholder="球形" /></label>
        </div>
        <label class="note">备注<input v-model="rec.note" @input="commit" placeholder="如：增殖旺盛 / 出现聚集 …" /></label>
      </div>
    </div>
    <input ref="fileRef" type="file" accept="image/*" style="display:none" @change="onFile" />
    <div v-if="!strategy" class="empty">点选一条策略以记录/查看其每日培养照片</div>
  </div>
</template>

<script setup>
import { ref, reactive, watch, computed } from 'vue'

const props = defineProps({ strategy: Object, days: Array })

const focusDay = ref(0)
const fileRef = ref(null)
const rec = reactive({ 颜色: '', 汇合度: '', 圆度: '', 光泽: '', 大小: '', 形态: '', note: '' })

function ensurePhotos(s) { if (s && !s.photos) s.photos = {} }
function photoOf(d) { return props.strategy?.photos?.[d]?.photo || '' }
function morphOf(d) { return props.strategy?.photos?.[d]?.morph || null }
function confluenceColor(d) {
  const c = (morphOf(d) || {})['汇合度'] || ''
  const v = parseFloat(c)
  if (!v) return '#cbd5e1'
  return v >= 80 ? '#dc2626' : v >= 50 ? '#f59e0b' : '#16a34a'
}

function loadRec() {
  const e = props.strategy?.photos?.[focusDay.value]
  const m = (e && e.morph) || {}
  rec.颜色 = m['颜色'] || ''; rec.汇合度 = m['汇合度'] || ''; rec.圆度 = m['圆度'] || ''
  rec.光泽 = m['光泽'] || ''; rec.大小 = m['大小'] || ''; rec.形态 = m['形态'] || ''
  rec.note = (e && e.note) || ''
}
watch(() => [props.strategy && props.strategy.id, focusDay.value], loadRec, { immediate: true })
watch(() => props.strategy && props.strategy.id, () => { focusDay.value = 0 })

function entry(d) {
  ensurePhotos(props.strategy)
  if (!props.strategy.photos[d]) props.strategy.photos[d] = { photo: '', morph: {}, note: '' }
  return props.strategy.photos[d]
}
function commit() {
  const e = entry(focusDay.value)
  e.morph = { 颜色: rec.颜色, 汇合度: rec.汇合度, 圆度: rec.圆度, 光泽: rec.光泽, 大小: rec.大小, 形态: rec.形态 }
  e.note = rec.note
}
function pick(d) { focusDay.value = d; fileRef.value && fileRef.value.click() }
function onFile(ev) {
  const f = ev.target.files && ev.target.files[0]; if (!f) return
  const r = new FileReader()
  r.onload = (e) => { entry(focusDay.value).photo = e.target.result }
  r.readAsDataURL(f)
  ev.target.value = ''
}
</script>

<style scoped>
.film { display: flex; flex-direction: column; height: 100%; min-height: 0; }
.fhead { font-size: 13px; font-weight: 700; color: #0f172a; display: flex; align-items: center; gap: 8px; margin-bottom: 6px; }
.fhead .who { font-weight: 600; font-size: 12px; color: #334155; display: inline-flex; align-items: center; gap: 5px; }
.fhead .who .dot { width: 9px; height: 9px; border-radius: 50%; }
.fhead .hint { font-weight: 400; color: #94a3b8; font-size: 11px; margin-left: auto; }
.strip { display: flex; gap: 4px; padding-bottom: 4px; flex: none; }
.cell { cursor: pointer; flex: 1 1 0; min-width: 0; }
.cell .thumb { width: 100%; height: 46px; border-radius: 6px; border: 2px solid #e2e8f0; background: #f8fafc center/cover no-repeat; display: flex; align-items: center; justify-content: center; position: relative; }
.cell.on .thumb { border-color: #2563eb; box-shadow: 0 0 0 2px #2563eb33; }
.cell.has .thumb { border-style: solid; }
.cell .ph { color: #94a3b8; font-size: 20px; }
.cell .md { position: absolute; right: 3px; bottom: 3px; width: 8px; height: 8px; border-radius: 50%; border: 1px solid #fff; }
.cell .dlab { text-align: center; font-size: 10px; color: #64748b; margin-top: 2px; }

.focus { flex: 1; min-height: 0; display: grid; grid-template-columns: minmax(150px, 42%) 1fr; gap: 12px; margin-top: 6px; }
.big { position: relative; background: #f1f5f9; border: 1px solid #e2e8f0; border-radius: 10px; overflow: hidden; cursor: pointer; display: flex; align-items: center; justify-content: center; min-height: 0; }
.big img { width: 100%; height: 100%; object-fit: cover; }
.big-empty { color: #94a3b8; text-align: center; font-size: 12px; }
.big-empty .el-icon { font-size: 28px; }
.big-day { position: absolute; left: 8px; top: 6px; background: rgba(15,23,42,0.7); color: #fff; font-size: 11px; padding: 1px 7px; border-radius: 6px; }
.morph { display: flex; flex-direction: column; min-height: 0; }
.m-top { display: flex; align-items: center; justify-content: space-between; margin-bottom: 6px; font-size: 12px; }
.m-grid { display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 6px 8px; }
.m-grid label, .note { display: flex; flex-direction: column; font-size: 10.5px; color: #64748b; }
.m-grid input, .note input { border: 1px solid #e2e8f0; border-radius: 5px; padding: 3px 6px; font-size: 12px; color: #0f172a; outline: none; }
.m-grid input:focus, .note input:focus { border-color: #2563eb; }
.note { margin-top: 8px; }
.empty { color: #94a3b8; font-size: 12px; text-align: center; padding: 30px; }
</style>
