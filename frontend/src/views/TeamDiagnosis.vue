<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Database, FileJson } from '@lucide/vue'
import { useHandoff } from '../stores/handoff'
import { percent } from '../utils/numbers'
import PageHeading from '../components/PageHeading.vue'
import ProfileCharts from '../components/ProfileCharts.vue'
import DiagnosticIssues from '../components/DiagnosticIssues.vue'

import AnomalyPanel from '../components/AnomalyPanel.vue'

const store = useHandoff()
const route = useRoute()
const router = useRouter()
const file = ref<HTMLInputElement>()
const profile = computed(() => route.path === '/profile')
const current = computed(() => route.query.case ? store.cases.find(c => c.id === route.query.case) : store.cases[0])
const high = computed(() => current.value?.diagnosis.issues.filter(i => ['高', '严重'].includes(i.severity)).length)
const link = (path: string, id = current.value?.id) => ({ path, query: { source: 'b', case: id } })
if (!store.cases.length && !store.busy) void store.load()

async function read() {
  const chosen = file.value?.files?.[0]
  if (!chosen || !file.value) return
  file.value.value = ''
  await store.load(chosen)
  if (store.cases.length && route.query.source === 'b') await router.replace(link(route.path, store.cases[0].id))
}
function changeCase(event: Event) {
  void router.push(link(route.path, (event.target as HTMLSelectElement).value))
}
</script>

<template>
  <PageHeading :title="profile ? '数据画像' : '智能诊断'" description="B 的规则诊断交接数据 · 本机只读" />
  <section class="card result-body team">
    <div class="toolbar">
      <h2><Database :size="19" />真实案例 <span>本地回放</span></h2>
      <div class="controls">
        <select v-if="store.cases.length" aria-label="选择交接案例" :value="current?.id ?? ''" @change="changeCase">
          <option v-if="!current" value="" disabled>请选择案例</option>
          <option v-for="c in store.cases" :key="c.id" :value="c.id">{{ c.file }}</option>
        </select>
        <input ref="file" hidden type="file" accept=".json" aria-label="交接文件" @change="read">
        <button class="secondary" :disabled="store.busy" @click="file?.click()"><FileJson :size="16" />读取交接文件</button>
      </div>
    </div>
    <p v-if="store.busy" class="feedback" role="status">正在校验交接数据…</p>
    <p v-else-if="store.error" role="alert" class="feedback">{{ store.error }}</p>
    <p v-else-if="!current" class="feedback">{{ store.cases.length ? '当前案例不存在，请重新选择。' : '请读取本机生成的 b-handoff.json。' }}</p>
    <template v-else>
      <p class="note">案例编号　{{ current.id }}　·　B 的画像与规则输出，未运行模型或基准评分。</p>
      <dl>
        <div><dt>数据行 / 字段</dt><dd>{{ current.charts.total }} / {{ current.fields.length }}</dd></div>
        <div><dt>缺失单元格</dt><dd>{{ current.missing }}</dd></div>
        <div><dt>重复涉及行 / 组</dt><dd>{{ current.duplicates || '—' }} / {{ current.groups || '—' }}</dd></div>
        <div><dt>问题 / 高优先级</dt><dd>{{ current.diagnosis.issues.length }} / {{ high }}</dd></div>
      </dl>
      <nav aria-label="交接案例页面">
        <RouterLink :to="link('/profile')" :class="{ active: profile }">字段画像</RouterLink>
        <RouterLink :to="link('/diagnosis')" :class="{ active: !profile }">问题清单与证据</RouterLink>
      </nav>
      <template v-if="profile">
        <ProfileCharts :key="current.id" :profile="current.charts" :handoff-case="current.id" />
        <h3>字段统计</h3>
        <div class="table-wrap">
          <table class="stack-table" aria-label="交接字段统计">
            <thead><tr><th>字段</th><th>类型</th><th>不同值</th><th>缺失数</th><th>缺失率</th></tr></thead>
            <tbody><tr v-for="f in current.fields" :key="f.name">
              <td data-label="字段">{{ f.name }}</td><td data-label="类型">{{ f.type || '—' }}</td>
              <td data-label="不同值">{{ f.unique || '—' }}</td><td data-label="缺失数">{{ f.count }}</td>
              <td data-label="缺失率">{{ current.charts.total ? percent(f.count / current.charts.total) : '—' }}</td>
            </tr></tbody>
          </table>
        </div>
      </template>
      <template v-else>
        <p class="note">问题数按规则清单统计。每项只定位 B 提供的示例 row_id，实际影响范围以判定依据为准。</p>
        <details class="spaced" :key="current.id">
          <summary>异常数据</summary>
          <AnomalyPanel :data="current.diagnosis" :runs="[]" :total="current.charts.total"
            :field-order="current.charts.fields.map(field => field.name)" />
        </details>
        <DiagnosticIssues :key="route.fullPath" :data="current.diagnosis" :tab="0" />
      </template>
    </template>
  </section>
</template>

<style scoped>
.team { min-width: 0; overflow-wrap: anywhere; }
.controls { display: flex; flex-wrap: wrap; gap: 10px; min-width: 0; }
h2 span { font-size: 12px; background: #eaf2ff; padding: 4px 9px; border-radius: 6px; color: #265cb8; font-weight: 500; }
select, .secondary { font: inherit; min-height: 38px; padding: 0 13px; max-width: 100%; color: #405575; background: white; border: 1px solid #d9e2f2; border-radius: 9px; }
dl { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; margin: 20px 0; }
dl div { padding: 14px 16px; background: #f4f8ff; border-radius: 10px; }
dt { font-size: 13px; color: #586d90; }
dd { margin: 5px 0 0; font-size: 24px; font-weight: 650; }
nav { display: flex; gap: 24px; border-bottom: 1px solid var(--line); margin-bottom: 18px; }
nav a { color: #526685; padding: 6px 0 13px; }
nav .active { color: var(--blue); border-bottom: 3px solid; font-weight: 600; }
.table-wrap, .diagnostics { margin-top: 16px; }
@media (max-width: 750px) {
  dl { grid-template-columns: repeat(2,minmax(0,1fr)); }
  dl div { padding: 10px; }
  dd { font-size: 19px; }
}
</style>
