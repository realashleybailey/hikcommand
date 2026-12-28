<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { startRegistration } from '@simplewebauthn/browser'
import { Copy, Fingerprint, Key, Shield, Trash2 } from 'lucide-vue-next'
import BaseModal from '../components/BaseModal.vue'
import { api } from '../lib/api'
import { useToastStore } from '../stores/toast'

const toast = useToastStore()

const passkeys = ref<any[]>([])
const apiKeys = ref<any[]>([])
const oidc = ref<any>({ enabled: false, name: 'Primary SSO', discovery_url: '', client_id: '', client_secret: '', scopes: 'openid profile email', auto_create_users: true })

const newPasskeyName = ref('MacBook Touch ID')
const newKeyName = ref('')
const revealedKey = ref('')
const pwForm = ref({ current_password: '', new_password: '' })

async function load() {
  passkeys.value = await api('/api/auth/passkeys')
  apiKeys.value = await api('/api/keys')
  oidc.value = { ...(await api('/api/auth/oidc/config')), client_secret: '' }
}

async function registerPasskey() {
  try {
    const opts = await api<any>('/api/auth/passkey/register/options', { method: 'POST' })
    const cred = await startRegistration({ optionsJSON: opts })
    await api('/api/auth/passkey/register/verify', {
      method: 'POST',
      body: JSON.stringify({ name: newPasskeyName.value, credential: cred }),
    })
    toast.success('Passkey registered')
    await load()
  } catch (e: any) {
    toast.error(e.message)
  }
}

async function deletePasskey(id: number) {
  await api(`/api/auth/passkeys/${id}`, { method: 'DELETE' })
  await load()
}

async function createApiKey() {
  if (!newKeyName.value.trim()) return
  const res = await api<{ key: string }>('/api/keys', { method: 'POST', body: JSON.stringify({ name: newKeyName.value }) })
  revealedKey.value = res.key
  newKeyName.value = ''
  await load()
}

async function revokeApiKey(id: number) {
  await api(`/api/keys/${id}`, { method: 'DELETE' })
  await load()
}

async function saveOidc() {
  try {
    await api('/api/auth/oidc/config', { method: 'PUT', body: JSON.stringify(oidc.value) })
    toast.success('OIDC settings saved')
  } catch (e: any) {
    toast.error(e.message)
  }
}

async function changePassword() {
  try {
    await api('/api/auth/password', { method: 'POST', body: JSON.stringify(pwForm.value) })
    pwForm.value = { current_password: '', new_password: '' }
    toast.success('Password updated')
  } catch (e: any) {
    toast.error(e.message)
  }
}

function copyKey() {
  navigator.clipboard.writeText(revealedKey.value)
  toast.info('API key copied to clipboard')
}

onMounted(load)
</script>

<template>
  <div class="space-y-6">
    <div>
      <h1 class="text-2xl font-semibold text-white">Security &amp; API Keys</h1>
      <p class="text-sm text-slate-400">Password, WebAuthn Passkeys, OIDC Single Sign-On &amp; API keys</p>
    </div>

    <div class="grid grid-cols-1 lg:grid-cols-2 gap-6">
      <!-- Passkeys -->
      <div class="rounded-2xl border border-white/[0.07] bg-slate-900/60 backdrop-blur-sm p-5 space-y-4">
        <div class="flex items-center gap-2 text-sm font-semibold text-white">
          <Fingerprint class="w-4 h-4 text-indigo-400" /> Passkeys (WebAuthn)
        </div>
        <div class="flex gap-2">
          <input v-model="newPasskeyName" placeholder="Passkey label" class="flex-1 rounded-xl border border-white/10 bg-slate-950 px-3 py-1.5 text-xs text-white" />
          <button @click="registerPasskey" class="rounded-xl bg-indigo-600 hover:bg-indigo-500 px-3 py-1.5 text-xs font-medium text-white transition-all active:scale-[0.98]">
            Register Passkey
          </button>
        </div>
        <div class="space-y-2">
          <div v-for="pk in passkeys" :key="pk.id" class="flex items-center justify-between rounded-xl border border-white/10 bg-slate-950/70 px-3 py-2 text-xs">
            <span class="text-slate-200">{{ pk.name }}</span>
            <button @click="deletePasskey(pk.id)" class="text-rose-400 hover:text-rose-300 transition-colors"><Trash2 class="w-3.5 h-3.5" /></button>
          </div>
        </div>
      </div>

      <!-- API Keys -->
      <div class="rounded-2xl border border-white/[0.07] bg-slate-900/60 backdrop-blur-sm p-5 space-y-4">
        <div class="flex items-center gap-2 text-sm font-semibold text-white">
          <Key class="w-4 h-4 text-amber-400" /> API Keys
        </div>
        <div class="flex gap-2">
          <input v-model="newKeyName" placeholder="Key name (e.g. Home Assistant)" class="flex-1 rounded-xl border border-white/10 bg-slate-950 px-3 py-1.5 text-xs text-white" />
          <button @click="createApiKey" class="rounded-xl bg-indigo-600 hover:bg-indigo-500 px-3 py-1.5 text-xs font-medium text-white transition-all active:scale-[0.98]">
            Generate
          </button>
        </div>
        <div class="space-y-2">
          <div v-for="k in apiKeys" :key="k.id" class="flex items-center justify-between rounded-xl border border-white/10 bg-slate-950/70 px-3 py-2 text-xs">
            <div>
              <div class="text-slate-200 font-medium">{{ k.name }}</div>
              <div class="text-slate-500 font-mono">{{ k.prefix }}...</div>
            </div>
            <button @click="revokeApiKey(k.id)" class="text-rose-400 hover:text-rose-300 transition-colors"><Trash2 class="w-3.5 h-3.5" /></button>
          </div>
        </div>
      </div>

      <!-- OIDC -->
      <form @submit.prevent="saveOidc" class="rounded-2xl border border-white/[0.07] bg-slate-900/60 backdrop-blur-sm p-5 space-y-3 text-xs">
        <div class="flex items-center justify-between">
          <span class="text-sm font-semibold text-white flex items-center gap-2"><Shield class="w-4 h-4 text-emerald-400" /> OIDC Single Sign-On</span>
          <label class="flex items-center gap-1.5 text-slate-300"><input v-model="oidc.enabled" type="checkbox" /> Enabled</label>
        </div>
        <input v-model="oidc.name" placeholder="Provider Name" class="w-full rounded-xl border border-white/10 bg-slate-950 px-3 py-1.5 text-white" />
        <input v-model="oidc.discovery_url" placeholder="https://idp.example.com/.well-known/openid-configuration" class="w-full rounded-xl border border-white/10 bg-slate-950 px-3 py-1.5 text-white" />
        <input v-model="oidc.client_id" placeholder="Client ID" class="w-full rounded-xl border border-white/10 bg-slate-950 px-3 py-1.5 text-white" />
        <input v-model="oidc.client_secret" type="password" placeholder="Client Secret (leave blank to keep existing)" class="w-full rounded-xl border border-white/10 bg-slate-950 px-3 py-1.5 text-white" />
        <button type="submit" class="rounded-xl bg-indigo-600 hover:bg-indigo-500 px-3.5 py-2 font-medium text-white transition-all active:scale-[0.98]">Save OIDC</button>
      </form>

      <!-- Password -->
      <form @submit.prevent="changePassword" class="rounded-2xl border border-white/[0.07] bg-slate-900/60 backdrop-blur-sm p-5 space-y-3 text-xs">
        <div class="text-sm font-semibold text-white">Change Password</div>
        <input v-model="pwForm.current_password" type="password" placeholder="Current password" class="w-full rounded-xl border border-white/10 bg-slate-950 px-3 py-1.5 text-white" />
        <input v-model="pwForm.new_password" type="password" placeholder="New password" class="w-full rounded-xl border border-white/10 bg-slate-950 px-3 py-1.5 text-white" />
        <button type="submit" class="rounded-xl bg-indigo-600 hover:bg-indigo-500 px-3.5 py-2 font-medium text-white transition-all active:scale-[0.98]">Update Password</button>
      </form>
    </div>

    <BaseModal
      :open="Boolean(revealedKey)"
      title="API Key Generated"
      subtitle="Copy this secret key now — it will not be shown again"
      size="md"
      @close="revealedKey = ''"
    >
      <div class="rounded-xl border border-amber-500/30 bg-amber-500/10 p-3.5 flex items-center justify-between gap-2 font-mono text-xs text-white">
        <span class="truncate">{{ revealedKey }}</span>
        <button @click="copyKey" class="p-1.5 rounded-lg bg-amber-500/20 text-amber-300 hover:bg-amber-500/30 transition-colors shrink-0" title="Copy key">
          <Copy class="w-4 h-4" />
        </button>
      </div>
      <template #footer>
        <button @click="revealedKey = ''" class="rounded-xl bg-indigo-600 hover:bg-indigo-500 px-4 py-2 text-xs font-medium text-white">Done</button>
      </template>
    </BaseModal>
  </div>
</template>
