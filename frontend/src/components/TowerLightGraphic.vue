<script setup lang="ts">
import { Volume2 } from 'lucide-vue-next'

export type TowerSegment = 'Red' | 'Amber' | 'Green' | 'Buzzer'

const props = withDefaults(
  defineProps<{
    red?: boolean
    amber?: boolean
    green?: boolean
    buzzer?: boolean
    selected?: TowerSegment | ''
    interactive?: boolean
    compact?: boolean
    mini?: boolean
  }>(),
  {
    red: false,
    amber: false,
    green: false,
    buzzer: false,
    selected: '',
    interactive: true,
    compact: false,
    mini: false,
  },
)

const emit = defineEmits<{
  (e: 'select', segment: TowerSegment): void
}>()

function onClick(seg: TowerSegment) {
  if (props.interactive) emit('select', seg)
}
</script>

<template>
  <div v-if="mini" class="inline-flex flex-col items-center select-none">
    <!-- Domed Top Cap -->
    <div class="w-8 h-2 rounded-t-full bg-gradient-to-b from-slate-500 to-slate-700 border border-white/20 shadow-sm" />
    <!-- Red Lens -->
    <div
      class="relative w-8 h-4 border-x border-b border-white/20 transition-all duration-200 overflow-hidden"
      :class="red ? 'bg-gradient-to-r from-rose-700 via-rose-400 to-rose-700 shadow-[0_0_16px_rgba(244,63,94,0.9)]' : 'bg-gradient-to-r from-rose-950 via-rose-900/60 to-rose-950'"
    >
      <div class="absolute inset-y-0 left-1 w-1 bg-white/25 blur-[1px]" />
    </div>
    <!-- Amber Lens -->
    <div
      class="relative w-8 h-4 border-x border-b border-white/20 transition-all duration-200 overflow-hidden"
      :class="amber ? 'bg-gradient-to-r from-amber-600 via-amber-300 to-amber-600 shadow-[0_0_16px_rgba(251,191,36,0.9)]' : 'bg-gradient-to-r from-amber-950 via-amber-900/60 to-amber-950'"
    >
      <div class="absolute inset-y-0 left-1 w-1 bg-white/25 blur-[1px]" />
    </div>
    <!-- Green Lens -->
    <div
      class="relative w-8 h-4 border-x border-b border-white/20 transition-all duration-200 overflow-hidden"
      :class="green ? 'bg-gradient-to-r from-emerald-700 via-emerald-400 to-emerald-700 shadow-[0_0_16px_rgba(52,211,153,0.9)]' : 'bg-gradient-to-r from-emerald-950 via-emerald-900/60 to-emerald-950'"
    >
      <div class="absolute inset-y-0 left-1 w-1 bg-white/25 blur-[1px]" />
    </div>
    <!-- Buzzer Collar -->
    <div
      class="w-9 h-2.5 rounded-b border border-white/20 flex items-center justify-center transition-all duration-200"
      :class="buzzer ? 'bg-gradient-to-r from-sky-600 via-sky-400 to-sky-600 shadow-[0_0_14px_rgba(56,189,248,0.9)] animate-pulse' : 'bg-gradient-to-b from-slate-700 to-slate-900'"
    />
    <!-- Chrome Pole & Mounting Base -->
    <div class="w-1.5 h-4 bg-gradient-to-r from-slate-500 via-slate-300 to-slate-600 border-x border-white/10" />
    <div class="w-7 h-1.5 rounded-full bg-gradient-to-b from-slate-500 to-slate-800 border border-white/20 shadow" />
  </div>
  <div v-else class="inline-flex flex-col items-center select-none" :class="compact ? 'scale-90' : ''">
    <!-- Top Cap -->
    <div class="w-20 h-3.5 rounded-t-2xl bg-gradient-to-b from-slate-600 to-slate-800 border border-white/15 shadow-md" />

    <!-- Red Segment -->
    <button
      type="button"
      @click="onClick('Red')"
      class="group relative w-20 h-12 border-x border-b border-white/15 transition-all duration-200 flex items-center justify-center overflow-hidden"
      :class="[
        interactive ? 'cursor-pointer hover:brightness-125 active:scale-[0.98]' : 'cursor-default',
        red || selected === 'Red'
          ? 'bg-gradient-to-r from-rose-700 via-rose-500 to-rose-700 shadow-[0_0_28px_rgba(244,63,94,0.75)]'
          : 'bg-gradient-to-r from-rose-950/90 via-rose-900/60 to-rose-950/90',
        selected === 'Red' ? 'ring-2 ring-white ring-offset-2 ring-offset-slate-950 z-10' : '',
      ]"
      title="Red Light"
    >
      <div class="absolute inset-y-0 left-2 w-2.5 bg-white/15 blur-[2px] rounded-full pointer-events-none" />
      <span class="relative text-[10px] font-bold tracking-wider uppercase drop-shadow" :class="red || selected === 'Red' ? 'text-white' : 'text-rose-200/50 group-hover:text-rose-200'">
        Red
      </span>
    </button>

    <!-- Amber Segment -->
    <button
      type="button"
      @click="onClick('Amber')"
      class="group relative w-20 h-12 border-x border-b border-white/15 transition-all duration-200 flex items-center justify-center overflow-hidden"
      :class="[
        interactive ? 'cursor-pointer hover:brightness-125 active:scale-[0.98]' : 'cursor-default',
        amber || selected === 'Amber'
          ? 'bg-gradient-to-r from-amber-600 via-amber-400 to-amber-600 shadow-[0_0_28px_rgba(251,191,36,0.75)]'
          : 'bg-gradient-to-r from-amber-950/90 via-amber-900/55 to-amber-950/90',
        selected === 'Amber' ? 'ring-2 ring-white ring-offset-2 ring-offset-slate-950 z-10' : '',
      ]"
      title="Amber Light"
    >
      <div class="absolute inset-y-0 left-2 w-2.5 bg-white/20 blur-[2px] rounded-full pointer-events-none" />
      <span class="relative text-[10px] font-bold tracking-wider uppercase drop-shadow" :class="amber || selected === 'Amber' ? 'text-slate-950' : 'text-amber-200/50 group-hover:text-amber-200'">
        Amber
      </span>
    </button>

    <!-- Green Segment -->
    <button
      type="button"
      @click="onClick('Green')"
      class="group relative w-20 h-12 border-x border-b border-white/15 transition-all duration-200 flex items-center justify-center overflow-hidden"
      :class="[
        interactive ? 'cursor-pointer hover:brightness-125 active:scale-[0.98]' : 'cursor-default',
        green || selected === 'Green'
          ? 'bg-gradient-to-r from-emerald-700 via-emerald-400 to-emerald-700 shadow-[0_0_28px_rgba(52,211,153,0.75)]'
          : 'bg-gradient-to-r from-emerald-950/90 via-emerald-900/55 to-emerald-950/90',
        selected === 'Green' ? 'ring-2 ring-white ring-offset-2 ring-offset-slate-950 z-10' : '',
      ]"
      title="Green Light"
    >
      <div class="absolute inset-y-0 left-2 w-2.5 bg-white/20 blur-[2px] rounded-full pointer-events-none" />
      <span class="relative text-[10px] font-bold tracking-wider uppercase drop-shadow" :class="green || selected === 'Green' ? 'text-slate-950' : 'text-emerald-200/50 group-hover:text-emerald-200'">
        Green
      </span>
    </button>

    <!-- Buzzer Collar -->
    <button
      type="button"
      @click="onClick('Buzzer')"
      class="group relative w-22 h-10 rounded-b-lg border border-white/15 transition-all duration-200 flex items-center justify-center gap-1.5"
      :class="[
        interactive ? 'cursor-pointer hover:brightness-125 active:scale-[0.98]' : 'cursor-default',
        buzzer || selected === 'Buzzer'
          ? 'bg-gradient-to-r from-sky-700 via-sky-500 to-sky-700 shadow-[0_0_24px_rgba(56,189,248,0.65)] text-white'
          : 'bg-gradient-to-b from-slate-700 to-slate-900 text-slate-400',
        selected === 'Buzzer' ? 'ring-2 ring-white ring-offset-2 ring-offset-slate-950 z-10' : '',
      ]"
      title="Buzzer"
    >
      <Volume2 class="w-3.5 h-3.5" :class="buzzer ? 'animate-pulse text-white' : ''" />
      <span class="text-[10px] font-bold tracking-wider uppercase">Buzzer</span>
    </button>

    <!-- Mounting Pole & Base -->
    <div class="w-3.5 h-8 bg-gradient-to-r from-slate-600 via-slate-400 to-slate-700 border-x border-white/10" />
    <div class="w-16 h-2.5 rounded-full bg-gradient-to-b from-slate-600 to-slate-800 border border-white/15 shadow-lg" />
  </div>
</template>
