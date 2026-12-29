<script setup lang="ts">
import { computed } from 'vue'
import type { DistributionRow } from '../types/diagnosis'

const props = defineProps<{ rows: DistributionRow[], fields: string[], expanded?: boolean }>()
const names = computed(() => {
  const fields = props.fields
  return fields.length && fields.every(Boolean) && props.rows.every(row => row.values.length === fields.length)
    ? fields : []
})
const total = computed(() => props.rows.every(row => row.count !== undefined)
  ? props.rows.reduce((sum, row) => sum + (row.count ?? 0), 0) : undefined)
</script>

<template>
  <details v-if="rows.length" class="joint" :open="expanded">
    <summary>联合分布 · {{ rows.length }} 个已返回组合<span v-if="total != null"> · 合计 {{ total }} 行</span></summary>
    <p>仅列出后端返回的组合。示例源行号用于在源文件中核对，不能代替原行标识。</p>
    <div class="table-wrap" tabindex="0">
      <table aria-label="联合分布">
        <thead><tr>
          <th v-for="(name, i) in names" :key="i">{{ name }}</th>
          <th v-if="!names.length">字段组合</th>
          <th>数量</th><th>示例源行号</th>
        </tr></thead>
        <tbody><tr v-for="(row,i) in rows" :key="i">
          <template v-if="names.length"><td v-for="(value,j) in row.values" :key="j">{{ value }}</td></template>
          <td v-else>{{ row.values.join('、') }}</td>
          <td>{{ row.count ?? '—' }}</td><td>{{ row.lines.join('、') || '—' }}</td>
        </tr></tbody>
      </table>
    </div>
  </details>
</template>

<style scoped>
.joint { margin: 14px 0; min-width: 0; line-height: 1.65; }
summary { color: var(--blue); font-weight: 600; cursor: pointer; }
p { color: var(--muted); font-size: 13px; margin: 6px 0 10px; }
.table-wrap { max-height: 330px; overflow: auto; }
th { position: sticky; top: 0; background: #f5f8fe; }
td, th { min-width: 80px; max-width: 270px; overflow-wrap: anywhere; white-space: normal; }
</style>
