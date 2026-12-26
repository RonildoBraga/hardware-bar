import { spawn } from 'node:child_process'
import { createInterface } from 'node:readline'
import { once } from 'node:events'

// Only a physical toggle starts a session. The worker owns the snapshots and
// restores them on EOF even if the USB bridge dies unexpectedly.
export class Tiler {
  constructor(python, root, update) {
    this.python = python
    this.root = root
    this.update = update
  }

  send(action, ticks = 1) {
    if (action === 'toggle') {
      if (this.child) return this.finish('restore')
      this.start()
      action = 'start'
    }
    if (!this.child || this.closing || this.child.stdin.destroyed) return
    if (action === 'keep') return this.finish('keep')
    this.child.stdin.write(JSON.stringify({ action, ticks, at: Date.now() }) + '\n')
  }

  start() {
    const child = this.child = spawn(this.python, ['-u', '-m', 'deck.tile_worker'], {
      cwd: this.root, windowsHide: true, stdio: ['pipe','pipe','inherit'],
    })
    this.closing = false
    let error
    const timer = setInterval(() => {
      if (!child.stdin.writableLength) this.send('poll')
    }, 500)
    child.on('error', e => console.error('Tiling worker:', e.message))
    child.stdin.on('error', e => console.error('Tiling pipe:', e.message))
    createInterface({input: child.stdout}).on('line', line => {
      try {
        const data = JSON.parse(line)
        if (data.error) error = data.error
        else if (!this.closing) this.update(data)
      } catch { console.warn('Invalid layout state') }
    })
    child.once('close', code => {
      clearInterval(timer)
      this.child = undefined
      this.update(null, error || (code ? 'TILE ERROR' : undefined))
    })
  }

  finish(action) {
    if (this.closing || !this.child) return
    this.closing = true
    this.child.stdin.end(JSON.stringify({ action, at: Date.now() }) + '\n')
  }

  async disconnect() {
    if (!this.child) return
    const closed = once(this.child, 'close')
    this.finish('restore')
    await closed
  }
}
