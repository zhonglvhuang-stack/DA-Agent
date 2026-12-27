import { defineStore } from 'pinia'
import { ref } from 'vue'

export const standalone = import.meta.env.MODE === 'offline'
export const configuredBackend = standalone ? '' : (import.meta.env.VITE_API_BASE_URL ?? '').trim()

export const useConnection = defineStore('connection', () => {
  const online = ref(!standalone && !!configuredBackend)
  if (!standalone) {
    try {
      const previous = sessionStorage.getItem('da-mode')
      if (previous) online.value = previous === 'backend'
    } catch { /* Private windows may disallow storage. */ }
  }
  const settingsOpen = ref<'list' | 'add' | null>(null)
  const state = ref<'idle' | 'loading' | 'ready' | 'partial' | 'error'>('idle')
  const sending = ref(false)

  function switchMode() {
    if (standalone || sending.value) return
    settingsOpen.value = null
    state.value = 'idle'
    online.value = !online.value
    try {
      sessionStorage.setItem('da-mode', online.value ? 'backend' : 'demo')
    } catch { /* The switch still works until reload. */ }
  }

  return { online, settingsOpen, state, sending, switchMode }
})
