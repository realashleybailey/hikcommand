import { defineStore } from 'pinia'
import { reactive } from 'vue'

const STORAGE_PREFIX = 'hikcommand:swr:'

interface CacheEntry<T = any> {
  data: T
  updatedAt: number
}

export function cloneValue<T>(val: T): T {
  try {
    return structuredClone(val)
  } catch {
    return JSON.parse(JSON.stringify(val))
  }
}

export const useCacheStore = defineStore('cache', () => {
  const entries = reactive<Record<string, CacheEntry>>({})
  const inflight = new Map<string, Promise<any>>()

  function readStorage<T>(key: string): CacheEntry<T> | undefined {
    try {
      const raw = localStorage.getItem(STORAGE_PREFIX + key)
      if (!raw) return undefined
      const parsed = JSON.parse(raw)
      if (parsed && 'data' in parsed && typeof parsed.updatedAt === 'number') {
        entries[key] = parsed
        return parsed
      }
    } catch {
      // ignore storage errors
    }
    return undefined
  }

  function writeStorage(key: string, entry: CacheEntry) {
    try {
      localStorage.setItem(STORAGE_PREFIX + key, JSON.stringify(entry))
    } catch {
      // ignore quota / private mode errors
    }
  }

  function getEntry<T>(key: string): CacheEntry<T> | undefined {
    return (entries[key] as CacheEntry<T> | undefined) || readStorage<T>(key)
  }

  function get<T>(key: string): T | undefined {
    return getEntry<T>(key)?.data
  }

  function set<T>(key: string, data: T): T {
    const entry: CacheEntry<T> = { data: cloneValue(data), updatedAt: Date.now() }
    entries[key] = entry
    writeStorage(key, entry)
    return entry.data
  }

  function mutate<T>(key: string, updater: (prev: T) => T): T | undefined {
    const prev = get<T>(key)
    if (prev === undefined) return undefined
    return set(key, updater(cloneValue(prev)))
  }

  function invalidate(keyOrPrefix: string) {
    for (const k of Object.keys(entries)) {
      if (k === keyOrPrefix || k.startsWith(keyOrPrefix)) {
        delete entries[k]
      }
    }
    try {
      for (let i = localStorage.length - 1; i >= 0; i--) {
        const k = localStorage.key(i)
        if (k && k.startsWith(STORAGE_PREFIX)) {
          const rawKey = k.slice(STORAGE_PREFIX.length)
          if (rawKey === keyOrPrefix || rawKey.startsWith(keyOrPrefix)) {
            localStorage.removeItem(k)
          }
        }
      }
    } catch {
      // ignore
    }
  }

  function clearAll() {
    for (const k of Object.keys(entries)) {
      delete entries[k]
    }
    try {
      for (let i = localStorage.length - 1; i >= 0; i--) {
        const k = localStorage.key(i)
        if (k && k.startsWith(STORAGE_PREFIX)) {
          localStorage.removeItem(k)
        }
      }
    } catch {
      // ignore
    }
  }

  async function swr<T>(
    key: string,
    fetcher: () => Promise<T>,
    opts?: {
      ttlMs?: number
      force?: boolean
      onData?: (data: T, fromCache: boolean) => void
    },
  ): Promise<T> {
    const entry = getEntry<T>(key)
    const ttlMs = opts?.ttlMs ?? 1500
    if (entry !== undefined) {
      opts?.onData?.(cloneValue(entry.data), true)
      if (!opts?.force && Date.now() - entry.updatedAt < ttlMs) {
        return cloneValue(entry.data)
      }
    }

    const existing = inflight.get(key)
    if (existing) {
      const data = await existing
      opts?.onData?.(cloneValue(data), false)
      return cloneValue(data)
    }

    const promise = fetcher()
      .then((fresh) => {
        set(key, fresh)
        opts?.onData?.(cloneValue(fresh), false)
        return fresh
      })
      .finally(() => {
        inflight.delete(key)
      })

    inflight.set(key, promise)
    const data = await promise
    return cloneValue(data)
  }

  return { entries, get, set, mutate, invalidate, clearAll, swr }
})
