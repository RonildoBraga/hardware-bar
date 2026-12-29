import { createConnection } from 'node:net'
import { profiles } from './cooling.js'
import { pipePath } from './platform.js'

// A byte selects a mode or a single five-point step. No raw level or sensor ID
// crosses the bridge. Never queue a write across a disconnect or late reply.
const pipe = pipePath('hardware-bar-case-v2')
const codes = new Map([['Auto','A'],['Quiet','Q'],['Balanced','B'],['Boost','X'],['Manual','M']])
// macOS manages its own fans. The page keeps the readings without a control link.
export const readOnlyFan = { state: { mode: 'Auto', message: 'Read only' },
  tick() {}, close() {}, select() {}, adjust() {} }
const offline = { mode: 'Auto', message: 'Link offline' }

// Optional host timings stay out of the wheel's repaint signature. Older
// monitors send just the five control fields.
function sensorTiming(raw) {
  if (!/^\d+,\d+,\d+,\d+,\d+,[A-Za-z0-9]+,\d+$/.test(raw)) return
  const [age, peak, gaps, cooling, total, slowest, slow] = raw.split(',')
  return { ageMs:+age, peakAgeMs:+peak, gaps:+gaps, coolingMs:+cooling, scanMs:+total, slowest, slowestMs:+slow }
}

export class FanLink {
  constructor(connect = createConnection) {
    this.connect = connect
    this.state = offline
    this.next = 0
  }

  close() {
    this.socket?.destroy()
    this.socket = undefined
    this.state = offline
    this.timing = undefined
    this.ready = false
    this.next = Date.now() + 1000
  }

  tick(fresh) {
    if (!fresh) {
      if (this.socket) this.close()
      return
    }
    const now = Date.now()
    if (now < this.next) return
    if (this.socket) {
      if (now - this.lastReply > 2000) this.close()
      else this.write('.')
      return
    }
    this.lastReply = now
    this.next = now + 1500
    const socket = this.socket = this.connect(pipe)
    const current = () => this.socket === socket
    let buffer = ''
    socket.on('error', () => { if (current()) this.close() })
    socket.on('close', () => { if (current()) this.close() })
    socket.on('connect', () => { if (current()) this.write('.') })
    socket.on('data', data => {
      if (!current()) return
      buffer += data.toString('ascii')
      while (buffer.includes('\n')) {
        const end = buffer.indexOf('\n')
        if (end > 512) return this.close()
        const [mode, target, seconds, message, manual, timing] = buffer.slice(0, end).split('|')
        buffer = buffer.slice(end + 1)
        if (!profiles.includes(mode) || !/^\d{1,3}$/.test(target) || +target > 100 ||
            !/^\d{1,2}$/.test(seconds) || !/^[a-zA-Z0-9 ]{1,20}$/.test(message) ||
            !/^\d{1,3}$/.test(manual) || +manual > 100 || +manual % 5 ||
            (mode !== 'Manual' && message !== 'Starting' && +manual !== 0)) return this.close()
        this.state = { mode, target: +target, seconds: +seconds, message, manual: +manual }
        this.timing = sensorTiming(timing)
        this.lastReply = Date.now()
        this.ready = true
      }
      if (buffer.length > 512) this.close()
    })
  }

  write(code) {
    this.next = Date.now() + 500
    this.socket.write(code)
  }

  select(mode) {
    const code = codes.get(mode)
    if (code && this.fresh()) this.write(code)
  }

  fresh() {
    return this.ready && this.socket?.writable && Date.now() - this.lastReply <= 1500
  }

  adjust(delta) {
    if (!Number.isInteger(delta) || !delta || !this.fresh() || this.state.mode !== 'Manual' ||
        !['Active','High temp','Heat guard'].includes(this.state.message)) return
    this.write((delta > 0 ? '+' : '-').repeat(Math.min(5,Math.abs(delta))))
  }
}
