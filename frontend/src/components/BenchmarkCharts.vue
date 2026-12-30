<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { BenchmarkBatch, BenchmarkCase, Version } from '../types/benchmark'
import { change, compare, dimensions, display, outcomes, summarize, verdicts, versions } from '../utils/benchmark'
import { chartColors, pointColors, ringStyle, splitLine } from '../utils/chartStyle'
import ChartSurface from './ChartSurface.vue'

const props = defineProps<{ batch: BenchmarkBatch, version: Version }>()
const emit = defineEmits<{ detail: [entry: BenchmarkCase] }>()
const stats = computed(() => summarize(props.batch, props.version))
const data = computed(() => compare(props.batch))
const page = ref(0)
watch(() => props.batch, () => { page.value = 0 })
const visible = computed(() => data.value.pairs.slice(page.value * 5, page.value * 5 + 5))
const totals = computed(() => {
  const pairs = data.value.pairs
  return [pairs.filter(p => p.delta > 0).length, pairs.filter(p => !p.delta).length, pairs.filter(p => p.delta < 0).length]
})
const outcomeColors = {
  success: chartColors[1], partially: pointColors.review, failed: pointColors.flagged,
  skipped: pointColors.unknown, pending: chartColors[3],
}
const pie = computed(() => ({
  color: outcomes.map(key => outcomeColors[key]),
  series: [{ type: 'pie', radius: ['62%', '87%'], label: { show: false }, stillShowZeroSum: false,
    itemStyle: ringStyle(outcomes.map(key => stats.value.counts[key])),
    data: outcomes.map(key => ({ name: verdicts[key], value: stats.value.counts[key] })) }],
}))
function bars(labels: string[], rows: { baseline?: number, improved?: number }[]) {
  return {
    tooltip: { trigger: 'axis' }, grid: { left: 35, right: 10, top: 14, bottom: 35 },
    xAxis: { type: 'category', data: labels, axisTick: { show: false }, axisLabel: {
      interval: 0, width: labels.length > 3 ? 40 : 58, overflow: 'truncate', hideOverlap: true, fontSize: 11 },
      axisLine: { lineStyle: { color: '#dae3f3' } } },
    yAxis: { type: 'value', min: 0, max: 1, interval: 0.25, splitLine },
    series: (['baseline', 'improved'] as const).map(k => ({ name: versions[k], type: 'bar',
      barMaxWidth: 23, itemStyle: { borderRadius: [5, 5, 0, 0] }, data: rows.map(r => r[k] ?? null) })),
  }
}
const scores = computed(() => bars(visible.value.map(p => p.improved.id),
  visible.value.map(p => ({ baseline: p.baseline.score, improved: p.improved.score }))))
const means = computed(() => bars(data.value.means.map(m => m.key), data.value.means))
const label = computed(() => visible.value.map(p => [p.improved.id, p.baseline.score, p.improved.score, change(p.delta)].join(' ')).join('，'))
const meanLabel = computed(() => data.value.means.map(m => [m.key, display(m.baseline), display(m.improved), m.count + ' 对'].join(' ')).join('，'))
</script>

<template>
  <div class="chart-grid">
    <article>
      <h3>版本得分对比 <small>{{ data.pairs.length }} 对</small></h3>
      <template v-if="data.pairs.length">
        <div class="legend">基线 <i></i> 改进版</div>
        <ChartSurface class="bars" :option="scores" :label="'版本得分对比 · ' + label"
          @select="i => emit('detail', visible[i].improved)" />
        <p>上升 {{ totals[0] }}　持平 {{ totals[1] }}　下降 {{ totals[2] }}</p>
      </template>
      <p v-else class="blank">暂无可配对的最终得分</p>
    </article>
    <article>
      <h3>评测结果分布 <small>{{ versions[version] }}</small></h3>
      <template v-if="stats.total">
        <div class="ring">
          <ChartSurface class="pie" :option="pie"
            :label="'评测结果分布 · ' + outcomes.map(k => verdicts[k] + ' ' + stats.counts[k]).join('，')" />
          <div><strong>{{ stats.total }}</strong>案例</div>
        </div>
        <div class="keys"><span v-for="k in outcomes" :key="k" :style="{ '--dot': outcomeColors[k] }">{{ verdicts[k] }} {{ stats.counts[k] }}</span></div>
      </template>
      <p v-else class="blank">当前版本暂无可统计案例</p>
    </article>
    <article>
      <h3>维度均分对比 <small>双方均有分值</small></h3>
      <template v-if="data.means.some(m => m.count)">
        <div class="legend">基线 <i></i> 改进版</div>
        <ChartSurface class="bars" :option="means" :label="'维度均分对比 · ' + meanLabel" />
        <p>{{ data.means.map(m => m.key + ' · ' + m.count + ' 对').join('　') }}</p>
      </template>
      <p v-else class="blank">暂无成对的维度分值</p>
    </article>
  </div>
  <div v-if="data.pairs.length" class="pairs">
    <div class="pair-heading">
      <h3>配对明细</h3>
      <span>仅比较相同案例、提示等级、配置与来源</span>
      <div v-if="data.pairs.length > 5">
        <button :disabled="!page" @click="page--">上组</button>
        {{ page + 1 }} / {{ Math.ceil(data.pairs.length / 5) }}
        <button :disabled="(page + 1) * 5 >= data.pairs.length" @click="page++">下组</button>
      </div>
    </div>
    <div class="pair-grid">
      <button v-for="p in visible" :key="p.improved.key" @click="emit('detail', p.improved)">
        <b>{{ p.improved.id }} · L{{ p.improved.level }}</b>
        <span>{{ display(p.baseline.score) }} → {{ display(p.improved.score) }}</span>
        <strong :class="{ up: p.delta > 0, down: p.delta < 0 }">{{ change(p.delta) }}</strong>
      </button>
    </div>
  </div>
  <details>
    <summary>评分规则与维度均分</summary>
    <p v-for="(d, i) in dimensions" :key="d.key">{{ d.key }} · {{ d.name }}（权重 {{ d.weight }}）　
      基线 {{ display(data.means[i].baseline) }}　改进版 {{ display(data.means[i].improved) }}</p>
    <p>综合得分 = 0.8 × m1 + 0.15 × m2 + 0.05 × m3。低于 0.45 为失败，达到 0.45 为部分成功，达到 0.85 为成功。仅核对一致性，保留评测器原判。</p>
  </details>
</template>

<style scoped>
.chart-grid { display: grid; grid-template-columns: 1.15fr 1fr 1fr; gap: 14px; margin-top: 20px; }
article { min-width: 0; padding: 17px 16px 13px; border: 1px solid var(--line); border-radius: 12px; }
h3 { font-size: 15px; display: flex; align-items: center; justify-content: space-between; gap: 5px; }
small, p, .keys, .legend, details, .pair-heading { font-size: 12px; color: #596d8e; font-weight: 400; }
.legend, .keys { display: flex; flex-wrap: wrap; align-items: center; gap: 5px; justify-content: center; }
.legend { margin-top: 17px; }
.legend::before, i, .keys span::before { content: ''; display: inline-block; width: 9px; height: 9px; border-radius: 3px; background: v-bind('chartColors[0]'); }
i { background: v-bind('chartColors[1]'); margin-left: 10px; }
.bars { height: 185px; }
.ring { position: relative; margin: 3px auto 6px; }
.pie { height: 176px; }
.ring > div:last-child { display: grid; pointer-events: none; position: absolute; inset: 0; place-content: center; text-align: center; font-size: 12px; color: #637693; }
.ring strong { color: #233a60; font-size: 25px; }
.keys { gap: 8px 13px; }
.keys span::before { background: var(--dot); margin-right: 5px; border-radius: 50%; }
article p { text-align: center; line-height: 1.9; }
.blank { display: grid; min-height: 155px; place-items: center; }
.pairs { margin-top: 20px; }
.pair-heading { display: flex; align-items: center; flex-wrap: wrap; gap: 8px 14px; }
.pair-heading h3 { color: #233a60; }
.pair-heading > div { margin-left: auto; }
.pair-heading button { color: var(--blue); padding: 7px; }
button:disabled { opacity: .45; }
.pair-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(151px, 100%), 1fr)); gap: 9px; margin: 10px 0 14px; }
.pair-grid button { background: #f5f8fe; text-align: left; padding: 11px 12px; border-radius: 9px; font-size: 13px; }
.pair-grid button:hover { background: #ecf2ff; }
b { display: block; margin-bottom: 6px; }
strong { margin-left: 8px; }
.ring strong { margin: 0; }
.up { color: #067761; } .down { color: #bd3d50; }
summary { cursor: pointer; color: #4266ab; padding-block: 6px; }
details p { line-height: 1.9; }
@media (max-width: 1210px) { .chart-grid { grid-template-columns: 1fr 1fr; } article:last-child { grid-column: 1 / -1; } }
@media (max-width: 760px) { .chart-grid { grid-template-columns: minmax(0, 1fr); } }
</style>
