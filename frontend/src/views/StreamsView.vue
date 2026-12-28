<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { CloudUpload, Pencil, Plus, RotateCw, Trash2 } from 'lucide-vue-next'
import BaseModal from '../components/BaseModal.vue'
import { api } from '../lib/api'
import { cloneValue, useCacheStore } from '../stores/cache'
import { useToastStore } from '../stores/toast'

const toast = useToastStore()
const cache = useCacheStore()

const streams = ref<any[]>([])
const showForm = ref(false)
const editingId = ref<number | null>(null)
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

async function load(force = false) {
  await cache.swr('streams', () => api('/api/streams'), {
    ttlMs: 2000,
    force,
    onData: (data) => { streams.value = data },
  })
}

function openNew() {
  editingId.value = null
  draft.value = { slug: '', name: '', kind: 'rtsp_restream', enabled: true, source_url: '', audio_mode: 'pcm_mulaw', subtitles_enabled: false, subtitle_y_offset: 115, video_bitrate: '2500k', fps: 25, overlay_text: '' }
  showForm.value = true
}

function openEdit(s: any) {
  editingId.value = s.id
  draft.value = {
    slug: s.slug,
    name: s.name,
    kind: s.kind,
    enabled: s.enabled,
    source_url: s.source_url || '',
    audio_mode: s.audio_mode || 'none',
    subtitles_enabled: Boolean(s.subtitles_enabled),
    subtitle_y_offset: Number(s.subtitle_y_offset ?? 115),
    video_bitrate: s.video_bitrate || '2500k',
    fps: Number(s.fps ?? 25),
    overlay_text: s.overlay_text || '',
  }
  showForm.value = true
}

async function saveStream() {
  const snapshot = cloneValue(streams.value)
  const payload = cloneValue(draft.value)
  const editId = editingId.value
  if (editId !== null) {
    const idx = streams.value.findIndex((s) => s.id === editId)
    if (idx !== -1) streams.value[idx] = { ...streams.value[idx], ...payload }
  } else {
    streams.value.push({ id: -Date.now(), ...payload, running: payload.enabled })
  }
  cache.set('streams', streams.value)
  showForm.value = false
  editingId.value = null

  try {
    if (editId !== null) {
      await api(`/api/streams/${editId}`, { method: 'PUT', body: JSON.stringify(payload) })
      toast.success(`Updated stream ${payload.slug}`)
    } else {
      await api('/api/streams', { method: 'POST', body: JSON.stringify(payload) })
      toast.success(`Created stream ${payload.slug}`)
    }
    await load(true)
  } catch (e: any) {
    streams.value = snapshot
    cache.set('streams', snapshot)
    toast.error(e.message)
  }
}

async function toggleEnabled(s: any) {
  const snapshot = cloneValue(streams.value)
  const next = !s.enabled
  s.enabled = next
  s.running = next
  cache.set('streams', streams.value)
  try {
    await api(`/api/streams/${s.id}`, { method: 'PUT', body: JSON.stringify({ ...s, enabled: next }) })
    toast.info(`${s.name} ${next ? 'enabled' : 'disabled'}`)
    await load(true)
  } catch (e: any) {
    streams.value = snapshot
    cache.set('streams', snapshot)
    toast.error(e.message)
  }
}

async function restart(id: number) {
  try {
    await api(`/api/streams/${id}/restart`, { method: 'POST' })
    toast.success('Stream restarted')
    await load(true)
  } catch (e: any) {
    toast.error(e.message)
  }
}

async function remove(id: number) {
  const snapshot = cloneValue(streams.value)
  streams.value = streams.value.filter((s) => s.id !== id)
  cache.set('streams', streams.value)
  try {
    await api(`/api/streams/${id}`, { method: 'DELETE' })
    toast.success('Stream deleted')
    await load(true)
  } catch (e: any) {
    streams.value = snapshot
    cache.set('streams', snapshot)
    toast.error(e.message)
  }
}

async function syncToDecoder() {
  try {
    const res = await api<any>('/api/decoder/sync-streams', { method: 'POST' })
    toast.success(`Synced to decoder: ${res.created.length} created, ${res.updated.length} updated`)
  } catch (e: any) {
    toast.error(e.message)
  }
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
      <div class="flex items-center gap-2">
        <button @click="syncToDecoder" class="flex items-center gap-1.5 rounded-lg border border-indigo-500/40 bg-indigo-500/15 hover:bg-indigo-500/25 px-3.5 py-2 text-xs font-medium text-indigo-200">
          <CloudUpload class="w-4 h-4" /> Sync to Decoder
        </button>
        <button @click="openNew" class="flex items-center gap-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 px-3.5 py-2 text-xs font-medium text-white">
          <Plus class="w-4 h-4" /> New Stream
        </button>
      </div>
    </div>

    <BaseModal
      :open="showForm"
      :title="editingId !== null ? `Edit Stream (${draft.slug})` : 'New Stream'"
      subtitle="Configure RTSP / HLS restream source, audio transcoding, and bitrate"
      size="2xl"
      @close="showForm = false"
    >
      <form id="stream-form" @submit.prevent="saveStream" class="space-y-4 text-xs">
        <div class="grid grid-cols-1 md:grid-cols-3 gap-4">
          <div>
            <label class="text-slate-400 block mb-1">Slug (RTSP path)</label>
            <input v-model="draft.slug" :disabled="editingId !== null" placeholder="e.g. driveway-hd" required class="w-full rounded-xl border border-white/10 bg-slate-950 px-3 py-2 text-white disabled:opacity-50" />
          </div>
          <div>
            <label class="text-slate-400 block mb-1">Display Name</label>
            <input v-model="draft.name" placeholder="Driveway Restream" required class="w-full rounded-xl border border-white/10 bg-slate-950 px-3 py-2 text-white" />
          </div>
          <div>
            <label class="text-slate-400 block mb-1">Audio Mode</label>
            <select v-model="draft.audio_mode" class="w-full rounded-xl border border-white/10 bg-slate-950 px-3 py-2 text-white">
              <option value="none">No Audio</option>
              <option value="pcm_mulaw">G.711u (Hikvision Native)</option>
              <option value="aac">AAC-LC</option>
              <option value="copy">Copy</option>
            </select>
          </div>
          <div class="md:col-span-2">
            <label class="text-slate-400 block mb-1">Source URL (RTSP / HLS / HTTP)</label>
            <input v-model="draft.source_url" placeholder="rtsp://... or https://...m3u8" class="w-full rounded-xl border border-white/10 bg-slate-950 px-3 py-2 text-white" />
          </div>
          <div>
            <label class="text-slate-400 block mb-1">Video Bitrate</label>
            <input v-model="draft.video_bitrate" placeholder="2500k" class="w-full rounded-xl border border-white/10 bg-slate-950 px-3 py-2 text-white" />
          </div>
          <div>
            <label class="text-slate-400 block mb-1">Overlay Text (optional)</label>
            <input v-model="draft.overlay_text" placeholder="Custom label" class="w-full rounded-xl border border-white/10 bg-slate-950 px-3 py-2 text-white" />
          </div>
          <div>
            <label class="text-slate-400 block mb-1">Subtitle Y Offset (px)</label>
            <input v-model.number="draft.subtitle_y_offset" type="number" class="w-full rounded-xl border border-white/10 bg-slate-950 px-3 py-2 text-white" />
          </div>
          <div class="flex items-center gap-2 pt-5">
            <input v-model="draft.subtitles_enabled" type="checkbox" class="rounded border-slate-700 bg-slate-950" />
            <span class="text-slate-300">Burn-in Subtitles (BBC HLS)</span>
          </div>
        </div>
      </form>
      <template #footer>
        <button type="button" @click="showForm = false" class="rounded-xl border border-white/10 px-4 py-2 text-xs text-slate-300 hover:bg-white/5 transition-colors">Cancel</button>
        <button type="submit" form="stream-form" class="rounded-xl bg-indigo-600 hover:bg-indigo-500 px-4 py-2 text-xs font-medium text-white transition-all active:scale-[0.98]">
          {{ editingId !== null ? 'Save Changes' : 'Create Stream' }}
        </button>
      </template>
    </BaseModal>

    <TransitionGroup name="list" tag="div" class="grid grid-cols-1 gap-3">
      <div v-for="s in streams" :key="s.id" class="rounded-2xl border border-white/[0.07] bg-slate-900/60 hover:bg-slate-900/85 hover:border-white/15 backdrop-blur-sm p-4 flex flex-wrap items-center justify-between gap-4 transition-all">
        <div class="min-w-0">
          <div class="flex items-center gap-2.5 flex-wrap">
            <span class="h-2.5 w-2.5 rounded-full" :class="s.ready ? 'bg-emerald-400 shadow-sm shadow-emerald-400/50' : 'bg-slate-600'" />
            <span class="font-semibold text-white">{{ s.name }}</span>
            <span class="text-[11px] px-2 py-0.5 rounded-md bg-white/5 border border-white/10 text-slate-300">{{ s.kind }}</span>
            <span class="text-xs text-indigo-300 font-mono">rtsp://172.16.0.155:554/{{ s.slug }}</span>
          </div>
          <div class="text-xs text-slate-400 mt-1">
            Audio: {{ s.audio_mode }} • Readers: {{ s.readers }} • Tracks: {{ s.tracks.join(', ') || 'waiting' }}
          </div>
        </div>
        <div class="flex items-center gap-2">
          <button @click="openEdit(s)" class="p-2 rounded-xl border border-white/10 text-slate-300 hover:bg-white/10 transition-colors" title="Edit Stream">
            <Pencil class="w-3.5 h-3.5" />
          </button>
          <button
            @click="toggleEnabled(s)"
            class="rounded-xl px-3 py-1.5 text-xs font-medium transition-all active:scale-[0.98]"
            :class="s.enabled ? 'bg-emerald-500/20 text-emerald-300 border border-emerald-500/30' : 'bg-white/5 text-slate-400 border border-white/10'"
          >
            {{ s.enabled ? 'Enabled' : 'Disabled' }}
          </button>
          <button @click="restart(s.id)" class="p-2 rounded-xl border border-white/10 text-slate-300 hover:bg-white/10 transition-colors" title="Restart">
            <RotateCw class="w-3.5 h-3.5" />
          </button>
          <button @click="remove(s.id)" class="p-2 rounded-xl border border-white/10 text-rose-400 hover:bg-rose-500/15 transition-colors" title="Delete">
            <Trash2 class="w-3.5 h-3.5" />
          </button>
        </div>
      </div>
    </TransitionGroup>
  </div>
</template>
