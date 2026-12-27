<script setup lang="ts">
import { ref, watch } from 'vue'
import { Activity, ArrowRight, CirclePause, Copy, RefreshCw, Search } from '@lucide/vue'
import { states } from '../api/tasks'
import { useTasks } from '../stores/tasks'
import { useConnection } from '../stores/connection'

const tasks = useTasks()
const connection = useConnection()
const entry = ref('')
const panel = ref<HTMLElement>()
const copyHint = ref('')
watch(() => tasks.current?.id, () => { copyHint.value = '' })
async function copyId(id: string) {
  try {
    await navigator.clipboard.writeText(id)
    if (tasks.current?.id === id) copyHint.value = '任务编号已复制'
  } catch {
    if (tasks.current?.id === id) copyHint.value = '请选中任务编号手动复制'
  }
}
defineExpose({ focus: () => panel.value?.focus() })
</script>

<template>
  <section ref="panel" tabindex="-1" class="card job" aria-labelledby="job-title">
    <div class="line between">
      <h2 id="job-title"><Activity :size="21" />任务进度</h2>
      <button v-if="tasks.polling" class="link" @click="tasks.pause()">
        <CirclePause :size="16" />暂停查询
      </button>
      <button v-else-if="tasks.current" class="link" :disabled="tasks.busy" @click="tasks.recover(tasks.current.id)">
        <RefreshCw :size="15" />{{ tasks.paused ? '继续查询' : '重新查询' }}
      </button>
    </div>
    <div aria-live="polite">
      <p v-if="connection.sending" class="message">正在提交，请等待后端返回任务编号…</p>
      <p v-else-if="!tasks.current && !tasks.error" class="muted status-line">提交后将自动查询进度。已有任务可直接按编号查询。</p>
      <template v-if="tasks.current && !connection.sending">
        <div class="line status-line">
          <span class="badge" :class="{ ok: tasks.state === 'complete', bad: tasks.state === 'failed', warn: tasks.state === 'review' }">
            {{ tasks.state ? states[tasks.state] : tasks.polling ? '查询中' : '等待查询' }}
          </span>
          <b>{{ tasks.current.title }}</b>
          <span class="muted">任务编号 <span class="mono">{{ tasks.current.id }}</span></span>
          <button class="link" @click="copyId(tasks.current.id)"><Copy :size="14" />复制编号</button>
          <span v-if="copyHint" class="muted">{{ copyHint }}</span>
        </div>
        <div v-if="tasks.progress" class="line status-line muted">
          <span v-if="tasks.progress.status">状态 {{ tasks.progress.status }}</span>
          <span v-if="tasks.progress.stage">阶段 {{ tasks.progress.stage }}</span>
          <span v-if="tasks.progress.source">来源 {{ tasks.progress.source }}</span>
        </div>
        <p v-if="tasks.progress?.message" class="muted status-line">{{ tasks.progress.message }}</p>
        <p v-if="tasks.paused" class="message">已暂停查询。后端任务不会因此取消，可按原编号继续。</p>
        <p v-else-if="tasks.state === 'review'" class="message warn">结果待复核，报告可能仅包含诊断说明。</p>
        <p v-else-if="tasks.state === 'failed'" class="message bad">后端任务未成功，请核对任务信息和配置后再决定是否重新提交。</p>
        <div v-if="tasks.result || tasks.canReport" class="line spaced">
          <RouterLink v-if="tasks.result" class="link" to="/diagnosis">查看任务结果 <ArrowRight :size="15" /></RouterLink>
          <RouterLink v-if="tasks.canReport" class="link" to="/reports">查看报告 <ArrowRight :size="15" /></RouterLink>
        </div>
      </template>
    </div>
    <div v-if="tasks.error || tasks.uncertain" role="alert" class="message bad">
      {{ tasks.error }}
      <template v-if="tasks.uncertain">
        提交是否成功尚未确认，请先核对后端记录，避免重复提交。
        <button @click="tasks.uncertain = false; tasks.error = ''">已核对，允许再次提交</button>
      </template>
    </div>
    <details class="spaced">
      <summary>按任务编号查询</summary>
      <form class="lookup" @submit.prevent="tasks.recover(entry)">
        <input v-model="entry" class="control" aria-label="任务编号" placeholder="输入你有权查看的任务编号" :disabled="tasks.busy" required>
        <button class="secondary" :disabled="tasks.busy || !entry.trim()"><Search :size="16" />查询</button>
      </form>
      <p class="muted">刷新后需重新输入编号。下方仅保留本页提交的最近 10 个任务。</p>
      <button v-for="job in tasks.history" :key="job.id" class="entry" :disabled="tasks.busy" @click="tasks.recover(job.id)">
        <b>{{ job.title }}</b><span>{{ job.id }}</span>
      </button>
    </details>
  </section>
</template>

<style scoped>
.job:focus { outline: none; }
.status-line { margin-top: 12px; }
.lookup { margin: 12px 0 8px; display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 10px; }
.entry { text-align: left; display: flex; flex-wrap: wrap; width: 100%; gap: 10px; justify-content: space-between; color: #3b5379; padding: 13px 0; border-bottom: 1px solid var(--line); }
.entry:hover { color: var(--blue); }
</style>
