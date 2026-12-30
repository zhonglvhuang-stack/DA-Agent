export interface Evidence {
  file: string
  fields: string[]
  ids: string[]
  lines: string[]
  preview?: { line: string, values: Record<string, string> }[]
  basis: string[]
  suggestions: string[]
}

export interface Finding {
  review?: boolean
  actual?: string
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
