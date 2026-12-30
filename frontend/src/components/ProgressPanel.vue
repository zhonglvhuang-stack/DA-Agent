<script setup lang="ts">
import { computed, ref } from 'vue'
import { ArrowRight, Workflow, CirclePlay } from '@lucide/vue'
import { useWorkbench } from '../stores/workbench'

import GovernanceFlow from './GovernanceFlow.vue'
import SaveStatus from './SaveStatus.vue'
import { sampleSteps } from '../utils/flow'

defineEmits<{ end: [] }>()
const store = useWorkbench()
const panel = ref<HTMLElement>()
const stages = computed(() => sampleSteps(store.stage, store.progress, store.result))
const stateLabel = computed(() => {
  if (store.stage === null) return '等待启动'
  if (store.progress === 'failed') return '预演失败'
  if (store.progress === 'completed') return '预演完成'
  if (store.progress === 'queued') return '准备中'
  return (store.busy ? '自动预演 ' : '预演 ') + (store.stage + 1) + ' / ' + stages.value.length
})
function focusStep() {
  panel.value?.focus({ preventScroll: true })
  panel.value?.scrollIntoView({ block: 'nearest' })
}
defineExpose({ focusStep })
</script>

<template>
  <section ref="panel" class="card" tabindex="-1" aria-labelledby="progress-title">
    <div class="card-heading">
      <h2 id="progress-title"><Workflow :size="21" />智能治理流程</h2>
      <span class="state" :class="{ active: store.stage !== null }" role="status">
        {{ stateLabel }}
      </span>
    </div>
    <GovernanceFlow :steps="stages" />
    <div v-if="store.stage !== null" class="steps">
      <p v-if="store.progress === 'failed'" role="alert">{{ store.error }}</p>
      <p v-else-if="store.progress === 'completed' && store.result" aria-live="polite">
        已检查 {{ store.result.table.rows.length }} 条合成记录，发现 {{ store.result.issues.length }} 项问题。
        <SaveStatus :archive="store.archive" :id="store.archive.saved || store.archive.saving" />
      </p>
      <p v-else aria-live="polite">{{ stages[store.stage].detail }}</p>
      <div v-if="store.progress === 'failed'" class="controls">
        <button class="primary" @click="store.loadResult(true)">重新预演</button>
      </div>
      <button v-else-if="store.busy" class="secondary controls" @click="$emit('end')">停止预演</button>
      <div v-else class="controls">
        <button v-if="store.stage === 0" class="secondary" @click="store.loadResult(true)">
          <CirclePlay :size="16" />自动预演
        </button>
        <button v-else-if="store.progress === 'idle'" class="secondary" @click="store.stage--">上一步</button>
        <button v-if="store.stage < stages.length - 1" class="primary" @click="store.stage++">
          下一步<ArrowRight :size="16" />
        </button>
        <template v-else>
          <button class="secondary" @click="$emit('end')">结束预演</button>
          <RouterLink v-if="store.progress === 'completed'" class="inline-link" to="/diagnosis?tab=anomalies">查看异常数据</RouterLink>
          <RouterLink v-if="store.progress === 'completed'" class="inline-link" to="/reports">查看治理报告</RouterLink>
          <RouterLink class="primary" to="/diagnosis">查看示例结果<ArrowRight :size="16" /></RouterLink>
        </template>
      </div>
    </div>
  </section>
</template>

<style scoped>
section { outline: none; }
.state { display: flex; gap: 7px; align-items: center; background: #f2f5f9; color: #667691; border-radius: 20px; padding: 5px 11px; font-size: 12px; line-height: 16px; }
.state::before { content: ''; width: 6px; height: 6px; border-radius: 50%; background: currentColor; }
.state.active { background: #eaf1ff; color: var(--blue); }
.steps { margin-top: 20px; padding-top: 18px; border-top: 1px solid var(--line); display: flex; align-items: center; gap: 20px; }
.steps p { line-height: 1.8; overflow-wrap: anywhere; }
.controls { display: flex; align-items: center; margin-left: auto; gap: 10px; flex-shrink: 0; }
[role=alert] { color: #ac392e; }
@media (max-width: 1100px) {
  .steps { flex-direction: column; align-items: stretch; gap: 12px; }
  .controls { flex-wrap: wrap; justify-content: flex-end; }
  .controls .primary, .controls .secondary { padding: 0 12px; font-size: 14px; }
}
@media (max-width: 760px) {
  .state { padding: 4px 8px; }
}
</style>
