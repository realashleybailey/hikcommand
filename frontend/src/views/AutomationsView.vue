<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { Pencil, Play, Plus, Trash2, X } from 'lucide-vue-next'
import { api } from '../lib/api'
import { cloneValue, useCacheStore } from '../stores/cache'
import { useToastStore } from '../stores/toast'

const toast = useToastStore()
const cache = useCacheStore()

const rules = ref<any[]>([])
const showForm = ref(false)
const editingId = ref<number | null>(null)
const draft = ref({
  name: '',
  description: '',
  enabled: true,
  trigger_type: 'adm_cid.event',
  conditions_json: '{"qcodes":["1130"]}',
  cooldown_sec: 10,
  actions_json: '[{"type":"announce.speak","text":"Alert: {{cid_message}}","chime":true}]',
})

async function load(force = false) {
  await cache.swr('rules', () => api('/api/rules'), {
    ttlMs: 2000,
    force,
    onData: (data) => { rules.value = data },
  })
}

function openNew() {
  editingId.value = null
  draft.value = {
    name: '',
    description: '',
    enabled: true,
    trigger_type: 'adm_cid.event',
    conditions_json: '{"qcodes":["1130"]}',
    cooldown_sec: 10,
    actions_json: '[{"type":"announce.speak","text":"Alert: {{cid_message}}","chime":true}]',
  }
  showForm.value = true
}

function openEdit(r: any) {
  editingId.value = r.id
  draft.value = {
    name: r.name,
    description: r.description || '',
    enabled: r.enabled,
    trigger_type: r.trigger_type,
    conditions_json: formatJson(r.conditions_json || '{}'),
    cooldown_sec: r.cooldown_sec,
    actions_json: formatJson(r.actions_json || '[]'),
  }
  showForm.value = true
}

function formatJson(raw: string): string {
  try {
    return JSON.stringify(JSON.parse(raw), null, 2)
  } catch {
    return raw
  }
}

async function saveRule() {
  const snapshot = cloneValue(rules.value)
  const payload = cloneValue(draft.value)
  const editId = editingId.value
  if (editId !== null) {
    const idx = rules.value.findIndex((r) => r.id === editId)
    if (idx !== -1) rules.value[idx] = { ...rules.value[idx], ...payload }
  } else {
    rules.value.push({ id: -Date.now(), ...payload })
  }
  cache.set('rules', rules.value)
  showForm.value = false
  editingId.value = null

  try {
    if (editId !== null) {
      await api(`/api/rules/${editId}`, { method: 'PUT', body: JSON.stringify(payload) })
      toast.success(`Updated rule "${payload.name}"`)
    } else {
      await api('/api/rules', { method: 'POST', body: JSON.stringify(payload) })
      toast.success(`Created rule "${payload.name}"`)
    }
    await load(true)
  } catch (e: any) {
    rules.value = snapshot
    cache.set('rules', snapshot)
    toast.error(e.message)
  }
}

async function toggleRule(r: any) {
  const snapshot = cloneValue(rules.value)
  const next = !r.enabled
  r.enabled = next
  cache.set('rules', rules.value)
  try {
    await api(`/api/rules/${r.id}`, { method: 'PUT', body: JSON.stringify({ ...r, enabled: next }) })
    toast.info(`Rule ${next ? 'enabled' : 'disabled'}`)
    await load(true)
  } catch (e: any) {
    rules.value = snapshot
    cache.set('rules', snapshot)
    toast.error(e.message)
  }
}

async function deleteRule(id: number) {
  const snapshot = cloneValue(rules.value)
  rules.value = rules.value.filter((r) => r.id !== id)
  cache.set('rules', rules.value)
  try {
    await api(`/api/rules/${id}`, { method: 'DELETE' })
    toast.success('Rule deleted')
    await load(true)
  } catch (e: any) {
    rules.value = snapshot
    cache.set('rules', snapshot)
    toast.error(e.message)
  }
}

async function testRule(r: any) {
  const conds = JSON.parse(r.conditions_json || '{}')
  await api('/api/triggers/fire', {
    method: 'POST',
    body: JSON.stringify({
      event_type: r.trigger_type,
      summary: `Test ${r.name}`,
      payload: { ...conds, qcode: conds.qcodes?.[0], cid_message: 'Test zone alert', zone_name: 'Hallway' },
    }),
  })
  toast.info(`Fired test for "${r.name}"`)
}

onMounted(load)
</script>

<template>
  <div class="space-y-6">
    <div class="flex items-center justify-between">
      <div>
        <h1 class="text-2xl font-semibold text-white">Automations &amp; Triggers</h1>
        <p class="text-sm text-slate-400">Wire any doorbell, AX PRO ADM-CID, Proxmox, or webhook trigger to actions</p>
      </div>
      <button @click="openNew" class="flex items-center gap-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 px-3.5 py-2 text-xs font-medium text-white">
        <Plus class="w-4 h-4" /> New Rule
      </button>
    </div>

    <form v-if="showForm" @submit.prevent="saveRule" class="rounded-xl border border-indigo-500/40 bg-slate-900/90 p-5 space-y-4 text-xs">
      <div class="flex items-center justify-between">
        <h2 class="text-sm font-semibold text-white">{{ editingId !== null ? 'Edit Rule' : 'New Rule' }}</h2>
        <button type="button" @click="showForm = false" class="text-slate-400 hover:text-white"><X class="w-4 h-4" /></button>
      </div>
      <div class="grid grid-cols-1 md:grid-cols-4 gap-4">
        <div>
          <label class="text-slate-400 block mb-1">Rule Name</label>
          <input v-model="draft.name" required class="w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 text-white" />
        </div>
        <div>
          <label class="text-slate-400 block mb-1">Description</label>
          <input v-model="draft.description" class="w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 text-white" />
        </div>
        <div>
          <label class="text-slate-400 block mb-1">Trigger Type</label>
          <select v-model="draft.trigger_type" class="w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 text-white">
            <option value="doorbell.ring">doorbell.ring</option>
            <option value="doorbell.unlock">doorbell.unlock</option>
            <option value="adm_cid.event">adm_cid.event</option>
            <option value="proxmox.alert">proxmox.alert</option>
            <option value="proxmox.ok">proxmox.ok</option>
            <option value="manual">manual</option>
          </select>
        </div>
        <div>
          <label class="text-slate-400 block mb-1">Cooldown (sec)</label>
          <input v-model.number="draft.cooldown_sec" type="number" step="0.5" class="w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 text-white" />
        </div>
      </div>
      <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
        <div>
          <label class="text-slate-400 block mb-1">Conditions (JSON)</label>
          <textarea v-model="draft.conditions_json" rows="5" class="w-full font-mono rounded border border-slate-700 bg-slate-950 p-2.5 text-white" />
        </div>
        <div>
          <label class="text-slate-400 block mb-1">Actions (JSON — announce.speak, decoder.open_popup, light.set_state, webhook.post)</label>
          <textarea v-model="draft.actions_json" rows="5" class="w-full font-mono rounded border border-slate-700 bg-slate-950 p-2.5 text-white" />
        </div>
      </div>
      <div class="flex justify-end gap-2">
        <button type="button" @click="showForm = false" class="rounded-lg border border-slate-700 px-3 py-1.5 text-slate-300">Cancel</button>
        <button type="submit" class="rounded-lg bg-indigo-600 hover:bg-indigo-500 px-4 py-1.5 font-medium text-white">
          {{ editingId !== null ? 'Save Changes' : 'Create Rule' }}
        </button>
      </div>
    </form>

    <div class="space-y-3">
      <div v-for="r in rules" :key="r.id" class="rounded-xl border border-slate-800 bg-slate-900/60 p-4 flex flex-wrap items-center justify-between gap-4">
        <div class="min-w-0">
          <div class="flex items-center gap-2">
            <span class="font-semibold text-white">{{ r.name }}</span>
            <span class="text-xs px-2 py-0.5 rounded bg-indigo-500/20 text-indigo-300 font-mono">{{ r.trigger_type }}</span>
            <span class="text-xs text-slate-500">cooldown {{ r.cooldown_sec }}s</span>
          </div>
          <div class="text-xs text-slate-400 mt-1">{{ r.description }}</div>
        </div>
        <div class="flex items-center gap-2">
          <button @click="testRule(r)" class="p-2 rounded-lg border border-slate-700 text-amber-300 hover:bg-slate-800" title="Test Fire">
            <Play class="w-3.5 h-3.5" />
          </button>
          <button @click="openEdit(r)" class="p-2 rounded-lg border border-slate-700 text-slate-300 hover:bg-slate-800" title="Edit Rule">
            <Pencil class="w-3.5 h-3.5" />
          </button>
          <button
            @click="toggleRule(r)"
            class="rounded-lg px-3 py-1.5 text-xs font-medium"
            :class="r.enabled ? 'bg-emerald-500/20 text-emerald-300' : 'bg-slate-800 text-slate-400'"
          >
            {{ r.enabled ? 'Enabled' : 'Disabled' }}
          </button>
          <button @click="deleteRule(r.id)" class="p-2 rounded-lg border border-slate-700 text-rose-400 hover:bg-slate-800" title="Delete Rule">
            <Trash2 class="w-3.5 h-3.5" />
          </button>
        </div>
      </div>
    </div>
  </div>
</template>
