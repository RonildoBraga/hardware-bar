import test from 'node:test'
import assert from 'node:assert/strict'
import {createCanvas} from 'canvas'
import { LoupedeckCTv2 } from 'loupedeck'
import { claimHandoff } from './usb.js'
import { keys, command, defaults, Pages, dial, drawPanel, drawSide, drawWheel, charts, chartSample, pageTarget, detailTarget, tileAt } from './layout.js'

test('only a busy CT consumes the optional sign-in handoff, at most once', () => {
  const startup = {handoff: true}
  const busy = new Error('Opening COM3: Access denied')
  assert.equal(claimHandoff({}, busy), false)
  assert.equal(claimHandoff(startup, new Error('USB not ready')), false)
  assert.equal(claimHandoff(startup, null), false)
  assert.equal(claimHandoff(startup, busy), true)
  assert.equal(claimHandoff(startup, busy), false)
})

test('CT firmware taps inspect CPU locally on Status and launch charts only on Charts', () => {
  const ct = new LoupedeckCTv2({ autoConnect: false })
  const pages = new Pages()
  const commands = []
  const controls = new Controls(args => commands.push(args))
  ct.on('touchstart', e => controls.touch(pages, e.changedTouches[0]))
  ct.on('down', e => controls.press(pages,pages.current.buttons[e.id]))
  ct.onReceive(Buffer.from([9, 0x4d, 0, 0, 0, 105, 0, 45, 1]))
  assert.equal(pages.detail, 'status-cpu')
  assert.deepEqual(commands, [])
  ct.onReceive(Buffer.from([5, 0, 0, 8, 0]))
  assert.equal(pages.detail, undefined)
  ct.onReceive(Buffer.from([9, 0x4d, 0, 0, 0, 105, 0, 45, 2]))
  ct.onReceive(Buffer.from([5, 0, 0, 15, 0]))
  assert.deepEqual(commands, [['bar.charts', 'cpu'], ['bar']])
})

test('Fn navigation wraps and a profile returns to the previous manual page', () => {
  const config = structuredClone(defaults)
  config.pages.push({ ...config.pages[0], name: 'Editor', app: 'Code.exe' })
  const pages = new Pages(config)
  pages.move(-1)
  assert.equal(pages.current.name, 'Editor')
  pages.move(1)
  pages.move(1)
  assert.equal(pages.current.name, 'Charts')
  pages.move(1)
  assert.equal(pages.current.name, 'Windows')
  pages.focus('code.exe')
  assert.equal(pages.current.name, 'Editor')
  pages.focus('')
  assert.equal(pages.current.name, 'Windows')
})

test('a new profile can be previewed, then falls back on focus loss', () => {
  const config = structuredClone(defaults)
  config.pages[1].app = 'Notepad.exe'
  config.active = 1
  const pages = new Pages(config)
  assert.equal(pages.index, 1)
  pages.focus('notepad.exe')
  pages.focus('')
  assert.equal(pages.index, 0)
})

test('customized controls and icons map only to known actions', () => {
  const p = structuredClone(defaults.pages[1])
  p.tiles[0] = {action: 'mute', label: 'Quiet', icon: 'moon', color: 'mint'}
  p.turns.knobCT = 'light2'
  assert.deepEqual(keys({volume_muted: false}, p)[0], ['Quiet', 'Off', '#65dfb5', ['audio','--mute'], 'moon'])
  assert.deepEqual(dial('knobCT', 1, p), ['brightness.client', '2', '2'])
  p.buttons.home = 'unrecognized'
  assert.throws(() => new Pages({active: 0, pages: [p]}), /Invalid page/)
  assert.equal(command('unrecognized'), undefined)
})

test('idle and zero readings are distinct', () => {
  assert.ok(keys({}).every(([,card]) => card.readings.every(r => r.value === '—')))
  assert.equal(keys({cpu_pct: 0})[0][1].readings[0].value, '0%')
  assert.equal(keys({disks: [{temp_c: null}]})[4][1].readings[1].value, '—')
  assert.equal(keys({net_down_mbps: 0.5})[5][1].readings[0].value, '512 KiB/s')
  assert.equal(keys({}).length, 6)
})

const statusSample = {
  cpu_pct: 6, cpu_temp_c: 45, gpu_pct: 65, gpu_temp_c: 70,
  ram_total_gb: 64, ram_used_gb: 32, gpu_vram_total_gb: 8, gpu_vram_used_gb: 2,
  disks: [{label:'P2',activity_pct:99,temp_c:38},{label:'T500',activity_pct:0,temp_c:51}],
  net_down_mbps: 2.5, net_up_mbps: 0.0625,
}

test('Status presents each pair as two labelled readings in physical order', () => {
  const pairs = keys(statusSample).map(([,card]) => card.readings)
  for (const [index, [left,right]] of pairs.entries()) {
    assert.ok(left.icon && right.icon)
    assert.notEqual(left.label, right.label)
    if (index === 4) assert.deepEqual([left.icon,right.icon], ['hard-drive','hard-drive'])
    else assert.notEqual(left.icon, right.icon)
  }
  assert.deepEqual(pairs.flat().map(r => [r.label,r.value]), [
    ['CPU LOAD','6%'],['CPU TEMP','45°C'],['GPU LOAD','65%'],['GPU TEMP','70°C'],
    ['RAM','50%'],['RAM USED','32.0 GB'],['VRAM','25%'],['VRAM USED','2.0 GB'],
    ['P2 NVMe','38°C'],['T500 NVMe','51°C'],['DOWN','2.5 MiB/s'],['UP','64.0 KiB/s'],
  ])
})

test('Status pins both NVMe models even if SATA is hotter or a sensor is unavailable', () => {
  const disks = [
    {label:'BX500-1',temp_c:64,activity_pct:87}, {label:'T500',temp_c:46},
    {label:'BX500-2',temp_c:28}, {label:'P2',temp_c:39},
  ]
  const card = keys({disks})[4][1]
  assert.deepEqual(card.readings.map(r => r.value), ['39°C','46°C'])
  assert.deepEqual(card.rows[0], ['BX500-1','87%','64°C'])
  assert.equal(card.rows.length, 4)
  assert.equal(chartSample({disks})['disk-temps'], 64)
  disks.pop()
  assert.deepEqual(keys({disks})[4][1].readings.map(r => r.value), ['—','46°C'])
  for (const key of [8,9]) assert.equal(tileAt(defaults.pages[0], key), 'status-drives')
})

test('Status icons, labels and readings stay clear of each physical divider', () => {
  const c = createCanvas(360,270).getContext('2d')
  const page = defaults.pages[0]
  const sample = {...statusSample, cpu_pct:120, cpu_temp_c:100, net_down_mbps:1024.7, net_up_mbps:99.9}
  for (const detail of [undefined, ...page.tiles.map(t=>t.action)]) {
    drawPanel(sample,page,[],[],detail)(c)
    const {data} = c.getImageData(0,0,360,270)
    const ink = new Set()
    for (let y=0; y<270; y++) for (let x=0; x<360; x++) {
      const p = 4*(y*360+x)
      if (Math.max(data[p],data[p+1],data[p+2]) < 105) continue
      if (x%90 < 7 || x%90 >= 83 || y%90 < 7 || y%90 >= 83)
        assert.fail((detail || 'Status') + ' crosses bezel at ' + x + ',' + y)
      ink.add([Math.floor(x/90), Math.floor(y/90), Math.floor((y%90)/30)].join(','))
    }
    if (!detail) assert.equal(ink.size, 12 * 3)
  }
})

test('dials have bounded increments and unknown inputs are inert', () => {
  assert.deepEqual(dial('knobCT', -1), ['audio', '--vol', '-2'])
  assert.deepEqual(dial('knobTL', 100), ['brightness.client', '0', '10'])
  assert.equal(dial('other', 1), undefined)
  assert.equal(dial('knobCT', 0), undefined)
})

test('all four displays produce correctly sized RGB565 buffers offline', async () => {
  const ct = new LoupedeckCTv2({ autoConnect: false })
  const sizes = []
  ct.drawBuffer = ({id}, buffer) => sizes.push([id, buffer.length])
  await ct.drawScreen('center', drawPanel({}))
  await ct.drawScreen('left', drawSide(true, {}))
  await ct.drawScreen('right', drawSide(false, {}))
  await ct.drawScreen('knob', drawWheel({}))
  assert.deepEqual(sizes, [['center',194400],['left',32400],['right',32400],['knob',115200]])
})

import { Controls } from './controls.js'
import { alternateView, buttonColor, drawGuide } from './layout.js'
import { setTimeout as sleep } from 'node:timers/promises'

test('all CT inputs, button lights and tiles resolve on every page', async () => {
  const device = new LoupedeckCTv2({ autoConnect: false })
  const dials = [...device.knobs, 'knobCT']
  const controls = ['prev', 'next', 'keys', 'guide']
  const assigned = a => controls.includes(a) || !!command(a) || !!pageTarget(a) || !!detailTarget(a)
  for (const page of [...defaults.pages, alternateView(defaults.pages[1])]) {
    for (const id of [...device.buttons, ...dials])
      assert.ok(assigned(page.buttons[id]), page.name + ' ' + id)
    for (const id of device.buttons)
      assert.notEqual(buttonColor(id, page, {}), '#000000')
    for (const id of dials) {
      for (const n of [-1, 1])
        assert.ok(dial(id, n, page))
    }
    for (let key=0; key<12; key++) assert.ok(assigned(tileAt(page, key)))
    assert.ok(page.tiles.every(t => assigned(t.action)))
    device.drawBuffer = (_, buffer) => assert.equal(buffer.length, 360 * 270 * 2)
    await device.drawScreen('center', drawPanel({}, page))
    await device.drawScreen('center', drawGuide(page))
  }
})

test('real packet parser routes all 27 press codes, including the arrow cluster', () => {
  const ct = new LoupedeckCTv2({autoConnect:false})
  const sent = [], ids = []
  const controls = new Controls(args => sent.push(args))
  ct.on('down', ({id}) => {
    ids.push(id)
    const pages = new Pages()
    controls.press(pages, pages.current.buttons[id])
  })
  for (let i=0; i<27; i++) ct.onReceive(Buffer.from([5,0,0,i,0]))
  assert.equal(new Set(ids).size,27)
  assert.deepEqual(sent.filter(a=>a[0]==='shortcut').map(a=>a[1]),
    ['reset','new-tab','reopen','play','settings','task-manager','undo','enter','save','up','left','down','right','escape'])
  assert.deepEqual(sent.filter(a=>a[0]==='tiling'), [['tiling','toggle']])
})

test('round buttons select pages by number, repeat safely and light only the active page white', () => {
  const ct = new LoupedeckCTv2({autoConnect:false})
  const pages = new Pages()
  const controls = new Controls(() => assert.fail('Page selection dispatched a command'))
  ct.on('down', ({id}) => controls.press(pages, pages.current.buttons[id]))
  const names = ['Status', 'Charts', 'Windows', 'Edit']
  for (let from = 0; from < names.length; from++) {
    for (let dest = 0; dest < names.length; dest++) {
      pages.select(from)
      controls.press(pages,'guide')
      for (let n=0; n<2; n++) ct.onReceive(Buffer.from([5,0,0,7+dest,0]))
      assert.equal(controls.guide, false)
      assert.equal(pages.current.name, names[dest])
      for (let i=0; i<4; i++) assert.equal(buttonColor(i,pages.current,{}) === '#ffffff', i === dest)
      if (from !== dest && dest === 3) {
        controls.press(pages, 'keys')
        assert.equal(pages.current.name, names[from])
      }
    }
  }
})

test('each touch action has one home and no physical button duplicates it', () => {
  const physical = Object.values(defaults.buttons)
  for (const id of Object.keys(defaults.turns)) {
    for (const step of [-1,1]) {
      const [type, action] = dial(id,step)
      if (type === 'shortcut') physical.push(action)
    }
  }
  assert.equal(new Set(physical).size,physical.length)
  const actions = new Set(physical)
  for (const page of defaults.pages) {
    assert.deepEqual(page.buttons,defaults.buttons)
    assert.deepEqual(page.turns,defaults.turns)
    assert.deepEqual([4,5,6,7].map(id => page.buttons[id]), ['settings', 'output', 'task-manager', 'tile-toggle'])
    for (const {action} of page.tiles) {
      assert.ok(!actions.has(action), 'Duplicate action ' + action)
      actions.add(action)
    }
  }
})

test('both halves of every Status card show live local details and return without PC input', async () => {
  const pages = new Pages()
  const controls = new Controls(() => assert.fail('Status sent an external command'))
  const ct = new LoupedeckCTv2({autoConnect:false})
  ct.drawBuffer = (_, buffer) => assert.equal(buffer.length, 360 * 270 * 2)
  const tap = key => controls.touch(pages, {target:{screen:'center',key}})
  for (let key=0; key<12; key++) {
    tap(key)
    assert.equal(pages.detail, pages.current.tiles[Math.floor(key/2)].action)
    await ct.drawScreen('center',drawPanel({},pages.current,[],[],pages.detail))
    if (key%2 === 0) tap(11)
    else controls.press(pages,'escape')
    assert.equal(pages.detail,undefined)
  }
  tap(1)
  controls.press(pages,pages.current.buttons[0])
  assert.equal(pages.detail,undefined)
})

test('wide shortcuts cover exactly their visible cells and cannot wrap across a row', () => {
  const [,,windows,edit] = defaults.pages
  assert.deepEqual(Array.from({length:12},(_,i)=>tileAt(windows,i)), [
    'snap-left','maximize','restore','snap-right','task-view','task-view','desktop','desktop',
    'explorer','explorer','search','snip',
  ])
  assert.deepEqual([0,1,2,3].map(i=>tileAt(edit,i)),['copy','copy','paste','paste'])
  assert.equal(tileAt(edit,12),undefined)
  const config = structuredClone(defaults)
  config.pages[2].tiles[3].span = 2
  assert.throws(() => new Pages(config), /Invalid page/)
  config.pages[2].tiles.pop()
  delete config.pages[2].tiles[3].span
  assert.throws(() => new Pages(config), /Invalid page/)
})

test('button 2 alternates five paired charts at a time and keeps both tools in place', () => {
  const pages = new Pages(), sent = []
  const controls = new Controls(args => sent.push(args))
  const views = [['cpu','gpu','cpu-temp','gpu-temp','ram'],['disk','disk-temps','cpu-gpu','temps','net']]
  assert.deepEqual(new Set(views.flat()),charts)
  const ct = new LoupedeckCTv2({autoConnect:false})
  ct.on('down', ({id}) => controls.press(pages,pages.current.buttons[id]))
  ct.on('touchstart', e => controls.touch(pages,e.changedTouches[0]))
  const pressTwo = () => ct.onReceive(Buffer.from([5,0,0,8,0]))
  for (const [i,metrics] of views.entries()) {
    pressTwo()
    assert.equal(!!pages.current.second,i===1)
    assert.equal(pages.index,1)
    assert.equal(buttonColor(1,pages.current,{}),'#ffffff')
    for (let key=0; key<12; key++) {
      const x=105+90*(key%4), y=45+90*Math.floor(key/4)
      for (const cmd of [0x4d,0x6d]) ct.onReceive(Buffer.from([9,cmd,0,0,x>>8,x&255,0,y,1]))
    }
    assert.deepEqual(sent.splice(0), [
      ...metrics.flatMap(metric=>[['bar.charts',metric],['bar.charts',metric]]),
      ['charts','arrange'],['charts','close'],
    ])
  }
  pressTwo()
  assert.equal(tileAt(pages.current,0),'cpu')
  pressTwo()
  controls.press(pages,'next')
  assert.equal(pages.current.name,'Windows')
  pressTwo()
  assert.equal(tileAt(pages.current,0),'cpu')
  assert.deepEqual(sent,[])
})

test('chart labels and values cover every line including missing or idle sensors', () => {
  const first = defaults.pages[1], second = alternateView(first)
  const values = page => keys(statusSample,page).slice(0,5).map(row=>row[1])
  assert.deepEqual(values(first),[['6%'],['65%'],['45°C'],['70°C'],['50%']])
  assert.deepEqual(values(second),[['99%'],['51°C'],['6%','65%'],['45°C','70°C','51°C'],['2.5 MiB/s','64.0 KiB/s']])
  assert.deepEqual(keys({cpu_pct:0},second)[2][1],['0%','—'])
  const invalid = structuredClone(defaults)
  invalid.pages[1].alternateTiles.pop()
  assert.throws(()=>new Pages(invalid),/Invalid page size/)
})

test('chart history changes only the graph square and open windows have an indicator', async () => {
  const pages = new Pages()
  pages.jump('Charts')
  const history = [chartSample({cpu_pct:10}), chartSample({}), chartSample({cpu_pct:0,disks:[{temp_c:null},{temp_c:42}]})]
  assert.equal(history[2].cpu,0)
  assert.equal(history[1]['disk-temps'],null)
  assert.equal(history[2]['disk-temps'],42)
  const ct = new LoupedeckCTv2({autoConnect:false})
  const frames = []
  ct.drawBuffer = (_, buffer) => frames.push(buffer)
  for (const opened of [[],['cpu']]) await ct.drawScreen('center',drawPanel(statusSample,pages.current,history,opened))
  assert.equal(frames[0].length, 360 * 270 * 2)
  assert.equal(frames[0].equals(frames[1]), false)
  const c = createCanvas(360,270).getContext('2d')
  drawPanel(statusSample,pages.current,history)(c)
  const left = c.getImageData(0,0,90,90).data
  const right = c.getImageData(90,0,90,90).data
  drawPanel(statusSample,pages.current,[...history,chartSample(statusSample)])(c)
  assert.deepEqual(c.getImageData(0,0,90,90).data,left)
  assert.notDeepEqual(c.getImageData(90,0,90,90).data,right)
})

test('both chart views, Windows, Edit and the guide respect all raised dividers', () => {
  const c = createCanvas(360,270).getContext('2d')
  const [,first,win,edit] = defaults.pages
  const s = {...statusSample, net_down_mbps:1023.9,cpu_pct:121,gpu_temp_c:102}
  const history = [chartSample(s),chartSample({}),chartSample(statusSample)]
  for (const page of [first,alternateView(first),win,edit,undefined]) {
    const draw = page ? drawPanel(s,page,history,[...charts]) : drawGuide(first)
    draw(c)
    const {data} = c.getImageData(0,0,360,270)
    const cells = new Set()
    for (let y=0;y<270;y++) for (let x=0;x<360;x++) {
      const p=4*(y*360+x)
      if (Math.max(data[p],data[p+1],data[p+2]) < 105) continue
      if (x%90 < 7 || x%90 >= 83 || y%90 < 7 || y%90 >= 83)
        assert.fail((page?.name || 'Guide')+' crosses bezel at '+x+','+y)
      cells.add(Math.floor(x/90)+4*Math.floor(y/90))
    }
    assert.equal(cells.size,12)
  }
})

test('bottom right scrolls on every page, caps fast turns and stays quiet in the guide', async () => {
  const pages = new Pages(), sent = []
  const controls = new Controls(args => sent.push(args))
  for (const page of defaults.pages) {
    assert.deepEqual(dial('knobBR', -1, page),['scroll','1'])
    assert.deepEqual(dial('knobBR', 9, page),['scroll','-5'])
  }
  controls.rotate(pages,{id:'knobBR',delta:2})
  controls.rotate(pages,{id:'knobBR',delta:-1})
  await sleep(60)
  controls.press(pages,pages.current.buttons.knobBR)
  controls.rotate(pages,{id:'knobBR',delta:-2})
  await sleep(60)
  assert.equal(pages.index,0)
  assert.deepEqual(sent,[['scroll','-1']])
})

test('guide and keyboard navigation consume touches without leaking shortcuts', () => {
  const pages = new Pages()
  const sent = []
  const controls = new Controls(args => sent.push(args))
  controls.press(pages, pages.current.buttons.knobBR)
  assert.equal(controls.guide,true)
  controls.touch(pages,{target:{screen:'center',key:0}})
  assert.equal(controls.guide,false)
  controls.press(pages,'next')
  controls.press(pages,'keys')
  assert.equal(pages.current.name,'Edit')
  controls.press(pages,'keys')
  assert.equal(pages.current.name,'Charts')
  assert.deepEqual(sent,[])
})

test('wheel ignores the rim, debounces mute and cancels pending turns on disconnect', async () => {
  const pages = new Pages(), sent = []
  const controls = new Controls(args=>sent.push(args))
  controls.touch(pages,{target:{screen:'knob'},x:235,y:120})
  assert.deepEqual(sent,[])
  controls.touch(pages,{target:{screen:'knob'},x:120,y:120})
  controls.press(pages,'mute')
  controls.rotate(pages,{id:'knobCT',delta:1})
  controls.rotate(pages,{id:'knobCT',delta:1})
  await sleep(60)
  controls.rotate(pages,{id:'knobTL',delta:3})
  controls.disconnect()
  await sleep(100)
  assert.deepEqual(sent,[['audio','--mute'],['audio','--vol','4']])
})

test('navigation dials support both directions and skip limits', () => {
  const page = defaults.pages[0]
  for(const [id, back, forward] of [
    ['knobTR','back','forward'],['knobCL','zoom-out','zoom-in'],['knobBL','prev-tab','next-tab'],['knobCR','track-','track+']
  ]) {
    assert.deepEqual(dial(id, -1, page),['shortcut',back])
    assert.deepEqual(dial(id, 1, page),['shortcut',forward])
  }
  const sent = [], controls = new Controls(a=>sent.push(a))
  for(let i=0;i<8;i++) controls.rotate(new Pages(), {id:'knobCR',delta:3})
  assert.equal(sent.length,1)
})
