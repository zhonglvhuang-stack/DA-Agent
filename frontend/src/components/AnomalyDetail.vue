<script setup lang="ts">
import { computed, ref } from 'vue'
import { Lightbulb, ListChecks, ScanLine } from '@lucide/vue'
import type { DetectorRun } from '../types/charts'
import type { Diagnosis } from '../types/diagnosis'
import { explanation, type AlertRow } from '../utils/anomalies'
import { amount, analyzeRow } from '../utils/anomalyAnalysis'
import type { indexRecords } from '../utils/diagnosis'
import AnomalyComparison from './AnomalyComparison.vue'
import AnomalyContext from './AnomalyContext.vue'
import type { createContext } from '../utils/anomalyContext'
import EvidenceDetail from './EvidenceDetail.vue'

const props = defineProps<{
  row: AlertRow, data: Diagnosis, run?: DetectorRun, status: string, statistical?: boolean
  index: ReturnType<typeof indexRecords>
  contextFor: ReturnType<typeof createContext>
}>()
const analysis = computed(() => analyzeRow(props.row, props.data))
const entries = computed(() => analysis.value.entries)
// In earlier reports a missing cell can be primary and the first numeric
// observation supplementary. Keep both roles when opening the comparison.
const firstChart = entries.value.findIndex(item => typeof item.comparison !== 'string')
const choice = ref(entries.value[0]?.actual == null && firstChart > 0 ? firstChart : 0)
const active = computed(() => entries.value[choice.value])
const context = computed(() => active.value && props.contextFor(props.row, active.value))
const issues = computed(() => props.row.issues.length || props.row.missingFields
  ? props.row.issues : [explanation(props.row, props.run)])
const role = (extra?: boolean) => extra ? '补充' : '主要'
</script>

<template>
  <article>
    <div class="summary">
      <small>{{ row.file || '来源文件未提供' }}</small>
      <h3>{{ row.fields.join('、') || (row.missingFields?.length && !row.priority ? '缺失记录' : '整行记录') }}
        <span v-if="row.types.length">{{ row.types.join('、') }}</span>
      </h3>
      <p>{{ status }} · 原始值 {{ row.value ?? '未提供' }}<template v-if="!statistical && row.score != null">
        · 异常分数 <span :title="String(row.score)">{{ amount(row.score) }}</span></template></p>
      <small v-if="row.interval">此处原始值指日期字段。下方比较相邻记录的时间间隔。</small>
      <small v-else-if="row.score != null">分数用于排序，不能换算为异常概率。</small>
    </div>

    <template v-if="active">
      <h4><ScanLine :size="17" />异常原因与数值对比</h4>
      <div v-if="entries.length > 1" class="choices" role="group" aria-label="切换检测依据">
        <button v-for="(item,i) in entries" :key="i" :aria-pressed="choice === i" @click="choice = i">
          {{ role(item.additional) }} · {{ item.field || '整行' }} · {{ item.method }}
        </button>
      </div>
      <section aria-live="polite" aria-label="当前依据">
        <p><b>{{ active.field || '整行' }} · {{ active.method }}</b>　{{ active.reason }}</p>
        <template v-if="typeof active.comparison === 'string'">
          <p class="unavailable"><template v-if="active.actual != null && active.field && active.kind !== 'cadence'">
            实际值 {{ amount(active.actual) }} · </template>{{ active.comparison }}</p>
        </template>
        <AnomalyComparison v-else :chart="active.comparison" :unit="active.field === run?.field ? run?.unit : ''" />
        <p v-if="active.formula" class="formula">后端公式　<code>{{ active.formula }}</code></p>
      </section>
    </template>
    <p v-else-if="!analysis.missing.length" class="unavailable">{{ row.flagged === false ? '检测器未标记此行。' : '未返回明确判定。' }}没有可解释的异常依据。</p>
    <p v-if="analysis.missing.length" class="missing">
      缺失字段（{{ analysis.missing.length }} 处）　{{ analysis.missing.join('、') }}
      <small v-if="row.missingFields && !row.priority">本行仅有缺失记录，未计入预测异常。</small>
    </p>
    <AnomalyContext v-if="context" :key="choice" :context="context" />
    <aside>
      <h4><Lightbulb :size="17" />处理建议 <small>{{ data.sample ? '样例规则' : analysis.advice.length ? '后端建议' : '前端规则建议' }}</small></h4>
      <template v-if="analysis.advice.length">
        <p v-for="text in analysis.advice" :key="text">{{ text }}</p>
      </template>
      <p v-else>{{ active?.suggestion ?? analysis.fallback }}</p>
      <p v-if="analysis.missing.length && active && active.kind !== 'missing'">另请核对缺失列的来源，避免把空值当作 0。</p>
      <small>仅供复核，原始数据保持不变。</small>
    </aside>
    <slot />
    <details v-if="issues.length" :open="data.sample || statistical || !entries.length">
      <summary><ListChecks :size="17" />原始依据与记录</summary>
      <p v-if="run && (run.method || run.threshold != null)" class="note">{{ run.method }} {{ run.threshold == null ? '' : ' · 分数参考阈值 ' + run.threshold }}</p>
      <EvidenceDetail v-for="(issue,i) in issues" :key="i" :issue="issue" :sample="data.sample" :index="index"
        :task-recommendation="data.taskRecommendation" hide-advice />
    </details>
  </article>
</template>

<style scoped>
article {padding:18px 24px 30px;color:#354d6b;font-size:14px;line-height:1.7;overflow-wrap:anywhere}
.summary {padding:15px 18px;background:linear-gradient(110deg,#eef4ff,#f6f9ff);border-radius:12px}
h3,h4,summary,.choices {display:flex;align-items:center;flex-wrap:wrap;gap:8px}
h3,h4 {color:#193553}
h3 {margin:2px 0;font-size:20px}
h3 span {padding:2px 9px;border-radius:7px;color:#285eb4;background:#deebff;font-size:13px;font-weight:500}
h4 {font-size:15px;margin:20px 0 10px}
h4 svg,summary svg {color:var(--blue)}
small,.formula,.unavailable {font-size:13px;color:#57708e}
small {display:block;font-weight:400}
p {margin:5px 0}
.choices {margin:0 0 12px}
.choices button {border-radius:8px;border:1px solid #dce5f2;padding:6px 10px;color:#405b7d;background:#fff;font-size:13px;white-space:normal;overflow-wrap:anywhere}
.choices button[aria-pressed=true] {background:#edf4ff;color:#1b55b9;border-color:#77a2ea;font-weight:600}
.formula {margin-top:10px}
.missing,.unavailable {margin-top:14px;padding:10px 14px;border-radius:10px;background:#f5f7fb}
.missing {color:#654395;background:#f6f3ff}
aside {margin:18px 0 0;padding:14px 16px;background:#eff8f7;border-radius:12px}
aside h4 {margin:0 0 5px}
aside h4,aside svg {color:#126a64}
details {margin-top:18px;border-top:1px solid var(--line)}
summary {cursor:pointer;padding:16px 0 12px;font-size:15px;color:#1c416c;font-weight:600}
summary::after {content:'展开 ＋';margin-left:auto;font-size:12px;font-weight:500;color:var(--blue)}
details[open] summary::after {content:'收起 −'}
@media(max-width:540px){article{padding:14px 14px 24px}.summary{padding:12px}.choices button{min-height:38px}}
</style>
