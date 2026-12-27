# Changelog

All notable changes to GameArtKit are recorded here. The project follows semantic versioning for its package and `artkit-spec/1` schema.

## 0.2.0 — DeepSeek Harness 0.4 compatibility and first npm release

### Changed

- Updated `engines.dsh` from `^0.3.0-rc.4` to `^0.4.0-rc.1`, so the bundle loads on DeepSeek Harness `0.4.0-rc.1`. The Host plugin still uses the unchanged `ctx.skills.registerProvider(...)` provider contract; runtime logic, skill instructions, the `artkit-spec/1` schema, and Python CLI behavior are unchanged.
- Dropped DeepSeek Harness 0.3 from the declared compatibility range. Keep using v0.1.0 in DSH 0.3 profiles.
- Updated the English and Chinese install documentation, plugin detail document, and roadmap for DSH 0.4 and npm installation.
- Updated the bundled `artkit.py --version` label to `0.2.0`.

### Added

- Published `dsh-gameartkit@0.2.0` to npm and documented installing the package by name.

### Verified

- `node --test tests/test_*.mjs`: 10/10 passing.
- `node scripts/verify-plugin.mjs`: passing.
- `GAMEARTKIT_SKIP_CHROME=1 python3 -m unittest discover -s tests -p "test_*.py" -v`: 69 tests, 4 browser-dependent tests skipped.

## 0.1.0 — initial public preview

This is the first public preview. The package is **not yet published on npm**; install it from a local checkout or packed tarball.

### Added

- **Isolated A/B README showcase** under `examples/ab-moss-and-moth/`: a new synthetic `Moss & Moth — Night Apothecary` reference and five raw assets, the exact shared brief and screenshot helper, and two final 1170×2532 builds made by separate fresh sessions (one without GameArtKit, one using `/gameartkit`). Includes objective pixel metrics and caveats: the single run was close and did not favour the treatment on whole-frame MAE. The `paw-dice` spec-rebuild example remains.
- **DeepSeek Harness Host plugin bundle** named `dsh-gameartkit`, declaring `engines.dsh: ^0.3.0-rc.4` and `engines.node: >=20`. It has no runtime npm dependencies and adds no Client UI, tool, service, or network call. `index.js` registers one bundled skill provider (`dsh-gameartkit`) through `ctx.skills.registerProvider`; `cordis.patch.yml` inserts the Host row, and locale/icon/detail metadata is included for DSH.
- **Bundled `gameartkit` skill**, available to the model and as the user command `/gameartkit`. It covers:
  - `处理 <assets-folder>` — inspect and measure a reference screenshot plus split art into an `<assets-folder>-spec/` package without changing project code;
  - `处理 <assets-folder> 并实装` and `实装 <spec-folder>` — implement the spec inside an existing project following that project's instructions and conventions;
  - `检查 <spec-folder>` — validate and review a spec package without editing it.
- **Standard mode as the default.** It performs inspection, normalization, measurement, spec authoring, `check`, `build`, a quick review, and reporting. It requires no browser and runs no render/diff loop.
- **Opt-in deep preview QA** via `--deep` or the explicit Chinese request `深度处理` / `高级深度`. `skill/scripts/qa_preview.py` renders the rebuilt preview canvas with local headless Chrome/Chromium at reference size, compares it with the reference, and writes `qa/rendered.png`, `diff.png`, `qa.json`, and `report.md` (by default under `<spec>/qa/`). It observes and writes only its output directory. When no browser is available, it either writes a clearly labelled `prebuilt-rebuilt` fallback from an existing reference-sized `reference/rebuilt.png` (or `--use-rebuilt`) or exits with an actionable error; it never claims live rendering it did not perform.
- **Bounded deep repair workflow in the skill:** at most three rounds including the baseline, limited to objective execution errors. Changes must be recorded before/after, be rebuilt, rechecked, and re-rendered; changes with no improvement are reverted. Design trade-offs, missing-art choices, copy/data decisions, and `openIssues` are never changed automatically, and metrics have no automatic pass/fail threshold.
- **Deterministic Python tooling** in `skill/scripts/artkit.py` with four commands:
  - `inspect` — read-only file inventory (actual format, dimensions, alpha bounds, dominant colours, SHA-256);
  - `normalize` — alpha thresholding and transparent-border trim with source/trim/hash reporting;
  - `check` — structural and asset validation with non-zero failure for errors;
  - `build` — regenerates annotated reference images, detail crops, a 100 px grid, and a spec-driven `preview.html`; it validates first and writes nothing on errors.
- **`artkit-spec/1` specification** with reference-pixel coordinates, asset provenance (`provided-normalized`, `reused-existing-source`, `extracted-from-reference`, `derived-preview-only`, `font`), typography, tokens, nested layers, layout relations, implementation notes, and `openIssues`. `spec.json` is the single source of truth; package READMEs summarize it.
- **Synthetic `paw-dice` example** under `examples/`: a self-authored vertical mini-game UI reference and five raw split assets, plus the complete `<name>-spec` package, annotated/grid images, preview, and screenshots. It intentionally leaves a source-vs-reference aspect-ratio conflict and missing-font uncertainty open for review. No private screenshots, project assets, or font files are included.
- **Tests and automation:** Python `unittest` coverage for CLI, core validation/build, examples, and QA contracts; Node tests for the plugin manifest/provider; `scripts/verify-plugin.mjs`; and a GitHub Actions workflow that runs the Python and Node suites. Browser-dependent tests can be skipped explicitly when Chrome is unavailable.
- **Documentation:** English and Chinese READMEs, plugin detail metadata, architecture and evidence/guardrail notes, roadmap, contribution guide, and this changelog. Licensed under the MIT License.

### Known limitations

- The model still makes semantic and measurement judgements; `check` is structural and cannot prove layout accuracy or visual fidelity.
- Deep QA compares the preview with the reference only. It does not verify device rendering, interaction, state, or an in-place implementation.
- Fonts are not recovered or bundled from screenshots; system-fallback rendering can differ between environments.
- The project is an early preview, not a general screenshot-to-HTML generator, a model-training effort, or a fully automatic implementation tool.
