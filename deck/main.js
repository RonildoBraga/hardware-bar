import { spawn } from 'node:child_process'
import { createWriteStream, readFileSync, statSync, writeFileSync } from 'node:fs'
import { Console } from 'node:console'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import { setTimeout as sleep } from 'node:timers/promises'
import { connect, bounded, release } from './usb.js'
import { Controls } from './controls.js'
import { keys, Pages, reading, drawPanel, drawSide, drawWheel, drawGuide, buttonColor, chartSample } from './layout.js'
import { manageCharts, openCharts } from './charts.js'
import { Tiler } from './tiling.js'
import { Gaming } from './gaming.js'
import { FanLink, readOnlyFan } from './fan-link.js'
import { claim, mac, pipePath, pythonPath } from './platform.js'
import { readSample, writeStatus } from './bridge-files.js'

const root = resolve(import.meta.dirname, '..')
const python = pythonPath(root)
const sampleFile = join(tmpdir(), 'hardware-bar-sample.json')
const stopFile = join(tmpdir(), 'hardware-bar-ct.stop')
const started = Date.now()
if (process.argv.includes('--stop')) {
  writeFileSync(stopFile, String(started))
  process.exit(0)
}
// A delayed login launch can overlap a manual start. Claim the single CT
// before truncating the session log or opening the port.
const instance = await claim(pipePath('hardware-bar-ct-bridge'))
if (!instance) process.exit(0)
instance.unref()
if (process.argv.includes('--log')) {
  const stream = createWriteStream(join(tmpdir(), 'hardware-bar-ct-session.log'))
  globalThis.console = new Console(stream)
  process.on('uncaughtExceptionMonitor', e => console.error(e))
}

// Keep a single worker for low-latency shortcuts and volume changes.
// A lost connection never replays a queued keypress.
let worker
function sendInput(args) {
  if (!worker || worker.exitCode !== null || !worker.stdin.writable) {
    const child = spawn(python, ['-u', '-m', mac ? 'deck.mac_input' : 'deck.input_worker'], {
      cwd: root, windowsHide: true, stdio: ['pipe', 'pipe', 'inherit'],
    })
    child.on('error', e => console.error('Input worker:', e.message))
    child.stdin.on('error', e => console.error('Input pipe:', e.message))
    child.stdout.on('data', data => {
      if (data.toString().includes('skipped')) console.warn('Input skipped')
      if (data.toString().includes('denied')) {
        console.warn('Input blocked: allow Accessibility in System Settings')
        showError('ALLOW ACCESS')
      }
    })
    worker = child
  }
  worker.stdin.write(JSON.stringify({at: Date.now(), args}) + '\n')
}

const busy = new Set()
function run(args) {
  if (!args) return
  if (args[0] === 'fan-profile') return fan.select(args[1])
  if (args[0] === 'fan-step') return fan.adjust(args[1])
  if (args[0] === 'game-reset') return gaming.reset()
  if (args[0] === 'tiling') return tiler.send(args[1], args[2])
  if (args[0] === 'charts') return manageCharts(args[1])
  if (args[0] === 'shortcut' || args[0] === 'scroll' || (args[0] === 'audio' && args[1] !== '--cycle'))
    return sendInput(args)
  const key = args.join(' ')
  if (busy.has(key)) return
  busy.add(key)
  const window = args[0] === 'bar' || args[0] === 'bar.charts'
  const child = spawn(python, ['-m', ...args], { cwd: root, windowsHide: true, stdio: 'ignore' })
  // A second invocation closes an open chart. Never lock the key for the
  // lifetime of its first window, or keep the USB process alive for it.
  if (window) {
    child.unref()
    setTimeout(() => busy.delete(key), 450)
  }
  child.on('error', err => console.error('Launch failed:', err.message))
  child.on('close', code => {
    if (!window) busy.delete(key)
    if (code) console.error(key, 'exited', code)
  })
}

const configFile = join(import.meta.dirname, 'config.local.json')
const statusFile = join(tmpdir(), 'hardware-bar-ct-status.json')
let pages = new Pages()
if (process.argv.includes('--gaming')) pages.jump('Gaming')
let revision, configError = '', stopping = false
function reload() {
  try {
    const stat = statSync(configFile, { bigint: true })
    const stamp = [stat.mtimeNs, stat.size, stat.ino].join(':')
    if (stamp === revision) return
    pages = new Pages(JSON.parse(readFileSync(configFile, 'utf8')))
    revision = stamp
    configError = ''
  } catch (err) {
    if (err.code !== 'ENOENT') {
      configError = 'Invalid config'
      revision = null
    } else if (revision !== undefined) {
      pages = new Pages()
      revision = undefined
    }
  }
}
function status(state) {
  return writeStatus(statusFile, { state: configError || state, page: pages.current.name,
    view: pages.current.second ? 'Charts' : pages.detail, tile, fan: fan.state, fanSensors: fan.timing,
    fanPending: controls.cooling.choice?.mode, fanEditing: controls.cooling.editing, time: Date.now() })
}
const controls = new Controls(run)
const fan = mac ? readOnlyFan : new FanLink()
const gaming = new Gaming(python, root)
let tile, tileError, clearError
function showError(error) {
  clearTimeout(clearError)
  tileError = error
  if (error) {
    clearError = setTimeout(() => { tileError = undefined }, 2500)
    clearError.unref()
  }
}
const tiler = new Tiler(python, root, (next, error) => {
  if (!!next !== !!tile) {
    console.log(next ? 'Tiling enabled: ' + next.layout : 'Tiling ended')
    controls.disconnect()
    pages.setTiling(!!next)
  }
  tile = next
  if (error) console.warn('Tiling:', error)
  showError(error)
})

function stopRequested() {
  try { return stopping || Number(readFileSync(stopFile, 'utf8')) >= started }
  catch { return stopping }
}
process.on('SIGINT', () => { stopping = true })
process.on('SIGTERM', () => { stopping = true })

async function session(device) {
  let connected = true
  device.on('disconnect', () => { connected = false })
  if (process.argv.includes('--trace')) {
    device.on('rotate', ({ id, delta }) => console.log('Dial', id, delta))
    device.on('down', ({ id }) => console.log('Button', id))
  }
  device.on('down', ({ id }) => controls.button(pages, id, true))
  device.on('up', ({ id }) => controls.button(pages, id, false))
  device.on('rotate', event => controls.rotate(pages, event))
  device.on('touchstart', ({ changedTouches }) => {
    for (const touch of changedTouches) controls.touch(pages, touch)
  })
  const lights = new Map()
  const history = []
  let open = []
  let ledsAvailable = true
  let last = {}, previous, refresh = 0, sample = {}
  while (connected && !stopRequested()) {
    reload()
    pages.setTiling(!!tile)
    const sampleDue = Date.now() >= refresh
    if (sampleDue) {
      if (Date.now() - refresh > 3500) history.length = 0
      sample = readSample(sampleFile)
      history.push(chartSample(sample))
      if (history.length > 60) history.shift()
      refresh = Date.now() + 1000
    }
    pages.focus(sample.ct_profile || '')
    sample = { ...sample, tile, tileError }
    const { current: page, index } = pages
    // A frozen USB session, dashboard or stale sensor cache cannot keep a
    // fan override alive. On reconnect the only automatic command is a poll.
    fan.tick(!sample.lhm_cached && Number.isFinite(sample.cpu_temp_c) &&
      Number.isFinite(sample.gpu_temp_c) && Number.isFinite(sample.case_fans?.[0]?.[1]))
    controls.cooling.update(page, fan.state)
    sample.fan = fan.state
    const fanState = [fan.state.mode, fan.state.message, fan.state.manual].join(' ')
    if (fanState !== last.fanState) {
      last.fanState = fanState
      console.log(new Date().toLocaleString('sv'), 'Fan', fanState, 'target', fan.state.target, 'level',
        sample.case_fan_pcts?.[sample.case_fans?.[0]?.[0]], 'cpu', sample.cpu_temp_c, 'gpu', sample.gpu_temp_c)
    }
    sample.fanPending = controls.cooling.choice?.mode
    sample.fanEditing = controls.cooling.editing
    gaming.setActive(page.name === 'Gaming')
    sample.game = gaming.snapshot(sample, sampleDue)
    sample.volumePeek = !!sample.game && Date.now() < controls.volumeUntil
    // The side displays are shared. Only repaint them if a dial actually changes.
    if (previous !== page) last.center = last.knob = undefined
    const preview = page.name === 'Charts' || page.name === 'System'
    if (preview && (page.second || pages.detail || page.name === 'Charts') &&
        (previous !== page || sampleDue || !last.detail && pages.detail)) open = openCharts()
    last.detail = pages.detail
    const regions = [
      controls.guide ? ['center', ['guide', sample.nightlight_on, sample.volume_muted, tile?.solo,
        sample.fan.mode, sample.fan.message], drawGuide(page, sample)]
        : ['center', preview || page.tiles.some(t => t.action.startsWith('cool-')) ? [page.name, refresh, open, pages.detail] : [pages.detail, keys(sample, page).map(([label, value]) => {
          // Core loads and longer frame history only change the detail view.
          return [label, !pages.detail && value?.readings ? value.readings : value]
        }), tile?.layout, tile?.floating],
          drawPanel(sample, page, history, open, pages.detail)],
      ...['L','R'].map(side => [
        side === 'L' ? 'left' : 'right',
        ['T','C','B'].map(row => {
          const id = 'knob' + row + side
          const press = page.buttons[id]
          return [reading(page.turns[id], sample, index), press, press === 'night' && sample.nightlight_on]
        }),
        drawSide(side === 'L', sample, page, index),
      ]),
      ['knob', [page.name === 'Cooling' ? [sample.fan, sample.fanPending, sample.fanEditing, sample.case_fans,
        sample.case_fan_pcts, sample.lhm_cached] : reading(page.turns.knobCT, sample, index),
        tile?.layout, tile?.count, tile?.solo,
        tile?.limited, tile?.floating, tileError, sample.volumePeek, sample.game?.state, sample.game?.app,
        sample.game?.target, sample.game?.fps, sample.game?.low, sample.game?.cleared], drawWheel(sample, page, index, pages.pages.length)],
    ]
    for (const [name, data, draw] of regions) {
      const signature = JSON.stringify(data)
      if (last[name] === signature || !connected) continue
      await bounded(device.drawScreen(name, draw), 3500)
      last[name] = signature
      if (!previous) console.log('Display acknowledged:', name)
    }
    if (ledsAvailable && connected) {
      for (const id of device.buttons) {
        const color = buttonColor(id, page, sample)
        if (lights.get(id) === color) continue
        try {
          await bounded(device.setButtonColor({id, color}), 600)
          lights.set(id, color)
        } catch (err) {
          console.warn('Button lighting unavailable:', err.message)
          ledsAvailable = false
          break
        }
      }
      if (!previous) console.log('Buttons illuminated:', lights.size)
    }
    if (!previous) console.log('Ready for input')
    const publish = previous !== page || Date.now() + 240 >= refresh
    previous = page
    await Promise.all([sleep(80), publish && status('Connected')])
  }
}

while (!stopRequested()) {
  let device, errorState
  try {
    await status('Connecting')
    device = await connect()
    await session(device)
  } catch (error) {
    console.error(error.message || error)
    errorState = /denied|busy|lock port/i.test(error.message) ? 'Port busy' : 'Reconnecting'
  } finally {
    fan.close()
    controls.disconnect()
    gaming.setActive(false)
    if (pages.current.name === 'Gaming') pages.select(0)
    await tiler.disconnect()
    worker?.stdin.end()
    worker = undefined
    await release(device)
  }
  if (errorState) await status(errorState)
  if (!stopRequested()) await sleep(1800)
}
await status('Stopped')
instance.close()
console.log('USB released')

