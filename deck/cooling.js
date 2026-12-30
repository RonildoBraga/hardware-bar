export const profiles = ['Auto', 'Quiet', 'Balanced', 'Boost', 'Manual']
const modeTicks = 6
const modeGapMs = 250

// A turn chooses a mode when the wheel settles. Consume the request only
// from a healthy CT session, never from a timer surviving a disconnect.
export class CoolingWheel {
  constructor(run) {
    this.run = run
    this.reset()
  }

  reset() {
    this.choice = undefined
    this.motion = undefined
    this.editing = false
  }

  get selected() { return this.choice?.mode ?? this.fan?.mode }
  get offline() { return !this.fan || ['Link offline','Read only'].includes(this.fan.message) }

  update(page, fan, now = performance.now()) {
    const changed = fan?.mode !== this.fan?.mode || fan?.message !== this.fan?.message
    this.fan = fan
    const pick = this.choice
    if (page.name !== 'Cooling' || this.offline || (pick && pick.page !== page)) {
      this.reset()
      return
    }
    if (this.motion && (changed || this.motion.page !== page || now - this.motion.last >= modeGapMs))
      this.motion = undefined
    if (pick) {
      // Discard a blocked USB loop, lost lease or rejected command. A
      // fresh turn is always required to take over again after a fault.
      if (now > pick.due + 1000 || (pick.sent && fan.mode === pick.mode) ||
          (fan.message !== pick.message && !['Active','Auto','Starting','Resuming','Heat guard','High temp'].includes(fan.message))) {
        this.choice = undefined
      } else if (!pick.sent && now >= pick.due) {
        pick.sent = true
        this.run(['fan-profile', pick.mode])
      }
    }
    if (this.selected !== 'Manual') this.editing = false
  }

  turn(page, delta, now = performance.now()) {
    if (this.offline) return
    if (this.editing) {
      if (this.fan.mode === 'Manual' && this.fan.message !== 'Starting')
        this.run(['fan-step', delta])
      return
    }
    // Require a deliberate turn. Count encoder ticks, including batched
    // reports. Discard partial motion on a pause or reversal and never carry
    // excess travel into the next mode.
    const direction = Math.sign(delta)
    let motion = this.motion
    if (!motion || motion.page !== page || now - motion.last >= modeGapMs) {
      motion = this.motion = { page, ticks: 0 }
    }
    motion.last = now
    if (Math.sign(motion.ticks) !== direction) motion.ticks = 0
    motion.ticks += delta
    // A single tick of backlash must not unlock a second step.
    if (motion.step !== direction && Math.abs(motion.ticks) >= modeTicks) {
      motion.step = direction
      const next = (profiles.indexOf(this.selected) + direction + profiles.length) % profiles.length
      this.choice = { mode: profiles[next], page, message: this.fan.message }
    }
    if (this.choice && !this.choice.sent)
      this.choice.due = now + (this.choice.mode === 'Boost' ? 700 : 300)
  }

  tap() {
    if (this.offline) return
    this.motion = undefined
    if (this.selected === 'Manual') {
      this.editing = !this.editing
      return
    }
    this.reset()
    if (this.fan.message !== 'Auto') this.run(['fan-profile','Auto'])
  }
}

// The CT consumes the dashboard's single sensor poll. A cached LHM sample is
// useful for the tray, but repeating it would draw a misleading flat trace.
export function coolingSample(s) {
  const live = s.lhm_cached ? {} : s
  return {
    'cool-cpu': live.cpu_temp_c,
    'cool-gpu': s.gpu_temp_c, // NVML is independent of the LHM cache.
    'cool-case': live.case_fans?.[0]?.[1],
    'cool-pump': live.aio_rpm,
    'cool-gpu1': live.gpu_fan_rpms?.[1],
    'cool-gpu2': live.gpu_fan_rpms?.[2],
    'cool-fan2': live.case_fans?.[1]?.[1],
    'cool-ssd': live.disks?.[0]?.temp_c,
    'cool-power': live.cpu_power_w,
  }
}

export function coolingCard(id, s, metrics, history) {
  const live = s.lhm_cached ? {} : s
  const levels = {
    'cool-cpu': s.cpu_pct,
    'cool-gpu': s.gpu_pct,
    'cool-case': live.case_fan_pcts?.[live.case_fans?.[0]?.[0]],
    'cool-pump': live.aio_pct,
    'cool-gpu1': live.gpu_fan_pcts?.[1],
    'cool-gpu2': live.gpu_fan_pcts?.[2],
    'cool-fan2': live.case_fan_pcts?.[live.case_fans?.[1]?.[0]],
    'cool-ssd': live.disks?.[0]?.activity_pct,
    'cool-power': live.gpu_power_w,
  }
  const power = id === 'cool-power'
  const fan = !power && !['cool-cpu','cool-gpu','cool-ssd'].includes(id)
  const unit = power ? ' W' : fan ? ' rpm' : '°C'
  const format = n => Number.isFinite(n) ? Math.round(n) + unit : '—'
  const level = Number.isFinite(levels[id]) ? Math.round(levels[id]) + (power ? ' W' : '%') : '—'
  const pump = id === 'cool-pump'
  const alert = pump && Number.isFinite(levels[id]) && (levels[id] < 80 || levels[id] > 100)
  const label = power ? 'GPU' : fan ? 'Level' : 'Busy'
  const caption = alert ? 'CHECK ' + level : label.toUpperCase() + ' ' + level
  const value = format(metrics[id])
  const samples = history.map(row => row[id]).filter(Number.isFinite)
  return {
    value, fan,
    // The graph on these tiles is the temperature, so keep how busy the part
    // is beside the reading instead of above the graph.
    ...(label === 'Busy' ? { busy: caption, caption: 'TEMP' } : { caption }),
    window: history.length + (history.length === 1 ? ' sample' : ' samples'),
    rows: [
      ['Now', value], pump ? [alert ? 'Check' : label, level, '80–100%'] : [label, level],
      ['Low', format(Math.min(...samples))], ['High', format(Math.max(...samples))],
    ],
  }
}
