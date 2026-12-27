import { existsSync, unlinkSync } from 'node:fs'
import { createConnection, createServer } from 'node:net'
import { once } from 'node:events'
import { tmpdir } from 'node:os'
import { join } from 'node:path'

export const mac = process.platform === 'darwin'
export const windows = process.platform === 'win32'
export const pythonPath = root => windows
  ? join(root, '.venv', 'Scripts', 'python.exe') : join(root, '.venv', 'bin', 'python')

// Qt's QLocalServer uses a named pipe on Windows and a socket file in the
// temporary folder elsewhere. Match it so charts answer on both platforms.
export const pipePath = name => windows ? '\\\\.\\pipe\\' + name : join(tmpdir(), name)

export function listening(path, timeout = 300) {
  return new Promise(resolve => {
    const socket = createConnection(path)
    const finish = alive => { socket.destroy(); resolve(alive) }
    socket.setTimeout(timeout, () => finish(false))
    socket.once('connect', () => finish(true))
    socket.once('error', () => finish(false))
  })
}

// Resolves to undefined when another bridge already owns the name. Unlike a
// Windows pipe, a socket file outlives a killed process, so clear a dead one.
export async function claim(path) {
  for (const retry of [true, false]) {
    const server = createServer(socket => socket.destroy())
    try {
      server.listen(path)
      await once(server, 'listening')
      return server
    } catch (error) {
      if (error.code !== 'EADDRINUSE') throw error
      if (windows || !retry || await listening(path)) return
      if (existsSync(path)) unlinkSync(path)
    }
  }
}
