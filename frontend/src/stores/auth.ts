import { defineStore } from 'pinia'
import { ref } from 'vue'
import { startAuthentication } from '@simplewebauthn/browser'
import { api } from '../lib/api'
import { useCacheStore } from './cache'

export interface UserInfo {
  id: number
  username: string
  display_name: string
  email?: string
  role: string
}

export const useAuthStore = defineStore('auth', () => {
  const user = ref<UserInfo | null>(null)
  const checked = ref(false)
  const methods = ref<{ password: boolean; passkeys: boolean; oidc: { id: number; name: string }[] }>({
    password: true,
    passkeys: false,
    oidc: [],
  })

  async function fetchMe() {
    try {
      user.value = await api<UserInfo>('/api/auth/me')
    } catch {
      user.value = null
    } finally {
      checked.value = true
    }
  }

  async function fetchMethods() {
    try {
      methods.value = await api('/api/auth/methods')
    } catch {
      // ignore
    }
  }

  async function loginPassword(username: string, password: string) {
    const res = await api<{ user: UserInfo }>('/api/auth/login', {
      method: 'POST',
      body: JSON.stringify({ username, password }),
    })
    user.value = res.user
  }

  async function loginPasskey() {
    const opts = await api<any>('/api/auth/passkey/login/options', { method: 'POST' })
    const challenge_id = opts.challenge_id
    delete opts.challenge_id
    const cred = await startAuthentication({ optionsJSON: opts })
    const res = await api<{ user: UserInfo }>('/api/auth/passkey/login/verify', {
      method: 'POST',
      body: JSON.stringify({ challenge_id, credential: cred }),
    })
    user.value = res.user
  }

  async function logout() {
    await api('/api/auth/logout', { method: 'POST' })
    user.value = null
    useCacheStore().clearAll()
  }

  return { user, checked, methods, fetchMe, fetchMethods, loginPassword, loginPasskey, logout }
})
