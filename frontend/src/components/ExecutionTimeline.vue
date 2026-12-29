<script setup lang="ts">
import { computed } from 'vue'
import { BadgeCheck, ChevronDown, Circle, CircleAlert, CircleCheck, CircleDashed, CircleX, Clock3, ListTree, Wrench } from '@lucide/vue'
import type { Execution, EventStatus } from '../types/diagnosis'

const props = defineProps<{ execution?: Execution, sample?: boolean, stage?: string, running?: boolean }>()
const badges = {
  planned: ['已规划', CircleDashed], queued: ['等待中', Circle], running: ['执行中', Clock3],
  done: ['已完成', CircleCheck], passed: ['验证通过', CircleCheck], failed: ['失败', CircleX], skipped: ['未执行', CircleDashed],
  review: ['需复核', CircleAlert], unknown: ['状态未提供', Circle],
} as const
const groups = computed(() => [
  { id: 'plan', icon: ListTree, title: props.sample ? '样例处理规则' : '模型规划', events: props.execution?.plan },
  { id: 'calls', icon: Wrench, title: props.sample ? '本地计算' : '实际执行', events: props.execution?.calls },
  { id: 'verification', icon: BadgeCheck, title: props.sample ? '样例核对' : '结果验证', events: props.execution?.verification },
].filter(group => group.events?.length))
function label(status: EventStatus) {
  if (status === 'planned' && props.sample) return '预设规则'
  return badges[status][0]
}
</script>

<template>
  <div class="history">
    <p v-if="sample" class="notice">本地规则演示 · 使用合成样例，未调用在线模型。以下步骤根据样例计算结果展示。</p>
    <p v-else-if="stage" class="notice">{{ running ? '当前阶段' : '后端阶段' }} · {{ stage }}</p>
    <div v-if="execution?.statistics?.length" class="notice">
      工具调用统计 · {{ execution.statistics.map(item => item.tool + ' ' + item.count + ' 次').join('、') }}
    </div>
    <p v-if="!groups.length && !execution?.statistics?.length" class="note">后端尚未返回可展示的规划、执行或验证明细。</p>
    <section v-for="group in groups" :key="group.id" :aria-label="group.title">
      <h3><component :is="group.icon" :size="18" />{{ group.title }}
        <span>{{ group.events?.length }} 项</span>
      </h3>
      <ol>
        <li v-for="(item, i) in group.events" :key="i + item.title" :data-status="item.status">
          <component :is="badges[item.status][1]" :size="19" class="marker" />
          <details :open="item.status === 'running' || item.status === 'failed' || item.status === 'review'">
            <summary>
              <strong>{{ item.title }}</strong>
              <small v-if="item.duration">{{ item.duration }}</small>
              <span>{{ label(item.status) }}</span>
              <ChevronDown :size="16" />
            </summary>
            <dl>
              <template v-if="item.detail"><dt>{{ group.id === 'plan' ? '计划内容' : '执行内容' }}</dt><dd>{{ item.detail }}</dd></template>
              <template v-if="item.tool"><dt>{{ group.id === 'plan' ? '拟用工具' : '调用工具' }}</dt><dd>{{ item.tool }}</dd></template>
              <template v-if="item.inputs"><dt>参数摘要</dt><dd>{{ item.inputs }}</dd></template>
              <template v-if="item.duration"><dt>执行耗时</dt><dd>{{ item.duration }}</dd></template>
              <template v-if="item.conclusion"><dt>验证结论</dt><dd>{{ item.conclusion }}</dd></template>
              <template v-if="item.error"><dt>失败原因</dt><dd class="error">{{ item.error }}</dd></template>
              <dd v-if="!(item.detail || item.tool || item.inputs || item.duration || item.conclusion || item.error)" class="empty">
                此步骤没有更多公开信息。
              </dd>
            </dl>
          </details>
        </li>
      </ol>
    </section>
  </div>
</template>

<style scoped>
.history { overflow-wrap: anywhere; }
.notice { background: #f2f6ff; color: #35558e; padding: 11px 15px; border-radius: 9px; line-height: 1.7; font-size: 13px; }
section + section, .notice + section { margin-top: 22px; }
h3 { display: flex; align-items: center; gap: 9px; }
h3 svg { color: var(--blue); }
h3 span, small { font-size: 12px; font-weight: 400; color: #63748f; }
ol { margin: 13px 0 0; padding: 0; list-style: none; }
li { --tone: #61718c; --tint: #f2f4f8; display: grid; grid-template-columns: 19px minmax(0,1fr); gap: 13px; position: relative; }
li:is([data-status=done], [data-status=passed]) { --tone: #087863; --tint: #e7f8f2; }
li[data-status=planned], li[data-status=running] { --tone: #245cce; --tint: #eaf1ff; }
li[data-status=failed] { --tone: #ba3140; --tint: #ffebee; }
li[data-status=review] { --tone: #9d570e; --tint: #fff4dd; }
li + li { margin-top: 11px; }
li:not(:last-child)::before { position: absolute; content: ''; width: 2px; background: #dfe7f3; top: 40px; left: 9px; bottom: -24px; }
.marker { color: var(--tone); margin-top: 17px; }
details { border: 1px solid #e2e9f4; border-radius: 10px; }
details:hover, details[open] { border-color: #c7d9fa; }
.history summary { list-style: none; display: flex; padding: 13px 16px; align-items: center; gap: 15px; cursor: pointer; }
summary::-webkit-details-marker { display: none; }
summary strong { flex: 1; font-weight: 550; color: #243854; }
summary span { color: var(--tone); background: var(--tint); padding: 4px 9px; font-size: 12px; border-radius: 6px; }
summary svg { color: #657695; }
details[open] summary svg { transform: rotate(180deg); }
dl { margin: 0 16px; padding: 13px 0; border-top: 1px solid var(--line); display: grid; grid-template-columns: 80px minmax(0,1fr); gap: 8px; line-height: 1.7; font-size: 13px; }
dt, .empty { color: #60718b; }
dd { margin: 0; white-space: pre-wrap; }
.empty { grid-column: 1 / -1; }
.error { color: #b93140; }
@media(max-width: 600px) {
  li { gap: 8px; }
  .history summary { gap: 6px; padding: 13px 10px; }
  summary span { padding: 4px 6px; }
  summary small { display: none; }
  dl { margin-inline: 10px; grid-template-columns: 60px minmax(0,1fr); }
}
</style>
