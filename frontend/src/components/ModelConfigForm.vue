<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ArrowLeft, FlaskConical, Save } from '@lucide/vue'
import { validProvider, type ConfigChanges, type ConfigCreate, type ConfigView } from '../api/modelConfigs'
import { secureTransport } from '../api/http'

const props = defineProps<{
  existing?: ConfigView
  busy: boolean
  allowed: boolean
  save: (data: ConfigCreate | ConfigChanges) => void
  test: (data: ConfigCreate) => void
}>()
const emit = defineEmits<{ back: [], change: [] }>()
const name = ref('')
const baseUrl = ref(props.existing?.base_url ?? '')
const model = ref(props.existing?.model ?? '')
const timeout = ref<number | ''>(props.existing?.timeout ?? 20)
const enabled = ref(props.existing?.enabled ?? true)
const keyInput = ref<HTMLInputElement>()
const keyAction = ref<'keep' | 'replace' | 'clear'>('keep')
const error = ref('')
const providerInsecure = computed(() => validProvider(baseUrl.value.trim()) && !secureTransport(baseUrl.value.trim()))

watch([baseUrl, model, name, timeout, enabled, keyAction], invalidate)
function invalidate() {
  error.value = ''
  emit('change')
}
function submit(test = false) {
  if (props.busy || !props.allowed) return
  invalidate()
  const base = baseUrl.value.trim()
  const modelName = model.value.trim()
  const alias = name.value.trim()
  const key = keyInput.value?.value.trim()
  const old = props.existing
  if (!validProvider(base)) error.value = '请填写完整的 HTTP 或 HTTPS 根地址，不要包含账号、密码、查询参数或片段。'
  else if (!modelName || modelName.length > 255) error.value = '请填写 1 至 255 个字符的模型名称。'
  else if (alias && !/^[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}$/.test(alias)) error.value = '别名须以字母或数字开头，限 64 个英文字母、数字、点、下划线或连字符。'
  else if (!timeout.value || timeout.value <= 0 || timeout.value > 120) error.value = '超时必须大于 0 且不超过 120。'
  else if (old && keyAction.value === 'replace' && !key) error.value = '请选择保留密钥，或输入要替换的新密钥。'
  else if (old?.has_api_key && keyAction.value === 'keep' && new URL(old.base_url).origin !== new URL(base).origin) {
    error.value = '供应商地址已更换，请为新地址替换或清除密钥，避免将原密钥发给其他服务。'
  }
  if (error.value) return
  const fields = { base_url: base, model: modelName, timeout: Number(timeout.value), enabled: enabled.value }
  if (providerInsecure.value && (key || (old?.has_api_key && keyAction.value === 'keep'))
    && !window.confirm('供应商地址 ' + base + ' 使用 HTTP，密钥可能明文传输。仅限受信的隔离测试环境，确认继续？')) return
  if (old) {
    const changes: ConfigChanges = {}
    if (fields.base_url !== old.base_url) changes.base_url = fields.base_url
    if (fields.model !== old.model) changes.model = fields.model
    if (fields.timeout !== old.timeout) changes.timeout = fields.timeout
    if (fields.enabled !== old.enabled) changes.enabled = fields.enabled
    if (keyAction.value === 'replace' && key) changes.api_key = key
    if (keyAction.value === 'clear') {
      if (!window.confirm('确认清除配置「' + old.id + '」现有的供应商密钥？保存后无法从页面恢复。')) return
      changes.api_key = null
    }
    if (!Object.keys(changes).length) {
      error.value = '没有需要保存的改动。'
      return
    }
    props.save(changes)
  } else {
    const body: ConfigCreate = { ...fields, ...(alias ? { name: alias } : {}), ...(key ? { api_key: key } : {}) }
    if (test) props.test(body)
    else props.save(body)
  }
}
</script>

<template>
  <form class="editor" autocomplete="off" novalidate @submit.prevent="submit()">
    <div class="line between">
      <h3>{{ existing ? '编辑配置 · ' + existing.id : '添加模型 API' }}</h3>
      <button type="button" class="link" :disabled="busy" @click="emit('back')"><ArrowLeft :size="15" />返回列表</button>
    </div>
    <fieldset :disabled="busy">
      <label v-if="!existing" class="field-body"><span class="caption">配置别名（选填）</span>
        <input v-model="name" class="control" maxlength="64" placeholder="例如 team-model，留空由后端自动生成" spellcheck="false">
      </label>
      <label class="field-body"><span class="caption">API 根地址</span>
        <input v-model="baseUrl" class="control" type="url" required maxlength="1024" spellcheck="false" placeholder="https://api.example.com/v1">
      </label>
      <p v-if="providerInsecure" class="muted danger">此供应商地址使用明文 HTTP，请优先使用 HTTPS。</p>
      <p v-else class="muted">填写兼容 Chat Completions 的供应商地址，请勿填写团队后端的 /docs 地址。</p>
      <label class="field-body"><span class="caption">模型名称</span>
        <input v-model="model" class="control" required maxlength="255" spellcheck="false" placeholder="供应商提供的模型标识">
      </label>
      <label v-if="existing" class="field-body"><span class="caption">密钥处理</span>
        <select v-model="keyAction" class="control">
          <option value="keep">{{ existing.has_api_key ? '保留现有密钥' : '保持未设置' }}</option>
          <option value="replace">替换密钥</option>
          <option v-if="existing.has_api_key" value="clear">清除密钥</option>
        </select>
      </label>
      <label v-if="!existing || keyAction === 'replace'" class="field-body">
        <span class="caption">{{ existing ? '新供应商密钥' : '供应商密钥（选填）' }}</span>
        <input ref="keyInput" type="password" class="control" :disabled="!allowed" autocomplete="new-password"
          placeholder="API Key，仅发送到团队后端" @input="invalidate">
      </label>
      <div class="columns">
        <label class="field-body"><span class="caption">超时（0 到 120，不含 0）</span>
          <input v-model.number="timeout" class="control" type="number" step="any" min="0" max="120" required>
        </label>
        <label class="check switch"><input v-model="enabled" type="checkbox">启用此配置</label>
      </div>
    </fieldset>
    <p v-if="error" class="message bad" role="alert">{{ error }}</p>
    <p class="muted spaced">{{ existing ? '保存后可在列表中单独测试连接。' : '测试会发起一次模型调用，可能产生费用。保存时不会自动测试。' }}</p>
    <div class="line end spaced">
      <button v-if="!existing" type="button" class="secondary" :disabled="busy || !allowed" @click="submit(true)">
        <FlaskConical :size="16" />测试连接
      </button>
      <button type="submit" class="primary" :disabled="busy || !allowed">
        <Save :size="16" />{{ existing ? '保存修改' : '保存配置' }}
      </button>
    </div>
  </form>
</template>

<style scoped>
h3 { font-size: 17px; }
fieldset { display: grid; gap: 15px; margin: 17px 0 0; padding: 0; border: none; min-width: 0; }
fieldset > p { margin-top: -9px; }
.switch { align-self: end; padding-block: 10px; }
</style>
