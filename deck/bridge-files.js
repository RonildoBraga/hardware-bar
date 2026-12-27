import { readFileSync, statSync } from 'node:fs'
import { rename, unlink, writeFile } from 'node:fs/promises'
import { randomUUID } from 'node:crypto'
import { setTimeout as sleep } from 'node:timers/promises'

// The dashboard and bridge can start in either order. Treat a clock rollback
// or malformed sample like missing telemetry, including for the fan lease.
export function readSample(file) {
  try {
    const modified = statSync(file).mtimeMs
    const age = Date.now() - Math.floor(modified)
    // On Windows the file timestamp can lead Date.now() by a clock tick.
    if (age < -16 || age >= 3500) return {}
    const value = JSON.parse(readFileSync(file, 'utf8'))
    if (value && typeof value === 'object' && !Array.isArray(value)) return value
  } catch { /* A later poll will retry. */ }
  return {}
}

// A Windows reader can briefly prevent replacement. Retry within the normal
// display interval without blocking input, then keep the previous snapshot.
export async function writeStatus(file, status) {
  const temp = file + '.' + randomUUID() + '.tmp'
  try {
    await writeFile(temp, JSON.stringify(status), {flag:'wx'})
  } catch (err) {
    if (err.code !== 'EEXIST') await unlink(temp).catch(() => {})
    return
  }
  for (const delay of [0, 3, 8, 16]) {
    if (delay) await sleep(delay)
    try {
      await rename(temp, file)
      return
    } catch (err) {
      if (!['EPERM', 'EBUSY', 'EACCES'].includes(err.code)) break
    }
  }
  await unlink(temp).catch(() => {})
}
