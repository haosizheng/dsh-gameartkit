"""Contract tests for the public examples under examples/.

Examples are authored in parallel with this suite. If no example spec exists yet,
the tests skip (they do not silently pass); once examples land they must check
clean, rebuild from a temporary copy, and contain no private paths.
"""
from __future__ import annotations

import json
import re
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from tests.support import (
    REPO_ROOT,
    combined_output,
    copy_spec_dir,
    find_example_specs,
    run_artkit,
)


EXAMPLES = REPO_ROOT / "examples"
GENERATED_OUTPUTS = (
    "preview.html",
    "reference/annotated.png",
    "reference/grid.png",
)
PRIVATE_NEEDLES = ("leidian", "/users/shibi", "cursor-test")
TEXT_SUFFIXES = {
    ".md",
    ".json",
    ".html",
    ".htm",
    ".txt",
    ".yml",
    ".yaml",
    ".js",
    ".mjs",
    ".css",
    ".svg",
    ".py",
    ".sh",
    ".toml",
}


def _require_specs(test: unittest.TestCase) -> list[Path]:
    specs = find_example_specs()
    if not specs:
        test.skipTest("public examples not ready yet (no examples/**/spec.json)")
    return specs


class ExamplesTest(unittest.TestCase):
    def test_examples_readme_exists(self):
        specs = _require_specs(self)
        readme = EXAMPLES / "README.md"
        self.assertTrue(readme.is_file(), f"missing {readme}")
        self.assertGreater(len(readme.read_text(encoding="utf-8").strip()), 80)
        # README should point at the demo content that actually exists.
        first_demo = specs[0].relative_to(EXAMPLES).parts[0]
        self.assertIn(first_demo, readme.read_text(encoding="utf-8"))

    def test_each_spec_package_has_readme(self):
        for spec_path in _require_specs(self):
            with self.subTest(spec=str(spec_path.relative_to(REPO_ROOT))):
                pkg = spec_path.parent
                readme = pkg / "README.md"
                self.assertTrue(readme.is_file(), f"missing {readme}")
                self.assertGreater(len(readme.read_text(encoding="utf-8").strip()), 80)

    def test_each_example_spec_checks_pass(self):
        for spec_path in _require_specs(self):
            with self.subTest(spec=str(spec_path.relative_to(REPO_ROOT))):
                with tempfile.TemporaryDirectory() as td:
                    pkg = copy_spec_dir(spec_path.parent, Path(td))
                    proc = run_artkit("check", pkg)
                    self.assertEqual(proc.returncode, 0, combined_output(proc))
                    self.assertIn("RESULT: PASS", proc.stdout)
                    self.assertNotIn("ERROR:", proc.stdout)

    def test_each_example_builds_from_temp_copy(self):
        for spec_path in _require_specs(self):
            with self.subTest(spec=str(spec_path.relative_to(REPO_ROOT))):
                original = spec_path.parent
                spec_bytes = spec_path.read_bytes()
                spec = json.loads(spec_bytes.decode("utf-8"))
                with tempfile.TemporaryDirectory() as td:
                    pkg = copy_spec_dir(original, Path(td))
                    # Remove generated artifacts so build must really regenerate them.
                    for rel in GENERATED_OUTPUTS:
                        target = pkg / rel
                        if target.exists():
                            target.unlink()
                    proc = run_artkit("build", pkg)
                    self.assertEqual(proc.returncode, 0, combined_output(proc))

                    preview = pkg / "preview.html"
                    annotated = pkg / "reference" / "annotated.png"
                    grid = pkg / "reference" / "grid.png"
                    for f in (preview, annotated, grid):
                        self.assertTrue(f.is_file(), f"build did not produce {f.name}")
                        self.assertGreater(f.stat().st_size, 0, f"{f.name} is empty")

                    # build must not rewrite spec.json or source assets.
                    self.assertEqual(pkg.joinpath("spec.json").read_bytes(), spec_bytes)

                    ref_rel = (spec.get("reference") or {}).get("file")
                    self.assertTrue(ref_rel, "example spec has no reference.file")
                    ref_file = pkg / ref_rel
                    self.assertTrue(ref_file.is_file(), f"missing reference {ref_rel}")
                    self.assertGreater(ref_file.stat().st_size, 0)
                    with Image.open(ref_file) as ref, Image.open(annotated) as ann, Image.open(
                        grid
                    ) as gr:
                        self.assertEqual(ann.size, ref.size)
                        self.assertEqual(gr.size, ref.size)

                    # Every asset declared in the spec exists and is non-empty.
                    for aid, asset in spec.get("assets", {}).items():
                        af = pkg / asset["file"]
                        self.assertTrue(
                            af.is_file() and af.stat().st_size > 0,
                            f"asset[{aid}] missing or empty: {asset['file']}",
                        )

                    html = preview.read_text(encoding="utf-8")
                    m = re.search(
                        r'<script[^>]*id="specData"[^>]*>(.*?)</script>', html, re.S
                    )
                    self.assertIsNotNone(m, "preview.html does not embed specData")
                    embedded = json.loads(m.group(1))
                    self.assertEqual(embedded, spec)
                    for token in ("__TITLE__", "__SPEC_JSON__", "__NNODES__"):
                        self.assertNotIn(token, html)

    def test_each_example_keeps_source_assets(self):
        specs = _require_specs(self)
        demos = sorted({p.relative_to(EXAMPLES).parts[0] for p in specs})
        for demo in demos:
            with self.subTest(demo=demo):
                demo_dir = EXAMPLES / demo
                source_dirs = [
                    d
                    for d in demo_dir.rglob("source")
                    if d.is_dir() and any(p.is_file() for p in d.rglob("*"))
                ]
                self.assertTrue(
                    source_dirs,
                    f"{demo} has no non-empty source/ directory with original assets",
                )
                # Each declared input with kind reference/source must exist.
                for spec_path in (sp for sp in specs if sp.is_relative_to(demo_dir)):
                    spec = json.loads(spec_path.read_text(encoding="utf-8"))
                    for inp in spec.get("inputs", []):
                        f = spec_path.parent / inp["file"]
                        if not f.exists():
                            # Inputs may live beside the spec package in the demo.
                            alt = demo_dir / inp["file"]
                            self.assertTrue(
                                alt.exists(),
                                f"{spec_path.parent.name}: input missing: {inp['file']}",
                            )

    def test_example_readme_local_links_resolve(self):
        specs = _require_specs(self)
        md_files = [EXAMPLES / "README.md"] + [sp.parent / "README.md" for sp in specs]
        broken: list[str] = []
        for md in md_files:
            if not md.is_file():
                continue
            text = md.read_text(encoding="utf-8")
            for target in re.findall(r"!?\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)", text):
                if target.startswith(("http://", "https://", "#", "mailto:")):
                    continue
                rel = target.split("#", 1)[0]
                if not rel:
                    continue
                resolved = (md.parent / rel).resolve()
                if not resolved.exists():
                    broken.append(f"{md.relative_to(REPO_ROOT)} -> {target}")
        self.assertEqual(broken, [], "broken local links in example READMEs:\n" + "\n".join(broken))

    def test_example_readme_check_counts_match_spec(self):
        specs = _require_specs(self)
        readmes = [EXAMPLES / "README.md"] + [sp.parent / "README.md" for sp in specs]
        for spec_path in specs:
            with tempfile.TemporaryDirectory() as td:
                pkg = copy_spec_dir(spec_path.parent, Path(td))
                proc = run_artkit("check", pkg)
                self.assertEqual(proc.returncode, 0, combined_output(proc))
            m = re.search(r"\|\s*(\d+)\s+nodes,\s*(\d+)\s+assets", proc.stdout)
            self.assertIsNotNone(m, f"unexpected check summary: {proc.stdout!r}")
            expected = (int(m.group(1)), int(m.group(2)))
            for readme in readmes:
                if not readme.is_file():
                    continue
                text = readme.read_text(encoding="utf-8")
                for n_nodes, n_assets in re.findall(
                    r"(\d+)\s+nodes,\s*(\d+)\s+assets", text
                ):
                    self.assertEqual(
                        (int(n_nodes), int(n_assets)),
                        expected,
                        f"{readme.relative_to(REPO_ROOT)} embeds stale check counts "
                        f"({n_nodes} nodes, {n_assets} assets); current spec has "
                        f"{expected[0]} nodes, {expected[1]} assets",
                    )

    def test_no_private_paths_in_examples(self):
        _require_specs(self)
        hits: list[str] = []
        for p in sorted(EXAMPLES.rglob("*")):
            if not p.is_file() or p.suffix.lower() not in TEXT_SUFFIXES:
                continue
            text = p.read_text(encoding="utf-8", errors="ignore").lower()
            for needle in PRIVATE_NEEDLES:
                if needle in text:
                    hits.append(f"{p.relative_to(REPO_ROOT)} contains {needle!r}")
        self.assertEqual(hits, [], "private/leidian references leaked into examples:\n" + "\n".join(hits))


class PublicDocsTest(unittest.TestCase):
    """Scan shipped text docs for private path leaks (missing files are skipped)."""

    def _public_text_files(self) -> list[Path]:
        candidates: list[Path] = []
        for name in (
            "README.md",
            "CHANGELOG.md",
            "LICENSE",
            "CONTRIBUTING.md",
            "package.json",
            "index.js",
            "cordis.patch.yml",
        ):
            p = REPO_ROOT / name
            if p.is_file():
                candidates.append(p)
        for dirname in ("docs", "examples", "locale", "skill"):
            d = REPO_ROOT / dirname
            if not d.is_dir():
                continue
            for p in d.rglob("*"):
                if not p.is_file() or p.suffix.lower() not in TEXT_SUFFIXES:
                    continue
                if any(part.startswith(".") for part in p.relative_to(REPO_ROOT).parts):
                    continue
                candidates.append(p)
        return sorted(set(candidates))

    def test_public_docs_have_no_private_paths(self):
        files = self._public_text_files()
        self.assertTrue(files, "expected at least skill docs to scan")
        hits: list[str] = []
        for p in files:
            text = p.read_text(encoding="utf-8", errors="ignore").lower()
            for needle in PRIVATE_NEEDLES:
                if needle in text:
                    hits.append(f"{p.relative_to(REPO_ROOT)} contains {needle!r}")
        self.assertEqual(hits, [], "private/leidian references in public files:\n" + "\n".join(hits))


if __name__ == "__main__":
    unittest.main()
