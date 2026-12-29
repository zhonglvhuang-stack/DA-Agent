<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { X } from '@lucide/vue'
import type { BenchmarkCase } from '../types/benchmark'
import { dimensions, display, sources, verdicts, versions } from '../utils/benchmark'

defineProps<{ entry: BenchmarkCase, sample: boolean }>()
defineEmits<{ close: [] }>()
const drawer = ref<HTMLDialogElement>()
onMounted(() => drawer.value?.showModal())
</script>

<template>
  <dialog ref="drawer" aria-labelledby="case-title" @close="$emit('close')" @click.self="drawer?.close()">
    <section>
      <header><h2 id="case-title">案例详情 · {{ entry.id }}</h2>
        <button class="icon-button" aria-label="关闭案例详情" @click="drawer?.close()"><X :size="20" /></button>
      </header>
      <p>{{ sample ? '合成测试数据' : '本地批次' }} · {{ versions[entry.version] }} · 提示等级 {{ entry.level || '待提供' }}</p>
      <p>{{ entry.config || '评测配置待提供' }}</p>
      <div class="decision">
        <b>最终判定　{{ verdicts[entry.verdict] }} <span v-if="entry.verdict !== 'pending'">{{ entry.verdict }}</span></b>
        <strong>{{ display(entry.score) }}</strong>
      </div>
      <p v-if="entry.unpaired">未配对 · {{ entry.unpaired }}</p>
      <p v-if="entry.warnings.length" class="notice">{{ entry.warnings.join('，') }}</p>
      <dl>
        <dt>运行来源</dt><dd>{{ sources[entry.source] }} · {{ entry.source }}</dd>
        <dt>任务运行</dt><dd>{{ entry.runtime || '待提供' }}</dd>
        <dt>统一验证器</dt><dd>{{ entry.verification || '待提供' }}</dd>
        <dt>task_id</dt><dd>{{ entry.task || '待提供' }}</dd>
        <dt>row_id</dt><dd>{{ entry.rows.join('、') || '待提供' }}</dd>
      </dl>
      <h3>问题 · issue</h3><p>{{ entry.issue || '待提供' }}</p>
      <h3>证据 · evidence</h3><p>{{ entry.evidence || '待提供' }}</p>
      <h3>描述 · description</h3><p>{{ entry.description || '待提供' }}</p>
      <template v-if="entry.reason || ['failed', 'skipped'].includes(entry.verdict)">
        <h3>{{ entry.verdict === 'skipped' ? '跳过原因' : '失败原因' }}</h3><p>{{ entry.reason || '待提供' }}</p>
      </template>
      <h3>最终维度得分</h3>
      <p v-for="d in dimensions" :key="d.key">{{ d.key }}　{{ d.name }}　{{ display(entry.dimensions[d.key]) }}</p>
      <h3>独立评审 · {{ entry.reviews.length }} 次</h3>
      <p v-if="!entry.reviews.length">暂无逐次评审数据</p>
      <p v-else-if="entry.verdict === 'pending' || entry.score == null">未提供完整终评，保留各次评审原值。</p>
      <article v-for="(r, i) in entry.reviews" :key="i">
        <b>第 {{ i + 1 }} 次{{ r.id ? '（编号 ' + r.id + '）' : '' }}　{{ verdicts[r.verdict] }}　{{ display(r.score) }}</b>
        <p>{{ dimensions.map(d => d.key + ' ' + display(r.dimensions[d.key])).join('　') }}</p>
        <p v-if="r.reason">{{ r.reason }}</p>
        <p v-if="r.warnings.length" class="notice">{{ r.warnings.join('，') }}</p>
      </article>
    </section>
  </dialog>
</template>

<style scoped>
dialog { width: min(540px, 100vw); max-width: 100%; height: 100dvh; max-height: 100dvh; padding: 0; margin: 0 0 0 auto; border: none; color: #233753; overflow-wrap: anywhere; }
dialog::backdrop { background: #0a1a3c59; }
section { padding: 0 clamp(18px, 4vw, 30px) 36px; min-height: 100%; }
header, .decision { display: flex; align-items: center; justify-content: space-between; gap: 10px; }
header { padding-block: 21px; position: sticky; top: 0; background: white; }
button { flex: none; }
.decision { margin: 18px 0 8px; padding: 16px; background: #eef4ff; color: #2153bb; border-radius: 10px; flex-wrap: wrap; }
strong { font-size: 23px; }
p, dl { line-height: 1.75; white-space: pre-wrap; color: #50617f; font-size: 13px; }
dl { display: grid; grid-template-columns: 100px 1fr; gap: 5px; padding-block: 14px; border-block: 1px solid var(--line); }
dd { margin: 0; font-weight: 600; }
h3 { font-size: 15px; margin: 18px 0 5px; }
article { margin-top: 10px; border: 1px solid var(--line); border-radius: 10px; padding: 14px; line-height: 2; }
.notice { color: #944b0e; }
</style>
