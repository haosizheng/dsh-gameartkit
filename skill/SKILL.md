---
name: gameartkit
description: GameArtKit — 把小游戏/Canvas UI 的参考截图与切图素材整理成可核对、可实装的像素规格包，并按规格接入现有项目。
whenToUse: 用户用 /gameartkit 处理素材、实装或检查规格包时。
user-invocable: true
---

# GameArtKit · /gameartkit

把一屏小游戏 / Canvas UI 从「参考截图 + 切图素材」变成可核对、可重建的规格包，再按规格实装到现有项目。**不是通用 screenshot→HTML 生成器**：不凭一张截图重写整页，不重写玩法、数据或交互。原则：**先量后做；素材有来源和证据；冲突不静默改**。

`<SKILL_DIR>` = 注入的本 skill 目录（包内 `skill/`）。工具：`python3 "<SKILL_DIR>/scripts/artkit.py" <command> ...`。写 spec 前必读 `references/spec-schema.md`；测量/实装/深度 QA 见 `measurement-playbook.md`、`implementation-playbook.md`、`preview-qa-playbook.md`（均在 `references/`）。仓库 `examples/` 是自绘合成示例。

## 判模式（用户原话为准）

| 说法 | 做什么 |
|---|---|
| `/gameartkit 处理 <素材目录>` | 只产出 `<输入名>-spec/` 并汇报；不改产品代码 |
| `/gameartkit 处理 <目录> 并实装` | 先出规格包；同一会话继续实装、验证、汇报 |
| `/gameartkit 实装 <spec目录>` | 读现成规格包并实装 |
| `/gameartkit 检查 <spec目录>` | check + 人工核对 + 报告；不写代码、不改 spec（除非要求） |

- **默认标准浅层**。只有用户明确写 `--deep` 或「深度处理 / 高级深度」才进入深度模式；标准模式不做渲染/diff 循环。
- 路径从用户文字或 `@` 引用取；**没给先问**，别猜 `/tmp`、别扫全盘。未经要求**不改产品代码**；只说“处理”就只交规格包；要实装就在本会话做完。
- 动项目前读它的 `AGENTS.md`、docs 入口与既有约定；只动必要文件，保留用户未提交改动。

## 标准模式：素材 → `<名>-spec/`

产物放输入目录同级、名为 `<输入名>-spec/`，不动原件：`spec.json`（唯一真源）、`README.md`（人话摘要，数字与 spec 一致）、`preview.html`、`assets/`、`reference/{reference.jpg,annotated.png,grid.png}`、`source/`（原件备份）；可选 `HANDOFF.md`、`reference/rebuilt.png`。`preview.html`、`annotated*.png`、`grid.png` 由 build 生成，别手写和 spec 打架的 HTML。

1. **inspect + 读项目**：`artkit.py inspect <素材目录> --json <tmp>/inv.json`；看格式/尺寸/alpha/主色/sha，并逐张看参考图与素材。
2. **normalize**：`artkit.py normalize <src> <dst>`，记 sourceSize/trim/sha。逐张在 checker/纯底上看：空底板？少字？水印/噪声？文字烤在图里就写清，没烤才建 text 节点。
3. **找旧素材/复用来源**：别停在输入目录。到项目/历史投递/临时/字体目录、docs/资产表、git 历史按页面/文件名/画面找；用图确认同一物，优先高清原件/可授权字体，记 `reused-existing-source` 与来源；没有再反推（`extracted-from-reference`+sourceRect）或问用户。
4. **判参考图语义**：独立整屏还是叠在实时画面上的浮层？设备/平台 chrome、已有 HUD、实时背景、旧稿不属本页 UI。浮层写 `screenTreatment`（backdrop/dim/order），`layers` 只画本页节点；旧稿只存档。以**这次给**的参考为准。
5. **量**：rect=`[x,y,w,h]` 参考 px。image=显示框；shape=含描边外框；text=墨迹框（含描边，不是 CSS 行盒）；group=子树外接。用 mask/连通域/投影量中心、间距、对齐写 `layoutRelations`；颜色取中位/主色；字号按墨迹高反推并标估算。每块至少一种方法测并复核，别编造精度。
6. **写 spec → check → build**：写 `spec.json` 后 `check` 修到 PASS、尽量清 warning；`build` 后看 `annotated.png`、`grid.png`、`preview.html`；重建有差先查 rect/字号/图层。
7. **交付汇报**：包路径与内容、关键尺寸/颜色/来源结论、**必须用户拍板的 openIssues**、是否继续实装。

逐项对比素材 vs 参考：颜色、长宽比/拉伸 %、缺字、状态数据。**不静默改色、改比例、改数值**：写进 `assets[*].notes` 与 `openIssues` 并给建议。参考里的余额/数量/文案只是示例，实装取运行时数据。

## 深度模式（须显式触发）

标准产物完成后在同一会话跑预览 QA：

```bash
python3 "<SKILL_DIR>/scripts/qa_preview.py" "<spec_dir>" --round 1
```

默认在 `<spec_dir>/qa/` 写 `rendered.png`、`diff.png`、`report.md`、`qa.json`。读报告/热图/叠图后：
- 只自动修**客观执行错误**：漏字段、排版笔误、预览设置、有充分证据的 spec 转写错误。每次改记 before/after；重建 → check → 重跑；整个循环最多 3 轮；没改善就回退。
- **禁止自动改**：参考 vs 素材的颜色冲突、素材比例是否拉伸的选择、疑似有意的位置异常、缺原画的候选素材选择、文案/数据取舍及其它 openIssues——保留并问用户。
- 最终保留 openIssues 与 residual diffs；**不为降低 diff 改真相**。
- Chrome 不可用：已有 `reference/rebuilt.png` 时可显式 `--use-rebuilt` 回退（`renderer: prebuilt-rebuilt`，须披露不是实时渲染）；否则报告「深度 QA 未运行」。**绝不假装跑过**。细节见 preview-qa-playbook.md 与 `qa_preview.py --help`。

## 证据 / 来源纪律

- asset `kind`：`provided-normalized` / `reused-existing-source` / `extracted-from-reference` / `derived-preview-only` / `font`。写清 `source`（哪来的）、`sourceSize`/`trim`/`ops`（怎么处理）、`sha256`。导出件、反推候选、预览垫图不冒充正式素材。
- 可选证据标签：`measured`（实测）/ `screenshot`（参考可见）/ `inferred`（代码/比例反推）/ `assumed`（未证实）；不确定进 `openIssues`，`check` 不校验这些字段。
- `derived-preview-only`（inpaint 底图等）永不进正式资源；`previewBackdrop` 只服务 preview。

## 实装模式（`并实装` / `实装 <spec目录>`）

先读 `references/implementation-playbook.md` 与规格包 README/HANDOFF/spec。
- 先只读目标项目：AGENTS/docs、git status；grep 现有文案/资源名，找这一页的**状态、布局、绘制、热区**函数与数据流。有现成实现先对账（`existingImplementation`），别重写。
- 只改表现/接入层，**复用现有**买卖、刷新、数据、回调、热区；动态数据不硬编码参考数值；别顺手改无关页面/存档/玩法。坐标换算：`scale = runtimeW / refW`，`pt = refPx / dpr`，别把 ref px 当 CSS px。
- 按 `spec.layers` 顺序画；`screenTreatment` 的 dim/背景照做。**不画**设备 chrome/已有 HUD/平台控件；**不把** `previewBackdrop`、`background-plate`、旧设计当正式素材。
- 有 `openIssues` 要拍板（颜色/比例/疑似 bug 偏移/缺原画）先问；用户已明确的口径照做并报告。别改 spec 迁就实现。
- 素材拷进项目资源目录并按项目方式注册/加载；字体按项目机制接入。完成后用项目自有测试/门禁/截图或同尺寸对照验证，报告改动文件、命令/结果、遗留项；别声称没验证过的结果。

## 工具速查

```bash
SK="<SKILL_DIR>"
python3 "$SK/scripts/artkit.py" inspect <素材目录> [--json out.json]
python3 "$SK/scripts/artkit.py" normalize <src.png> <dst.png> [--alpha-low 16] [--alpha-high 250]
python3 "$SK/scripts/artkit.py" check <spec目录>
python3 "$SK/scripts/artkit.py" build <spec目录>
python3 "$SK/scripts/qa_preview.py" <spec目录> --round 1
```

`artkit.py` 负责整理、标注、预览、校验；它不懂版式，布局由你量。`check` 只做结构/素材/引用/rect 等机械校验，不校验版式审美、README 数字、字体安装、墨迹框精度；`build` 先跑同一校验，有 ERROR 不写文件。依赖 Python 3.10+、Pillow、numpy；深度 QA 另需 Chrome/Chromium（可选）。临时脚本放 `tmp/` 并清理。
