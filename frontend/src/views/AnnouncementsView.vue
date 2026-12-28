<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { Save, Volume2, VolumeX } from 'lucide-vue-next'
import { api } from '../lib/api'
import { cloneValue, useCacheStore } from '../stores/cache'
import { useToastStore } from '../stores/toast'

const toast = useToastStore()
const cache = useCacheStore()
const text = ref('')
const chime = ref(true)
const history = ref<any[]>([])
const outputs = ref<any[]>([])
const streams = ref<any[]>([])
const mixer = ref({ bg_stream_slug: '', bg_volume: 0.35, duck_volume: 0.08 })

function applyAnnounceData(data: { h: any[]; o: any[]; s: any[]; m: any }) {
  history.value = data.h
  outputs.value = data.o
  streams.value = data.s.filter((x: any) => x.slug !== 'announce')
  mixer.value = data.m
}

async function load(force = false) {
  await cache.swr(
    'announce:bundle',
    async () => {
      const [h, o, s, m] = await Promise.all([
        api('/api/announce/history'),
        api('/api/announce/outputs'),
        api('/api/streams'),
        api('/api/announce/mixer'),
      ])
      return { h, o, s, m }
    },
    { ttlMs: 1500, force, onData: applyAnnounceData },
  )
}

async function speak() {
  const msg = text.value.trim()
  if (!msg) return
  const snapshot = cloneValue(history.value)
  history.value.unshift({
    id: `pending-${Date.now()}`,
    text: msg,
    chime: chime.value,
    created_at: new Date().toISOString(),
  })
  text.value = ''
  try {
    await api('/api/announce', { method: 'POST', body: JSON.stringify({ text: msg, chime: chime.value }) })
    toast.success('Announcement queued')
    await load(true)
  } catch (e: any) {
    history.value = snapshot
    text.value = msg
    toast.error(e.message)
  }
}

async function toggleOutput(o: any) {
  const snapshot = cloneValue(outputs.value)
  const next = !o.enabled
  o.enabled = next
  cache.mutate('announce:bundle', (prev: any) => ({ ...prev, o: cloneValue(outputs.value) }))
  try {
    await api(`/api/announce/outputs/${o.id}`, {
      method: 'PUT',
      body: JSON.stringify({ enabled: next }),
    })
    toast.success(next ? `Announcements enabled on ${o.name}` : `Announcements muted on ${o.name}`)
    await load(true)
  } catch (e: any) {
    outputs.value = snapshot
    cache.mutate('announce:bundle', (prev: any) => ({ ...prev, o: snapshot }))
    toast.error(e.message)
  }
}

async function saveMixer() {
  const snapshot = cloneValue(mixer.value)
  cache.mutate('announce:bundle', (prev: any) => ({ ...prev, m: cloneValue(mixer.value) }))
  try {
    await api('/api/announce/mixer', { method: 'PUT', body: JSON.stringify(mixer.value) })
    toast.success('Background audio & auto-ducking saved')
  } catch (e: any) {
    mixer.value = snapshot
    cache.mutate('announce:bundle', (prev: any) => ({ ...prev, m: snapshot }))
    toast.error(e.message)
  }
}

onMounted(load)
</script>

<template>
  <div class="space-y-6">
    <div>
      <h1 class="text-2xl font-semibold text-white">Voice Announcements</h1>
      <p class="text-sm text-slate-400">Piper neural TTS, background stream mixing &amp; HDMI / Line Out routing</p>
    </div>

    <!-- Output Routing -->
    <div class="rounded-xl border border-slate-800 bg-slate-900/60 p-5 space-y-3">
      <div>
        <h2 class="text-sm font-semibold text-white">Announcement Audio Outputs</h2>
        <p class="text-xs text-slate-400">Select which HDMI / Line Out plays voice announcements (managed invisibly in the background)</p>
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

    <!-- Background Audio & Auto-Ducking -->
    <form @submit.prevent="saveMixer" class="rounded-xl border border-slate-800 bg-slate-900/60 p-5 space-y-4 text-xs">
      <div class="flex items-center justify-between">
        <div>
          <h2 class="text-sm font-semibold text-white">Background Audio &amp; Auto-Ducking</h2>
          <p class="text-xs text-slate-400">Mix a stream's audio under announcements and automatically lower its volume while speaking</p>
        </div>
        <button type="submit" class="flex items-center gap-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 px-3.5 py-2 font-medium text-white">
          <Save class="w-3.5 h-3.5" /> Save Mixer
        </button>
      </div>
      <div class="grid grid-cols-1 md:grid-cols-3 gap-4">
        <div>
          <label class="text-slate-400 block mb-1">Background Stream</label>
          <select v-model="mixer.bg_stream_slug" class="w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 text-white">
            <option value="">None (Silence when idle)</option>
            <option v-for="s in streams" :key="s.slug" :value="s.slug">
              {{ s.name }} ({{ s.audio_mode === 'none' ? 'enable AAC/audio in Streams' : s.audio_mode }})
            </option>
          </select>
        </div>
        <div>
          <label class="text-slate-400 block mb-1">Background Volume ({{ Math.round(mixer.bg_volume * 100) }}%)</label>
          <input v-model.number="mixer.bg_volume" type="range" min="0" max="1" step="0.05" class="w-full mt-2" />
        </div>
        <div>
          <label class="text-slate-400 block mb-1">Ducking Volume While Speaking ({{ Math.round(mixer.duck_volume * 100) }}%)</label>
          <input v-model.number="mixer.duck_volume" type="range" min="0" max="0.5" step="0.02" class="w-full mt-2" />
        </div>
      </div>
    </form>

    <form @submit.prevent="speak" class="rounded-xl border border-slate-800 bg-slate-900/60 p-5 space-y-4">
      <textarea
        v-model="text"
        rows="3"
        placeholder="Type an announcement to speak on enabled HDMI / Line Out..."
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
