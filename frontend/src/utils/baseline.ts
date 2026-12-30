import { decisions, hintLevels, type BaselineCase, type BaselineSummary, type Decision,
  type DecisionCounts, type HintLevel } from '../types/benchmark'
import { object as isMap, type JsonObject as Dict } from './json'

const isDecision = (v: unknown): v is Decision => decisions.some(d => d === v)
const empty = (): DecisionCounts => ({ success: 0, partially: 0, failed: 0, total: 0 })

export class BaselineError extends Error {}

function check(ok: unknown, message: string): asserts ok {
  if (!ok) throw new BaselineError(message)
}
function groups(value: unknown, keys: readonly string[]): asserts value is Dict {
  check(isMap(value) && Object.keys(value).length === keys.length && keys.every(k => Object.hasOwn(value, k)),
    '提示等级或平台分组不完整，请检查四档裁决及分组汇总。')
}
function reconcile(value: unknown, counts: DecisionCounts) {
  check(isMap(value) && [...decisions, 'total' as const].every(k => counts[k] === value[k]),
    '汇总计数与逐案裁决不一致，请检查总计、提示等级、平台及交叉分组。')
  const rates = { strict_success_rate: counts.success, success_rate_incl_partial: counts.success + counts.partially,
    partial_rate: counts.partially, fail_rate: counts.failed }
  for (const [key, numerator] of Object.entries(rates)) {
    if (!Object.hasOwn(value, key)) continue
    const rate = value[key]
    // B rounds fractions to six decimal places in summary.json.
    check(typeof rate === 'number' && rate >= 0 && rate <= 1 && Math.abs(rate - numerator / counts.total) <= 0.5e-6 + Number.EPSILON,
      '汇总比例与逐案裁决不一致，请核对成功率分母。')
  }
}

// B's Evaluator emits one decision per (case, hint). Never infer a score,
// a task state, or an improved version from a categorical decision.
export function baselineSummary(raw: Dict, clean: (v: unknown) => string): BaselineSummary {
  check(isMap(raw.by_case) && Object.keys(raw.by_case).length > 0 && !('cases' in raw),
    '需要独立的 by_case 逐案评测汇总。')
  const rows: BaselineCase[] = []
  const overall = empty()
  const hints = () => Object.fromEntries(hintLevels.map(h => [h, empty()])) as Record<HintLevel, DecisionCounts>
  const byHint = hints()
  const platforms = new Map<string, { counts: DecisionCounts, hints: typeof byHint }>()
  const ids = new Set<string>()
  for (const [key, item] of Object.entries(raw.by_case)) {
    const id = clean(key)
    check(id && !ids.has(id) && isMap(item), '案例编号无效或重复。')
    ids.add(id)
    const platform = clean(item.platform)
    check(platform && platform === item.platform && /^[\w .-]{1,64}$/.test(platform), '平台名称缺失或无效。')
    const group = platforms.get(platform) ?? { counts: empty(), hints: hints() }
    platforms.set(platform, group)
    groups(item.hints, hintLevels)
    const row: BaselineCase = { id, platform, hints: {} as BaselineCase['hints'] }
    for (const h of hintLevels) {
      const decision = item.hints[h]
      check(isDecision(decision), '存在缺失或无法识别的裁决，请检查 by_case。')
      row.hints[h] = decision
      for (const counter of [overall, byHint[h], group.counts, group.hints[h]]) {
        counter[decision]++
        counter.total++
      }
    }
    rows.push(row)
  }
  for (const key of ['expected_units', 'completed_units', 'total_units', 'missing_units']) {
    if (Object.hasOwn(raw, key)) check(raw[key] === (key === 'missing_units' ? 0 : overall.total), '评测完成数与逐案裁决不一致。')
  }
  reconcile(raw.overall, overall)
  groups(raw.by_hint, hintLevels)
  for (const h of hintLevels) reconcile(raw.by_hint[h], byHint[h])
  const names = [...platforms.keys()].sort()
  groups(raw.by_platform, names)
  groups(raw.by_platform_hint, names)
  for (const [name, group] of platforms) {
    reconcile(raw.by_platform[name], group.counts)
    const cross = raw.by_platform_hint[name]
    groups(cross, hintLevels)
    for (const h of hintLevels) reconcile(cross[h], group.hints[h])
  }
  return { rows, model: clean(raw.test_model_id), judge: clean(raw.judge_model), run: clean(raw.test_stamp),
    overall, byHint, byPlatform: Object.fromEntries(names.map(k => [k, platforms.get(k)!.counts])) }
}
