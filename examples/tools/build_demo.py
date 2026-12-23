#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""build_demo.py — 生成 artkit 的 100% 合成/原创示例「猫爪骰子铺 paw-dice」。

产出（全部在 examples/** 内，可整目录重跑覆盖）：
  examples/paw-dice-source/raw/*.raw.png   带透明留白的原始切图（自绘）
  examples/paw-dice-source/reference.jpg   合成整屏参考图 1170×2532
  examples/paw-dice-spec/                  完整 artkit 规格包（assets/source/reference/spec.json/README/preview…）
  examples/screenshots/                    给 README 用的真截图（reference / annotated / preview / rebuilt）
  examples/README.md                       示例总说明

用法：
  python3 examples/tools/build_demo.py                 # 全量重建（含浏览器截图）
  python3 examples/tools/build_demo.py --skip-screenshots

依赖：Pillow（必需）；Google Chrome + playwright（仅截图用，缺了会明确提示并跳过）。
字体：只使用本机系统字体（macOS: Hiragino Sans GB / Arial Rounded MT Bold）把文字栅格化进合成图，
      不复制、不打包任何字体文件。字体缺失时回退到其它系统字体，几何/字号不变，墨迹会略变。
"""
from __future__ import annotations

import argparse
import base64
import functools
import hashlib
import json
import math
import shutil
import subprocess
import sys
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

ROOT = Path(__file__).resolve().parents[2]          # repo root
EXAMPLES = ROOT / "examples"
SLUG = "paw-dice"
SRC_DIR = EXAMPLES / f"{SLUG}-source"
RAW_DIR = SRC_DIR / "raw"
SPEC_DIR = EXAMPLES / f"{SLUG}-spec"
ASSETS_DIR = SPEC_DIR / "assets"
REF_DIR = SPEC_DIR / "reference"
SHOT_DIR = EXAMPLES / "screenshots"
ARTKIT = ROOT / "skill" / "scripts" / "artkit.py"

W, H = 1170, 2532
CX = 585
MARGIN = 72
TODAY = "2026-12-24"

# --------------------------------------------------------------------------- palette
INK = "#2A1745"
INK_DEEP = "#150C2B"
BG_BASE = "#211744"
STAGE = "#2E2263"
STAGE_EDGE = "#4C3AA3"
CHIP_FILL = "#3B2C82"
CHIP_EDGE = "#6A56C9"
COIN_PILL = "#35276F"
CREAM = "#FFF3D9"
GOLD = "#FFC53D"
GOLD_LIGHT = "#FFE27A"
CORAL = "#FF6B57"
MINT = "#37D7B4"
LAVENDER = "#CBB8F2"

# System fonts only rasterized into synthetic images; never copied into the repo.
FONT_CANDIDATES = {
    "cjk_bold": [("/System/Library/Fonts/Hiragino Sans GB.ttc", 2),
                 ("/System/Library/Fonts/STHeiti Medium.ttc", 1),
                 ("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", 2)],
    "cjk_reg": [("/System/Library/Fonts/Hiragino Sans GB.ttc", 0),
                ("/System/Library/Fonts/STHeiti Light.ttc", 1),
                ("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", 2)],
    "round": [("/System/Library/Fonts/Supplemental/Arial Rounded Bold.ttf", 0),
              ("/System/Library/Fonts/Supplemental/Arial Bold.ttf", 0),
              ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 0)],
}
_FONT_FILES: dict[str, tuple[str, int]] = {}


def font_file(key: str):
    if key not in _FONT_FILES:
        for path, idx in FONT_CANDIDATES[key]:
            if Path(path).exists():
                _FONT_FILES[key] = (path, idx)
                break
    return _FONT_FILES.get(key)


def get_font(key: str, size: int):
    ff = font_file(key)
    if ff is None:
        try:
            return ImageFont.load_default(size=size)
        except Exception:
            return ImageFont.load_default()
    path, idx = ff
    try:
        return ImageFont.truetype(path, max(1, int(round(size))), index=idx)
    except Exception:
        return ImageFont.truetype(path, max(1, int(round(size))))


def text_layer(text: str, font_key: str, size: float, fill: str, stroke: int = 0, stroke_fill: str | None = None):
    """Render one line of text on a transparent layer and crop to its exact ink bbox.
    Returns RGBA image; its size is the ink bbox (incl. stroke if any)."""
    size_i = max(1, int(round(size)))
    font = get_font(font_key, size_i)
    cw = int(size_i * (len(text) + 5) * 1.7) + stroke * 4 + 32
    ch = int(size_i * 3.4) + stroke * 4 + 32
    tmp = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    d = ImageDraw.Draw(tmp)
    d.text((cw // 5, ch // 5), text, font=font, fill=fill, stroke_width=stroke, stroke_fill=stroke_fill or fill)
    bb = tmp.split()[3].getbbox()
    if bb is None:
        raise RuntimeError(f"text rendered empty: {text!r}")
    return tmp.crop(bb)


def paste_center(base: Image.Image, layer: Image.Image, cx: float, cy: float):
    w, h = layer.size
    dx = int(round(cx - w / 2))
    dy = int(round(cy - h / 2))
    base.alpha_composite(layer, (dx, dy))
    return [dx, dy, w, h]


# --------------------------------------------------------------------------- tiny supersampled vector helper
def vgrad(w: int, h: int, top: str, bottom: str):
    g = Image.linear_gradient("L").resize((max(1, w), max(1, h)), Image.BILINEAR)
    return ImageOps.colorize(g, black=top, white=bottom)


class Art:
    """Draw on a transparent artboard (w×h) at s× supersampling, then downsample to 1×."""

    def __init__(self, w: int, h: int, pad: int = 48, s: int = 3):
        self.w, self.h, self.pad, self.s = w, h, pad, s
        self.W, self.H = (w + 2 * pad) * s, (h + 2 * pad) * s
        self.im = Image.new("RGBA", (self.W, self.H), (0, 0, 0, 0))
        self.d = ImageDraw.Draw(self.im)

    def _box(self, box):
        s, p = self.s, self.pad
        return [int(round((box[0] + p) * s)), int(round((box[1] + p) * s)),
                int(round((box[2] + p) * s)), int(round((box[3] + p) * s))]

    def _pts(self, pts):
        s, p = self.s, self.pad
        return [(int(round((x + p) * s)), int(round((y + p) * s))) for x, y in pts]

    def rrect(self, box, radius, fill=None, outline=None, width=0):
        self.d.rounded_rectangle(self._box(box), radius=int(round(radius * self.s)),
                                 fill=fill, outline=outline, width=int(round(width * self.s)))

    def ellipse(self, box, fill=None, outline=None, width=0):
        self.d.ellipse(self._box(box), fill=fill, outline=outline, width=int(round(width * self.s)))

    def poly(self, pts, fill=None, outline=None, width=0):
        p = self._pts(pts)
        if fill:
            self.d.polygon(p, fill=fill)
        if outline and width:
            self.d.line(p + [p[0]], fill=outline, width=int(round(width * self.s)), joint="curve")

    def gradient_rrect(self, box, radius, top, bottom, outline=None, width=0):
        b = self._box(box)
        x0, y0 = max(0, b[0]), max(0, b[1])
        x1, y1 = min(self.W - 1, b[2]), min(self.H - 1, b[3])
        w, h = x1 - x0 + 1, y1 - y0 + 1
        mask = Image.new("L", (w, h), 0)
        ImageDraw.Draw(mask).rounded_rectangle([b[0] - x0, b[1] - y0, b[2] - x0, b[3] - y0],
                                               radius=int(round(radius * self.s)), fill=255)
        self.im.paste(vgrad(w, h, top, bottom).convert("RGBA"), (x0, y0), mask)
        if outline and width:
            self.d.rounded_rectangle(b, radius=int(round(radius * self.s)), outline=outline,
                                     width=int(round(width * self.s)))

    def gradient_poly(self, pts, top, bottom, outline=None, width=0):
        p = self._pts(pts)
        xs = [q[0] for q in p]
        ys = [q[1] for q in p]
        x0, y0 = max(0, min(xs) - 1), max(0, min(ys) - 1)
        x1, y1 = min(self.W, max(xs) + 2), min(self.H, max(ys) + 2)
        w, h = x1 - x0, y1 - y0
        mask = Image.new("L", (w, h), 0)
        ImageDraw.Draw(mask).polygon([(x - x0, y - y0) for x, y in p], fill=255)
        self.im.paste(vgrad(w, h, top, bottom).convert("RGBA"), (x0, y0), mask)
        if outline and width:
            self.d.line(p + [p[0]], fill=outline, width=int(round(width * self.s)), joint="curve")

    def overlay_rrect(self, box, radius, fill):
        layer = Image.new("RGBA", self.im.size, (0, 0, 0, 0))
        ImageDraw.Draw(layer).rounded_rectangle(self._box(box), radius=int(round(radius * self.s)), fill=fill)
        self.im.alpha_composite(layer)

    def overlay_ellipse(self, box, fill):
        layer = Image.new("RGBA", self.im.size, (0, 0, 0, 0))
        ImageDraw.Draw(layer).ellipse(self._box(box), fill=fill)
        self.im.alpha_composite(layer)

    def overlay_arc(self, box, start, end, fill, width):
        layer = Image.new("RGBA", self.im.size, (0, 0, 0, 0))
        ImageDraw.Draw(layer).arc(self._box(box), start=start, end=end, fill=fill, width=int(round(width * self.s)))
        self.im.alpha_composite(layer)

    def finish(self, path: Path):
        out = self.im.resize((self.w + 2 * self.pad, self.h + 2 * self.pad), Image.LANCZOS)
        path.parent.mkdir(parents=True, exist_ok=True)
        out.save(path, optimize=True)
        return path


def star_pts(cx, cy, r_out, r_in=None, n=5, rot=-90):
    r_in = r_out * 0.42 if r_in is None else r_in
    return [(cx + (r_out if i % 2 == 0 else r_in) * math.cos(math.radians(rot + i * 180 / n)),
             cy + (r_out if i % 2 == 0 else r_in) * math.sin(math.radians(rot + i * 180 / n)))
            for i in range(2 * n)]


def sparkle_pts(cx, cy, r, inner=0.26):
    pts = []
    for i in range(8):
        rr = r if i % 2 == 0 else r * inner
        ang = math.radians(-90 + i * 45)
        pts.append((cx + rr * math.cos(ang), cy + rr * math.sin(ang)))
    return pts


def draw_sparkle(a: Art, cx, cy, r, fill, outline=None, width=0):
    a.poly(sparkle_pts(cx, cy, r), fill=fill, outline=outline, width=width)


def draw_dot(a: Art, cx, cy, r, fill):
    a.ellipse((cx - r, cy - r, cx + r, cy + r), fill=fill)


def draw_paw(a: Art, cx, cy, r, fill):
    """Cute 4-toe paw print, roughly bounded by (±0.82r, −0.77r .. +0.70r)."""
    a.ellipse((cx - 0.52 * r, cy - 0.14 * r, cx + 0.52 * r, cy + 0.70 * r), fill=fill)
    for dx, dy in ((-0.62, -0.10), (-0.24, -0.52), (0.24, -0.52), (0.62, -0.10)):
        ox, oy = cx + dx * r, cy + dy * r
        a.ellipse((ox - 0.20 * r, oy - 0.25 * r, ox + 0.20 * r, oy + 0.25 * r), fill=fill)


def art_text_center(a: Art, layer: Image.Image, cx: float, cy: float):
    w, h = layer.size
    dx = int(round((cx + a.pad) * a.s - w / 2))
    dy = int(round((cy + a.pad) * a.s - h / 2))
    a.im.alpha_composite(layer, (dx, dy))


# --------------------------------------------------------------------------- raw asset drawings (all original)
RAW_PAD = {"title-plaque": 40, "card-base": 48, "button-primary": 48, "coin-paw": 44, "die-tuna": 48}
# artboard facts reused for optical placement
DIE_ART_CENTER = (220.0, 229.0)       # cube (top+front+right, w/o ground shadow) center on the 440×440 artboard
DIE_ART_CUBE_X = (45.0, 395.0)
BTN_BODY_CENTER = (440.0, 118.0)       # button body center on the 920×280 artboard
CARD_BODY_CENTER = (400.0, 520.0)      # body center on the 840×1100 artboard


def raw_coin(path: Path):
    a = Art(92, 92, pad=RAW_PAD["coin-paw"], s=4)
    a.gradient_rrect((0, 0, 92, 92), 46, "#FFE886", "#FFB629", outline=INK, width=7)
    a.rrect((11, 11, 81, 81), 35, outline="#E08A12", width=3)
    a.overlay_arc((12, 12, 80, 80), 198, 250, (255, 255, 255, 170), 4)
    a.overlay_ellipse((20, 14, 40, 24), (255, 255, 255, 150))
    draw_paw(a, 46, 50, 27, "#8A4A12")
    return a.finish(path)


def raw_title(path: Path):
    a = Art(1000, 320, pad=RAW_PAD["title-plaque"], s=3)
    # sparkles peeking around the banner (behind it)
    draw_sparkle(a, 52, 36, 26, "#FFE27A", INK, 5)
    draw_sparkle(a, 952, 38, 22, "#FFE27A", INK, 5)
    draw_dot(a, 190, 30, 6, MINT)
    draw_dot(a, 806, 28, 6, "#FF8FB8")
    draw_dot(a, 980, 98, 5, "#5AC8FA")
    draw_sparkle(a, 68, 268, 15, "#FFE27A", INK, 4)
    draw_sparkle(a, 934, 270, 15, "#FFE27A", INK, 4)
    draw_dot(a, 116, 288, 5, MINT)
    draw_dot(a, 886, 290, 5, "#FF8FB8")

    # hard shadow + coral gradient banner
    a.rrect((36, 68, 988, 254), 60, fill=INK_DEEP)
    a.gradient_rrect((24, 52, 976, 238), 60, "#FF8E6E", "#FF564D", outline=INK, width=14)
    a.overlay_rrect((60, 70, 940, 82), 6, (255, 226, 198, 135))
    a.rrect((44, 74, 956, 218), 44, outline="#FFBFA0", width=4)

    # side medallions
    for mcx in (92, 908):
        a.ellipse((mcx - 42, 145 - 42, mcx + 42, 145 + 42), fill=CREAM, outline=INK, width=9)
        draw_paw(a, mcx, 147, 24.5, "#FF5A4D")

    # baked Chinese title with dark berry drop shadow
    title = "猫爪骰子铺"
    sh = text_layer(title, "cjk_bold", 132 * a.s, "#7C1E3D", stroke=int(14 * a.s), stroke_fill="#7C1E3D")
    art_text_center(a, sh, 500 + 8, 143 + 10)
    main = text_layer(title, "cjk_bold", 132 * a.s, "#FFF6DC", stroke=int(14 * a.s), stroke_fill=INK)
    art_text_center(a, main, 500, 143)

    # subtitle pill straddling the bottom edge
    a.rrect((308, 232, 708, 302), 35, fill=INK_DEEP)
    a.rrect((300, 222, 700, 292), 35, fill="#2B1A52", outline=INK, width=8)
    draw_sparkle(a, 332, 257, 8, "#FFD766")
    draw_sparkle(a, 668, 257, 8, "#FFD766")
    sub = text_layer("MEOW DICE SHOP", "round", 34 * a.s, "#FFD766")
    art_text_center(a, sub, 500, 257)
    return a.finish(path)


def raw_card(path: Path):
    a = Art(840, 1100, pad=RAW_PAD["card-base"], s=3)
    # hard shadow + outer frame
    a.rrect((12, 16, 812, 1056), 92, fill=INK_DEEP)
    a.gradient_rrect((0, 0, 800, 1040), 92, "#FF8E6E", "#F25470", outline=INK, width=14)
    # inner cream panel
    a.rrect((30, 30, 770, 1010), 64, fill="#FFF5DF", outline=INK, width=10)

    # art window (mint → sky)
    a.gradient_rrect((58, 58, 742, 618), 46, "#C9F4E7", "#8FD4F6", outline=INK, width=10)
    # clouds inside the window (flat vector)
    for box in ((88, 560, 144, 602), (118, 542, 174, 600), (150, 562, 202, 602)):
        a.ellipse(box, fill="#F2FBFF")
    for box in ((636, 94, 678, 124), (660, 82, 700, 124), (682, 96, 716, 124)):
        a.ellipse(box, fill="#F2FBFF")
    # sparkles & dots
    for sx, sy, sr, col in ((118, 126, 22, "#EAFAF3"), (688, 176, 14, "#EAFAF3"),
                            (664, 556, 18, "#EAFAF3"), (146, 500, 12, "#EAFAF3")):
        draw_sparkle(a, sx, sy, sr, col)
    for dcx, dcy, dr, col in ((104, 220, 6, "#FFD45E"), (700, 300, 5, "#FF8A76"),
                              (116, 438, 5, "#37D7B4"), (626, 92, 5, "#B6A7F5")):
        draw_dot(a, dcx, dcy, dr, col)

    # name plate (empty: card name is a separate text node)
    a.rrect((96, 652, 704, 768), 58, fill="#FFE1A6", outline=INK, width=8)
    a.overlay_rrect((126, 664, 674, 674), 5, (255, 255, 255, 110))

    # three baked stars under the description
    for scx in (306, 400, 494):
        a.poly(star_pts(scx, 922, 38, 17), fill="#FFC83D", outline=INK, width=9)
        a.poly(star_pts(scx, 922, 21, 9.5), fill="#FFE27A")
    return a.finish(path)


def raw_die(path: Path):
    a = Art(440, 440, pad=RAW_PAD["die-tuna"], s=3)
    # soft ground shadow (semi-transparent, composited over the artwork)
    a.overlay_ellipse((72, 372, 388, 432), (21, 12, 43, 62))
    a.overlay_ellipse((128, 388, 360, 428), (21, 12, 43, 76))
    # top face & right face
    a.gradient_poly([(52, 150), (330, 150), (388, 66), (110, 66)], "#FFE886", "#FFC53D", outline=INK, width=14)
    a.gradient_poly([(330, 150), (388, 66), (388, 308), (330, 392)], "#FF8A5C", "#E9505C", outline=INK, width=14)
    # front face
    a.gradient_rrect((52, 150, 330, 392), 62, "#FFFDF4", "#FFE7C2", outline=INK, width=14)
    # top face dots
    for dcx, dcy, dr in ((170, 114, 5.5), (222, 105, 5.5), (274, 96, 5.5)):
        draw_dot(a, dcx, dcy, dr, "#FFF8E0")
    # three coral pips on the front (diagonal "3")
    for pcx, pcy in ((132, 224), (191, 271), (250, 318)):
        a.ellipse((pcx - 27, pcy - 27, pcx + 27, pcy + 27), fill="#FF5B50", outline=INK, width=9)
        a.overlay_ellipse((pcx - 15, pcy - 17, pcx - 3, pcy - 5), (255, 255, 255, 170))
    return a.finish(path)


def raw_button(path: Path):
    a = Art(920, 280, pad=RAW_PAD["button-primary"], s=3)
    a.rrect((10, 14, 890, 250), 118, fill=INK_DEEP)
    a.gradient_rrect((0, 0, 880, 236), 118, "#FFE06A", "#FFB52D", outline=INK, width=14)
    a.rrect((24, 24, 856, 212), 94, outline="#F29A22", width=4)
    a.overlay_rrect((70, 28, 810, 58), 15, (255, 248, 205, 145))
    # pale sparkles baked at both ends
    draw_sparkle(a, 112, 112, 26, "#FFF8DC")
    draw_dot(a, 148, 146, 7, "#FFF8DC")
    draw_sparkle(a, 768, 118, 22, "#FFF8DC")
    draw_dot(a, 734, 82, 6, "#FFF8DC")
    return a.finish(path)


RAW_BUILDERS = {
    "title-plaque": raw_title,
    "card-base": raw_card,
    "button-primary": raw_button,
    "coin-paw": raw_coin,
    "die-tuna": raw_die,
}


# --------------------------------------------------------------------------- artkit CLI helpers
def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run_artkit(*args, check=True):
    cmd = [sys.executable, str(ARTKIT), *args]
    proc = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True)
    if check and proc.returncode != 0:
        raise RuntimeError(f"artkit {' '.join(args)} failed ({proc.returncode}):\n{proc.stdout}\n{proc.stderr}")
    return proc


# --------------------------------------------------------------------------- text style / copy definitions
TEXT_SPECS = {
    "hud.level.label": dict(text="第 3 关", style="levelLabel", center=(233, 148)),
    "hud.coin.value": dict(text="1,280", style="coinValue", center=(1004, 148)),
    "card.name": dict(text="金枪鱼骰", style="cardName", center=(585, 1400)),
    "card.desc": dict(text="掷出 3 个猫爪，奖励翻倍！", style="cardDesc", center=(585, 1518)),
    "promo": dict(text="首掷半价 · 只到今天打烊", style="promoLine", center=(585, 1832)),
    "cta.label": dict(text="开 掷！", style="buttonLabel", center=None),  # computed from button body
    "footer.hint": dict(text="轻轻一点，掷出今天的幸运骰", style="footerHint", center=(585, 2242)),
}

STYLE_DEFS = {
    "levelLabel": dict(font="cjk_bold", size=52, weight=800, family="Hiragino Sans GB", color="#FFE7B0",
                       note="关卡标签（示例文案）。落在左上胶囊内，按胶囊中心对齐；实际替换成「第 12 关」等更宽文案时保持中心对齐。"),
    "coinValue": dict(font="round", size=58, weight=400, family="Arial Rounded MT Bold", color="#FFF3D9",
                      note="爪币余额（示例数值 1,280，动态）。Arial Rounded MT Bold 本身是粗体单字重，登记 400 防止浏览器伪加粗；数字带千分位逗号，换成更多位时向左扩展、保持右侧 20px 内边距。"),
    "cardName": dict(font="cjk_bold", size=96, weight=900, family="Hiragino Sans GB", color=INK,
                     note="卡牌名（示例文案「金枪鱼骰」）。压在 card-base 已烘焙的米金名牌底板上，按名牌中心居中。"),
    "cardDesc": dict(font="cjk_bold", size=46, weight=700, family="Hiragino Sans GB", color="#6B4E86",
                     note="卡牌效果说明（示例文案，可改）。居中于卡面，位于名牌与三颗烘焙星之间。"),
    "promoLine": dict(font="cjk_bold", size=46, weight=700, family="Hiragino Sans GB", color="#FFD766",
                      note="活动提示（示例文案，可改）。居中于卡框与主按钮之间。"),
    "buttonLabel": dict(font="cjk_bold", size=116, weight=900, family="Hiragino Sans GB", color=INK,
                        note="主按钮文案「开 掷！」（含两个半角空格，示例文案）。居中于按钮「本体」矩形（不含右下硬投影），不是 cta.bg.rect 的几何中心。"),
    "footerHint": dict(font="cjk_reg", size=40, weight=400, family="Hiragino Sans GB", color=LAVENDER,
                       note="底部小字提示（示例文案）。较细字重（Hiragino Sans GB W3）；与粗体混排时按墨迹中心校准。"),
}


def ink_rect_for(key, center):
    spec = TEXT_SPECS[key]
    st = STYLE_DEFS[spec["style"]]
    layer = text_layer(spec["text"], st["font"], st["size"], st["color"])
    w, h = layer.size
    dx = int(round(center[0] - w / 2))
    dy = int(round(center[1] - h / 2))
    return [dx, dy, w, h], layer


# --------------------------------------------------------------------------- main build steps
def stage_and_normalize():
    SPEC_DIR.mkdir(parents=True, exist_ok=True)
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    REF_DIR.mkdir(parents=True, exist_ok=True)
    (SPEC_DIR / "source" / "raw").mkdir(parents=True, exist_ok=True)

    raw_paths = {}
    for name, builder in RAW_BUILDERS.items():
        raw_paths[name] = builder(RAW_DIR / f"{name}.raw.png")

    # inspect (read-only inventory, saved as report in the source folder)
    proc = run_artkit("inspect", str(RAW_DIR), "--json", str(SRC_DIR / "inspect-report.json"))
    print("[inspect]", proc.stdout.strip().splitlines()[:2])

    norms = {}
    for name in RAW_BUILDERS:
        raw = raw_paths[name]
        dst = ASSETS_DIR / f"{name}.png"
        proc = run_artkit("normalize", str(raw), str(dst))
        rec = json.loads(proc.stdout)
        rec["rawName"] = raw.name
        rec["sourceSha256"] = sha256(raw)
        # public repo hygiene: never persist absolute host paths in the committed report
        rec["source"] = f"examples/{SLUG}-source/raw/{raw.name}"
        rec["output"] = f"examples/{SLUG}-spec/assets/{dst.name}"
        norms[name] = rec
        print(f"[normalize] {name}: raw {rec['sourceSize']} -> {rec['size']}  trim={rec['trim']}")
    (SRC_DIR / "normalize-report.json").write_text(json.dumps(norms, ensure_ascii=False, indent=2), encoding="utf-8")
    return raw_paths, norms


def compose_reference(norms):
    """Draw the synthetic 1170×2532 reference using shapes + normalized assets + text."""
    A = Image.open(ASSETS_DIR / "title-plaque.png").convert("RGBA")
    B = Image.open(ASSETS_DIR / "card-base.png").convert("RGBA")
    C = Image.open(ASSETS_DIR / "button-primary.png").convert("RGBA")
    D = Image.open(ASSETS_DIR / "coin-paw.png").convert("RGBA")
    E = Image.open(ASSETS_DIR / "die-tuna.png").convert("RGBA")

    # ---- resolved layout
    # normalize trims transparent padding (and may add ±1 px of AA); art_origin() maps
    # artboard (0,0) -> coordinates inside the normalized PNG so focal points land where intended.
    def art_origin(name):
        pad = RAW_PAD[name]
        tx, ty = norms[name]["trim"][:2]
        return pad - tx, pad - ty

    # title: coral banner (artboard x 24..976, center 500) centered on x=585, banner top at y=348
    tw, th = A.size
    t_ox, t_oy = art_origin("title-plaque")
    TITLE_BANNER_CENTER = (500.0, 145.0)
    t_art_x = CX - TITLE_BANNER_CENTER[0]
    t_art_y = 348 - 52
    title_rect = [int(round(t_art_x - t_ox)), int(round(t_art_y - t_oy)), tw, th]

    # card: body 800×1040 at x=185 (center 585), y=690
    cw, ch = B.size
    c_ox, c_oy = art_origin("card-base")
    CARD_BODY = [185, 690, 800, 1040]
    card_rect = [int(round(CARD_BODY[0] - c_ox)), int(round(CARD_BODY[1] - c_oy)), cw, ch]

    # die: put artboard point DIE_ART_CENTER at global (585, 1024)
    d_ox, d_oy = art_origin("die-tuna")
    ew, eh = E.size
    die_rect = [int(round(CX - (d_ox + DIE_ART_CENTER[0]))),
                int(round(1024 - (d_oy + DIE_ART_CENTER[1]))), ew, eh]

    # button: reference displays it at 900×236 (deliberately different from natural ratio -> ISSUE-02)
    bw, bh = C.size
    b_ox, b_oy = art_origin("button-primary")
    BTN_W, BTN_H = 900, 236
    btn_body_norm = (b_ox + BTN_BODY_CENTER[0], b_oy + BTN_BODY_CENTER[1])
    btn_rect = [int(round(CX - btn_body_norm[0] / bw * BTN_W)),
                int(round(1892 - b_oy / bh * BTN_H)), BTN_W, BTN_H]
    btn_body_center = (btn_rect[0] + btn_body_norm[0] / bw * btn_rect[2],
                       btn_rect[1] + btn_body_norm[1] / bh * btn_rect[3])
    TEXT_SPECS["cta.label"]["center"] = (btn_body_center[0], btn_body_center[1] - 1.0)

    # ---- shapes at 3× supersampling
    s = 3
    bg = Image.new("RGBA", (W * s, H * s), (0, 0, 0, 0))
    d = ImageDraw.Draw(bg)

    def box(rect):
        x, y, w, h = rect
        return [round(x * s), round(y * s), round((x + w) * s), round((y + h) * s)]

    def rrect(rect, radius, fill=None, outline=None, width=0):
        d.rounded_rectangle(box(rect), radius=round(radius * s), fill=fill, outline=outline, width=round(width * s))

    BG_STAGE = [72, 214, 1026, 2144]
    CONFETTI = [
        ("confetti.01", 44, 330, 26, GOLD),
        ("confetti.02", 1104, 300, 34, CORAL),
        ("confetti.03", 1118, 420, 12, MINT),
        ("confetti.04", 38, 690, 16, MINT),
        ("confetti.05", 1112, 760, 22, GOLD),
        ("confetti.06", 46, 1100, 30, "#8D7BE0"),
        ("confetti.07", 1120, 1420, 16, CORAL),
        ("confetti.08", 40, 1680, 22, GOLD),
        ("confetti.09", 1114, 1900, 28, MINT),
        ("confetti.10", 52, 2190, 16, CORAL),
        ("confetti.11", 1104, 2280, 22, GOLD),
        ("confetti.12", 140, 2488, 12, "#8D7BE0"),
        ("confetti.13", 1030, 2470, 16, CORAL),
        ("confetti.14", 1010, 2502, 8, MINT),
    ]
    LEVEL_RECT = [72, 96, 322, 104]
    COIN_PILL_RECT = [812, 96, 286, 104]
    COIN_ICON_RECT = [COIN_PILL_RECT[0] + 8, COIN_PILL_RECT[1] + (COIN_PILL_RECT[3] - D.size[1]) // 2, D.size[0], D.size[1]]
    TEXT_SPECS["hud.coin.value"]["center"] = (
        round((COIN_ICON_RECT[0] + COIN_ICON_RECT[2] + COIN_PILL_RECT[0] + COIN_PILL_RECT[2]) / 2), 148)
    STEP_RECTS = [("footer.step.1", [527, 2318, 56, 14], 7, GOLD),
                  ("footer.step.2", [599, 2318, 14, 14], 7, "#7E6BC4"),
                  ("footer.step.3", [629, 2318, 14, 14], 7, "#7E6BC4")]

    # scene.base
    d.rectangle([0, 0, W * s - 1, H * s - 1], fill=BG_BASE)
    # scene.stage
    rrect(BG_STAGE, 120, fill=STAGE, outline=STAGE_EDGE, width=6)
    # scene.confetti
    for _nid, x, y, dia, col in CONFETTI:
        rrect([x, y, dia, dia], dia / 2, fill=col)
    # hud plates
    rrect(LEVEL_RECT, 52, fill=CHIP_FILL, outline=CHIP_EDGE, width=5)
    rrect(COIN_PILL_RECT, 52, fill=COIN_PILL, outline=CHIP_EDGE, width=5)
    # footer step pips
    for _nid, r, rad, col in STEP_RECTS:
        rrect(r, rad, fill=col)

    canvas = bg.resize((W, H), Image.LANCZOS).convert("RGBA")

    # ---- leaf layers in paint order
    text_rects = {}
    for nid in ("hud.level.label", "hud.coin.value"):
        rect, layer = ink_rect_for(nid, TEXT_SPECS[nid]["center"])
        canvas.alpha_composite(layer, (rect[0], rect[1]))
        text_rects[nid] = rect
    canvas.alpha_composite(D, (COIN_ICON_RECT[0], COIN_ICON_RECT[1]))
    canvas.alpha_composite(A, (title_rect[0], title_rect[1]))
    canvas.alpha_composite(B, (card_rect[0], card_rect[1]))
    canvas.alpha_composite(E, (die_rect[0], die_rect[1]))
    for nid in ("card.name", "card.desc", "promo"):
        rect, layer = ink_rect_for(nid, TEXT_SPECS[nid]["center"])
        canvas.alpha_composite(layer, (rect[0], rect[1]))
        text_rects[nid] = rect
    cta_img = C.resize((btn_rect[2], btn_rect[3]), Image.LANCZOS) if C.size != (btn_rect[2], btn_rect[3]) else C
    canvas.alpha_composite(cta_img, (btn_rect[0], btn_rect[1]))
    rect, layer = ink_rect_for("cta.label", TEXT_SPECS["cta.label"]["center"])
    canvas.alpha_composite(layer, (rect[0], rect[1]))
    text_rects["cta.label"] = rect
    rect, layer = ink_rect_for("footer.hint", TEXT_SPECS["footer.hint"]["center"])
    canvas.alpha_composite(layer, (rect[0], rect[1]))
    text_rects["footer.hint"] = rect

    ref_rgb = canvas.convert("RGB")
    src_ref = SRC_DIR / "reference.jpg"
    ref_rgb.save(src_ref, "JPEG", quality=92, subsampling=0, optimize=True, progressive=True)

    # copies into the spec package
    (SPEC_DIR / "source").mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src_ref, SPEC_DIR / "reference" / "reference.jpg")
    shutil.copyfile(src_ref, SPEC_DIR / "source" / "reference.jpg")
    for raw in sorted(RAW_DIR.glob("*.raw.png")):
        shutil.copyfile(raw, SPEC_DIR / "source" / "raw" / raw.name)

    resolved = {
        "title_rect": title_rect, "card_rect": card_rect, "die_rect": die_rect, "btn_rect": btn_rect,
        "btn_body_center": btn_body_center, "coin_icon_rect": COIN_ICON_RECT, "level_rect": LEVEL_RECT,
        "coin_pill_rect": COIN_PILL_RECT, "stage_rect": BG_STAGE, "step_rects": STEP_RECTS,
        "confetti": CONFETTI, "text_rects": text_rects, "card_body": CARD_BODY,
        "focal": {
            "title_banner_center": [CX, 348 + (TITLE_BANNER_CENTER[1] - 52)],
            "card_body_center": [CX, CARD_BODY[1] + CARD_BODY[3] / 2],
            "cta_body_center": [round(btn_body_center[0], 2), round(btn_body_center[1], 2)],
        },
        "btn_natural_rect": [int(round(CX - btn_body_norm[0])), int(round(1892 - b_oy)), bw, bh],
        "btn_natural_body_center": [CX, 1892 + BTN_BODY_CENTER[1]],
    }
    return resolved


def union_rect(rects):
    x0 = min(r[0] for r in rects)
    y0 = min(r[1] for r in rects)
    x1 = max(r[0] + r[2] for r in rects)
    y1 = max(r[1] + r[3] for r in rects)
    return [x0, y0, x1 - x0, y1 - y0]


def build_layers(res, norms):
    R = res["text_rects"]
    title, card, die, btn = res["title_rect"], res["card_rect"], res["die_rect"], res["btn_rect"]

    confetti_children = []
    for nid, x, y, dia, col in res["confetti"]:
        confetti_children.append({
            "id": nid, "type": "shape", "shape": "roundRect", "role": "confetti-dot",
            "rect": [x, y, dia, dia], "radius": dia / 2, "fill": col,
            "notes": "背景彩纸圆点（舞台外）；真实实装可删或按活动换色。",
        })
    confetti_union = union_rect([c["rect"] for c in confetti_children])

    level_rect = res["level_rect"]
    coin_pill = res["coin_pill_rect"]
    coin_icon = res["coin_icon_rect"]

    hud = {
        "id": "hud", "type": "group", "role": "top-hud",
        "rect": union_rect([level_rect, coin_pill]),
        "notes": "顶栏：左=关卡胶囊，右=爪币余额胶囊，同高 104、顶 y=96、中心线 y=148。",
        "children": [
            {"id": "hud.level", "type": "group", "role": "level-chip", "rect": level_rect,
             "notes": "左上关卡胶囊（示例：第 3 关）。", "children": [
                 {"id": "hud.level.plate", "type": "shape", "shape": "roundRect", "role": "chip-bg",
                  "rect": level_rect, "radius": 52, "fill": CHIP_FILL,
                  "stroke": {"color": CHIP_EDGE, "width": 5, "align": "inside"},
                  "notes": "纯色圆角胶囊，无渐变；与右侧余额胶囊同高同圆角。"},
                 {"id": "hud.level.label", "type": "text", "role": "level-text", "text": TEXT_SPECS["hud.level.label"]["text"],
                  "rect": R["hud.level.label"], "textStyle": "levelLabel", "align": "center",
                  "rectSemantics": "ink-bbox (no stroke)", "notes": "示例关卡文案，动态；按胶囊中心居中。"},
             ]},
            {"id": "hud.coin", "type": "group", "role": "coin-pill", "rect": coin_pill,
             "notes": "右上爪币余额胶囊：左图标 + 右数字。", "children": [
                 {"id": "hud.coin.plate", "type": "shape", "shape": "roundRect", "role": "chip-bg",
                  "rect": coin_pill, "radius": 52, "fill": COIN_PILL,
                  "stroke": {"color": CHIP_EDGE, "width": 5, "align": "inside"},
                  "notes": f"纯色圆角胶囊；爪币图标与其左内边距 8px、上下各 {coin_icon[1] - coin_pill[1]}px（垂直居中）。"},
                 {"id": "hud.coin.icon", "type": "image", "role": "currency-icon", "asset": "coin-paw",
                  "rect": coin_icon, "notes": f"原创爪币图标（assets/coin-paw.png，{coin_icon[2]}×{coin_icon[3]} 按 1:1 贴入，无拉伸）。"},
                 {"id": "hud.coin.value", "type": "text", "role": "balance", "text": TEXT_SPECS["hud.coin.value"]["text"],
                  "rect": R["hud.coin.value"], "textStyle": "coinValue", "align": "center",
                  "rectSemantics": "ink-bbox (no stroke)",
                  "notes": "示例余额 1,280（动态数据，带千分位逗号）；在图标右侧剩余区域居中。"},
             ]},
        ],
    }

    card_group = {
        "id": "card", "type": "group", "role": "featured-card",
        "rect": card, "notes": f"主推骰子卡：卡框 → 骰子贴纸 → 卡名/说明文字；三颗星已烘焙在卡框底部。本体（不含硬投影）x 185..985, y 690..1730；card.base rect 因右侧/底部硬投影与 1px AA 外延，中心比本体右移约 6px。",
        "children": [
            {"id": "card.base", "type": "image", "role": "card-frame", "asset": "card-base", "rect": card,
             "notes": "空卡框（含右下硬投影 +12/+16）：珊瑚渐变外框 + 米色内页 + 薄荷→天蓝画窗 + 空白米金名牌 + 3 颗烘焙金星。正文文字/骰子不在图里。"},
            {"id": "card.emblem", "type": "image", "role": "card-art", "asset": "die-tuna", "rect": die,
             "notes": "原创 3D 骰子贴纸（含地面软投影）；放在画窗内，主体中心比画窗几何中心高 4px（光学居中）。"},
            {"id": "card.name", "type": "text", "role": "card-title", "text": TEXT_SPECS["card.name"]["text"],
             "rect": R["card.name"], "textStyle": "cardName", "align": "center",
             "rectSemantics": "ink-bbox (no stroke)", "notes": "卡牌名（示例文案，可改）；落在烘焙名牌底板中心。"},
            {"id": "card.desc", "type": "text", "role": "card-desc", "text": TEXT_SPECS["card.desc"]["text"],
             "rect": R["card.desc"], "textStyle": "cardDesc", "align": "center",
             "rectSemantics": "ink-bbox (no stroke)", "notes": "效果说明（示例文案，可改）；位于名牌与三颗烘焙星之间。"},
        ],
    }

    step_children = []
    for nid, rect, rad, col in res["step_rects"]:
        step_children.append({"id": nid, "type": "shape", "shape": "roundRect", "role": "step-pip",
                              "rect": rect, "radius": rad, "fill": col,
                              "notes": "步骤点：当前页=金色长条(56×14)，其余=紫色圆点(14×14)；纯装饰，点击逻辑由页面实现。"})
    steps_rect = union_rect([c["rect"] for c in step_children])

    footer = {
        "id": "footer", "type": "group", "role": "footer",
        "rect": union_rect([R["footer.hint"], steps_rect]),
        "notes": "底部提示文案 + 三步教程步骤点（当前第 1 步）。",
        "children": [
            {"id": "footer.hint", "type": "text", "role": "hint", "text": TEXT_SPECS["footer.hint"]["text"],
             "rect": R["footer.hint"], "textStyle": "footerHint", "align": "center",
             "rectSemantics": "ink-bbox (no stroke)", "notes": "底部提示（示例文案）。"},
            {"id": "footer.steps", "type": "group", "role": "step-indicator", "rect": steps_rect,
             "notes": "三个步骤点，中心线 y=2325，整体居中 x=585。", "children": step_children},
        ],
    }

    layers = [
        {"id": "scene.base", "type": "shape", "shape": "roundRect", "role": "background",
         "rect": [0, 0, W, H], "radius": 0, "fill": BG_BASE,
         "notes": "全屏纯色底 #211744（无渐变、无位图、无 previewBackdrop，preview 可直接重画）。"},
        {"id": "scene.stage", "type": "shape", "shape": "roundRect", "role": "stage",
         "rect": res["stage_rect"], "radius": 120, "fill": STAGE,
         "stroke": {"color": STAGE_EDGE, "width": 6, "align": "inside"},
         "notes": "居中的大圆角舞台底板：x 72..1098（宽 1026），y 214..2358（高 2144），r=120，6px 内描边。"},
        {"id": "scene.confetti", "type": "group", "role": "confetti", "rect": confetti_union,
         "notes": "14 颗彩纸圆点，散布在舞台外的深色边栏（含底部 2 颗）；纯装饰。",
         "children": confetti_children},
        hud,
        {"id": "title", "type": "image", "role": "brand-title", "asset": "title-plaque", "rect": title,
         "notes": "原创标题牌：珊瑚横幅 + 米色字「猫爪骰子铺」+ 深紫副标胶囊「MEOW DICE SHOP」+ 两侧猫爪徽章/星光/硬投影。文字已烘焙进位图，不要另排标题字。1:1 贴入 rect（横幅本体中心 x=585；rect 因右侧/底部星光与投影外延，rect 中心偏右约 6px，不要直接居中 rect）。"},
        card_group,
        {"id": "promo", "type": "text", "role": "promo", "text": TEXT_SPECS["promo"]["text"],
         "rect": R["promo"], "textStyle": "promoLine", "align": "center",
         "rectSemantics": "ink-bbox (no stroke)", "notes": "活动提示（示例文案，可改）；卡框与按钮之间居中。"},
        {"id": "cta", "type": "group", "role": "primary-cta", "rect": btn,
         "notes": "主按钮：空按钮底 + 另画文字。显示框 900×236 与素材自然尺寸有比例差，见 ISSUE-02；cta.bg.rect 因右侧/底部投影外延，rect 中心偏右/下，不要用 rect 中心对齐文字。",
         "children": [
             {"id": "cta.bg", "type": "image", "role": "button-bg", "asset": "button-primary", "rect": btn,
              "notes": "空按钮底（亮金渐变胶囊 + 右下硬投影 + 两端烘焙星点/高光）；显示框 900×236 是参考图实测框，素材原始比例见 assets.button-primary 与 ISSUE-02。"},
             {"id": "cta.label", "type": "text", "role": "button-label", "text": TEXT_SPECS["cta.label"]["text"],
              "rect": R["cta.label"], "textStyle": "buttonLabel", "align": "center",
              "rectSemantics": "ink-bbox (no stroke)", "notes": "按钮文字「开 掷！」（示例文案）；居中于按钮本体，不含硬投影。"},
         ]},
        footer,
    ]
    return layers


def build_spec(res, norms, raw_paths, layers):
    """Assemble spec.json with as much measured data as possible."""
    text_rects = res["text_rects"]
    raw_sizes = {name: list(norms[name]["sourceSize"]) for name in norms}

    def asset_entry(name, aid, notes):
        rec = norms[name]
        raw_path = SPEC_DIR / "source" / "raw" / rec["rawName"]
        return {
            "file": f"assets/{aid}.png",
            "size": rec["size"],
            "sha256": rec["sha256"],
            "bytes": rec["bytes"],
            "kind": "provided-normalized",
            "source": f"source/raw/{rec['rawName']}",
            "sourceSha256": rec["sourceSha256"],
            "sourceSize": rec["sourceSize"],
            "trim": rec["trim"],
            "ops": [
                "raw: Pillow 原创绘制，3×–4× 超采样后 LANCZOS 下采样到 1×，带透明留白",
                "artkit normalize: alpha<16 → 0；alpha>=250 → 255；裁到非透明内容 bbox",
                "无重采样、无调色（归一化后与 raw 的非透明区域 1:1 对应）",
            ],
            "notes": notes,
        }

    t = res["title_rect"]
    card = res["card_rect"]
    die = res["die_rect"]
    btn = res["btn_rect"]
    bw, bh = norms["button-primary"]["size"]
    sx = btn[2] / bw
    sy = btn[3] / bh
    aspect_delta = ((btn[2] / btn[3]) / (bw / bh) - 1) * 100

    assets = {
        "title-plaque": asset_entry("title-plaque", "title-plaque",
            f"原创标题牌：珊瑚横幅 + 米色描边字「猫爪骰子铺」+ 深紫副标胶囊「MEOW DICE SHOP」+ 两侧猫爪徽章、四角星光、硬投影（+12/+16）。"
            f"标题/副标文字已烘焙，无字体依赖。归一化 {norms['title-plaque']['size'][0]}×{norms['title-plaque']['size'][1]}，"
            f"参考图按 1:1 贴入 rect [{'/'.join(str(v) for v in t)}]（横幅本体中心在 x=585；rect 中心因星光/投影外延偏右，见 layoutRelations.baked-shadow-centering）。"),
        "card-base": asset_entry("card-base", "card-base",
            f"原创空卡框：外框 800×1040（珊瑚渐变 + 14px 墨紫描边）+ 米色内页 + 薄荷→天蓝渐变画窗 + 云朵/星光 + 空白米金名牌底板(608×116) + 底部 3 颗金星；"
            f"含右下硬投影（+12/+16）后归一化为 {norms['card-base']['size'][0]}×{norms['card-base']['size'][1]}。"
            f"卡名/说明与骰子是分开的节点，不在本图里；1:1 贴入 rect [{'/'.join(str(v) for v in card)}]。"),
        "button-primary": asset_entry("button-primary", "button-primary",
            f"原创空主按钮底：亮金渐变胶囊（本体 880×236，r=118）+ 14px 墨紫描边 + 顶部高光 + 两端烘焙星点 + 右下硬投影（+10/+14）；无文字。"
            f"⚠ 参考图显示框 rect [{'/'.join(str(v) for v in btn)}] = {btn[2]}×{btn[3]}，素材归一化自然尺寸 {bw}×{bh}："
            f"横向 ×{sx:.3f}、纵向 ×{sy:.3f}，显示长宽比素材宽 {aspect_delta:.1f}%（参考图把按钮轻微压扁拉宽）。"
            f"要 1:1 复现参考图就按 rect 拉伸绘制；要保素材比例则用 {bw}×{bh} 居中并下移文字（见 ISSUE-02）。"),
        "coin-paw": asset_entry("coin-paw", "coin-paw",
            f"原创爪币图标：金色渐变圆币 + 7px 墨紫外描边 + 内圈 + 高光弧 + 深棕猫爪压印；归一化 {norms['coin-paw']['size'][0]}×{norms['coin-paw']['size'][1]}，"
            f"在 HUD 余额胶囊内 1:1 显示 rect [{'/'.join(str(v) for v in res['coin_icon_rect'])}]。"),
        "die-tuna": asset_entry("die-tuna", "die-tuna",
            f"原创 3D 骰子贴纸（卡面主视觉）：奶油色正面 + 金色顶面 + 珊瑚右侧面 + 三颗珊瑚色圆点 + 半透明地面软投影；无文字。"
            f"归一化 {norms['die-tuna']['size'][0]}×{norms['die-tuna']['size'][1]}，按 1:1 贴入卡面画窗 rect [{'/'.join(str(v) for v in die)}]"
            f"（骰子主体中心放在 (585, 1024)，比画窗几何中心高 4px，地面投影落在下方）。"),
    }

    inputs = [{
        "file": "source/reference.jpg", "kind": "synthetic-reference", "format": "JPEG",
        "size": [W, H], "sha256": sha256(SPEC_DIR / "source" / "reference.jpg"),
        "note": "由 examples/tools/build_demo.py 合成的整屏参考图（1170×2532，@3x，无设备黑边）；不是真实设备截图。",
    }]
    for name in RAW_BUILDERS:
        raw_spec = SPEC_DIR / "source" / "raw" / norms[name]["rawName"]
        inputs.append({
            "file": f"source/raw/{norms[name]['rawName']}", "kind": "synthetic-raw-cutout", "format": "PNG",
            "size": raw_sizes[name], "sha256": sha256(raw_spec),
            "note": f"原创 raw 素材（带透明留白 {RAW_PAD[name]}px/边）；经 normalize 得到 assets/{name}.png（trim={norms[name]['trim']}）。",
        })

    # typography
    typography = {
        "meta": {
            "fontFamily": "未随包分发字体。合成参考图用本机 macOS 系统字体栅格化：中文/符号 = Hiragino Sans GB（W6 对应 700–900，W3 对应 400）；数字 = Arial Rounded MT Bold（单字重粗体，登记 400）。",
            "fontSizeBasis": "fontSize 单位 = 参考图像素（ref px）；designFontSize = 720 宽设计坐标（ref px × 0.615385，保留 2 位小数）。",
            "inkRectDefinition": "text 节点的 rect = 参考图里这行字「有颜色墨迹」的外接框（本页文字均无描边；由 Pillow alpha 墨迹 bbox 实测），不是 CSS line box。",
            "fontsBundled": False,
            "note": "本包 assets 里没有任何字体文件。preview 在 macOS 上会命中同名字体，其它平台回退到 PingFang/微软雅黑/Noto 等，墨迹宽高可能差几 px。详见 ISSUE-01。",
        },
    }
    for key, st in STYLE_DEFS.items():
        typography[key] = {
            "fontSize": st["size"],
            "designFontSize": round(st["size"] * 0.615385, 2),
            "fontWeight": st["weight"],
            "fontFamily": st["family"],
            "color": st["color"],
            "lineHeight": None,
            "note": st["note"],
        }

    tokens = {
        "colors": {
            "background-base": {"hex": BG_BASE, "usage": "全屏底色（scene.base）"},
            "stage-fill": {"hex": STAGE, "usage": "圆角舞台底板（scene.stage）"},
            "stage-edge": {"hex": STAGE_EDGE, "usage": "舞台 6px 内描边"},
            "chip-fill": {"hex": CHIP_FILL, "usage": "左上关卡胶囊填充（hud.level.plate）"},
            "chip-coin-fill": {"hex": COIN_PILL, "usage": "右上余额胶囊填充（hud.coin.plate）"},
            "chip-edge": {"hex": CHIP_EDGE, "usage": "两枚胶囊 5px 内描边"},
            "ink": {"hex": INK, "usage": "墨紫描边/深色文字（卡名、按钮文字）；大部分描边烘焙在素材位图里", "bakedInAssets": True},
            "ink-deep": {"hex": INK_DEEP, "usage": "素材硬投影（卡框 +12/+16、按钮 +10/+14、标题牌 +12/+16）", "bakedInAssets": True},
            "cream": {"hex": CREAM, "usage": "标题字填充、猫爪徽章底（烘焙在标题牌位图）", "bakedInAssets": True},
            "gold": {"hex": GOLD, "usage": "金币/按钮/星星主色系（烘焙在素材）+ 当前步骤点 fill", "bakedInAssets": True},
            "coral": {"hex": CORAL, "usage": "标题牌横幅、骰子圆点、卡框渐变主色（烘焙在素材）", "bakedInAssets": True},
            "mint": {"hex": MINT, "usage": "画窗渐变、彩纸圆点", "bakedInAssets": True},
            "level-text": {"hex": "#FFE7B0", "usage": "关卡标签文字"},
            "coin-value": {"hex": "#FFF3D9", "usage": "余额数字"},
            "card-name": {"hex": INK, "usage": "卡名文字"},
            "card-desc": {"hex": "#6B4E86", "usage": "卡面说明文字"},
            "promo-text": {"hex": "#FFD766", "usage": "活动提示文字"},
            "button-label": {"hex": INK, "usage": "主按钮文字"},
            "footer-hint": {"hex": LAVENDER, "usage": "底部提示小字"},
            "step-active": {"hex": GOLD, "usage": "当前步骤点"},
            "step-idle": {"hex": "#7E6BC4", "usage": "未激活步骤点"},
            "confetti-gold": {"hex": GOLD, "usage": "彩纸"},
            "confetti-coral": {"hex": CORAL, "usage": "彩纸"},
            "confetti-mint": {"hex": MINT, "usage": "彩纸"},
            "confetti-violet": {"hex": "#8D7BE0", "usage": "彩纸"},
        },
        "radii": {
            "stage": 120, "hud-chip": 52, "step-pip": 7,
            "title-banner": {"value": 60, "note": "烘焙在 title-plaque 位图"},
            "title-pill": {"value": 35, "note": "烘焙在 title-plaque 位图"},
            "card-outer": {"value": 92, "note": "烘焙在 card-base 位图"},
            "card-inner": {"value": 64, "note": "烘焙在 card-base 位图"},
            "card-art-window": {"value": 46, "note": "烘焙在 card-base 位图"},
            "card-name-plate": {"value": 58, "note": "烘焙在 card-base 位图"},
            "button": {"value": 118, "note": "烘焙在 button-primary 位图（本体 236 高的一半）"},
        },
        "strokes": {
            "stage": {"width": 6, "color": STAGE_EDGE, "align": "inside"},
            "hud-chip": {"width": 5, "color": CHIP_EDGE, "align": "inside"},
            "asset-outline": {"width": "7–14 (ref px)", "color": INK, "note": "素材贴纸描边，烘焙在各自 PNG 内", "bakedInAssets": True},
        },
    }

    spec = {
        "schema": "artkit-spec/1",
        "id": SLUG,
        "title": "猫爪骰子铺 · 合成示例（paw-dice）",
        "description": "100% 合成/原创的竖屏 mini-game 整屏 UI：夜间市集里的骰子铺选卡开掷页（标题牌 + 主推骰子卡 + 爪币余额 + 主按钮）。1170×2532 ref px = 390×844pt @3x，无设备 chrome。",
        "createdAt": TODAY,
        "coordinateSystem": {
            "unit": "ref px",
            "width": W, "height": H,
            "rectFormat": "[x, y, w, h]；原点左上；单位=参考图像素",
            "dpr": 3,
            "logicalSize": {"width": 390, "height": 844, "unit": "pt/css px"},
            "design720": {"width": 720, "height": 1558.15, "factorFromReference": 0.615385},
            "contentArea": {"rect": [0, 0, W, H], "note": "整张合成参考图都是游戏画面，没有设备黑边/刘海/状态栏/Home 条；全屏可绘。"},
            "conversion": "pt = ref px ÷3；720 设计 = ref px ×0.615385；运行时 = ref px × 实际宽 / 1170。",
        },
        "tokens": tokens,
        "typography": typography,
        "inputs": inputs,
        "reference": {
            "file": "reference/reference.jpg", "format": "JPEG", "size": [W, H],
            "sha256": sha256(SPEC_DIR / "reference" / "reference.jpg"),
            "note": "合成参考图（同 source/reference.jpg）。所有坐标均为该图像素。",
        },
        "assets": assets,
        "layers": layers,
        "layoutRelations": [],
        "openIssues": [],
        "implementationNotes": [],
        "annotationCrops": [
            {"name": "annotated-detail.png", "rect": [60, 640, 1050, 1140], "scale": 1.0},
        ],
    }
    return spec


def add_relations_and_texts(spec, res, norms):
    """Fill layoutRelations / openIssues / implementationNotes using measured rects."""
    by_id = {}

    def walk(nodes):
        for n in nodes:
            by_id[n["id"]] = n
            walk(n.get("children", []))

    walk(spec["layers"])
    R = {k: v["rect"] for k, v in by_id.items()}

    def cx(r):
        return r[0] + r[2] / 2

    def cy(r):
        return r[1] + r[3] / 2

    def bottom(r):
        return r[1] + r[3]

    def right(r):
        return r[0] + r[2]

    def f(v, nd=1):
        return f"{v:.{nd}f}"

    card_body = res["card_body"]
    focal = res["focal"]
    btn_rect = R["cta.bg"]
    btn_body = focal["cta_body_center"]
    card_rect = R["card.base"]
    title_rect = R["title"]
    bw, bh = norms["button-primary"]["size"]
    coin_r, icon_r, val_r = R["hud.coin"], R["hud.coin.icon"], R["hud.coin.value"]

    # ---------------- centering on the canvas spine x = 585
    spine = {
        "title.banner": focal["title_banner_center"][0],
        "card.body": focal["card_body_center"][0],
        "card.name": cx(R["card.name"]),
        "card.desc": cx(R["card.desc"]),
        "promo": cx(R["promo"]),
        "cta.body": focal["cta_body_center"][0],
        "cta.label": cx(R["cta.label"]),
        "footer.hint": cx(R["footer.hint"]),
        "footer.steps": cx(R["footer.steps"]),
    }
    maxdev = max(abs(v - CX) for v in spine.values())
    rect_centers = {"title.rect": cx(title_rect), "card.base.rect": cx(card_rect), "cta.bg.rect": cx(btn_rect)}
    spec["layoutRelations"].append({
        "id": "center-spine", "kind": "alignment",
        "subject": list(spine.keys()), "target": "canvas",
        "measured": {"canvasCenterX": CX, "focalCenterX": {k: round(v, 1) for k, v in spine.items()},
                     "rectCenterX": {k: round(v, 1) for k, v in rect_centers.items()},
                     "maxAbsDeltaPx": round(maxdev, 1)},
        "statement": f"中轴 x=585：标题牌横幅本体、卡框本体（x 185..985）、卡名、说明、活动提示、主按钮本体、按钮文字、底部提示、步骤点组全部水平居中。"
                     f"实测本体/文字中心：标题横幅 {f(spine['title.banner'])}、卡框本体 {f(spine['card.body'])}、卡名 {f(spine['card.name'])}、说明 {f(spine['card.desc'])}、"
                     f"活动提示 {f(spine['promo'])}、主按钮本体 {f(spine['cta.body'])}、按钮文字 {f(spine['cta.label'])}、底部提示 {f(spine['footer.hint'])}、步骤点 {f(spine['footer.steps'])}；最大偏差 {f(maxdev)}px（整数落点舍入）。"
                     f"⚠ 三个大素材的 rect 含右下硬投影/AA 外延，rect 几何中心偏右：title={f(rect_centers['title.rect'])}、card.base={f(rect_centers['card.base.rect'])}、cta.bg={f(rect_centers['cta.bg.rect'])}；不要直接用 rect 居中。",
    })

    icon_inset_top = icon_r[1] - coin_r[1]
    icon_inset_bottom = bottom(coin_r) - bottom(icon_r)
    value_right_gap = right(coin_r) - right(val_r)
    value_left_gap = val_r[0] - right(icon_r)
    spec["layoutRelations"].append({
        "id": "hud-row", "kind": "alignment", "subject": ["hud.level", "hud.coin"], "target": "canvas",
        "measured": {
            "levelRect": R["hud.level"], "coinRect": coin_r,
            "topY": [R["hud.level"][1], coin_r[1]], "bottomY": [bottom(R["hud.level"]), bottom(coin_r)],
            "centerY": [cy(R["hud.level"]), cy(coin_r)],
            "leftMargin": R["hud.level"][0], "rightMargin": W - right(coin_r),
            "levelLabelRect": R["hud.level.label"], "levelLabelCenterX": cx(R["hud.level.label"]),
            "levelChipCenterX": cx(R["hud.level"]),
            "coinIconRect": icon_r, "coinIconInsetLeft": icon_r[0] - coin_r[0],
            "coinIconInsetTop": icon_inset_top, "coinIconInsetBottom": icon_inset_bottom,
            "coinValueRect": val_r, "coinValueCenterX": cx(val_r),
            "coinValueLeftGap": value_left_gap, "coinValueRightGap": value_right_gap,
        },
        "statement": f"顶栏一行：左关卡胶囊 {R['hud.level']}、右余额胶囊 {coin_r}，同高 {R['hud.level'][3]}、同顶 y={R['hud.level'][1]}、同底 y={bottom(R['hud.level'])}，中心线 y={f(cy(R['hud.level']))}；左右外边距均 {R['hud.level'][0]}px（{R['hud.level'][0]}）。"
                     f"关卡文字墨迹 {R['hud.level.label']}，中心 x={f(cx(R['hud.level.label']))}（胶囊中心 {f(cx(R['hud.level']))}）。"
                     f"爪币图标 {icon_r[2]}×{icon_r[3]} 1:1 放于胶囊左上偏移 ({icon_r[0] - coin_r[0]}, {icon_inset_top})、下留 {icon_inset_bottom}px；"
                     f"余额数字墨迹 {val_r} 中心 x={f(cx(val_r))}，左距图标 {f(value_left_gap)}px、右距胶囊边 {f(value_right_gap)}px。",
    })

    art_win = [card_body[0] + 58, card_body[1] + 58, 684, 560]
    plate = [card_body[0] + 96, card_body[1] + 652, 608, 116]
    stars_y = card_body[1] + 922
    stars_x = [card_body[0] + 306, card_body[0] + 400, card_body[0] + 494]
    die = R["card.emblem"]
    spec["layoutRelations"].append({
        "id": "card-internals", "kind": "alignment", "subject": ["card.base", "card.emblem", "card.name", "card.desc"], "target": "card",
        "measured": {
            "bodyRect": card_body, "artWindowRect": art_win, "artWindowCenter": [cx(art_win), cy(art_win)],
            "dieRect": die, "dieVisualCenter": [CX, 1024], "dieVisualCenterDeltaY": 1024 - cy(art_win),
            "namePlateRect": plate, "namePlateCenter": [cx(plate), cy(plate)],
            "nameRect": R["card.name"], "nameCenter": [round(cx(R["card.name"]), 1), round(cy(R["card.name"]), 1)],
            "descRect": R["card.desc"], "descCenter": [round(cx(R["card.desc"]), 1), round(cy(R["card.desc"]), 1)],
            "starsCenterY": stars_y, "starsCentersX": stars_x,
        },
        "statement": f"卡框本体 800×1040（x 185..985, y 690..1730；card.base.rect = {card_rect} 含右下硬投影与 AA 外延）。内部全部按本体中轴 x=585 居中："
                     f"画窗 [243..927, 748..1308]（中心 585, {cy(art_win):.0f}）；骰子贴纸 rect {die}，其主体（不含地面投影）中心 (585,1024)，比画窗中心高 {cy(art_win) - 1024:.0f}px（投影在下方，光学居中）；"
                     f"名牌底板 [281..889, 1342..1458] 中心 (585,1400)，卡名墨迹 {R['card.name']} 中心 ({f(cx(R['card.name']))},{f(cy(R['card.name']))})；说明墨迹 {R['card.desc']} 中心 ({f(cx(R['card.desc']))},{f(cy(R['card.desc']))})；"
                     f"三颗烘焙金星圆心 x=491/585/679、y={stars_y}。",
    })

    spec["layoutRelations"].append({
        "id": "cta-alignment", "kind": "alignment", "subject": ["cta.bg", "cta.label"], "target": "cta",
        "measured": {"bgRect": btn_rect, "naturalAssetSize": [bw, bh],
                     "bodyCenter": [round(btn_body[0], 1), round(btn_body[1], 1)],
                     "rectCenter": [round(cx(btn_rect), 1), round(cy(btn_rect), 1)],
                     "labelRect": R["cta.label"], "labelCenter": [round(cx(R["cta.label"]), 1), round(cy(R["cta.label"]), 1)]},
        "statement": f"主按钮显示框 cta.bg.rect {btn_rect} = 900×236（素材自然 {bw}×{bh}，被轻微压扁拉宽，见 ISSUE-02）；rect 中心 ({f(cx(btn_rect))},{f(cy(btn_rect))})，按钮本体（不含右下硬投影）中心 ({f(btn_body[0])},{f(btn_body[1])})。"
                     f"文字墨迹 rect {R['cta.label']} 中心 ({f(cx(R['cta.label']))},{f(cy(R['cta.label']))})，与本体重心偏差 ({f(cx(R['cta.label']) - btn_body[0])},{f(cy(R['cta.label']) - btn_body[1])})px。"
                     f"居中文字请按本体中心，不要用 rect 中心。",
    })

    gaps = {
        "hudTop_to_canvasTop": R["hud"][1],
        "hudBottom_to_stageTop": res["stage_rect"][1] - bottom(R["hud"]),
        "hudBottom_to_titleTop": title_rect[1] - bottom(R["hud"]),
        "titleBottom_to_cardTop": card_body[1] - bottom(title_rect),
        "cardBodyBottom_to_promoTop": R["promo"][1] - bottom(card_body),
        "cardRectBottom_to_promoTop": R["promo"][1] - bottom(card_rect),
        "promoBottom_to_ctaTop": btn_rect[1] - bottom(R["promo"]),
        "ctaRectBottom_to_hintTop": R["footer.hint"][1] - bottom(btn_rect),
        "hintBottom_to_stepsTop": R["footer.steps"][1] - bottom(R["footer.hint"]),
        "stepsBottom_to_stageBottom": bottom(res["stage_rect"]) - bottom(R["footer.steps"]),
        "stageBottom_to_canvasBottom": H - bottom(res["stage_rect"]),
    }
    spec["layoutRelations"].append({
        "id": "vertical-rhythm", "kind": "vertical-rhythm", "subject": "screen", "target": "canvas",
        "measured": {
            "hud": R["hud"], "stage": res["stage_rect"], "titleRect": title_rect, "cardBody": card_body,
            "cardBaseRect": card_rect, "promo": R["promo"], "ctaRect": btn_rect, "footerHint": R["footer.hint"],
            "footerSteps": R["footer.steps"], "gaps": {k: round(v, 1) for k, v in gaps.items()},
        },
        "statement": f"纵向节奏（ref px，从上到下）：HUD {R['hud'][1]}–{bottom(R['hud'])} → 舞台顶 {res['stage_rect'][1]} → 标题牌 rect {title_rect[1]}–{bottom(title_rect)}（距 HUD {f(gaps['hudBottom_to_titleTop'])}；横幅本体顶 y=348）"
                     f"→ 卡框本体 {card_body[1]}–{bottom(card_body)}（间隙 {f(gaps['titleBottom_to_cardTop'])}；rect 底 {bottom(card_rect)}）→ 活动提示 {R['promo'][1]}–{bottom(R['promo'])}（距本体 {f(gaps['cardBodyBottom_to_promoTop'])}）"
                     f"→ 主按钮 rect {btn_rect[1]}–{bottom(btn_rect)}（间隙 {f(gaps['promoBottom_to_ctaTop'])}；本体约 1892–2113）→ 底部提示 {R['footer.hint'][1]}–{bottom(R['footer.hint'])}（距 rect 底 {f(gaps['ctaRectBottom_to_hintTop'])}）"
                     f"→ 步骤点 {R['footer.steps'][1]}–{bottom(R['footer.steps'])}（间隙 {f(gaps['hintBottom_to_stepsTop'])}）。舞台 {res['stage_rect']}：顶距 HUD {f(gaps['hudBottom_to_stageTop'])}，底距步骤点 {f(gaps['stepsBottom_to_stageBottom'])}，距画布底 {f(gaps['stageBottom_to_canvasBottom'])}；画布顶到 HUD {f(gaps['hudTop_to_canvasTop'])}。",
    })

    st1, st2, st3 = R["footer.step.1"], R["footer.step.2"], R["footer.step.3"]
    spec["layoutRelations"].append({
        "id": "footer-steps", "kind": "spacing", "subject": ["footer.step.1", "footer.step.2", "footer.step.3"], "target": "footer.steps",
        "measured": {"stepRects": [st1, st2, st3], "sizes": [[s[2], s[3]] for s in (st1, st2, st3)],
                     "gaps": [st2[0] - right(st1), st3[0] - right(st2)], "centerLineY": cy(st1),
                     "groupCenterX": cx(R["footer.steps"])},
        "statement": f"三个步骤点同中心线 y={cy(st1):.0f}：当前页金色长条 56×14（x 527..583），其后两颗圆点 14×14（x 599..613、629..643），间距均 {st2[0] - right(st1):.0f}px；整体 x 527..643，中心 x={f(cx(R['footer.steps']))}。",
    })

    spec["layoutRelations"].append({
        "id": "baked-shadow-centering", "kind": "pitfall", "subject": ["card.base", "cta.bg", "title"], "target": "implementation",
        "measured": {"cardBodyCenter": [CX, focal["card_body_center"][1]],
                     "cardRectCenter": [round(cx(card_rect), 1), round(cy(card_rect), 1)],
                     "buttonBodyCenter": [round(btn_body[0], 1), round(btn_body[1], 1)],
                     "buttonRectCenter": [round(cx(btn_rect), 1), round(cy(btn_rect), 1)],
                     "titleBannerCenter": focal["title_banner_center"],
                     "titleRectCenter": [round(cx(title_rect), 1), round(cy(title_rect), 1)]},
        "statement": f"硬投影烘焙在素材里并计入归一化 rect：card.base rect 中心 ({f(cx(card_rect))},{f(cy(card_rect))}) 比本体中心 (585,{f(focal['card_body_center'][1])}) 右移 {f(cx(card_rect) - 585)}、下移 {f(cy(card_rect) - focal['card_body_center'][1])}px；"
                     f"cta.bg rect 中心 ({f(cx(btn_rect))},{f(cy(btn_rect))}) 比本体中心 ({f(btn_body[0])},{f(btn_body[1])}) 右移 {f(cx(btn_rect) - btn_body[0])}、下移 {f(cy(btn_rect) - btn_body[1])}px；"
                     f"title rect 中心 ({f(cx(title_rect))},{f(cy(title_rect))}) 比横幅本体中心 (585,{f(focal['title_banner_center'][1])}) 右移 {f(cx(title_rect) - 585)}px（右侧星光/投影外延）。排版/居中请用本体几何。",
    })

    # ---------------- openIssues
    nat = res["btn_natural_rect"]
    aspect_delta = ((btn_rect[2] / btn_rect[3]) / (bw / bh) - 1) * 100
    spec["openIssues"] = [
        {"id": "ISSUE-01", "severity": "medium", "topic": "字体未随包分发，字形与墨迹依赖系统字体栈",
         "detail": "合成参考图的文字全部用本机 macOS 系统字体栅格化：中文 = Hiragino Sans GB（W6/W3），数字 = Arial Rounded MT Bold。字体文件不放进仓库（授权与体积原因），assets 里没有 font 素材；"
                   "preview 在 macOS Chrome 上能命中同名字体，其它平台会回退到 PingFang/微软雅黑/Noto 等，墨迹宽高可能差几 px～十几 px。",
         "suggestion": "实现时按各 text.rect 的中心与墨迹宽高校准（别假设 CSS line box）；需要跨平台像素级一致时，请自备有授权的字体文件或改用设计交付的字体。"},
        {"id": "ISSUE-02", "severity": "medium", "topic": "主按钮显示框与素材自然尺寸比例不一致（示例里故意保留的素材/参考冲突）",
         "detail": f"button-primary 归一化后自然尺寸 {bw}×{bh}，而参考图/本 spec 的显示框 cta.bg.rect = {btn_rect[2]}×{btn_rect[3]}：横向 ×{btn_rect[2] / bw:.3f}、纵向 ×{btn_rect[3] / bh:.3f}，显示长宽比素材宽 {aspect_delta:.1f}%（纵向被压扁）。"
                   f"这是本合成示例为演示 artkit 对「素材/参考冲突」的记录能力而故意保留的设定；其余素材（标题牌、卡框、骰子、爪币）都是 1:1。",
         "suggestion": f"二选一，需要实现方/设计拍板：① 要 1:1 复现参考图 → 按 {btn_rect[2]}×{btn_rect[3]} 绘制并按本 spec 的 cta.label.rect 放文字；② 要保素材比例 → 用自然尺寸 {bw}×{bh} 贴在 rect {nat}，按钮本体中心变为 ({f(res['btn_natural_body_center'][0])},{f(res['btn_natural_body_center'][1])})，文字垂直中心随之比现在下移 {f(res['btn_natural_body_center'][1] - btn_body[1])}px。不要静默拉伸而不记录。"},
        {"id": "ISSUE-03", "severity": "low", "topic": "文案与数值是示例静态数据，需换成真实状态",
         "detail": "「第 3 关」「1,280」「金枪鱼骰」「掷出 3 个猫爪，奖励翻倍！」「首掷半价 · 只到今天打烊」「开 掷！」「轻轻一点，掷出今天的幸运骰」与步骤点都是合成示例；参考图只展示这一种状态，没有长文案/大数字/无余额等适配稿。",
         "suggestion": "实装时从游戏状态取数；数字变宽时向左扩展、保持右侧约 20px 内边距；卡名/说明变长时可按墨迹宽缩放或换行，并保持中心对齐；步骤点当前页随教程进度切换。"},
        {"id": "ISSUE-04", "severity": "low", "topic": "标题牌/卡框的一部分文字与装饰已烘焙进位图，不利于改文案与本地化",
         "detail": "title-plaque 烘焙了「猫爪骰子铺」与「MEOW DICE SHOP」；card-base 烘焙了 3 颗金星、名牌底板、画窗云朵/星光与硬投影；button-primary 的星点、高光、描边与硬投影也在位图里。只有关卡标签、余额、卡名、说明、活动提示、按钮文案、底部提示是独立 text 节点。",
         "suggestion": "本示例保持现状（位图原样贴回即可重建）；若要换品牌名/语言/星级，需让美术按相同画布重出标题牌与卡框，或把烘焙元素拆成独立图层。"},
        {"id": "ISSUE-05", "severity": "low", "topic": "preview 重建与参考图为近似，不是像素级一致",
         "detail": "合成参考图的纯色形状（底、舞台、胶囊、彩纸、步骤点）经 Pillow 3× 超采样后缩小；preview.html 用浏览器 canvas 直接画形状与系统字体，并把 button-primary 从自然尺寸插值拉伸到 900×236；"
                   "参考图另有 JPEG 压缩噪声。两者肉眼接近但逐像素比较会有抗锯齿/字缘差异。",
         "suggestion": "把 spec 坐标/尺寸/颜色当作唯一真源；像素验收只对参考图（或实机截图）做，不要用 preview 截图替代参考图；需要量化差异时可再用仓库的 preview QA 脚本。"},
    ]

    spec["implementationNotes"] = [
        "画布 1170×2532 ref px（390×844 pt @3x）。所有 rect 是参考图像素，[x,y,w,h]，原点左上；720 宽设计 = ref px × 0.615385，pt = ref px ÷ 3。",
        "按 spec.layers 数组顺序绘制（嵌套 children 也按数组顺序）。背景完全由 3 个 shape 层（纯色底 + 圆角舞台 + 14 颗彩纸圆点）构成，无背景位图、无 previewBackdrop，可直接照画。",
        "没有设备 chrome（无黑边、刘海、状态栏、微信胶囊、Home 条），也没有实时局内画面；参考图整张就是本页面。",
        "text 节点全部是另画的活字（关卡标签 / 余额 / 卡名 / 说明 / 活动提示 / 按钮文字 / 底部提示）；title-plaque 里的中英文标题是烘焙的，不要重复排。",
        "text.rect 是墨迹外框（Pillow alpha bbox，无描边），不是 CSS 行盒。所有 text 节点 align=center，水平居中按 rect 中心；垂直居中按所在本体（胶囊 / 名牌 / 按钮本体）的中心。",
        "硬投影与 AA 外延会进入归一化 rect：card.base、cta.bg、title 的 rect 中心比本体中心偏右 5–6px（见 layoutRelations.baked-shadow-centering）；贴图用 rect 的 x/y，但居中/对齐用本体几何，不要用 rect 中心。",
        f"button-primary 显示框 {btn_rect[2]}×{btn_rect[3]} 与素材自然尺寸 {bw}×{bh} 不一致（长宽比差 {aspect_delta:.1f}%），见 ISSUE-02，需拍板；其余素材 1:1。",
        "余额 1,280、关卡 3、卡名与所有文案均为示例数据；实装接真实状态并保留居中/右内边距规则（ISSUE-03）。",
        "字体不随包分发（系统字体只栅格化进合成图）；按 text.rect 校准，跨平台差异见 ISSUE-01。",
        "所有图形/配色/文案为本仓库原创合成（见 examples/tools/build_demo.py），无第三方素材；可自由用于本仓库的演示与测试。",
    ]
    return spec


# --------------------------------------------------------------------------- screenshots
def capture_screenshots():
    """Render preview.html in headless system Chrome via a throwaway local HTTP server."""
    shot_preview = SHOT_DIR / "paw-dice-preview.png"
    shot_rebuilt = SHOT_DIR / "paw-dice-rebuilt.png"
    rebuilt_dst = REF_DIR / "rebuilt.png"
    try:
        from playwright.sync_api import sync_playwright
    except Exception as e:
        print(f"[screenshots] skipped: playwright unavailable ({e})")
        return False

    class Quiet(SimpleHTTPRequestHandler):
        def log_message(self, *args, **kwargs):  # keep output clean
            pass

    handler = functools.partial(Quiet, directory=str(SPEC_DIR))
    srv = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    port = srv.server_address[1]
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    ok = False
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(channel="chrome", headless=True)
            page = browser.new_page(viewport={"width": 1480, "height": 1040}, device_scale_factor=1)
            page.goto(f"http://127.0.0.1:{port}/preview.html", wait_until="load")
            page.wait_for_function("document.body.dataset.rebuilt === '1'", timeout=20000)
            page.wait_for_timeout(500)
            page.screenshot(path=str(shot_preview), full_page=True)
            data_url = page.evaluate("document.getElementById('rebuilt').toDataURL('image/png')")
            browser.close()
        raw = base64.b64decode(data_url.split(",", 1)[1])
        tmp = REF_DIR / "_rebuilt_raw.png"
        tmp.write_bytes(raw)
        Image.open(tmp).convert("RGB").save(rebuilt_dst, optimize=True)
        tmp.unlink()
        shutil.copyfile(rebuilt_dst, shot_rebuilt)
        shutil.copyfile(shot_preview, SPEC_DIR / "preview-screenshot.png")
        shutil.copyfile(SRC_DIR / "reference.jpg", SHOT_DIR / "paw-dice-reference.jpg")
        shutil.copyfile(REF_DIR / "annotated.png", SHOT_DIR / "paw-dice-annotated.png")
        detail = REF_DIR / "annotated-detail.png"
        if detail.exists():
            shutil.copyfile(detail, SHOT_DIR / "paw-dice-annotated-detail.png")
        ok = True
        print(f"[screenshots] wrote preview={shot_preview.stat().st_size // 1024}KB rebuilt={rebuilt_dst.stat().st_size // 1024}KB")
    except Exception as e:
        print(f"[screenshots] skipped/failed: {e}")
    finally:
        srv.shutdown()
        srv.server_close()
    return ok


# --------------------------------------------------------------------------- README generation
def spec_readme(spec, norms, res, check_out):
    by_id = {}

    def walk(nodes, depth=0, out=None):
        out = out if out is not None else []
        for n in nodes:
            out.append((n, depth))
            walk(n.get("children", []), depth + 1, out)
        return out

    flat = walk(spec["layers"])
    R = {n["id"]: n["rect"] for n, _ in flat}

    def fr(r):
        return "[" + ", ".join(f"{v:g}" if float(v).is_integer() else f"{v:.1f}" for v in r) + "]"

    def node_desc(n):
        t = n["type"]
        if t == "group":
            return f"分组：{n.get('notes', '')}"
        if t == "image":
            return f"位图 `assets/{n['asset']}.png`：{n.get('notes', '')}"
        if t == "text":
            return f"文字「{n['text']}」(`{n['textStyle']}`)：{n.get('notes', '')}"
        if t == "shape":
            extra = " / ".join(x for x in (f"radius={n.get('radius')}" if n.get("radius") is not None else "",
                                           f"fill={n.get('fill')}" if n.get("fill") else "",
                                           (f"stroke={n['stroke']['color']} {n['stroke']['width']}px" if n.get("stroke") else "")) if x)
            return f"形状 {n.get('shape')}（{extra}）：{n.get('notes', '')}"
        return n.get("notes", "")

    md_lines = []
    A = md_lines.append
    A("# 猫爪骰子铺 paw-dice · 美术规格包（artkit-spec/1）")
    A("")
    A("> **100% 合成 / 原创示例**：品牌「猫爪骰子铺」、卡牌「金枪鱼骰」、所有文案、图形与配色均为本仓库原创，用 Pillow 自绘并用本机系统字体栅格化；不含任何第三方素材，**字体文件不随包分发**。")
    A(f"> 生成：`examples/tools/build_demo.py`（{TODAY}）· 校验/标注/预览：`skill/scripts/artkit.py`。")
    A("> **唯一真源是 [`spec.json`](spec.json)**；本文是它的人话版，数字与它一致。")
    A("")
    A("**给实现 AI 的 30 秒摘要**：这是竖屏 mini-game「猫爪骰子铺」的**整屏选卡 / 开掷页**。流程：纯色底 → 圆角舞台 → 彩纸圆点 → 顶栏 HUD（关卡胶囊 + 爪币余额胶囊）→ 标题牌 → 主推骰子卡 → 活动提示 → 主按钮 → 底部提示与步骤点；全部按 `spec.layers` 顺序画。"
      "画布 **1170×2532 ref px（390×844 pt @3x）**，`rect=[x,y,w,h]` 单位=参考图像素、原点左上，`text.rect` 是参考图里的墨迹外框。**没有**设备黑边/刘海/状态栏/Home 条，也没有实时背景或 `previewBackdrop`；背景本身就是可重画的 shape 层。")
    A("")
    A("---")
    A("")
    A("## 1. 文件清单")
    A("")
    A("| 路径 | 内容 |")
    A("|---|---|")
    A(f"| [`spec.json`](spec.json) | **唯一真源**：{len(flat)} 个节点（含分组）、{len(spec['assets'])} 个位图素材、坐标/字号/颜色/布局关系/待确认 |")
    A("| [`preview.html`](preview.html) | 左=参考图+标注框，右=按 spec 的 canvas 重建（系统字体近似）；点节点看 spec 原文；底部列 openIssues |")
    A("| [`reference/reference.jpg`](reference/reference.jpg) | 合成参考图（1170×2532 JPEG，无设备黑边） |")
    A("| [`reference/annotated.png`](reference/annotated.png) | 全图标注（每个节点一个彩色框） |")
    A("| [`reference/annotated-detail.png`](reference/annotated-detail.png) | 卡片区域放大标注（annotationCrops 裁剪 1050×1140 @1×） |")
    A("| [`reference/grid.png`](reference/grid.png) | 参考图 + 100px 网格 |")
    if (REF_DIR / "rebuilt.png").exists():
        A("| [`reference/rebuilt.png`](reference/rebuilt.png) | 用无头 Chrome 打开 preview.html 后，从 canvas 导出的重建整图（1170×2532） |")
    if (SPEC_DIR / "preview-screenshot.png").exists():
        A("| [`preview-screenshot.png`](preview-screenshot.png) | preview 页面真截图（1480 宽视口，整页） |")
    A("| [`assets/`](assets/) | 5 张归一化素材（已裁透明留白、alpha 归一）：标题牌 / 卡框 / 按钮底 / 爪币 / 骰子 |")
    A("| [`source/reference.jpg`](source/reference.jpg) | 合成参考图原件备份（与 reference.jpg 相同） |")
    A("| `source/raw/*.raw.png` | 5 张 raw 切图原件（带透明留白；normalize 后才是 assets） |")
    A("")
    A("**不包含**：游戏代码、字体文件、第三方素材、真实局内画面。素材来源的 raw 与生成脚本在 `../paw-dice-source/`（`raw/`、`reference.jpg`、`inspect-report.json`、`normalize-report.json`）与 `../tools/build_demo.py`。")
    A("")
    A("## 2. 坐标系")
    A("")
    A("| 项 | 值 |")
    A("|---|---|")
    A("| 画布 / 参考图 | **1170 × 2532 ref px**（整张都是画面） |")
    A("| 逻辑尺寸 | 390 × 844 pt（@3x，pt = ref px ÷ 3） |")
    A("| 720 宽设计坐标 | ref px × 0.615385 → 720 × 1558.15 |")
    A("| 设备 chrome | **无**：无黑边、刘海、状态栏、微信胶囊、Home 条 |")
    A("| rect 格式 | `[x, y, w, h]`，原点左上，单位=参考图像素 |")
    A("| text.rect | 该行字**有颜色墨迹**的外接框（Pillow alpha bbox；本页文字无描边），不是 CSS line box |")
    A("")
    A("运行时缩放：`px = rect × (实际画布宽 / 1170)`；pt 设计 = `ref px ÷ 3`；720 设计 = `ref px × 0.615385`。")
    A("")
    A("## 3. 图层与画法（`spec.layers`，数组顺序=绘制顺序，后画在上）")
    A("")
    A("```")
    A("scene.base  全屏纯色底 #211744")
    A("scene.stage 圆角舞台 [72,214,1026,2144] r=120 #2E2263 + 6px 内描边 #4C3AA3")
    A("scene.confetti 14 颗彩纸圆点（舞台外深色边栏，含底部两颗）")
    A("hud         顶栏：hud.level（胶囊+文字）  hud.coin（胶囊+爪币图标+余额）")
    A("title       标题牌位图（烘焙「猫爪骰子铺」+「MEOW DICE SHOP」+ 徽章/星光/投影）")
    A("card        card.base 卡框 → card.emblem 骰子贴纸 → card.name 卡名 → card.desc 说明")
    A("promo       活动提示文字")
    A("cta         cta.bg 按钮底位图 → cta.label 按钮文字")
    A("footer      footer.hint 底部提示文字 → footer.steps（3 个步骤点）")
    A("```")
    A("")
    A("> 硬投影烘焙在三个大素材右下（卡框 +12/+16、按钮 +10/+14、标题牌 +12/+16），并计入归一化后的 rect；居中/等距请按**本体**算，不要用含投影的 rect 中心（见 §5）。")
    A("")
    A("### 3.1 节点表（rect 单位=ref px）")
    A("")
    A("| 节点 id | 类型 | rect [x,y,w,h] | 说明 |")
    A("|---|---|---|---|")
    for n, depth in flat:
        indent = "　" * depth
        desc = node_desc(n).replace("|", "\\|")
        A(f"| `{n['id']}` | {n['type']} | `{fr(n['rect'])}` | {indent}{desc} |")
    A("")
    A("## 4. 字号 / 字体 / 颜色")
    A("")
    A("字体**不随包分发**：合成参考图用本机 macOS 系统字体栅格化（中文 Hiragino Sans GB W6/W3；数字 Arial Rounded MT Bold），preview 在 macOS 上命中同名字体，其它平台回退。详见 ISSUE-01。`fontSize` 单位为 ref px；`designFontSize` = ref px × 0.615385（720 设计）。")
    A("")
    A("| textStyle | 用在 | 示例文案 | fontSize (ref px) / design720 | 字重 | 字体族（近似） | 颜色 |")
    A("|---|---|---|---|---|---|---|")
    used = []
    for n, _ in flat:
        if n["type"] == "text":
            used.append((n["textStyle"], n["id"]))
    for key in STYLE_DEFS:
        ids = [nid for st, nid in used if st == key]
        st = spec["typography"][key]
        cs = [n["text"] for n, _ in flat if n["type"] == "text" and n["textStyle"] == key]
        A(f"| `{key}` | {', '.join('`' + i + '`' for i in ids)} | {' / '.join('「' + c + '」' for c in cs)} | **{st['fontSize']}** / {st['designFontSize']} | {st['fontWeight']} | {st['fontFamily']} | `{st['color']}` |")
    A("")
    A("**关键颜色**（完整 tokens 见 `spec.json.tokens`）：")
    A("")
    A("| token | 值 | 用途 |")
    A("|---|---|---|")
    key_cols = ["background-base", "stage-fill", "stage-edge", "chip-fill", "chip-coin-fill", "chip-edge", "ink", "ink-deep",
                "level-text", "coin-value", "card-name", "card-desc", "promo-text", "button-label", "footer-hint", "step-active", "step-idle", "gold", "coral", "mint"]
    for k in key_cols:
        c = spec["tokens"]["colors"][k]
        baked = "（烘焙在素材位图）" if c.get("bakedInAssets") and "烘焙" not in c["usage"] else ""
        A(f"| `{k}` | `{c['hex']}` | {c['usage']}{baked} |")
    A("")
    A("## 5. 居中 / 对齐 / 间距（实测，数字与 `layoutRelations` 一致）")
    A("")
    for rel in spec["layoutRelations"]:
        A(f"- **`{rel['id']}`**（{rel['kind']}）：{rel['statement']}")
    A("")
    A("## 6. 素材清单与来源")
    A("")
    A("所有素材均为 **本示例原创自绘（合成 raw）**，经 `artkit.py normalize` 处理：`alpha<16 → 0`、`alpha>=250 → 255`、裁到非透明内容。**raw 带透明留白、归一化后尺寸更小**——这就是 raw 与 assets 的尺寸差（trim）来源。")
    A("")
    A("| asset id | 输出 (assets/) | 归一化尺寸 | raw (source/raw/) | raw 尺寸 | trim [x,y,w,h] | 显示框 / 比例 | 内容与烘焙情况 |")
    A("|---|---|---|---|---|---|---|---|")
    disp = {
        "title-plaque": (res["title_rect"], 1.0),
        "card-base": (res["card_rect"], 1.0),
        "button-primary": (res["btn_rect"], None),
        "coin-paw": (res["coin_icon_rect"], 1.0),
        "die-tuna": (res["die_rect"], 1.0),
    }
    for aid, a in spec["assets"].items():
        n = norms[aid]
        rect, sc = disp[aid]
        if aid == "button-primary":
            bw, bh = a["size"]
            ratio = ((rect[2] / rect[3]) / (bw / bh) - 1) * 100
            dtext = f"`{fr(rect)}` → ×{rect[2] / bw:.3f} / ×{rect[3] / bh:.3f}，长宽比差 **{ratio:+.1f}%** ⚠ ISSUE-02"
        else:
            dtext = f"`{fr(rect)}` 1:1"
        A(f"| `{aid}` | [`assets/{aid}.png`](assets/{aid}.png) | **{a['size'][0]}×{a['size'][1]}** | [`source/raw/{n['rawName']}`](source/raw/{n['rawName']}) | {n['sourceSize'][0]}×{n['sourceSize'][1]} | `{a['trim']}` | {dtext} | {a['notes'].replace('|', '/')} |")
    A("")
    A("`sha256` / `bytes` / `sourceSha256` / 完整 `ops` 见 `spec.json.assets`；inspect 与 normalize 的机器可读报告在 `../paw-dice-source/inspect-report.json`、`normalize-report.json`。")
    A("")
    A("## 7. 待确认（`openIssues`，完整文案见 spec.json，preview 底部同步显示）")
    A("")
    for it in spec["openIssues"]:
        A(f"- **{it['id']}**（{it['severity']}）**{it['topic']}** — {it['detail']} → 建议：{it['suggestion']}")
    A("")
    A("## 8. 实现注意（`implementationNotes` 摘要）")
    A("")
    for s in spec["implementationNotes"]:
        A(f"- {s}")
    A("")
    A("## 9. 复现与验证")
    A("")
    A("```bash")
    A("# 一键重建：raw 素材 + reference + spec.json + README + check/build + 浏览器截图")
    A("python3 examples/tools/build_demo.py")
    A("")
    A("# 仅校验 / 仅重生成标注与 preview（改 spec 后）")
    A("python3 skill/scripts/artkit.py check examples/paw-dice-spec")
    A("python3 skill/scripts/artkit.py build examples/paw-dice-spec")
    A("python3 skill/scripts/artkit.py inspect examples/paw-dice-source/raw")
    A("```")
    A("")
    A("最近一次 `artkit.py check` 输出：")
    A("")
    A("```text")
    A(check_out.strip())
    A("```")
    A("")
    A("截图（真机无头 Chrome 打开 `preview.html` 现截，不是手工画的示意图）在 `../screenshots/`：`paw-dice-reference.jpg`、`paw-dice-annotated.png`、`paw-dice-annotated-detail.png`、`paw-dice-preview.png`、`paw-dice-rebuilt.png`。")
    A("")
    A("## 10. 原创与合成声明")
    A("")
    A("- 品牌「猫爪骰子铺 / MEOW DICE SHOP」、卡牌「金枪鱼骰」、所有文案、配色、图形（标题牌、卡框、按钮、爪币、骰子、背景与彩纸）均为本仓库示例原创，由 `examples/tools/build_demo.py` 用 Pillow 以几何/渐变/文字栅格化生成。")
    A("- 参考图不是真实设备截图，而是同一脚本按本 spec 的布局合成的整屏图；raw 素材由同一脚本的矢量式绘制函数生成后加透明留白。")
    A("- 只把系统字体（Hiragino Sans GB / Arial Rounded MT Bold）栅格化进合成图，不复制、不打包字体文件；其它平台预览会回退系统字体。")
    A("")
    return "\n".join(md_lines) + "\n"


def examples_readme(spec, norms, res, check_out, shot_note):
    md = []
    A = md.append
    A("# GameArtKit 示例：猫爪骰子铺（paw-dice）")
    A("")
    A("这是一个 **100% 合成、原创、无第三方素材** 的 artkit 公开示例：把一张自绘的竖屏 mini-game UI 参考图「拆解 → 规范化 → 量测 → 写成 `artkit-spec/1` 规格包 → 标注 / 预览 / 重建 → 截图」，展示 GameArtKit 的完整工作流。")
    A("")
    A("> 品牌「猫爪骰子铺」、卡牌「金枪鱼骰」、所有文案/图形/配色都是为本示例原创的（不是任何真实游戏，也不含私有项目素材）。参考图是脚本合成的**整屏 UI**（1170×2532 = 390×844pt @3x），无设备黑边。")
    A("")
    A("![合成参考图](screenshots/paw-dice-reference.jpg)")
    A("")
    A("*`examples/screenshots/paw-dice-reference.jpg` — 由 `tools/build_demo.py` 合成的 1170×2532 竖屏参考图（猫爪骰子铺 · 选卡开掷页）。*")
    A("")
    A("## 这个示例覆盖了什么")
    A("")
    A("- **自绘参考图**：1170×2532 JPEG（`paw-dice-source/reference.jpg`），纯色背景 + 圆角舞台 + 彩纸 + 顶栏 HUD + 标题牌 + 主推骰子卡 + 活动提示 + 主按钮 + 底部提示/步骤点。")
    A("- **5 张原创 raw 切图**（带透明留白，`paw-dice-source/raw/*.raw.png`）→ `artkit.py inspect` 清点 → `artkit.py normalize` 裁边/alpha 归一到规格包 `assets/`：")
    A("")
    A("| 素材 | raw（带留白） | 归一化后（assets/） | 留白 trim |")
    A("|---|---|---|---|")
    raw_sizes = {"title-plaque": "1080×400", "card-base": "936×1196", "button-primary": "1016×376", "coin-paw": "180×180", "die-tuna": "536×536"}
    for name in ("title-plaque", "card-base", "button-primary", "coin-paw", "die-tuna"):
        n = norms[name]
        A(f"| `{name}` | `{n['rawName']}` {n['sourceSize'][0]}×{n['sourceSize'][1]} | `assets/{name}.png` **{n['size'][0]}×{n['size'][1]}** | `{n['trim']}` |")
    A("")
    A("- **完整 artkit-spec/1**：`coordinateSystem`、`tokens`、`typography`、`inputs`、`reference`、`assets`（file/size/sha256/kind/source/sourceSize/trim/notes）、嵌套 `layers`（group/image/shape/text，7 个活字 text 节点 + 多个 shape 节点）、`layoutRelations`（中轴/顶栏/卡内对齐/按钮文字/纵向节奏/步骤点/投影陷阱）、5 条 `openIssues`、`implementationNotes`、`annotationCrops`。无 `previewBackdrop` —— 背景本身是 shape 层，preview 可直接重画。")
    bw, bh = norms["button-primary"]["size"]
    ratio = ((900 / 236) / (bw / bh) - 1) * 100
    A(f"- **自报的局限 / 待确认**：字体未随包分发（系统字体近似）；主按钮显示框 900×236 与素材自然尺寸 {bw}×{bh} 有约 {ratio:.1f}% 的比例差（示例**故意保留**的素材/参考冲突）；文案是静态示例；标题/卡框部分装饰已烘焙；preview 重建为近似。")
    A("")
    A("## 看图")
    A("")
    A("| 标注图（全部节点框） | 卡片区放大标注 |")
    A("|---|---|")
    A("| ![annotated](screenshots/paw-dice-annotated.png) | ![annotated detail](screenshots/paw-dice-annotated-detail.png) |")
    A("")
    A("*`artkit.py build` 生成：`reference/annotated.png`、`reference/annotated-detail.png`（annotationCrops 裁剪卡框区域）。*")
    A("")
    A("| preview.html 真截图（左=参考图+标注，右=按 spec 重建） |")
    A("|---|")
    A(f"| ![preview](screenshots/paw-dice-preview.png) |")
    A("")
    A("*无头 Chrome 打开 `paw-dice-spec/preview.html` 整页截图（1480 宽视口）；右侧重建由 spec 的 layers 用 canvas 现场绘制。*")
    A("")
    A("| 按 spec 重建的整图（从 preview canvas 导出） |")
    A("|---|")
    A("| ![rebuilt](screenshots/paw-dice-rebuilt.png) |")
    A("")
    A("*`screenshots/paw-dice-rebuilt.png`（= `paw-dice-spec/reference/rebuilt.png`）；与参考图肉眼接近，差异主要来自按钮拉伸插值、字缘抗锯齿/系统字体与 JPEG 噪声。*")
    A("")
    A("## 目录结构")
    A("")
    A("```text")
    A("examples/")
    A("  README.md                      ← 本文件")
    A("  tools/build_demo.py            ← 唯一生成脚本：画 raw 素材 → normalize → 合成参考图 → 写 spec/README → check/build → Chrome 截图")
    A("  paw-dice-source/               ← 「给进来的素材」：原始参考图 + raw 切图（带透明留白）+ 工具报告")
    A("    reference.jpg                合成整屏参考图 1170×2532（JPEG q92）")
    A("    raw/                         5 张 raw PNG（*.raw.png，带透明留白）")
    A("    inspect-report.json          artkit inspect 的 JSON 报告")
    A("    normalize-report.json        artkit normalize 的 JSON 报告（含 trim / sha256）")
    A("  paw-dice-spec/                 ← 交付的 artkit 规格包（可直接 check / build / 实装）")
    A("    spec.json  README.md  preview.html")
    A("    assets/                     5 张归一化素材（title-plaque / card-base / button-primary / coin-paw / die-tuna）")
    A("    source/reference.jpg + source/raw/*.raw.png   输入原件备份（inputs 指向这里）")
    A("    reference/                  reference.jpg（=合成参考图）、annotated.png、annotated-detail.png、grid.png、rebuilt.png")
    A("    preview-screenshot.png      preview 页面真截图")
    A("  screenshots/                  ← 可放进 README 的截图（reference / annotated / annotated-detail / preview / rebuilt）")
    A("```")
    A("")
    A("> 注意：规格包内的 `reference/` 是**参考图**和工具生成的标注/预览；`paw-dice-source/` 是「素材来源」目录（参考图 + raw 切图）。两处的 reference.jpg 是同一张合成图。")
    A("")
    A("## 如何重生成")
    A("")
    A("```bash")
    A("cd <dsh-gameartkit 仓库根目录>")
    A("")
    A("# 全量重建（raw 素材 → 参考图 → spec.json → check → build → Chrome 截图 → README）")
    A("python3 examples/tools/build_demo.py")
    A("")
    A("# 不想跑浏览器截图时")
    A("python3 examples/tools/build_demo.py --skip-screenshots")
    A("")
    A("# 只重生成标注图 / preview.html（改完 spec.json 后）")
    A("python3 skill/scripts/artkit.py check examples/paw-dice-spec")
    A("python3 skill/scripts/artkit.py build examples/paw-dice-spec")
    A("```")
    A("")
    A("依赖：Python 3.10+、Pillow；截图可选依赖 playwright + 本机 Google Chrome（缺失时脚本会打印 `[screenshots] skipped` 并继续，其余产物照常生成）。")
    A("")
    A("最近的 `artkit.py check` 输出：")
    A("")
    A("```text")
    A(check_out.strip())
    A("```")
    A("")
    A(f"截图状态：{shot_note}")
    A("")
    A("## 合成 / 原创声明与字体")
    A("")
    A("- 所有图形（背景、舞台、彩纸、标题牌、卡框、骰子、爪币、按钮、步骤点）由 `tools/build_demo.py` 用 Pillow 的几何绘制、渐变、文字栅格化合成；**没有**引入任何真实游戏截图、切图、字体文件、商标或文案。")
    A("- 文字在合成时用本机 macOS 系统字体（Hiragino Sans GB、Arial Rounded MT Bold）临时栅格化进 JPEG/PNG；仓库不包含字体文件，`spec.assets` 里也没有 font 条目。其它平台打开 `preview.html` 会回退到本机系统字体，字形会略有差异（已写入 `openIssues` ISSUE-01）。")
    A("- `paw-dice-spec/` 对实现方是自足的：坐标、颜色、字号、素材、布局关系、待确认都在 `spec.json` + `assets/` + `reference/` 里。")
    A("- 这些示例文件可用于本仓库的演示与测试；没有引用任何私有路径或私有素材。")
    A("")
    return "\n".join(md) + "\n"


# --------------------------------------------------------------------------- main
def main(argv=None):
    ap = argparse.ArgumentParser(description="Regenerate the synthetic paw-dice artkit example")
    ap.add_argument("--skip-screenshots", action="store_true", help="skip headless-Chrome screenshots (still rebuilds everything else)")
    args = ap.parse_args(argv)

    for d in (EXAMPLES, SRC_DIR, RAW_DIR, SPEC_DIR, ASSETS_DIR, REF_DIR, SHOT_DIR, EXAMPLES / "tools"):
        d.mkdir(parents=True, exist_ok=True)

    print("== 1/6 draw raw cutouts (with transparent padding) ==")
    raw_paths, norms = stage_and_normalize()

    print("== 2/6 compose synthetic reference 1170x2532 ==")
    res = compose_reference(norms)

    print("== 3/6 write spec.json ==")
    layers = build_layers(res, norms)
    spec = build_spec(res, norms, raw_paths, layers)
    spec = add_relations_and_texts(spec, res, norms)
    for stale in ("reference/annotated-detail.png", "reference/annotated.png", "reference/grid.png"):
        p = SPEC_DIR / stale
        if p.exists():
            p.unlink()
    if (SPEC_DIR / "preview.html").exists():
        (SPEC_DIR / "preview.html").unlink()
    (SPEC_DIR / "spec.json").write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print("== 4/6 artkit check + build ==")
    chk = run_artkit("check", str(SPEC_DIR), check=False)
    check_out = (chk.stdout + chk.stderr).strip()
    print(check_out)
    bld = run_artkit("build", str(SPEC_DIR), check=False)
    print((bld.stdout + bld.stderr).strip())
    if chk.returncode != 0:
        print("check FAILED — fix spec before finishing")
    if bld.returncode != 0:
        print("build FAILED — fix before finishing")

    print("== 5/6 screenshots ==")
    shot_note = "本次运行跳过了截图（--skip-screenshots）；旧的截图文件可能仍留在 screenshots/ 与规格包内。"
    have_shots = False
    if not args.skip_screenshots:
        have_shots = capture_screenshots()
        if have_shots:
            shot_note = f"由 `python3 examples/tools/build_demo.py` 在 {TODAY} 用无头 Chrome 现场截图（preview 整页 1480 宽视口 + 从 canvas 导出的 1170×2532 rebuilt）。"
        else:
            shot_note = "本次脚本运行未能截图（playwright/Chrome 不可用，详见控制台 `[screenshots]` 行）；screenshots/ 里的旧图可能不是最新构建，请在有 Chrome 的环境重跑。"

    print("== 6/6 write READMEs ==")
    (SPEC_DIR / "README.md").write_text(spec_readme(spec, norms, res, check_out), encoding="utf-8")
    (EXAMPLES / "README.md").write_text(examples_readme(spec, norms, res, check_out, shot_note), encoding="utf-8")

    # final check (spec untouched since first check; README doesn't affect it)
    chk2 = run_artkit("check", str(SPEC_DIR), check=False)
    print("== final check ==")
    print(chk2.stdout.strip())
    if "--sizes" in sys.argv or True:
        print("== sizes ==")
        total = 0
        for p in sorted(EXAMPLES.rglob("*")):
            if p.is_file():
                total += p.stat().st_size
        for sub in ("paw-dice-source", "paw-dice-spec", "screenshots"):
            sz = sum(p.stat().st_size for p in (EXAMPLES / sub).rglob("*") if p.is_file())
            print(f"  {sub:18s} {sz / 1024:8.1f} KB")
        for p in sorted(EXAMPLES.rglob("*")):
            if p.is_file() and p.stat().st_size > 250 * 1024:
                print(f"    large: {p.relative_to(EXAMPLES)}  {p.stat().st_size / 1024:.0f} KB")
        print(f"  TOTAL examples/**  {total / 1024:.1f} KB ({total / (1024 * 1024):.2f} MB)")
    return 0 if chk2.returncode == 0 and bld.returncode == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
