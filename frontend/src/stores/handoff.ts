import { defineStore } from 'pinia'
import { ref, shallowRef } from 'vue'
import { object } from '../api/http'
import { backendProfile } from '../utils/backendCharts'
import { backendDiagnosis } from '../utils/backendDiagnosis'
import { publicResult, publicText } from '../utils/taskResults'

function parseCase(raw: unknown) {
  if (!object(raw)) throw new Error()
  const body = publicResult(raw, false).body
  const { profile, case_id: id, file, issues, original_rows: rows } = body
  if (!object(profile) || !publicText(id) || !publicText(file) || profile.case_id !== id || profile.file !== file ||
    !Array.isArray(rows) || !Array.isArray(issues) || !Array.isArray(profile.columns) ||
    rows.length !== profile.row_count || profile.columns.length !== profile.column_count ||
    !object(profile.duplicate_summary)) throw new Error()
  const fields = profile.columns.map(c => {
    if (!object(c) || !publicText(c.name) || typeof c.null_count !== 'number' || !Number.isSafeInteger(c.null_count) ||
      c.null_count < 0 || c.null_count > rows.length) throw new Error()
    return { name: publicText(c.name), type: publicText(c.dtype), unique: publicText(c.unique_count), count: c.null_count }
  })
  if (new Set(fields.map(f => f.name)).size !== fields.length ||
    fields.reduce((n, f) => n + f.count, 0) !== profile.missing_cells) throw new Error()
  const diagnosis = backendDiagnosis(body, false).data
  const ids = new Set(diagnosis.records.map(r => r.id))
  if (ids.size !== rows.length || diagnosis.records.some(r => r.file !== file) || diagnosis.issues.length !== issues.length ||
    diagnosis.issues.some(i => i.locations.some(l => l.file !== file || l.ids.some(row => !ids.has(row))))) throw new Error()
  for (const field of fields) {
    const count = rows.filter(row => object(row) && object(row.values) &&
      Object.hasOwn(row.values, field.name) && row.values[field.name] === null).length
    if (field.count !== count || rows.some(row => !object(row) || !object(row.values) ||
      !Object.hasOwn(row.values, field.name))) throw new Error()
  }
  const charts = backendProfile(body)
  charts.fields.sort((a, b) => b.rate - a.rate)
  return { id: String(id), file: String(file), fields, charts, diagnosis, missing: profile.missing_cells,
    duplicates: publicText(profile.duplicate_summary.duplicate_rows), groups: publicText(profile.duplicate_summary.duplicate_groups) }
}

export const useHandoff = defineStore('handoff', () => {
  const cases = shallowRef<ReturnType<typeof parseCase>[]>([])
  const error = ref('')
  const busy = ref(false)
  let revision = 0
  async function load(file?: File) {
    const current = ++revision
    busy.value = true
    error.value = ''
    cases.value = []
    try {
      let value: unknown
      if (file) {
        if (file.size > 10 * 1024 * 1024) throw new Error()
        value = JSON.parse(await file.text())
      } else if (import.meta.env.DEV) {
        const response = await fetch('/__local/b-handoff', { cache: 'no-store', credentials: 'omit' })
        if (!response.ok) throw new Error()
        value = await response.json()
      } else return
      if (current !== revision) return
      if (!object(value) || value.format !== 'da-b-handoff-1' || !Array.isArray(value.cases) || !value.cases.length) throw new Error()
      const data = value.cases.map(parseCase)
      if (new Set(data.map(c => c.id)).size !== data.length) throw new Error()
      cases.value = data
    } catch {
      if (current === revision) error.value = '未能读取交接数据，请核对文件、案例编号、字段统计和证据行标识。'
    } finally {
      if (current === revision) busy.value = false
    }
  }
  return { cases, load, busy, error }
})
