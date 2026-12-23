"""CLI contract tests for skill/scripts/artkit.py."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from tests.support import (
    ARTKIT,
    combined_output,
    make_art,
    minimal_spec,
    run_artkit,
)


class CliBasicsTest(unittest.TestCase):
    def test_script_exists(self):
        self.assertTrue(ARTKIT.is_file(), f"missing {ARTKIT}")

    def test_top_level_help(self):
        proc = run_artkit("--help")
        self.assertEqual(proc.returncode, 0, combined_output(proc))
        out = proc.stdout
        for cmd in ("inspect", "normalize", "build", "check"):
            self.assertIn(cmd, out)

    def test_subcommand_help(self):
        for cmd in ("inspect", "normalize", "build", "check"):
            with self.subTest(cmd=cmd):
                proc = run_artkit(cmd, "--help")
                self.assertEqual(proc.returncode, 0, combined_output(proc))
                self.assertIn("usage", (proc.stdout + proc.stderr).lower())

    def test_version_flag(self):
        proc = run_artkit("--version")
        self.assertEqual(proc.returncode, 0, combined_output(proc))
        self.assertRegex(proc.stdout, r"\d+\.\d+\.\d+")

    def test_no_arguments_is_nonzero_and_readable(self):
        proc = run_artkit()
        self.assertNotEqual(proc.returncode, 0)
        self.assertTrue(proc.stderr.strip(), "expected an error message on stderr")
        self.assertIn("usage", (proc.stdout + proc.stderr).lower())

    def test_unknown_subcommand_is_nonzero_and_readable(self):
        proc = run_artkit("definitely-not-a-command")
        self.assertNotEqual(proc.returncode, 0)
        self.assertTrue(proc.stderr.strip())

    def test_check_on_missing_folder(self):
        with tempfile.TemporaryDirectory() as td:
            missing = Path(td) / "does-not-exist"
            proc = run_artkit("check", missing)
            self.assertNotEqual(proc.returncode, 0)
            self.assertTrue(proc.stderr.strip(), "expected readable stderr")
            self.assertIn("does-not-exist", proc.stderr)
            self.assertTrue(
                "规格包" in proc.stderr or "spec" in proc.stderr.lower(),
                proc.stderr,
            )
            self.assertFalse(missing.exists(), "check must not create the spec folder")

    def test_build_on_missing_folder(self):
        with tempfile.TemporaryDirectory() as td:
            missing = Path(td) / "does-not-exist"
            proc = run_artkit("build", missing)
            self.assertNotEqual(proc.returncode, 0)
            self.assertTrue(proc.stderr.strip())
            self.assertFalse(missing.exists(), "build must not create the spec folder")

    def test_check_on_folder_without_spec_json(self):
        with tempfile.TemporaryDirectory() as td:
            proc = run_artkit("check", td)
            self.assertNotEqual(proc.returncode, 0)
            self.assertTrue(proc.stderr.strip())
            self.assertIn("spec.json", proc.stderr)

    def test_check_on_malformed_json(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "spec.json").write_text("{ not valid json", encoding="utf-8")
            proc = run_artkit("check", root)
            self.assertNotEqual(proc.returncode, 0)
            self.assertTrue(combined_output(proc).strip())

    def test_check_does_not_modify_valid_package(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "pkg"
            minimal_spec(root)
            before = {
                p.relative_to(root): p.read_bytes()
                for p in root.rglob("*")
                if p.is_file()
            }
            proc = run_artkit("check", root)
            self.assertEqual(proc.returncode, 0, combined_output(proc))
            after = {
                p.relative_to(root): p.read_bytes()
                for p in root.rglob("*")
                if p.is_file()
            }
            self.assertEqual(before, after, "check must be read-only")

    def test_normalize_missing_source_is_readable_failure(self):
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "missing.png"
            dst = Path(td) / "out.png"
            proc = run_artkit("normalize", src, dst)
            self.assertNotEqual(proc.returncode, 0)
            self.assertTrue(proc.stderr.strip())
            self.assertFalse(dst.exists())

    def test_normalize_rejects_fully_transparent_image(self):
        from PIL import Image

        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "empty.png"
            dst = Path(td) / "out.png"
            Image.new("RGBA", (12, 12), (0, 0, 0, 0)).save(src, "PNG")
            proc = run_artkit("normalize", src, dst)
            self.assertNotEqual(proc.returncode, 0)
            self.assertTrue(proc.stderr.strip())
            self.assertFalse(dst.exists())

    def test_inspect_on_missing_folder_is_readable_failure(self):
        with tempfile.TemporaryDirectory() as td:
            missing = Path(td) / "no-such-art-folder"
            proc = run_artkit("inspect", missing)
            self.assertNotEqual(proc.returncode, 0)
            self.assertTrue(proc.stderr.strip())
            self.assertIn("no-such-art-folder", proc.stderr)
            self.assertFalse(missing.exists())

    def test_inspect_json_cli_roundtrip(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            make_art(root / "tile.png")
            out_json = root / "inspect.json"
            proc = run_artkit("inspect", root, "--json", out_json)
            self.assertEqual(proc.returncode, 0, combined_output(proc))
            self.assertTrue(out_json.is_file())
            rows = json.loads(out_json.read_text(encoding="utf-8"))
            self.assertEqual([r["file"] for r in rows], ["tile.png"])


if __name__ == "__main__":
    unittest.main()
