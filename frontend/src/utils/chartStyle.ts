// Categorical colors carry no implication of magnitude or severity.
export const chartColors = [
  '#3569de', '#07967c', '#dc7a17', '#8455ce', '#d64276', '#1088b5',
  '#c95232', '#769421', '#5059a6', '#168591', '#b24eb1', '#a17d10',
]
export const categoryColor = (index: number) => chartColors[index % chartColors.length]
export const pointColors = {
  normal: chartColors[0], flagged: '#da4059', review: '#dd850d', missing: '#8356bd', unknown: '#8999b1',
}
export const splitLine = { lineStyle: { type: 'dashed', color: '#dfe6f2' } }
export const valueLabel = { show: true, distance: 7, fontWeight: 600, color: '#273e60' }

// Reserve known colors before assigning the remaining ones in a stable order.
function distinctColors(names: string[], preferred: (name: string) => string | undefined) {
  const colors = new Map<string, string>()
  const used = new Set<string>()
  const sorted = [...names].sort()
  for (const name of sorted) {
    const color = preferred(name)
    if (!color || used.has(color)) continue
    colors.set(name, color)
    used.add(color)
  }
  const free = chartColors.filter(color => !used.has(color))
  for (const name of sorted) {
    if (!colors.has(name)) colors.set(name, free.shift() ?? categoryColor(colors.size))
  }
  return colors
}

// Match the profile's column order, even when the anomaly ranking changes.
export function rankedFieldColors(names: string[], fieldOrder: string[] = []) {
  return distinctColors(names, name => {
    const index = fieldOrder.indexOf(name)
    return index < 0 ? undefined : categoryColor(index)
  })
}

const issuePalette = new Map(Object.entries({
  缺失值: chartColors[0], 格式错误: chartColors[2], 重复记录: chartColors[3], 重复标识: chartColors[3],
  异常数值: chartColors[4], 疑似异常: chartColors[4], 数值离群: chartColors[4],
  字段联合分布: chartColors[5], 算法标记: pointColors.flagged,
}))
export function issueColors(issues: { name: string }[]) {
  const names = issues.map(item => item.name)
  const colors = distinctColors(names, name => issuePalette.get(name))
  return names.map(name => colors.get(name)!)
}

// A white stroke can hide a small slice completely. Preserve its actual angle.
export function ringStyle(counts: number[]) {
  const total = counts.reduce((sum, count) => sum + count, 0)
  const tiny = counts.some(count => count > 0 && count < total * 0.015)
  return { borderColor: '#fff', borderWidth: tiny ? 0 : 2, borderRadius: tiny ? 0 : 3 }
}
