<script setup lang="ts">
import { computed, nextTick, ref } from 'vue'
import {
  BrainCircuit, ChevronDown, Database, Info, Play, Plus, RefreshCw, RotateCcw,
  SlidersHorizontal, Unplug, WandSparkles, X,
} from '@lucide/vue'
import PageHeading from '../components/PageHeading.vue'
import ResultHistory from '../components/ResultHistory.vue'
import TaskPanel from '../components/TaskPanel.vue'
import DatasetUpload from '../components/DatasetUpload.vue'
import DatasetPreview from '../components/DatasetPreview.vue'
import { useDataset } from '../stores/dataset'
import { useConnection } from '../stores/connection'
import { useCatalog } from '../stores/catalog'
import { useTasks } from '../stores/tasks'
import { apiBase } from '../api/http'
import { missingRates } from '../api/catalog'

const connection = useConnection()
const catalog = useCatalog()
const tasks = useTasks()
const dataset = useDataset()
const sourceTitle = computed(() => dataset.preset ? dataset.preset.title + ' · ' + dataset.preset.filename
  : dataset.active ? dataset.data?.filename : catalog.current?.name)
function chooseSource(upload: boolean) {
  if (dataset.manualUpload === upload || connection.sending) return
  tasks.clearCurrent()
  dataset.reset()
  dataset.active = upload
  attempted.value = false
  catalog.goal = upload ? '' : catalog.current?.goal ?? ''
  if (!upload) catalog.selectCase(catalog.caseId)
}
const confirmation = ref<HTMLDialogElement>()
const panel = ref<InstanceType<typeof TaskPanel>>()
const attempted = ref(false)
function choosePreset(id: string) {
  if (connection.sending || dataset.preset?.id === id) return
  attempted.value = false
  const sample = dataset.presets.find(item => item.id === id)
  if (sample || dataset.preset) {
    tasks.clearCurrent()
    dataset.reset()
    dataset.active = !!sample
    catalog.goal = ''
  }
  if (sample) void dataset.load(sample.id)
  else catalog.selectCase(id)
}
const locked = computed(() => catalog.loading || tasks.busy)
// Reconcile the selected option after Vue has updated the asynchronous option lists.
const archived = computed(() => catalog.cases.length > 0 && !!catalog.caseId && !catalog.current)
const caseChoice = computed({
  get: () => dataset.preset?.id ?? catalog.current?.id ?? (archived.value ? catalog.caseId : ''),
  set: choosePreset,
})
const modelChoice = computed({
  get: () => catalog.directory.models.length ? catalog.modelId : '',
  set: (id: string) => { catalog.modelId = id },
})
const modeTitle = computed(() => dataset.active ? catalog.selectedOperation?.title : catalog.mode ? {
  governance: '统一数据治理', anomaly: '诊断与异常检测', completion: '真实缺失补全', diagnose: '数据诊断',
}[catalog.mode] : '')
const sourceName = (value: string) => ({ mock: '模拟', live: '实时', synthetic: '合成数据', integrated: '集成', replay: '回放' }[value] ?? value)

function reset() {
  attempted.value = false
  tasks.clearCurrent()
  catalog.reset()
}
function review() {
  attempted.value = true
  if (!locked.value && !tasks.uncertain && !catalog.validation) confirmation.value?.showModal()
}
async function send() {
  confirmation.value?.close()
  if (locked.value || tasks.uncertain || catalog.validation) return
  const title = [sourceTitle.value, modeTitle.value, catalog.modelId || '后端默认'].join(' · ')
  void tasks.submit(catalog.payload(), title)
  await nextTick()
  panel.value?.focus()
}
</script>

<template>
  <PageHeading title="数据治理工作台" description="选择一份数据，确认治理目标后开始。工作台会按后端支持的步骤执行。">
    <ResultHistory :archive="tasks.archive" />
  </PageHeading>
  <form class="card" aria-labelledby="backend-title" @submit.prevent="review">
    <div class="line between">
      <h2 id="backend-title"><SlidersHorizontal :size="21" />任务配置</h2>
      <div class="line controls">
        <button class="text-action" type="button" :disabled="locked" @click="catalog.refresh()">
          <RefreshCw :size="15" />刷新目录
        </button>
        <button class="text-action" type="button" :disabled="locked" @click="reset"><RotateCcw :size="15" />重置</button>
      </div>
    </div>
    <p v-if="catalog.loading" class="message" role="status">正在读取服务状态、案例与模型… 可随时在顶部切换离线演示。</p>
    <div v-else-if="catalog.errors.length" class="connect-error" role="alert">
      <Unplug :size="20" />
      <div>
        <b>{{ connection.state === 'error' ? '暂时无法连接后端' : '服务信息不完整' }}</b>
        <p v-for="error in catalog.errors" :key="error">{{ error }}</p>
        <p class="endpoint">当前服务 {{ apiBase || '地址无效' }}</p>
      </div>
      <div class="line">
        <button type="button" class="secondary" :disabled="tasks.busy" @click="catalog.refresh()">重试</button>
        <button type="button" class="link" :disabled="connection.sending" @click="connection.switchMode()">切换到离线演示</button>
      </div>
    </div>
    <div v-else-if="catalog.health" class="line service">
      <span class="badge ok" :title="apiBase">后端已连接</span>
      <span class="muted">数据来源 {{ sourceName(catalog.health.source) }} · {{ catalog.health.source }}</span>
      <span class="muted">规划来源 {{ sourceName(catalog.health.planner) }} · {{ catalog.health.planner }}</span>
    </div>
    <p v-if="catalog.notice" class="message warn" role="status">{{ catalog.notice }}</p>
    <div class="line spaced">
      <span class="caption">数据来源</span>
      <div class="sources" role="group" aria-label="数据来源">
        <button v-for="(label, i) in ['预置案例', '上传文件']" :key="label" type="button" :disabled="connection.sending"
          :aria-pressed="dataset.manualUpload === Boolean(i)" @click="chooseSource(Boolean(i))">{{ label }}</button>
      </div>
    </div>
    <DatasetUpload v-if="dataset.manualUpload" :locked="connection.sending" />
    <div v-else-if="dataset.presets.length" class="presets spaced" role="group" aria-label="DCA-Bench 预置案例">
      <button v-for="sample in dataset.presets" :key="sample.id" type="button"
        :aria-pressed="dataset.preset?.id === sample.id" :disabled="catalog.loading || connection.sending"
        @click="choosePreset(sample.id)">
        <Database :size="18" />
        <span>{{ sample.title }}</span>
        <small>{{ sample.rows.toLocaleString() }} 行 · {{ sample.columns }} 列</small>
      </button>
    </div>
    <div class="columns spaced">
      <div v-if="!dataset.manualUpload" class="field-body">
        <label class="caption" for="online-case">数据案例</label>
        <div class="pick">
          <Database :size="18" />
          <select id="online-case" class="control" v-model="caseChoice" :disabled="catalog.loading || connection.sending || (!catalog.cases.length && !dataset.presets.length)">
            <option value="" disabled>{{ catalog.cases.length ? '选择后端案例' : '等待案例目录' }}</option>
            <option v-if="archived" :value="catalog.caseId" disabled>历史案例 · {{ catalog.caseId }}</option>
            <option v-for="item in catalog.cases" :key="item.id" :value="item.id" :disabled="!item.modes.length">
              {{ item.name }}
            </option>
            <optgroup v-if="dataset.presets.length" label="DCA-Bench">
              <option v-for="sample in dataset.presets" :key="sample.id" :value="sample.id">{{ sample.title }}</option>
            </optgroup>
          </select>
          <ChevronDown :size="17" />
        </div>
        <p v-if="dataset.preset" class="muted">DCA-Bench · {{ dataset.preset.filename }}</p>
        <p v-else-if="catalog.current" class="muted">{{ catalog.current.id }} · {{ sourceName(catalog.current.source) }}</p>
        <p v-else-if="archived" class="muted">案例已不在当前目录，仅可查询历史任务。</p>
      </div>
      <div class="field-body">
        <div class="line between">
          <label class="caption" for="online-model">运行模型</label>
          <button type="button" class="link" :disabled="tasks.busy" @click="connection.settingsOpen = 'add'"><Plus :size="15" />添加 API</button>
        </div>
        <div class="pick">
          <BrainCircuit :size="18" />
          <select id="online-model" class="control" v-model="modelChoice" :disabled="locked || !catalog.directory.models.length">
            <option value="" :disabled="!catalog.defaultModel?.configured">
              {{ catalog.defaultModel?.configured ? '跟随后端默认 · ' + catalog.defaultModel.id
                : catalog.directory.models.length ? '请选择可用模型' : '等待模型目录' }}
            </option>
            <option v-for="item in catalog.directory.models" :key="item.id" :value="item.id" :disabled="!item.configured">
              {{ item.id }}{{ item.configured ? '' : '（未配置）' }}
            </option>
          </select>
          <ChevronDown :size="17" />
        </div>
        <p v-if="catalog.selected?.configured" class="muted">{{ catalog.selected.model }} · 已配置</p>
        <p v-else-if="catalog.directory.models.some(item => item.configured)" class="muted">当前没有可用的默认配置，请手动选择。</p>
      </div>
    </div>
    <template v-if="dataset.preset">
      <p v-if="dataset.busy" class="message" role="status">正在核对案例数据…</p>
      <p v-else-if="dataset.error" class="message bad" role="alert">
        {{ dataset.error }}
        <button type="button" @click="dataset.load(dataset.preset.id)">重新预览</button>
      </p>
      <details v-else-if="dataset.data" :key="dataset.preset.id" class="spaced">
        <summary>查看源数据前 {{ dataset.data.rowsPreview.length }} 行</summary>
        <p class="muted">{{ dataset.preset.filename === 'WaterPotability.csv'
          ? 'Potability 表示水质分类，不能作为异常标签。'
          : '两份股票表仅代码不同，日期、数值和缺失位置相同。请分表核查。' }}</p>
        <DatasetPreview />
      </details>
    </template>
    <div v-if="dataset.active && catalog.choices.length > 1" class="spaced">
      <span class="caption">本次任务</span>
      <div class="sources operations" role="group" :aria-label="dataset.preset ? '案例任务类型' : '上传任务类型'">
        <button v-for="item in catalog.choices" :key="item.id" type="button"
          :disabled="locked" :aria-pressed="catalog.selectedOperation?.id === item.id"
          @click="catalog.operation = item.id; attempted = false">{{ item.title }}</button>
      </div>
    </div>
    <p v-if="catalog.scope" class="message" aria-label="本次治理范围">
      <strong v-if="dataset.preset && catalog.health?.planner === 'live'">实时运行 · </strong>{{ catalog.scope }}
    </p>
    <p v-if="!dataset.active && catalog.current?.reason" class="message warn">{{ catalog.current.reason }}</p>
    <div v-if="catalog.controlled" class="columns spaced">
      <label class="field-body"><span class="caption">遮蔽比例</span>
        <select class="control" v-model="catalog.rate" :disabled="locked">
          <option v-for="rate in missingRates" :key="rate" :value="rate">{{ rate * 100 }}%</option>
        </select>
      </label>
      <label class="field-body"><span class="caption">随机种子</span>
        <input class="control" v-model.trim="catalog.seed" inputmode="numeric" :disabled="locked">
      </label>
    </div>
    <details v-if="dataset.active && dataset.data && (catalog.mode === 'anomaly' || catalog.mode === 'completion')" class="spaced">
      <summary>高级参数设置</summary>
      <div class="columns spaced">
        <label v-if="dataset.data.numeric.length" class="field-body">
          <span class="caption">数值列（不选则自动选择）</span>
          <select v-model="catalog.numeric" multiple class="control numeric" :disabled="locked">
            <option v-for="field in dataset.data.numeric" :key="field" :value="field">{{ field }}</option>
          </select>
        </label>
        <label v-if="catalog.mode === 'anomaly'" class="field-body">
          <span class="caption">真实标签列</span>
          <select v-model="catalog.label" class="control" :disabled="locked">
            <option value="">无真实标签</option>
            <option v-for="field in dataset.data.fields.filter(name => name !== 'row_id')" :key="field" :value="field">{{ field }}</option>
          </select>
          <small>仅选择已知的 0/1 异常标签，不能同时用于检测。</small>
        </label>
        <template v-if="catalog.mode === 'completion'">
          <label class="field-body"><span class="caption">补全秩</span>
            <input class="control" v-model.trim="catalog.rank" inputmode="numeric" :disabled="locked"
              :placeholder="'自动选择，最大 ' + catalog.maxRank">
          </label>
          <label class="field-body"><span class="caption">最大迭代次数</span>
            <input class="control" v-model.trim="catalog.iterations" inputmode="numeric" :disabled="locked" placeholder="默认 250，范围 1–1000">
          </label>
          <label v-if="!catalog.controlled" class="field-body"><span class="caption">随机种子</span>
            <input class="control" v-model.trim="catalog.seed" inputmode="numeric" :disabled="locked">
          </label>
        </template>
      </div>
    </details>
    <div class="field-body spaced">
      <div class="line between">
        <label for="online-goal" class="caption">治理目标 <span class="muted">（选填，留空使用默认目标）</span></label>
        <button type="button" class="link" :disabled="locked" @click="catalog.goal = catalog.defaultGoal">
          <WandSparkles :size="15" />填入示例
        </button>
      </div>
      <div class="goal">
        <textarea id="online-goal" v-model="catalog.goal" class="control" rows="2" maxlength="500"
          aria-label="治理目标" :disabled="locked"
          :placeholder="catalog.defaultGoal"></textarea>
        <span>{{ catalog.goal.length }} / 500</span>
      </div>
    </div>
    <p v-if="attempted && !dataset.error && !dataset.busy && catalog.validation" class="message bad" role="alert">{{ catalog.validation }}</p>
    <div class="line between spaced submit">
      <p class="muted"><Info :size="15" />提交将发送到后端，可能产生模型用量。</p>
      <button type="submit" class="primary" :disabled="locked || !catalog.ready || tasks.uncertain">
        <Play :size="16" fill="currentColor" />{{ connection.sending ? '正在提交…' : '开始数据治理' }}
      </button>
    </div>
  </form>
  <TaskPanel :key="dataset.active ? 'upload:' + dataset.data?.id + ':' + dataset.index : catalog.caseId" ref="panel" />
  <dialog ref="confirmation" aria-labelledby="submit-title">
    <div class="line between">
      <h2 id="submit-title">核对治理任务</h2>
      <button class="icon-button" aria-label="关闭" @click="confirmation?.close()"><X :size="20" /></button>
    </div>
    <p class="spaced"><b>{{ sourceTitle }}</b> · {{ modeTitle }}</p>
    <p v-if="dataset.active && dataset.data?.sheet != null" class="muted">工作表 {{ dataset.data.sheets[dataset.data.sheet] }}</p>
    <p class="muted">{{ catalog.modelId || '跟随后端默认' }} · {{ catalog.selected?.model }}</p>
    <p class="message">{{ catalog.scope }}</p>
    <p v-if="Object.keys(catalog.params).length" class="muted">所选参数 {{ JSON.stringify(catalog.params) }}</p>
    <p class="note">{{ catalog.goal.trim() || catalog.defaultGoal }}</p>
    <p class="muted">服务地址 {{ apiBase }}</p>
    <p class="message warn">确认后将创建后端任务，可能调用模型并产生费用。当前接口不支持取消已提交的任务。</p>
    <div class="line end spaced">
      <button class="secondary" @click="confirmation?.close()">返回修改</button>
      <button class="primary" :disabled="locked" @click="send">确认提交</button>
    </div>
  </dialog>
</template>

<style scoped>
.presets { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 10px; }
.presets button { display: grid; grid-template-columns: auto 1fr; align-items: center; text-align: left;
  column-gap: 10px; border: 1px solid var(--line); border-radius: 9px; padding: 10px 14px; font-size: 14px; font-weight: 600; }
.presets svg { grid-row: span 2; color: var(--blue); }
.presets small { color: #61738f; font-size: 12px; line-height: 1.8; font-weight: 400; }
.presets button:hover:enabled, .presets [aria-pressed=true] { background: #f2f7ff; color: var(--blue); border-color: var(--blue); }
@media (max-width: 650px) {
  .presets { grid-template-columns: 1fr; gap: 6px; }
  .presets button { display: flex; padding: 9px 12px; }
  .presets small { margin-left: auto; }
}
.numeric { height:auto; min-height:86px; }
.sources { display: flex; border-radius: 9px; padding: 3px; background: #f0f4fb; }
.operations { width: fit-content; flex-wrap: wrap; gap: 3px; margin-top: 6px; }
.operations button { flex: 1 0 auto; }
.sources button { padding: 7px 16px; border-radius: 7px; color: #566887; font-size: 14px; }
.sources button[aria-pressed=true] { background: #fff; color: var(--blue); box-shadow: 0 1px 5px #1934611c; font-weight: 600; }
.controls .text-action { font-size: 13px; }
.service { margin-top: 16px; border-bottom: 1px solid #edf1f7; padding-bottom: 15px; }
.connect-error { display: grid; grid-template-columns: auto minmax(0, 1fr) auto; gap: 10px; align-items: start;
  border: 1px solid #f3debb; border-radius: 11px; line-height: 1.7; padding: 14px 16px; margin-top: 15px;
  font-size: 13px; color: #865113; background: #fff9ef; }
.connect-error > .lucide { margin-top: 2px; }
.connect-error b { font-size: 14px; }
.connect-error .line { align-self: center; gap: 16px; }
.connect-error .secondary { font-size: 13px; padding: 0 18px; min-height: 34px; background: #fff; }
.endpoint { color: #776957; }
@media (max-width: 700px) {
  .connect-error { grid-template-columns: auto minmax(0, 1fr); padding: 12px; }
  .connect-error .line { grid-column: 2; gap: 12px; }
}
.pick { position: relative; }
.pick .control { appearance: none; padding-inline: 40px 33px; cursor: pointer; text-overflow: ellipsis; }
.pick .lucide { top: 50%; transform: translateY(-50%); pointer-events: none; position: absolute; }
.pick .lucide:first-child { color: #4972c8; left: 14px; }
.pick .lucide:last-child { color: #627292; right: 12px; }
.goal { position: relative; }
.goal textarea { padding-bottom: 25px; resize: none; }
.goal span { position: absolute; right: 13px; bottom: 8px; font-size: 12px; color: #7686a1; }
.required { color: #a44632; font-size: 12px; font-weight: 400; }
.submit p { display: inline-flex; gap: 7px; align-items: center; }
@media (max-width: 600px) {
  .submit button { width: 100%; }
  .controls { gap: 9px; }
  .service { gap: 7px; }
}
</style>
