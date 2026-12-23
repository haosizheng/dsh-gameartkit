"""Deep-mode preview QA tests for skill/scripts/qa_preview.py.

All spec packages are synthetic fixtures created in temporary directories.
Prebuilt-fallback and no-Chrome paths run deterministically everywhere; the live
Chrome test is skipped when GAMEARTKIT_SKIP_CHROME=1 (used by CI) or when no
Chrome/Chromium is installed.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

from tests.support import (
    QA_PREVIEW,
    SCRIPTS_DIR,
    combined_output,
    copy_spec_dir,
    find_example_specs,
    minimal_spec,
    python_env,
    run_artkit,
    run_py,
    sha256_file,
)


OUTPUT_FILES = {"rendered.png", "diff.png", "qa.json", "report.md"}


def snapshot_tree(root: Path, *, ignore_top: set[str] | None = None) -> dict[str, str]:
    ignore_top = ignore_top or set()
    out: dict[str, str] = {}
    for p in sorted(root.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(root)
        if rel.parts and rel.parts[0] in ignore_top:
            continue
        out[rel.as_posix()] = sha256_file(p)
    return out


def make_rebuilt_fixture(root: Path) -> Path:
    """Copy the reference into reference/rebuilt.png and paint a clear diff patch."""
    ref = root / "reference" / "reference.png"
    rebuilt = root / "reference" / "rebuilt.png"
    with Image.open(ref) as im:
        arr = np.array(im.convert("RGB"))
    arr[60:84, 40:80] = (255, 255, 255)
    Image.fromarray(arr).save(rebuilt, "PNG")
    return rebuilt


@unittest.skipUnless(QA_PREVIEW.is_file(), "skill/scripts/qa_preview.py not present yet")
class QaPreviewTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Fail early and clearly if the shipped base tool cannot build the fixture.
        cls._probe_td = tempfile.TemporaryDirectory()
        probe = Path(cls._probe_td.name) / "pkg"
        minimal_spec(probe)
        proc = run_artkit("build", probe)
        if proc.returncode != 0:
            raise AssertionError("artkit build failed on QA fixture:\n" + combined_output(proc))

    @classmethod
    def tearDownClass(cls):
        cls._probe_td.cleanup()

    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.tmp = Path(self._td.name)
        self.root = copy_spec_dir(Path(self._probe_td.name) / "pkg", self.tmp)
        self.spec = json.loads((self.root / "spec.json").read_text(encoding="utf-8"))

    def tearDown(self):
        self._td.cleanup()

    def qa(self, *args, timeout: int = 180):
        return run_py(QA_PREVIEW, *args, timeout=timeout)

    # ------------------------------------------------------------------ CLI basics
    def test_help(self):
        proc = run_py(QA_PREVIEW, "--help")
        self.assertEqual(proc.returncode, 0, combined_output(proc))
        out = proc.stdout + proc.stderr
        self.assertIn("usage", out.lower())
        for token in ("--use-rebuilt", "--chrome", "--out-dir", "spec_dir"):
            self.assertIn(token, out)

    def test_no_arguments_is_usage_error(self):
        proc = run_py(QA_PREVIEW)
        self.assertNotEqual(proc.returncode, 0)
        self.assertTrue(proc.stderr.strip())
        self.assertIn("usage", (proc.stdout + proc.stderr).lower())

    def test_missing_spec_dir_fails_readably(self):
        out_dir = self.tmp / "out"
        missing = self.tmp / "no-such-spec"
        proc = self.qa(missing, "--use-rebuilt", "--out-dir", out_dir)
        self.assertNotEqual(proc.returncode, 0)
        self.assertTrue(proc.stderr.strip())
        self.assertIn("no-such-spec", proc.stderr)
        self.assertFalse(missing.exists())
        self.assert_no_outputs(out_dir)

    def test_missing_spec_json_fails_readably(self):
        (self.root / "spec.json").unlink()
        out_dir = self.tmp / "out"
        proc = self.qa(self.root, "--use-rebuilt", "--out-dir", out_dir)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("spec.json", proc.stderr)
        self.assert_no_outputs(out_dir)

    def test_missing_reference_fails_readably(self):
        (self.root / "reference" / "reference.png").unlink()
        out_dir = self.tmp / "out"
        proc = self.qa(self.root, "--use-rebuilt", "--out-dir", out_dir)
        self.assertNotEqual(proc.returncode, 0)
        self.assertTrue(proc.stderr.strip())
        self.assertTrue(
            "reference" in proc.stderr.lower() or "参考图" in proc.stderr,
            proc.stderr,
        )
        self.assert_no_outputs(out_dir)

    def test_invalid_explicit_chrome_is_an_error_not_a_fallback(self):
        make_rebuilt_fixture(self.root)
        out_dir = self.tmp / "out"
        bogus = self.tmp / "definitely-not-chrome"
        proc = self.qa(
            self.root, "--chrome", bogus, "--out-dir", out_dir
        )
        self.assertNotEqual(proc.returncode, 0)
        self.assertTrue(proc.stderr.strip())
        self.assertIn("definitely-not-chrome", proc.stderr)
        self.assertIn("--use-rebuilt", proc.stderr)
        self.assert_no_outputs(out_dir)

    def assert_no_outputs(self, out_dir: Path):
        for name in OUTPUT_FILES:
            self.assertFalse(
                (out_dir / name).exists(),
                f"failed QA must not leave a partial {name}",
            )

    # ------------------------------------------------------- use-rebuilt fallback
    def test_use_rebuilt_requires_rebuilt_png(self):
        out_dir = self.tmp / "out"
        before = snapshot_tree(self.root)
        proc = self.qa(self.root, "--use-rebuilt", "--out-dir", out_dir)
        self.assertNotEqual(proc.returncode, 0, "must not fake success without rebuilt.png")
        self.assertTrue(proc.stderr.strip())
        self.assertIn("rebuilt.png", proc.stderr)
        self.assert_no_outputs(out_dir)
        self.assertEqual(before, snapshot_tree(self.root))
        self.assertFalse((self.root / "qa").exists(), "must not write into spec dir when --out-dir is set")

    def test_use_rebuilt_rejects_wrong_size(self):
        make_rebuilt_fixture(self.root)
        Image.new("RGB", (100, 100), (255, 255, 255)).save(
            self.root / "reference" / "rebuilt.png", "PNG"
        )
        out_dir = self.tmp / "out"
        proc = self.qa(self.root, "--use-rebuilt", "--out-dir", out_dir)
        self.assertNotEqual(proc.returncode, 0)
        self.assertTrue(proc.stderr.strip())
        self.assertTrue(
            "rebuilt.png" in proc.stderr or "尺寸" in proc.stderr,
            proc.stderr,
        )
        self.assert_no_outputs(out_dir)

    def test_use_rebuilt_success_writes_truthful_artifacts(self):
        rebuilt_path = make_rebuilt_fixture(self.root)
        out_dir = self.tmp / "out"
        before = snapshot_tree(self.root)
        proc = self.qa(
            self.root, "--use-rebuilt", "--out-dir", out_dir, "--round", "2"
        )
        self.assertEqual(proc.returncode, 0, combined_output(proc))
        self.assertEqual(
            {p.name for p in out_dir.iterdir()},
            OUTPUT_FILES,
            "out-dir must contain exactly the four public artifacts (no staging debris)",
        )
        # Source package is untouched (including absence of spec_dir/qa).
        self.assertEqual(before, snapshot_tree(self.root))
        self.assertFalse((self.root / "qa").exists())

        for name in OUTPUT_FILES:
            p = out_dir / name
            self.assertTrue(p.is_file() and p.stat().st_size > 0, f"missing/empty {name}")

        qa = json.loads((out_dir / "qa.json").read_text(encoding="utf-8"))
        self.assertEqual(qa.get("schema"), "artkit-preview-qa/1")
        self.assertEqual(qa.get("renderer"), "prebuilt-rebuilt")
        self.assertEqual(qa.get("round"), 2)
        self.assertFalse(qa["renderer_detail"].get("live_render"))
        detail = qa["renderer_detail"]
        self.assertEqual(detail.get("source"), "reference/rebuilt.png")
        self.assertTrue(
            str(detail.get("reason", "")).strip(),
            "renderer_detail must record why prebuilt was used",
        )
        self.assertEqual(qa["view"]["width"], 240)
        self.assertEqual(qa["view"]["height"], 160)
        self.assertEqual(qa["view"]["unit"], "ref px")
        self.assertEqual(qa["rendered"]["file"], "rendered.png")
        self.assertEqual(qa["rendered"]["width"], 240)
        self.assertEqual(qa["rendered"]["height"], 160)
        self.assertEqual(qa["diff_image"]["file"], "diff.png")
        self.assertEqual(qa["diff_image"]["width"], 240)
        self.assertEqual(qa["diff_image"]["height"], 160)
        self.assertEqual(
            [(i.get("id"), i.get("severity")) for i in qa.get("open_issues", [])],
            [(i["id"], i["severity"]) for i in self.spec["openIssues"]],
        )

        # Metrics must match an independent numpy computation over the two images.
        with Image.open(self.root / "reference" / "reference.png") as im:
            ref_arr = np.asarray(im.convert("RGB"), dtype=np.float64)
        with Image.open(rebuilt_path) as im:
            reb_arr = np.asarray(im.convert("RGB"), dtype=np.float64)
        delta = np.abs(ref_arr - reb_arr)
        expected_mae = float(delta.mean())
        expected_rmse = float(np.sqrt(np.mean(delta ** 2)))
        self.assertGreater(expected_mae, 0.5, "fixture must produce a non-trivial diff")
        self.assertAlmostEqual(qa["metrics"]["mean_absolute_rgb_diff"], expected_mae, places=4)
        self.assertAlmostEqual(qa["metrics"]["rmse_rgb"], expected_rmse, places=4)
        self.assertEqual(qa["metrics"]["max_channel_abs_diff"], int(delta.max()))
        self.assertEqual(qa["metrics"]["pixel_count"], 240 * 160)

        # Per-top-level-layer regions exist, use the full delta, and are sorted by MAE.
        rows = qa["regions"]
        self.assertEqual({r["id"] for r in rows}, {l["id"] for l in self.spec["layers"]})
        maes = [r["mae"] for r in rows]
        self.assertEqual(maes, sorted(maes, reverse=True))
        for r in rows:
            layer = next(l for l in self.spec["layers"] if l["id"] == r["id"])
            x, y, w, h = layer["rect"]
            part = delta[int(y):int(y + h), int(x):int(x + w)]
            self.assertAlmostEqual(r["mae"], float(part.mean()), places=4, msg=r["id"])
            self.assertEqual(r["pixel_count"], int(w) * int(h))

        # Artifacts are real images with the expected size; rendered came from rebuilt.png.
        with Image.open(out_dir / "rendered.png") as r_im, Image.open(
            out_dir / "diff.png"
        ) as d_im, Image.open(rebuilt_path) as src_im:
            self.assertEqual(r_im.size, (240, 160))
            self.assertEqual(d_im.size, (240, 160))
            self.assertEqual(np.asarray(r_im.convert("RGB")).tobytes(), np.asarray(src_im.convert("RGB")).tobytes())
            diff_arr = np.asarray(d_im.convert("RGB"), dtype=np.int16)
        changed_lum = int(diff_arr[65, 45].sum())
        unchanged_lum = int(diff_arr[5, 5].sum())
        self.assertGreater(changed_lum, 300, "changed patch should be bright in diff.png")
        self.assertLess(unchanged_lum, 60, "identical area should stay near black in diff.png")

        report = (out_dir / "report.md").read_text(encoding="utf-8")
        self.assertGreater(len(report), 400)
        self.assertIn(self.spec["title"], report)
        self.assertIn("prebuilt-rebuilt", report)
        self.assertIn("不是实时渲染", report)
        self.assertIn("ISSUE-01", report)
        self.assertIn("round", report.lower())
        self.assertIn("artkit-preview-qa/1", report)

    def test_default_output_dir_is_spec_qa(self):
        make_rebuilt_fixture(self.root)
        before = snapshot_tree(self.root)
        proc = self.qa(self.root, "--use-rebuilt")
        self.assertEqual(proc.returncode, 0, combined_output(proc))
        qa_dir = self.root / "qa"
        self.assertTrue(qa_dir.is_dir(), "default output dir should be <spec>/qa")
        self.assertEqual({p.name for p in qa_dir.iterdir()}, OUTPUT_FILES)
        self.assertEqual(before, snapshot_tree(self.root, ignore_top={"qa"}))
        self.assertIn("prebuilt-rebuilt", proc.stdout)

    def test_rebuilt_works_without_preview_html(self):
        make_rebuilt_fixture(self.root)
        (self.root / "preview.html").unlink()
        out_dir = self.tmp / "out"
        proc = self.qa(self.root, "--use-rebuilt", "--out-dir", out_dir)
        self.assertEqual(proc.returncode, 0, combined_output(proc))
        qa = json.loads((out_dir / "qa.json").read_text(encoding="utf-8"))
        self.assertEqual(qa["renderer"], "prebuilt-rebuilt")
        self.assertEqual({p.name for p in out_dir.iterdir()}, OUTPUT_FILES)

    def test_public_examples_use_rebuilt_when_present(self):
        specs = find_example_specs()
        if not specs:
            self.skipTest("public examples not ready yet")
        checked = 0
        for spec_path in specs:
            with tempfile.TemporaryDirectory() as td:
                pkg = copy_spec_dir(spec_path.parent, Path(td))
                rebuilt = pkg / "reference" / "rebuilt.png"
                if not rebuilt.is_file():
                    continue
                checked += 1
                with self.subTest(example=spec_path.parent.name):
                    before = snapshot_tree(pkg)
                    out_dir = Path(td) / "qa-out"
                    proc = self.qa(pkg, "--use-rebuilt", "--round", "1", "--out-dir", out_dir)
                    self.assertEqual(proc.returncode, 0, combined_output(proc))
                    self.assertEqual(before, snapshot_tree(pkg))
                    self.assertEqual({p.name for p in out_dir.iterdir()}, OUTPUT_FILES)
                    qa = json.loads((out_dir / "qa.json").read_text(encoding="utf-8"))
                    self.assertEqual(qa["renderer"], "prebuilt-rebuilt")
                    self.assertFalse(qa["renderer_detail"].get("live_render"))
                    self.assertEqual(qa["round"], 1)
                    with Image.open(out_dir / "rendered.png") as r_im, Image.open(
                        out_dir / "diff.png"
                    ) as d_im:
                        self.assertEqual(
                            list(r_im.size),
                            [qa["view"]["width"], qa["view"]["height"]],
                        )
                        self.assertEqual(r_im.size, d_im.size)
                    report = (out_dir / "report.md").read_text(encoding="utf-8")
                    self.assertIn("prebuilt-rebuilt", report)
                    self.assertIn("不是实时渲染", report)
        if checked == 0:
            self.skipTest("no public example ships reference/rebuilt.png yet")

    # ------------------------------------------- simulated missing Chrome (deterministic)
    def run_without_chrome(self, *args) -> subprocess.CompletedProcess:
        code = (
            "import sys\n"
            "sys.path.insert(0, sys.argv[1])\n"
            "import qa_preview\n"
            "if not hasattr(qa_preview, '_chrome_candidates'):\n"
            "    sys.exit(97)\n"
            "qa_preview._chrome_candidates = lambda: []\n"
            "sys.exit(qa_preview.main(sys.argv[2:]))\n"
        )
        env = python_env()
        env.pop("CHROME_BIN", None)
        proc = subprocess.run(
            [sys.executable, "-c", code, str(SCRIPTS_DIR), *[str(a) for a in args]],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            timeout=120,
        )
        if proc.returncode == 97:
            self.skipTest("qa_preview.Chrome lookup internals changed; cannot simulate absence safely")
        return proc

    def test_missing_chrome_without_rebuilt_is_failure(self):
        out_dir = self.tmp / "out"
        before = snapshot_tree(self.root)
        proc = self.run_without_chrome(self.root, "--out-dir", out_dir)
        self.assertNotEqual(proc.returncode, 0, "missing Chrome + no rebuilt must not report success")
        self.assertTrue(proc.stderr.strip())
        low = proc.stderr.lower()
        self.assertTrue("chrome" in low or "chromium" in low, proc.stderr)
        self.assertIn("rebuilt.png", proc.stderr)
        self.assert_no_outputs(out_dir)
        self.assertEqual(before, snapshot_tree(self.root))

    def test_missing_chrome_with_rebuilt_reports_non_live_fallback(self):
        make_rebuilt_fixture(self.root)
        out_dir = self.tmp / "out"
        proc = self.run_without_chrome(self.root, "--out-dir", out_dir, "--round", "3")
        self.assertEqual(proc.returncode, 0, combined_output(proc))
        qa = json.loads((out_dir / "qa.json").read_text(encoding="utf-8"))
        self.assertEqual(qa["renderer"], "prebuilt-rebuilt")
        self.assertFalse(qa["renderer_detail"]["live_render"])
        detail = json.dumps(qa["renderer_detail"], ensure_ascii=False).lower()
        self.assertTrue("chrome" in detail or "chromium" in detail, detail)
        report = (out_dir / "report.md").read_text(encoding="utf-8")
        self.assertIn("不是实时渲染", report)
        self.assertIn("prebuilt-rebuilt", report)
        self.assertEqual({p.name for p in out_dir.iterdir()}, OUTPUT_FILES)

    # --------------------------------------------------------------- live Chrome
    def chrome_available(self) -> bool:
        if os.environ.get("GAMEARTKIT_SKIP_CHROME") == "1":
            return False
        code = (
            "import sys\n"
            "sys.path.insert(0, sys.argv[1])\n"
            "import qa_preview\n"
            "p = qa_preview._find_chrome(None) if hasattr(qa_preview, '_find_chrome') else None\n"
            "print(str(p or ''))\n"
        )
        env = python_env()
        env.pop("CHROME_BIN", None)
        try:
            cp = subprocess.run(
                [sys.executable, "-c", code, str(SCRIPTS_DIR)],
                capture_output=True, text=True, env=env, timeout=30,
            )
        except Exception:
            return False
        if cp.returncode == 0 and cp.stdout.strip():
            return Path(cp.stdout.strip()).is_file()
        return bool(
            shutil.which("google-chrome")
            or shutil.which("chromium")
            or shutil.which("chromium-browser")
            or Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome").is_file()
        )

    @unittest.skipIf(os.environ.get("GAMEARTKIT_SKIP_CHROME") == "1", "GAMEARTKIT_SKIP_CHROME=1")
    def test_real_chrome_render_on_synthetic_fixture(self):
        if not self.chrome_available():
            self.skipTest("Chrome/Chromium not installed")
        out_dir = self.tmp / "out"
        before = snapshot_tree(self.root)
        proc = self.qa(self.root, "--out-dir", out_dir, timeout=240)
        self.assertEqual(proc.returncode, 0, combined_output(proc))
        self.assertEqual(before, snapshot_tree(self.root))
        self.assertFalse((self.root / "qa").exists())
        self.assertEqual({p.name for p in out_dir.iterdir()}, OUTPUT_FILES)

        qa = json.loads((out_dir / "qa.json").read_text(encoding="utf-8"))
        self.assertEqual(qa["renderer"], "chrome-headless")
        self.assertTrue(qa["renderer_detail"].get("live_render"))
        self.assertEqual(qa["renderer_detail"].get("source"), "preview.html#rebuilt")
        self.assertTrue(Path(qa["renderer_detail"]["executable"]).is_file())
        self.assertEqual(qa["view"]["width"], 240)
        self.assertEqual(qa["view"]["height"], 160)
        self.assertGreater(qa["metrics"]["pixel_count"], 0)
        self.assertGreaterEqual(qa["metrics"]["mean_absolute_rgb_diff"], 0.0)
        self.assertEqual({r["id"] for r in qa["regions"]}, {"background", "panel"})
        self.assertEqual(len(qa.get("open_issues", [])), len(self.spec["openIssues"]))

        with Image.open(out_dir / "rendered.png") as r_im, Image.open(
            out_dir / "diff.png"
        ) as d_im:
            self.assertEqual(r_im.size, (240, 160))
            self.assertEqual(d_im.size, (240, 160))
            arr = np.asarray(r_im.convert("RGB"))
        self.assertGreater(int(arr.max()), 0, "rendered.png must not be entirely black")
        self.assertGreater(int(arr.std()), 1.0, "rendered.png should contain real rendered content")
        report = (out_dir / "report.md").read_text(encoding="utf-8")
        self.assertIn("chrome-headless", report)
        self.assertIn(self.spec["title"], report)
        self.assertNotIn("不是实时渲染", report)

    @unittest.skipIf(os.environ.get("GAMEARTKIT_SKIP_CHROME") == "1", "GAMEARTKIT_SKIP_CHROME=1")
    def test_real_chrome_rejects_stale_preview(self):
        if not self.chrome_available():
            self.skipTest("Chrome/Chromium not installed")
        # Change spec.json after build so preview.html embeds an outdated spec.
        spec = json.loads((self.root / "spec.json").read_text(encoding="utf-8"))
        spec["title"] = "Fixture Demo (changed after build)"
        (self.root / "spec.json").write_text(
            json.dumps(spec, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        out_dir = self.tmp / "out"
        proc = self.qa(self.root, "--out-dir", out_dir, timeout=240)
        self.assertNotEqual(proc.returncode, 0, "stale preview must not be rendered as current")
        self.assertTrue(proc.stderr.strip())
        self.assertTrue(
            "preview" in proc.stderr.lower() or "build" in proc.stderr.lower(),
            proc.stderr,
        )
        self.assert_no_outputs(out_dir)

    @unittest.skipIf(os.environ.get("GAMEARTKIT_SKIP_CHROME") == "1", "GAMEARTKIT_SKIP_CHROME=1")
    def test_real_chrome_rejects_missing_preview(self):
        if not self.chrome_available():
            self.skipTest("Chrome/Chromium not installed")
        (self.root / "preview.html").unlink()
        out_dir = self.tmp / "out"
        proc = self.qa(self.root, "--out-dir", out_dir, timeout=240)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("preview.html", proc.stderr)
        self.assert_no_outputs(out_dir)

    @unittest.skipIf(os.environ.get("GAMEARTKIT_SKIP_CHROME") == "1", "GAMEARTKIT_SKIP_CHROME=1")
    def test_real_chrome_on_public_example(self):
        specs = find_example_specs()
        if not specs:
            self.skipTest("public examples not ready yet")
        if not self.chrome_available():
            self.skipTest("Chrome/Chromium not installed")
        with tempfile.TemporaryDirectory() as td:
            pkg = copy_spec_dir(specs[0].parent, Path(td))
            build = run_artkit("build", pkg)
            self.assertEqual(build.returncode, 0, combined_output(build))
            before = snapshot_tree(pkg)
            out_dir = Path(td) / "qa-out"
            proc = self.qa(pkg, "--out-dir", out_dir, timeout=240)
            self.assertEqual(proc.returncode, 0, combined_output(proc))
            self.assertEqual(before, snapshot_tree(pkg))
            self.assertEqual({p.name for p in out_dir.iterdir()}, OUTPUT_FILES)
            qa = json.loads((out_dir / "qa.json").read_text(encoding="utf-8"))
            self.assertEqual(qa["renderer"], "chrome-headless")
            self.assertTrue(qa["renderer_detail"].get("live_render"))
            with Image.open(out_dir / "rendered.png") as r_im, Image.open(
                out_dir / "diff.png"
            ) as d_im:
                self.assertEqual(r_im.size, d_im.size)
                self.assertEqual(
                    list(r_im.size), [qa["view"]["width"], qa["view"]["height"]]
                )
            report = (out_dir / "report.md").read_text(encoding="utf-8")
            self.assertIn("chrome-headless", report)


if __name__ == "__main__":
    unittest.main()
