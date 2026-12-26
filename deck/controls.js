import { command, dial, pageTarget, detailTarget, tileAt } from './layout.js'

// Keep shortcuts global across pages. Only explicit input events
// dispatch actions. Rendering, reloading and reconnecting have no side effects.
export class Controls {
  constructor(run) {
    this.run = run
    this.guide = false
    this.cooldowns = new Map()
    this.pending = new Map()
  }

  allow(key, interval) {
    const now = performance.now()
    if (this.cooldowns.get(key) > now) return false
    this.cooldowns.set(key, now + interval)
    return true
  }

  press(pages, action) {
    if (action === 'guide') {
      this.guide = !this.guide
      return
    }
    if (this.guide) {
      this.guide = false
      if (action === 'escape') return
    }
    if (pages.detail && action === 'escape') {
      pages.detail = undefined
      return
    }
    const target = pageTarget(action)
    if (target) pages.jump(target)
    else if (detailTarget(action)) pages.detail = action
    else if (action === 'next' || action === 'prev') pages.move(action === 'next' ? 1 : -1)
    else if (action === 'keys') pages.keyboard()
    else {
      const args = command(action)
      if (!args) return
      if (action === 'mute' && !this.allow('mute', 350)) return
      this.run(args)
    }
  }

  touch(pages, { target, x, y }) {
    if (this.guide) {
      this.guide = false
      return
    }
    if (target.screen === 'center') {
      if (pages.detail) pages.detail = undefined
      else this.press(pages, tileAt(pages.current, target.key))
    }
    // Ignore fingers resting on the ring during a volume adjustment.
    if (target.screen === 'knob' && Math.hypot(x - 120, y - 120) <= 74)
      this.press(pages, pages.current.buttons.knobCT)
  }

  rotate(pages, { id, delta }) {
    if (!Number.isInteger(delta) || !delta) return
    const page = pages.current
    const turn = page.turns[id]
    if (turn === 'pages') {
      this.guide = false
      if (this.allow(id, 230)) pages.move(delta)
      return
    }
    if (!turn || turn === 'none' || (this.guide && turn === 'scroll')) return
    const args = dial(id, delta, page)
    if (!args) return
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
    for (const entry of this.pending.values()) clearTimeout(entry.timer)
    this.pending.clear()
    this.guide = false
    this.cooldowns.clear()
  }
}
