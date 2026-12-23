"""Shared helpers for GameArtKit tests (stdlib + Pillow only)."""
from __future__ import annotations

import copy
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw


REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "skill" / "scripts"
ARTKIT = SCRIPTS_DIR / "artkit.py"
QA_PREVIEW = SCRIPTS_DIR / "qa_preview.py"


def python_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    env = os.environ.copy()
    env.setdefault("PYTHONDONTWRITEBYTECODE", "1")
    env.setdefault("PYTHONIOENCODING", "utf-8")
    if extra:
        env.update(extra)
    return env


def run_py(
    script: Path,
    *args: object,
    timeout: int = 120,
    env: dict[str, str] | None = None,
    cwd: Path | None = None,
) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(script), *[str(a) for a in args]],
        cwd=str(cwd or REPO_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        env=python_env(env),
    )


def run_artkit(*args: object, **kwargs) -> subprocess.CompletedProcess:
    return run_py(ARTKIT, *args, **kwargs)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def combined_output(proc: subprocess.CompletedProcess) -> str:
    return (proc.stdout or "") + "\n" + (proc.stderr or "")


def make_art(path: Path, size=(40, 24), color=(255, 138, 122, 255), border=3) -> None:
    """Write a small opaque rounded-ish tile over a transparent border."""
    path.parent.mkdir(parents=True, exist_ok=True)
    im = Image.new("RGBA", size, (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    w, h = size
    d.rounded_rectangle(
        [border, border, w - 1 - border, h - 1 - border],
        radius=max(1, min(w, h) // 6),
        fill=color,
        outline=(20, 24, 40, 255),
        width=1,
    )
    im.save(path, "PNG")


def make_reference(path: Path, size=(240, 160)) -> None:
    """Write a deterministic opaque reference screenshot."""
    path.parent.mkdir(parents=True, exist_ok=True)
    w, h = size
    im = Image.new("RGB", size, (13, 17, 28))
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, w, 46], fill=(24, 34, 56))
    d.rectangle([20, 20, w - 20, h - 20], fill=(30, 41, 59), outline=(51, 65, 85))
    d.rectangle([40, 60, 80, 84], fill=(255, 138, 122))
    d.ellipse([150, 96, 190, 136], fill=(101, 214, 207))
    im.save(path, "PNG")


def minimal_spec(root: Path, *, with_crop: bool = False) -> dict:
    """Create a tiny but complete spec package inside *root* and return the spec."""
    root = Path(root)
    make_reference(root / "reference" / "reference.png", (240, 160))
    make_art(root / "assets" / "button.png", (40, 24), (255, 138, 122, 255), border=3)
    ref = root / "reference" / "reference.png"
    asset = root / "assets" / "button.png"
    with Image.open(asset) as im:
        art_size = list(im.size)
    spec = {
        "schema": "artkit-spec/1",
        "id": "fixture-demo",
        "title": "Fixture Demo",
        "description": "Synthetic fixture used by GameArtKit tests.",
        "createdAt": "2026-01-01",
        "coordinateSystem": {
            "unit": "ref px",
            "width": 240,
            "height": 160,
            "dpr": 1,
            "logicalSize": {"width": 240, "height": 160, "unit": "pt/css px"},
        },
        "tokens": {
            "colors": {
                "ink": {"hex": "#F8FAFC", "usage": "title text"},
                "panel": {"hex": "#1E293B", "usage": "card fill"},
            }
        },
        "typography": {
            "label": {
                "fontSize": 24,
                "fontWeight": 700,
                "color": "#F8FAFC",
                "note": "synthetic label style",
            }
        },
        "inputs": [
            {
                "file": "reference/reference.png",
                "kind": "reference",
                "format": "PNG",
                "size": [240, 160],
                "sha256": sha256_file(ref),
            }
        ],
        "reference": {
            "file": "reference/reference.png",
            "size": [240, 160],
            "sha256": sha256_file(ref),
        },
        "assets": {
            "button": {
                "file": "assets/button.png",
                "size": art_size,
                "kind": "provided-normalized",
                "source": "source/button.png",
                "trim": [3, 3, art_size[0] - 6, art_size[1] - 6],
                "ops": ["alpha<16 -> 0", "alpha>=250 -> 255", "trim transparent border"],
                "sha256": sha256_file(asset),
                "bytes": asset.stat().st_size,
            }
        },
        "layers": [
            {
                "id": "background",
                "type": "shape",
                "shape": "rect",
                "role": "background",
                "rect": [0, 0, 240, 160],
                "fill": "#0D111C",
            },
            {
                "id": "panel",
                "type": "group",
                "role": "panel",
                "rect": [20, 20, 200, 120],
                "children": [
                    {
                        "id": "panel.card",
                        "type": "shape",
                        "shape": "roundRect",
                        "role": "card",
                        "rect": [20, 20, 200, 120],
                        "radius": 12,
                        "fill": "#1E293B",
                        "stroke": {"color": "#334155", "width": 2, "align": "inside"},
                    },
                    {
                        "id": "panel.button",
                        "type": "image",
                        "role": "button",
                        "rect": [40, 60, 40, 24],
                        "asset": "button",
                    },
                    {
                        "id": "panel.title",
                        "type": "text",
                        "role": "title",
                        "text": "PLAY",
                        "rect": [100, 60, 80, 28],
                        "textStyle": "label",
                        "align": "center",
                    },
                ],
            },
        ],
        "layoutRelations": [
            {
                "id": "card-contained",
                "kind": "containment",
                "subject": "panel.button",
                "target": "panel.card",
                "statement": "button sits inside the card with padding",
            }
        ],
        "openIssues": [
            {
                "id": "ISSUE-01",
                "severity": "low",
                "topic": "synthetic fixture",
                "detail": "fixture only",
                "suggestion": "none",
            }
        ],
        "implementationNotes": ["Synthetic fixture; do not ship."],
    }
    if with_crop:
        spec["annotationCrops"] = [
            {"name": "annotated-detail.png", "rect": [10, 10, 100, 80], "scale": 1.5}
        ]
    write_spec(root, spec)
    return spec


def write_spec(root: Path, spec: dict) -> None:
    (Path(root) / "spec.json").write_text(
        json.dumps(spec, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def clone_fixture(src_root: Path, dst_root: Path) -> Path:
    shutil.copytree(src_root, dst_root)
    return Path(dst_root)


def copy_spec_dir(src_dir: Path, dst_root: Path) -> Path:
    dst = Path(dst_root) / Path(src_dir).name
    shutil.copytree(src_dir, dst)
    return dst


def deepcopy_spec(spec: dict) -> dict:
    return copy.deepcopy(spec)


def find_example_specs() -> list[Path]:
    """Return every public example spec.json (sorted, hidden dirs excluded)."""
    examples = REPO_ROOT / "examples"
    if not examples.is_dir():
        return []
    found = []
    for p in examples.rglob("spec.json"):
        if any(part.startswith(".") for part in p.relative_to(examples).parts):
            continue
        found.append(p)
    return sorted(found)
