<script setup lang="ts">
import { computed } from 'vue'
import type { AlertRow } from '../utils/anomalies'
import type { DetectorRun } from '../types/charts'
import { countIssues } from '../utils/chartData'
import ChartSurface from './ChartSurface.vue'

const props = defineProps<{ rows: AlertRow[], run?: DetectorRun }>()
const emit = defineEmits<{ select: [row: AlertRow], field: [field: string], kind: [kind: string] }>()
const alerts = computed(() => props.rows.filter(r => r.types.length))
const types = computed(() => countIssues(alerts.value.flatMap(r => r.types)))
const fields = computed(() => countIssues(alerts.value.flatMap(r => r.fields)).sort((a,b) => b.count - a.count).slice(0, 6))
const describe = (parts: {name:string, count:number}[]) => parts.map(x => x.name + ' ' + x.count).join('，')
const candidates = computed(() => props.rows.filter(r => r.coordinate != null))
// Bound the SVG size on large uploads. Sampling affects only the plot, never the table or counts.
const dots = computed(() => {
  const rows = candidates.value
  if (rows.length <= 1200) return rows
  const flagged = rows.filter(r => r.types.length)
  const others = rows.filter(r => !r.types.length)
  const selected = new Set<AlertRow>()
  for (const group of [flagged, others]) {
    const n = Math.min(group.length, 1200-selected.size)
    for (let i = 0; i < n; i++) selected.add(group[Math.floor(i*group.length/n)])
  }
  return rows.filter(r => selected.has(r))
})
const scatter = computed(() => ({
  grid: { left: 12, right: 16, bottom: 10, top: 20, containLabel: true },
  xAxis: { type: 'category', data: dots.value.map(r => r.id), axisLabel: { hideOverlap: true, width: 68, overflow: 'truncate' } },
  yAxis: { type: 'value', scale: true, splitLine: { lineStyle: { color: '#e7edf7' } } },
  series: [{ type: 'scatter', symbolSize: dots.value.length > 500 ? 6 : 11,
    markLine: props.run?.threshold == null ? undefined : {
      silent: true, symbol: 'none', data: [{yAxis: props.run.threshold}], label: {position:'insideEndTop'},
    },
    data: dots.value.map((r,i) => ({
      name: r.id, value: [i, r.coordinate], itemStyle: {
        color: r.review ? '#dd850d' : r.types.length ? '#da4059' : r.flagged === false ? '#3671de' : '#93a0b4',
      },
    })),
  }],
}))
const pie = computed(() => ({
  legend: { bottom: 2, type: 'scroll', icon: 'circle', itemWidth: 10, itemHeight: 10 },
  series: [{ type: 'pie', radius: ['45%','68%'], center: ['50%','43%'], label: {show:false},
    data: types.value.map(x => ({name: x.name, value: x.count})), itemStyle: {borderColor:'#fff',borderWidth:2} }],
}))
const bar = computed(() => ({
  grid: { left: 10, right: 32, bottom: 12, top: 12, containLabel: true },
  xAxis: { type:'value', minInterval:1 },
  yAxis: { type:'category', inverse:true, data: fields.value.map(x => x.name), axisLabel: {width:76,overflow:'truncate'} },
  series: [{ type:'bar', data:fields.value.map(x=>x.count), barMaxWidth:24,
    itemStyle:{borderRadius:[0,6,6,0]}, label:{show:true,position:'right'} }],
}))
// Min, interpolated quartiles and max describe only the observed values of this run.
const box = computed(() => {
  if (!props.run?.field || new Set(props.run.points.map(p => p.id)).size !== props.run.points.length) return
  const values = props.run.points.flatMap(p => {
    const n = props.run?.axis === '观测值' ? p.value : p.observed
    return n == null ? [] : [n]
  }).sort((a,b) => a-b)
  if (values.length < 4) return
  const summary = [0,.25,.5,.75,1].map(q => {
    const x = q * (values.length - 1), l = Math.floor(x)
    return +(values[l] + (values[Math.ceil(x)]-values[l]) * (x-l)).toPrecision(6)
  })
  return { summary, option: {
    grid: { left: 15, right: 15, top: 18, bottom: 12, containLabel: true },
    xAxis: {type:'value',scale:true}, yAxis: {type:'category',data:['观测值']},
    series: [{type:'boxplot',layout:'horizontal',data:[summary],itemStyle:{color:'#dbe9ff',borderColor:'#306bdb'}}],
  } }
})
</script>

<template>
  <div class="plots">
    <div v-if="dots.length" class="plot wide">
      <h3>{{ run?.axis }}分布 <small>点击标记查看对应记录</small></h3>
      <p class="note" v-if="candidates.length > dots.length">共 {{ candidates.length }} 个点，图中优先抽取异常点并展示 {{ dots.length }} 个点，明细保留全部记录。</p>
      <div class="key"><span>未标记</span><span>疑似异常</span><span>待核查</span><span>未提供判定</span></div>
      <ChartSurface :option="scatter" :label="'异常记录散点图 · ' + run?.axis + ' · ' + dots.length + ' 个点'"
        @select="i => emit('select', dots[i])" />
      <details v-if="box">
        <summary>观测值箱线图 · {{ run?.field }}</summary>
        <ChartSurface :option="box.option" :label="'观测值箱线图 · ' + box.summary.join('、')" />
        <p class="note">最小值、下四分位数、中位数、上四分位数、最大值依次为 {{ box.summary.join('、') }}。</p>
      </details>
    </div>
    <div v-if="types.length" class="plot">
      <h3>异常类型分布 <small>按类型统计行数</small></h3>
      <div class="ring">
        <ChartSurface :option="pie" :label="'异常类型分布 · ' + describe(types)" @select="i => emit('kind', types[i].name)" />
        <span><b>{{ alerts.length }}</b>异常行</span>
      </div>
    </div>
    <div v-if="fields.length" class="plot">
      <h3>字段异常行数 <small>最多显示六个字段</small></h3>
      <ChartSurface :option="bar" :label="'字段异常行数 · ' + describe(fields)" @select="i => emit('field', fields[i].name)" />
    </div>
  </div>
</template>

<style scoped>
.plots { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:14px; margin:16px 0; }
.plot { padding:16px; border-radius:12px; border:1px solid #dfe8f5; min-width:0; }
.wide { grid-column:1/-1; }
.ring {position:relative}
.ring span {position:absolute;top:43%;left:50%;transform:translate(-50%,-50%);text-align:center;font-size:12px;color:#627894;pointer-events:none}
.ring b {display:block;color:#203857;font-size:21px}
.plot .visual {height:205px}
h3 {font-size:15px; display:flex; gap:10px; align-items:center; flex-wrap:wrap}
small {font-weight:400;color:#657895}
.key {display:flex;gap:14px;flex-wrap:wrap;margin:14px 0 0;color:#526788;font-size:12px}
.key span::before { content:'';display:inline-block;width:9px;height:9px;border-radius:50%;margin-right:5px;background:#3671de }
.key span:nth-child(2)::before {background:#da4059}
.key span:nth-child(3)::before {background:#dd850d}
.key span:last-child::before {background:#93a0b4}
summary {cursor:pointer;color:var(--blue);font-size:13px}
details .visual {height:120px}
@media(max-width:740px){.plots {grid-template-columns:minmax(0,1fr)} .plot{padding:12px}}
</style>
