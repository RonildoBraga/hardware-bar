import test from 'node:test'
import assert from 'node:assert/strict'
import { EventEmitter } from 'node:events'
import { LoupedeckCTv2 } from 'loupedeck'
import { connect, light } from './usb.js'

const ct = { vendorId: 0x2ec2, productId: 7, path: 'COM9' }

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
