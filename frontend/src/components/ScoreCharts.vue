<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { ScoreGroup } from '../types/charts'
import { hasDetection, hasErrors } from '../utils/chartData'
import SampleChart from './SampleChart.vue'

const props = defineProps<{ groups: ScoreGroup[], benchmark?: boolean }>()
const index = ref(0)
const page = ref(0)
watch(() => props.groups, () => { index.value = 0; page.value = 0 })
watch(index, () => { page.value = 0 })
const group = computed(() => props.groups[index.value])
const size = 4
const methods = computed(() => group.value.scores.slice(page.value * size, (page.value + 1) * size))
const errors = computed(() => methods.value.filter(hasErrors))
const detectors = computed(() => methods.value.filter(hasDetection))
const asPercent = (value: number | undefined) => value == null ? null : Number((100 * value).toFixed(2))
</script>

<template>
  <section class="score-block">
    <div class="toolbar">
      <h3>{{ benchmark ? '独立基准评测' : '当前任务评测' }}</h3>
      <select v-if="groups.length > 1" v-model="index" class="filter" :aria-label="benchmark ? '基准评测范围' : '任务评测范围'">
        <option v-for="(entry, i) in groups" :key="i" :value="i">{{ entry.label || '未注明范围' }}</option>
      </select>
      <span v-else>{{ group.label }}</span>
    </div>
    <p v-if="benchmark">仅展示基准汇总中的补全误差，不与当前任务混合排名。</p>
    <div class="metrics">
      <section v-if="errors.length">
        <h4>补全误差</h4>
        <p>MAE、RMSE 越低越好 · 未提供的指标留空</p>
        <SampleChart :labels="errors.map(item => item.method)" :series="[
          { name: 'MAE', data: errors.map(item => item.mae ?? null) },
          { name: 'RMSE', data: errors.map(item => item.rmse ?? null) },
        ]" />
      </section>
      <section v-if="detectors.length">
        <h4>异常检测效果</h4>
        <p>已声明真值 · 纵轴为百分比，越高越好</p>
        <SampleChart :labels="detectors.map(item => item.method)" :maximum="100" unit="%" :series="[
          { name: '精确率', data: detectors.map(item => asPercent(item.precision)) },
          { name: '召回率', data: detectors.map(item => asPercent(item.recall)) },
          { name: 'F1', data: detectors.map(item => asPercent(item.f1)) },
          ...(detectors.some(item => item.accuracy != null)
            ? [{ name: '准确率', data: detectors.map(item => asPercent(item.accuracy)) }] : []),
        ]" />
      </section>
    </div>
    <div v-if="group.scores.length > size" class="pager">
      <button class="inline-link" :disabled="page === 0" @click="page--">上一组方法</button>
      <span>{{ page + 1 }} / {{ Math.ceil(group.scores.length / size) }}</span>
      <button class="inline-link" :disabled="(page + 1) * size >= group.scores.length" @click="page++">下一组方法</button>
    </div>
  </section>
</template>

<style scoped>
.toolbar .filter { max-width: 100%; }
.score-block + .score-block { margin-top: 24px; }
.metrics { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 370px), 1fr)); gap: 16px; }
.metrics section { min-width: 0; border: 1px solid var(--line); padding: 16px; border-radius: 10px; }
h4 { margin: 0 0 5px; font-size: 15px; }
p, .toolbar span { font-size: 13px; color: #60728f; line-height: 1.7; }
.score-block > p { margin-bottom: 12px; }
</style>
