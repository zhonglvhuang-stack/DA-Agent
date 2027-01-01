import { ApiError, object, pathId, request, string, validId, type JsonObject } from './http'
import { jsonDataset } from '../utils/datasetFormat'

export const maxFileSize = 10 * 1024 * 1024
export const datasetExtensions = ['.csv', '.tsv', '.xlsx', '.xls', '.json', '.jsonl', '.ndjson']
export const workbook = (name: string) => /\.xlsx?$/i.test(name)
function strings(value: unknown): value is string[] {
  return Array.isArray(value) && value.every(string)
}
function metadata(value: unknown) {
  if (!object(value) || !validId(value.dataset_id) || !string(value.filename) || !strings(value.fields)
    || !value.fields.length || new Set(value.fields).size !== value.fields.length
    || typeof value.rows !== 'number' || !Number.isSafeInteger(value.rows) || value.rows < 0
    || typeof value.columns !== 'number' || value.columns !== value.fields.length
    || typeof value.size_bytes !== 'number' || !Number.isSafeInteger(value.size_bytes) || value.size_bytes < 0) {
    throw new ApiError('文件信息不完整，请核对上传或预览接口。')
  }
  const sheets = strings(value.sheets) ? value.sheets : []
  const sheet = workbook(value.filename) ? value.sheet_index ?? 0 : undefined
  if (jsonDataset(value.filename) && (sheets.length || value.sheet_index != null || value.sheet != null)) {
    throw new ApiError('JSON 数据不应包含工作表，请核对文件来源。')
  }
  if (sheet !== undefined && (typeof sheet !== 'number' || !Number.isSafeInteger(sheet) || sheet < 0 || sheet >= sheets.length)) {
    throw new ApiError('工作表编号无效，请重新选择。')
  }
  if (value.rows > 50000 || value.columns > 200 || value.rows * value.columns > 500000) {
    throw new ApiError('数据超限，请控制在 5 万行、200 列、50 万个单元格以内。')
  }
  const fields = value.fields
  const types = value.types
  const typeLabels = value.fields.map((name, i) => {
    const label = Array.isArray(types) ? types[i] : object(types) ? types[name] : undefined
    return string(label) ? label : '未标注'
  })
  return { id: value.dataset_id, filename: value.filename, size: value.size_bytes, rows: value.rows, columns: value.columns,
    fields: value.fields, types: typeLabels, sheets, sheet, encoding: string(value.encoding) ? value.encoding : '',
    numeric: strings(value.numeric_columns) ? value.numeric_columns.filter(name => fields.includes(name)) : [],
    modes: strings(value.modes) ? value.modes : [] }
}
export type Dataset = ReturnType<typeof metadata>
export async function upload(file: File, index: number | undefined, signal: AbortSignal) {
  if (!datasetExtensions.some(ext => file.name.toLowerCase().endsWith(ext))) {
    throw new ApiError('仅支持 CSV、TSV、XLSX、XLS、JSON、JSONL 或 NDJSON 文件。')
  }
  if (file.size > maxFileSize) throw new ApiError('文件超出 10 MiB 上限，请缩小后重试。')
  if (!file.size) throw new ApiError('文件为空，请重新选择。')
  const form = new FormData()
  form.append('file', file)
  if (workbook(file.name) && index !== undefined) {
    if (!Number.isSafeInteger(index) || index < 0) throw new ApiError('工作表序号必须是从 0 开始的整数。')
    form.append('sheet_index', String(index))
  }
  const info = metadata(await request('/api/datasets/upload', { signal, method: 'POST', body: form, timeout: 60000, dataset: true }))
  if (jsonDataset(file.name) && info.filename !== file.name) throw new ApiError('上传返回的文件名与所选 JSON 文件不一致。')
  if (workbook(file.name) && info.sheet !== (index ?? 0)) throw new ApiError('上传返回的工作表与所选工作表不一致。')
  return info
}
export async function preview(id: string, index: number | undefined, signal: AbortSignal) {
  const params = new URLSearchParams({ limit: '20' })
  if (index !== undefined) params.set('sheet_index', String(index))
  const response = await request('/api/datasets/' + pathId(id) + '/preview?' + params, { signal, dataset: true, timeout: 30000 })
  const info = metadata(response)
  if (!object(response) || info.id !== id || info.sheet !== index) throw new ApiError('返回的文件编号或工作表不一致。')
  const { preview: rows, source_lines: lines } = response
  const logical = jsonDataset(info.filename)
  if (!Array.isArray(rows) || !Array.isArray(lines) || rows.length !== lines.length || rows.length > 20 ||
    rows.length > info.rows || new Set(lines).size !== lines.length ||
    !rows.every(row => object(row) && info.fields.every(field => Object.hasOwn(row, field))) ||
    !lines.every((n, i) => Number.isSafeInteger(n) && n > 0 && (!logical || n === i + 2))) {
    throw new ApiError(logical ? 'JSON 预览数据与逻辑行号无法对应，请重新预览。' : '预览数据与源行号无法对应，请重新预览。')
  }
  if (!rows.length || !info.rows) throw new ApiError(logical ? 'JSON 文件没有可预览的记录。' : '所选表格没有数据行，请更换文件或工作表。')
  return { ...info, lines: lines as number[], rowsPreview: (rows as JsonObject[]).map(row =>
    info.fields.map(key => Object.hasOwn(row, key) && row[key] != null ? String(row[key]) : '')) }
}
export type Preview = Awaited<ReturnType<typeof preview>>
