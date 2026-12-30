// Shared UI mode names. The sample result types below stay local to the demo.
export type Mode = 'diagnose' | 'impute' | 'outlier'

export interface CaseSummary {
  id: string
  name: string
  source: string
  modes: Mode[]
  exampleId: string
}

export interface TaskInput {
  caseId: string
  goal: string
}

export const stageNames = ['数据诊断', '异常检测', '缺失补全', '结果验证', '生成报告'] as const
export type Stage = 0 | 1 | 2 | 3 | 4
export type TaskProgress =
  | { status: 'queued' | 'running' | 'completed', stage: Stage }
  | { status: 'failed', stage: Stage, message: string }

export interface SampleRow {
  index: number
  key: string
  group: string
  value: number | null
  reference?: number
}

export interface SampleTable {
  id: string
  keyLabel: string
  groupLabel: string
  valueLabel: string
  unit: string
  rows: SampleRow[]
  labeledOutliers: number[]
}

export type IssueKind = '缺失值' | '重复标识' | '疑似异常'

export interface Issue {
  row: number
  kind: IssueKind
  field: string
  evidence: string
  suggestion: string
}

export interface Experiment {
  method: string
  value: number
  mae: number
  rmse: number
}

export interface Detection {
  method: string
  indices: number[]
  precision: number
  recall: number
  f1: number
}

export interface Result {
  name: string
  input?: TaskInput
  table: SampleTable
  issues: Issue[]
  affected: number
  missing: SampleRow[]
  duplicates: number
  lower: number
  upper: number
  fills: [Experiment, Experiment]
  detectors: [Detection, Detection]
}

export interface ReportFile {
  filename: string
  text: string
}
