<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { Volume2, VolumeX } from 'lucide-vue-next'
import { api } from '../lib/api'
import { useToastStore } from '../stores/toast'

const toast = useToastStore()
const text = ref('')
const chime = ref(true)
const history = ref<any[]>([])
const outputs = ref<any[]>([])

async function load() {
  history.value = await api('/api/announce/history')
  outputs.value = await api('/api/announce/outputs')
}

async function speak() {
  if (!text.value.trim()) return
  try {
    await api('/api/announce', { method: 'POST', body: JSON.stringify({ text: text.value, chime: chime.value }) })
    toast.success('Announcement queued')
    text.value = ''
    await load()
  } catch (e: any) {
    toast.error(e.message)
  }
}

async function toggleOutput(o: any) {
  try {
    const next = !o.enabled
    await api(`/api/announce/outputs/${o.id}`, {
      method: 'PUT',
      body: JSON.stringify({ enabled: next }),
    })
    toast.success(next ? `Announcements enabled on ${o.name}` : `Announcements muted on ${o.name}`)
    await load()
  } catch (e: any) {
    toast.error(e.message)
  }
}

onMounted(load)
</script>

<template>
  <div class="space-y-6">
    <div>
      <h1 class="text-2xl font-semibold text-white">Voice Announcements</h1>
      <p class="text-sm text-slate-400">Piper neural TTS &amp; HDMI audio output routing</p>
    </div>

    <!-- Output Routing -->
    <div class="rounded-xl border border-slate-800 bg-slate-900/60 p-5 space-y-3">
      <div>
        <h2 class="text-sm font-semibold text-white">Announcement Audio Outputs</h2>
        <p class="text-xs text-slate-400">Select which HDMI outputs play voice announcements (managed invisibly in the background)</p>
      </div>
      <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
        <button
          v-for="o in outputs"
          :key="o.id"
          @click="toggleOutput(o)"
          class="flex items-center justify-between rounded-xl border p-3.5 text-left transition"
          :class="o.enabled ? 'border-emerald-500/50 bg-emerald-500/15' : 'border-slate-800 bg-slate-950/60 hover:border-slate-700'"
        >
          <div>
            <div class="text-sm font-semibold text-white">{{ o.name }}</div>
            <div class="text-[11px]" :class="o.mapped_on_wall ? 'text-slate-400' : 'text-amber-400'">
              {{ o.mapped_on_wall ? (o.enabled ? 'Active' : 'Muted') : 'Not on Video Wall' }}
            </div>
          </div>
          <component :is="o.enabled ? Volume2 : VolumeX" class="w-4 h-4" :class="o.enabled ? 'text-emerald-400' : 'text-slate-500'" />
        </button>
      </div>
    </div>

    <form @submit.prevent="speak" class="rounded-xl border border-slate-800 bg-slate-900/60 p-5 space-y-4">
      <textarea
        v-model="text"
        rows="3"
        placeholder="Type an announcement to speak on enabled HDMI outputs..."
        class="w-full rounded-lg border border-slate-700 bg-slate-950 p-3 text-sm text-white focus:border-indigo-500 focus:outline-none"
      />
      <div class="flex items-center justify-between">
        <label class="flex items-center gap-2 text-xs text-slate-300">
          <input v-model="chime" type="checkbox" class="rounded border-slate-700 bg-slate-950" />
          Play two-tone chime before speaking
        </label>
        <button type="submit" class="flex items-center gap-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 px-4 py-2 text-xs font-medium text-white">
          <Volume2 class="w-4 h-4" /> Speak Now
        </button>
      </div>
    </form>

    <div class="rounded-xl border border-slate-800 bg-slate-900/60 overflow-hidden">
      <div class="px-5 py-3 border-b border-slate-800 text-sm font-semibold text-white">Recent Announcements</div>
      <div class="divide-y divide-slate-800/70">
        <div v-if="!history.length" class="p-6 text-sm text-slate-500 text-center">No announcements spoken yet.</div>
        <div v-for="(h, idx) in history" :key="idx" class="px-5 py-3 flex items-center justify-between text-sm">
          <span class="text-slate-200">{{ h.text }}</span>
          <span class="text-xs text-slate-500">{{ h.ts }}</span>
        </div>
      </div>
    </div>
  </div>
</template>
