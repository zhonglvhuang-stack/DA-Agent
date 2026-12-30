import { object, type JsonObject } from '../api/http'
import { publicText, taskLayers } from './taskResults'

export interface CompletedCell {
  row_id: string
  column_name: string
  before: null
  after: number
}

// Only the explicit cell list identifies native gaps. A prediction matrix also
// contains observed values, and an evaluation mask can include artificial gaps.
function readCells(result: JsonObject): CompletedCell[] | undefined {
  const { imputed_cells: cells, imputed_cell_count: count, row_ids: ids, feature_names: names, prediction } = result
  if (!Array.isArray(cells)) return count === 0 && cells == null ? [] : undefined
  if (count != null && count !== cells.length) return
  const seen = new Set<string>()
  const rows: CompletedCell[] = []
  for (const cell of cells) {
    if (!object(cell)) return
    const id = publicText(cell.row_id ?? cell.source_row_id)
    const field = publicText(cell.column_name ?? cell.field ?? cell.column)
    const { predicted_value: value, row_position: i, column_position: j } = cell
    if (!id || !field || typeof value !== 'number' || !Number.isFinite(value)) return
    const key = JSON.stringify([id, field])
    if (seen.has(key)) return
    seen.add(key)
    // Positions can corroborate identifiers, but can never replace them.
    if (i != null && (typeof i !== 'number' || !Number.isSafeInteger(i) || i < 0 ||
      (Array.isArray(ids) && publicText(ids[i]) !== id))) return
    if (j != null && (typeof j !== 'number' || !Number.isSafeInteger(j) || j < 0 ||
      (Array.isArray(names) && publicText(names[j]) !== field))) return
    if (typeof i === 'number' && typeof j === 'number' && Array.isArray(prediction)
      && (!Array.isArray(prediction[i]) || prediction[i][j] !== value)) return
    rows.push({ row_id: id, column_name: field, before: null, after: value })
  }
  return rows
}

export function realCompletion(body: JsonObject) {
  const layers = taskLayers(body).flatMap(item => [item, item.experiments, item.experiment].filter(object))
  if (layers.some(item => item.mode === 'controlled_completion')) return
  const report = layers.find(item => item.mode === 'real_completion' && item.status === 'succeeded')
  const nested = layers.flatMap(layer => [layer.completion, layer.imputation]).filter(object).find(item =>
    (item.mode == null || item.mode === 'real_completion') && (item.status == null || item.status === 'succeeded')
    && item.verified !== false && item.verification !== false && !(object(item.verification) && item.verification.passed === false)
    && (!object(item.validation) || Object.values(item.validation).every(flag => flag === true))
    && (Array.isArray(item.imputed_cells) || (Array.isArray(item.cells) && item.imputed_cell_count != null)))
  const result = report ?? nested
  if (!result) return
  const profile = layers.map(layer => layer.profile).find(object)
  const order = profile?.fields ?? result.feature_names
  // Unified governance can return before/after pairs. Only explicit nulls
  // qualify, never unmodified observations or a masked evaluation value.
  let source = result
  if (!report && !Array.isArray(result.imputed_cells) && Array.isArray(result.cells)) {
    const missing = result.cells.filter(object).filter(cell =>
      cell.before === null && !cell.masked && !cell.is_masked && cell.after != null)
    source = { ...result, imputed_cells: missing.map(cell => ({ ...cell, predicted_value: cell.after })) }
  }
  const cells = readCells(source)
  return {
    fromReport: !!report,
    file: publicText(result.file ?? result.source_file ?? profile?.file ?? profile?.source_file),
    method: publicText(result.method ?? result.algorithm ?? result.model),
    fieldOrder: Array.isArray(order) ? order.map(item => publicText(object(item) ? item.name : item)) : [],
    cells: cells ?? [],
    error: cells ? '' : Array.isArray(source.imputed_cells)
      ? '补全数量、坐标或预测值无法核对，已隐藏明细。请核对后端报告。'
      : '后端未返回逐格补全明细，无法确认具体位置。',
  }
}
