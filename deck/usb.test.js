import test from 'node:test'
import assert from 'node:assert/strict'
import { EventEmitter } from 'node:events'
import { LoupedeckCTv2 } from 'loupedeck'
import { connect } from './usb.js'

const ct = { vendorId: 0x2ec2, productId: 7, path: 'COM9' }
const firmwareLevel = { win32: 8, darwin: 10 }[process.platform]
const unsupported = firmwareLevel === undefined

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

test('each connection sends the platform brightness once after identifying the CT', async () => {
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
  const expected = unsupported ? ['identified'] : ['identified', [0x09, firmwareLevel]]
  assert.deepEqual(events, [...expected, ...expected])
})

test('a missing brightness acknowledgment cannot stall the first frame', { skip: unsupported, timeout: 3000 }, async () => {
  class Silent extends TestDevice {
    setBrightness() { return new Promise(() => {}) }
  }
  assert.ok(await connect(Silent) instanceof Silent)
})

test('an unsupported CT brightness command does not prevent rendering', { skip: unsupported }, async () => {
  class NoBacklightAck extends TestDevice {
    async setBrightness() { throw Error('Unsupported') }
  }
  assert.ok(await connect(NoBacklightAck) instanceof NoBacklightAck)
})

test('a disconnect during backlight setup aborts that USB session', { skip: unsupported }, async () => {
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
