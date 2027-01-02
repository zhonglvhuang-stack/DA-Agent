<script setup lang="ts">
import { ClipboardCheck } from '@lucide/vue'
import type { manualCounts } from '../utils/manualReview'

defineProps<{ counts: ReturnType<typeof manualCounts>, loading: boolean, error: string, busy: boolean }>()
defineEmits<{ retry: [], download: [format: 'csv' | 'json'] }>()
</script>

<template>
  <section class="progress-card" aria-label="人工复核进度">
    <div class="top">
      <h4><ClipboardCheck :size="17" />人工复核</h4>
      <span v-if="loading" role="status">正在读取本地复核…</span>
      <template v-else-if="!error">
        <b>已判定 {{ counts.decided }} / {{ counts.total }}</b>
        <progress aria-label="已判定记录数" :value="counts.decided" :max="counts.total" />
        <div class="downloads" v-if="counts.total > counts.pending">
          <button type="button" :disabled="busy" @click="$emit('download','csv')">导出复核 CSV</button>
          <button type="button" :disabled="busy" @click="$emit('download','json')">导出复核 JSON</button>
        </div>
      </template>
    </div>
    <p v-if="error" role="alert">{{ error }} <button type="button" @click="$emit('retry')">重新读取复核</button></p>
    <template v-else-if="!loading">
      <div class="counts">
        <span>未复核 <b>{{ counts.pending }}</b></span>
        <span>确认异常 <b>{{ counts.confirmed }}</b></span>
        <span>确认正常 <b>{{ counts.normal }}</b></span>
        <span>暂缓判断 <b>{{ counts.deferred }}</b></span>
      </div>
      <p>在详情中按行复核。统计覆盖本栏全部可复核行，暂缓不计入已判定。导出包含本栏全部已保存结论及备注。</p>
    </template>
  </section>
</template>

<style scoped>
.progress-card {background:#f6f9ff;border:1px solid #dae6f8;padding:14px 16px;margin:14px 0;border-radius:12px;color:#516985;font-size:13px}
.top,h4,.downloads,.counts {display:flex;align-items:center;flex-wrap:wrap;gap:8px}
.top {gap:10px}
h4 {margin:0;font-size:15px;color:#193553}
h4 svg,.top b {color:var(--blue)}
progress {width:120px;max-width:100%;height:7px;border:none;accent-color:var(--blue);border-radius:8px;overflow:hidden}
progress::-webkit-progress-bar {background:#deE8f8}
progress::-webkit-progress-value {background:var(--blue)}
.downloads {margin-left:auto}
button {color:#245ac2;background:white;padding:5px 9px;border:1px solid #cbdcf4;border-radius:7px;font-size:12px}
.counts {gap:6px 20px;margin:11px 0 5px}
.counts b {font-variant-numeric:tabular-nums;margin-left:4px;color:#254976;font-size:15px}
.counts span:nth-child(2) b {color:#b53451}
.counts span:nth-child(3) b {color:#137462}
.counts span:last-child b {color:#93580b}
p {margin:5px 0 0;font-size:12px;line-height:1.6}
[role=alert] {color:#ab3147}
@media(max-width:525px){.downloads{margin-left:0}.counts{display:grid;grid-template-columns:1fr 1fr}progress{flex:1;min-width:45px}.progress-card{padding:12px}}
</style>
