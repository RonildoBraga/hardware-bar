import test from 'node:test'
import assert from 'node:assert/strict'
import { createCanvas } from 'canvas'
import { setTimeout as sleep } from 'node:timers/promises'
import { Controls } from './controls.js'
import { Gaming } from './gaming.js'
import { mac } from './platform.js'
import { gameCard, performanceColor } from './game-cards.js'
import catalog from './catalog.json' with { type: 'json' }
import { Pages, keys, buttonColor, drawPanel, drawWheel } from './layout.js'

const sample = {
  cpu_pct: 100, cpu_temp_c: 92, cpu_clock_ghz: 4.8, cpu_power_w: 131,
  gpu_pct: 98, gpu_temp_c: 78, gpu_clock_ghz: 1.85, gpu_power_w: 322, gpu_fan_rpm: 1592,
  gpu_vram_used_gb: 8.2, gpu_vram_total_gb: 10, ram_used_gb: 27, ram_total_gb: 64,
  game: {state:'live', app:'Game', fps:121, low:98, pointLow:76, target:120, avg:112,
    frame:8.26, worst:26, spikes:2, peaks:{gpu:340, cpu:145},
    trace:Array.from({length:240},(_,i)=>i%40===0?26:8), cores:Array(12).fill(80)},
}

test('Gaming is page 3 and can be selected with Fn or its round button even during tiling', () => {
  const pages = new Pages()
  const controls = new Controls(() => assert.fail('Unexpected desktop command'))
  pages.move(-1)
  assert.equal(pages.current.name, 'Desktop')
  pages.move(-1)
  assert.equal(pages.current.name, 'Gaming')
  controls.button(pages, 2, true)
  assert.equal(buttonColor(2,pages.current,{}),'#ffffff')
  for (let key=0; key<12; key++) {
    const touch = {target:{screen:'center', key}}
    controls.touch(pages, touch)
    assert.equal(pages.detail, pages.current.tiles[Math.floor(key/2)].action)
    controls.touch(pages, touch)
    assert.equal(pages.detail, undefined)
  }
  pages.setTiling(true)
  controls.button(pages, 2, true)
  assert.equal(pages.current.name, 'Gaming')
  assert.equal(pages.current.buttons[4], 'tile-solo')
  pages.setTiling(false)
  assert.equal(pages.current.name, 'Gaming')
})

test('Gaming exposes hitches, power, average and the FPS sparkline', () => {
  const history = [null, 110, 121]
  const s = {...sample, game:{...sample.game,history,avg:115}}
  assert.equal(gameCard('game-frame',s).readings[1].value,'2')
  assert.equal(gameCard('game-gpu',s).readings[1].value,'322 W')
  assert.equal(gameCard('game-cpu',s).readings[1].value,'131 W')
  const avg = gameCard('game-history',s)
  assert.equal(avg.readings[0].value,'115')
  assert.deepEqual(avg.readings[1].fpsHistory,history)
  assert.deepEqual(avg.rows.slice(2),[['Lowest','110'],['Highest','121']])
})

test('the Gaming wheel controls volume and mute, and Desktop opens the clipboard', async () => {
  const pages = new Pages(), sent = []
  const controls = new Controls(args => sent.push(args))
  pages.jump('Gaming')
  controls.rotate(pages,{id:'knobCT',delta:2})
  assert.ok(controls.volumeUntil > Date.now())
  await sleep(60)
  controls.touch(pages,{target:{screen:'knob'},x:120,y:120})
  controls.button(pages, 3, true)
  controls.touch(pages,{target:{screen:'center',key:10}})
  assert.deepEqual(sent,[['audio','--vol','4'],['audio','--mute'],['shortcut','clipboard']])
})

test('unavailable frames never turn into zeroes or stale FPS, power peaks reset', { skip: mac }, () => {
  const pages = new Pages()
  pages.jump('Gaming')
  const g = new Gaming('', '', true)
  g.start = () => {}
  g.setActive(true)
  g.data = sample.game
  assert.equal(g.snapshot(sample).fps,121)
  g.updated -= 5000
  const stale = g.snapshot({gpu_power_w: 50})
  assert.equal(stale.state,'unavailable')
  assert.equal(stale.peaks.gpu,322)
  const cards = keys({...sample,game:stale}, pages.current)
  assert.equal(cards[0][1].readings[0].value,'—')
  assert.equal(cards[2][1].readings[0].value,'98%')
  g.setActive(false)
  assert.equal(g.snapshot(sample), undefined)
  g.setActive(true)
  assert.equal(g.snapshot({gpu_power_w:50}).peaks.gpu,50)
})

test('FPS reset is confined to its labeled square, and other taps still return', { skip: mac }, () => {
  const pages = new Pages(), sent = []
  const controls = new Controls(args => sent.push(args))
  const tap = key => controls.touch(pages, {target:{screen:'center',key}})
  pages.jump('Gaming')
  tap(2)
  assert.equal(pages.detail, 'game-frame')
  tap(2)
  tap(1)
  assert.equal(pages.detail, 'game-fps')
  tap(2)
  assert.equal(pages.detail, 'game-fps')
  assert.deepEqual(sent, [['game-reset']])
  tap(3)
  assert.equal(pages.detail, undefined)
  pages.jump('System')
  tap(0)
  tap(3)
  assert.deepEqual(sent, [['game-reset']])
})

test('reset drops queued readings, waits for fresh power readings and keeps the worker', () => {
  const g = new Gaming('', '', true)
  const writes = []
  g.start = () => {}
  g.setActive(true)
  g.child = {stdin:{writable:true, write:cmd => writes.push(cmd)}}
  g.receive({...sample.game,target:60})
  g.snapshot(sample)
  g.reset()
  g.reset()
  assert.deepEqual(writes, ['R'])
  g.receive(sample.game)
  const pending = g.snapshot(sample,false)
  assert.equal(pending.target,60)
  assert.equal(pending.fps,undefined)
  assert.equal(pending.cleared,true)
  assert.deepEqual(pending.peaks,{})
  g.receive({state:'waiting',target:60,reset:true})
  g.receive({state:'live',target:60,fps:51})
  const fresh = g.snapshot({cpu_power_w:65, gpu_power_w:210})
  assert.equal(fresh.fps,51)
  assert.deepEqual(fresh.peaks,{cpu:65,gpu:210})
})

test('VRAM pressure tracks capacity, including exact thresholds and unavailable sensors', () => {
  for (const [used, color, label] of [[0,'purple','VRAM 0%'],[7.9,'purple','VRAM 79%'],
    [8,'gold','VRAM 80%'],[9,'rose','VRAM 90%'],[10.1,'rose','VRAM 100%']]) {
    const card = gameCard('game-memory',{...sample,gpu_vram_used_gb:used})
    assert.equal(card.readings[0].color,catalog.colors[color])
    assert.equal(card.readings[0].label,label)
    assert.equal(card.memory[0].free,Math.max(0,10-used).toFixed(1)+' GB')
  }
  const missing = gameCard('game-memory', {gpu_vram_used_gb:7, gpu_vram_total_gb:0})
  assert.equal(missing.readings[0].meter,undefined)
  assert.equal(missing.memory[0].free,'—')
})

test('Gaming bounds CPU load in both views and compares FPS with the selected target', () => {
  for (const [raw,display] of [[138.4,'100%'],[-1,'0%'],[74.1,'74%'],[null,'—']]) {
    const s = {...sample, cpu_pct:raw}
    const cpu = gameCard('game-cpu',s)
    assert.equal(cpu.readings[0].value,display)
    assert.equal(cpu.stats[0][1],display)
    assert.equal(gameCard('game-cpu',{cpu_pct:raw}).rows[1][1],display)
    assert.equal(s.cpu_pct,raw)
  }
  assert.equal(performanceColor(51,60),catalog.colors.gold)
  assert.equal(performanceColor(51,120),catalog.colors.rose)
  assert.equal(gameCard('game-frame',{game:{target:60}}).stats[1][1],'16.7 ms')
})

test('every Gaming view fits the CT bezel with and without live frames', () => {
  const pages = new Pages()
  pages.jump('Gaming')
  const page = pages.current
  const c = createCanvas(360,270).getContext('2d')
  const flight = {...sample,cpu_pct:138.4,gpu_vram_used_gb:10,
    game:{...sample.game,app:'FlightSimulator2024',target:60,cleared:true}}
  for (const s of [sample, flight, {}, {game:{state:'unavailable'}}, {...sample,volumePeek:true}]) {
    drawWheel(s,page,4,5)(c)
    for (const detail of [undefined,...page.tiles.map(t=>t.action)]) {
      drawPanel(s,page,[],[],detail)(c)
      const {data} = c.getImageData(0,0,360,270)
      for (let y=0;y<270;y++) for (let x=0;x<360;x++) {
        const p=4*(y*360+x)
        if (Math.max(data[p],data[p+1],data[p+2]) < 105) continue
        if (x%90 < 7 || x%90 >= 83 || y%90 < 7 || y%90 >= 83)
          assert.fail((detail || 'Gaming')+' crosses bezel at '+x+','+y)
      }
    }
  }
})
