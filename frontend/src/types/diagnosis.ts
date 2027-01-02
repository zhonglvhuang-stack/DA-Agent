export interface Evidence {
  file: string
  fields: string[]
  ids: string[]
  lines: string[]
  preview?: { line: string, values: Record<string, string> }[]
  basis: string[]
  suggestions: string[]
}

export interface ReferenceBand {
  lower: number
  upper: number
  median?: number
  count?: number
  quartiles?: { min: number, q1: number, median: number, q3: number, max: number }
  source: 'rule' | 'profile' | 'sample'
}

// One detector decision may contain several observations of the same row.
export interface AnomalySignal {
  kind: string
  field: string
  additional?: boolean
  actual?: number
  expected?: number
  difference?: number
  formula?: string
  band?: ReferenceBand
}

export interface Finding {
  review?: boolean
  actual?: string
  signals?: AnomalySignal[]
  id: string
  kind: string
  severity: string
  title: string
  locations: Evidence[]
  distribution?: DistributionRow[]
}

export interface DistributionRow {
  values: string[]
  count?: number
  lines: number[]
}

export interface SourceRecord {
  file: string
  id: string
  values: Record<string, string>
}

export interface Diagnosis {
  issues: Finding[]
  records: SourceRecord[]
  originalOrder?: boolean
  // Matched live preview only. Never added to the persisted task envelope.
  preview?: { filename: string, rows: number, fields: string[], lines: number[], rowsPreview: string[][] }
  references?: { file: string, fields: Map<string, ReferenceBand> }
  taskRecommendation?: string
  sample?: boolean
  review?: boolean
}

export type EventStatus = 'planned' | 'queued' | 'running' | 'done' | 'passed' | 'failed' | 'review' | 'skipped' | 'unknown'
export interface ExecutionEvent {
  title: string
  status: EventStatus
  tool?: string
  detail?: string
  inputs?: string
  duration?: string
  conclusion?: string
  error?: string
}

export interface Execution {
  missingFinalVerification?: boolean
  statistics?: { tool: string, count: number }[]
  plan: ExecutionEvent[]
  calls: ExecutionEvent[]
  verification: ExecutionEvent[]
}
