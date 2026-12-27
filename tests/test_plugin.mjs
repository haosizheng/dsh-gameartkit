// Static + dynamic tests for the GameArtKit DeepSeek Harness Host plugin bundle.
// No DSH runtime, profile, or network is needed: index.js is imported directly
// and driven through a fake ctx.skills registry.
import test from 'node:test'
import assert from 'node:assert/strict'
import {
  existsSync,
  mkdtempSync,
  readFileSync,
  realpathSync,
  rmSync,
  statSync,
  writeFileSync,
  mkdirSync,
  copyFileSync,
} from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, join, relative, resolve, sep } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

const REPO = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const readJson = (rel) => JSON.parse(readFileSync(join(REPO, rel), 'utf8'))
const pkg = readJson('package.json')

function stripFrontmatter(text) {
  const normalized = text.replace(/^\uFEFF/, '')
  if (!normalized.startsWith('---')) return normalized.trim()
  const m = /^---[ \t]*\r?\n[\s\S]*?\r?\n---[ \t]*(?:\r?\n|$)/.exec(normalized)
  assert.ok(m, 'SKILL.md frontmatter must be terminated')
  return normalized.slice(m[0].length).trim()
}

function looksLikePlaceholder(text) {
  return /\b(TODO|TBD|FIXME|PLACEHOLDER)\b/.test(text) || /lorem ipsum/i.test(text)
}

function fileCoveredByPatterns(rel, patterns) {
  for (const pattern of patterns) {
    if (pattern === rel) return true
    if (rel.startsWith(pattern.replace(/\/+$/, '') + '/')) return true
    const rx = new RegExp(
      '^' +
        pattern
          .replace(/[.+^${}()|[\]\\]/g, '\\$&')
          .replace(/\*\*/g, '.*')
          .replace(/\*/g, '[^/]*') +
        '$',
    )
    if (rx.test(rel)) return true
  }
  return false
}

test('package.json: identity, license and bundle manifest', () => {
  assert.equal(pkg.name, 'dsh-gameartkit')
  assert.equal(pkg.license, 'MIT')
  assert.match(pkg.version, /^\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.-]+)?$/)
  assert.equal(pkg.type, 'module', 'ESM entrypoint expected')
  assert.ok(typeof pkg.description === 'string' && pkg.description.length > 20)
  assert.ok(pkg.dsh && pkg.dsh.bundle && typeof pkg.dsh.bundle.patch === 'string')
  assert.equal(pkg.engines?.dsh, '^0.4.0-rc.1', 'DSH compatibility range must track the supported release')

  const patchRel = pkg.dsh.bundle.patch.replace(/^\.\//, '')
  assert.ok(existsSync(join(REPO, patchRel)), `dsh.bundle.patch missing: ${patchRel}`)
  assert.ok(existsSync(join(REPO, 'docs', 'DETAIL.md')), 'docs/DETAIL.md missing')
  assert.ok(existsSync(join(REPO, 'icon.svg')), 'icon.svg missing')
  assert.ok(existsSync(join(REPO, 'locale', 'en.json')), 'locale/en.json missing')
  assert.ok(existsSync(join(REPO, 'locale', 'zh.json')), 'locale/zh.json missing')

  // No runtime npm dependencies for a Host-only bundle.
  assert.deepEqual(pkg.dependencies ?? {}, {})
})

test('package.json: exports resolve to real files', () => {
  assert.ok(pkg.exports && typeof pkg.exports === 'object')
  assert.equal(pkg.exports['.'], './index.js')
  assert.ok(existsSync(join(REPO, 'index.js')), 'index.js missing')

  for (const [key, target] of Object.entries(pkg.exports)) {
    assert.equal(typeof target, 'string', `export ${key} must map to a string`)
    if (target.includes('*')) {
      // Only locale wildcard exports are expected; both bundles must exist.
      assert.equal(target, './locale/*.json', `unexpected wildcard export ${key}`)
      assert.match(key, /^\.\/locale\/\*\.json$/)
      for (const loc of ['en', 'zh']) {
        assert.ok(existsSync(join(REPO, 'locale', `${loc}.json`)))
      }
    } else {
      assert.ok(existsSync(join(REPO, target)), `export ${key} -> ${target} missing`)
    }
  }

  const iconRel = (pkg.icon ?? './icon.svg').replace(/^\.\//, '')
  assert.ok(existsSync(join(REPO, iconRel)), `package icon missing: ${iconRel}`)
  assert.equal(resolve(REPO, iconRel), resolve(REPO, 'icon.svg'))
  const icon = readFileSync(join(REPO, iconRel), 'utf8')
  assert.match(icon, /<svg[\s>]/)
  assert.ok(statSync(join(REPO, iconRel)).size < 256 * 1024, 'icon over 256 KiB')
})

test('package.json: files whitelist exists and covers the shipped bundle', () => {
  assert.ok(Array.isArray(pkg.files) && pkg.files.length > 0)
  for (const entry of pkg.files) {
    if (!entry.includes('*')) {
      assert.ok(existsSync(join(REPO, entry)), `files entry missing on disk: ${entry}`)
    }
  }
  const required = [
    'index.js',
    'cordis.patch.yml',
    'icon.svg',
    'locale/en.json',
    'locale/zh.json',
    'docs/DETAIL.md',
    'skill/SKILL.md',
    'skill/scripts/artkit.py',
    'skill/references/spec-schema.md',
    'skill/references/measurement-playbook.md',
    'skill/references/implementation-playbook.md',
  ]
  for (const rel of required) {
    assert.ok(existsSync(join(REPO, rel)), `required bundle file missing: ${rel}`)
    assert.ok(
      fileCoveredByPatterns(rel, pkg.files),
      `files whitelist does not cover required bundle file: ${rel}`,
    )
  }
  assert.ok(fileCoveredByPatterns('skill/scripts/qa_preview.py', pkg.files))
})

test('cordis.patch.yml inserts the package-named Host plugin', () => {
  const patch = readFileSync(join(REPO, 'cordis.patch.yml'), 'utf8')
  assert.match(patch, /^\s*-\s*insert:\s*$/m, 'patch must have an insert list')
  const afterInsert = patch.split(/^\s*-\s*insert:\s*$/m)[1] ?? ''
  assert.ok(afterInsert.trim().length > 0, 'insert list must not be empty')
  const rows = afterInsert.split(/\n\s*-\s+/).slice(1)
  assert.ok(rows.length >= 1, 'insert must contain at least one plugin row')
  const row = rows.find((r) => new RegExp(`name:\\s*['"]?${pkg.name}['"]?(\\s|$)`).test(r))
  assert.ok(row, `patch must insert plugin named ${pkg.name}`)
  assert.match(row, /id:\s*['"]?dsh-gameartkit['"]?(\s|$)/)
})

test('locale metadata and detail document are present and non-placeholder', () => {
  for (const loc of ['en', 'zh']) {
    const data = readJson(`locale/${loc}.json`)
    assert.ok(data.meta, `locale/${loc}.json missing meta`)
    assert.equal(data.meta.title, 'GameArtKit')
    assert.ok(
      typeof data.meta.description === 'string' && data.meta.description.length > 40,
      `locale/${loc}.json meta.description too short`,
    )
    assert.equal(data.meta.detail, 'docs/DETAIL.md')
    assert.doesNotMatch(data.meta.description, /\b(TODO|TBD|FIXME|PLACEHOLDER)\b/)
    assert.ok(existsSync(join(REPO, data.meta.detail)), `missing detail doc ${data.meta.detail}`)
  }
  const detail = readFileSync(join(REPO, 'docs', 'DETAIL.md'), 'utf8')
  assert.ok(detail.trim().length > 200, 'DETAIL.md is unexpectedly short')
  assert.equal(looksLikePlaceholder(detail), false, 'DETAIL.md contains placeholder text')
  assert.match(detail, /\/gameartkit/, 'DETAIL.md should explain the /gameartkit invocation')
  assert.ok(detail.length < 1024 * 1024, 'DETAIL.md exceeds 1 MiB detail limit')
})

test('index.js exports the Host plugin activation shape', async () => {
  const mod = await import(pathToFileURL(join(REPO, 'index.js')).href)
  assert.equal(typeof mod.apply, 'function', 'index.js must export apply(ctx)')
  assert.ok(Array.isArray(mod.inject), 'inject must be an array')
  assert.ok(mod.inject.includes('skills'), "inject must include 'skills'")
  assert.equal(mod.name, 'dsh-gameartkit')
})

function fakeCtx() {
  const registrations = []
  const calls = []
  const ctx = {
    skills: {
      registerProvider(...args) {
        calls.push(['registerProvider', ...args])
        registrations.push(args)
        return () => {}
      },
    },
    effect(fn) {
      calls.push(['effect'])
      return typeof fn === 'function' ? fn() : undefined
    },
    on(...args) {
      calls.push(['on', ...args])
      return () => {}
    },
  }
  return { ctx, registrations, calls }
}

function resolveProvider(registration) {
  const first = registration[0]
  assert.ok(first, 'registerProvider called without a provider/factory')
  // Current shape: registerProvider(() => provider). Also tolerate a direct object.
  if (typeof first === 'function') {
    const provider = first()
    assert.ok(provider && typeof provider === 'object')
    return provider
  }
  if (typeof first === 'object' && typeof first.list !== 'function' && typeof first.register === 'function') {
    return first
  }
  return first
}

async function loadPluginFrom(dir) {
  const mod = await import(pathToFileURL(join(dir, 'index.js')).href + `?v=${Date.now()}-${Math.random()}`)
  const { ctx, registrations, calls } = fakeCtx()
  mod.apply(ctx, {})
  assert.ok(registrations.length >= 1, 'apply() did not call ctx.skills.registerProvider')
  return { mod, provider: resolveProvider(registrations[0]), registrations, calls }
}

test('fake ctx: registers one provider that lists the bundled gameartkit skill', async () => {
  const { provider: p } = await loadPluginFrom(REPO)
  assert.equal(typeof p.list, 'function')
  assert.equal(typeof p.get, 'function')
  assert.equal(typeof p.name, 'string')
  assert.ok(p.name.length > 0)

  const list = await p.list()
  assert.ok(Array.isArray(list), 'provider.list() must return an array')
  assert.equal(list.length, 1)
  const candidate = list[0]
  assert.equal(candidate.name, 'gameartkit')
  assert.equal(candidate.provider, p.name)
  assert.equal(candidate.source, 'bundled')
  assert.equal(typeof candidate.description, 'string')
  assert.ok(candidate.description.length > 20)
  assert.equal(candidate.invocation?.modelInvocable, true)
  assert.equal(candidate.invocation?.userInvocable, true)
  assert.equal(candidate.path, join(REPO, 'skill', 'SKILL.md'))
  assert.ok(existsSync(candidate.path), 'candidate.path must exist')

  // resourceBase must point inside this package at the real skill directory.
  const base = typeof candidate.resourceBase === 'string'
    ? candidate.resourceBase
    : candidate.resourceBase?.path
  assert.equal(typeof base, 'string')
  const baseAbs = resolve(base)
  assert.ok(existsSync(baseAbs), `resourceBase missing: ${baseAbs}`)
  const relBase = relative(REPO, baseAbs)
  assert.ok(
    relBase === 'skill' || relBase.startsWith('skill' + sep),
    `resourceBase must resolve to package skill/ (got ${relBase})`,
  )
  assert.ok(existsSync(join(baseAbs, 'SKILL.md')), 'resourceBase/SKILL.md missing')
  assert.ok(existsSync(join(baseAbs, 'scripts', 'artkit.py')), 'resourceBase/scripts/artkit.py missing')
  assert.ok(existsSync(join(baseAbs, 'references', 'spec-schema.md')), 'resourceBase/references missing')
})

test('provider.get returns complete SKILL.md body and rejects bad candidates', async () => {
  const { provider: p } = await loadPluginFrom(REPO)
  const [candidate] = await p.list()
  const entry = await p.get(candidate)
  assert.equal(entry.name, 'gameartkit')
  assert.equal(entry.provider, 'dsh-gameartkit')
  assert.equal(entry.source, 'bundled')
  assert.ok(entry.invocation?.modelInvocable === true && entry.invocation?.userInvocable === true)
  assert.equal(typeof entry.content, 'string')
  assert.ok(entry.content.length > 100, 'skill content is suspiciously short')

  const raw = readFileSync(join(REPO, 'skill', 'SKILL.md'), 'utf8')
  const expected = stripFrontmatter(raw)
  assert.equal(entry.content, expected, 'get().content must be the full SKILL.md body')
  assert.ok(!entry.content.startsWith('---'), 'YAML frontmatter must be stripped from content')
  assert.match(entry.content, /gameartkit/i)
  assert.ok(entry.resourceBase && entry.resourceBase.path, 'entry must carry resourceBase')

  await assert.rejects(() => p.get({ ...candidate, name: 'not-gameartkit' }), Error)
  await assert.rejects(() => p.get(null), Error)
})

test('provider surfaces a missing bundled SKILL.md as an error naming its path', async () => {
  const tmp = mkdtempSync(join(tmpdir(), 'gameartkit-plugin-'))
  try {
    copyFileSync(join(REPO, 'index.js'), join(tmp, 'index.js'))
    writeFileSync(join(tmp, 'package.json'), '{"type":"module"}\n', 'utf8')
    mkdirSync(join(tmp, 'skill'), { recursive: true })
    const { provider: p } = await loadPluginFrom(tmp)
    const [candidate] = await p.list()
    assert.equal(candidate.name, 'gameartkit')
    assert.ok(candidate.resourceBase.path.startsWith(realpathSync(tmp)))
    await assert.rejects(
      () => p.get(candidate),
      (err) => {
        assert.ok(err instanceof Error)
        assert.match(err.message, /SKILL\.md/)
        return true
      },
    )
  } finally {
    rmSync(tmp, { recursive: true, force: true })
  }
})

test('provider rejects an empty or frontmatter-only SKILL.md', async () => {
  const tmp = mkdtempSync(join(tmpdir(), 'gameartkit-plugin-empty-'))
  try {
    copyFileSync(join(REPO, 'index.js'), join(tmp, 'index.js'))
    writeFileSync(join(tmp, 'package.json'), '{"type":"module"}\n', 'utf8')
    mkdirSync(join(tmp, 'skill'), { recursive: true })
    writeFileSync(
      join(tmp, 'skill', 'SKILL.md'),
      '---\nname: gameartkit\ndescription: empty fixture\n---\n   \n',
      'utf8',
    )
    const { provider: p } = await loadPluginFrom(tmp)
    const [candidate] = await p.list()
    await assert.rejects(
      () => p.get(candidate),
      (err) => err instanceof Error && /empty|SKILL\.md|gameartkit/i.test(err.message),
    )
  } finally {
    rmSync(tmp, { recursive: true, force: true })
  }
})
