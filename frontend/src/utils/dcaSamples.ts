import type { JsonObject } from '../api/http'

export function dcaSamples() {
  const ids = document.querySelector<HTMLMetaElement>('meta[name="da-dca-samples"]')?.content.split(',') ?? []
  if (ids.length !== 3 || new Set(ids).size !== 3 || !ids.every(id => /^ds_[a-f0-9]{32}$/.test(id))) return []
  return [
    { id: ids[0], title: '水质检测', filename: 'WaterPotability.csv', rows: 3276, columns: 10 },
    { id: ids[1], title: '股票 A', filename: 'A_data.csv', rows: 1258, columns: 7 },
    { id: ids[2], title: '股票 AAL', filename: 'AAL_data.csv', rows: 1258, columns: 7 },
  ]
}

// These checks only apply to the fixed DCA-Bench tables, never arbitrary uploads.
export function sampleWarnings(layers: JsonObject[], filename: string) {
  const result = layers.find(layer => layer.source === 'C' && layer.mode === 'real_completion'
    && layer.status === 'succeeded')
  const warnings: { line: number, field: string, value: number, reason: string }[] = []
  if (!result || !Array.isArray(result.imputed_cells) || !Array.isArray(result.feature_names)
    || !Array.isArray(result.prediction) || !Array.isArray(result.row_ids)) return warnings
  const highIndex = result.feature_names.indexOf('High')
  for (const cell of result.imputed_cells) {
    if (!cell || typeof cell !== 'object') continue
    const { row_id: line, row_position: index, column_name: field, predicted_value: value } = cell
    if (typeof line !== 'number' || typeof index !== 'number' || !Number.isSafeInteger(index) || index < 0 ||
      typeof value !== 'number' || !Number.isFinite(value) || result.row_ids[index] !== line || typeof field !== 'string') continue
    const row = result.prediction[index]
    if (!Array.isArray(row) || row[result.feature_names.indexOf(field)] !== value) continue
    if (filename === 'WaterPotability.csv' && field === 'Trihalomethanes' && value < 0) {
      warnings.push({ line, field, value, reason: '浓度为负数' })
    }
    const high = row[highIndex]
    if (['A_data.csv', 'AAL_data.csv'].includes(filename) && ['Open', 'Low'].includes(field)
      && Number.isFinite(high) && value > high) {
      warnings.push({ line, field, value, reason: '超过当日最高价 ' + high })
    }
  }
  return warnings
}
