<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { Volume2 } from 'lucide-vue-next'
import { api } from '../lib/api'
import { useToastStore } from '../stores/toast'

const toast = useToastStore()

const text = ref('')
const chime = ref(true)
const history = ref<any[]>([])

async function load() {
  history.value = await api('/api/announce/history')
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

onMounted(load)
</script>

<template>
  <div class="space-y-6">
    <div>
      <h1 class="text-2xl font-semibold text-white">Voice Announcements</h1>
      <p class="text-sm text-slate-400">Piper neural TTS over persistent G.711u RTSP stream</p>
    </div>

    <form @submit.prevent="speak" class="rounded-xl border border-slate-800 bg-slate-900/60 p-5 space-y-4">
      <textarea
        v-model="text"
        rows="3"
        placeholder="Type an announcement to speak on HDMI audio..."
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
