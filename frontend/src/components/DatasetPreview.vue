<script setup lang="ts">
import { useDataset } from '../stores/dataset'
import { jsonDataset } from '../utils/datasetFormat'

const dataset = useDataset()
const types: Record<string, string> = { integer: '整数', number: '数值', text: '文本', empty: '空列', datetime: '日期时间' }
</script>

<template>
  <div v-if="dataset.data" class="result-body">
    <div class="line between spaced">
      <h3>数据预览</h3>
      <span class="muted">全表 {{ dataset.data.rows }} 行 · {{ dataset.data.columns }} 列
        <template v-if="dataset.data.encoding"> · {{ dataset.data.encoding }}</template>
        · 预览 {{ dataset.data.rowsPreview.length }} 行
      </span>
    </div>
    <p v-if="jsonDataset(dataset.data.filename)" class="muted">逻辑行号对应导出表，表头为第 1 行，首条记录为第 2 行。原文件中的换行不影响编号。</p>
    <p class="muted narrow">左右滑动查看更多字段</p>
    <div class="table-wrap">
      <table :aria-label="dataset.preset ? '案例数据预览' : '上传数据预览'" :class="{ sample: !!dataset.preset }">
        <thead><tr><th>{{ jsonDataset(dataset.data.filename) ? '逻辑行号' : '源行号' }}</th>
          <th v-for="(name,i) in dataset.data.fields" :key="name">{{ name }}<small>{{ types[dataset.data.types[i]] || '未标注' }}</small></th>
        </tr></thead>
        <tbody><tr v-for="(row,i) in dataset.data.rowsPreview" :key="i">
          <td>{{ dataset.data.lines[i] }}</td>
          <td v-for="(item,j) in row" :key="j"><span v-if="item === ''" class="empty">空值</span><template v-else>{{ item }}</template></td>
        </tr></tbody>
      </table>
    </div>
    <p v-if="!dataset.ready" class="message warn">此文件暂未开放治理，请检查文件{{ dataset.data.sheets.length ? '或更换工作表' : '' }}。</p>
  </div>
</template>

<style scoped>
small { color: #61738f; font-size: 12px; line-height: 1.8; }
.table-wrap { max-height: 340px; margin-top: 10px; }
.table-wrap th { position: sticky; top: 0; }
.table-wrap td, .table-wrap th { max-width: 320px; white-space: pre-wrap; overflow-wrap: anywhere; min-width: 96px; }
.table-wrap .sample :is(th, td) { white-space: nowrap; }
th small { display: block; }
.narrow { display: none; }
@media (max-width: 650px) { .narrow { display: block; margin-top: 6px; } }
.empty { color: #99611d; font-size: 12px; }
</style>
