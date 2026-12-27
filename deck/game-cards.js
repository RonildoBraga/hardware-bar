import catalog from './catalog.json' with { type: 'json' }

const { colors } = catalog
const value = (n, unit = '', digits = 0) => Number.isFinite(n) ? n.toFixed(digits) + unit : '—'
const watts = n => value(n, ' W')
const gb = n => value(n, ' GB', 1)
const reading = (icon, label, value, color) => ({icon, label, value, color})
const percent = n => Number.isFinite(n) ? Math.min(100, Math.max(0, n)) : undefined

function memory(name, used, total) {
  const known = Number.isFinite(used) && used >= 0 && Number.isFinite(total) && total > 0
  const load = known ? percent(100 * used / total) : undefined
  const color = name === 'RAM' ? colors.blue : load >= 90 ? colors.rose : load >= 80 ? colors.gold : colors.purple
  return {name, load, color, used: gb(used), free: known ? gb(Math.max(0, total - used)) : '—', total: gb(total)}
}

export function performanceColor(fps, target) {
  if (!Number.isFinite(fps) || !target) return colors.mint
  return fps >= target * .95 ? colors.mint : fps >= target * .75 ? colors.gold : colors.rose
}

export function gameCard(id, s) {
  const g = s.game ?? {}
  const {fps, low, frame, trace = [], markers = [], target} = g
  const budget = target ? 1000 / target : undefined
  if (id === 'game-fps') return {
    cleared: g.cleared,
    readings: [
      reading('gauge', 'FPS', value(fps), performanceColor(fps, target)),
      reading('arrow-down-to-line', '1% LOW', value(low), performanceColor(low, target)),
    ],
    rows: [['Now', value(fps)], ['Average', value(g.avg)], ['1% low', value(low)], ['0.1% low', value(g.pointLow)]],
  }
  if (id === 'game-frame') return {
    readings: [
      reading('clock', 'FRAME', value(frame, ' ms', 2), performanceColor(fps, target)),
      reading('activity', 'HITCHES', value(g.spikes), g.spikes > 0 ? colors.rose : colors.mint),
    ],
    trace, markers, budget,
    stats: [['Frame', value(frame, ' ms', 1)], ['Budget', value(budget, ' ms', 1)],
      ['Worst', value(g.worst, ' ms', 1)], ['Hitches', value(g.spikes)]],
  }
  if (id === 'game-cpu' || id === 'game-gpu') {
    const chip = id.slice(5)
    const cpu = chip === 'cpu'
    const name = chip.toUpperCase()
    // The dashboard records raw Windows processor utility, which can exceed
    // 100% during boost. Match the tray display without altering chart data.
    const load = value(percent(s[chip + '_pct']), '%')
    const temp = s[chip + '_temp_c']
    const degrees = value(temp, '°C')
    const warning = temp >= (cpu ? 90 : 83) ? colors.rose : temp >= (cpu ? 80 : 75) ? colors.gold : undefined
    const clock = value(s[chip + '_clock_ghz'], ' GHz', 2)
    const power = watts(s[chip + '_power_w'])
    return {
      readings: [reading(chip, name + ' LOAD', load, warning), reading('zap', name + ' PWR', power)],
      peak: watts(g.peaks?.[chip]),
      ...(cpu && g.cores?.length ? {
        stats: [['Load', load], ['Clock', clock], ['Temp', degrees], ['Power', power]], cores: g.cores.map(percent),
      } : {
        rows: [['Clock', clock], cpu ? ['Load', load] : ['Fan', value(s.gpu_fan_rpm, ' rpm')],
          ['Temp', degrees], ['Power', power]],
      }),
    }
  }
  if (id === 'game-memory') {
    const vram = memory('VRAM', s.gpu_vram_used_gb, s.gpu_vram_total_gb)
    const ram = memory('RAM', s.ram_used_gb, s.ram_total_gb)
    const label = vram.load == null ? 'VRAM' : 'VRAM ' + Math.floor(vram.load) + '%'
    return {
      readings: [{...reading('gpu', label, vram.used, vram.color), meter: vram.load},
        reading('memory-stick', 'RAM', ram.used)],
      memory: [vram, ram],
    }
  }
  if (id === 'game-history') {
    const history = g.history ?? []
    const rates = history.filter(Number.isFinite)
    return {
      readings: [reading('activity', 'AVG FPS', value(g.avg), performanceColor(g.avg, target)),
        {fpsHistory:history}],
      rows: [['Average', value(g.avg)], ['Target', value(target)],
        ['Lowest', rates.length ? value(Math.min(...rates)) : '—'],
        ['Highest', rates.length ? value(Math.max(...rates)) : '—']],
      window: '60 sec',
    }
  }
  const gpu = watts(s.gpu_power_w), cpu = watts(s.cpu_power_w)
  return {
    readings: [reading('zap', 'GPU PWR', gpu), reading('zap', 'CPU PWR', cpu)],
    rows: [['GPU', gpu], ['Peak', watts(g.peaks?.gpu)], ['CPU', cpu], ['Peak', watts(g.peaks?.cpu)]],
  }
}
