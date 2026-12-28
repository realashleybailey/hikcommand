<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { CloudUpload, Download, Eye, EyeOff, Grid, GripVertical, Layers, Lock, Plus, RefreshCw, Save, Search, Trash2, Upload, Volume2, VolumeX } from 'lucide-vue-next'
import { api } from '../lib/api'
import { cloneValue, useCacheStore } from '../stores/cache'
import { useToastStore } from '../stores/toast'

const toast = useToastStore()
const cache = useCacheStore()
const state = ref<any>({ online: false, windows: [], statuses: {}, audio_outputs: [], sources: [], scenes: [], video_outputs: [] })
const selectedWinId = ref<string | null>(null)
const selectedSubId = ref<number>(1)
const selectedScene = ref<number>(1)

const canvasRef = ref<HTMLElement | null>(null)
const dragOverTarget = ref<string | null>(null)
const editForm = ref<any>(null)
const newForm = ref({ x: 0, y: 0, width: 1920, height: 1920, streaming_channel_id: 1, window_mode: 1 })
const clickedEmpty = ref<{ x: number; y: number; width: number; height: number; outputName: string } | null>(null)
const snapGuide = ref<{ x: number | null; y: number | null }>({ x: null, y: null })
const outputGrid = ref<{ cols: number; rows: number }>({ cols: 2, rows: 1 })
const arrangeCanvasRef = ref<HTMLElement | null>(null)
const dragOutState = ref<{ out: any; startX: number; startY: number; origX: number; origY: number } | null>(null)

const wallWidth = computed(() => {
  const outs = (state.value.video_outputs || []).filter((o: any) => o.mapped)
  const maxRight = outs.reduce((acc: number, o: any) => Math.max(acc, (o.x || 0) + (o.width || 1920)), 3840)
  return Math.max(3840, maxRight)
})

const wallHeight = computed(() => {
  const outs = (state.value.video_outputs || []).filter((o: any) => o.mapped)
  const maxBottom = outs.reduce((acc: number, o: any) => Math.max(acc, (o.y || 0) + (o.height || 1920)), 1920)
  return Math.max(1920, maxBottom)
})

// Physical HDMI outputs are 16:9 (1920x1080) while Hikvision's virtual wall grid uses 1920x1920 per output
const visualHeight = computed(() => wallHeight.value * (9 / 16))

// Pointer move / resize state
const interaction = ref<{
  mode: 'move' | 'resize'
  win: any
  startX: number
  startY: number
  origX: number
  origY: number
  origW: number
  origH: number
} | null>(null)

const sourceMap = computed(() => {
  const m: Record<string, any> = {}
  for (const s of state.value.sources || []) {
    m[`${s.signalMode}:${s.id}`] = s
  }
  return m
})

const visibleWindows = computed(() =>
  (state.value.windows || []).filter((w: any) => !(w.sub_windows || []).some((s: any) => String(s.streamingChannelID) === '39')),
)

const sourceSearch = ref('')
const livePreview = ref(localStorage.getItem('hikcommand:videowall:livePreview') === '1')
let previewWs: WebSocket | null = null
let previewReconnectTimer: number | null = null
const cellCanvases = new Map<string, { chId: string; el: HTMLCanvasElement }>()

const activePreviewChannels = computed(() => {
  const set = new Set<string>()
  for (const w of visibleWindows.value) {
    for (const sw of w.sub_windows || []) {
      if (sw.signalMode === 'stream id' && sw.streamingChannelID) {
        set.add(String(sw.streamingChannelID))
      }
    }
  }
  return Array.from(set)
})

function setCellCanvas(winId: string, idx: number, sw: any, el: any) {
  const key = `${winId}:${idx}`
  if (el && livePreview.value && sw?.signalMode === 'stream id' && sw?.streamingChannelID) {
    cellCanvases.set(key, { chId: String(sw.streamingChannelID), el: el as HTMLCanvasElement })
  } else {
    cellCanvases.delete(key)
  }
}

function sendPreviewChannels() {
  if (previewWs && previewWs.readyState === WebSocket.OPEN) {
    previewWs.send(JSON.stringify({ channels: activePreviewChannels.value }))
  }
}

function startPreviewWs() {
  if (previewWs || !livePreview.value) return
  const proto = location.protocol === 'https:' ? 'wss:' : 'ws:'
  const ws = new WebSocket(`${proto}//${location.host}/api/decoder/ws/preview`)
  ws.binaryType = 'arraybuffer'
  previewWs = ws
  ws.onopen = () => sendPreviewChannels()
  ws.onmessage = async (ev) => {
    if (!(ev.data instanceof ArrayBuffer) || ev.data.byteLength < 3) return
    const bytes = new Uint8Array(ev.data)
    const chLen = bytes[0]
    if (ev.data.byteLength <= 1 + chLen) return
    const chId = new TextDecoder().decode(bytes.subarray(1, 1 + chLen))
    const blob = new Blob([bytes.subarray(1 + chLen)], { type: 'image/jpeg' })
    let bitmap: ImageBitmap | null = null
    try {
      bitmap = await createImageBitmap(blob)
      for (const entry of cellCanvases.values()) {
        if (entry.chId !== chId) continue
        const canvas = entry.el
        const dw = canvas.clientWidth || 320
        const dh = canvas.clientHeight || 180
        if (canvas.width !== dw || canvas.height !== dh) {
          canvas.width = dw
          canvas.height = dh
        }
        const ctx = canvas.getContext('2d')
        if (!ctx) continue
        // object-cover scaling
        const scale = Math.max(dw / bitmap.width, dh / bitmap.height)
        const sw = dw / scale
        const sh = dh / scale
        const sx = (bitmap.width - sw) / 2
        const sy = (bitmap.height - sh) / 2
        ctx.drawImage(bitmap, sx, sy, sw, sh, 0, 0, dw, dh)
      }
    } catch {
      // ignore decode error
    } finally {
      bitmap?.close()
    }
  }
  ws.onclose = () => {
    if (previewWs === ws) previewWs = null
    if (livePreview.value) {
      previewReconnectTimer = window.setTimeout(() => {
        previewReconnectTimer = null
        startPreviewWs()
      }, 1500)
    }
  }
}

function stopPreviewWs() {
  if (previewReconnectTimer !== null) {
    clearTimeout(previewReconnectTimer)
    previewReconnectTimer = null
  }
  if (previewWs) {
    const ws = previewWs
    previewWs = null
    ws.close()
  }
  cellCanvases.clear()
}

watch(livePreview, (val) => {
  localStorage.setItem('hikcommand:videowall:livePreview', val ? '1' : '0')
  if (val) startPreviewWs()
  else stopPreviewWs()
})

watch(activePreviewChannels, () => {
  if (livePreview.value) sendPreviewChannels()
})

function subWinFor(w: any, idx: number) {
  return (w.sub_windows || []).find((s: any) => Number(s.id) === idx)
}

function hasLiveCanvas(sw: any): boolean {
  return Boolean(livePreview.value && sw && sw.signalMode === 'stream id' && sw.streamingChannelID)
}
const visibleSources = computed(() =>
  (state.value.sources || []).filter((s: any) => !(s.signalMode === 'stream id' && String(s.id) === '39')),
)
const filteredSources = computed(() => {
  const q = sourceSearch.value.trim().toLowerCase()
  if (!q) return visibleSources.value
  return visibleSources.value.filter(
    (s: any) =>
      String(s.name || '').toLowerCase().includes(q) ||
      String(s.group || '').toLowerCase().includes(q) ||
      String(s.id || '').includes(q),
  )
})

const selectedWindow = computed(() => (state.value.windows || []).find((w: any) => w.id === selectedWinId.value) || null)

const activeFeedTargets = computed(() => {
  const list: { key: string; winId: string; subId: number; label: string }[] = []
  for (const w of state.value.windows || []) {
    const mode = Number(w.window_mode || 1)
    for (let idx = 1; idx <= mode; idx++) {
      const sw = (w.sub_windows || []).find((s: any) => Number(s.id) === idx)
      list.push({
        key: `${w.id}:${idx}`,
        winId: String(w.id),
        subId: idx,
        label: `Win ${w.id} #${idx} — ${sourceLabel(sw)}`,
      })
    }
  }
  return list
})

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

function isProtectedWindow(w: any): boolean {
  const hasAnnounce = (w.sub_windows || []).some((s: any) => String(s.streamingChannelID) === '39')
  const hasAudio = (state.value.audio_outputs || []).some((a: any) => a.enabled && String(a.windowID) === String(w.id))
  return hasAnnounce || hasAudio
}

function applyState(data: any) {
  state.value = data
  const mapped = (state.value.video_outputs || []).filter((o: any) => o.mapped)
  const maxCol = mapped.reduce((acc: number, o: any) => Math.max(acc, Math.ceil(((o.x || 0) + (o.width || 1920)) / 1920)), 2)
  const maxRow = mapped.reduce((acc: number, o: any) => Math.max(acc, Math.ceil(((o.y || 0) + (o.height || 1920)) / 1920)), 1)
  outputGrid.value.cols = Math.max(outputGrid.value.cols, maxCol)
  outputGrid.value.rows = Math.max(outputGrid.value.rows, maxRow)
  if (!selectedWinId.value && state.value.windows?.length) {
    selectWindow(state.value.windows[0], 1)
  } else if (selectedWindow.value) {
    syncEditForm(selectedWindow.value)
  }
}

async function load(force = false) {
  try {
    await cache.swr(
      'decoder:state',
      () => api(force ? '/api/decoder/state?force=1' : '/api/decoder/state'),
      {
        ttlMs: 1500,
        force,
        onData: (data) => applyState(data),
      },
    )
  } catch (e: any) {
    toast.error(e.message)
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

async function quickChangeGrid(w: any, newMode: number) {
  selectWindow(w, 1)
  if (!editForm.value) return
  editForm.value.window_mode = newMode
  await applyWindowEdit()
}

async function applyWindowEdit() {
  if (!editForm.value) return
  const snapshot = cloneValue(state.value)
  const mode = Number(editForm.value.window_mode)
  const nextSubs = editForm.value.sub_windows.slice(0, mode)
  const winId = editForm.value.id
  const target = (state.value.windows || []).find((w: any) => w.id === winId)
  if (target) {
    target.x = editForm.value.x
    target.y = editForm.value.y
    target.width = editForm.value.width
    target.height = editForm.value.height
    target.window_mode = mode
    target.sub_windows = cloneValue(nextSubs)
    cache.set('decoder:state', state.value)
  }
  try {
    await api(`/api/decoder/windows/${winId}`, {
      method: 'PUT',
      body: JSON.stringify({
        x: editForm.value.x,
        y: editForm.value.y,
        width: editForm.value.width,
        height: editForm.value.height,
        window_mode: mode,
        sub_windows: nextSubs,
      }),
    })
    toast.success(`Updated window ${winId}`)
    await load(true)
  } catch (e: any) {
    applyState(snapshot)
    cache.set('decoder:state', snapshot)
    toast.error(e.message)
  }
}

// --- Drag & Drop: Sources onto Sub-windows or Empty Canvas ---
function onDragSource(e: DragEvent, src: any) {
  if (!e.dataTransfer) return
  e.dataTransfer.effectAllowed = 'copy'
  e.dataTransfer.setData('application/hik-source', JSON.stringify(src))
}

function onDragSubWindow(e: DragEvent, w: any, idx: number) {
  if (!e.dataTransfer) return
  const sw = (w.sub_windows || []).find((s: any) => Number(s.id) === idx)
  if (!sw) return
  e.dataTransfer.effectAllowed = 'move'
  e.dataTransfer.setData('application/hik-sub', JSON.stringify({ winId: w.id, subId: idx, sw }))
}

async function onDropOnCell(e: DragEvent, w: any, idx: number) {
  e.preventDefault()
  e.stopPropagation()
  dragOverTarget.value = null
  const rawSrc = e.dataTransfer?.getData('application/hik-source')
  const rawSub = e.dataTransfer?.getData('application/hik-sub')

  selectWindow(w, idx)
  if (!editForm.value) return

  if (rawSrc) {
    const src = JSON.parse(rawSrc)
    setSubSource(idx - 1, `${src.signalMode}:${src.id}`)
    await applyWindowEdit()
    toast.success(`Assigned ${src.name} to Win ${w.id} #${idx}`)
  } else if (rawSub) {
    const { sw } = JSON.parse(rawSub)
    const val = sw.signalMode === 'video input' ? `video input:${sw.videoInputChannelID}` : `stream id:${sw.streamingChannelID}`
    if (val) {
      setSubSource(idx - 1, val)
      await applyWindowEdit()
      toast.success(`Copied feed to Win ${w.id} #${idx}`)
    }
  }
}

async function onDropOnCanvas(e: DragEvent) {
  e.preventDefault()
  dragOverTarget.value = null
  const rawSrc = e.dataTransfer?.getData('application/hik-source')
  if (!rawSrc || !canvasRef.value) return
  const src = JSON.parse(rawSrc)
  const rect = canvasRef.value.getBoundingClientRect()
  const relX = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width))
  const relY = Math.max(0, Math.min(1, (e.clientY - rect.top) / rect.height))
  const snapX = Math.round((relX * wallWidth.value) / 20) * 20
  const snapY = Math.round((relY * wallHeight.value) / 20) * 20
  const x = Math.min(wallWidth.value - 960, Math.max(0, snapX))
  const y = Math.min(wallHeight.value - 960, Math.max(0, snapY))

  const snapshot = cloneValue(state.value)
  const tempId = `pending-${Date.now()}`
  state.value.windows = [
    ...(state.value.windows || []),
    {
      id: tempId,
      x,
      y,
      width: 960,
      height: 960,
      window_mode: 1,
      sub_windows: [{
        id: 1,
        signalMode: src.signalMode,
        streamingChannelID: src.signalMode === 'stream id' ? String(src.id) : '',
        videoInputChannelID: src.signalMode === 'video input' ? String(src.id) : '',
      }],
    },
  ]
  cache.set('decoder:state', state.value)

  try {
    const res = await api<{ id: string }>('/api/decoder/windows', {
      method: 'POST',
      body: JSON.stringify({
        x, y, width: 960, height: 960,
        signal_mode: src.signalMode,
        streaming_channel_id: src.signalMode === 'stream id' ? Number(src.id) : 0,
        video_input_channel_id: src.signalMode === 'video input' ? Number(src.id) : 0,
        window_mode: 1,
      }),
    })
    const tmp = (state.value.windows || []).find((w: any) => w.id === tempId)
    if (tmp) tmp.id = res.id
    toast.success(`Opened ${src.name} in window ${res.id}`)
    await load(true)
  } catch (err: any) {
    applyState(snapshot)
    cache.set('decoder:state', snapshot)
    toast.error(err.message)
  }
}

async function saveOutputsMapping() {
  const snapshot = cloneValue(state.value)
  cache.set('decoder:state', state.value)
  try {
    await api('/api/decoder/outputs', { method: 'PUT', body: JSON.stringify(state.value.video_outputs) })
    toast.success('Saved physical output mapping to VideoWall1')
    await load(true)
  } catch (err: any) {
    applyState(snapshot)
    cache.set('decoder:state', snapshot)
    toast.error(err.message)
  }
}

function onDragOutput(e: DragEvent, out: any) {
  if (!e.dataTransfer) return
  e.dataTransfer.effectAllowed = 'move'
  e.dataTransfer.setData('application/hik-output', String(out.id))
}

function outputAtGridCell(col: number, row: number) {
  const gx = col * 1920
  const gy = row * 1920
  return (state.value.video_outputs || []).find((o: any) => o.mapped && o.x === gx && o.y === gy) || null
}

function onDropOutputOnGrid(e: DragEvent, col: number, row: number) {
  e.preventDefault()
  const outId = e.dataTransfer?.getData('application/hik-output')
  if (!outId) return
  const dragged = (state.value.video_outputs || []).find((o: any) => String(o.id) === outId)
  if (!dragged) return
  const gx = col * 1920
  const gy = row * 1920
  const occupant = outputAtGridCell(col, row)
  if (occupant && occupant.id !== dragged.id) {
    if (dragged.mapped) {
      occupant.x = dragged.x
      occupant.y = dragged.y
    } else {
      occupant.mapped = false
    }
  }
  dragged.mapped = true
  dragged.x = gx
  dragged.y = gy
  dragged.width = 1920
  dragged.height = 1920
}

function startDragArrangeOutput(e: MouseEvent, out: any) {
  if (e.button !== 0 || !out.mapped) return
  dragOutState.value = {
    out,
    startX: e.clientX,
    startY: e.clientY,
    origX: Number(out.x || 0),
    origY: Number(out.y || 0),
  }
}

function onArrangeMove(e: MouseEvent) {
  if (!dragOutState.value || !arrangeCanvasRef.value) return
  const rect = arrangeCanvasRef.value.getBoundingClientRect()
  const maxArrangeW = Math.max(7680, wallWidth.value + 1920)
  const maxArrangeH = Math.max(3840, wallHeight.value + 1920)
  const dx = ((e.clientX - dragOutState.value.startX) / rect.width) * maxArrangeW
  const dy = ((e.clientY - dragOutState.value.startY) / rect.height) * maxArrangeH
  const o = dragOutState.value.out

  let nx = Math.max(0, Math.round((dragOutState.value.origX + dx) / 40) * 40)
  let ny = Math.max(0, Math.round((dragOutState.value.origY + dy) / 40) * 40)

  // Magnetic snap to other mapped outputs (Windows Display Settings style)
  for (const other of (state.value.video_outputs || []).filter((x: any) => x.mapped && x.id !== o.id)) {
    const oRight = other.x + other.width
    const oBot = other.y + other.height
    if (Math.abs(nx - oRight) < 150) nx = oRight
    else if (Math.abs(nx + o.width - other.x) < 150) nx = Math.max(0, other.x - o.width)
    else if (Math.abs(nx - other.x) < 150) nx = other.x

    if (Math.abs(ny - oBot) < 150) ny = oBot
    else if (Math.abs(ny + o.height - other.y) < 150) ny = Math.max(0, other.y - o.height)
    else if (Math.abs(ny - other.y) < 150) ny = other.y
  }
  o.x = nx
  o.y = ny
}

function onArrangeUp() {
  dragOutState.value = null
}

function onToggleOutputMapped(o: any) {
  if (o.mapped) {
    const others = (state.value.video_outputs || []).filter((x: any) => x.mapped && x.id !== o.id)
    const overlaps = others.some((x: any) => x.x === o.x && x.y === o.y)
    if (overlaps) {
      const maxRight = others.reduce((acc: number, x: any) => Math.max(acc, (x.x || 0) + (x.width || 1920)), 0)
      o.x = maxRight
      o.y = 0
      o.width = 1920
      o.height = 1920
    }
  }
}

// --- Pointer Drag-to-Move & Resize ---
function startMove(e: MouseEvent, w: any) {
  if (e.button !== 0) return
  selectWindow(w, selectedSubId.value)
  interaction.value = {
    mode: 'move',
    win: w,
    startX: e.clientX,
    startY: e.clientY,
    origX: Number(w.x),
    origY: Number(w.y),
    origW: Number(w.width),
    origH: Number(w.height),
  }
}

function startResize(e: MouseEvent, w: any) {
  if (e.button !== 0) return
  selectWindow(w, selectedSubId.value)
  interaction.value = {
    mode: 'resize',
    win: w,
    startX: e.clientX,
    startY: e.clientY,
    origX: Number(w.x),
    origY: Number(w.y),
    origW: Number(w.width),
    origH: Number(w.height),
  }
}

function getSnapTargets(excludeWinId: string) {
  const xs = new Set<number>([0, wallWidth.value])
  const ys = new Set<number>([0, wallHeight.value])
  for (const o of (state.value.video_outputs || []).filter((x: any) => x.mapped)) {
    xs.add(o.x)
    xs.add(o.x + o.width / 2)
    xs.add(o.x + o.width)
    ys.add(o.y)
    ys.add(o.y + o.height / 2)
    ys.add(o.y + o.height)
  }
  for (const w of state.value.windows || []) {
    if (w.id === excludeWinId) continue
    xs.add(w.x)
    xs.add(w.x + w.width)
    ys.add(w.y)
    ys.add(w.y + w.height)
  }
  return { xs: [...xs], ys: [...ys] }
}

function snapCoord(val: number, targets: number[], threshold = 70): { val: number; snapped: number | null } {
  for (const t of targets) {
    if (Math.abs(val - t) <= threshold) return { val: Math.round(t), snapped: Math.round(t) }
  }
  return { val: Math.round(val / 20) * 20, snapped: null }
}

function onPointerMove(e: MouseEvent) {
  if (!interaction.value || !canvasRef.value) return
  const rect = canvasRef.value.getBoundingClientRect()
  const dx = ((e.clientX - interaction.value.startX) / rect.width) * wallWidth.value
  const dy = ((e.clientY - interaction.value.startY) / rect.height) * wallHeight.value
  const w = interaction.value.win
  const { xs, ys } = getSnapTargets(w.id)

  if (interaction.value.mode === 'move') {
    const rawX = Math.max(0, Math.min(wallWidth.value - w.width, interaction.value.origX + dx))
    const rawY = Math.max(0, Math.min(wallHeight.value - w.height, interaction.value.origY + dy))
    const sx = snapCoord(rawX, xs)
    const sxRight = snapCoord(rawX + w.width, xs)
    const sy = snapCoord(rawY, ys)
    const syBot = snapCoord(rawY + w.height, ys)

    w.x = sx.snapped !== null ? sx.val : (sxRight.snapped !== null ? sxRight.val - w.width : sx.val)
    w.y = sy.snapped !== null ? sy.val : (syBot.snapped !== null ? syBot.val - w.height : sy.val)
    snapGuide.value = { x: sx.snapped ?? sxRight.snapped, y: sy.snapped ?? syBot.snapped }
  } else {
    const rawW = Math.max(288, Math.min(wallWidth.value - w.x, interaction.value.origW + dx))
    const rawH = Math.max(288, Math.min(wallHeight.value - w.y, interaction.value.origH + dy))
    const sxEnd = snapCoord(w.x + rawW, xs)
    const syEnd = snapCoord(w.y + rawH, ys)
    w.width = Math.max(288, sxEnd.val - w.x)
    w.height = Math.max(288, syEnd.val - w.y)
    snapGuide.value = { x: sxEnd.snapped, y: syEnd.snapped }
  }
  if (editForm.value && editForm.value.id === w.id) {
    editForm.value.x = w.x
    editForm.value.y = w.y
    editForm.value.width = w.width
    editForm.value.height = w.height
  }
}

async function onPointerUp() {
  if (!interaction.value) return
  const cur = interaction.value
  interaction.value = null
  snapGuide.value = { x: null, y: null }
  if (cur.win.x !== cur.origX || cur.win.y !== cur.origY || cur.win.width !== cur.origW || cur.win.height !== cur.origH) {
    await applyWindowEdit()
  }
}

function onClickEmptyCanvas(e: MouseEvent) {
  if (!canvasRef.value) return
  const rect = canvasRef.value.getBoundingClientRect()
  const clickX = ((e.clientX - rect.left) / rect.width) * wallWidth.value
  const clickY = ((e.clientY - rect.top) / rect.height) * wallHeight.value
  const outs = (state.value.video_outputs || []).filter((o: any) => o.mapped)
  const hit = outs.find((o: any) => clickX >= o.x && clickX <= o.x + o.width && clickY >= o.y && clickY <= o.y + o.height)
  const target = hit
    ? { x: hit.x, y: hit.y, width: hit.width, height: hit.height, outputName: hit.name }
    : { x: Math.floor(clickX / 1920) * 1920, y: Math.floor(clickY / 1920) * 1920, width: 1920, height: 1920, outputName: 'Wall Region' }
  clickedEmpty.value = target
  Object.assign(newForm.value, { x: target.x, y: target.y, width: target.width, height: target.height })
}

async function createGridInRegion(mode: number) {
  if (!clickedEmpty.value) return
  newForm.value.window_mode = mode
  await addWindow()
  clickedEmpty.value = null
}

async function addWindow() {
  const snapshot = cloneValue(state.value)
  const tempId = `pending-${Date.now()}`
  const mode = Number(newForm.value.window_mode || 1)
  const subs = Array.from({ length: mode }, (_, i) => ({
    id: i + 1,
    signalMode: 'stream id',
    streamingChannelID: i === 0 ? String(newForm.value.streaming_channel_id || '') : '',
    videoInputChannelID: '',
  }))
  state.value.windows = [
    ...(state.value.windows || []),
    {
      id: tempId,
      x: newForm.value.x,
      y: newForm.value.y,
      width: newForm.value.width,
      height: newForm.value.height,
      window_mode: mode,
      sub_windows: subs,
    },
  ]
  cache.set('decoder:state', state.value)
  try {
    const res = await api<{ id: string }>('/api/decoder/windows', { method: 'POST', body: JSON.stringify(newForm.value) })
    const tmp = (state.value.windows || []).find((w: any) => w.id === tempId)
    if (tmp) tmp.id = res.id
    toast.success(`Opened window ${res.id}`)
    await load(true)
  } catch (e: any) {
    applyState(snapshot)
    cache.set('decoder:state', snapshot)
    toast.error(e.message)
  }
}

async function quickOpenSource(src: any, x: number) {
  const snapshot = cloneValue(state.value)
  const tempId = `pending-${Date.now()}`
  const isStream = src.signalMode === 'stream id'
  state.value.windows = [
    ...(state.value.windows || []),
    {
      id: tempId,
      x,
      y: 0,
      width: 1920,
      height: 1920,
      window_mode: 1,
      sub_windows: [{
        id: 1,
        signalMode: src.signalMode,
        streamingChannelID: isStream ? String(src.id) : '',
        videoInputChannelID: isStream ? '' : String(src.id),
      }],
    },
  ]
  cache.set('decoder:state', state.value)
  try {
    const res = await api<{ id: string }>('/api/decoder/windows', {
      method: 'POST',
      body: JSON.stringify({
        x,
        y: 0,
        width: 1920,
        height: 1920,
        signal_mode: src.signalMode,
        streaming_channel_id: isStream ? Number(src.id) : 0,
        video_input_channel_id: isStream ? 0 : Number(src.id),
        window_mode: 1,
      }),
    })
    const tmp = (state.value.windows || []).find((w: any) => w.id === tempId)
    if (tmp) tmp.id = res.id
    toast.success(`Opened ${src.name} in window ${res.id}`)
    await load(true)
  } catch (e: any) {
    applyState(snapshot)
    cache.set('decoder:state', snapshot)
    toast.error(e.message)
  }
}

async function removeWindow(id: string) {
  const snapshot = cloneValue(state.value)
  state.value.windows = (state.value.windows || []).filter((w: any) => w.id !== id)
  if (selectedWinId.value === id) selectedWinId.value = null
  cache.set('decoder:state', state.value)
  try {
    await api(`/api/decoder/windows/${id}`, { method: 'DELETE' })
    toast.success(`Closed window ${id}`)
    await load(true)
  } catch (e: any) {
    applyState(snapshot)
    cache.set('decoder:state', snapshot)
    toast.error(e.message)
  }
}

async function onSelectAudioTarget(out: any, targetKey: string) {
  const snapshot = cloneValue(state.value)
  if (!targetKey) {
    out.enabled = false
  } else {
    const [winId, subStr] = targetKey.split(':')
    out.enabled = true
    out.windowID = winId
    out.subWinID = subStr
  }
  cache.set('decoder:state', state.value)
  try {
    if (!targetKey) {
      await api(`/api/decoder/audio/${out.id}`, {
        method: 'PUT',
        body: JSON.stringify({
          enabled: false,
          wall_id: 1,
          window_id: String(out.windowID || '0'),
          sub_win_id: Number(out.subWinID || 1),
        }),
      })
      toast.success(`Muted ${out.channelName}`)
    } else {
      const [winId, subStr] = targetKey.split(':')
      await api(`/api/decoder/audio/${out.id}`, {
        method: 'PUT',
        body: JSON.stringify({
          enabled: true,
          wall_id: 1,
          window_id: winId,
          sub_win_id: Number(subStr),
        }),
      })
      toast.success(`Routed Win ${winId} #${subStr} audio to ${out.channelName}`)
    }
    await load(true)
  } catch (e: any) {
    applyState(snapshot)
    cache.set('decoder:state', snapshot)
    toast.error(`${out.channelName}: ${e.message}`)
  }
}

async function bindAudioToSelected(out: any, enable: boolean) {
  const snapshot = cloneValue(state.value)
  const wid = selectedWinId.value || out.windowID || '0'
  const sub = selectedSubId.value || Number(out.subWinID || 1)
  out.enabled = enable
  if (enable) {
    out.windowID = wid
    out.subWinID = String(sub)
  }
  cache.set('decoder:state', state.value)
  try {
    await api(`/api/decoder/audio/${out.id}`, {
      method: 'PUT',
      body: JSON.stringify({
        enabled: enable,
        wall_id: 1,
        window_id: enable ? wid : (out.windowID || wid),
        sub_win_id: enable ? sub : Number(out.subWinID || sub),
      }),
    })
    toast.success(enable ? `Bound ${out.channelName} to Win ${wid} Sub #${sub}` : `Muted ${out.channelName}`)
    await load(true)
  } catch (e: any) {
    applyState(snapshot)
    cache.set('decoder:state', snapshot)
    toast.error(e.message)
  }
}

async function saveScene() {
  try {
    await api(`/api/decoder/scenes/${selectedScene.value}/save`, { method: 'POST' })
    toast.success(`Saved scene ${selectedScene.value}`)
  } catch (e: any) {
    toast.error(e.message)
  }
}

async function loadScene() {
  try {
    await api(`/api/decoder/scenes/${selectedScene.value}/load`, { method: 'POST' })
    toast.success(`Loaded scene ${selectedScene.value}`)
    await load()
  } catch (e: any) {
    toast.error(e.message)
  }
}

async function syncStreamsToDecoder() {
  try {
    const res = await api<any>('/api/decoder/sync-streams', { method: 'POST' })
    toast.success(`Synced streams: ${res.created.length} created, ${res.updated.length} updated, ${res.unchanged.length} ok`)
    await load()
  } catch (e: any) {
    toast.error(e.message)
  }
}

async function saveSnapshot() {
  try {
    const res = await api<any>('/api/decoder/snapshot', { method: 'POST' })
    toast.success(`Saved decoder snapshot (${res.windows} windows, ${res.outputs} outputs)`)
  } catch (e: any) {
    toast.error(e.message)
  }
}

async function restoreSnapshot() {
  try {
    const res = await api<any>('/api/decoder/restore', { method: 'POST' })
    toast.success(`Synced snapshot to decoder (${res.restored_windows} windows restored)`)
    await load()
  } catch (e: any) {
    toast.error(e.message)
  }
}

onMounted(() => {
  load()
  if (livePreview.value) startPreviewWs()
  window.addEventListener('mousemove', onPointerMove)
  window.addEventListener('mouseup', onPointerUp)
  window.addEventListener('mousemove', onArrangeMove)
  window.addEventListener('mouseup', onArrangeUp)
})

onUnmounted(() => {
  stopPreviewWs()
  window.removeEventListener('mousemove', onPointerMove)
  window.removeEventListener('mouseup', onPointerUp)
  window.removeEventListener('mousemove', onArrangeMove)
  window.removeEventListener('mouseup', onArrangeUp)
})
</script>

<template>
  <div class="space-y-6">
    <div class="flex flex-wrap items-center justify-between gap-4">
      <div>
        <h1 class="text-2xl font-semibold text-white">Video Wall Studio</h1>
        <p class="text-sm text-slate-400">Drag feeds onto cells, drag window headers to move, drag bottom-right corner to resize</p>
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
        <button @click="syncStreamsToDecoder" class="flex items-center gap-1.5 rounded-lg border border-indigo-500/40 bg-indigo-500/15 hover:bg-indigo-500/25 px-3 py-2 text-xs font-medium text-indigo-200" title="Push all HikCommand RTSP streams to decoder">
          <CloudUpload class="w-3.5 h-3.5" /> Sync Streams
        </button>
        <button @click="saveSnapshot" class="flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800 hover:bg-slate-700 px-3 py-2 text-xs font-medium text-slate-200" title="Backup current decoder config to HikCommand">
          <Download class="w-3.5 h-3.5" /> Backup
        </button>
        <button @click="restoreSnapshot" class="flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800 hover:bg-slate-700 px-3 py-2 text-xs font-medium text-slate-200" title="Push saved backup config to decoder">
          <Upload class="w-3.5 h-3.5" /> Restore
        </button>
        <button
          @click="livePreview = !livePreview"
          class="flex items-center gap-1.5 rounded-lg border px-3 py-2 text-xs font-medium transition-colors"
          :class="livePreview ? 'border-emerald-500/50 bg-emerald-500/15 text-emerald-200 hover:bg-emerald-500/25' : 'border-slate-700 bg-slate-800 text-slate-300 hover:bg-slate-700'"
          title="Toggle live feed preview inside grid cells"
        >
          <Eye v-if="livePreview" class="w-3.5 h-3.5" />
          <EyeOff v-else class="w-3.5 h-3.5" />
          Live Preview
        </button>
        <button @click="load(true)" class="p-2 rounded-lg border border-slate-700 bg-slate-800 hover:bg-slate-700 text-slate-300" title="Refresh">
          <RefreshCw class="w-4 h-4" />
        </button>
      </div>
    </div>

    <!-- Unified Side-by-Side Video Wall Canvas & Draggable Signal Sources -->
    <div class="rounded-2xl border border-slate-800/90 bg-slate-900/70 backdrop-blur-sm shadow-xl overflow-hidden flex flex-col lg:flex-row lg:h-[calc(100vh-10.5rem)] lg:min-h-[440px] lg:max-h-[780px]">
      <!-- Left Stage: Interactive Wall Canvas -->
      <div class="flex-1 min-w-0 min-h-0 p-3.5 lg:p-4 flex flex-col gap-2.5">
        <div class="flex-1 min-h-0 flex items-center justify-center">
          <div
            ref="canvasRef"
            @click="onClickEmptyCanvas"
            @dragover.prevent
            @drop="onDropOnCanvas"
            class="relative max-w-full max-h-full bg-slate-950/90 border border-slate-800/90 rounded-xl overflow-hidden select-none shadow-inner"
            :style="{
              aspectRatio: `${wallWidth} / ${visualHeight}`,
              height: wallWidth <= visualHeight ? '100%' : 'auto',
              width: wallWidth > visualHeight ? '100%' : 'auto',
            }"
          >
        <!-- Magnetic Snap Guides -->
        <div v-if="snapGuide.x !== null" class="absolute inset-y-0 w-px bg-emerald-400/80 z-50 pointer-events-none" :style="{ left: `${(snapGuide.x / wallWidth) * 100}%` }" />
        <div v-if="snapGuide.y !== null" class="absolute inset-x-0 h-px bg-emerald-400/80 z-50 pointer-events-none" :style="{ top: `${(snapGuide.y / wallHeight) * 100}%` }" />
        <!-- Mapped Physical Output Outlines -->
        <div
          v-for="out in (state.video_outputs || []).filter((o: any) => o.mapped)"
          :key="`out-${out.id}`"
          class="absolute border border-dashed border-slate-700/80 pointer-events-none flex items-end justify-end p-1.5"
          :style="{
            left: `${(out.x / wallWidth) * 100}%`,
            top: `${(out.y / wallHeight) * 100}%`,
            width: `${(out.width / wallWidth) * 100}%`,
            height: `${(out.height / wallHeight) * 100}%`,
          }"
        >
          <span class="text-[10px] font-mono text-slate-600">{{ out.name }}</span>
        </div>
        <div
          v-for="w in visibleWindows"
          :key="w.id"
          class="absolute rounded overflow-hidden border transition-colors"
          :class="selectedWinId === w.id ? 'border-indigo-400 ring-1 ring-indigo-400/50' : 'border-slate-600/80'"
          :style="{
            left: `${(w.x / wallWidth) * 100}%`,
            top: `${(w.y / wallHeight) * 100}%`,
            width: `${(w.width / wallWidth) * 100}%`,
            height: `${(w.height / wallHeight) * 100}%`,
            zIndex: (w.layer_idx || 1) % 100,
          }"
        >
          <!-- Draggable Window Header Bar -->
          <div
            @mousedown="startMove($event, w)"
            @click.stop="selectWindow(w, 1)"
            class="h-6 bg-slate-900/95 border-b border-slate-700/80 px-2 flex items-center justify-between gap-1 text-[11px] cursor-grab active:cursor-grabbing"
          >
            <span class="font-medium text-indigo-200 truncate">Win {{ w.id }}</span>
            <div class="flex items-center gap-1.5 shrink-0" @mousedown.stop @click.stop>
              <select
                :value="Number(w.window_mode || 1)"
                @change="quickChangeGrid(w, Number(($event.target as HTMLSelectElement).value))"
                class="rounded bg-slate-800 border border-slate-700 text-[10px] text-slate-200 px-1 py-0.5 focus:outline-none"
                title="Change window split grid"
              >
                <option :value="1">1×1</option>
                <option :value="4">2×2</option>
                <option :value="9">3×3</option>
                <option :value="16">4×4</option>
              </select>
              <Lock v-if="isProtectedWindow(w)" class="w-3 h-3 text-emerald-400 shrink-0" title="Protected (Announce / Audio)" />
              <button v-else @click.stop="removeWindow(w.id)" class="text-rose-400 hover:text-rose-300" title="Close window">
                <Trash2 class="w-3 h-3" />
              </button>
            </div>
          </div>

          <!-- Sub-window Grid (Drop Targets + Draggable) -->
          <div
            class="grid h-[calc(100%-1.5rem)] bg-slate-900/75"
            :style="{ gridTemplateColumns: `repeat(${gridCols(w.window_mode)}, minmax(0, 1fr))` }"
          >
            <div
              v-for="idx in w.window_mode"
              :key="idx"
              draggable="true"
              @dragstart="onDragSubWindow($event, w, idx)"
              @dragover.prevent="dragOverTarget = `${w.id}:${idx}`"
              @dragleave="dragOverTarget = null"
              @drop="onDropOnCell($event, w, idx)"
              @click.stop="selectWindow(w, idx)"
              class="relative border border-slate-800/90 p-1.5 flex flex-col justify-between cursor-pointer hover:bg-indigo-500/10 transition-colors overflow-hidden"
              :class="[
                selectedWinId === w.id && selectedSubId === idx ? 'bg-indigo-500/20 border-indigo-400/70' : '',
                dragOverTarget === `${w.id}:${idx}` ? 'ring-2 ring-inset ring-emerald-400 bg-emerald-500/20' : '',
              ]"
            >
              <canvas
                v-if="hasLiveCanvas(subWinFor(w, idx))"
                :ref="(el) => setCellCanvas(w.id, idx, subWinFor(w, idx), el)"
                class="absolute inset-0 w-full h-full pointer-events-none select-none"
              />
              <div
                v-if="hasLiveCanvas(subWinFor(w, idx))"
                class="absolute inset-0 bg-gradient-to-t from-slate-950/90 via-slate-950/15 to-slate-950/75 pointer-events-none"
              />
              <div class="relative z-10 flex items-center justify-between gap-1 text-[10px]">
                <span class="font-mono text-slate-300">#{{ idx }}</span>
                <span class="flex items-center gap-1">
                  <span v-if="boundAudioForSub(w.id, idx).length" class="px-1 rounded bg-emerald-500/20 text-emerald-300 font-medium">AUDIO</span>
                  <span class="h-2 w-2 rounded-full" :class="subStatus(w.id, idx)?.isLinked ? 'bg-emerald-400' : 'bg-slate-600'" />
                </span>
              </div>
              <div class="relative z-10 text-xs font-medium text-slate-100 truncate drop-shadow">
                {{ sourceLabel(subWinFor(w, idx)) }}
              </div>
              <div class="relative z-10 text-[10px] text-slate-300 truncate drop-shadow">
                <template v-if="subStatus(w.id, idx)?.isLinked">
                  {{ subStatus(w.id, idx).videoFPS }}fps • {{ subStatus(w.id, idx).streamRate }}kbps
                </template>
                <template v-else>{{ w.width }}×{{ w.height }}</template>
              </div>
            </div>
          </div>

          <!-- Bottom-right Resize Handle -->
          <div
            @mousedown.stop="startResize($event, w)"
            class="absolute bottom-0 right-0 w-4 h-4 cursor-nwse-resize bg-indigo-500/40 hover:bg-indigo-400 rounded-tl"
            title="Drag to resize"
          />
          </div>
          </div>
        </div>

        <!-- Click-Empty-Space Quick Grid Builder -->
        <div v-if="clickedEmpty" class="shrink-0 rounded-xl border border-indigo-500/40 bg-indigo-950/40 p-3 flex flex-wrap items-center justify-between gap-3 text-xs">
          <div>
            <div class="font-semibold text-white">Configure Grid on {{ clickedEmpty.outputName }} ({{ clickedEmpty.x }}, {{ clickedEmpty.y }} • {{ clickedEmpty.width }}×{{ clickedEmpty.height }})</div>
            <div class="text-slate-400 mt-0.5">Pick a split layout to open immediately on this output</div>
          </div>
          <div class="flex flex-wrap items-center gap-2">
            <select v-model.number="newForm.streaming_channel_id" class="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-white">
              <option v-for="src in (state.sources || []).filter((s: any) => s.signalMode === 'stream id')" :key="src.id" :value="Number(src.id)">
                [{{ src.group }}] {{ src.name }}
              </option>
            </select>
            <button @click="createGridInRegion(1)" class="rounded-lg bg-indigo-600 hover:bg-indigo-500 px-3 py-1.5 font-medium text-white transition-colors">1×1 Full</button>
            <button @click="createGridInRegion(4)" class="rounded-lg bg-indigo-600 hover:bg-indigo-500 px-3 py-1.5 font-medium text-white transition-colors">2×2 Quad</button>
            <button @click="createGridInRegion(9)" class="rounded-lg bg-indigo-600 hover:bg-indigo-500 px-3 py-1.5 font-medium text-white transition-colors">3×3 Grid</button>
            <button @click="createGridInRegion(16)" class="rounded-lg bg-indigo-600 hover:bg-indigo-500 px-3 py-1.5 font-medium text-white transition-colors">4×4 Grid</button>
            <button @click="clickedEmpty = null" class="rounded-lg border border-slate-700 px-2.5 py-1.5 text-slate-300 hover:bg-slate-800 transition-colors">Cancel</button>
          </div>
        </div>
      </div>

      <!-- Connected Right Dock: Draggable Signal Sources -->
      <div class="w-full lg:w-80 xl:w-96 shrink-0 border-t lg:border-t-0 lg:border-l border-slate-800/90 bg-slate-950/55 flex flex-col min-h-0">
        <div class="px-4 py-3 border-b border-slate-800/80 space-y-2.5 shrink-0">
          <div class="flex items-center justify-between gap-2">
            <span class="text-sm font-semibold text-white tracking-tight">Signal Sources</span>
            <span class="rounded-full bg-indigo-500/15 border border-indigo-500/30 px-2 py-0.5 text-[11px] font-medium text-indigo-300">
              {{ filteredSources.length }}
            </span>
          </div>
          <div class="relative">
            <Search class="w-3.5 h-3.5 text-slate-500 absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
            <input
              v-model="sourceSearch"
              type="text"
              placeholder="Filter sources..."
              class="w-full rounded-lg border border-slate-800 bg-slate-900/90 pl-8 pr-3 py-1.5 text-xs text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-indigo-500/60 transition-colors"
            />
          </div>
        </div>
        <div class="p-2.5 space-y-1.5 max-h-80 lg:max-h-none lg:flex-1 lg:min-h-0 overflow-y-auto">
          <div
            v-for="src in filteredSources"
            :key="`${src.signalMode}:${src.id}`"
            draggable="true"
            @dragstart="onDragSource($event, src)"
            class="group flex items-center justify-between gap-2 rounded-xl border border-slate-800/80 bg-slate-900/70 hover:bg-slate-800/80 hover:border-indigo-500/50 px-2.5 py-2 text-xs cursor-grab active:cursor-grabbing transition-all"
          >
            <div class="flex items-center gap-2 min-w-0">
              <GripVertical class="w-3.5 h-3.5 text-slate-600 group-hover:text-indigo-400 shrink-0 transition-colors" />
              <div class="min-w-0">
                <div class="font-medium text-slate-100 truncate">{{ src.name }}</div>
                <div class="text-[10px] text-slate-500 truncate">{{ src.group }} • ID {{ src.id }}</div>
              </div>
            </div>
            <div class="flex items-center gap-1 shrink-0">
              <button @click="quickOpenSource(src, 0)" class="rounded-md bg-slate-800/90 hover:bg-indigo-600 px-2 py-1 text-[10px] font-medium text-slate-300 hover:text-white transition-colors">HDMI 1</button>
              <button @click="quickOpenSource(src, 1920)" class="rounded-md bg-slate-800/90 hover:bg-indigo-600 px-2 py-1 text-[10px] font-medium text-slate-300 hover:text-white transition-colors">HDMI 3</button>
            </div>
          </div>
          <div v-if="!filteredSources.length" class="py-8 text-center text-xs text-slate-500">
            No sources match "{{ sourceSearch }}"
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
            Window {{ editForm.id }} (Sub-window #{{ selectedSubId }})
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

        <div class="flex justify-end">
          <button @click="applyWindowEdit" class="rounded-lg bg-indigo-600 hover:bg-indigo-500 px-4 py-2 text-xs font-medium text-white">
            Apply Layout &amp; Sources
          </button>
        </div>
      </div>

      <div class="space-y-6">
        <div class="rounded-xl border border-slate-800 bg-slate-900/60 p-5 space-y-3">
          <h2 class="text-sm font-semibold text-white flex items-center gap-2">
            <Volume2 class="w-4 h-4 text-emerald-400" /> Audio Outputs (Route Any Feed)
          </h2>
          <div v-for="o in state.audio_outputs" :key="o.id" class="rounded-lg border border-slate-800 bg-slate-950/70 p-2.5 space-y-2 text-xs">
            <div class="flex items-center justify-between">
              <span class="font-medium text-slate-200">{{ o.channelName.replace('AUDIO_OUT_', 'HDMI / Line Out ') }}</span>
              <div class="flex items-center gap-1.5">
                <button @click="bindAudioToSelected(o, true)" class="rounded px-2 py-0.5 text-[11px] font-medium bg-indigo-600/80 hover:bg-indigo-500 text-white" title="Bind to currently selected cell">
                  Bind #{{ selectedSubId }}
                </button>
                <button v-if="o.enabled" @click="bindAudioToSelected(o, false)" class="rounded px-1.5 py-0.5 text-[11px] bg-slate-800 hover:bg-slate-700 text-slate-300" title="Mute">
                  <VolumeX class="w-3.5 h-3.5" />
                </button>
              </div>
            </div>
            <select
              :value="o.enabled ? `${o.windowID}:${o.subWinID}` : ''"
              @change="onSelectAudioTarget(o, ($event.target as HTMLSelectElement).value)"
              class="w-full rounded border border-slate-700 bg-slate-900 px-2 py-1.5 text-xs text-white"
            >
              <option value="">Muted / Off</option>
              <option v-for="t in activeFeedTargets" :key="t.key" :value="t.key">
                {{ t.label }}
              </option>
            </select>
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
            <select v-model.number="newForm.window_mode" class="col-span-2 rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-white">
              <option :value="1">Split: 1×1 (Single)</option>
              <option :value="4">Split: 2×2 (Quad)</option>
              <option :value="9">Split: 3×3 (9-way)</option>
              <option :value="16">Split: 4×4 (16-way)</option>
            </select>
          </div>
          <button type="submit" class="w-full flex items-center justify-center gap-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 py-2 font-medium text-white">
            <Plus class="w-3.5 h-3.5" /> Open Window
          </button>
        </form>
      </div>
    </div>

    <!-- Physical Video Outputs (2x BNC, 4x HDMI) -->
    <div class="rounded-xl border border-slate-800 bg-slate-900/60 p-5 space-y-4">
      <div class="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 class="text-sm font-semibold text-white">Physical Video Outputs (2× BNC, 4× HDMI)</h2>
          <p class="text-xs text-slate-400">Drag any HDMI or BNC output into a grid slot, then click Save Output Mapping</p>
        </div>
        <div class="flex items-center gap-2 text-xs">
          <span class="text-slate-400">Grid:</span>
          <select
            :value="`${outputGrid.cols}x${outputGrid.rows}`"
            @change="(() => { const [c, r] = ($event.target as HTMLSelectElement).value.split('x').map(Number); outputGrid = { cols: c, rows: r } })()"
            class="rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-white"
          >
            <option value="2x1">2×1 (2 screens)</option>
            <option value="3x1">3×1 (3 screens)</option>
            <option value="4x1">4×1 (4 wide)</option>
            <option value="2x2">2×2 (4 grid)</option>
            <option value="3x2">3×2 (6 grid)</option>
          </select>
          <button @click="saveOutputsMapping" class="flex items-center gap-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 px-3.5 py-2 text-xs font-medium text-white">
            <Save class="w-3.5 h-3.5" /> Save Output Mapping
          </button>
        </div>
      </div>

      <!-- Windows Display Settings-Style Freeform Output Arrangement -->
      <div class="space-y-2">
        <div class="text-xs text-slate-400 flex justify-between">
          <span>Freeform Display Arrangement (drag monitors to snap into any custom layout: L-shape, stacked, side-by-side)</span>
        </div>
        <div
          ref="arrangeCanvasRef"
          class="relative w-full h-64 rounded-lg border border-slate-800 bg-slate-950 overflow-hidden select-none"
        >
          <div
            v-for="o in (state.video_outputs || []).filter((x: any) => x.mapped)"
            :key="`arr-${o.id}`"
            @mousedown="startDragArrangeOutput($event, o)"
            class="absolute rounded-lg border-2 border-indigo-400/70 bg-indigo-500/20 hover:bg-indigo-500/30 p-2 flex flex-col justify-between cursor-grab active:cursor-grabbing"
            :style="{
              left: `${(o.x / Math.max(7680, wallWidth + 1920)) * 100}%`,
              top: `${(o.y / Math.max(3840, wallHeight + 1920)) * 100}%`,
              width: `${(o.width / Math.max(7680, wallWidth + 1920)) * 100}%`,
              height: `${(o.height / Math.max(3840, wallHeight + 1920)) * 100}%`,
            }"
          >
            <div class="flex items-center justify-between text-xs font-semibold text-white">
              <span>{{ o.name }}</span>
              <button @click.stop="o.mapped = false" class="text-slate-300 hover:text-rose-400 text-[11px]">✕</button>
            </div>
            <div class="text-[10px] font-mono text-indigo-200">({{ o.x }}, {{ o.y }})</div>
          </div>
        </div>
      </div>

      <!-- Visual Output Placement Grid -->
      <div
        class="grid gap-2 bg-slate-950/80 p-3 rounded-lg border border-slate-800"
        :style="{ gridTemplateColumns: `repeat(${outputGrid.cols}, minmax(0, 1fr))` }"
      >
        <template v-for="r in outputGrid.rows" :key="`r-${r}`">
          <div
            v-for="c in outputGrid.cols"
            :key="`c-${r}-${c}`"
            @dragover.prevent
            @drop="onDropOutputOnGrid($event, c - 1, r - 1)"
            class="h-24 rounded-lg border border-dashed flex flex-col items-center justify-center p-2 text-xs transition-colors"
            :class="outputAtGridCell(c - 1, r - 1) ? 'border-indigo-500/60 bg-indigo-500/15' : 'border-slate-700 bg-slate-900/40'"
          >
            <template v-if="outputAtGridCell(c - 1, r - 1)">
              <div
                draggable="true"
                @dragstart="onDragOutput($event, outputAtGridCell(c - 1, r - 1))"
                class="w-full h-full flex flex-col justify-between cursor-grab active:cursor-grabbing"
              >
                <div class="flex items-center justify-between">
                  <span class="font-semibold text-white">{{ outputAtGridCell(c - 1, r - 1).name }}</span>
                  <button
                    @click="outputAtGridCell(c - 1, r - 1).mapped = false"
                    class="text-slate-400 hover:text-rose-400 text-[11px]"
                    title="Remove from wall"
                  >
                    ✕
                  </button>
                </div>
                <div class="text-[11px] text-slate-400">{{ outputAtGridCell(c - 1, r - 1).resolution || 'No Signal' }}</div>
                <div class="text-[10px] font-mono text-indigo-300">({{ (c - 1) * 1920 }}, {{ (r - 1) * 1920 }})</div>
              </div>
            </template>
            <template v-else>
              <span class="text-slate-500">Drop Output</span>
              <span class="text-[10px] font-mono text-slate-600">({{ (c - 1) * 1920 }}, {{ (r - 1) * 1920 }})</span>
            </template>
          </div>
        </template>
      </div>

      <div class="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3 text-xs">
        <div
          v-for="o in state.video_outputs"
          :key="o.id"
          draggable="true"
          @dragstart="onDragOutput($event, o)"
          class="rounded-lg border p-3 space-y-2.5 cursor-grab active:cursor-grabbing"
          :class="o.mapped ? 'border-indigo-500/40 bg-slate-950/80' : 'border-slate-800 bg-slate-950/40'"
        >
          <div class="flex items-center justify-between">
            <div>
              <span class="font-semibold text-white">{{ o.name }}</span>
              <span class="text-[11px] text-slate-500 ml-2">{{ o.resolution || 'No Signal' }}</span>
            </div>
            <label class="flex items-center gap-1.5 text-slate-300">
              <input v-model="o.mapped" @change="onToggleOutputMapped(o)" type="checkbox" class="rounded border-slate-700 bg-slate-950" />
              On Wall
            </label>
          </div>
          <div v-if="o.mapped" class="grid grid-cols-4 gap-1.5">
            <div><span class="text-[10px] text-slate-500">X</span><input v-model.number="o.x" type="number" class="w-full rounded border border-slate-700 bg-slate-900 px-1.5 py-1 text-white" /></div>
            <div><span class="text-[10px] text-slate-500">Y</span><input v-model.number="o.y" type="number" class="w-full rounded border border-slate-700 bg-slate-900 px-1.5 py-1 text-white" /></div>
            <div><span class="text-[10px] text-slate-500">W</span><input v-model.number="o.width" type="number" class="w-full rounded border border-slate-700 bg-slate-900 px-1.5 py-1 text-white" /></div>
            <div><span class="text-[10px] text-slate-500">H</span><input v-model.number="o.height" type="number" class="w-full rounded border border-slate-700 bg-slate-900 px-1.5 py-1 text-white" /></div>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>
