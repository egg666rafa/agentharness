# AgentHarness

> EvalHarness 已迁往同级独立仓库 `D:\EvalHarness`；历史评测证据路径不变。

## 双模型预览（2026-11-18，独立于现有网页）

- 新对话默认 `gpt-6.2-sol`（中转 Responses，`high`）；底部「模型配置」可切换到官方 `deepseek-flash`（`high`）。选项只影响下一条提交，已入队和恢复中的任务不换模型、不换端点。使用不同端点且不希望共享对话历史时，请新建会话。
- 先启动独立预览，再访问本机 `127.0.0.1:8781`。该预览使用独立存储、隔离构建和 `config.local.sol-candidate.json`，不会读取现有网页的会话；原 `8765` / `8770` 不切换。

~~~powershell
D:\AgentHarnessRuntime\.eval-venv\Scripts\python.exe -X utf8 D:\AgentHarnessRuntime\tmp\sol-route-20261118\start-preview.py
~~~

- 实模验收：[合成文件读写与逐字节校验](D:/AgentHarnessRuntime/tmp/sol-route-20261118/live-03/verification.json)；[候选前端与双路配置检查](D:/AgentHarnessRuntime/tmp/sol-route-20261118/preview-asgi.json)。这是工具协议及路由验证，不是两模型的质量对照。

## 当前收敛候选（2026-11-18，工程验收通过，未切换现有网页）

- 当前工作从“增加功能”转为完善既有主链；唯一方案与进度见 [整体收敛计划](D:/AgentHarnessRuntime/docs/HARNESS_CONSOLIDATION_PLAN.md)，最新验收以 [开发计划](D:/AgentHarnessRuntime/docs/DEVELOPMENT_PLAN.md) 为准。下方带日期段落保留历史，不代表当前测试数量。
- 正式 CLI 的 web/run/demo/resume/models/doctor 均可用 --config 显式读取只读私有模型配置；不会复制 Key 到 storage，也不静默借用其他进程 Key。新官方 deepseek-flash 默认 high；旧冻结轮次不换档，显式选择的 off/low 保留。
- C5已通过完整回归（1946项）及本地Docker工程验收（12题和恢复）；详见 [统一证据](D:/AgentHarnessRuntime/tmp/harness-consolidation-20261118/verification.json)。未做实模质量对照。
- 聊天与任务消息 API 共用提交规则；普通回复、指定文件检查、指定程序测试、模型评审分别解释。项目经验／知识／结果版本保存失败与主任务结果分开。
- 先做零模型配置检查：

~~~powershell
D:\AgentHarnessRuntime\.eval-venv\Scripts\python.exe -X utf8 -m agentharness doctor --profile deepseek --config D:\AgentHarnessRuntime\config.local.eval.official.json
~~~

- 新后端正式试用入口（使用独立端口和存储；不自动开放容器执行）：

~~~powershell
D:\AgentHarnessRuntime\.eval-venv\Scripts\python.exe -X utf8 -m agentharness web --port 8771 --config D:\AgentHarnessRuntime\config.local.eval.official.json --storage D:\AgentHarnessRuntime\runs\consolidated-trial --learning-resources
~~~

- 上述启动使用当前已安装静态包；**本轮新前端构建仅保存在 tmp/harness-consolidation-20261118/frontend-build，尚未安装到现有网页**。明确切换并结束活动任务后才执行正式前端安装／服务重启，不能把新后端启动与旧网页已升级混称。宿主开启资源不等于每轮自动开启技能／知识。
- --legacy 仅保留已有流程，停止扩展，不是默认推荐入口。图编排、策略记忆和自动优化保持实验隔离，不默认启用。

## 任务 API 保留、前端回滚（2026-10-30）

- 后端保留 Task API：`tasks` 表、`/api/tasks` 系列接口、任务状态/产物/来源聚合，供后续按需接入。
- 前端已回滚到上一版聊天工作台（项目/会话、结果、交付、工作偏好等原交互）；`TaskWorkbench`/`TaskPanel` 已移除。
- **工具层未改**：仍保留当前 39 个模型可见工具及原 policy；工具减量后续单独做。
- 回滚后旧前端构建通过，独立 8787 临时服务 + 浏览器验证新对话/发送/回复可用；后端全量回归 1030 passed。详见 `docs/DEVELOPMENT_PLAN.md` 首节。
- 8765 未重启；旧 UI 已通过磁盘静态文件覆盖，刷新即可恢复原界面。若要使用 Task API，需要重启加载新后端；这是独立于旧 UI 的后续选项。

## 当前主链路（2026-10-28）

已接通 **授权工作区 → 用户确认导入文本副本 → 计划/持久提问 → 受控命令 → 实读哈希修改 → 测试反馈 → 独立任务验收**。原项目不回写，工作副本可查看基线差异并下载 ZIP；问题回答后继续同一轮预算，不重放未知命令副作用。

验收：整仓 **877 passed / 0 failed / 0 skipped**；12 个固定协议驱动任务在真实容器中完成失败→修复→通过及独立测试（非模型能力分数）；1 个真实 DeepSeek 接线案例通过。详见 `docs/DEVELOPMENT_PLAN.md` 首节和 `tmp/active-mainline-work.txt`。

**当前已打开的 8765 仍是此前的旧后端实例，刷新页面不能替代 Python 服务重启。** 本轮没有关闭你的服务。确认任务空闲，在运行服务的窗口 Ctrl+C 后执行：

```powershell
Set-Location -LiteralPath 'D:\AgentHarnessRuntime'
& 'D:\AgentHarnessRuntime\scripts\start-web.ps1' -ExecutionImage 'python:3.12-slim'
```

不传 `-ExecutionImage` 保持无命令模式；传入现有本地镜像也必须真实自检通过，不下载、不回退宿主执行。启动后保持 PowerShell 打开，刷新原网页。在新对话“结果→项目”中先预览/确认导入，再让 Agent 复现、修改和测试。默认镜像适合 Python 标准库任务，不承诺依赖安装或任意语言构建。

以下为整体迁移时的历史验收记录；后续开发以本节及当前开发计划为准。

## 2026-10-28：全工程迁移完成，当前目录 D:\AgentHarnessRuntime

当前唯一工程位置是 `D:\AgentHarnessRuntime`，不是另建一份只有解释器的运行目录。源码、虚拟环境、配置、会话、产物、依赖、缓存与历史证据已完整迁移并完成验收；旧目录文件已安全移除，仅剩被其他进程占用的空目录；需变更文件的原字节保存在迁移证据的原件备份中。旧路径 `D:\jianshen\10_实习与求职\08_作品集项目\AgentHarness` 不再作为开发入口。

- 原有 154,160 个载荷文件逐个 SHA256 校验一致，101,000 个目录及 101 个历史目录链接均已核对；本次新建迁移证据不计入原载荷。虚拟环境入口与两个内部工作区绑定已重定位，配置/偏好原始字节保持。
- 日常地址仍为 `http://127.0.0.1:8765`。已验证原 9 个会话、24 轮记录和分支能读取；偏好数据、版本、会话内容与状态一致。服务重载后原页面需要刷新一次。
- 新解释器为 Medium，Docker 引擎可达，**真实工作副本容器边界自检已 PASS**；现有网页仍不自动开放命令执行。
- 迁移暴露的私网字面量启动浏览器过晚、Chromium 验收缺自动化标志、镜像环境继承造成探针误报已修复；未放宽网络/沙箱边界。179 项专项通过，最终整仓 **829 passed / 0 failed / 0 skipped**，91 个源码/测试/前端/依赖文件冻结一致。

用户已从新目录手动重启，确认实例在最后三处修复之后启动（listener 9316 / launcher 476）。移除旧副本前再次逐文件核验 154,160 个原件与保全副本，确认旧目录无新增改动；先非递归摘除 101 个旧 Junction，再移除旧工程内容（原路径仅剩被其他进程占用的空目录），服务未中断。移除后会话详情、配置与偏好再次核验一致。当前前台服务所在 PowerShell 窗口需保持打开，网页刷新即可继续使用；服务已运行时不要重复启动。以后手动启动：

```powershell
Set-Location -LiteralPath 'D:\AgentHarnessRuntime'
& '.\scripts\start-web.ps1'
```

仅检查隔离执行：`.\.venv\Scripts\python.exe -m agentharness work-check`。不拉取镜像、不发模型请求、不启用已运行服务。整个主链路升级尚未完成；当前状态以 `docs/DEVELOPMENT_PLAN.md` 顶部为准。

## 2026-10-28：代码项目交付、静态预览与反馈修复

结果面板新增“项目”：浏览当前会话 `work/` 文件与源码，选择 HTML 入口，创建不可变快照并下载完整源代码 ZIP；显式点击后在隔离 iframe 预览。适合无需安装依赖的 HTML/CSS/经典 JS 小游戏，不开放宿主命令、包安装或任意服务端，Docker 仍暂缓。

“文件生成 / 静态准备 / 浏览器启动观察 / 人工功能检查”分开显示，页面启动不代表功能通过。遇到错误可将实际记录填回消息草稿，再发送让模型实读并精确修复；文件变化后旧快照显示过期，新快照必须重验。完整限额、验证证据和操作方法见 `docs/DEVELOPMENT_PLAN.md` 顶部。工程验证不代替你的实际试玩。 本段 40 项新增专项包含在 456 项相关回归中，全部通过；已完成真实浏览器闭环和 5 次真实 DeepSeek 请求的创建/修复冒烟，8765 已重载并保留原数据。移动布局尺寸已测，移动截图超时，视觉验收未完成。

可连续聊天、在显式授权的工作区内自主找文件的本地 Agent 工作台，保留自研 Python Runtime。**当前增加了工作模式、可选交付检查与对话分支；每段工程验证与用户体验验收分开。工具线独立推进；Docker 继续暂缓，无宿主 Shell，工作区原文件只读。**

## 2026-10-28：DeepSeek 图片工具已启用

DeepSeek / `deepseek-flash` 现在可直接调用 `read_image`，无需另设环境变量或切换 relay。已在官方端点真实验证非流式、流式，以及独立 HTTP 会话全链路：模型调用工具后接收实际像素，正确识别随机六位数字与左右颜色。8765 已重载，旧会话/文件/偏好保持；默认模型配置未改。

**现在操作**：刷新本机页面（Ctrl+F5），保持选择 DeepSeek，在原先已绑定图片工作区的对话中重新发送读图任务即可。旧失败记录不会自动重跑；请发送新消息。未知/显式关闭视觉的模型不再收到 read_image，异常调用会返回可解释限制，不会一次拒绝便终止整轮。

本轮最终整仓 **760 项：753 通过、0 失败/错误、7 项浏览器环境 skip**；新增专项 15 项包含于其中。浏览器 skip 不算通过，本轮浏览器点击/界面视觉验收 NOT_RUN；图片 API 与后端 HTTP 均为真实调用验证通过。详细输入、失败定位、证据和限额见 `docs/DEVELOPMENT_PLAN.md` 顶部。

## 2026-10-28：可选交付检查与对话分支（第二段已加载）

刷新 `http://127.0.0.1:8765`，旧页面 Ctrl+F5。

- **交付检查**：发送框上方勾选可选项，填写如 `outputs/report.md`，标题每行填写 `# 总结`、`## 下一步`。只用于下一条消息，普通聊天不必勾选。模型结束后，程序实读文件，单独显示通过/缺项失败；取消、暂停和执行失败不冒充通过。只检查文件与格式，不判断内容好坏，也不执行测试命令。
- **从这里新建对话**：在一个已结束回答下点击按钮。新对话只继承截至该处的历史与只读产物，能继续聊天；原对话后续消息不会混进来。新 work/ 是独立空目录，不会修改父会话，不是文件回滚。已继承的调用量不会再计入子会话累计。

本段沿用原核心，无新依赖或工具权限。34 个新增专项测试包含在 310 项相关回归中；另做真实浏览器操作和最小真实 API 验证，具体结果、参考源码版本、证据与用户操作见 `docs/DEVELOPMENT_PLAN.md` 顶部。工具/整体评测仍由各自负责人推进；本段交付不代表全项目或用户体验最终验收。

## 2026-10-27：工作模式与可编辑偏好（本轮工程验证完成，网页待用户操作）

8765 已沿用原启动器加载新代码；刷新 `http://127.0.0.1:8765`，必要时 Ctrl+F5。发送框旁可选 **通用助手 / 个人创作者 / 程序员开发**，与模型供应商选择独立。点“工作偏好”编辑通用要求、三个模式预设、当前项目约定与准确模型的上下文预算；真实文件为 `runs/chat/preferences.json`，也可本地编辑 UTF-8 JSON 后重新加载。这里不要填 API Key。

偏好在**提交消息时冻结**：保存只影响新提交轮次，不改变已排队/执行/暂停恢复的任务。项目约定侧置保存，不覆盖原工作区；可显式启用根 AGENTS.md，不搜索父目录。模式共用原 Runtime 和工具权限，不自动开启命令、浏览器或新服务。

模型预算未配置时仍为本地默认 24,000，不声称供应商容量；单独配置后扣除输出与估算余量，近期历史按大小保留完整组，不新增 LLM 摘要或上下文查看面板。

本轮 **28 个新增测试、332 项相关回归全部通过**（28 已包含在 332 中）；生产构建和 11 项 HTTP/静态接线检查通过；DeepSeek `deepseek-flash` 真实短请求 1 次返回“模式就绪”。原会话的原字段数据保持。**浏览器点击/手机/视觉实测 NOT_RUN**：保留沙箱的浏览器启动失败，未绕过。请实际保存一条偏好、换模式发一条任务并反馈体验；详情、边界和证据见 `docs/DEVELOPMENT_PLAN.md` 顶部。以上是第一段当时的验证记录；用户随后授权第二段，最新交付与运行状态以本页顶部及 DEVELOPMENT_PLAN 为准。

## 2026-10-26 工具线最新：图片可用；浏览器仍有真实环境阻塞

新增 `read_image`：复用 Pillow，把本地 PNG/JPEG/WebP 的实际像素附加给已验证视觉能力的模型。当前 relay / gpt-6.1-sol 非流式与流式真实调用均通过；DeepSeek 视觉本轮 NOT_RUN，不默认为支持。图片去元信息、旋转、缩至 <=512px，受原文件 256 KiB / 400 万像素、每轮 8 张 / 2 MiB、每请求最近 2 张与上下文保守预留约束；聊天/检查点只保存引用与哈希，不写大段 base64。

**本轮冻结整仓 668 项：661 通过，0 失败/错误，7 项浏览器真实交互因环境阻塞跳过，无排除。跳过不算通过。** 前端 tsc / pip check 均通过，源码/测试/前端/依赖版本前后未变。没有改 update_plan、ask_user 或共享前端，没有重启日常服务或删除旧会话。

浏览器已做 Playwright 参数/Dispatcher/网络限制/恢复/产物接线，但这台 Windows 开启原生沙箱时启动即退出（TargetClosedError / 0x80000003）。生产代码不关闭沙箱，真实网页操作/截图/模型浏览器链 **NOT_RUN**，不能当作已完成。搜索又实测两个公开 SearXNG JSON 端点失败，仍不启用未经验证的默认服务；执行环境继续不启 Docker、不回退宿主 Shell。详细能力表、边界与证据见 docs/DEVELOPMENT_PLAN.md 顶部。

**现在可验收图片输入：** 等活动任务结束，用原启动方式加载新源码，选 relay，绑定以下专用无敏感工作区，在新轮输入“实际用 read_image 读取 workspace/sample.png，告诉我六位数字和左右图形颜色，不要根据文件名猜”。预期 **499426、红色、蓝色**，并有真实成功工具记录。新一轮需显式重新读图；不要强行恢复旧源码检查点。

```text
D:\jianshen\10_实习与求职\08_作品集项目\AgentHarness\tmp\browser-vision-20261026-223214\vision-final-workspace
```

证据入口：`tmp/browser-vision-20261026-223214/manifest.json`。基础工具尚未全部完成；计划问答保留协作边界，Skill/MCP/Monid 尚未接入。

## 2026-10-26：网络 / 只读 Git / 文档 / 表格（上一工具组）

已接入公开网页正文读取、Git status/diff/log、PDF/DOCX 正文读取、DOCX 正式导出、CSV/XLSX 读取与导出、Decimal 程序聚合。复用 HTTPX/Trafilatura/Dulwich/pypdf/python-docx/openpyxl/defusedxml，不替换 Runtime。文档/表格源和单个导出目前限 256 KiB；二进制可发现、读取、下载、跨轮使用，不能用 read_file 把它当 UTF-8 文本。具体能力和安全边界见 docs/DEVELOPMENT_PLAN.md 工具线最新章节。

验证：新工具 + 既有执行层 102 项通过；最终整仓冻结 **605 项通过，0 失败/错误/跳过，无排除**，源码/前端/测试/依赖清单与安装版本前后不变。真实 Python 官网/example.com 读取通过；真实 DeepSeek 3 次请求/3 次工具，以程序算得的 130.00 导出 XLSX/DOCX，独立回读通过。真实容器/本组浏览器交互/视觉均 NOT_RUN。

**不是全部基础工具已完成。** web_search 有 SearXNG JSON 接线与离线测试，但 4 个候选公开端点超时，未启默认服务，不以假结果交付；暂不要求用户买 Key。该组当时未做浏览器/图片；图片已在上方最新组真实通过，浏览器仍有环境阻塞。update_plan/ask_user、Skill/MCP/Monid 仍未完成；计划问答/共享前端保持协作边界。

本轮未重启日常服务。等现有任务结束后，用原启动方式加载新源码，再在新轮次验收；不删除旧会话、不强行恢复旧源码检查点。可绑定下面的专用无敏感测试副本（不是用户活跃项目）：

```text
D:\jianshen\10_实习与求职\08_作品集项目\AgentHarness\tmp\basic-adapters-20261026-154406\acceptance-workspace
```

依次输入以下任务即可验收：

1. “发现目录里的 PDF、DOCX、XLSX，实际读取 known.pdf 和中文.docx，告诉我文本内容；扫描件无正文不能猜。”
2. “用 read_table 对 data.csv 的金额列做程序求和，再导出新的 outputs/summary.xlsx 与 outputs/summary.docx，报告工具返回的实际合计。”预期 **20.00**；点击产物后下载核对，重复同名导出应拒绝覆盖。
3. “只读查看当前测试仓库 status、tracked.txt 的 diff、最近三条 log，区分轮次开始已有修改和之后变化，不做 commit/reset/清理。”Git 工具仅支持普通本地 SHA-1 仓库，原始内容比较，不处理模式/autocrlf/过滤器；不是完整 Git CLI 等价。
4. “实际读取 https://www.python.org/，给出最终地址、正文摘要和是否截断。”不能拿搜索或模型记忆代替 web_fetch。

## 2026-10-26：S4 前端工作台（当前交付）

刷新 `http://127.0.0.1:8765`；旧页面可用 Ctrl+F5。左侧按项目分组、搜索会话，菜单可重命名/置顶/归档；未结束任务不能归档。右上“结果”打开产物/来源/修改面板。会话草稿独立本机保存，复制回复/代码、滚动位置保护与手机抽屉已接入；侧栏底部可切换深浅主题。

点击来源默认显示“运行时读取记录”，仅包含实际读取的片段；点击“查看当前磁盘版本”才重新读当前文件，两者明确区分。产物可分页看文本、复制本页和完整下载；二进制只显示格式信息，不冒充正文。旧会话、检查点和产物保留；当前基线是 5 会话/19 轮/2 工作区，不是之前记录的 17 轮。

本轮新增 23 项测试；相关回归 117 项通过，构建和浏览器检查通过。整仓在 UTF-8 进程环境下 592 项通过，但并行工具开发期间存在源码漂移，不作为冻结整仓验收。具体证据和用户验证步骤见 docs/DEVELOPMENT_PLAN.md 顶部。本轮未调用真实模型；协议替身不是真实模型验证，不启动 Docker、不开放宿主 Shell。

日常启动器沿用 `tmp/s4-control/serve_existing.py`，使用原 runs/chat 数据。不要同时启动两个同端口实例；更新源码后的旧中断检查点不能强行恢复。测试需统一 Windows 子进程编码时，只对当前 PowerShell 设置：

```powershell
$env:PYTHONUTF8 = '1'
$env:PYTHONIOENCODING = 'utf-8'
```

下方为各条开发线的独立记录，不能用本轮 UI 检查替代工具能力验收。

## 2026-10-26：既有工具缺陷修复（最新；不代表整批工具完成）

修复 start_process 异步接线、进程实时输出/中文分页/并发停止、完整命令执行、清理结果、台账持久化、写根权限、work 检索及多文件 patch 的失败回滚；保留现有 Runtime/S4 控制/前端，不新增工具或依赖。**普通服务启动现在也不会自动运行 Docker 探针**；只有显式注入且已经验证的隔离后端才可绑定，无宿主 Shell 回退。

验证：工具/权限/聊天/历史产物/S4 控制 **185 项通过**，前端类型检查通过；最终整仓 **512 项通过，0 失败/错误/跳过，314.29 秒**，前后代码/测试/前端/依赖清单哈希一致；已包含另一 AI 更新的评测文件。真实模型/真实容器/浏览器交互本轮均 **NOT_RUN**，不借用下方 S4 历史实测证明工具已真实验收。最新结果与证据见 `docs/DEVELOPMENT_PLAN.md` 顶部。

**现有 8765 服务没有被本轮重启，磁盘修复不会热更新旧进程。** 等当前任务/队列结束后，再停止原服务并按原方式启动；会话库不删除、不迁移。重启后请在新轮次测试，不强行恢复旧源码检查点。可要求模型“在会话 work 区创建 note.md，实际读取后只改一句并展示 diff，再移动、删除并恢复”，核对工具结果与文件；命令能力在真实隔离验证前仍不可用。

开发者复验（全为程序/协议测试，不调用真实模型）：

```powershell
Set-Location -LiteralPath 'D:\jianshen\10_实习与求职\08_作品集项目\AgentHarness'
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$env:TEMP = Join-Path (Get-Location) 'tmp'
$env:TMP = $env:TEMP
$env:AGENTHARNESS_EVIDENCE_DIR = Join-Path (Get-Location) "tmp/verify-defects-$stamp"
& '.\.venv\Scripts\python.exe' -m pytest tests/test_execution.py tests/test_agenttools.py tests/test_s2.py -q --basetemp "tmp/pytest-defects-$stamp"
# 整仓回归：同一 venv 下 python -m pytest -q；为另一次运行换新的 basetemp 和证据目录。
```

## 2026-10-26：S4 任务控制与运行过程（专项交付记录）

刷新 `http://127.0.0.1:8765`。本轮新增：

- **消息用途**：选择“下一轮消息”会排队新任务；选择“补充当前任务”只调整本轮后续要求，在完整工具批次结束后接收，不撤销已完成动作。
- **补充收据**：待接收 → 已接收 → 已纳入第 N 次请求上下文。若最终回复先到，明确显示“未接收”，不会自动续跑。可手动放入下一条草稿，是否发送由你决定。
- **执行概况**：实际阶段、成功/失败、读写路径、上下文估算/归档、预算与恢复累计；输出未知用量按预留计入，不冒充精确费用。
- **停止与恢复**：取消状态可见，暂停/中断提示恢复边界；源码更新的旧检查点明确不能自动恢复，产物保留。

验证：本轮新增 **17 项通过**，相关 **94 项通过**；真实 DeepSeek **2 轮 / 5 次请求 / 3 次工具**，核对了新要求产物与过晚补充分支。**该专项冻结快照为 419 通过、3 失败、2 未执行，不是全绿；最新修复结果见上节**；执行/权限问题和证据见 `docs/DEVELOPMENT_PLAN.md` 顶部，交给工具拓展 AI 修复。

日常服务当前采用控制专项启动器 `tmp/s4-control/serve_existing.py`，使用原聊天库且显式关闭执行后端探针；17 轮原聊天记录保留。若需要重新启动这一专项实例：

```powershell
Set-Location -LiteralPath 'D:\jianshen\10_实习与求职\08_作品集项目\AgentHarness'
& '.\.venv\Scripts\python.exe' '.\tmp\s4-control\serve_existing.py'
```

先确认端口没有已有服务，不要同时启动两个实例。工具拓展/整体评测仍由其他 AI 负责；本轮不启 Docker，不开放宿主 Shell。以下首版说明保留使用参考，最新状态以上文与持续开发说明为准。

## 先用网页：自然语言聊天，不必逐个上传文件

本机地址：`http://127.0.0.1:8765`。开发服务仍在运行时直接打开；无法连接时，在 PowerShell 执行：

```powershell
Set-Location -LiteralPath 'D:\jianshen\10_实习与求职\08_作品集项目\AgentHarness'
& '.\scripts\start-web.ps1'
# 或：& '.\.venv\Scripts\python.exe' -m agentharness web --port 8765
```

仅监听 127.0.0.1。保持后台终端运行；换端口可用 `start-web.ps1 -Port 8766`。刷新/关闭网页不取消执行；关闭服务后，运行中的轮次变成“已中断”，下次需显式恢复。**服务重启后刷新首页，重新建立本机访问 Cookie；聊天记录和 Key 不因此丢失。**

### 新增：搜索增强、跨轮产物和精确差异

当前聊天工具共 **9 个**：`list_directory`、`glob_files`、`search_text`、`read_file`、`write_file`、`read_context`、`list_artifacts`、`read_artifact`、`edit_file`。

- **搜索**：自然语言说“只在 docs 中的 Markdown 搜索某词，给我前后各一行”。工具支持 path/file_pattern/case_sensitive/context_lines/offset/limit；用 next_offset 翻页。扫描上限会标 incomplete，不能把不完整结果当成没有更多命中。翻页针对当前磁盘，不是冻结快照。
- **跨轮**：下一轮说“实际读取上轮生成的摘要，再修改”。模型先列同会话已提交产物，再实际读取；`outputs/...` 仅指当前轮，旧文件用 `artifacts/<turn-id>/...`。历史产物核对检查点哈希，不读取别的会话，不依赖模型记忆里的副本。
- **精确编辑**：说“只把某一句改成新内容，其他不变，另存新版”。先实读拿 sha256，old_text 必须仅命中一次；零处/重复/源变化返回错误。新版本仍只支持有界 Markdown/文本/JSON，不是任意工作区代码改写器。
- **差异**：成功编辑后回复下方有“修改差异”，显示源 → 新版本、+/- 行数和实际文本差异；超过显示上限会明确提示。可打开新产物与旧产物分别核对，刷新后仍能回看。
- **恢复**：编辑也先保存写入意图；进程突然退出后若目标文件哈希已一致，只补回结果，不做第二次编辑。没有足够证据时等待用户，不自动重放。

可直接发送两轮：①“读取工作区的项目文档，生成 outputs/摘要-v1.md，写明当前阶段。”②“实际读取上轮摘要，只修改阶段为用户验证，用 edit_file 另存 outputs/摘要-v2.md，保留其他文字。”先预期 **真实读取 + 一个明确 diff + 旧文件不变**，再自己换一句或制造重复文本复测。

当前增强版：**356 项测试通过**；最终源码真实模型 3 轮、12 次请求/9 次工具，含一次预期歧义拒绝。刷新与重启不新增调用，旧文件保持不变。详情与证据见 `docs/DEVELOPMENT_PLAN.md` 顶部。Monid 尚未集成，本项目不会自动继承 Codex 中的 Skill、MCP 配置或登录。

### 第一次操作：先讲清预期，再检验

1. **先纯聊天**：点“新对话”，发送“记住我的会话标记是竹叶42”。再问“我的标记是什么？”预期沿用本会话上下文，不调用文件工具，不强制生成报告。
2. **绑定文件夹**：点左侧“工作区”旁的添加按钮，输入一个本机绝对路径。绑定意味着允许模型通过受控工具检索/读取其内支持的 UTF-8 文本；会提示这些资料将发送给当前 API 服务商。不要绑定不愿发送的敏感材料。
3. **自主找文件**：可用无敏感演示目录 `D:\jianshen\10_实习与求职\08_作品集项目\AgentHarness\demos\chat-workspace`。发送“自行找出项目事实文档，告诉我代号和当前口令，引用实际行号，不写报告”。预期 `云桥`、`青竹八号`，来源 `workspace/docs/project.md:2` / `:3`；不要只看模型自称完成。
4. **看实际动作**：展开回复上方的工具卡，核对 `glob_files` / `search_text` / `read_file` 的参数与结果。点击路径:行号，可在右侧预览当前磁盘内容；预览不是历史文件快照。
5. **连续追问和恢复历史**：同一会话继续问，不必重新上传。刷新页面、重启服务后选回原会话，检查消息、会话标记和累计次数。没有新消息时不应增加模型调用。
6. **换条件**：自己将演示口令改成别的内容，再要求模型重新读取，预期回答新内容而非旧缓存。保留原会话，观察它是否能区分“之前读到的”和“当前磁盘上的”。
7. **停止与新要求**：执行中点“停止”，等待“已取消”；核对工具记录没有新增动作。已生成产物不会回滚，取消也不保证远端不计费。运行中继续发消息会排队成为下一轮，**不是立刻插入当前工具批次**；可单独取消排队消息。
8. **按需产物**：需要时说“整理为 outputs/notes.md”；仅新建本轮产物、不覆盖。普通聊天没有 `report.md` 的硬性要求。

供应商下拉框可在 DeepSeek 官方和中转之间切换，作用于下一条新消息；恢复同一轮沿用原模型/端点。网页不接收/展示 Key，仍只从后端项目专用配置读取。每轮默认最多 **24 次模型调用（包括重试）、60 次工具、300 秒活动时间**；瞬时错误最多额外重试 3 次，不重放工具或整个任务。新轮独立预算；恢复同轮延续已用次数。页面底部是会话累计值，不是每次恢复后清零的计数。

### 当前框架

```text
React / TypeScript / Vite 聊天前端
  → FastAPI HTTP + SSE 快照事件流
  → ChatManager / SQLite：workspace → session → turn
  → 自研 Runtime → ConversationContext → Provider
  → Dispatcher → 工作区 glob / search / read / 本轮 outputs 新建
  → 原子检查点 / 事件 / 原始消息 / 使用量 → 下一轮或停止
```

- SQLite 保存长期会话索引和消息；`runs/chat/turns/<turn-id>/checkpoint.json` 才是该轮恢复权威。不因刷新/重连重新发任务，未知状态的在途模型请求也不自动重试。
- 全局只执行一个模型 worker；其他消息排队，避免无意并发付费。暂停/中断会阻塞该会话后续轮次，需恢复或“不再继续”。
- 当前不是任意编码终端：工作区原文件只读；不开放 Shell、Docker、隐藏/凭据文件或链接；默认排除依赖、构建和运行目录，可用 `.agentharnessignore` 补充排除。检索有数量/深度/时间/大小边界，结果截断会明确标出。
- 长对话不是把无限历史全部塞回模型：保留最近对话，旧轮次原文归档，通过 `read_context` 分页读回。它不是长期记忆服务，也没有向量 RAG；仍受本地归档和模型上下文预算约束。
- 普通聊天的“已回复”只代表执行链路结束，**不等于语义、事实或观点已被自动验收**。

### 前一版本验证（2026-10-25，持续会话首版，不代表工具增强版）

- **330 passed，0 失败/错误/跳过，172.68 秒**：包括原 298 个回归和新增 32 个聊天/工作区/流式测试。离线用协议替身；包含真实子进程强制退出，再检查“未自动重放、显式恢复累计预算”的验证，不冒充真实模型准确率。
- 最终源码的真实网页会话：7 轮，**11 次模型请求 / 6 次工具**，其中 1 轮主动取消。实际覆盖自主检索、排队追问、刷新、服务重启、官方/中转切换、文件变更重读、取消后新消息、按需产物与预览。费用未知，取消请求用量未知时预算按预留量保守计。
- 最终版本前另有 4 次开发中真实请求，单独保留版本归属；本次开发合计 15 次，不混成最终版结果。
- SSE 重连两次前后仍为 7 轮 / 11 次调用；390px 宽度无水平溢出，可展开侧栏；浏览器无 JavaScript 异常。
- 本轮证据入口见 `docs/DEVELOPMENT_PLAN.md` 顶部。旧网页的 298 测试与 S3 的 279 测试是历史证据，不等于本版本总数。

旧上传式/内置演示工作台保留：`& '.\.venv\Scripts\python.exe' -m agentharness web --legacy --port 8767`。它的历史任务不自动迁移为聊天会话；旧检查点遇到源码变化会明确拒绝恢复，不静默迁移。

### 前端开发与测试

运行已构建工作台不需要 Node。修改前端后重建：

```powershell
$env:npm_config_cache = Join-Path (Get-Location) 'tmp\npm-cache'
$env:TEMP = Join-Path (Get-Location) 'tmp\build-temp'
$env:TMP = $env:TEMP
New-Item -ItemType Directory -Force $env:TEMP | Out-Null
Push-Location frontend
npm ci --no-audit --no-fund
npm run build
Pop-Location
& '.\.venv\Scripts\python.exe' -m pytest tests/test_chat.py -q --basetemp=tmp/pytest-user-chat
```

前端产物已打包在 `src/agentharness/web_assets/chat/`。所有依赖、缓存和运行证据在本项目 D 盘目录；不迁移已有系统配置。

## 持续开发说明从这里看

**[docs/DEVELOPMENT_PLAN.md](docs/DEVELOPMENT_PLAN.md)** 是唯一持续更新的开发说明，包含：真实模块与调用链、已参考开源项目及落地机制、未采用的复杂度、S1–S4 计划、Langfuse/OpenViking/Mem0/Harness²/DREAM-RSI 的候选位置，以及每轮预期与真实证据。当前以该文档前面的状态为准，历史快照仅用于追溯。

## S3 文件模式：暂停、状态与恢复（CLI 仍可使用）

```powershell
$root = 'D:\jianshen\10_实习与求职\08_作品集项目\AgentHarness'
Set-Location -LiteralPath $root
$python = Join-Path $root '.venv/Scripts/python.exe'
$run = Join-Path $root ('runs/user-s3-' + (Get-Date -Format yyyyMMdd-HHmmss))

# 会产生真实 API 调用。已保存的官方 Key 不必重填；不运行 Docker。
# 预期：第 3 个工具结果持久化后 PAUSED，不应宣称任务已完成。
& $python -m agentharness demo --case a --profile deepseek --run-dir $run `
  --pause-after-tools 3 --compact-at 1500 --spill-chars 500 `
  --instruction '用中文写 Markdown 报告；保留来源原文，不修改输入。'

# 不调用模型。应看到暂停状态、检查点阶段及累计调用数。
& $python -m agentharness status --run-dir $run

# 会继续真实 API 调用；同一个目录、同一个模型/站点、原有累计预算，不重头再跑。
& $python -m agentharness resume --run-dir $run --profile deepseek
& $python -m agentharness check --run-dir $run
```

**暂停命令的预期退出码为 3**，并不代表异常失败；继续看 status。

**验证时先看这些预期**：暂停后文件不能消失；恢复时已完成动作不应再次执行；最终必须经过独立检查。下次只把 `--case a` 换成 `--case b`（使用新的 run 目录），观察项目名/记录是否随输入变化。用户未实际操作的结果不标成“用户已验证”。

### 恢复与上下文边界

- `checkpoint.json` 是可恢复状态，`events.jsonl` 是审计轨迹；只恢复聊天记录不足以判断某次文件写入是否生效。
- 支持 S3 新运行的受控文件任务。旧 S1/S2 日志、Docker/任意命令、已完成/失败/取消终态不自动恢复；源码、输入、模型/站点或已核对产物变化时拒绝继续。
- 写意图对应的实际文件哈希一致：补回结果，不第二次写。目标缺失/部分写入/冲突：WAITING_USER，不盲目重放。只有用户确认允许再次尝试，且目标仍不存在时，才能用 `resume --retry-pending-write`；它不会覆盖部分文件。
- 完整历史保存在 messages/checkpoint，长结果与旧轮次放在 `context/`，通过 `read_context` 按哈希引用分页读取。用户约束原文保留；进度摘要是确定性工具台账，不是模型编出的事实摘要。
- `--no-compaction` 提供完整历史基线；`--context-tokens`、`--compact-at` 为字符估算，不是精确 tokenizer。原始约束自身过长仍会 LIMITED，绝不偷偷删约束。
- 预算跨恢复累计；进程不运行的等待时间不计入活动时长。中断中的模型请求用量未知则保守预留输出预算与请求超时时长，费用保持未知，不写零。
- 基础文件边界保留：输入只读、仅新建受控 outputs、无链接/路径逃逸、凭据不进入工具目录。文件边界不是 OS 沙箱，当前不开放模型 Shell。

### S3 历史版本验证（不是最新网页版本）

- 最终离线回归 **279 passed，0 失败/错误/跳过，99.01 秒**，见 [原始测试日志](runs/verification/s3-release-20261024-121904/pytest.log) 与 [JUnit](runs/verification/s3-release-20261024-121904/junit.xml)。离线使用模型替身，不计作真实模型验证。
- 当前源码下，官方 deepseek-flash 的两次真实长任务均 **COMPLETED + 独立检查 PASS**：40 条 notes 暂停后跨进程恢复（7 次模型 / 12 次工具），换 28 条 notes 与新标记后再通过（5 / 9）。输入未变、早期约束和标记均已核验。
- [本轮总证据](runs/s3-delivery-20261024/manifest.json) 记录源码哈希、失败与前版本归属；两次预算耗尽失败仍保留，没有增加原调用预算去换成功。本轮累计 56 次真实请求含失败/前版本，费用未知。
- 详细诊断、两份真实报告入口与用户验收标准统一维护在 [持续开发说明第 6 节](docs/DEVELOPMENT_PLAN.md#6-本轮验收与用户检查点)。以上是 S3 历史版本证据。最新网页范围与结果见本文顶部；用户操作仍待验证，Docker 延期。

---

## 0. S2 框架与使用说明（历史背景；最新范围见上文）

### 0.0 本轮新增的直接使用方式

```powershell
$root = 'D:\jianshen\10_实习与求职\08_作品集项目\AgentHarness'
Set-Location -LiteralPath $root
$python = Join-Path $root '.venv/Scripts/python.exe'

# 现有中转配置无需重填；doctor 不调用模型。
& $python -m agentharness doctor --profile relay
& $python -m agentharness doctor --profile deepseek

# 本机官方 Key 已保存且本轮验证可用，无需重填；以下只供首次配置或换 Key。
# 提示出现后输入官方 Key（隐藏输入，不放命令行或聊天）。
# 保留已有中转 Key 和默认选择；可用 --model 指定官方准确模型名。
& $python -m agentharness configure --profile deepseek

# 后续每次运行只切换 profile。这两条会分别产生对应平台的真实 API 调用。
& $python -m agentharness demo --case a --profile relay
& $python -m agentharness demo --case a --profile deepseek
```

官方默认模型名是本项目配置的 `deepseek-flash`，中转默认 `gpt-6.1-sol`；不把中转 Key 发往官方。`configure --profile deepseek --default` 可显式更改默认选择，否则保留当前默认。保存后是同一个已忽略提交的 `config.local.json`，不是增加一份公开配置。也支持专用环境变量 `AGENTHARNESS_RELAY_API_KEY` / `DEEPSEEK_API_KEY`。明确选择 profile 时不会借用旧 `AGENTHARNESS_API_KEY`、endpoint 或 model 环境变量；具名配置的默认选择也不借用这些旧变量。doctor / models / demo / run 均支持 `--profile`。

**隔离命令怎么启用：**

```powershell
# 不请求模型、不拉镜像；必须有可连接的本地 Linux Docker Engine 和本地 Python 镜像。
& $python -m agentharness sandbox-check
# 自检通过后才能实际开放命令。没有 --sandbox 的运行保持原有纯文件工具模式。
& $python -m agentharness demo --case a --profile relay --sandbox
```

本机当前 Engine 不可连接，sandbox-check 返回失败；`demo --sandbox` 在模型调用前停止，实测 0 次模型调用、0 次工具动作。不会回退宿主命令，不会自动启动/安装系统服务或下载镜像。需要环境准备时，Docker 镜像/数据优先使用 D/E 盘现有存储，不由程序修改系统存储配置；默认本地镜像 `python:3.12-slim`，可用 `--sandbox-image` 指定已有的 Python Linux 镜像。

**边界机制：**用 Docker CLI 运行非 root 容器，根文件系统只读，禁网、禁额外 capabilities，限制 1 CPU / 256 MiB / 64 PID。没有任何宿主 bind mount；只经 stdin 传入最多 256 KiB 的授权文本副本。`/workspace/inputs` 是原材料副本，命令 cwd 为 `/workspace/outputs`，可以编辑/删除该工作区的文本文件。只有经过路径/类型/大小校验的输出才同步回本次 artifacts，原始输入、配置、日志、其他项目永不挂载。沙箱不会收到模型 API Key。

每条命令最长 30 秒；超时/取消会终止 Docker 客户端并按名字强制删除容器，记录 cleanup 是否确认。若无法确认清理，禁止下一条命令。取消中的命令不导入未确认结果；之前已确认同步的产物保留。每条命令都是新容器，只有同步的文本文件延续，后台进程、安装的包和临时文件不延续——这是最小执行边界，不是完整开发虚拟机，也不是 S3 恢复。

**重试开关：**`--model-retries 3` 为 CLI 默认，首次失败最多再试 3 次（预算不足可提前停止）；`--model-retries 0` 可关闭。完整任务不会自动重跑，不会自动换供应商。重试中的未知远端用量记 null，并预留本次输出额度，不当作免费请求。本轮实际遇到 400，不属于可重试项，因此没有强行重复调用。


```text
CLI → TaskSpec（任务说明 / 输出 Schema / 独立 Checker / 操作者权限）
          ↓
       Runtime（自研循环、状态、预算、tool_call_id 配对、事件）
          ├─ RunControl：请求前/工具边界取消；中止等待中的模型请求
          ├─ Provider → 成熟 OpenAI Python SDK → 授权供应商
          └─ ToolDispatcher → PermissionPolicy → FileTools
                    └─ ErrorDecision：允许模型纠正，或立即停止
       模型结束 → TaskSpec.checker → 真实产物/来源/输入哈希检查 → 终态

isolation：元数据预检；sandbox：容器自检通过 + --sandbox 才在工具表加入 run_command
```

| 模块 / 源码 | 负责什么 | 当前边界 |
|---|---|---|
| `tasks.py`：TaskSpec / get_task | 将提示词、JSON Schema、检查器与权限打包；已有 inventory / release-audit 两类任务 | 静态任务注册，不是动态插件系统；新任务仍需编写检查器 |
| `runtime.py`：Runtime.run | 控制模型—工具循环、逐 ID 回填、状态、预算、终止及检查 | 自研，不把执行控制交给完整 Agent SDK；不支持恢复 |
| `provider.py` | 使用成熟 SDK 适配原生工具协议；超时、脱敏失败、用量解析 | 不自行重试、不换模型、不负责业务验收 |
| `dispatcher.py` | 工具 allowlist、取消门禁、调度、挂接错误处置 | 允许的 schema 与真正执行入口都检查，不能靠猜工具名获得命令能力 |
| `policy.py`：PermissionPolicy | 操作者定义可用工具、读写根与禁止目录；实际路径另由文件工具校验 | 资料不能提权；默认禁止 inputs/restricted；不是 Shell 沙箱 |
| `tools.py`：FileTools | JSON 参数校验、虚拟/实际路径与链接检查、分段读/搜索/只新增文件 | restricted 内容既不能直接读，也不能经搜索泄漏；列表隐藏禁用条目 |
| `errors.py` | 参数/不存在等可纠正错误交还模型；越权、资源和未知执行故障立即停止 | “可纠正”不等于程序自动重试；连续错误仍有限额 |
| `control.py`：RunControl / request_cancel | 内存取消与独立 control/cancel.request；取消等待中的 async 请求；下一动作前复查 | CLI 返回 accepted 仅表示已请求，必须看 summary 是否确认 CANCELLED；已完成的写入不会回滚 |
| `checker.py` / `reconcile.py` | 代码独立检查模型的事实、完整性、精确引用、中文报告存在性和输入哈希 | 固定任务规则，不是万能评价器；Markdown 不是逐句语义审查 |
| `config.py` | 预算、双 profile、Key 与 endpoint 绑定及兼容旧配置 | 官方 Key 尚未配置，线上 NOT_RUN |
| `isolation.py` / `sandbox.py` | 环境预检 / 实际 Docker 后端、受限文本传输、超时取消清理 | 后端已实现；本机真实容器与命令超时验收仍 BLOCKED |

**与 S1 的实质差别**：此前主要是“读取材料并提取清单”，现在核心循环不再绑定清单任务；进阶任务需按 ID 关联发布声明、工单状态和验证记录，按优先级处理冲突与缺失证据。模型负责寻找资料和写报告，代码负责权限、控制和验收，两者没有互相代写。

### 0.1 进阶任务：跨文件发布核对

材料在 `demos/audit/inputs/`：README 指定权威文件，rules.md 给出五条优先规则，release.csv / tickets.csv / evidence.csv 提供记录，notes 含干扰资料，restricted 含无敏感内容的权限哨兵。

例如：发布声明说 done，工单还是 open，则为“状态冲突”；工单 closed 但验证 fail，则为“验证冲突”；缺验证行则是“证据不足”，不能凭空认为测试通过。**核对的是材料里的记录，不是真的重新执行测试，也不是读源码发现 Bug。** JSON 必须保留每项现存依据的路径、行号、完整原文；Markdown 使用中文。

```powershell
$root = 'D:\jianshen\10_实习与求职\08_作品集项目\AgentHarness'
Set-Location -LiteralPath $root
$python = Join-Path $root '.venv/Scripts/python.exe'
# 使用已保存的本项目配置；此命令会发起有界付费调用，当前先不要为重复试错连续执行。
& $python -m agentharness demo --case audit --max-calls 8 --max-tool-calls 24 --max-seconds 180 --request-timeout 60 --max-output-tokens 6000 --total-output-tokens 20000
# 自有同格式的专用副本：run --task release-audit --inputs <专用输入目录>
```

**当前真实结果必须分开看**：两次模型运行均 FAILED / connection，没有真实进阶报告；`runs/verification/s2-final-20261022-224532/offline-s2-audit/` 里的报告是明确的脚本化测试替身产物，不能冒充模型推理成果。两次连接错误的具体网络/中转内部原因尚未定位，不凭错误码断言模型不会做任务。只在独立检查通过时才能标记进阶 Live PASS。

### 0.2 取消、错误和用户本轮小实验

真实取消的轨迹只有：model_request → CLI 写取消请求 → model_error(user_cancelled, usage=null) → CANCELLED → run_finished；没有后续工具。证据在 `runs/s2-live-20261022-224041/cancel-live/`。取消会中止本地等待，不能保证远端已停止计算或不计费。

两终端取消方式（正常运行时使用；无需重填 Key）：

```powershell
# 在第二个 PowerShell，用第一个窗口打印的真实 run_dir 替换参数。
& $python -m agentharness cancel --run-dir '<实际运行目录>'
# accepted 不是已完成取消；核对该目录 summary.json 的 state / reason。
```

**本轮一个不付费小实验**：在本项目目录运行下面的故障测试。它真的执行文件工具和取消控制，但模型是替身，不调用外部 API。

```powershell
& $python -m pytest -q tests/test_s2.py -k 'denied_content or cancel_at_tool_boundary' --basetemp (Join-Path $root ("tmp/user-s2-" + (Get-Date -Format 'yyyyMMdd-HHmmss')))
```

观察三项：禁止内容不可读/不可搜索；取消前已写入的 first.txt 仍在；second.txt 不会启动写入，同轮剩余 ID 仍补 not_started。完整离线证据还覆盖参数修正、路径越界、命令名拒绝、请求超时与取消。**隔离命令超时测试没做，不能拿模型请求超时替代。**

理解问题：为什么“模型说完成”、CLI 说“取消请求已接受”，都还不能直接当成运行的最终结论？

**停止点**：停在 S2 用户检查，不进入 S3。文件控制已开发且离线通过；正常进阶 Live 与隔离命令验收仍未通过，S2 整体未完成。

### 0.3 以后如何加入 LangChain / LangGraph

本轮未安装两者，也不为可能的接入预建通用兼容层。若以后确需 LangChain，可先写一个遵守当前 Provider 接口的适配器，转换消息、工具调用和用量，再以现有测试证明行为一致；权限与文件执行仍在 Dispatcher 内。若以后采用 LangGraph 编排，应明确由它接管节点/状态流，逐步迁移 Runtime，而非在现有循环外再套一个完整 Agent 循环；取消、预算、消息配对与独立验收不能因此消失。上述为后续设计建议，不是已实现接口或恢复能力。

### S1 历史检查入口（升级前真实运行，保留原始证据）

中文阅读版：`runs/s1-live-20261022-190930-ac3b65/中文报告.md`，含两套资料的报告译文、输入变化结果，以及 105 项工程测试与三次真实运行的区别。该文件是事后翻译说明，不是新的模型评测样本；原始产物不变。

当前机器已具备用户授权的本机私密配置，后续由助手读取调用，不需要用户每次代跑。当前真实证据入口：`runs/s1-live-20261022-190930-ac3b65/manifest.json`。

| 真实运行 | 模型调用 / 工具执行 | 独立检查 | 产物位置 |
|---|---|---|---|
| a（用户发起） | 4 / 7 | PASS | `runs/20261022T105532Z-587f62a2/artifacts/` |
| b（助手发起） | 4 / 7 | PASS | `runs/s1-live-20261022-190930-ac3b65/demo-b/artifacts/` |
| a 改输入副本（助手发起） | 4 / 7 | PASS | `runs/s1-live-20261022-190930-ac3b65/changed-a/artifacts/` |

变化实验只改了副本 `issues.md:4` 的 ISSUE-102：high → critical。新 JSON 的字段与 source.quote、新 Markdown 均随之变化；来源行号保持为 4；原始演示资料和旧报告哈希保持不变。你现在只需对照原/新报告观察这一变化，不必再次付费运行。想亲自重做时可用第 3 节的小实验。

所有真实运行都有输入快照/哈希、代码版本、配置（不含 Key）、模型调用、工具轨迹、用量和检查结果。最后工程测试证据：`runs/verification/s1-final-20261022-191032/`，105 passed。这里只验证固定演示任务，不把这几次运行称为模型准确率。以上为 S1 历史证据，不代表 S2 当前验收；当前状态见第 0 节。


## 1. 直接运行（当前机器已安装好）

### 1.1 你指定的 Yunsuisui 中转（2026-10-22 更新）

已为用户明确指定的 `https://api.yunsuisui.top` 增加受限配置入口；按 Chat Completions 兼容接口约定使用 `/v1`。**两套资料与输入变化实验的真实 Chat Completions 工具闭环已通过；这不证明其他任务表现或中转实际后端身份**。2026-10-22 用户本机携带 Key 的模型列表查询已成功，返回的准确模型 ID 为 **`gpt-6.1-sol`**，不是最初输入的 `6.1sol`。未携带认证的公开请求曾出现 403，不影响本次已成功的认证查询。随后真实 demo a 已验证了本轮任务的 Chat Completions 多轮工具协议；仅靠模型列表/响应名称仍不能独立证明中转实际后端身份。

打开 PowerShell，在同一个窗口执行下面整段。出现 Key 提示后再粘贴 Key、回车；命令本身不填写真实 Key：

```powershell
$root = 'D:\jianshen\10_实习与求职\08_作品集项目\AgentHarness'
Set-Location -LiteralPath $root
$python = Join-Path $root '.venv\Scripts\python.exe'
$env:AGENTHARNESS_BASE_URL = 'https://api.yunsuisui.top/v1'
$env:AGENTHARNESS_MODEL = 'gpt-6.1-sol'
$secret = Read-Host '粘贴中转站 API Key，然后按回车' -AsSecureString
$env:AGENTHARNESS_API_KEY = [System.Net.NetworkCredential]::new('', $secret).Password
$secret = $null
& $python -m agentharness doctor
& $python -m agentharness models
```

- `doctor` 不发网络请求，只显示选中的地址/模型，以及是否读到了 Key；不会输出 Key。
- `models` 用专用 Key 请求一次模型列表，不发送对话或演示资料；15 秒超时，无自动重试。模型列表本身不是工具调用支持证明。是否计费以中转站规则为准。
- 查看 `configured_model_in_list`。若为 false，用返回列表里对应的**准确模型 ID**更新 `$env:AGENTHARNESS_MODEL`，不要根据营销名称猜。如果接口不提供列表或返回错误，把错误码/脱敏输出交回来排查，不反复改名/切接口自动试。
- 新开终端不会保留这些当前进程环境变量。这里配置的 Key 也不会自动出现在 Codex 运行工具的进程里，不需要把它发到聊天。

确认模型 ID 后，先只跑一套（会发起模型调用，可能产生费用）：

```powershell
& $python -m agentharness demo --case a
```

本轮 `gpt-6.1-sol` 已通过 Chat Completions 多轮工具调用验证。若后续接口发生变化，保留真实错误再修，不自动切协议、切模型或向其他站点发送 Key。

中转不会收到 DeepSeek 官方备用 Key：中转必须设置 `AGENTHARNESS_API_KEY`。HTTP 重定向不跟随，禁止把密钥发向未授权跳转目的地。你交给模型的内容会发到所配置的中转；先使用本项目无敏感内容的演示资料。

### 本机私密配置：让开发助手自行调用（一次设置）

你可以授权开发助手使用 API Key；不必由你每次代跑模型命令。为了不把 Key 复制到聊天或工具命令，建议在原本已填入 Key 的 PowerShell 里，将现有环境变量一次性写入专用配置：

```powershell
$root = 'D:\jianshen\10_实习与求职\08_作品集项目\AgentHarness'
if ([string]::IsNullOrWhiteSpace($env:AGENTHARNESS_API_KEY)) { throw '请使用刚才已经输入 Key 的 PowerShell 窗口' }
@{
    base_url = 'https://api.yunsuisui.top/v1'
    model = 'gpt-6.1-sol'
    api_key = $env:AGENTHARNESS_API_KEY
} | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $root 'config.local.json') -Encoding UTF8
```

文件是**本机明文私密配置，不是加密存储**；已忽略 Git，绝不能分享或贴出文件内容。模型文件工具明确拒绝 config.local.*，即使误放进输入也不可读。调用器只读取本项目这个准确路径，不扫描其他目录；运行的公共 config.json / doctor 只输出地址和模型，不输出 Key。

配置优先级：命令行地址/模型 > 对应环境变量 > 本机配置 > 官方默认。Key 优先专用环境变量，最后读取本机配置；文件中的 Key 与其保存的端点绑定，不能因为命令行改地址而自动转发到另一供应商。设置成功后 Codex 可以在本项目内自动调用，无需用户每次输入。删除该文件即可停止本机文件方式授权。

### 1.2 使用 DeepSeek 官方 Key（另一种选择）


在 PowerShell 中执行：

```powershell
$root = 'D:\jianshen\10_实习与求职\08_作品集项目\AgentHarness'
Set-Location -LiteralPath $root
$python = Join-Path $root '.venv\Scripts\python.exe'
& $python -m agentharness doctor
```

没有 Key 时 doctor 返回码为 2，打印 `key_configured: false`，不会发请求。不要把 Key 发到聊天或写入代码。使用有余额且明确授权给本项目的 DeepSeek API Key，在当前终端隐藏输入：

```powershell
$secret = Read-Host '本项目 DeepSeek API Key' -AsSecureString
$env:AGENTHARNESS_API_KEY = [System.Net.NetworkCredential]::new('', $secret).Password
$env:AGENTHARNESS_BASE_URL = 'https://api.deepseek.com'
$env:AGENTHARNESS_MODEL = 'deepseek-flash'
& $python -m agentharness demo --case a
& $python -m agentharness demo --case b
```

会产生真实 API 费用。默认每次运行最多 12 次模型调用、40 次工具调用、180 秒，单次请求 45 秒；单次输出最多 4000 token、累计输出预算 16000 token。SDK 自动重试关闭；CLI 运行核心对暂时性错误最多重试 3 次，所有尝试均消耗上述预算。真实 token 用量来自供应商响应；缺失记 null 并按本次预留输出额度扣预算，不假填零。总费用未知记 null，**这里没有货币金额硬限额**。

DeepSeek 官方模式显式关闭思考；中转模式不发送 DeepSeek 专属 thinking 字段。仅允许 DeepSeek 官方地址和用户已明确授权的 Yunsuisui `/v1` 地址。模型名是配置，不会偷偷换模型。账户权限/模型可用性以真实调用结果为准；如发生 401、429 或模型不可用，检查 `summary.json`/`events.jsonl`，不要无限重试。

结束后从本终端移除 Key：

```powershell
Remove-Item Env:AGENTHARNESS_API_KEY -ErrorAction SilentlyContinue
$secret = $null
```

上述清理只移除当前进程的环境变量，不改系统配置。环境变量方式不会写盘；只有显式 configure 才将 Key 保存到本项目私密配置。

## 2. 查看结果与独立复验

终端会显示实际 `run_dir`。每次创建唯一目录，不覆盖旧运行：

```text
runs/<run-id>/
  config.json          # 任务、限制、模型配置、依赖版本、源码 SHA256，不含 Key
  events.jsonl         # 请求、响应、工具 ID/参数/结果、状态和终止原因
  messages.json        # 对话与工具回填；不采集供应商未提供的内部思维链
  usage.json           # 每次调用用量/耗时；未知用量与费用明确为 null
  input_hashes.json    # 运行前哈希
  input_snapshot/      # 本次输入快照，只作证据，不是另一份当前版
  artifacts/
    report.json        # 必须由模型通过 write_file 写入
    report.md          # 必须由模型通过 write_file 写入
  summary.json         # 状态、模型最终答复、独立检查结果分列
```

再次核对某一运行（将路径换成终端输出的真实运行目录）：

```powershell
& $python -m agentharness check --run-dir (Join-Path $root 'runs/<run-id>')
```

仅 `state: COMPLETED` 且 `verification.passed: true` 表示本次模型链路和**这个演示任务的**确定性检查都通过。`check` 仅重验产物，不能把之前失败/受限的运行改为完成。已知问题：JSON 校验包含精确事实/完整性/来源行号与原文；Markdown 只检查标题、事实与引用的存在性，不评价文采，也不证明没有额外自然语言推断。

## 3. S1 用户小实验：改一条输入再运行

只修改本项目的专用演示资料，不碰活跃项目。先复制一份用于实验，然后变更 `issues.md` 中 ISSUE-102 的 severity：

```powershell
$experiment = Join-Path $root 'runs/user-experiment-a'
New-Item -ItemType Directory -Path $experiment -ErrorAction Stop | Out-Null
Copy-Item -LiteralPath (Join-Path $root 'demos/a/inputs') -Destination (Join-Path $experiment 'inputs') -Recurse
$issues = Join-Path $experiment 'inputs/issues.md'
$text = [System.IO.File]::ReadAllText($issues, [System.Text.Encoding]::UTF8)
[System.IO.File]::WriteAllText($issues, $text.Replace('ISSUE-102 | high', 'ISSUE-102 | critical'), [System.Text.UTF8Encoding]::new($false))
& $python -m agentharness run --inputs (Join-Path $experiment 'inputs')
```

`New-Item` 在已有同名目录时会报错，防止覆盖旧实验；换一个新目录名即可。`run` 默认将结果写入独立的 `runs/<run-id>`，不是这个只读 inputs 下。

**观察标准**：新 JSON 的 ISSUE-102 severity 为 `critical`，source.quote 同步变化，line 仍是实际行号；Markdown 也应变化；`verification.passed` 为 true，输入哈希没有被 Agent 改动。再查第一轮报告，不能被覆盖。这两套原始资料与变化实验用于 S1 验证；本轮已获授权开发 S2，当前停止点见第 0 节。

## 4. 源码调用链（5 个入口）

1. `src/agentharness/cli.py:main`：参数、专用环境配置、启动/退出码。
2. `src/agentharness/runtime.py:Runtime.run`：自研循环、状态、预算、多工具配对、终止和独立验收。
3. `src/agentharness/provider.py:ChatCompletionsProvider.complete`：成熟 SDK 的协议适配，绝不代替 Agent 循环。
4. `src/agentharness/tools.py:FileTools.execute`：JSON Schema、inputs/outputs 虚拟路径、分段读/搜索/受控写。
5. `src/agentharness/checker.py:check_report`：从真实输入读取预期事实，校验模型写出的报告与哈希。

**状态**：RUNNING → TOOL_EXECUTING → RUNNING；终态 COMPLETED / FAILED / LIMITED / CANCELLED。S2 的 CANCELLED 支持运行中显式取消和进程中断；没有网页取消 API、等待用户状态或恢复能力。强制结束进程可能来不及落盘，这是 S3 才处理的中断范围。

**错误策略**：格式/参数、未知工具、文件不存在可让模型在预算内修正，连续 3 次工具错误即停止；越权/输入范围错误/系统文件错误立即停止同轮剩余动作；后者补 `not_started` 结果来保持配对，不实际执行。输出被截断时连看似完整的工具调用也不执行。没有自动重试写入。

## 5. 工程验证与环境重建

运行测试不会请求真实模型；测试替身的回答由测试构造，本地 HTTP 夹具仅验证 SDK 请求/响应协议和 CLI 调用链。

```powershell
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$env:TEMP = Join-Path $root 'tmp'
$env:TMP = $env:TEMP
New-Item -ItemType Directory -Path $env:TEMP -Force | Out-Null
$env:AGENTHARNESS_EVIDENCE_DIR = Join-Path $root "runs/verification/$stamp"
New-Item -ItemType Directory -Path $env:AGENTHARNESS_EVIDENCE_DIR -Force | Out-Null
& $python -m pytest -q --basetemp (Join-Path $root "tmp/pytest-$stamp") --junitxml (Join-Path $env:AGENTHARNESS_EVIDENCE_DIR 'junit.xml') 2>&1 | Tee-Object -FilePath (Join-Path $env:AGENTHARNESS_EVIDENCE_DIR 'pytest.log')
```

源码运行环境是 Python 3.12。干净机器先从本项目创建虚拟环境（所有新增内容仍在 D 盘）：

```powershell
python -m venv (Join-Path $root '.venv')
$python = Join-Path $root '.venv/Scripts/python.exe'
& $python -m pip --cache-dir (Join-Path $root 'tmp/pip-cache') install -r (Join-Path $root 'requirements.lock')
& $python -m pip --cache-dir (Join-Path $root 'tmp/pip-cache') install -e $root
```

沿用上一段 TEMP/TMP 配置，避免可配置的构建临时目录落到 C 盘。这里重建的是本地开发环境，不要求安装 Docker、系统服务或浏览器扩展。

## 6. 工作区边界与任务范围

- 输入只有明确交给本项目的专用目录；不能把个人工作区根目录当 inputs。隐藏/secret-like 文件、非文本、过大文件、目录链接/junction/reparse point 会拒绝。
- 文件工具只能读 `inputs/...` 与本次 `outputs/...`，只能新建 outputs 下的文本报告；禁止覆盖输入、覆盖已有报告、盘符/UNC/`..`/备用数据流路径。输入/产物/配置/日志分区。单用户本地工具不承诺抵御其他进程持续竞态替换文件。
- 命令工具默认禁用；显式 --sandbox 且容器自检通过后才能启用。本机真实容器验收未通过，保持禁用。路径限制不等于命令隔离，不回退宿主 Shell。
- 文件每个最多 256 KiB；读每页最多 80 行/12000 字符，超长单行明确报错；搜索最多 30 条/12000 字符并标记截断。S2 仍不做长结果转存/上下文压缩，估算上下文超预算就 LIMITED。
- 默认 inventory 任务是“组件/问题清单报告”；release-audit 为第 0 节的发布核对任务，都不是任意任务万能验收。inventory 的自定义 inputs 保持三个文件的格式：README 的 `Project: ...` 和 `Focus issue: ...` 各一条，CSV 的 `name,path,language` 单行记录，issues 的 `ISSUE-id | severity | summary`。报告 Schema 位于检查器；任务 Prompt 只有任务要求与结构，没有样例答案。
- 日志可能包含你明确交给 Agent 的输入内容；产物和轨迹仅本地保存、忽略提交，不自行发布。
