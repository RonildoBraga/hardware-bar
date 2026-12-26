import { spawn } from 'node:child_process'
import { createInterface } from 'node:readline'

// Only the Gaming page owns a frame session. On rapid re-entry, wait for
// the old SDK session to release its pipe before opening the next one.
export class Gaming {
  constructor(python, root) {
    this.python = python
    this.root = root
    this.active = false
  }

  setActive(active) {
    if (this.active === active) return
    this.active = active
    this.peaks = {}
    this.data = { state: 'starting' }
    this.updated = Date.now()
    if (active) {
      if (!this.child) this.start()
    } else if (this.child) {
      this.child.stdin.end()
    }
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
        const data = JSON.parse(line)
        if (['waiting', 'live'].includes(data?.state)) {
          this.data = data
          this.updated = Date.now()
        }
      } catch { /* Ignore non-JSON SDK diagnostics. */ }
    })
    child.on('close', () => {
      this.child = undefined
      if (!this.active) return
      if (child.stdin.writableEnded) this.start()
      else this.data = { state: 'unavailable' }
    })
  }

  snapshot(sample) {
    if (!this.active) return
    for (const chip of ['cpu', 'gpu']) {
      const power = sample[chip + '_power_w']
      if (Number.isFinite(power)) this.peaks[chip] = Math.max(this.peaks[chip] ?? 0, power)
    }
    const data = Date.now() - this.updated > 3500 ? { state: 'unavailable' } : this.data
    return { ...data, peaks: { ...this.peaks } }
  }
}
