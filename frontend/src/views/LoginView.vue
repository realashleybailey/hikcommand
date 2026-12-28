<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { Fingerprint, KeyRound, Lock } from 'lucide-vue-next'
import { useAuthStore } from '../stores/auth'

const auth = useAuthStore()
const router = useRouter()

const username = ref('admin')
const password = ref('')
const error = ref('')
const loading = ref(false)

onMounted(() => {
  auth.fetchMethods()
})

async function onPasswordLogin() {
  error.value = ''
  loading.value = true
  try {
    await auth.loginPassword(username.value, password.value)
    router.push('/')
  } catch (e: any) {
    error.value = e.message || 'Login failed'
  } finally {
    loading.value = false
  }
}

async function onPasskeyLogin() {
  error.value = ''
  loading.value = true
  try {
    await auth.loginPasskey()
    router.push('/')
  } catch (e: any) {
    error.value = e.message || 'Passkey sign-in failed'
  } finally {
    loading.value = false
  }
}

function onOidcLogin() {
  window.location.href = '/api/auth/oidc/login'
}
</script>

<template>
  <div class="min-h-screen flex items-center justify-center p-4 bg-gradient-to-br from-slate-950 via-slate-900 to-indigo-950/30">
    <div class="w-full max-w-md rounded-2xl border border-slate-800 bg-slate-900/80 backdrop-blur p-8 shadow-2xl">
      <div class="flex items-center gap-3 mb-6">
        <div class="h-11 w-11 rounded-xl bg-indigo-500/20 border border-indigo-400/30 flex items-center justify-center text-indigo-400">
          <Lock class="w-5 h-5" />
        </div>
        <div>
          <h1 class="text-xl font-semibold text-white">HikCommand</h1>
          <p class="text-xs text-slate-400">Sign in to manage streams, video wall &amp; alerts</p>
        </div>
      </div>

      <div v-if="error" class="mb-4 rounded-lg border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-sm text-rose-300">
        {{ error }}
      </div>

      <form @submit.prevent="onPasswordLogin" class="space-y-4">
        <div>
          <label class="block text-xs font-medium text-slate-400 mb-1">Username</label>
          <input
            v-model="username"
            type="text"
            required
            class="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white focus:border-indigo-500 focus:outline-none"
          />
        </div>
        <div>
          <label class="block text-xs font-medium text-slate-400 mb-1">Password</label>
          <input
            v-model="password"
            type="password"
            required
            class="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white focus:border-indigo-500 focus:outline-none"
          />
        </div>
        <button
          type="submit"
          :disabled="loading"
          class="w-full rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 py-2.5 text-sm font-medium text-white transition"
        >
          {{ loading ? 'Signing in...' : 'Sign in with Password' }}
        </button>
      </form>

      <div v-if="auth.methods.passkeys || auth.methods.oidc.length" class="mt-6 pt-6 border-t border-slate-800 space-y-2.5">
        <button
          v-if="auth.methods.passkeys"
          @click="onPasskeyLogin"
          :disabled="loading"
          class="w-full flex items-center justify-center gap-2 rounded-lg border border-slate-700 bg-slate-800/70 hover:bg-slate-800 py-2.5 text-sm font-medium text-slate-200 transition"
        >
          <Fingerprint class="w-4 h-4 text-indigo-400" />
          Sign in with Passkey
        </button>
        <button
          v-for="p in auth.methods.oidc"
          :key="p.id"
          @click="onOidcLogin"
          class="w-full flex items-center justify-center gap-2 rounded-lg border border-slate-700 bg-slate-800/70 hover:bg-slate-800 py-2.5 text-sm font-medium text-slate-200 transition"
        >
          <KeyRound class="w-4 h-4 text-emerald-400" />
          Sign in with {{ p.name }}
        </button>
      </div>
    </div>
  </div>
</template>
