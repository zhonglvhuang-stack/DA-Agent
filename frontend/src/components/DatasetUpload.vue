<script setup lang="ts">
import { ref } from 'vue'
import { CloudUpload, FileSpreadsheet, X } from '@lucide/vue'
import { useDataset } from '../stores/dataset'
import { workbook } from '../api/datasets'

const props = defineProps<{ locked: boolean }>()
const dataset = useDataset()
const input = ref<HTMLInputElement>()
const drag = ref(false)
const sheet = ref(0)
const types: Record<string, string> = { integer: '整数', number: '数值', text: '文本', empty: '空列', datetime: '日期时间' }
function pick(files: FileList | null | undefined) {
  drag.value = false
  if (props.locked || !files?.length) return
  if (files.length !== 1) return dataset.rejectSelection()
  sheet.value = 0
  void dataset.select(files[0])
}
function choose(event: Event) {
  const picker = event.target as HTMLInputElement
  pick(picker.files)
  picker.value = ''
}
function changeSheet(event: Event) {
  if (dataset.meta) void dataset.load(dataset.meta.id, Number((event.target as HTMLSelectElement).value))
}
</script>

<template>
  <section class="result-body spaced" aria-label="文件上传与预览">
    <input ref="input" type="file" hidden accept=".csv,.tsv,.xlsx,.xls" :disabled="locked" @change="choose">
    <button type="button" :disabled="locked" class="drop" :class="{ drag }" @click="input?.click()"
      @dragover.prevent="drag = true" @dragleave="drag = false" @drop.prevent="pick($event.dataTransfer?.files)">
      <CloudUpload :size="29" />
      <span><strong>选择文件</strong> 或拖放到这里</span>
      <small>CSV、TSV、XLSX 或 XLS · 单个文件不超过 10 MiB</small>
    </button>
    <p class="muted">选择后会上传到当前后端并预览前 20 行。确认提交后才开始诊断，请仅上传获准使用的数据。</p>
    <details>
      <summary>查看文件要求</summary>
      <p>首个非空行作为表头，列名不能为空或重复。最多 5 万行、200 列和 50 万个数据单元格。
        文本支持 UTF-8、UTF-8 BOM、GBK 和 GB18030。CSV 使用逗号分隔，TSV 使用制表符。
        跳过整行空白，去除首尾空白，空串计为缺失。XLSX 解压后不超过 50 MiB，公式请先粘贴为值。
        XLS 读取已保存的值，带前导零的编号请保存为文本。</p>
    </details>
    <div v-if="dataset.file || dataset.meta" class="line between info">
      <span class="line"><FileSpreadsheet :size="18" />{{ dataset.meta?.filename || dataset.file?.name }}</span>
      <span class="muted">{{ (dataset.meta?.size ?? dataset.file?.size)?.toLocaleString() }} 字节</span>
      <button type="button" class="link" :disabled="locked" @click="dataset.reset()"><X :size="14" />清除选择</button>
    </div>
    <label v-if="dataset.meta?.sheets.length" class="line spaced">
      工作表
      <select aria-label="工作表" class="control" :value="dataset.index" :disabled="locked" @change="changeSheet">
        <option v-for="(name,i) in dataset.meta.sheets" :key="i" :value="i">{{ name }}</option>
      </select>
    </label>
    <p v-if="dataset.busy" role="status" class="message">{{ dataset.busy === 'upload' ? '正在上传文件…' : '正在预览工作表…' }}</p>
    <div v-if="dataset.error" role="alert" class="message bad">
      {{ dataset.error }}
      <button v-if="dataset.meta" type="button" :disabled="locked" @click="dataset.load(dataset.meta.id, dataset.index)">重新预览</button>
      <div v-else-if="dataset.file && workbook(dataset.file.name)" class="line">
        <label for="sheet-number">指定工作表序号重试（首张为 0）</label>
        <input id="sheet-number" v-model.number="sheet" class="control" type="number" min="0" step="1">
        <button type="button" :disabled="locked" @click="dataset.select(dataset.file, sheet)">重新上传</button>
      </div>
    </div>
    <template v-if="dataset.data">
      <div class="line between spaced">
        <h3>数据预览</h3>
        <span class="muted">全表 {{ dataset.data.rows }} 行 · {{ dataset.data.columns }} 列
          <template v-if="dataset.data.encoding"> · {{ dataset.data.encoding }}</template>
          · 预览 {{ dataset.data.rowsPreview.length }} 行
        </span>
      </div>
      <p class="muted narrow">左右滑动查看更多字段</p>
      <div class="table-wrap">
        <table aria-label="上传数据预览">
          <thead><tr><th>源行号</th>
            <th v-for="(name,i) in dataset.data.fields" :key="name">{{ name }}<small>{{ types[dataset.data.types[i]] || '未标注' }}</small></th>
          </tr></thead>
          <tbody><tr v-for="(row,i) in dataset.data.rowsPreview" :key="i">
            <td>{{ dataset.data.lines[i] }}</td>
            <td v-for="(item,j) in row" :key="j"><span v-if="item === ''" class="empty">空值</span><template v-else>{{ item }}</template></td>
          </tr></tbody>
        </table>
      </div>
      <p v-if="!dataset.ready" class="message warn">此文件暂未开放治理，请检查文件或更换工作表。</p>
    </template>
  </section>
</template>

<style scoped>
.drop { display: grid; justify-items: center; gap: 8px; padding: 24px 14px; width: 100%; color: #4f6385;
  border: 1px dashed #9cb8f4; border-radius: 12px; background: #f7faff; font-size: 14px; margin-bottom: 9px; }
.drop:hover, .drag { border-color: var(--blue); background: #edf4ff; }
.drop svg, strong, .info svg { color: var(--blue); }
small, details { color: #61738f; font-size: 12px; line-height: 1.8; }
details { margin-top: 6px; }
.info { border-radius: 8px; background: #f5f8fd; padding: 11px 14px; font-size: 14px; margin-top: 12px; }
.info span:first-child { flex: 1 1 150px; min-width: 0; }
.line .control { width: auto; max-width: 100%; font-size: 14px; }
.line input.control { width: 86px; }
.table-wrap { max-height: 340px; margin-top: 10px; }
.table-wrap th { position: sticky; top: 0; }
.table-wrap td, .table-wrap th { max-width: 320px; white-space: pre-wrap; overflow-wrap: anywhere; min-width: 96px; }
th small { display: block; }
.narrow { display: none; }
@media (max-width: 650px) { .narrow { display: block; margin-top: 6px; } }
.empty { color: #99611d; font-size: 12px; }
</style>
