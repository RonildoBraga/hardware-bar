import { spawn } from 'node:child_process'
import { createInterface } from 'node:readline'
import { mac } from './platform.js'

// Only the Gaming page owns a frame session. On rapid re-entry, wait for
// the old SDK session to release its pipe before opening the next one.
export class Gaming {
  constructor(python, root, supported = !mac) {
    this.supported = supported
    this.python = python
    this.root = root
    this.active = false
  }

  setActive(active) {
    if (this.active === active) return
    this.active = active
    this.resetPending = false
    this.clearedUntil = 0
    this.peaks = {}
    this.data = { state: 'starting' }
    this.updated = Date.now()
    if (active) {
      if (!this.child && this.supported) this.start()
    } else if (this.child) {
      this.child.stdin.end()
    }
  }

  reset() {
    if (!this.active || this.resetPending || Date.now() < this.clearedUntil) return
    this.peaks = {}
    this.clearedUntil = Date.now() + 1800
    if (this.child?.stdin.writable) {
      this.resetPending = true
      this.data = { state: 'waiting', target: this.data.target }
      this.updated = Date.now()
      this.child.stdin.write('R')
    }
  }

  receive(data) {
    // Ignore any statistics still in the pipe before the reset acknowledgement.
    if (this.resetPending && !data?.reset) return
    if (!['waiting', 'live'].includes(data?.state)) return
    this.resetPending = false
    this.data = data
    this.updated = Date.now()
  }

  start() {
    const child = this.child = spawn(this.python, ['-u', '-m', 'deck.game_worker'], {
      cwd: this.root, windowsHide: true, stdio: ['pipe', 'pipe', 'inherit'],
    })
    child.on('error', error => console.warn('Gaming:', error.message))
    child.stdin.on('error', () => {}) // The worker may have already closed.
    createInterface({input: child.stdout}).on('line', line => {
      if (child.stdin.writableEnded) return
      try {
        this.receive(JSON.parse(line))
      } catch { /* Ignore non-JSON SDK diagnostics. */ }
    })
    child.on('close', () => {
      this.child = undefined
      this.resetPending = false
      if (!this.active) return
      if (child.stdin.writableEnded) this.start()
      else this.data = { state: 'unavailable' }
    })
  }

  snapshot(sample, fresh = true) {
    if (!this.active) return
    if (fresh) {
      for (const chip of ['cpu', 'gpu']) {
        const power = sample[chip + '_power_w']
        if (Number.isFinite(power)) this.peaks[chip] = Math.max(this.peaks[chip] ?? 0, power)
      }
    }
    // FrameView is Windows only. Power peaks still work without it.
    const data = !this.supported ? { state: 'unsupported' } : Date.now() - this.updated > 3500 ? { state: 'unavailable' } : this.data
    return { ...data, peaks: { ...this.peaks }, cleared: Date.now() < this.clearedUntil }
  }
}
