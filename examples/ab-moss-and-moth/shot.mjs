#!/usr/bin/env node
// Capture a 1170x2532 screenshot (390x844 CSS px @3x) of a local HTML page.
// Usage: node shot.mjs <input.html> <output.png>
import { existsSync, mkdtempSync, rmSync, statSync } from 'node:fs'
import { spawnSync } from 'node:child_process'
import { tmpdir } from 'node:os'
import { basename, dirname, join, resolve } from 'node:path'
import { pathToFileURL } from 'node:url'

const [inputArg, outputArg] = process.argv.slice(2)
if (!inputArg || !outputArg) {
  console.error('Usage: node shot.mjs <input.html> <output.png>')
  process.exit(2)
}
const input = resolve(inputArg)
const output = resolve(outputArg)
if (!existsSync(input)) {
  console.error(`shot.mjs: input not found: ${input}`)
  process.exit(2)
}
const candidates = [
  process.env.CHROME_BIN,
  '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
  '/usr/bin/google-chrome',
  '/usr/bin/chromium',
  '/usr/bin/chromium-browser',
].filter(Boolean)
const chrome = candidates.find((p) => existsSync(p))
if (!chrome) {
  console.error('shot.mjs: Chrome/Chromium not found; set CHROME_BIN to the executable.')
  process.exit(2)
}
const profile = mkdtempSync(join(tmpdir(), 'gak-shot-'))
try {
  const args = [
    '--headless=new',
    '--disable-gpu',
    '--no-first-run',
    '--no-default-browser-check',
    '--hide-scrollbars',
    `--user-data-dir=${profile}`,
    '--window-size=390,844',
    '--force-device-scale-factor=3',
    '--virtual-time-budget=5000',
    `--screenshot=${output}`,
    pathToFileURL(input).href,
  ]
  const r = spawnSync(chrome, args, { encoding: 'utf8', timeout: 60000 })
  if (r.status !== 0 || !existsSync(output) || statSync(output).size < 1000) {
    console.error(`shot.mjs: capture failed (exit ${r.status})`)
    if (r.stderr) console.error(r.stderr.split('\n').filter(Boolean).slice(-8).join('\n'))
    process.exit(1)
  }
  console.log(`wrote ${output} (${statSync(output).size} bytes)`)
} finally {
  rmSync(profile, { recursive: true, force: true })
}
