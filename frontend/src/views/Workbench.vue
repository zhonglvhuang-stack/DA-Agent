<script setup lang="ts">
import { nextTick, ref } from 'vue'
import { ElOption, ElSelect } from 'element-plus/es/components/select/index'
import {
  ChartSpline, Database, Info, Play, Puzzle, RotateCcw, ScanSearch,
  SlidersHorizontal, WandSparkles,
} from '@lucide/vue'
import PageHeading from '../components/PageHeading.vue'
import ProgressPanel from '../components/ProgressPanel.vue'
import { examples, modes, useWorkbench } from '../stores/workbench'

const store = useWorkbench()
const icons = { diagnose: ScanSearch, impute: Puzzle, outlier: ChartSpline }
const runButton = ref<HTMLButtonElement>()
const preview = ref<InstanceType<typeof ProgressPanel>>()

async function start() {
  if (store.stage !== null) return
  store.start()
  await nextTick()
  preview.value?.focusStep()
}

async function end() {
  store.stage = null
  await nextTick()
  runButton.value?.focus()
}
</script>

<template>
  <PageHeading title="数据治理工作台" description="选择数据案例与运行模式，启动智能体治理流程。" />
  <form class="card" aria-labelledby="config-title" @submit.prevent="start">
    <div class="card-heading">
      <h2 id="config-title"><SlidersHorizontal :size="21" />任务配置</h2>
      <button v-if="store.stage === null" class="text-action" type="button" @click="store.setDraft()">
        <RotateCcw :size="15" />重置
      </button>
      <button v-else type="button" class="text-action" @click="end">退出预演</button>
    </div>
    <div class="field">
      <label for="dataset">数据案例</label>
      <ElSelect id="dataset" v-model="store.dataset" aria-label="数据案例" :disabled="store.stage !== null">
        <template #prefix><Database :size="18" color="#4972c8" /></template>
        <template #label="{ label }">{{ label }}<span class="tag">示例</span></template>
        <ElOption v-for="example in examples" :key="example" :label="example" :value="example" />
      </ElSelect>
    </div>
    <fieldset class="field" :disabled="store.stage !== null">
      <legend>运行模式</legend>
      <div class="modes">
        <label v-for="option in modes" :key="option.id" class="option" :class="option.id">
          <input v-model="store.mode" type="radio" name="mode" :value="option.id" :aria-label="option.name">
          <span class="symbol"><component :is="icons[option.id]" :size="23" /></span>
          <span class="mode-copy">
            <strong>{{ option.name }}</strong>
            <span>{{ option.description }}</span>
          </span>
        </label>
      </div>
    </fieldset>
    <div class="field">
      <div class="card-heading">
        <label for="goal">治理目标<span class="optional">（选填）</span></label>
        <button type="button" class="text-action fill" :disabled="store.stage !== null"
          @click="store.goal = store.selection.example"><WandSparkles :size="15" />填入示例</button>
      </div>
      <div class="textarea">
        <textarea id="goal" v-model="store.goal" placeholder="描述你希望解决的数据质量问题，或指定需要关注的字段…"
          maxlength="500" rows="2" :readonly="store.stage !== null"></textarea>
        <span class="counter">{{ store.goal.length }} / 500</span>
      </div>
    </div>
    <div class="actions">
      <p><Info :size="15" />本地预演仅展示治理流程，不会处理真实数据。</p>
      <button v-if="store.stage === null" ref="runButton" type="submit" class="primary">
        <Play :size="16" fill="currentColor" />开始治理
      </button>
      <button v-else type="button" class="secondary" @click="preview?.focusStep()">查看进度</button>
    </div>
  </form>
  <ProgressPanel ref="preview" @end="end" />
</template>

<style scoped>
.field { padding: 0; border: none; margin: 21px 0 0; min-width: 0; }
.field > label, legend, .card-heading label { padding: 0; font-weight: 600; font-size: 14px; line-height: 22px; display: block; color: #253552; }
.el-select, .modes, .textarea { margin-top: 9px; }
.el-select { --el-border-radius-base: 9px; --el-border-color: #dce3ef; --el-text-color-regular: #23334d; }
.el-select :deep(.el-select__wrapper) { padding: 0 15px; min-height: 44px; gap: 10px; }
.el-select :deep(.el-select__caret) { color: #6a7894; }
.tag { display: inline-block; vertical-align: 1px; color: #647394; background: #f0f4fb; border-radius: 4px; margin-left: 10px; padding: 0 6px; font-size: 12px; line-height: 20px; }
.modes { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 16px; }
.option {
  --tint: #e1ecff; --icon: #2d6dff;
  display: flex; align-items: center; gap: 13px; border: 1px solid #dfe5ef; border-radius: 11px;
  padding: 17px 16px; transition: border-color .15s, background .15s; cursor: pointer;
}
.option.impute { --tint: #e1f8f4; --icon: #0aad98; }
.option.outlier { --tint: #f0eaff; --icon: #8455eb; }
fieldset:disabled .option, fieldset:disabled input { cursor: default; }
fieldset:enabled .option:hover { border-color: #8faefd; }
.option:has(:checked) { background: #f3f7ff; border-color: #437bff; box-shadow: inset 0 0 0 .5px #437bff; }
.option:has(:checked) strong { color: #235ff4; }
.option input {
  order: 1; margin: 0 0 0 auto; appearance: none; width: 17px; height: 17px;
  border: 1.5px solid #cad3e3; border-radius: 50%; flex: none; cursor: pointer; background: white;
}
.option input:checked { border: 5px solid var(--blue); }
.symbol { width: 43px; height: 43px; display: grid; place-items: center; border-radius: 12px; background: var(--tint); color: var(--icon); flex: none; }
.symbol .lucide { stroke-width: 2; }
.mode-copy { display: grid; gap: 5px; }
.mode-copy strong { font-size: 15px; font-weight: 600; line-height: 21px; }
.mode-copy span { font-size: 13px; color: var(--muted); line-height: 19px; }
.optional { color: #808da3; font-size: 13px; font-weight: 400; }
.fill { color: var(--blue); font-size: 13px; }
.fill:hover { color: #1445c0; }
.fill:disabled { color: #8392ac; }
.textarea { border-radius: 9px; border: 1px solid #dce3ef; padding: 11px 14px 9px; }
.textarea:focus-within { border-color: var(--blue); }
textarea { display: block; width: 100%; resize: none; outline: 0; padding: 0; border: none; line-height: 23px; background: transparent; }
textarea::placeholder { color: #8996ad; }
.counter { color: #8794aa; font-size: 12px; display: block; text-align: right; line-height: 18px; font-variant-numeric: tabular-nums; }
.actions { display: flex; justify-content: space-between; margin-top: 20px; align-items: center; gap: 10px; }
.actions p { display: inline-flex; align-items: center; gap: 7px; font-size: 13px; color: var(--muted); line-height: 1.6; }
.actions button { min-width: 138px; }
@media (min-width: 881px) and (max-width: 1160px), (min-width: 761px) and (max-width: 860px) {
  .option { gap: 8px; padding: 14px 10px; }
  .symbol { width: 34px; height: 36px; }
  .mode-copy span { font-size: 12px; }
  .modes { gap: 10px; }
}
@media (min-width: 881px) and (max-width: 930px) {
  .option { gap: 6px; padding-inline: 8px; }
  .symbol { width: 31px; }
}
@media (min-width: 881px) and (max-height: 870px) {
  .field { margin-top: 15px; }
  .el-select, .modes, .textarea { margin-top: 7px; }
  .option { padding-block: 12px; }
  .textarea { padding-block: 8px 5px; }
  .actions { margin-top: 14px; }
}
@media (max-width: 760px) {
  .modes { grid-template-columns: 1fr; gap: 9px; }
  .option { padding: 10px 14px; }
  .mode-copy { gap: 1px; }
  .symbol { width: 38px; height: 38px; }
  .field { margin-top: 16px; }
  .actions { flex-direction: column; gap: 13px; }
  .actions p { font-size: 12px; align-self: flex-start; }
  .actions button { width: 100%; }
  .el-select, .modes, .textarea { margin-top: 7px; }
}
</style>
