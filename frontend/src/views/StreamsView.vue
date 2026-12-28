<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { Plus, RotateCw, Trash2 } from 'lucide-vue-next'
import { api } from '../lib/api'

const streams = ref<any[]>([])
const showNew = ref(false)
const draft = ref({
  slug: '',
  name: '',
  kind: 'rtsp_restream',
  enabled: true,
  source_url: '',
  audio_mode: 'pcm_mulaw',
  subtitles_enabled: false,
  subtitle_y_offset: 115,
  video_bitrate: '2500k',
  fps: 25,
  overlay_text: '',
})

async function load() {
  streams.value = await api('/api/streams')
}

async function createStream() {
  await api('/api/streams', { method: 'POST', body: JSON.stringify(draft.value) })
  showNew.value = false
  draft.value = { slug: '', name: '', kind: 'rtsp_restream', enabled: true, source_url: '', audio_mode: 'pcm_mulaw', subtitles_enabled: false, subtitle_y_offset: 115, video_bitrate: '2500k', fps: 25, overlay_text: '' }
  await load()
}

async function toggleEnabled(s: any) {
  await api(`/api/streams/${s.id}`, { method: 'PUT', body: JSON.stringify({ ...s, enabled: !s.enabled }) })
  await load()
}

async function restart(id: number) {
  await api(`/api/streams/${id}/restart`, { method: 'POST' })
  await load()
}

async function remove(id: number) {
  await api(`/api/streams/${id}`, { method: 'DELETE' })
  await load()
}

onMounted(load)
</script>

<template>
  <div class="space-y-6">
    <div class="flex items-center justify-between">
      <div>
        <h1 class="text-2xl font-semibold text-white">Streams &amp; Restreaming</h1>
        <p class="text-sm text-slate-400">BBC News, Proxmox Vitals, Voice Announcer &amp; custom RTSP/HLS restreams</p>
      </div>
      <button @click="showNew = !showNew" class="flex items-center gap-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 px-3.5 py-2 text-xs font-medium text-white">
        <Plus class="w-4 h-4" /> New Stream
      </button>
    </div>

    <form v-if="showNew" @submit.prevent="createStream" class="rounded-xl border border-slate-800 bg-slate-900/70 p-5 grid grid-cols-1 md:grid-cols-3 gap-4 text-xs">
      <div>
        <label class="text-slate-400 block mb-1">Slug (RTSP path)</label>
        <input v-model="draft.slug" placeholder="e.g. driveway-hd" required class="w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 text-white" />
      </div>
      <div>
        <label class="text-slate-400 block mb-1">Display Name</label>
        <input v-model="draft.name" placeholder="Driveway Restream" required class="w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 text-white" />
      </div>
      <div>
        <label class="text-slate-400 block mb-1">Audio Mode</label>
        <select v-model="draft.audio_mode" class="w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 text-white">
          <option value="none">No Audio</option>
          <option value="pcm_mulaw">G.711u (Hikvision Native)</option>
          <option value="aac">AAC-LC</option>
          <option value="copy">Copy</option>
        </select>
      </div>
      <div class="md:col-span-2">
        <label class="text-slate-400 block mb-1">Source URL (RTSP / HLS / HTTP)</label>
        <input v-model="draft.source_url" placeholder="rtsp://... or https://...m3u8" required class="w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 text-white" />
      </div>
      <div>
        <label class="text-slate-400 block mb-1">Overlay Text (optional)</label>
        <input v-model="draft.overlay_text" placeholder="Custom label" class="w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 text-white" />
      </div>
      <div class="md:col-span-3 flex justify-end gap-2">
        <button type="button" @click="showNew = false" class="rounded-lg border border-slate-700 px-3 py-1.5 text-slate-300">Cancel</button>
        <button type="submit" class="rounded-lg bg-indigo-600 px-4 py-1.5 font-medium text-white">Create Stream</button>
      </div>
    </form>

    <div class="grid grid-cols-1 gap-3">
      <div v-for="s in streams" :key="s.id" class="rounded-xl border border-slate-800 bg-slate-900/60 p-4 flex flex-wrap items-center justify-between gap-4">
        <div class="min-w-0">
          <div class="flex items-center gap-2.5">
            <span class="h-2.5 w-2.5 rounded-full" :class="s.ready ? 'bg-emerald-400' : 'bg-slate-600'" />
            <span class="font-semibold text-white">{{ s.name }}</span>
            <span class="text-xs px-2 py-0.5 rounded bg-slate-800 text-slate-300">{{ s.kind }}</span>
            <span class="text-xs text-indigo-300 font-mono">rtsp://172.16.0.155:554/{{ s.slug }}</span>
          </div>
          <div class="text-xs text-slate-400 mt-1">
            Audio: {{ s.audio_mode }} • Readers: {{ s.readers }} • Tracks: {{ s.tracks.join(', ') || 'waiting' }}
          </div>
        </div>
        <div class="flex items-center gap-2">
          <button
            @click="toggleEnabled(s)"
            class="rounded-lg px-3 py-1.5 text-xs font-medium"
            :class="s.enabled ? 'bg-emerald-500/20 text-emerald-300' : 'bg-slate-800 text-slate-400'"
          >
            {{ s.enabled ? 'Enabled' : 'Disabled' }}
          </button>
          <button @click="restart(s.id)" class="p-2 rounded-lg border border-slate-700 text-slate-300 hover:bg-slate-800" title="Restart">
            <RotateCw class="w-3.5 h-3.5" />
          </button>
          <button @click="remove(s.id)" class="p-2 rounded-lg border border-slate-700 text-rose-400 hover:bg-slate-800" title="Delete">
            <Trash2 class="w-3.5 h-3.5" />
          </button>
        </div>
      </div>
    </div>
  </div>
</template>
