import test from 'node:test'
import assert from 'node:assert/strict'
import {createCanvas} from 'canvas'
import { LoupedeckCTv2 } from 'loupedeck'
import {Controls} from './controls.js'
import {Pages, tileAt, buttonColor, drawPanel, drawGuide, drawWheel, drawSide, dial, reading} from './layout.js'

function setup() {
  const device = new LoupedeckCTv2({ autoConnect: false })
  const pages = new Pages(), sent = []
  const controls = new Controls(args => sent.push(args))
  for (const event of ['down','up']) {
    device.on(event, ({id}) => controls.button(pages, id, event === 'down'))
  }
  const press = (code, up = false) => device.onReceive(Buffer.from([5,0,0,code,Number(up)]))
  return { pages, sent, controls, press }
}

test('button 8 toggles tiling and button 5 switches between Gaming and Solo', () => {
  const {pages,sent,press,controls} = setup()
  pages.jump('Edit')
  press(11)
  assert.equal(pages.current.name,'Gaming')
  assert.deepEqual(sent, [])
  press(14)
  press(14)
  assert.deepEqual(sent,[['tiling','toggle']])
  assert.equal(pages.current.name,'Gaming')
  pages.setTiling(true)
  assert.equal(pages.current.name,'Windows')
  assert.equal(buttonColor(7,pages.current,{}),'#00ff82')
  assert.notEqual(buttonColor(4,pages.current,{}), '#00ff82')
  press(13)
  press(11)
  press(8)
  assert.equal(pages.current.name,'Charts')
  assert.equal(pages.current.tiling,true)
  controls.cooldowns.clear()
  press(14)
  assert.deepEqual(sent.slice(1),['promote','solo','toggle'].map(k=>['tiling',k]))
  pages.setTiling(false)
  assert.equal(pages.current.name,'Charts')
  press(11)
  assert.equal(pages.current.name,'Gaming')
  assert.deepEqual(sent.at(-1), ['tiling','toggle'])
  assert.equal(buttonColor(7,pages.current,{}),'#ff99b5')
  assert.equal(pages.current.buttons[5],'output')
  pages.jump('Edit')
  pages.setTiling(true)
  pages.setTiling(false)
  assert.equal(pages.current.name,'Edit')
  pages.jump('Windows')
  assert.equal(tileAt(pages.current,11),'snip')
})

test('round button 6 switches audio output on every page, including while tiling', () => {
  const {pages, sent, press} = setup()
  for (const active of [false, true, false]) {
    pages.setTiling(active)
    for (const code of [7, 8, 8, 9, 10]) {
      press(code)
      const page = pages.current
      press(12)
      assert.equal(pages.current, page)
      assert.deepEqual(sent.splice(0), [['audio','--cycle']])
    }
  }
})

test('Fn plus arrows swap tiles once, standalone Fn switches pages on release', () => {
  const {pages,sent,press} = setup()
  pages.setTiling(true)
  press(20)
  press(21)
  press(21,true)
  press(20,true)
  assert.equal(pages.current.name,'Windows')
  press(22)
  press(24)
  press(25)
  press(26)
  assert.deepEqual(sent, ['swap-up','left','down','right','balance'].map(k=>['tiling',k]))
  press(23)
  press(23,true)
  assert.equal(pages.current.name,'Edit')
})

test('tiling touchscreen, dials and focus controls are scoped to an active session', () => {
  const {pages,controls,sent} = setup()
  pages.setTiling(true)
  for (let key=0; key<12; key++) controls.touch(pages,{target:{screen:'center',key}})
  assert.deepEqual(sent,[
    ...['center','stack','grid','columns'].map(k=>['tiling',k]),
    ['tiling','focus',-1],['tiling','focus',1],['tiling','float'],['tiling','refit'],
    ['shortcut','snip'],['tiling','balance'],['tiling','undo'],['tiling','keep'],
  ])
  for (const [knob,action] of [['CL','width'],['BL','height'],['TR','focus'],['CR','gap']]) {
    assert.deepEqual(dial('knob'+knob,20,pages.current), ['tiling',action,5])
    assert.deepEqual(dial('knob'+knob,-1,pages.current), ['tiling',action,-1])
  }
  assert.deepEqual(dial('knobCT',1,pages.current),['audio','--vol','2'])
  assert.deepEqual(dial('knobBR',1,pages.current),['scroll','-1'])
  assert.deepEqual(dial('knobTL',1,pages.current),['brightness.client','0','2'])
  pages.setTiling(false)
  assert.deepEqual(dial('knobCL',1,pages.current),['shortcut','zoom-in'])
})

test('tiling renders all four regions and every tile stays inside its physical square', () => {
  const {pages} = setup()
  pages.setTiling(true)
  for (const layout of ['center','stack','grid','columns']) {
    const s = {tile:{layout,width:2540,height:1372,gap:10,position:1,count:4}}
    const page = pages.current
    assert.equal(reading('width',s)[1],'2540')
    assert.equal(reading('focus',s)[1],'1/4')
    for (const draw of [drawPanel(s,page),drawGuide(page,s)]) {
      const c = createCanvas(360,270).getContext('2d')
      draw(c)
      const {data} = c.getImageData(0,0,360,270)
      const ink = new Set()
      for (let y=0;y<270;y++) for (let x=0;x<360;x++) {
        const i=(y*360+x)*4
        if (Math.max(data[i],data[i+1],data[i+2]) < 105) continue
        const cell = Math.floor(y/90)*4+Math.floor(x/90)
        assert.ok(x%90>=7 && x%90<83 && y%90>=7 && y%90<83, 'bezel '+x+','+y)
        ink.add(cell)
      }
      assert.equal(ink.size,12)
    }
    for (const left of [true,false]) drawSide(left,s,page)(createCanvas(60,270).getContext('2d'))
    drawWheel(s,page,2,4)(createCanvas(240,240).getContext('2d'))
  }
})
