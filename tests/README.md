# GameArtKit tests

Run the Python suite from the repository root:

```bash
python3 -m unittest discover -s tests -p "test_*.py" -v
```

Requirements: Python 3.10+, Pillow, numpy (the same base dependencies as
`skill/scripts/artkit.py`). The Node 20 suite exercises the Host plugin manifest:

```bash
node --test tests/test_*.mjs
```

Layout:

- `test_cli.py` — CLI help, exit codes, readable failures, read-only `check`.
- `test_core.py` — `normalize` alpha/trim/hash, `inspect`, `check` pass and
  corruption diagnostics, `build` outputs and embedded spec data. All fixtures
  are synthesized into temporary directories with Pillow.
- `test_examples.py` — every public `examples/**/spec.json` must `check` PASS and
  rebuild from a temporary copy; source assets/READMEs must exist and local
  README links must resolve; shipped text must not contain private paths.
  Skips while no example spec exists yet.
- `test_qa_preview.py` — deep-mode QA CLI contracts; real headless Chrome run
  on a synthetic fixture and a public-example temp copy; `--use-rebuilt`
  fallback truthfulness; simulated missing-Chrome branches; stale/missing
  preview rejection. Live Chrome tests are auto-skipped when Chrome is
  unavailable or `GAMEARTKIT_SKIP_CHROME=1`.
- `test_plugin.mjs` — static manifest/patch checks, plus dynamic import of
  `index.js` against a fake Cordis context (no DSH runtime needed).

Chrome smoke runs are kept out of CI by default via `GAMEARTKIT_SKIP_CHROME=1`;
locally the suite runs the real render when Chrome/Chromium is installed.

## Isolation

Every fixture, rebuilt preview, QA artifact and rebuilt example copy is written
under `tempfile.TemporaryDirectory()`. The suite asserts `check` is read-only
and that public examples are only checked/rebuilt in temporary copies; it never
writes `examples/**`, `skill/**`, or creates a `qa/` directory in the repo.

With Chrome installed the Python suite runs 68 tests with 0 skips; under
`GAMEARTKIT_SKIP_CHROME=1` the 4 live-Chrome tests are skipped and the remaining
64 tests (including no-Chrome/prebuilt QA paths) still run.
