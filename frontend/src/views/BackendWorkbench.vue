<script setup lang="ts">
import { computed, nextTick, ref } from 'vue'
import {
  BrainCircuit, ChevronDown, Database, Info, Play, Plus, RefreshCw, RotateCcw,
  SlidersHorizontal, Unplug, WandSparkles, X,
} from '@lucide/vue'
import PageHeading from '../components/PageHeading.vue'
import ModeSelector from '../components/ModeSelector.vue'
import TaskPanel from '../components/TaskPanel.vue'
import DatasetUpload from '../components/DatasetUpload.vue'
import { useDataset } from '../stores/dataset'
import { modes } from '../stores/workbench'
import { useConnection } from '../stores/connection'
import { useCatalog } from '../stores/catalog'
import { useTasks } from '../stores/tasks'
import { apiBase } from '../api/http'
import { missingRates } from '../api/catalog'

const connection = useConnection()
const catalog = useCatalog()
const tasks = useTasks()
const dataset = useDataset()
const sourceTitle = computed(() => dataset.active ? dataset.data?.filename : catalog.current?.name)
function chooseSource(upload: boolean) {
  if (dataset.active === upload || connection.sending) return
  tasks.clearCurrent()
  dataset.reset()
  dataset.active = upload
  attempted.value = false
  catalog.mode = 'diagnose'
  catalog.goal = upload ? '' : catalog.current?.goal ?? ''
  if (!upload) catalog.selectCase(catalog.caseId)
}
const confirmation = ref<HTMLDialogElement>()
const panel = ref<InstanceType<typeof TaskPanel>>()
const attempted = ref(false)
const locked = computed(() => catalog.loading || tasks.busy)
// Reconcile the selected option after Vue has updated the asynchronous option lists.
const archived = computed(() => catalog.cases.length > 0 && !!catalog.caseId && !catalog.current)
const caseChoice = computed({
  get: () => catalog.current?.id ?? (archived.value ? catalog.caseId : ''),
  set: (id: string) => catalog.selectCase(id),
})
const modelChoice = computed({
  get: () => catalog.directory.models.length ? catalog.modelId : '',
  set: (id: string) => { catalog.modelId = id },
})
const selection = computed(() => modes.find(item => item.id === catalog.mode)!)
const modeTitle = computed(() => catalog.mode === 'diagnose' ? '数据诊断' : selection.value.name)
const sourceName = (value: string) => ({ mock: '模拟', live: '实时', synthetic: '合成数据' }[value] ?? value)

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
  <PageHeading title="数据治理工作台" description="选择预置案例或上传文件，提交或查询治理任务。" />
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
          :aria-pressed="dataset.active === Boolean(i)" @click="chooseSource(Boolean(i))">{{ label }}</button>
      </div>
    </div>
    <DatasetUpload v-if="dataset.active" :locked="connection.sending" />
    <div class="columns spaced">
      <div v-if="!dataset.active" class="field-body">
        <label class="caption" for="online-case">数据案例</label>
        <div class="pick">
          <Database :size="18" />
          <select id="online-case" class="control" v-model="caseChoice" :disabled="catalog.loading || connection.sending || !catalog.cases.length">
            <option value="" disabled>{{ catalog.cases.length ? '选择后端案例' : '等待案例目录' }}</option>
            <option v-if="archived" :value="catalog.caseId" disabled>历史案例 · {{ catalog.caseId }}</option>
            <option v-for="item in catalog.cases" :key="item.id" :value="item.id" :disabled="!item.modes.length">
              {{ item.name }}
            </option>
          </select>
          <ChevronDown :size="17" />
        </div>
        <p v-if="catalog.current" class="muted">{{ catalog.current.id }} · {{ sourceName(catalog.current.source) }}</p>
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
    <ModeSelector v-if="!dataset.active" v-model="catalog.mode" backend :available="catalog.current?.modes" :disabled="locked" />
    <p v-else class="message">数据质量诊断 · 仅检查问题并提供复核建议，不会修改原文件。</p>
    <p v-if="!dataset.active && catalog.current?.reason" class="message warn">{{ catalog.current.reason }}</p>
    <details v-if="catalog.mode === 'impute'" class="spaced">
      <summary>补全参数（选填）</summary>
      <div class="columns spaced">
        <div class="field-body">
          <label class="caption" for="missing-rate">缺失比例</label>
          <select id="missing-rate" v-model="catalog.missingRate" class="control" :disabled="locked">
            <option value="">使用后端默认值</option>
            <option v-for="rate in missingRates" :key="rate" :value="String(rate)">{{ rate * 100 }}%</option>
          </select>
        </div>
        <label class="field-body"><span class="caption">随机种子</span>
          <input class="control" type="number" step="1" placeholder="例如 42，留空采用后端默认值"
            :value="catalog.seed" :disabled="locked" @input="catalog.seed = ($event.target as HTMLInputElement).value">
        </label>
      </div>
    </details>
    <div class="field-body spaced">
      <div class="line between">
        <label for="online-goal" class="caption">治理目标 <span v-if="!dataset.active" class="required">必填</span></label>
        <button type="button" class="link" :disabled="locked" @click="catalog.goal = !dataset.active && catalog.current?.goal || selection.example">
          <WandSparkles :size="15" />填入示例
        </button>
      </div>
      <div class="goal">
        <textarea id="online-goal" v-model="catalog.goal" class="control" rows="2" maxlength="500"
          :aria-required="!dataset.active" aria-label="治理目标" :disabled="locked"
          :placeholder="dataset.active ? '检查缺失值、重复记录和数值离群点' : '描述希望解决的问题，避免填写密钥和敏感资料…'"></textarea>
        <span>{{ catalog.goal.length }} / 500</span>
      </div>
    </div>
    <p v-if="attempted && catalog.validation" class="message bad" role="alert">{{ catalog.validation }}</p>
    <div class="line between spaced submit">
      <p class="muted"><Info :size="15" />提交将发送到后端，可能产生模型用量。</p>
      <button type="submit" class="primary" :disabled="locked || !catalog.ready || tasks.uncertain">
        <Play :size="16" fill="currentColor" />{{ connection.sending ? '正在提交…' : '提交任务' }}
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
    <p v-if="!dataset.active && catalog.payload().params" class="muted">补全参数 {{ JSON.stringify(catalog.payload().params) }}</p>
    <p class="note">{{ catalog.payload().goal }}</p>
    <p class="muted">服务地址 {{ apiBase }}</p>
    <p class="message warn">确认后将创建后端任务，可能调用模型并产生费用。当前接口不支持取消已提交的任务。</p>
    <div class="line end spaced">
      <button class="secondary" @click="confirmation?.close()">返回修改</button>
      <button class="primary" :disabled="locked" @click="send">确认提交</button>
    </div>
  </dialog>
</template>

<style scoped>
.sources { display: flex; border-radius: 9px; padding: 3px; background: #f0f4fb; }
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
