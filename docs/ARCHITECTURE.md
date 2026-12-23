# Architecture

GameArtKit is a DeepSeek Harness (DSH) Host plugin bundle for a narrow workflow: turn a reference screenshot plus the art pieces supplied alongside it into a **measured, checkable spec**, then use that spec to change an existing mini-game or Canvas UI in place. This document explains how the pieces fit and where the guarantees stop.

## What runs where

GameArtKit ships two layers:

1. **A DSH Host plugin surface.** [`index.js`](../index.js) registers one bundled skill provider named `dsh-gameartkit` on `ctx.skills`. Its only skill is `gameartkit`, marked model- and user-invocable, with its resource base pointing at the packaged [`skill/`](../skill/) directory. [`cordis.patch.yml`](../cordis.patch.yml) inserts that Host row; [`package.json`](../package.json) declares it as a bundle (`dsh.bundle.patch`). There is no Client page, no background service, and no network request.
2. **A skill plus local scripts.** [`skill/SKILL.md`](../skill/SKILL.md) holds the working method the model follows when `/gameartkit` runs. The bundled Python tools are [`skill/scripts/artkit.py`](../skill/scripts/artkit.py) for inspection, normalization, validation, and building, and [`skill/scripts/qa_preview.py`](../skill/scripts/qa_preview.py) for the optional deep-mode preview QA report.

Installing the plugin makes `/gameartkit` available inside DeepSeek Harness. It does not install a standalone CLI, an npm runtime dependency, or a browser automation framework. Python 3.10+, Pillow, and numpy must be available to run the bundled scripts; Chrome or Chromium is optional and only used by deep preview QA.

## The pipeline

```
reference screenshot + split art (possibly incomplete)
        │
        ▼
inspect ──► decide semantics ──► normalize assets ──► measure pixels
        │                                                │
        ▼                                                ▼
source/ backups, assets/ names                 rects, type, colour, layout, openIssues
                                                         │
                                                         ▼
                                             spec.json  (single source of truth)
                                              │   │
                                              │   └──► README.md (agent-written summary, not generated)
                                              ├── check ──► errors / warnings
                                              └── build ──► annotated.png, grid.png,
                                                            detail crops, preview.html
                                                         │
                       on explicit request ──────────────┼──► implement in existing project
                                                         │
                       explicit --deep / 深度处理 ───────┴──► qa_preview.py + bounded review loop
```

### 1. Inspect, then interpret

`artkit.py inspect` reads the input folder without modifying it. It reports each file's actual format, pixel size, mode, alpha bounding box and dominant colour where applicable, and SHA-256. The model then looks at the reference and each piece to decide what the screen actually is: a complete screen, an overlay on top of an existing HUD, an in-game frame with device chrome, or something else. Elements that are visible in the screenshot but belong to the runtime or platform are recorded as context (for example through `screenTreatment`) rather than redrawn as if they were new UI.

This split matters. The script can hash a file and measure a bounding box; it cannot know that a dark strip is the live game underneath a pause panel, or that a button in the reference already exists in the project. Those are semantic judgements and stay with the model and the user.

### 2. Normalize what is usable, preserve what was given

`artkit.py normalize` thresholds alpha, trims transparent borders, and reports the resulting size and hash. Artwork is written into `assets/` under stable names; untouched inputs are copied to `source/`. Every asset entry records where it came from and how much to trust it. The skill's evidence labels include:

- `provided-normalized` — supplied art, alpha-normalized and trimmed;
- `reused-existing-source` — existing art or fonts found in the project;
- `extracted-from-reference` — a candidate cut from the screenshot, with its limits noted;
- `derived-preview-only` — a backdrop or approximation used only to make the preview legible, not a production asset;
- `font` — a supplied or project font file.

Missing text, baked-in lettering, soft JPEG edges, or a source image that is only a blank plate are recorded rather than smoothed away. Conflicts between the art and the reference (colour, aspect ratio, missing glyphs) go into asset notes and `openIssues`; they are not silently "fixed".

### 3. Measure pixels and write the spec

All geometry is recorded in **reference-image pixels**, with the origin at the top left. An image or shape rect is its display box; a text rect is the ink bounding box (including stroke), not a CSS line box. The spec also holds a coordinate conversion note, typography, colour tokens, layer order, layout relations (centring, spacing, alignment), implementation notes, and unresolved questions. The model measures using local pixel sampling — Pillow/numpy as described in the skill references — cross-checks against evidence, and states confidence where the source is ambiguous.

The [`artkit-spec/1` format and schema](../skill/references/spec-schema.md) define the contract; `spec.json` is the single source of truth. The package README is a readable summary, not a second set of numbers to keep in sync.

### 4. Check and build deterministically

- `artkit.py check <spec-dir>` validates the structural contract: required keys and types, unique node ids, rects inside the canvas, asset references, typography references, file existence, declared sizes, and hashes. It returns non-zero on errors. It does **not** prove the layout is attractive, that a rect was measured correctly, or that an implementation works.
- `artkit.py build <spec-dir>` first runs the same checks, then writes `reference/annotated.png`, `reference/grid.png`, any configured detail crops, and `preview.html` from the spec. The preview embeds the spec JSON and draws the layers with Canvas APIs; its remaining image and font references are relative to the package. It is a review aid, not an automatically authored or shippable game page.

### 5. Implement in place

When the user asks for implementation as well, the skill reads the target project's own instructions and current code first. It reuses existing state, data, hit areas, draw functions, and asset-loading conventions; only presentation and integration should change. Coordinate conversions follow the project's runtime scale, and the project's tests or screenshots are used for verification. Design decisions that were left open — which colour wins, whether to stretch art, what copy a dynamic label should show — stay user decisions.

### 6. Optional preview QA (deep mode)

Standard mode stops after the spec, check/build artifacts, a quick review, and a report. **Deep mode is opt-in only**: `--deep` in the command or an explicit Chinese request such as `深度处理` (also `高级深度`). It adds a bounded loop around the preview, not around the whole engine and not around a claimed device test.

`qa_preview.py` renders the current `preview.html`'s rebuilt canvas in headless Chrome/Chromium at the reference dimensions, compares it with the reference, and writes four artifacts (by default under `<spec-dir>/qa/`):

| Artifact | Purpose |
|---|---|
| `rendered.png` | The rebuilt preview at reference size. A live render when the renderer is `chrome-headless`. |
| `diff.png` | Per-pixel heatmap of mean absolute RGB difference, for locating differences only. |
| `qa.json` | Machine-readable metrics, renderer details, per-region numbers, and open issues for context. |
| `report.md` | Human-readable report with the same caveats. |

Metrics include whole-image mean absolute RGB difference and RMSE, plus MAE/RMSE within each top-level layer's rectangle. Layer rectangles may overlap and are not exclusive attribution; the report has no automatic pass/fail threshold. Font rasterization, substituted fonts, JPEG noise, antialiasing, preview backdrops, and known open issues all contribute to the difference. Low numbers do not prove correctness, and high numbers do not prove a bug. The script only observes and writes its own output directory: it never edits `spec.json`, art, the reference, or `preview.html`.

The model then reviews the evidence and may repair **objective execution errors** where evidence shows something was transcribed or wired wrongly — for example a stale build, a broken reference, or a rect copied incorrectly. It must record before/after values, rebuild and recheck, rerun QA, keep a change only if it improves the same comparison, and stop after at most three rounds including the baseline. Colour/proportion trade-offs, intentional quirks, missing original art, copy/data choices, typography uncertainty, and existing `openIssues` are not repair candidates; they go back to the user even when they dominate the diff. This is a bounded agent-guided loop, not an autonomous art fixer.

**When Chrome is unavailable:** live rendering cannot happen. If the package already contains a reference-sized `reference/rebuilt.png` (or `--use-rebuilt` was passed), the script copies it to `rendered.png`, marks `renderer: "prebuilt-rebuilt"` and `live_render: false`, and the report warns that it is not a live render and may be stale. That mode cannot verify the current preview or confirm a repair. Without a usable `rebuilt.png`, the script exits non-zero with an actionable message; the skill must report deep QA as not run rather than inventing a result. If a browser is found but rendering fails, it also fails rather than silently falling back.

## Why a measured spec instead of screenshot-to-HTML?

General screenshot-to-code tools generate a new page or component from a visual reference. That is useful when the goal is a standalone prototype or a fresh front end. A mini-game HUD is a different problem: it lives inside an existing render loop or DOM layer, often on a Canvas at a virtual resolution, with live numbers, reused assets, input hot zones, and state transitions that a screenshot does not contain. Generating an unrelated page would duplicate logic, invent data, and leave integration to the user.

Measuring first keeps the work reviewable before code changes: geometry and uncertainty are explicit and can be checked against the screenshot; original files are preserved; provenance is recorded; and implementation is constrained to a spec instead of a model's impression of the image. The trade-off is narrower scope and more upfront measurement. GameArtKit is not a replacement for screenshot-to-code generators or design-token extractors, and it does not train or fine-tune a model. It complements them with a pixel-faithful, project-aware path for one class of UI.

## Guardrails and known limits

- **User decisions stay open.** Unresolved choices live in `openIssues` until the user decides; neither `build` nor deep QA closes them.
- **No true-device verification.** QA compares the preview with the reference. It does not launch the game, exercise input/state, or prove the implemented UI on a device.
- **The model still judges.** Art classification, measurements, reuse decisions, and repair attribution rely on the model following the skill. Pixel tooling reduces arithmetic errors; it does not remove misreading risk.
- **Optional dependencies are honest.** Pillow and numpy are required for the scripts. Deep QA needs a local Chrome/Chromium for live results and otherwise reports a labelled fallback or fails.
- **Inputs are not rewritten.** Normalization writes new outputs; `build`/`check` do not modify the spec; QA writes only its output directory.
- **No private assets or network calls are added by this repository.** The bundled demo is synthetic. Users are responsible for having the rights to the screenshots and art they process.
