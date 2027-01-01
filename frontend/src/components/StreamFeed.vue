<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { Activity, ListChecks, PlayCircle, ShieldCheck, FileCheck, Lightbulb, ArrowDown, LoaderCircle } from '@lucide/vue'
import type { Message } from '../api/stream'
import { useTasks } from '../stores/tasks'
import { publicText, hasDetectionScore, taskLayers } from '../utils/taskResults'
import { object } from '../utils/json'
import { reviewPlan, splitDetection } from '../utils/reviewCounts'
import TaskReport from './TaskReport.vue'
import MessageData from './MessageData.vue'

const props = defineProps<{ onlyReport?: boolean }>()
const tasks = useTasks()
const visible = computed(() => props.onlyReport ? tasks.cards.slice(-1) : tasks.cards)
const panel = ref<HTMLElement>()
const following = ref(true)
const icons = { analysis: Activity, plan: ListChecks, execution: PlayCircle, verification: ShieldCheck,
  conclusion: Lightbulb, report: FileCheck }
const statuses = { running: '进行中', completed: '已完成', rejected: '未通过', failed: '失败', needs_review: '待复核' }
const channelText = { connecting: '连接任务流…', live: '实时接收中', retry: '正在重连', fallback: '已切换到进度查询', ended: '接收结束' }
const restricted = computed(() => tasks.state === 'review' || tasks.state === 'failed')
const verifiedCard = computed(() => {
  if (tasks.state !== 'complete' || !tasks.result) return
  const card = tasks.cards.filter(c => c.stage === 'verification').at(-1)
  const call = tasks.cards.filter(c => c.stage === 'execution').at(-1)
  if (card?.status === 'completed' && card.data.passed === true &&
    call && call.index < card.index && call.round === card.round) return card.id
})
// Only the final verified round may use the full, source-checked result.
const splitPlan = computed(() => {
  if (!verifiedCard.value || !tasks.result ||
    tasks.cards.filter(c => c.stage === 'execution').at(-1)?.data.tool !== 'run_anomaly') return
  const layers = taskLayers(tasks.result)
  const result = layers.find(splitDetection)
  if (result) return reviewPlan(result, layers.map(v => v.profile ?? v.data_profile).find(object))
})
function hidden(card: Message) {
  return restricted.value && (card.stage === 'execution' || card.stage === 'plan' || card.stage === 'conclusion')
}
function plain(value: string) {
  if (hasDetectionScore(value) && !tasks.progress?.truth) return ''
  return publicText(value)
}
function status(card: Message) {
  if (tasks.paused && card.status === 'running') return '已暂停'
  if (card.status === 'running' && !tasks.polling) return '未完成'
  if (card.status !== 'completed') return statuses[card.status]
  if (card.stage === 'execution' || card.stage === 'verification') {
    const check = tasks.cards.find(c => c.stage === 'verification' && c.round === card.round)
    if (check?.data.passed === false || check?.status === 'rejected') return '验证未通过'
    if (check?.data.passed === true && check.status === 'completed' && !restricted.value) return '验证通过'
    if (card.stage === 'execution') return '已执行，待验证'
  }
  return '已完成'
}
function scroll() {
  const el = panel.value
  if (el) following.value = el.scrollHeight - el.clientHeight - el.scrollTop < 32
}
function bottom() {
  const el = panel.value
  if (el) el.scrollTop = el.scrollHeight
}
watch(() => [tasks.cards, tasks.canReport, tasks.state], async () => {
  if (following.value) { await nextTick(); bottom() }
}, { deep: true, flush: 'pre' })
</script>

<template>
  <section v-if="tasks.current && tasks.channel" class="feed" aria-label="治理消息">
    <div v-if="!onlyReport" class="line between">
      <h3>治理过程</h3>
      <span class="muted" role="status">{{ tasks.paused ? '订阅已暂停' : channelText[tasks.channel] }}</span>
      <button v-if="!following" class="link" @click="bottom"><ArrowDown :size="14" />回到最新消息</button>
    </div>
    <div v-if="tasks.cards.length" ref="panel" class="messages" tabindex="0" aria-label="执行消息列表" @scroll="scroll">
      <article v-for="(card, index) in visible" :key="card.id" :data-stage="card.stage" :data-state="card.status">
        <div class="line">
          <span class="glyph"><component :is="icons[card.stage]" :size="18" /></span>
          <h4>{{ plain(card.title) }}</h4>
          <span v-if="card.round > 0" class="muted">第 {{ card.round }} 轮</span>
          <span class="badge" :class="{ ok: ['已完成', '验证通过'].includes(status(card)),
            warn: /待/.test(status(card)), bad: /未通过|失败/.test(status(card)) }">
            <LoaderCircle v-if="card.status === 'running' && tasks.polling" class="spin" :size="14" />{{ status(card) }}
          </span>
        </div>
        <div class="content">
          <template v-if="!hidden(card)">
            <MessageData :card="card" :restricted="restricted" :truth="tasks.progress?.truth === true"
              :verified="card.id === verifiedCard" :split-plan="card.id === verifiedCard ? splitPlan : undefined" />
            <div v-if="plain(card.text)" class="reading"><b>详细解读</b><p>{{ plain(card.text) }}</p></div>
          </template>
          <p v-else class="muted">结果未通过完整验证，已隐藏处理明细。</p>
          <p v-if="card.stage === 'report' && card.data.kind === 'review'" class="message warn">待人工复核 · 诊断说明</p>
          <TaskReport v-if="card.stage === 'report' && index === visible.length - 1 && tasks.canReport && tasks.downloads"
            :mode="tasks.progress?.mode" :controlled="tasks.progress?.controlled"
            :id="tasks.current.id" :case-id="tasks.current.caseId" :dataset-id="tasks.current.datasetId"
            :sheet-index="tasks.current.sheetIndex" :review="tasks.state === 'review' || card.data.kind === 'review'"
            :truth="tasks.progress?.truth" :downloads="tasks.downloads" />
        </div>
      </article>
    </div>
    <p v-else-if="tasks.channel === 'live' && tasks.polling" class="muted">等待任务消息与来源核对。</p>
  </section>
</template>

<style scoped>
.feed { border-top: 1px solid var(--line); padding-top: 17px; margin-top: 18px; }
.feed > .line { justify-content: flex-start; }
.feed h3 { font-size: 16px; }
.feed button { margin-left: auto; }
.messages { overflow-y: auto; max-height: min(72vh, 820px); padding-right: 5px; margin-top: 15px; overflow-anchor: none; }
article { padding: 17px 19px; border: 1px solid #dfe7f5; border-radius: 12px; }
article + article { margin-top: 14px; }
article[data-state=running] { border-color: #91b5fe; background: #f9fbff; }
.glyph { background: #edf4ff; color: var(--blue); width: 32px; height: 32px; border-radius: 9px; display: grid; place-items: center; }
h4 { margin: 0; font-size: 15px; color: #193353; }
.badge { margin-left: auto; }
.content { margin-left: 44px; }
.reading { margin-top: 14px; color: #455b78; background: #f6f9fd; border-radius: 8px; padding: 12px 15px; }
.reading b { font-size: 13px; color: #365785; }
.reading p { white-space: pre-wrap; line-height: 1.8; font-size: 14px; margin-top: 5px; }
.spin { animation: spin 1.2s linear infinite; }
@keyframes spin { to { transform: rotate(360deg); } }
@media (max-width: 650px) { article { padding: 12px; } .content { margin-left: 0; } article .line { gap: 7px; } }
</style>
