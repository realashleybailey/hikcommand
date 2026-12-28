<script setup lang="ts">
import { onMounted, onUnmounted, watch } from 'vue'
import { X } from 'lucide-vue-next'

const props = withDefaults(
  defineProps<{
    open: boolean
    title: string
    subtitle?: string
    size?: 'sm' | 'md' | 'lg' | 'xl' | '2xl' | '4xl'
  }>(),
  {
    subtitle: '',
    size: 'lg',
  },
)

const emit = defineEmits<{
  (e: 'close'): void
}>()

const sizeClass: Record<string, string> = {
  sm: 'max-w-sm',
  md: 'max-w-md',
  lg: 'max-w-lg',
  xl: 'max-w-xl',
  '2xl': 'max-w-2xl',
  '4xl': 'max-w-4xl',
}

function onKeyDown(e: KeyboardEvent) {
  if (e.key === 'Escape' && props.open) {
    emit('close')
  }
}

watch(
  () => props.open,
  (val) => {
    document.body.style.overflow = val ? 'hidden' : ''
  },
)

onMounted(() => window.addEventListener('keydown', onKeyDown))
onUnmounted(() => {
  window.removeEventListener('keydown', onKeyDown)
  document.body.style.overflow = ''
})
</script>

<template>
  <Teleport to="body">
    <Transition name="modal">
      <div
        v-if="open"
        @mousedown.self="emit('close')"
        class="fixed inset-0 z-[9990] flex items-center justify-center p-4 bg-slate-950/75 backdrop-blur-md"
      >
        <div
          class="modal-panel w-full rounded-2xl border border-white/10 bg-slate-900/95 shadow-2xl shadow-black/70 flex flex-col max-h-[88vh] overflow-hidden"
          :class="sizeClass[size]"
        >
          <div class="px-5 py-4 border-b border-white/[0.07] flex items-start justify-between gap-4 shrink-0 bg-white/[0.02]">
            <div class="min-w-0">
              <h2 class="text-base font-semibold text-white tracking-tight truncate">{{ title }}</h2>
              <p v-if="subtitle" class="text-xs text-slate-400 mt-0.5 truncate">{{ subtitle }}</p>
            </div>
            <button
              @click="emit('close')"
              class="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-white/10 transition-colors shrink-0"
              title="Close (Esc)"
            >
              <X class="w-4 h-4" />
            </button>
          </div>

          <div class="p-5 overflow-y-auto flex-1">
            <slot />
          </div>

          <div v-if="$slots.footer" class="px-5 py-3.5 border-t border-white/[0.07] bg-white/[0.02] flex items-center justify-end gap-2.5 shrink-0">
            <slot name="footer" />
          </div>
        </div>
      </div>
    </Transition>
  </Teleport>
</template>
