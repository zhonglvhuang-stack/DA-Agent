<script setup lang="ts">
import { onMounted, onUnmounted, ref, watch } from 'vue'
import { init, use, type ECharts, type EChartsCoreOption } from 'echarts/core'
import { BarChart, PieChart, ScatterChart, BoxplotChart, HeatmapChart } from 'echarts/charts'
import { GridComponent, TooltipComponent, LegendComponent, VisualMapContinuousComponent, MarkLineComponent } from 'echarts/components'
import { SVGRenderer } from 'echarts/renderers'
import { chartColors } from '../utils/chartStyle'

use([BarChart, PieChart, ScatterChart, BoxplotChart, HeatmapChart, GridComponent, TooltipComponent, LegendComponent,
  VisualMapContinuousComponent, MarkLineComponent, SVGRenderer])
const props = defineProps<{ option: EChartsCoreOption & { tooltip?: object }, label: string }>()
const emit = defineEmits<{ select: [index: number], resize: [width: number] }>()
const container = ref<HTMLElement>()
let chart: ECharts | undefined
const observer = new ResizeObserver(([entry]) => {
  chart?.resize()
  emit('resize', Math.floor(entry.contentRect.width))
})

function draw() {
  chart?.setOption({
    animation: false,
    color: chartColors,
    textStyle: { fontFamily: 'Microsoft YaHei, sans-serif', color: '#516483' },
    ...props.option,
    tooltip: { trigger: 'item', ...props.option.tooltip, renderMode: 'richText', confine: true },
  }, { notMerge: true })
  container.value?.querySelector('svg')?.setAttribute('aria-hidden', 'true')
}
onMounted(() => {
  if (!container.value) return
  chart = init(container.value, undefined, { renderer: 'svg' })
  chart.on('click', event => { if (event.componentType === 'series') emit('select', event.dataIndex) })
  observer.observe(container.value)
  draw()
})
watch(() => props.option, draw)
onUnmounted(() => { observer.disconnect(); chart?.dispose() })
</script>

<template>
  <div ref="container" role="img" :aria-label="label" class="visual"></div>
</template>

<style scoped>
.visual { width: 100%; min-width: 0; height: 264px; }
</style>
