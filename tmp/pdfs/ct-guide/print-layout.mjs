import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { Image } from '../../../deck/node_modules/canvas/index.js'
import catalog from '../../../deck/catalog.json' with { type: 'json' }
import configDefaults from '../../../deck/defaults.json' with { type: 'json' }
import { rate, statusCard } from '../../../deck/status.js'
import { gameCard, performanceColor } from '../../../deck/game-cards.js'

// The physical layout stays fixed unless a profile explicitly overrides it.
function bindings(config) {
  return config.pages.map(page => ({
    ...page,
    buttons: { ...config.buttons, ...page.buttons },
    turns: { ...config.turns, ...page.turns },
  }))
}
export const defaults = { ...configDefaults, pages: bindings(configDefaults) }
const { colors, icons } = catalog
const layouts = ['center', 'stack', 'grid', 'columns']
const tileActions = {
  toggle: ['TILE', 'mint'], promote: ['MAIN', 'gold'],
  solo: ['SOLO', 'blue'], balance: ['BALANCE', 'blue', 'sliders-horizontal'],
  undo: ['UNDO', 'purple', 'undo-2'], keep: ['KEEP', 'mint', 'save'],
  prev: ['PREV', 'blue', 'chevron-left'], next: ['NEXT', 'blue', 'chevron-right'],
  float: ['FLOAT', 'gold', 'panels-top-left'], refit: ['RE-FIT', 'mint', 'maximize-2'],
  'reset-width': ['RESET'], 'reset-height': ['RESET'], 'reset-gap': ['RESET'],
  ...Object.fromEntries([...layouts, 'up', 'down', 'left', 'right'].map(key => [key, [key.toUpperCase()]])),
}
const actions = { ...catalog.actions }
for (const [name, [label, color = 'blue', icon]] of Object.entries(tileActions))
  actions['tile-' + name] = { label, color, icon, tile: name }

// Active bindings are temporary. Never persist them over a user's profile.
export function tilingPage(page) {
  const tiles = [...layouts, 'prev', 'next', 'float', 'refit', 'snip', 'balance', 'undo', 'keep']
  return {
    ...page, tiling: true,
    buttons: {
      ...page.buttons, 4:'tile-solo', 6:'tile-promote', 7:'tile-toggle',
      a:'tile-up', b:'tile-down', c:'tile-left', d:'tile-right', e:'tile-balance',
      knobCL:'tile-reset-width', knobBL:'tile-reset-height', knobCR:'tile-reset-gap', knobTR:'tile-promote',
    },
    turns: { ...page.turns, knobCL:'width', knobBL:'height', knobCR:'gap', knobTR:'focus' },
    tiles: page.name === 'Windows'
      ? tiles.map(key => ({ action: key === 'snip' ? key : 'tile-' + key }))
      : page.tiles,
  }
}
const fmt = (n, unit = '%') => Number.isFinite(n) ? Math.round(n) + unit : '—'
export const charts = new Set(['cpu', 'gpu', 'ram', 'net', 'cpu-temp', 'gpu-temp', 'disk-temps', 'temps', 'cpu-gpu', 'disk'])
export const pageTarget = action => actions[action]?.page
export const detailTarget = action => actions[action]?.detail

// Rendering and hit testing use the same physical 4 by 3 grid.
function grid(page) {
  let next = 0
  const cells = page.tiles.map(({action, span = 1}) => {
    const start = next
    if (![1, 2].includes(span) || start % 4 + span > 4 || !Object.hasOwn(actions, action) ||
        (detailTarget(action) && span !== 2) || (charts.has(action) && span === 2 && page.name !== 'Charts'))
      throw Error('Invalid page bindings')
    next += span
    return { action, start, span }
  })
  if (next !== 12) throw Error('Invalid page size')
  return cells
}
export function tileAt(page, key) {
  return grid(page).find(({start, span}) => key >= start && key < start + span)?.action
}

// Both chart views belong to the same round button and share the same dials.
export function alternateView(page) {
  if (!page.alternateTiles) return
  return { ...page, tiles: page.alternateTiles, second: true }
}
const commands = new Map(Object.entries({
  arrange: ['charts', 'arrange'], 'close-charts': ['charts', 'close'],
  panel: ['bar'], night: ['nightlight', '--toggle'], output: ['audio', '--cycle'],
  mute: ['audio', '--mute'], 'vol+': ['audio', '--vol', '5'], 'vol-': ['audio', '--vol', '-5'],
  'light+': ['brightness.client', '0', '5'], 'light-': ['brightness.client', '0', '-5'],
}))
export function command(action) {
  const tile = actions[action]?.tile
  if (tile === 'prev' || tile === 'next') return ['tiling','focus',tile === 'prev' ? -1 : 1]
  if (tile) return ['tiling', tile]
  if (charts.has(action)) return ['bar.charts', action]
  if (Object.hasOwn(actions, action) && actions[action].keys) return ['shortcut', action]
  return commands.get(action)
}

export function dial(id, delta, page = defaults.pages[0]) {
  if (!Number.isInteger(delta) || !delta) return
  const ticks = Math.max(-5, Math.min(5, delta))
  const step = ticks * 2
  const turn = page.turns[id]
  if (page.tiling && ['width','height','gap','focus'].includes(turn)) return ['tiling', turn, ticks]
  if (turn === 'volume') return ['audio', '--vol', String(step)]
  if (turn === 'fine') return ['audio', '--vol', String(ticks)]
  if (turn === 'scroll') return ['scroll', String(-ticks)]
  if (turn === 'tabs') return command(delta > 0 ? 'next-tab' : 'prev-tab')
  if (turn === 'zoom') return command(delta > 0 ? 'zoom-in' : 'zoom-out')
  if (turn === 'tracks') return command(delta > 0 ? 'track+' : 'track-')
  if (turn === 'history') return command(delta > 0 ? 'forward' : 'back')
  if (/^light[0-2]$/.test(turn)) return ['brightness.client', turn.at(-1), String(step)]
}

export class Pages {
  constructor(config = defaults) {
    if (!Array.isArray(config.pages) || !Number.isInteger(config.active) || !config.pages[config.active])
      throw Error('Invalid active page')
    this.pages = bindings(config)
    this.standard = this.pages
    for (const p of this.pages) {
      if (!p.name || typeof p.name !== 'string' || typeof p.app !== 'string' ||
          !Array.isArray(p.tiles) ||
          Object.values(p.buttons).some(a => !Object.hasOwn(actions, a)) ||
          Object.values(p.turns).some(a => !Object.hasOwn(catalog.turns, a)))
        throw Error('Invalid page bindings')
      grid(p)
      if (p.alternateTiles !== undefined) {
        if (p.name !== 'Charts' || !Array.isArray(p.alternateTiles)) throw Error('Invalid chart view')
        grid(alternateView(p))
      }
    }
    this.index = config.active
    const fallback = this.pages.findIndex(page => !page.app)
    this.manual = this.current.app && fallback >= 0 ? fallback : this.index
    this.app = ''
  }
  get current() { return this.alternate ?? this.pages[this.index] }
  setTiling(active) {
    if (active === !!this.current.tiling) return
    if (active) {
      if (this.current.name === 'Gaming') this.jump('Gaming')
      this.beforeTiling = this.index
      this.pages = this.standard.map(tilingPage)
      this.jump('Windows')
    } else {
      this.pages = this.standard
      this.select(this.current.name === 'Windows' ? this.beforeTiling : this.index)
    }
  }
  jump(name) {
    if (name === 'Gaming') {
      if (this.current.tiling) return
      if (this.current.name === 'Gaming') {
        this.select(this.beforeGame?.index ?? 0)
        this.alternate = this.beforeGame?.alternate
        return
      }
      this.beforeGame = { index: this.index, alternate: this.alternate }
    }
    const index = this.pages.findIndex(p => p.name === name)
    if (index === this.index && this.current.alternateTiles) {
      this.alternate = this.alternate ? undefined : alternateView(this.current)
      return
    }
    this.select(index)
  }
  select(index) {
    this.alternate = undefined
    this.detail = undefined
    if (!this.pages[index] || index === this.index) return
    this.previous = this.current.name === 'Gaming' ? this.beforeGame?.index ?? 0 : this.index
    this.index = index
    if (!this.app && !this.current.app) this.manual = this.index
  }
  keyboard() {
    const keys = this.pages.findIndex(p => p.name === 'Edit' || p.name === 'Keys')
    this.select(this.index === keys ? this.previous ?? 0 : keys)
  }
  move(delta) {
    // Frame monitoring is opt-in. Fn cycles the everyday pages only.
    let next = this.index
    do {
      next = (next + Math.sign(delta) + this.pages.length) % this.pages.length
    } while (next !== this.index && this.pages[next].name === 'Gaming')
    this.select(next)
  }
  focus(app) {
    if (app === this.app) return
    this.alternate = undefined
    this.detail = undefined
    this.app = app
    const match = this.pages.findIndex(p => app && p.app.toLowerCase() === app)
    this.index = match < 0 ? this.manual : match
  }
}

export function chartSample(s) {
  const ram = s.ram_total_gb && s.ram_used_gb != null ? s.ram_used_gb * 100 / s.ram_total_gb : null
  const disks = s.disks || []
  const max = field => {
    const values = disks.map(d => d[field]).filter(Number.isFinite)
    return values.length ? Math.max(...values) : null
  }
  return {
    cpu: s.cpu_pct, gpu: s.gpu_pct, ram,
    net: s.net_down_mbps, upload: s.net_up_mbps,
    'cpu-temp': s.cpu_temp_c, 'gpu-temp': s.gpu_temp_c,
    'disk-temps': max('temp_c'), disk: max('activity_pct'),
  }
}

export function keys(s, page = defaults.pages[0]) {
  const metrics = chartSample(s)
  const flag = b => b == null ? '—' : b ? 'On' : 'Off'
  const values = {
    cpu: fmt(metrics.cpu), gpu: fmt(metrics.gpu), ram: fmt(metrics.ram),
    net: Number.isFinite(s.net_down_mbps) ? s.net_down_mbps.toFixed(1) : '—',
    'cpu-temp': fmt(s.cpu_temp_c, '°'), 'gpu-temp': fmt(s.gpu_temp_c, '°'),
    'disk-temps': fmt(metrics['disk-temps'], '°'), disk: fmt(metrics.disk),
    night: flag(s.nightlight_on), mute: flag(s.volume_muted),
    'vol-': fmt(s.volume_pct), 'vol+': fmt(s.volume_pct),
    'light-': fmt(s.brightness_pcts?.[0]), 'light+': fmt(s.brightness_pcts?.[0]),
  }
  return page.tiles.map(t => {
    const a = actions[t.action]
    let value = values[t.action] ?? ''
    if (a.detail) value = a.detail.startsWith('game-') ? gameCard(a.detail, s) : statusCard(a.detail, s, metrics)
    if (t.span === 2 && charts.has(t.action)) {
      value = chartFields(t.action).map(key => {
        if (key === 'net' || key === 'upload') return rate(metrics[key])
        return fmt(metrics[key], key.includes('temp') ? '°C' : '%')
      })
    }
    return [t.label || a.label, value, colors[t.color || a.color],
      command(t.action), t.png || (t.icon ?? a.icon)]
  })
}

const images = new Map()
function icon(name, color) {
  const key = name + color
  if (!images.has(key)) {
    const img = new Image()
    if (icons.includes(name)) {
      const svg = readFileSync(join(import.meta.dirname, '../../../deck/node_modules/lucide-static/icons', name + '.svg'), 'utf8')
      img.src = Buffer.from(svg.replace('width="24"', 'width="160"').replace('height="24"', 'height="160"').replaceAll('currentColor', color))
    } else if (name.startsWith('iVBOR') && name.length < 40000) {
      img.src = Buffer.from(name, 'base64')
    } else return
    if (images.size >= 160) images.clear()
    images.set(key, img)
  }
  return images.get(key)
}

function text(c, label, x, y, size, color, width = 80, align = 'center') {
  c.fillStyle = color
  c.textAlign = align
  c.textBaseline = 'middle'
  c.font = 'bold ' + size + 'px "Segoe UI"'
  c.fillText(label, x, y, width)
}

function glyph(c, name, color, x, y, size) {
  const img = name && icon(name, color)
  if (img?.width) c.drawImage(img, x - size/2, y - size/2, size, size)
}

// The CT's raised bezel hides several pixels at every 90 px boundary.
// Only the background spans the two squares. Each foreground fits in 72 px.
const safeWidth = 72
function drawReading(c, cx, y, name, label, value, color) {
  glyph(c, name, color, cx, y + 20, 22)
  text(c, label, cx, y + 42, 13, color, safeWidth)
  const size = value.length <= 4 ? 24 : value.length <= 7 ? 19 : 16
  text(c, value, cx, y + 66, size, '#f5f8ff', safeWidth)
}

function drawCard(c, x, y, card, color) {
  card.readings.forEach((r, i) => {
    const left = x + i * 90
    if (r.trace) return framePlot(c, left, y, r.trace, r.markers, r.budget, '6 SEC')
    drawReading(c, left + 45, y, r.icon, r.label, r.value, r.color ?? color)
    drawMeter(c, left, y, r.meter, r.color)
  })
}

function drawMeter(c, x, y, load, color) {
  if (!Number.isFinite(load)) return
  c.fillStyle = '#3e5365'
  c.fillRect(x+10, y+78, 70, 3)
  c.fillStyle = color
  c.fillRect(x+10, y+78, 70*load/100, 3)
}

function framePlot(c, x, y, line, markers, budget, label, all = line) {
  text(c, label, x+45, y+19, 13, colors.mint, safeWidth)
  if (!line.some(Number.isFinite)) return text(c, '—', x+45, y+53, 20, '#aab9cc')
  const limit = Math.max(budget * 2, ...all)
  const height = n => 46 * n / limit
  c.fillStyle = '#3e5365'
  c.fillRect(x+10, y+76, 70, 1)
  line.forEach((ms, i) => {
    if (!Number.isFinite(ms)) return
    c.fillStyle = markers[i] ? colors.rose : colors.mint
    c.fillRect(x+10+i*70/60, y+76-height(ms), 1.3, height(ms))
  })
  c.fillStyle = colors.gold
  c.fillRect(x+10, Math.round(y+76-height(budget)), 70, 1)
}

function gameDetail(c, card, color) {
  card.stats.forEach(([name, value], i) => {
    const x = 90*i
    c.fillStyle = '#192431'
    c.beginPath()
    c.roundRect(x+2, 92, 86, 86, 10)
    c.fill()
    text(c, name, x+45, 115, 15, color, safeWidth)
    text(c, value, x+45, 149, 19, '#f5f8ff', safeWidth)
    if (card.trace) {
      framePlot(c, x, 180, card.trace.slice(i*60, i*60+60), card.markers.slice(i*60, i*60+60), card.budget,
        ['24–18 s','18–12 s','12–6 s','6–0 s'][i], card.trace)
    } else {
      // Up to 16 individual cores, grouped by contiguous ranges above 16.
      const group = Math.ceil(card.cores.length / 16)
      const rows = Math.ceil(card.cores.length / (4 * group))
      for (let row=0; row<rows; row++) {
        const first = (i*rows + row)*group
        const loads = card.cores.slice(first, first + group)
        if (!loads.length) break
        const y = 189 + (row+.5)*72/rows
        const name = loads.length === 1 ? first+1 : (first+1) + '–' + (first+loads.length)
        text(c, String(name), x+9, y, 12, color, 22, 'left')
        c.fillStyle = '#29384b'
        c.fillRect(x+33, y-4, 47, 8)
        c.fillStyle = color
        c.fillRect(x+33, y-4, 47*Math.max(...loads)/100, 8)
      }
    }
  })
}

// Miniatures use the same three-window example so the first row is legible
// even when the actual desktop has only one or two windows.
const diagrams = {
  center: [[0,0,11,34],[14,0,24,34],[41,0,11,34]],
  stack: [[0,0,30,34],[33,0,19,15],[33,18,19,16]],
  grid: [[0,0,25,15],[28,0,24,15],[0,18,25,16],[28,18,24,16]],
  columns: [[0,0,15,34],[18,0,16,34],[37,0,15,34]],
}
function drawLayout(c, x, y, layout, selected) {
  const ink = selected ? colors.mint : colors.blue
  if (selected) {
    c.strokeStyle = ink
    c.lineWidth = 1.5
    c.beginPath()
    c.roundRect(x+8, y+8, 74, 74, 7)
    c.stroke()
  }
  for (const [dx, dy, w, h] of diagrams[layout]) {
    c.fillStyle = ink
    c.beginPath()
    c.roundRect(x+19+dx, y+15+dy, w, h, 2.5)
    c.fill()
  }
  text(c, layout.toUpperCase(), x+45, y+66, 13, ink, safeWidth)
}

function drawDetail(c, [label, card, color, , name], id) {
  glyph(c, name, color, 45, 45, 34)
  text(c, label, 135, 45, 18, color, safeWidth)
  if (id === 'game-fps') {
    const ink = card.cleared ? colors.mint : colors.gold
    c.fillStyle = card.cleared ? '#123f39' : '#362c20'
    c.beginPath()
    c.roundRect(182, 2, 86, 86, 10)
    c.fill()
    glyph(c, card.cleared ? 'activity' : 'rotate-ccw', ink, 225, 31, 26)
    text(c, card.cleared ? 'CLEARED' : 'RESET', 225, 62, 14, ink, safeWidth)
  } else glyph(c, 'corner-up-left', '#c4d4e5', 225, 45, 26)
  text(c, 'Back', 315, 45, 18, '#c4d4e5', safeWidth)
  if (card.memory) {
    card.memory.forEach(({name, load, color, used, free, total}, row) => {
      const y = 90*(row+1)
      c.fillStyle = '#192431'
      c.beginPath()
      c.roundRect(2, y+2, 356, 86, 10)
      c.fill()
      const usage = load == null ? '—' : Math.floor(load) + '%'
      const stats = [[name, usage], ['Used', used], ['Free', free], ['Total', total]]
      stats.forEach(([title, value], i) => {
        text(c, title, 45+90*i, y+25, 15, color, safeWidth)
        text(c, value, 45+90*i, y+57, 19, '#f5f8ff', safeWidth)
      })
      drawMeter(c, 0, y, load, color)
    })
    return
  }
  if (card.stats) return gameDetail(c, card, color)
  const rows = card.rows.length ? card.rows : [['Sensors', '—']]
  const network = id === 'network'
  rows.forEach(([title, value, temp], i) => {
    const x = network ? 0 : i % 2 * 180
    const y = 90 + (network ? i : Math.floor(i/2)) * 90
    c.fillStyle = '#192431'
    c.beginPath()
    c.roundRect(x + 2, y + 2, network ? 356 : 176, 86, 10)
    c.fill()
    if (network) {
      const [speed, unit] = value.split(' ')
      glyph(c, card.readings[i].icon, color, 45, y + 45, 30)
      text(c, title, 135, y + 45, 16, color, safeWidth)
      text(c, speed, 225, y + 45, 24, '#f5f8ff', safeWidth)
      text(c, unit || '', 315, y + 45, 18, '#c4d4e5', safeWidth)
    } else {
      text(c, title, x + 45, y + 45, 16, color, safeWidth)
      text(c, value, x + 135, y + (temp ? 30 : 45), 20, '#f5f8ff', safeWidth)
      if (temp) text(c, temp, x + 135, y + 60, 18, '#c4d4e5', safeWidth)
    }
  })
}

const overlays = {
  'cpu-gpu': ['cpu', 'gpu'],
  temps: ['cpu-temp', 'gpu-temp', 'disk-temps'],
  net: ['net', 'upload'],
}
const chartFields = action => overlays[action] || [action]
const seriesColors = {
  cpu: colors.blue, gpu: colors.purple, 'cpu-temp': colors.blue,
  'gpu-temp': colors.purple, 'disk-temps': colors.gold, net: colors.mint, upload: colors.gold,
}

function drawChartReading(c, x, y, action, [label, values, color, , name]) {
  if (values.length === 1) return drawReading(c, x + 45, y, name, label, values[0], color)
  const network = action === 'net'
  glyph(c, name, color, x + 45, y + 19, 21)
  text(c, label, x + 45, y + (network ? 37 : 42), 13, color, safeWidth)
  chartFields(action).forEach((key, i) => {
    const ink = seriesColors[key] ?? color
    if (network) {
      text(c, (i ? '↑ ' : '↓ ') + values[i], x + 45, y + 55 + i*17, 14, ink, safeWidth)
    } else {
      const width = safeWidth / values.length
      text(c, values[i].replace('°C','°'), x + 9 + (i+0.5)*width, y + 66,
        values.length === 2 ? 16 : 14, ink, width - 2)
    }
  })
}

// Auto-scale each tile, sharing one scale for overlaid lines. Missing sensors
// leave a break in the trace instead of dropping to zero.
function drawTrend(c, x, y, action, color, history, compactLabel) {
  const fields = chartFields(action)
  const series = fields.map(key => history.map(row => row[key]))
  const values = series.flat().filter(Number.isFinite)
  const top = compactLabel ? 38 : 16, bottom = 74
  if (compactLabel) text(c, compactLabel, x + 45, y + 21, 14, '#f3f7fd', safeWidth)
  if (!values.length) return text(c, '—', x + 45, y + (top + bottom)/2, 20, '#aab9cc')
  const min = Math.min(...values), max = Math.max(...values)
  // Keep small sensor fluctuations in proportion. Anchor transfer rates
  // at zero and keep near-idle and saturated loads at their respective ends.
  const span = action === 'net' ? Math.max(0.01, max) : Math.max(10, max - min)
  const low = action === 'net' ? 0 : Math.max(0, Math.min((max + min - span) / 2, Math.max(max, 100) - span))
  c.save()
  c.translate(x, y)
  c.lineWidth = 2
  c.fillStyle = '#354453'
  for (const v of [top, Math.round((bottom+top)/2), bottom]) c.fillRect(11, v, 68, 1)
  for (const [i, line] of series.entries()) {
    c.lineJoin = c.lineCap = 'round'
    c.fillStyle = c.strokeStyle = seriesColors[fields[i]] ?? color
    c.beginPath()
    let gap = true
    let lastY
    for (const [j, value] of line.entries()) {
      if (!Number.isFinite(value)) { gap = true; continue }
      const px = 77 - (line.length - 1 - j) * 65 / Math.max(9, line.length - 1)
      const py = bottom - (value - low) * (bottom - top) / span
      if (gap) c.moveTo(px, py)
      c.lineTo(px, py)
      gap = false
      lastY = py
    }
    c.stroke()
    if (!gap) {
      c.beginPath()
      c.arc(77, lastY, 3, 0, Math.PI*2)
      c.fill()
    }
  }
  c.restore()
}

export function drawPanel(s, page = defaults.pages[0], history = [], open = [], detail) {
  return c => {
    c.fillStyle = '#080d16'
    c.fillRect(0, 0, 360, 270)
    const items = keys(s, page)
    const cells = grid(page)
    const selected = cells.findIndex(cell => cell.action === detail)
    if (selected >= 0 && detailTarget(detail)) return drawDetail(c, items[selected], detailTarget(detail))
    cells.forEach(({action, start, span}, i) => {
      let [label, val, color, , name] = items[i]
      const x = start % 4 * 90, y = Math.floor(start / 4) * 90
      const preview = page.name === 'Charts' && charts.has(action)
      const diagram = layouts.includes(actions[action].tile) && page.tiling
      const active = diagram ? actions[action].tile === s.tile?.layout : preview && open.includes(action)
      c.fillStyle = active ? '#123f39' : val || preview ? '#192431' : '#223046'
      c.beginPath()
      c.roundRect(x + 2, y + 2, span * 90 - 4, 86, 10)
      c.fill()
      if (diagram) return drawLayout(c, x, y, actions[action].tile, active)
      if (action === 'tile-float' && s.tile?.floating) label = 'REJOIN'
      if (detailTarget(action)) return drawCard(c, x, y, val, color)
      if (preview) {
        if (span === 2) drawChartReading(c, x, y, action, items[i])
        if (active) {
          c.fillStyle = colors.mint
          c.beginPath()
          c.arc(x + 75, y + 14, 4, 0, Math.PI*2)
          c.fill()
        }
        return drawTrend(c, x + (span-1)*90, y, action, color, history, span === 1 ? label : '')
      }
      if (span === 2) {
        glyph(c, name, color, x + 45, y + 45, 38)
        const shortcut = actions[action].keys?.replaceAll('+', ' + ')
        const lines = label.length > 10 && label.includes(' ') ? label.split(' ', 2) : [label]
        const mid = y + (shortcut ? 33 : 45)
        lines.forEach((line, j) => text(c, line, x + 135, mid + (j - (lines.length-1)/2)*18, 16, '#f5f8ff', safeWidth))
        if (shortcut) text(c, shortcut, x + 135, y + 64, 12, color, safeWidth)
        return
      }
      const image = name && icon(name, color)
      const size = val ? 21 : 32
      if (image?.width) {
        const scale = size / Math.max(image.width, image.height)
        const w = image.width * scale, h = image.height * scale
        c.drawImage(image, x + 45 - w/2, y + (val ? 19 : 32) - h/2, w, h)
      }
      text(c, label, x + 45, y + (val ? 41 : 64), 14, color, safeWidth)
      if (val) text(c, val, x + 45, y + 66, val.length > 4 ? 18 : 22, '#f3f7fd', safeWidth)
    })
  }
}

export function reading(turn, s, index) {
  if (turn === 'focus') return ['FOCUS', s.tile?.floating ? 'Float' :
    (s.tile?.position || 0) + '/' + (s.tile?.count || 0), colors.mint]
  if (['width','height','gap'].includes(turn))
    return [turn.toUpperCase(), String(s.tile?.[turn] ?? '—'), turn === 'gap' ? colors.gold : colors.blue]
  if (turn === 'volume' || turn === 'fine')
    return [s.volume_muted ? 'MUTED' : turn === 'fine' ? 'FINE' : 'VOL',
      s.volume_pct, s.volume_muted ? colors.rose : colors.blue]
  if (turn === 'tabs') return ['TABS', '‹   ›', colors.mint]
  if (turn === 'history') return ['HISTORY', '‹   ›', colors.mint]
  if (turn === 'tracks') return ['TRACK', '‹   ›', colors.purple]
  if (turn === 'zoom') return ['ZOOM', '−  +', colors.blue]
  if (turn === 'scroll') return ['SCROLL', '↑  ↓', colors.mint]
  if (turn === 'pages') return ['PAGE', index + 1, colors.mint]
  if (turn?.startsWith('light')) {
    const i = Number(turn.at(-1))
    return [i || s.brightness_pcts?.length > 1 ? 'BRI ' + (i+1) : 'LIGHT', s.brightness_pcts?.[i], colors.gold]
  }
  return ['', null, colors.blue]
}

export function drawSide(left, s, page = defaults.pages[0], index = 0) {
  return c => {
    c.fillStyle = '#101925'
    c.fillRect(0, 0, 60, 270)
    for (const [i, row] of ['T','C','B'].entries()) {
      const id = 'knob' + row + (left ? 'L' : 'R')
      const [name, n, color] = reading(page.turns[id], s, index)
      const press = actions[page.buttons[id]]?.label
      const y = i * 90
      c.fillStyle = '#203043'
      c.fillRect(6, y+88, 48, 1)
      text(c, name, 30, y+18, 13, color, 46)
      const value = typeof n === 'string' ? n : fmt(n, name === 'PAGE' ? '' : '%')
      if (name) text(c, value, 30, y+40, 17, '#ffffff', 46)
      if (press) {
        const night = page.buttons[id] === 'night' && s.nightlight_on
        c.fillStyle = night ? colors.gold : '#25364a'
        c.beginPath()
        c.roundRect(3, y+56, 54, 23, 5)
        c.fill()
        text(c, press === 'PLAY' ? '▶ / II' : press, 30, y+67, 12, night ? '#101925' : '#e7edf7', 46)
      }
    }
  }
}

export function drawWheel(s, page = defaults.pages[0], index = 0, count = 1) {
  return c => {
    c.fillStyle = '#101925'
    c.fillRect(0, 0, 240, 240)
    c.lineWidth = 11
    c.lineCap = 'round'
    const game = page.name === 'Gaming' && !s.volumePeek ? s.game ?? {} : undefined
    const [name, n, color] = game
      ? ['FPS', game.fps, performanceColor(game.fps, game.target)]
      : reading(page.turns.knobCT, s, index)
    const pages = name === 'PAGE'
    const max = game?.target || (pages ? count : 100)
    for (const [fraction, stroke] of [[1, '#29384b'], [Math.min(1, (n || 0) / max), color]]) {
      if (!fraction) continue
      c.strokeStyle = stroke
      c.beginPath()
      c.arc(120, 120, 99, 0.75 * Math.PI, (0.75 + 1.5 * fraction) * Math.PI)
      c.stroke()
    }
    if (game) {
      const live = game.state === 'live'
      const hint = game.state === 'unavailable' ? 'FPS unavailable' : game.cleared ? 'Stats reset' :
        game.state === 'starting' ? 'Starting…' : 'Focus a game'
      const title = game.app?.replace(/^FlightSimulator(2024)?$/i, (_, year) => year ? 'MSFS 2024' : 'MSFS')
      text(c, live ? title?.slice(0,18) : 'GAMING', 120, 58, 16, color, 140)
      text(c, fmt(game.fps, ''), 120, 101, 51, '#ffffff', 156)
      text(c, live ? 'FPS  /  ' + game.target : hint, 120, 139, 16, color, 150)
      text(c, live ? '1% LOW   ' + fmt(game.low, '') : game.target ? game.target + ' FPS target' : 'Hardware live',
        120, 172, 15, '#c4d4e5', 142)
      if (s.volume_muted) text(c, 'MUTED', 120, 199, 12, colors.rose)
      return
    }
    text(c, name === 'VOL' ? 'VOLUME' : name, 120, 62, 17, color, 150)
    text(c, fmt(n, pages ? '' : '%'), 120, 103, 46, '#ffffff', 166)
    const hint = page.alternateTiles ? 'Press 2 to switch' : s.volume_muted ? 'Tap to unmute' : 'Tap to mute'
    const title = page.alternateTiles ? 'Charts ' + (page.second ? '2/2' : '1/2') : page.name
    const mode = s.tile?.solo ? 'SOLO' : s.tile?.limited ? 'SIZE LIMIT' :
      s.tile?.floating ? 'FLOAT' : s.tile?.layout?.toUpperCase()
    const context = mode ? mode + '  ·  ' + s.tile.count + ' tiled' : hint
    text(c, s.tileError || context, 120, 140, 13, s.tileError || s.tile?.limited ? colors.gold : '#b5becb', 150)
    text(c, page.tiling && title === 'Windows' ? 'Tiling' : title, 120, 176, 17, colors.mint, 146)
    for (let i=0; i<count; i++) {
      c.fillStyle = i === index ? colors.mint : '#41536b'
      c.beginPath()
      c.arc(120 + (i-(count-1)/2)*14, 199, 4, 0, Math.PI*2)
      c.fill()
    }
  }
}

export function buttonColor(id, page, s) {
  const action = page.buttons[id]
  if (action === 'tile-toggle') return page.tiling ? '#00ff82' : '#ff99b5'
  if (action === 'tile-solo' && s.tile?.solo) return colors.gold
  const target = pageTarget(action)
  if (target) return target === page.name ? '#ffffff' : '#206099'
  if (action === 'mute' && s.volume_muted) return '#ff2848'
  if (action === 'night' && s.nightlight_on) return '#ff8000'
  if (action === 'keys' && ['Keys','Edit'].includes(page.name)) return '#ffffff'
  return colors[actions[action]?.color] ?? '#000000'
}

export function drawGuide(page, sample = {}) {
  return c => {
    c.fillStyle = '#101925'
    c.fillRect(0, 0, 360, 270)
    for (let i=0; i<8; i++) {
      const x = (i%4)*90 + 45, y = 30 + Math.floor(i/4)*90
      const color = buttonColor(i, page, sample)
      c.fillStyle = color
      c.beginPath()
      c.arc(x, y, 17, 0, 2*Math.PI)
      c.fill()
      text(c, String(i+1), x, y, 16, color === '#206099' ? '#ffffff' : '#101925')
      const action = page.buttons[i]
      const label = page.tiling && action === 'tile-toggle' ? 'RESTORE'
        : page.tiling && action === 'page-windows' ? 'TILING' : actions[action]?.label
      text(c, label || '—', x, y+34, 14, '#ffffff', safeWidth)
    }
    const editor = page.buttons[3] === 'page-keys' ? 'Keys' : 'Edit'
    const hints = page.tiling ? [['A B C D','Focus'], ['Fn + A-D','Swap'], ['E','Balance'], ['Tap to','return']]
      : [['A ↑   B ↓','C ←   D →','E   Esc'], ['Fn','‹ Pages ›'], ['Keyboard',editor], ['Tap to','return']]
    hints.forEach((lines, i) => lines.forEach((line, j) => {
      text(c, line, 45 + 90*i, 225 + (j - (lines.length-1)/2)*22, 15,
        i === 3 ? colors.mint : i === 0 || j === 0 ? colors.blue : '#ffffff', safeWidth)
    }))
  }
}

