<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue'
import { Bell, Cpu, Lightbulb, Radio, ShieldAlert, Volume2 } from 'lucide-vue-next'
import TowerLightModal from '../components/TowerLightModal.vue'
import { api } from '../lib/api'
import { useCacheStore } from '../stores/cache'
import { useToastStore } from '../stores/toast'

const toast = useToastStore()
const cache = useCacheStore()

const overview = ref<any>(null)
const events = ref<any[]>([])
const showTowerModal = ref(false)
let ws: WebSocket | null = null

async function load(force = false) {
  await Promise.all([
    cache.swr('overview', () => api('/api/overview'), {
      ttlMs: 2000,
      force,
      onData: (data) => { overview.value = data },
    }),
    cache.swr('events:40', () => api('/api/events?limit=40'), {
      ttlMs: 1500,
      force,
      onData: (data) => { events.value = data },
    }),
  ])
}

async function testDoorbell() {
  await api('/api/triggers/fire', {
    method: 'POST',
    body: JSON.stringify({ event_type: 'doorbell.ring', summary: 'Simulated doorbell ring', payload: {} }),
  })
  toast.info('Doorbell ring simulated')
}

async function testAnnounce() {
  await api('/api/announce', {
    method: 'POST',
    body: JSON.stringify({ text: 'HikCommand system test announcement.', chime: true }),
  })
  toast.success('Test voice announcement queued')
}

onMounted(() => {
  load()
  const proto = location.protocol === 'https:' ? 'wss:' : 'ws:'
  ws = new WebSocket(`${proto}//${location.host}/api/ws/events`)
  ws.onmessage = (msg) => {
    try {
      const ev = JSON.parse(msg.data)
      if (ev.event_type === 'tower_light.state') return
      events.value.unshift(ev)
      if (events.value.length > 60) events.value.pop()
    } catch {
      // ignore
    }
  }
})

onUnmounted(() => {
  ws?.close()
})
</script>

<template>
  <div class="space-y-6">
    <div class="flex flex-wrap items-center justify-between gap-4">
      <div>
        <h1 class="text-2xl font-semibold text-white">Overview</h1>
        <p class="text-sm text-slate-400">Live telemetry, receivers, and automation event stream</p>
      </div>
      <div class="flex items-center gap-2">
        <button @click="showTowerModal = true" class="flex items-center gap-2 rounded-xl border border-white/10 bg-slate-900/80 hover:bg-slate-800 px-3.5 py-2 text-xs font-medium text-slate-200 transition-all active:scale-[0.98]">
          <Lightbulb class="w-3.5 h-3.5 text-emerald-400" /> Tower Light
        </button>
        <button @click="testDoorbell" class="flex items-center gap-2 rounded-xl border border-white/10 bg-slate-900/80 hover:bg-slate-800 px-3.5 py-2 text-xs font-medium text-slate-200 transition-all active:scale-[0.98]">
          <Bell class="w-3.5 h-3.5 text-amber-400" /> Test Doorbell
        </button>
        <button @click="testAnnounce" class="flex items-center gap-2 rounded-xl bg-indigo-600 hover:bg-indigo-500 px-3.5 py-2 text-xs font-medium text-white transition-all active:scale-[0.98]">
          <Volume2 class="w-3.5 h-3.5" /> Test Voice
        </button>
      </div>
    </div>

    <div v-if="overview" class="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-4">
      <div class="rounded-2xl border border-white/[0.07] bg-slate-900/60 backdrop-blur-sm hover:border-white/15 p-4 transition-all">
        <div class="flex items-center justify-between text-slate-400 text-xs mb-2">
          <span>RTSP Streams</span>
          <Radio class="w-4 h-4 text-indigo-400" />
        </div>
        <div class="text-2xl font-semibold text-white">{{ overview.streams_online }} / {{ overview.streams_total }}</div>
        <div class="text-xs text-slate-400 mt-1">MediaMTX active paths</div>
      </div>

      <div class="rounded-2xl border border-white/[0.07] bg-slate-900/60 backdrop-blur-sm hover:border-white/15 p-4 transition-all">
        <div class="flex items-center justify-between text-slate-400 text-xs mb-2">
          <span>Doorbell SDK (:8000)</span>
          <Bell class="w-4 h-4" :class="overview.doorbell.connected ? 'text-emerald-400' : 'text-rose-400'" />
        </div>
        <div class="text-2xl font-semibold" :class="overview.doorbell.connected ? 'text-emerald-400' : 'text-rose-400'">
          {{ overview.doorbell.connected ? 'Armed' : 'Offline' }}
        </div>
        <div class="text-xs text-slate-400 mt-1 truncate">{{ overview.doorbell.last_error || `devType=${overview.doorbell.device_type ?? '-'}` }}</div>
      </div>

      <div class="rounded-2xl border border-white/[0.07] bg-slate-900/60 backdrop-blur-sm hover:border-white/15 p-4 transition-all">
        <div class="flex items-center justify-between text-slate-400 text-xs mb-2">
          <span>AX PRO ADM-CID (:7777)</span>
          <ShieldAlert class="w-4 h-4 text-sky-400" />
        </div>
        <div class="text-2xl font-semibold text-white">{{ overview.adm_cid.active_peers.length }} connected</div>
        <div class="text-xs text-slate-400 mt-1 truncate">Last HB: {{ overview.adm_cid.last_heartbeat || 'none yet' }}</div>
      </div>

      <div class="rounded-2xl border border-white/[0.07] bg-slate-900/60 backdrop-blur-sm hover:border-white/15 p-4 transition-all">
        <div class="flex items-center justify-between text-slate-400 text-xs mb-2">
          <span>Proxmox Host</span>
          <Cpu class="w-4 h-4" :class="overview.proxmox.state === 'OK' ? 'text-emerald-400' : 'text-amber-400'" />
        </div>
        <div class="text-2xl font-semibold text-white">{{ overview.proxmox.state }}</div>
        <div class="text-xs text-slate-400 mt-1" v-if="overview.proxmox.metrics">
          CPU {{ overview.proxmox.metrics.cpu_pct }}% • RAM {{ overview.proxmox.metrics.ram_pct }}% • / {{ overview.proxmox.metrics.root_pct }}%
        </div>
      </div>
    </div>

    <div class="rounded-2xl border border-white/[0.07] bg-slate-900/60 backdrop-blur-sm overflow-hidden">
      <div class="px-5 py-3.5 border-b border-white/[0.07] flex items-center justify-between">
        <h2 class="text-sm font-semibold text-white">Live Event Stream</h2>
        <span class="text-xs text-emerald-400 flex items-center gap-1.5">
          <span class="h-2 w-2 rounded-full bg-emerald-400 animate-pulse" /> WebSocket Live
        </span>
      </div>
      <div class="max-h-[480px] overflow-y-auto">
        <div v-if="!events.length" class="p-6 text-sm text-slate-500 text-center">No events recorded yet.</div>
        <TransitionGroup name="list" tag="div" class="divide-y divide-white/[0.05]">
          <div v-for="ev in events" :key="ev.id" class="px-5 py-3 flex items-center justify-between gap-4 text-sm hover:bg-white/[0.02] transition-colors">
          <div class="min-w-0">
            <div class="flex items-center gap-2">
              <span
                class="px-2 py-0.5 rounded text-[11px] font-medium uppercase"
                :class="ev.severity === 'crit' ? 'bg-rose-500/20 text-rose-300' : ev.severity === 'warn' ? 'bg-amber-500/20 text-amber-300' : 'bg-indigo-500/20 text-indigo-300'"
              >
                {{ ev.event_type }}
              </span>
              <span class="text-slate-200 font-medium truncate">{{ ev.summary }}</span>
            </div>
            <div class="text-xs text-slate-500 mt-0.5">{{ ev.source }}</div>
          </div>
          <div class="text-xs text-slate-500 shrink-0">{{ new Date(ev.created_at).toLocaleTimeString() }}</div>
        </div>
        </TransitionGroup>
      </div>
    </div>

    <TowerLightModal :open="showTowerModal" @close="showTowerModal = false" />
  </div>
</template>
