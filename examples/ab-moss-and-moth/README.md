# Isolated A/B: Moss & Moth — Night Apothecary

![Three-panel comparison: reference, without GameArtKit, with GameArtKit](../screenshots/moss-and-moth-ab.png)

A single A/B run showing what a fresh DSH session produced with and without the bundled GameArtKit skill. This is an illustrative check, not a statistically controlled benchmark or a general claim about model quality.

## Question

Given **the same reference screenshot, the same five raw PNG assets, the same starter page and the same task**, how do two independent fresh sessions compare when one does not use GameArtKit and the other uses `/gameartkit`?

## Setup

1. A separate fresh subagent produced a brand-new synthetic target, **Moss & Moth — Night Apothecary**: a 1170×2532 portrait game order screen and five original RGBA raw PNGs with transparent padding. It used only Pillow/numpy and local system fonts, not existing `paw-dice` art, private project material, or the network. The fixture was frozen before either test session started.
2. Two identical workspaces were created, each with only `reference.png`, `raw/`, a starter `solution/index.html`, [`TASK.md`](TASK.md) and [`shot.mjs`](shot.mjs). The task is 390×844 CSS px, real DOM text/controls, all five raw assets, local files only, no reference bitmap as page background.
3. **Without GameArtKit:** a fresh `subagent` session was started while the `dsh-gameartkit` bundle was disabled in the desktop profile. Its prompt forbade skills, plugins, subagents, the network and reading any folder outside its workspace. It reports using no skill or plugin. (The bundle was re-enabled for the other run while this session was still finishing; the sessions were separate and it was not given the bundle's output.) It measured the reference with its own image analysis/SVG/CSS work.
4. **With GameArtKit:** a different fresh `subagent` session was started after re-enabling the bundle. It was told to load the installed `gameartkit` skill and apply its workflow, using nothing outside its own workspace and the installed skill package. It ran `inspect`/`normalize`, wrote a spec (84 layers/nodes), passed `artkit.py check` with 0 errors and 0 warnings, built annotations/grid/preview, implemented the screen, and iterated from screenshots. The run did not request `--deep`.
5. Both runs used the same default subagent model route (no model override) and the same helper to capture 1170×2532 PNGs at 390×844 CSS px @3×. The lead re-captured both final `index.html` files with `shot.mjs`; the resulting bytes matched each agent's own final `result.png`.

Archival layout differs slightly from the working sessions: the copied session's `solution/` contents are stored under `without-gameartkit/` and `with-gameartkit/` here. Each archived page is self-contained with its `assets/`.

To re-capture from a group directory:

```bash
cd without-gameartkit   # or with-gameartkit
node ../shot.mjs index.html /tmp/recheck.png
```

## Result

- Both outputs are close to the reference and use all five raw assets. Both spent roughly the same order of wall-clock time (~20 minutes) and completed in one session.
- Whole-frame RGB mean absolute error against the 1170×2532 reference (0–255 scale): **6.40 without GameArtKit**, **7.29 with GameArtKit**. RMSE: 18.47 vs 21.01. Lower is only “closer on average pixels”; this coarse metric does not measure typography, usability, maintainability or code quality. In this single run it did **not** favour the GameArtKit output.
- The visible differences are modest. Without GameArtKit, the agent independently built a strong hand-typed HTML/CSS page with inline SVG scenery. With GameArtKit, the agent additionally produced a measured `artkit-spec/1` package (not archived here) and an annotated reference/grid/preview; its page follows those recorded measurements but still approximates background foliage and some small glyph shapes. The main demonstrated difference is therefore the **explicit, inspectable measurement trail**, not a dramatic final-image jump.
- Neither run was a full application test: there are CSS hover/focus states, but no real gameplay state, canvas integration, device rendering, or interaction QA was run.

## Files and verification

| Path | What it is |
|---|---|
| `reference.png` | Blind target, 1170×2532 RGB. SHA-256 `105662b267d53e143f044130a9cbc8a748061f8f24a707da58b954dd2f4d6ba2`. |
| `raw/*.png` | Five original RGBA assets shown to both runs. |
| `TASK.md` | The exact shared task text given to both sessions. |
| `shot.mjs` | The shared headless-Chrome capture helper. |
| `without-gameartkit/` | Baseline `index.html`, local `assets/` and final 1170×2532 `result.png` (SHA-256 `db849fbfc09cd56efd39a274685e049be2930fd05d4c06e564c2fe46ef75f5c1`). |
| `with-gameartkit/` | Treatment `index.html`, local `assets/` and final 1170×2532 `result.png` (SHA-256 `381e6d194e3f85d0b1fe71305d60d6cea78cf34ae3518568bbbcb968f88f0f0a`). |

## Caveats

- **n = 1 per arm.** Model sampling, task wording, fixture style and the agents' own choices can change the result. A lower screen MAE would not by itself prove a better workflow either.
- **The baseline was strong.** It was allowed to measure the reference by its own means; “without GameArtKit” does not mean a deliberately weak strawman.
- **Task mismatch with the product's main use case.** In this test GameArtKit implemented into a blank greenfield page. Its usual target is an existing mini-game/Canvas project with existing state and code; screenshot fidelity on a synthetic static screen is only one narrow slice.
- **The target is synthetic.** Flat colours, canonical system fonts and explicit raw assets simplify tasks common in real game art. It does not cover animation, state changes, localization, dynamic data, shader/Canvas round trips or licensing issues.
- The archived HTML pages were generated by independent agents and are illustrative outputs, not part of the plugin package or guaranteed examples of production code.
