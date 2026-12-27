import type { CaseSummary, SampleRow, SampleTable } from '../types/governance'

function invalid(): never {
  throw new Error('示例数据格式有误，请检查本地样例文件。')
}

function object(value: unknown) {
  return value && typeof value === 'object' ? value as Record<string, unknown> : invalid()
}

function label(value: unknown) {
  return typeof value === 'string' && value.trim() ? value.trim() : invalid()
}

async function readFile(name: string, signal: AbortSignal): Promise<unknown> {
  if (!/^[a-z][a-z0-9-]*$/.test(name)) invalid()
  if (import.meta.env.MODE === 'offline') {
    signal.throwIfAborted()
    const embedded = document.getElementById('da-samples')?.textContent
    if (!embedded) invalid()
    return object(JSON.parse(embedded))[name]
  }
  const response = await fetch('/samples/' + name + '.json', {
    signal: AbortSignal.any([signal, AbortSignal.timeout(8000)]),
    redirect: 'error',
  })
  if (!response.ok) throw new Error('读取本地示例失败（HTTP ' + response.status + '），请重试。')
  try {
    return await response.json()
  } catch (error) {
    if (error instanceof SyntaxError) invalid()
    throw error
  }
}

export async function readCases(signal: AbortSignal): Promise<CaseSummary[]> {
  const catalog = await readFile('cases', signal)
  if (!Array.isArray(catalog)) invalid()
  if (catalog.length === 0) throw new Error('当前没有可用案例，请检查案例列表。')
  const seen = new Set<string>()
  return catalog.map(item => {
    const raw = object(item)
    const id = label(raw.id)
    if (!/^[a-z][a-z0-9-]*$/.test(id) || seen.has(id)) invalid()
    seen.add(id)
    const modes = raw.modes
    if (!Array.isArray(modes) || !modes.length ||
      modes.some(mode => !['diagnose', 'impute', 'outlier'].includes(mode))) invalid()
    return { id, name: label(raw.name), source: label(raw.source), modes, exampleId: 'example-' + id }
  })
}

export async function readSample(id: string, signal: AbortSignal): Promise<SampleTable> {
  const sample = object(await readFile(id, signal))
  if (sample.id !== id || !Array.isArray(sample.rows)) invalid()
  if (!sample.rows.length) throw new Error('此示例没有数据行，请切换案例或重试。')
  const rows = sample.rows.map((raw, i): SampleRow => {
    if (!Array.isArray(raw) || raw.length < 3 || raw.length > 4) invalid()
    const [key, group, value, reference] = raw
    if (value === null ? !Number.isFinite(reference) : !Number.isFinite(value) || raw.length > 3) invalid()
    return { index: i + 1, key: label(key), group: label(group), value, reference }
  })
  const labels = sample.labeledOutliers
  if (!Array.isArray(labels) || labels.some(index => !Number.isInteger(index) || rows[index - 1]?.value == null)
    || new Set(labels).size !== labels.length) invalid()
  return {
    id, rows, labeledOutliers: labels, keyLabel: label(sample.keyLabel),
    groupLabel: label(sample.groupLabel), valueLabel: label(sample.valueLabel), unit: label(sample.unit),
  }
}
