<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { Plus, RefreshCw, Save, Trash2, Volume2, VolumeX } from 'lucide-vue-next'
import { api } from '../lib/api'

const state = ref<any>({ online: false, windows: [], audio_outputs: [] })
const form = ref({ x: 0, y: 0, width: 1920, height: 1920, streaming_channel_id: 1, window_mode: 1 })
const msg = ref('')

async function load() {
  state.value = await api('/api/decoder/state')
}

async function addWindow() {
  await api('/api/decoder/windows', { method: 'POST', body: JSON.stringify(form.value) })
  msg.value = 'Window created'
  await load()
}

async function removeWindow(id: string) {
  await api(`/api/decoder/windows/${id}`, { method: 'DELETE' })
  await load()
}

async function toggleAudio(out: any) {
  const next = !out.enabled
  const targetWin = state.value.windows[0]?.id || '0'
  await api(`/api/decoder/audio/${out.id}`, {
    method: 'PUT',
    body: JSON.stringify({
      enabled: next,
      wall_id: Number(out.wallID || 1),
      window_id: next ? (out.windowID && out.windowID !== '0' ? out.windowID : targetWin) : (out.windowID || '0'),
      sub_win_id: Number(out.subWinID || 1),
    }),
  })
  await load()
}

async function saveScene(id: number) {
  await api(`/api/decoder/scenes/${id}/save`, { method: 'POST' })
  msg.value = `Saved scene ${id}`
}

async function loadScene(id: number) {
  await api(`/api/decoder/scenes/${id}/load`, { method: 'POST' })
  msg.value = `Loaded scene ${id}`
  await load()
}

onMounted(load)
</script>

<template>
  <div class="space-y-6">
    <div class="flex flex-wrap items-center justify-between gap-4">
      <div>
        <h1 class="text-2xl font-semibold text-white">Video Wall Studio</h1>
        <p class="text-sm text-slate-400">DS-6904UDI(B) visual layout, HDMI audio routing &amp; scenes</p>
      </div>
      <div class="flex items-center gap-2">
        <button @click="loadScene(1)" class="rounded-lg border border-slate-700 bg-slate-800 hover:bg-slate-700 px-3 py-2 text-xs font-medium text-slate-200">
          Recall Scene 1
        </button>
        <button @click="saveScene(1)" class="flex items-center gap-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 px-3 py-2 text-xs font-medium text-white">
          <Save class="w-3.5 h-3.5" /> Save Scene 1
        </button>
        <button @click="load" class="p-2 rounded-lg border border-slate-700 bg-slate-800 hover:bg-slate-700 text-slate-300">
          <RefreshCw class="w-4 h-4" />
        </button>
      </div>
    </div>

    <div v-if="msg" class="rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-300">
      {{ msg }}
    </div>

    <!-- Visual Canvas (3840 x 1920 scaled) -->
    <div class="rounded-xl border border-slate-800 bg-slate-900/60 p-4">
      <div class="text-xs text-slate-400 mb-2 flex justify-between">
        <span>HDMI 1 (0,0 – 1920×1920)</span>
        <span>HDMI 3 (1920,0 – 1920×1920)</span>
      </div>
      <div class="relative w-full aspect-[2/1] bg-slate-950 border border-slate-800 rounded-lg overflow-hidden">
        <div class="absolute inset-y-0 left-1/2 w-px bg-slate-700/70" />
        <div
          v-for="w in state.windows"
          :key="w.id"
          class="absolute border border-indigo-400/60 bg-indigo-500/15 rounded p-2 flex flex-col justify-between text-xs overflow-hidden"
          :style="{
            left: `${(w.x / 3840) * 100}%`,
            top: `${(w.y / 1920) * 100}%`,
            width: `${(w.width / 3840) * 100}%`,
            height: `${(w.height / 1920) * 100}%`,
            zIndex: (w.layer_idx || 1) % 100,
          }"
        >
          <div class="flex items-center justify-between gap-1">
            <span class="font-semibold text-indigo-200 truncate">Win {{ w.id }}</span>
            <button @click="removeWindow(w.id)" class="text-rose-400 hover:text-rose-300"><Trash2 class="w-3.5 h-3.5" /></button>
          </div>
          <div class="text-[11px] text-slate-300 truncate">
            {{ w.width }}×{{ w.height }} • {{ w.sub_windows.map((s: any) => s.streamingChannelID || s.videoInputChannelID).join(', ') }}
          </div>
        </div>
      </div>
    </div>

    <div class="grid grid-cols-1 lg:grid-cols-2 gap-6">
      <!-- Create Window -->
      <form @submit.prevent="addWindow" class="rounded-xl border border-slate-800 bg-slate-900/60 p-5 space-y-4">
        <h2 class="text-sm font-semibold text-white">Open Window</h2>
        <div class="grid grid-cols-2 sm:grid-cols-3 gap-3 text-xs">
          <div>
            <label class="text-slate-400 block mb-1">Channel ID</label>
            <input v-model.number="form.streaming_channel_id" type="number" class="w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-white" />
          </div>
          <div>
            <label class="text-slate-400 block mb-1">X</label>
            <input v-model.number="form.x" type="number" class="w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-white" />
          </div>
          <div>
            <label class="text-slate-400 block mb-1">Y</label>
            <input v-model.number="form.y" type="number" class="w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-white" />
          </div>
          <div>
            <label class="text-slate-400 block mb-1">Width</label>
            <input v-model.number="form.width" type="number" class="w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-white" />
          </div>
          <div>
            <label class="text-slate-400 block mb-1">Height</label>
            <input v-model.number="form.height" type="number" class="w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-white" />
          </div>
        </div>
        <button type="submit" class="flex items-center gap-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 px-3.5 py-2 text-xs font-medium text-white">
          <Plus class="w-3.5 h-3.5" /> Open Window
        </button>
      </form>

      <!-- HDMI Audio Outputs -->
      <div class="rounded-xl border border-slate-800 bg-slate-900/60 p-5 space-y-3">
        <h2 class="text-sm font-semibold text-white">HDMI Audio Outputs</h2>
        <div v-for="o in state.audio_outputs" :key="o.id" class="flex items-center justify-between rounded-lg border border-slate-800 bg-slate-950/70 px-3.5 py-2.5 text-xs">
          <div>
            <div class="font-medium text-slate-200">{{ o.channelName }} ({{ o.id }})</div>
            <div class="text-slate-500">Window: {{ o.windowID }} • SubWin: {{ o.subWinID }}</div>
          </div>
          <button
            @click="toggleAudio(o)"
            class="flex items-center gap-1.5 rounded-md px-2.5 py-1.5 font-medium"
            :class="o.enabled ? 'bg-emerald-500/20 text-emerald-300' : 'bg-slate-800 text-slate-400'"
          >
            <component :is="o.enabled ? Volume2 : VolumeX" class="w-3.5 h-3.5" />
            {{ o.enabled ? 'Enabled' : 'Muted' }}
          </button>
        </div>
      </div>
    </div>
  </div>
</template>
