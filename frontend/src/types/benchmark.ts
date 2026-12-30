export type Version = 'baseline' | 'improved'
export type Verdict = 'success' | 'partially' | 'failed' | 'skipped' | 'pending'
export type Dimension = 'm1' | 'm2' | 'm3'

export interface Judgement {
  id: string
  score?: number
  dimensions: Partial<Record<Dimension, number>>
  verdict: Verdict
  reason: string
  warnings: string[]
}

export interface BenchmarkCase extends Judgement {
  version: Version
  level: string
  config: string
  key: string
  task: string
  rows: string[]
  source: 'live' | 'replay' | 'mock' | 'unknown'
  runtime: string
  verification: string
  issue: string
  evidence: string
  description: string
  reviews: Judgement[]
  unpaired: string
  duplicate: boolean
}

export interface BenchmarkBatch {
  id: string
  time: string
  config: string
  cases: BenchmarkCase[]
  rejected: number
  baseline?: BaselineSummary
}

export const hintLevels = ['-1', '0', '1', '2'] as const
export const decisions = ['success', 'partially', 'failed'] as const
export type HintLevel = typeof hintLevels[number]
export type Decision = typeof decisions[number]
export type DecisionCounts = Record<Decision, number> & { total: number }
export interface BaselineCase {
  id: string
  platform: string
  hints: Record<HintLevel, Decision>
}
export interface BaselineSummary {
  rows: BaselineCase[]
  model: string
  judge: string
  run: string
  overall: DecisionCounts
  byHint: Record<HintLevel, DecisionCounts>
  byPlatform: Record<string, DecisionCounts>
}

export interface Pair {
  baseline: BenchmarkCase
  improved: BenchmarkCase
  delta: number
}
