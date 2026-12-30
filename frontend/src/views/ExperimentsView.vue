<script setup lang="ts">
import { computed, defineAsyncComponent } from 'vue'
import type { Result } from '../types/governance'
import { display, percent } from '../utils/numbers'
import { sampleDetectors, sampleFills } from '../utils/chartData'
import { categoryColor } from '../utils/chartStyle'

const SampleChart = defineAsyncComponent(() => import('../components/SampleChart.vue'))
const RowPlot = defineAsyncComponent(() => import('../components/RowPlot.vue'))
const props = defineProps<{ result: Result, tab: number, saved?: boolean }>()
const table = computed(() => props.result.table)
const comparisons = computed(() => [
  { name: '合成参考值', color: categoryColor(3), data: props.result.missing.map(row => row.reference!) },
  ...props.result.fills.map((item, i) => ({ name: item.method, color: categoryColor(i),
    data: props.result.missing.map(() => Number(item.value.toFixed(2))) })),
])
const fills = computed(() => sampleFills(props.result))
const detectors = computed(() => sampleDetectors(props.result).reverse())
const indices = (method: string) => props.result.detectors.find(item => item.method === method)?.indices ?? []
const flagged = computed(() => new Set(props.result.issues.map(issue => String(issue.row))))
</script>

<template>
  <template v-if="tab === 0">
    <template v-if="result.missing.length">
      <section class="sample-fills" aria-label="样例补全明细">
        <div class="toolbar">
          <h3>样例补全明细</h3>
          <span class="note">共 {{ result.missing.length }} 个缺失位置 · 按方案分别模拟</span>
        </div>
        <div class="table-wrap">
          <table aria-label="样例补全前后对比" class="stack-table">
            <thead><tr>
              <th>样例行号</th><th>{{ table.keyLabel }}</th><th>字段</th><th>补全前</th>
              <th v-for="fill in result.fills" :key="fill.method">{{ fill.method }}</th>
            </tr></thead>
            <tbody>
              <tr v-for="row in result.missing" :key="row.index">
                <td>第 {{ row.index }} 行</td><td :data-label="table.keyLabel">{{ row.key }}</td>
                <td data-label="字段">{{ table.valueLabel }}</td><td data-label="补全前">缺失</td>
                <td v-for="fill in result.fills" :key="fill.method" :data-label="fill.method">{{ display(fill.value) }} {{ table.unit }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>
      <RowPlot :runs="fills" sample>
        <template #default="{ row }">
          <RouterLink v-if="!saved && flagged.has(row.id)" class="inline-link"
            :to="{ path: '/diagnosis', query: { row: row.id, sample: table.id } }">定位证据</RouterLink>
        </template>
      </RowPlot>
      <h3 class="compare">{{ table.valueLabel }} · 补全值与合成参考值</h3>
      <SampleChart :labels="result.missing.map(row => '第 ' + row.index + ' 行')" :series="comparisons" :unit="table.unit" />
      <p class="callout">
        用 {{ table.rows.length - result.missing.length }} 个非空观测值计算。均值为 {{ display(result.fills[0].value) }} {{ table.unit }}，
        中位数为 {{ display(result.fills[1].value) }} {{ table.unit }}。参考值只用于验证。
      </p>
    </template>
    <p v-else class="callout">此样例没有缺失值，无需补全。</p>
  </template>
  <template v-else-if="tab === 1">
    <RowPlot :runs="detectors" sample>
      <template #default="{ row }">
        <RouterLink v-if="flagged.has(row.id)" class="inline-link"
          :to="{ path: '/diagnosis', query: { row: row.id, sample: table.id } }">定位证据</RouterLink>
      </template>
      <template #note="{ run }">
        <p class="callout">
          散点纵轴为原始观测值，空值不绘点。
          <template v-if="run.method === result.detectors[1].method">
            四分位距法的参考区间为 [{{ display(result.lower) }}, {{ display(result.upper) }}] {{ table.unit }}。
          </template>
          <template v-else>3σ 法标记与均值相差超过 3 个总体标准差的观测值。</template>
          <template v-if="indices(run.method).length">第 {{ indices(run.method).join('、') }} 行超出范围，请复核。</template>
          <template v-else>没有观测值超出范围。</template>
        </p>
      </template>
    </RowPlot>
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
.sample-fills { margin-bottom: 24px; }
.compare { margin-top: 26px; }
</style>
