<script setup lang="ts">
import { computed, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  Activity,
  AlertCircle,
  CheckCircle2,
  ExternalLink,
  Info,
  LogOut,
  Monitor,
  Radio,
  Settings,
  ShieldCheck,
  Volume2,
  Workflow,
  X,
} from 'lucide-vue-next'
import TowerLightModal from './components/TowerLightModal.vue'
import { api } from './lib/api'
import { useAuthStore } from './stores/auth'
import { useToastStore } from './stores/toast'

const auth = useAuthStore()
const toast = useToastStore()
const route = useRoute()
const router = useRouter()

const isLogin = computed(() => route.path === '/login')
const showTowerModal = ref(false)
const towerState = ref({ enabled: false, online: false, red: false, amber: false, green: false, buzzer: false })
let towerWs: WebSocket | null = null

async function initTowerMonitor() {
  if (!auth.user || towerWs) return
  try {
    towerState.value = await api('/api/tower-light/state')
  } catch {
    // ignore
  }
  const proto = location.protocol === 'https:' ? 'wss:' : 'ws:'
  towerWs = new WebSocket(`${proto}//${location.host}/api/ws/events`)
  towerWs.onmessage = (msg) => {
    try {
      const ev = JSON.parse(msg.data)
      if (ev.event_type === 'tower_light.state' && ev.payload) {
        towerState.value = ev.payload
      }
    } catch {
      // ignore
    }
  }
  towerWs.onclose = () => {
    towerWs = null
  }
}

watch(
  () => auth.user,
  (u) => {
    if (u) initTowerMonitor()
    else {
      towerWs?.close()
      towerWs = null
    }
  },
  { immediate: true },
)

onUnmounted(() => {
  towerWs?.close()
  towerWs = null
})

const nav = [
  { to: '/', label: 'Overview', icon: Activity },
  { to: '/videowall', label: 'Video Wall', icon: Monitor },
  { to: '/streams', label: 'Streams', icon: Radio },
  { to: '/announcements', label: 'Announce', icon: Volume2 },
  { to: '/automations', label: 'Automations', icon: Workflow },
  { to: '/integrations', label: 'Integrations', icon: Settings },
  { to: '/security', label: 'Security & API', icon: ShieldCheck },
]

async function handleLogout() {
  await auth.logout()
  router.push('/login')
}
</script>

<template>
  <div v-if="isLogin" class="min-h-screen bg-[#060913]">
    <router-view />
  </div>
  <div v-else class="min-h-screen flex bg-[#060913] text-slate-100 relative overflow-hidden">
    <!-- Subtle Ambient Gradient Backdrop -->
    <div class="pointer-events-none fixed inset-0 bg-[radial-gradient(ellipse_80%_50%_at_50%_-20%,rgba(99,102,241,0.12),transparent)]" />

    <!-- Sidebar -->
    <aside class="relative z-10 w-64 shrink-0 border-r border-white/[0.06] bg-slate-950/75 backdrop-blur-xl flex flex-col">
      <div class="px-5 py-5 border-b border-white/[0.06] flex items-center gap-3">
        <div class="h-9 w-9 rounded-xl bg-gradient-to-br from-indigo-500/30 to-violet-500/20 border border-indigo-400/30 shadow-lg shadow-indigo-500/10 flex items-center justify-center text-indigo-300 font-bold text-sm">
          HC
        </div>
        <div>
          <div class="font-semibold tracking-tight text-white">HikCommand</div>
          <div class="text-[11px] text-slate-400">Media &amp; Automation</div>
        </div>
      </div>

      <nav class="flex-1 p-3 space-y-1">
        <router-link
          v-for="item in nav"
          :key="item.to"
          :to="item.to"
          class="group relative flex items-center gap-3 px-3 py-2.5 rounded-xl text-sm font-medium transition-all duration-150 active:scale-[0.98]"
          :class="
            route.path === item.to
              ? 'bg-indigo-500/15 text-white border border-indigo-500/30 shadow-sm shadow-indigo-500/10'
              : 'text-slate-400 hover:text-slate-100 hover:bg-white/[0.04] border border-transparent'
          "
        >
          <span
            v-if="route.path === item.to"
            class="absolute left-0 top-2 bottom-2 w-1 rounded-r-full bg-indigo-400"
          />
          <component
            :is="item.icon"
            class="w-4 h-4 transition-transform duration-150 group-hover:scale-105"
            :class="route.path === item.to ? 'text-indigo-400' : 'text-slate-500 group-hover:text-slate-300'"
          />
          {{ item.label }}
        </router-link>
      </nav>

      <div class="p-3 border-t border-white/[0.06] space-y-2">
        <a
          href="/api/docs"
          target="_blank"
          class="flex items-center justify-between px-3 py-2 rounded-xl text-xs text-slate-400 hover:text-slate-200 hover:bg-white/[0.04] transition-colors"
        >
          <span>OpenAPI Docs</span>
          <ExternalLink class="w-3.5 h-3.5" />
        </a>
        <div class="flex items-center justify-between px-3 py-2.5 rounded-xl bg-white/[0.03] border border-white/[0.05]">
          <div class="text-xs min-w-0">
            <div class="font-medium text-slate-200 truncate">{{ auth.user?.username }}</div>
            <div class="text-[11px] text-slate-400">{{ auth.user?.role }}</div>
          </div>
          <button
            @click="handleLogout"
            class="p-1.5 rounded-lg text-slate-400 hover:text-rose-400 hover:bg-rose-500/10 transition-colors"
            title="Sign out"
          >
            <LogOut class="w-4 h-4" />
          </button>
        </div>
      </div>
    </aside>

    <!-- Main Content with Smooth Page Transition -->
    <main class="relative z-10 flex-1 min-w-0 overflow-y-auto p-6 lg:p-8">
      <router-view v-slot="{ Component }">
        <Transition name="page" mode="out-in">
          <component :is="Component" :key="route.path" />
        </Transition>
      </router-view>
    </main>

    <!-- Floating Bottom-Corner Mini Tower Light (shown when enabled) -->
    <Transition name="modal">
      <button
        v-if="towerState.enabled"
        @click="showTowerModal = true"
        class="fixed bottom-5 right-5 z-40 group flex flex-col items-center gap-1.5 rounded-2xl border border-white/10 bg-slate-900/85 hover:bg-slate-900 hover:border-white/25 backdrop-blur-xl p-2.5 shadow-2xl shadow-black/60 transition-all hover:scale-105 active:scale-95"
        title="Rack Tower Light — click to test or control"
      >
        <div class="w-7 h-1.5 rounded-t-md bg-slate-600 border border-white/15" />
        <div class="w-7 h-4 border-x border-b border-white/15 transition-all" :class="towerState.red ? 'bg-rose-500 shadow-[0_0_14px_rgba(244,63,94,0.85)]' : 'bg-rose-950/80'" />
        <div class="w-7 h-4 border-x border-b border-white/15 transition-all" :class="towerState.amber ? 'bg-amber-400 shadow-[0_0_14px_rgba(251,191,36,0.85)]' : 'bg-amber-950/80'" />
        <div class="w-7 h-4 border-x border-b border-white/15 transition-all" :class="towerState.green ? 'bg-emerald-400 shadow-[0_0_14px_rgba(52,211,153,0.85)]' : 'bg-emerald-950/80'" />
        <div class="w-8 h-2.5 rounded-b-md border border-white/15 flex items-center justify-center transition-all" :class="towerState.buzzer ? 'bg-sky-500 shadow-[0_0_12px_rgba(56,189,248,0.8)] animate-pulse' : 'bg-slate-800'">
          <span class="h-1 w-1 rounded-full" :class="towerState.online ? 'bg-emerald-400' : 'bg-rose-500'" />
        </div>
      </button>
    </Transition>

    <TowerLightModal :open="showTowerModal" @close="showTowerModal = false" />

    <!-- Modern Glassmorphic Toast Stack -->
    <div class="fixed top-5 right-5 z-[9999] flex flex-col gap-2.5 max-w-sm w-full pointer-events-none">
      <TransitionGroup name="toast">
        <div
          v-for="t in toast.items"
          :key="t.id"
          class="pointer-events-auto relative overflow-hidden rounded-2xl border border-white/10 bg-slate-900/90 backdrop-blur-xl shadow-2xl shadow-black/60 px-4 py-3 flex items-start gap-3"
        >
          <div
            class="mt-0.5 rounded-lg p-1.5 shrink-0"
            :class="
              t.kind === 'error'
                ? 'bg-rose-500/15 text-rose-400'
                : t.kind === 'success'
                ? 'bg-emerald-500/15 text-emerald-400'
                : 'bg-indigo-500/15 text-indigo-400'
            "
          >
            <AlertCircle v-if="t.kind === 'error'" class="w-4 h-4" />
            <CheckCircle2 v-else-if="t.kind === 'success'" class="w-4 h-4" />
            <Info v-else class="w-4 h-4" />
          </div>
          <div class="flex-1 min-w-0">
            <div class="text-xs font-semibold text-white">{{ t.title }}</div>
            <div class="text-xs text-slate-300 mt-0.5 leading-relaxed break-words">{{ t.message }}</div>
          </div>
          <button
            @click="toast.remove(t.id)"
            class="p-1 rounded-lg text-slate-500 hover:text-white hover:bg-white/10 transition-colors shrink-0"
          >
            <X class="w-3.5 h-3.5" />
          </button>
          <div
            v-if="t.durationMs > 0"
            class="absolute bottom-0 left-0 right-0 h-0.5 animate-toast-progress"
            :class="
              t.kind === 'error'
                ? 'bg-rose-500/80'
                : t.kind === 'success'
                ? 'bg-emerald-500/80'
                : 'bg-indigo-500/80'
            "
            :style="{ animationDuration: `${t.durationMs}ms` }"
          />
        </div>
      </TransitionGroup>
    </div>
  </div>
</template>
