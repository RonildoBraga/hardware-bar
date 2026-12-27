import { command, dial, pageTarget, detailTarget, systemChart, tileAt } from './layout.js'
import { CoolingWheel } from './cooling.js'

// Keep shortcuts global across pages. Only explicit input events
// dispatch actions. Rendering, reloading and reconnecting have no side effects.
export class Controls {
  constructor(run) {
    this.run = run
    this.cooling = new CoolingWheel(run)
    this.guide = false
    this.cooldowns = new Map()
    this.pending = new Map()
    this.fn = new Map()
  }

  allow(key, interval) {
    const now = performance.now()
    if (this.cooldowns.get(key) > now) return false
    this.cooldowns.set(key, now + interval)
    return true
  }

  press(pages, action) {
    if (pages.current.name === 'Cooling' && action === 'mute') {
      if (this.guide) { this.guide = false; return }
      if (this.allow('cooling', 300)) this.cooling.tap()
      return
    }
    this.cooling.reset()
    if (action === 'guide') {
      this.guide = !this.guide
      return
    }
    if (this.guide) {
      this.guide = false
      if (action === 'escape' || action === 'tile-balance') return
    }
    if (pages.detail && (action === 'escape' || action === 'tile-balance')) {
      pages.detail = undefined
      return
    }
    if (action === 'tile-toggle' && !this.allow('tile-toggle', 350)) return
    const target = pageTarget(action)
    if (target) pages.jump(target)
    else if (detailTarget(action)) pages.detail = action
    else if (action === 'next' || action === 'prev') pages.move(action === 'next' ? 1 : -1)
    else if (action === 'keys') pages.keyboard()
    else {
      const args = command(action)
      if (!args) return
      if (action === 'mute' && !this.allow('mute', 350)) return
      if (action === 'mute') this.volumeUntil = Date.now() + 2500
      this.run(args)
    }
  }

  // A standalone Fn advances the page on release. With A-D it swaps two
  // windows without ever sending an arrow key to the foreground app.
  button(pages, id, down) {
    const action = pages.current.buttons[id]
    if (pages.current.tiling && (id === 'fnL' || id === 'fnR')) {
      if (down) this.fn.set(id, false)
      else {
        if (this.fn.get(id) === false) this.press(pages, action)
        this.fn.delete(id)
      }
      return
    }
    if (!down) return
    if (this.fn.size && pages.current.tiling && ['a','b','c','d'].includes(id)) {
      for (const key of this.fn.keys()) this.fn.set(key, true)
      this.run(['tiling', 'swap-' + action.slice(5)])
      return
    }
    this.press(pages, action)
  }

  touch(pages, { target, x, y }) {
    if (this.guide) {
      this.guide = false
      return
    }
    if (target.screen === 'center') {
      this.cooling.reset()
      if (pages.detail === 'game-fps' && pages.current.name === 'Gaming' && target.key === 2) {
        this.run(['game-reset'])
        return
      }
      const chart = systemChart(pages.current, pages.detail)
      if (chart && target.key === 2) {
        if (this.allow('chart-' + chart, 500)) this.run(command(chart))
        return
      }
      if (pages.detail) pages.detail = undefined
      else this.press(pages, tileAt(pages.current, target.key))
    }
    // Ignore fingers resting on the ring during a wheel adjustment.
    if (target.screen === 'knob' && Math.hypot(x - 120, y - 120) <= 74)
      this.press(pages, pages.current.buttons.knobCT)
  }

  rotate(pages, { id, delta }) {
    if (!Number.isInteger(delta) || !delta) return
    const page = pages.current
    if (id === 'knobCT' && page.name === 'Cooling') {
      if (!this.guide) this.cooling.turn(page, delta)
      return
    }
    const turn = page.turns[id]
    if (turn === 'pages') {
      this.guide = false
      if (this.allow(id, 230)) pages.move(delta)
      return
    }
    if (!turn || turn === 'none' || (this.guide && turn === 'scroll')) return
    const args = dial(id, delta, page)
    if (!args) return
    if (id === 'knobCT' && args[0] === 'audio') this.volumeUntil = Date.now() + 2500
    if (args[0] === 'shortcut') {
      // Limit track skips and prevent a long spin from queuing keystrokes.
      const delay = turn === 'tracks' ? 350 : turn === 'history' ? 220 : 70
      if (this.allow(id, delay)) this.run(args)
      return
    }
    const key = id + ':' + turn
    const previous = this.pending.get(key)
    if (previous) { previous.delta += delta; return }
    const entry = { delta }
    entry.timer = setTimeout(() => {
      this.pending.delete(key)
      const batch = dial(id, entry.delta, page)
      if (batch) this.run(batch)
    }, turn.startsWith('light') ? 90 : 35)
    this.pending.set(key, entry)
  }

  disconnect() {
    this.cooling.reset()
    this.cooling.fan = undefined
    this.volumeUntil = 0
    this.fn.clear()
    for (const entry of this.pending.values()) clearTimeout(entry.timer)
    this.pending.clear()
    this.guide = false
    this.cooldowns.clear()
  }
}
