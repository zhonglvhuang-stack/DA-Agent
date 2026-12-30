<script setup lang="ts">
import { ChartNoAxesColumn, ChevronDown, FileText } from '@lucide/vue'
import type { IqrGroup } from '../utils/backendDiagnosis'

defineProps<{ groups: IqrGroup[] }>()
</script>

<template>
  <section aria-label="IQR 统计异常" class="iqr">
    <h3><ChartNoAxesColumn :size="19" /> IQR 统计异常</h3>
    <p class="note">四分位距规则标记了可能偏离常见范围的数值。各字段单独计数，同一行可能涉及多个字段。</p>
    <details v-for="(group, i) in groups" :key="i">
      <summary>
        <span class="column">字段 <b>{{ group.fields.join('、') || '未提供' }}</b>
          <span class="file"><FileText :size="14" />{{ group.file || '来源文件未提供' }}</span>
        </span>
        <span class="count" v-if="group.counts.length === 1 && group.counts[0] > 0">疑似离群 {{ group.counts[0] }} 条</span>
        <span class="count" v-else>{{ group.counts.length ? '数量待核对' : '数量未提供' }}</span>
        <span class="pending">待核查</span>
        <span class="action">查看依据 <ChevronDown :size="16" /></span>
      </summary>
      <div class="evidence">
        <p>依据来自{{ group.sources.join('与') }}。</p>
        <p v-if="group.counts.length > 1">同一字段返回了不同数量（{{ group.counts.join('、') }}），请核对统计范围。</p>
        <p v-if="group.basis.length">{{ group.basis.join(' · ') }}</p>
        <p v-if="!group.hasLocation">仅有字段统计。后端未返回行标识或源文件行号，无法定位具体记录。</p>
        <p v-else>已返回定位依据，可在下方记录明细中核查。明细可能只覆盖部分记录。</p>
        <p v-for="text in group.suggestions" :key="text">{{ text }}</p>
      </div>
    </details>
  </section>
</template>

<style scoped>
.iqr { margin:20px 0; overflow-wrap:anywhere; }
h3, .file, .action { display:flex; align-items:center; gap:6px; }
h3 { font-size:16px; margin-bottom:6px; }
h3 svg,.action { color:var(--blue); }
details { margin-top:12px; border:1px solid #dfe8f5; border-radius:12px; }
summary { display:grid; grid-template-columns:minmax(0,1fr) auto auto auto; align-items:center; gap:18px; padding:14px 16px; list-style:none; cursor:pointer; }
summary::-webkit-details-marker { display:none; }
summary:hover { background:#f6f9ff; border-radius:12px; }
.file { margin-top:6px; font-size:13px; color:#60718b; }
.file svg { flex-shrink:0; }
.count { font-size:14px; font-weight:600; }
.pending { color:#91510a; background:#fff3dd; padding:3px 8px; border-radius:6px; font-size:12px; }
.action { font-size:13px; justify-self:end; }
details[open] .action svg { transform:rotate(180deg); }
.evidence { border-top:1px solid #e4ebf5; padding:12px 16px; background:#f7faff; color:#435b7d; line-height:1.8; font-size:14px; border-radius:0 0 12px 12px; }
@media (max-width:650px) {
  summary { grid-template-columns:minmax(0,1fr) auto; gap:12px; padding:12px; }
  .pending { grid-column:2; grid-row:1; justify-self:end; }
}
</style>
