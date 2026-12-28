<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import {
  ArrowDown,
  ArrowLeft,
  ArrowRight,
  ArrowUp,
  Bell,
  Check,
  Cpu,
  Globe,
  Layers,
  Lightbulb,
  Monitor,
  Pencil,
  Play,
  Plus,
  ShieldAlert,
  Sparkles,
  Trash2,
  Unlock,
  Volume2,
} from 'lucide-vue-next'
import BaseModal from '../components/BaseModal.vue'
import TowerLightGraphic from '../components/TowerLightGraphic.vue'
import TowerLightModal from '../components/TowerLightModal.vue'
import { api } from '../lib/api'
import { cloneValue, useCacheStore } from '../stores/cache'
import { useToastStore } from '../stores/toast'

const toast = useToastStore()
const cache = useCacheStore()

const rules = ref<any[]>([])
const decoderStreams = ref<any[]>([])
const showWizard = ref(false)
const showTowerModal = ref(false)
const wizardStep = ref<1 | 2 | 3>(1)
const editingId = ref<number | null>(null)

const TRIGGERS = [
  { value: 'doorbell.ring', label: 'Doorbell Ring', desc: 'Front door call button pressed', icon: Bell, color: 'text-amber-400' },
  { value: 'doorbell.unlock', label: 'Door Unlock', desc: 'Front door lock released', icon: Unlock, color: 'text-emerald-400' },
  { value: 'adm_cid.event', label: 'AX PRO Alarm', desc: 'Arm, disarm, intrusion, fire, panic', icon: ShieldAlert, color: 'text-rose-400' },
  { value: 'proxmox.alert', label: 'Proxmox Alert', desc: 'Disk, space, RAM, or CPU warning', icon: Cpu, color: 'text-orange-400' },
  { value: 'proxmox.ok', label: 'Proxmox Cleared', desc: 'Host alert resolved', icon: Check, color: 'text-emerald-400' },
  { value: 'manual', label: 'Manual / API', desc: 'Triggered manually or via API', icon: Sparkles, color: 'text-indigo-400' },
]

const QCODE_PRESETS = [
  { code: '3401', label: 'Armed' },
  { code: '1401', label: 'Disarmed' },
  { code: '1130', label: 'Intrusion' },
  { code: '1110', label: 'Fire' },
  { code: '1120', label: 'Panic' },
  { code: '1137', label: 'Tamper' },
  { code: '3130', label: 'Restore' },
]

const ACTION_TYPES = [
  { value: 'announce.speak', label: 'Voice Announcement', icon: Volume2 },
  { value: 'decoder.open_popup', label: 'Decoder Popup Window', icon: Monitor },
  { value: 'decoder.close_popup', label: 'Close Popup Window', icon: Monitor },
  { value: 'decoder.load_scene', label: 'Recall Decoder Scene', icon: Layers },
  { value: 'light.set_state', label: 'Tower Light', icon: Lightbulb },
  { value: 'webhook.post', label: 'Webhook POST', icon: Globe },
]

const TEMPLATE_VARS: Record<string, string[]> = {
  'doorbell.ring': ['{{summary}}'],
  'doorbell.unlock': ['{{summary}}'],
  'adm_cid.event': ['{{cid_message}}', '{{zone_name}}', '{{area}}', '{{qcode}}'],
  'proxmox.alert': ['{{category}}', '{{reason}}', '{{state}}'],
  'proxmox.ok': ['{{category}}'],
  'manual': ['{{summary}}'],
}

const draft = ref({
  name: '',
  description: '',
  enabled: true,
  trigger_type: 'doorbell.ring',
  cooldown_sec: 10,
  // Visual condition state
  qcodes: [] as string[],
  pveCategory: '',
  extraConditions: [] as { key: string; value: string }[],
  // Visual action list
  actions: [] as any[],
})

const triggerMeta = computed(() => (val: string) => TRIGGERS.find((t) => t.value === val) || TRIGGERS[5])

function parseConditionsToDraft(raw: string, triggerType: string) {
  let obj: Record<string, any> = {}
  try {
    obj = JSON.parse(raw || '{}')
  } catch {
    obj = {}
  }
  const qcodes = Array.isArray(obj.qcodes) ? obj.qcodes.map(String) : []
  const pveCategory = triggerType.startsWith('proxmox.') && obj.category ? String(obj.category) : ''
  const extra: { key: string; value: string }[] = []
  for (const [k, v] of Object.entries(obj)) {
    if (k === 'qcodes' || (triggerType.startsWith('proxmox.') && k === 'category')) continue
    extra.push({ key: k, value: typeof v === 'string' ? v : JSON.stringify(v) })
  }
  return { qcodes, pveCategory, extra }
}

function buildConditionsJson(): string {
  const obj: Record<string, any> = {}
  if (draft.value.trigger_type === 'adm_cid.event' && draft.value.qcodes.length) {
    obj.qcodes = draft.value.qcodes
  }
  if (draft.value.trigger_type.startsWith('proxmox.') && draft.value.pveCategory) {
    obj.category = draft.value.pveCategory
  }
  for (const row of draft.value.extraConditions) {
    const k = row.key.trim()
    if (!k) continue
    const rawVal = row.value.trim()
    if (rawVal === 'true') obj[k] = true
    else if (rawVal === 'false') obj[k] = false
    else if (rawVal !== '' && !Number.isNaN(Number(rawVal))) obj[k] = Number(rawVal)
    else obj[k] = rawVal
  }
  return JSON.stringify(obj)
}

async function load(force = false) {
  await Promise.all([
    cache.swr('rules', () => api('/api/rules'), {
      ttlMs: 2000,
      force,
      onData: (data) => { rules.value = data },
    }),
    cache.swr('decoder:streams', () => api('/api/decoder/streams'), {
      ttlMs: 5000,
      force,
      onData: (data) => { decoderStreams.value = data },
    }),
  ])
}

function openNew() {
  editingId.value = null
  wizardStep.value = 1
  draft.value = {
    name: '',
    description: '',
    enabled: true,
    trigger_type: 'doorbell.ring',
    cooldown_sec: 10,
    qcodes: [],
    pveCategory: '',
    extraConditions: [],
    actions: [{ type: 'announce.speak', text: 'Front door alert.', chime: true }],
  }
  showWizard.value = true
}

function openEdit(r: any) {
  editingId.value = r.id
  wizardStep.value = 1
  const parsed = parseConditionsToDraft(r.conditions_json, r.trigger_type)
  let actions: any[] = []
  try {
    actions = JSON.parse(r.actions_json || '[]')
  } catch {
    actions = []
  }
  draft.value = {
    name: r.name,
    description: r.description || '',
    enabled: r.enabled,
    trigger_type: r.trigger_type,
    cooldown_sec: Number(r.cooldown_sec ?? 10),
    qcodes: parsed.qcodes,
    pveCategory: parsed.pveCategory,
    extraConditions: parsed.extra,
    actions: cloneValue(actions),
  }
  showWizard.value = true
}

function toggleQcode(code: string) {
  const idx = draft.value.qcodes.indexOf(code)
  if (idx === -1) draft.value.qcodes.push(code)
  else draft.value.qcodes.splice(idx, 1)
}

function addAction(type: string) {
  if (type === 'announce.speak') {
    draft.value.actions.push({ type, text: 'Alert: {{summary}}', chime: true })
  } else if (type === 'decoder.open_popup') {
    draft.value.actions.push({
      type,
      key: 'doorbell',
      streaming_channel_id: Number(decoderStreams.value[0]?.id || 1),
      x: 0,
      y: 0,
      width: 1920,
      height: 1920,
      duration_sec: 30,
    })
  } else if (type === 'decoder.close_popup') {
    draft.value.actions.push({ type, key: 'doorbell' })
  } else if (type === 'decoder.load_scene') {
    draft.value.actions.push({ type, scene_id: 1 })
  } else if (type === 'light.set_state') {
    draft.value.actions.push({ type, switch: 'Red', state: 'turn_on', duration_sec: 10 })
  } else if (type === 'webhook.post') {
    draft.value.actions.push({ type, url: 'https://' })
  }
}

function moveAction(idx: number, dir: -1 | 1) {
  const target = idx + dir
  if (target < 0 || target >= draft.value.actions.length) return
  const arr = draft.value.actions
  ;[arr[idx], arr[target]] = [arr[target], arr[idx]]
}

function applyPopupPreset(act: any, preset: 'hdmi1' | 'hdmi3' | 'trq') {
  if (preset === 'hdmi1') Object.assign(act, { x: 0, y: 0, width: 1920, height: 1920 })
  else if (preset === 'hdmi3') Object.assign(act, { x: 1920, y: 0, width: 1920, height: 1920 })
  else Object.assign(act, { x: 980, y: 20, width: 920, height: 480 })
}

function summarizeActions(actionsJson: string): string[] {
  try {
    const arr = JSON.parse(actionsJson || '[]')
    return arr.map((a: any) => {
      if (a.type === 'announce.speak') return `Speak: "${String(a.text || '').slice(0, 28)}${String(a.text || '').length > 28 ? '…' : ''}"`
      if (a.type === 'decoder.open_popup') {
        const ch = decoderStreams.value.find((s) => Number(s.id) === Number(a.streaming_channel_id))
        return `Popup ${ch ? ch.name : `Ch ${a.streaming_channel_id}`} (${a.duration_sec || 0}s)`
      }
      if (a.type === 'decoder.close_popup') return `Close Popup (${a.key})`
      if (a.type === 'decoder.load_scene') return `Scene ${a.scene_id}`
      if (a.type === 'light.set_state') return a.switch ? `Tower ${a.switch} (${a.state || 'turn_on'})` : `Tower ${a.button || 'Health OK'}`
      if (a.type === 'webhook.post') return `Webhook`
      return a.type
    })
  } catch {
    return []
  }
}

async function saveRule() {
  if (!draft.value.name.trim()) {
    wizardStep.value = 1
    toast.error('Please enter a rule name')
    return
  }
  const snapshot = cloneValue(rules.value)
  const payload = {
    name: draft.value.name.trim(),
    description: draft.value.description.trim(),
    enabled: draft.value.enabled,
    trigger_type: draft.value.trigger_type,
    cooldown_sec: Number(draft.value.cooldown_sec || 0),
    conditions_json: buildConditionsJson(),
    actions_json: JSON.stringify(draft.value.actions),
  }
  const editId = editingId.value
  if (editId !== null) {
    const idx = rules.value.findIndex((r) => r.id === editId)
    if (idx !== -1) rules.value[idx] = { ...rules.value[idx], ...payload }
  } else {
    rules.value.push({ id: -Date.now(), ...payload })
  }
  cache.set('rules', rules.value)
  showWizard.value = false
  editingId.value = null

  try {
    if (editId !== null) {
      await api(`/api/rules/${editId}`, { method: 'PUT', body: JSON.stringify(payload) })
      toast.success(`Updated rule "${payload.name}"`)
    } else {
      await api('/api/rules', { method: 'POST', body: JSON.stringify(payload) })
      toast.success(`Created rule "${payload.name}"`)
    }
    await load(true)
  } catch (e: any) {
    rules.value = snapshot
    cache.set('rules', snapshot)
    toast.error(e.message)
  }
}

async function toggleRule(r: any) {
  const snapshot = cloneValue(rules.value)
  const next = !r.enabled
  r.enabled = next
  cache.set('rules', rules.value)
  try {
    await api(`/api/rules/${r.id}`, { method: 'PUT', body: JSON.stringify({ ...r, enabled: next }) })
    toast.info(`Rule ${next ? 'enabled' : 'disabled'}`)
    await load(true)
  } catch (e: any) {
    rules.value = snapshot
    cache.set('rules', snapshot)
    toast.error(e.message)
  }
}

async function deleteRule(id: number) {
  const snapshot = cloneValue(rules.value)
  rules.value = rules.value.filter((r) => r.id !== id)
  cache.set('rules', rules.value)
  try {
    await api(`/api/rules/${id}`, { method: 'DELETE' })
    toast.success('Rule deleted')
    await load(true)
  } catch (e: any) {
    rules.value = snapshot
    cache.set('rules', snapshot)
    toast.error(e.message)
  }
}

async function testRule(r: any) {
  try {
    const conds = JSON.parse(r.conditions_json || '{}')
    await api('/api/triggers/fire', {
      method: 'POST',
      body: JSON.stringify({
        event_type: r.trigger_type,
        summary: `Test ${r.name}`,
        payload: { ...conds, qcode: conds.qcodes?.[0], cid_message: 'Test zone alert', zone_name: 'Hallway' },
      }),
    })
    toast.info(`Fired test for "${r.name}"`)
  } catch (e: any) {
    toast.error(e.message)
  }
}

onMounted(load)
</script>

<template>
  <div class="space-y-6">
    <div class="flex flex-wrap items-center justify-between gap-4">
      <div>
        <h1 class="text-2xl font-semibold text-white">Automations &amp; Rules</h1>
        <p class="text-sm text-slate-400">Visual rule builder for doorbell, AX PRO alarm, Proxmox &amp; decoder actions</p>
      </div>
      <div class="flex items-center gap-2">
        <button @click="showTowerModal = true" class="flex items-center gap-1.5 rounded-xl border border-white/10 bg-slate-900/80 hover:bg-slate-800 px-3.5 py-2.5 text-xs font-medium text-slate-200 transition-all active:scale-[0.98]">
          <Lightbulb class="w-4 h-4 text-emerald-400" /> Tower Light Test
        </button>
        <button @click="openNew" class="flex items-center gap-1.5 rounded-xl bg-indigo-600 hover:bg-indigo-500 px-4 py-2.5 text-xs font-medium text-white transition-all active:scale-[0.98]">
          <Plus class="w-4 h-4" /> New Rule Wizard
        </button>
      </div>
    </div>

    <!-- 3-Step Visual Rule Builder Wizard Modal -->
    <BaseModal
      :open="showWizard"
      :title="editingId !== null ? `Edit Rule: ${draft.name || 'Untitled'}` : 'New Automation Rule'"
      subtitle="Build trigger, conditions, and actions step by step"
      size="2xl"
      @close="showWizard = false"
    >
      <div class="space-y-5 text-xs">
        <!-- Wizard Stepper -->
        <div class="grid grid-cols-3 gap-2 rounded-xl border border-white/10 bg-slate-950/70 p-1.5">
          <button
            v-for="s in ([
              { step: 1, label: '1. Trigger' },
              { step: 2, label: '2. Conditions' },
              { step: 3, label: '3. Actions' },
            ] as const)"
            :key="s.step"
            type="button"
            @click="wizardStep = s.step"
            class="rounded-lg py-2 font-medium transition-all"
            :class="wizardStep === s.step ? 'bg-indigo-600 text-white shadow-sm' : 'text-slate-400 hover:text-white'"
          >
            {{ s.label }}
          </button>
        </div>

        <!-- Step 1: Name & Trigger -->
        <div v-if="wizardStep === 1" class="space-y-4">
          <div class="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div class="sm:col-span-2">
              <label class="text-slate-400 block mb-1">Rule Name</label>
              <input v-model="draft.name" placeholder="e.g. Doorbell Fullscreen + Chime" class="w-full rounded-xl border border-white/10 bg-slate-950 px-3 py-2 text-white" />
            </div>
            <div>
              <label class="text-slate-400 block mb-1">Cooldown (sec)</label>
              <input v-model.number="draft.cooldown_sec" type="number" step="1" min="0" class="w-full rounded-xl border border-white/10 bg-slate-950 px-3 py-2 text-white" />
            </div>
            <div class="sm:col-span-3">
              <label class="text-slate-400 block mb-1">Description (optional)</label>
              <input v-model="draft.description" placeholder="What does this automation do?" class="w-full rounded-xl border border-white/10 bg-slate-950 px-3 py-2 text-white" />
            </div>
          </div>

          <div>
            <label class="text-slate-400 block mb-2">Choose Trigger Source</label>
            <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5">
              <button
                v-for="t in TRIGGERS"
                :key="t.value"
                type="button"
                @click="draft.trigger_type = t.value"
                class="text-left rounded-xl border p-3 transition-all active:scale-[0.98]"
                :class="draft.trigger_type === t.value ? 'border-indigo-500 bg-indigo-500/15 ring-1 ring-indigo-500/40' : 'border-white/10 bg-slate-950/60 hover:border-white/20'"
              >
                <div class="flex items-center gap-2 font-semibold text-white">
                  <component :is="t.icon" class="w-4 h-4" :class="t.color" />
                  {{ t.label }}
                </div>
                <div class="text-[11px] text-slate-400 mt-1">{{ t.desc }}</div>
              </button>
            </div>
          </div>
        </div>

        <!-- Step 2: Conditions -->
        <div v-else-if="wizardStep === 2" class="space-y-4">
          <div v-if="draft.trigger_type === 'adm_cid.event'" class="space-y-2.5 rounded-xl border border-white/10 bg-slate-950/60 p-4">
            <div class="font-semibold text-white">AX PRO Contact ID Codes</div>
            <p class="text-[11px] text-slate-400">Pick which alarm event codes trigger this rule (leave all unselected to match any)</p>
            <div class="flex flex-wrap gap-2 pt-1">
              <button
                v-for="q in QCODE_PRESETS"
                :key="q.code"
                type="button"
                @click="toggleQcode(q.code)"
                class="rounded-lg border px-2.5 py-1.5 font-medium transition-all"
                :class="draft.qcodes.includes(q.code) ? 'border-indigo-500 bg-indigo-600 text-white' : 'border-white/10 bg-slate-900 text-slate-300 hover:border-white/25'"
              >
                {{ q.label }} ({{ q.code }})
              </button>
            </div>
          </div>

          <div v-else-if="draft.trigger_type.startsWith('proxmox.')" class="space-y-2.5 rounded-xl border border-white/10 bg-slate-950/60 p-4">
            <div class="font-semibold text-white">Proxmox Alert Category</div>
            <div class="grid grid-cols-2 sm:grid-cols-5 gap-2">
              <button
                v-for="cat in [
                  { val: '', label: 'Any' },
                  { val: 'disk', label: 'Disk / ZFS' },
                  { val: 'space', label: 'Low Space' },
                  { val: 'ram', label: 'High RAM' },
                  { val: 'cpu', label: 'High CPU' },
                ]"
                :key="cat.val"
                type="button"
                @click="draft.pveCategory = cat.val"
                class="rounded-lg border py-2 font-medium transition-all"
                :class="draft.pveCategory === cat.val ? 'border-indigo-500 bg-indigo-600 text-white' : 'border-white/10 bg-slate-900 text-slate-300 hover:border-white/25'"
              >
                {{ cat.label }}
              </button>
            </div>
          </div>

          <div v-else class="rounded-xl border border-white/10 bg-slate-950/60 p-4 text-slate-300">
            <span class="font-medium text-white">{{ triggerMeta(draft.trigger_type).label }}</span> fires immediately without extra filters, or add optional payload filters below.
          </div>

          <div class="space-y-2">
            <div class="flex items-center justify-between">
              <span class="text-slate-400 font-medium">Optional Extra Field Filters</span>
              <button type="button" @click="draft.extraConditions.push({ key: '', value: '' })" class="text-indigo-400 hover:text-indigo-300 font-medium flex items-center gap-1">
                <Plus class="w-3.5 h-3.5" /> Add Filter
              </button>
            </div>
            <div v-for="(row, i) in draft.extraConditions" :key="i" class="flex items-center gap-2">
              <input v-model="row.key" placeholder="Payload key (e.g. area)" class="flex-1 rounded-lg border border-white/10 bg-slate-950 px-2.5 py-1.5 text-white" />
              <span class="text-slate-500">=</span>
              <input v-model="row.value" placeholder="Expected value" class="flex-1 rounded-lg border border-white/10 bg-slate-950 px-2.5 py-1.5 text-white" />
              <button type="button" @click="draft.extraConditions.splice(i, 1)" class="p-1.5 text-rose-400 hover:bg-rose-500/15 rounded-lg">
                <Trash2 class="w-3.5 h-3.5" />
              </button>
            </div>
          </div>
        </div>

        <!-- Step 3: Actions -->
        <div v-else class="space-y-4">
          <div class="flex flex-wrap items-center gap-1.5">
            <span class="text-slate-400 mr-1">Add Action:</span>
            <button
              v-for="at in ACTION_TYPES"
              :key="at.value"
              type="button"
              @click="addAction(at.value)"
              class="inline-flex items-center gap-1.5 rounded-lg border border-white/10 bg-slate-950 hover:border-indigo-500/50 hover:bg-indigo-500/10 px-2.5 py-1.5 text-slate-200 transition-colors"
            >
              <component :is="at.icon" class="w-3.5 h-3.5 text-indigo-400" />
              {{ at.label }}
            </button>
          </div>

          <div v-if="!draft.actions.length" class="rounded-xl border border-dashed border-white/15 p-6 text-center text-slate-500">
            No actions added yet. Click an action button above to add one.
          </div>

          <div v-for="(act, idx) in draft.actions" :key="idx" class="rounded-xl border border-white/10 bg-slate-950/70 p-3.5 space-y-3">
            <div class="flex items-center justify-between">
              <span class="font-semibold text-white">
                #{{ idx + 1 }} — {{ ACTION_TYPES.find((x) => x.value === act.type)?.label || act.type }}
              </span>
              <div class="flex items-center gap-1">
                <button type="button" @click="moveAction(idx, -1)" class="p-1 text-slate-400 hover:text-white"><ArrowUp class="w-3.5 h-3.5" /></button>
                <button type="button" @click="moveAction(idx, 1)" class="p-1 text-slate-400 hover:text-white"><ArrowDown class="w-3.5 h-3.5" /></button>
                <button type="button" @click="draft.actions.splice(idx, 1)" class="p-1 text-rose-400 hover:text-rose-300"><Trash2 class="w-3.5 h-3.5" /></button>
              </div>
            </div>

            <!-- Action: announce.speak -->
            <template v-if="act.type === 'announce.speak'">
              <input v-model="act.text" placeholder="Announcement message..." class="w-full rounded-lg border border-white/10 bg-slate-900 px-3 py-2 text-white" />
              <div class="flex flex-wrap items-center justify-between gap-2">
                <div class="flex flex-wrap items-center gap-1">
                  <span class="text-[11px] text-slate-500 mr-1">Insert:</span>
                  <button
                    v-for="v in (TEMPLATE_VARS[draft.trigger_type] || ['{{summary}}'])"
                    :key="v"
                    type="button"
                    @click="act.text = `${act.text || ''} ${v}`.trim()"
                    class="rounded bg-white/5 hover:bg-indigo-500/20 px-1.5 py-0.5 font-mono text-[10px] text-indigo-300"
                  >
                    {{ v }}
                  </button>
                </div>
                <label class="flex items-center gap-1.5 text-slate-300 cursor-pointer">
                  <input v-model="act.chime" type="checkbox" class="rounded border-slate-700 bg-slate-950" />
                  Play Chime
                </label>
              </div>
            </template>

            <!-- Action: decoder.open_popup -->
            <template v-else-if="act.type === 'decoder.open_popup'">
              <div class="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
                <div class="sm:col-span-2">
                  <label class="text-[11px] text-slate-400 block mb-1">Camera / Stream</label>
                  <select v-model.number="act.streaming_channel_id" class="w-full rounded-lg border border-white/10 bg-slate-900 px-2.5 py-1.5 text-white">
                    <option v-for="s in decoderStreams" :key="s.id" :value="Number(s.id)">
                      [{{ s.group }}] {{ s.name }} (Ch {{ s.id }})
                    </option>
                  </select>
                </div>
                <div>
                  <label class="text-[11px] text-slate-400 block mb-1">Auto-Hide (sec, 0=stay)</label>
                  <input v-model.number="act.duration_sec" type="number" min="0" class="w-full rounded-lg border border-white/10 bg-slate-900 px-2.5 py-1.5 text-white" />
                </div>
              </div>
              <div class="flex flex-wrap items-center gap-1.5">
                <span class="text-[11px] text-slate-400 mr-1">Position:</span>
                <button type="button" @click="applyPopupPreset(act, 'hdmi1')" class="rounded bg-white/5 hover:bg-white/10 px-2 py-1 text-[11px] text-slate-200">HDMI 1 Full</button>
                <button type="button" @click="applyPopupPreset(act, 'hdmi3')" class="rounded bg-white/5 hover:bg-white/10 px-2 py-1 text-[11px] text-slate-200">HDMI 3 Full</button>
                <button type="button" @click="applyPopupPreset(act, 'trq')" class="rounded bg-white/5 hover:bg-white/10 px-2 py-1 text-[11px] text-slate-200">Top-Right Quarter</button>
                <span class="ml-auto text-[11px] font-mono text-slate-500">({{ act.x }}, {{ act.y }}) {{ act.width }}×{{ act.height }}</span>
              </div>
            </template>

            <!-- Action: decoder.close_popup -->
            <template v-else-if="act.type === 'decoder.close_popup'">
              <input v-model="act.key" placeholder="Popup key (e.g. doorbell)" class="w-full rounded-lg border border-white/10 bg-slate-900 px-3 py-1.5 text-white" />
            </template>

            <!-- Action: decoder.load_scene -->
            <template v-else-if="act.type === 'decoder.load_scene'">
              <select v-model.number="act.scene_id" class="w-full rounded-lg border border-white/10 bg-slate-900 px-3 py-1.5 text-white">
                <option v-for="n in 8" :key="n" :value="n">Scene {{ n }}</option>
              </select>
            </template>

            <!-- Action: light.set_state (Interactive Tower Light Graphic!) -->
            <template v-else-if="act.type === 'light.set_state'">
              <div class="flex flex-col sm:flex-row items-center gap-4">
                <div class="p-3 rounded-xl border border-white/10 bg-slate-900/80 shrink-0">
                  <TowerLightGraphic
                    compact
                    :selected="act.switch || ''"
                    :red="act.switch === 'Red' && act.state !== 'turn_off'"
                    :amber="act.switch === 'Amber' && act.state !== 'turn_off'"
                    :green="act.switch === 'Green' && act.state !== 'turn_off'"
                    :buzzer="act.switch === 'Buzzer' && act.state !== 'turn_off'"
                    @select="(seg) => { delete act.button; act.switch = seg; act.state = act.state || 'turn_on' }"
                  />
                </div>
                <div class="flex-1 w-full space-y-3">
                  <div>
                    <label class="text-[11px] text-slate-400 block mb-1">Click Tower Segment Above or Pick Preset</label>
                    <div class="flex flex-wrap gap-1.5">
                      <button
                        v-for="s in (['turn_on', 'turn_off', 'toggle'] as const)"
                        :key="s"
                        type="button"
                        @click="act.switch = act.switch || 'Red'; delete act.button; act.state = s"
                        class="rounded-lg border px-2.5 py-1 text-[11px] font-medium transition-all"
                        :class="act.switch && act.state === s ? 'border-indigo-500 bg-indigo-600 text-white' : 'border-white/10 bg-slate-900 text-slate-300'"
                      >
                        {{ s === 'turn_on' ? 'Turn On' : s === 'turn_off' ? 'Turn Off' : 'Toggle' }}
                      </button>
                    </div>
                  </div>
                  <div v-if="act.switch && act.state === 'turn_on'" class="grid grid-cols-2 gap-2">
                    <div>
                      <label class="text-[11px] text-slate-400 block mb-1">Auto-Off (sec, 0=stay)</label>
                      <input v-model.number="act.duration_sec" type="number" min="0" class="w-full rounded-lg border border-white/10 bg-slate-900 px-2.5 py-1.5 text-white" />
                    </div>
                  </div>
                  <div>
                    <label class="text-[11px] text-slate-400 block mb-1">Or Trigger ESPHome Preset Button</label>
                    <div class="flex flex-wrap gap-1.5">
                      <button
                        v-for="btn in ['Self Test', 'Health OK', 'Health Warn', 'Health Crit']"
                        :key="btn"
                        type="button"
                        @click="delete act.switch; delete act.state; act.button = btn"
                        class="rounded-lg border px-2.5 py-1 text-[11px] font-medium transition-all"
                        :class="act.button === btn ? 'border-indigo-500 bg-indigo-600 text-white' : 'border-white/10 bg-slate-900 text-slate-300'"
                      >
                        {{ btn }}
                      </button>
                    </div>
                  </div>
                </div>
              </div>
            </template>

            <!-- Action: webhook.post -->
            <template v-else-if="act.type === 'webhook.post'">
              <input v-model="act.url" placeholder="https://example.com/webhook" class="w-full font-mono rounded-lg border border-white/10 bg-slate-900 px-3 py-1.5 text-white" />
            </template>
          </div>
        </div>
      </div>

      <template #footer>
        <div class="w-full flex items-center justify-between">
          <button
            v-if="wizardStep > 1"
            type="button"
            @click="wizardStep = (wizardStep - 1) as 1 | 2"
            class="flex items-center gap-1 rounded-xl border border-white/10 px-3.5 py-2 text-xs text-slate-300 hover:bg-white/5"
          >
            <ArrowLeft class="w-3.5 h-3.5" /> Back
          </button>
          <span v-else />
          <div class="flex items-center gap-2">
            <button type="button" @click="showWizard = false" class="rounded-xl border border-white/10 px-4 py-2 text-xs text-slate-300 hover:bg-white/5">Cancel</button>
            <button
              v-if="wizardStep < 3"
              type="button"
              @click="wizardStep = (wizardStep + 1) as 2 | 3"
              class="flex items-center gap-1 rounded-xl bg-indigo-600 hover:bg-indigo-500 px-4 py-2 text-xs font-medium text-white"
            >
              Next <ArrowRight class="w-3.5 h-3.5" />
            </button>
            <button
              v-else
              type="button"
              @click="saveRule"
              class="flex items-center gap-1 rounded-xl bg-emerald-600 hover:bg-emerald-500 px-4 py-2 text-xs font-medium text-white"
            >
              <Check class="w-3.5 h-3.5" /> {{ editingId !== null ? 'Save Rule' : 'Create Rule' }}
            </button>
          </div>
        </div>
      </template>
    </BaseModal>

    <!-- Rule Cards -->
    <TransitionGroup name="list" tag="div" class="space-y-3">
      <div v-for="r in rules" :key="r.id" class="rounded-2xl border border-white/[0.07] bg-slate-900/60 hover:bg-slate-900/85 hover:border-white/15 backdrop-blur-sm p-4 flex flex-wrap items-center justify-between gap-4 transition-all">
        <div class="min-w-0 space-y-1.5">
          <div class="flex items-center gap-2.5 flex-wrap">
            <component :is="triggerMeta(r.trigger_type).icon" class="w-4 h-4 shrink-0" :class="triggerMeta(r.trigger_type).color" />
            <span class="font-semibold text-white">{{ r.name }}</span>
            <span class="text-[11px] px-2 py-0.5 rounded-md bg-indigo-500/15 border border-indigo-500/30 text-indigo-300 font-medium">
              {{ triggerMeta(r.trigger_type).label }}
            </span>
            <span class="text-xs text-slate-500">cooldown {{ r.cooldown_sec }}s</span>
          </div>
          <div v-if="r.description" class="text-xs text-slate-400">{{ r.description }}</div>
          <div class="flex flex-wrap gap-1.5 pt-0.5">
            <span
              v-for="(lbl, i) in summarizeActions(r.actions_json)"
              :key="i"
              class="text-[11px] rounded-md bg-white/5 border border-white/10 px-2 py-0.5 text-slate-300"
            >
              {{ lbl }}
            </span>
          </div>
        </div>
        <div class="flex items-center gap-2 shrink-0">
          <button @click="testRule(r)" class="p-2 rounded-xl border border-white/10 text-amber-300 hover:bg-amber-500/15 transition-colors" title="Test Fire">
            <Play class="w-3.5 h-3.5" />
          </button>
          <button @click="openEdit(r)" class="p-2 rounded-xl border border-white/10 text-slate-300 hover:bg-white/10 transition-colors" title="Edit Rule">
            <Pencil class="w-3.5 h-3.5" />
          </button>
          <button
            @click="toggleRule(r)"
            class="rounded-xl px-3 py-1.5 text-xs font-medium transition-all active:scale-[0.98]"
            :class="r.enabled ? 'bg-emerald-500/20 text-emerald-300 border border-emerald-500/30' : 'bg-white/5 text-slate-400 border border-white/10'"
          >
            {{ r.enabled ? 'Enabled' : 'Disabled' }}
          </button>
          <button @click="deleteRule(r.id)" class="p-2 rounded-xl border border-white/10 text-rose-400 hover:bg-rose-500/15 transition-colors" title="Delete Rule">
            <Trash2 class="w-3.5 h-3.5" />
          </button>
        </div>
      </div>
    </TransitionGroup>

    <TowerLightModal :open="showTowerModal" @close="showTowerModal = false" />
  </div>
</template>
