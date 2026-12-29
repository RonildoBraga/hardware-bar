import test from 'node:test'
import assert from 'node:assert/strict'
import { EventEmitter } from 'node:events'
import { LoupedeckCTv2 } from 'loupedeck'
import { connect, light } from './usb.js'

const ct = { vendorId: 0x2ec2, productId: 7, path: 'COM9' }
const windowsOnly = { skip: process.platform !== 'win32' }

class TestDevice extends EventEmitter {
  static ports = [ct]
  static async list(options) {
    assert.deepEqual(options, { ignoreWebsocket: true })
    return this.ports
  }
  constructor(options) {
    super()
    assert.deepEqual(options, { path: ct.path, autoConnect: false, reconnectInterval: false })
  }
  async connect() {}
  async getInfo() { return { serial: 'test', version: 'test' } }
  async setBrightness() {}
}

test('only one matching CT can be opened and it must identify itself', async () => {
  const other = { ...ct, productId: 8, path: 'COM1' }
  class Devices extends TestDevice {}
  Devices.ports = [other]
  await assert.rejects(connect(Devices), /Expected one USB/)
  Devices.ports = [ct, { ...ct, path: 'COM2' }]
  await assert.rejects(connect(Devices), /Expected one USB/)
  Devices.ports = [other, ct]
  assert.ok(await connect(Devices) instanceof Devices)
  class Unknown extends TestDevice { async getInfo() { return {} } }
  await assert.rejects(connect(Unknown), /identity/)
})

test('Windows requests 80% after identifying the CT on every connection', async () => {
  const { LoupedeckCTv2 } = await import('loupedeck')
  const events = []
  class Probe extends LoupedeckCTv2 {
    static async list() { return [ct] }
    async connect() {}
    async getInfo() {
      events.push('identified')
      return { serial: 'test', version: 'test' }
    }
    async send(command, data) { events.push([command, ...data]) }
  }
  await connect(Probe)
  await connect(Probe)
  const expected = process.platform === 'win32' ? ['identified', [0x09, 8]] : ['identified']
  assert.deepEqual(events, [...expected, ...expected])
})

test('a missing brightness acknowledgment cannot stall the first frame', { ...windowsOnly, timeout: 3000 }, async () => {
  class Silent extends TestDevice {
    setBrightness() { return new Promise(() => {}) }
  }
  assert.ok(await connect(Silent) instanceof Silent)
})

test('an unsupported CT brightness command does not prevent rendering', windowsOnly, async () => {
  class NoBacklightAck extends TestDevice {
    async setBrightness() { throw Error('Unsupported') }
  }
  assert.ok(await connect(NoBacklightAck) instanceof NoBacklightAck)
})

test('a disconnect during backlight setup aborts that USB session', windowsOnly, async () => {
  class Unplugged extends TestDevice {
    async setBrightness() {
      this.emit('disconnect', Error('CT unplugged'))
    }
  }
  await assert.rejects(connect(Unplugged), /CT unplugged/)
})

test('a busy port reports the driver error immediately and retries on a later attempt', async () => {
  let attempts = 0
  class Busy extends TestDevice {
    async connect() {
      if (++attempts > 1) return
      this.emit('disconnect', Error('Opening COM9: Access denied'))
      return new Promise(() => {})
    }
  }
  await assert.rejects(connect(Busy), /Access denied/)
  assert.equal(attempts, 1)
  assert.ok(await connect(Busy) instanceof Busy)
})

test('display brightness uses the firmware scale and a refusal is not fatal', async () => {
  const device = new LoupedeckCTv2({ autoConnect: false })
  const sent = []
  device.send = async (command, data) => { sent.push([command, ...data]) }
  await light(device)
  assert.deepEqual(sent, [[0x09, 10]])
  device.send = async () => { throw Error('refused') }
  await light(device)
})
