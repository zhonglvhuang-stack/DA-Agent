<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ChartNoAxesColumn, ChartPie } from '@lucide/vue'
import { useRouter } from 'vue-router'
import type { ProfileData } from '../types/charts'
import { percent } from '../utils/numbers'
import { categoryColor, issueColors, ringStyle, splitLine, valueLabel } from '../utils/chartStyle'
import ChartSurface from './ChartSurface.vue'

const props = defineProps<{ profile: ProfileData, handoffCase?: string }>()
const router = useRouter()
const width = ref(480)
const page = ref(0)
const pageSize = 6
watch(() => props.profile, () => { page.value = 0 })
const fields = computed(() => {
  const start = page.value * pageSize
  return props.profile.fields.slice(start, start + pageSize).map((field, i) => ({
    ...field, color: categoryColor(start + i),
    text: field.rate > 0 && field.rate < 0.0005 ? '<0.1%' : percent(field.rate),
  }))
})
const total = computed(() => props.profile.issues.reduce((sum, issue) => sum + issue.count, 0))
const fieldsText = computed(() => fields.value.map(field => field.name + ' ' + field.text).join('，'))
const typesText = computed(() => props.profile.issues.map(item => item.name + ' ' + item.count + ' 项').join('，'))
const rates = computed(() => ({
  grid: { top: 12, bottom: 8, left: 3, right: 4, containLabel: true },
  xAxis: { type: 'value', min: 0, max: 100, interval: 50, splitLine,
    axisLabel: { formatter: '{value}%', hideOverlap: true } },
  yAxis: [
    { type: 'category', inverse: true, data: fields.value.map(f => f.name), axisLine: { show: false },
      axisTick: { show: false }, axisLabel: { width: Math.min(126, Math.round(width.value * 0.4)),
        overflow: 'truncate', interval: 0, color: '#405575' } },
    // Keep the color key visible for zero rates without giving empty bars a length.
    { type: 'category', position: 'right', inverse: true, data: fields.value.map(f => f.text),
      axisLine: { show: false }, axisTick: { show: false }, axisPointer: { show: false },
      axisLabel: { interval: 0, margin: 10,
        formatter: (rate: string, i: number) => fields.value[i].rate > 0
          ? '{dot' + i + '|●}{rate|' + rate + '}' : '{dot' + i + '|○}{zero|' + rate + '}',
        rich: {
          ...Object.fromEntries(fields.value.map(({ color }, i) => ['dot' + i, { color, width: 10, fontSize: 14 }])),
          rate: { width: 47, align: 'right', fontWeight: valueLabel.fontWeight, color: valueLabel.color },
          zero: { width: 47, align: 'right', color: '#61728b' },
        } } },
  ],
  tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' }, formatter: ([item]: { dataIndex: number }[]) => {
    const field = fields.value[item.dataIndex]
    const detail = field.total && field.missing != null ? '\n缺失 ' + field.missing + ' / ' + field.total + ' 行' : ''
    return field.name + '  ' + field.text + detail
  } },
  series: [{ type: 'bar', barMaxWidth: 17, itemStyle: { borderRadius: [0, 5, 5, 0] }, showBackground: true,
    backgroundStyle: { color: '#f1f5fc', borderRadius: [0, 5, 5, 0] },
    data: fields.value.map(item => ({ value: item.rate * 100, itemStyle: { color: item.color } })) }],
}))
const donut = computed(() => ({
  color: issueColors(props.profile.issues),
  tooltip: { formatter: '{b}  {c} 项 · {d}%' },
  series: [{ type: 'pie', radius: ['62%', '86%'], label: { show: false },
    itemStyle: ringStyle(props.profile.issues.map(item => item.count)),
    data: props.profile.issues.map(item => ({ name: item.name, value: item.count })) }],
}))
function showIssues(i: number) {
  const query = props.handoffCase ? { source: 'b', case: props.handoffCase } : {}
  if (props.profile.fromList) void router.push({ path: '/diagnosis', query: { ...query, kind: props.profile.issues[i].name } })
}
</script>

<template>
  <div class="profile-grid">
    <section v-if="profile.fields.length">
      <h3><ChartNoAxesColumn :size="18" />字段缺失率</h3>
      <p>{{ profile.total != null ? '全表 ' + profile.total + ' 行' : '按后端字段统计' }} · {{ profile.fields.length }} 个有统计的字段</p>
      <ChartSurface :option="rates" :label="'字段缺失率，' + fieldsText" @resize="width = $event"
        :style="{ height: Math.max(195, fields.length * 36 + 44) + 'px' }" />
      <div v-if="profile.fields.length > pageSize" class="pager">
        <button class="inline-link" :disabled="page === 0" @click="page--">上一组字段</button>
        <span>{{ page + 1 }} / {{ Math.ceil(profile.fields.length / pageSize) }}</span>
        <button class="inline-link" :disabled="(page + 1) * pageSize >= profile.fields.length" @click="page++">下一组字段</button>
      </div>
    </section>
    <section v-if="profile.issues.length">
      <h3><ChartPie :size="18" />数据质量问题分布</h3>
      <p>{{ profile.fromList ? '按问题清单计数，点击类型查看证据' : '按后端汇总计数，同一行可有多项问题' }}</p>
      <div class="distribution">
        <div class="ring">
          <ChartSurface v-if="total" class="pie" :option="donut" :label="'问题分布，' + typesText" @select="showIssues" />
          <div class="center"><b>{{ total }}</b>问题项数</div>
        </div>
        <div class="legend">
          <button v-for="(item, i) in profile.issues" :key="item.name" :disabled="!profile.fromList" @click="showIssues(i)">
            <i :style="{ background: donut.color[i] }"></i>
            <span>{{ item.name }}</span><b>{{ item.count }} 项</b><small>{{ total ? percent(item.count / total) : '—' }}</small>
          </button>
        </div>
      </div>
    </section>
  </div>
</template>

<style scoped>
.profile-grid { display: grid; grid-template-columns: repeat(2,minmax(0,1fr)); gap: 16px; margin: 4px 0 22px; }
section { min-width: 0; padding: 18px; border: 1px solid var(--line); border-radius: 12px; }
section:only-child { grid-column: 1 / -1; }
h3 { display: flex; align-items: center; gap: 8px; }
h3 svg { color: var(--blue); }
p { margin: 7px 0 12px; font-size: 13px; line-height: 1.65; color: #60728e; }
.distribution { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; justify-content: center; min-height: 195px; }
.ring { position: relative; width: 176px; height: 176px; }
.ring .pie { height: 100%; }
.center { position: absolute; inset: 0; pointer-events: none; display: grid; align-content: center; text-align: center; font-size: 12px; color: var(--muted); gap: 2px; }
.center b { color: #1a335a; font-size: 26px; }
.legend { flex: 1 1 180px; min-width: 0; max-height: 250px; overflow-y: auto; }
.legend button { width: 100%; display: grid; grid-template-columns: 8px 1fr auto 48px; align-items: center; gap: 8px; padding: 10px 5px; font-size: 13px; border-radius: 6px; }
.legend button:disabled { color: #435677; cursor: auto; opacity: 1; }
.legend button:enabled:hover { color: var(--blue); background: #f3f7ff; }
.legend i { height: 8px; border-radius: 50%; }
.legend span { text-align: left; overflow-wrap: anywhere; }
.legend small { color: var(--muted); font-size: 12px; text-align: right; }
.pager button:disabled { opacity: .45; }
@media (max-width: 1050px) { .profile-grid { grid-template-columns: minmax(0,1fr); } }
@media (max-width: 600px) { section { padding: 13px 10px; } .distribution { gap: 3px; } }
</style>
