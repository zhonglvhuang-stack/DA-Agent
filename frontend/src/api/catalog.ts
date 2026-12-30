import type { Mode } from '../types/governance'
import { ApiError, object, request, string, validId } from './http'

export const wireMode = { diagnose: 'diagnose', impute: 'completion', outlier: 'anomaly' } as const
export const missingRates = [0.1, 0.2, 0.3] as const
export const rateHint = '缺失比例请选择 10%、20% 或 30%。'

export interface RemoteCase {
  unified: boolean
  goal: string
  id: string
  name: string
  source: string
  modes: Mode[]
  reason: string
}
export interface ModelOption {
  id: string
  model: string
  configured: boolean
}
export interface ModelDirectory {
  defaultId: string
  models: ModelOption[]
}

export async function getHealth(signal: AbortSignal) {
  const data = await request('/health', { signal })
  if (!object(data) || !string(data.status)) throw new ApiError('无法识别健康检查结果。')
  return {
    status: data.status,
    source: string(data.source) ? data.source : '未知',
    planner: string(data.planner_source) ? data.planner_source : '未知',
  }
}

export async function getModels(signal: AbortSignal): Promise<ModelDirectory> {
  const data = await request('/api/models', { signal })
  if (!object(data) || !Array.isArray(data.models)) throw new ApiError('无法识别模型列表。')
  const seen = new Set<string>()
  const models = data.models.map(item => {
    if (!object(item) || !validId(item.id) || seen.has(item.id) || !string(item.model) || typeof item.configured !== 'boolean') {
      throw new ApiError('模型信息不完整或编号重复。')
    }
    seen.add(item.id)
    return { id: item.id, model: item.model, configured: item.configured }
  })
  return { defaultId: string(data.default_model_id) ? data.default_model_id : '', models }
}

export async function getCases(signal: AbortSignal): Promise<RemoteCase[]> {
  const data = await request('/api/cases', { signal })
  if (!Array.isArray(data)) throw new ApiError('无法识别案例列表。')
  const seen = new Set<string>()
  return data.map(item => {
    if (!object(item) || !validId(item.case_id) || seen.has(item.case_id) || !string(item.name) || !Array.isArray(item.modes)) {
      throw new ApiError('案例信息不完整或编号重复。')
    }
    seen.add(item.case_id)
    const available = item.modes
    return {
      unified: available.includes('governance'), id: item.case_id, name: item.name, source: string(item.source) ? item.source : '未知',
      goal: string(item.goal) ? item.goal.trim().slice(0, 500) : '',
      modes: (Object.keys(wireMode) as Mode[]).filter(key => available.includes(wireMode[key]) || (key === 'diagnose' && available.includes('governance'))),
      reason: string(item.reason) ? item.reason : '',
    }
  })
}
