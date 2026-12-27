<script setup lang="ts">
import { computed, ref } from 'vue'
import { ArrowRight, Check, Database, ScanSearch, Cpu, BadgeCheck, Workflow } from '@lucide/vue'
import { useWorkbench } from '../stores/workbench'

defineEmits<{ end: [] }>()
const store = useWorkbench()
const panel = ref<HTMLElement>()
const stages = computed(() => [
  { label: '数据读取', icon: Database, detail: '读取「' + store.dataset + '」。检查字段类型、数据量与可用性。' },
  { label: '智能诊断', icon: ScanSearch, detail: '按治理目标定位需要检查的记录。' + (store.goal.trim() || store.selection.example) },
  { label: '算法执行', icon: Cpu, detail: '执行「' + store.selection.name + '」方案，记录算法参数与处理过程。' },
  { label: '结果验证', icon: BadgeCheck, detail: '核对治理前后的质量指标，汇总待复查的记录。本次预演不生成真实结果。' },
])

function focusStep() {
  panel.value?.focus({ preventScroll: true })
  panel.value?.scrollIntoView({ block: 'nearest' })
}
defineExpose({ focusStep })
</script>

<template>
  <section ref="panel" class="card" tabindex="-1" aria-labelledby="progress-title">
    <div class="card-heading">
      <h2 id="progress-title"><Workflow :size="21" />智能体执行进度</h2>
      <span class="state" :class="{ active: store.stage !== null }" role="status">
        {{ store.stage === null ? '等待启动' : '预演 ' + (store.stage + 1) + ' / ' + stages.length }}
      </span>
    </div>
    <ol>
      <li v-for="(stage, index) in stages" :key="stage.label"
        :class="{ done: store.stage !== null && store.stage > index }"
        :aria-current="store.stage === index ? 'step' : undefined">
        <span class="node">
          <Check v-if="store.stage !== null && store.stage > index" :size="20" />
          <component :is="stage.icon" v-else :size="21" />
        </span>
        {{ stage.label }}
      </li>
    </ol>
    <div v-if="store.stage !== null" class="steps">
      <p aria-live="polite">{{ stages[store.stage].detail }}</p>
      <div class="controls">
        <button v-if="store.stage > 0" class="secondary" @click="store.stage--">上一步</button>
        <button v-if="store.stage < stages.length - 1" class="primary" @click="store.stage++">
          下一步<ArrowRight :size="16" />
        </button>
        <button v-else class="primary" @click="$emit('end')">结束预演</button>
      </div>
    </div>
  </section>
</template>

<style scoped>
section { outline: none; }
.state { display: flex; gap: 7px; align-items: center; background: #f2f5f9; color: #667691; border-radius: 20px; padding: 5px 11px; font-size: 12px; line-height: 16px; }
.state::before { content: ''; width: 6px; height: 6px; border-radius: 50%; background: currentColor; }
.state.active { background: #eaf1ff; color: var(--blue); }
ol { display: grid; grid-template-columns: repeat(4,1fr); margin: 22px 0 0; padding: 0; }
li { position: relative; display: flex; align-items: center; flex-direction: column; gap: 10px; color: #66758e; line-height: 1.5; }
li:not(:last-child)::after {
  content: ''; position: absolute; top: 22px; left: calc(50% + 36px); width: calc(100% - 72px); height: 1px;
  background: repeating-linear-gradient(90deg, #c4cfe0 0 6px, transparent 6px 10px);
}
.node { width: 44px; height: 44px; display: grid; place-items: center; color: #8494b1; background: #f4f7fc; border: 1px solid #e4eaf4; border-radius: 50%; }
[aria-current], .done { color: var(--blue); }
[aria-current] .node { background: var(--blue); border-color: transparent; color: white; box-shadow: 0 0 0 5px #e9f0ff; }
.done .node { color: var(--blue); background: #e9f0ff; border-color: transparent; }
li.done::after { background: #83aaff; }
.steps { margin-top: 20px; padding-top: 18px; border-top: 1px solid var(--line); display: flex; align-items: center; gap: 20px; }
.steps p { line-height: 1.8; overflow-wrap: anywhere; }
.controls { display: flex; margin-left: auto; gap: 10px; flex-shrink: 0; }
@media (min-width: 881px) and (max-height: 870px) {
  ol { margin-top: 14px; }
  li { flex-direction: row; justify-content: center; }
  .node { width: 36px; height: 36px; }
  li:not(:last-child)::after { top: 18px; left: calc(50% + 62px); width: calc(100% - 124px); }
}
@media (max-width: 760px) {
  .steps { flex-direction: column; align-items: stretch; gap: 12px; }
  li { font-size: 12px; }
  .node { width: 35px; height: 35px; }
  li:not(:last-child)::after { top: 17px; left: calc(50% + 22px); width: calc(100% - 44px); }
  .state { padding: 4px 8px; }
  .controls button { padding: 0 16px; }
}
</style>
