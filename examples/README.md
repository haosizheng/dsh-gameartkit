# GameArtKit 示例

> 另有一个**独立会话的 A/B 对照**：[Moss & Moth — Night Apothecary](ab-moss-and-moth/README.md)。同一张新合成参考图与五张 raw 素材分别交给互不共享上下文、请求不互通的两个新会话——一个不用 GameArtKit，一个用 `/gameartkit`；请看三图对照、方法、局限与数值。

## 原示例：猫爪骰子铺（paw-dice）

这是一个 **100% 合成、原创、无第三方素材** 的 artkit 公开示例：把一张自绘的竖屏 mini-game UI 参考图「拆解 → 规范化 → 量测 → 写成 `artkit-spec/1` 规格包 → 标注 / 预览 / 重建 → 截图」，展示 GameArtKit 的完整工作流。

> 品牌「猫爪骰子铺」、卡牌「金枪鱼骰」、所有文案/图形/配色都是为本示例原创的（不是任何真实游戏，也不含私有项目素材）。参考图是脚本合成的**整屏 UI**（1170×2532 = 390×844pt @3x），无设备黑边。

![合成参考图](screenshots/paw-dice-reference.jpg)

*`examples/screenshots/paw-dice-reference.jpg` — 由 `tools/build_demo.py` 合成的 1170×2532 竖屏参考图（猫爪骰子铺 · 选卡开掷页）。*

## 这个示例覆盖了什么

- **自绘参考图**：1170×2532 JPEG（`paw-dice-source/reference.jpg`），纯色背景 + 圆角舞台 + 彩纸 + 顶栏 HUD + 标题牌 + 主推骰子卡 + 活动提示 + 主按钮 + 底部提示/步骤点。
- **5 张原创 raw 切图**（带透明留白，`paw-dice-source/raw/*.raw.png`）→ `artkit.py inspect` 清点 → `artkit.py normalize` 裁边/alpha 归一到规格包 `assets/`：

| 素材 | raw（带留白） | 归一化后（assets/） | 留白 trim |
|---|---|---|---|
| `title-plaque` | `title-plaque.raw.png` 1080×400 | `assets/title-plaque.png` **966×294** | `[63, 49, 966, 294]` |
| `card-base` | `card-base.raw.png` 936×1196 | `assets/card-base.png` **814×1058** | `[47, 47, 814, 1058]` |
| `button-primary` | `button-primary.raw.png` 1016×376 | `assets/button-primary.png` **892×252** | `[47, 47, 892, 252]` |
| `coin-paw` | `coin-paw.raw.png` 180×180 | `assets/coin-paw.png` **94×94** | `[43, 43, 94, 94]` |
| `die-tuna` | `die-tuna.raw.png` 536×536 | `assets/die-tuna.png` **350×375** | `[94, 106, 350, 375]` |

- **完整 artkit-spec/1**：`coordinateSystem`、`tokens`、`typography`、`inputs`、`reference`、`assets`（file/size/sha256/kind/source/sourceSize/trim/notes）、嵌套 `layers`（group/image/shape/text，7 个活字 text 节点 + 多个 shape 节点）、`layoutRelations`（中轴/顶栏/卡内对齐/按钮文字/纵向节奏/步骤点/投影陷阱）、5 条 `openIssues`、`implementationNotes`、`annotationCrops`。无 `previewBackdrop` —— 背景本身是 shape 层，preview 可直接重画。
- **自报的局限 / 待确认**：字体未随包分发（系统字体近似）；主按钮显示框 900×236 与素材自然尺寸 892×252 有约 7.7% 的比例差（示例**故意保留**的素材/参考冲突）；文案是静态示例；标题/卡框部分装饰已烘焙；preview 重建为近似。

## 看图

| 标注图（全部节点框） | 卡片区放大标注 |
|---|---|
| ![annotated](screenshots/paw-dice-annotated.png) | ![annotated detail](screenshots/paw-dice-annotated-detail.png) |

*`artkit.py build` 生成：`reference/annotated.png`、`reference/annotated-detail.png`（annotationCrops 裁剪卡框区域）。*

| preview.html 真截图（左=参考图+标注，右=按 spec 重建） |
|---|
| ![preview](screenshots/paw-dice-preview.png) |

*无头 Chrome 打开 `paw-dice-spec/preview.html` 整页截图（1480 宽视口）；右侧重建由 spec 的 layers 用 canvas 现场绘制。*

| 按 spec 重建的整图（从 preview canvas 导出） |
|---|
| ![rebuilt](screenshots/paw-dice-rebuilt.png) |

*`screenshots/paw-dice-rebuilt.png`（= `paw-dice-spec/reference/rebuilt.png`）；与参考图肉眼接近，差异主要来自按钮拉伸插值、字缘抗锯齿/系统字体与 JPEG 噪声。*

## 目录结构

```text
examples/
  README.md                      ← 本文件
  tools/build_demo.py            ← 唯一生成脚本：画 raw 素材 → normalize → 合成参考图 → 写 spec/README → check/build → Chrome 截图
  paw-dice-source/               ← 「给进来的素材」：原始参考图 + raw 切图（带透明留白）+ 工具报告
    reference.jpg                合成整屏参考图 1170×2532（JPEG q92）
    raw/                         5 张 raw PNG（*.raw.png，带透明留白）
    inspect-report.json          artkit inspect 的 JSON 报告
    normalize-report.json        artkit normalize 的 JSON 报告（含 trim / sha256）
  paw-dice-spec/                 ← 交付的 artkit 规格包（可直接 check / build / 实装）
    spec.json  README.md  preview.html
    assets/                     5 张归一化素材（title-plaque / card-base / button-primary / coin-paw / die-tuna）
    source/reference.jpg + source/raw/*.raw.png   输入原件备份（inputs 指向这里）
    reference/                  reference.jpg（=合成参考图）、annotated.png、annotated-detail.png、grid.png、rebuilt.png
    preview-screenshot.png      preview 页面真截图
  screenshots/                  ← 可放进 README 的截图（reference / annotated / annotated-detail / preview / rebuilt）
```

> 注意：规格包内的 `reference/` 是**参考图**和工具生成的标注/预览；`paw-dice-source/` 是「素材来源」目录（参考图 + raw 切图）。两处的 reference.jpg 是同一张合成图。

## 如何重生成

```bash
cd <dsh-gameartkit 仓库根目录>

# 全量重建（raw 素材 → 参考图 → spec.json → check → build → Chrome 截图 → README）
python3 examples/tools/build_demo.py

# 不想跑浏览器截图时
python3 examples/tools/build_demo.py --skip-screenshots

# 只重生成标注图 / preview.html（改完 spec.json 后）
python3 skill/scripts/artkit.py check examples/paw-dice-spec
python3 skill/scripts/artkit.py build examples/paw-dice-spec
```

依赖：Python 3.10+、Pillow；截图可选依赖 playwright + 本机 Google Chrome（缺失时脚本会打印 `[screenshots] skipped` 并继续，其余产物照常生成）。

最近的 `artkit.py check` 输出：

```text
spec: 猫爪骰子铺 · 合成示例（paw-dice） | 41 nodes, 5 assets
RESULT: PASS
```

截图状态：由 `python3 examples/tools/build_demo.py` 在 2026-12-24 用无头 Chrome 现场截图（preview 整页 1480 宽视口 + 从 canvas 导出的 1170×2532 rebuilt）。

## 合成 / 原创声明与字体

- 所有图形（背景、舞台、彩纸、标题牌、卡框、骰子、爪币、按钮、步骤点）由 `tools/build_demo.py` 用 Pillow 的几何绘制、渐变、文字栅格化合成；**没有**引入任何真实游戏截图、切图、字体文件、商标或文案。
- 文字在合成时用本机 macOS 系统字体（Hiragino Sans GB、Arial Rounded MT Bold）临时栅格化进 JPEG/PNG；仓库不包含字体文件，`spec.assets` 里也没有 font 条目。其它平台打开 `preview.html` 会回退到本机系统字体，字形会略有差异（已写入 `openIssues` ISSUE-01）。
- `paw-dice-spec/` 对实现方是自足的：坐标、颜色、字号、素材、布局关系、待确认都在 `spec.json` + `assets/` + `reference/` 里。
- 这些示例文件可用于本仓库的演示与测试；没有引用任何私有路径或私有素材。

