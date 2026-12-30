// Shared by the offline result adapters and the HTTP client.
export type JsonObject = Record<string, unknown>
export function object(value: unknown): value is JsonObject {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
}
