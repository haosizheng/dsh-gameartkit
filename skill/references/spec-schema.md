# artkit spec.json 结构（schema: `artkit-spec/1`）

`spec.json` 是整个规格包的**唯一真源**；`README.md` 是它的人话摘要；`preview.html`、`reference/annotated.png`、局部标注图和 `reference/grid.png` 由 `artkit.py build` 生成。本页是写 spec 的格式与语义说明；文末列出 `check`/`build` 实际校验哪些、不校验哪些。工具会忽略它不认识的额外字段，但**不要改动既有字段的语义**或依赖“虚构校验项”。

## 顶层

```json
{
  "schema": "artkit-spec/1",
  "id": "settings-dialog",
  "title": "设置弹层（示例名）",
  "description": "一句话：这是什么屏 / 什么状态。",
  "createdAt": "2026-01-01",
  "coordinateSystem": {},
  "tokens": {},
  "typography": {},
  "inputs": [],
  "reference": {},
  "assets": {},
  "layers": [],
  "layoutRelations": [],
  "openIssues": [],
  "implementationNotes": [],
  "existingImplementation": {},
  "screenTreatment": {},
  "previewBackdrop": {},
  "annotationCrops": []
}
```

交付规格包应包含：`schema / id / title / coordinateSystem / typography / inputs / reference / assets / layers / layoutRelations / openIssues / implementationNotes`。按页面需要再加 `description / tokens / existingImplementation / screenTreatment / previewBackdrop / annotationCrops` 等。`check` 做的是机械校验（见文末），缺少可选项不代表已验证；`schema` 不是 `artkit-spec/1` 时只打印 warning，不会自动阻止（请务必写对）。

### coordinateSystem

```json
{
  "unit": "ref px",
  "width": 1170,
  "height": 2532,
  "rectFormat": "[x, y, w, h]；原点左上；单位=参考图像素",
  "dpr": 3,
  "logicalSize": {"width": 390, "height": 844, "unit": "pt/css px"},
  "design720": {"width": 720, "height": 1558.15, "factorFromReference": 0.615385},
  "contentArea": {"rect": [0, 0, 1170, 2532], "note": "可绘制区域；设备黑边/系统条不算 UI"},
  "conversion": "pt = ref px ÷ dpr；设计坐标 = ref px × designW / refW；运行时 = ref px × runtimeW / refW"
}
```

- 所有 `rect` 都是**参考图原始像素** `[x, y, w, h]`（左上原点），不随运行时缩放变化。
- `width/height` 是参考画布尺寸，也是 `qa_preview.py` 的对比分辨率；必须为正数。`dpr`、`logicalSize`、`design720`、`contentArea`、`conversion` 是给测量/实现/预览用的说明字段（preview 顶部徽标会用 `logicalSize` 和 `dpr`）；按实际项目写，不要编造。
- 若参考图带设备黑边/系统条：在 `contentArea`（或 README）写清可绘区域与“这些不是 UI，不要画”。整张都是画面时 `contentArea` 可就是整张。

### reference 与 inputs

```json
"reference": {"file": "reference/reference.png", "size": [1170, 2532], "sha256": "…"},
"inputs": [
  {"file": "source/reference-original.png", "kind": "reference", "format": "PNG", "size": [1170, 2532], "sha256": "…"},
  {"file": "source/raw-title.png", "kind": "prior-cutout-title", "format": "PNG", "size": [800, 200], "sha256": "…"}
]
```

- 用户给的原始文件原样备份到 `source/`，**不放** `assets/`；`inputs` 记录来源文件、真实格式/尺寸/hash 与来源类型。
- `kind` 是说明性标签，可自由取值；建议用 `reference`、`prior-cutout-*`、`reused-existing-source`、`extracted-from-reference`、`old-design-archive`（旧稿只存档，不作为目标）。
- `reference.file` 必须在包内存在；`build` 用它画标注，`qa_preview.py` 用它对比。参考图文件放 `reference/`，不要用 `source/` 里的原件路径代替（除非你确实把参考放在那里并保持一致）。

### assets

`assets` 是对象，key 是节点要引用的 asset id：

```json
"assets": {
  "dialog-title": {
    "file": "assets/dialog-title.png",
    "size": [820, 140],
    "kind": "provided-normalized",
    "source": "source/raw-title.png",
    "sourceSize": [900, 200],
    "trim": [40, 30, 820, 140],
    "ops": ["alpha<16 → 0", "alpha>=250 → 255", "trim transparent border"],
    "evidence": "measured",
    "notes": "标题字已烘焙在图内；无动态内容。",
    "sha256": "…",
    "bytes": 12345
  },
  "display-num-font": {
    "file": "assets/fonts/display-num.ttf",
    "kind": "font",
    "fontFamily": "DisplayNum",
    "fontWeight": "800",
    "source": "project/assets/fonts/display-num.ttf",
    "sha256": "…"
  }
}
```

要求与语义：

- 位图 asset 必须写 `file`（包内相对路径，正斜线，不用绝对路径/`..`）、`size`（实际 `[w, h]`）、`sha256`；规范/复用/反推的素材还应写 `source`（来源：输入文件名、项目相对路径或说明）、`sourceSize`（原始尺寸）、`trim`（裁掉的 `[x,y,w,h]`，由 normalize 输出）、`ops`（做过什么处理）与 `notes`。**check 只在实际写出的值不一致时报错；不写 `sha256`/`source` 不会被它拦住，但交付必须写全。**
- `kind` 建议值：
  - `provided-normalized`：用户给的切图经 normalize/裁边后得到；
  - `reused-existing-source`：从项目/历史投递找回并复用的旧素材；
  - `extracted-from-reference`：从参考图像素反推抠出的候选（写 `sourceRect`；JPEG 边缘/字形可能糊，不是原始美术）；
  - `derived-preview-only`：仅用于 preview 的近似底图/inpaint 等，**永远不是正式素材**；
  - `font`：字体文件（`.ttf/.otf/.woff/.woff2`）。
- **字体 asset**：`file` 以 `.ttf/.otf/.woff/.woff2` 结尾或 `kind:"font"` 即按字体校验（只查存在 + 已写出的 sha，不 `Image.open`），不要求 `size`。`fontFamily` 是加载/绘制用字体族名（preview 用 `FontFace(a.fontFamily || id, url(file))`）；`typography[*].fontFamily` 必须对上它。字体许可证/来源写进 `source`/`notes`。
- `notes` 老实写：文字是否烘焙在素材里、缺什么、与参考的色差/比例差、是否有水印/旧文案。图片是预览垫图还是正式素材靠 `kind` + `notes` 区分，不靠文件名猜。
- **可选证据标签**：可在 asset/typography 条目/节点/`layoutRelations`/`openIssues` 里加 `"evidence": "measured" | "screenshot" | "inferred" | "assumed"`（或 `"confidence"` 等自定字段）说明依据等级。它不是 check 校验的必填字段，不替代上面的必填项；不确定的必须同时进 `openIssues`。

### tokens

自由结构，用于把测量到的颜色/圆角/描边汇总给实现者；不参与渲染/校验。

```json
"tokens": {
  "colors": {
    "overlay-dim": {"hex": "#10131C", "alpha": 0.72, "usage": "全屏压暗；来源：实测/现有代码", "evidence": "measured"},
    "label-ink": {"hex": "#2B2A33", "usage": "按钮文字"}
  },
  "radii": {"primary-button": 47},
  "strokes": {"primary-button": {"width": 9, "color": "#453A2E", "confidence": "measured"}}
}
```

- 颜色从参考图取中位色/主色聚类，JPEG 噪声下不必写过度精密的数。
- 纯色 `shape` 节点用字面 hex 填 `fill/stroke`；`tokens` 只是说明/对照。图片里烘焙的颜色写“在 `xxx.png` 内”，不是可运行时改的变量。

### typography

```json
"typography": {
  "meta": {
    "fontFamily": "未知/系统字体栈说明",
    "fontSizeBasis": "fontSize 单位=ref px；designFontSize=设计坐标值；估算依据（墨迹高度/现有代码）",
    "inkRectDefinition": "text 的 rect=参考图墨迹外框（含描边），不是 CSS line box"
  },
  "buttonLabel": {
    "fontSize": 54, "designFontSize": 33.23, "fontWeight": 700,
    "color": "#2B2A33", "lineHeight": null, "evidence": "inferred",
    "note": "现有实现用系统字重；字体替代会有几 px 墨迹差，用 text.rect 校。"
  },
  "bigNumber": {
    "fontSize": 118, "designFontSize": 72.62, "fontWeight": 800,
    "fontFamily": "DisplayNum", "color": "#F6E7C8",
    "strokeColor": "#2A2520", "strokeWidth": 13, "designStrokeWidth": 8,
    "evidence": "measured"
  }
}
```

- 每个 `type:"text"` 节点的 `textStyle` 必须在 `typography` 里有同名键（`meta` 也不例外；不要拿 `meta` 当实际样式）。check 在缺键时给 **warning**，但交付前必须补真。
- `fontSize` 一律 **参考 px**；建议同时记 `designFontSize`（设计坐标字号）避免换算错。`fontWeight`、`color`、`strokeColor`、`strokeWidth`（ref px）供实现/preview 使用；`designStrokeWidth` 只是辅助记录。
- `fontFamily` 可选：写 `assets` 里字体 asset 的 `fontFamily` 时 preview 会优先加载并加回退栈；不写则用系统字体栈。字体未知就写“近似类别 + 建议的现有字体栈”，字号估算写进 `meta`/`note`。
- preview 默认把 `text.rect` 当作**包含描边的墨迹外框**，用 Canvas `actualBoundingBoxAscent/Descent` 把墨迹中心对齐 `rect` 中心，并自动留半个描边。`lineHeight`、`letterSpacing` 当前 preview 不消费，仅作说明。

### layers（嵌套树；数组顺序=绘制顺序，后画在上）

每个节点都必填：`id`（全树唯一，建议点号层级如 `dialog.price.value`）、`type`（`group`/`image`/`shape`/`text`）、`rect`（`[x,y,w,h]` 参考 px，数值有限，`w/h>0`，落在 `coordinateSystem` 画布内）。建议写 `role`/`notes` 便于阅读与实现。

- **group**：必须有非空 `children`；`rect` 必填（`check` 对每个节点都要求 rect；`build` 也用它画分组虚线框/统计），一般取子树外接框。group 本身不绘制；子节点超出父 rect 超过 8px 时 check 给 warning。group 可带 `opacity`（preview 会乘到子节点）。
- **image**：

```json
{"id": "dialog.title", "type": "image", "role": "title",
 "rect": [175, 380, 820, 140], "asset": "dialog-title",
 "notes": "显示框即参考图实测；素材自然比例与显示框差异见 openIssues。"}
```

  - `rect` 是图片在参考图里的**显示框**；preview 以 `ctx.drawImage(img, x, y, w, h)` **铺满**（非等比）。脚本不读取 `fit` 之类字段；若要采用等比备选，把证据/选择写进 `notes`/`openIssues`，实现再按确认后的口径放。
  - `asset` 必须是 `assets` 里存在的 id（前缀只给存在的 id，别写文件路径）。
- **shape**：

```json
{"id": "dialog.plate", "type": "shape", "shape": "roundRect", "role": "surface",
 "rect": [44, 297, 355, 117], "radius": 58.5, "fill": "#E8C9A0",
 "stroke": {"color": "#3B2F26", "width": 8, "align": "inside"},
 "opacity": 0.72, "notes": "rect 含描边；描边宽度实测 ±1px。"}
```

  - `rect` = **含描边的外框**，描边画在框内：preview 把路径向内缩进 `stroke.width/2`（圆角同步按 `radius - width/2`）。`fill` 可省略；`stroke` 可省略（但不能两者都无，否则 check warning）。`opacity` 可选（0–1，globalAlpha）。`radius` 是外轮廓圆角（ref px）。
  - `shape` 是描述值；当前 preview 实际统一按圆角矩形路径绘制，非 `roundRect` 的特殊几何（圆、多边形、异形）需要实现侧自行映射，并在 notes 说明。
- **text**：

```json
{"id": "dialog.confirm.label", "type": "text", "role": "label",
 "text": "确认", "rect": [300, 640, 160, 70], "textStyle": "buttonLabel",
 "align": "center", "rectSemantics": "ink-bbox (incl. stroke if any)",
 "notes": "动态文案；按墨迹总宽居中。"}
```

  - `rect` = **墨迹框**（有颜色的字迹外接框，含描边；不是字体 line box/行距框）。`align` 常为 `left/center/right`，preview 按它决定水平锚点并把墨迹垂直中心对齐 rect 中心。
  - `text` 是参考图显示时的示例内容；动态数据在 `notes` 说明运行时来源/居中规则，不要把示例值硬编码进实现。
- **未知 `type` 会被 check 报 ERROR**。

### layoutRelations（位置关系，不要只列 rect）

数组，每项建议：

```json
{
  "id": "title-center", "kind": "alignment",
  "subject": "dialog.title", "target": "canvas",
  "measured": {"subjectCenterX": 585, "canvasCenterX": 585, "deltaPx": 0},
  "evidence": "measured",
  "statement": "标题中心与画布中心对齐；实测 0px。"
}
```

至少覆盖：画布中轴居中/偏移几 px；同组重复元素是否同宽同高、间距/节奏；内部元素相对父容器对齐/边距；垂直节奏（顶到底、间隙）；违反直觉/可疑的偏移；动态文本的居中规则。数字要能与你写的 rect 算得出来，别自相矛盾。**check 不校验此数组的内容/数学。**

### openIssues

```json
{"id": "ISSUE-01", "severity": "high", "topic": "短标题",
 "detail": "实测/依据/差异有多大；证据在哪（区域、像素、素材）。",
 "evidence": "measured",
 "suggestion": "建议怎么处理；哪些必须让用户拍板；别编造用户已决定。"}
```

`severity` 建议 `high|medium|low`。至少写：参考与素材的冲突（颜色、长宽比/拉伸 %、错字/缺字）、从参考反推或复用的素材、字体/字号不确定、只给静态状态/无适配说明、疑似 bug 的偏移、旧稿与本次参考冲突。用户已明确决定的口径写清“已确认…”，不要反复挂成未决；没决定的保留并提问。**check 只查它是数组（若存在），不校验条目字段。**

### implementationNotes / existingImplementation / screenTreatment / previewBackdrop / annotationCrops

- `implementationNotes`：字符串数组，给实现方的硬注意（z 序、烘焙字、动态数据、不要画什么、字体/坐标注意）。check 只查是数组。
- `existingImplementation`：仓库已实装时用于对账，建议 `{file, layoutFunction, drawFunction, note}`；没有可省。内容为说明，不参与 check/build。
- `screenTreatment`：浮层类页面专用，说明底是什么、压暗怎么叠、layers 画哪层：
  - `backdrop`（例如实时局内画面 + 现有 HUD）、`order`（例如 live → dim → layers）、
  - `dim`：`{rect:[0,0,W,H], fill:"#10131C", alpha:0.72, source:"实测或现有代码位置"}`、
  - `note`：哪些可见但不归 layers 画、哪些背景元素不可打包。preview 不消费它，实装必须遵循。
- `previewBackdrop`：`{asset:"background-plate", rect:[0,0,W,H]}`，只给 preview 用的近似垫图（asset 建议 `derived-preview-only`）。preview 在黑色底之后、layers 之前按 rect 画它；**它不是正式素材，不要放进 layers，也不要让实现把它当背景**。
- `annotationCrops`：`[{name:"annotated-detail.png", rect:[x,y,w,h], scale:1.5}]`，`build` 从 `annotated.png` 裁 `rect` 区域、按 `scale`（默认 1.5）缩放后写到 `reference/<name>`。`name` 必须是 `reference/` 内的相对路径（不能绝对路径/跳出目录）；`rect` 宽高需 >0、`scale` 为正数。check 不校验条目内容，build 会报错。
- `README.md`：人话摘要，建议包含 30 秒要点、文件地图、坐标系与换算、绘制顺序、节点 rect 表、对齐/间距、字号/颜色、素材清单与来源、待确认（openIssues）、不属于本页的元素、命令。数字以 spec 为准。可选 `HANDOFF.md`（给别的会话的可复制提示词）。

## 产物与 preview 契约

- `artkit.py build <spec_dir>`：先跑与 `check` 相同的不变量校验；有 ERROR 时列出并返回 1、**不写任何文件**。通过后生成 `reference/annotated.png`（参考图+彩色框/短标签；group 虚线；id 恰为 `background` 的节点不画框但仍在预览中绘制）、`annotationCrops` 对应的 `reference/<name>`、`reference/grid.png`（100px 网格）、`preview.html`。
- `build` **不生成** `reference/rebuilt.png`。若需要它（例如深度 QA 的 `--use-rebuilt` 回退），另行把预览重建图导出为该文件；它必须与 `coordinateSystem` 同尺寸，且要自己负责其时效性。
- `preview.html`：自包含、内嵌当前 spec（`<script id="specData">`），可离线 `file://` 打开；左侧参考图+可点标注框/节点列表，右侧 `#rebuilt` 画布按 spec 重建，旁边有选中节点 JSON、`openIssues` 列表。字体 asset 用 FontFace 加载；文字使用指定/系统回退字体，所以与参考字形可能略有差异——这是核对数据用的预览，不是实机截图。修改 `spec.json` 后必须重跑 `build`（+ `check`），不要手写一份与 spec 打架的 HTML。

## check 实际校验什么（以当前脚本为准）

`check` 返回 `0` 表示 PASS（无 ERROR；warning 不阻止），`1` 表示有 ERROR/Fail，路径不存在/不是目录/缺 `spec.json`/JSON 损坏或顶层不是对象等读取错误返回 `2`。**不通过就改到 PASS**；warning 也尽量清掉。

- **结构/类型**：`schema` 不等于 `artkit-spec/1` 只打印 warning；`coordinateSystem` 必须是对象且 `width/height` 为正数；`typography`/`assets` 若存在必须是对象；`inputs`/`layers`/`layoutRelations`/`openIssues`/`implementationNotes`/`annotationCrops` 等若是非 `null` 的非数组会报错；`reference` 必须是对象；`inputs[*]`、`assets[*]`、节点必须是对象；`children` 必须是数组。畸形结构会得到 ERROR 而不是 traceback。
- **assets**：`file` 必须是非空字符串且文件存在；位图：实际尺寸必须等于记录的 `size`（未写/不等即 ERROR）、`sha256` 只有在写了且与文件不符时才 ERROR；字体（`kind:"font"` 或扩展名 `.ttf/.otf/.woff/.woff2`）：只查文件存在 +（若写了）sha，不做图片解码。不校验 hash 是否写全、不校验 `kind/source/notes`。
- **inputs**：缺文件、缺 `file` 或（写了 `sha256` 时）hash 变了 → **warning**。
- **reference**：`reference.file` 不存在、sha 不符、size 与图片实际尺寸不符、图片打不开 → **warning**。
- **layers 节点**：缺 id / id 重复 / rect 不是 4 个有限数字 / 宽高 ≤0 / 超出画布 / 未知 type / image 引用不存在的 asset / text 缺 `text` → **ERROR**；text 的 `textStyle` 不在 `typography`、shape 既无 fill 又无 stroke、空 group、子节点超出父节点 rect 超过 8px → **warning**。
- **不校验**：`layoutRelations` 的内容与数学、`openIssues` 条目字段、`tokens`、`typography` 的具体字号/颜色/字体名是否正确、字体是否真的装好、`text.rect`/其他 rect 是否量准、README 数字与链接、`screenTreatment`/`previewBackdrop`/`implementationNotes` 的内容、theme/审美/版式正确性、实机实现是否符合规格。这些靠你和后续验证。`build` 通过校验也不等于这些正确。
