<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { Grid, Layers, Plus, RefreshCw, Save, Trash2, Volume2, VolumeX } from 'lucide-vue-next'
import { api } from '../lib/api'

const state = ref<any>({ online: false, windows: [], statuses: {}, audio_outputs: [], sources: [], scenes: [] })
const selectedWinId = ref<string | null>(null)
const selectedSubId = ref<number>(1)
const selectedScene = ref<number>(1)
const msg = ref('')
const errMsg = ref('')

const editForm = ref<any>(null)
const newForm = ref({ x: 0, y: 0, width: 1920, height: 1920, streaming_channel_id: 1, window_mode: 1 })

const sourceMap = computed(() => {
  const m: Record<string, any> = {}
  for (const s of state.value.sources || []) {
    m[`${s.signalMode}:${s.id}`] = s
  }
  return m
})

const selectedWindow = computed(() => (state.value.windows || []).find((w: any) => w.id === selectedWinId.value) || null)

function sourceLabel(sw: any): string {
  if (!sw) return 'Unassigned'
  if (sw.signalMode === 'video input' && sw.videoInputChannelID) {
    return sourceMap.value[`video input:${sw.videoInputChannelID}`]?.name || `Input ${sw.videoInputChannelID}`
  }
  if (sw.streamingChannelID) {
    return sourceMap.value[`stream id:${sw.streamingChannelID}`]?.name || `Ch ${sw.streamingChannelID}`
  }
  return 'Empty'
}

function gridCols(mode: number): number {
  if (mode === 16) return 4
  if (mode === 9) return 3
  if (mode === 4) return 2
  return 1
}

function subStatus(winId: string, subId: number) {
  return state.value.statuses?.[winId]?.[subId] || null
}

function boundAudioForSub(winId: string, subId: number) {
  return (state.value.audio_outputs || []).filter(
    (a: any) => a.enabled && String(a.windowID) === String(winId) && Number(a.subWinID) === Number(subId),
  )
}

async function load() {
  errMsg.value = ''
  state.value = await api('/api/decoder/state')
  if (!selectedWinId.value && state.value.windows?.length) {
    selectWindow(state.value.windows[0], 1)
  } else if (selectedWindow.value) {
    syncEditForm(selectedWindow.value)
  }
}

function selectWindow(w: any, subId = 1) {
  selectedWinId.value = w.id
  selectedSubId.value = subId
  syncEditForm(w)
}

function syncEditForm(w: any) {
  const mode = Number(w.window_mode || 1)
  const subs = []
  for (let i = 1; i <= 16; i++) {
    const existing = (w.sub_windows || []).find((s: any) => Number(s.id) === i)
    subs.push({
      id: i,
      signalMode: existing?.signalMode || 'stream id',
      streamingChannelID: existing?.streamingChannelID || '',
      videoInputChannelID: existing?.videoInputChannelID || '',
    })
  }
  editForm.value = {
    id: w.id,
    x: Number(w.x || 0),
    y: Number(w.y || 0),
    width: Number(w.width || 1920),
    height: Number(w.height || 1920),
    window_mode: mode,
    sub_windows: subs,
  }
}

function setSubSource(subIdx: number, combinedVal: string) {
  if (!editForm.value) return
  const [mode, id] = combinedVal.split(':')
  const sw = editForm.value.sub_windows[subIdx]
  sw.signalMode = mode
  if (mode === 'video input') {
    sw.videoInputChannelID = id
    sw.streamingChannelID = ''
  } else {
    sw.streamingChannelID = id
    sw.videoInputChannelID = ''
  }
}

function getSubSelectVal(sw: any): string {
  if (sw.signalMode === 'video input' && sw.videoInputChannelID) return `video input:${sw.videoInputChannelID}`
  if (sw.streamingChannelID) return `stream id:${sw.streamingChannelID}`
  return ''
}

function snapPreset(preset: 'hdmi1' | 'hdmi3' | 'trq' | 'hidden3') {
  if (!editForm.value) return
  if (preset === 'hdmi1') Object.assign(editForm.value, { x: 0, y: 0, width: 1920, height: 1920 })
  if (preset === 'hdmi3') Object.assign(editForm.value, { x: 1920, y: 0, width: 1920, height: 1920 })
  if (preset === 'trq') Object.assign(editForm.value, { x: 980, y: 20, width: 920, height: 220 })
  if (preset === 'hidden3') Object.assign(editForm.value, { x: 1920, y: 0, width: 288, height: 288 })
}

async function applyWindowEdit() {
  if (!editForm.value) return
  errMsg.value = ''
  try {
    const mode = Number(editForm.value.window_mode)
    await api(`/api/decoder/windows/${editForm.value.id}`, {
      method: 'PUT',
      body: JSON.stringify({
        x: editForm.value.x,
        y: editForm.value.y,
        width: editForm.value.width,
        height: editForm.value.height,
        window_mode: mode,
        sub_windows: editForm.value.sub_windows.slice(0, mode),
      }),
    })
    msg.value = `Updated window ${editForm.value.id}`
    await load()
  } catch (e: any) {
    errMsg.value = e.message
  }
}

async function addWindow() {
  errMsg.value = ''
  try {
    const res = await api<{ id: string }>('/api/decoder/windows', { method: 'POST', body: JSON.stringify(newForm.value) })
    msg.value = `Opened window ${res.id}`
    await load()
  } catch (e: any) {
    errMsg.value = e.message
  }
}

async function quickOpenSource(src: any, x: number) {
  if (src.signalMode !== 'stream id') return
  newForm.value = { x, y: 0, width: 1920, height: 1920, streaming_channel_id: Number(src.id), window_mode: 1 }
  await addWindow()
}

async function removeWindow(id: string) {
  errMsg.value = ''
  try {
    await api(`/api/decoder/windows/${id}`, { method: 'DELETE' })
    if (selectedWinId.value === id) selectedWinId.value = null
    await load()
  } catch (e: any) {
    errMsg.value = e.message
  }
}

async function bindAudioToSelected(out: any, enable: boolean) {
  errMsg.value = ''
  try {
    const wid = selectedWinId.value || out.windowID || '0'
    const sub = selectedSubId.value || Number(out.subWinID || 1)
    await api(`/api/decoder/audio/${out.id}`, {
      method: 'PUT',
      body: JSON.stringify({
        enabled: enable,
        wall_id: 1,
        window_id: enable ? wid : (out.windowID || wid),
        sub_win_id: enable ? sub : Number(out.subWinID || sub),
      }),
    })
    msg.value = enable ? `Bound ${out.channelName} to Win ${wid} Sub ${sub}` : `Muted ${out.channelName}`
    await load()
  } catch (e: any) {
    errMsg.value = e.message
  }
}

async function saveScene() {
  await api(`/api/decoder/scenes/${selectedScene.value}/save`, { method: 'POST' })
  msg.value = `Saved scene ${selectedScene.value}`
}

async function loadScene() {
  await api(`/api/decoder/scenes/${selectedScene.value}/load`, { method: 'POST' })
  msg.value = `Loaded scene ${selectedScene.value}`
  await load()
}

onMounted(load)
</script>

<template>
  <div class="space-y-6">
    <div class="flex flex-wrap items-center justify-between gap-4">
      <div>
        <h1 class="text-2xl font-semibold text-white">Video Wall Studio</h1>
        <p class="text-sm text-slate-400">Interactive window splits, signal sources, HDMI audio routing &amp; scenes</p>
      </div>
      <div class="flex items-center gap-2">
        <select v-model.number="selectedScene" class="rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs text-slate-200">
          <option v-for="sc in (state.scenes.length ? state.scenes : [{id:1,name:'scene01'}])" :key="sc.id" :value="sc.id">
            {{ sc.name }}
          </option>
        </select>
        <button @click="loadScene" class="rounded-lg border border-slate-700 bg-slate-800 hover:bg-slate-700 px-3 py-2 text-xs font-medium text-slate-200">
          Recall
        </button>
        <button @click="saveScene" class="flex items-center gap-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 px-3 py-2 text-xs font-medium text-white">
          <Save class="w-3.5 h-3.5" /> Save Scene
        </button>
        <button @click="load" class="p-2 rounded-lg border border-slate-700 bg-slate-800 hover:bg-slate-700 text-slate-300" title="Refresh">
          <RefreshCw class="w-4 h-4" />
        </button>
      </div>
    </div>

    <div v-if="msg" class="rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-300">{{ msg }}</div>
    <div v-if="errMsg" class="rounded-lg border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">{{ errMsg }}</div>

    <!-- Visual Canvas (3840 x 1920) with Sub-Window Splits -->
    <div class="rounded-xl border border-slate-800 bg-slate-900/60 p-4">
      <div class="text-xs text-slate-400 mb-2 flex justify-between">
        <span>HDMI 1 (x: 0–1920, y: 0–1920)</span>
        <span>Click any window or split cell to configure • Layer order preserved</span>
        <span>HDMI 3 (x: 1920–3840, y: 0–1920)</span>
      </div>
      <div class="relative w-full aspect-[2/1] bg-slate-950 border border-slate-800 rounded-lg overflow-hidden">
        <div class="absolute inset-y-0 left-1/2 w-px bg-slate-700/70 z-0" />
        <div
          v-for="w in state.windows"
          :key="w.id"
          class="absolute rounded overflow-hidden border transition-colors"
          :class="selectedWinId === w.id ? 'border-indigo-400 ring-1 ring-indigo-400/50' : 'border-slate-600/80'"
          :style="{
            left: `${(w.x / 3840) * 100}%`,
            top: `${(w.y / 1920) * 100}%`,
            width: `${(w.width / 3840) * 100}%`,
            height: `${(w.height / 1920) * 100}%`,
            zIndex: (w.layer_idx || 1) % 100,
          }"
        >
          <!-- Window Header Bar -->
          <div
            @click="selectWindow(w, 1)"
            class="h-6 bg-slate-900/95 border-b border-slate-700/80 px-2 flex items-center justify-between text-[11px] cursor-pointer"
          >
            <span class="font-medium text-indigo-200 truncate">Win {{ w.id }} ({{ gridCols(w.window_mode) }}×{{ gridCols(w.window_mode) }})</span>
            <button @click.stop="removeWindow(w.id)" class="text-rose-400 hover:text-rose-300" title="Close window">
              <Trash2 class="w-3 h-3" />
            </button>
          </div>
          <!-- Sub-window Grid -->
          <div
            class="grid h-[calc(100%-1.5rem)] bg-slate-900/75"
            :style="{ gridTemplateColumns: `repeat(${gridCols(w.window_mode)}, minmax(0, 1fr))` }"
          >
            <div
              v-for="idx in w.window_mode"
              :key="idx"
              @click="selectWindow(w, idx)"
              class="border border-slate-800/90 p-1.5 flex flex-col justify-between cursor-pointer hover:bg-indigo-500/10 transition-colors overflow-hidden"
              :class="selectedWinId === w.id && selectedSubId === idx ? 'bg-indigo-500/20 border-indigo-400/70' : ''"
            >
              <div class="flex items-center justify-between gap-1 text-[10px]">
                <span class="font-mono text-slate-400">#{{ idx }}</span>
                <span class="flex items-center gap-1">
                  <span
                    v-if="boundAudioForSub(w.id, idx).length"
                    class="px-1 rounded bg-emerald-500/20 text-emerald-300 font-medium"
                  >
                    AUDIO
                  </span>
                  <span
                    class="h-2 w-2 rounded-full"
                    :class="subStatus(w.id, idx)?.isLinked ? 'bg-emerald-400' : 'bg-slate-600'"
                  />
                </span>
              </div>
              <div class="text-xs font-medium text-slate-100 truncate">
                {{ sourceLabel((w.sub_windows || []).find((s: any) => Number(s.id) === idx)) }}
              </div>
              <div class="text-[10px] text-slate-400 truncate">
                <template v-if="subStatus(w.id, idx)?.isLinked">
                  {{ subStatus(w.id, idx).videoFPS }}fps • {{ subStatus(w.id, idx).streamRate }}kbps
                </template>
                <template v-else>
                  {{ w.width }}×{{ w.height }}
                </template>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>

    <!-- Granular Window & Split Editor + Audio Routing -->
    <div class="grid grid-cols-1 xl:grid-cols-3 gap-6">
      <div v-if="editForm" class="xl:col-span-2 rounded-xl border border-slate-800 bg-slate-900/60 p-5 space-y-4">
        <div class="flex flex-wrap items-center justify-between gap-2">
          <h2 class="text-sm font-semibold text-white flex items-center gap-2">
            <Grid class="w-4 h-4 text-indigo-400" />
            Configure Window {{ editForm.id }} (Sub-window #{{ selectedSubId }})
          </h2>
          <div class="flex flex-wrap gap-1.5 text-[11px]">
            <button type="button" @click="snapPreset('hdmi1')" class="px-2 py-1 rounded bg-slate-800 hover:bg-slate-700 text-slate-300">HDMI 1 Full</button>
            <button type="button" @click="snapPreset('hdmi3')" class="px-2 py-1 rounded bg-slate-800 hover:bg-slate-700 text-slate-300">HDMI 3 Full</button>
            <button type="button" @click="snapPreset('trq')" class="px-2 py-1 rounded bg-slate-800 hover:bg-slate-700 text-slate-300">Top-Right Alert</button>
            <button type="button" @click="snapPreset('hidden3')" class="px-2 py-1 rounded bg-slate-800 hover:bg-slate-700 text-slate-300">288×288 Audio</button>
          </div>
        </div>

        <div class="grid grid-cols-2 sm:grid-cols-5 gap-3 text-xs">
          <div>
            <label class="text-slate-400 block mb-1">X</label>
            <input v-model.number="editForm.x" type="number" class="w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-white" />
          </div>
          <div>
            <label class="text-slate-400 block mb-1">Y</label>
            <input v-model.number="editForm.y" type="number" class="w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-white" />
          </div>
          <div>
            <label class="text-slate-400 block mb-1">Width</label>
            <input v-model.number="editForm.width" type="number" class="w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-white" />
          </div>
          <div>
            <label class="text-slate-400 block mb-1">Height</label>
            <input v-model.number="editForm.height" type="number" class="w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-white" />
          </div>
          <div>
            <label class="text-slate-400 block mb-1">Split Mode</label>
            <select v-model.number="editForm.window_mode" class="w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-white">
              <option :value="1">1×1 (Single)</option>
              <option :value="4">2×2 (Quad)</option>
              <option :value="9">3×3 (9-way)</option>
              <option :value="16">4×4 (16-way)</option>
            </select>
          </div>
        </div>

        <div class="space-y-2">
          <div class="text-xs font-medium text-slate-300">Sub-Window Signal Assignments</div>
          <div class="grid grid-cols-1 sm:grid-cols-2 gap-2.5 text-xs">
            <div
              v-for="idx in editForm.window_mode"
              :key="idx"
              class="flex items-center gap-2 rounded-lg border p-2"
              :class="selectedSubId === idx ? 'border-indigo-500/60 bg-indigo-500/10' : 'border-slate-800 bg-slate-950/60'"
            >
              <span class="font-mono text-slate-400 w-6">#{{ idx }}</span>
              <select
                :value="getSubSelectVal(editForm.sub_windows[idx - 1])"
                @change="setSubSource(idx - 1, ($event.target as HTMLSelectElement).value)"
                class="flex-1 min-w-0 rounded border border-slate-700 bg-slate-950 px-2 py-1 text-white"
              >
                <option value="">-- Select Source --</option>
                <option v-for="src in state.sources" :key="`${src.signalMode}:${src.id}`" :value="`${src.signalMode}:${src.id}`">
                  [{{ src.group }}] {{ src.name }}
                </option>
              </select>
            </div>
          </div>
        </div>

        <div class="flex justify-end">
          <button @click="applyWindowEdit" class="rounded-lg bg-indigo-600 hover:bg-indigo-500 px-4 py-2 text-xs font-medium text-white">
            Apply Layout &amp; Sources
          </button>
        </div>
      </div>

      <!-- Audio Outputs + Window List -->
      <div class="space-y-6">
        <div class="rounded-xl border border-slate-800 bg-slate-900/60 p-5 space-y-3">
          <h2 class="text-sm font-semibold text-white flex items-center gap-2">
            <Volume2 class="w-4 h-4 text-emerald-400" /> HDMI Audio Outputs
          </h2>
          <p class="text-[11px] text-slate-400">Select any sub-window above, then bind an HDMI output to it.</p>
          <div v-for="o in state.audio_outputs" :key="o.id" class="flex items-center justify-between rounded-lg border border-slate-800 bg-slate-950/70 px-3 py-2 text-xs">
            <div>
              <div class="font-medium text-slate-200">{{ o.channelName }}</div>
              <div class="text-[11px] text-slate-500">
                {{ o.enabled ? `Win ${o.windowID} • Sub #${o.subWinID}` : 'Unbound' }}
              </div>
            </div>
            <div class="flex items-center gap-1.5">
              <button
                @click="bindAudioToSelected(o, true)"
                class="rounded px-2 py-1 text-[11px] font-medium bg-indigo-600/80 hover:bg-indigo-500 text-white"
                title="Bind to selected sub-window"
              >
                Bind #{{ selectedSubId }}
              </button>
              <button
                v-if="o.enabled"
                @click="bindAudioToSelected(o, false)"
                class="rounded px-2 py-1 text-[11px] bg-slate-800 hover:bg-slate-700 text-slate-300"
                title="Mute"
              >
                <VolumeX class="w-3.5 h-3.5" />
              </button>
            </div>
          </div>
        </div>

        <form @submit.prevent="addWindow" class="rounded-xl border border-slate-800 bg-slate-900/60 p-5 space-y-3 text-xs">
          <h2 class="text-sm font-semibold text-white flex items-center gap-2"><Layers class="w-4 h-4 text-indigo-400" /> New Window</h2>
          <div class="grid grid-cols-2 gap-2">
            <select v-model.number="newForm.streaming_channel_id" class="col-span-2 rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-white">
              <option v-for="src in (state.sources || []).filter((s: any) => s.signalMode === 'stream id')" :key="src.id" :value="Number(src.id)">
                [{{ src.group }}] {{ src.name }} (Ch {{ src.id }})
              </option>
            </select>
            <input v-model.number="newForm.x" type="number" placeholder="X" class="rounded border border-slate-700 bg-slate-950 px-2 py-1.5 text-white" />
            <input v-model.number="newForm.y" type="number" placeholder="Y" class="rounded border border-slate-700 bg-slate-950 px-2 py-1.5 text-white" />
            <input v-model.number="newForm.width" type="number" placeholder="Width" class="rounded border border-slate-700 bg-slate-950 px-2 py-1.5 text-white" />
            <input v-model.number="newForm.height" type="number" placeholder="Height" class="rounded border border-slate-700 bg-slate-950 px-2 py-1.5 text-white" />
          </div>
          <button type="submit" class="w-full flex items-center justify-center gap-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 py-2 font-medium text-white">
            <Plus class="w-3.5 h-3.5" /> Open Window
          </button>
        </form>
      </div>
    </div>

    <!-- Available Signal Sources Catalog -->
    <div class="rounded-xl border border-slate-800 bg-slate-900/60 overflow-hidden">
      <div class="px-5 py-3 border-b border-slate-800 text-sm font-semibold text-white">
        Available Decoder Signal Sources ({{ state.sources?.length || 0 }})
      </div>
      <div class="divide-y divide-slate-800/70 max-h-72 overflow-y-auto">
        <div v-for="src in state.sources" :key="`${src.signalMode}:${src.id}`" class="px-5 py-2.5 flex items-center justify-between gap-4 text-xs">
          <div class="min-w-0">
            <span class="px-2 py-0.5 rounded bg-slate-800 text-slate-300 mr-2">{{ src.group }}</span>
            <span class="font-medium text-white">{{ src.name }}</span>
            <span class="text-slate-500 font-mono ml-2">ID: {{ src.id }}</span>
            <span v-if="src.url" class="text-slate-500 font-mono ml-2 truncate">{{ src.url }}</span>
          </div>
          <div v-if="src.signalMode === 'stream id'" class="flex items-center gap-1.5 shrink-0">
            <button @click="quickOpenSource(src, 0)" class="rounded bg-slate-800 hover:bg-slate-700 px-2.5 py-1 text-slate-200">Open HDMI 1</button>
            <button @click="quickOpenSource(src, 1920)" class="rounded bg-slate-800 hover:bg-slate-700 px-2.5 py-1 text-slate-200">Open HDMI 3</button>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>
