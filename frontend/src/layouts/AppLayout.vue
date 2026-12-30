<script setup lang="ts">
import { onUnmounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import {
  CircleHelp, History, Menu, PanelLeftClose, PanelLeftOpen, Settings2, X,
} from '@lucide/vue'
import { navigation } from '../router'
import { useWorkbench, type PreviewRecord } from '../stores/workbench'
import { standalone, useConnection } from '../stores/connection'

const router = useRouter()
const workbench = useWorkbench()
const connection = useConnection()
const standaloneLabel = window.location.protocol === 'file:' ? '离线演示' : '公开演示'
const statusText = { idle: '尚未连接', loading: '连接中', ready: '服务可用', partial: '部分服务异常', error: '连接失败' }
const collapsed = ref(false)
const mobileMenu = ref(false)
const mobile = window.matchMedia('(max-width: 880px)')
function closeMenu() { mobileMenu.value = false }
mobile.addEventListener('change', closeMenu)
onUnmounted(() => mobile.removeEventListener('change', closeMenu))
const modal = ref<HTMLDialogElement>()
const panel = ref<'guide' | 'history'>('guide')

function showPanel(name: typeof panel.value) {
  mobileMenu.value = false
  panel.value = name
  modal.value?.showModal()
}

function restore(record: PreviewRecord) {
  workbench.setDraft(record)
  modal.value?.close()
  router.push('/')
}
</script>

<template>
  <div class="shell" :class="{ collapsed, 'mobile-open': mobileMenu }"
    @keydown.esc="mobileMenu = false">
    <div v-if="mobileMenu" class="scrim" @click="mobileMenu = false"></div>
    <aside id="sidebar" aria-label="主导航">
      <div class="brand">
        <img src="/brand.svg" alt="" width="35" height="35">
        <span>DA-Agent</span>
        <button class="icon-button mobile-only" aria-label="关闭导航" @click="mobileMenu = false"><X /></button>
      </div>
      <nav>
        <RouterLink v-for="item in navigation" :key="item.path" :to="item.path"
          :title="item.title" :aria-label="item.title" @click="mobileMenu = false">
          <component :is="item.icon" :size="20" />
          <span>{{ item.title }}</span>
        </RouterLink>
      </nav>
      <div class="sidebar-tools">
        <button v-if="connection.online" aria-label="模型配置" title="模型配置"
          @click="closeMenu(); connection.settingsOpen = 'list'">
          <Settings2 :size="19" /><span>模型配置</span>
        </button>
        <button v-else aria-label="预演记录" title="预演记录" @click="showPanel('history')">
          <History :size="19" /><span>预演记录</span>
        </button>
        <button class="collapse" :aria-label="collapsed ? '展开侧栏' : '收起侧栏'"
          :title="collapsed ? '展开侧栏' : '收起侧栏'" @click="collapsed = !collapsed">
          <PanelLeftOpen v-if="collapsed" :size="19" />
          <PanelLeftClose v-else :size="19" /><span>收起侧栏</span>
        </button>
      </div>
    </aside>
    <div class="workspace" :inert="mobileMenu">
      <header>
        <button class="icon-button mobile-only" aria-controls="sidebar" aria-label="打开导航"
          :aria-expanded="mobileMenu" @click="mobileMenu = true"><Menu /></button>
        <strong>智能数据治理平台</strong>
        <span v-if="standalone" class="status"><i></i>{{ standaloneLabel }}</span>
        <div v-else class="mode-switch" role="group" aria-label="数据来源">
          <button :aria-pressed="connection.online" :disabled="connection.sending"
            :title="connection.online ? statusText[connection.state] : '切换到后端联调'"
            @click="!connection.online && connection.switchMode()">
            <i v-if="connection.online" :class="connection.state"></i>后端联调
          </button>
          <button :aria-pressed="!connection.online" :disabled="connection.sending"
            @click="connection.online && connection.switchMode()">离线演示</button>
        </div>
        <button class="guide" aria-label="使用指南" @click="showPanel('guide')">
          <CircleHelp :size="18" /><span>使用指南</span>
        </button>
        <span class="avatar" aria-hidden="true">DA</span>
      </header>
      <main><div class="content"><slot /></div></main>
    </div>
    <dialog ref="modal" aria-labelledby="panel-title" @click.self="modal?.close()">
      <div class="dialog-inner">
        <div class="card-heading">
          <h2 id="panel-title">{{ panel === 'guide' ? '使用指南' : '预演记录' }}</h2>
          <button class="icon-button" aria-label="关闭" @click="modal?.close()"><X :size="20" /></button>
        </div>
        <template v-if="panel === 'guide' && connection.online">
          <ol class="guide-list">
            <li>在工作台选择数据和模型，核对当前服务支持的治理范围。跟随默认时由后端决定运行模型。</li>
            <li>填写治理目标并核对任务。确认提交可能调用模型并产生用量。</li>
            <li>保留返回的任务编号。暂停查询或切换至离线演示不会取消后端任务。刷新后可按编号继续查询。</li>
            <li>从侧栏查看后端返回的数据和报告。请留意待复核状态以及数据和规划来源。</li>
            <li>成功取得结果后自动保存。点击标题旁的「历史结果」可回看本浏览器的记录或导出 JSON。共享设备上请留意数据隐私。</li>
            <li>管理员可在「模型配置」中管理模型 API。普通任务无需输入任何密钥。</li>
          </ol>
        </template>
        <template v-else-if="panel === 'guide'">
          <ol class="guide-list">
            <li>在工作台选择示例数据集。</li>
            <li>填写治理目标或点击「填入示例」。自动预演会在报告中记录目标，示例计算始终使用固定规则。</li>
            <li>点击「开始数据治理」依次预演诊断、异常检测、按需补全、验证和报告生成。需要逐步讲解时可选「分步预演」。在「智能诊断 → 异常数据」中查看异常分布和原行证据。</li>
            <li>从侧栏查看数据、诊断证据、实验和评测结果。治理报告页可下载本地文本报告。</li>
            <li>「预演记录」保留本次页面最近 10 次配置。已完成的自动预演保存在「历史结果」，刷新后可继续查看。</li>
          </ol>
          <p class="hint">全部数据均为合成样例。浏览器在本地计算示例指标，离线演示不会调用团队后端。</p>
        </template>
        <template v-else>
          <p class="hint">{{ workbench.history.length ? '选择一条记录恢复配置。刷新页面后记录会清空。' : '暂无预演记录。在工作台开始治理后，配置将暂存在这里。' }}</p>
          <button v-for="entry in workbench.history" :key="entry.time" class="record" @click="restore(entry)">
            <b>{{ entry.dataset }} · 智能治理</b>
            <time>{{ new Date(entry.time).toLocaleTimeString('zh-CN') }}</time>
            <span>{{ entry.goal || '未填写目标' }}</span>
          </button>
        </template>
      </div>
    </dialog>
  </div>
</template>

<style scoped>
.shell { --sidebar: 222px; }
aside {
  position: fixed; inset: 0 auto 0 0; width: var(--sidebar); z-index: 5;
  display: flex; flex-direction: column; background: #fff; border-right: 1px solid var(--line);
  overflow-y: auto;
}
.brand { display: flex; align-items: center; gap: 10px; padding: 0 28px; min-height: 72px; font-size: 23px; font-weight: 750; letter-spacing: -.75px; color: #162549; }
.brand button { margin-left: auto; }
nav, .sidebar-tools { padding: 19px 16px; display: grid; gap: 7px; }
nav a, .sidebar-tools button {
  display: flex; align-items: center; gap: 15px; padding: 0 20px; border-radius: 9px;
  height: 47px; font-weight: 500; color: #525f76; font-size: 15px; text-decoration: none;
}
nav a:hover, .sidebar-tools button:hover, .record:hover { color: var(--blue); background: #f5f8ff; }
nav a.router-link-exact-active { background: #eaf1ff; color: var(--blue); font-weight: 600; }
.sidebar-tools { margin-top: auto; gap: 5px; padding-bottom: 16px; }
.sidebar-tools button { height: 42px; font-size: 14px; }
.sidebar-tools::before { content: ''; height: 1px; background: var(--line); margin: 0 5px 9px; }
.workspace { margin-left: var(--sidebar); }
header {
  height: 68px; display: flex; align-items: center; padding: 0 clamp(24px,3.1vw,58px);
  border-bottom: 1px solid var(--line); background: #fff; gap: 23px;
}
header strong { font-size: 17px; font-weight: 600; color: #202d46; letter-spacing: .4px; }
.status, .guide { display: inline-flex; align-items: center; gap: 8px; color: #4b5970; font-size: 14px; }
.status { margin-left: auto; }
.mode-switch { display: flex; margin-left: auto; padding: 3px; background: #f0f4fa; border-radius: 10px; }
.mode-switch button { display: inline-flex; align-items: center; gap: 8px; padding: 8px 14px; color: #596983; font-size: 13px; line-height: 18px; border-radius: 8px; white-space: nowrap; }
.mode-switch button[aria-pressed="true"] { background: #fff; box-shadow: 0 1px 4px #27498b1c; font-weight: 600; color: #235fe5; }
.mode-switch i { width: 7px; height: 7px; background: #9baac1; border-radius: 50%; }
.mode-switch .ready { background: #10af83; }
.mode-switch .partial { background: #ec991d; }
.mode-switch .error { background: #d54545; }
.status i { width: 7px; height: 7px; border-radius: 50%; background: #13b87f; box-shadow: 0 0 0 4px #e9faf4; margin-right: 2px; }
.guide { position: relative; padding-left: 23px; }
.guide::before { content: ''; width: 1px; height: 18px; background: #e1e6ef; position: absolute; left: 0; }
.guide:hover { color: var(--blue); }
.avatar { width: 35px; height: 35px; display: grid; place-items: center; border-radius: 50%; color: #295edc; background: linear-gradient(125deg, #e7f4ff, #c8dbff); font-size: 14px; font-weight: 650; }
main { min-height: calc(100vh - 68px); background: radial-gradient(ellipse 60% 260px at 78% 0%, #e5edff, transparent), linear-gradient(#eff5ff, var(--bg) 290px); }
.content { max-width: 1280px; margin: auto; padding: 0 clamp(24px,3.1vw,58px) 36px; }
.mobile-only, .scrim { display: none; }
dialog { margin: auto; width: min(92vw, 500px); border: none; padding: 0; border-radius: 18px; color: inherit; box-shadow: 0 20px 80px #0a234338; }
dialog::backdrop, .scrim { background: #12264c55; }
.dialog-inner { padding: 24px; }
.guide-list { padding-inline-start: 23px; line-height: 1.8; color: #44516b; }
.guide-list li { margin-top: 10px; }
.hint { color: var(--muted); line-height: 1.7; margin: 14px 0 0; }
.record { width: 100%; display: grid; text-align: left; gap: 6px; padding: 15px 4px; border-top: 1px solid var(--line); }
.record:first-of-type { margin-top: 16px; }
.record time { grid-column: 2; font-size: 13px; color: var(--muted); justify-self: end; }
.record span { grid-column: 1/-1; color: var(--muted); overflow-wrap: anywhere; }
@media (min-width: 881px) {
  .collapsed { --sidebar: 78px; }
  .collapsed aside span { display: none; }
  .collapsed .brand, .collapsed nav a, .collapsed .sidebar-tools button { padding: 0; justify-content: center; }
}
@media (min-width: 881px) and (max-width: 1100px) {
  .shell:not(.collapsed) { --sidebar: 194px; }
  .brand { font-size: 21px; white-space: nowrap; padding: 0 20px; }
}
@media (min-width: 881px) and (max-height: 870px) {
  header { height: 60px; }
  main { min-height: calc(100vh - 60px); }
  .content { padding-bottom: 15px; }
}
@media (max-width: 880px) {
  .shell, .shell:not(.collapsed) { --sidebar: 235px; }
  .workspace { margin-left: 0; }
  .brand { padding: 0 19px; }
  header { padding: 0 18px; gap: 14px; height: 60px; }
  .mobile-only { display: grid; }
  .sidebar-tools .collapse { display: none; }
  aside { display: none; }
  .mobile-open aside { display: flex; }
  .scrim { display: block; inset: 0; position: fixed; z-index: 4; }
  .guide { padding-left: 14px; }
  .content { padding: 0 18px 24px; }
  main { min-height: calc(100vh - 60px); }
}
@media (max-width: 600px) {
  header { gap: 10px; padding: 0 14px 0 9px; }
  header strong { font-size: 15px; }
  .mode-switch button { padding-inline: 9px; font-size: 12px; }
  header:has(.mode-switch) strong { display: none; }
  .mode-switch { margin-inline: auto; }
  .guide span, .guide::before, .avatar { display: none; }
  .guide { padding-left: 2px; }
  .status { font-size: 12px; gap: 6px; }
  .content { padding-inline: 13px; }
}
@media (max-width: 354px) { .status { display: none; } .guide { margin-left: auto; } }
</style>
