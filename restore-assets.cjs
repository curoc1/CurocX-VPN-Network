const {existsSync} = require('node:fs')
const {spawnSync} = require('node:child_process')
const exe = process.env.STUDIO_PYTHON || (existsSync('.venv/Scripts/python.exe') ? '.venv/Scripts/python.exe' : process.platform === 'win32' ? 'python' : 'python3')
const result = spawnSync(exe, ['restore_assets.py'], {stdio:'inherit'})
if (result.error) console.error(result.error.message)
process.exitCode = result.status ?? 1
