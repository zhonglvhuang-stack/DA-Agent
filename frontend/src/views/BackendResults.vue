<script setup lang="ts">
import { computed } from 'vue'
import { ArrowLeft, ClipboardList, RefreshCw } from '@lucide/vue'
import { states } from '../api/tasks'
import { useTasks } from '../stores/tasks'
import { taskSections } from '../utils/taskSections'
import PageHeading from '../components/PageHeading.vue'
import TaskReport from '../components/TaskReport.vue'
import TaskResultBlock from '../components/TaskResultBlock.vue'
import type { sections } from '../router'

const props = defineProps<{ section: typeof sections[number] }>()
const tasks = useTasks()
const blocks = computed(() => taskSections(tasks.result, props.section.path, tasks.state))
</script>

<template>
  <PageHeading :title="section.title" description="仅展示当前后端任务返回的内容。" />
  <section class="card">
    <div class="line between">
      <h2><ClipboardList :size="20" />当前任务</h2>
      <RouterLink to="/" class="link"><ArrowLeft :size="15" />返回工作台</RouterLink>
    </div>
    <div v-if="!tasks.current" class="feedback">
      <p>尚未选择后端任务。请在工作台提交任务，或输入已有的任务编号。</p>
      <RouterLink to="/" class="primary">前往工作台</RouterLink>
    </div>
    <template v-else>
      <div class="line spaced">
        <span v-if="tasks.state" class="badge" :class="{ ok: tasks.state === 'complete', warn: tasks.state === 'review', bad: tasks.state === 'failed' }">
          {{ states[tasks.state] }}
        </span>
        <b>{{ tasks.current.title }}</b>
        <span class="muted">编号 <span class="mono">{{ tasks.current.id }}</span></span>
        <button class="link" :disabled="tasks.busy" @click="tasks.recover(tasks.current.id)">
          <RefreshCw :size="14" />{{ tasks.paused ? '继续查询' : '重新查询' }}
        </button>
      </div>
      <p v-if="tasks.progress?.message" class="muted spaced">{{ tasks.progress.message }}</p>
      <p v-if="tasks.error" role="alert" class="message bad">{{ tasks.error }}</p>
      <p v-if="tasks.polling" role="status" class="message">正在查询任务状态和结果…</p>
      <p v-else-if="tasks.paused" class="message">查询已暂停，后端任务没有被取消。</p>
      <p v-if="tasks.state === 'review'" class="message warn">待复核。只展示任务说明，报告可能仅包含诊断说明。</p>
      <p v-else-if="tasks.state === 'failed'" class="message bad">任务未成功，不能将未验证的输出作为治理结果。</p>
      <template v-if="!tasks.busy && !tasks.paused">
        <TaskReport v-if="section.path === '/reports' && tasks.canReport"
          :key="tasks.current.id" :id="tasks.current.id" :review="tasks.state === 'review'" />
        <TaskResultBlock v-for="block in blocks" :key="tasks.current.id + block.key" :value="block.value" :title="block.title" />
        <p v-if="tasks.result && !blocks.length && tasks.state === 'complete' && section.path !== '/reports'" class="message">
          本次结果中没有可识别的「{{ section.title }}」数据。
          <RouterLink to="/reports">查看后端报告</RouterLink>
        </p>
        <details v-if="tasks.state === 'complete' && tasks.result && section.path === '/diagnosis'" class="spaced">
          <summary>查看任务结果字段</summary>
          <pre>{{ JSON.stringify(tasks.result, null, 2) }}</pre>
        </details>
      </template>
    </template>
  </section>
</template>

<style scoped>
pre { font: 13px/1.75 Consolas, monospace; max-height: 480px; white-space: pre-wrap; overflow: auto; padding: 16px; background: #f6f9fe; border-radius: 10px; }
</style>
