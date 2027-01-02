import type { ReviewCounts, ReviewPriority } from '../utils/reviewCounts'

export interface FieldRate {
  name: string
  rate: number
  missing?: number
  total?: number
}

export interface ProfileData {
  fields: FieldRate[]
  issues: { name: string, count: number }[]
  fromList: boolean
  total?: number
}

export interface RowRef {
  id: string
  file?: string
}

export interface FillCell extends RowRef {
  before: number | null
  after: number | null
  masked: boolean
}

export interface ScatterPoint extends RowRef {
  priority?: ReviewPriority
  missingFields?: string[]
  value: number | null
  flagged?: boolean
  observed?: number
}

interface Scope {
  method: string
  field: string
  unit: string
}

export interface FillRun extends Scope {
  rate?: number
  cells: FillCell[]
}

export interface DetectorRun extends Scope {
  predictionOrder?: boolean
  checks?: ReviewCounts | null
  source?: string
  axis: '异常分数' | '观测值'
  points: ScatterPoint[]
  threshold?: number
}

export interface MethodScore {
  method: string
  mae?: number
  rmse?: number
  precision?: number
  accuracy?: number
  recall?: number
  f1?: number
}
export interface ScoreGroup {
  label: string
  scores: MethodScore[]
  benchmark?: boolean
}
