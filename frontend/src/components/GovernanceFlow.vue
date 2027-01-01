<script setup lang="ts">
import { ref } from 'vue'
import { ScanSearch, ChartScatter, Puzzle, BadgeCheck, FileText, Check, ChevronRight } from '@lucide/vue'
import { stageNames } from '../types/governance'
import type { FlowStep } from '../utils/flow'

defineProps<{ steps: FlowStep[] }>()
const icons = [ScanSearch, ChartScatter, Puzzle, BadgeCheck, FileText]
const selected = ref<number>()
</script>

<template>
  <div class="flow">
    <ol aria-label="智能治理流程">
      <li v-for="(step, i) in steps" :key="i" :class="step.state">
        <button type="button" :class="{ graded: step.checks }" :aria-expanded="selected === i" :aria-current="step.state === 'running' ? 'step' : undefined"
          @click="selected = selected === i ? undefined : i">
          <span class="mark"><Check v-if="step.state === 'done'" :size="20" /><component v-else :is="icons[i]" :size="20" /></span>
          <span><strong>{{ stageNames[i] }}</strong><small>{{ step.label }}</small>
            <span v-if="step.checks" class="summary breakdown" :title="step.summary">
              <span>总行数</span><b>{{ step.checks.total }}</b>
              <span>{{ step.checks.split ? '仅缺失' : '待核查' }}</span><b>{{ step.checks.split?.missingOnly ?? step.checks.review }}</b>
              <span>{{ step.checks.split ? '预测异常' : '优先核查' }}</span><b>{{ step.checks.high }}</b>
              <span>{{ step.checks.split ? '普通复核' : '普通核查' }}</span><b>{{ step.checks.ordinary }}</b>
              <template v-if="step.checks.split"><span>未标记</span><b>{{ step.checks.split.unflagged }}</b></template>
            </span>
            <span v-else-if="step.summary" class="summary">{{ step.summary }}</span>
          </span>
        </button>
        <ChevronRight v-if="i < steps.length - 1" class="arrow" :size="17" />
      </li>
    </ol>
    <p v-if="selected !== undefined && steps[selected]" class="detail">
      {{ steps[selected].detail }}
      <RouterLink v-if="steps[selected].to" class="inline-link" :to="steps[selected].to!">
        {{ selected === 4 ? '打开治理报告' : selected === 3 ? '查看验证记录' : '查看' + stageNames[selected] + '结果' }}
      </RouterLink>
    </p>
  </div>
</template>

<style scoped>
.flow { margin-top: 18px; }
ol { display: grid; grid-template-columns: repeat(5,minmax(0,1fr)); padding: 0; margin: 0; gap: 22px; }
li { list-style: none; position: relative; --accent: #647798; --wash: #edf2fa; }
button { display: flex; width: 100%; min-height:76px;height:100%;padding: 12px 6px; gap: 8px; overflow-wrap:anywhere; align-items: center; justify-content: center; border: 1px solid #e2e9f5; border-radius: 12px; text-align: left; background: #fafcff; }
button:hover, button[aria-expanded=true] { border-color: #92b7ff; background: #f3f7ff; }
.mark { display: grid; place-items: center; width: 38px; height: 38px; border-radius: 12px; background: var(--wash); color: var(--accent); }
strong, small { display: block; }
strong { color: #203756; font-size: 14px; font-weight: 600; }
small { font-size: 12px; margin-top: 3px; color: var(--accent); }
.summary { display:block; margin-top:4px; font-size:12px; line-height:1.5; color:#566986; }
.breakdown { display:grid; grid-template-columns:auto auto; column-gap:8px; line-height:1.45; font-variant-numeric:tabular-nums; }
.breakdown b { text-align:right; color:#203756; }
.breakdown b:nth-of-type(2) { color:#245bc5; }
.breakdown b:nth-of-type(3) { color:#b52e47; }
.breakdown b:last-child { color:#99560c; }
@media(max-width:350px), (min-width:971px) and (max-width:1070px) {
  .graded .mark { display:none; }
}
.mark { flex-shrink:0 }
button:focus-visible { outline:2px solid var(--blue);outline-offset:2px }
.arrow { position: absolute; top: calc(50% - 9px); right: -20px; color: #9bafcc; }
.running { --accent: #235edb; --wash: #dae9ff; }
.running button { border-color: #84abff; background: #f2f7ff; }
.done { --accent: #087968; --wash: #dff6f1; }
.warn { --accent: #a9580a; --wash: #ffedd4; }
.error { --accent: #b23144; --wash: #ffe6eb; }
.detail { margin-top: 12px; background: #f4f8ff; padding: 12px 16px; border-radius: 9px; color: #455d80; line-height: 1.75; overflow-wrap: anywhere; }
@media(max-width:1250px) { ol {gap:14px} button {padding-inline:5px;gap:6px} .mark {width:28px;height:32px} .arrow {right:-15px} }
@media(max-width:970px) { ol {grid-template-columns:repeat(2,minmax(0,1fr));gap:10px} li:last-child {grid-column:1/-1} .arrow {display:none} button {padding:10px 4px} strong {font-size:13px} }
</style>
