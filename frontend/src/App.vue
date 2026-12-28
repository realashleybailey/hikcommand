<script setup lang="ts">
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  Activity,
  Monitor,
  Radio,
  Volume2,
  Workflow,
  Settings,
  ShieldCheck,
  LogOut,
  ExternalLink,
  X,
} from 'lucide-vue-next'
import { useAuthStore } from './stores/auth'
import { useToastStore } from './stores/toast'

const auth = useAuthStore()
const toast = useToastStore()
const route = useRoute()
const router = useRouter()

const isLogin = computed(() => route.path === '/login')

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
  <div v-if="isLogin" class="min-h-screen bg-slate-950">
    <router-view />
  </div>
  <div v-else class="min-h-screen flex bg-slate-950 text-slate-100">
    <aside class="w-64 shrink-0 border-r border-slate-800/80 bg-slate-900/50 flex flex-col">
      <div class="px-5 py-5 border-b border-slate-800/80 flex items-center gap-3">
        <div class="h-9 w-9 rounded-lg bg-indigo-500/20 border border-indigo-400/30 flex items-center justify-center text-indigo-400 font-bold">
          HC
        </div>
        <div>
          <div class="font-semibold tracking-tight text-slate-100">HikCommand</div>
          <div class="text-xs text-slate-400">Media &amp; Automation</div>
        </div>
      </div>

      <nav class="flex-1 p-3 space-y-1">
        <router-link
          v-for="item in nav"
          :key="item.to"
          :to="item.to"
          class="flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm font-medium transition-colors"
          :class="route.path === item.to ? 'bg-indigo-500/15 text-indigo-300 border border-indigo-500/30' : 'text-slate-400 hover:text-slate-200 hover:bg-slate-800/60'"
        >
          <component :is="item.icon" class="w-4 h-4" />
          {{ item.label }}
        </router-link>
      </nav>

      <div class="p-3 border-t border-slate-800/80 space-y-2">
        <a
          href="/api/docs"
          target="_blank"
          class="flex items-center justify-between px-3 py-2 rounded-lg text-xs text-slate-400 hover:text-slate-200 hover:bg-slate-800/60"
        >
          <span>OpenAPI Docs</span>
          <ExternalLink class="w-3.5 h-3.5" />
        </a>
        <div class="flex items-center justify-between px-3 py-2 rounded-lg bg-slate-800/40">
          <div class="text-xs">
            <div class="font-medium text-slate-200">{{ auth.user?.username }}</div>
            <div class="text-slate-400">{{ auth.user?.role }}</div>
          </div>
          <button
            @click="handleLogout"
            class="p-1.5 rounded-md text-slate-400 hover:text-rose-400 hover:bg-slate-800"
            title="Sign out"
          >
            <LogOut class="w-4 h-4" />
          </button>
        </div>
      </div>
    </aside>

    <main class="flex-1 min-w-0 overflow-y-auto p-6 lg:p-8">
      <router-view />
    </main>

    <!-- Global Toast Stack -->
    <div class="fixed bottom-4 right-4 z-[9999] flex flex-col gap-2 max-w-sm w-full pointer-events-none">
      <div
        v-for="t in toast.items"
        :key="t.id"
        class="pointer-events-auto flex items-center justify-between gap-3 rounded-xl border px-4 py-3 text-xs shadow-xl backdrop-blur"
        :class="
          t.kind === 'error'
            ? 'border-rose-500/40 bg-rose-950/90 text-rose-200'
            : t.kind === 'success'
            ? 'border-emerald-500/40 bg-emerald-950/90 text-emerald-200'
            : 'border-indigo-500/40 bg-slate-900/95 text-slate-200'
        "
      >
        <span class="font-medium">{{ t.message }}</span>
        <button @click="toast.remove(t.id)" class="text-current/70 hover:text-current shrink-0">
          <X class="w-3.5 h-3.5" />
        </button>
      </div>
    </div>
  </div>
</template>
