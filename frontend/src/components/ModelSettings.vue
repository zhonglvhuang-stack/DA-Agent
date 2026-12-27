<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, shallowRef } from 'vue'
import { FlaskConical, KeyRound, Pencil, Plus, RefreshCw, Settings2, Trash2, X } from '@lucide/vue'
import { apiBase, ApiError, explain, secureTransport } from '../api/http'
import { modelConfigs, type ConfigChanges, type ConfigCreate, type ConfigView } from '../api/modelConfigs'
import { useCatalog } from '../stores/catalog'
import { useConnection } from '../stores/connection'
import ModelConfigForm from './ModelConfigForm.vue'

const connection = useConnection()
const catalog = useCatalog()
const drawer = ref<HTMLDialogElement>()
const token = ref<HTMLInputElement>()
const response = ref<HTMLElement>()
const editor = ref(connection.settingsOpen === 'add')
const editing = shallowRef<ConfigView>()
const records = shallowRef<ConfigView[]>()
const notice = ref('')
const problem = ref(false)
const pending = ref('')
const busy = computed(() => !!pending.value)
const controller = new AbortController()
const secure = !!apiBase && secureTransport(apiBase) && window.isSecureContext
const trusted = ref(false)
const allowed = computed(() => !!apiBase && (secure || trusted.value))
type AdminApi = ReturnType<typeof modelConfigs>

function forgetCredentials() {
  controller.abort()
  if (token.value) token.value.value = ''
  connection.settingsOpen = null
}
onMounted(() => {
  drawer.value?.showModal()
  window.addEventListener('pagehide', forgetCredentials)
})
onBeforeUnmount(() => {
  window.removeEventListener('pagehide', forgetCredentials)
  controller.abort()
  if (token.value) token.value.value = ''
})
function close() {
  if (busy.value && !window.confirm('关闭会停止等待响应，已发出的操作可能仍会完成。确认关闭？')) return
  drawer.value?.close()
  connection.settingsOpen = null
}
function invalidate() {
  notice.value = ''
  records.value = undefined
  if (editing.value) openEditor(false)
}
function changeTrust() {
  if (token.value) token.value.value = ''
  invalidate()
  if (!trusted.value) openEditor(false)
}
function openEditor(open: boolean, item?: ConfigView) {
  notice.value = ''
  editing.value = item
  editor.value = open
  drawer.value?.scrollTo(0, 0)
  if (open) void nextTick(() => drawer.value?.querySelector<HTMLInputElement>('.editor input')?.focus({ preventScroll: true }))
}
function tell(message: string, error = false) {
  notice.value = message
  problem.value = error
  void nextTick(() => response.value?.scrollIntoView({ block: 'nearest' }))
}
async function run(label: string, action: (api: AdminApi) => Promise<void>, write = false) {
  if (busy.value || !allowed.value) return
  const auth = token.value?.value.trim()
  if (!auth) {
    token.value?.focus()
    tell('请先填写团队后端的管理员令牌。', true)
    return
  }
  pending.value = label
  notice.value = ''
  try {
    await action(modelConfigs(auth, controller.signal))
  } catch (error) {
    if (controller.signal.aborted) return
    if (error instanceof ApiError && (error.status === 401 || error.status === 403)) invalidate()
    const unsure = write && (!(error instanceof ApiError) || !error.status || error.status >= 500)
    tell(explain(error) + (unsure ? ' 操作结果未确认，请先重新读取配置，避免重复写入。' : ''), true)
  } finally {
    pending.value = ''
  }
}
function load() {
  void run('正在读取配置…', async api => { records.value = await api.list() })
}
function edit(id: string) {
  void run('正在读取配置详情…', async api => openEditor(true, await api.get(id)))
}
async function updated(api: AdminApi, message: string) {
  if (controller.signal.aborted) return
  openEditor(false)
  void catalog.refresh()
  records.value = undefined
  try {
    records.value = await api.list()
    tell(message)
  } catch {
    tell(message + ' 配置列表未能刷新，请重新读取。', true)
  }
}
function save(body: ConfigCreate | ConfigChanges) {
  const id = editing.value?.id
  void run('正在保存配置…', async api => {
    const saved = id ? await api.update(id, body) : await api.create(body as ConfigCreate)
    await updated(api, '已保存配置「' + saved.id + '」。')
  }, true)
}
function test(config: ConfigCreate | string) {
  const name = typeof config === 'string' ? config : config.model + ' · ' + config.base_url
  if (!window.confirm('确认测试「' + name + '」？将向模型服务发送一次测试请求，可能产生费用。')) return
  void run('正在等待模型响应…', async api => {
    const result = await api.test(config)
    const detail = [result.ok ? '连接成功' : '连接失败', result.model, result.elapsed + ' ms']
    if (result.status) detail.push('HTTP ' + result.status)
    tell(detail.join(' · ') + (result.hint ? '。' + result.hint : ''), !result.ok)
  })
}
function toggle(item: ConfigView) {
  const action = item.enabled ? '停用' : '启用'
  if (!window.confirm('确认' + action + '共享配置「' + item.id + '」？这会影响工作台的可选模型。')) return
  void run('正在修改启用状态…', async api => {
    await api.update(item.id, { enabled: !item.enabled })
    await updated(api, '已' + action + '「' + item.id + '」。')
  }, true)
}
function remove(id: string) {
  if (!window.confirm('确认从团队后端删除配置「' + id + '」？此操作无法撤销，已提交的任务历史会保留。')) return
  void run('正在删除配置…', async api => {
    await api.remove(id)
    await updated(api, '已删除配置「' + id + '」。')
  }, true)
}
</script>

<template>
  <dialog ref="drawer" class="remote settings" aria-labelledby="settings-heading" @cancel.prevent="close">
    <div class="line between title">
      <h2 id="settings-heading"><Settings2 :size="21" />模型配置</h2>
      <button class="icon-button" aria-label="关闭模型配置" @click="close"><X :size="20" /></button>
    </div>
    <p class="muted">团队后端 {{ apiBase || '地址无效' }}</p>
    <div v-if="!secure" class="message warn">
      <b>当前连接使用明文 HTTP。</b> 正式密钥请通过 HTTPS 管理。
      <label class="check consent">
        <input v-model="trusted" type="checkbox" :disabled="busy || !apiBase" @change="changeTrust">
        我已确认是受信的隔离联调环境，仅使用临时测试凭证。
      </label>
    </div>
    <div class="field-body spaced">
      <label for="admin-token" class="caption"><KeyRound :size="15" />管理员令牌</label>
      <input id="admin-token" ref="token" class="control" type="password" autocomplete="off" :disabled="!allowed || busy"
        placeholder="X-Admin-Token" @input="invalidate">
      <p class="muted">仅用于团队后端的管理请求，关闭窗口即清空。普通任务无需令牌。</p>
    </div>
    <div class="body">
      <ModelConfigForm v-if="editor" :existing="editing" :busy="busy" :allowed="allowed"
        :save="save" :test="test" @back="openEditor(false)" @change="notice = ''" />
      <template v-else>
        <div class="line between">
          <button class="secondary" :disabled="!allowed || busy" @click="load"><RefreshCw :size="15" />读取配置</button>
          <button class="primary" :disabled="busy" @click="openEditor(true)"><Plus :size="16" />添加 API</button>
        </div>
        <p v-if="!records" class="message">输入管理员令牌后，点击「读取配置」查看已启用和已停用的模型。</p>
        <p v-else-if="!records.length" class="message">暂无模型配置，可添加供应商 API。</p>
      </template>
      <div ref="response" aria-live="polite">
        <p v-if="pending" class="message">{{ pending }}</p>
        <p v-else-if="notice" class="message" :class="problem ? 'bad' : 'ok'" :role="problem ? 'alert' : 'status'">{{ notice }}</p>
      </div>
      <template v-if="!editor && records">
        <article v-for="item in records" :key="item.id" class="record" :aria-label="item.id">
          <div class="line between">
            <h3>{{ item.id }}</h3>
            <span class="badge" :class="item.enabled ? 'ok' : 'warn'">{{ item.enabled ? '已启用' : '已停用' }}</span>
          </div>
          <p>{{ item.model }}</p>
          <p class="muted">{{ item.base_url }}</p>
          <p class="muted">{{ item.has_api_key ? '已配置密钥' : '未配置密钥' }} · 超时 {{ item.timeout }}</p>
          <div class="line buttons">
            <button class="link" :disabled="busy" @click="test(item.id)"><FlaskConical :size="14" />测试连接</button>
            <button class="link" :disabled="busy" @click="edit(item.id)"><Pencil :size="14" />编辑</button>
            <button class="link" :disabled="busy" @click="toggle(item)">{{ item.enabled ? '停用' : '启用' }}</button>
            <button class="link danger" :disabled="busy" @click="remove(item.id)"><Trash2 :size="14" />删除</button>
          </div>
        </article>
      </template>
    </div>
  </dialog>
</template>

<style scoped>
dialog.settings { width: min(100vw, 570px); max-width: 100vw; height: 100dvh; max-height: 100dvh; margin: 0 0 0 auto; border-radius: 18px 0 0 18px; padding: 0 25px 30px; overscroll-behavior: contain; }
.title { position: sticky; z-index: 2; top: 0; background: white; padding: 20px 0 12px; }
.consent { margin-top: 8px; }
.settings .caption { display: inline-flex; gap: 7px; align-items: center; }
.body { margin-top: 19px; padding-top: 20px; border-top: 1px solid var(--line); }
.record { border: 1px solid #e0e7f3; border-radius: 12px; padding: 16px; margin-top: 16px; display: grid; gap: 6px; }
.record h3 { font-size: 15px; }
.buttons { gap: 17px; border-top: 1px solid #edf0f5; padding-top: 12px; margin-top: 6px; }
@media (max-width: 600px) {
  dialog.settings { border-radius: 0; padding: 0 16px 25px; }
  .buttons { gap: 11px; }
}
</style>
