<script setup lang="ts">
import { computed, onUnmounted, ref } from 'vue'
import { Download, FileText } from '@lucide/vue'
import { client } from '../api/client'
import { messageOf } from '../api/governance'
import type { Result } from '../types/governance'
import { reportText } from '../utils/report'
import { sampleSteps } from '../utils/flow'
import GovernanceSummary from '../components/GovernanceSummary.vue'

const props = defineProps<{ result: Result, tab: number, resultId: string }>()
const preview = computed(() => reportText(props.result))
const downloading = ref(false)
const error = ref('')
const controller = new AbortController()
onUnmounted(() => controller.abort())

async function download() {
  if (downloading.value) return
  downloading.value = true
  error.value = ''
  try {
    const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(10000)])
    const file = await client.downloadReport(props.resultId, signal)
    signal.throwIfAborted()
    if (file.text !== preview.value) throw new Error('报告与当前预览不符，请重新加载。')
    const url = URL.createObjectURL(new Blob([file.text], { type: 'text/plain;charset=utf-8' }))
    try {
      const link = document.createElement('a')
      link.href = url
      link.download = file.filename
      link.click()
    } finally {
      setTimeout(() => URL.revokeObjectURL(url), 1000)
    }
  } catch (cause) {
    if (!controller.signal.aborted) error.value = messageOf(cause)
  } finally {
    downloading.value = false
  }
}
</script>

<template>
  <template v-if="tab === 0">
    <GovernanceSummary v-if="result.input" :steps="sampleSteps(4, 'completed', result)" :goal="result.input.goal" sample />
    <pre>{{ preview }}</pre>
  </template>
  <template v-else>
    <div class="download">
      <FileText :size="30" />
      <div><h3>{{ result.name }} · 示例报告</h3><p class="note">纯文本 TXT · UTF-8 · 本地生成</p></div>
      <button class="primary" :disabled="downloading" @click="download"><Download :size="17" />下载示例报告</button>
    </div>
    <p v-if="error" role="alert">{{ error }}</p>
    <p class="callout">文件包含当前预览的全部内容，包括合成数据的行号和评测指标。分享前请核对预览中的自填目标。</p>
  </template>
</template>

<style scoped>
pre { font: inherit; font-variant-numeric: tabular-nums; white-space: pre-wrap; overflow-wrap: anywhere; margin: 0; line-height: 1.9; }
pre::first-line { font-size: 18px; font-weight: 650; line-height: 2.5; }
.download { display: flex; gap: 16px; flex-wrap: wrap; align-items: center; padding: 10px 0 20px; }
.download > svg { color: var(--blue); }
.download button { margin-left: auto; }
[role=alert] { color: #ae352e; }
@media (max-width: 600px) { .download button { width: 100%; } }
</style>
