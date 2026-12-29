<script setup lang="ts">
import { computed, defineAsyncComponent } from 'vue'
import type { Result } from '../types/governance'
import { display, percent } from '../utils/numbers'

const SampleChart = defineAsyncComponent(() => import('../components/SampleChart.vue'))
const props = defineProps<{ result: Result, tab: number }>()
const fills = computed(() => props.result.fills.slice(0, props.tab + 1))
const detectors = computed(() => props.result.detectors.slice(0, props.tab + 1))
const detectionSeries = computed(() => detectors.value.map(item => ({
  name: item.method, data: [item.precision, item.recall, item.f1].map(rate => Number((rate * 100).toFixed(1))),
})))
const series = computed(() => fills.value.map(item => ({
  name: item.method, data: [item.mae, item.rmse].map(value => Number.isFinite(value) ? Number(value.toFixed(2)) : null),
})))
const change = computed(() => props.result.fills[1].mae - props.result.fills[0].mae)
const conclusion = computed(() => {
  if (!Number.isFinite(change.value)) return '此样例没有可评测的缺失位置。'
  if (change.value === 0) return '两种方案的平均绝对误差相同。'
  return '与均值补全相比，中位数补全的平均绝对误差' + (change.value < 0 ? '降低' : '增加') +
    '了 ' + display(Math.abs(change.value)) + ' ' + props.result.table.unit + '。'
})
</script>

<template>
  <div class="toolbar">
    <h3>缺失值补全</h3>
    <span class="note">合成参考值 {{ result.missing.length }} 个 · 误差越低越好</span>
  </div>
  <div class="table-wrap">
    <table aria-label="补全误差" class="stack-table">
      <thead><tr><th>方法</th><th>补全值（{{ result.table.unit }}）</th><th>平均绝对误差 MAE</th><th>均方根误差 RMSE</th></tr></thead>
      <tbody>
        <tr v-for="item in fills" :key="item.method">
          <td>{{ item.method }}</td><td :data-label="'补全值（' + result.table.unit + '）'">{{ display(item.value) }}</td>
          <td data-label="MAE">{{ display(item.mae) }}</td><td data-label="RMSE">{{ display(item.rmse) }}</td>
        </tr>
      </tbody>
    </table>
  </div>
  <template v-if="tab === 1">
    <SampleChart v-if="result.missing.length" :labels="['MAE', 'RMSE']" :series="series" :unit="result.table.unit" />
    <div class="callout">{{ conclusion }} 该比较仅适用于当前合成样例。</div>
  </template>
  <div class="toolbar detection">
    <h3>异常检测</h3>
    <p class="note">预设异常 {{ result.table.labeledOutliers.length }} 行 · 指标越高越好</p>
  </div>
  <div class="table-wrap">
    <table aria-label="异常检测评测" class="stack-table">
      <thead><tr><th>方法</th><th>标记行号</th><th>精确率</th><th>召回率</th><th>F1</th></tr></thead>
      <tbody>
        <tr v-for="item in detectors" :key="item.method">
          <td>{{ item.method }}</td><td data-label="标记行号">{{ item.indices.join('、') || '无' }}</td>
          <td data-label="精确率">{{ percent(item.precision) }}</td><td data-label="召回率">{{ percent(item.recall) }}</td>
          <td data-label="F1">{{ percent(item.f1) }}</td>
        </tr>
      </tbody>
    </table>
  </div>
  <p class="note foot">仅对非空观测值检测。预设标签不参与阈值计算，分母为零的检测指标按 0 展示。</p>
  <SampleChart v-if="tab === 1" class="detection-comparison" :labels="['精确率', '召回率', 'F1']" :series="detectionSeries" unit="%" :maximum="100" />
</template>

<style scoped>
.detection { margin-top: 28px; }
.foot { margin-top: 13px; }
</style>
