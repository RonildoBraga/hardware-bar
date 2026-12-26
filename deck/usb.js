import { LoupedeckCTv2 } from 'loupedeck'
import { SerialPort } from 'serialport'
import { execFileSync } from 'node:child_process'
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

// USB enumeration may finish after sign-in. Keep the one handoff available
// until the CT is present and busy, then never repeat it in a retry loop.
export function claimHandoff(startup, error) {
  if (!startup.handoff || !/access denied/i.test(error?.message)) return false
  startup.handoff = false
  return true
}

export async function connect(startup = {}) {
  const candidates = (await LoupedeckCTv2.list({ ignoreWebsocket: true }))
    .filter(p => p.vendorId === 0x2ec2 && p.productId === 7)
  if (candidates.length !== 1) throw Error('Expected one USB Loupedeck CT (2ec2:0007)')
  const { path } = candidates[0]
  const port = new SerialPort({ path, baudRate: 256000, autoOpen: false })
  const open = () => new Promise(resolve => port.open(resolve))
  let error = await open()
  if (claimHandoff(startup, error)) {
    console.log('CT port busy, attempting one Logitech handoff')
    // Explicit opt-in only. Options+ can relaunch this helper almost immediately.
    execFileSync('powershell.exe', ['-NoProfile', '-NonInteractive', '-Command', String.raw`
      $p = Get-Process -Name LogiPluginService -ErrorAction SilentlyContinue |
        Where-Object { $_.Path -eq "$env:ProgramFiles\Logi\LogiPluginService\LogiPluginService.exe" -and $_.SessionId -eq (Get-Process -Id $PID).SessionId }
      if ($p) { Stop-Process -InputObject $p -ErrorAction Stop }
    `], { windowsHide: true })
    for (let i = 0; error && i < 40; i++) {
      await sleep(25)
      error = await open()
    }
  }
  if (error) throw Error(error.message + ' — close the controller software or use --handoff')
  // End any leftover WebSocket session on the serial link. No firmware reset.
  port.on('error', e => console.error(e.message))
  port.resume()
  port.write(Buffer.from([0x88, 0x80, 0, 0, 0, 0]))
  await sleep(250)
  await new Promise(resolve => port.close(resolve))
  const device = new LoupedeckCTv2({ path, autoConnect: false, reconnectInterval: false })
  device.on('disconnect', err => {
    if (err) console.error('USB disconnected:', err.message)
  })
  try {
    await bounded(device.connect(), 3000)
    const { version, serial } = await bounded(device.getInfo(), 2000)
    if (!serial || !version) throw Error('No CT identity response')
    console.log('CT connected', path, 'firmware', version)
    return device
  } catch (err) {
    await release(device)
    throw err
  }
}
