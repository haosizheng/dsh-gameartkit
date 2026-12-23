# 猫爪骰子铺 paw-dice · 美术规格包（artkit-spec/1）

> **100% 合成 / 原创示例**：品牌「猫爪骰子铺」、卡牌「金枪鱼骰」、所有文案、图形与配色均为本仓库原创，用 Pillow 自绘并用本机系统字体栅格化；不含任何第三方素材，**字体文件不随包分发**。
> 生成：`examples/tools/build_demo.py`（2026-12-24）· 校验/标注/预览：`skill/scripts/artkit.py`。
> **唯一真源是 [`spec.json`](spec.json)**；本文是它的人话版，数字与它一致。

**给实现 AI 的 30 秒摘要**：这是竖屏 mini-game「猫爪骰子铺」的**整屏选卡 / 开掷页**。流程：纯色底 → 圆角舞台 → 彩纸圆点 → 顶栏 HUD（关卡胶囊 + 爪币余额胶囊）→ 标题牌 → 主推骰子卡 → 活动提示 → 主按钮 → 底部提示与步骤点；全部按 `spec.layers` 顺序画。画布 **1170×2532 ref px（390×844 pt @3x）**，`rect=[x,y,w,h]` 单位=参考图像素、原点左上，`text.rect` 是参考图里的墨迹外框。**没有**设备黑边/刘海/状态栏/Home 条，也没有实时背景或 `previewBackdrop`；背景本身就是可重画的 shape 层。

---

## 1. 文件清单

| 路径 | 内容 |
|---|---|
| [`spec.json`](spec.json) | **唯一真源**：41 个节点（含分组）、5 个位图素材、坐标/字号/颜色/布局关系/待确认 |
| [`preview.html`](preview.html) | 左=参考图+标注框，右=按 spec 的 canvas 重建（系统字体近似）；点节点看 spec 原文；底部列 openIssues |
| [`reference/reference.jpg`](reference/reference.jpg) | 合成参考图（1170×2532 JPEG，无设备黑边） |
| [`reference/annotated.png`](reference/annotated.png) | 全图标注（每个节点一个彩色框） |
| [`reference/annotated-detail.png`](reference/annotated-detail.png) | 卡片区域放大标注（annotationCrops 裁剪 1050×1140 @1×） |
| [`reference/grid.png`](reference/grid.png) | 参考图 + 100px 网格 |
| [`reference/rebuilt.png`](reference/rebuilt.png) | 用无头 Chrome 打开 preview.html 后，从 canvas 导出的重建整图（1170×2532） |
| [`preview-screenshot.png`](preview-screenshot.png) | preview 页面真截图（1480 宽视口，整页） |
| [`assets/`](assets/) | 5 张归一化素材（已裁透明留白、alpha 归一）：标题牌 / 卡框 / 按钮底 / 爪币 / 骰子 |
| [`source/reference.jpg`](source/reference.jpg) | 合成参考图原件备份（与 reference.jpg 相同） |
| `source/raw/*.raw.png` | 5 张 raw 切图原件（带透明留白；normalize 后才是 assets） |

**不包含**：游戏代码、字体文件、第三方素材、真实局内画面。素材来源的 raw 与生成脚本在 `../paw-dice-source/`（`raw/`、`reference.jpg`、`inspect-report.json`、`normalize-report.json`）与 `../tools/build_demo.py`。

## 2. 坐标系

| 项 | 值 |
|---|---|
| 画布 / 参考图 | **1170 × 2532 ref px**（整张都是画面） |
| 逻辑尺寸 | 390 × 844 pt（@3x，pt = ref px ÷ 3） |
| 720 宽设计坐标 | ref px × 0.615385 → 720 × 1558.15 |
| 设备 chrome | **无**：无黑边、刘海、状态栏、微信胶囊、Home 条 |
| rect 格式 | `[x, y, w, h]`，原点左上，单位=参考图像素 |
| text.rect | 该行字**有颜色墨迹**的外接框（Pillow alpha bbox；本页文字无描边），不是 CSS line box |

运行时缩放：`px = rect × (实际画布宽 / 1170)`；pt 设计 = `ref px ÷ 3`；720 设计 = `ref px × 0.615385`。

## 3. 图层与画法（`spec.layers`，数组顺序=绘制顺序，后画在上）

```
scene.base  全屏纯色底 #211744
scene.stage 圆角舞台 [72,214,1026,2144] r=120 #2E2263 + 6px 内描边 #4C3AA3
scene.confetti 14 颗彩纸圆点（舞台外深色边栏，含底部两颗）
hud         顶栏：hud.level（胶囊+文字）  hud.coin（胶囊+爪币图标+余额）
title       标题牌位图（烘焙「猫爪骰子铺」+「MEOW DICE SHOP」+ 徽章/星光/投影）
card        card.base 卡框 → card.emblem 骰子贴纸 → card.name 卡名 → card.desc 说明
promo       活动提示文字
cta         cta.bg 按钮底位图 → cta.label 按钮文字
footer      footer.hint 底部提示文字 → footer.steps（3 个步骤点）
```

> 硬投影烘焙在三个大素材右下（卡框 +12/+16、按钮 +10/+14、标题牌 +12/+16），并计入归一化后的 rect；居中/等距请按**本体**算，不要用含投影的 rect 中心（见 §5）。

### 3.1 节点表（rect 单位=ref px）

| 节点 id | 类型 | rect [x,y,w,h] | 说明 |
|---|---|---|---|
| `scene.base` | shape | `[0, 0, 1170, 2532]` | 形状 roundRect（radius=0 / fill=#211744）：全屏纯色底 #211744（无渐变、无位图、无 previewBackdrop，preview 可直接重画）。 |
| `scene.stage` | shape | `[72, 214, 1026, 2144]` | 形状 roundRect（radius=120 / fill=#2E2263 / stroke=#4C3AA3 6px）：居中的大圆角舞台底板：x 72..1098（宽 1026），y 214..2358（高 2144），r=120，6px 内描边。 |
| `scene.confetti` | group | `[38, 300, 1104, 2210]` | 分组：14 颗彩纸圆点，散布在舞台外的深色边栏（含底部 2 颗）；纯装饰。 |
| `confetti.01` | shape | `[44, 330, 26, 26]` | 　形状 roundRect（radius=13.0 / fill=#FFC53D）：背景彩纸圆点（舞台外）；真实实装可删或按活动换色。 |
| `confetti.02` | shape | `[1104, 300, 34, 34]` | 　形状 roundRect（radius=17.0 / fill=#FF6B57）：背景彩纸圆点（舞台外）；真实实装可删或按活动换色。 |
| `confetti.03` | shape | `[1118, 420, 12, 12]` | 　形状 roundRect（radius=6.0 / fill=#37D7B4）：背景彩纸圆点（舞台外）；真实实装可删或按活动换色。 |
| `confetti.04` | shape | `[38, 690, 16, 16]` | 　形状 roundRect（radius=8.0 / fill=#37D7B4）：背景彩纸圆点（舞台外）；真实实装可删或按活动换色。 |
| `confetti.05` | shape | `[1112, 760, 22, 22]` | 　形状 roundRect（radius=11.0 / fill=#FFC53D）：背景彩纸圆点（舞台外）；真实实装可删或按活动换色。 |
| `confetti.06` | shape | `[46, 1100, 30, 30]` | 　形状 roundRect（radius=15.0 / fill=#8D7BE0）：背景彩纸圆点（舞台外）；真实实装可删或按活动换色。 |
| `confetti.07` | shape | `[1120, 1420, 16, 16]` | 　形状 roundRect（radius=8.0 / fill=#FF6B57）：背景彩纸圆点（舞台外）；真实实装可删或按活动换色。 |
| `confetti.08` | shape | `[40, 1680, 22, 22]` | 　形状 roundRect（radius=11.0 / fill=#FFC53D）：背景彩纸圆点（舞台外）；真实实装可删或按活动换色。 |
| `confetti.09` | shape | `[1114, 1900, 28, 28]` | 　形状 roundRect（radius=14.0 / fill=#37D7B4）：背景彩纸圆点（舞台外）；真实实装可删或按活动换色。 |
| `confetti.10` | shape | `[52, 2190, 16, 16]` | 　形状 roundRect（radius=8.0 / fill=#FF6B57）：背景彩纸圆点（舞台外）；真实实装可删或按活动换色。 |
| `confetti.11` | shape | `[1104, 2280, 22, 22]` | 　形状 roundRect（radius=11.0 / fill=#FFC53D）：背景彩纸圆点（舞台外）；真实实装可删或按活动换色。 |
| `confetti.12` | shape | `[140, 2488, 12, 12]` | 　形状 roundRect（radius=6.0 / fill=#8D7BE0）：背景彩纸圆点（舞台外）；真实实装可删或按活动换色。 |
| `confetti.13` | shape | `[1030, 2470, 16, 16]` | 　形状 roundRect（radius=8.0 / fill=#FF6B57）：背景彩纸圆点（舞台外）；真实实装可删或按活动换色。 |
| `confetti.14` | shape | `[1010, 2502, 8, 8]` | 　形状 roundRect（radius=4.0 / fill=#37D7B4）：背景彩纸圆点（舞台外）；真实实装可删或按活动换色。 |
| `hud` | group | `[72, 96, 1026, 104]` | 分组：顶栏：左=关卡胶囊，右=爪币余额胶囊，同高 104、顶 y=96、中心线 y=148。 |
| `hud.level` | group | `[72, 96, 322, 104]` | 　分组：左上关卡胶囊（示例：第 3 关）。 |
| `hud.level.plate` | shape | `[72, 96, 322, 104]` | 　　形状 roundRect（radius=52 / fill=#3B2C82 / stroke=#6A56C9 5px）：纯色圆角胶囊，无渐变；与右侧余额胶囊同高同圆角。 |
| `hud.level.label` | text | `[147, 123, 172, 50]` | 　　文字「第 3 关」(`levelLabel`)：示例关卡文案，动态；按胶囊中心居中。 |
| `hud.coin` | group | `[812, 96, 286, 104]` | 　分组：右上爪币余额胶囊：左图标 + 右数字。 |
| `hud.coin.plate` | shape | `[812, 96, 286, 104]` | 　　形状 roundRect（radius=52 / fill=#35276F / stroke=#6A56C9 5px）：纯色圆角胶囊；爪币图标与其左内边距 8px、上下各 5px（垂直居中）。 |
| `hud.coin.icon` | image | `[820, 101, 94, 94]` | 　　位图 `assets/coin-paw.png`：原创爪币图标（assets/coin-paw.png，94×94 按 1:1 贴入，无拉伸）。 |
| `hud.coin.value` | text | `[932, 122, 149, 51]` | 　　文字「1,280」(`coinValue`)：示例余额 1,280（动态数据，带千分位逗号）；在图标右侧剩余区域居中。 |
| `title` | image | `[108, 305, 966, 294]` | 位图 `assets/title-plaque.png`：原创标题牌：珊瑚横幅 + 米色字「猫爪骰子铺」+ 深紫副标胶囊「MEOW DICE SHOP」+ 两侧猫爪徽章/星光/硬投影。文字已烘焙进位图，不要另排标题字。1:1 贴入 rect（横幅本体中心 x=585；rect 因右侧/底部星光与投影外延，rect 中心偏右约 6px，不要直接居中 rect）。 |
| `card` | group | `[184, 689, 814, 1058]` | 分组：主推骰子卡：卡框 → 骰子贴纸 → 卡名/说明文字；三颗星已烘焙在卡框底部。本体（不含硬投影）x 185..985, y 690..1730；card.base rect 因右侧/底部硬投影与 1px AA 外延，中心比本体右移约 6px。 |
| `card.base` | image | `[184, 689, 814, 1058]` | 　位图 `assets/card-base.png`：空卡框（含右下硬投影 +12/+16）：珊瑚渐变外框 + 米色内页 + 薄荷→天蓝画窗 + 空白米金名牌 + 3 颗烘焙金星。正文文字/骰子不在图里。 |
| `card.emblem` | image | `[411, 853, 350, 375]` | 　位图 `assets/die-tuna.png`：原创 3D 骰子贴纸（含地面软投影）；放在画窗内，主体中心比画窗几何中心高 4px（光学居中）。 |
| `card.name` | text | `[395, 1354, 380, 93]` | 　文字「金枪鱼骰」(`cardName`)：卡牌名（示例文案，可改）；落在烘焙名牌底板中心。 |
| `card.desc` | text | `[315, 1494, 540, 47]` | 　文字「掷出 3 个猫爪，奖励翻倍！」(`cardDesc`)：效果说明（示例文案，可改）；位于名牌与三颗烘焙星之间。 |
| `promo` | text | `[318, 1809, 533, 46]` | 文字「首掷半价 · 只到今天打烊」(`promoLine`)：活动提示（示例文案，可改）；卡框与按钮之间居中。 |
| `cta` | group | `[140, 1891, 900, 236]` | 分组：主按钮：空按钮底 + 另画文字。显示框 900×236 与素材自然尺寸有比例差，见 ISSUE-02；cta.bg.rect 因右侧/底部投影外延，rect 中心偏右/下，不要用 rect 中心对齐文字。 |
| `cta.bg` | image | `[140, 1891, 900, 236]` | 　位图 `assets/button-primary.png`：空按钮底（亮金渐变胶囊 + 右下硬投影 + 两端烘焙星点/高光）；显示框 900×236 是参考图实测框，素材原始比例见 assets.button-primary 与 ISSUE-02。 |
| `cta.label` | text | `[430, 1946, 310, 110]` | 　文字「开 掷！」(`buttonLabel`)：按钮文字「开 掷！」（示例文案）；居中于按钮本体，不含硬投影。 |
| `footer` | group | `[326, 2222, 518, 110]` | 分组：底部提示文案 + 三步教程步骤点（当前第 1 步）。 |
| `footer.hint` | text | `[326, 2222, 518, 41]` | 　文字「轻轻一点，掷出今天的幸运骰」(`footerHint`)：底部提示（示例文案）。 |
| `footer.steps` | group | `[527, 2318, 116, 14]` | 　分组：三个步骤点，中心线 y=2325，整体居中 x=585。 |
| `footer.step.1` | shape | `[527, 2318, 56, 14]` | 　　形状 roundRect（radius=7 / fill=#FFC53D）：步骤点：当前页=金色长条(56×14)，其余=紫色圆点(14×14)；纯装饰，点击逻辑由页面实现。 |
| `footer.step.2` | shape | `[599, 2318, 14, 14]` | 　　形状 roundRect（radius=7 / fill=#7E6BC4）：步骤点：当前页=金色长条(56×14)，其余=紫色圆点(14×14)；纯装饰，点击逻辑由页面实现。 |
| `footer.step.3` | shape | `[629, 2318, 14, 14]` | 　　形状 roundRect（radius=7 / fill=#7E6BC4）：步骤点：当前页=金色长条(56×14)，其余=紫色圆点(14×14)；纯装饰，点击逻辑由页面实现。 |

## 4. 字号 / 字体 / 颜色

字体**不随包分发**：合成参考图用本机 macOS 系统字体栅格化（中文 Hiragino Sans GB W6/W3；数字 Arial Rounded MT Bold），preview 在 macOS 上命中同名字体，其它平台回退。详见 ISSUE-01。`fontSize` 单位为 ref px；`designFontSize` = ref px × 0.615385（720 设计）。

| textStyle | 用在 | 示例文案 | fontSize (ref px) / design720 | 字重 | 字体族（近似） | 颜色 |
|---|---|---|---|---|---|---|
| `levelLabel` | `hud.level.label` | 「第 3 关」 | **52** / 32.0 | 800 | Hiragino Sans GB | `#FFE7B0` |
| `coinValue` | `hud.coin.value` | 「1,280」 | **58** / 35.69 | 400 | Arial Rounded MT Bold | `#FFF3D9` |
| `cardName` | `card.name` | 「金枪鱼骰」 | **96** / 59.08 | 900 | Hiragino Sans GB | `#2A1745` |
| `cardDesc` | `card.desc` | 「掷出 3 个猫爪，奖励翻倍！」 | **46** / 28.31 | 700 | Hiragino Sans GB | `#6B4E86` |
| `promoLine` | `promo` | 「首掷半价 · 只到今天打烊」 | **46** / 28.31 | 700 | Hiragino Sans GB | `#FFD766` |
| `buttonLabel` | `cta.label` | 「开 掷！」 | **116** / 71.38 | 900 | Hiragino Sans GB | `#2A1745` |
| `footerHint` | `footer.hint` | 「轻轻一点，掷出今天的幸运骰」 | **40** / 24.62 | 400 | Hiragino Sans GB | `#CBB8F2` |

**关键颜色**（完整 tokens 见 `spec.json.tokens`）：

| token | 值 | 用途 |
|---|---|---|
| `background-base` | `#211744` | 全屏底色（scene.base） |
| `stage-fill` | `#2E2263` | 圆角舞台底板（scene.stage） |
| `stage-edge` | `#4C3AA3` | 舞台 6px 内描边 |
| `chip-fill` | `#3B2C82` | 左上关卡胶囊填充（hud.level.plate） |
| `chip-coin-fill` | `#35276F` | 右上余额胶囊填充（hud.coin.plate） |
| `chip-edge` | `#6A56C9` | 两枚胶囊 5px 内描边 |
| `ink` | `#2A1745` | 墨紫描边/深色文字（卡名、按钮文字）；大部分描边烘焙在素材位图里 |
| `ink-deep` | `#150C2B` | 素材硬投影（卡框 +12/+16、按钮 +10/+14、标题牌 +12/+16）（烘焙在素材位图） |
| `level-text` | `#FFE7B0` | 关卡标签文字 |
| `coin-value` | `#FFF3D9` | 余额数字 |
| `card-name` | `#2A1745` | 卡名文字 |
| `card-desc` | `#6B4E86` | 卡面说明文字 |
| `promo-text` | `#FFD766` | 活动提示文字 |
| `button-label` | `#2A1745` | 主按钮文字 |
| `footer-hint` | `#CBB8F2` | 底部提示小字 |
| `step-active` | `#FFC53D` | 当前步骤点 |
| `step-idle` | `#7E6BC4` | 未激活步骤点 |
| `gold` | `#FFC53D` | 金币/按钮/星星主色系（烘焙在素材）+ 当前步骤点 fill |
| `coral` | `#FF6B57` | 标题牌横幅、骰子圆点、卡框渐变主色（烘焙在素材） |
| `mint` | `#37D7B4` | 画窗渐变、彩纸圆点（烘焙在素材位图） |

## 5. 居中 / 对齐 / 间距（实测，数字与 `layoutRelations` 一致）

- **`center-spine`**（alignment）：中轴 x=585：标题牌横幅本体、卡框本体（x 185..985）、卡名、说明、活动提示、主按钮本体、按钮文字、底部提示、步骤点组全部水平居中。实测本体/文字中心：标题横幅 585.0、卡框本体 585.0、卡名 585.0、说明 585.0、活动提示 584.5、主按钮本体 585.0、按钮文字 585.0、底部提示 585.0、步骤点 585.0；最大偏差 0.5px（整数落点舍入）。⚠ 三个大素材的 rect 含右下硬投影/AA 外延，rect 几何中心偏右：title=591.0、card.base=591.0、cta.bg=590.0；不要直接用 rect 居中。
- **`hud-row`**（alignment）：顶栏一行：左关卡胶囊 [72, 96, 322, 104]、右余额胶囊 [812, 96, 286, 104]，同高 104、同顶 y=96、同底 y=200，中心线 y=148.0；左右外边距均 72px（72）。关卡文字墨迹 [147, 123, 172, 50]，中心 x=233.0（胶囊中心 233.0）。爪币图标 94×94 1:1 放于胶囊左上偏移 (8, 5)、下留 5px；余额数字墨迹 [932, 122, 149, 51] 中心 x=1006.5，左距图标 18.0px、右距胶囊边 17.0px。
- **`card-internals`**（alignment）：卡框本体 800×1040（x 185..985, y 690..1730；card.base.rect = [184, 689, 814, 1058] 含右下硬投影与 AA 外延）。内部全部按本体中轴 x=585 居中：画窗 [243..927, 748..1308]（中心 585, 1028）；骰子贴纸 rect [411, 853, 350, 375]，其主体（不含地面投影）中心 (585,1024)，比画窗中心高 4px（投影在下方，光学居中）；名牌底板 [281..889, 1342..1458] 中心 (585,1400)，卡名墨迹 [395, 1354, 380, 93] 中心 (585.0,1400.5)；说明墨迹 [315, 1494, 540, 47] 中心 (585.0,1517.5)；三颗烘焙金星圆心 x=491/585/679、y=1612。
- **`cta-alignment`**（alignment）：主按钮显示框 cta.bg.rect [140, 1891, 900, 236] = 900×236（素材自然 892×252，被轻微压扁拉宽，见 ISSUE-02）；rect 中心 (590.0,2009.0)，按钮本体（不含右下硬投影）中心 (585.0,2002.4)。文字墨迹 rect [430, 1946, 310, 110] 中心 (585.0,2001.0)，与本体重心偏差 (0.0,-1.4)px。居中文字请按本体中心，不要用 rect 中心。
- **`vertical-rhythm`**（vertical-rhythm）：纵向节奏（ref px，从上到下）：HUD 96–200 → 舞台顶 214 → 标题牌 rect 305–599（距 HUD 105.0；横幅本体顶 y=348）→ 卡框本体 690–1730（间隙 91.0；rect 底 1747）→ 活动提示 1809–1855（距本体 79.0）→ 主按钮 rect 1891–2127（间隙 36.0；本体约 1892–2113）→ 底部提示 2222–2263（距 rect 底 95.0）→ 步骤点 2318–2332（间隙 55.0）。舞台 [72, 214, 1026, 2144]：顶距 HUD 14.0，底距步骤点 26.0，距画布底 174.0；画布顶到 HUD 96.0。
- **`footer-steps`**（spacing）：三个步骤点同中心线 y=2325：当前页金色长条 56×14（x 527..583），其后两颗圆点 14×14（x 599..613、629..643），间距均 16px；整体 x 527..643，中心 x=585.0。
- **`baked-shadow-centering`**（pitfall）：硬投影烘焙在素材里并计入归一化 rect：card.base rect 中心 (591.0,1218.0) 比本体中心 (585,1210.0) 右移 6.0、下移 8.0px；cta.bg rect 中心 (590.0,2009.0) 比本体中心 (585.0,2002.4) 右移 5.0、下移 6.6px；title rect 中心 (591.0,452.0) 比横幅本体中心 (585,441.0) 右移 6.0px（右侧星光/投影外延）。排版/居中请用本体几何。

## 6. 素材清单与来源

所有素材均为 **本示例原创自绘（合成 raw）**，经 `artkit.py normalize` 处理：`alpha<16 → 0`、`alpha>=250 → 255`、裁到非透明内容。**raw 带透明留白、归一化后尺寸更小**——这就是 raw 与 assets 的尺寸差（trim）来源。

| asset id | 输出 (assets/) | 归一化尺寸 | raw (source/raw/) | raw 尺寸 | trim [x,y,w,h] | 显示框 / 比例 | 内容与烘焙情况 |
|---|---|---|---|---|---|---|---|
| `title-plaque` | [`assets/title-plaque.png`](assets/title-plaque.png) | **966×294** | [`source/raw/title-plaque.raw.png`](source/raw/title-plaque.raw.png) | 1080×400 | `[63, 49, 966, 294]` | `[108, 305, 966, 294]` 1:1 | 原创标题牌：珊瑚横幅 + 米色描边字「猫爪骰子铺」+ 深紫副标胶囊「MEOW DICE SHOP」+ 两侧猫爪徽章、四角星光、硬投影（+12/+16）。标题/副标文字已烘焙，无字体依赖。归一化 966×294，参考图按 1:1 贴入 rect [108/305/966/294]（横幅本体中心在 x=585；rect 中心因星光/投影外延偏右，见 layoutRelations.baked-shadow-centering）。 |
| `card-base` | [`assets/card-base.png`](assets/card-base.png) | **814×1058** | [`source/raw/card-base.raw.png`](source/raw/card-base.raw.png) | 936×1196 | `[47, 47, 814, 1058]` | `[184, 689, 814, 1058]` 1:1 | 原创空卡框：外框 800×1040（珊瑚渐变 + 14px 墨紫描边）+ 米色内页 + 薄荷→天蓝渐变画窗 + 云朵/星光 + 空白米金名牌底板(608×116) + 底部 3 颗金星；含右下硬投影（+12/+16）后归一化为 814×1058。卡名/说明与骰子是分开的节点，不在本图里；1:1 贴入 rect [184/689/814/1058]。 |
| `button-primary` | [`assets/button-primary.png`](assets/button-primary.png) | **892×252** | [`source/raw/button-primary.raw.png`](source/raw/button-primary.raw.png) | 1016×376 | `[47, 47, 892, 252]` | `[140, 1891, 900, 236]` → ×1.009 / ×0.937，长宽比差 **+7.7%** ⚠ ISSUE-02 | 原创空主按钮底：亮金渐变胶囊（本体 880×236，r=118）+ 14px 墨紫描边 + 顶部高光 + 两端烘焙星点 + 右下硬投影（+10/+14）；无文字。⚠ 参考图显示框 rect [140/1891/900/236] = 900×236，素材归一化自然尺寸 892×252：横向 ×1.009、纵向 ×0.937，显示长宽比素材宽 7.7%（参考图把按钮轻微压扁拉宽）。要 1:1 复现参考图就按 rect 拉伸绘制；要保素材比例则用 892×252 居中并下移文字（见 ISSUE-02）。 |
| `coin-paw` | [`assets/coin-paw.png`](assets/coin-paw.png) | **94×94** | [`source/raw/coin-paw.raw.png`](source/raw/coin-paw.raw.png) | 180×180 | `[43, 43, 94, 94]` | `[820, 101, 94, 94]` 1:1 | 原创爪币图标：金色渐变圆币 + 7px 墨紫外描边 + 内圈 + 高光弧 + 深棕猫爪压印；归一化 94×94，在 HUD 余额胶囊内 1:1 显示 rect [820/101/94/94]。 |
| `die-tuna` | [`assets/die-tuna.png`](assets/die-tuna.png) | **350×375** | [`source/raw/die-tuna.raw.png`](source/raw/die-tuna.raw.png) | 536×536 | `[94, 106, 350, 375]` | `[411, 853, 350, 375]` 1:1 | 原创 3D 骰子贴纸（卡面主视觉）：奶油色正面 + 金色顶面 + 珊瑚右侧面 + 三颗珊瑚色圆点 + 半透明地面软投影；无文字。归一化 350×375，按 1:1 贴入卡面画窗 rect [411/853/350/375]（骰子主体中心放在 (585, 1024)，比画窗几何中心高 4px，地面投影落在下方）。 |

`sha256` / `bytes` / `sourceSha256` / 完整 `ops` 见 `spec.json.assets`；inspect 与 normalize 的机器可读报告在 `../paw-dice-source/inspect-report.json`、`normalize-report.json`。

## 7. 待确认（`openIssues`，完整文案见 spec.json，preview 底部同步显示）

- **ISSUE-01**（medium）**字体未随包分发，字形与墨迹依赖系统字体栈** — 合成参考图的文字全部用本机 macOS 系统字体栅格化：中文 = Hiragino Sans GB（W6/W3），数字 = Arial Rounded MT Bold。字体文件不放进仓库（授权与体积原因），assets 里没有 font 素材；preview 在 macOS Chrome 上能命中同名字体，其它平台会回退到 PingFang/微软雅黑/Noto 等，墨迹宽高可能差几 px～十几 px。 → 建议：实现时按各 text.rect 的中心与墨迹宽高校准（别假设 CSS line box）；需要跨平台像素级一致时，请自备有授权的字体文件或改用设计交付的字体。
- **ISSUE-02**（medium）**主按钮显示框与素材自然尺寸比例不一致（示例里故意保留的素材/参考冲突）** — button-primary 归一化后自然尺寸 892×252，而参考图/本 spec 的显示框 cta.bg.rect = 900×236：横向 ×1.009、纵向 ×0.937，显示长宽比素材宽 7.7%（纵向被压扁）。这是本合成示例为演示 artkit 对「素材/参考冲突」的记录能力而故意保留的设定；其余素材（标题牌、卡框、骰子、爪币）都是 1:1。 → 建议：二选一，需要实现方/设计拍板：① 要 1:1 复现参考图 → 按 900×236 绘制并按本 spec 的 cta.label.rect 放文字；② 要保素材比例 → 用自然尺寸 892×252 贴在 rect [144, 1891, 892, 252]，按钮本体中心变为 (585.0,2010.0)，文字垂直中心随之比现在下移 7.6px。不要静默拉伸而不记录。
- **ISSUE-03**（low）**文案与数值是示例静态数据，需换成真实状态** — 「第 3 关」「1,280」「金枪鱼骰」「掷出 3 个猫爪，奖励翻倍！」「首掷半价 · 只到今天打烊」「开 掷！」「轻轻一点，掷出今天的幸运骰」与步骤点都是合成示例；参考图只展示这一种状态，没有长文案/大数字/无余额等适配稿。 → 建议：实装时从游戏状态取数；数字变宽时向左扩展、保持右侧约 20px 内边距；卡名/说明变长时可按墨迹宽缩放或换行，并保持中心对齐；步骤点当前页随教程进度切换。
- **ISSUE-04**（low）**标题牌/卡框的一部分文字与装饰已烘焙进位图，不利于改文案与本地化** — title-plaque 烘焙了「猫爪骰子铺」与「MEOW DICE SHOP」；card-base 烘焙了 3 颗金星、名牌底板、画窗云朵/星光与硬投影；button-primary 的星点、高光、描边与硬投影也在位图里。只有关卡标签、余额、卡名、说明、活动提示、按钮文案、底部提示是独立 text 节点。 → 建议：本示例保持现状（位图原样贴回即可重建）；若要换品牌名/语言/星级，需让美术按相同画布重出标题牌与卡框，或把烘焙元素拆成独立图层。
- **ISSUE-05**（low）**preview 重建与参考图为近似，不是像素级一致** — 合成参考图的纯色形状（底、舞台、胶囊、彩纸、步骤点）经 Pillow 3× 超采样后缩小；preview.html 用浏览器 canvas 直接画形状与系统字体，并把 button-primary 从自然尺寸插值拉伸到 900×236；参考图另有 JPEG 压缩噪声。两者肉眼接近但逐像素比较会有抗锯齿/字缘差异。 → 建议：把 spec 坐标/尺寸/颜色当作唯一真源；像素验收只对参考图（或实机截图）做，不要用 preview 截图替代参考图；需要量化差异时可再用仓库的 preview QA 脚本。

## 8. 实现注意（`implementationNotes` 摘要）

- 画布 1170×2532 ref px（390×844 pt @3x）。所有 rect 是参考图像素，[x,y,w,h]，原点左上；720 宽设计 = ref px × 0.615385，pt = ref px ÷ 3。
- 按 spec.layers 数组顺序绘制（嵌套 children 也按数组顺序）。背景完全由 3 个 shape 层（纯色底 + 圆角舞台 + 14 颗彩纸圆点）构成，无背景位图、无 previewBackdrop，可直接照画。
- 没有设备 chrome（无黑边、刘海、状态栏、微信胶囊、Home 条），也没有实时局内画面；参考图整张就是本页面。
- text 节点全部是另画的活字（关卡标签 / 余额 / 卡名 / 说明 / 活动提示 / 按钮文字 / 底部提示）；title-plaque 里的中英文标题是烘焙的，不要重复排。
- text.rect 是墨迹外框（Pillow alpha bbox，无描边），不是 CSS 行盒。所有 text 节点 align=center，水平居中按 rect 中心；垂直居中按所在本体（胶囊 / 名牌 / 按钮本体）的中心。
- 硬投影与 AA 外延会进入归一化 rect：card.base、cta.bg、title 的 rect 中心比本体中心偏右 5–6px（见 layoutRelations.baked-shadow-centering）；贴图用 rect 的 x/y，但居中/对齐用本体几何，不要用 rect 中心。
- button-primary 显示框 900×236 与素材自然尺寸 892×252 不一致（长宽比差 7.7%），见 ISSUE-02，需拍板；其余素材 1:1。
- 余额 1,280、关卡 3、卡名与所有文案均为示例数据；实装接真实状态并保留居中/右内边距规则（ISSUE-03）。
- 字体不随包分发（系统字体只栅格化进合成图）；按 text.rect 校准，跨平台差异见 ISSUE-01。
- 所有图形/配色/文案为本仓库原创合成（见 examples/tools/build_demo.py），无第三方素材；可自由用于本仓库的演示与测试。

## 9. 复现与验证

```bash
# 一键重建：raw 素材 + reference + spec.json + README + check/build + 浏览器截图
python3 examples/tools/build_demo.py

# 仅校验 / 仅重生成标注与 preview（改 spec 后）
python3 skill/scripts/artkit.py check examples/paw-dice-spec
python3 skill/scripts/artkit.py build examples/paw-dice-spec
python3 skill/scripts/artkit.py inspect examples/paw-dice-source/raw
```

最近一次 `artkit.py check` 输出：

```text
spec: 猫爪骰子铺 · 合成示例（paw-dice） | 41 nodes, 5 assets
RESULT: PASS
```

截图（真机无头 Chrome 打开 `preview.html` 现截，不是手工画的示意图）在 `../screenshots/`：`paw-dice-reference.jpg`、`paw-dice-annotated.png`、`paw-dice-annotated-detail.png`、`paw-dice-preview.png`、`paw-dice-rebuilt.png`。

## 10. 原创与合成声明

- 品牌「猫爪骰子铺 / MEOW DICE SHOP」、卡牌「金枪鱼骰」、所有文案、配色、图形（标题牌、卡框、按钮、爪币、骰子、背景与彩纸）均为本仓库示例原创，由 `examples/tools/build_demo.py` 用 Pillow 以几何/渐变/文字栅格化生成。
- 参考图不是真实设备截图，而是同一脚本按本 spec 的布局合成的整屏图；raw 素材由同一脚本的矢量式绘制函数生成后加透明留白。
- 只把系统字体（Hiragino Sans GB / Arial Rounded MT Bold）栅格化进合成图，不复制、不打包字体文件；其它平台预览会回退系统字体。

