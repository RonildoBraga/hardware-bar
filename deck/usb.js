import { LoupedeckCTv2 } from 'loupedeck'
import { setTimeout as sleep } from 'node:timers/promises'

export async function bounded(promise, ms) {
  let timer
  try {
    return await Promise.race([promise, new Promise((_, reject) => {
      timer = setTimeout(() => reject(Error('CT response timed out')), ms)
    })])
  } finally { clearTimeout(timer) }
}

export async function release(device) {
  const port = device?.connection?.connection
  if (!port?.isOpen) return
  try {
    port.write(Buffer.from([0x88, 0x80, 0, 0, 0, 0]))
    await bounded(new Promise(resolve => port.drain(resolve)), 500)
    await sleep(100)
  } catch { /* A physically disconnected CT cannot acknowledge the close. */ }
  if (port.isOpen) await bounded(new Promise(resolve => port.close(resolve)), 800).catch(() => {})
}

// The CT keeps its own backlight level, which can be too low to read. The
// Logitech software would normally raise it, so the bridge has to on a Mac.
export async function light(device, level = 1) {
  try {
    await bounded(device.setBrightness(level), 1000)
    console.log('Display brightness set:', Math.round(level * 100) + '%')
  } catch (error) {
    console.warn('Display brightness unavailable:', error.message)
  }
}

export async function connect(Device = LoupedeckCTv2) {
  const candidates = (await Device.list({ ignoreWebsocket: true }))
    .filter(p => p.vendorId === 0x2ec2 && p.productId === 7)
  if (candidates.length !== 1) throw Error('Expected one USB Loupedeck CT (2ec2:0007)')
  const { path } = candidates[0]
  const device = new Device({ path, autoConnect: false, reconnectInterval: false })
  // The serial driver reports a busy port by emitting disconnect while its
  // open promise is still pending. Leave the owner alone and let main retry.
  const disconnected = new Promise((_, reject) => {
    device.once('disconnect', error => reject(error || Error('CT disconnected')))
  })
  try {
    await bounded(Promise.race([device.connect(), disconnected]), 3000)
    const { version, serial } = await bounded(Promise.race([device.getInfo(), disconnected]), 2000)
    if (!serial || !version) throw Error('No CT identity response')
    console.log('CT connected', path, 'firmware', version)
    // The CT can accept frame writes even with its backlight off.
    // Initialize the Windows level before the first redraw of each USB session.
    if (process.platform === 'win32') {
      const lit = await Promise.race([lightDisplay(device), disconnected])
      if (lit) console.log('CT brightness acknowledged: 80%')
    }
    return device
  } catch (err) {
    await release(device)
    throw err
  }
}

async function lightDisplay(device) {
  try {
    const reply = device.setBrightness(0.8)
    if (!reply) throw Error('CT not ready')
    await bounded(reply, 800)
    return true
  } catch (err) {
    // Keep rendering if the firmware does not acknowledge this command.
    console.warn('CT brightness unavailable:', err.message)
    return false
  }
}
