# GameArtKit

[English](README.md) | 简体中文

**GameArtKit — 参考截图 + 拆分素材 → 实测规格 → 原地实装，面向小游戏 / Canvas UI；一个暴露 `/gameartkit` 的 DeepSeek Harness 插件。**

GameArtKit 是 DeepSeek Harness（DSH）的 Host-only 插件包，注册内置技能 `gameartkit`：把一张参考截图和手头现有的拆分素材整理成**可核对、可重建的像素规格包**；在你明确要求时，再按同一份规格把表现层实装进已有项目。它面向小游戏与 Canvas 界面——HUD、商店、结算页、暂停浮层等需要贴合真实布局与状态的场景。它是可安装的 DSH bundle，内含脚本与参考文档，不是复制进全局技能目录的一个 prompt 文件。

它**不是**通用 screenshot→HTML 生成器：`preview.html` 是由规格驱动的复核产物，不是新生成的游戏页面。它不替代通用的截图生成代码工具或 design token 提取器，不训练模型。模型负责理解语义与做设计判断；确定性的文件清点、alpha 规范化、本地 Pillow/numpy 像素采样与实测、校验、构建和像素差异计算由工具调用完成。

![合成 Moss & Moth 的盲测 A/B：参考图、不带 GameArtKit 的实现、使用 /gameartkit 的实现](docs/preview.png)

*上图：全新合成的 `Moss & Moth — Night Apothecary` 目标上的独立 A/B。左侧是 1170×2532 参考图；中间与右侧是互不共享会话的两个全新 DSH 会话，在同五张 raw 素材、同一份任务下分别「不带 GameArtKit」与「使用 `/gameartkit`」得到的实现。两份结果都接近参考图；这是单轮对照，不是统计基准。[方法、数值与局限](examples/ab-moss-and-moth/README.md)。原先的 `paw-dice` 规格重建示例仍保留在 [examples/README.md](examples/README.md)。*

## 它做什么

- **标准模式（默认）**：清点参考图与拆分素材，规范化可用素材，量测位置、尺寸、字体与颜色，写 `spec.json`，运行 `check` 与 `build`，生成标注图、网格和预览，再汇报发现与待确认项。只做“处理”时**不改项目代码**。
- **按规格实装**：用 `并实装` 或 `实装` 时，先读目标项目自己的约定，复用已有的状态、数据、热区和绘制函数，只改表现与接入层；不改玩法，也不顺手重写无关页面。
- **可选的深度预览 QA**：只有显式写 `--deep` 或「深度处理」/「高级深度」才启用。它在预览上做真实渲染、像素对比，并对有充分证据的客观执行错误做有上限的修复；设计冲突与 `openIssues` 始终留给你拍板。

## 用法

在已安装本插件的 DSH 会话中输入：

```text
/gameartkit 处理 <素材目录>
/gameartkit 处理 <素材目录> 并实装
/gameartkit 实装 <规格包目录>
/gameartkit 检查 <规格包目录>
```

- `处理`：在输入目录同级产出 `<输入名>-spec/` 并汇报，不改产品代码。
- `处理 … 并实装`：先产出规格包，再在同一会话内实装、验证、汇报；请在目标项目工作区中运行它。
- `实装`：跳过量测，读取现成规格包直接实装。
- `检查`：运行校验并人工核对、汇报；不写代码，也不改规格（除非你另有要求）。

没给路径时会先询问，不猜目录。深度模式必须显式开启，例如：

```text
/gameartkit --deep 处理 <素材目录>
/gameartkit --deep 处理 <素材目录> 并实装
/gameartkit 深度处理 <素材目录>
```

「高级深度」同样有效。普通措辞、文件名或历史报告里的“深度”不会触发深度模式；标准模式不跑渲染/差异循环。

## 产物长什么样

```text
<输入名>-spec/
├── spec.json                  唯一真源（schema artkit-spec/1）
├── README.md                  规格的人话摘要
├── assets/                    规范化后的素材（需要时含字体）
├── source/                    输入原件备份
├── reference/
│   ├── reference.jpg          参考图副本
│   ├── annotated.png          build 生成：节点框与标签
│   ├── annotated-detail.png   可选的局部放大标注
│   └── grid.png               build 生成：参考图上的 100px 网格
├── preview.html               build 生成：左参考+标注，右按 spec 重建
└── qa/                        仅深度 QA 产出
    ├── rendered.png           实时 Chrome 渲染图，或明确标注的预构建副本
    ├── diff.png               差异热力图（只用于定位）
    ├── qa.json                机器可读指标、渲染器信息、分区统计
    └── report.md              带限制说明与 openIssues 的报告
```

所有几何值都在 `spec.json` 中，坐标为**参考图像素**（原点左上）。`layers` 按绘制顺序包含 `group` / `image` / `shape` / `text` 节点：图像和形状的 `rect` 是显示框，文字的 `rect` 是墨迹外框（含描边），不是 CSS 行盒。另有 `tokens`、`typography`、`layoutRelations`、`implementationNotes` 与 `openIssues`。素材标注来源类别：`provided-normalized`、`reused-existing-source`、`extracted-from-reference`、`derived-preview-only`、`font`。

`check` 校验结构、引用、文件存在性、声明的尺寸和哈希等机械约束；它**不**证明框量得准、排版好看或字体可用。`preview.html` 内嵌当前 spec，图片与字体按包内相对路径加载，可离线打开，是复核工具而非可上线页面。

完整合成示例见 [examples/paw-dice-spec](examples/paw-dice-spec/README.md)：包含自绘参考图与 5 张原始拆分素材、41 个节点和 5 条 `openIssues`。其中主按钮“参考显示框 vs 素材自然比例”的冲突是故意保留的真实未决项，用来展示流程不会静默改设计值。

### 标准 vs 深度

| | 标准（默认） | 深度（显式 `--deep` /「深度处理」/「高级深度」） |
|---|---|---|
| 流程 | 清点、规范化、量测、写 spec、`check`、`build`、快速目视核对与汇报；要求时实装 | 标准流程之后，增加预览 QA 与复核循环 |
| 对比方式 | 模型核对标注图、网格和预览 | `qa_preview.py` 用 headless Chrome/Chromium 渲染 `preview.html` 的重建画布，并与参考图按参考尺寸比较 |
| 额外产物 | 规格包 | `qa/rendered.png`、`diff.png`、`qa.json`、`report.md` |
| 修复 | 产出规格过程中的证据驱动更正 | 最多 3 轮（含首轮基线），只修客观执行错误；逐次记录 before/after，重建、`check`、重跑；无改善则回退 |
| 设计冲突 / `openIssues` | 记录并交用户决定 | 同样不自动改、不自动关闭 |
| 浏览器 | 不需要 | 实时渲染需要；找不到 Chrome/Chromium 时，仅在已有 `reference/rebuilt.png`（或显式 `--use-rebuilt`）时允许明确标注的 `prebuilt-rebuilt` 回退，否则深度 QA 不运行并如实报告 |

深度 QA 的 `mean_absolute_rgb_diff`、RMSE 和按顶层图层矩形统计的 MAE/RMSE 没有自动 PASS/FAIL 阈值；图层可重叠、数值不可相加。字体替代、抗锯齿、JPEG 噪声、预览垫图与已知问题都会进入差异。报告只比较**预览**与参考图，不验证实装后的项目、真实设备、点击或动态数据。

## 安装

> **发布状态：** v0.2.0 已发布到 npm（[`dsh-gameartkit`](https://www.npmjs.com/package/dsh-gameartkit)），尚未上架任何 DSH 插件市场。已有可用 profile 可通过 `dsh plugin --profile <your-profile> add dsh-gameartkit` 安装；本地 clone 与打包 tarball 的方式仍然支持。

环境要求：

- 兼容的 DeepSeek Harness：`package.json` 声明 `engines.dsh: ^0.4.0-rc.1`、`engines.node: >=20`。插件只导入 Node.js 内置模块，没有运行时 npm 依赖。请确认你调用的 `dsh` CLI 与实际启动的运行时版本匹配（`0.4.0-rc.1` 或兼容版本）；较旧的 `0.3.x` `dsh` 无法加载这个版本。通过 CLI 管理插件还需要 `pnpm` 在 `PATH` 中，因为 `dsh plugin` 会把包操作转发给 pnpm。
- **Python 3.10+、Pillow、numpy**：所有 `artkit.py` 命令与深度 QA 都需要。
- **Chrome 或 Chromium**：可选；实时深度 QA 需要。查找顺序为 `--chrome PATH` → `$CHROME_BIN` → `PATH` → 常见安装位置。核心流程不需要 Playwright 或 Selenium，也不依赖联网 CDN。
- 你需要对处理的截图和素材拥有相应使用权。插件本身与脚本不上传素材。

安装 Python 依赖：

```bash
python3 -m pip install pillow numpy
```

可以把它加到**已经能正常运行会话**的 DSH profile，或先创建一个带 Web 应用的新 profile。**只用 `dsh plugin` 新建的 profile 只有 `dsh-base`，本身无法启动 Web 会话。**

### A. 加到已有可用 profile

先把仓库 clone 到当前目录（里面会出现 `dsh-gameartkit/` 文件夹）：

```bash
git clone https://github.com/haosizheng/dsh-gameartkit.git
```

在包含已克隆 `dsh-gameartkit/` 目录的上一级目录运行：

```bash
dsh plugin --profile <your-profile> add ./dsh-gameartkit
```

把 `<your-profile>` 换成你已经在用的 profile 名称。也可以在那个正在运行的 profile 里通过 Plugin Manager 安装。

如果要安装 npm 上已发布的版本，把本地路径换成包名即可：

```bash
dsh plugin --profile <your-profile> add dsh-gameartkit
```

全新的 profile 请先按方案 B 用 `web` 模板初始化，然后同样安装 `dsh-gameartkit`，不要再用本地路径。

### B. 新建带 Web 应用的 profile

先用 DSH 随附的 `web` 模板初始化新 profile。`--dump-config` 只打印合成配置后退出，因此 profile 会先建好但不会在插件安装前启动：

```bash
dsh --profile gameartkit-dev --from-default-profile web --dump-config > /dev/null
dsh plugin --profile gameartkit-dev add ./dsh-gameartkit
dsh --profile gameartkit-dev
```

第一条命令创建包含 `dsh-base` 与 `dsh-web-app` 的 profile；第二条把仓库中的 GameArtKit 安装进去（也可以改用 `dsh-gameartkit` 安装 npm 版本）；第三条用这个 profile 启动 Web UI。`dsh --profile gameartkit-dev --help` 可查看 `--port`、`--no-open` 等选项。

> **`--from-default-profile` 会替换同名 profile**，用随附模板的全新副本覆盖它。只用于新 profile 名称，或你确实想重置它时；不要对需要保留内容的已有 profile 运行。

### 从打包 tarball 安装

在仓库根目录运行 `npm pack` 会生成 `dsh-gameartkit-0.2.0.tgz`。把上面的 `./dsh-gameartkit` 换成这个路径即可：

```bash
npm pack
dsh plugin --profile <your-profile> add ./dsh-gameartkit-0.2.0.tgz
```

新 profile 也要先按方案 B 用 `web` 模板初始化，再添加 tarball，然后启动。安装按 profile 生效；skill 作为插件包内资源随包分发，不依赖全局安装的用户 skill。

## 它不是 / 限制

- **不是通用 screenshot→HTML 生成器，也不替代 ScreenCoder 等工具。** 通用 screenshot-to-code 工具适合从视觉稿生成独立原型；design token 提取器关注可复用的设计变量。GameArtKit 专注更窄的路径：面向已有小游戏/Canvas 项目，先得到像素实测、可核验的规格，再原地接入。三者解决的问题不同，可按需要选择。
- **不是全自动，也不训练模型。** 没有模型权重、微调、图像生成或外部 API 调用。模型仍负责理解画面语义、判断素材复用、量测与归因，可能看错或量偏；diff 低不代表版式、玩法或实现正确。
- **不自动替你做设计决定。** 颜色取舍、素材是否拉伸、疑似有意的偏移、缺原画时选哪张候选、文案/数据取值、字体不确定项，以及已有 `openIssues`，都不会因差异大而被静默修改；它们保留在报告中交给你。
- **深度修复是有上限的 agent loop。** 最多 3 轮，只修漏字段、排版笔误、预览设置、有充分证据的抄录错误等客观执行问题；不是脚本自动修图，也不是一句命令就完成实装与设计的“魔法”。
- **没有真机或交互验证。** QA 只比较由 spec 重建的预览图与参考图；不启动游戏，不验证点击、状态切换、动态数据或设备渲染。预览缺字体时会用系统回退字体，跨平台字形可能不同。
- **依赖缺了就如实说。** 没有 Chrome/Chromium 且没有可用的 `reference/rebuilt.png` 时，脚本非零退出并给出提示，深度 QA 应报告为「未运行」。即使产出 `prebuilt-rebuilt` 回退报告，也会明确标注“不是实时渲染、可能过期”，不能当作当前预览的验证结果。
- **早期版本。** v0.2.0 增加 DeepSeek Harness 0.4 兼容性，是首个 npm 发布版本；接口与文档会在保持规格兼容的前提下演进。

## 开发、测试与贡献

开发与测试方式见 [CONTRIBUTING.md](CONTRIBUTING.md) 和 [tests/README.md](tests/README.md)。在仓库根目录可运行：

```bash
python3 -m pip install pillow numpy
python3 -m unittest discover -s tests -p "test_*.py" -v
node --test tests/test_*.mjs
node scripts/verify-plugin.mjs
```

无浏览器环境可用 `GAMEARTKIT_SKIP_CHROME=1` 跳过依赖 Chrome 的用例；跳过不等于真实浏览器 QA 通过。合成示例可直接校验（`build` 会重写示例目录中的生成文件，介意时请用临时副本）：

```bash
python3 skill/scripts/artkit.py check examples/paw-dice-spec
python3 skill/scripts/artkit.py build examples/paw-dice-spec
```

架构、证据纪律与设计取舍见 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)；后续计划见 [docs/ROADMAP.md](docs/ROADMAP.md)；版本记录见 [CHANGELOG.md](CHANGELOG.md)。

## 许可证与第三方依赖

GameArtKit 以 [MIT License](LICENSE) 发布。Copyright (c) 2026 GameArtKit contributors。

Pillow 与 numpy 是外部 Python 依赖，不随仓库分发，遵循各自许可证；Chrome/Chromium 与 DeepSeek Harness 也不随包分发。合成示例由本仓库脚本原创生成，不含第三方美术或字体文件（生成时仅将本机系统字体栅格化进图片），详见 [examples/README.md](examples/README.md)。感谢 DeepSeek Harness 提供的插件与技能接口，以及 Pillow、numpy 维护者。
