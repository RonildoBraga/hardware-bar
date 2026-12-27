const value = (n, unit, digits = 0) => Number.isFinite(n) ? n.toFixed(digits) + unit : '—'
const percent = n => value(n, '%')
const degrees = n => value(n, '°C')
const gb = n => value(n, ' GB', 1)
export const driveLetter = disk => /^[A-Z]:$/i.test(disk?.drive_letter) ? disk.drive_letter.toUpperCase() : undefined
export function rate(n) {
  const small = n > 0 && n < 1
  const speed = small ? n * 1024 : n
  return value(speed, small ? ' KiB/s' : ' MiB/s', speed >= 100 ? 0 : 1)
}

// Each pair is one touch action with two independently readable squares.
const reading = (icon, label, value) => ({ icon, label, value })
export function statusCard(id, s, metrics) {
  if (id === 'cpu' || id === 'gpu') {
    const name = id.toUpperCase()
    const load = percent(metrics[id])
    const temp = degrees(metrics[id + '-temp'])
    return { readings: [
      reading(id, name + ' LOAD', load),
      reading('thermometer', name + ' TEMP', temp),
    ], rows: [
      ['Load', load], ['Temp', temp],
      ['Clock', value(s[id + '_clock_ghz'], ' GHz', 2)],
      ['Power', value(s[id + '_power_w'], ' W', 1)],
    ] }
  }
  if (id === 'ram' || id === 'vram') {
    const key = id === 'ram' ? 'ram' : 'gpu_vram'
    const used = s[key + '_used_gb'], total = s[key + '_total_gb']
    const known = Number.isFinite(used) && Number.isFinite(total) && total > 0
    const load = known ? percent(used * 100 / total) : '—'
    const name = id.toUpperCase()
    return { readings: [
      reading('gauge', name, load),
      reading('memory-stick', name + ' USED', gb(used)),
    ], rows: [
      ['Used', gb(used)], ['Free', known ? gb(total - used) : '—'],
      ['Capacity', gb(total)], ['In use', load],
    ] }
  }
  if (id === 'drives') {
    const disks = s.disks || []
    const rows = disks.slice(0, 4).map(d => [
      d.label, percent(d.activity_pct), degrees(d.temp_c), driveLetter(d),
    ])
    const readings = ['P2', 'T500'].map(model =>
      reading('hard-drive', model + ' NVMe', degrees(disks.find(d => d.label === model)?.temp_c)))
    return { readings, rows }
  }
  if (id === 'network') {
    const down = rate(metrics.net), up = rate(metrics.upload)
    return { readings: [
      reading('arrow-down-to-line', 'DOWN', down),
      reading('arrow-up-from-line', 'UP', up),
    ], rows: [['Download', down], ['Upload', up]] }
  }
}
