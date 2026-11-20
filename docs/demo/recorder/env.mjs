import fs from 'node:fs'
import { startServer, waitHttp } from './lib.mjs'
const SCR = 'C:/Users/COMTREE/AppData/Local/Temp/claude/b9bfafca2aa0b69c/b92bc8a8-e891-4176-b279-a90e43672032/scratchpad'
export const PORT = 8771
export async function freshServer() {
  const dir = SCR + '/demo/run'
  fs.rmSync(dir, { recursive: true, force: true }); fs.mkdirSync(dir, { recursive: true })
  fs.copyFileSync(SCR + '/demo/baked.db', dir + '/happiness.db')
  const p = startServer({ port: PORT, dbDir: dir, backend: 'D:/Dev/sharing_happiness/backend', py: 'D:/Dev/sharing_happiness/backend/.venv/Scripts/python.exe' })
  await waitHttp(`http://127.0.0.1:${PORT}/api/health`)
  return p
}
