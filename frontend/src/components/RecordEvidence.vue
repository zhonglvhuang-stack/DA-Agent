<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { RowRef } from '../types/charts'
import type { Diagnosis } from '../types/diagnosis'
import { indexRecords, locate } from '../utils/diagnosis'

const props = defineProps<{ row: RowRef, field: string, diagnosis: Diagnosis }>()
const open = ref(false)
const index = computed(() => indexRecords(props.diagnosis))
watch(() => props.row, () => { open.value = false })
const match = computed(() => locate(index.value, props.row.file ?? '', props.row.id))
</script>

<template>
  <button v-if="match.row" class="inline-link" :aria-expanded="open" @click="open = !open">
    {{ open ? '收起原始记录' : '定位原始记录' }}
  </button>
  <small v-else>{{ match.reason }}</small>
  <div v-if="open && match.row" class="record">
    <b>原始记录 · {{ match.row.file || row.file || '未标注来源' }} · {{ match.row.id }}</b>
    <span v-for="(value, name) in match.row.values" :key="name" :class="{ matched: field === name }">{{ name }}　{{ value }}</span>
  </div>
</template>

<style scoped>
.record { display: flex; flex-wrap: wrap; gap: 4px 14px; width: 100%; font-size: 13px; }
.record b { flex-basis: 100%; font-size: 13px; }
small { color: #65758f; }
.matched { color: #8e4506; background: #ffedcb; border-radius: 4px; padding: 0 6px; }
</style>
