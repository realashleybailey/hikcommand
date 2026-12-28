<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { Save } from 'lucide-vue-next'
import { api } from '../lib/api'

const integrations = ref<Record<string, any>>({})
const zones = ref<any[]>([])
const savedMsg = ref('')

async function load() {
  integrations.value = await api('/api/integrations')
  zones.value = await api('/api/zones')
}

async function saveSection(key: string) {
  await api(`/api/integrations/${key}`, { method: 'PUT', body: JSON.stringify(integrations.value[key]) })
  savedMsg.value = `Saved ${key} configuration`
}

async function saveZone(z: any) {
  await api(`/api/zones/${z.zone_number}`, { method: 'PUT', body: JSON.stringify(z) })
  savedMsg.value = `Saved zone ${z.zone_number}`
}

onMounted(load)
</script>

<template>
  <div class="space-y-6">
    <div>
      <h1 class="text-2xl font-semibold text-white">Integrations &amp; Receivers</h1>
      <p class="text-sm text-slate-400">Decoder, Hikvision Doorbell SDK, AX PRO ADM-CID, Proxmox SSH &amp; Tower Light</p>
    </div>

    <div v-if="savedMsg" class="rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-300">
      {{ savedMsg }}
    </div>

    <div class="grid grid-cols-1 lg:grid-cols-2 gap-6">
      <div v-for="(cfg, key) in integrations" :key="key" class="rounded-xl border border-slate-800 bg-slate-900/60 p-5 space-y-3">
        <div class="flex items-center justify-between">
          <h2 class="text-sm font-semibold text-white uppercase tracking-wide">{{ key }}</h2>
          <button @click="saveSection(String(key))" class="flex items-center gap-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 px-3 py-1.5 text-xs font-medium text-white">
            <Save class="w-3.5 h-3.5" /> Save
          </button>
        </div>
        <div class="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
          <div v-for="(val, field) in cfg" :key="field">
            <label class="text-slate-400 block mb-1">{{ field }}</label>
            <input
              v-if="typeof val === 'boolean'"
              v-model="cfg[field]"
              type="checkbox"
              class="rounded border-slate-700 bg-slate-950"
            />
            <input
              v-else-if="typeof val === 'number'"
              v-model.number="cfg[field]"
              type="number"
              class="w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-white"
            />
            <input
              v-else
              v-model="cfg[field]"
              :type="String(field).includes('password') ? 'password' : 'text'"
              class="w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-white"
            />
          </div>
        </div>
      </div>
    </div>

    <div class="rounded-xl border border-slate-800 bg-slate-900/60 p-5 space-y-3">
      <h2 class="text-sm font-semibold text-white">AX PRO ADM-CID Zones / Areas</h2>
      <div v-if="!zones.length" class="text-xs text-slate-500">Zones auto-populate as ADM-CID events arrive from your AX PRO.</div>
      <div v-for="z in zones" :key="z.zone_number" class="grid grid-cols-1 sm:grid-cols-4 gap-3 items-center text-xs">
        <span class="font-mono text-slate-300">Zone {{ z.zone_number }}</span>
        <input v-model="z.name" class="rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-white" />
        <input v-model="z.area_name" class="rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-white" />
        <button @click="saveZone(z)" class="rounded bg-slate-800 hover:bg-slate-700 px-3 py-1.5 text-slate-200">Update</button>
      </div>
    </div>
  </div>
</template>
