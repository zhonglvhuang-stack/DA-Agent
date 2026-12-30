<script setup lang="ts">
import { computed } from 'vue'
import { useTasks } from '../stores/tasks'

const tasks = useTasks()
const warnings = computed(() => tasks.completion?.warnings ?? [])
</script>

<template>
  <details v-if="warnings.length" class="message warn" aria-label="补全值复核">
    <summary>有 {{ warnings.length }} 个补全值不符合业务规则，请人工复核</summary>
    <p>后端已验证表格结构和原值保留情况。以下为前端额外核查，原始文件和后端报告均未改写。</p>
    <div class="table-wrap">
      <table aria-label="需复核的补全值">
        <thead><tr><th>源行号</th><th>字段</th><th>预测值</th><th>复核原因</th></tr></thead>
        <tbody>
          <tr v-for="cell in warnings" :key="cell.line + ':' + cell.field">
            <td>{{ cell.line }}</td><td>{{ cell.field }}</td><td>{{ cell.value.toFixed(4) }}</td><td>{{ cell.reason }}</td>
          </tr>
        </tbody>
      </table>
    </div>
  </details>
</template>

<style scoped>
.message.warn summary { color: inherit; }
p { margin: 8px 0; }
.table-wrap { max-width: 100%; overflow-x: auto; }
table { width: 100%; border-collapse: collapse; font-variant-numeric: tabular-nums; }
th, td { white-space: nowrap; padding: 6px 10px; text-align: left; border-bottom: 1px solid #f0dfbf; }
th:nth-child(3), td:nth-child(3) { text-align: right; }
@media (max-width: 650px) {
  th, td { padding: 6px 4px; font-size: 12px; }
}
</style>
