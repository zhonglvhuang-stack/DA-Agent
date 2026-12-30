<script setup lang="ts">
import { stageNames } from '../types/governance'
import type { FlowStep } from '../utils/flow'
import { ClipboardCheck } from '@lucide/vue'

defineProps<{ steps: FlowStep[], sample?: boolean, goal?: string }>()
</script>

<template>
  <section class="recap" aria-label="综合治理摘要">
    <h3><ClipboardCheck :size="18" />综合治理摘要</h3>
    <p v-if="goal">治理目标 · {{ goal }}</p>
    <ol>
      <li v-for="(step,i) in steps" :key="stageNames[i]">
        <strong>{{ stageNames[i] }}</strong>
        <span :class="step.state">{{ step.label }}</span>
        <div><b v-if="step.summary">{{ step.summary }}</b>{{ step.detail }}</div>
      </li>
    </ol>
    <p>{{ sample ? '离线预演使用合成案例，评测仅适用于当前样例。' : '按当前任务的实际记录汇总。未返回的阶段无法确认执行，下载保留后端报告原文。' }}</p>
  </section>
</template>

<style scoped>
.recap { margin:20px 0; font-size:14px; line-height:1.7; color:#526788; overflow-wrap:anywhere }
h3 { display:flex; align-items:center; gap:8px; font-size:16px; color:#203756; margin:0 0 10px }
h3 svg { color:var(--blue) }
ol { padding:0; margin:12px 0 8px; list-style:none; border:1px solid #dfe8f5; border-radius:12px; overflow:hidden }
li { display:grid; grid-template-columns:80px 116px minmax(0,1fr); align-items:center; gap:12px; padding:12px 16px }
li+li { border-top:1px solid #e8eef7 }
strong,b { color:#243e65 }
b { margin-right:12px }
span { justify-self:start; background:#f0f4fa; font-size:13px; border-radius:6px; padding:2px 8px }
.done { background:#e3f6f0; color:#087561 }
.warn { background:#fff2de; color:#94510e }
.error { background:#ffe6eb; color:#a82d41 }
p:last-child { font-size:13px }
@media (max-width:700px) {
  li { grid-template-columns:1fr auto; gap:4px 10px; padding:12px }
  li div { grid-column:1/-1; font-size:13px }
}
</style>
