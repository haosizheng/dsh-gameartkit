/**
 * GameArtKit — DeepSeek Harness Host plugin.
 *
 * Registers one immutable, bundled skill provider named `dsh-gameartkit` that owns
 * the `gameartkit` skill. The skill body and all of its references/scripts ship
 * inside this package under ./skill/. DeepSeek Harness exposes the skill to
 * the model and as the user command `/gameartkit`.
 */

import { readFile } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'

const PROVIDER_NAME = 'dsh-gameartkit'
const SKILL_NAME = 'gameartkit'
const SKILL_SOURCE = 'bundled'

// Same precedence tier as the other packaged/bundled skill providers in DSH.
const SKILL_RANK = 600

const SKILL_DESCRIPTION =
  'Turn game-art reference screenshots and split assets into a measured, verifiable artkit spec package (spec.json, assets, annotated references, preview) and implement that spec in an existing project. Use when the user invokes /gameartkit or asks to process, inspect, implement, or QA game-art assets. Optional --deep adds a bounded preview render/compare/repair QA loop.'

const SKILL_BODY_URL = new URL('./skill/SKILL.md', import.meta.url)
const SKILL_DIR = fileURLToPath(new URL('./skill/', import.meta.url))

const RESOURCE_BASE = Object.freeze({
  kind: 'directory',
  path: SKILL_DIR,
})

const INVOCATION = Object.freeze({
  modelInvocable: true,
  userInvocable: true,
})

const CANDIDATE = Object.freeze({
  name: SKILL_NAME,
  description: SKILL_DESCRIPTION,
  invocation: INVOCATION,
  provider: PROVIDER_NAME,
  source: SKILL_SOURCE,
  resourceBase: RESOURCE_BASE,
  rank: SKILL_RANK,
  path: fileURLToPath(SKILL_BODY_URL),
  locator: SKILL_BODY_URL.href,
})

/**
 * Return the Markdown body of the bundled SKILL.md.
 *
 * Skill frontmatter is routing metadata for filesystem skills; DSH's bundled
 * providers return the instruction body (the filesystem provider parses and
 * removes it too). Errors are surfaced with the exact file path instead of
 * being turned into an empty skill.
 */
async function readSkillBody() {
  let raw
  try {
    raw = await readFile(SKILL_BODY_URL, 'utf8')
  } catch (cause) {
    throw new Error(
      `GameArtKit could not read its bundled skill at ${fileURLToPath(SKILL_BODY_URL)}. ` +
        'Reinstall the dsh-gameartkit bundle so its packaged skill/ directory is present.',
      { cause },
    )
  }

  const text = raw.replace(/^\uFEFF/, '')
  let body = text
  if (text.startsWith('---')) {
    const frontmatter = /^---[ \t]*\r?\n[\s\S]*?\r?\n---[ \t]*(?:\r?\n|$)/.exec(text)
    if (frontmatter === null) {
      throw new Error(
        `GameArtKit's bundled skill at ${fileURLToPath(SKILL_BODY_URL)} has an unterminated YAML frontmatter block.`,
      )
    }
    body = text.slice(frontmatter[0].length)
  }

  body = body.trim()
  if (body.length === 0) {
    throw new Error(
      `GameArtKit's bundled skill at ${fileURLToPath(SKILL_BODY_URL)} has an empty instruction body.`,
    )
  }
  return body
}

const provider = {
  name: PROVIDER_NAME,
  async list() {
    return [CANDIDATE]
  },
  async get(candidate) {
    if (candidate === null || typeof candidate !== 'object' || candidate.name !== SKILL_NAME) {
      throw new Error(
        `GameArtKit's skill provider was asked to load an unexpected candidate: ${String(candidate?.name)}`,
      )
    }

    return {
      name: SKILL_NAME,
      description: SKILL_DESCRIPTION,
      invocation: INVOCATION,
      provider: PROVIDER_NAME,
      source: SKILL_SOURCE,
      resourceBase: RESOURCE_BASE,
      path: fileURLToPath(SKILL_BODY_URL),
      content: await readSkillBody(),
    }
  },
}

/** Cordis plugin name. */
export const name = 'dsh-gameartkit'

/** The skill registry is the only Host service this plugin needs. */
export const inject = ['skills']

/** Register the bundled `gameartkit` skill provider on `ctx.skills`. */
export function apply(ctx) {
  ctx.skills.registerProvider(() => provider)
}
