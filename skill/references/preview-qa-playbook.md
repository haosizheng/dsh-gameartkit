# 深度 QA playbook（显式深度模式的预览核对循环）

> 只有用户明确写 `--deep` 或「深度处理 / 高级深度」才执行本 playbook。默认标准模式**不跑**本流程，也不会附带本流程的产物或结论。命令中的 `$SK` 是注入的本 skill 目录。

深度 QA 是标准产物（spec → check → build）之后的**加分核对**：用真实 headless 浏览器渲染 `preview.html` 的 `#rebuilt` 画布，与参考图做像素差异报告，再由你按白名单有限修复客观执行错误。`qa_preview.py` **只观察、只写输出目录**，从不修改 `spec.json`、素材、`reference/` 或 `preview.html`；修复动作必须由会话里的你显式执行并留下记录。

## 0. 前置条件

- 已有通过 `check` 的规格包、已 `build` 的最新 `preview.html`、与 `coordinateSystem.width × height` 同尺寸的参考图（`reference.file` 或 `reference/reference.{jpg,jpeg,png,webp}`）。
- 默认实时渲染要求 `preview.html` 是当前 `spec.json` 的 build 产物（脚本会核对内嵌 `specData` 与 canvas 尺寸；过期会报错并让你先重新 build，不会渲染一份旧预览来冒充）。
- Chrome/Chromium 是可选项：默认自动查找 `--chrome PATH` → `$CHROME_BIN` → `PATH` → 常见安装路径。找不到时见第 3 节。
- 依赖：Python 3.10+、Pillow、numpy；不依赖 Playwright/Selenium/联网 CDN。

## 1. 运行

```bash
python3 "$SK/scripts/qa_preview.py" "<spec_dir>" --round 1
```

默认在 `<spec_dir>/qa/` 写出四个文件（只写这个目录）：

| 文件 | 内容 |
|---|---|
| `rendered.png` | 与参考同尺寸的重建图。实时模式是 headless Chrome 对隔离后的 `preview.html` `#rebuilt` canvas 的 1× 设备像素截图；`prebuilt-rebuilt` 模式是已有 `reference/rebuilt.png` 的副本。 |
| `diff.png` | 同尺寸差异热力图：逐像素 R/G/B 平均绝对差，0=黑，≥64 饱和为亮黄，gamma=0.65；只用于定位。 |
| `report.md` | 中文报告：渲染方式/警告、总览指标、按 top-level layer 的局部误差表（MAE 降序）、差异图说明、spec.openIssues 上下文、限制与产物。 |
| `qa.json` | 机器可读结果，`schema: "artkit-preview-qa/1"`。 |

可选参数（以 `python3 "$SK/scripts/qa_preview.py" --help` 为准）：

- `--round N`：轮次标签，原样记录到 `qa.json`/`report.md`；脚本不限制取值，**3 轮上限是本 playbook 的规则**。
- `--out-dir DIR`：改输出目录（默认 `<spec_dir>/qa`）；只写该目录。
- `--chrome PATH`：指定浏览器可执行文件，优先于 `$CHROME_BIN` 和自动查找。
- `--use-rebuilt`：不启动浏览器，显式把已有 `reference/rebuilt.png` 复制为 `rendered.png`，`renderer` 记为 `prebuilt-rebuilt`。

`qa.json` 主要字段：`schema/generated_at/round`；`spec{id,title,schema}`；`view{width,height,unit}`；`renderer`（`chrome-headless` 或 `prebuilt-rebuilt`）；`renderer_detail`（实时模式含 `live_render/executable/version/device_scale_factor` 等；回退模式含 `live_render:false/source/reason`）；`reference{file,width,height}`；`rendered{file,width,height}`；`metrics`；`regions[]`；`regions_order:"mae_desc"`；`diff_image`；`open_issues`（只摘 id/severity/topic，供人工上下文）；`caveat`；`elapsed_seconds`。

### 指标怎么读

- `metrics.mean_absolute_rgb_diff`：全图像素、R/G/B 三通道的绝对差均值，范围 0–255（不是百分比）；`rmse_rgb`、`max_channel_abs_diff`、`pixel_count` 同理。
- `metrics.pixels_over_mean_abs_diff_10_ratio`：逐像素三通道平均绝对差 > 10 的像素占比。
- `regions[]` 是用每个 **top-level layer 的 rect** 裁切全图差值算出的局部 MAE/RMSE/像素数，按 MAE 降序，`name` 取 layer 的 `name` 或 `id`；越界 rect 会按画布内交集统计并标 `clipped`/`clipped_rect`。这些层可以互相重叠（整屏组会覆盖全部像素），各行**不能相加**，也不是组件级归因；嵌套子节点没有单独一行。
- **没有自动 PASS/FAIL 阈值。** 低 MAE 不证明版式/交互/实现正确；高 MAE 不等于 bug。字体替代与抗锯齿、浏览器/系统字体差异、JPEG 噪声、1px 偏移、预览占位、`previewBackdrop`、已知 `openIssues` 都会进入差异。请结合参考图、`rendered.png`、`diff.png`、热区位置、spec notes/openIssues 人工判断。
- 报告只覆盖“preview 按 spec 重建的样子 vs 参考图”；不验证真实项目里的实装、点击/状态/动态数据，也不改设计判断。

## 2. 修复循环（有界：最多 3 轮）

1. **读证据**：看 `report.md`/`qa.json` 的渲染器、指标和最高 MAE 区域；打开 `rendered.png`、`diff.png`（与参考图对照/叠加），定位差异对应的节点与 spec/notes/openIssues。
2. **归因**：把差异分成两类——客观执行错误（可修），以及设计判断/不确定项（只报告，问用户）。拿不准就按“不可自动修”处理。
3. **只修白名单内的客观执行错误**，例如：
   - spec 漏字段、键名/`textStyle`/asset 引用名写错、明显的排版笔误（有报告或 build/check 证据）；
   - **证据充分**证明是 spec 转写错误的 rect/文字/层级抄录（参考图与量测能一致证实“写错了”，不是“看起来不够像”）；
   - 预览/构建设置问题：忘了重新 `build` 导致 `preview.html` 过期、预览渲染报错、输出目录/参数用错等；按错误提示重建后再跑；
   - 其它同类、能用证据指到“执行写错”的客观问题。
4. **每次改动留 before/after**：记录轮次、报告证据（指标/区域/热图位置）、改的文件与字段、旧值 → 新值、理由。不记录就不算可审的自动修复。
5. **改完重验**：`artkit.py build <spec_dir>` → `artkit.py check <spec_dir>` → 重新跑 `qa_preview.py --round <下一轮>`。检查/构建失败就先修到通过，再谈改善。
6. **判定保留或回退**：对比同一渲染器下的指标与热区。若目标差异没有改善（或变差），就回滚这次改动并记录；有改善才保留。若出现新的客观错误，同样按白名单处理。达到 **3 轮上限**（`--round 1..3`，含首轮基线）或没有合格的可修项/已无改善，即停止自动循环。
7. **保留最终残余**：最终交付保留 `qa/` 四个产物、每轮记录和最终 `openIssues` 与残余差异；**不要为了降低 diff 改真相**（不要改参考图、渲染图、diff 图或其测量口径）。

> 默认每次输出都写 `<spec_dir>/qa/`，下一轮会覆盖同名产物。重跑前请另存上一轮证据（例如把四个文件复制到 `<spec_dir>/qa/runs/round-1/`），或用 `--out-dir` 按轮次分开存；最终报告中列清每轮目录。失败时脚本不会写出半套新产物，但旧目录里可能仍是上一轮文件——先看退出码和 stderr，别把旧文件当本轮结果。

### 禁止自动改（只保留并问用户）

- 参考图与素材的**颜色冲突**（是否改素材/接受参考色）；
- 素材**长宽比/是否拉伸**的选择（显示框比素材自然比例不同，或反过来）；
- 疑似**有意的位置/造型异常**（例如数字故意偏离中心、图标有意偏移、奇怪的间距）；
- 缺原画时的**候选素材选择**（用参考反推的抠图、用近似旧素材、还是补原图）；
- **文案/数据取舍**（参考画面里的余额、数量、价格、倒计时等只是示例；文案是否改字、用哪套数据）；
- 其它已记录的 `openIssues`，以及字体/字号等测量不确定项——除非证据足以证明只是抄录/执行错误。

这些项即使造成明显高 diff 也不动，保留在 `openIssues`/残余差异里交用户决定；用户此前已明确拍板的口径可照做并记录。

### 每轮记录模板

```text
Round <n> · renderer=<chrome-headless|prebuilt-rebuilt>
- 报告/证据：qa.json 指标 …；最高 MAE 区域 …；diff 位置 …
- 归因：客观执行错误（证据 …） / 不可自动修（issue id …）
- 改动（before → after）：<file> / <字段或函数>：<旧> → <新>
- 重验：build=<结果> check=<结果> qa=<新指标/热区>
- 结论：保留（改善依据 …）/ 回退（原因 …）/ 停止（无合格修项/达到 3 轮）
```

## 3. 浏览器不可用 / 回退 / 未运行

- 默认先找 Chrome/Chromium 并真实渲染；**找到但渲染失败会以退出码 1 报错，不静默降级**。
- 找不到浏览器时：
  - 若显式传 `--use-rebuilt`，或规格包已有 `reference/rebuilt.png`（脚本会用它自动回退），脚本仍会写出四个产物，但 `renderer`/`renderer_detail.live_render` 会标为 `prebuilt-rebuilt`/`false`，`report.md` 会明确警告：`rendered.png` 是已有 rebuilt 的副本，不是浏览器重渲染，可能已相对当前 spec/preview 过期，**不能证明当前预览能实时渲染**。交付/回复必须同样标明“prebuilt fallback，未做实时浏览器渲染”，不能写成 “Chrome 渲染通过/深度 QA 已验证”。回退模式不会自动重新渲染 preview；重跑不能验证你刚改的 spec/preview（除非先另行用浏览器更新 `reference/rebuilt.png`），不能拿它当修复后的实时复验。
  - `reference/rebuilt.png` 必须与 `coordinateSystem` 同尺寸；不存在或尺寸不符会报错。
  - 没有 Chrome 且没有可用 rebuilt（或未传 `--use-rebuilt` 且自动回退条件不满足）时，脚本以退出码 1 报错并给出可操作提示。此时最终汇报必须明确写 **「深度 QA 未运行」**（以及原因/如何补：安装 Chrome、用 `--chrome`/`$CHROME_BIN` 指定，或先准备已有 rebuilt 再用 `--use-rebuilt`），绝不假装跑过，也不得生成/引用伪造的报告或指标。
- `reference/rebuilt.png` 是可选的历史重建图（`artkit.py build` **不生成**它）：确需回退时，可把上一轮真实渲染保存的 `qa/rendered.png`（必须与参考同尺寸）复制为该文件，并注明它是历史产物。
- 退出码：`0` = 四个产物已写完（可能是显式/自动 prebuilt fallback，务必看 `renderer`）；`1` = 输入不完整、Chrome 不可用且无 fallback、预览过期/渲染失败等（看 stderr）；`2` = 命令行用法错误。

## 4. 最终汇报（深度模式）

- 轮次与命令、输出目录；`renderer` 是实时 Chrome 还是 prebuilt fallback；
- 最终总览指标与主要残余差异位置；每轮保留/回退的改动与 before/after；
- 仍保留的 `openIssues` 与需要用户拍板的选择；
- 若未运行或只跑了 fallback：明确说明，不声称完成实时深度 QA。
