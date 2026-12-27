# Contributing to GameArtKit

Thanks for considering a contribution. GameArtKit is a small project with a deliberately narrow contract: measured specs for existing game/Canvas UIs, deterministic checks and builds, and honest optional QA. Changes that widen that contract should start with an issue or discussion describing the user problem.

## Ground rules

- Be factual in docs and reports. Do not claim a capability, test run, browser render, or publication state that was not actually verified.
- Never add private screenshots, project assets, fonts, or machine-specific paths to the repository, tests, examples, or docs. Use self-authored or clearly licensed material and record its provenance.
- Do not make deep QA the default or let it modify specifications and design decisions. `openIssues` stay open until a person decides.
- Keep base requirements to Python 3.10+, Pillow, and numpy. Chrome/Chromium is optional; do not add Playwright/Selenium or network-fetched assets to the core path.
- `artkit-spec/1` compatibility matters. If a schema change seems necessary, explain the migration and keep existing valid specs working where possible.

## Local setup

Python dependencies (from the repository root):

```bash
python3 -m pip install pillow numpy
```

Node.js 20+ is only needed for the plugin manifest tests and verification script. There is no build step and no runtime npm dependency to install.

## Tests

Run the Python suite:

```bash
python3 -m unittest discover -s tests -p "test_*.py" -v
```

Deep-mode browser tests use a local Chrome/Chromium when available. To exercise only the contracts that do not need a browser:

```bash
GAMEARTKIT_SKIP_CHROME=1 python3 -m unittest discover -s tests -p "test_*.py" -v
```

Run the Node plugin tests and the standalone plugin-shell check:

```bash
node --test tests/test_*.mjs
node scripts/verify-plugin.mjs
```

The unit tests use synthetic fixtures. Before opening a pull request that touches examples or docs, also verify the shipped example from a temporary copy:

```bash
python3 skill/scripts/artkit.py check examples/<example-spec-dir>
```

Use a copy if you want to run `build`, so generated changes do not mix with your source edits. A skipped browser test is not a browser-QA pass; say so in your pull request description.

## Trying the plugin locally

Use the `dsh` CLI version that matches the runtime you will launch (`0.4.0-rc.1` or compatible); an older `0.3.x` `dsh` will not load this release. `dsh plugin` also requires `pnpm` on `PATH`. Clone the repository if you have not already (`git clone https://github.com/haosizheng/dsh-gameartkit.git`), then from the directory that contains your clone, add the plugin to an existing profile you already launch:

```bash
dsh plugin --profile <your-profile> add ./dsh-gameartkit
```

For a brand-new profile, initialize it from the shipped `web` template first. `dsh plugin` alone creates only a `dsh-base` profile without the web app:

```bash
dsh --profile gameartkit-dev --from-default-profile web --dump-config > /dev/null
dsh plugin --profile gameartkit-dev add ./dsh-gameartkit
dsh --profile gameartkit-dev
```

`--from-default-profile` replaces the named profile with a fresh template copy; only use it with a new name or when you deliberately want to reset it. You can also install the published release with `dsh plugin --profile <name> add dsh-gameartkit`, or run `npm pack` and pass `./dsh-gameartkit-0.2.0.tgz` to the `add` command instead of the checkout path.

After changing the checkout, rebuild any generated preview with the bundled scripts and re-run the checks above.

## Documentation and assets

- Code examples should use paths relative to the repository or clearly named placeholders such as `<spec-dir>`.
- README screenshots must come from the synthetic example in `examples/`, or another asset with recorded permission. Do not use gameplay captures from other projects.
- Keep `README.md` and `README.zh.md` aligned on capabilities, commands, dependencies, and limitations; the Chinese page may be shorter but should not promise more.

## Submitting changes

Keep changes focused. In the pull request, list what changed, which commands you ran with their outcomes, and any known limitation or unverified area (for example, a deep-QA run skipped because Chrome was unavailable). Do not include generated caches, local profiles, or secrets.
