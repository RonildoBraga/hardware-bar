import test from 'node:test'
import assert from 'node:assert/strict'
import { existsSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs'
import { createServer } from 'node:net'
import { once } from 'node:events'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { spawnSync } from 'node:child_process'
import { createCanvas } from 'canvas'
import { LoupedeckCTv2 } from 'loupedeck'
import catalog from './catalog.json' with { type: 'json' }
import shipped from './defaults.json' with { type: 'json' }
import macKeys from './mac.json' with { type: 'json' }
import { Controls } from './controls.js'
import { CoolingWheel } from './cooling.js'
import { readOnlyFan } from './fan-link.js'
import { Gaming } from './gaming.js'
import { buttonColor, chartSample, drawPanel, drawWheel, keys, macLayout, Pages } from './layout.js'
import { claim, listening, windows } from './platform.js'

// A MacBook Pro sample: one SSD, two fans, no graphics card or pump.
const sample = {
  cpu_pct: 23, cpu_temp_c: 61, cpu_power_w: 12.4, cpu_clock_ghz: 3.2,
  gpu_pct: 18, gpu_temp_c: 58, gpu_power_w: 7.6, ram_used_gb: 21, ram_total_gb: 48,
  disks: [{ label: 'SSD', temp_c: 44, activity_pct: 6 }],
  case_fans: [[0, 1850], [1, 2010]], net_down_mbps: 1.4, net_up_mbps: 0.2,
  volume_pct: 25, fan: readOnlyFan.state,
}

test('every keyboard action has a Mac equivalent and keeps no Windows key', () => {
  const windowsKeys = Object.entries(catalog.actions).filter(([, a]) => a.keys).map(([name]) => name)
  assert.deepEqual(new Set(Object.keys(macKeys)), new Set(windowsKeys))
  assert.ok(Object.values(macKeys).every(combo => !/WIN/.test(combo)))
})

test('Mac pages keep the Windows structure and show only sensors a Mac has', () => {
  const layout = macLayout(shipped)
  const pages = new Pages(layout)
  assert.deepEqual(layout.pages.map(p => p.name), shipped.pages.map(p => p.name))
  assert.deepEqual(layout.buttons, shipped.buttons)
  assert.deepEqual(layout.pages[0], shipped.pages[0])
  assert.deepEqual(layout.pages[3], shipped.pages[3])
  pages.jump('Cooling')
  const cards = keys(sample, pages.current, [chartSample(sample)])
  assert.deepEqual(cards.map(([label, card]) => [label, card.value, card.busy ?? card.caption]), [
    ['CPU TEMP', '61°C', 'BUSY 23%'], ['GPU TEMP', '58°C', 'BUSY 18%'], ['FAN 1', '1850 rpm', 'LEVEL —'],
    ['FAN 2', '2010 rpm', 'LEVEL —'], ['SSD TEMP', '44°C', 'BUSY 6%'], ['CPU PWR', '12 W', 'GPU 8 W'],
  ])
})

test('Mac pages render inside the raised dividers', () => {
  const pages = new Pages(macLayout(shipped))
  const c = createCanvas(360, 270).getContext('2d')
  for (const name of ['Cooling', 'Gaming']) {
    pages.jump(name)
    for (const detail of [undefined, ...pages.current.tiles.map(t => t.action)]) {
      drawPanel(sample, pages.current, [chartSample(sample), chartSample({}), chartSample(sample)], [], detail)(c)
      const { data } = c.getImageData(0, 0, 360, 270)
      for (let y = 0; y < 270; y++) for (let x = 0; x < 360; x++) {
        const p = 4 * (y * 360 + x)
        if (Math.max(data[p], data[p+1], data[p+2]) >= 105 && (x%90 < 7 || x%90 >= 83 || y%90 < 7 || y%90 >= 83))
          assert.fail([name, detail, x, y].join(' '))
      }
    }
  }
})

test('the fan wheel is read only on a Mac and never warns', () => {
  const pages = new Pages(macLayout(shipped))
  const wheel = new CoolingWheel(() => assert.fail('A read-only fan received a command'))
  assert.notEqual(buttonColor(1, pages.current, sample), catalog.colors.rose)
  pages.jump('Cooling')
  wheel.update(pages.current, readOnlyFan.state)
  wheel.turn(pages.current, 9)
  wheel.tap()
  wheel.update(pages.current, readOnlyFan.state)
  const words = []
  const c = createCanvas(240, 240).getContext('2d')
  c.fillText = label => words.push(label)
  drawWheel(sample, pages.current)(c)
  assert.deepEqual(words, ['FANS', '1850', 'rpm', 'Set by macOS'])
})

test('Gaming starts no frame worker on a Mac, still tracks power and shows volume', () => {
  const gaming = new Gaming('python', '.', false)
  gaming.start = () => assert.fail('Started FrameView')
  gaming.setActive(true)
  gaming.snapshot({ gpu_power_w: 30 })
  const game = gaming.snapshot({ gpu_power_w: 8 })
  assert.equal(game.peaks.gpu, 30)
  const words = []
  const c = createCanvas(240, 240).getContext('2d')
  c.fillText = label => words.push(label)
  const pages = new Pages(macLayout(shipped))
  pages.jump('Gaming')
  drawWheel({ ...sample, game }, pages.current)(c)
  assert.deepEqual(words.slice(0, 2), ['VOLUME', '25%'])
})

test('CT presses and dials reach the Mac layout through the firmware parser', () => {
  const ct = new LoupedeckCTv2({ autoConnect: false })
  const pages = new Pages(macLayout(shipped)), sent = []
  const controls = new Controls(args => sent.push(args))
  ct.on('down', ({ id }) => controls.press(pages, pages.current.buttons[id]))
  for (let id = 0; id < 27; id++) ct.onReceive(Buffer.from([5, 0, 0, id, 0]))
  const shortcuts = sent.filter(args => args[0] === 'shortcut').map(args => args[1])
  assert.ok(shortcuts.length > 10 && shortcuts.every(name => name in macKeys))
})

test('a second bridge is refused and a dead socket is replaced', { skip: windows }, async t => {
  const folder = mkdtempSync(join(tmpdir(), 'hb-'))
  t.after(() => rmSync(folder, { recursive: true }))
  const path = join(folder, 'ct')
  const first = await claim(path)
  assert.ok(first && await listening(path))
  assert.equal(await claim(path), undefined)
  await new Promise(resolve => first.close(resolve))
  // Leave a socket behind the way a killed bridge does.
  spawnSync(process.execPath, ['-e',
    `require('net').createServer().listen(${JSON.stringify(path)}, () => process.kill(process.pid, 'SIGKILL'))`])
  assert.ok(existsSync(path) && !await listening(path))
  const next = await claim(path)
  assert.ok(next && await listening(path))
  next.close()
})

test('open charts are found by their sockets and receive arrange and close', { skip: windows }, async t => {
  const folder = mkdtempSync(join(tmpdir(), 'hb-'))
  const original = process.env.TMPDIR
  process.env.TMPDIR = folder
  t.after(() => {
    if (original === undefined) delete process.env.TMPDIR
    else process.env.TMPDIR = original
    rmSync(folder, { recursive: true })
  })
  const { openCharts, manageCharts } = await import('./charts.js')
  const received = []
  const server = createServer(socket => socket.on('data', data => received.push(data.toString())))
  server.listen(join(folder, 'hardware-bar-chart-cpu'))
  await once(server, 'listening')
  t.after(() => server.close())
  writeFileSync(join(folder, 'hardware-bar-chart-gpu'), '') // a leftover, not a chart
  await manageCharts('arrange')
  assert.deepEqual(openCharts(), ['cpu'])
  await manageCharts('close')
  for (let i = 0; i < 50 && received.length < 2; i++) await new Promise(resolve => setTimeout(resolve, 10))
  assert.deepEqual(received, ['arrange 0 1', 'close'])
})
