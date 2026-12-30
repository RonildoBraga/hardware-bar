import test from 'node:test'
import assert from 'node:assert/strict'
import { createCanvas } from 'canvas'
import { EventEmitter } from 'node:events'
import { FanLink } from './fan-link.js'
import { Controls } from './controls.js'
import { Pages, buttonColor, chartSample, keys, drawPanel, drawWheel } from './layout.js'
import { mac } from './platform.js'

const sample = {
  cpu_temp_c: 48, gpu_temp_c: 49, cpu_pct: 15, gpu_pct: 20,
  case_fans: [[2, 628]], case_fan_pcts: {2: 16.1}, aio_rpm: 2394, aio_pct: 80,
  gpu_fan_rpm: 500, gpu_fan_rpms: {1: 0, 2: 1000}, gpu_fan_pcts: {1: 0, 2: 53},
}
const pages = new Pages()
pages.jump('Cooling')
const page = pages.current
const history = [chartSample({...sample, aio_rpm: 2412}), chartSample({}), chartSample(sample)]

test('Cooling preserves real zeros, separate fans and missing or cached samples', { skip: mac }, () => {
  const cards = s => keys(s, page, history).map(row => row[1])
  const current = cards(sample)
  assert.deepEqual(current.map(c => c.value), ['48°C','49°C','628 rpm','2394 rpm','0 rpm','1000 rpm'])
  assert.deepEqual(current.map(c => c.caption), ['TEMP','TEMP','LEVEL 16%','LEVEL 80%','LEVEL 0%','LEVEL 53%'])
  assert.deepEqual(current.map(c => c.busy), ['BUSY 15%','BUSY 20%',undefined,undefined,undefined,undefined])
  assert.deepEqual(current[3].rows.slice(-2), [['Low','2394 rpm'],['High','2412 rpm']])
  assert.deepEqual(current[3].rows[1], ['Level','80%','80–100%'])
  assert.equal(cards({...sample, aio_pct:100})[3].caption, 'LEVEL 100%')
  assert.equal(cards({...sample, aio_pct:79})[3].caption, 'CHECK 79%')
  assert.equal(cards({...sample, aio_pct:101})[3].caption, 'CHECK 101%')
  const cached = {...sample, lhm_cached: true}
  assert.deepEqual(cards(cached).map(c => c.value), ['—','49°C','—','—','—','—'])
  assert.equal(chartSample(cached)['cool-case'], undefined)
  assert.equal(chartSample(cached)['cool-gpu'], 49)
  assert.equal(cards({gpu_fan_rpm: 500, gpu_fan_rpms: {2: 1000}})[4].value, '—')
  assert.equal(cards({})[2].caption, 'LEVEL —')
})

test('all twelve Cooling squares open local details without controlling a fan', () => {
  const p = new Pages()
  const controls = new Controls(() => assert.fail('Cooling dispatched a command'))
  const press2 = () => controls.button(p, 1, true)
  press2()
  for (let key = 0; key < 12; key++) {
    const tap = () => controls.touch(p, {target:{screen:'center', key}})
    tap()
    assert.equal(p.detail, page.tiles[Math.floor(key/2)].action)
    if (key % 3 === 0) tap()
    else if (key % 3 === 1) press2()
    else controls.press(p, 'escape')
    assert.equal(p.detail, undefined)
  }
})

test('small movements, reversals and pauses never arm a mode', () => {
  const wheel = new Controls(() => assert.fail('accidental mode change')).cooling
  const auto = {mode:'Auto',message:'Auto'}
  wheel.update(page,auto,0)
  for (const [time, delta] of [[0,1],[10,1],[20,3],[25,-5],[30,5],[280,2],[310,3],[700,1]]) {
    wheel.turn(page,delta,time)
    assert.equal(wheel.choice,undefined)
    assert.equal(wheel.selected,'Auto')
  }
  wheel.update(page,auto,1050)
  assert.equal(wheel.motion,undefined)
})

test('six ticks select one mode per turn and apply after the last tick', () => {
  for (const [delta, expected] of [[1,'Quiet'],[-1,'Manual']]) {
    const sent = []
    const wheel = new Controls(args => sent.push(args)).cooling
    const auto = {mode:'Auto',message:'Auto'}
    wheel.update(page,auto,0)
    for (const time of [0, 12, 27, 100, 250, 360, 385, 540]) {
      const ticks = time === 540 ? 24 : time === 385 ? -1 : 1
      wheel.turn(page,ticks * delta,time)
      wheel.update(page,auto,time)
      assert.equal(wheel.selected,time < 360 ? 'Auto' : expected)
    }
    wheel.update(page,auto,839)
    assert.deepEqual(sent,[])
    wheel.update(page,auto,840)
    wheel.update(page,auto,920)
    assert.deepEqual(sent,[['fan-profile',expected]])
  }
})

test('partial motion cannot carry across taps, page changes or sensor faults', () => {
  const wheel = new Controls(() => assert.fail('unexpected command')).cooling
  const auto = {mode:'Auto',message:'Auto'}
  wheel.update(page,auto,0)
  wheel.turn(page,5,0)
  wheel.tap()
  wheel.turn(page,5,20)
  assert.equal(wheel.choice,undefined)
  wheel.update({name:'System'},auto,30)
  wheel.update(page,auto,40)
  wheel.turn(page,5,50)
  assert.equal(wheel.choice,undefined)
  wheel.update(page,{...auto,message:'Stale sensors'},60)
  wheel.turn(page,1,70)
  assert.equal(wheel.choice,undefined)
})

test('a deliberate reversal can correct the selection before Boost applies', () => {
  const sent = []
  const wheel = new Controls(args => sent.push(args)).cooling
  const balanced = {mode:'Balanced',message:'Active'}
  wheel.update(page,balanced,0)
  wheel.turn(page,4,0)
  wheel.turn(page,2,70)
  assert.equal(wheel.selected,'Boost')
  wheel.turn(page,-1,130)
  assert.equal(wheel.selected,'Boost')
  wheel.turn(page,-5,150)
  assert.equal(wheel.selected,'Balanced')
  wheel.update(page,balanced,900)
  assert.ok(sent.every(([,mode]) => mode === 'Balanced'))
})

test('separate nudges select on pause, skip Boost when passing it and wrap to Manual', () => {
  const p = new Pages(), sent = []
  const controls = new Controls(args=>sent.push(args))
  const wheel = controls.cooling
  const auto = {mode:'Auto',message:'Auto'}
  p.jump('Cooling')
  wheel.update(p.current,auto,0)
  wheel.turn(p.current,6,0)
  wheel.turn(p.current,6,250)
  wheel.update(p.current,auto,549)
  assert.deepEqual(sent,[])
  wheel.update(p.current,auto,550)
  assert.deepEqual(sent,[['fan-profile','Balanced']])
  const balanced={mode:'Balanced',message:'Active'}
  wheel.update(p.current,balanced,550)
  wheel.turn(p.current,6,600)
  wheel.update(p.current,balanced,1200)
  assert.equal(wheel.selected,'Boost')
  wheel.turn(p.current,6,1200)
  wheel.update(p.current,balanced,1500)
  assert.deepEqual(sent.splice(1),[['fan-profile','Manual']])
  wheel.update(p.current,{mode:'Manual',message:'Active'},1600)
  wheel.turn(p.current,6,1600)
  wheel.update(p.current,{mode:'Manual',message:'Active'},1900)
  assert.deepEqual(sent.at(-1),['fan-profile','Auto'])
  wheel.update(p.current,auto,2000)
  wheel.turn(p.current,-6,2000)
  assert.equal(wheel.selected,'Manual')
  wheel.turn(p.current,-6,2250)
  wheel.update(p.current,auto,2949)
  assert.equal(sent.at(-1)[1],'Auto')
  wheel.update(p.current,auto,2950)
  assert.deepEqual(sent.at(-1),['fan-profile','Boost'])
})

test('Manual center taps switch between speed and mode turns without releasing the profile', () => {
  const p = new Pages(), sent = []
  const controls = new Controls(args => sent.push(args))
  const tap = () => controls.touch(p,{target:{screen:'knob'}, x:120, y:120})
  const turn = delta => controls.rotate(p,{id:'knobCT',delta})
  const wheel = controls.cooling
  p.jump('Cooling')
  wheel.update(p.current,{mode:'Manual',message:'Active',manual:30})
  tap(); tap() // bounce
  turn(1); turn(-2)
  assert.equal(wheel.editing,true)
  assert.deepEqual(sent,[['fan-step',1],['fan-step',-2]])
  controls.cooldowns.clear()
  tap()
  assert.equal(wheel.editing,false)
  turn(1)
  assert.equal(wheel.choice,undefined)
  turn(5)
  wheel.update(p.current,wheel.fan,wheel.choice.due)
  assert.deepEqual(sent.at(-1),['fan-profile','Auto'])
  controls.button(p,0,true)
  tap()
  assert.deepEqual(sent.at(-1),['audio','--mute'])
})

test('page changes, blocked refresh, faults and stale links clear pending modes and speed edits', () => {
  const p = new Pages()
  const controls = new Controls(() => assert.fail('Unexpected delayed command'))
  const w = controls.cooling, auto={mode:'Auto', message:'Auto'}
  p.jump('Cooling')
  w.update(p.current,auto)
  w.turn(p.current,6,0)
  w.update(p.current,auto,2000)
  assert.equal(w.choice,undefined)
  w.turn(p.current,-6,2001)
  w.tap()
  w.update(p.current,{mode:'Auto',message:'Link lost'},2400)
  assert.equal(w.editing,false)
  w.update(p.current,auto)
  w.turn(p.current,6,2500)
  p.jump('Desktop')
  w.update(p.current,auto,3000)
  p.jump('Cooling')
  w.update(p.current,{mode:'Manual',message:'Active'})
  w.tap()
  assert.equal(w.editing,true)
  w.update(p.current,{mode:'Auto',message:'Link offline'})
  w.turn(p.current,1)
  assert.equal(w.editing,false)
  assert.equal(w.choice,undefined)
  const ctx=createCanvas(240,240).getContext('2d')
  for(const mode of ['Auto','Quiet','Balanced','Boost','Manual']) {
    const fan={mode,manual:30,message:'Active'}
    drawWheel({...sample,fan,fanEditing:mode==='Manual'},p.current)(ctx)
    drawWheel({...sample,fan,fanPending:mode},p.current)(ctx)
  }
})

test('button 2 signals an override or fault, and a recovery tap only requests Auto', () => {
  const p = new Pages(), sent = []
  const controls = new Controls(args => sent.push(args))
  const light = (mode,message) => buttonColor(1,p.current,{fan:{mode,message}})
  assert.equal(new Set([light('Auto','Auto'),light('Quiet','Active'),light('Auto','Link lost')]).size,3)
  p.jump('Cooling')
  for (const message of ['Link offline','Auto','Link lost']) {
    controls.cooldowns.clear()
    controls.cooling.update(p.current,{mode:'Auto',message})
    controls.touch(p,{target:{screen:'knob'}, x:120, y:120})
  }
  assert.deepEqual(sent,[['fan-profile','Auto']])
})

test('an interrupted mode shows as resuming and is not dropped by the wheel', () => {
  const shown = fan => {
    const words = []
    const c = new Proxy({}, { get: (o, k) => k in o ? o[k] : k === 'fillText' ? w => words.push(w) :
      k === 'measureText' ? () => ({width: 50}) : () => {} })
    drawWheel({...sample, fan, fanEditing: false}, page)(c)
    return words
  }
  const resuming = {mode:'Manual',target:0,seconds:0,message:'Resuming',manual:60}
  assert.ok(shown(resuming).includes('RESUMING'))
  assert.ok(shown({...resuming, target:84, message:'Heat guard'}).includes('Cooling at 84%'))
  assert.ok(shown({...resuming, target:60, message:'Active'}).includes('Set 60%'))
  const sent = []
  const wheel = new Controls(args => sent.push(args)).cooling
  const active = {mode:'Manual',message:'Active'}
  wheel.update(page,active,0)
  wheel.turn(page,6,0)
  wheel.update(page,{...active,message:'Resuming'},100)
  wheel.update(page,{...active,message:'Resuming'},300)
  assert.deepEqual(sent,[['fan-profile','Auto']])
})

test('stale samples close the local fan link and reconnect never replays a command', () => {
  const sent = []
  let socket
  const link = new FanLink(() => {
    socket = new EventEmitter()
    socket.writable = true
    socket.write = b => sent.push(b)
    socket.destroy = () => {socket.writable=false}
    return socket
  })
  link.tick(true); socket.emit('connect')
  link.select('Quiet')
  socket.emit('data','Auto|0|0|Auto|0\n')
  link.select('invalid'); link.select('Gaming'); link.adjust(1); link.select('Balanced')
  socket.emit('data','Balanced|25|0|Act')
  socket.emit('data','ive|0\n')
  assert.equal(link.state.target,25)
  assert.equal(link.timing,undefined)
  socket.emit('data','Balanced|25|0|Active|0|320,2010,0,110,990,Storage,705\n'.repeat(12))
  assert.deepEqual(link.timing,{ageMs:320,peakAgeMs:2010,gaps:0,coolingMs:110,scanMs:990,slowest:'Storage',slowestMs:705})
  assert.equal(link.state.target,25)
  link.tick(false)
  assert.equal(link.timing,undefined)
  assert.equal(socket.writable,false)
  link.select('Boost')
  link.next=0; link.tick(true); socket.emit('connect')
  assert.deepEqual(sent,['.','B','.'])
  socket.emit('data','Auto|0|0|Auto|0\n')
  link.select('Manual')
  socket.emit('data','Manual|30|0|Active|30\n')
  link.adjust(2); link.adjust(-1)
  assert.deepEqual(sent.slice(-3),['M','++','-'])
  socket.emit('data','Manual|0|0|Active|0\n')
  assert.equal(link.state.manual,0)
  assert.equal(link.state.message,'Active')
  link.adjust(1)
  assert.equal(sent.at(-1),'+')
  socket.emit('data','Manual|30|0|Active|101\n')
  assert.equal(link.state.message,'Link offline')
})

test('Cooling uses the second square for history and stays within the physical dividers', () => {
  const c = createCanvas(360,270).getContext('2d')
  const full = Array.from({length:60}, (_, i) => chartSample({...sample, cpu_temp_c: 40 + i}))
  drawPanel(sample,page,history)(c)
  const left = c.getImageData(0,0,90,90).data
  const right = c.getImageData(90,0,90,90).data
  for (const detail of [undefined, ...page.tiles.map(t=>t.action)]) {
    drawPanel(sample,page,full,[],detail)(c)
    if (!detail) {
      assert.deepEqual(c.getImageData(0,0,90,90).data, left)
      assert.notDeepEqual(c.getImageData(90,0,90,90).data, right)
    }
    const {data} = c.getImageData(0,0,360,270)
    for (let y=0;y<270;y++) for (let x=0;x<360;x++) {
      const i=(y*360+x)*4
      if (Math.max(data[i],data[i+1],data[i+2]) < 105) continue
      if (x%90<7 || x%90>=83 || y%90<7 || y%90>=83)
        assert.fail((detail || 'Cooling') + ' crosses bezel at ' + x + ',' + y)
    }
  }
})
