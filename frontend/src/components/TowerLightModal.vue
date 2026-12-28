<script setup lang="ts">
import { onUnmounted, ref, watch } from 'vue'
import { RefreshCw, Sparkles, VolumeX } from 'lucide-vue-next'
import BaseModal from './BaseModal.vue'
import TowerLightGraphic, { type TowerSegment } from './TowerLightGraphic.vue'
import { api } from '../lib/api'
import { cloneValue } from '../stores/cache'
import { useToastStore } from '../stores/toast'

const props = defineProps<{ open: boolean }>()
const emit = defineEmits<{ (e: 'close'): void }>()

const toast = useToastStore()
const state = ref({
  online: false,
  url: 'http://192.168.0.4',
  red: false,
  amber: false,
  green: false,
  buzzer: false,
})
const loading = ref(false)
let ws: WebSocket | null = null

function connectWs() {
  if (ws) return
  const proto = location.protocol === 'https:' ? 'wss:' : 'ws:'
  ws = new WebSocket(`${proto}//${location.host}/api/ws/events`)
  ws.onmessage = (msg) => {
    try {
      const ev = JSON.parse(msg.data)
      if (ev.event_type === 'tower_light.state' && ev.payload) {
        state.value = ev.payload
      }
    } catch {
      // ignore
    }
  }
}

function disconnectWs() {
  ws?.close()
  ws = null
}

async function refresh() {
  loading.value = true
  try {
    state.value = await api('/api/tower-light/state')
  } catch (e: any) {
    toast.error(e.message)
  } finally {
    loading.value = false
  }
}

watch(
  () => props.open,
  (val) => {
    if (val) {
      refresh()
      connectWs()
    } else {
      disconnectWs()
    }
  },
)

onUnmounted(disconnectWs)

async function toggleSegment(seg: TowerSegment) {
  const snapshot = cloneValue(state.value)
  const key = seg.toLowerCase() as 'red' | 'amber' | 'green' | 'buzzer'
  state.value[key] = !state.value[key]
  try {
    state.value = await api('/api/tower-light/control', {
      method: 'POST',
      body: JSON.stringify({ kind: 'switch', target: seg, action: 'toggle' }),
    })
    toast.success(`${seg} ${state.value[key] ? 'ON' : 'OFF'}`)
  } catch (e: any) {
    state.value = snapshot
    toast.error(e.message)
  }
}

async function pressPreset(btn: string) {
  try {
    state.value = await api('/api/tower-light/control', {
      method: 'POST',
      body: JSON.stringify({ kind: 'button', target: btn, action: 'press' }),
    })
    toast.info(`Triggered "${btn}" on Tower Light`)
  } catch (e: any) {
    toast.error(e.message)
  }
}

async function allOff() {
  const snapshot = cloneValue(state.value)
  Object.assign(state.value, { red: false, amber: false, green: false, buzzer: false })
  try {
    for (const seg of ['Red', 'Amber', 'Green', 'Buzzer'] as const) {
      await api('/api/tower-light/control', {
        method: 'POST',
        body: JSON.stringify({ kind: 'switch', target: seg, action: 'turn_off' }),
      })
    }
    await refresh()
    toast.success('All tower segments turned off')
  } catch (e: any) {
    state.value = snapshot
    toast.error(e.message)
  }
}
</script>

<template>
  <BaseModal
    :open="open"
    title="Rack Tower Light Control & Test"
    :subtitle="`${state.url} • ${state.online ? 'Online' : 'Offline'}`"
    size="lg"
    @close="emit('close')"
  >
    <div class="flex flex-col sm:flex-row items-center gap-6 text-xs">
      <div class="flex flex-col items-center gap-3 p-4 rounded-2xl border border-white/10 bg-slate-950/70 min-w-[160px]">
        <TowerLightGraphic
          :red="state.red"
          :amber="state.amber"
          :green="state.green"
          :buzzer="state.buzzer"
          @select="toggleSegment"
        />
        <span class="text-[11px] text-slate-400">Click any section to toggle</span>
      </div>

      <div class="flex-1 w-full space-y-4">
        <div>
          <div class="text-slate-400 font-medium mb-2">Individual Segments</div>
          <div class="grid grid-cols-2 gap-2">
            <button
              v-for="seg in ([
                { id: 'Red', on: state.red, cls: 'border-rose-500/50 bg-rose-500/20 text-rose-200' },
                { id: 'Amber', on: state.amber, cls: 'border-amber-500/50 bg-amber-500/20 text-amber-200' },
                { id: 'Green', on: state.green, cls: 'border-emerald-500/50 bg-emerald-500/20 text-emerald-200' },
                { id: 'Buzzer', on: state.buzzer, cls: 'border-sky-500/50 bg-sky-500/20 text-sky-200' },
              ] as const)"
              :key="seg.id"
              @click="toggleSegment(seg.id)"
              class="rounded-xl border px-3 py-2 font-medium flex items-center justify-between transition-all active:scale-[0.98]"
              :class="seg.on ? seg.cls : 'border-white/10 bg-slate-950/60 text-slate-400 hover:text-white'"
            >
              <span>{{ seg.id }}</span>
              <span class="text-[10px] uppercase">{{ seg.on ? 'ON' : 'OFF' }}</span>
            </button>
          </div>
        </div>

        <div>
          <div class="text-slate-400 font-medium mb-2">ESPHome Presets &amp; Diagnostics</div>
          <div class="grid grid-cols-2 gap-2">
            <button @click="pressPreset('Self Test')" class="flex items-center justify-center gap-1.5 rounded-xl border border-indigo-500/40 bg-indigo-500/15 hover:bg-indigo-500/25 py-2 font-medium text-indigo-200 transition-all active:scale-[0.98]">
              <Sparkles class="w-3.5 h-3.5" /> Self Test
            </button>
            <button @click="pressPreset('Health OK')" class="rounded-xl border border-emerald-500/30 bg-emerald-500/10 hover:bg-emerald-500/20 py-2 font-medium text-emerald-200 transition-all active:scale-[0.98]">
              Test Health OK
            </button>
            <button @click="pressPreset('Health Warn')" class="rounded-xl border border-amber-500/30 bg-amber-500/10 hover:bg-amber-500/20 py-2 font-medium text-amber-200 transition-all active:scale-[0.98]">
              Test Health Warn
            </button>
            <button @click="pressPreset('Health Crit')" class="rounded-xl border border-rose-500/30 bg-rose-500/10 hover:bg-rose-500/20 py-2 font-medium text-rose-200 transition-all active:scale-[0.98]">
              Test Health Crit
            </button>
          </div>
        </div>

        <div class="flex items-center justify-between pt-1">
          <button @click="allOff" class="flex items-center gap-1.5 rounded-xl border border-white/10 bg-slate-900 hover:bg-rose-500/15 hover:text-rose-300 px-3 py-1.5 text-slate-300 transition-colors">
            <VolumeX class="w-3.5 h-3.5" /> All Off
          </button>
          <button @click="refresh" class="flex items-center gap-1.5 rounded-xl border border-white/10 bg-slate-900 hover:bg-white/10 px-3 py-1.5 text-slate-300 transition-colors">
            <RefreshCw class="w-3.5 h-3.5" :class="loading ? 'animate-spin' : ''" /> Refresh State
          </button>
        </div>
      </div>
    </div>
  </BaseModal>
</template>
