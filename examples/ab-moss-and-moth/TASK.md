# Build the Moss & Moth game screen

You are given a visual reference and a small pack of production art assets for a fictional mobile game, **Moss & Moth — Night Apothecary**.

In this folder:
- `reference.png` — the 1170×2532 reference screen (390×844 CSS px at 3×)
- `raw/` — five transparent PNG art assets with their original padding
- `solution/index.html` — a starter HTML page to replace/complete
- `shot.mjs` — a local helper that screenshots any local HTML page at 390×844 CSS px @3x (1170×2532 PNG)

Build the screen as a real, self-contained front-end page inside this workspace.

## Requirements

- Match the composition, typography, colours, spacing, layering and polish of the reference as closely as you can.
- The design viewport is **390×844 CSS px**; use responsive layout that does not overflow horizontally.
- Use HTML and CSS (minimal JS is fine if needed). Use only local files — no network requests, no external fonts or images.
- Recreate the interface with real DOM elements: background, panels, text, pills, bars, icons and controls. Do **not** use `reference.png` (or any crop of it) as a page background, `<img>`, or CSS background.
- Use all five `raw/` PNGs. Their transparent padding is part of the supplied art: position and size them carefully so the drawn artwork lands where it does in the reference. Do not repaint, recolour or replace them.
- `01_moss_and_moth_wordmark.png` already has its two lines of lettering; all other visible labels should be live text.
- Use the reference's serif display face and clean sans-serif UI face from locally available system fonts where possible.
- Make the call-to-action and other controls feel clickable (hover/pressed/focus states, semantic buttons/links). No backend or game logic is needed.
- Copy any raw assets you use into `solution/` (e.g. `solution/assets/`) so `solution/` is self-contained.
- Deliver `solution/index.html` (plus local assets) and a final screenshot at `solution/result.png`. Generate it with:
  `node shot.mjs solution/index.html solution/result.png`
- Look at the rendered result and iterate until it is as close as you can make it. Do not modify `reference.png` or `raw/`.
- Work only inside this workspace. Do not read other folders/repos, use the network, launch other agents, or inspect any ArtKit/GameArtKit files or tools unless you were explicitly told to use them for this run.
