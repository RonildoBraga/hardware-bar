import { constants, readdirSync, writeFile } from 'node:fs'
import { charts } from './layout.js'

const pipes = '\\\\.\\pipe\\'
const prefix = 'hardware-bar-chart-'

// QLocalServer registers one Windows named pipe per chart. Listing them
// does not open a connection or trigger the chart's normal toggle.
export function openCharts() {
  try {
    const names = new Set(readdirSync(pipes))
    return [...charts].filter(metric => names.has(prefix + metric))
  } catch { return [] }
}

export function manageCharts(action) {
  if (action !== 'close' && action !== 'arrange') return
  const open = openCharts()
  open.forEach((metric, index) => {
    const message = action === 'close' ? 'close' : 'arrange ' + index + ' ' + open.length
    // Open an existing pipe write-only. The Qt server sends no reply.
    writeFile(pipes + prefix + metric, message, { flag: constants.O_WRONLY }, err => {
      if (err && err.code !== 'ENOENT') console.warn('Chart', metric, err.message)
    })
  })
}
