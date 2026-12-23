#!/usr/bin/env node
/**
 * Verify the GameArtKit DSH Host-plugin shell without a DSH installation.
 *
 * Checks the bundle manifest and metadata, the patch row, the packaged icon,
 * and the skill provider through a minimal fake `ctx.skills`. It also imports a
 * copy of index.js without skill/SKILL.md to prove that a missing bundled skill
 * fails loudly instead of producing an empty skill.
 *
 * Usage: node scripts/verify-plugin.mjs
 */

import assert from 'node:assert/strict'
import { access, cp, mkdir, mkdtemp, readFile, rm, stat, writeFile } from 'node:fs/promises'
import { constants } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, join, resolve, sep } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const readText = (name) => readFile(join(root, name), 'utf8')
const assertInsideRoot = (name) => {
  const target = resolve(root, name)
  assert.ok(target === root || target.startsWith(root + sep), `${name} must stay inside the package`)
  return target
}

const pkg = JSON.parse(await readText('package.json'))

// npm and DSH bundle manifest basics.
assert.equal(pkg.name, 'dsh-gameartkit')
assert.match(pkg.version, /^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?$/)
assert.equal(pkg.license, 'MIT')
assert.equal(pkg.type, 'module')
assert.equal(pkg.private, false)
assert.equal(pkg.dsh?.bundle?.patch, './cordis.patch.yml')
assert.equal(pkg.exports?.['.'], './index.js')
assert.equal(pkg.exports?.['./package.json'], './package.json')
assert.equal(pkg.exports?.['./cordis.patch.yml'], './cordis.patch.yml')
assert.equal(pkg.exports?.['./locale/*.json'], './locale/*.json')
assert.equal(pkg.exports?.['./icon'], './icon.svg')
assert.equal(pkg.icon, './icon.svg')
assert.equal(pkg.engines?.dsh, '^0.3.0-rc.4')
assert.match(pkg.engines?.node ?? '', />=20/)
for (const required of ['index.js', 'cordis.patch.yml', 'icon.svg', 'locale/*.json', 'docs', 'skill']) {
  assert.ok(pkg.files?.includes(required), `package.json files must include ${required}`)
}
assert.ok(pkg.peerDependencies === undefined || !Object.keys(pkg.peerDependencies).some((name) => name.startsWith('@deepseek-ai/')),
  'engines.dsh decides compatibility; do not add redundant @deepseek-ai peer ranges')

// The patch inserts exactly the Host row that resolves this package's index.js.
const patch = await readText('cordis.patch.yml')
assert.match(patch, /^- insert:\s*$/m)
assert.match(patch, /^\s+- id: ['"]?dsh-gameartkit['"]?\s*$/m)
assert.match(patch, /^\s+name: ['"]?dsh-gameartkit['"]?\s*$/m)
await access(assertInsideRoot(pkg.dsh.bundle.patch), constants.R_OK)

// Locale metadata read by Plugin Manager, without activating the plugin.
for (const locale of ['en', 'zh']) {
  const { meta } = JSON.parse(await readText(`locale/${locale}.json`))
  assert.equal(meta?.title, 'GameArtKit')
  assert.ok(typeof meta?.description === 'string' && meta.description.length > 40, `${locale} meta.description is too short`)
  assert.equal(meta?.detail, 'docs/DETAIL.md')
  assert.ok(meta.description.includes('/gameartkit'), `${locale} description must name the /gameartkit command`)
  assert.match(meta.description, /--deep/)
  assert.match(meta.description, /Python 3\.10/)
  assert.match(meta.description, /Pillow/)
  assert.match(meta.description, /numpy/)
  assert.match(meta.description, /Chrome/)
  assert.match(meta.description, locale === 'en' ? /agent-guided/ : /由 agent/)
  assert.match(meta.description, locale === 'en' ? /objective execution issues/ : /客观执行问题/)
}
const detailPath = assertInsideRoot('docs/DETAIL.md')
assert.ok((await stat(detailPath)).size < 1024 * 1024, 'DETAIL.md must fit pluginManager.detailMaxBytes')
const detail = await readText('docs/DETAIL.md')
for (const needle of ['/gameartkit', '--deep', 'Python 3.10', 'Pillow', 'numpy', 'Chrome', 'not']) {
  assert.ok(detail.includes(needle), `DETAIL.md must mention ${needle}`)
}
assert.match(detail, /not\*\* a screenshot-to-HTML game generator/i)
assert.doesNotMatch(detail, /No feature screenshot is shipped yet/i, 'DETAIL.md has an outdated no-screenshot statement')

// plugin-details: one local feature image referenced beside the detail document.
const imageRefs = [...detail.matchAll(/!\[([^\]]*)\]\(([^)]+)\)/g)]
assert.equal(imageRefs.length, 1, 'DETAIL.md must reference exactly one feature image')
const [, imageAlt, imageRef] = imageRefs[0]
assert.ok(imageAlt.trim().length > 0, 'the DETAIL.md image needs meaningful alternative text')
assert.ok(!/^[a-z][a-z\d+.-]*:/i.test(imageRef) && !imageRef.startsWith('/'), 'the DETAIL.md image must be a local relative file')
const imagePath = resolve(dirname(detailPath), imageRef)
assert.ok(imagePath.startsWith(root + sep), 'the DETAIL.md image must stay inside the package')
const imageBytes = await readFile(imagePath)
assert.ok(imageBytes.length <= 5 * 1024 * 1024, 'the DETAIL.md image must be at most 5 MiB')
assert.deepEqual(
  [...imageBytes.subarray(0, 8)],
  [0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a],
  'docs/preview.png must be a valid PNG (the screenshot copied from the synthetic example)',
)

// Icon: valid, self-contained SVG within the Host limits.
const icon = await readText('icon.svg')
assert.ok(Buffer.byteLength(icon) <= 256 * 1024, 'icon.svg must be at most 256 KiB')
assert.match(icon, /^<svg\b[^>]*\bwidth="36"[^>]*\bheight="36"[^>]*\bviewBox="0 0 36 36"/)
for (const forbidden of [/<script[\s>]/i, /<style[\s>]/i, /<foreignObject[\s>]/i, /<image[\s>]/i, /<text[\s>]/i, /\son[a-z]+\s*=/i, /\b(?:href|xlink:href)\s*=/i]) {
  assert.doesNotMatch(icon, forbidden)
}
for (const [, id] of icon.matchAll(/url\(#([^)]+)\)/g)) {
  assert.ok(icon.includes(`id="${id}"`), `icon.svg references missing paint/clip id ${id}`)
}

// Import the plugin through a fake ctx that records registerProvider().
async function loadProvider(entry) {
  const plugin = await import(pathToFileURL(entry).href)
  assert.equal(plugin.name, 'dsh-gameartkit')
  assert.deepEqual(plugin.inject, ['skills'])
  assert.equal(typeof plugin.apply, 'function')

  let factory
  const fakeCtx = {
    skills: {
      registerProvider(create) {
        factory = create
        return () => {}
      },
    },
  }
  plugin.apply(fakeCtx)
  assert.equal(typeof factory, 'function', 'apply() must call ctx.skills.registerProvider(factory)')
  return factory({ signal: new AbortController().signal, invalidate() {} })
}

const provider = await loadProvider(resolve(root, 'index.js'))
assert.equal(provider.name, 'dsh-gameartkit')
const listed = await provider.list({})
assert.equal(listed.length, 1)
const candidate = listed[0]
assert.equal(candidate.name, 'gameartkit')
assert.equal(candidate.provider, 'dsh-gameartkit')
assert.equal(candidate.source, 'bundled')
assert.equal(candidate.rank, 600)
assert.deepEqual(candidate.invocation, { modelInvocable: true, userInvocable: true })
assert.equal(candidate.resourceBase?.kind, 'directory')
assert.equal(resolve(candidate.resourceBase.path), join(root, 'skill'))
assert.equal(candidate.path, join(root, 'skill', 'SKILL.md'))

// Resource files called out by the skill workflow must be packaged.
for (const file of ['SKILL.md', 'scripts/artkit.py', 'references/spec-schema.md']) {
  await access(join(root, 'skill', file), constants.R_OK)
}

const skill = await provider.get(candidate)
assert.equal(skill.name, 'gameartkit')
assert.equal(skill.provider, 'dsh-gameartkit')
assert.equal(skill.source, 'bundled')
assert.deepEqual(skill.invocation, { modelInvocable: true, userInvocable: true })
assert.equal(skill.resourceBase.kind, 'directory')
assert.equal(resolve(skill.resourceBase.path), join(root, 'skill'))
assert.equal(skill.path, join(root, 'skill', 'SKILL.md'))
assert.ok(skill.content.length > 0, 'SKILL.md body must not be empty')
assert.ok(!skill.content.startsWith('---'), 'YAML frontmatter must not leak into the model-facing body')
assert.match(skill.content, /#\s/, 'SKILL.md body should be Markdown')
await assert.rejects(() => provider.get({ name: 'not-gameartkit' }), /unexpected candidate/i)

// A broken and a missing skill body must both produce a clear error.
const tmp = await mkdtemp(join(tmpdir(), 'gameartkit-verify-'))
try {
  await cp(join(root, 'package.json'), join(tmp, 'package.json'))
  await cp(join(root, 'index.js'), join(tmp, 'index.js'))
  const broken = await loadProvider(join(tmp, 'index.js'))
  const [brokenCandidate] = await broken.list({})
  await assert.rejects(
    () => broken.get(brokenCandidate),
    (error) => {
      assert.match(error.message, /could not read its bundled skill/i)
      assert.match(error.message, /SKILL\.md/)
      return true
    },
  )

  // Restoring the file makes the same provider usable again (get() reads it fresh).
  await mkdir(join(tmp, 'skill'), { recursive: true })
  await cp(join(root, 'skill', 'SKILL.md'), join(tmp, 'skill', 'SKILL.md'))
  assert.equal((await broken.get(brokenCandidate)).name, 'gameartkit')

  // Frontmatter with no instruction body is an error, not an empty skill.
  await writeFile(join(tmp, 'skill', 'SKILL.md'), '---\nname: gameartkit\ndescription: x\n---\n   \n')
  await assert.rejects(() => broken.get(brokenCandidate), /empty instruction body/i)

  await writeFile(join(tmp, 'skill', 'SKILL.md'), '---\nname: gameartkit\ndescription: x\nno close\n')
  await assert.rejects(() => broken.get(brokenCandidate), /unterminated YAML frontmatter/i)
} finally {
  await rm(tmp, { recursive: true, force: true })
}

console.log(`PASS GameArtKit plugin shell: provider dsh-gameartkit → gameartkit, ${skill.content.length} body chars, resourceBase skill/ resolves, missing/empty failure path covered by missing-body check.`)
