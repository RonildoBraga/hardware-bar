import { constants, readdirSync, writeFile } from 'node:fs'
import { createConnection } from 'node:net'
import { tmpdir } from 'node:os'
import { charts } from './layout.js'
import { listening, pipePath, windows } from './platform.js'

const prefix = 'hardware-bar-chart-'

function names() {
  try {
    const found = new Set(readdirSync(windows ? '\\\\.\\pipe\\' : tmpdir()))
    return [...charts].filter(metric => found.has(prefix + metric))
  } catch { return [] }
}

// A socket file can survive a chart that was killed. Ask each one, without
// sending a message, and show the last answer while the next is pending.
let live = [], probing
async function probe() {
  const found = names()
  const answers = await Promise.all(found.map(metric => listening(pipePath(prefix + metric))))
  live = found.filter((_, i) => answers[i])
}

// QLocalServer registers one Windows named pipe per chart. Listing them
// does not open a connection or trigger the chart's normal toggle.
export function openCharts() {
  if (windows) return names()
  probing ??= probe().finally(() => { probing = undefined })
  return live
}

function send(metric, message) {
  const failed = err => {
    if (err && err.code !== 'ENOENT') console.warn('Chart', metric, err.message)
  }
  const path = pipePath(prefix + metric)
  // Open an existing pipe write-only. The Qt server sends no reply.
  if (windows) return writeFile(path, message, { flag: constants.O_WRONLY }, failed)
  const socket = createConnection(path, () => socket.end(message))
  socket.on('error', failed)
}

export async function manageCharts(action) {
  if (action !== 'close' && action !== 'arrange') return
  if (!windows) await probe()
  const open = windows ? names() : live
  open.forEach((metric, index) =>
    send(metric, action === 'close' ? 'close' : 'arrange ' + index + ' ' + open.length))
}
