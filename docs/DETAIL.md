# GameArtKit

GameArtKit is a Host-only DeepSeek Harness plugin bundle. It registers the bundled **gameartkit** skill, so the skill is available to the model and as the user command `/gameartkit` in DeepSeek Harness sessions. It adds no separate page, tool, or network service.

![Isolated A/B on the synthetic Moss & Moth fixture: the reference, a build without GameArtKit, and a build with /gameartkit](preview.png)

## What it does

The skill turns a game or mini-game art reference screenshot plus the split asset images supplied by the user into a measured, verifiable **artkit spec package**, then can use that package to implement the visuals in an existing project:

- measures the reference and source assets (positions, sizes, colors, glyph/asset evidence) and records them in `spec.json` (schema `artkit-spec/1`);
- normalizes the usable artwork into `assets/` and keeps the reference and source material with annotations, a measurement grid, and a spec-driven preview built by `skill/scripts/artkit.py`;
- checks the specification (`artkit.py check`) and produces a human-readable README with evidence, source labels, and unresolved questions;
- when the user asks to implement, follows the measured spec in the current project while respecting that project's own instructions and conventions.

This is a spec-first workflow for real project code. It is **not** a screenshot-to-HTML game generator: the preview is a review artifact derived from the spec, not an automatically authored, shippable game page.

## Usage

Run the user-invocable skill with a request after the command, for example:

- `/gameartkit 处理 <assets-folder>` — inspect the reference and split assets, then produce an artkit spec package; no project code is changed.
- `/gameartkit 处理 <assets-folder> 并实装` — produce the spec package, then implement it in the same session.
- `/gameartkit 实装 <spec-folder>` — implement an existing spec package.
- `/gameartkit 检查 <spec-folder>` — check and report on a spec package without editing it.

The skill is also model-invocable (`modelInvocable: true`) when a request clearly asks for this kind of art-spec work.

### Modes

**Standard mode is the default.** It covers inspection, normalization, measurement, writing the spec, `check`, `build`, and a quick review and report. It does not run an automatic screenshot-comparison loop.

**Deep mode is opt-in** with `--deep` (`/gameartkit --deep …`) or the Chinese request wording `深度处理` / `高级深度`. It adds an agent-guided, bounded preview QA loop on top of standard mode: the agent has the preview rendered with a local Chrome/Chromium, compares it with the reference screenshot, reads QA artifacts (`qa/rendered.png`, `qa/diff.png`, `qa/qa.json`, `qa/report.md`), applies only objective execution fixes to the spec or code, then rebuilds, rechecks, and repeats for at most three rounds. Design judgment and open questions are never changed automatically. When a usable browser is unavailable, the skill may explicitly fall back to an existing `reference/rebuilt.png` with `--use-rebuilt` (labelled `prebuilt-rebuilt`, not live rendering); without that fallback deep QA is reported as skipped and the skill must not claim it ran. A browser that was found but failed to render is an error, not a silent skip.

## Requirements and runtime

- The Host plugin targets DeepSeek Harness `^0.3.0-rc.4` (declared in `engines.dsh`) and Node.js 20 or newer (declared in `engines.node`). It imports only Node.js built-in modules and has no runtime npm dependencies.
- The skill scripts require Python 3.10 or newer with Pillow and numpy. They do not need Playwright.
- Deep-mode preview QA additionally needs a local Chrome or Chromium installation. It is optional for standard mode and can fall back only as described above.
- The plugin itself makes no network requests. The quality of a spec is limited by the supplied reference and assets: missing art, fonts, or copy are recorded as open issues, not invented.

## State and limitations (v0.1.0)

- Host-only bundle: it contributes one bundled skill provider (`dsh-gameartkit`) whose candidate is `gameartkit` with resource base `skill/` inside the package. There is no Client UI slot.
- Destination art and screenshots must be ones the user is allowed to use; the skill does not add or license third-party assets.
- Deep QA checks objective rendering differences only. The script observes and writes QA artifacts; the agent may then make evidence-backed objective fixes within the three-round limit. It cannot prove brand/design intent, does not recover missing original art, and does not rewrite design decisions or `openIssues` by itself. A skipped deep QA pass is a limitation to report, not a silent success.
- The feature image is copied from the self-authored synthetic `paw-dice` example included in this repository (annotated reference beside the spec-driven preview); it is not third-party game art.

## For maintainers

- `index.js` registers the provider with `ctx.skills.registerProvider(...)`, returns the `gameartkit` candidate, and reads `skill/SKILL.md` on each `get()`, stripping its YAML frontmatter. A missing or empty skill file raises a clear error that names the missing path.
- `cordis.patch.yml` inserts the Host row `dsh-gameartkit`; `package.json` declares the bundle patch, locale/icon/runtime exports, packed files, and DSH/Node engine ranges.
- Keep `skill/`, `index.js`, `cordis.patch.yml`, `locale/*.json`, `icon.svg`, `docs/DETAIL.md`, and its single feature image `docs/preview.png` in the packed file list. `npm pack --dry-run` and `node scripts/verify-plugin.mjs` check the shell and the document's image reference.

---

## 中文概览

GameArtKit 是一个仅 Host 侧的 DeepSeek Harness 插件包。它注册内置 **gameartkit** skill，模型可调用，用户也可以用 `/gameartkit`。它不会新增独立页面或工具。

它把游戏/小游戏参考截图与用户提供的拆分素材整理成可核验的 **artkit 规格包**（`spec.json`、规范化 `assets/`、标注参考图与网格、由 `skill/scripts/artkit.py` 生成的按规格预览、README），并可在同一会话里按规格实装到现有项目。默认是**标准模式**：检查、归一化、量测、写规格、`check`、`build`、快速复查与汇报，不自动跑截图对比循环。**深度模式**需显式加 `--deep`（`/gameartkit --deep …`）或说「深度处理 / 高级深度」：在标准模式之上由 agent 依据证据进行有上限的预览 QA——使用本地 Chrome/Chromium 渲染预览、与参考图对比、读 QA 产物（`qa/rendered.png`、`qa/diff.png`、`qa/qa.json`、`qa/report.md`）、只修客观执行问题并重复检查，最多 3 轮。找不到浏览器时，仅在已有 `reference/rebuilt.png` 时可用 `--use-rebuilt` 显式降级并标为 `prebuilt-rebuilt`（不是实时渲染）；否则明确报告跳过，不会谎称已执行。找到浏览器但渲染失败是错误，不会静默降级。它不会自动改动设计判断或 `openIssues`。

依赖：DSH `^0.3.0-rc.4`、Node.js 20+（Host 插件，无运行时 npm 依赖）、Python 3.10+、Pillow、numpy；深度 QA 另需本地 Chrome/Chromium。它不是自动截图生成 HTML 游戏的工具，缺失的原画、字体或文案不会凭空补出。功能图为仓库自绘合成的 paw-dice 示例（参考图 + 按规格预览）。
