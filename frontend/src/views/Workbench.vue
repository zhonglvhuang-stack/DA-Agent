<script setup lang="ts">
import { nextTick, ref } from 'vue'
import { ElOption, ElSelect } from 'element-plus/es/components/select/index'
import {
  Database, Info, Play, RotateCcw,
  SlidersHorizontal, WandSparkles,
} from '@lucide/vue'
import PageHeading from '../components/PageHeading.vue'
import ResultHistory from '../components/ResultHistory.vue'
import ProgressPanel from '../components/ProgressPanel.vue'
import { useWorkbench } from '../stores/workbench'

const store = useWorkbench()
const runButton = ref<HTMLButtonElement>()
const preview = ref<InstanceType<typeof ProgressPanel>>()

async function start(automatic: boolean) {
  if (store.stage !== null) return
  store.start()
  if (automatic) void store.loadResult(true)
  await nextTick()
  preview.value?.focusStep()
}

async function end() {
  store.end()
  await nextTick()
  runButton.value?.focus()
}
</script>

<template>
  <PageHeading title="数据治理工作台" description="一次启动，依次诊断数据、标记异常、按需补全、验证并生成报告。">
    <ResultHistory :archive="store.archive" sample />
  </PageHeading>
  <form class="card" aria-labelledby="config-title" @submit.prevent="start(true)">
    <div class="card-heading">
      <h2 id="config-title"><SlidersHorizontal :size="21" />任务配置</h2>
      <button v-if="store.stage === null" class="text-action" type="button" @click="store.setDraft()">
        <RotateCcw :size="15" />重置
      </button>
      <button v-else type="button" class="text-action" @click="end">{{ store.progress === 'completed' ? '修改配置' : '退出预演' }}</button>
    </div>
    <div class="field">
      <label for="dataset">数据案例</label>
      <ElSelect id="dataset" :model-value="store.caseId" aria-label="数据案例" :disabled="store.stage !== null"
        @change="store.selectCase">
        <template #prefix><Database :size="18" color="#4972c8" /></template>
        <template #label="{ label }">{{ label }}<span class="tag">示例</span></template>
        <ElOption v-for="item in store.cases" :key="item.id" :label="item.name" :value="item.id" />
      </ElSelect>
    </div>
    <div class="field">
      <div class="card-heading">
        <label for="goal">治理目标<span class="optional">（选填）</span></label>
        <button type="button" class="text-action fill" :disabled="store.stage !== null"
          @click="store.goal = store.example"><WandSparkles :size="15" />填入示例</button>
      </div>
      <div class="textarea">
        <textarea id="goal" v-model="store.goal" placeholder="诊断数据质量，检测并标记异常，仅补全原始缺失值，最后验证结果并生成报告。"
          maxlength="500" rows="2" :readonly="store.stage !== null"></textarea>
        <span class="counter">{{ store.goal.length }} / 500</span>
      </div>
    </div>
    <div class="actions">
      <p><Info :size="15" />本地预演使用合成数据，治理目标仅作记录。</p>
      <button v-if="store.stage === null" type="button" class="secondary" @click="start(false)">分步预演</button>
      <button v-if="store.stage === null" ref="runButton" type="submit" class="primary">
        <Play :size="16" fill="currentColor" />开始数据治理
      </button>
      <button v-else type="button" class="secondary" @click="preview?.focusStep()">查看进度</button>
    </div>
  </form>
  <ProgressPanel ref="preview" @end="end" />
</template>

<style scoped>
.field { padding: 0; border: none; margin: 21px 0 0; min-width: 0; }
.field > label, .card-heading label { padding: 0; font-weight: 600; font-size: 14px; line-height: 22px; display: block; color: #253552; }
.el-select, .textarea { margin-top: 9px; }
.el-select { --el-border-radius-base: 9px; --el-border-color: #dce3ef; --el-text-color-regular: #23334d; }
.el-select :deep(.el-select__wrapper) { padding: 0 15px; min-height: 44px; gap: 10px; }
.el-select :deep(.el-select__caret) { color: #6a7894; }
.tag { display: inline-block; vertical-align: 1px; color: #647394; background: #f0f4fb; border-radius: 4px; margin-left: 10px; padding: 0 6px; font-size: 12px; line-height: 20px; }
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
.actions p { margin-right: auto; display: inline-flex; align-items: center; gap: 7px; font-size: 13px; color: var(--muted); line-height: 1.6; }
.actions button { min-width: 138px; }
@media (min-width: 881px) and (max-height: 870px) {
  .field { margin-top: 15px; }
  .el-select, .textarea { margin-top: 7px; }
  .textarea { padding-block: 8px 5px; }
  .actions { margin-top: 14px; }
}
@media (max-width: 760px) {
  .field { margin-top: 16px; }
  .actions { flex-direction: column; gap: 13px; }
  .actions p { font-size: 12px; align-self: flex-start; margin-right: 0; }
  .actions button { width: 100%; }
  .el-select, .textarea { margin-top: 7px; }
}
</style>
