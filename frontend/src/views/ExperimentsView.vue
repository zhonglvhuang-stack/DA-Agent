<script setup lang="ts">
import { computed, defineAsyncComponent } from 'vue'
import type { Result } from '../types/governance'
import { display, percent } from '../utils/numbers'

const SampleChart = defineAsyncComponent(() => import('../components/SampleChart.vue'))
const props = defineProps<{ result: Result, tab: number }>()
const table = computed(() => props.result.table)
const comparisons = computed(() => [
  { name: '合成参考值', data: props.result.missing.map(row => row.reference!) },
  ...props.result.fills.map(item => ({ name: item.method, data: props.result.missing.map(() => Number(item.value.toFixed(2))) })),
])
const values = computed(() => table.value.rows.map(row => row.value))
</script>

<template>
  <template v-if="tab === 0">
    <h3>{{ table.valueLabel }} · 补全值与合成参考值</h3>
    <template v-if="result.missing.length">
      <SampleChart :labels="result.missing.map(row => '第 ' + row.index + ' 行')" :series="comparisons" :unit="table.unit" />
      <p class="callout">
        用 {{ table.rows.length - result.missing.length }} 个非空观测值计算。均值为 {{ display(result.fills[0].value) }} {{ table.unit }}，
        中位数为 {{ display(result.fills[1].value) }} {{ table.unit }}。参考值只用于验证。
      </p>
    </template>
    <p v-else class="callout">此样例没有缺失值，无需补全。</p>
  </template>
  <template v-else-if="tab === 1">
    <div class="toolbar">
      <h3>{{ table.valueLabel }} · 按原始行号排列</h3>
      <span class="note"><i></i>橙色为疑似异常，空缺位置无观测值</span>
    </div>
    <SampleChart :labels="table.rows.map(row => String(row.index))" :unit="table.unit"
      :series="[{ name: table.valueLabel, data: values }]" :marked="result.detectors[1].indices" />
    <p class="callout">
      四分位距法的参考区间为 [{{ display(result.lower) }}, {{ display(result.upper) }}] {{ table.unit }}。
      <template v-if="result.detectors[1].indices.length">
        第 {{ result.detectors[1].indices.join('、') }} 行超出范围，请复核。
      </template>
      <template v-else>没有观测值超出范围。</template>
    </p>
  </template>
  <template v-else>
    <div class="toolbar">
      <h3>中位数补全方案</h3>
      <span class="note">模拟处理前后 · 保留全部原始行</span>
    </div>
    <div class="table-wrap">
      <table aria-label="治理前后对比" class="stack-table comparison">
        <thead><tr><th>指标</th><th>原始数据</th><th>模拟处理后</th><th>说明</th></tr></thead>
        <tbody>
          <tr><td>总行数</td><td data-label="原始">{{ table.rows.length }}</td><td data-label="处理后">{{ table.rows.length }}</td><td>未删除记录</td></tr>
          <tr><td>{{ table.valueLabel }}缺失率</td><td data-label="原始">{{ percent(result.missing.length / table.rows.length) }}</td>
            <td data-label="处理后" class="positive">0.0%</td><td>用 {{ display(result.fills[1].value) }} {{ table.unit }} 填补缺失值</td></tr>
          <tr><td>重复标识</td><td data-label="原始">{{ result.duplicates }} 项</td><td data-label="处理后">{{ result.duplicates }} 项</td><td>保留待人工确认</td></tr>
          <tr><td>原始异常标记</td><td data-label="原始">{{ result.detectors[1].indices.length }} 项</td>
            <td data-label="处理后">{{ result.detectors[1].indices.length }} 项</td><td>沿用原始区间</td></tr>
        </tbody>
      </table>
    </div>
    <p class="callout">这里只模拟填补空值，不会更改「数据画像」中的原始记录。可到<RouterLink to="/evaluation">实验评测</RouterLink>查看补全误差。</p>
  </template>
</template>

<style scoped>
i { display: inline-block; width: 10px; height: 10px; margin-right: 7px; background: #f29351; border-radius: 3px; }
</style>
