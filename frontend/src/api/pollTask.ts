import type { GovernanceClient } from './governance'
import type { TaskProgress } from '../types/governance'

export function delay(ms: number, signal: AbortSignal) {
  return new Promise<void>((resolve, reject) => {
    signal.throwIfAborted()
    const timer = setTimeout(() => {
      signal.removeEventListener('abort', onAbort)
      resolve()
    }, ms)
    function onAbort() {
      clearTimeout(timer)
      reject(signal.reason)
    }
    signal.addEventListener('abort', onAbort, { once: true })
  })
}

// Wait for each response before scheduling the next read. No overlapping requests.
export async function pollTask(api: GovernanceClient, id: string, signal: AbortSignal,
  update: (progress: TaskProgress) => void, interval = 450) {
  while (true) {
    signal.throwIfAborted()
    const progress = await api.getProgress(id, signal)
    signal.throwIfAborted()
    update(progress)
    if (progress.status === 'failed') throw new Error(progress.message)
    if (progress.status === 'completed') return
    await delay(interval, signal)
  }
}
