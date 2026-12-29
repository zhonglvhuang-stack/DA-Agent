<script setup lang="ts">
import { computed, ref } from 'vue'
import ChartSurface from './ChartSurface.vue'

const props = defineProps<{
  labels: string[]
  series: { name: string, data: (number | null)[] }[]
  unit?: string
  maximum?: number
}>()

const width = ref(480)
const label = computed(() => props.series.map(item => item.name + '，' + item.data.map((v, i) =>
  props.labels[i] + ' ' + (v ?? '缺失')).join('，')).join('。'))
const option = computed(() => {
  const legend = props.series.length > 1
  const space = Math.max(25, Math.floor((width.value - 72) / props.labels.length) - 6)
  return {
    tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
    legend: { show: legend, bottom: 0, icon: 'roundRect', itemWidth: 14, itemHeight: 8, selectedMode: false },
    grid: { top: 39, left: 54, right: 18, bottom: legend ? 64 : 30 },
    xAxis: {
      type: 'category', data: props.labels, axisTick: { show: false },
      axisLabel: { color: '#5b6d89', interval: props.labels.length <= 4 ? 0 : 'auto',
        width: Math.min(space, 140), overflow: 'truncate' },
      axisLine: { lineStyle: { color: '#dbe4f3' } },
    },
    yAxis: {
      type: 'value', name: props.unit, nameLocation: 'end', max: props.maximum,
      splitLine: { lineStyle: { color: '#e4ebf6', type: 'dashed' } },
      minInterval: props.unit === '行' ? 1 : undefined,
    },
    series: props.series.map(item => ({
      name: item.name, type: 'bar', barMaxWidth: 48,
      itemStyle: { borderRadius: [5, 5, 0, 0] },
      label: { show: props.labels.length <= 6, position: 'top', color: '#526682' },
      labelLayout: { hideOverlap: true }, data: item.data,
    })),
  }
})
</script>

<template>
  <ChartSurface :class="maximum == null ? 'chart' : 'metric-chart'" :option="option" :label="label" @resize="width = $event" />
</template>

<style scoped>
.chart, .metric-chart { height: clamp(236px, 32vh, 325px); margin-top: 8px; }
</style>
