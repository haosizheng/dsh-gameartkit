#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""GameArtKit deep-mode preview QA.

Render the `#rebuilt` canvas in a spec pack's preview.html with headless Chrome,
compare it against the reference image, and write a readable QA report.  This
script only observes: it never edits spec.json or any other source/build file.
"""
from __future__ import annotations

import argparse
import html
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

try:
    import numpy as np
    from PIL import Image
except Exception as exc:  # pragma: no cover - dependency error path
    print("qa_preview.py 需要 Pillow 和 numpy（GameArtKit 核心依赖）: %s" % exc, file=sys.stderr)
    raise SystemExit(1)

QA_SCHEMA = "artkit-preview-qa/1"
RENDERER_CHROME = "chrome-headless"
RENDERER_PREBUILT = "prebuilt-rebuilt"
OUTPUT_FILES = ("rendered.png", "diff.png", "qa.json", "report.md")
DIFF_CLIP_MAX = 64.0          # per-pixel mean abs RGB at which diff.png saturates
DIFF_GAMMA = 0.65
CHROME_TIMEOUT_SECONDS = 120
VIRTUAL_TIME_BUDGET_MS = 15000

CAVEAT = (
    "指标只用于定位，不能自动判断一切差异都是 bug；背景/字体/预览占位/已知 openIssues "
    "会有预期差异。高 MAE 不等于 bug，低 MAE 也不保证实现正确。请结合参考图、spec notes、"
    "openIssues 和实现人工判断；本脚本不会自动修改 spec.json 或其它源码。"
)


class QaError(Exception):
    """A clear, user-facing QA failure (nonzero exit, no report committed)."""


# --------------------------------------------------------------------------- CLI

def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="qa_preview.py",
        description=(
            "GameArtKit deep-mode preview QA: render preview.html's #rebuilt canvas with real "
            "headless Chrome, diff it against the reference image, and write rendered.png, "
            "diff.png, qa.json and report.md. Only the output directory is written; spec.json "
            "and other spec files are never modified."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""\
输出（写入 --out-dir，默认 <spec_dir>/qa）:
  rendered.png  参考尺寸 (spec.coordinateSystem.width × height) 的重建图
  diff.png      同尺寸热力图：逐像素 mean abs RGB diff，0=黑，>=64 饱和为亮黄
  qa.json       总误差、逐 top-level layer rect 的 MAE/RMSE、renderer、round 等
  report.md     中文可读报告

Renderer / fallback:
  默认用 headless Chrome/Chromium 对隔离后的 preview.html #rebuilt canvas 截图。
  浏览器查找顺序: --chrome PATH -> $CHROME_BIN -> PATH -> 常见安装路径。
  --use-rebuilt 强制用已有 reference/rebuilt.png（renderer="prebuilt-rebuilt"）。
  找不到浏览器时，只有 --use-rebuilt 或 reference/rebuilt.png 存在才降级；
  否则非零退出并说明如何修复。Chrome 找到但渲染失败时不会静默降级。
  注意: artkit.py build 不会生成 reference/rebuilt.png；它是可选的历史重建图。

退出码:
  0  QA 完成，已写出 4 个产物（可能是显式/自动 prebuilt fallback，renderer 会写明）
  1  输入不完整、Chrome 不可用且无 fallback、预览/截图失败等；stderr 给出可操作错误
  2  命令行用法错误 (argparse)

示例:
  python3 skill/scripts/qa_preview.py my-spec --round 2
  python3 skill/scripts/qa_preview.py my-spec --use-rebuilt
  python3 skill/scripts/qa_preview.py my-spec --chrome "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
""",
    )
    ap.add_argument("spec_dir", help="spec 包目录（含 spec.json、reference/、preview.html）")
    ap.add_argument(
        "--out-dir", metavar="DIR",
        help="输出目录；默认 <spec_dir>/qa。只写该目录，不动 spec 源文件。",
    )
    ap.add_argument(
        "--chrome", metavar="PATH",
        help="Chrome/Chromium 可执行文件路径（优先于 CHROME_BIN 和自动查找）",
    )
    ap.add_argument(
        "--use-rebuilt", action="store_true",
        help="不启动 Chrome；把已有 reference/rebuilt.png 复制为 rendered.png，renderer 记为 prebuilt-rebuilt（该文件不由 artkit.py build 生成）",
    )
    ap.add_argument(
        "--round", type=int, metavar="N",
        help="QA 轮次（可选，原样记录到 qa.json/report.md，不限制取值）",
    )
    return ap


# --------------------------------------------------------------------------- helpers

def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _fmt_num(value: float) -> str:
    return "%.3f" % float(value)


def _fmt_rect(rect: list[Any]) -> str:
    return "[" + ", ".join(("%g" % float(v) if isinstance(v, (int, float)) else str(v)) for v in rect) + "]"


def _clean_text(value: Any) -> str:
    return str(value).replace("\r", "\n").strip()


def _tail(text: str | bytes | None, limit: int = 1800) -> str:
    if text is None:
        return ""
    if isinstance(text, bytes):
        text = text.decode("utf-8", errors="replace")
    text = _clean_text(text)
    if len(text) > limit:
        text = "…" + text[-limit:]
    return text


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value))


def _read_text(path: Path, label: str) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError as exc:
        raise QaError("无法读取 %s (%s): %s" % (label, path, exc)) from exc
    except UnicodeDecodeError as exc:
        raise QaError("%s 不是 UTF-8 文本 (%s): %s" % (label, path, exc)) from exc


def _load_spec(spec_dir: Path) -> tuple[dict[str, Any], Path]:
    spec_path = spec_dir / "spec.json"
    if not spec_path.is_file():
        raise QaError(
            "找不到 spec.json: %s。请确认参数是 GameArtKit spec 包目录；若还没 build，先运行 "
            "`python3 skill/scripts/artkit.py build %s`。" % (spec_path, spec_dir)
        )
    text = _read_text(spec_path, "spec.json")
    try:
        spec = json.loads(text)
    except json.JSONDecodeError as exc:
        raise QaError("spec.json 不是合法 JSON: %s" % exc) from exc
    if not isinstance(spec, dict):
        raise QaError("spec.json 的顶层必须是对象。")
    return spec, spec_path


def _canvas_size(spec: dict[str, Any]) -> tuple[int, int]:
    cs = spec.get("coordinateSystem")
    if not isinstance(cs, dict):
        raise QaError("spec.coordinateSystem 缺失或不是对象，无法确定参考视图分辨率。")
    out: list[int] = []
    for key in ("width", "height"):
        raw = cs.get(key)
        if not _is_number(raw) or float(raw) <= 0 or int(raw) != float(raw):
            raise QaError("spec.coordinateSystem.%s 必须是正整数，当前是 %r。" % (key, raw))
        out.append(int(raw))
    if out[0] <= 0 or out[1] <= 0:
        raise QaError("spec.coordinateSystem.width/height 必须为正。")
    return out[0], out[1]


def _collect_regions(spec: dict[str, Any], W: int, H: int) -> list[dict[str, Any]]:
    layers = spec.get("layers")
    if not isinstance(layers, list) or not layers:
        raise QaError("spec.layers 为空或缺失，无法按 top-level layer rect 统计局部误差。")
    regions: list[dict[str, Any]] = []
    for idx, layer in enumerate(layers):
        if not isinstance(layer, dict):
            raise QaError("spec.layers[%d] 不是对象。" % idx)
        lid = layer.get("id") if isinstance(layer.get("id"), str) and layer.get("id") else "layer-%d" % (idx + 1)
        raw_name = layer.get("name")
        name = raw_name if isinstance(raw_name, str) and raw_name.strip() else lid
        rect = layer.get("rect")
        if not (isinstance(rect, list) and len(rect) == 4 and all(_is_number(v) for v in rect)):
            raise QaError("top-level layer %r 缺少合法 rect [x,y,w,h]: %r。spec/build 不完整。" % (lid, rect))
        x, y, w, h = [float(v) for v in rect]
        if w <= 0 or h <= 0:
            raise QaError("top-level layer %r 的 rect 宽高必须 > 0: %r" % (lid, rect))
        x0 = max(0, int(math.floor(x)))
        y0 = max(0, int(math.floor(y)))
        x1 = min(W, int(math.ceil(x + w)))
        y1 = min(H, int(math.ceil(y + h)))
        if x1 <= x0 or y1 <= y0:
            raise QaError("top-level layer %r 的 rect %r 与画布 %dx%d 没有交集。" % (lid, rect, W, H))
        clipped = x0 != x or y0 != y or x1 != x + w or y1 != y + h
        # Keep the spec's own numeric values (ints stay ints) in the report.
        clean_rect = [v.item() if hasattr(v, "item") else v for v in rect]
        meta: dict[str, Any] = {
            "name": name,
            "id": lid,
            "rect": clean_rect,
            "pixels": (x0, y0, x1, y1),
            "clipped": bool(clipped),
        }
        if clipped:
            meta["clipped_rect"] = [x0, y0, x1 - x0, y1 - y0]
        region = layer.get("role")
        if isinstance(region, str) and region:
            meta["role"] = region
        regions.append(meta)
    return regions


def _resolve_reference(spec: dict[str, Any], spec_dir: Path) -> Path:
    declared: str | None = None
    ref = spec.get("reference")
    if isinstance(ref, dict) and isinstance(ref.get("file"), str) and ref.get("file"):
        declared = ref["file"]
    elif isinstance(ref, str) and ref:
        declared = ref
    candidates: list[str] = []
    if declared:
        candidates.append(declared)
    candidates += [
        "reference/reference.jpg",
        "reference/reference.jpeg",
        "reference/reference.png",
        "reference/reference.webp",
    ]
    seen: set[str] = set()
    for rel in candidates:
        if rel in seen:
            continue
        seen.add(rel)
        path = Path(rel).expanduser()
        if not path.is_absolute():
            path = spec_dir / path
        if path.is_file():
            return path
    if declared:
        raise QaError("spec.reference.file 指定的参考图不存在: %s" % (spec_dir / declared))
    raise QaError(
        "找不到参考图：spec.reference.file 未设置，且 reference/reference.{jpg,jpeg,png,webp} 均不存在。"
    )


def _display_path(path: Path, spec_dir: Path) -> str:
    try:
        return path.resolve().relative_to(spec_dir.resolve()).as_posix()
    except ValueError:
        return str(path)


def _load_rgb(path: Path, W: int, H: int, label: str) -> np.ndarray:
    if not path.is_file():
        raise QaError("%s 不存在: %s" % (label, path))
    try:
        with Image.open(path) as im:
            size = im.size
            if size != (W, H):
                raise QaError(
                    "%s 尺寸是 %d×%d，但 spec.coordinateSystem 是 %d×%d；不能用它作参考/重建。"
                    % (label, size[0], size[1], W, H)
                )
            arr = np.asarray(im.convert("RGB"), dtype=np.uint8).copy()
    except QaError:
        raise
    except Exception as exc:
        raise QaError("无法读取 %s (%s): %s" % (label, path, exc)) from exc
    if arr.shape != (H, W, 3):
        raise QaError("%s 解码后的像素尺寸异常: %r，期望 (%d, %d, 3)。" % (label, arr.shape, H, W))
    return arr


# --------------------------------------------------------------------------- Chrome

def _is_executable_file(path: Path) -> bool:
    if not path.is_file():
        return False
    if os.name == "nt":
        return True
    return os.access(str(path), os.X_OK)


def _chrome_candidates() -> list[Path]:
    candidates: list[Path] = []
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "chrome", "chrome.exe"):
        found = shutil.which(name)
        if found:
            candidates.append(Path(found))

    if sys.platform == "darwin":
        roots = [Path("/Applications"), Path.home() / "Applications"]
        for root in roots:
            for app, binary in (
                ("Google Chrome", "Google Chrome"),
                ("Chromium", "Chromium"),
                ("Google Chrome Canary", "Google Chrome Canary"),
                ("Microsoft Edge", "Microsoft Edge"),
                ("Brave Browser", "Brave Browser"),
            ):
                candidates.append(root / ("%s.app" % app) / "Contents" / "MacOS" / binary)
    elif os.name == "nt":
        program_files = [os.environ.get("PROGRAMFILES"), os.environ.get("PROGRAMFILES(X86)"), os.environ.get("LOCALAPPDATA")]
        for base in program_files:
            if base:
                candidates += [
                    Path(base) / "Google" / "Chrome" / "Application" / "chrome.exe",
                    Path(base) / "Chromium" / "Application" / "chrome.exe",
                    Path(base) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
                ]
    else:
        for p in ("/usr/bin/google-chrome", "/usr/bin/google-chrome-stable",
                  "/usr/bin/chromium", "/usr/bin/chromium-browser",
                  "/snap/bin/chromium", "/snap/bin/chromium-browser"):
            candidates.append(Path(p))

    out: list[Path] = []
    seen: set[str] = set()
    for p in candidates:
        key = str(p)
        if key in seen:
            continue
        seen.add(key)
        if _is_executable_file(p):
            out.append(p)
    return out


def _find_chrome(explicit: str | None) -> Path | None:
    # An explicit --chrome is an instruction, not a hint: a bad path is an error,
    # never silently replaced by another browser or a prebuilt image.
    if explicit:
        path = Path(explicit).expanduser()
        if not _is_executable_file(path):
            raise QaError(
                "--chrome 指定的 Chrome/Chromium 不存在或不可执行: %s。请检查路径，"
                "或用 $CHROME_BIN / 自动查找，或加 --use-rebuilt 明示降级。" % path
            )
        return path

    env_bin = os.environ.get("CHROME_BIN")
    if env_bin:
        path = Path(env_bin).expanduser()
        if _is_executable_file(path):
            return path

    candidates = _chrome_candidates()
    return candidates[0] if candidates else None


def _chrome_version(chrome: Path) -> str:
    try:
        cp = subprocess.run(
            [str(chrome), "--version"], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            timeout=20, check=False,
        )
    except Exception:
        return "unknown"
    text = _tail(cp.stdout or cp.stderr, 300)
    return text.splitlines()[0].strip() if text else "unknown"


def _chrome_base_args(chrome: Path, W: int, H: int, profile_dir: Path) -> list[str]:
    args = [
        str(chrome), "--headless=new", "--disable-gpu", "--hide-scrollbars",
        "--force-device-scale-factor=1", "--force-color-profile=srgb",
        "--allow-file-access-from-files", "--no-first-run", "--no-default-browser-check",
        "--disable-background-networking", "--disable-sync", "--disable-extensions",
        "--disable-component-update", "--mute-audio", "--disable-dev-shm-usage",
        "--window-size=%d,%d" % (W, H),
        "--user-data-dir=%s" % str(profile_dir),
    ]
    # Chrome refuses to start as root on Linux unless the sandbox is disabled.
    if os.name == "posix" and hasattr(os, "geteuid") and os.geteuid() == 0:
        args.append("--no-sandbox")
    return args


def _run_chrome(cmd: list[str], action: str) -> subprocess.CompletedProcess[str]:
    try:
        cp = subprocess.run(
            cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            encoding="utf-8", errors="replace", timeout=CHROME_TIMEOUT_SECONDS, check=False,
        )
    except subprocess.TimeoutExpired as exc:
        detail = _tail(exc.stderr) or _tail(exc.stdout)
        raise QaError(
            "Chrome 在 %ds 内没有完成 %s（超时）。stderr 摘要:\n%s"
            % (CHROME_TIMEOUT_SECONDS, action, detail or "(无输出)")
        ) from exc
    except OSError as exc:
        raise QaError("无法启动 Chrome 做 %s: %s" % (action, exc)) from exc
    if cp.returncode != 0:
        raise QaError(
            "Chrome 执行 %s 失败（退出码 %d）。stderr 摘要:\n%s"
            % (action, cp.returncode, _tail(cp.stderr) or _tail(cp.stdout) or "(无输出)")
        )
    return cp


def _build_isolated_preview(preview_html: str, spec_dir: Path, W: int, H: int) -> str:
    """Return a copy of preview.html that displays only #rebuilt at 1 canvas px = 1 screenshot px.

    The real preview's async canvas renderer is kept untouched.  We only (a) add a base
    URL so the temp copy resolves assets, (b) override the max-width:470px canvas CSS,
    and (c) move the canvas to body and hide every sibling.
    """
    base_uri = spec_dir.resolve().as_uri().rstrip("/") + "/"
    base_tag = '<base href="%s">' % html.escape(base_uri, quote=True)
    head_open = re.search(r"<head\b[^>]*>", preview_html, flags=re.I)
    if not head_open or "</head>" not in preview_html.lower():
        raise QaError("preview.html 缺少可识别的 <head>…</head>，无法安全隔离 #rebuilt 画布。")

    style = (
        '<style id="qa-isolate-style">\n'
        "html,body{margin:0!important;padding:0!important;overflow:hidden!important;"
        "background:#000!important;width:%dpx!important;height:%dpx!important;"
        "max-width:none!important;min-width:0!important;}\n"
        "body > *:not(#rebuilt){display:none!important;}\n"
        "#rebuilt{position:fixed!important;left:0!important;top:0!important;"
        "right:auto!important;bottom:auto!important;display:block!important;"
        "width:%dpx!important;height:%dpx!important;max-width:none!important;"
        "min-width:0!important;max-height:none!important;border-radius:0!important;"
        "box-shadow:none!important;margin:0!important;padding:0!important;"
        "z-index:2147483647!important;}\n"
        "</style>\n"
    ) % (W, H, W, H)

    isolate_js = (
        '<script id="qa-isolate">\n'
        "(function(){\n"
        "  window.addEventListener('error',function(e){"
        "document.documentElement.setAttribute('data-qa-error',String((e&&e.message)||'error'));});\n"
        "  window.addEventListener('unhandledrejection',function(e){"
        "document.documentElement.setAttribute('data-qa-error',String((e&&e.reason)||'rejection'));});\n"
        "  var cv=document.getElementById('rebuilt');\n"
        "  if(!cv){return;}\n"
        "  document.querySelectorAll('body > *').forEach(function(el){"
        "if(el!==cv)el.style.setProperty('display','none','important');});\n"
        "  document.body.appendChild(cv);\n"
        "  document.documentElement.style.setProperty('margin','0','important');\n"
        "  document.documentElement.style.setProperty('padding','0','important');\n"
        "  document.documentElement.style.setProperty('background','#000','important');\n"
        "  document.body.style.setProperty('margin','0','important');\n"
        "  document.body.style.setProperty('padding','0','important');\n"
        "  document.body.style.setProperty('background','#000','important');\n"
        "  document.body.style.setProperty('overflow','hidden','important');\n"
        "})();\n"
        "</script>\n"
    )

    # Insert after the opening <head> tag (preserve attributes on that tag).
    out = preview_html[:head_open.end()] + base_tag + preview_html[head_open.end():]
    out = out.replace("</head>", style + "</head>", 1)
    if "</body>" not in out:
        raise QaError("preview.html 缺少 </body>，无法注入 #rebuilt 隔离脚本。")
    out = out.replace("</body>", isolate_js + "</body>", 1)
    return out


def _validate_preview_for_spec(preview_html: str, spec: dict[str, Any], W: int, H: int) -> None:
    """Reject a missing/stale preview before spending a Chrome run on it."""
    # The build template embeds spec.json.  If it differs, QA would lie about the current spec.
    m = re.search(
        r'<script\b[^>]*\bid\s*=\s*["\']specData["\'][^>]*>(.*?)</script\s*>',
        preview_html, flags=re.I | re.S,
    )
    if not m:
        raise QaError(
            "preview.html 里找不到 <script id=\"specData\">，无法确认它对应当前 spec.json；"
            "请用当前版本的 artkit.py build 重新生成 preview.html。"
        )
    try:
        embedded = json.loads(m.group(1))
    except Exception as exc:
        raise QaError("preview.html 的 specData 不是合法 JSON: %s；请重新 build。" % exc) from exc
    if embedded != spec:
        raise QaError(
            "preview.html 内嵌的 specData 与当前 spec.json 不一致（预览已过期）。请先运行 "
            "`python3 skill/scripts/artkit.py build <spec_dir>`，再重跑 qa_preview.py。"
        )

    canvas_m = re.search(r"<canvas\b[^>]*\bid\s*=\s*[\"']rebuilt[\"'][^>]*>", preview_html, flags=re.I)
    if not canvas_m:
        raise QaError("preview.html 中找不到 <canvas id=\"rebuilt\">；预览模板不完整，请重新 build。")
    tag = canvas_m.group(0)

    def attr(name: str) -> str | None:
        am = re.search(r"\b%s\s*=\s*[\"']([^\"']*)[\"']" % re.escape(name), tag, flags=re.I)
        return am.group(1) if am else None

    if attr("width") != str(W) or attr("height") != str(H):
        raise QaError(
            "preview.html 的 #rebuilt canvas 尺寸是 width=%r height=%r，期望 width=%d height=%d；"
            "预览与当前 spec.coordinateSystem 不一致，请重新 build。"
            % (attr("width"), attr("height"), W, H)
        )
    if "dataset.rebuilt" not in preview_html and "data-rebuilt" not in preview_html:
        raise QaError(
            "preview.html 没有可供 QA 等待的 #rebuilt 就绪信号（body.dataset.rebuilt）。"
            "预览模板可能已变更，请确认 artkit.py build_preview 的 JS 时机/契约。"
        )


def _preview_dom_ready(dom: str) -> tuple[bool, str]:
    body_m = re.search(r"<body\b[^>]*>", dom, flags=re.I)
    body_tag = body_m.group(0) if body_m else ""
    state = ""
    state_m = re.search(r'id\s*=\s*["\']rebuildState["\'][^>]*>(.*?)</', dom, flags=re.I | re.S)
    if state_m:
        state = html.unescape(re.sub(r"<[^>]+>", " ", state_m.group(1))).strip()
    if re.search(r"\bdata-rebuilt\s*=\s*[\"']1[\"']", body_tag):
        return True, state
    # Be tolerant of a wording/template change that keeps the successful state but
    # not the dataset marker; the canvas markup/JS is still the current contract.
    if "重建完成" in state:
        return True, state
    return False, state


def _render_with_chrome(
    chrome: Path, spec_dir: Path, spec: dict[str, Any], W: int, H: int,
    out_stage: Path, preview_html: str,
) -> tuple[Path, dict[str, Any]]:
    _validate_preview_for_spec(preview_html, spec, W, H)
    isolated = _build_isolated_preview(preview_html, spec_dir, W, H)
    html_path = out_stage / "_qa_isolated_preview.html"
    try:
        html_path.write_text(isolated, encoding="utf-8")
    except OSError as exc:
        raise QaError("无法写入临时隔离 HTML (%s): %s" % (html_path, exc)) from exc
    url = html_path.resolve().as_uri()

    # 1) Prove the real preview JS reached "重建完成" (and catch JS/image errors).
    dom_profile = out_stage / "_chrome_dom_profile"
    dom_cmd = _chrome_base_args(chrome, W, H, dom_profile) + [
        "--virtual-time-budget=%d" % VIRTUAL_TIME_BUDGET_MS, "--dump-dom", url,
    ]
    dom_cp = _run_chrome(dom_cmd, "dump-dom（确认 #rebuilt 就绪）")
    ready, state = _preview_dom_ready(dom_cp.stdout or "")
    if not ready:
        err_m = re.search(r'data-qa-error\s*=\s*["\']([^"\']*)', dom_cp.stdout or "")
        detail = state or "(rebuildState 无文本)"
        if err_m:
            detail += "; JS error: %s" % html.unescape(err_m.group(1))
        raise QaError(
            "preview.html 的 #rebuilt 没有进入重建完成状态（body.dataset.rebuilt 未置 1）。"
            "请检查图片/字体是否缺失、preview.html 是否过期或浏览器 JS 报错。状态: %s\nChrome stderr 摘要:\n%s"
            % (detail, _tail(dom_cp.stderr) or "(无输出)")
        )

    # 2) Real screenshot at exactly the reference viewport, 1x device scale.
    shot = out_stage / "rendered.png"
    shot_profile = out_stage / "_chrome_shot_profile"
    shot_cmd = _chrome_base_args(chrome, W, H, shot_profile) + [
        "--virtual-time-budget=%d" % VIRTUAL_TIME_BUDGET_MS,
        "--run-all-compositor-stages-before-draw",
        "--screenshot=%s" % shot.resolve(), url,
    ]
    _run_chrome(shot_cmd, "headless screenshot")
    if not shot.is_file() or shot.stat().st_size == 0:
        raise QaError("Chrome 退出成功但没有写出截图：%s" % shot)
    try:
        with Image.open(shot) as im:
            actual = im.size
            im.verify()
    except Exception as exc:
        raise QaError("Chrome 截图不可读 (%s): %s" % (shot, exc)) from exc
    if actual != (W, H):
        raise QaError(
            "Chrome 截图尺寸是 %d×%d，但期望 %d×%d（参考视图分辨率）。"
            "请检查 Chrome 版本/设备缩放；不能把尺寸不符的图拿来做逐像素比较。"
            % (actual[0], actual[1], W, H)
        )

    detail: dict[str, Any] = {
        "method": "headless-chrome-screenshot",
        "live_render": True,
        "source": "preview.html#rebuilt",
        "executable": str(chrome),
        "version": _chrome_version(chrome),
        "device_scale_factor": 1,
        "virtual_time_budget_ms": VIRTUAL_TIME_BUDGET_MS,
    }
    return shot, detail


def _render_with_prebuilt(
    spec_dir: Path, W: int, H: int, reason: str,
) -> tuple[Path, dict[str, Any]]:
    p = spec_dir / "reference" / "rebuilt.png"
    if not p.is_file():
        raise QaError(
            "找不到 reference/rebuilt.png，无法使用 prebuilt fallback。请去掉 --use-rebuilt "
            "改用 Chrome 实时渲染；若已有历史重建图（例如上一轮的 qa/rendered.png），可把它复制到 "
            "%s 后重试。注意：artkit.py build 不生成 reference/rebuilt.png。"
            % (spec_dir / "reference" / "rebuilt.png")
        )
    # Validate size/readability before copying anything.
    try:
        with Image.open(p) as im:
            actual = im.size
            im.verify()
    except Exception as exc:
        raise QaError("reference/rebuilt.png 不可读: %s" % exc) from exc
    if actual != (W, H):
        raise QaError(
            "reference/rebuilt.png 尺寸是 %d×%d，但 spec.coordinateSystem 是 %d×%d；无法做 ref px 对比。"
            % (actual[0], actual[1], W, H)
        )
    return p, {
        "method": "copy-existing-png",
        "live_render": False,
        "source": "reference/rebuilt.png",
        "reason": reason,
    }


# --------------------------------------------------------------------------- diff / report

def _heat_lut() -> np.ndarray:
    """A magma-like 256-entry LUT: black -> purple -> warm orange -> bright yellow."""
    stops = [
        (0.00, (0, 0, 4)), (0.12, (23, 12, 62)), (0.25, (68, 16, 101)),
        (0.38, (112, 24, 111)), (0.50, (159, 36, 101)), (0.62, (204, 54, 74)),
        (0.74, (235, 88, 32)), (0.86, (247, 148, 12)), (0.94, (252, 201, 62)),
        (1.00, (252, 253, 191)),
    ]
    xs = np.linspace(0.0, 1.0, 256)
    cols = np.array([c for _, c in stops], dtype=np.float64)
    positions = np.array([p for p, _ in stops], dtype=np.float64)
    return np.stack([np.interp(xs, positions, cols[:, i]) for i in range(3)], axis=1).round().astype(np.uint8)


def _make_diff_image(path: Path, per_pixel_abs: np.ndarray) -> None:
    # per_pixel_abs: H x W float32, 0..255 (mean across R,G,B).
    scaled = np.clip(per_pixel_abs / DIFF_CLIP_MAX, 0.0, 1.0) ** DIFF_GAMMA
    idx = np.clip(np.rint(scaled * 255.0), 0, 255).astype(np.uint8)
    rgb = _heat_lut()[idx]
    try:
        Image.fromarray(rgb).save(path, format="PNG", optimize=True)
    except Exception as exc:
        raise QaError("无法写出 diff.png (%s): %s" % (path, exc)) from exc


def _compute(
    ref_rgb: np.ndarray, rendered_rgb: np.ndarray, regions_meta: list[dict[str, Any]],
) -> tuple[dict[str, Any], list[dict[str, Any]], np.ndarray]:
    # int16 keeps subtraction exact; per-channel means are in the familiar 0..255 range.
    delta = np.abs(ref_rgb.astype(np.int16) - rendered_rgb.astype(np.int16)).astype(np.float32)
    # Sum in float64: float32 accumulation can move the sixth decimal on multi-megapixel images.
    per_pixel = delta.mean(axis=2, dtype=np.float64)  # H x W, 0..255
    metrics: dict[str, Any] = {
        "mean_absolute_rgb_diff": round(float(delta.mean(dtype=np.float64)), 6),
        "rmse_rgb": round(float(np.sqrt(np.mean(np.square(delta), dtype=np.float64))), 6),
        "max_channel_abs_diff": int(delta.max()) if delta.size else 0,
        "pixel_count": int(delta.shape[0] * delta.shape[1]),
        "pixels_over_mean_abs_diff_10_ratio": round(float((per_pixel > 10.0).mean()), 6),
        "definition": (
            "MAE = mean(|ref-ref_rgb|) over every pixel and all 3 RGB channels, 0-255; "
            "ratio uses per-pixel mean abs RGB diff > 10."
        ),
    }

    rows: list[dict[str, Any]] = []
    for meta in regions_meta:
        x0, y0, x1, y1 = meta["pixels"]
        part = delta[y0:y1, x0:x1]
        row: dict[str, Any] = {
            "name": meta["name"],
            "id": meta["id"],
            "rect": meta["rect"],
            "mae": round(float(part.mean(dtype=np.float64)), 6),
            "rmse": round(float(np.sqrt(np.mean(np.square(part), dtype=np.float64))), 6),
            "pixel_count": int((x1 - x0) * (y1 - y0)),
        }
        if "role" in meta:
            row["role"] = meta["role"]
        if meta.get("clipped"):
            row["clipped"] = True
            row["clipped_rect"] = meta["clipped_rect"]
        rows.append(row)

    # Sorted, documents the "top regions by error" contract.  Stable for ties.
    regions_sorted = [row for _, row in sorted(enumerate(rows), key=lambda t: (-t[1]["mae"], t[0]))]
    return metrics, regions_sorted, per_pixel


def _render_report(spec: dict[str, Any], spec_dir: Path, qa: dict[str, Any]) -> str:
    view = qa["view"]
    detail = qa["renderer_detail"]
    renderer = qa["renderer"]
    gen = qa["generated_at"]
    lines: list[str] = []
    lines.append("# GameArtKit Preview QA")
    lines.append("")
    lines.append("- **spec**: `%s` — %s" % (spec.get("id", "(no id)"), spec.get("title", "(no title)")))
    lines.append("- **spec 目录**: `%s`" % spec_dir)
    lines.append("- **生成时间 (UTC)**: %s" % gen)
    if qa.get("round") is not None:
        lines.append("- **round**: %s" % qa["round"])
    lines.append("- **视图分辨率 (view)**: %d × %d %s" % (view["width"], view["height"], view["unit"]))
    lines.append("- **Renderer**: `%s`" % renderer)
    if detail.get("live_render"):
        lines.append(
            "- **渲染方式**: 真实 headless Chrome 对 `preview.html` 的 `#rebuilt` canvas 做 1× 截图；"
            "`%s`（%s）" % (detail.get("executable", "?"), detail.get("version", "unknown"))
        )
    else:
        lines.append(
            "- **渲染方式**: **不是实时渲染**。复制已有 `%s` 作为 rendered；原因: %s"
            % (detail.get("source", "reference/rebuilt.png"), detail.get("reason", "prebuilt fallback"))
        )
    lines.append("- **参考图**: `%s`（%d × %d）" % (qa["reference"]["file"], qa["reference"]["width"], qa["reference"]["height"]))
    lines.append("- **脚本耗时**: %.2f s" % qa["elapsed_seconds"])
    lines.append("")
    if not detail.get("live_render"):
        lines.append(
            "> ⚠ `renderer: \"prebuilt-rebuilt\"`：rendered.png 来自现有 reference/rebuilt.png，"
            "可能相对当前 spec.json / preview.html 已过期；它不能证明当前预览能实时渲染。"
        )
        lines.append("")
    lines.append("> **判断边界（重要）**：%s" % qa["caveat"])
    lines.append("")
    lines.append("## 总览（全部像素）")
    lines.append("")
    lines.append("| 指标 | 值 |")
    lines.append("|---|---:|")
    mt = qa["metrics"]
    lines.append("| Mean absolute RGB diff（0–255，逐通道） | **%s** |" % _fmt_num(mt["mean_absolute_rgb_diff"]))
    lines.append("| RMSE（RGB，0–255） | %s |" % _fmt_num(mt["rmse_rgb"]))
    lines.append("| Max per-channel abs diff | %d |" % mt["max_channel_abs_diff"])
    lines.append("| 逐像素 mean abs RGB diff > 10 的像素占比 | %.2f%% |" % (mt["pixels_over_mean_abs_diff_10_ratio"] * 100.0))
    lines.append("| 像素数 | %d |" % mt["pixel_count"])
    lines.append("")
    lines.append(
        "`mean_absolute_rgb_diff` 是所有像素、R/G/B 三个通道的绝对差均值；"
        "范围 0–255，不是百分比。"
    )
    lines.append("")
    lines.append("## 按 top-level layer rect 的局部误差（按 MAE 降序）")
    lines.append("")
    if qa["regions"]:
        lines.append("| # | name | id | rect [x, y, w, h]（ref px） | MAE | RMSE | 像素数 |")
        lines.append("|---:|---|---|---|---:|---:|---:|")
        for i, r in enumerate(qa["regions"], 1):
            lines.append(
                "| %d | %s | `%s` | `%s` | **%s** | %s | %d |"
                % (i, r["name"], r["id"], _fmt_rect(r["rect"]), _fmt_num(r["mae"]), _fmt_num(r["rmse"]), r["pixel_count"])
            )
        top = qa["regions"][0]
        lines.append("")
        lines.append(
            "**最高 MAE 区域**: `%s` (`%s`), MAE **%s**, rect `%s`。"
            % (top["name"], top["id"], _fmt_num(top["mae"]), _fmt_rect(top["rect"]))
        )
    else:
        lines.append("（无 top-level layer 可统计）")
    lines.append("")
    lines.append(
        "局部误差是直接用每个 top-level layer 的 rect 裁切全图差值后统计的，坐标均为 **ref px**"
        "（原点左上，[x,y,w,h]）。非整数 rect 按其覆盖的像素外框计算（左上 floor、右下 ceil），"
        "rect 越界时再按画布内交集裁剪（qa.json 会标记 clipped/clipped_rect）。这些层可以互相重叠"
        "（例如整屏背景），所以各行**不能相加**，也不是「该层独占的贡献」。"
    )
    lines.append("")
    lines.append("## 差异图")
    lines.append("")
    lines.append(
        "`diff.png` 与 reference/rendered 同尺寸（%d × %d）。颜色编码：逐像素 mean abs RGB diff "
        "从 0（黑）到 %g+（亮黄/白），gamma=%s；中等差异偏紫/橙。它用于定位，不是 bug 判定。"
        % (view["width"], view["height"], DIFF_CLIP_MAX, DIFF_GAMMA)
    )
    lines.append("")
    lines.append("## 已知 openIssues（仅作人工判断的上下文，脚本不做自动归因）")
    lines.append("")
    issues = qa.get("open_issues") or []
    if issues:
        for it in issues:
            lines.append("- `%s` [%s] %s" % (it.get("id", "?"), it.get("severity", "?"), it.get("topic", "")))
    else:
        lines.append("（spec.openIssues 为空）")
    lines.append("")
    lines.append(
        "这些条目和背景/字体替代/预览占位都是预期差异的来源；请先读 spec 的 notes/openIssues "
        "再判断某个高误差区域是否真的是 bug。"
    )
    lines.append("")
    lines.append("## 限制")
    lines.append("")
    lines.append(
        "- Chrome 截图用系统字体渲染文本，字形/抗锯齿可能与参考图（原设计字体）不同；这是预期差异。"
    )
    lines.append(
        "- `diff.png` 与所有数值都基于原始像素直接比较，没有对齐/容差，也没有排除已知 overlays；"
        "JPEG 压缩误差、抗锯齿和 1px 偏移都会进入分数。"
    )
    lines.append(
        "- 局部误差按 top-level layer 的矩形统计，层间可重叠且不可相加；它不是组件级归因。"
    )
    if not detail.get("live_render"):
        lines.append(
            "- **prebuilt fallback** 没有验证当前 preview.html 是否能实时渲染，也不证明 rendered 与当前 spec 同步。"
        )
    lines.append(
        "- 本脚本只做观测与报告，不自动改 spec、不自动修复、不判断状态/交互完整性；"
        "修复必须按 SOP 在有 guardrails 的会话里另行执行并重跑 QA。"
    )
    lines.append("")
    lines.append("## 产物")
    lines.append("")
    lines.append("- `rendered.png` — %s" % ("Chrome 截图" if detail.get("live_render") else "reference/rebuilt.png 的副本"))
    lines.append("- `diff.png` — 差异热力图")
    lines.append("- `qa.json` — 机器可读结果（schema `%s`）" % QA_SCHEMA)
    lines.append("- `report.md` — 本报告")
    lines.append("")
    return "\n".join(lines)


# --------------------------------------------------------------------------- orchestration

def _write_outputs(out_dir: Path, tag: str, rendered_src: Path, staged: dict[str, bytes]) -> None:
    """Atomically replace the 4 public artifacts in out_dir from a staging dir."""
    os.makedirs(out_dir, exist_ok=True)
    stage = out_dir / ("_qa_stage_" + tag)
    try:
        stage.mkdir(parents=True, exist_ok=False)
        for name, data in staged.items():
            p = stage / name
            p.write_bytes(data)
        shutil.copyfile(rendered_src, stage / "rendered.png")
        for name in OUTPUT_FILES:
            src = stage / name
            if not src.is_file():
                raise QaError("内部错误：staging 缺少 %s" % src)
            os.replace(src, out_dir / name)
    except OSError as exc:
        raise QaError("无法写出 qa 产物到 %s: %s" % (out_dir, exc)) from exc
    finally:
        shutil.rmtree(stage, ignore_errors=True)


def run(args: argparse.Namespace) -> dict[str, Any]:
    started = time.monotonic()
    spec_dir = Path(args.spec_dir).expanduser()
    if not spec_dir.is_dir():
        raise QaError("spec_dir 不是目录: %s" % spec_dir)
    spec_dir = spec_dir.resolve()
    out_dir = Path(args.out_dir).expanduser() if args.out_dir else spec_dir / "qa"
    out_dir = out_dir.resolve()
    if out_dir.exists() and not out_dir.is_dir():
        raise QaError("--out-dir 已存在但不是目录: %s" % out_dir)

    spec, _spec_path = _load_spec(spec_dir)
    W, H = _canvas_size(spec)
    regions_meta = _collect_regions(spec, W, H)
    reference_path = _resolve_reference(spec, spec_dir)
    ref_rgb = _load_rgb(reference_path, W, H, "reference image")

    preview_path = spec_dir / "preview.html"
    preview_html = _read_text(preview_path, "preview.html") if preview_path.is_file() else ""

    # Decide how to get rendered.png.  --use-rebuilt always wins, then live Chrome.
    prebuilt_path = spec_dir / "reference" / "rebuilt.png"
    rendered_src: Path
    renderer: str
    detail: dict[str, Any]

    if args.use_rebuilt:
        rendered_src, detail = _render_with_prebuilt(spec_dir, W, H, "requested --use-rebuilt")
        renderer = RENDERER_PREBUILT
    else:
        chrome = _find_chrome(args.chrome)
        if chrome is not None:
            if not preview_path.is_file():
                raise QaError(
                    "找不到 preview.html: %s。请先运行 `python3 skill/scripts/artkit.py build %s` 生成预览，"
                    "再重跑 qa_preview.py。本脚本不会自行改 spec/build 文件。" % (preview_path, spec_dir)
                )
            # Chrome already found; use a real temp staging directory in out_dir so that
            # screenshots (potential multi-MB) and the final copy stay on one filesystem.
            try:
                out_dir.mkdir(parents=True, exist_ok=True)
            except OSError as exc:
                raise QaError("无法创建 out-dir %s: %s" % (out_dir, exc)) from exc
            stage = out_dir / ("_qa_render_%d_%d" % (os.getpid(), time.time_ns()))
            try:
                stage.mkdir(parents=True, exist_ok=False)
                shot, detail = _render_with_chrome(chrome, spec_dir, spec, W, H, stage, preview_html)
                # Load the screenshot now, before the stage (and its temp chrome profiles) is removed.
                rendered_rgb = _load_rgb(shot, W, H, "Chrome screenshot")
                rendered_src = shot
                renderer = RENDERER_CHROME
                return _finish(
                    args, spec_dir, out_dir, spec, W, H, regions_meta, ref_rgb, rendered_rgb,
                    rendered_src, renderer, detail, reference_path, preview_path, started,
                )
            finally:
                shutil.rmtree(stage, ignore_errors=True)
        # No browser found: allowed fallback only when prebuilt exists (or --use-rebuilt was given).
        if prebuilt_path.is_file():
            rendered_src, detail = _render_with_prebuilt(
                spec_dir, W, H, "Chrome/Chromium not found; used existing reference/rebuilt.png"
            )
            renderer = RENDERER_PREBUILT
        else:
            raise QaError(
                "找不到可用的 Chrome/Chromium（检查了 --chrome、$CHROME_BIN、PATH 和常见安装路径），"
                "且 reference/rebuilt.png 不存在，无法生成 rendered.png。请安装 Chrome/Chromium，"
                "或用 --chrome PATH / $CHROME_BIN 指定；若已有历史重建图，可把它复制到 "
                "reference/rebuilt.png 后加 --use-rebuilt 重试（artkit.py build 不生成该文件）。"
            )

    rendered_rgb = _load_rgb(rendered_src, W, H, "rendered source")
    return _finish(
        args, spec_dir, out_dir, spec, W, H, regions_meta, ref_rgb, rendered_rgb,
        rendered_src, renderer, detail, reference_path, preview_path, started,
    )


def _finish(
    args: argparse.Namespace, spec_dir: Path, out_dir: Path, spec: dict[str, Any], W: int, H: int,
    regions_meta: list[dict[str, Any]], ref_rgb: np.ndarray, rendered_rgb: np.ndarray,
    rendered_src: Path, renderer: str, detail: dict[str, Any], reference_path: Path,
    preview_path: Path, started: float,
) -> dict[str, Any]:
    metrics, regions, per_pixel = _compute(ref_rgb, rendered_rgb, regions_meta)
    tag = "%d_%d" % (os.getpid(), time.time_ns())
    stage_dir = out_dir / ("_qa_diff_stage_" + tag)
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
        stage_dir.mkdir(parents=True, exist_ok=False)
        diff_path = stage_dir / "diff.png"
        _make_diff_image(diff_path, per_pixel)
        diff_bytes = diff_path.read_bytes()
    except QaError:
        raise
    except OSError as exc:
        raise QaError("无法生成 diff.png 到 %s: %s" % (stage_dir, exc)) from exc
    finally:
        shutil.rmtree(stage_dir, ignore_errors=True)

    open_issues = []
    for it in spec.get("openIssues") or []:
        if isinstance(it, dict):
            open_issues.append({
                "id": it.get("id"),
                "severity": it.get("severity"),
                "topic": it.get("topic"),
            })
    qa: dict[str, Any] = {
        "schema": QA_SCHEMA,
        "generated_at": _utc_now(),
        "round": args.round,
        "spec": {"id": spec.get("id"), "title": spec.get("title"), "schema": spec.get("schema")},
        "view": {"width": W, "height": H, "unit": "ref px"},
        "renderer": renderer,
        "renderer_detail": detail,
        "reference": {
            "file": _display_path(reference_path, spec_dir),
            "width": W,
            "height": H,
        },
        "rendered": {"file": "rendered.png", "width": W, "height": H},
        "metrics": metrics,
        "regions": regions,
        "regions_order": "mae_desc",
        "regions_definition": (
            "Pixels covered by each top-level layer rect (non-integer bounds widened with floor left/top "
            "and ceil right/bottom), clipped to the canvas; overlapping regions are not additive."
        ),
        "diff_image": {
            "file": "diff.png",
            "width": W,
            "height": H,
            "metric": "per_pixel_mean_abs_rgb_diff",
            "clip_max": DIFF_CLIP_MAX,
            "gamma": DIFF_GAMMA,
        },
        "open_issues": open_issues,
        "caveat": CAVEAT,
        "elapsed_seconds": round(time.monotonic() - started, 3),
    }
    qa_bytes = (json.dumps(qa, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    report_text = _render_report(spec, spec_dir, qa)
    report_bytes = report_text.encode("utf-8")
    # rendered_src for Chrome lives in a temp directory we are about to delete, so copy it
    # into the staged output *before* _write_outputs is called by the caller's finally.
    # We use a stable temp copy here.
    rendered_tmp = None
    try:
        fd, tmp_name = tempfile.mkstemp(prefix="_qa_rendered_", suffix=".png")
        os.close(fd)
        rendered_tmp = Path(tmp_name)
        shutil.copyfile(rendered_src, rendered_tmp)
        _write_outputs(out_dir, tag, rendered_tmp, {
            "diff.png": diff_bytes,
            "qa.json": qa_bytes,
            "report.md": report_bytes,
        })
    finally:
        if rendered_tmp is not None:
            try:
                rendered_tmp.unlink()
            except OSError:
                pass
    return qa


def main(argv: list[str] | None = None) -> int:
    ap = build_parser()
    args = ap.parse_args(argv)
    try:
        qa = run(args)
    except QaError as exc:
        print("qa_preview.py: error: %s" % exc, file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("qa_preview.py: interrupted; no report committed.", file=sys.stderr)
        return 130
    except OSError as exc:
        print("qa_preview.py: error: I/O failure: %s" % exc, file=sys.stderr)
        return 1
    out_dir = Path(args.out_dir).expanduser().resolve() if args.out_dir else Path(args.spec_dir).expanduser().resolve() / "qa"
    print("QA OK — renderer=%s  mean_absolute_rgb_diff=%.3f  view=%dx%d" % (
        qa["renderer"], qa["metrics"]["mean_absolute_rgb_diff"], qa["view"]["width"], qa["view"]["height"]))
    if qa.get("round") is not None:
        print("round=%s" % qa["round"])
    print("artifacts: %s" % ", ".join(str(out_dir / name) for name in OUTPUT_FILES))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
