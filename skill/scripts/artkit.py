#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""artkit — 把 AI 美术素材/参考图整理成「可交给实现 AI 的规格包」。

命令：
  python3 artkit.py inspect <素材文件夹> [--json out.json]
      只读清点素材：真实格式、尺寸、alpha 包围盒 / 透明留白、主色、sha256。
  python3 artkit.py normalize <src.png> <dst.png> [--alpha-low 16] [--alpha-high 250]
      规范单个带 alpha 的素材：alpha<low→0、alpha>=high→255、裁掉透明边、存 RGBA PNG；
      输出 JSON 记录（sourceSize / trim / size / sha256）。
  python3 artkit.py build <规格包文件夹>
      校验 spec.json 后，重生成 reference/annotated.png、annotationCrops 局部图、
      reference/grid.png 和自包含的 preview.html。
  python3 artkit.py check <规格包文件夹>
      校验 spec.json：rect 越界、asset 缺失/尺寸不符、hash 不符、引用不存在等。

spec.json 是唯一真源（schema: artkit-spec/1）；本工具不负责「智能理解版式」——那部分由
会话里量好后写进 spec.json。这个脚本负责可重复、可校验的整理、出图和预览。

依赖：Python 3.10+、Pillow、numpy。不需要 cv2 / OpenCV。
退出码：0 成功；1 check 失败、构建被拒或 normalize 失败；2 参数、目录或 spec 错误。
"""
from __future__ import annotations

import argparse
import hashlib
import html as html_lib
import json
import math
import re
import sys
import warnings
from pathlib import Path
from urllib.parse import quote as url_quote

try:
    import numpy as np
    from PIL import Image, ImageDraw, ImageFont
except Exception as exc:  # pragma: no cover - only on a broken install
    raise SystemExit(
        f'artkit 需要 Pillow 和 numpy（python3 -m pip install pillow numpy）: {exc}'
    ) from None

__version__ = '0.1.0'
SCHEMA = 'artkit-spec/1'
PALETTE = ['#FF8A7A', '#65D6CF', '#FFD166', '#8FA9FF', '#D2A1FF', '#92E6A7', '#FFB86B', '#7FE0FF']
MAX_ANALYSIS_PIXELS = 100_000_000


class ArtkitError(Exception):
    """Expected user-facing error: main() prints it without a traceback."""


# --------------------------------------------------------------------------- utils
def _is_number(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _fmt_num(v) -> str:
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return ('%g' % v) if isinstance(v, float) else str(v)


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def load_spec(specdir: Path):
    specdir = Path(specdir).expanduser()
    if not specdir.exists():
        raise ArtkitError(f'找不到规格包文件夹: {specdir}')
    if not specdir.is_dir():
        raise ArtkitError(f'规格包路径不是文件夹: {specdir}')
    p = specdir / 'spec.json'
    if not p.is_file():
        raise ArtkitError(f'找不到 {p}（规格包需要 spec.json；可先 inspect / normalize 准备素材）')
    try:
        text = p.read_text(encoding='utf-8')
    except (OSError, UnicodeDecodeError) as exc:
        raise ArtkitError(f'无法读取 {p}: {exc}') from exc
    try:
        spec = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ArtkitError(
            f'spec.json 不是合法 JSON（第 {exc.lineno} 行第 {exc.colno} 列）: {exc.msg}'
        ) from exc
    if not isinstance(spec, dict):
        raise ArtkitError(f'{p} 顶层必须是 JSON 对象，实际是 {type(spec).__name__}')
    if spec.get('schema') != SCHEMA:
        print(f'warning: spec.schema = {spec.get("schema")!r}, expected {SCHEMA!r}', file=sys.stderr)
    return spec


def write_json(path: str, data) -> Path:
    out = Path(path).expanduser()
    try:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    except OSError as exc:
        raise ArtkitError(f'无法写入 {out}: {exc}') from exc
    return out


def walk(nodes, depth=0, top=None):
    """yield (node, depth, top_level_node) in paint order."""
    if not isinstance(nodes, list):
        return
    for n in nodes:
        if not isinstance(n, dict):
            continue
        t = top if top is not None else n
        yield n, depth, t
        yield from walk(n.get('children', []), depth + 1, t)


def fmt_rect(r):
    return '[' + ', '.join(('%g' % v) for v in r) + ']'


# --------------------------------------------------------------------------- inspect
def alpha_stats(im: Image.Image):
    if im.mode not in ('RGBA', 'LA', 'PA') and 'transparency' not in im.info:
        return None
    a = im.convert('RGBA').getchannel('A')
    hist = a.histogram()
    n = im.width * im.height
    if n <= 0:
        return None
    out = {
        'transparentPct': round(100 * hist[0] / n, 1),
        'opaquePct': round(100 * hist[255] / n, 1),
    }
    for thr in (8, 16, 128, 250):
        bb = a.point(lambda v, t=thr: 255 if v >= t else 0).getbbox()
        out[f'bbox@>={thr}'] = list(bb) if bb else None
    bb = out['bbox@>=16']
    if bb:
        out['trim@>=16'] = [bb[0], bb[1], bb[2] - bb[0], bb[3] - bb[1]]
        out['trimmedSize'] = [bb[2] - bb[0], bb[3] - bb[1]]
    return out


def top_colors(im: Image.Image, k=6):
    # 主色只看不透明像素：透明像素的 RGB 常是垃圾值（黑色/杂色），不能算进来。
    a = np.asarray(im.convert('RGBA'))
    if (a[..., 3] < 255).any():
        px = a[a[..., 3] >= 128][:, :3]
    else:
        px = a[..., :3].reshape(-1, 3)
    if len(px) == 0:
        return []
    if len(px) > 300000:
        px = px[:: max(1, len(px) // 300000)]
    pim = Image.fromarray(px.reshape(1, -1, 3))  # Pillow 11: infer mode from ndarray
    q = pim.quantize(colors=k, method=Image.Quantize.MEDIANCUT)
    pal = q.getpalette() or []
    cnt = sorted(q.getcolors(), reverse=True)
    out = []
    for c, idx in cnt:
        if idx * 3 + 3 > len(pal):
            continue
        r, g, b = pal[idx * 3:idx * 3 + 3]
        out.append({'hex': '#%02X%02X%02X' % (r, g, b), 'pct': round(100 * c / (q.width * q.height), 1)})
    return out


def cmd_inspect(args):
    d = Path(args.folder).expanduser()
    if not d.exists():
        raise ArtkitError(f'找不到素材文件夹: {d}')
    if not d.is_dir():
        raise ArtkitError(f'素材路径不是文件夹: {d}')
    try:
        files = sorted([p for p in d.iterdir() if p.is_file() and not p.name.startswith('.')])
    except OSError as exc:
        raise ArtkitError(f'无法读取文件夹 {d}: {exc}') from exc
    rows = []
    for p in files:
        row = {'file': p.name}
        try:
            row['bytes'] = p.stat().st_size
            row['sha256'] = sha256(p)
            with warnings.catch_warnings():
                warnings.simplefilter('ignore', Image.DecompressionBombWarning)
                with Image.open(p) as im:
                    row.update(format=im.format, size=list(im.size), mode=im.mode)
                    if im.width * im.height > MAX_ANALYSIS_PIXELS:
                        row['note'] = (
                            f'图像 {im.width}x{im.height} 超过 {MAX_ANALYSIS_PIXELS} 像素，'
                            '跳过 alpha/主色分析'
                        )
                    else:
                        a = alpha_stats(im)
                        if a:
                            row.update(alpha=a)
                            row['colors'] = top_colors(im)
        except Exception as exc:
            row['error'] = str(exc) or type(exc).__name__
        rows.append(row)
    if args.json:
        out = write_json(args.json, rows)
        print('wrote', out)
    if not files:
        print('no files found:', d)
    for r in rows:
        size_kb = r.get('bytes', 0) / 1024
        print('—', r['file'], f"{r.get('format')} {r.get('size')} {r.get('mode')}  {size_kb:.1f}KB")
        if 'alpha' in r:
            print('   alpha:', {k: v for k, v in r['alpha'].items() if k != 'bbox@>=250'})
            if 'trimmedSize' in r['alpha']:
                print('   trimmed:', r['alpha']['trimmedSize'])
            print('   colors:', ', '.join(c['hex'] for c in r.get('colors', [])))
        if r.get('note'):
            print('   note:', r['note'])
        if 'error' in r:
            print('   ERROR', r['error'])
        if r.get('sha256'):
            print('   sha256', r['sha256'][:16], '…')
    return 0


# --------------------------------------------------------------------------- normalize
def normalize_one(src, dst, alpha_low=16, alpha_high=250):
    """Trim + alpha-normalize one RGBA image. Returns a JSON-able record."""
    src = Path(src).expanduser()
    dst = Path(dst).expanduser()
    if not (0 <= alpha_low <= 255):
        raise ValueError(f'--alpha-low 必须在 0..255 之间（收到 {alpha_low}）')
    if not (1 <= alpha_high <= 255):
        raise ValueError(f'--alpha-high 必须在 1..255 之间（收到 {alpha_high}）')
    if alpha_low > alpha_high:
        raise ValueError(f'--alpha-low ({alpha_low}) 不能大于 --alpha-high ({alpha_high})')
    if not src.is_file():
        raise ArtkitError(f'找不到源图: {src}')
    try:
        with Image.open(src) as opened:
            fmt = opened.format
            src_size = [opened.width, opened.height]
            if opened.width * opened.height > MAX_ANALYSIS_PIXELS:
                raise ArtkitError(
                    f'源图过大（{opened.width}x{opened.height}，超过 {MAX_ANALYSIS_PIXELS} 像素）；'
                    '请先缩小或切图'
                )
            im = opened.convert('RGBA')
    except ArtkitError:
        raise
    except Exception as exc:
        raise ArtkitError(f'打不开源图 {src}: {exc}') from exc
    a = np.array(im).copy()
    al = a[..., 3].copy()
    before_range = [int(al.min()), int(al.max())]
    n_low = int(((al > 0) & (al < alpha_low)).sum())
    n_high = int(((al >= alpha_high) & (al < 255)).sum())
    al[al < alpha_low] = 0
    al[al >= alpha_high] = 255
    a[..., 3] = al
    ys, xs = np.where(al > 0)
    if len(xs) == 0:
        raise ValueError(
            'image has no visible pixel after alpha normalization '
            '（图片可能全透明，或 alpha-low 阈值过高）'
        )
    x0, y0, x1, y1 = int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1
    out = Image.fromarray(a[y0:y1, x0:x1])
    try:
        dst.parent.mkdir(parents=True, exist_ok=True)
        out.save(dst, optimize=True)
    except Exception as exc:
        raise ArtkitError(f'无法写入 {dst}: {exc}') from exc
    return {
        'source': str(src), 'output': str(dst), 'sourceFormat': fmt,
        'sourceSize': src_size, 'alphaRangeBefore': before_range,
        'alphaZeroed': n_low, 'alphaRaised': n_high,
        'trim': [x0, y0, x1 - x0, y1 - y0], 'size': [out.width, out.height],
        'sha256': sha256(dst), 'bytes': dst.stat().st_size,
    }


def cmd_normalize(args):
    try:
        rec = normalize_one(args.src, args.dst, args.alpha_low, args.alpha_high)
    except Exception as e:
        print(f'normalize failed: {e}', file=sys.stderr)
        return 1
    print(json.dumps(rec, ensure_ascii=False, indent=2))
    return 0


# --------------------------------------------------------------------------- check
def _validate_node_lists(nodes, where, errors):
    """Validate tree shape before walking, so malformed specs give errors not tracebacks."""
    if not isinstance(nodes, list):
        errors.append(f'{where} 必须是数组')
        return
    for i, node in enumerate(nodes):
        label = f'{where}[{i}]'
        if not isinstance(node, dict):
            errors.append(f'{label} 必须是对象')
            continue
        if node.get('id'):
            label = f'{label}({node.get("id")})'
        children = node.get('children')
        if children is not None:
            if isinstance(children, list):
                _validate_node_lists(children, label + '.children', errors)
            else:
                errors.append(f'{label}: children 必须是数组')


def check_spec(spec: dict, root: Path):
    errors, warnings = [], []

    def mapping(key):
        val = spec.get(key, {})
        if not isinstance(val, dict):
            errors.append(f'{key} 必须是对象（实际 {type(val).__name__}）')
            return {}
        return val

    def sequence(key):
        val = spec.get(key, [])
        if not isinstance(val, list):
            errors.append(f'{key} 必须是数组（实际 {type(val).__name__}）')
            return []
        return val

    cs = mapping('coordinateSystem')
    W, H = cs.get('width'), cs.get('height')
    if W is None or H is None:
        errors.append('coordinateSystem.width/height 缺失')
        W, H = 10 ** 9, 10 ** 9
    elif not _is_number(W) or not _is_number(H) or W <= 0 or H <= 0:
        errors.append('coordinateSystem.width/height 必须是正数')
        W, H = 10 ** 9, 10 ** 9

    typography = mapping('typography')
    assets = mapping('assets')
    inputs = sequence('inputs')
    layers = sequence('layers')
    for key in ('layoutRelations', 'openIssues', 'implementationNotes', 'annotationCrops'):
        if spec.get(key) is not None and not isinstance(spec[key], list):
            errors.append(f'{key} 必须是数组（实际 {type(spec[key]).__name__}）')

    # assets
    for aid, a in assets.items():
        if not isinstance(a, dict):
            errors.append(f'asset[{aid}] 必须是对象')
            continue
        rel = a.get('file')
        if not isinstance(rel, str) or not rel:
            errors.append(f'asset[{aid}] file 不存在: {a.get("file")}')
            continue
        f = root / rel
        if not f.is_file():
            errors.append(f'asset[{aid}] file 不存在: {rel}')
            continue
        try:
            actual_sha = sha256(f)
        except OSError as exc:
            errors.append(f'asset[{aid}] 打不开: {exc}')
            continue
        is_font = rel.lower().rsplit('.', 1)[-1] in ('ttf', 'otf', 'woff', 'woff2')
        if a.get('kind') == 'font' or is_font:
            # 字体不是位图：只校验文件存在 + hash（不要 Image.open）。
            if a.get('sha256') and a['sha256'] != actual_sha:
                errors.append(f'asset[{aid}] sha256 与文件不符（文件可能改过）')
            continue
        try:
            with Image.open(f) as im:
                w, h = im.size
        except Exception as exc:
            errors.append(f'asset[{aid}] 打不开: {exc}')
            continue
        if not isinstance(a.get('size'), list) or a.get('size') != [w, h]:
            errors.append(f'asset[{aid}] size 记录 {a.get("size")} != 实际 {[w, h]}')
        if a.get('sha256') and a['sha256'] != actual_sha:
            errors.append(f'asset[{aid}] sha256 与文件不符（文件可能改过）')

    for i, inp in enumerate(inputs):
        if not isinstance(inp, dict):
            errors.append(f'inputs[{i}] 必须是对象')
            continue
        rel = inp.get('file')
        if not isinstance(rel, str) or not rel:
            warnings.append(f'inputs[{i}] 缺 file')
            continue
        f = root / rel
        if not f.is_file():
            warnings.append(f'input 缺失: {rel}')
        elif inp.get('sha256') and inp['sha256'] != sha256(f):
            warnings.append(f'input sha 变了: {rel}')

    # spec itself
    ref = spec.get('reference')
    if ref is not None and not isinstance(ref, dict):
        errors.append('reference 必须是对象')
        ref = {}
    ref = ref or {}
    if ref.get('file'):
        rel = ref['file']
        if not isinstance(rel, str):
            errors.append('reference.file 必须是字符串')
            rel = ''
        if rel:
            f = root / rel
            if not f.is_file():
                warnings.append(f'reference file 不存在: {rel}')
            else:
                if ref.get('sha256'):
                    try:
                        if ref['sha256'] != sha256(f):
                            warnings.append(f'reference sha256 与文件不符: {rel}')
                    except OSError as exc:
                        warnings.append(f'reference file 打不开: {rel} ({exc})')
                try:
                    with Image.open(f) as im:
                        actual_size = list(im.size)
                    if ref.get('size') and ref.get('size') != actual_size:
                        warnings.append(
                            f'reference size 记录 {ref.get("size")} != 实际 {actual_size}'
                        )
                except Exception as exc:
                    warnings.append(f'reference file 打不开: {rel} ({exc})')

    _validate_node_lists(layers, 'layers', errors)

    ids = {}
    n_nodes = 0
    for n, depth, _top in walk(layers):
        n_nodes += 1
        nid = n.get('id')
        if not isinstance(nid, str) or not nid:
            errors.append('有节点缺 id' if not nid else f'id 必须是字符串: {nid!r}')
            continue
        if nid in ids:
            errors.append(f'重复 id: {nid}')
        ids[nid] = n
        r = n.get('rect')
        if not (isinstance(r, list) and len(r) == 4 and all(_is_number(v) for v in r)):
            errors.append(f'{nid}: rect 不是 [x,y,w,h]')
            continue
        x, y, w, h = r
        if w <= 0 or h <= 0:
            errors.append(f'{nid}: rect 宽高 <= 0 {r}')
        if x < -1e-6 or y < -1e-6 or x + w > W + 1e-6 or y + h > H + 1e-6:
            errors.append(f'{nid}: rect {r} 超出画布 {W}x{H}')
        t = n.get('type')
        if t == 'image':
            asset_id = n.get('asset')
            if not isinstance(asset_id, str) or asset_id not in assets:
                errors.append(f'{nid}: 引用了不存在的 asset {asset_id!r}')
        elif t == 'text':
            if not n.get('text'):
                errors.append(f'{nid}: text 节点没有 text')
            text_style = n.get('textStyle')
            if not isinstance(text_style, str) or text_style not in typography:
                warnings.append(f'{nid}: textStyle {text_style!r} 不在 typography 里')
        elif t == 'shape':
            if not n.get('fill') and not n.get('stroke'):
                warnings.append(f'{nid}: shape 既无 fill 也无 stroke')
        elif t == 'group':
            if not n.get('children'):
                warnings.append(f'{nid}: 空 group')
        else:
            errors.append(f'{nid}: 未知 type {t!r}')

    # children should stay approximately within parents (only warn)
    for n, depth, _top in walk(layers):
        children = n.get('children')
        if not isinstance(children, list):
            continue
        for ch in children:
            if not isinstance(ch, dict):
                continue
            try:
                a, b = n['rect'], ch['rect']
                if b[0] < a[0] - 8 or b[1] < a[1] - 8 or b[0] + b[2] > a[0] + a[2] + 8 or b[1] + b[3] > a[1] + a[3] + 8:
                    warnings.append(f'{ch.get("id")} 超出父节点 {n.get("id")} 的 rect（>8px）')
            except Exception:
                pass

    return errors, warnings, n_nodes, len(assets)


def cmd_check(args):
    root = Path(args.folder).expanduser().resolve()
    spec = load_spec(root)
    errs, warns, n_nodes, n_assets = check_spec(spec, root)
    print(f'spec: {spec.get("title")} | {n_nodes} nodes, {n_assets} assets')
    for w in warns:
        print('  warning:', w)
    for e in errs:
        print('  ERROR:', e)
    print('RESULT:', 'PASS' if not errs else f'FAIL ({len(errs)} errors, {len(warns)} warnings)')
    return 0 if not errs else 1


# --------------------------------------------------------------------------- annotate
def _font(size: int, bold=False):
    paths = []
    if sys.platform == 'darwin':
        paths += [
            ('/System/Library/Fonts/Hiragino Sans GB.ttc', 0),
            ('/System/Library/Fonts/PingFang.ttc', 0),
            ('/System/Library/Fonts/STHeiti Medium.ttc', 0),
            ('/System/Library/Fonts/Supplemental/Arial Bold.ttf' if bold
             else '/System/Library/Fonts/Supplemental/Arial.ttf', 0),
        ]
    elif sys.platform.startswith('win'):
        paths += [
            ('C:/Windows/Fonts/msyhbd.ttc' if bold else 'C:/Windows/Fonts/msyh.ttc', 0),
            ('C:/Windows/Fonts/arialbd.ttf' if bold else 'C:/Windows/Fonts/arial.ttf', 0),
        ]
    else:
        paths += [
            ('/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc' if bold
             else '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc', 0),
            ('/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc', 0),
            ('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf' if bold
             else '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', 0),
        ]
    for p, idx in paths:
        if not Path(p).is_file():
            continue
        try:
            return ImageFont.truetype(p, size, index=idx)
        except Exception:
            continue
    # Pillow >= 10.1 supports a sized default font; older versions only have the bitmap default.
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def top_color(spec, top_id):
    for i, n in enumerate(spec.get('layers', [])):
        if n.get('id') == top_id:
            return PALETTE[i % len(PALETTE)]
    return PALETTE[0]


def _box_annotations(spec):
    """list of dict(id, rect, color, depth, is_group, label) to draw."""
    out = []
    for n, depth, top in walk(spec.get('layers', [])):
        if n.get('id') == 'background':
            continue
        # background-plate covers everything; the actual background layer is skipped.
        out.append({
            'id': n['id'], 'rect': n['rect'], 'color': top_color(spec, top['id']),
            'depth': depth, 'is_group': n.get('type') == 'group', 'type': n.get('type'),
            'label': n['id'],
        })
    return out


def _open_reference(spec, root: Path):
    ref = spec.get('reference')
    relfile = ref.get('file') if isinstance(ref, dict) else None
    if not isinstance(relfile, str) or not relfile:
        relfile = 'reference/reference.jpg'
    p = root / relfile
    if not p.is_file():
        raise ArtkitError(f'找不到参考图 {p}（spec.reference.file）')
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('ignore', Image.DecompressionBombWarning)
            with Image.open(p) as im:
                if im.width * im.height > MAX_ANALYSIS_PIXELS:
                    raise ArtkitError(
                        f'参考图过大（{im.width}x{im.height}，超过 {MAX_ANALYSIS_PIXELS} 像素）；'
                        '请先缩小参考图'
                    )
                return im.convert('RGBA')
    except ArtkitError:
        raise
    except Exception as exc:
        raise ArtkitError(f'参考图打不开 {p}: {exc}') from exc


def _plan_annotation_crops(spec, refdir: Path):
    """Validate annotationCrops up front and return (target, x, y, w, h, scale) tuples."""
    crops = spec.get('annotationCrops')
    if not crops:
        return []
    if not isinstance(crops, list):
        raise ArtkitError('annotationCrops 必须是数组')
    refdir_resolved = refdir.resolve()
    plan = []
    for i, c in enumerate(crops):
        if not isinstance(c, dict):
            raise ArtkitError(f'annotationCrops[{i}] 必须是对象')
        name = c.get('name')
        if not isinstance(name, str) or not name:
            raise ArtkitError(f'annotationCrops[{i}] 缺 name')
        if Path(name).is_absolute():
            raise ArtkitError(f'annotationCrops[{i}] name 必须是 reference/ 内的相对路径: {name!r}')
        r = c.get('rect')
        if not (isinstance(r, list) and len(r) == 4 and all(_is_number(v) for v in r)):
            raise ArtkitError(f'annotationCrops[{i}] ({name}) 的 rect 必须是 [x,y,w,h]')
        x, y, w, h = r
        if w <= 0 or h <= 0:
            raise ArtkitError(f'annotationCrops[{i}] ({name}) 的 rect 宽高必须 > 0')
        try:
            sc = float(c.get('scale', 1.5))
        except (TypeError, ValueError):
            raise ArtkitError(f'annotationCrops[{i}] ({name}) 的 scale 必须是数字') from None
        if not math.isfinite(sc) or sc <= 0:
            raise ArtkitError(f'annotationCrops[{i}] ({name}) 的 scale 必须 > 0')
        target = refdir / name
        try:
            target.resolve().relative_to(refdir_resolved)
        except ValueError:
            raise ArtkitError(
                f'annotationCrops[{i}] name 不能跳出 reference/: {name!r}'
            ) from None
        plan.append((target, x, y, w, h, sc))
    return plan


def draw_annotated(spec, root: Path):
    refdir = root / 'reference'
    crops_plan = _plan_annotation_crops(spec, refdir)
    ref = _open_reference(spec, root)
    W, H = ref.size
    try:
        refdir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise ArtkitError(f'无法创建输出目录 {refdir}: {exc}') from exc
    overlay = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    f_label = _font(17)
    for a in _box_annotations(spec):
        x, y, w, h = a['rect']
        col = a['color']
        # rgb tuple
        cc = tuple(int(col[i:i + 2], 16) for i in (1, 3, 5))
        alpha = 130 if a['is_group'] else 230
        width = 2 if a['is_group'] else 3
        if a['is_group']:
            # dashed outline for groups
            dash = 10
            for xx in range(int(x), int(x + w), dash * 2):
                d.line([(xx, y), (min(xx + dash, x + w), y)], fill=cc + (alpha,), width=width)
                d.line([(xx, y + h), (min(xx + dash, x + w), y + h)], fill=cc + (alpha,), width=width)
            for yy in range(int(y), int(y + h), dash * 2):
                d.line([(x, yy), (x, min(yy + dash, y + h))], fill=cc + (alpha,), width=width)
                d.line([(x + w, yy), (x + w, min(yy + dash, y + h))], fill=cc + (alpha,), width=width)
        else:
            d.rectangle([x, y, x + w, y + h], outline=cc + (alpha,), width=width)
        # 标注只给叶子节点打短标签（全 id 太长会互相压住）；group 只画虚线框。
        if a['is_group']:
            continue
        txt = a['id'].split('.')[-1] if '.' in a['id'] else a['id']
        try:
            bb = d.textbbox((0, 0), txt, font=f_label)
            tw, th = bb[2] - bb[0], bb[3] - bb[1]
        except Exception:
            tw, th = len(txt) * 10, 17
        tx, ty = x, y - th - 6
        if ty < 2:
            ty = y + 2
        tx = max(2, min(W - tw - 8, tx))
        pad = 3
        d.rectangle([tx - pad, ty - pad, tx + tw + pad, ty + th + pad], fill=(10, 10, 14, 220))
        d.rectangle([tx - pad, ty - pad, tx + tw + pad, ty + th + pad], outline=cc + (255,), width=1)
        d.text((tx, ty), txt, font=f_label, fill=(240, 242, 248, 255))
    out = Image.alpha_composite(ref, overlay).convert('RGB')
    try:
        out.save(refdir / 'annotated.png', optimize=True)
    except OSError as exc:
        raise ArtkitError(f'无法写入 {refdir / "annotated.png"}: {exc}') from exc

    # detail crops: spec.annotationCrops = [{name, rect:[x,y,w,h], scale}]
    for target, x, y, w, h, sc in crops_plan:
        crop = out.crop((int(x), int(y), int(x + w), int(y + h)))
        if abs(sc - 1.0) > 1e-6:
            crop = crop.resize((max(1, int(crop.width * sc)), max(1, int(crop.height * sc))))
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            crop.save(target, optimize=True)
        except OSError as exc:
            raise ArtkitError(f'无法写入 {target}: {exc}') from exc

    # grid
    g = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(g)
    fgrid = _font(18)
    for gx in range(0, W + 1, 100):
        gd.line([(gx, 0), (gx, H)], fill=(90, 220, 255, 55), width=1)
        if gx % 200 == 0:
            gd.rectangle([gx + 2, 106, gx + 54, 130], fill=(0, 0, 0, 170))
            gd.text((gx + 4, 108), str(gx), font=fgrid, fill=(160, 235, 255, 255))
    for gy in range(0, H + 1, 100):
        gd.line([(0, gy), (W, gy)], fill=(90, 220, 255, 55), width=1)
        if gy % 200 == 0:
            gd.rectangle([2, gy + 2, 62, gy + 26], fill=(0, 0, 0, 170))
            gd.text((4, gy + 4), str(gy), font=fgrid, fill=(160, 235, 255, 255))
    try:
        Image.alpha_composite(ref, g).convert('RGB').save(refdir / 'grid.png', optimize=True)
    except OSError as exc:
        raise ArtkitError(f'无法写入 {refdir / "grid.png"}: {exc}') from exc


# --------------------------------------------------------------------------- preview
PREVIEW_TEMPLATE = r'''<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__ · artkit 预览</title>
<style>
:root{--bg:#0d0f14;--panel:#151922;--line:#293040;--fg:#e9ecf3;--muted:#8e98ad;--accent:#ffd166;}
*{box-sizing:border-box}
html,body{margin:0;padding:0;background:var(--bg);color:var(--fg);font:13.5px/1.55 -apple-system,BlinkMacSystemFont,"PingFang SC","Hiragino Sans GB","Microsoft YaHei",sans-serif;}
a{color:var(--accent)}
header{position:sticky;top:0;z-index:50;padding:12px 20px;background:rgba(13,15,20,.94);border-bottom:1px solid var(--line);backdrop-filter:blur(10px);}
header h1{margin:0;font-size:17px;font-weight:650;display:flex;gap:10px;align-items:baseline;flex-wrap:wrap}
header h1 small{font-weight:400;color:var(--muted);font-size:12px}
.badges{display:flex;gap:6px;flex-wrap:wrap;margin-top:5px}
.badge{font-size:11px;border:1px solid var(--line);border-radius:99px;padding:1px 8px;color:var(--muted)}
.badge.warn{color:#ffd166;border-color:#6b5a2a;background:#2a2413}
main{display:grid;grid-template-columns:300px minmax(0,1fr) minmax(0,1fr);gap:16px;padding:16px 20px 40px;align-items:start;}
@media(max-width:1180px){main{grid-template-columns:1fr;}}
aside{position:sticky;top:80px;max-height:calc(100vh - 100px);overflow:auto;display:flex;flex-direction:column;gap:10px}
@media(max-width:1180px){aside{position:static;max-height:none}}
.card{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:10px}
.card h2{font-size:12px;letter-spacing:.06em;text-transform:uppercase;color:var(--muted);margin:0 0 6px;font-weight:600}
.row{display:flex;align-items:center;gap:6px;width:100%;text-align:left;background:none;border:0;color:var(--fg);font:inherit;padding:2px 4px;border-radius:5px;cursor:pointer;line-height:1.5}
.row:hover{background:#1e2533}
.row.active{background:#2a3348;box-shadow:inset 2px 0 0 var(--accent)}
.row .dot{width:7px;height:7px;border-radius:50%;flex:0 0 7px}
.row .nid{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:11.5px}
.row .t{font-size:10px;color:var(--muted);margin-left:auto}
.views{display:grid;grid-template-columns:1fr 1fr;gap:14px}
@media(max-width:700px){.views{grid-template-columns:1fr}}
.pane{min-width:0}
.pane h2{font-size:12px;color:var(--muted);margin:2px 0 7px;font-weight:600;letter-spacing:.04em;display:flex;gap:8px;align-items:center}
.pane h2 span{font-weight:400}
.stage{position:relative;width:100%;max-width:470px;margin:0 auto;background:#000;border-radius:8px;overflow:hidden;box-shadow:0 8px 32px rgba(0,0,0,.45);}
.stage > img{display:block;width:100%;height:auto;user-select:none;-webkit-user-drag:none;}
#boxes{position:absolute;inset:0;}
.box{position:absolute;border:1.4px solid var(--c,#fff);border-radius:2px;pointer-events:auto;cursor:pointer;background:transparent;}
.box.group{border-style:dashed;opacity:.75;pointer-events:none}
.box.bg{display:none}
.box.active{outline:2px solid #fff;outline-offset:1px;background:rgba(255,209,102,.16);z-index:9;opacity:1;}
.box .tag{display:none;position:absolute;left:-1px;top:-1px;transform:translateY(-100%);background:#050608;color:#fff;border:1px solid var(--c);padding:0 4px;font:10px/1.5 ui-monospace,Menlo,monospace;white-space:nowrap;border-radius:3px;}
.box:hover .tag,.box.active .tag{display:block}
#rebuilt{display:block;width:100%;height:auto;background:#000;border-radius:8px;max-width:470px;margin:0 auto;box-shadow:0 8px 32px rgba(0,0,0,.45);}
.toolbar{display:flex;gap:12px;flex-wrap:wrap;margin-top:8px;color:var(--muted);font-size:12px;align-items:center}
.toolbar label{display:flex;gap:5px;align-items:center;cursor:pointer}
#detail{white-space:pre-wrap;word-break:break-word;font:11px/1.55 ui-monospace,SFMono-Regular,Menlo,monospace;margin:0;max-height:280px;overflow:auto;color:#cfd6e6}
.issue{border-top:1px solid var(--line);padding:6px 0;font-size:12px}
.issue:first-child{border-top:0}
.issue .id{color:var(--accent);font-family:ui-monospace,Menlo,monospace;font-size:11px}
.issue .sev{font-size:10px;border-radius:4px;padding:0 4px;margin-left:4px;border:1px solid #555}
.issue.high .sev{color:#ff8a7a;border-color:#7a3a34}
.issue .detail{color:var(--muted);margin-top:2px}
details summary{cursor:pointer;color:var(--accent);font-size:12px}
footer{color:var(--muted);font-size:11px;padding:0 20px 20px}
kbd{background:#222;border:1px solid #444;border-radius:3px;padding:0 4px;font-size:11px}
</style>
</head>
<body>
<header>
  <h1>__TITLE__ <small>artkit 规格预览</small></h1>
  <div class="badges">
    <span class="badge">__W__ × __H__ ref px</span>
    __SIZEBADGES__
    <span class="badge">__NNODES__ 个节点</span>
    <span class="badge">__NASSETS__ 个素材</span>
    <span class="badge warn">__NISSUES__ 条待确认</span>
  </div>
</header>
<main>
  <aside>
    <div class="card">
      <h2>节点（点一行 / 点框查看）</h2>
      <div id="list"></div>
    </div>
    <div class="card">
      <h2>选中节点 · spec 原文</h2>
      <pre id="detail">点右侧或上面任一节点。</pre>
    </div>
    <div class="card">
      <details id="issues" open>
        <summary>⚠ 待确认（__NISSUES__）</summary>
        <div id="issueList"></div>
      </details>
    </div>
  </aside>
  <section class="pane">
    <h2>参考图 <span>+ 标注框</span></h2>
    <div class="stage" id="stage">
      <img id="refimg" src="__REFFILE__" alt="reference">
      <div id="boxes"></div>
    </div>
    <div class="toolbar">
      <label><input type="checkbox" id="chkBoxes" checked> 标注框</label>
      <label><input type="checkbox" id="chkGroups"> 分组虚线框</label>
      <span>参考图=__W__×__H__</span>
    </div>
  </section>
  <section class="pane">
    <h2>按 spec 重建 <span>（示意：字体是系统替代，可能和参考略有差异）</span></h2>
    <canvas id="rebuilt" width="__W__" height="__H__"></canvas>
    <div class="toolbar"><span id="rebuildState">加载中…</span></div>
  </section>
</main>
<footer>spec.json 是唯一真源；<a href="spec.json">打开 spec.json</a> · <a href="README.md">README.md</a> · <a href="reference/annotated.png">annotated.png</a> · <a href="reference/grid.png">grid.png</a>。<br>本页由 artkit build 生成；改 spec.json 后重跑即可。</footer>
<script id="specData" type="application/json">__SPEC_JSON__</script>
<script>
(function(){
'use strict';
const SPEC = JSON.parse(document.getElementById('specData').textContent);
const PALETTE = __PALETTE__;
const LAYERS = Array.isArray(SPEC.layers) ? SPEC.layers : [];
const ASSETS = (SPEC.assets && typeof SPEC.assets === 'object' && !Array.isArray(SPEC.assets)) ? SPEC.assets : {};
const TYPO = (SPEC.typography && typeof SPEC.typography === 'object') ? SPEC.typography : {};
const ISSUES = Array.isArray(SPEC.openIssues) ? SPEC.openIssues : [];
function assetUrl(file){
  return String(file||'').replace(/\\/g,'/').split('/').map(encodeURIComponent).join('/');
}
const byId = new Map();
const flat = [];
const topIndex = new Map(LAYERS.map((n,i)=>[n.id,i]));
(function walk(nodes, depth, topId){
  for (const n of nodes){
    const t = depth===0 ? n.id : topId;
    byId.set(n.id, n);
    flat.push({node:n, depth, topId:t, color:PALETTE[topIndex.get(t)%PALETTE.length]});
    if (n.children) walk(n.children, depth+1, t);
  }
})(LAYERS, 0, null);

const listEl = document.getElementById('list');
const boxesEl = document.getElementById('boxes');
const detailEl = document.getElementById('detail');
let activeId = null;

function pctX(v){return (v/SPEC.coordinateSystem.width*100)+'%';}
function pctY(v){return (v/SPEC.coordinateSystem.height*100)+'%';}

for (const f of flat){
  const n=f.node;
  if (n.id === 'background') continue;
  const b=document.createElement('div');
  b.className='box'+(n.type==='group'?' group':'');
  b.dataset.id=n.id;
  b.style.left=pctX(n.rect[0]); b.style.top=pctY(n.rect[1]);
  b.style.width=pctX(n.rect[2]); b.style.height=pctY(n.rect[3]);
  b.style.setProperty('--c', f.color);
  const tg=document.createElement('span'); tg.className='tag'; tg.textContent=n.id; b.appendChild(tg);
  b.addEventListener('mouseenter',()=>{ if(activeId) {} });
  b.addEventListener('click',(e)=>{ e.stopPropagation(); select(n.id); });
  boxesEl.appendChild(b);

  const row=document.createElement('button'); row.className='row'; row.dataset.id=n.id;
  row.style.paddingLeft=(4+f.depth*13)+'px';
  const dot=document.createElement('span'); dot.className='dot'; dot.style.background=f.color;
  const nid=document.createElement('span'); nid.className='nid'; nid.textContent=n.id;
  const tt=document.createElement('span'); tt.className='t'; tt.textContent=n.type;
  row.append(dot,nid,tt);
  row.addEventListener('click',()=>select(n.id));
  listEl.appendChild(row);
}

function select(id){
  activeId=id;
  document.querySelectorAll('.box').forEach(b=>b.classList.toggle('active', b.dataset.id===id));
  document.querySelectorAll('.row').forEach(r=>r.classList.toggle('active', r.dataset.id===id));
  const n=byId.get(id);
  detailEl.textContent=JSON.stringify(n,null,2);
  document.getElementById('detail').scrollTop=0;
  const r=document.querySelector('.row[data-id="'+CSS.escape(id)+'"]');
  if(r) r.scrollIntoView({block:'nearest'});
}
document.getElementById('chkBoxes').addEventListener('change',(e)=>{ boxesEl.style.display=e.target.checked?'':'none'; });
document.getElementById('chkGroups').addEventListener('change',(e)=>{
  document.querySelectorAll('.box.group').forEach(b=>{ b.style.display=e.target.checked?'':'none'; });
});
// hide group boxes by default
document.querySelectorAll('.box.group').forEach(b=>b.style.display='none');

// issues
const issueList=document.getElementById('issueList');
for (const it of ISSUES){
  if (!it || typeof it !== 'object') continue;
  const d=document.createElement('div'); d.className='issue '+(it.severity||'');
  d.innerHTML='<div><span class="id">'+escapeHtml(it.id||'')+'</span><span class="sev">'+escapeHtml(it.severity||'')+'</span> '+escapeHtml(it.topic||'')+'</div>'
            + '<div class="detail">'+escapeHtml(it.detail||'')+'</div>'
            + '<div class="detail">→ '+escapeHtml(it.suggestion||'')+'</div>';
  issueList.appendChild(d);
}
function escapeHtml(s){return String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));}

// ---------------- rebuild canvas from spec ----------------
const cv=document.getElementById('rebuilt');
const ctx=cv.getContext('2d');
const cache=new Map();
const imgs=new Map();
function loadAsset(id){
  if (cache.has(id)) return cache.get(id);
  const a=ASSETS[id]||{};
  const p=new Promise((res,rej)=>{ const im=new Image(); im.onload=()=>{ imgs.set(id,im); res(im); }; im.onerror=()=>rej(new Error('图片加载失败: '+a.file)); im.src=assetUrl(a.file); });
  cache.set(id,p); return p;
}
function rr(x,y,w,h,r){
  r=Math.max(0,Math.min(r,w/2,h/2));
  ctx.beginPath();
  ctx.moveTo(x+r,y); ctx.arcTo(x+w,y,x+w,y+h,r); ctx.arcTo(x+w,y+h,x,y+h,r);
  ctx.arcTo(x,y+h,x,y,r); ctx.arcTo(x,y,x+w,y,r); ctx.closePath();
}
function fontString(ts){
  const fam = ts.fontFamily ? ('"'+ts.fontFamily+'", ') : '';
  return (ts.fontWeight||700)+' '+(ts.fontSize||40)+'px '+fam+'"PingFang SC","Hiragino Sans GB","Microsoft YaHei","Noto Sans CJK SC",sans-serif';
}
function paintText(n){
  const ts=TYPO[n.textStyle]||{};
  ctx.save();
  ctx.font=fontString(ts);
  ctx.textBaseline='alphabetic';
  ctx.textAlign=n.align||'left';
  ctx.fillStyle=ts.color||'#000';
  const x = (n.align==='center') ? n.rect[0]+n.rect[2]/2 : (n.align==='right' ? n.rect[0]+n.rect[2] : n.rect[0]);
  /* text.rect 是含描边的墨迹外框；有描边时基线要少半个描边宽。 */
  const halfStroke = ts.strokeColor ? (ts.strokeWidth||0)/2 : 0;
  const mm = ctx.measureText(n.text);
  const asc = mm.actualBoundingBoxAscent, desc = mm.actualBoundingBoxDescent;
  const y = (typeof asc === 'number' && typeof desc === 'number')
      ? n.rect[1]+n.rect[3]/2 + (asc-desc)/2
      : n.rect[1]+n.rect[3]-halfStroke;
  if (ts.strokeColor){ ctx.lineWidth=ts.strokeWidth||4; ctx.strokeStyle=ts.strokeColor; ctx.lineJoin='round'; ctx.strokeText(n.text,x,y); }
  ctx.fillText(n.text,x,y);
  ctx.restore();
}
function paintNode(n){
  if (n.opacity != null){ ctx.save(); ctx.globalAlpha = n.opacity; }
  if (n.type==='group'){ for (const ch of (n.children||[])) paintNode(ch); }
  else {
    const [x,y,w,h]=n.rect;
    if (n.type==='image'){
      const im=imgs.get(n.asset); if(im) ctx.drawImage(im, x,y,w,h);
    } else if (n.type==='shape'){
      const sw=(n.stroke&&n.stroke.width)||0;
      const rad=Math.max(0,(n.radius||0)-sw/2);
      rr(x+sw/2, y+sw/2, w-sw, h-sw, rad);
      if (n.fill){ ctx.fillStyle=n.fill; ctx.fill(); }
      if (n.stroke){ ctx.lineWidth=sw; ctx.strokeStyle=n.stroke.color; ctx.stroke(); }
    } else if (n.type==='text'){ paintText(n); }
  }
  if (n.opacity != null) ctx.restore();
}
function isFontAsset(a){ return /\.(ttf|otf|woff2?)$/i.test(a.file||''); }
async function drawRebuild(){
  const state=document.getElementById('rebuildState');
  try{
    for (const id of Object.keys(ASSETS)){
      const a=ASSETS[id];
      if (isFontAsset(a)){
        const ff=new FontFace(a.fontFamily||id, 'url('+JSON.stringify(assetUrl(a.file))+')');
        await ff.load(); document.fonts.add(ff);
      }
    }
    await document.fonts.ready;
    await Promise.all(Object.keys(ASSETS).filter(id=>!isFontAsset(ASSETS[id])).map(loadAsset));
    ctx.clearRect(0,0,cv.width,cv.height);
    ctx.fillStyle='#000'; ctx.fillRect(0,0,cv.width,cv.height);
    if (SPEC.previewBackdrop && SPEC.previewBackdrop.asset){
      const bi = imgs.get(SPEC.previewBackdrop.asset);
      if (bi){ const br = SPEC.previewBackdrop.rect || [0,0,cv.width,cv.height]; ctx.drawImage(bi, br[0],br[1],br[2],br[3]); }
    }
    for (const n of LAYERS) paintNode(n);
    state.textContent='重建完成（版式/颜色按 spec；字形用系统字体近似）';
    document.body.dataset.rebuilt='1';
  }catch(e){ state.textContent='重建失败: '+e.message; console.error(e); }
}
drawRebuild();
})();
</script>
</body>
</html>
'''

_PLACEHOLDER_RE = re.compile(r'__([A-Z][A-Z0-9_]*)__')


def _size_badges(spec) -> str:
    cs = spec.get('coordinateSystem') or {}
    if not isinstance(cs, dict):
        cs = {}
    bits = []
    logical = cs.get('logicalSize')
    if (isinstance(logical, dict)
            and _is_number(logical.get('width')) and _is_number(logical.get('height'))):
        unit = str(logical.get('unit') or 'pt').split('/')[0].strip() or 'pt'
        text = f"{_fmt_num(logical['width'])} × {_fmt_num(logical['height'])} {unit}"
        if _is_number(cs.get('dpr')):
            text += f" @{_fmt_num(cs['dpr'])}x"
        bits.append(f'<span class="badge">{html_lib.escape(text)}</span>')
    elif _is_number(cs.get('dpr')):
        bits.append(f'<span class="badge">dpr {html_lib.escape(_fmt_num(cs["dpr"]))}</span>')
    return ''.join(bits)


def build_preview(spec, root: Path):
    cs = spec.get('coordinateSystem') or {}
    if not isinstance(cs, dict):
        cs = {}
    W, H = cs.get('width'), cs.get('height')
    if not _is_number(W) or not _is_number(H):
        raise ArtkitError('spec.coordinateSystem.width/height 缺失或不是数字，无法生成预览')
    layers = spec.get('layers')
    layers = layers if isinstance(layers, list) else []
    assets = spec.get('assets')
    assets = assets if isinstance(assets, dict) else {}
    issues = spec.get('openIssues')
    issue_count = len(issues) if isinstance(issues, list) else 0
    ref = spec.get('reference')
    ref_file = ref.get('file') if isinstance(ref, dict) else None
    if not isinstance(ref_file, str) or not ref_file:
        ref_file = 'reference/reference.jpg'
    ref_url = url_quote(ref_file.replace('\\', '/'), safe='/')
    title = spec.get('title') or spec.get('id') or 'spec'
    spec_json = json.dumps(spec, ensure_ascii=False)
    # Safe inside <script>: keep JSON valid while preventing HTML/script parsing surprises.
    spec_json = spec_json.replace('&', '\\u0026').replace('<', '\\u003c').replace('>', '\\u003e')
    repl = {
        'TITLE': html_lib.escape(str(title)),
        'W': _fmt_num(W),
        'H': _fmt_num(H),
        'NNODES': str(len(list(walk(layers)))),
        'NASSETS': str(len(assets)),
        'NISSUES': str(issue_count),
        'PALETTE': json.dumps(PALETTE, ensure_ascii=False),
        'SPEC_JSON': spec_json,
        'SIZEBADGES': _size_badges(spec),
        'REFFILE': html_lib.escape(ref_url, quote=True),
    }
    html = _PLACEHOLDER_RE.sub(lambda m: repl.get(m.group(1), m.group(0)), PREVIEW_TEMPLATE)
    out = root / 'preview.html'
    try:
        out.write_text(html, encoding='utf-8')
    except OSError as exc:
        raise ArtkitError(f'无法写入 {out}: {exc}') from exc
    return len(html)


def cmd_build(args):
    root = Path(args.folder).expanduser().resolve()
    spec = load_spec(root)
    errors, _warnings, _n_nodes, _n_assets = check_spec(spec, root)
    if errors:
        print(
            f'build: spec 校验未通过（{len(errors)} errors）；先运行 check 并修到 PASS：',
            file=sys.stderr,
        )
        for error in errors[:20]:
            print('  ERROR:', error, file=sys.stderr)
        if len(errors) > 20:
            print(f'  ... 还有 {len(errors) - 20} 条，运行 check 查看全部', file=sys.stderr)
        return 1
    draw_annotated(spec, root)
    n = build_preview(spec, root)
    crops = spec.get('annotationCrops')
    extra = ','.join(c['name'] for c in crops) if isinstance(crops, list) and crops else ''
    print('built reference/annotated.png' + (',' + extra if extra else '') + ', reference/grid.png, preview.html (%d bytes)' % n)
    return 0


# --------------------------------------------------------------------------- main
def main(argv=None):
    ap = argparse.ArgumentParser(
        prog='artkit.py',
        description='artkit — 把 AI 美术素材 / 参考图整理成可校验、可重建的规格包（schema: artkit-spec/1）。',
        epilog=(
            '依赖: Python 3.10+、Pillow、numpy（不需要 cv2）。\n'
            'spec.json 是唯一真源；build 会先校验不变量，有 ERROR 时不写文件。\n\n'
            '退出码: 0 成功 · 1 check FAIL / build 被拒 / normalize 失败 · 2 参数、目录或 spec 错误\n\n'
            '示例:\n'
            '  python3 artkit.py inspect ./art --json /tmp/inventory.json\n'
            '  python3 artkit.py normalize ./raw.png ./spec/assets/name.png\n'
            '  python3 artkit.py check ./spec\n'
            '  python3 artkit.py build ./spec'
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument('--version', action='version', version=f'%(prog)s {__version__}')
    sub = ap.add_subparsers(dest='cmd', required=True, metavar='<command>')
    fmt = argparse.RawDescriptionHelpFormatter
    p = sub.add_parser(
        'inspect', help='清点素材文件夹（只读）',
        description='只读清点文件夹：真实格式、尺寸、模式、alpha 包围盒/主色、sha256。'
                    '非图片文件记录 error 而不中断；隐藏文件会跳过。',
        formatter_class=fmt,
    )
    p.add_argument('folder', help='素材文件夹')
    p.add_argument('--json', metavar='FILE', help='另存清点结果为 JSON（父目录自动创建）')
    p = sub.add_parser(
        'normalize', help='规范一个带 alpha 的素材并裁边',
        description='alpha < low → 0，alpha >= high → 255，裁掉透明边，存为 RGBA 图片，'
                    '并打印包含 sourceSize / trim / size / sha256 的 JSON 记录。',
        formatter_class=fmt,
    )
    p.add_argument('src', help='输入图片')
    p.add_argument('dst', help='输出 RGBA PNG（父目录自动创建）')
    p.add_argument('--alpha-low', type=int, default=16, metavar='N',
                   help='alpha < N 置 0（默认 16）')
    p.add_argument('--alpha-high', type=int, default=250, metavar='N',
                   help='alpha >= N 置 255（默认 250）')
    p = sub.add_parser(
        'build', help='校验后重生成标注图、网格图和离线预览',
        description='读取 <folder>/spec.json，先做与 check 相同的不变量校验；'
                    '通过后写 reference/annotated.png、annotationCrops 局部图、'
                    'reference/grid.png 和 preview.html。',
        formatter_class=fmt,
    )
    p.add_argument('folder', help='规格包文件夹（含 spec.json）')
    p = sub.add_parser(
        'check', help='校验 spec.json / assets',
        description='校验 coordinateSystem、assets 文件/size/sha、inputs、reference、'
                    '节点 rect/id/type/引用等不变量；warning 不导致失败。',
        formatter_class=fmt,
    )
    p.add_argument('folder', help='规格包文件夹（含 spec.json）')
    args = ap.parse_args(argv)
    try:
        if args.cmd == 'inspect':
            return cmd_inspect(args)
        if args.cmd == 'normalize':
            return cmd_normalize(args)
        if args.cmd == 'build':
            return cmd_build(args)
        if args.cmd == 'check':
            return cmd_check(args)
    except ArtkitError as exc:
        print(f'error: {exc}', file=sys.stderr)
        return 2
    except BrokenPipeError:
        return 0
    return 0


if __name__ == '__main__':
    sys.exit(main())
