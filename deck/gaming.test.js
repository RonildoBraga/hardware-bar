import test from 'node:test'
import assert from 'node:assert/strict'
import { createCanvas } from 'canvas'
import { setTimeout as sleep } from 'node:timers/promises'
import { Controls } from './controls.js'
import { Gaming } from './gaming.js'
import { Pages, keys, buttonColor, drawPanel, drawWheel } from './layout.js'

const sample = {
  cpu_pct: 100, cpu_temp_c: 92, cpu_clock_ghz: 4.8, cpu_power_w: 131,
  gpu_pct: 98, gpu_temp_c: 78, gpu_clock_ghz: 1.85, gpu_power_w: 322, gpu_fan_rpm: 1592,
  gpu_vram_used_gb: 8.2, gpu_vram_total_gb: 10, ram_used_gb: 27, ram_total_gb: 64,
  game: {state:'live', app:'Game', fps:121, low:98, pointLow:76, target:120, avg:112,
    frame:8.26, worst:26, spikes:2, peaks:{gpu:340, cpu:145},
    trace:Array.from({length:240},(_,i)=>i%40===0?26:8), cores:Array(12).fill(80)},
}

test('Gaming toggles back to the same Charts view, stays out of Fn and preserves tiling Solo', () => {
  const pages = new Pages()
  const controls = new Controls(() => assert.fail('sent an external shortcut'))
  const press5 = () => controls.button(pages, 4, true)
  pages.move(-1)
  assert.equal(pages.current.name, 'Edit')
  pages.move(1)
  assert.equal(pages.current.name, 'Status')
  pages.jump('Charts')
  pages.jump('Charts')
  press5()
  assert.equal(pages.current.name, 'Gaming')
  assert.equal(buttonColor(4, pages.current, {}), '#ffffff')
  for (let key=0; key<12; key++) {
    const touch = {target:{screen:'center', key}}
    controls.touch(pages, touch)
    assert.equal(pages.detail, pages.current.tiles[Math.floor(key/2)].action)
    controls.touch(pages, touch)
    assert.equal(pages.detail, undefined)
  }
  press5()
  assert.ok(pages.current.second)
  press5()
  pages.setTiling(true)
  pages.jump('Gaming')
  assert.equal(pages.current.buttons[4], 'tile-solo')
  pages.setTiling(false)
  assert.equal(pages.current.name, 'Charts')
})

test('the wheel still controls volume and mute, and Settings is reachable from Windows', async () => {
  const pages = new Pages(), sent = []
  const controls = new Controls(args => sent.push(args))
  pages.jump('Gaming')
  controls.rotate(pages,{id:'knobCT',delta:2})
  assert.ok(controls.volumeUntil > Date.now())
  await sleep(60)
  controls.touch(pages,{target:{screen:'knob'},x:120,y:120})
  controls.button(pages, 2, true)
  controls.touch(pages,{target:{screen:'center',key:9}})
  assert.deepEqual(sent,[['audio','--vol','4'],['audio','--mute'],['shortcut','settings']])
})

test('unavailable frames never turn into zeroes or stale FPS, power peaks reset', () => {
  const pages = new Pages()
  pages.jump('Gaming')
  const g = new Gaming()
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

test('every Gaming view fits the CT bezel with and without live frames', () => {
  const pages = new Pages()
  pages.jump('Gaming')
  const page = pages.current
  const c = createCanvas(360,270).getContext('2d')
  for (const s of [sample, {}, {game:{state:'unavailable'}}, {...sample,volumePeek:true}]) {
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
