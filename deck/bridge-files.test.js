import assert from 'node:assert/strict'
import { mkdtempSync, readFileSync, readdirSync, rmSync, statSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import test from 'node:test'
import { readSample, writeStatus } from './bridge-files.js'

function fixture(t) {
  const folder = mkdtempSync(join(tmpdir(), 'hardware-bar-test-'))
  t.after(() => rmSync(folder, { recursive:true }))
  return join(folder, 'state.json')
}

test('missing, damaged, stale and future samples cannot keep the fan link alive', t => {
  const path = fixture(t)
  assert.deepEqual(readSample(path), {})
  for (const text of ['{', 'null', '[1]', '3']) {
    writeFileSync(path, text)
    assert.deepEqual(readSample(path), {})
  }
  writeFileSync(path, '{"cpu_temp_c":40}')
  const modified = Math.floor(statSync(path).mtimeMs)
  t.mock.timers.enable({apis:['Date'], now:modified - 16})
  for (const age of [-16, -1, 0, 3499]) {
    t.mock.timers.setTime(modified + age)
    assert.deepEqual(readSample(path), {cpu_temp_c:40})
  }
  for (const age of [3500, 10000, -17, -10000]) {
    t.mock.timers.setTime(modified + age)
    assert.deepEqual(readSample(path), {})
  }
})

test('failed status publication preserves the previous snapshot and leaves no scratch file', async t => {
  const path = fixture(t)
  const current = {state:'Connected', page:'Cooling'}
  await writeStatus(path, {state:'Connecting'})
  await writeStatus(path, current)
  await writeStatus(path, {invalid:1n})
  assert.deepEqual(JSON.parse(readFileSync(path, 'utf8')), current)
  // A directory cannot be replaced by a file, even with administrator rights.
  const directory = mkdtempSync(join(path, '..', 'busy-'))
  await writeStatus(directory, current)
  rmSync(directory, { recursive:true })
  await writeStatus(path, {state:'Stopped'})
  assert.deepEqual(JSON.parse(readFileSync(path, 'utf8')), {state:'Stopped'})
  assert.deepEqual(readdirSync(join(path, '..')), ['state.json'])
})
