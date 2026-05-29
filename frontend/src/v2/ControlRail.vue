<template>
  <div class="rail">
    <div class="sec-title">培养背景</div>
    <div class="ctx">
      <label>默认细胞类型</label>
      <el-select v-model="ctx.cell_type" size="small" @change="onDefaultCell">
        <el-option v-for="c in options.cell_types" :key="c.value" :label="c.label" :value="c.value" />
      </el-select>
      <label>默认培养基</label>
      <el-select v-model="ctx.medium_type" size="small" filterable>
        <el-option-group v-for="g in mediaGroups" :key="g.label" :label="g.label">
          <el-option v-for="m in g.items" :key="m.value" :label="m.label" :value="m.value" />
        </el-option-group>
      </el-select>
      <label>默认外加因子</label>
      <el-select v-model="ctx.factors" multiple collapse-tags size="small" placeholder="可多选">
        <el-option v-for="f in options.factors" :key="f" :label="f" :value="f" />
      </el-select>
      <label>培养基照片</label>
      <div class="photo">
        <el-upload :auto-upload="false" :show-file-list="false" accept="image/*" :on-change="onPhoto">
          <el-button size="small" plain><el-icon><Picture /></el-icon> 上传</el-button>
        </el-upload>
        <img v-if="ctx.photo" :src="ctx.photo" class="thumb" @click="ctx.photo=''" title="点击移除" />
      </div>

      <div class="mini-grid">
        <div><label>目标Titer</label><el-input-number v-model="ctx.titer_goal" :min="0" :max="2000" :step="10" size="small" controls-position="right" @change="emitPredict" /></div>
        <div><label>周期(天)</label><el-input-number v-model="ctx.horizon" :min="7" :max="28" size="small" controls-position="right" @change="emitPredict" /></div>
      </div>
      <label>最大补料负荷 {{ ctx.max_feed_load.toFixed(2) }}</label>
      <el-slider v-model="ctx.max_feed_load" :min="0.2" :max="1" :step="0.05" @change="emitPredict" />
      <el-checkbox v-model="ctx.use_trained_model" size="small" @change="emitPredict">使用已训练模型(若有)</el-checkbox>

      <div class="adv" @click="showW = !showW">{{ showW ? '▾' : '▸' }} 目标权重（决定综合分与排名）</div>
      <div v-if="showW && ctx.weights" class="weights">
        <div v-for="w in wkeys" :key="w.k" class="wrow">
          <span>{{ w.label }}</span>
          <el-slider v-model="ctx.weights[w.k]" :min="0" :max="1" :step="0.05" size="small" @change="emitPredict" />
        </div>
      </div>
    </div>

    <div class="sec-title row">
      <span>候选策略 <i class="cnt">{{ cohort.length }}</i></span>
      <div>
        <el-button size="small" text @click="$emit('load-demo')" title="加载示例三组"><el-icon><MagicStick /></el-icon></el-button>
        <el-button size="small" text @click="$emit('add')" :disabled="cohort.length>=8" title="添加策略"><el-icon><Plus /></el-icon></el-button>
      </div>
    </div>

    <div class="list">
      <div v-for="s in cohort" :key="s.id" class="card" :class="{ sel: s.id===selectedId, fork: !!s.parent_id }"
           :style="{ borderLeftColor: s.color }" @click="$emit('select', s.id)">
        <div class="card-top">
          <span class="dot" :style="{ background: s.color }"></span>
          <span v-if="s.parent_id" class="fk">◇</span>
          <input class="nm" v-model="s.name" @click.stop @input="emitPredict" />
          <button class="ic" :class="{ on: s.id===editId }" @click.stop="$emit('edit', s.id)" title="拖动调试(What-if)">✎</button>
          <button class="ic" @click.stop="$emit('remove', s.id)" title="删除">×</button>
        </div>
        <div class="card-grid" @click.stop>
          <el-select v-model="s.cell_type" size="small" @change="() => onCell(s)">
            <el-option v-for="c in options.cell_types" :key="c.value" :label="c.label" :value="c.value" />
          </el-select>
          <el-select v-model="s.medium_type" size="small" filterable @change="emitPredict">
            <el-option-group v-for="g in mediaGroups" :key="g.label" :label="g.label">
              <el-option v-for="m in g.items" :key="m.value" :label="m.label" :value="m.value" />
            </el-option-group>
          </el-select>
          <el-select v-model="s.template" size="small" @change="() => onTpl(s)">
            <el-option v-for="t in options.templates" :key="t.value" :label="t.label" :value="t.value" />
          </el-select>
          <el-select v-model="s.factors" multiple collapse-tags size="small" placeholder="因子" @change="emitPredict">
            <el-option v-for="f in options.factors" :key="f" :label="f" :value="f" />
          </el-select>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'

const props = defineProps({ options: Object, cohort: Array, ctx: Object, selectedId: String, editId: String })
const emit = defineEmits(['select', 'edit', 'add', 'remove', 'load-demo', 'predict'])

const showW = ref(false)
const wkeys = [
  { k: 'expansion', label: '扩增' }, { k: 'titer', label: '产量' }, { k: 'safety', label: '安全' },
  { k: 'medium_fit', label: '培养基适配' }, { k: 'feed_cost', label: '补料经济' },
]

const mediaGroups = computed(() => {
  const g = {}
  ;(props.options.media || []).forEach((m) => { (g[m.class] || (g[m.class] = [])).push(m) })
  return Object.entries(g).map(([label, items]) => ({ label, items }))
})
const templateEvents = (v) => (props.options.templates.find((t) => t.value === v)?.events || []).map((e) => ({ ...e }))
const mShort = (m) => (m || '').replace('专用无血清培养基', '专用基').replace('专用培养基', '专用基').replace('共培养基', '共基')
const tLabel = (v) => props.options.templates.find((t) => t.value === v)?.label || v

function emitPredict() { emit('predict') }
function onDefaultCell(v) {
  const c = props.options.cell_types.find((x) => x.value === v)
  if (c) { props.ctx.medium_type = c.default_medium; props.ctx.factors = [...c.default_factors] }
}
function onCell(s) {
  const c = props.options.cell_types.find((x) => x.value === s.cell_type)
  if (c) { s.medium_type = c.default_medium; s.factors = [...c.default_factors] }
  s.name = `${s.cell_type} · ${mShort(s.medium_type)} · ${tLabel(s.template)}`
  emitPredict()
}
function onTpl(s) {
  s.feed_events = templateEvents(s.template)
  s.name = `${s.cell_type} · ${mShort(s.medium_type)} · ${tLabel(s.template)}`
  emitPredict()
}
function onPhoto(file) { const r = new FileReader(); r.onload = (e) => { props.ctx.photo = e.target.result }; r.readAsDataURL(file.raw) }
</script>

<style scoped>
.rail { display: flex; flex-direction: column; height: 100%; min-height: 0; font-size: 12px; }
.sec-title { font-size: 13px; font-weight: 700; color: #0f172a; margin: 2px 0 6px; }
.sec-title.row { display: flex; justify-content: space-between; align-items: center; margin-top: 10px; border-top: 1px solid #eef2f7; padding-top: 8px; }
.sec-title .cnt { font-style: normal; background: #2563eb; color: #fff; border-radius: 9px; padding: 0 6px; font-size: 11px; }
.ctx { display: flex; flex-direction: column; gap: 3px; }
.ctx label { color: #64748b; font-size: 11px; margin-top: 4px; }
.ctx :deep(.el-select), .ctx :deep(.el-input-number) { width: 100%; }
.photo { display: flex; align-items: center; gap: 8px; }
.thumb { width: 32px; height: 32px; border-radius: 6px; object-fit: cover; border: 2px solid #cbd5e1; cursor: pointer; }
.mini-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 6px; margin-top: 2px; }
.mini-grid label { display: block; }
.adv { margin-top: 8px; font-size: 11.5px; color: #2563eb; cursor: pointer; user-select: none; }
.weights { display: flex; flex-direction: column; gap: 2px; padding: 4px 2px 0; }
.wrow { display: grid; grid-template-columns: 64px 1fr; align-items: center; gap: 6px; }
.wrow span { font-size: 11px; color: #475569; }
.wrow :deep(.el-slider) { margin-right: 4px; }
.list { flex: 1; min-height: 0; overflow-y: auto; display: flex; flex-direction: column; gap: 6px; padding-right: 2px; margin-top: 6px; }
.card { border: 1px solid #eef2f7; border-left: 4px solid; border-radius: 8px; padding: 6px 8px; cursor: pointer; background: #fff; }
.card.sel { background: #f8fafc; box-shadow: 0 0 0 1.5px #2563eb33 inset; }
.card.fork { border-style: dashed; }
.card-top { display: flex; align-items: center; gap: 5px; }
.dot { width: 9px; height: 9px; border-radius: 50%; flex: none; }
.fk { color: #f59e0b; font-weight: 700; }
.nm { flex: 1; border: none; background: transparent; font-size: 12px; font-weight: 600; color: #0f172a; outline: none; min-width: 0; }
.nm:focus { background: #f1f5f9; border-radius: 4px; }
.ic { border: none; background: #f1f5f9; color: #475569; width: 18px; height: 18px; border-radius: 4px; cursor: pointer; font-size: 12px; line-height: 1; }
.ic.on { background: #f59e0b; color: #fff; }
.card-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 4px; margin-top: 5px; }
</style>
