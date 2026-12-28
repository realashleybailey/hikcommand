import { defineStore } from 'pinia'
import { ref } from 'vue'

export interface ToastItem {
  id: number
  kind: 'success' | 'error' | 'info'
  title: string
  message: string
  durationMs: number
}

export const useToastStore = defineStore('toast', () => {
  const items = ref<ToastItem[]>([])
  let nextId = 1

  function push(kind: ToastItem['kind'], message: string, durationMs = 3400, title?: string) {
    const id = nextId++
    const defaultTitle = kind === 'success' ? 'Success' : kind === 'error' ? 'Error' : 'Notice'
    items.value.push({ id, kind, title: title || defaultTitle, message, durationMs })
    if (items.value.length > 5) {
      items.value.shift()
    }
    if (durationMs > 0) {
      setTimeout(() => remove(id), durationMs)
    }
  }

  function remove(id: number) {
    items.value = items.value.filter((t) => t.id !== id)
  }

  const success = (message: string, title?: string) => push('success', message, 3200, title)
  const error = (message: string, title?: string) => push('error', message, 5500, title)
  const info = (message: string, title?: string) => push('info', message, 3200, title)

  return { items, push, remove, success, error, info }
})
