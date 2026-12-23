"""Behavioral tests for artkit.py: normalize, inspect, check, build."""
from __future__ import annotations

import json
import re
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from tests.support import (
    combined_output,
    deepcopy_spec,
    make_art,
    make_reference,
    minimal_spec,
    run_artkit,
    sha256_file,
    write_spec,
)


class NormalizeTest(unittest.TestCase):
    def test_thresholds_trim_and_record(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            src = root / "raw" / "glyph.png"
            dst = root / "nested" / "out" / "glyph.png"
            src.parent.mkdir(parents=True)
            im = Image.new("RGBA", (10, 8), (0, 0, 0, 0))
            pts = {
                (0, 0): (200, 10, 10, 5),  # below low, outside final bbox
                (2, 1): (255, 0, 0, 100),  # kept
                (3, 1): (0, 255, 0, 240),  # kept (< high)
                (4, 1): (0, 0, 255, 250),  # raised to 255
                (5, 1): (10, 20, 30, 253),  # raised to 255
                (6, 1): (90, 90, 90, 5),  # zeroed
                (2, 6): (120, 130, 140, 255),  # opaque, extends bbox
                (7, 5): (50, 60, 70, 16),  # kept at low boundary, extends bbox
                (6, 6): (80, 80, 80, 15),  # zeroed at low boundary
            }
            for xy, rgba in pts.items():
                im.putpixel(xy, rgba)
            im.save(src, "PNG")
            src_before = src.read_bytes()

            proc = run_artkit("normalize", src, dst)
            self.assertEqual(proc.returncode, 0, combined_output(proc))
            rec = json.loads(proc.stdout)

            self.assertEqual(rec["sourceFormat"], "PNG")
            self.assertEqual(rec["sourceSize"], [10, 8])
            self.assertEqual(rec["trim"], [2, 1, 6, 6])
            self.assertEqual(rec["size"], [6, 6])
            self.assertEqual(rec["alphaZeroed"], 3)
            self.assertEqual(rec["alphaRaised"], 2)
            self.assertEqual(rec["sha256"], sha256_file(dst))
            self.assertEqual(rec["bytes"], dst.stat().st_size)
            self.assertTrue(dst.is_file(), "normalize must create parent folders")
            self.assertEqual(src.read_bytes(), src_before, "normalize must not rewrite its source")

            with Image.open(dst) as out:
                self.assertEqual(out.mode, "RGBA")
                self.assertEqual(out.size, (6, 6))
                self.assertEqual(out.getpixel((0, 0)), (255, 0, 0, 100))
                self.assertEqual(out.getpixel((1, 0)), (0, 255, 0, 240))
                self.assertEqual(out.getpixel((2, 0)), (0, 0, 255, 255))
                self.assertEqual(out.getpixel((3, 0)), (10, 20, 30, 255))
                self.assertEqual(out.getpixel((0, 5)), (120, 130, 140, 255))
                self.assertEqual(out.getpixel((5, 4)), (50, 60, 70, 16))
                alpha = out.getchannel("A")
                self.assertEqual(alpha.getextrema(), (0, 255))
                self.assertTrue(
                    set(alpha.tobytes()) <= {0, 16, 100, 240, 255},
                    "no alpha may remain in the low/high threshold bands",
                )

    def test_custom_alpha_flags(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            src = root / "in.png"
            dst = root / "out.png"
            im = Image.new("RGBA", (5, 1), (0, 0, 0, 0))
            for x, a in enumerate((20, 32, 199, 200, 250)):
                im.putpixel((x, 0), (10 * x, 20, 30, a))
            im.save(src, "PNG")

            proc = run_artkit(
                "normalize", src, dst, "--alpha-low", "32", "--alpha-high", "200"
            )
            self.assertEqual(proc.returncode, 0, combined_output(proc))
            rec = json.loads(proc.stdout)
            self.assertEqual(rec["trim"], [1, 0, 4, 1])
            self.assertEqual(rec["alphaZeroed"], 1)
            self.assertEqual(rec["alphaRaised"], 2)
            with Image.open(dst) as out:
                self.assertEqual(
                    [out.getpixel((x, 0))[3] for x in range(out.width)],
                    [32, 199, 255, 255],
                )

    def test_normalizing_output_again_is_stable(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            src = root / "src.png"
            dst1 = root / "n1.png"
            dst2 = root / "n2.png"
            im = Image.new("RGBA", (20, 14), (0, 0, 0, 0))
            for y in range(3, 11):
                for x in range(4, 16):
                    im.putpixel((x, y), (40 + x, 80 + y, 120, 255))
            im.save(src, "PNG")
            p1 = run_artkit("normalize", src, dst1)
            self.assertEqual(p1.returncode, 0, combined_output(p1))
            r1 = json.loads(p1.stdout)
            p2 = run_artkit("normalize", dst1, dst2)
            self.assertEqual(p2.returncode, 0, combined_output(p2))
            r2 = json.loads(p2.stdout)
            self.assertEqual(r1["size"], [12, 8])
            self.assertEqual(r2["trim"], [0, 0, 12, 8])
            self.assertEqual(r2["size"], r1["size"])
            self.assertEqual(r2["alphaZeroed"], 0)
            self.assertEqual(r2["alphaRaised"], 0)
            with Image.open(dst1) as a, Image.open(dst2) as b:
                self.assertEqual(a.convert("RGBA").tobytes(), b.convert("RGBA").tobytes())


class InspectTest(unittest.TestCase):
    def test_inspect_reports_images_and_non_images(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "art"
            root.mkdir()
            make_art(root / "tile.png", (40, 24), (255, 138, 122, 255), border=3)
            make_reference(root / "reference.png", (240, 160))
            (root / "notes.txt").write_text("hello", encoding="utf-8")
            (root / ".hidden.png").write_bytes(b"hidden")
            before = {p.name: p.read_bytes() for p in root.iterdir()}

            out_json = Path(td) / "inspect.json"
            proc = run_artkit("inspect", root, "--json", out_json)
            self.assertEqual(proc.returncode, 0, combined_output(proc))
            # Read-only: nothing in the inspected folder changes.
            after = {p.name: p.read_bytes() for p in root.iterdir()}
            self.assertEqual(before, after)

            rows = json.loads(out_json.read_text(encoding="utf-8"))
            self.assertEqual(
                [r["file"] for r in rows],
                ["notes.txt", "reference.png", "tile.png"],
                "inspect must list sorted non-hidden files and skip dotfiles",
            )
            by_name = {r["file"]: r for r in rows}
            tile = by_name["tile.png"]
            self.assertEqual(tile["format"], "PNG")
            self.assertEqual(tile["size"], [40, 24])
            self.assertEqual(tile["mode"], "RGBA")
            self.assertEqual(tile["sha256"], sha256_file(root / "tile.png"))
            self.assertEqual(tile["bytes"], (root / "tile.png").stat().st_size)
            alpha = tile["alpha"]
            self.assertEqual(alpha["bbox@>=16"], [3, 3, 37, 21])
            self.assertEqual(alpha["trim@>=16"], [3, 3, 34, 18])
            self.assertEqual(alpha["trimmedSize"], [34, 18])
            self.assertGreater(alpha["transparentPct"], 0)
            self.assertGreater(alpha["opaquePct"], 0)
            self.assertTrue(tile["colors"])
            for c in tile["colors"]:
                self.assertRegex(c["hex"], r"^#[0-9A-F]{6}$")

            ref = by_name["reference.png"]
            self.assertEqual(ref["format"], "PNG")
            self.assertEqual(ref["size"], [240, 160])
            self.assertNotIn("alpha", ref)
            self.assertIn("error", by_name["notes.txt"])

            for name in ("tile.png", "reference.png", "notes.txt"):
                self.assertIn(name, proc.stdout)

    def test_inspect_without_json_flag_prints_human_summary(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "art"
            root.mkdir()
            make_art(root / "tile.png")
            proc = run_artkit("inspect", root)
            self.assertEqual(proc.returncode, 0, combined_output(proc))
            self.assertIn("tile.png", proc.stdout)
            self.assertIn("PNG", proc.stdout)


class CheckTest(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.root = Path(self._td.name) / "pkg"
        self.spec = minimal_spec(self.root)

    def tearDown(self):
        self._td.cleanup()

    def check(self, spec: dict | None = None):
        if spec is not None:
            write_spec(self.root, spec)
        return run_artkit("check", self.root)

    def test_valid_fixture_passes(self):
        proc = self.check()
        self.assertEqual(proc.returncode, 0, combined_output(proc))
        self.assertIn("RESULT: PASS", proc.stdout)
        self.assertIn("Fixture Demo", proc.stdout)
        self.assertIn("5 nodes", proc.stdout)
        self.assertIn("1 assets", proc.stdout)
        self.assertNotIn("ERROR:", proc.stdout)

    def test_missing_asset_file_fails(self):
        (self.root / "assets" / "button.png").unlink()
        proc = self.check()
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("RESULT: FAIL", proc.stdout)
        self.assertIn("ERROR:", proc.stdout)
        self.assertIn("button", proc.stdout)

    def test_asset_sha_mismatch_fails(self):
        spec = deepcopy_spec(self.spec)
        spec["assets"]["button"]["sha256"] = "0" * 64
        proc = self.check(spec)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("ERROR:", proc.stdout)
        self.assertIn("sha256", proc.stdout)
        self.assertIn("button", proc.stdout)

    def test_asset_size_mismatch_fails(self):
        spec = deepcopy_spec(self.spec)
        spec["assets"]["button"]["size"] = [999, 1]
        proc = self.check(spec)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("ERROR:", proc.stdout)
        self.assertIn("button", proc.stdout)
        self.assertIn("size", proc.stdout)

    def test_rect_out_of_bounds_fails(self):
        spec = deepcopy_spec(self.spec)
        button = spec["layers"][1]["children"][1]
        button["rect"] = [220, 60, 40, 24]
        proc = self.check(spec)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("ERROR:", proc.stdout)
        self.assertIn("panel.button", proc.stdout)
        self.assertIn("超出画布", proc.stdout)

    def test_negative_or_zero_rect_fails(self):
        for rect in ([-5, 0, 10, 10], [10, 10, 0, 10], [10, 10, 10, -1]):
            with self.subTest(rect=rect):
                spec = deepcopy_spec(self.spec)
                spec["layers"][1]["children"][1]["rect"] = rect
                proc = self.check(spec)
                self.assertNotEqual(proc.returncode, 0)
                self.assertIn("ERROR:", proc.stdout)
                self.assertIn("panel.button", proc.stdout)

    def test_malformed_rect_fails(self):
        spec = deepcopy_spec(self.spec)
        spec["layers"][1]["children"][1]["rect"] = [1, 2, 3]
        proc = self.check(spec)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("ERROR:", proc.stdout)
        self.assertIn("panel.button", proc.stdout)

    def test_image_referencing_unknown_asset_fails(self):
        spec = deepcopy_spec(self.spec)
        spec["layers"][1]["children"][1]["asset"] = "ghost"
        proc = self.check(spec)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("ERROR:", proc.stdout)
        self.assertIn("panel.button", proc.stdout)
        self.assertIn("ghost", proc.stdout)

    def test_duplicate_node_id_fails(self):
        spec = deepcopy_spec(self.spec)
        spec["layers"][1]["children"][2]["id"] = "panel.button"
        proc = self.check(spec)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("ERROR:", proc.stdout)
        self.assertIn("重复 id", proc.stdout)

    def test_unknown_layer_type_fails(self):
        spec = deepcopy_spec(self.spec)
        spec["layers"][1]["children"][0]["type"] = "video"
        proc = self.check(spec)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("ERROR:", proc.stdout)
        self.assertIn("panel.card", proc.stdout)

    def test_text_node_without_text_fails(self):
        spec = deepcopy_spec(self.spec)
        spec["layers"][1]["children"][2].pop("text")
        proc = self.check(spec)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("ERROR:", proc.stdout)
        self.assertIn("panel.title", proc.stdout)

    def test_missing_canvas_dimensions_fails(self):
        spec = deepcopy_spec(self.spec)
        spec["coordinateSystem"].pop("width")
        proc = self.check(spec)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("ERROR:", proc.stdout)
        self.assertIn("coordinateSystem", proc.stdout)

    # --- warning-class diagnostics in artkit.py's documented baseline contract ---
    # spec-schema.md and the baseline implementation report these as warnings while
    # still returning PASS. We require the diagnostic to be emitted and allow either
    # warning (baseline) or error (if core tightens the contract).
    def assert_diagnostic(self, proc, *needles):
        self.assertIn(proc.returncode, (0, 1), combined_output(proc))
        out = combined_output(proc)
        for needle in needles:
            self.assertIn(needle, out, out)

    def test_unknown_text_style_is_reported(self):
        spec = deepcopy_spec(self.spec)
        spec["layers"][1]["children"][2]["textStyle"] = "missingStyle"
        proc = self.check(spec)
        self.assert_diagnostic(proc, "panel.title", "missingStyle")
        self.assertIn("textStyle", proc.stdout)

    def test_missing_reference_file_is_reported(self):
        (self.root / "reference" / "reference.png").unlink()
        proc = self.check()
        self.assert_diagnostic(proc, "reference/reference.png")
        self.assertIn("reference", proc.stdout)

    def test_missing_input_file_is_reported(self):
        spec = deepcopy_spec(self.spec)
        spec["inputs"].append({"file": "source/missing-input.png", "kind": "reference"})
        proc = self.check(spec)
        self.assert_diagnostic(proc, "source/missing-input.png")
        self.assertIn("input", proc.stdout)

    def test_unknown_schema_is_reported(self):
        spec = deepcopy_spec(self.spec)
        spec["schema"] = "artkit-spec/999"
        proc = self.check(spec)
        combined = combined_output(proc)
        self.assertIn("artkit-spec/999", combined)
        self.assertIn("warning", combined.lower())

    def test_font_asset_only_checks_existence_and_sha(self):
        spec = deepcopy_spec(self.spec)
        font = self.root / "assets" / "demo-font.ttf"
        font.write_bytes(b"not-a-real-font-but-check-does-not-parse-fonts")
        spec["assets"]["demo-font"] = {
            "file": "assets/demo-font.ttf",
            "kind": "font",
            "fontFamily": "DemoFont",
            "sha256": sha256_file(font),
        }
        proc = self.check(spec)
        self.assertEqual(proc.returncode, 0, combined_output(proc))
        self.assertIn("2 assets", proc.stdout)
        # And a font hash mismatch is still caught.
        spec["assets"]["demo-font"]["sha256"] = "f" * 64
        proc = self.check(spec)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("demo-font", proc.stdout)


class BuildTest(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.tmp = Path(self._td.name)
        self.root = self.tmp / "pkg"
        self.spec = minimal_spec(self.root, with_crop=True)

    def tearDown(self):
        self._td.cleanup()

    def test_build_generates_all_documented_outputs(self):
        before_spec = (self.root / "spec.json").read_bytes()
        before_assets = {
            p.relative_to(self.root): p.read_bytes()
            for p in (self.root / "assets").rglob("*")
            if p.is_file()
        }
        proc = run_artkit("build", self.root)
        self.assertEqual(proc.returncode, 0, combined_output(proc))
        self.assertIn("preview.html", proc.stdout)
        self.assertIn("annotated.png", proc.stdout)

        annotated = self.root / "reference" / "annotated.png"
        grid = self.root / "reference" / "grid.png"
        crop = self.root / "reference" / "annotated-detail.png"
        preview = self.root / "preview.html"
        for f in (annotated, grid, crop, preview):
            self.assertTrue(f.is_file(), f"missing build output {f}")
            self.assertGreater(f.stat().st_size, 0, f"empty build output {f}")

        with Image.open(self.root / "reference" / "reference.png") as ref, Image.open(
            annotated
        ) as a, Image.open(grid) as g, Image.open(crop) as c:
            self.assertEqual(a.size, ref.size)
            self.assertEqual(g.size, ref.size)
            self.assertEqual(a.mode, "RGB")
            self.assertEqual(g.mode, "RGB")
            self.assertEqual(c.size, (150, 120), "annotationCrops scale 1.5 of 100x80")

        # spec/assets are inputs and must not be rewritten by build.
        self.assertEqual((self.root / "spec.json").read_bytes(), before_spec)
        after_assets = {
            p.relative_to(self.root): p.read_bytes()
            for p in (self.root / "assets").rglob("*")
            if p.is_file()
        }
        self.assertEqual(before_assets, after_assets)

        html = preview.read_text(encoding="utf-8")
        self.assertIn("<title>Fixture Demo", html)
        self.assertIn('id="rebuilt"', html)
        for token in ("__TITLE__", "__SPEC_JSON__", "__W__", "__H__", "__NNODES__"):
            self.assertNotIn(token, html, f"unreplaced template token {token}")

        m = re.search(
            r'<script[^>]*id="specData"[^>]*>(.*?)</script>', html, re.S
        )
        self.assertIsNotNone(m, "preview.html must embed the spec JSON")
        embedded = json.loads(m.group(1))
        self.assertEqual(embedded, self.spec)

        # Embedded asset paths are usable relative to preview.html.
        self.assertIn("reference/reference.png", html)
        self.assertIn("assets/button.png", html)
        for rel in (embedded["reference"]["file"], embedded["assets"]["button"]["file"]):
            p = self.root / rel
            self.assertTrue(p.is_file() and p.stat().st_size > 0, rel)

        # Build writes only inside the spec package.
        self.assertEqual([p.name for p in self.tmp.iterdir()], ["pkg"])

    def test_build_is_repeatable(self):
        p1 = run_artkit("build", self.root)
        self.assertEqual(p1.returncode, 0, combined_output(p1))
        first_html = (self.root / "preview.html").read_bytes()
        first_ann = (self.root / "reference" / "annotated.png").read_bytes()
        p2 = run_artkit("build", self.root)
        self.assertEqual(p2.returncode, 0, combined_output(p2))
        self.assertEqual((self.root / "preview.html").read_bytes(), first_html)
        self.assertEqual((self.root / "reference" / "annotated.png").read_bytes(), first_ann)

    def test_build_without_crops_still_works(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "pkg"
            minimal_spec(root, with_crop=False)
            proc = run_artkit("build", root)
            self.assertEqual(proc.returncode, 0, combined_output(proc))
            self.assertTrue((root / "preview.html").is_file())
            self.assertTrue((root / "reference" / "annotated.png").is_file())
            self.assertTrue((root / "reference" / "grid.png").is_file())
            self.assertFalse((root / "reference" / "annotated-detail.png").exists())

    def test_build_refuses_invalid_spec_and_writes_nothing(self):
        # Corrupt an invariant the CLI documents as a hard error (asset sha mismatch).
        spec = deepcopy_spec(self.spec)
        spec["assets"]["button"]["sha256"] = "0" * 64
        write_spec(self.root, spec)
        before = {
            p.relative_to(self.root): p.read_bytes()
            for p in self.root.rglob("*")
            if p.is_file()
        }
        proc = run_artkit("build", self.root)
        self.assertNotEqual(proc.returncode, 0, "build must not accept an invalid spec")
        out = combined_output(proc)
        self.assertTrue(
            "ERROR" in out or "sha256" in out or "FAIL" in out or "校验" in out,
            out,
        )
        after = {
            p.relative_to(self.root): p.read_bytes()
            for p in self.root.rglob("*")
            if p.is_file()
        }
        self.assertEqual(before, after, "rejected build must not write or alter files")
        for rel in ("preview.html", "reference/annotated.png", "reference/grid.png"):
            self.assertFalse((self.root / rel).exists(), f"unexpected partial output {rel}")

    def test_build_respects_reference_file_from_spec(self):
        # A copy with a differently named reference must be honored, not hardcoded.
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "pkg"
            spec = minimal_spec(root)
            src = root / "reference" / "reference.png"
            alt = root / "reference" / "reference.jpg"
            with Image.open(src) as im:
                im.convert("RGB").save(alt, "JPEG", quality=92)
            src.unlink()
            spec["reference"] = {
                "file": "reference/reference.jpg",
                "size": [240, 160],
                "sha256": sha256_file(alt),
            }
            spec["inputs"] = [
                {
                    "file": "reference/reference.jpg",
                    "kind": "reference",
                    "format": "JPEG",
                    "size": [240, 160],
                    "sha256": sha256_file(alt),
                }
            ]
            write_spec(root, spec)
            proc = run_artkit("build", root)
            self.assertEqual(proc.returncode, 0, combined_output(proc))
            html = (root / "preview.html").read_text(encoding="utf-8")
            self.assertIn("reference/reference.jpg", html)
            self.assertTrue((root / "reference" / "annotated.png").is_file())


if __name__ == "__main__":
    unittest.main()
