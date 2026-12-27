<script setup lang="ts">
import { onMounted, onUnmounted, ref, watch } from 'vue'
import { init, use, type ECharts } from 'echarts/core'
import { BarChart } from 'echarts/charts'
import { GridComponent, TooltipComponent, LegendComponent } from 'echarts/components'
import { SVGRenderer } from 'echarts/renderers'

use([BarChart, GridComponent, TooltipComponent, LegendComponent, SVGRenderer])

const props = defineProps<{
  labels: string[]
  series: { name: string, data: (number | null)[] }[]
  unit?: string
  marked?: number[]
}>()

const container = ref<HTMLElement>()
let chart: ECharts | undefined
const observer = new ResizeObserver(() => chart?.resize())

function draw() {
  const legend = props.series.length > 1
  chart?.setOption({
    animation: false,
    color: ['#4478f7', '#12b29a', '#9464ed'],
    textStyle: { fontFamily: 'Microsoft YaHei, sans-serif', color: '#5b6d89' },
    tooltip: { trigger: 'axis', renderMode: 'richText', confine: true, axisPointer: { type: 'shadow' } },
    legend: { show: legend, bottom: 0, icon: 'roundRect', itemWidth: 14, itemHeight: 8, selectedMode: false },
    grid: { top: 39, left: 54, right: 18, bottom: legend ? 64 : 30 },
    xAxis: {
      type: 'category', data: props.labels, axisTick: { show: false },
      axisLabel: { color: '#5b6d89', hideOverlap: true },
      axisLine: { lineStyle: { color: '#dbe4f3' } },
    },
    yAxis: {
      type: 'value', name: props.unit, nameLocation: 'end',
      splitLine: { lineStyle: { color: '#e4ebf6', type: 'dashed' } },
      minInterval: props.unit === '行' ? 1 : undefined,
    },
    series: props.series.map(item => ({
      name: item.name, type: 'bar', barMaxWidth: 48,
      itemStyle: { borderRadius: [5, 5, 0, 0] },
      label: { show: props.labels.length <= 6, position: 'top', color: '#526682' },
      data: item.data.map((value, i) => props.marked?.includes(i + 1) ?
        { value, itemStyle: { color: '#f29351' } } : value),
    })),
  }, { notMerge: true })
  // The parent already provides the full textual alternative for the graph.
  container.value?.querySelector('svg')?.setAttribute('aria-hidden', 'true')
}

onMounted(() => {
  if (!container.value) return
  chart = init(container.value, undefined, { renderer: 'svg' })
  observer.observe(container.value)
  draw()
})
watch(() => [props.labels, props.series, props.marked, props.unit], draw)
onUnmounted(() => {
  observer.disconnect()
  chart?.dispose()
})
</script>

<template>
  <div ref="container" class="chart" role="img" :aria-label="series.map(item =>
    item.name + '，' + item.data.map((v, i) => labels[i] + ' ' + (v ?? '缺失')).join('，')).join('。')"></div>
</template>

<style scoped>
.chart { width: 100%; height: clamp(236px, 32vh, 325px); margin-top: 8px; }
</style>
