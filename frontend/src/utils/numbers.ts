const numberFormat = new Intl.NumberFormat('zh-CN', { maximumFractionDigits: 2 })
export function display(value: number | null) {
  return value === null || !Number.isFinite(value) ? '—' : numberFormat.format(value)
}

export function percent(rate: number) {
  return Number.isFinite(rate) ? (rate * 100).toFixed(1) + '%' : '—'
}
