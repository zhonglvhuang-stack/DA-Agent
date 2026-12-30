<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'
import { missingRates, rateHint, wireMode } from '../api/catalog'
import { useCatalog } from '../stores/catalog'
import { useDataset } from '../stores/dataset'
import { useTasks } from '../stores/tasks'
import { modes } from '../stores/workbench'
import type { Mode } from '../types/governance'
import ModeSelector from './ModeSelector.vue'

const catalog = useCatalog()
const dataset = useDataset()
const tasks = useTasks()
const router = useRouter()
const dialog = ref<HTMLDialogElement>()
const mode = ref<Mode>(catalog.current?.modes[0] ?? 'diagnose')
const rate = ref('0.2')
const seed = ref('42')
const goal = ref('')
const attempted = ref(false)
const choice = computed(() => modes.find(item => item.id === mode.value)!)
const target = computed(() => goal.value.trim() || choice.value.example)
const available = computed(() => !dataset.active && catalog.current?.modes.includes(mode.value) &&
  catalog.selected?.configured && !catalog.loading && !tasks.busy && !tasks.uncertain)
const fraction = computed(() => missingRates.find(r => String(r) === rate.value))
const error = computed(() => {
  if (mode.value !== 'impute') return ''
  if (!fraction.value) return rateHint
  if (!seed.value || !Number.isSafeInteger(Number(seed.value)) || Number(seed.value) < 0 || Number(seed.value) > 4294967295) return '随机种子应为 0 至 4294967295 的整数。'
  return ''
})
function review() {
  attempted.value = true
  if (available.value && !error.value) dialog.value?.showModal()
}
function send() {
  dialog.value?.close()
  if (!available.value || error.value) return
  void tasks.submit({
    case_id: catalog.caseId, goal: target.value,
    mode: mode.value === 'diagnose' && catalog.current?.unified ? 'governance' : wireMode[mode.value],
    ...(catalog.modelId ? { model_id: catalog.modelId } : {}),
    ...(mode.value === 'impute' ? { params: { missing_rate: fraction.value, seed: Number(seed.value) } } : {}),
  }, catalog.current!.name + ' · ' + choice.value.name)
  void router.push('/')
}
</script>

<template>
  <details v-if="!dataset.active && catalog.current && !catalog.current.unified" class="card single">
    <summary>单项实验 · {{ catalog.current.name }}</summary>
    <p class="muted">沿用工作台选择的案例和模型。单项实验会单独创建任务，人工遮蔽仅用于评测。</p>
    <form @submit.prevent="review">
      <ModeSelector v-model="mode" backend :available="catalog.current.modes" :disabled="tasks.busy" />
      <div v-if="mode === 'impute'" class="line spaced">
        <label>缺失比例
          <select v-model="rate" class="control">
            <option v-for="r in missingRates" :key="r" :value="String(r)">{{ r * 100 }}%</option>
          </select>
        </label>
        <label>随机种子<input class="control" type="number" step="1" :value="seed"
          @input="seed = ($event.target as HTMLInputElement).value"></label>
      </div>
      <label class="field-body spaced">实验目标
        <input v-model="goal" class="control" :placeholder="choice.example" maxlength="500">
      </label>
      <p v-if="attempted && error" class="message bad" role="alert">{{ error }}</p>
      <button type="submit" :disabled="!available" class="primary spaced">开始单项实验</button>
    </form>
    <dialog ref="dialog" aria-label="核对实验任务">
      <h2>核对实验任务</h2>
      <p>{{ catalog.current.name }} · {{ choice.name }} · {{ catalog.selected?.model }}</p>
      <p v-if="mode === 'impute'">遮蔽率 {{ Number(rate) * 100 }}% · 随机种子 {{ seed }}</p>
      <p>{{ target }}</p>
      <p class="message warn">确认后将创建后端任务，可能产生模型费用。</p>
      <div class="line spaced">
        <button class="secondary" @click="dialog?.close()">返回修改</button>
        <button class="primary" :disabled="!available" @click="send">确认提交</button>
      </div>
    </dialog>
  </details>
</template>

<style scoped>
.single { overflow-wrap:anywhere }
summary { color:var(--blue);cursor:pointer;font-weight:600 }
p { margin-top:12px;line-height:1.6 }
label { display:grid;gap:6px;min-width:0 }
dialog { width:min(460px,92vw);margin:auto;border:none;border-radius:14px;color:inherit;padding:24px }
dialog::backdrop { background:#162b4c66 }
</style>
