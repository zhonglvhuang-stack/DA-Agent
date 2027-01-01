// Shared by the offline result adapters and the HTTP client.
export type JsonObject = Record<string, unknown>
export function object(value: unknown): value is JsonObject {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
}

export const credentialValue = /\b(?:bearer\s+\S+|sk-[\w-]{8,})|(?:api[_-]?key|password|token|secret|authorization)\s*["']?\s*[:=]/i

export function publicText(value: unknown) {
  if (typeof value === 'number' && Number.isFinite(value)) return String(value)
  if (typeof value !== 'string' || credentialValue.test(value)) return ''
  return value.trim()
}
