<script setup lang="ts">
import { ref } from 'vue'
import { CloudUpload, FileSpreadsheet, X } from '@lucide/vue'
import { useDataset } from '../stores/dataset'
import { datasetExtensions, workbook } from '../api/datasets'
import DatasetPreview from './DatasetPreview.vue'

const props = defineProps<{ locked: boolean }>()
const dataset = useDataset()
const input = ref<HTMLInputElement>()
const drag = ref(false)
const sheet = ref(0)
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
    <input ref="input" type="file" hidden :accept="datasetExtensions.join(',')" :disabled="locked" @change="choose">
    <button type="button" :disabled="locked" class="drop" :class="{ drag }" @click="input?.click()"
      @dragover.prevent="drag = true" @dragleave="drag = false" @drop.prevent="pick($event.dataTransfer?.files)">
      <CloudUpload :size="29" />
      <span><strong>选择文件</strong> 或拖放到这里</span>
      <small>CSV、TSV、XLSX、XLS、JSON、JSONL 或 NDJSON · 单个文件不超过 10 MiB</small>
    </button>
    <p class="muted">选择后会上传到当前后端并预览前 20 行。确认提交后才开始诊断，请仅上传获准使用的数据。</p>
    <details>
      <summary>查看文件要求</summary>
      <p>最多 5 万行、200 列和 50 万个数据单元格。带前导零的编号请保存为文本。</p>
      <p>JSON 系列使用 UTF-8，可带 BOM。支持单条记录、对象数组、含一个记录数组的包装对象及等长列数组。
        JSONL 和 NDJSON 每行写一个对象。嵌套字段按点号展开，如“订单.金额”，记录中的数组保留为 JSON 文本。
        缺少字段和 null 均计为缺失，全空记录保留。</p>
      <p>CSV、TSV 和 Excel 以首个非空行为表头，列名不能为空或重复。跳过整行空白，去除首尾空白，空串计为缺失。
        CSV 用逗号分隔，TSV 用制表符，支持 UTF-8、UTF-8 BOM、GBK 和 GB18030。
        XLSX 解压后不超过 50 MiB，公式请先粘贴为值。XLS 读取已保存的值。</p>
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
    <p v-if="dataset.busy" role="status" class="message">{{ dataset.busy === 'upload' ? '正在上传文件…' : '正在预览数据…' }}</p>
    <div v-if="dataset.error" role="alert" class="message bad">
      {{ dataset.error }}
      <button v-if="dataset.meta" type="button" :disabled="locked" @click="dataset.load(dataset.meta.id, dataset.index)">重新预览</button>
      <div v-else-if="dataset.file && workbook(dataset.file.name)" class="line">
        <label for="sheet-number">指定工作表序号重试（首张为 0）</label>
        <input id="sheet-number" v-model.number="sheet" class="control" type="number" min="0" step="1">
        <button type="button" :disabled="locked" @click="dataset.select(dataset.file, sheet)">重新上传</button>
      </div>
    </div>
    <DatasetPreview />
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
</style>
