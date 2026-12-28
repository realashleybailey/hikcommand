import { defineStore } from 'pinia'
import { ref } from 'vue'

export interface ToastItem {
  id: number
  kind: 'success' | 'error' | 'info'
  message: string
}

export const useToastStore = defineStore('toast', () => {
  const items = ref<ToastItem[]>([])
  let nextId = 1

  function push(kind: ToastItem['kind'], message: string, durationMs = 3500) {
    const id = nextId++
    items.value.push({ id, kind, message })
    if (durationMs > 0) {
      setTimeout(() => remove(id), durationMs)
    }
  }

  function remove(id: number) {
    items.value = items.value.filter((t) => t.id !== id)
  }

  const success = (message: string) => push('success', message, 3200)
  const error = (message: string) => push('error', message, 5500)
  const info = (message: string) => push('info', message, 3200)

  return { items, push, remove, success, error, info }
})
