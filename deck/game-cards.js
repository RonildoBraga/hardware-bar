import catalog from './catalog.json' with { type: 'json' }

const { colors } = catalog
const value = (n, unit = '', digits = 0) => Number.isFinite(n) ? n.toFixed(digits) + unit : '—'
const watts = n => value(n, ' W')
const gb = n => value(n, ' GB', 1)
const reading = (icon, label, value, color) => ({icon, label, value, color})

export function performanceColor(fps, target) {
  if (!Number.isFinite(fps) || !target) return colors.mint
  return fps >= target * .95 ? colors.mint : fps >= target * .75 ? colors.gold : colors.rose
}

export function gameCard(id, s) {
  const g = s.game ?? {}
  const {fps, low, frame, trace = [], target} = g
  const budget = target ? 1000 / target : undefined
  if (id === 'game-fps') return {
    readings: [
      reading('gauge', 'FPS', value(fps), performanceColor(fps, target)),
      reading('arrow-down-to-line', '1% LOW', value(low), performanceColor(low, target)),
    ],
    rows: [['Now', value(fps)], ['Average', value(g.avg)], ['1% low', value(low)], ['0.1% low', value(g.pointLow)]],
  }
  if (id === 'game-frame') return {
    readings: [
      reading('clock', 'FRAME', value(frame, ' ms', 2), performanceColor(fps, target)),
      {trace: trace.slice(-60), budget},
    ],
    trace, budget,
    stats: [['Frame', value(frame, ' ms', 1)], ['Budget', value(budget, ' ms', 1)],
      ['Worst', value(g.worst, ' ms', 1)], ['Spikes', value(g.spikes)]],
  }
  if (id === 'game-cpu' || id === 'game-gpu') {
    const chip = id.slice(5)
    const cpu = chip === 'cpu'
    const name = chip.toUpperCase()
    const load = value(s[chip + '_pct'], '%')
    const temp = s[chip + '_temp_c']
    const degrees = value(temp, '°C')
    const warning = temp >= (cpu ? 90 : 83) ? colors.rose : temp >= (cpu ? 80 : 75) ? colors.gold : undefined
    const clock = value(s[chip + '_clock_ghz'], ' GHz', 2)
    const power = watts(s[chip + '_power_w'])
    return {
      readings: [reading(chip, name + ' LOAD', load), reading('thermometer', name + ' TEMP', degrees, warning)],
      ...(cpu && g.cores?.length ? {
        stats: [['Load', load], ['Clock', clock], ['Temp', degrees], ['Power', power]], cores: g.cores,
      } : {
        rows: [['Clock', clock], cpu ? ['Load', load] : ['Fan', value(s.gpu_fan_rpm, ' rpm')],
          ['Temp', degrees], ['Power', power]],
      }),
    }
  }
  if (id === 'game-memory') {
    const free = (used, total) => Number.isFinite(used) && Number.isFinite(total) ? gb(total - used) : '—'
    const vram = gb(s.gpu_vram_used_gb), ram = gb(s.ram_used_gb)
    return {
      readings: [reading('gpu', 'VRAM', vram, colors.purple), reading('memory-stick', 'RAM', ram)],
      rows: [['VRAM', vram], ['Free', free(s.gpu_vram_used_gb, s.gpu_vram_total_gb)],
        ['RAM', ram], ['Free', free(s.ram_used_gb, s.ram_total_gb)]],
    }
  }
  const gpu = watts(s.gpu_power_w), cpu = watts(s.cpu_power_w)
  return {
    readings: [reading('zap', 'GPU PWR', gpu), reading('zap', 'CPU PWR', cpu)],
    rows: [['GPU', gpu], ['Peak', watts(g.peaks?.gpu)], ['CPU', cpu], ['Peak', watts(g.peaks?.cpu)]],
  }
}
