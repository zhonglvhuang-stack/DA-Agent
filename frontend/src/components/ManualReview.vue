<script setup lang="ts">
import { computed, nextTick, ref, shallowRef, watch } from 'vue'
import { ClipboardCheck, RotateCcw } from '@lucide/vue'
import { decisions, noteLimit, type ReviewItem } from '../utils/manualReview'
import type { ReviewChange } from '../utils/useManualReview'

const props = defineProps<{
  item?: ReviewItem
  saving: boolean
  canAdvance: boolean
  submit: (change: ReviewChange) => Promise<string>
}>()
const section = ref<HTMLElement>()
const initial = shallowRef(props.item)
const choice = ref(props.item?.decision)
const note = ref(props.item?.note ?? '')
const message = ref('')
const failure = ref('')
const dirty = computed(() => choice.value !== initial.value?.decision || note.value !== (initial.value?.note ?? ''))
const stale = computed(() => props.item?.updatedAt !== initial.value?.updatedAt ||
  props.item?.note !== initial.value?.note || props.item?.decision !== initial.value?.decision)
const date = new Intl.DateTimeFormat('zh-CN', { dateStyle: 'medium', timeStyle: 'short' })
function reset() {
  initial.value = props.item
  choice.value = props.item?.decision
  note.value = props.item?.note ?? ''
  failure.value = message.value = ''
}
watch(() => props.item, () => { if (!dirty.value) reset() })
function focus() {
  section.value?.scrollIntoView({ block: 'nearest' })
  section.value?.focus({ preventScroll: true })
}
function mayLeave() {
  if (props.saving) return false
  return !dirty.value || window.confirm('复核修改尚未保存。放弃修改并离开这条记录？')
}
async function submit(advance = false, undo = false) {
  if (props.saving || stale.value || (!undo && !choice.value)) return
  if (undo && !window.confirm('撤销本行的人工复核和备注，恢复为未复核？原检测结果保留。')) return
  failure.value = message.value = ''
  const error = await props.submit({
    previous: initial.value, decision: undo ? undefined : choice.value, note: note.value, advance,
  })
  await nextTick()
  if (error) failure.value = error
  else {
    reset()
    message.value = undo ? '已撤销复核' : '已保存到本机'
  }
}
defineExpose({ focus, mayLeave })
</script>

<template>
  <section ref="section" class="manual" aria-label="人工复核" tabindex="-1">
    <div class="top">
      <h4><ClipboardCheck :size="17" />人工复核</h4>
      <small v-if="item">{{ decisions[item.decision] }} · {{ date.format(item.updatedAt) }}</small>
      <small v-else>未复核</small>
    </div>
    <p>结论适用于当前整行及其补充依据。仅保存在本浏览器，保留算法原判。</p>
    <div role="group" aria-label="选择复核结论" class="options">
      <button v-for="(text, key) in decisions" :key="key" type="button" :class="key"
        :aria-pressed="choice === key" :disabled="saving || stale" @click="choice = key; message = ''">{{ text }}</button>
    </div>
    <label>
      <span>复核备注 <small>选填 · {{ note.length }}/{{ noteLimit }}</small></span>
      <textarea aria-label="复核备注" placeholder="记录判断依据或后续需要核实的事项" v-model="note"
        :maxlength="noteLimit" :disabled="saving || stale" rows="2" @input="message = ''" />
    </label>
    <p v-if="stale" role="alert">其他页面已修改本条复核。<button type="button" @click="reset">放弃草稿，载入最新结论</button></p>
    <p v-else-if="failure" role="alert">{{ failure }}</p>
    <div class="actions">
      <button class="primary-action" type="button" :disabled="!choice || saving || stale || !dirty" @click="submit()">
        {{ saving ? '保存中…' : '保存复核' }}
      </button>
      <button v-if="canAdvance" type="button" :disabled="!choice || saving || stale || !dirty"
        title="保存后转到当前列表中下一条未复核记录" @click="submit(true)">保存并继续</button>
      <button v-if="item" type="button" class="undo" :disabled="saving || stale" @click="submit(false,true)">
        <RotateCcw :size="14" />撤销复核
      </button>
      <small role="status">{{ dirty && !saving ? '有未保存的修改' : message }}</small>
    </div>
  </section>
</template>

<style scoped>
.manual {margin-top:18px;border:1px solid #cfdff6;border-radius:13px;padding:16px;background:#f8faff;scroll-margin-block:14px}
.manual:focus {outline:2px solid #94b6f0;outline-offset:2px}
.top,h4,.actions,button,label span {display:flex;align-items:center;gap:7px;flex-wrap:wrap}
.top,label span {justify-content:space-between}
h4 {font-size:15px;color:#193553;margin:0}
h4 svg {color:var(--blue)}
small,p {font-size:12px;color:#536985;line-height:1.65;font-weight:400}
p {margin:6px 0 12px}
.options {display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px}
button {background:white;color:#39567e;border:1px solid #d2dff2;padding:7px 11px;min-height:36px;justify-content:center;border-radius:8px;font-size:13px}
button:hover:not(:disabled) {border-color:#7197d7}
.options button {padding-inline:3px}
.options button[aria-pressed=true] {border-color:currentColor;font-weight:600}
.confirmed[aria-pressed=true] {color:#b62b48;background:#fff0f3}
.normal[aria-pressed=true] {color:#116f60;background:#e5f7ef}
.deferred[aria-pressed=true] {color:#915811;background:#fff4dc}
label span {margin:12px 0 5px;font-weight:500;font-size:13px}
textarea {display:block;width:100%;max-width:100%;box-sizing:border-box;resize:vertical;border:1px solid #cddbf1;padding:8px 10px;border-radius:8px;font:inherit;color:#263f64;background:white}
.actions {margin-top:12px}
.actions small {margin-left:auto;color:#32669e}
.primary-action {background:#245cca;color:white;border-color:#245cca}
.undo {border:0;background:none;padding-inline:3px}
button:disabled {opacity:.55;cursor:not-allowed}
[role=alert] {margin:8px 0 0;color:#ad3147}
@media(max-width:455px){.manual{padding:12px}.options{gap:5px}.actions{gap:6px}.actions button{padding-inline:8px}}
</style>
