<script setup lang="ts">
import { onBeforeUnmount, ref } from 'vue'
import { Download, Eye } from '@lucide/vue'
import { report } from '../api/tasks'
import { explain } from '../api/http'

const props = defineProps<{ id: string, review: boolean }>()
const controller = new AbortController()
const pending = ref(false)
const error = ref('')
const preview = ref('')
onBeforeUnmount(() => controller.abort())

async function read(format: 'json' | 'md', view = false) {
  if (pending.value) return
  pending.value = true
  error.value = ''
  const signal = controller.signal
  try {
    const file = await report(props.id, format, signal)
    signal.throwIfAborted()
    if (view) {
      const content = await file.text()
      signal.throwIfAborted()
      preview.value = content
      return
    }
    const resource = URL.createObjectURL(file)
    try {
      const link = document.createElement('a')
      link.href = resource
      const stem = props.id.replace(/[^a-zA-Z0-9._-]/g, '_').slice(0, 100)
      link.download = 'DA-Agent-' + stem + (props.review ? '-review' : '') + '.' + format
      link.click()
    } finally {
      setTimeout(() => URL.revokeObjectURL(resource), 1500)
    }
  } catch (cause) {
    if (!signal.aborted) error.value = explain(cause)
  } finally {
    pending.value = false
  }
}
</script>

<template>
  <div class="spaced">
    <h3>{{ review ? '待复核诊断说明' : '任务报告' }}</h3>
    <p class="muted">报告来自后端。下载前请核对任务编号及复核状态，分享前检查是否含有敏感数据。</p>
    <div class="line spaced">
      <button class="secondary" :disabled="pending" @click="read('md', true)"><Eye :size="16" />预览 Markdown</button>
      <button class="primary" :disabled="pending" @click="read('json')"><Download :size="16" />下载 JSON</button>
      <button class="secondary" :disabled="pending" @click="read('md')"><Download :size="16" />下载 Markdown</button>
    </div>
    <p v-if="pending" role="status" class="message">正在获取报告…</p>
    <p v-if="error" role="alert" class="message bad">{{ error }}</p>
    <pre v-if="preview">{{ preview }}</pre>
  </div>
</template>

<style scoped>
h3 { font-size: 16px; margin-bottom: 8px; }
pre { max-height: 65vh; overflow: auto; font: inherit; white-space: pre-wrap; line-height: 1.8; margin: 20px 0 0; border-top: 1px solid var(--line); padding: 17px 0 0; }
@media (max-width: 650px) {
  button { width: 100%; }
}
</style>
