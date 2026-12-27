<script setup lang="ts">
import { computed, ref } from 'vue'
import { ChevronLeft, ChevronRight } from '@lucide/vue'
import { object, type JsonObject } from '../api/http'

const props = defineProps<{ value: unknown, title: string }>()
const page = ref(0)
const size = 10
const rows = computed<JsonObject[]>(() => Array.isArray(props.value) && props.value.every(object) ? props.value : [])
const visible = computed(() => rows.value.slice(size * page.value, size * page.value + size))
const columns = computed(() => [...new Set(visible.value.flatMap(item => Object.keys(item)))])
function text(value: unknown) {
  if (value === null || value === undefined) return '—'
  if (typeof value === 'boolean') return value ? '是' : '否'
  return typeof value === 'object' ? JSON.stringify(value, null, 2) : String(value)
}
</script>

<template>
  <article class="block result-body">
    <h3>{{ title }}</h3>
    <template v-if="rows.length && columns.length">
      <div class="table-wrap">
        <table :aria-label="title">
          <thead><tr><th v-for="col in columns" :key="col">{{ col }}</th></tr></thead>
          <tbody>
            <tr v-for="(row, index) in visible" :key="index">
              <td v-for="col in columns" :key="col">{{ text(Object.hasOwn(row, col) ? row[col] : null) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <div v-if="rows.length > size" class="pager">
        <span>{{ page + 1 }} / {{ Math.ceil(rows.length / size) }} 页 · {{ rows.length }} 项</span>
        <div>
          <button class="icon-button" aria-label="上一页" :disabled="page === 0" @click="page--"><ChevronLeft :size="16" /></button>
          <button class="icon-button" aria-label="下一页" :disabled="(page + 1) * size >= rows.length" @click="page++"><ChevronRight :size="16" /></button>
        </div>
      </div>
    </template>
    <dl v-else-if="object(value)">
      <template v-for="(item, key) in value" :key="key">
        <dt>{{ key }}</dt><dd>{{ text(item) }}</dd>
      </template>
      <dt v-if="!Object.keys(value).length">暂无内容</dt>
    </dl>
    <p v-else-if="Array.isArray(value) && !value.length" class="muted">暂无记录</p>
    <p v-else class="body">{{ text(value) }}</p>
  </article>
</template>

<style scoped>
.block { margin-top: 22px; }
.block h3 { margin-bottom: 11px; }
.block td, .block th { max-width: 420px; min-width: 100px; white-space: pre-wrap; overflow-wrap: anywhere; }
.body, dd { white-space: pre-wrap; line-height: 1.75; max-height: 450px; overflow: auto; }
dl { margin: 0; display: grid; grid-template-columns: minmax(95px, 28%) 1fr; border: 1px solid var(--line); border-radius: 9px; overflow: hidden; }
dt, dd { padding: 11px 14px; line-height: 1.6; margin: 0; }
dt { color: var(--muted); background: #f6f8fc; }
</style>
