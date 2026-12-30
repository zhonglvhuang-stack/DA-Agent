<script setup lang="ts">
import { CheckCircle2 } from '@lucide/vue'
import { exportResult, type ResultHistory } from '../utils/resultHistory'
defineProps<{ archive: ResultHistory, id?: string }>()
</script>

<template>
  <span v-if="archive.saving && archive.saving === id" class="saving" role="status">正在保存到本机…</span>
  <span v-else-if="id && archive.saved === id" class="saved"><CheckCircle2 :size="14" />已保存到历史结果</span>
  <div v-if="archive.unsaved" class="unsaved" role="alert">
    「{{ archive.unsaved.name }}」未能保存到浏览器。请检查可用空间和站点存储权限。
    <button @click="archive.save(archive.unsaved)">重试保存</button>
    <button @click="exportResult(archive.unsaved)">导出 JSON</button>
  </div>
</template>

<style scoped>
.saved, .saving { display: inline-flex; align-items: center; gap: 4px; color: #08725c; font-size: 13px; }
.unsaved { padding: 10px; background: #fff6e5; color: #854f0c; border-radius: 8px; font-size: 13px; }
.unsaved button { text-decoration: underline; margin: 4px; }
</style>
