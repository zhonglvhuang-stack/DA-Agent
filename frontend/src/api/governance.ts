import type { CaseSummary, ReportFile, Result, TaskInput, TaskProgress } from '../types/governance'

// Keep the UI independent of any proposed FastAPI paths and response envelopes.
export interface GovernanceClient {
  listCases(signal: AbortSignal): Promise<CaseSummary[]>
  createTask(input: TaskInput, signal: AbortSignal): Promise<{ id: string }>
  getProgress(id: string, signal: AbortSignal): Promise<TaskProgress>
  getResult(id: string, signal: AbortSignal): Promise<Result>
  downloadReport(id: string, signal: AbortSignal): Promise<ReportFile>
}

export function messageOf(error: unknown) {
  if (error instanceof DOMException && error.name === 'TimeoutError') return '读取示例超时，请重试。'
  if (error instanceof TypeError) return '无法读取本地示例，请检查前端服务后重试。'
  return error instanceof Error ? error.message : '示例加载失败，请重试。'
}
