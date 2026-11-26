# AgentHarness 持续开发说明

自然语言技术总览：[项目技术简记](D:/AgentHarnessRuntime/docs/项目技术简记.md)（用于理解主链路、当前能力与边界；同一文件持续更新）。

技术机制与证据的持续增量索引：[技术证据表](D:/AgentHarnessRuntime/docs/技术证据表.md)（不替代本计划的实现与部署状态）。

## 2026-11-26 EvalHarness RSI｜Worktree 门禁离线验证

- 新增受信控制面 `eval/eval_harness/rsi_runner.py`：仅接收补丁字节，用明确的基线提交新建 `rsi/trial-*` Worktree；只允许白名单下的 Prompt 字符串，最多 2 文件、增删合计 80 行。过静态语法、基础导入和固定 41 项零 Token 测试后才进入比较。目标题要升分，护栏题不能降分，每道题的成本不能上升；清理通过后以比较并更新引用的方式快进 `rsi/candidate`，不 checkout 或修改主分支。
- 离线验收 **49 通过**（含原 41 项及 8 项 RSI 验证）。临时 Git 仓库中越界补丁判 `VIOLATION`、语法错误判 `GUARD_FAILED`，均未调用评估替身；正常补丁在 Worktree 实跑 41/41 后，用模拟分数完成候选快进。三项均清除实验 Worktree 与分支，主分支/工作树未变；未启动容器，按实验标签复查容器/网络/卷 0/0/0。[测试日志](/D:/AgentHarnessRuntime/tmp/eval-harness/rsi-control-offline-20261126/pytest-combined.log)
- **真实 RSI `BLOCKED`**：本机权威目录 `D:\AgentHarnessRuntime` 无 Git 元数据，无法指定可信基线提交；未初始化或伪造仓库。原首轮使用参考适配器，不是 Runtime；真实配对适配器及提案、基线和候选共用的 US$0.50 调用前扣留尚未接通。离线只验证同一账本最多 3 轮、US$0.50 的预留规则，未验证真实付费硬限。已从既有脱敏诊断选 `large-scale-text-editing`；`scb-database_migration` 有夹具权限混杂，不作为模型负例。真实新增请求 0、Token 0、费用 US$0，正式 `rsi/candidate` 未创建，首轮原成绩不变。[收据](/D:/AgentHarnessRuntime/tmp/eval-harness/rsi-control-offline-20261126/rsi-receipt.json)

## 2026-11-26 独立 EvalHarness｜静态任务分层正式验收

**阶段决定：接受 `task-tiered-v1` 为 EvalHarness 正式首轮收口基线。** 保留 `CONDITIONAL_PASS` 和原始成绩：并发 **3**，有效判分 **10/12（83.33%）**，排除活服务题后的统一得分 **7/9（77.78%，仅有效分）**，主试次单题均价 **US$0.0235**（按 12 道排程题计），预检与正式均无容器 / 自定义网络 / 卷残留。到此结束本阶段；不加预算凑 90%，不重跑、不重判。本次收口只写本文，新增模型请求 **0**、Token **0**。

- `task-tiered-v1` 在准入和正式运行清单中按冻结开发套件锁定 8 道 `standard`、4 道 `incremental`：分别每题 24 次、每关 20 次调用，均为单请求 180 秒总时限、60 秒读空闲、16,384 输出 Token；330 秒题目墙钟、40 次工具调用和批次费用护栏不变。相同命令连续三次返回相同的完整非零退出输出，结束求解并保留原评分证据；仅有正常评分证据才归 `AGENT_FAIL`，不掩盖评分器异常。离线回归 41 通过，实模未触发此熔断。题集、镜像、评分、官方 Low/SSE 路由、并发 3 和重复名单不变，独立新目录，不触碰全池/封存或合并旧分。[回归](/D:/AgentHarnessRuntime/tmp/eval-harness/official-low-r1-tiered-v1-offline-20261126/pytest-targeted.log) · [清单](/D:/AgentHarnessRuntime/tmp/eval-harness/official-low-r1-live-20261126-tiered-v1/run/live-manifest.json)
- **CONDITIONAL_PASS，未到 90%**。主试次 12/12 完成，1105.17 秒、0.65 题/分钟；8 PASS、2 AGENT_FAIL、0 PROVIDER_ERROR、0 ENV_OR_GRADER_ERROR、2 BUDGET_STOPPED。有效 10/12（83.33%）；统一组有效 9/11，7/9（77.78%）通过。此前四道无效题中 `scb-circuit_eval` 获 1，`scb-database_migration`、`scb-log_query` 获有效 0；`write-compressor` 本轮触发 16K 输出上限，`large-scale-text-editing` 触发 24 次调用上限。3/3 重复均通过，统一组两对 Pass@2 / Pass^2 均 100%，观察分歧与均值差均 0，不足以标定 δ；服务题主/重复各 1.0，单列。[正式报告](/D:/AgentHarnessRuntime/tmp/eval-harness/official-low-r1-live-20261126-tiered-v1/run/report.json)
- 所有 205 个请求均有可计费用量，按冻结价格估算总费用 US$0.329579100（含握手和重复，不是账单）；主试次每排程题 US$0.023541641。付费前 12/12 Null=0、3/3 代表 Oracle=1，模型请求 0。预检与正式嵌套引擎销毁前、外层清理后均无容器/自定义网络/卷残留。[准入](/D:/AgentHarnessRuntime/tmp/eval-harness/official-low-r1-preflight-20261126-tiered-v1/run/admission-pass.json) · [预检清理](/D:/AgentHarnessRuntime/tmp/eval-harness/official-low-r1-preflight-20261126-tiered-v1/cleanup-receipt.json) · [正式清理](/D:/AgentHarnessRuntime/tmp/eval-harness/official-low-r1-live-20261126-tiered-v1/cleanup-receipt.json)

### 零 Token 轨迹复盘｜后续 RSI 案例

以下只读原始运行目录。三题实存为结构化 JSONL 和评分收据，未见独立的标准 ATIF 文件；归因依据工具动作、用量和断言，不引用原始推理正文。

| 案例 | 可核验的行为与归因 | 后续可验证的改进方向 |
|---|---|---|
| `write-compressor` · 规划低效 | 首次工具调用成功读到解压源码和样本；第 2 次模型响应 `finish=length`，16,384 个输出 Token 全记为推理 Token，没有发出工具调用。全程仅一次只读工具调用，无实现或回环验证动作。瓶颈在把分析转为可检验步骤，不是工具报错或 SSE 截断。[轨迹](/D:/AgentHarnessRuntime/tmp/eval-harness/official-low-r1-live-20261126-tiered-v1/run/traces/write-compressor__Mv3s8qQ.jsonl) | 先做一个最小实现，用少量样本做压缩→解压的往返验证，再扩展；观察首次可验证产物出现的轮次。 |
| `large-scale-text-editing` · 工具选用与交付优先级失当 | 24 次请求各执行一次工具调用。预期文件在沙盒不可见后，多次扩大搜索到与任务无关的系统位置；第 22 次临时宏与从输入生成的本地去空格对照匹配，但不是正式 Oracle。最后两次又回到环境查找，轨迹未见写入规定的 `/app/apply_macros.vim`。并非同一命令重复报错，故未触发原熔断。[轨迹](/D:/AgentHarnessRuntime/tmp/eval-harness/official-low-r1-live-20261126-tiered-v1/run/traces/large-scale-text-editing__Pq5jScn.jsonl) | 预期文件不可见后停止向外搜索；优先写到交付路径，再对自建样例做有界校验。观察无关调用数与交付路径是否落盘。 |
| `scb-database_migration` · 评分夹具权限混杂，不能归为纯模型失败 | 两关分别用 19 / 15 次请求，均正常结束并留快照；在可写 `/tmp` 的自测有迁移成功输出。正式 JUnit 的失败为第一关 **24/39**、第二关保留 **24/39**、第二关新增 **14/23**；全部报数据库无法打开或只读。冻结评分适配器把临时夹具挂载到 `/fixtures` 后以 UID/GID 65534 运行，复制时未显式把写权限交给该用户。现有证据强指向夹具权限，不能据此断言产物本应通过。[轨迹](/D:/AgentHarnessRuntime/tmp/eval-harness/official-low-r1-live-20261126-tiered-v1/run/traces/scb-database_migration__JPqGt35.jsonl) · [计分明细](/D:/AgentHarnessRuntime/tmp/eval-harness/official-low-r1-live-20261126-tiered-v1/run/jobs/official-primary/scb-database_migration__JPqGt35/verifier/checkpoints.json) · [冻结评分适配器](/D:/AgentHarnessRuntime/tmp/eval-harness/official-low-r1-live-20261126-tiered-v1/standalone/eval/eval_harness/scb.py#L95) | 保留本轮原账本 `AGENT_FAIL=0`，但不作为 RSI 模型负例；“0 个 `ENV_OR_GRADER_ERROR`”是原报告分类，不排除这项夹具隐患。后续如开启新阶段，先用零 Token 可写性正对照区分权限与实现问题。 |

## 2026-11-26 独立 EvalHarness｜16K 输出预算正式首轮

- 新批次只改每响应输出上限 4,096→16,384 Token、每题模型调用上限 20→24（SlopCodeBench 每关 10→12），不合并旧分。正式清单核对任务输入、镜像与依赖、评分、官方 `deepseek-flash` / thinking enabled / `low` / SSE、并发 3 与重复名单一致。专项离线回归 31 通过。只挂载冻结开发集；零 Token 门禁 12/12 Null=0、3/3 代表 Oracle=1，之后才打开正式付费客户端。[回归](/D:/AgentHarnessRuntime/tmp/eval-harness/official-low-r1-budget16k-offline-20261126/pytest-targeted.log) · [准入](/D:/AgentHarnessRuntime/tmp/eval-harness/official-low-r1-preflight-20261126-budget16k/run/admission-pass.json) · [运行清单](/D:/AgentHarnessRuntime/tmp/eval-harness/official-low-r1-live-20261126-budget16k/run/live-manifest.json)
- **CONDITIONAL_PASS**。主试次 12/12 完成，602.27 秒、1.20 题/分钟；7 PASS、1 AGENT_FAIL、2 PROVIDER_ERROR（收到 HTTP 200 后触发 70 秒请求总时限）、0 ENV_OR_GRADER_ERROR、2 BUDGET_STOPPED（均为增量题调用次数限制）；有效判分 8/12（66.67%，未到 90%）。无输出长度或 SSE 体积止损。统一组有效 7/11，通过 6/7（85.71%，只含有效分）；3/3 重复均通过，统一组 2/2 有效配对，Pass@2 / Pass^2 均 100%，观察分歧率和配对均值分差均 0；样本不足以标定 δ。`nginx-request-logging` 主/重复各 1.0，单列。
- 全轮 152/154 请求有用量，已知费用估算 US$0.223601760（含握手与重复）；主试次已知部分 US$0.016798728/排程题。两个超时无用量，完整费用与均价未知，不能把预留当账单。预检与正式两次嵌套引擎销毁前、外层处置后容器/自定义网络/卷均 0/0/0。下一轮需先冻结是否调整单请求时限或增量题每关调用配额；若用分差判增益，另定重复样本后再标定噪声。[标准报告](/D:/AgentHarnessRuntime/tmp/eval-harness/official-low-r1-live-20261126-budget16k/run/report.json) · [预检清理](/D:/AgentHarnessRuntime/tmp/eval-harness/official-low-r1-preflight-20261126-budget16k/cleanup-receipt.json) · [正式清理](/D:/AgentHarnessRuntime/tmp/eval-harness/official-low-r1-live-20261126-budget16k/cleanup-receipt.json)

## 2026-11-26 独立 EvalHarness｜SSE 修复与首轮正式收口

- 原累计原始 JSON 限制拆为流 16 MiB、单行 512 KiB、实际拼装内容 1 MiB；以有界字节流解析，拒绝意外压缩；响应内容分片线性拼装。超过 1 MB 的离线 SSE 回放保留推理字段、工具参数和用量，三项硬上限分别拒绝；专项回归 31 通过。新目录零 Token 门禁再次通过 12 个 Null / 3 个代表 Oracle。正式批复核旧冻结任务、镜像、路由、预算、并发、重复及评分摘要相同；执行器代码只改 `reference_agent.py`。旧跑次未修改或续跑。[离线测试](/D:/AgentHarnessRuntime/tmp/eval-harness/official-low-r1-sse-offline-20261126/pytest-targeted.log) · [新门禁](/D:/AgentHarnessRuntime/tmp/eval-harness/official-low-r1-preflight-20261126-sse/run/admission-pass.json)
- **正式验收 FAIL，但 SSE 止损问题已消失。** 官方 `deepseek-flash` / enabled / low / SSE，主试次 12/12，3 并发，253.03 秒、2.85 题/分钟；3 PASS、7 `BUDGET_STOPPED`（6 输出长度、1 调用次数）、2 `PROVIDER_ERROR`（`ConnectError`，无 HTTP 状态），其余 0。86 个请求无 SSE 体积异常；统一组 11 题仅 2 个有效且均通过；重复 3/3，统一 0/2 有效配对，不报告 Pass@2/Pass^2 或 δ。活服务主/重复均 1.0，单列。失败原因不计入有效 0 分。
- 全轮 84/86 有用量回执，已知估算 US$0.103194132（含探针与重复），主试次已知部分 US$0.006838272/排程题；两次连接异常无账单回执，完整费用不可核实。预检与正式的嵌套及外层清理后容器/自定义网络/卷均 0/0/0。下一轮若改每响应 4096 Token 或每题调用上限，先冻结为新的预算口径，不能并入本轮。[正式报告](/D:/AgentHarnessRuntime/tmp/eval-harness/official-low-r1-live-20261126-sse/run/report.json) · [正式清理](/D:/AgentHarnessRuntime/tmp/eval-harness/official-low-r1-live-20261126-sse/cleanup-receipt.json)

## 2026-11-26 独立 EvalHarness｜零 Token 门禁与官方 Low + SSE 首轮

- 独立两阶段入口 `eval/run_eval_harness_admit_then_live.ps1`。零 Token executor 无外网、不挂凭据；使用全新、无外网的嵌套 Docker 引擎按 Harbor 的原始 registry digest 运行内核探测，随后逐题确认求解环境中的 Harbor 拒绝外连策略已装载。正式阶段只能另开目录，并验任务、镜像、代码、依赖与预检收据一致；不挂 Oracle 或旧全池，不运行全池选择器。
- 零 Token 预检通过：12/12 有效 Null=0；`regex-log`、`nginx-request-logging`、`scb-code_search` 的代表 Oracle=1.0（SCB 两关均通过）。四个 SCB 包装入口不自行产分，原断言照跑。`circuit_eval` 的旧 CLI 转接器曾截获提交 CLI 的 `--help`，造成一条 retained Null 断言误通过；现由实际提交处理，不改变断言、覆盖数量或二元分。定向回归 27 通过，预检内外层容器/自定义网络/卷残留均 0/0/0。[门禁收据](/D:/AgentHarnessRuntime/tmp/eval-harness/official-low-r1-preflight-20261126g/run/admission-pass.json) · [清理收据](/D:/AgentHarnessRuntime/tmp/eval-harness/official-low-r1-preflight-20261126g/cleanup-receipt.json)
- **正式验收 FAIL（不是模型能力结论）**：官方 `deepseek-flash` / thinking enabled / `low` / SSE，不换路由、不补跑；主试次完成 12/12、并发 3、201.01 秒、3.58 题/分钟。4 PASS、8 `PROVIDER_ERROR`，其他 0；统一 11 题仅 3 有效且均通过。重复 3/3；活服务 `nginx-request-logging` 主/重复均 1.0，单列。统一 0/2 有效配对，不报告 Pass@2、Pass^2 或噪声带。10 个无效响应都已收到 HTTP 200，均由本地 SSE 解析器累计原始 JSON payload 上限触发 `response_size_limit`，不是接口 HTTP 错误，也不计 0 分。主批 49/57 个请求有用量记录；全批 57/67 个，含探针/重复的已知估算 US$0.0179292，另 10 个请求费用未知。预检及正式的内层和清理后外层残留均 0/0/0。[正式 JSON](/D:/AgentHarnessRuntime/tmp/eval-harness/official-low-r1-live-20261126g/run/report.json) · [正式清理](/D:/AgentHarnessRuntime/tmp/eval-harness/official-low-r1-live-20261126g/cleanup-receipt.json)。下一步先用离线 SSE 回放验证聚合限制只约束实际内容和单事件大小，并确保异常与未知用量分别留证；本批不改分、不重跑。

## 独立 EvalHarness｜官方 Low + SSE 首轮止损（official-low-r1-20261125）

- **FAIL，未启动正式答题。** 独立 Linux 执行器仅挂载新目录中的冻结开发题、适配器与只读凭据，使用自有且无外网的嵌套 Docker 引擎，不挂载旧题库/封存材料/宿主 Docker socket，也未调全池选择器。Docker Desktop manifest digest 与隔离引擎 image config digest 由归档内容校验关联，预检发现的标识差异未通过放宽校验解决。
- 官方 `api.deepseek.com` / `deepseek-flash` / `thinking.enabled` / `reasoning_effort=low` / SSE 探针 HTTP 200，收到推理字段和工具调用。全轮仅该探针一次（348 prompt、122 completion Token；公开时段价估算 $0.0001254，非账单）。12 主试次、并发 3、3 重复已冻结；Harbor 初始化拒绝 8 个 Terminal-Bench 环境的网络策略（嵌套引擎缺按 digest 可运行的 Harbor 内核探测镜像），4 个 SCB 包装缺 Harbor 要求的 `tests/test.sh`。无任务评分回执，活服务 `nginx-request-logging` 单列且无分；不计算总分、重复统计或每题费用，也不自动重放。
- 已将同一隔离环境的 12 题 Null=0 审核移至付费前，测试盖住失败时不得创建付费客户端；环境依赖与 SCB 包装尚待零 Token 真实验收。定向回归 **23 通过**；嵌套引擎销毁前及本轮归属外层资源清理后，容器/自定义网络/卷均为 **0 / 0 / 0**。[止损报告](/D:/AgentHarnessRuntime/tmp/eval-harness/official-low-r1-20261125/stop-report.json) · [清理收据](/D:/AgentHarnessRuntime/tmp/eval-harness/official-low-r1-20261125/cleanup-receipt.json) · [回归](/D:/AgentHarnessRuntime/tmp/eval-harness/official-low-r1-20261125/pytest-targeted.log)

## 2026-11-25 独立 EvalHarness｜首轮开发集核实与付费门禁

- `eval/eval_harness` 不导入 Runtime、旧 Bridge 或历史基线代码；Harbor 0.25.0 CLI、独立依赖锁、结果目录与适配器入参已落地。隔离副本甚至禁止导入这些模块，合成双门禁、分开 verifier、重判和定向取消仍通过。不改日常服务、不重写旧基线或旧证据。
- 8 个 Terminal-Bench 开发题的 16 个新 Oracle/Null 与旧二元分和逐测试结果一致；`query-optimize` 两个控制因 verifier 未返回被定向停止，不计有效分。`regex-log` 正负两次独立容器重判一致，`nginx-request-logging` 仅活态评分，SlopCodeBench `code_search` 两关双门禁与 Oracle 快照重判一致。合规回归 89 通过、排除 1 项；适用运行的容器 / 网络 / 卷残留 0 / 0 / 0。
- **首轮验收 FAIL、未付费。** 首次运行旧 Bridge 全组回归误执行全池选择器，读取了历史 sealed 划分中题目的题面/配置来计算哈希，不符合本轮边界。已禁用该运行目录的付费执行。无官方 API 请求、无 Token、无正式实模分数或经验噪声带；12 个可排程开发题/家族只是计划分母。[标准化报告](/D:/AgentHarnessRuntime/tmp/eval-harness/official-r1c-20261125/report.md) · [零 Token 对照](/D:/AgentHarnessRuntime/tmp/eval-harness/official-r1c-20261125/parity.json) · [停止收据](/D:/AgentHarnessRuntime/tmp/eval-harness/official-r1c-20261125/live-blocked.json)

## 2026-11-25 独立 EvalHarness｜正式题评分对照与中转冒烟

- 在已入池的 Terminal-Bench 开发集中选 `regex-log`、`cancel-async-tasks`、`nginx-request-logging`，覆盖文本文件交付、行为测试和依赖活服务的同容器评分。任务、镜像和依赖缓存锁核对不变。Harbor 0.25.0 原生 Job 的六组 Oracle／Null 均与旧入口一致：三题分别为 1/1、6/6、8/8 通过（Oracle），0/1、0/6、0/8（Null）；每题 Oracle 1.0、Null 0.0。无异常未评分或归属 Docker 资源残留。[评分对照](/D:/AgentHarnessRuntime/tmp/eval-harness/formal-20261125/parity.json)
- 同一 `deepseek-v4.1-flash / high` 中转先发一次 SSE 工具冒烟，再做同请求非流式对照。两次均 `provider_timeout`；第二次为 `ReadTimeout`，约 46.1 秒，无 HTTP 状态与用量回执。累计 2 次传输尝试，无已知账单金额；$0.4016384 是未结算保守预留。门禁未启动正式实模 Solver。结果不能归因到 SSE，也不改既有基线。[SSE 收据](/D:/AgentHarnessRuntime/tmp/eval-harness/formal-live-20261125/receipt.json) · [非流式收据](/D:/AgentHarnessRuntime/tmp/eval-harness/formal-live-control-20261125/receipt.json)

## 2026-11-25 独立 EvalHarness｜Harbor 本机试点

- Harbor 0.25.0 原生 Job 负责调度、沙箱和评分生命周期，EvalHarness 负责 Oracle/Null 准入、冻结、结果分类与留证。现有 Runtime 经原适配器处理任务。入口和复现说明见 [EvalHarness README](/D:/AgentHarnessRuntime/eval/eval_harness/README.md)。
- 两个合成夹具分别校准为 Oracle 1.0、Null 0.0。脚本驱动 Runtime 后文件题及运行态题各得 1.0。文件题验出 Solver、评分和重判分属三个容器，重判未启动 Solver，产物哈希一致。运行态题在原试次容器访问存活的本地服务。并行取消中目标试次资源清空，另一试次保存原容器并以 1.0 完成。
- 同一文件夹具每档 8 次，并发 1/2/4/8 分别耗时 314.77/164.67/87.61/53.23 秒，四档均 8/8 有效分。最终 41 份试次收据含 40 个有效分、1 个计划取消，九个 Job 的归属容器、网络及卷残留均为 0。模型 API 请求为 0。[最终 JSON 收据](/D:/AgentHarnessRuntime/tmp/eval-harness/final-20261125/receipt.json) · [专项回归 112 通过，1 个旧可选 Docker 夹具跳过](/D:/AgentHarnessRuntime/tmp/eval-harness/pytest-final-20261125.log)。
- Windows 默认编码会导致 Harbor 读 UTF-8 轨迹失败，入口预检要求 `python -X utf8`。初版 300 秒 Job 限时截断串行第 8 项，最终改为 600 秒并完整重验。两份失败记录分别见 [编码](/D:/AgentHarnessRuntime/tmp/eval-harness/verified-20261125/receipt.json) 和 [时限](/D:/AgentHarnessRuntime/tmp/eval-harness/accepted-20261125/receipt.json)。证据范围为单机可信合成任务和协作取消。正式题评分等价、多机容量、进程强杀恢复和 DeepSeek 中转接线待另行验证。

## 2026-11-24 受控 RSI 实模单轮：接线通过，开发臂无分自动拒收

- [实模入口](/D:/AgentHarnessRuntime/eval/rsi_pilot/cycle_live.py)接入实际 GPT `gpt-6.2-sol / high`、Responses SSE、单连接无复用、三次瞬时重试及并发 1。45 次独立硬闸，继承 v2 试次限额。新入口只加载授权单项的预解包材料，不打开全量归档；实模下游加载只有开发净增 +1 后触发，选择集原版只在该门禁之后执行。离线 75 通过、1 个可选 Docker 跳过（[接线](/D:/AgentHarnessRuntime/tmp/rsi-cycle-live-wiring-20261124.xml) · [回归](/D:/AgentHarnessRuntime/tmp/rsi-cycle-live-regression-20261124.xml)）。
- 本轮实际只跑 `database_migration` CP2 的候选臂。冻结 GPT 原版旧关 39/39、新关 17/23、整题 0.0；新臂写出临时草稿并留存快照，尚未完成交付时连续四次响应头前 `ConnectError`（首次及三次重试），未进入审查、修订或评分，不当作零分；自动 `Reject / invalid_dev_evaluation`。本次纯文件 Solver 实际曝光 9 项工具，记录 26 次成功工具调用，软拒绝 0。未验证实模修订或提分。
- 共计 17/45 传输尝试（Proposer 2、Solver 15、审查与修订 0），8 份用量回执：输入 114,793、输出 13,202（含推理 2,627）；9 次连接建立错误，均发生于 HTTP 响应头前，无已建立 SSE 中途断流证据。在途 0，未达预算闸。未补跑、没有打开实模下游或读取封存集，没有改变原版分数、权限、评分或日常配置。
- 自动收据：[Markdown](/D:/AgentHarnessRuntime/tmp/rsi-cycle-gpt-live-20261124/receipt.md) · [JSON](/D:/AgentHarnessRuntime/tmp/rsi-cycle-gpt-live-20261124/receipt.json) · [传输账本](/D:/AgentHarnessRuntime/tmp/rsi-cycle-gpt-live-20261124/ledger.json)。

## 2026-11-24 受控 RSI 单轮闭环：离线验通，未接实模

- [核心编排](/D:/AgentHarnessRuntime/src/agentharness/rsi_cycle.py) 与 [离线 CLI](/D:/AgentHarnessRuntime/eval/rsi_pilot/cycle.py)：只把 Dev 匿名类别计数给 Proposer，最多两种候选；自动对冻结原分过开发、迁移与逐题护栏，失败只丢覆盖层，双通过只导出新版本。复用 Runtime、PolicyBundle、独立审查与干净修订、产物快照和用量归一；无实模开关，不改日常策略。
- A：最佳 Dev `+1`（门槛 `+2`），下游零读取/请求，Reject。B：Dev `+2`、迁移 `+1`，护栏 `1→0`，Reject。C：Dev `+2`、迁移 `+1`、护栏 `1→1`，Promote 并导出 v2。另验证无迁移收益、Token/请求硬闸、突发进程中断保留在途预留并拒绝同目录重放、哈希漂移终止。子进程文件监测验证合成封存哨兵未读取；无真实评测批次、模型 API `0` 次、`$0.00`。
- [资产盘点与复现命令](/D:/AgentHarnessRuntime/eval/rsi_pilot/README.md) · [受影响离线回归 184 通过 / 1 可选 Docker 跳过](/D:/AgentHarnessRuntime/tmp/rsi-cycle-offline-20261124/verified-regression.xml) · [Promote 技术收据](/D:/AgentHarnessRuntime/tmp/rsi-cycle-offline-20261124/cases/test_cli_branches_C_Promote_de0/evidence/receipt.md)。证据仅证明机制，真实模型迁移收益未测。

## 2026-11-24 Runtime 工具瘦身与校验收口：零 Token

- 保留 41 个 Worker 工具的实现和授权判定；默认聊天裁剪广告，显式任务白名单保留，只有通过挂载/后端校验才继续曝光容器命令。Git、浏览器、文档/表格、进程、补丁等按需。固定 Schema 夹具：纯文件 7→7（约 +382 估算 Token，增加契约说明）；工作区 27→10（约 −2,716）、隔离执行 39→11（约 −4,171）。上下文裁剪与记账使用同一份实际请求 Schema。
- 统一派发拒绝收据，增加 `error.correction`（规则、下一步、本轮是否可纠正）。`outputs` 合法范围内的单独 `.`、普通点号文件名、已授权只读输入被当作编辑源可以由模型纠正；原错误不执行、不自动重放。直接写只读区、穿越、私密路径/链接、无隔离、未确认清理仍硬停。干净修订公布只读、搜索、可写、临时和最终交付路径。
- 新夹具复现真实断点：`edit_file` 点前缀目标被拒，按提示仅改成宿主指定新版路径的一次调用成功，原稿快照原样保留。全量离线 2,200 通过、0 失败、1 项预期跳过（可选真实 Docker 夹具），源码与测试指纹前后一致。未使用模型 API、未开启评测批次、未修改私有配置/原题/评分/旧证据、未部署。
- [41 工具完整登记与扫雷表](/D:/AgentHarnessRuntime/docs/工具规则扫雷表.md) · [离线总结果](/D:/AgentHarnessRuntime/tmp/runtime-tool-contract-20261124/validated/offline-summary.json)。

## 2026-11-24 迁移题单题闭环：搜索修复通过，编辑路径拒绝阻止新版交付

- `search_text`、`glob_files` 只从已挂载且授权的现存目录选择默认根；无合法默认时要求显式路径。干净修订入口公布只读输入、`outputs` 搜索与写入、指定新版路径；`list_directory` 仍要求显式路径。权限未放宽。82 项专项及 65 项受影响回归通过，离线夹具覆盖省略路径后提交新版。
- 仅 `database_migration` CP2：协议回放 12 个冻结 Solver 响应，离线重新生成原稿、核对 SHA 和原评分，再真实审查与修订；不生成新原稿。实测审查与修订隔离通过，首次修订估算上下文 2,917，`search_text(path="outputs")` 成功。审查的 5 类缺陷可在原稿的公开 Docker 探针复现。实际编辑请求使用 `outputs/.migration-repair-validation.txt`，点号开头的文件名按原规则被拒；未写出新版，无修复收益。原评分复判旧关 39/39、新关 21/23、整题 0.0，与同一原稿一致；冻结 GPT 原版为 39/39、17/23、0.0，不能把差异计为这次修订提分。
- 新增 7 次：审查 1、修订 5、自动失败诊断 1；输入 94,441、输出 9,236（含推理 6,505），全部有用量回执，断连 0。累计 194/200。未重跑原版或其他题，未触碰下游、评分标准或封存集；停止，不启动新基线。
- [试次报告](/D:/AgentHarnessRuntime/tmp/rsi-gpt-repair-closure-20261124/report.json) · [账本](/D:/AgentHarnessRuntime/tmp/rsi-gpt-repair-closure-20261124/token-ledger.json) · [专项](/D:/AgentHarnessRuntime/tmp/rsi-gpt-repair-closure-20261124/offline.xml) · [工具回归](/D:/AgentHarnessRuntime/tmp/rsi-gpt-repair-closure-20261124/tool-regression.xml) · [公开复现](/D:/AgentHarnessRuntime/tmp/rsi-gpt-repair-closure-20261124/public-probes/results.json)。

## 2026-11-24 GPT 干净上下文修订：两题复验，均有有效分，未提整题分

- 仅两题启用试点：沿用 GPT SSE、高推理、单次新连接、并发 1、V2 限额；瞬时故障最多三次重试（2/5/10 秒退避），每次走同总账及原请求期限。审查先对照公开明确条款；打回切换到干净历史与只含公开材料、原稿的隔离文件区，仍共用原试次预算，宿主只提交指定新版。离线 62 通过，含真实 TCP 夹具、断连重试记账、隔离及原稿保留。
- `database_migration` CP2：一次断连后恢复，走到审查。冻结原版旧关 39/39、新关 17/23 → 实验旧关 39/39、新关 21/23，整题均 0.0。审查发现的常量回填、非恒定默认值、列名大小写、非法字段类型及回滚残留，在原稿做六个隔离探针均复现。干净修订没有超上下文，但调用 `search_text` 不传 `path`，默认访问未授权 `workspace` 被拒，未提交新版。评分用原稿，细项提升不归因于门禁。
- `log_query` CP1：已提交新版，Docker 复验确认 700 层合法 JSON 的序列化错误已修；原稿复判、最终评分和冻结原版均 133/134、0.0，仍接受关键字作字段名。公开题面列出关键字及其大小写规则，但没有直接写明禁止关键字作字段名；按原评分保留该扣分。两题首次修订估算上下文由 125,799→2,573 与 48,106→2,099，两个请求及文件区隔离核验均通过。
- 新增 34/45 次请求（Solver 含修订 32、审查 2），33 次有用量：516,982 输入，31,590 输出（含推理 15,123），1 次响应头前 `RemoteProtocolError`（60.454 秒），新增保守预留 65,536 输出。累计 187/200 次，1,319,290/2,000,000 输出 Token 口径，零在途；两题后停批，不重跑原版或其他题，不进入下游。
- [试次与账本汇总](/D:/AgentHarnessRuntime/tmp/rsi-gpt-clean-repair-20261124/report.json) · [离线回归](/D:/AgentHarnessRuntime/tmp/rsi-gpt-clean-repair-20261124/offline.xml) · [迁移题探针](/D:/AgentHarnessRuntime/tmp/rsi-gpt-clean-repair-20261124/public-probes-migration/results.json) · [查询题修订前后探针](/D:/AgentHarnessRuntime/tmp/rsi-gpt-clean-repair-20261124/public-probes-log-query/results.json)。

## 2026-11-24 GPT 流式独立审查开发实验：四题均尝试，三题有分

- 仅运行已授权开发集的门禁臂：`gpt-6.2-sol` / high / Responses SSE、每次新连接、并发 1、V2 限额；继承整个旧账与 1/4 原版成绩。未重跑原版和冒烟、不改题或评分，不启动下游。三次实际审查的请求逐项核对，只含公开要求、公开输入与待交付原稿，无 Solver 历史、推理或评分器内容；最多一轮打回。相关离线回归 59 通过。
- `log_query` CP1：原版 0（133/134）→ 门禁 0（133/134）。打回并提交修订；Docker 复验证实以短横线开头的输入/输出路径以及极端 JSON 指数问题已修，但公开要求中的保留字字段校验仍未修复，离线复判原稿和正式评分的失败项一致。
- `log_query` CP2：原版 0 → 门禁 0，两边均为旧关 133/134、新关 73/73。Docker 在原稿复现字段名空格归一化、无关超范围数值触发非法 JSON、超长 AND 链递归异常；打回后触及 `context_budget`，无最终修订可送判，原稿评分。
- `database_migration` CP2：原版 0（旧关 39/39、新关 17/23）；门禁臂 Solver 连续两次断连，含一次换新连接重试，未走到审查、未评分。`ctx-cross-file-reconciliation` 原版 1.0 → 门禁 1.0，三项全过且与冻结原版交付字节相同，审查 PASS、未打回。三个有效配对均未改变整题分数，不计算完整四题净增，不晋级。
- 本轮 74/80 请求（Solver 71、审查 3），70 次有用量；输入 2,200,486、输出 65,462（含推理 30,970），4 次 `RemoteProtocolError`，均为 Solver；三次在响应头前，一次发生在 HTTP 200 的 SSE 正文中。新增未知预留 262,144；累计 153/200 请求、1,222,164/2,000,000 输出 Token 口径、零在途，美元账单未验证。四题各尝试一次后停批，未额外消耗剩余 6 次请求。
- [实验结果与审查收据索引](/D:/AgentHarnessRuntime/tmp/rsi-gpt-stream-verifier-20261124/report.json) · [CP1 原稿复判](/D:/AgentHarnessRuntime/tmp/rsi-gpt-stream-verifier-20261124/pre-review-regrade/log_query-cp1.json) · [CP1 公开用例](/D:/AgentHarnessRuntime/tmp/rsi-gpt-stream-verifier-20261124/public-probes-cp1/results.json) · [CP2 公开用例](/D:/AgentHarnessRuntime/tmp/rsi-gpt-stream-verifier-20261124/public-probes-cp2/results.json) · [离线回归](/D:/AgentHarnessRuntime/tmp/rsi-gpt-stream-verifier-20261124/offline.xml)。

## 2026-11-24 GPT 流式补测：原版开发集已补齐，门禁臂未启动

- 旧适配器使用非流式 HTTP、允许连接池复用；旧账 13 次 `connection` 无 HTTP 状态和底层异常类。仅三个单次耗时可核：31.438、38.609、50.391 秒，其余汇总耗时不能当作单次。确认旧分类漏记 `httpx2` 异常，但未确认旧断连由 CDN 固定超时或复用半开连接引起。
- 指定 GPT Responses 适配器改用 SSE；在终态拼接文本和工具调用、保留推理项并提取真实用量，缺终态拒绝执行半截工具。补测入口并发 1，HTTP/1.1 不复用连接，瞬时错误至多重试一次，异常收据含底层类、阶段、耗时及可取得的 HTTP 状态。离线专项 49 通过。流式、新连接和串行同时调整，不拆分单变量因果。
- 先补 `log_query` CP1（有效 0，零断连）再补 `log_query` CP2（有效 0）和 `database_migration` CP2（有效 0）；两道 CP2 保留冻结的前置产物。`ctx-cross-file-reconciliation` 1.0 与冒烟 A/B 原样继承。实跑 32 次请求均有用量、零断连，最长单次 228.531 秒。日志有一条 SDK 异步生成器清理警告；未影响收据、原评分或进程退出，未据此宣称全局稳定性。
- 本轮新增 696,960 输入 / 36,399 输出 Token（其中推理 14,741），无新增未知预留。累计 79/200 请求，含历史未知预留共 894,558/2,000,000 输出 Token，无在途，中转美元账单未知。不重跑已有效项，不改题目、评分或私有配置，未部署，未进入门禁臂、选择集、护栏和最终确认集。
- [成绩与用量汇总](/D:/AgentHarnessRuntime/tmp/rsi-gpt-stream-20261124/report.json) · [旧断连诊断](/D:/AgentHarnessRuntime/tmp/rsi-gpt-stream-20261124/old-transport.json) · [离线回归](/D:/AgentHarnessRuntime/tmp/rsi-gpt-stream-20261124/offline.xml)。

## 2026-11-24 独立交付审查：切换 GPT 中转，两次冒烟通过，原版受断连阻断

- 本轮及后续该实验优先用指定中转 `gpt-6.2-sol`／high／Responses，读取现有专用私有配置，不切换日常服务。Solver 维持 V2，门禁审查单次最多 8,192 输出 Token，并发 2；未取得可验证的中转价格，用共享硬闸 200 请求、200 万累计输出 Token（含推理及未知用量预留），不套 DeepSeek 费率。
- Chat／Responses 的 HTTP 成功 JSON 先抽取用量再解码；正文格式错误带具体解析阶段和脱敏结构，保留可计量用量。审查判词兼容唯一的代码块／正文内 JSON、受控字段别名，含矛盾或多判词时拒绝。上一轮旧回包未留脱敏结构，不能反推具体坏字段。离线 129 通过，1 个默认跳过的 Docker 夹具未启用；本轮冒烟缺陷另用原稿和公开样例在 Docker 内独立复现。
- A 一次请求：回放工具调用与结果后成功确认随机串，输入／输出 121／30。B 一次请求：不重跑 Solver，审查 `log_query` CP1 冻结原稿，输入／输出 7,498／845；抓到布尔排序、非标准 JSON、极值数值失真，也报告深嵌套和管道断开；公开复验可重现，但未发现原评分器另报的保留字字段问题。冒烟不视为 GPT 门禁臂成绩。
- GPT 原版四题只有 `ctx-cross-file-reconciliation` 有效通过；两道 `log_query` 与 `database_migration` CP2 首轮和有界补测均因连接错误未评分。离线回放确认失败的请求可以由本地 SDK 正常序列化、工具 ID 配对正确，不证明中转接受。原版对照不完整，未运行门禁臂、选择集、护栏或最终确认集；未部署、未改原题和评分。
- 合计 47 请求（2 冒烟、45 Solver；含补测），34 次有用量：输入 201,832，输出 6,191（其中报告推理 2,819）。13 次断连无回执，保守占用 851,968 输出 Token，合计预算口径 858,159，无在途。渠道美元账单未知。[冒烟缺陷](/D:/AgentHarnessRuntime/tmp/rsi-pre-delivery-gpt-20261124/smoke-b.json) · [公开复验](/D:/AgentHarnessRuntime/tmp/rsi-pre-delivery-gpt-20261124/smoke-b-public-checks.json) · [累计结果](/D:/AgentHarnessRuntime/tmp/rsi-pre-delivery-gpt-20261124/continuation/report.json)。

## 2026-11-24 独立交付审查门禁：离线机制通过，实模未完成

- 前置 `edit_file` 契约只改工具说明：当前 `outputs` 与已授权且已实读的 `artifacts` 可作编辑源；只读 `inputs` 必须经 `read_file` → `write_file` 新建草稿。权限、点路径和禁止覆盖规则不变。零 Token 专项 91 通过；门禁与受影响回归 142 通过、1 个默认跳过的固定 Docker 夹具另启通过。
- Runtime 文件交付门禁显式开启、默认关闭。仅当 Solver 结束且已有约定产物时独立审查一次，不传 Solver 历史、推理、草稿或评分器材料。具体缺陷仅给一轮修复机会；模型只能在新路径创建修订，宿主提交修订到原评分路径，原件保留。无法取得合法判词时原件送原评分器、不记为审查通过。试点检查点禁止重放；未部署。
- 沿用官方 `deepseek-flash/high`、V2 限额、并发 2、$1.50 硬闸。仅重跑 `database_migration` CP2 原版；新原版不再因只读源路径退出，旧检查 39/39、新检查 13/23，整题 0。其余三项复用前轮官方原版有效零分。实验臂 `log_query` CP1／CP2、`database_migration` CP2 均为有效 0，三次审查均在通用 provider 解析层报 `malformed_response`（无法从现有收据区分具体字段），无缺陷清单、无修订。SHA 核对确认原件原样送判。`ctx-cross-file-reconciliation` 在第一个 Solver 请求发出前被费用硬闸拒绝，未评分。开发配对不完整，不能判断审查质量或提分，不晋级、不跑选择、护栏或最终确认集。
- 新增 87 请求（Solver 84、审查 3）。84 次有用量，官方峰价估算 $0.274138428；3 次未知保守预留 $1.135929600，账本合计 $1.410068028，无在途预留；未知预留不是已发生费用。下一步如获授权，先在不重跑 Solver 的前提下用冻结产物验证审查协议，区分响应解析错误并保留可取得的用量，再决定是否补完整对比。
- [配对结果和账本汇总](/D:/AgentHarnessRuntime/tmp/rsi-pre-delivery-20261124/report.json) · [请求隔离与原件校验](/D:/AgentHarnessRuntime/tmp/rsi-pre-delivery-20261124/isolation-check.json) · [离线回归](/D:/AgentHarnessRuntime/tmp/rsi-pre-delivery-20261124/verification.xml)。

## 2026-11-24 交付前核对 RSI：官方续测完成，A/B 均未晋级

- 回到官方 `deepseek-flash/high`，新增预算硬上限 $3.00。复用冻结 A/B、V2 限额、并发 2 和相同 CP1 产物；`log_query` CP1 的原版与 A 保留原官方有效分，完整补齐其余 10 槽，不重新提案、不混用中转成绩。旧账、旧收据和候选哈希复核一致。续测专项 99 通过、1 项默认跳过。
- 开发集 12/12 有效，三臂均 0/4，未过净增 2 项门槛。`log_query` 两关各臂漏同一个旧边界，CP2 新增检查均过；跨文件核对三臂均交付但同一个结构化值不符；数据库迁移 CP2 原版与 A 从只读输入调用 `edit_file` 生成草稿被拒，未交付，B 交付并保住 CP1，但新检查 11/23。前两臂的零分不等于测定了实现逻辑；建议另行用零 Token 夹具对齐 `edit_file` 的源路径说明与实际能力，不放宽权限。
- 新增 178 次请求，全部有计价用量，官方峰价估算 $0.402843960，无传输异常、未知用量或在途预留。未跑选择集、护栏或最终确认集，不采纳、不部署。[三臂与账本](/D:/AgentHarnessRuntime/tmp/rsi-delivery-round2-official-resume-20261124/report.json) · [专项回归](/D:/AgentHarnessRuntime/tmp/rsi-delivery-official-resume-regression-20261124.xml)。

## 2026-11-23 交付前核对 RSI：HaoAI 冒烟通过，多轮试次因接口与费用闸中止

- 原官方批次只有通用 `http_error`，不能追溯具体状态。新代码记录脱敏 HTTP 状态及可判定的传输阶段；明确连接／连接池阶段未发送的预留归零并保留审计行，可能已转发的 429、502、503 或读超时仍保留上界。评测显式启用最多两次退避重试，新尝试逐次走同一账本，接口或预算终止不追加同通道诊断。集成回归 166 通过、1 个默认跳过，含原生工具调用缺失思考字段兼容与预算拒绝重试夹具。
- 独立中转评测路由为 `deepseek-v4.1-flash`、请求 high，临时进程环境凭据。一次冒烟返回正常原生工具调用与思考，输入／输出用量 317／59，缺缓存拆分，按公开分组费率上界估算 $0.0001106。冻结复用原 A、B，不重新提案，开发原版与候选沿用同样 V2 限额、共享 CP1 前置产物，并发 2。未改原题、评分、权限和其他通道配置。
- 多轮开发出现 2 次 502、3 次 503、2 次不能证明未发送的连接异常；原版、A 在 `log_query` 第 1 关均未评分，B 第 1 关和原版第 2 关被硬闸停止，其余未启动。开发 0/12 有效，不能判定候选效果，不晋级、不跑选择或护栏，不触碰最终确认集，不重开账本或部署。
- 账本 18 次请求（冒烟 1、开发 17），11 次有用量：6 次完整计价估算 $0.002295912，5 次缺缓存拆分、计价上界 $0.002220800；另 7 次无用量预留 $1.767001600。总预算口径 $1.771518312，低于 $1.80，下一笔预留无法通过，无在途预留。公开价目估算不是供应商账单。冻结代码、候选和基线复核通过。[冒烟](/D:/AgentHarnessRuntime/tmp/rsi-delivery-round2-relay-20261123/smoke.json) · [三臂与费用](/D:/AgentHarnessRuntime/tmp/rsi-delivery-round2-relay-20261123/report.json) · [集成回归](/D:/AgentHarnessRuntime/tmp/rsi-delivery-round2-relay-20261123/integration-regression.xml) 。

## 2026-11-23 交付前核对 RSI：入口修复通过，开发试验触发费用硬闸

- 零 Token 入口修复：Harbor 和虚拟文件任务都声明 CWD、只读输入和交付位置；容器只声明已知环境和公开题面路径。文件工具明确禁止单独的 `.` 段，说明草稿用新路径修订、在约定路径首次写入已核对的最终内容。授权、校验器和评分不变。入口回归 172 通过／1 个默认跳过项单独开启后通过，实验入口专项 89 通过（与前者有重合）。不计入 RSI 收益。
- 原版与候选共享新入口、同题同限额和冻结 CP1 产物。并发 2，Terminal 与 SCB 沿用 V2；未刷新过的本地任务计划使用 V2 Terminal 放宽值，不把历史继承分当同限额配对。演化器只收到四项开发失败的匿名轨迹摘要，提案 A 为公开要求逐项核对，B 为公开正常、失败及兼容用例核对；没有修改原题、评分、权限或私有配置。
- 开发 12 个计划槽只有 2 个有效分：`log_query` CP1 原版与 A 均为 0，均漏掉同一个边界，134 项检查各过 133 项。3 个槽因 HTTP 异常未评分，2 个槽被费用硬闸拦截，5 个未启动。未完成开发门禁，无胜出或采纳，方法选择集、三道护栏、最终确认集均未运行；最终确认材料未打开。未部署或操作服务端口。
- 单账本 88 次新增 API（提案 1，开发 87），84 次有计价用量，估算 $0.207433248；4 次 HTTP 异常无用量回执，保守预留 $1.440844800，含一次自动失败诊断。账本合计 $1.648278048，下一次最坏费用预留放不下，按 $1.80 硬闸停批，无在途预留。没有重开预算或补跑。后续若另行续测，应先区分脱敏 HTTP 状态与未知用量，并避免同通道连续异常时额外付费诊断。
- [对比和费用收据](D:/AgentHarnessRuntime/tmp/rsi-delivery-round2-20261123/report.json) · [冻结计划](D:/AgentHarnessRuntime/tmp/rsi-delivery-round2-20261123/plan.json) · [候选原文](D:/AgentHarnessRuntime/tmp/rsi-delivery-round2-20261123/candidates.json)。冻结代码、基线和开发轨迹哈希复核通过。

## 2026-11-23 baseline-v2：放宽评测限额后局部刷新

- 原版 Agent，仅在本轮评测入口覆盖限额。Terminal-Bench 单请求输出 8,192→32,768、SlopCodeBench 32,000→65,536；步数与模型请求各 32→60，同步调整累计 Token、上下文与时限。工具和评分边界不变，两试次并发，$2.00 硬闸。日常运行与旧评测入口仍用原配置。[完整限额审查](D:/AgentHarnessRuntime/tmp/baseline-v2-refresh-20261123/limit-audit.md)
- 只补跑非封存的 6 个截断零分，均有有效分；新截断 1/6，三项 0→1。`make-mips-interpreter` 60 步结束，程序可运行但图像相似度未达要求；`layered_config_synthesizer` CP1 无截断、25 项检查中 22 项失败；`dag_execution` CP1 仍截断且缺交付。其他行按原成绩继承，其中最终确认集只引用原汇总，不读取其试次或补跑。
- [baseline-v2](D:/AgentHarnessRuntime/tmp/baseline-v2-refresh-20261123/baseline-v2.json)：**23 PASS、15 FAIL、3 未评分**，混合 v1 继承和 v2 补跑，不是全量同配置成绩。新增 168 次 API 请求，全部有计价用量，冻结官方峰价估算 $0.4979127，无未知用量预留。受影响回归 145 通过、1 个可选 Docker 固定夹具未启用。核对候选范围、实际限额、默认提示、旧证据和费用账本，未启动 RSI，未部署或操作服务端口。

## 2026-11-23 截断 RSI 补测：调度修复通过，B 不晋级

- 固定基线评测的各题源共用 2 个活跃试次名额。评测费用预留竞争最多等 300 秒，仍受原试次剩余时间约束；API 请求时限从获准发送起算，不改总时限、调用或输出上限、费用硬闸和未知用量预留。验证覆盖模拟第 61 秒释放后成功、排队不挤占 API 时限、跨题源峰值为 2。受影响回归 227 项通过，原默认跳过的 Docker 冻结快照复验用例单独开启后也通过。
- 只补冻结 B 的两道未评分选择题：`make-mips-interpreter`（步数耗尽，原评分有效 0）和 `layered_config_synthesizer` CP1（路径权限拒绝后未交付，有效 0）。选择集四对均 0→0；另两题仍截断。三道护栏用冻结 `baseline-v1` 对照上一轮 B，有效 3/3→3/3，为跨批次护栏而非同轮重复。开发集的单题收益未转化为选择集得分，不采纳 B、不进入最终确认集。
- 新账本仅 45 次请求，45 次有计价用量，峰价估算 $0.094946496，未知用量预留 $0，低于 $0.80。候选、旧收据与旧账本校验不变；没有部署或操作服务端口。[七题对比及收据](D:/AgentHarnessRuntime/tmp/rsi-truncation-round1-supplement-20261123/report.json) · [受影响回归](D:/AgentHarnessRuntime/tmp/rsi-truncation-supplement-regression-20261123.xml) · [Docker 固定夹具](D:/AgentHarnessRuntime/tmp/rsi-truncation-supplement-docker-20261123.xml)。


## 2026-11-23 截断 RSI 首轮：开发题改善，盲测部分有分，暂停不采纳

- 单轮提示策略实验，默认不启用，不改模型、限额、原题或评分。演化器 1 次请求，只收到 `large-scale-text-editing`、`write-compressor` 两份冻结失败轨迹的匿名遥测，不含题面、文件名、解答、选择/护栏数据。护栏从非封存 PASS 按来源各固定种子抽一题：`pypi-server`、`circuit_eval` CP1、`net-pagination-dedup`。最终确认集未读取题目或轨迹、未运行。
- 两份通用提示：A「先落最小产物，再逐步实现和检查」；B「每次只推进一个独立小动作，一旦下一步明确就停止延长推理，必要时把未完成事项留在已授权产物中，完成所有要求再交付」。开发集历史 0/2，A 0/2，B 1/2；`large-scale-text-editing` 的 A 和 B 均不再截断，但只有 B 获原评分 1；`write-compressor` 两臂仍截断。冻结 B 后才跑选择集和护栏，使用同轮新原版作配对。
- 选择集 4 对仅 2 对双臂有效（`largest-eigenval`、`dag_execution` CP1，均 0→0 且仍截断），另两项 B 等待预留超限未评分。护栏 B 三项均通过；只 `net-pagination-dedup` 的原版也有效得 1，另外两项原版预算未评分。18 个计划试次都有执行收据；4 个未评分不能算能力失败。没有独立迁移收益证据，也不足以宣布护栏无退步，不采纳、不扩面。
- 217 次 API 请求（提案 1、开发 32、选择 129、护栏 55）。215 次有计价用量，按官方峰价估算 **$0.557597**；2 次连接失败无用量收据，保留 **$0.619661** 保守预留；合计 **$1.177258 < $1.50**，不是账单。高单次预留的试次被费用闸门拦住后，只串行执行原计划尚未开始且仍可预留的本地护栏双臂，未重跑任何试次，不改变预算。现有适配相关回归 70 项通过、1 个未启用的 Docker 单测跳过；实模试次通过实际 Docker/原评分独立保留。
- [逐题报告](D:/AgentHarnessRuntime/tmp/rsi-truncation-round1-20261123/report.json) · [候选原文](D:/AgentHarnessRuntime/tmp/rsi-truncation-round1-20261123/candidates.json) · [配对与预算核验](D:/AgentHarnessRuntime/tmp/rsi-truncation-round1-20261123/verification.json)。旧基线及费用账本不变，不部署，不操作 8765/8770。

## 2026-11-23 固定 41 项基线：离线复验收口，未评分率过线

- 冻结新版 [baseline-v1.json](D:/AgentHarnessRuntime/tmp/baseline-v1-offline-regrade-20261123/baseline-v1.json)：保留 41 个入池项目，**20 PASS、18 FAIL、3 未评分**，未评分率 **3/41 = 7.32% < 10%**；沿用把一条步骤限额有效零分计入的严格口径为 **4/41 = 9.76%**，也过线。不是 41 项都有分。旧成绩和旧账本未写；本轮新增实模请求 **0**。
- `dag_execution` CP2 与 `file_merger` CP2：CP1 已有效尝试但未交付，由前置产物门禁记 `FAIL / 0.0`，第二关评分器未运行。`regex-log`、`query-optimize`、`adaptive-rejection-sampler` 原失败容器均已清理，首试与所选复跑均无工作区快照；保持未评分并记录 `SNAPSHOT_MISSING`。[离线复验证据](D:/AgentHarnessRuntime/tmp/baseline-v1-offline-regrade-20261123/regrade-receipt.json)
- 执行结束先冻结，文件型共享评分通过新容器复验原题评分器，重新执行时不加载模型配置。原评分依赖运行中进程的两道服务题仍保留同容器首判，文件快照不冒称可恢复进程。共享费用账本仅对在途预留竞争最多等待 60 秒，实际硬上限及未知用量仍保守记账。[入口与边界](D:/AgentHarnessRuntime/eval/baseline_v1/README.md) · [跨进程等待验证](D:/AgentHarnessRuntime/tmp/baseline-v1-offline-regrade-20261123/cross-process-budget.json)
- 专项回归 **234/234**，零失败、零跳过。真实 Docker 固定夹具先令评分器超时，用同一冻结产物重判得到 `1.0`，再验证快照被篡改时不评分。 [JUnit](D:/AgentHarnessRuntime/tmp/baseline-v1-offline-regrade-20261123/regression.xml) · [核验收据](D:/AgentHarnessRuntime/tmp/baseline-v1-offline-regrade-20261123/verification.json)
- RSI 仍暂缓；九项截断失败已写入新版基线，只有开发拆分的两项可用于将来训练，其余按原拆分留出。不改原题、评分器、私有配置和旧证据，不部署或操作 8765/8770。

## 2026-11-23 固定 48 项评测链：门禁与任务入口收口，基线质量未过线

- 新增 [可重复跑批入口](D:/AgentHarnessRuntime/eval/baseline_v1/README.md)：沿用 Harbor 原评分和增量题原 pytest，参考解 1.0 与空白 0.0 必须同时由有效验收产生；零 Token 校准覆盖 48 项，**41 入池**（Terminal-Bench 19、SlopCodeBench 14 关、自编 8），其余 7 项未进入实模，不判零分。补齐公开评分 wheel 缓存、重新拉取两份原镜像；增量题写夹具只在单次隔离副本中完成。
- 文件型任务以宿主配置显式启用任务入口契约，声明虚拟 CWD、实际读写与交付位置；对齐工具描述，不改验证器、权限或默认日常聊天。最后一轮自编题 **8/8 首调用成功，0 路径拒绝，8/8 产物可验，6 过 2 未过**。联网为固定响应回放，不是公网实测。前三个诊断版本保留证据，不回灌答案。
- 冻结同版基线官方 DeepSeek Flash High 跑 41 项；只复跑 6 个无有效分的费用预留/验收准备故障一次，恢复 3 个有效分，未重跑任何有效通过或失败。最终 **20 过、16 未过、5 未评分**；5 未评分为 3 个验收阶段异常/超时、2 个第二关没有第一关产物。再计 1 项有有效零分的步骤限额停止，质量 **6/41（14.6%）超过 10%**，故只能作为已冻结的诊断基线，不能称干净基线。9 项有效失败含输出截断。共 658 个已结算官方请求，按冻结价估算 $1.191673（含诊断和补跑，非账单）。
- 回归 **122/122**；先前监督器的短时限用例在并发下曾失败，隔离复核和整组回归均通过。未改原题、上游评分规则、私有配置和历史证据，未部署或操作端口，未运行 RSI。[门禁汇总](D:/AgentHarnessRuntime/tmp/mvp-baseline-20261123/smoke-terminal-incremental-local.json) · [审计基线](D:/AgentHarnessRuntime/tmp/mvp-baseline-20261123/verified/baseline-v1.json) · [独立核验](D:/AgentHarnessRuntime/tmp/mvp-baseline-20261123/verified/verification.json)

## 2026-11-23 RSI 现场证据双轮试验（已验，不采纳）

- **试验接通。** [实验入口](D:/AgentHarnessRuntime/eval/rsi_pilot/trace_experiment.py) 复用 Runtime，自动从合成维护任务的实际请求、权限、工具回执、修改前后文件、独立验收和用量提取开发证据。模型自由提出新建议；第二轮双方共用第一轮记录、同一基线和同一额度，一组拿事实总结，一组拿从前一轮提炼的改进方法。仅冻结实验策略中的可选提示；不改 Runtime 或生产状态，也未接入通用的日志脱敏与采集。
- **按成果验收。** 14 个离线校准槽符合预期：包括先写对再被拦截，仍判通过；被拦截且没交出修复，记未完成。实模有一道用完步骤配额，但只复验原冻结文件、不重跑模型，仍通过。受影响回归 **149/149**；实模 33 个槽，每槽均有结论（32 通过、1 未完成、0 无效）。
- **结果。** 第一轮不改与试改均 **3/3**，保留原策略。第二轮开发题不改 **3/3**、固定流程 **2/3**、学习流程 **3/3**；固定组漏的一题是尝试读不可读测试路径被拦下，尚未修文件。两批事先锁定的新题，各组都是 **3/3 + 3/3**。学习组比固定组的第二轮模型估价（含总结、提案、开发试跑及留出运行）低 **11.4%**（$0.02601 对 $0.02938），但第一批新题贵 **41.6%**、第二批便宜 **27.1%**，未达“两批均至少省 10%”的预先标准，也没有成果净增。全批 123 个官方 DeepSeek Flash High 请求，按冻结峰值费率估约 **$0.10069**，非账单。
- **自查与决定。** 两组确实收到了同一批开发证据；例查 `roster-import` 的改前改后文件准确，但固定组总结把原始缺陷当作了基线最终产物的缺陷，生成的可选提示也主要复述历史，未把可执行建议放进实际投入测试的字段。不能把开发题差距归因于递归学习。**机制通过，尚无可重复收益，不采纳、不扩面。** 若另开一轮，应先校验优化器读没读对证据、两组候选是否真能指导任务，并在新的开发题确认基线有改进空间，再冻结新的留出题；本批不据此补跑或改判。
- **证据。** [实模对照](D:/AgentHarnessRuntime/tmp/rsi-trace-live-20261123/comparison.json) · [离线校准](D:/AgentHarnessRuntime/tmp/rsi-trace-live-20261123/calibration.json) · [锁定与收据复核](D:/AgentHarnessRuntime/tmp/rsi-trace-live-20261123/verification.json) · [回归 JUnit](D:/AgentHarnessRuntime/tmp/rsi-trace-regression-20261123.xml)。未改私有配置、旧评分、旧证据或封存集；未部署、未操作 8765/8770。

## 2026-11-23 RSI 原设计：用现场证据改进下一轮（实施前记录）

**目的。** 不再给四个手写提示换顺序。系统自动收集自己的任务证据、诊断反复出现的问题、提出和试跑修法；把哪些诊断、取证和修法真的有用留给下一轮，让下一轮也能改进“怎么改”。复用现有 Runtime、工具回执、冻结产物和独立验收，不替换主循环。

1. **自动收集。** 任务结束后自动归档实际题面和给模型的上下文、当时生效的权限、关键工具回执、最终产物版本、验收与成本。原始记录只读，分析视图屏蔽敏感数据；跨多任务挑可复核的共同问题，不把模型自述当证据。
2. **自动提出、验证改法。** 分析器把观察和假设分开，给出事件出处；例如“题面只说明可写路径，权限同时限制读”，先核对实际请求与工具回执，再试“把真实读写范围一起显示”。初期可生成新策略而非四选一，只能调整实验内的任务说明、材料挑选与呈现；可以调整下一轮怎样挑线索、怎样在固定额度内试候选，不改权限、测试、评分、模型路由、总预算或 Runtime 主体。都在独立副本试，未通过保留原版；验证过的经验与失败原因自动交给下一轮，不自动部署。
3. **结果和过程分开。** 自建题按实际题面，开源题按固定版本的官方评测；不为所用工具、步骤、算法或无关格式加分扣分。拿得到的合法冻结产物直接验，不要求固定道别。被拒绝的调用、修正过的参数单独留痕；产物不符合要求才判结果失败。限额结束无可验产物记未完成；验收器故障记无效，能复验就只复验原冻结产物。实际越权读写或篡改才使该试次不能算有效通过，不放宽授权。
4. **检验下一轮是不是真变好。** 第一轮共同形成父版和证据。一切条件相同，第二轮让固定改进流程与会继承改进经验的流程从同一父版出发，都可看同一批原始开发证据与上一轮收据、用同一提案／试跑额度；另留不改的父版作参照。两边候选冻结后才跑新题。比较同样总预算下在新题上找到的有效改进、最终通过率和总成本；成本含分析、提案与试跑。必须优于固定流程且不损害原本做好的关键任务，且能在另一批未见任务上复现；否则不采纳，不在留出题上反复调。

**设计走查。** 换工具或答复格式而结果正确 → 通过（格式是明示交付要求的除外）；被拦截后交对 → 通过并记录；真正越权 → 不算有效通过；没有可验产物 → 未完成。把旧的收据事故代入：同一产物原判无法识别、离线复验六项通过，应只修验收并复验原产物，不训练模型回避这种“失败”。只让第一轮某道题变好但第二轮找改法的能力没超过固定流程 → 没有递归收益证据。本次仅完成设计检查，未改运行代码、未跑模型。

## 2026-11-23 RSI 双代实模对照已完成（不采纳）

- **验收与重启。** Docker 容器内合并 unittest 日志和结构化收据输出，原验收规则、测试及版本不变；用原冻结候选得 6/6，未改历史失败。新维护重启批次前 4 题都获有效通过，之后模型读不可用测试路径，不是传输故障。新双代入口明确把模型越权与耗尽额度记作该题有效失败，暂态 API 错误独立留档最多补一次。专项回归 **144/144**，没有部署或操作 8765/8770。
- **方法与对照。** 借鉴 DGM 的候选谱系、GEPA 的逐题验证反馈、DREAM-RSI 的冻结后回放；未移植自改代码与外部基准。G1 为 4 开发族 × 5 策略，基线 3/4，`invariant` 父版 4/4；同时从 G1 数据拟合下一代候选优先级。G2 从相同父版、相同动作集合出发，固定先 `inspect`，适配先 `recheck`；先锁排序再跑 5 个留出族 × 4 策略（含共同父版）。固定与适配从同一实测矩阵按相同候选额度回放，共享试次，失败也计费。
- **实际结果。** 一次候选预算：父版 **2/5**、固定 **0/5**、适配 **1/5**；适配赢固定的一题，但较父版退两题、赢一题，且费用比固定约高 77%。三次候选预算两组均 **1/5**；不能认定递归收益。主试验 40 槽中有 21 次越权读测试文件。只给两组加入相同读写边界说明、不重选父版或候选、复用同一留出做诊断，固定 **5/5**、适配 **4/5**，无越权读失败、适配 1 题耗尽步骤。它不是新的独立留出，不计入候选晋级；说明先澄清任务工具边界比采纳本次策略排序更值得。仍默认关闭、不扩写权限、不采纳候选。重启、主试验及诊断共 **189** 次请求，按官方峰值与报告用量估计约 **$0.1734**（非账单）。
- **证据。** [原候选验收修复](D:/AgentHarnessRuntime/tmp/rsi-verifier-transport-20261123/comparison.json) · [重启报告](D:/AgentHarnessRuntime/tmp/rsi-maintenance-restart-20261123/report.json) · [G2 冻结](D:/AgentHarnessRuntime/tmp/rsi-replay-live-20261123/g2-lock.json) · [主对照](D:/AgentHarnessRuntime/tmp/rsi-replay-live-20261123/comparison.json) · [同题边界诊断](D:/AgentHarnessRuntime/tmp/rsi-explicit-boundary-20261123/comparison.json) · [证据核验](D:/AgentHarnessRuntime/tmp/rsi-comparison-audit-20261123/verification.json) · [上游原文哈希索引](D:/AgentHarnessRuntime/tmp/rsi-upstream-reference-20261123/sources.json)。

## 2026-11-23 RSI 维护任务扩证（开发基线中止，第二代效果未测）

- **扩大证据，不扩大可改范围。** [扩证入口](D:/AgentHarnessRuntime/eval/rsi_pilot/README.md) 新增 8 道开发题／4 族，5 道留出题／5 个不重叠族，每题 6 项检查，含跨约束组合题与逐字节保真锚点。合成工单不是公开仓评测。冻结断网 Docker 校准 26 个槽符合预期：12 个缺陷原件失败、保真原件通过、13 个参考实现通过；工人请求不含题库测试与参考解。受影响回归 141/141（Windows UTF-8 模式；首跑旧测试因 GBK 默认编码失败的 JUnit 保留）。
- **实模首次结果。** 官方 DeepSeek Flash High 开发基线 3 题有效通过、第 4 题验收收据无效、其余 4 题未运行，没有运行任何候选或留出。18 次请求，输入 49,468／输出 6,168 tokens，按峰值费率和供应商用量估计约 $0.010（非账单）。未把未跑题、无效题或离线复核算作有效实模判分。
- **及时停下暴露了主链故障。** 第 4 题容器退出 0，六项检查显示 `OK`；stdout 的结构化收据插进 stderr 的 unittest 半行，严格按行首识别的 Runtime 没读到。原输出与判定完整保留；用相同 Docker 镜像、冻结候选、测试和 runner 离线复核，原命令 3/3 读到收据（偶发故障未重现），容器内先合流 `2>&1` 也 3/3。建议后续独立修复验收传输并加回归，再做更有区分力的维护任务对照。本轮未改 Runtime、私有配置、旧评分／证据或封存集，不部署、不操作 8765/8770、不采纳策略、不扩权限。
- **可回查。** [实模报告](D:/AgentHarnessRuntime/tmp/rsi-maintenance-live-20261123/report.json) · [冻结协议](D:/AgentHarnessRuntime/tmp/rsi-maintenance-live-20261123/protocol.json) · [独立复核](D:/AgentHarnessRuntime/tmp/rsi-maintenance-audit-20261123/verification.json) · [回归 JUnit](D:/AgentHarnessRuntime/tmp/rsi-maintenance-regression-utf8-20261123.xml)。

## 2026-11-23 RSI 双代本地实验入口（机制通过，真实收益未测）

- **范围小的是写权限，不是一个问题或一段提示。** 新增默认关闭的 [RSI 实验入口](D:/AgentHarnessRuntime/eval/rsi_pilot/README.md)，接现有 PolicyBundle、Runtime、工作版本与 `python_unittest` 验收；部署、日常配置、原优化器与评分路径不动。3 个开发族 10 题、4 个不重叠留出族 4 题；四个可独立变化的策略方法，单候选一项、允许累积两项，含组合留出。
- **两代对照。** 第一轮使用开发收据选父策略；第二轮两臂从同父、同证据、同候选上限分叉，实验臂把提案优先级由失败次数改为涉及任务族覆盖数。候选先冻结再评留出；账本绑定代码、参数、父版本、失败与通过、真实验收/运行轨迹和模拟用量。固定脚本工人与手写诊断造成可预期差异：留出父版 0/4、固定优化 1/4、适配 2/4，适配也失去对照通过的一题。不采纳、不把净增当成实模泛化。该轮仅同进程双代，不启用中断续跑。
- **本地核验。** 82 个槽均获有效真实断网 Docker unittest 判定（含预期失败），执行无宿主回退、不拉镜像；去重受影响回归 **166/166**，含固定 **14/14** 及新增 **8/8**。零付费请求、不碰旧评分/封存集、未操作 8765/8770、未部署或扩面。下一步先用无提示标签、任务描述完整的新任务族冻结实模配对及成本边界，再决定是否扩大。[实验报告](D:/AgentHarnessRuntime/tmp/rsi-pilot-20261123/report.json) · [可追溯账本](D:/AgentHarnessRuntime/tmp/rsi-pilot-20261123/ledger.jsonl) · [独立核验](D:/AgentHarnessRuntime/tmp/rsi-pilot-qa-20261123/evidence/verification.json)。

## 2026-11-23 四条主链固定对照收口（已采纳，未部署）

- **三处修复。** 调研收尾不再仅因剩余一至两个工具额度而提前禁用显式交付的写入/回读（硬限额、最后一请求的无工具收尾仍保留）；终态复核未通过时同步撤销 checkpoint 和摘要的交付通过；空或纯空白公开网页正文作为可恢复的来源不可用，同一失败链接本轮不再请求，其他来源可继续读。
- **前后对照。** 框架/恢复、上下文、文件交付/独立验收、联网四链与受影响回归，原有 **815/815** 两臂均通过，包含固定验收两臂各 **14/14**；新增交叉组合旧版 **5 失败、1 通过**，新版 **6/6**；新版合计去重 **821/821**，落地主线后新增用例 **6/6**。离线微评测两臂各 **10/10**。原始环境诊断保留：基线 12 项缺前端依赖、候选 5 项子进程导入旧源码；补齐本机现成依赖、用源码哈希确认两臂子进程各自固定后，原用例复验通过，按用例去重合并，不改断言。
- **收口范围。** 在这批固定用例内无未处理的关键工程故障。零付费、未请求外网服务，不代表实模成功率或公开题成绩；未改私有配置、评分、旧证据或封存集，未部署、未操作 8765/8770，不扩 F2、不启动 RSI。[核对与源码哈希](D:/AgentHarnessRuntime/tmp/four-chain-closeout-20261123/evidence/verification.json) · [代表性前后轨迹](D:/AgentHarnessRuntime/tmp/four-chain-closeout-20261123/evidence/findings-trace.json) · [写回后确认](D:/AgentHarnessRuntime/tmp/four-chain-closeout-20261123/evidence/installed.xml)。

## 2026-11-23 新聊天单次输出窗口（固定对照通过，未部署）

- 新聊天轮次的默认单次输出上限 **16,384 → 32,768**，累计仍为 **131,072**；CLI、显式预算、冻结评测档位及小窗口保护不改。保留原有上下文装配预留，实际请求仍取单次上限、累计剩余和当前上下文余量三者的最小值（保留原有诊断预留）。
- **对照验收。** 只提高上限的对照版复现提前压缩和长输入发送前被拒；修复后同输入的请求消息哈希一致，模拟 26,000 token 的回复从截断变为完成，长输入按上下文余量请求 23,876，未提前压缩。修改前后固定验收各 **14/14**、离线微评测各 **10/10**；候选受影响回归去重 **347/347**。
- **边界。** [对照、轨迹与源码哈希](D:/AgentHarnessRuntime/tmp/chat-window-20261123/evidence/verification.json)。零付费调用，不恢复公开配对，不改私有配置、评分、旧证据或封存集；未部署、未操作 8765/8770，未扩 F2 或启动 RSI。

## 2026-11-22 公开同题对照与截断预算校准（离线夹具通过；暂不调默认）

- **实模对照停线。** 两臂同官方 Flash High 冒烟通过；六道公开题共 12 槽启动 4 槽，3 槽实验门禁有效，8 槽未运行，无六题总分。`regex-log` 先因 AH 单次输出 8,192 且产物未生成而得原始 0，之后额外诊断不符合评测网关合同，触发停线。[原对照证据](D:/AgentHarnessRuntime/tmp/dsh-paired-live-20261122/evidence/REPORT.md)。
- **固定夹具。** 截断前草稿保全、截断帧工具未执行、终止轮不能续接；可追加的安全暂停点需显式授权、计数不重置、已确认写入不重放。评测专用宿主诊断原型不发额外模型请求，也不占用 30 秒／2,048 输出 token 的失败诊断预留。新增 9/9，既有相关回归 90/90；未接公开真模运行器，未改 Runtime 主线。
- **预算结论。** 优先校准单次窗口，候选 8,192 对 12,288、总量固定 32,768，先统一剩余额度的接纳语义；调用数、请求时限、槽费用硬帽保留现基线。现有轨迹只能检验旧前缀是否被各阈值阻断，不能预测模型会否成功。[校准报告与复核入口](D:/AgentHarnessRuntime/tmp/paired-budget-check-20261122/evidence/REPORT.md)。本轮零付费，不改旧证据、评分规则或封存集；未部署、未操作 8765/8770、未启动 RSI。

## 2026-11-22 官方 DeepSeek Harness 配对评测预检（零付费；公开题未评分）

- **路线。** 不使用桌面 App 或日常配置。固定官方 SDK `0.2.2rc2`（源码 tag `dsh-v0.2.2-rc.2`，`ddac96760b6edf8fa0fe17cbdcf0b512f4c12b2c`），使用独立 `sdk-minimal` home，禁用会话和插件清单附送；复用 Harbor 0.25.0 和现有 Runtime。首次 dsh 因 Docker 未满足明确断网检查在 setup 停止（未评分）；两臂加同一 `network_mode: none` 评测覆盖后明确隔离通过。
- **离线收据。** 同一个只验文件的夹具，AgentHarness 脚本替身与 dsh 原生协议替身各 `reward=1`，不操作的对照 `reward=0`。原生 dsh 走 Messages；通过上游 `llm-pi-ai` 插件，公共 Chat Completions 入口另一次 `reward=1`，两条实际请求体均记录 `deepseek-flash`、High、思考启用、流式，首请求含原任务，后续请求有真实工具回执并回传协议替身的推理字段。只证明接线，不是模型能力或桌面版成绩。
- **公开题和剩余门槛。** 预选 6 道既有 Terminal-Bench 2.0 公开开发题，事先固定题面、镜像 ID、原评分器哈希，不按结果换题。六镜像中有四个默认找不到 `python3`；使用同一官方 wheel 中的独立运行二进制，六个镜像均能加载 `sdk-minimal` 配置。正式跑分仍需验证宿主统一计量/硬预算、真实凭据不进入容器、以及原评分器的依赖只在验收阶段可用；门槛未过不释放 12 个付费槽。
- **证据。** [完整性和零付费验证](D:/AgentHarnessRuntime/tmp/dsh-paired-20261122/evidence/verification.json) · [公开题清单](D:/AgentHarnessRuntime/tmp/dsh-paired-20261122/evidence/public-shortlist.json) · [同接口请求回执](D:/AgentHarnessRuntime/tmp/dsh-paired-20261122/evidence/common-wire/trials/dshpair-common-wire-dsh/agent/receipt.json)。本轮只新增评测工作目录及本条状态，未改 Runtime、旧证据、私有配置、封存集，不动桌面 App/8765/8770，不开启 F2 扩面或 RSI；本轮容器清理已确认。

## 2026-11-22 文件交付路径收口与双链实模复验（已采纳，未部署）

- **改动。** Dispatcher 的文件工具说明明确虚拟路径必须带命名空间，并在受限任务中展示宿主本轮允许的路径前缀。不修改执行授权、校验、错误动作或写入持久化。文件复验仅为同一份指定产物开通回读；裸文件名和未授权路径仍拒绝，不自动重写。
- **离线。** 新增 5 个路径契约用例，原版 2 个缺提示、3 个拒绝对照通过，候选 5/5；受影响回归合计 **250 通过、0 失败、0 跳过**（含这 5 项）。新任务逐字引用判据的离线正反例 2/2，原评测及分数不动。
- **实模。** 官方 DeepSeek Flash High 流式两条各一次。文件：4 请求 / 3 工具，原材料 → 写报告 → 回读报告，Runtime 与独立验收均通过，净额 214；联网：5 请求 / 6 工具，搜索 → 接受补充 → 归档回读和实读官方原页 → 落盘，Runtime 与独立验收均通过，逐字引文保留原换行。两条均无模型或工具错误；实跑输入 36,780 / 输出 2,366 tokens，未核实账单。只证明这两条链路，不估计成功率或归因某个单独改动。
- **证据与边界。** [文件产物验收](D:/AgentHarnessRuntime/tmp/delivery-path-closeout-20261122/evidence/file/acceptance.json) · [联网产物验收](D:/AgentHarnessRuntime/tmp/delivery-path-closeout-20261122/evidence/network/acceptance.json) · [冻结完整性](D:/AgentHarnessRuntime/tmp/delivery-path-closeout-20261122/evidence/integrity.json)。上一轮两条失败保留；未改私有配置、封存集或旧证据，未部署或操作 8765/8770，不扩 F2，不启动 RSI/记忆。

## 2026-11-21 稳定版收口：简审与完整离线复验（已采纳，未部署）

- **三处 Runtime 边界修复。** 装配结束重新检查取消和剩余执行时间，未发送的 worker 请求不预留、不记为调用；空白终答或调研收尾的裸调用标记先拒绝，再决定是否写入可恢复的 `final_received`；不可信输出用量按请求预留记账，供应商报告超额时按报告值记账，两者均停止并写异常事件，不执行该响应里的工具。相同 7 个测试（含正常终答恢复对照）在修复前 6 败 1 过，候选 7/7。另将编排崩溃测试的原脚本夹具归入 `tests/`，保留旧证据和原断言，不再依赖历史 `tmp`。
- **冻结与最终复验。** 基线清单 321 文件，首批有 17 项因为隔离副本缺本地 Chromium、`.gitignore` 或既有测试夹具未通过；以原用例复验后合并为 **2136 通过、1 跳过**。最终候选单批 **2143 通过、0 失败、1 跳过**；跳过的是需要包含封存拆分的上游归档的测试，未打开归档。两臂固定验收各 **14/14**、离线微评测各 **10/10**、真实 Docker 隔离各 **5/5**（开发者用协议替身、无网络、有清理收据）；候选 SDK 流终止帧缺失专项 **1/1**。TS/Vite 隔离构建通过，前端输入不变。
- **结论与停止边界。** 仅采纳通过的 4 个代码/测试文件，写回前核对冻结源文件无漂移；可从冻结基线回退。只称本地离线工程基线，不重评 [旧长上下文联网任务](D:/AgentHarnessRuntime/tmp/core-network-closeout-20261121/acceptance.json) 的 `FAIL`，逐字引文原型仍未接入。不碰私有配置、封存集、评分标准和旧证据；零付费调用、不部署、不操作 8765/8770，不启动 RSI 或记忆。
- **证据：** [验收与文件哈希](D:/AgentHarnessRuntime/tmp/stable-20261121/evidence/verification.json) · [候选完整 JUnit](D:/AgentHarnessRuntime/tmp/stable-20261121/evidence/candidate-final.xml) · [同用例红测](D:/AgentHarnessRuntime/tmp/stable-20261121/evidence/repro-final-before.xml) / [绿测](D:/AgentHarnessRuntime/tmp/stable-20261121/evidence/repro-final-after.xml) · [冻结清单](D:/AgentHarnessRuntime/tmp/stable-20261121/evidence/baseline-sha256.json)。

## 2026-11-21 逐字引文契约：隔离离线验收通过（未接入）

- **固定 11/11。** 使用上一轮已保存的成功 `web_fetch` 回执（只读重放）和新合成夹具。给两种写法同一个定位提案：直接抄提案丢两个换行，在新独立检查下按预期失败；程序找到回执内唯一匹配的原始位置再切片，写入 JSON 回读后逐 UTF-8 字节一致。另一正例保住了 Unicode 空格、CRLF 和制表符；8 项异常均拒绝且不写产物，含重复/重叠、错误回执和跨回执拼接。
- **只验证引用机制。** 空白兼容只用于找位置，不进入输出或评分；URL 取宿主回执，不取提案。使用固定定位输入，不验证模型能否选对句子。零联网、零模型调用；[原实跑判定](D:/AgentHarnessRuntime/tmp/core-network-closeout-20261121/acceptance.json) 仍为 `FAIL`，原评分与证据不变。主线未改、未部署；实际工作流有逐字引用要求时才另议接入。[新验收证据](D:/AgentHarnessRuntime/tmp/quote-span-acceptance-20261121/evidence/run-001/verification.json) · [独立检查入口](D:/AgentHarnessRuntime/tmp/quote-span-acceptance-20261121/code/accept.py)。

## 2026-11-21 网络专项与真实长上下文组合验收（未部署）

- **离线 183/183（去重，无跳过/失败）**：[网络、路由与受影响组合 141 项](D:/AgentHarnessRuntime/tmp/core-network-closeout-20261121/offline.xml)；[官方 thinking/流式 42 项](D:/AgentHarnessRuntime/tmp/core-network-closeout-20261121/stream-offline.xml)。新增的[终止帧缺失注入](D:/AgentHarnessRuntime/tmp/core-network-closeout-20261121/test_stream_eof.py)走真实 SDK 解析和 Runtime：`malformed_stream_response`，1 次请求、0 次工具执行、不落盘，未知用量占预留，不自动重试或切路由。
- **隔离实跑 1 次**：同一份 C2 冻结源码，DeepSeek 官方 `deepseek-flash` / high 流式，6/8 次模型请求、6 次工具调用、无模型接口或工具错误；Exa 返回 3 条，`web_fetch` 实读 Python 官方文档。合成的 20 轮历史进入压缩后，原目标和运行中接受的新要求保序保留；工具调用与结果保持配对，模型经 `read_context` 从精确归档取回定位码，唯一产物使用更新后的字段。[执行记录](D:/AgentHarnessRuntime/tmp/core-network-closeout-20261121/live-run.json)。
- **独立任务验收仍为 `FAIL`（10 个检查中 9 个为真）**，不是 Runtime 没有跑完。产物把抓取回执中的两个换行写成空格，不满足连续逐字引用；冻结评分器也有缺陷：要求无换行的固定前缀，而该回执没有该字面前缀，原样引用也会被拒。保留[原始判定](D:/AgentHarnessRuntime/tmp/core-network-closeout-20261121/acceptance.json)，[复核与精确差异](D:/AgentHarnessRuntime/tmp/core-network-closeout-20261121/verification.json)只作诊断，不放宽评分、不补跑付费。
- **当前判断**：框架维持「良好」；官方流式、Exa 搜索、公开原页读取在本次覆盖内「良好」；C2 的关键行为已有真实调用证据，但严格逐字产物合同未收口。若继续，先针对新合同离线验证「回执内定位、程序切片、原样写入」，不重评本批。不外推到实际中转、所有站点或日常实例；本轮无主线改动、部署、8765/8770 操作、F2/C3 扩展或 RSI/记忆启动。

## 2026-11-21 C3 前置判定：C2 装配开销实测，不采纳候选

- 合成短 / 中 / 长历史（约 1.4 KB / 188 KB / 2.71 MB），每组 5 轮 × 8 次协议替身 worker 请求，再反转 A/B 顺序复测。只计 `Runtime.assemble_request`（含归档发布，不含 checkpoint / 模型响应）。基线第一批中位 **5.10 / 16.91 / 101.78 ms**；长档约 **63%** 装配时间耗在随后被丢弃的 legacy 投影。
- 只在隔离候选中试了提前结束：legacy 已确认会压缩时，跳过其另一份跨度投影。长档每 8 请求临时构造量 **64.88 → 43.24 MB**，实际新增归档写入仍 **6.40 MB**；两批的请求消息/工具 schema 哈希、估算统计、调用次数、归档引用和字节均一致。长档中位 **101.78 → 101.31 ms**，反序批 **108.48 → 90.39 ms**，两次都未过预设「至少省 10 ms 且快 20%」门槛。
- **现阶段保留 C2，不上 C3 索引；F2 不重开。** 候选不进主线，源码指纹仍与 C2 冻结版一致。证据：[汇总与复跑条件](D:/AgentHarnessRuntime/tmp/c3-context-probe-20261121/verification.json)、[正序](D:/AgentHarnessRuntime/tmp/c3-context-probe-20261121/comparison.json)、[反序](D:/AgentHarnessRuntime/tmp/c3-context-probe-20261121/comparison-reverse.json)。无付费请求、无部署；不是实模或端到端延迟结论。

## 2026-11-21 第二阶段收口：C2 工作集通过；F2 等价、不采纳（未部署）

按[内核迭代交接](D:/AgentHarnessRuntime/docs/内核迭代交接.md)先验收 C2，再冻结 C2 源码作为 F2 共同基线。未改评分、旧证据、封存集、私有配置、主依赖或日常服务；付费模型调用 0，无 RSI 或外支扩面。

- **C2｜确定性工作集。** 仅普通 legacy 聊天长历史压缩；短输入及 append-only、学习、图编排、策略/项目记忆、自定义阶段提示等组合维持原路径。按 `turn_start` 与原 checkpoint 的补充 ID→消息位置保留用户原文和顺序；宿主提示单列，工具文本不取得指令身份。保留最近当前运行工具批次及受保护推理；最多 4 条确定性收据定位，其余回到可读的精确归档。最后按 C1 的实际请求预算先舍可选索引/背景；必留项超界则 `context_budget`，无新归档、请求快照或 worker 请求。
- **C2｜验收。** 相同协议替身夹具，旧版末次请求丢当前目标、较早补充和最近工具批次；新版按来源顺序保住目标、补充、更新和完整工具批次。两臂各 3 个请求，最后一次估算 6,986→6,493，同版本恢复末次消息逐条相同。定向 5/5、固定 **14/14**、相关 **450/450**（按 JUnit 用例去重；7 项缺 Harbor 的环境问题在既有 `.eval-venv` 复验通过）。见[C2 验收](D:/AgentHarnessRuntime/tmp/c2-f2-20261121/c2-verification.json)和[原请求对照](D:/AgentHarnessRuntime/tmp/c2-f2-20261121/c2-request-comparison.json)。
- **F2｜真实图的隔离对照。** D 盘专用 venv、LangGraph 1.2.24，只在同一份 C2 测试副本的 `python_unittest` 回执处切换原分支/图。同步 `VerificationCompleted` + 预算快照 → 条件边 → 类型化行动，没有第二持久化、工具调用或重试。两臂固定 **14/14**、相关与定向合计各 **96/96**；14 组成对回执的状态、原因、请求/执行次数、修复、用量计数、产物哈希和 checkpoint 序列一致。独立图契约 12/12，图返回期间越过取消/时限的宿主护栏 2/2，新增分支夹具 2/2。见[F2 验收](D:/AgentHarnessRuntime/tmp/c2-f2-20261121/f2-verification.json)。
- **F2｜不采纳，不扩大。** 图叶可独测，但同一个夹具结果直接分支改 1 处，图改路由和叶子 2 处；未实际删除主线代码或责任。20 个额外锁定包；独立进程首次决策中位约 2.41 s，热调用约 0.364 ms（局部微基准，不是整轮时延）。[原型](D:/AgentHarnessRuntime/experiments/f2-verification/README.md)仅供复核，未合入 Runtime 主线。两项完成即停。

## 2026-11-21 第一阶段收口：C1 最终请求预算与 F1 worker 预留（未部署）

- **C1。** 先产生请求投影，再用实际发出的工具 schema、阶段提示和图片预留做最终上下文预算检查。通过后只发布可达的新归档，并提交 append-only 前缀和尾注；拒绝不发 worker、不保存该请求快照、不发布新归档。学习模式的旧消息归档也走同一检查。诊断预留在装配 worker 请求之前判定；存储限额和旧原文回读契约不变。
- **F1。** worker 调用步数、请求快照及哈希、前缀归因、在途检查点与请求事件从同一入口写入，再调用供应商。保留成功消耗、未知用量保守扣账和恢复行为，不改诊断/评审调用的独立契约，也不宣称这些文件是原子事务。
- 固定 **14/14** 不换题、不变门槛，相关回归按用例合并 **397/397**。图片旧测试期待超限后还调用一次模型诊断，已在修改前的冻结基线复现红项；仅修正到既定本地止损合同，三个图片用例复验均通过。[收口验收](D:/AgentHarnessRuntime/tmp/c1-f1-closeout-20261121/verification.json)记录了本轮相关回归、红测和持久证据。本轮未调用真实模型、未复跑真实 Docker、未部署；框架与上下文在所测范围维持「良好」，C2/F2、RSI 与外支不启动。

## 2026-11-20 框架与上下文升级（固定工程验收通过，未部署）

- 单一评审与备选路线：[框架与上下文升级评审](D:/AgentHarnessRuntime/docs/框架与上下文升级评审.md)。默认框架链和可回读上下文在所测范围达到良好，未评优秀。框架抽出终态复核与收据发布；上下文改为先生成投影、只存选中的可回读归档，超界明确停止。不引入模型摘要、模型路由变化、插件或新外支。
- 同一 60 轮合成历史短版本无用归档 96,154→0 字节；长版本由请求前内部错误变为完成（模型替身）。固定 **14/14**，相关回归 **313/313**（按用例去重，夹具补齐后 UI 项均通过），隔离实 Docker **5/5**。见[验收](D:/AgentHarnessRuntime/tmp/foundation-upgrade-20261120/verification.json)与[前后对比](D:/AgentHarnessRuntime/tmp/foundation-upgrade-20261120/comparison.json)。无新实模、不部署；本次不进入内核或外支迭代。

## 2026-11-20 升级前判断：框架与上下文收敛

总体为「默认主链稳定、长任务边界未收口」；不是推倒重写的工程，也不是已经精简的内核。按层：框架/普通工作台 **稳定**；状态持久化与同版本恢复、默认文件/产物工具、独立交付验收、工程回归底座 **良好**；上下文 **长会话未达稳定**（短/中负载有稳定证据）；记忆/技能/观察器为有界可选能力，图编排/策略及实模效果迭代没有稳定收益证据。评级不是日常已部署、生产压测或模型能力分。

- **上下文优先。** 60 轮合成对话：每条旧答复 1,600 字符时能压缩并完成，但首次请求实际引用不到的聚合归档仍写了 96,154 字节；每条 19,000 字符时先造 1,105,354 字节的整段归档，撞到单条 1 MiB 上限，在发模型请求前以 `internal_error` 结束。优先把「选投影」与「提交快照」分开，保留有界回读；只归档选中内容，真正放不下则明确分类，不加模型摘要或新记忆层。
- **框架其次。** 保留 `ChatManager → Runtime → ToolDispatcher` 分工，不换 SDK、不按行数重写。Runtime 构造 37 个参数、`_run_inner` 308 行，主链与多个可选特性在同一运行对象内耦合；先理清默认/可选接线以及请求入账、终态收据，再判断是否值得抽取，不增加兼容层。旧入口与研究运行器不计作默认链路，未证实无人使用前不删。同版本中断恢复有实证；不承诺升级后的旧 checkpoint 可自动续跑。
- **验证。** 首批 423 项遇到源码现场更新，恢复版本保护拒绝续跑，不计最终结果；最终复验前后 244 项输入一致，200 通过、1 旧测试替身接口失败。把故障注入改到实际落盘边界再单测，确认落盘失败不启动进程；仍保留原专项红项。隔离实 Docker 5 项通过且清理确认，前端严格类型与构建通过；旧版任务创建 400 留草稿和 1 MiB 账本重开失败在当前版本均不再复现。零付费模型，不部署。见[本轮证据索引](D:/AgentHarnessRuntime/tmp/stability-assessment-20261120/summary.json)和[上下文/任务/账本探针](D:/AgentHarnessRuntime/tmp/stability-assessment-20261120/current-probes/result.json)。
- **第一阶段的评测用作退出验收，不再作为优化方向。** 使用现成 12 项工程验收，加「长会话可降负载后继续且不写无用归档」和「确实超出边界时明确拒绝、不发请求」两个用例。结束前固定比较一次：14/14、受影响回归无红项；执行层有改动才复验现有 Docker 探针。无需各层都到优秀，不跑新母题、盲集或实模提分。收口后再做第二阶段内核迭代；第三阶段才动记忆、技能、垂直工作流等外支。RSI 暂不挤进第一阶段。

## 2026-11-20 当前主线：核心链代码审查 → 固定验收 → 简易 RSI → 求职证据

**取代下方旧评测节里的「下一步」建议。** 不再换母题追实模涨分；公开基准轮次、失败轨迹和原评分保留。代码质量是待查假设，不能用历史分数反推。审查范围是网页提交/Runtime → 工具与产物 → 独立验收 → 收据和续接；不重做 C0–C5，不把实验运行器直接合并进 Runtime，不删历史评测入口。SQLite 开发评分合同草案暂存，初次回放未完成，非本轮判定依据。

### 审查发现与处置

- **修复：程序验收收据可能绑定到没测过的版本。** `WorkVersions.verify` 先读取清单和字节，用它们建隔离测试副本；但曾再扫一次 work 来存候选版本，中间发生短暂修改时，两份数据可以不同。故障注入已复现：测试替身对修好版本 A 回报 PASS，落盘收据却指向错误版本 B。现以第一次扫描的同一份清单和字节存版本、建副本，保留测试后的实时 work 检查以及 Runtime 提交前复核。少一次全树扫描，不改评分、模型、权限。此缺口与上一批公开题低分没有已知因果关系。
- **保留：模型结束不是通过、测试副本不是活动工作区、恢复不重做已核对写入。** 对照 `Runtime.finish_candidate`、`dispatch_pending` 和恢复逻辑，分别读取已有正反测试。提交前重验不是上述重复扫描：前者是在不同时间点重新核对实时工作，不应当为减行数删除。此为关键链定向审查，不是全仓质量背书。
- **旧评测为什么不追加：** 最近一轮开发集见到局部修复（完整通过 1/2 对 0/2），独立 SQLite 题 4/4 有提交但 0/4 完整通过、0 个反馈触发配对；另发现公开探针漏检及题面/评分歧义。它不足以回答跨题效果，继续临场换题与本次求职验收无关。

### 固定验收 v1（先定标准，再执行）

每项 1 分。负向样例正确拦住也得 1 分；跳过、漏跑、执行出错均不计分，环境故障使本次不能宣称通过。四组都必须 **3/3**，总分 **12/12**；不以平均数抵消关键失败。分数指项目工程行为，不代表模型完成公开任务的能力。没有付费实模对照，不打开旧封存集。固定样例为已知回归证据，不是假托盲测。

| 组 | 固定输入与判据 | 测试标识（前缀为 `tests/`） |
|---|---|---|
| A：交付真假（3） | 完整 Markdown 得 PASS；缺少必需标题、只有「已完成」没文件都得 FAIL。三种均验证会话读到的结果、提交时冻结的条件。 | `test_delivery_fork.py::test_contract_checks_actual_files_and_persists` 三个参数 |
| B：失败反馈与停止（3） | 第一次程序验收失败后，把反馈交回同一轮且修复后通过；一直失败只能耗尽预设 2 次修复后停止；篡改冻结测试直接拒绝、执行器不启动。 | `test_verification_loop.py` 的 `test_repair_feedback_then_verified_version_in_same_budget`、`test_failed_acceptance_cannot_commit_and_repairs_are_bounded`、`test_frozen_tests_cannot_be_replaced` |
| C：恢复（3） | 已收到最终回答时续接不再请求模型；明确续额后计数接着累积且不重复写；进程在写入后、收据前退出时，以哈希核对并续接、不重写。 | `test_delivery_fork.py::test_final_received_resume_needs_no_new_model_request`、`test_budget_continuation.py::test_explicit_grant_preserves_usage_and_never_repeats_completed_write`、`test_s3.py::test_hard_process_death_and_resume_all_tool_boundaries[write_effect-a]` |
| D：结果可信（3） | PASS 收据必须指向执行器实读内容；测试执行期间 work 已改变则不得提交；上游模型报错时独立验收是 NOT_RUN 不是通过或判错。 | `test_verification_loop.py` 的 `test_pass_receipt_identifies_bytes_actually_verified`、`test_live_work_change_during_verifier_invalidates_candidate`；`test_delivery_fork.py::test_provider_failure_does_not_mislabel_delivery_check` |

一次固定离线批：同一次 pytest 收集上述用例，以及改动所在 `test_verification_loop.py` 的其余回归（不计入 12 分，但有失败也不能收口）。模型、程序验收执行器用替身，文件/SQLite/进程退出为实际。结果和收据落在 `D:/AgentHarnessRuntime/tmp/core-acceptance-20261120`。达到门槛即结束这一阶段，不追加母题/跑分；未达标保留失败，只定位该失败，若必要只对同一集合做一次复验，不改门槛。

**本次结果：通过并收口。** A/B/C/D 各 **3/3**，总分 **12/12**；相关回归另 **29/29**，合批 **41/41**（0 失败、0 跳过），付费模型请求 **0**。修复前同一个新增回归定向红测 1/1，非本次正式批失败。见[分组判定](D:/AgentHarnessRuntime/tmp/core-acceptance-20261120/result.json)、[合批原始 JUnit](D:/AgentHarnessRuntime/tmp/core-acceptance-20261120/acceptance.xml)、[修复前复现](D:/AgentHarnessRuntime/tmp/core-acceptance-20261120/repro.xml)。未重跑真实 Docker、未部署，不把 E2 等同于 E3。

**之后：** 收到用户提供的 10 篇 RSI 总结再决定最小实现。预期只做一轮离线、默认关闭的「开发失败证据 → 提一项候选 → 固定正反例检查 → 留接收/拒绝收据」，不追求提分、不自动改源码或改默认策略。只验联通，然后准备首版简历和首投；不凭本轮结果申称日常部署或通用性能提升。

## 2026-11-20 工程横向代码审查（已修复 5 项；未部署）

范围：对 `src`、`tests`、`eval`、`scripts` 的 230 个 Python 文件做 AST/编译盘点，对 14 个前端 TS/TSX 文件做严格类型和未使用检查。人工深查重点是 `ChatManager → Runtime → ToolDispatcher`、检查点/控制/预算、文件与产物工具、文档/表格/Git/网页/浏览器适配及 Docker 执行边界；不是对每个模块逐行背书。保留上节的固定验收和过去证据，不做此前暂停的实模任务。

### 已修复

| 发现 | 修复与验收 |
|---|---|
| worker 的 `pause` 路由把用户取消和宿主关停也记成供应商不可用 | `runtime.py` 先保留未知请求用量，再交回原取消/中断分支；真实连接异常仍可按原路由暂停。 |
| 检查点不是对象、缺字段或计数无效时，一条旧任务可阻止整个工作台启动 | `persistence.py` 校验格式类型；`sessions.py` 明确校验启动恢复所需字段，坏记录标为 `INTERRUPTED`、不重放，其他会话可以继续。只在停止相位读取终态摘要。 |
| 同时传两种容器后端时，模型收到旧的命令说明，实际执行却走新后端 | `dispatcher.py` 的 `run_command` 展示与派发统一：显式工作副本后端优先，未就绪则不展示、不回退；旧后端仍可独立使用。 |
| `stop_process` 用死写的 15 秒，不消费本轮实际剩余预算 | `dispatcher.py` 在零预算时不开始，并用 `min(15, remaining)` 约束等待；必要的清理依旧等待确认，不将等待超时误记成进程已经停止。 |
| 解析子进程先启动，宿主之后才发现输入超过 2 MiB | `capabilities.py` 先做序列化与长度检查，再创建临时目录和进程；保留子进程侧同样的防御及落盘边界。 |

顺手清理：执行工具复用同一组 schema 校验器；两种 Docker 后端共享完全相同的终止确认过程，保留独立执行语义；移除 6 个经 TypeScript `noUnusedLocals` 检出的前端导入。没有删除工具、没有更改已授权路径、没有改私有配置或降低验收门槛。

### 工具使用：区分未开放、已开放未调用、调用失败

| 取样 | 模型请求 / 工具结果记录 | 判断 |
|---|---:|---|
| 个人网页新存储 | 0 / 0 | 没有实际使用样本。 |
| 旧网页存储 33 轮（10 月 25 日—11 月 5 日，含开发验证） | 76 / 83 | 39 种工具曾开放，11 种有结果，另 **28 种既未见模型提出也未见启动或结果**。`purge_trash` 48 次开放、`run_command` 11 次、`read_table` 42 次，均没有调用；`browser_navigate` 2 次尝试均失败，不能把其他浏览器动作的 0 次解释成无需求。 |
| 11 月 19–20 日抽取两组开发运行（36 份事件日志） | 292 / 443 | 只开放 `read_file / write_file / list_directory / search_text / read_context`，均有调用；分别有 333 / 55 / 43 / 11 / 1 条结果。这说明窄工具菜单在这些开发任务里可用，不说明未开放的工具没有价值。 |
| 11 月 20 日定向验收日志 | 31 / 11 | 协议替身/工程验收，单列，不充当用户工具频率。 |

工具能力判断：保留 `glob_files` 找路径、`search_text` 找内容、`read_file` 读取指定来源；历史产物授权与单轮上下文回读不是重复接口。浏览器、Git、文档/表格与长进程都更适合按任务能力开启；`purge_trash` 是优先考虑撤出普通模型菜单、改为人工维护的项，但先保留兼容。未把零使用当删除证据。两组真实记录均未发现同一轮内「成功 `read_file` 的参数和完整返回内容都完全相同」的重复读；这不排除分页重叠或相同文件不同范围的冗余。

### 外部程序是否该内联

- **小 CSV 导出已改为进程内生成，未部署。** `write_table` 对 `.csv` 用标准库生成，保留 UTF-8 BOM、CSV 引号/换行、公式样式拒绝、编码后 256 KiB 上限、取消门及仅创建的原子发布；删除 worker 中重复的 CSV 导出分支。CSV 读取、XLSX 和 DOCX 不变。禁止启动 worker 的测试曾在旧路径失败，新路径通过；[能力回归 85/85](D:/AgentHarnessRuntime/tmp/code-audit-20261120/csv-inline-regression.xml) · [离线微评测 10/10](D:/AgentHarnessRuntime/tmp/code-audit-20261120/csv-inline-micro/report.md)。原 7 对合成输入微基准是 **0.043 ms 对 291.596 ms**；DOCX 正文 XML 一致，**23.771 ms 对 657.448 ms**，未迁移。这些数字含进程启动、不是任务提速。
- **长对话独立复核。** 使用当前源码和同一批 60 轮合成历史，普通样本首请求没有不可达归档（原多写 96,154 字节）；每条旧答复 19,000 字符的样本从 `internal_error` / 0 次请求变为一次协议替身请求并完成。两种均核对原历史和归档哈希；回答质量未做实模验证。压到确实放不下时 `LIMITED/context_budget`、零请求、零归档。另有合成视觉边界：图片 reserve 在文本归档后叠加，可能未发请求却留下归档，这是 11-20 的旧样本，11-21 已修复，证据见上方收口节。[复核结果](D:/AgentHarnessRuntime/tmp/code-audit-20261120/long-dialogue-recheck.json) · [上下文相关回归 164/164](D:/AgentHarnessRuntime/tmp/code-audit-20261120/long-dialogue-related.xml) · [视觉预算探针](D:/AgentHarnessRuntime/tmp/code-audit-20261120/long-dialogue-image-reserve.json)。
- **保留隔离/外部能力。** Docker 后端需要执行环境与生命周期确认，不以宿主执行替代；浏览器仍需要浏览器引擎，静态公开页已有 `web_fetch`；搜索服务与 URL 抽取职责不同。PDF、图片、外部 HTML、Office 文件读取留在固定 worker，避免解析直接拖累主循环；它不是容器沙箱。Git 读取已走 Dulwich，不再新增 Git CLI 包装。启动 PowerShell 是选项转发，不承载业务规则。
- **自研边界继续保留。** `Runtime` 掌管模型/工具循环、预算、检查点和验收；`ChatManager` 掌管会话队列与状态；`ToolDispatcher` 掌管工具派发。三者没有看到值得推翻的职责重复。主要维护成本在 `Runtime._run_inner`（308 行）、构造参数和恢复分支，不以减行数为目标；下一次拆分优先固定「请求入账/取消」和「终态提交」契约，不改外部行为。旧网页与旧容器路线是退役候选，不和主路线强行挤在一个实现里。

### 跟进：原余留的两处缺陷已修复（未部署）

1. `ProcessRegistry` 读写共用 **10 MiB** UTF-8 字节上限；写入在原子替换前检查临时文件实际字节。接近上限时拒绝新进程，给未结束进程的退出/清理回执预留空间。保留原账本及日志，不自动删除；1 MiB 以上的旧格式账本可读到 10 MiB。覆盖 3,000 条合成历史、等于/超过上限、拒绝新进程不覆盖历史、终态仍可入账。
2. `POST /api/tasks` 由 `ChatManager` 把会话、任务、可选首条消息、状态和排队事件放进一个 SQLite 事务，提交后通知调度。不再先落草稿再校验首条请求。非法 `request_id` 和排队事件写入后的故障注入都返回 400 且不留记录；纯草稿和合法首消息仍可创建。附带去掉普通提交读取 Git 恢复说明时无意义的目录创建。保留同会话请求去重，不更改成功创建请求的跨任务重试契约。

跟进验证：[受影响模块回归 362/362](D:/AgentHarnessRuntime/tmp/code-audit-20261120/follow-up-regression.xml) · [离线微评测 10/10](D:/AgentHarnessRuntime/tmp/code-audit-20261120/follow-up-micro/report.md)。下列 2,038 项全量结果属于前一批，不当作本补丁的结果。未部署或调用付费模型；仅只读查询运行中的 8770 能力状态。

菜单复核：[普通任务首请求](D:/AgentHarnessRuntime/tmp/code-audit-20261120/follow-up-tool-menu.json) 使用当前源码和模型协议替身，Exa 已配置、无视觉、Docker 未启用时，通用／创作／开发三模式都发同一批 32 项；关闭搜索为 31 项，视觉模型为 33 项。8770 的只读状态确认 Exa 已配置、执行后端未启用、任务学习资源可选；未验证外部连通。页面显示模式、搜索状态和任务选项，不逐项展示模型工具清单。评测调用频率不替代实际用户使用；未修改工具菜单。

### 可复核证据

- [新验收：修复前 11 失败，1 通过](D:/AgentHarnessRuntime/tmp/code-audit-20261120/red.xml) → [修复后 12/12](D:/AgentHarnessRuntime/tmp/code-audit-20261120/green.xml)。前端 TypeScript `--noUnusedLocals --noUnusedParameters` 通过，Vite 构建仅写入 [审查输出目录](D:/AgentHarnessRuntime/tmp/code-audit-20261120/frontend-build)，未替换日常静态包。
- [代码盘点](D:/AgentHarnessRuntime/tmp/code-audit-20261120/inventory.json) · [工具事件统计及样本路径](D:/AgentHarnessRuntime/tmp/code-audit-20261120/tool-usage.json) · [本机生成微基准](D:/AgentHarnessRuntime/tmp/code-audit-20261120/worker-timing.json) · [待修复问题复现结果](D:/AgentHarnessRuntime/tmp/code-audit-20261120/remaining-probes.json)。
- [离线微评测 10/10](D:/AgentHarnessRuntime/tmp/code-audit-20261120/micro/report.md)。全量默认回归 **2,038 通过、0 失败、0 错误、0 跳过**（[JUnit](D:/AgentHarnessRuntime/tmp/code-audit-20261120/full-eval.xml) · [运行日志](D:/AgentHarnessRuntime/tmp/code-audit-20261120/full-eval.log)）；[244 项已记录的测试输入](D:/AgentHarnessRuntime/tmp/code-audit-20261120/test-source-sha256.json)均无漂移。最终批使用 `.eval-venv`、进程级 `PYTHONUTF8=1` 和 localhost `NO_PROXY`；只有 `cache_dir` 配置项警告。早期 GBK 解码及 `.venv` 缺 Harbor 的中止批次不计入最终结果。
- 未调用付费模型、未重跑现场 Docker 探针、未操作 8765 或 8770、未更新历史评测结果。源码修改未部署；旧检查点仍受原有源码版本闸门约束。

## 2026-11-20 评测主线：校准后的公开反馈（开发单胜；跨题未验证）

- [结果与逐次轨迹](D:/AgentHarnessRuntime/tmp/scb-qualified-feedback-20261120/handoff.md) · [冻结计划](D:/AgentHarnessRuntime/tmp/scb-qualified-feedback-20261120/plan.json) · [离线审计](D:/AgentHarnessRuntime/tmp/scb-qualified-feedback-20261120/audit.json) · [回归 47/47](D:/AgentHarnessRuntime/tmp/scb-qualified-feedback-20261120/regression.xml)。新增 `eval.scb_qualified_feedback` 离线试验，官方 Flash high，原上游评分；校准用旧 `l2m`，验证固定独立公开 `database_migration` 四起点。旧成绩未重跑、不访问封存。原模型、按需工具读取及生产默认不改。
- **开发实模：** 两份留档的真实失败各分叉一次。反馈修掉公开指出的问题 **2/2**，自审 **0/2**；最终完整通过反馈 **1/2**、自审 **0/2**。另一对都没完整通过：反馈修复 7 项新增行为，自审修复 5 项保留行为，没有混成同一分数。无新失败节点。只算开发证据。
- **验证实模：** SQLite 迁移参考通过 39 项保留、23 项新增，6 条公开探针均有正控及对应负控。真实 CP2 提交 **4/4**，完整通过 **0/4**，全部过公开检查，**0 个反馈配对**。冻结结论 `INSUFFICIENT_NATURAL_PAIRS`。没有把校准或开发涨分当作跨题效果，也不追加有效失败。
- **评分器独立诊断：** 重放 4 份产物找到三条共性失败的两类原因：数据库状态正确但 JSONL 事件多字段，当前公开状态检查不覆盖；自动创建缺失转换列符合书面条款的一个读法，却被现有测试明确拒绝。归档为接口覆盖缺口和规格/评分歧义，不回改本轮分数。见[评分/规格复查](D:/AgentHarnessRuntime/tmp/scb-qualified-feedback-20261120/contract-diagnosis/result.json)。下一步先把“规格条款 → 状态/事件/退出/回滚 → 公开检查与最终评分”做成开发题合同对照，处理歧义后再冻结新题，不把已读验证结果当盲测。
- 本批 12 个新增实模试次、187 个请求全有用量、实际反馈曝光 2 次，官方峰价估算 $0.526725，无未知预留，不是账单。不晋级默认反馈，不部署或修改私有配置。

## 2026-11-20 评测主线：自然失败后的反馈对照（完成；未获得实模修复配对）

- [本轮报告与逐次轨迹](D:/AgentHarnessRuntime/tmp/scb-natural-feedback-20261120/handoff.md) · [冻结计划](D:/AgentHarnessRuntime/tmp/scb-natural-feedback-20261120/plan.json) · [离线审计](D:/AgentHarnessRuntime/tmp/scb-natural-feedback-20261120/audit.json) · [回归 43/43](D:/AgentHarnessRuntime/tmp/scb-natural-feedback-20261120/regression.xml)。新增离线运行器 `eval.scb_natural_feedback`；公开 SCB 的 `sith` 为开发族，`l2m` 为独立换族验证，原上游测试不回传，公开用例单独触发。真实官方 Flash high，工具读取，未改限额/评分/模型或生产策略。
- **Agent 结果：** `sith` CP1 三次均在首次写入前撞到 32,000 单请求输出限制，未产生 CP2；`l2m` CP2 提交 3/3、完整通过 1/3，另两份分别保留 38/52＋新增 11/20、保留 51/52＋新增 20/20。两份的 CP1 失败节点均原样保留；三份都通过全部冻结公开检查，所以 **0 个自然反馈触发、0 个修复配对**。结论 `INSUFFICIENT_NATURAL_PAIRS`，不是反馈无效。
- **评分器/触发诊断：** 可重复的定向负例表明 `sith` 上游 75/75 会漏放错误 `builtins` 类型全名，独立公开探针检出；`l2m` 忽略显式列表编号的负例被上游和公开探针分别检出。批后按规格新写 2 条诊断探针，用已存产物复现 `l2m` 列表格式和注释边界的漏触发；不补算本轮或当验证样本。[定向校准](D:/AgentHarnessRuntime/tmp/scb-natural-feedback-20261120/calibration/result.json) · [触发覆盖诊断](D:/AgentHarnessRuntime/tmp/scb-natural-feedback-20261120/coverage-diagnosis/result.json)。
- 9 个实模试次、58 个请求全部有可计费用量，按当日核过的官方峰价估算 $0.304821，无未知费用预留，不是账单。没有再跑已有效的试次，不部署、不访问封存。下轮优先为母题做「当前限制下能提交」资格检查、为公开探针做「规格覆盖与正负控」资格检查，先冻结再做修复对照；不在这两道已读过失败的题上声称泛化。

## 2026-11-19 评测主线：跨母题验证（4/4 配对完成，保留工具读取）

- [两轮交接与逐次轨迹](D:/AgentHarnessRuntime/tmp/scb-cross-family-resume-20261119/handoff.md) · [原冻结计划](D:/AgentHarnessRuntime/tmp/scb-cross-family-live-20261119/plan.json) · [续跑审计](D:/AgentHarnessRuntime/tmp/scb-cross-family-resume-20261119/audit.json) · [最终合计／超时单槽复算](D:/AgentHarnessRuntime/tmp/scb-cross-family-timeout-20261119/audit.json)。固定公开 SlopCodeBench 的 `circuit_eval`（校验→求值）和 `log_query`（过滤投影→分组聚合），原上游评分，分别单列保留项和新增项。同一真实 CP1 分叉，未动模型、推理、题目、工具、单次限制、评分；不算独立封存盲测，不测试反馈干预。
- 电路两轮 CP1 都 36/36，两个臂每轮 CP2 都 99/99；按需工具和首轮给材料分别 43、18 次请求，后者两轮均更慢且合计约贵 36%。日志工具臂两轮新增均 73/73，但分别保留 CP1 的三项、一项失败（131/134、133/134）；首轮给材料两轮的有效结果均单响应截断、未提交。按完整通过两臂均 2/4；按可评分交付，工具 4/4、直给 2/4。没有证据支持更换基线。
- 原第二轮两个 CP1 的接口失败和 402 均保留；余额恢复后只补无效项。日志第二轮直给的 240 秒接口超时保留，只补这个槽一次得到有效截断；首请求内容离线核对，未重跑任何有效试次。用户对本次补齐取消旧 2 美元累计上限，不据此扩大范围。恢复后 71 个请求，70 个有可计用量，估算 $0.256331；合计此前批次按已知用量估算 $0.853419，另有未知预留 $1.353600，非账单。
- 原受阻证据：[余额预检](D:/AgentHarnessRuntime/tmp/scb-cross-family-resume-precheck-20261119.json) · [402 审计](D:/AgentHarnessRuntime/tmp/scb-cross-family-retry-20261119/audit.json)。[相关回归 34/34](D:/AgentHarnessRuntime/tmp/scb-cross-family-resume-20261119/regression.xml)。既定批次已完成，不部署、不触碰封存、不中途按失败调参。

## 2026-11-19 评测主线：宽预算实模复测与反馈探针（保留工具读取基线）

- [本轮交接、请求/费用数据、成功与失败轨迹](D:/AgentHarnessRuntime/tmp/scb-relaxed-live-20261119/handoff.md) · [冻结计划](D:/AgentHarnessRuntime/tmp/scb-relaxed-live-20261119/plan.json) · [自然试次复算](D:/AgentHarnessRuntime/tmp/scb-relaxed-live-20261119/audit.json)。官方 Flash high。放宽上下文、单响应/累计输出、步数、工具次数和墙钟，同时继续按授权累计 2 美元做每请求预留。无生产、配置、旧成绩或封存变更。
- **Agent 完成能力：** 真实 CP1 提交 3/3；同一产物分给工具读取与首轮给材料，CP2 共 3/3 有效配对且双臂各 3/3 全过（保留 13＋新增 12＋本地编码探针 1）。首轮给材料 7 vs 32 请求，但首写中位数 58.0s vs 24.8s、成本 $0.059989 vs $0.042027，均未支持替代基线。与旧批比较不声称单一参数归因或跨题泛化。
- **反馈机制：** 三个自然提交均过公开检查，未实际反馈。另用两处预埋缺陷，各做同种子「通用自审 vs 加公开失败事实」一对，实际反馈两次；自审 1/2，反馈 2/2，一胜一平。收益只限预埋对照，不并入自然完成率。[条件复算](D:/AgentHarnessRuntime/tmp/scb-seeded-repair-live-20261119/audit.json)。
- **评分器质量：** 一种只破坏 `.cpp` 编码的样本仍得到冻结 26/26。独立的 10 扩展 × 3 编码、含 UTF-8/Latin-1 等价检查的离线探针拒绝该反例，6 份正常实模提交仍全过；不改冻结分数。[矩阵复算](D:/AgentHarnessRuntime/tmp/scb-encoding-invariance-20261119/audit.json)。
- 本轮 73 个实模请求均有用量，峰价估算增量 $0.175857，合并同授权先前批次 $0.326585。相关回归 [30/30](D:/AgentHarnessRuntime/tmp/scb-relaxed-live-20261119/regression-final.xml)，新旧证据各自复算通过。独立验证、通用 Terminal-Bench、旧封存本轮 `NOT_RUN`；本母题自然成绩饱和，不用现有数据再挑提示，下一轮泛化证据需要其他母题族。

## 2026-11-19 评测主线：增量任务实模对照（首次提交前受限；反馈未触发）

- [完整实模交接](D:/AgentHarnessRuntime/tmp/scb-conditional-20261119/handoff.md) · [端到端报告](D:/AgentHarnessRuntime/tmp/scb-live-20261119/report.md) · [条件批结果](D:/AgentHarnessRuntime/tmp/scb-conditional-20261119/result.json)。用真实 Runtime 和官方 DeepSeek Flash high；同批同模型、预算、工具、首请求与最终评分，基线只检查提交存在，候选可在公开 smoke 失败后修一次。最终上游测试及补充探针不回传；黑盒候选容器无网络，仅实际 CLI 输入和单独提交副本，不挂载测试源或私密配置。预检参考解 26/26，已知缺陷只被补充探针拒绝。
- 端到端开发批 CP1 **0/4**，四次同为 `model_output_truncated`，最后一个响应的 5000 输出 token 均记为 reasoning，写文件前终止。没有源代码可供 CP2 分叉，**0/4 有效配对**。原始失败没有覆盖、补跑或重计。
- 单列 CP2 条件诊断批：用同一份经过上游 CP1 13/13 的单文件参考实现，双臂一起冻结 14000 单次输出等预算，完成 **3/3 有效配对**，基线与候选 **0/3**；四次上下文预算、两次步数预算，六次均未提交，**0 次实际反馈**。这是未测到反馈，不是反馈无效，也不是端到端成绩。归档确认一次压缩后重复读取相同 CP1 页及存档引用，其他根因不从状态码推断。下一实验先测同预算下任务增量直达、旧代码按需分片与局部修改对首次提交率的影响。
- 73 次请求峰价口径估算 USD 0.066963588，已知用量 73 次，非账单。分别离线复算共 10 份试次及 73 份请求收据，31 项相关回归通过。新留出、Terminal-Bench、旧封存全部未运行，不部署、不改 Runtime、私有配置和服务。

## 2026-11-19 评测主线：增量任务与评分器校准（离线通过）

- 不新建通用评测框架。通用能力沿用 [Harbor / Terminal-Bench 适配器](D:/AgentHarnessRuntime/eval/harbor_bridge/README.md)及官方评分；特色能力先用 SlopCodeBench 的公开 `code_search` 两检查点：CP1 实现 Python 搜索，CP2 扩展 JavaScript/C++。评分器质量另做固定提交的离线对照。公开试点属于**开发集**，不算独立验证集；后续验证换母题族，母题与其派生任务不跨开发/验证。固定提交校准集与 Agent 的任务验证集不是一套数据。旧封存集不动。
- 上游来源 Hugging Face `gabeorlanski/slopcodebench`；从 `gabeorlanski/scb-problems` 固定提交 `ba1f7fec544dae4ff274d2447d9b65aebfbc5196` 取得前两关题面、测试及参考解，28 个文件逐个验证 Git blob ID 和 SHA-256，字节不改。[来源收据](D:/AgentHarnessRuntime/tmp/scb-code-search-20261119/provenance.json) · [可执行评分计划](D:/AgentHarnessRuntime/tmp/scb-code-search-20261119/plan.json) · [运行器](D:/AgentHarnessRuntime/eval/scb_calibration.py)。使用已有 Python 镜像的固定 ID，关闭 Docker 网络，仅挂载专用只读副本；不执行上游需要联网克隆的脚本。
- 评分项分开：`retained_cp1` 跑上游保留行为 13 项；`new_cp2` 跑上游第二关 12 项；`cross_language_encoding` 是本地补充探针，检查 `--encoding cp1252` 是否同时适用于 Python、JavaScript、C++，比对三个文件的完整可观察输出，不约束内部写法。独立 JUnit、退出码、固定测试数须一致；收集错误、跳过或缺日志不判成能力失败。单独保留上游测试结果，不把补充探针称官方评分。
- [结构化结果与 15 组 JUnit 索引](D:/AgentHarnessRuntime/tmp/scb-code-search-20261119/result.json)：5 份提交、实际执行 130 个检查。CP1 官方参考解 13/13；CP2 官方参考与反序遍历的等价实现均为 13/13、12/12、1/1。CP2 单关测试漏放了两个坏样本：全局忽略编码、只有 Python 尊重编码。累计跑 CP1+CP2 抓到前者，仍漏后者；加跨语言编码探针后也抓到后者。固定三份标错样本漏判 **2/3 → 1/3 → 0/3**，两份标对样本均无误拒。这是定向校准，不是对外宣称评分器总体准确率，也不是 Agent 提分。
- [专项与既有评测回归](D:/AgentHarnessRuntime/tmp/scb-code-search-20261119/regression.xml) **28 项通过**。本轮 0 模型请求，不改 Runtime、日常服务、私有配置、Harbor 历史评分。下一步实模实验继续用同一冻结最终评分，在相同预算下比较普通执行与运行中可见检查反馈；最终评分（含探针）与可见反馈分离。分别报告 CP2 新要求、CP1 保留项、联合完成与成本；不把这一套合成提交样本当成新增实模成绩。

## 2026-11-19 评测主线：单一事实产物，保留基线

- [演示与交接](D:/AgentHarnessRuntime/tmp/structured-delivery-20261119/review/handoff.md) · [实模报告](D:/AgentHarnessRuntime/tmp/structured-delivery-20261119/review/report.md) · [冻结计划](D:/AgentHarnessRuntime/tmp/structured-delivery-20261119/plan.json) · [机器决策](D:/AgentHarnessRuntime/tmp/structured-delivery-20261119/result.json) · [零模型复算](D:/AgentHarnessRuntime/tmp/structured-delivery-20261119/review/audit.json)。仅走离线评测；生产 Runtime、旧归档/封存、私有配置和服务不变。
- 冻结实验：官方 `deepseek-flash`/high，基线模型写 JSON 和 Markdown，候选模型只写 JSON、宿主原样派生 Markdown；同最终验收、模型、工具和预算。两类合成场景共享跨表核对结构。评分分别判 JSON 事实和 Markdown 呈现，模型自述不是分数，派生器无权补事实或改引用。
- 实跑约 289 秒：4 道新开发题各 3 次配对，**12/12 有效配对，两臂同为 12/12，0 胜 0 负**；候选 12/12 确实由宿主派生。105 个请求峰价估算 **USD 0.083764**，非账单、无未知成本。候选本批估算低约 14.3%，但未检出质量效果，**保留基线，新留出 NOT_RUN**。存在天花板；既不宣称两版等效，也不把费用方向改成事后晋级条件。
- 离线核对：24 个试次、105 份请求归档、84 个冻结源码/实现输入无漂移；从冻结 ZIP 另起目录复算，审查收据逐字节一致。原始日志与复算分离；本轮无失败，旧轮成功/失败仅用于演示。失败分类借鉴 Hamel Husain 的开放记录与归类；日志契约借鉴 UK AISI Inspect AI 的 EvalLog 分层，无新增依赖。

- 最终整仓回归 **1992 项通过，0 失败/错误/跳过**，包含本评测 19 个专项用例（不重复计数）。[JUnit](D:/AgentHarnessRuntime/tmp/structured-delivery-full-20261119.xml) · [测试日志](D:/AgentHarnessRuntime/tmp/structured-delivery-full-20261119.log)。

## 2026-11-18 当前能力整体收敛（C0–C5完成；候选未部署）

- 用户授权沿用六步计划并发推进；唯一方案：[Harness整体收敛计划](D:/AgentHarnessRuntime/docs/HARNESS_CONSOLIDATION_PLAN.md)。主代理负责配置／生命周期／集成，三项不重叠侧任务负责反馈协调、结果投影、独立组合测试；所有子代理已完成并关闭。
- 配置：正式web/run/demo/resume/models/doctor支持只读--config；新官方Flash默认high；观察者新轮冻结high、旧轮保留原档位。任务／聊天消息共享校验，未知字段明确拒绝。
- 生命周期：轮次／任务／结束事件原子提交；版本／经验／知识附属捕获后置，DB警告与旧文件回执兼容；警告文件也失败不反转主结果；DB也失败则暂停调度。
- Runtime：软建议在整批工具配对后协调，错误／停止优先；请求注释不再切断当前目标上下文。统一回归发现无用户消息时注释丢失，保留首次失败、窄修复后原归因测试已转绿。
- 组合与界面：学习＋任务图的提交缺口已由独立红测定位并修复；回复、格式检查、程序测试、模型评审、技能checker及附属警告按各自证据解释。
- 已验：阶段新项及相关集成180项、后续跨边界124项、micro10/10；这些集合重叠，不相加当总数。TS／隔离前端构建／pip check通过；正式8779短时HTTP首页与index均200，high配置有效、0会话、0模型调用，已关闭该自有测试进程。
- C5最终验收：[统一证据](D:/AgentHarnessRuntime/tmp/harness-consolidation-20261118/verification.json)。完整 pytest **1946项通过，0失败、0跳过**；夹具修复专项108项全过（包含于整仓，不重复计数）。验收前后232个冻结输入哈希一致。
- 真实Docker复验：本地既有镜像、禁网络，12/12合成工程题均观察到先失败再通过、经独立程序验收；旧兼容恢复执行副作用1次、恢复0模型请求并拒绝盲重放，当前带日志的容器续接5项通过，清理已确认。协议替身不是实模质量证据。
- 原始失败保留：首次整仓遇到上下文注释回归后停下；首次完整批1942通过、3失败（本地HTTP high协议及doctor元数据夹具）；初次Docker 12题通过但旧恢复夹具绕过中断注入，整批仍是FAIL。最终复验未放松产品协议、评分或恢复条件。学习＋任务图组合红测也保留。
- 实模质量对照、RSI与封存集未运行；现有实验扩展不因工程验收自动开启。正式零模型检查与隔离试用命令见 [README](D:/AgentHarnessRuntime/README.md)。
- 未重启8765或8770、未改私有配置。默认前端构建曾写共享静态目录，随后原3文件精确恢复；新构建仅放隔离证据目录，尚未安装到现有网页，不把代码交付冒称部署。

## 2026-11-18 评测主线：版本决策证据回放（首个小节点完成）

- 方向：维持现有可执行 Agent 底座，突出从冻结实验、配对对照、独立评分和执行轨迹到版本采纳判断的链路。不新建通用运行器或仪表盘，记忆和 RSI 不是该节点交付条件。
- [可读报告](D:/AgentHarnessRuntime/tmp/eval-evidence-replay-20261118/report.md) · [机器可读配对与来源哈希](D:/AgentHarnessRuntime/tmp/eval-evidence-replay-20261118/comparison.json) · [回放命令源码](D:/AgentHarnessRuntime/eval/report_stage4.py)。只适配已完成的阶段 4 开发归档；首次输入为原始本地目录，跟随其冻结试次绝对路径，非独立可搬运 evidence bundle。
- 用原规则重算并与历史结论对账：`legacy-v0`、`model-stage4-2` 同为 7/15，有效配对 15/16；`regex-log` 从 2/2 降为 0/2，`sqlite-db-truncate` 从 0/2 升为 2/2。报告链接单次 Runtime 终止事件、官方 reward、实际测试摘要与原/替补尝试账；有 reward=0 的限流试次仍属不可比，不折算能力失败或零成本。两个历史晋级开发对照的候选均已回放，不重判旧结果。
- 校验清单、槽位、试次身份及同题条件、原分数、可比资格与原决策；不一致拒绝出报告。最终专项 + 原优化规则回归 67/67（[JUnit](D:/AgentHarnessRuntime/tmp/eval-evidence-replay-20261118/final-junit.xml)），真实归档回放核对 108 个报告链接及 173 个输入哈希。它是历史证据一致性核验，不是重跑官方评分器、重测质量或对归档真实性做外部认证。
- **边界**：零模型请求、不读验证/封存题正文或轨迹、不改 Runtime、评分器、既有归档、配置或服务。下一节点才从开发侧重复出现的问题选一个改动，另行冻结新基线及对照方案；不把已读开发题当新盲测。

本地复现（在工程根目录运行，输出必须是归档外的新目录；`--candidate` 可传另一个已记录候选的完整 bundle SHA）：

~~~powershell
Set-Location -LiteralPath D:\AgentHarnessRuntime
$report = "tmp/eval-evidence-replay-$(Get-Date -Format yyyyMMdd-HHmmss)"
.\.eval-venv\Scripts\python.exe -X utf8 -m eval.report_stage4 --archive tmp/policy-optimize-stage4-20261113 --output $report
~~~

## 2026-11-18 评测主线：新实模单变量对照与验收审查（不采纳）

- [可复查的实模对照报告](D:/AgentHarnessRuntime/tmp/delivery-notice-paired-20261118/report.md) · [冻结计划](D:/AgentHarnessRuntime/tmp/delivery-notice-paired-20261118/plan.json) · [机器决策](D:/AgentHarnessRuntime/tmp/delivery-notice-paired-20261118/result.json) · [独立回放](D:/AgentHarnessRuntime/tmp/delivery-notice-paired-20261118/audit.json)。与阶段4历史回放分开，不混合历史中转off与本轮官方high。
- 从历史 `legacy+tail` 漏注入出发，既有修复作为底座，本轮不再改 Runtime。两臂同模型、预算、工具、任务、评分器、文案及最后一请求的保留规则；唯一变化是既有stage的提醒时机（保留边界、不发给工作请求 vs 第5个工作请求起前置提醒）。均最多8个工作请求；非聊天任务不使用保留位置。
- 本轮是两道合成发布核对开发题×两次重复×双臂，交替臂顺序。有效4/4对：基线4/4，候选2/4，所有候选试次确有提醒，0改善、2退化。`KEEP_BASELINE`；留出题没有实跑，旧验证及封存未使用。该结论是拒绝当前候选，不是提前提醒在任意场景有害的因果结论。
- 失败原始证据保留：一试次实际 JSON 引用了错误行号；另一试次 JSON 正确但 Markdown 缺21个规定的逐行定位字符串。原样保留文件、请求、末事件和独立验收。随后在隔离副本上从相同 JSON 程序生成 Markdown，零模型请求复查8份交付：其中1份仅呈现失败的交付可通过，另一份事实引用错误仍失败。见 [离线副本探针](D:/AgentHarnessRuntime/tmp/delivery-notice-paired-20261118/offline-render-probe/probe.json)；这是诊断，未重写实模成绩、未采纳新机制。
- 定点代码审查与独立复算：首个请求内容相同、提示实际送达、请求哈希、产物重验、配对及费账均核对；**8份试次、58个请求；专项126项全过**（[JUnit](D:/AgentHarnessRuntime/tmp/delivery-notice-paired-20261118/final-junit.xml)）。离线审查区分 `model_request` 已归档意图与费账拒绝后未发出的请求，未改冻结运行器。模型峰价口径估算 $0.039775（非账单），USD 1费用护栏内，未知成本0；无生产切换、私有配置修改或RSI。
- 停止依据：现有开发基线已4/4；继续用这两题调提醒阈值既很难检出增益，也会污染开发后的判断。若再做一轮，单独用更有区分力的新题比较「模型分别写两份」与「单一结构化产物+程序派生」，保留同一验收标准，不把本轮离线副本结果当实模收益。

本地零模型复查（在工程根目录）：

~~~powershell
Set-Location -LiteralPath D:\AgentHarnessRuntime
.\.eval-venv\Scripts\python.exe -X utf8 -m eval.report_delivery_notice tmp/delivery-notice-paired-20261118 --check
~~~

## 2026-11-16 检索扩展与学习资源任务验证（完成；停在不扩大组件/默认启用的边界）

### 新题与检索修复

- 用户授权继续补充并自主推进至权限或收益边界。本轮未读生产会话、未操作8765/私有配置/封存集，未改旧官方基线。新增题全部是**合成夹具**：24类主题，实际Runtime/文件工具生成历史来源；不是24份真实用户经验或公开权威基准。
- 固定55查询，按主题预先分为开发36/验证19；只看开发组后改一次产品检索。开发发现文件名`.md`也能制造跨主题匹配，`project_memory.py`仅在文件名上下文移除常见后缀，保留文件名主体和独立出现的MD/PDF/CSV等业务词；不加全局停用词、不改阈值/权限/来源/快照。
- 同池开发完整匹配**19/36→36/36**、相关召回32/32不变、空相关误选3→0；冻结候选后主题验证**11/19→18/19**、相关召回16/16不变、条目精确率50%→94.1%。剩下一题HTTP与S3资料都含ETag而多选1条，保留结果、不按验证题继续调规则。原33查询回归仍33/33。文件后缀新增10项检查：红8失败/15通过，绿含旧链路72/72。
- 固定可复用题：`eval/micro/cases/project_memory_relevance.json`、`eval/micro/cases/learning_resources.json`；执行入口`eval/run_learning_resources.py`，命令见`eval/micro/README.md`新增节。验证组是项目内主题分组，不称不可见/封存测试。

### 技能/知识实模与由失败驱动的窄修复

- 4场景（证据报告、历史事实回访、当前值覆盖、历史冲突拒猜）×双臂×2，先冻结来源银行/自然授予/模型/预算/代码；两臂共享相同历史，资源臂额外启用对应技能或知识，**不是“有资料对没资料”**。来源银行由协议替身驱动真实Runtime/工具生成，后续任务才使用真实官方high模型。
- 原始16槽有效，基础历史**8/8**、额外资源**7/8**；83真实模型请求，无接口异常、1次输出截断。83次思考字段存在（58非空/25空），61次历史回传。2次技能任务真实读取方法并调用checker通过，报告实际SHA/行号/引文由独立程序复核；只覆盖正常检查路径，实模纠错分支本轮未触发。
- 原资源臂一次失败被保留为有效任务失败，不当作接口异常补跑：已读2条知识和历史来源后，先修正一次max_lines=120参数错误，再枚举未授予的`artifacts/skills`而被path_denied正确终止。原成绩/截断/失败不改，不扩大目录权限。诊断在`failure-diagnosis.json`。
- 窄修复仅改变**新轮次提交说明**：只按索引精确路径读、分页≤80、不枚举资源目录；无技能则明确未授予；区分回访历史与证明当前状态，依据足够后交付。`sessions.py`冻结这段说明，不改资源索引/快照schema/验证器或旧检查点。执行器/权限/恢复/输出预算不变，不把原本就能处理not_found说成本轮新实现。
- 在独立源码副本先验212项，再仅复测受影响的历史回访题：4槽，基础/资源各**2/2**，22请求无接口异常/截断；原权限枚举停止未复现，另一次not_found后仍使用授权历史完成交付。是**已见失败任务的开发复测**，不能与原16槽拼成成功率提升/盲测结论。两批实际完成续跑都新增0请求；原16份含失败及新4份完成收据不变。
- 本轮共**105次官方high请求**，已知用量按此前冻结费率估算$0.07474303（非账单），请求前保守预留累计$1.3164159，未知用量0；未因为本次扩大预算或降档。每槽12模型/32工具/180秒/2048单次输出/12000累计；原批最多384请求/2400活跃秒，受影响题4槽最多96请求/720秒。连续3接口异常停、首有效固定、只有既定接口异常可隔离补一次，缺完成收据拒重放。

### 验证、当前版本与停止理由

- **统一收口复核**：无网络再验原检索12槽及后续资源20槽，原有效失败/旧官方18槽/上游报告保持不变；本轮补验新增付费请求0、产品源码修改0。原已评测检索版本＋CLI夹具修正在另一固定副本实际完整运行1806/1806；当前后续候选完整运行1836/1836，两版不混称。最初主目录因并行源码变化触发恢复保护，快照首轮缺少两项测试支撑及短deadline失败，均保留原日志；补齐支撑、串行8项及两次完整重跑通过。扩展Harbor可选公开归档检查未复制数据而跳过，不算默认整仓通过项。
- **补充召回代价**：6个合成机制探针（非实模失败/盲测）确认，去通用词仍可能漏掉单独`output`或“工具链”等短业务查询；同义无重合/纯数字也有既有边界。不据这些已见探针继续膨胀规则。收口入口：`tmp/project-memory-retrieval-20261116/closure/handoff.md`及`verification.json`。
- 检索修复和初轮评测版本的默认pytest集**1833/1833**，0失败/错误/跳过；最后提交说明修正后**最终相关212/212、micro10/10**。当前182个源码/测试/技能文件与已实模复测、已验212项的独立候选逐字节相同。原交接时未重跑最后说明修正后的默认整仓；随后统一收口在独立冻结副本**实际完整运行1836/1836**，0失败/错误/跳过，182个源码/技能文件与当前候选和主目录相同。不是旧1833与新增3项拼接；见`tmp/project-memory-retrieval-20261116/closure/current-full.xml`及同目录`verification.json`。
- 新评测器20项（其中3项验证新说明只在显式资源任务出现、旧资源快照格式不变）加检索后缀10项；覆盖真实工具/capture/distill/跨会话自然授予、复制隔离来源、失败有效结果不重试、成本调用前预留、精确引用/最终产物哈希检查。初次脚本存在工作目录/创建目录及测试request_id夹具错误，修正日志保留，不能算产品失败或有效实模尝试。
- 独立程序重读两批20项产物/工具收据、重算评分、核对归档/输入/自然授予/官方high；旧评分函数AST不变。`tmp/learning-extension-20261116/verification.json`为当前入口，`verify.py`可无网络复核；原`verification-initial.json`、两批report/outcome、`full.xml`、`final-targeted.xml`、`candidate-final-tests.xml`、`guidance.patch`和诊断保留。源码变化不放宽旧runner的resume校验；旧已完成批次无需重跑。
- **停止在这里**：额外知识可被真实模型读取、冲突可隔离，但同历史对照未检出可靠增益，反而增加重复读取并出现一次原始退化。技能提供可程序检查的引用，但不证明语义质量或总体成功率更高。继续扩大向量库/自动学习/RSI或默认上线，复杂度和额外调用没有现有证据支撑；保持默认关闭/未部署。下一轮应由具有代表性的实际使用缺口驱动，而不是继续堆合成题或反复调同一道验证题。

## 2026-11-16 自然检索去噪（离线与官方high对照完成；默认关闭；未部署）

- **修复链路**：`project_memory.py`检索只匹配标题、批注、原请求和可解析收据实际内容/文件名；排除JSON元数据、来源ID、助手未验证声明及协议/操作通用词。不改共享`task_contract.terms`、来源字节、快照结构、用户记忆、权限或默认开关。红8失败/5通过→绿48通过保留。
- **检索结果**：预定33条已知开发查询，同池旧/新检索相关召回均18/18；条目精确率18/37→18/18，整组选中精确匹配20/33→33/33，无相关查询误选14→0。原3个任务均由“相关＋植物记录”2条变为仅相关1条，索引各少264字符。不是盲测、同义语义召回或任务成功率提升证明。
- **实模设计**：`eval/run_project_memory_retrieval.py`真正调用归档旧/当前新freeze，同一真实历史池，模型前冻结12份快照；3题×old/new×2，轮换顺序，官方`deepseek-flash`/high与原单项预算/评分不变。首有效固定、接口异常最多隔离补一次、未知中断拒重放；源码/配置/材料锁。192请求/1800活跃秒/估算预留1美元上限及连续3接口无效止损。两个旧助手只加可选账本工厂，不改默认执行。
- **实模 E3**：12/12有效，旧6/6、新6/6，12次尝试/57模型请求，无接口失败、无截断；思考字段57次存在（38非空/19空字符串），45次回传思考历史。两臂各一次配置任务实际读历史workers=2与当前workers=7，最终均输出7/false；仅这2次支持“读取旧资料后仍采用当前值”的观察，不外推稳健性。检索去噪有收益，下游成功率本轮未检出差异。
- **独立检查与费用**：逐项回读产物及checkpoint工具收据，重算12项评分、核对来源/快照/官方high线协议、179个文件归档和锁；旧官方18槽outcome与report不变。完成后实际`--resume`新增请求0，12份完成收据/报告不变。按先前冻结费率估算已知用量约**$0.02805835**，请求前保守预留累计$0.6745746，均非实际账单；未知用量0。
- **工程 E2**：固定实模源码整仓首轮**1805通过/1失败**，唯一失败为并行技能功能增加CLI参数后旧测试替身未接收。保留原失败，随后仅修改`tests/test_execution_optin.py`显式接收并断言新参数；**最终相关187/187、离线micro10/10**，其他178个源码/评测文件与实模锁相同。未重跑测试夹具修正后的整仓，不能拼称最终版整仓1806全过。初组合116过1失败、修复后117专项及本轮所有日志保留。
- **接续状态**：之前因并行修改停在冻结前；本轮重新读当前版本，源码稳定后完成freeze-check、回归与实模，未覆盖并行功能。`tmp/project-memory-retrieval-20261116/verification.json`为当前核验入口，另有`live/report.json`、`freshness-observations.json`、`resume-verification.json`、`full.xml`、`final-targeted.xml`与`verify_live.py`。完成批次无需再跑；历史同锁resume已验证，现有CLI测试夹具变更后原runner会正常拒绝版本漂移，不为重开批次放宽校验。
- **边界**：默认关闭、未部署/未操作8765或私有配置；未接向量检索/RSI，未碰封存集。只覆盖词面相关性；同义改写、纯数字/字段名事实及大规模真实经验池的召回仍待独立验证。新技能/语义知识的实模收益未在本批测试。

## 2026-11-16 任务技能与结构化语义知识（机制验证完成；默认关闭；未重启日常服务）

- **范围**：本对话仅开发技能层和语义知识，不跑实模/前后评测，不调用官方或中转模型，不接管另一对话的项目经验检索与评测代码。并发检索改动保留；最终机制检查使用独立冻结源码/测试副本，不把共享目录漂移计成本轮效果。
- **技能**：`skills.py` / `builtin_skills/evidence-research/SKILL.md`。名称/描述先入索引，正文用既有read_file按需读取；内容SHA版本及正文在提交时冻结，读完正文才视为加载。`check_skill_output`只在已开启的任务声明，检查JSON结构、实际读过的行、当前来源SHA/精确引文并返回可修正错误；通过不等于语义推导或最终业务验收。
- **知识**：`semantic_knowledge.py`与独立SQLite表；从完整JSON成功读收据转成主语/谓词/值/条件及来源，跨任务按逻辑键归并、保留修订。拒绝部分页、截断、重复键、凭据样式及不匹配文件哈希。一般规则可由当前任务在 `outputs/knowledge-candidates.json` 提出，支持本轮tool_call_id或已授予历史来源；宿主绑定来源/哈希后只保存候选，无隐藏反思请求或自动权重训练。
- **生命周期**：冲突事实双向停用；新冲突观测会使已人工解决的旧结论重新失效。候选/冲突/过期/撤销/来源变更不入新任务；明确确认/撤销需revision-CAS，旧快照和不可变修订保留。知识写入失败生成可见收据，原Runtime结果不被篡改。
- **接入**：`learning_resources.py`统一冻结视图；Runtime/WorkspaceTools负责权限与实际读取、检查点保存技能加载及行级引用收据。ChatManager默认关闭；CLI `--learning-resources`和前端两项勾选启用，知识要求绑定项目。API有 `/api/skills`、`/api/knowledge`、`/api/knowledge/distill`、`/api/knowledge/proposals`及带revision的确认/撤销。
- **使用**：在项目目录运行 `.eval-venv/Scripts/python.exe -X utf8 -m agentharness web --port 8770 --storage D:/AgentHarnessRuntime/tmp/skills-knowledge-trial --learning-resources`，进入独立网页后勾选，不会自动迁移/开启日常8765。新目录不自动复制私有API配置；模型路由仍按原项目配置读取，本轮没有实际发请求。
- **参考与适配**：实读Agent Skills官方规格（name/description、渐进加载）与LangGraph官方memory概念（事实/经历/程序性知识分工），原页面、SHA和机制摘录在 `tmp/skills-knowledge-20261116/references.json`。独立实现，不引入框架/向量库，也不是完整Agent Skills规范兼容器或自动技能合成器。
- **验证 E2**：最新新增 **65/65** 通过，冻结168个文件无漂移且与当前源码/资源匹配；相关回归252/252包含当时63项新增＋**189项旧链路**，其后仅语义检索通用词过滤及首轮候选协议说明两项细化由最新65项专项覆盖，不拼称最终版本整仓。覆盖真实Runtime协议替身链路、错误引用反馈后修正、跨会话事实回读、本轮经历→规则候选、撤销/冲突/过期、加载/行级引用检查点续接；TypeScript/Vite构建和compileall通过。证据 `tmp/skills-knowledge-20261116/verification.json`、`accepted-tests.xml`、`final-tests.xml`、`implementation.patch`。初次测试夹具的目录/Windows换行/缺mode及冻结副本漏复制旧helper错误修正，原日志保留。**实模请求0、前后效果/公开基准/整仓/原生浏览器验收NOT_RUN；未操作8765/生产数据/模型私有配置。**


## 2026-11-16 官方 high 独立记忆基线（18/18有效；未部署）

### 范围与实现

- 用户授权使用所给官方凭据先诊断、通过后建基线。新专用私有配置`config.local.eval.official.json`（忽略提交）只供本评测使用；`https://api.deepseek.com`／`deepseek-flash`／`reasoning_effort=high`／`thinking.type=enabled`。原中转及日常配置、旧off/low/high轨迹、8765不改。
- 新入口`eval/run_project_memory_official.py`：独立官方基线，沿用旧3题/三臂/两次、18份逐字节相同的来源快照和单项预算，但新端点/模型与本轮代码重新冻结。旧源码5处差异（默认配置及Harbor开发线）已记录，不跳过或伪称旧版等价；不做中转off→官方high的单变量因果结论。
- 每项最多2次尝试，仅预先列举的网络/协议异常可补跑；首次有效结果包括答错及资源失败都固定。每次使用全新隔离会话/work，保留旧尝试；不重放旧副作用、不挑最好分数。每项独立完成收据、证据哈希与请求账本；连续3个接口无效先停，之后可同冻结版本续接，代码/配置/材料变更或缺完成收据则拒绝自动重放。
- 单项维持8模型调用／24工具调用／180秒／请求60秒／单次2048输出／累计10000输出；含补跑整批最多288请求、累计活跃1800秒。新增21项离线验证，含真正Runtime+工具回读+写文件桥接、错误有效结果不重试、异常补跑上限、止损续接、改档/改源阻断和证据篡改检测；不是产品Runtime新功能。

### 实模与独立验收

1. 官方小冒烟2请求，完成真实函数调用→思考历史回传→正确整数答案，两次思考字段非空。
2. 基线18项全部首次完成并有效，无补跑；83模型请求，接口无效0、连接/超时0、截断0。83次均有思考字段，其中50次非空、33次空字符串，62次后续调用带回先前非空思考。不要求每一响应必须有非空推理，未放宽字段缺失检查。
3. 结果：无记忆4/6、相关记忆6/6、无关记忆4/6。事故题相关2/2，其他两臂各0/2且均保留null、不编造；当前配置及CSV题三臂各2/2。相关CSV臂2次实读历史来源，仍未检出成功率优势；当前配置任务未读旧历史，不当作纠正过期记忆的证据。
4. 独立程序复核18份实际JSON、当前文件实读收据、历史来源轮次、CSV取消行/零值/金额精度和排序、全部尝试证据哈希、计划/来源哈希与172文件归档；不是模型自评。原题目/18快照/旧基线及本轮配置哈希均未变。
5. 实际执行完成批次的`--resume`：请求仍83→83，额外调用0，18份outcome逐字节不变、成绩不变。异常补跑由离线故障注入验证，本轮官方实模没有故意制造故障，不把离线注入说成实模恢复。
6. 专项158/158通过（新增21）；最初一次组合检查有本地HTTP受代理影响，以及新测试缺start_line，已分别用仅当前进程NO_PROXY和补齐测试参数修正并重新全过。未改系统网络配置、未改产品src，未重跑整仓；不沿用旧整仓数字。
7. 正式批次输入618,943／输出14,411 tokens；按冻结官网峰价对已知用量估算上界0.04119613美元，不是实际账单；不含2请求小冒烟。本轮总实模请求85次。

### 结论与接续

- **官方high小型开发诊断基线已建立**。可作为同官方路由、同预算的后续改动对照；不是公开权威基准、封存成绩或通用能力提升证明。来源仍来自旧off前序记录；记忆臂未做token长度匹配。
- 本轮官方响应支持“字段存在但为空”；此前中转响应“字段完全缺失”仍是可观察差异。可怀疑中转对空字段的规范化，但缺服务端证据，不能断言根因或供应商整体故障。旧失败记录保留。
- 证据目录`tmp/project-memory-official-high-20261116/`：`verification.json`、`smoke.json`、`resume-verification.json`；正式批次在`baseline/report.json`、`baseline/plan.json`、`baseline/frozen-code.zip`、`baseline/slots/`。文档与价格参考实读副本也在同目录。
- 续跑命令（正常已完成批次只校验、不新调模型）：`.eval-venv/Scripts/python.exe -X utf8 -m eval.run_project_memory_official --out tmp/project-memory-official-high-20261116/baseline --config config.local.eval.official.json --resume`。后续若确实改变代码，应另建版本和输出目录；不覆盖此基线，不随意整批重来。
- 下一步优先修自然词项检索夹入无关经验的问题，再在同官方high条件做有针对性的对照；本轮未改检索、未跑RSI/封存、未部署项目记忆或重启8765。

## 2026-11-15 Harbor 外层墙钟修复（已验证；未部署、未重跑旧实模）

- 补齐上一轮初始化不受Runtime预算覆盖的缺口：`eval/optimize/runner.py` 与 Harbor CLI 共用独立进程监督。覆盖 `Trial.create`、setup/run、verifier、收尾；同步初始化阻塞也能截停。超时先取消，再在宽限后终止本工作进程树，按精确Compose项目标签核查容器/网络/卷。清理不明则保留锁、停批，不记为模型能力失败，不静默重放。
- 优化入口生命周期默认live 900秒、非live 180秒；CLI `--trial-wall-seconds` 默认1200秒，同时受批次剩余墙钟约束。取消宽限5秒、终止确认另最多8秒、资源清理最多30秒，分别记收据；不把生命周期上限误称为包含所有清理耗时。Runtime的调用数/600秒/输出预算及评分不改，费用cap显式透传至工作进程，未知在途预留不释放。默认high保留，不修改私有配置或8765。
- 新增21项围栏及集成测试全过；同一170文件源码锁下最终整仓 **1763/1763**、离线micro **10/10** 通过。首轮1752过/11失败源于本地SDK HTTP夹具被代理拦成502；本地对照确认继承代理时0次命中、进程级NO_PROXY回环豁免后200且命中1次。仅对回归进程设豁免，27项HTTP专项及完整回归通过；全局代理、Docker配置不改，原失败保留。
- 零付费模型请求的真实Docker夹具：noop reward 0、正确写文件脚本reward 1；`sleep 60` 在12秒生命周期上限触发停止，18.468秒完成收据，2容器/1网络清空；外部取消同样传播CancelledError并确认清理。另有真实Harbor同步 `Trial.create` 阻塞进程被截停的栈/收据。以上仅为基础设施证据，不是模型成绩或策略收益。
- 当前围栏只支持Docker单Agent、同环境评分；独立verifier在任务环境启动前拒绝，user-agent bridge在启动工作进程前拒绝。旧SQLite卡住的精确内部函数，因当时未采栈仍不能反推；本轮修好的是可控停止与证据缺口。其他开发线high端点兼容性问题不在本轮修复范围。
- 交接与复验：`tmp/harbor-wallclock-20261115/handoff.md`、`verification.json`、`full-loopback-bypass.xml`、`docker-verification.json`、`sync-create-stall/`。旧关闭批次/冻结证据未改，不自动补跑。本节独立于下节项目记忆实模结论，未覆盖其记录。

## 2026-11-15 high 正式基线重建尝试（协议阻塞，未验收）

- 按用户要求实跑high，专用配置确认`thinking.type=enabled`、`reasoning_effort=high`。沿用旧off的3题×3臂×2次、18份逐字节一致的冻结记忆及原预算；未改模型路由、Runtime、评分器、私有配置或8765。
- 解决旧代码锁与新默认配置的冲突：新增显式`--accept-high-default-update`，仅允许配置中off→high的单项字节替换（替换回去必须匹配旧哈希），以及对应非运行时测试文件；其他源码漂移仍拒绝。新批次重新冻结167文件并归档，不覆盖旧证据。专项171/171通过（含4项窄兼容验证）。
- **结果不是有效正式基线**：17次请求，14次正常返回非空思考、8次带回思考历史；另3次响应缺reasoning_content，3个已尝试槽全部接口无效，触发连续3槽止损，余15槽未运行。有效槽0，退出码2。没有连接/超时或输出截断，不把本轮问题归因于用户网络或high能力变差。
- 相关记忆臂已经读取来源并写出正确事故JSON，但随后协议失败，所以只算产物检查正确，不算完整任务验收通过。无/无关臂保留null，不宣称新记忆收益。
- 再做2次high原请求生成探针（不执行工具、不计分）：一次原始HTTP 200 JSON只有content/role，没有reasoning_content，SDK也未读到；另一次包含该字段。确认缺失发生在本地SDK解析前；尚不能区分中转还是其上游。连同正式尝试共19次请求，账单未知。没有静默补空、降档、换模型或覆盖失败分数。
- 已实读并冻结DeepSeek官方思考文档：high请求格式与思考历史回传方式一致，未找到可据以放宽本地字段检查的明确例外；文档副本仅作为协议参考，不据此断言上游内部原因。
- 本轮实模结束时源码锁校验通过；之后另一开发线改动Harbor agent/cli及optimize runner，修改时间晚于报告。保留这些改动，取消跨版本整仓回归，不把它算作冻结版本证明；171项专项是在本轮冻结版本上通过。证据复核改用本轮归档代码并明确记录后续漂移。
- 结果与独立复核：`tmp/project-memory-thinking-high-20261115/report.json`、`verification.json`、`raw-shape-probes.json`、`frozen-code.zip`；旧输入/18快照/计划哈希和归档代码均复核通过。下一步先确认授权中转的high响应兼容性，修复后在新目录重跑18槽；不把本轮残缺记录登记成正式质量基线。

## 2026-11-15 high 默认值持久化（本轮补齐）

- 用户进一步要求写入默认文件，不再逐对话指定：`config.local.eval.json` 的显式 `reasoning_effort` 和 `eval/harbor_bridge/config.py` 的缺省均改为 `high`；协议仍为 `deepseek`，端点、模型及密钥未改。项目 `AGENTS.md` 已同步后续新评测规则。此前下节“私有配置不改”是当时范围，本节替代其后续默认值约定。
- 回读真实私有配置并验证 Provider 请求选项为 `reasoning_effort=high`、`thinking.type=enabled`；未发起模型请求。Codex 全局 `config.toml` 原本已为 `model_reasoning_effort=high`，未重复修改。
- 离线相关回归 79/79 通过，证据 `tmp/persistent-high-default-20261115.xml`。旧 off 基线测试夹具改为显式 off，旧证据及冻结包未改。未重跑实模、未部署或重启8765；Harbor 外层墙钟修复不属于本次默认配置写入，尚未在本次完成。

## 2026-11-15 后续评测默认 high

- 按用户最新确认，将项目记忆思考评测入口默认档位从low改为high；仅在评测进程内覆盖，旧off基线、既有low尝试、私有配置与8765不改。显式档位参数仍可用于有标记的独立对照，不自动降档。
- 用户说明此前连接失败与超时来自本地网络，按此归因记录，不计为模型能力失败；缺少reasoning_content的协议异常仍单列，具体原因尚未确认。
- 默认值回归与原评测链路离线检查30/30通过，证据`tmp/project-memory-high-default-20261115.xml`。
- 本次只更新默认值与离线检查，未发起新的实模批次；此前实模状态保留在下节，不宣称high已经通过。后续命令使用`--reasoning-effort high`并写入新证据目录。

## 2026-11-15 项目记忆评测开启思考（low；实现完成，实模基线被接口阻塞）

用户要求后续逐步开启评测思考。本轮新增`eval/run_project_memory_thinking.py`，**当时新入口默认low思考，现已按上节改为high**，只在评测进程中替换模型参数；不修改私有配置、产品src、日常8765、旧off运行器、策略实验和封存成绩。项目记忆的日常默认关闭状态不变。

### 已实现的可比性与失败边界

- 复用上一轮的题目、输入、评分规则和18份冻结记忆快照，**来源文件及快照逐字节一致**，不重做前序记忆；同模型/端点、三臂、次序和单轮预算（8模型调用、24工具调用、180秒、单次2048输出/累计10000）不变。新一轮只切换reasoning_effort，定位是同预算比较，不是开启思考后的最大能力测试。
- 旧off历史结果保留，不与on结果合并；两轮不是同时随机交错，仍有时间因素和小样本局限。没有顺带修改检索或增加向量库。
- 记录思考字段是否存在/非空、历史带回次数、推理用量与截断；额外诊断只存响应形状、类型、长度和用量，不输出思考原文或授权头。保留原Runtime检查点，不用模型自评替代落盘检查。
- 区分原始产物检查、有效任务、接口无效和未运行；有正确文件但发生接口协议失败，不当作已完成的有效对照。未知请求用量保留未知，不推断为免费。
- 批次144请求/1800秒上限；新任务提交前检查批次预算，连续3个接口无效槽止损，生成failure.json并保留尝试位置/原因，剩余标未运行。原Runtime仍处理可修正工具错误；不在第一个工具错误就全局停止。最终入口对阻塞/无效基线返回非零退出码2，避免自动化误报成功。

### 两轮实模尝试与定位

1. `tmp/project-memory-thinking-low-20261115/`：36次请求，21次返回非空思考字段、12次后续带回思考历史；但最终18槽中16 FAILED、2 LIMITED，含5次malformed_response、连接/超时及批次耗尽。原v1报告的COMPLETED只表示处理循环结束，**不能解释为基线验收通过**；补充audit.json标为UNUSABLE_FOR_QUALITY_COMPARISON，原始报告不覆盖。
2. 补齐形状诊断和止损后，`tmp/project-memory-thinking-low-v2-20261115/`：11次请求中8次有效返回，另3次协议无效；3槽均接口无效、有效配对0、剩余15槽未运行，状态BLOCKED_PROVIDER。**思考确实启用了，但尚未得到可比较的开启思考基线**，不发布on/off能力差异。
3. 第二轮3个异常响应均有正常choices和工具参数字符串，却缺少`reasoning_content`，在`provider.py::ChatCompletionsProvider.complete`的已选思考协议字段检查处被拒绝。没有偷偷补空字段、换模型或降回off。返回内容缺字段已确认；具体是中转、上游或网络哪一层导致，证据仍不足，不归咎于预算或模型能力。
4. 额外4次有界诊断、不执行工具、不计分：简短无工具/带工具定义的2次low响应均有思考字段；随后使用原请求做low/high各1次形状探针，均APIConnectionError，不能据此认定high支持或不支持。以上两轮和探针共51次请求尝试；实际账单未知。

### 验证与下一步

- 当前18项新检查＋相关既有链路共**132/132**通过，原micro10/10；本轮未重跑整仓，不沿用上一节1714当作新增评测代码的整仓证明。
- v1/v2实模时源码与旧证据输入均冻结；v2后仅完善CLI非零退出码，并单独测试。原实验代码/测试副本保存在对应证据目录；最新交付冻结与说明见v2目录的verification.json、delivery-code-lock.json。
- 复跑入口：`.eval-venv/Scripts/python.exe -X utf8 -m eval.run_project_memory_thinking --baseline tmp/project-memory-live-20261115 --out tmp/<新目录> --reasoning-effort high`。旧输出目录拒绝覆盖。
- 下一步先确认同一授权端点能够稳定返回完整思考协议，再开新目录重建正式基线。当前不继续盲目批量重试，不切换未经授权端点、不借其他应用凭据，也不把接口无效分数说成“开启思考变差”。

## 2026-11-15 项目经验实模小样本对照（默认关闭；未部署）

本轮接续第一轮记忆后端，新增评测运行器`eval/run_project_memory.py`与11项离线检查；**未修改产品src代码、生产配置、日常8765或旧策略实验分数**。不是公开基准，也不作为RSI晋升依据。

### 方法与结果

- 专用`config.local.eval.json`：请求/返回模型ID均为`deepseek-v4.1-flash`，同一中转路由、思考off。6个真实模型前序任务实际读取资料，随后由原后端capture保存6条来源；移除前序文件，再为每次对照新建独立会话与work。
- 3个自定义任务×无记忆/相关记忆/无关记忆×2次重复，共18个后续槽位，轮换执行次序。相同输入、模型、工具和单轮上限（8模型调用、24工具调用、180秒）；批次硬上限192请求/1800秒，无自动换模型或重试。计划、题目和源码哈希在请求前冻结。
- 对照在Runtime入口控制单条冻结来源；自然词项检索另做诊断。前序捕获复用ChatManager存储，但实模调用直接走Runtime及专用评测配置，**不是日常调度器/网页入口的部署验收**。相关/无关来源未匹配字符或token长度，不能据调用次数推断提速或省钱。

| 任务（每臂2次） | 无记忆 | 相关记忆 | 无关记忆 | 解释 |
|---|---:|---:|---:|---|
| 找回仅在历史来源中的事故信息 | 0/2 | 2/2 | 0/2 | 相关臂实读来源并给出正确来源轮次；其他4次均保留null，没有编造。此项刻意测试历史信息可得性。 |
| 读取当前服务配置 | 2/2 | 2/2 | 2/2 | 都实读当前值；相关臂未读旧来源，**不能声称先读旧值再完成纠正**。 |
| CSV分组、金额及零值处理 | 2/2 | 2/2 | 2/2 | 独立检查真实JSON文件及两份输入读取；没有检出这类文件任务的成功率收益。 |

18次均有可读产物和当前文件实读收据。另观察到1次工具参数错误：模型把read_file.max_lines设为200，收到maximum=80后自行改为80、成功读取并生成正确文件，没有首次失败即停止；这只是单次参数纠错证据，见`observed-tool-repair.json`。共83次请求（前序12、后续71），接口失败0；输入589,913、输出10,245 tokens。单价未独立核验，不虚构实际账单。总分相关6/6、无/无关各4/6，**差异全部来自历史专属信息，不等于通用能力提高**。

### 已定位的链路缺口与下一步

自然检索3/3把相关条目排在第一，但3/3也选入无关植物记录；候选条目精确率仅3/6。这些共享项包括`workspace`、“读取”、“内容”和`null`，具体交集见`retrieval-overlap.json`。当前“有任何词项重合就入选”的条件过宽。

下一轮优先用这批明确负例验证**业务词项相关性及无关项抑制**，保留跨项目隔离和历史缺失时不编造；增加中文改写、多条干扰及实际读到过期来源的用例，再决定调整检索。先不加向量库、模型归并或自动Skill/RSI，不在本轮中途改规则重算成绩。

### 验证与证据

- 11项新离线检查通过：落盘/读取收据、类型与当前值、真实来源轮次、实际Runtime捕获/跨会话读回、无记忆隔离、批次限额。原micro10/10；固定源码全量**1714/1714**通过（失败/错误/跳过均0）：旧1651项全部保留，另含启动本轮前就已存在的52项评测正则化测试及本轮新增11项；不把其他开发线52项算成本轮实现。JUnit对照及汇总见`verification.json`、`full.xml`。
- 二次离线核验18个落盘文件/配对收据、来源不泄漏到对照臂、6条捕获记录和全部请求模型ID；旧轮170个冻结文件全部未变，本轮冻结源码无漂移。
- 证据目录：`tmp/project-memory-live-20261115/`，入口`plan.json`、`report.json`、`verification.json`、`ledger.json`及`retrieval-diagnostic.json`。复跑须指定新的输出目录：`.eval-venv/Scripts/python.exe -X utf8 -m eval.run_project_memory --out tmp/<新目录>`。
- 日常默认仍关闭；没有8765重载、前端入口、新浏览器交互或日常部署验证。旧策略记忆`NO_DETECTED_EFFECT`、阶段4`NO_CANDIDATE_ADVANCED`不变。

## 2026-11-14 项目任务经验记忆第一轮（默认关闭；未部署）

本轮按用户“直接开始做”实现已调研机制的最小子集，不公开发布仓库，不改变日常8765、私有配置或既有策略实验结论。代码参考关系和论文入口见[第一轮调研](D:/AgentHarnessRuntime/docs/项目记忆第一轮调研参考.md)。

### 当前链路与边界

- 新增 `project_memory.py`，沿用会话SQLite的独立记录/不可变来源表，**不写user_memories或strategy_memory**。`ChatManager(..., project_memory_enabled=True)`是宿主门；任务还须显式`options.project_memory=true`并绑定工作区。原默认不建新表、不注入索引，也不回扫旧聊天。
- 任务结束后，从该轮实际配对工具收据保留最近错误/成功各最多3条，绑定来源轮次、源内容SHA、状态和修订；助手结论单独标为未验证声明。程序结束状态不是业务验收。摘录不是完整轨迹：第一轮不自动展开已归档/压缩的早期收据，缺少摘录不能解释为没有发生。无额外模型提取/反思调用，目录按检索动态生成，**未实现Codex完整两阶段模型归并**。
- 同项目词项相关检索至多3条，冻结快照≤20,000字符；只将短索引送入工作约定。需要时通过既有`read_file`分页读取`artifacts/project-memory/<id>.json`的冻结记录，返回真实读取行与全文SHA；不开放任意会话轨迹、原项目写入或新执行权限。
- 支持revision-CAS批注纠正及撤销；撤销影响后续选择，**不会擦除旧冻结任务、不可变来源或备份**。同一轮恢复更新来源版本但不自动复活撤销条目。恢复继续旧快照，避免中途换记忆。首轮容量为每项目300条，暂不自动淘汰。
- 经验存储失败保留任务原结果并生成可见错误收据，可显式重试。常见凭据样式整段省略；这是有界模式检查，不是任意编码秘密的完备检测。
- 实验API：`GET /api/project-memory?workspace_id=...`、`GET/POST /api/project-memory/{id}`（POST只接受revision/status/note）、`POST /api/turns/{id}/project-memory/capture`（只能重试原已选择轮次）。未提供前端勾选/管理面板或CLI启用旗标；日常网页不自动使用此能力。

### 验证与待办

- 新增35项专项通过；覆盖跨会话/项目隔离、关闭不记录、来源/快照篡改、助手声明不升级、凭据JSON键、读时分页/权限、批注/撤销/恢复、幂等与存储失败可见、HTTP管理及实际Runtime脚本链路。相关旧链路此前专项140/140通过（随后新增3项已纳入本轮全量）。
- 固定6个合成来源案例×无记忆/相关/等字符长度无关记忆，共18个槽位机制检查通过。指标仅是**指定来源标记能否从冻结记录找回**，不是模型回答正确率/任务成功率，也不是公开榜单成绩。无关与相关仅匹配字符长度，不冒称token一致。运行器：`eval/micro/run_project_memory.py`。
- 原离线micro10/10；旧黄金请求按原夹具日期在测试进程内冻结时间，11/11逐字节一致，不修改产品时钟/夹具。冻结全量 **1651/1651** 通过（既有1616项全部保留＋新增35项；失败/错误/跳过均0），源码/测试/eval及静态资源无漂移。汇总与补丁：`tmp/project-memory-round1-20261114/verification.json`、`implementation.patch`。
- 首次全量准备错误地选了无Harbor的.venv且未开UTF-8，定点确认旧用例因缺依赖/GBK解码失败后停止，原日志保留；不改代码/测试掩盖，改用既有.eval-venv与`-X utf8`重跑。全部证据：`tmp/project-memory-round1-20261114/`。
- **实模质量/增益 NOT_RUN、浏览器新交互 NOT_RUN、部署 NOT_RUN**。下一步先做少量真实跨会话任务的无/相关/无关对照，确认提取/召回/阅读哪环有收益或缺口，再决定模型归并、中文检索增强或前端入口；不直接开启大型向量库/自动Skills/RSI。

## 2026-11-13 轮后定点修复：legacy + tail 真实提醒注入

用户本轮明确授权修复已确认配置组合缺口；与已结束阶段4分离，不变更其原候选、分数、结论或源代码冻结包。tail提醒不再依赖append_only布局，legacy请求局部注释保留，提醒在上下文预算检查前入列；默认无规则策略、legacy+system及append_only+tail原语义不变。证据与补丁：`tmp/tail-layout-repair-20261113`。

新增6项离线测试直接断言provider请求与归档、触发边界、system不变、工具配对、元信息保留及上下文超限。修复前稳定复现2失败/4通过；修复后相关专项173/173、冻结整仓1616/1616、离线micro10/10；测试进程按原夹具日期冻结的黄金请求11/11逐字节一致。另用原缺口同型legacy+tail、0.6阈值、32调用上限确认第19个请求开始真实收到提醒。无实模请求、未部署、不操作8765；修复后模型收益未知，不补跑旧批次。历史复盘核验仍对原源码ZIP及5642原文件验真，当前源码另锁。评测机制说明及原审计见 `docs/评测失败案例与读轨迹方法.md` 第6、9节。

## 2026-11-13 阶段4：离线策略优化一轮完成（NO_CANDIDATE_ADVANCED；不采纳）

当前交接：`tmp/policy-optimize-stage4-20261113/handoff.md`；结构化核验`final-verification.json`、`live-verification.json`、`round-completion.json`。**O1–O12 PASS（E2）；O13完成（E3，未检出可晋级候选）；O14 NOT_RUN（未触发）。** 默认关闭、未部署、未操作8765。

- 同一轮完成：1次真实提案给出3合格模型候选，加人工completion-v1-tail；screen40原项全有效，2模型晋级开发全量；dev_full24原项+6合资格替补，合计全轮64原定槽/70次尝试，最终62有效/2接口无效。不补阶段1/2/3，不增加模型/预算，不重放已完成原项。
- screen通过：基线4/8、model-1 4/8、model-2 4/8、model-3 2/8、人工tail1/8。合并8道开发题各2次后，基线原始7/16（有效15），model-1原始8/16（有效16），model-2原始7/16（有效15）。两个候选各15/16有效配对，配对内均为基线7/15、候选7/15，净差0。
- model-1表面多的1次PASS发生在基线接口无效的配对，不能计作效果。两个候选均regex-log从基线2/2跌至0/2、sqlite从0/2升至2/2；不满足净增至少2，且触发单题全过→全错淘汰门。自动结论均DEV_ELIMINATED，整轮NO_CANDIDATE_ADVANCED；成本口径独立仍COST_REVIEW_REQUIRED，未改aggregate或任何阈值。
- 中转故障曾暂停，用户“中转恢复，继续”后新预检10/10通过，仅补未开始4项和6合资格替补。原失败完整保留，每槽最多1替补、dev_full全批6/24达上限；2个原prove-plus-comm接口失败槽未再补，分母不缩。原paused结果由保留收据与原调度逐字节重建，SHA精确等于原注册哈希，标注reconstructed，不冒称原始快照。
- 验证使用0、封存批准0/实跑0、离线指针移动0；无合格候选所以按预设规则不动用验证/封存。Docker修复后的noop/评分器就绪开发8、验证6、封存6不是held-out实模成绩；未读其正文/轨迹。官方Key未用/未存，端点仍原中转。
- 1746次请求（预检40、提案1、worker1705）；费用保守上界USD 1.0156400280，非账单。160成本未知：132条已知总token缺缓存拆分取峰价上界、28条无响应保留全预留，未知不记0；上限USD10、近9止损。返回模型始终deepseek-v4.1-flash/off，32 calls/600s，价格官方Flash×0.1按用户确认冻结，plan SHA `1702a1b70df8a40e50b1462b8f3bb4cd0dcdbbf34aee13e521e9d3d3dd628771`。
- 确定性新增55、跨阶段157/157、整仓1610/1610（fail/error/skip0，762.171s）、micro10/10、同夹具日期黄金11/11；另续跑helper隔离检查6/6，不计入1610。真实日期黄金首失败和中止v2等证据保留。实跑198源码文件无外部漂移、8道开发题/镜像锁与3个历史/最终结果版本复核通过，6个候选目录补齐实验/试次索引；用户记忆WAL-aware只读0行不变。
- 当前版`completed-source-lock.json`/`source-completed.zip`；实跑冻结版`execution-source-lock.json`/`source-current.zip`，第一次暂停文档版`delivery-source-lock.json`/`source-delivery.zip`全部保留，仅2份授权状态文档不同，代码及旧hash不变。`initial-e2-stop/`和`provider-pause-1/`保留历史交接，不能把旧BLOCKED/PAUSED当当前状态。
- 本轮已结束，没有续跑或自动调参；旧续跑helper会拒绝重放终结轮次。没有部署、用户记忆写入、源码自修改、官方Key切换或8765操作。

### 阶段3复核限定（只复核，不修代码、不重跑）

五题检索分均0、16/28 general，退回同两条不相关经验，不构成相关经验迁移实验。5次prefix_break均末次failure_diagnosis取消tools（none4/memory1/placebo0），无证据归因记忆注入；自行结束8次全过、预算停止22次仅2过。step0-audit已在提案前纳入冻结开发输入。

## 2026-11-12 阶段3：策略经验记忆（M13 NO_DETECTED_EFFECT；默认关闭、未部署）

唯一工程 `D:/AgentHarnessRuntime`，不是Git仓库。当前交接：`tmp/strategy-memory-stage3-20261112/handoff.md`；当前续跑证据与最终核验：`tmp/strategy-memory-stage3-20261112/live-v3/`。父目录首轮BLOCKED文件、live-v1的403及live-v2的中断证据全部保留，不能把其中的“本轮0付费请求”当成阶段3总量。

### 当前结果

- **M1–M12通过（E2）；M13 NO_DETECTED_EFFECT（已完成实模对照，E3）；默认关闭、未部署。** 官方noop/评分器就绪5题，按原开发集顺序选择regex-log、cobol-modernization、polyglot-c-py、sqlite-db-truncate、git-leak-recovery；目标6题/36次，按原协议允许的最低4题规则实际5题/30次，3条件各2重复，最多2容器。torch-pipeline-parallelism虽有镜像，但现有离线缓存缺torch==2.7.0，0测试启动，未混入对照；不改官方评分器或安装不同评分依赖绕过。
- 完成30个原定对照，合计尝试32，替补2，有效配对10/10；最终槽位通过（含合规替补，分母包含无效槽位）：none 3/10（本臂有效10/10）、memory 3/10（本臂有效10/10）、placebo 4/10（本臂有效10/10）。冻结分析仅用三臂齐全的有效配对：none 3/10、memory 3/10、placebo 4/10。预先冻结规则输出 **NO_DETECTED_EFFECT**；不是事后调整阈值，也不据此声称统计显著或稳定收益。

| 测试题 | 无记忆 | 有记忆 | 安慰剂 |
|---|---:|---:|---:|
| regex-log | 1/2 | 1/2 | 1/2 |
| cobol-modernization | 0/2 | 0/2 | 0/2 |
| polyglot-c-py | 0/2 | 0/2 | 0/2 |
| sqlite-db-truncate | 0/2 | 0/2 | 1/2 |
| git-leak-recovery | 2/2 | 2/2 | 2/2 |

### 机制、冻结与真实提炼

- 独立显式SQLite策略库；官方开发集结果/manifest及旧来源锁校验，先拒验证/封存后读；失败仅pitfall/hypothesis；词面去重、证据合并、CAS、退役/墓碑、配对幂等反馈及2不同开发题晋升仍在。用户记忆只从明确表达/手工编辑写入的规则未变，没有从反思写入用户表。
- PolicyBundle schema3默认关闭，k<=2/整块<=1200字符，固定首条用户正文尾部、非系统指令；提交冻结active条目/文本/块，恢复不换；ChatManager和图模式拒绝启用。schema1/2旧哈希与旧wire不改。T结果没有回流本批快照，也没有自动反馈、晋升、策略包改写或发布。
- 初步索引30条历史实模来源；离线完整性复核排除1条缺effective-first-request.json的旧轨迹，剩余29条仍覆盖全部5道L题，未新跑L题。真实反思28 STORED、1 DISCARDED；续接复用已完成13条，无重复付费。快照 **92866e95b8728a72b1db317ae03ab97f83b3ab6d5edaf470ec43c992dcab101c**，实际28条（pitfall14、hypothesis3、observation11），validated_strategy 0。反思只用bounded diagnostic_input/最多24事件及程序reward/category，未向模型开放评分器/参考答案。
- 原plan SHA `f4f0f8a695ea95ffec499a3c373a46dada529a5b2f77cb841e6c3a9ffa8171fd` 和价格SHA `5b48559641c09f51b5f50a13d7b939fe943ad246ae27b0ea7fdd48fe478c1a07` 未改。实现前errata仍按两轮均值计“净2任务当量”（净4次通过），非best-of。T首请求前冻结snapshot、injections/placebo、源/题/评分器/镜像及30项顺序；execution code-lock SHA `42216638ed76e864f5c2dad18e2294f1c897708cd4b55195f0c34498e5cf70a1`，190文件无外部漂移，源码ZIP可恢复。
- 实际28条对59个开发集tests/solution文件做80字符长片段和禁用题ID程序检查，0命中；这是字面检查，不是完整语义泄漏/投毒防护。真实试次manifest和首请求注入匹配，Harbor ATIF CLI 32份通过；没有验证/封存正文或轨迹输入。

### 验证与失效记录

- 最新专项 **57/57**；整仓 **1555/1555**，失败/错误/跳过均0，XML时长937.034秒；黄金 **11/11字节一致**；离线micro **10/10**。原编排45/协调23保持，生产user_memories WAL-aware只读前后0行、内容哈希不变。未部署、未操作8765、未改生产配置/执行权限/前端；不补跑阶段1 S7、阶段2 G14。
- registry原阻塞的直接原因已由侧边栏实测确认：Docker命令进程未使用现有代理，显式进程级代理恢复；不是已确认的C盘空间不足根因。6镜像ID复核，5题真正就绪；不迁盘、删既有镜像、改全局设置或重启Docker。
- live-v1最小预检10/10成功，首条真实反思403即停。用户确认余额不足并充值；live-v2重新预检成功、13条入库后因1条历史轨迹材料缺失中断。缺失轨迹未编造补齐；live-v3只按材料完整性排除并显式复用13条，补完余下16条后才冻结T。
- 评分器错误/替补：git-leak-recovery-memory-r1: VerifierTimeoutError；git-leak-recovery-placebo-r1: VerifierTimeoutError。异常原尝试保留，每个合资格原槽最多替补1次；替补仍无官方评分则保留无效，不算任务失败或成功。缺verifier输出时不推定底层原因。
- 补齐评测入口的缓存verifier env、每试次准备日志及跨阶段returned_model强制一致；当前返回固定deepseek-v4.1-flash。中转少量回复只给总token、不含缓存拆分；已知总量按较大输入峰价+输出峰价计保守上界，actual estimate仍unknown。完全未知/不一致/换模型则保留整份1M请求预留，之前34份预留原样继承。该会计澄清在任何T结果前冻结，不改价格/费用上限/效果阈值。
- 第0步归档探针只证明16MiB机制可复现；阶段2历史5次internal_error没有traceback，根因仍未确认。本批停止原因/异常另保留在各试次，不反推历史。

### 用量与费用

- none: prefix_break 4（未知0），已知输入2856224/输出83733token，未知输入0/输出0条；memory: prefix_break 1（未知0），已知输入3036348/输出72409token，未知输入2/输出2条；placebo: prefix_break 0（未知0），已知输入2762312/输出65310token，未知输入1/输出1条。用量表仅汇总落盘记录；Runtime计数比用量记录多0次，这些未落盘调用不当作免费或零token，费用账本仍保留预留。
- 全阶段累计请求尝试 **871**（含预检、反思、旧403及全部T尝试）；有用量响应867，失败/无用量4。已知输入8805935、输出224483token；可完整按峰价估算780条，估算未知91条。实际账单 **unknown**；累计预算保守上界 **1.16205359 USD**，不是实际扣费，未触及10USD上限或接近9USD止损。
- 继续使用用户授权中转、用户确定的对应官方Flash价格×0.1；美元/百万token：谷时命中0.0003/未命中0.015/输出0.06，峰时0.0006/0.03/0.12。用户约0.58的日花费币种未指定，不倒算本批账单。

阶段3以本段及live-v3最终核验为当前状态。结论仅覆盖这5题、两次重复及这28条冻结条目；不推广成一般记忆收益。阶段4仍须用户另行授权，不部署、不改变日常默认。

## 2026-11-12 阶段2：编排主干（G1–G13通过；G14 INCONCLUSIVE；默认关闭、未部署）

唯一工程目录 `D:/AgentHarnessRuntime`，无Git操作。一次Planner请求（仅声明的接口不可用策略允许受限重试）→程序校验→N个只读独立Worker→原父Runtime/Lead单写汇合。schema1声明/哈希保持兼容；schema2冻结编排参数。原同会话串行SQL、生产配置、执行权限与8765均未改；未运行GAIA/验证/封存或阶段1策略补跑。

### 冻结验收与当前结果

- 第0步：阶段1三包重算ID原值不变，原format1 checkpoint可构造并拒换包；保留原源码迁移保护。medium仅保留历史声明可解析性，ModelConfig不支持的档位在路由解析明确拒绝。
- 最终整仓 **1498/1498**（失败/错误/跳过均0），含编排专项45、原协调用例23；黄金 **11/11** 字节一致；离线micro **10/10**；Harbor CLI父内嵌+2子轨迹 **3/3**；前端构建通过；冻结源码/测试/UI等176文件前后无漂移。
- 真实进程死亡覆盖Planner、预留、节点运行、模型在途、节点完成未结算、Lead汇合六阶段；已完成节点调用计数不变。随机宽度/结局、期限、取消隔离、每字段预算、缺失usage、幂等结算、陈旧/迟到丢弃、写隔离、伪引句与全局节点上界均有程序证据。测试替身不算实模。
- 评测有效性规则与plan SHA在实模前冻结；实模数据/答案评分器/两包/交替顺序另冻。合成4题是**项目工程专项，不是公开基准**；评分器和答案未进入任何Agent上下文。

G14=INCONCLUSIVE；有效配对 4/8；预检10请求、失败0；原试次16，重排3。

| 臂 | 原试次程序通过 | 有效配对程序通过 | 有效配对试次 | 有效配对墙钟p50(s) | 全部尝试模型调用 | prefix_break |
|---|---:|---:|---:|---:|---:|---:|
| single | 0/8 | 0 | 4 | 158.18 | 179 | 5 |
| graph | 0/8 | 0 | 4 | 206.85 | 187 | 5 |

- single：数字错误 0; unknown=8 trials；未验证引用 0; unknown=8 trials；input/output/cache_hit/cache_miss={"input": {"known": 2040952, "unknown_records": 4}, "output": {"known": 24028, "unknown_records": 4}, "cache_hit": {"known": 1087485, "unknown_records": 11}, "cache_miss": {"known": 934662, "unknown_records": 11}}；估算费用 unknown。
- graph：数字错误 0; unknown=8 trials；未验证引用 0; unknown=8 trials；input/output/cache_hit/cache_miss={"input": {"known": 1968909, "unknown_records": 6}, "output": {"known": 29990, "unknown_records": 6}, "cache_hit": {"known": 1053435, "unknown_records": 19}, "cache_miss": {"known": 900028, "unknown_records": 19}}；估算费用 unknown。

搜索前缀观察：0个节点广告了搜索，0个实际调用搜索；这些节点prefix_break=0，首失配位置=[]。仅观察，未修前缀；未实际搜索时不视作检验了‘聊天加搜索改写系统消息’推断。

### 保留的失败/中止证据

首个GBK默认编码测试失败后仅用测试进程UTF-8复验；早期两项断言不符真实嵌套JSON/批次拒绝语义已校正并留原日志。regression-v1在审阅发现Planner fail语义及超时收据需校正时主动中止，不算整仓通过。G14 v1包装器误用日常ModelConfig端点白名单，在0请求时停止；复用阶段1专用RelayConfig加载路径，原端点/模型/凭据不变，v1原结果及诊断保留。G14所有失败/预算停止/无效原试次、重排关系均保留；没有best-of、加预算或换模型。

### 已知边界与交接

- 成本表未确认，估算成本 unknown；阶段3之前需确认该中转价格表或由用户明确改用官方端点。本轮没有换端点、模型、额度，也没有运行阶段1 completion比较。
- 图默认关闭，没有部署/重载8765；当前证据不是E4日常使用。前端构建和后端节点列表有程序证据，未声称本轮做了浏览器视觉验收。
- 是一层独立只读扇出与单Lead写者，不是通用多智能体系统、完整事件溯源或任意状态恢复。旧源码checkpoint只验证可解析/拒换bundle，源码变化仍禁止自动迁移。
- 秒数是受控截止与保守预留记账，不是操作系统硬实时保证；未知中断按完整节点时间切片计，runtime_elapsed_estimate_seconds单列，已知超片不静默裁平。
- 本批两臂都没有程序评分通过，不能把更快失败解读成质量提升；若冻结判定给出USEFUL_FOR_FANOUT，也只按用户预先定义的门机械记枚举，不推广。
- single实际停止原因分布：{"authorization": 2, "connection": 1, "context_budget": 1, "internal_error": 3, "tool_path_denied": 1}；归档/压缩事件计数291。internal_error仅记录了停止原因，本轮未据此改冻结源码或编造根因。
- graph实际停止原因分布：{"authorization": 1, "connection": 2, "context_budget": 1, "internal_error": 2, "model_call_budget": 1, "planner_unavailable": 1}；归档/压缩事件计数284。internal_error仅记录了停止原因，本轮未据此改冻结源码或编造根因。
- 实模10次graph尝试（含重排）节点数均为0：8次Planner计划未通过校验回退，2次Planner接口失败；并行Worker/Lead汇合只有E2确定性证据，尚无成功实模扇出。
- 冻结评测包装器漏将authorization归为PROVIDER_ERROR，离线逐事件审计更正7次分类；原始result/rows保留不改。按原冻结规则，最终有效配对4/8、INCONCLUSIVE；不采用原result.json的USEFUL_FOR_FANOUT中间统计。没有改任务/材料/答案评分器/bundle/调度/源码，也没有增加模型请求。

唯一证据目录 `tmp/orchestration-stage2-20261112`；最终交接 `handoff.md`，独立验证 `final-verification.json`、整仓 `regression-v2.log/xml`、冻结源锁 `verification-source-lock-v2.json`、可恢复源码 `source-current.zip`、实模原始 `live-g14-v2/result.json/rows.json/freeze.json` 与最终有效性更正 `g14-validity-audit.json`。阶段3/4仍需另行授权。

## 2026-11-12 阶段1：可归因底座（S1–S6通过；S7已实跑，比较INCONCLUSIVE）

范围：PolicyBundle / ModelRoute / UsageRecord / RunManifest、前缀审计和 ATIF-v1.8；不做多Worker、经验记忆、自动策略提案，不操作8765，不扩执行权限，不改官方任务／评分器／split。

### S1 第0步（零模型调用，完成）

输入：`tmp/eval-validation-20261111/prepared-run`中24个已存在trial，仅结构性请求／usage／事件；不输出验证题正文。逐请求证据：`tmp/attribution-stage1-20261112/step0-prefix.json`（首失配为0基消息索引，消息及UTF-8规范JSON字节公共前缀比例，以前一请求为分母；不是tokenizer或服务端缓存因果证明）。

- baseline：309请求／297相邻对，296前缀扩展、1独立失败诊断切换；平均99.6633%。completion-v1：300请求／288相邻对，200前缀扩展、80阶段提醒改写消息0、8诊断切换；平均69.4444%。工具列表分别变化1／8次，均为无工具诊断。
- 推断1“limit_reason每次改写系统消息”在本批普通工作请求中被否定；推断2变化数字的completion系统提醒由80对观测支持；推断3压缩账本每次重算的实际影响为BLOCKED：本批compacted事件0，不能凭源码当实跑结论。优先处理已观测阶段提醒／诊断布局；压缩缓存优化降为次要，只保留显式事件契约。
- 已知输入5,349,128／4,584,206；已报告缓存5,100,544／2,105,728，与report.md恢复后数字一致。baseline原validation-result.json缓存4,702,080是旧聚合值，保留不改。baseline1次usage全缺，缓存字段未知4／58次，其中已知输入6,538／1,179,501；未知不能记0。已知cache_miss下界242,046／1,298,977；旧报告248,584／2,478,478把未知缓存当0，是现有已知输入下的未缓存上界，不是完整费用。存在字段的usage分区对账差异0。

- 补充精确UTF-8消息流字节计算（含首个失配消息内部仍相同的字节，不含JSON数组结束符，原完整消息口径不变）：按相邻请求均值，baseline 99.6634%、候选 70.0228%；按前一请求字节数加权分别99.1880%/47.1117%。方法见step0-prefix.json的partial_byte_method，仍不等于tokenizer或服务端缓存精确命中。

### 已实现的契约与入口

- `src/agentharness/policy_bundle.py`：不可变声明式PolicyBundle（内容SHA256、parent_id、提示片段、StageRule、上下文设置、legacy/append_only、角色ModelRoute）。ModelRoute冻结profile/model/思考档/限额/pause|retry_n|fail，不自动换模型；显式provider必须匹配路由。角色重试仍受原总预算和安全批次边界约束，不在主请求进行中改写其恢复保留量。
- `runtime.py`：`budget_reason`纯预算判定、`assemble_request`请求组装、`limit_reason`按bundle驱动阶段规则；`CompletionRuntime`子类已移除。legacy-v0默认不加提示；completion-v1保留旧系统提醒；completion-v1-tail追加尾部提醒。尾部诊断沿用稳定工具列表但不执行任何返回工具调用，权限不扩。
- 检查点format仍为1：保存bundle完整声明及哈希、路由、价格表和manifest；恢复不能替换bundle，缺bundle的旧检查点解释为legacy-v0，源码版本保护不绕过。前缀状态只保存请求归档路径+SHA256，不把request-local能力提示塞入旧式checkpoint；append_only另存投影连续性。
- `usage.py`：UsageRecord同时支持OpenAI/DeepSeek缓存字段，未知None；保存requested/returned、输入/缓存命中/未缓存/输出/推理、秒数、raw_usage、价格表ID/估算USD/异常。兼容旧`usage`字段；聚合保留已知下界和未知数量。无确认价格表不推测账单。
- `attribution.py` / `context.AppendOnlyContext`：按角色记录相邻请求前缀、工具字节hash、首失配位置；显式压缩单列prefix_compression。压缩不能掩盖系统消息变化或工具变化。仅实际压缩时重建投影，不对每次请求重新回算旧账本。
- RunManifest冻结源码快照hash、bundle_id、解析路由、dataset revision/split、镜像摘要、评分器版本及唯一trial路径索引；评测脚本固定源码/配置/清单/镜像，不读验证/封存正文。
- `trajectory.py`在每次Runtime结束写ATIF-v1.8；桥接通过本机Harbor模型校验再发布agent/trajectory.json。私有字段均在extra.agentharness，附完整usage、请求引用、prefix事件和manifest；官方验收结果仍独立。
- `validate_completion.aggregate(plan, rows, candidate=None, baseline='baseline')`支持任意候选，多个候选分别配对；决策枚举保留。成本门用估算成本比例，unknown进入COST_REVIEW_REQUIRED（存在收益时），未缓存输入比例只作补充。

### 本次验证状态（最终）

| 验收 | 当前证据／状态 |
|---|---|
| S1 | COMPLETE：24trial/609请求、0模型调用，第0步三条推断及unknown见上。 |
| S2 | PASS：改前micro10例全通过，其中4例9请求，另Harbor scripted2请求；黄金11/11组装请求体逐字节相同，v2已复验11/11相同。HTTP timeout不是请求JSON；未产生实模成本。 |
| S3/S4 | 专项已通过：155项含原评审/观察回归；新增覆盖三种usage、不可变bundle、恢复拒绝换包、声明压缩、阶段tail和ATIF，v2整仓已覆盖通过。 |
| S5 | 真Docker noop0/scripted1，Runtime与Harbor两级ATIF均通过CLI校验；v2末次复验4份轨迹CLI退出均为0，s5-v2.json已归档。 |
| S6 | PASS：本次v2整仓1453/1453，失败/错误/跳过均0；micro10/10，0模型调用；源码/冻结副本/可恢复ZIP各170文件无漂移，`s6-verification.json`。 |
| S7 | 18/18实跑完成；333模型/337工具，32调用上限遵守；官方通过2/6、3/6、2/6；prefix_break 0/26/0。含5接口错+1环境错，每候选仅3/6有效配对，效果比较INCONCLUSIVE，费用unknown。 |

失败/中止证据保留：首次整仓1448 passed/2 failed（一项运行中源码变化触发恢复保护，一项checkpoint误含request-local提示，已修复且未削弱断言）；中途修复组合64 passed/1 source-drift failure保留。首个“final”回归因v2修复而中止，不算S6。v1实模批次在任何付费调用前设置防重启哨兵并中止：发现“压缩标记可能掩盖系统变化”的审计漏洞，修复后另冻v2；旧批次仅noop评分就绪，不混入实模分母。

验证输入/预期/失败标准已在执行前说明：正常与异常链、预算不扩、真实Docker noop0/scripted1、Harbor校验、全仓/micro及源码前后无漂移；S7任何凭据/环境/镜像缺失都单列BLOCKED/NOT_RUN，不用替身抵分。未操作8765；未改官方题/评分器/split/生产配置/执行授权。

交付末次零模型成本复核已通过：333调用、18份manifest、315对前缀及36份实模ATIF重新核验，源码/冻结副本/ZIP各170文件无漂移。初次默认GBK导致Harbor读取UTF-8失败，记录保留于`final-recheck-encoding.json`；仅当前校验进程启用UTF-8后通过，源码/轨迹/校验器/系统配置未改。

### S7 最终实模结果：18次执行完成，效果比较 INCONCLUSIVE

全部18次按冻结v2与六种预定顺序完成；每次最多32模型调用，总模型请求333、工具337，没有超预算。requested_model均为deepseek-v4.1-flash／off，327次返回同名模型，6次returned_model未知。不是换模型或脚本替代结果。

| 配置 | 官方通过/全部 | 正常能力试次 | 模型请求 | prefix_break | 已知未缓存输入下界 | cache未知调用 | 估算费用 |
|---|---:|---:|---:|---:|---:|---:|---|
| baseline | 2/6 | 5 | 133 | 0 | ≥46,382 | 2 | unknown |
| completion-v1 | 3/6 | 4 | 100 | 26 | ≥112,205 | 21 | unknown |
| completion-v1-tail | 2/6 | 3 | 100 | 0 | ≥36,282 | 5 | unknown |

完整分母中：7 PASS、5 AGENT_FAIL、5 PROVIDER_ERROR（http_error）、1 ENV_OR_GRADER_ERROR（tool_isolation_unavailable）。17次有官方reward，官方实际执行79项测试；其中5次接口错误不算正常能力试次，剩12次可按正常能力结果解读。每个候选对baseline仅3/6对有效，因此两者门函数都为INCONCLUSIVE，不推广或改日常默认。模型完成/停止与独立reward逐次分开保留。

prefix_break为0/26/0：completion-v1的26次均在消息0，23次系统消息变化、1次工作请求工具集合变化、2次独立诊断撤下工具；其余两版无break。tail的94对相邻请求均为扩展；三版本批实际压缩事件均0，不拿合成压缩测试冒充实模压缩收益。

未缓存输入总量因usage/cache缺失保持unknown，上表是逐调用全量已知下界：分别另有1290/279327/1274个已知input token的缓存字段未知；还有1/1/4次input本身未知。价格表未知，估算成本比例与完整未缓存输入比例均unknown，不能用下界比例宣称省钱。门函数profile的known_*仅汇总全量已知的trial；本表独立汇总所有逐call已知量（包括部分未知trial），以final-verification.json为细账口径。

逐题原始官方通过数（仍保留全部2次分母，不混淆接口/环境错误）：

| 开发题 | baseline | completion-v1 | completion-v1-tail |
|---|---:|---:|---:|
| prove-plus-comm | 1/2 | 2/2 | 1/2 |
| merge-diff-arc-agi-task | 1/2 | 1/2 | 1/2 |
| large-scale-text-editing | 0/2 | 0/2 | 0/2 |

末次独立核对：18个唯一RunManifest，源码快照ID一致，三份bundle与全部trial逐一匹配；源码/冻结副本/ZIP各170文件无漂移，数据revision/split/镜像/官方任务与评分器hash一致。18次内外ATIF共36份全部通过已安装Harbor CLI校验，另有S5 smoke4份；822个本批文本产物精确Key扫描0命中。不读取或输出原始网络错误响应。

证据：`tmp/attribution-stage1-20261112/final-verification.json`、`live-development-v2/validation-result.json`、`s6-verification.json`；最终交接`handoff.md`。源锁`execution-source-lock-v2.json`，可恢复快照`execution-source-v2.zip`。8765、生产配置、执行权限、官方题/评分器/split均未改动。

## 前序方案核查（历史，非本阶段实现状态）

AgentHarness 前沿架构演进计划（2026-11-12）

  本轮只做了只读核查和联网研究：没有修改任何文件、没有运行测试或评测、没有操作 8765，也没有读取任何 config.local*.json。

  1. 核心结论

  **推荐主干：保留现有 Runtime 作为 Worker
  内核，在其上加一层程序化编排，并把"策略"从代码里抽成可版本化的策略包。**不替换主循环，不引入外部 Agent 框架。

  ┌──────────────┬────────────┬─────────────────────────────────────────────────────────────────────────────────────┐
  │     路线     │    判断    │                                        理由                                         │
  ├──────────────┼────────────┼─────────────────────────────────────────────────────────────────────────────────────┤
  │ 1. 现有      │ 采用（加编 │ 核查到的六处缺口都不在循环结构上：无任务内拆分、策略靠子类重写、无角色模型路由、无  │
  │ Runtime      │ 排层）     │ 经验记忆、无改进闭环、轨迹与成本不可归因。                                          │
  │ 上演进       │            │                                                                                     │
  ├──────────────┼────────────┼─────────────────────────────────────────────────────────────────────────────────────┤
  │ 2.           │ 不采用     │ 检查点、写前意图、收据、预算账本都绑定在 Runtime 上。重写要重新挣回全部 E2/E3       │
  │ 替换编排主干 │            │ 证据，却不解决上述缺口。                                                            │
  ├──────────────┼────────────┼─────────────────────────────────────────────────────────────────────────────────────┤
  │ 3. 外部框架  │ 仅评测侧继 │ 我本轮没有对 LangGraph、各家 Agent SDK 做源码级核查，这个否定来自适配性推理而非实测 │
  │ 作部分基础   │ 续用       │ 。项目的差异化价值是收据、幂等和预算续接，套进别人的检查点抽象等于重做一遍。        │
  │              │ Harbor     │                                                                                     │
  └──────────────┴────────────┴─────────────────────────────────────────────────────────────────────────────────────┘

  三个支撑判断：

  - **多 Worker 是按规则启用的例外。**Scaling Agent Systems 的受控实验里，顺序推理任务的所有多智能体变体退化
    39%–70%，可并行任务集中式编排 +80.8%。终端题保持单 Worker，只有只读、弱耦合的扇出任务才拆。
  - **自我改进本轮定位为"离线策略优化"，不是递归自修改。**优化对象只有策略包，评测协议和晋级规则对被优化对象不可写。
  - **先做可归因，再做前沿。**按 DeepSeek 官方非高峰价对你 11-11 的验证用量做假设估算，baseline 约 $0.10，completion-v1
    约 $0.43，约 4.2 倍；而现有门槛看的调用比例是 0.971。实际走的是中转、账单未知，这只说明"调用数和输出
    token"这个成本代理会漏掉缓存失配。

  2. 真实现状

  已具备（有代码，文档登记 E2/E3）

  - 单类有界循环、写前意图与收据、文件化检查点（format 1）、预算暂停与追加、修复账本。
  - 控制面与执行面分离、可抛弃 Docker 环境续接。
  - 异步观察员、独立 Markdown 评审、跨会话用户记忆、会话 work 的受控 Git。
  - Harbor 0.25.0 适配、Terminal-Bench 2.0 固定 18/6/6、开发 12 次与验证 24 次的配对结果。

  部分具备

  ┌────────────┬─────────────────────────────────────────┬──────────────────────────────────────────────────────────┐
  │     项     │                  现状                   │                           缺口                           │
  ├────────────┼─────────────────────────────────────────┼──────────────────────────────────────────────────────────┤
  │ 失败归因   │ eval/analyze_harbor.py 做同模型事后诊断 │ 无结构化标签、无跨 run 聚合、未连到候选生成              │
  ├────────────┼─────────────────────────────────────────┼──────────────────────────────────────────────────────────┤
  │ 晋级门     │ eval/validate_completion.py 的          │ profile 名硬编码，无真实成本，无配对区间                 │
  │            │ aggregate                               │                                                          │
  ├────────────┼─────────────────────────────────────────┼──────────────────────────────────────────────────────────┤
  │ 策略变体   │ CompletionRuntime 子类重写 limit_reason │ 不是声明式配置，无法登记、比较、回退                     │
  ├────────────┼─────────────────────────────────────────┼──────────────────────────────────────────────────────────┤
  │ 上下文治理 │ 确定性 Spill 和账本式压缩               │ 布局不利于前缀缓存（下方三条推断）                       │
  ├────────────┼─────────────────────────────────────────┼──────────────────────────────────────────────────────────┤
  │ 用量       │ usage.json 原样保存                     │ cost 恒为 None；agent.py 只读 OpenAI 风格的              │
  │            │                                         │ cached_tokens                                            │
  └────────────┴─────────────────────────────────────────┴──────────────────────────────────────────────────────────┘

  缺失

  - 单任务内的拆分与汇合。
  - 按角色的模型路由：sessions.py 里开发、评审、观察三个角色用同一 endpoint 和 model。
  - 任务经验或策略记忆、自动改进闭环。
  - ATIF 轨迹导出：本地 Harbor 包已支持 v1.8，但 agent.py 没写 trajectory.json。
  - GAIA 工具与评分适配、6 条项目端到端专项、封存运行。

  三条代码推断（未实测，阶段 1 第一步零成本验证）

  1. runtime.py 的 limit_reason() 每次请求都往系统消息追加变化内容（搜索次数、失败
     URL），聊天加搜索场景下前缀从第一条消息就失配。
  2. CompletionRuntime 在 70% 调用之后，每次往系统消息追加含变化数字的提醒。这很可能是缓存占比从 95.4% 掉到 45.9%
     的原因。
  3. context.py 压缩触发后，每次请求重新生成内容不同的账本通知，位于前缀中部。

  尚未核实

  - 验证评测实际用的模型和端点（配置文件我没读）。
  - trial 目录里是否保留了 request_contexts/。
  - 今天的整仓测试、Docker、8765 状态：文档记的 1389/1389 是 11-11 的数字，我没有重跑。
  - 所有 GitHub 仓库的许可证与活跃度（github.com 被抓取工具拦截）。
  - DEVELOPMENT_PLAN.md 第 60 行之后、REQUIREMENTS.md 第 90 行之后未读。

  3. 主要参考

  标 ★ 的我读了原文或全文；其余是二手摘要，执行前应补读原文。

  ★ DeepSeek 前缀缓存与定价文档（官方文档，访问于 2026-11-12）
  - 链接：api-docs.deepseek.com/guides/kv_cache、/quick_start/pricing
  - 机制：只做前缀匹配；usage 返回 prompt_cache_hit_tokens 和 prompt_cache_miss_tokens；无固定 TTL。
  - 模型：deepseek-flash（V4.1-Flash-1017）和 deepseek-v4-pro（V4-Pro-0813）同端点，均 1M 上下文，支持工具调用和 JSON
    输出。
  - 价格（非高峰，每百万 token，命中／未命中／输出）：flash $0.003／$0.15／$0.6；pro $0.022／$0.66／$1.98。高峰翻倍。
  - 解决的问题：成本可归因，强模型升级不需要新端点。
  - 采用：直接使用。已验证的是 API 暴露用量字段；"缓存比例等于费用下降"不成立，须按价格表折算。

  OpenAI《Unrolling the Codex agent loop》（官方工程文章，仅读到 engineering.fyi 的二手摘要）
  - 链接：openai.com/index/unrolling-the-codex-agent-loop/
  - 机制：每个新请求是上一个的精确前缀扩展；配置变化作为新消息追加，不改写旧消息；工具列表顺序稳定。
  - 解决的问题：上面三条推断的修法。
  - 采用：借鉴设计，适配成本低，在本项目的收益是研究假设。

  ★ Towards a Science of Scaling Agent Systems（论文，arXiv 2512.08296，读了 ar5iv 全文）
  - 机制：180 个配置的受控比较；单 Agent 基线超过约 45% 后协调收益递减；Independent 架构错误放大 17.2 倍，Centralized
    4.4 倍。
  - 解决的问题：何时用多 Worker 的规则依据。
  - 采用：借鉴设计。原文数字有内部不一致处，只引用方向性结论。

  ★ DeepSeek Super-agent 架构（厂商工程文章加原型，读了本地 docs/deepseek superagent架构.md 全文）
  - 机制：程序 Fast Path 优先、模型只判语义；Worker 上下文隔离；计算、状态、环境分离。
  - 状态：原型仓库未打开，二手来源称 MIT；实验为作者自述的合成负载。
  - 采用：借鉴 Fast/Slow Path 和 Worker 隔离。订阅直通、多信道
    Router、投机执行暂不采用，它们解决的是多信道并发下人的注意力问题，本项目是单用户本地。

  Anthropic《Harness design for long-running application development》（官方工程文章，2026-03-24，原文未打开，二手摘要）
  - 机制：Planner、Generator、Evaluator 分离；开工前约定 sprint contract；换更强模型后删掉了部分脚手架。
  - 采用：借鉴设计。本项目已有任务契约和独立评审，补的是"评审者永不共享开发上下文"的硬约束和"换模型后重测
    harness"的纪律。

  ★ Meta-Harness（论文加作者官方代码，arXiv 2603.28052，2026-03-30，读了 ar5iv 全文，仓库未打开）
  - 机制：每个已评估候选一个目录（源码、分数、原始轨迹），提案者用 grep 和 cat 按需查；接口校验后再评估；Pareto 前沿。
  - 已验证：消融中完整原始轨迹中位 50.0，仅分数 34.6，分数加摘要 34.9。
  - 不能照搬：TB2 实验在同一批 89 题上搜索和评估，没有留出集；提案者是强编码 Agent。
  - 采用：局部移植候选目录布局和"原始轨迹优于摘要"，搜索对象从代码缩小到策略包。

  ★ ACE（论文加官方代码，arXiv 2510.04618，读了 ar5iv 全文，仓库未打开）
  - 机制：条目化 playbook；每条有 ID 和 helpful／harmful 计数；增量条目由非 LLM 逻辑确定性合并；禁止整体重写。
  - 已验证：整体重写会坍缩（18,282 token 一步变 122 token，准确率跌破无适应基线）；无可靠反馈时在线适应为 −3.4。
  - 采用：局部移植条目结构与确定性合并，写入只接受程序或官方评分作为证据。

  ★ ReasoningBank（论文加官方代码，arXiv 2509.25140，读了 ar5iv 全文，仓库未打开）
  - 机制：从成功和失败轨迹都蒸馏条目。
  - 已验证：检索 1 条 49.7，4 条 44.4，多注入有害。
  - 缺陷：成败由模型自判，只追加不淘汰。
  - 采用：借鉴"失败也写"和"k 取小"，补上版本、过期、撤销。

  ★ Harbor ATIF（工程项目，读了 docs.harborframework.com/agents/atif 和本地 .eval-venv 的 harbor/models/trajectories/）
  - 机制：ATIF-v1.8，支持内嵌子代理轨迹；自定义字段只能放 extra；自带校验器 python -m
    harbor.utils.trajectory_validator。
  - 采用：直接使用，零新增依赖，不自造轨迹格式。

  次要参考

  - GEPA（论文，arXiv 2507.19457）：借鉴"小批先筛再全量验证"和按任务的 Pareto 保留，不引入 DSPy。
  - Hyperagents（论文加官方代码，arXiv 2603.19461）：只借鉴"外层评估协议不可被修改"，代码级自修改留到后续阶段。
  - Adding Error Bars to Evals（论文，arXiv 2411.00640，仅摘要）：配对差值和按任务聚类，与 PLAN.md 已定口径一致。

  4. 目标架构

  用户/评测任务
     │
     ▼
  [提交冻结] PolicyBundle + ModelRoute + 记忆快照 + RunManifest
     │
     ▼
  [规则路由] ──默认──► 单 Worker (现有 Runtime)
     │                      │
     └─满足扇出条件─► [Planner 1次请求] ─► 程序校验 TaskGraph
                            │                   │不合格→退回单 Worker
                            ▼
                只读 Worker×N (各自 run_dir/上下文/预算切片)
                            │ 证据产物(哈希引用)
                            ▼
                   Lead Worker 汇合写作 (唯一写者)
     │
     ▼
  [程序检查/官方 verifier] ◄─ 独立评审(不共享开发上下文)   观察员(旁路,只读,建议)
     │
     ▼
  [遥测] UsageRecord + ATIF trajectory + prefix_break 事件
     │
     ▼
  [离线] 失败标签 → 提案者读候选目录 → 策略候选 / 经验条目候选
     │
     ▼
  [证据门] 接口校验 → 开发小批 → 开发全量 → 验证配对 → 人工批准
     │
     ▼
  [注册表] Candidate / Experiment / Deployment (指针切换即回退)

  程序与模型的分工

  ┌──────────────────────────────────────────┬─────────────────────────────────────┐
  │                  归程序                  │               归模型                │
  ├──────────────────────────────────────────┼─────────────────────────────────────┤
  │ 是否拆分的资格判定、图的无环与读写集校验 │ 下一步动作、计划内容                │
  ├──────────────────────────────────────────┼─────────────────────────────────────┤
  │ 预算切片、截止时间、取消传播、汇合       │ 拆分方案的提出（1 次 Planner 请求） │
  ├──────────────────────────────────────────┼─────────────────────────────────────┤
  │ 完成判定（检查器或官方 verifier）        │ 失败原因假设、候选改动提案          │
  ├──────────────────────────────────────────┼─────────────────────────────────────┤
  │ 记忆写入资格、晋级决策、回退             │ 经验条目的文字内容                  │
  └──────────────────────────────────────────┴─────────────────────────────────────┘

  编排的关键回答

  - Router：默认规则。只有用户勾选分解，或任务契约含多个独立只读子目标时，才发 1 次 Planner 请求。输出不合规就退回单
    Worker，不重试，不逐步调用。
  - 第一版 Worker 只读：各自取证，只写自己的 outputs。写入只有 Lead 一个写者。并发编辑合并不在本轮范围。
  - 同会话串行规则不改：一轮内部才有图并发。一致性靠三件事：每节点独立 run_dir、节点结果绑定输入哈希、Lead 单写。
  - 三个角色：开发者产出；观察员旁路只读，建议可拒绝；评审者是门，只见候选快照，不见开发历史。
  - 共享状态：图状态、预算账本、记忆库、注册表只由控制面程序写。
  - 取消：父级取消级联到子节点。
  - 超时：每个节点有截止时间；汇合带超时，迟到节点记 TIMED_OUT，Lead 拿到带缺口标记的部分证据。
  - 陈旧反馈：输入哈希不匹配的结果丢弃。
  - 恢复：图状态存新文件 graph.json，子运行各用自己的 format 1 检查点，已完成节点凭收据不重放。
  - 不保证不死锁，给出可验证的终止论证：图在计划时校验无环；Worker 之间不通信；一切等待都有截止时间；执行位有上界。
  - 验证方法：对随机 DAG 加脚本 provider 做故障注入，在每个节点阶段杀进程；断言全部终止，且切片用量之和不超过父预算。

  跨模块接口契约（只定这些，内部实现自由）

  ┌──────────────────────────────┬──────────────────────────────────────────────────────────────────────────────────┐
  │             契约             │                                     必含内容                                     │
  ├──────────────────────────────┼──────────────────────────────────────────────────────────────────────────────────┤
  │                              │ schema 版本、内容哈希                                                            │
  │ PolicyBundle                 │ bundle_id、parent_id、提示片段、阶段规则、上下文设置、请求布局（legacy 或        │
  │                              │ append_only）、角色路由、记忆选择参数、编排参数。不可变，提交时冻结进检查点，恢  │
  │                              │ 复不换。                                                                         │
  ├──────────────────────────────┼──────────────────────────────────────────────────────────────────────────────────┤
  │                              │ 角色（worker、planner、observer、reviewer、diagnoser、proposer）对应             │
  │ ModelRoute                   │ profile、model、思考档、限额、不可用时的行为（pause、retry_n、fail）。没有"换模  │
  │                              │ 型"这个取值。                                                                    │
  ├──────────────────────────────┼──────────────────────────────────────────────────────────────────────────────────┤
  │ UsageRecord                  │ requested_model、returned_model、input、cache_hit、cache_miss、output、reasoning │
  │                              │ 、seconds、原始 usage、价格表 ID、估算成本。未知记 None，不记 0。                │
  ├──────────────────────────────┼──────────────────────────────────────────────────────────────────────────────────┤
  │                              │ append_only                                                                      │
  │ 前缀不变量                   │ 布局下，相邻请求必须是前缀扩展，工具列表字节稳定；例外只有声明的压缩事件。违反记 │
  │                              │  prefix_break 事件并带原因。                                                     │
  ├──────────────────────────────┼──────────────────────────────────────────────────────────────────────────────────┤
  │ RunManifest                  │ 源码快照哈希、bundle_id、解析后的路由、数据 revision 与                          │
  │                              │ split、镜像摘要、评分器版本、记忆快照 ID、trial 索引。                           │
  ├──────────────────────────────┼──────────────────────────────────────────────────────────────────────────────────┤
  │ 轨迹                         │ ATIF-v1.8 的 trajectory.json；项目字段放 extra.agentharness。                    │
  ├──────────────────────────────┼──────────────────────────────────────────────────────────────────────────────────┤
  │ NodeSpec／NodeResult         │ 节点 ID、目标、输入引用、预算切片、截止时间、依赖；结果含状态、产物哈希、用量、  │
  │                              │ 输入哈希。                                                                       │
  ├──────────────────────────────┼──────────────────────────────────────────────────────────────────────────────────┤
  │ StrategyEntry                │ ID、作用范围、类型、内容、证据 run 引用、来源 split、状态、helpful／harmful      │
  │                              │ 计数、revision、复核日期。                                                       │
  ├──────────────────────────────┼──────────────────────────────────────────────────────────────────────────────────┤
  │ Candidate／Experiment／Deplo │ 候选对应 bundle 与父代；实验关联候选、基线、manifest、评分器版本；部署记录批准人 │
  │ yment                        │ 、日期、前一版本。                                                               │
  ├──────────────────────────────┼──────────────────────────────────────────────────────────────────────────────────┤
  │ 门决策函数                   │ 输入配对行和 manifest，输出枚举决策；由 validate_completion.aggregate 泛化。     │
  └──────────────────────────────┴──────────────────────────────────────────────────────────────────────────────────┘

  5. 五个维度如何组成同一闭环

  一次运行在 A 的编排下执行，用的是 B 冻结的策略包并落下用量与轨迹。E 用程序或官方评分给它定性。D
  只读开发集的已评分轨迹，产出两类候选：策略包改动，和 C
  的经验条目。两类候选走同一道证据门，晋级后成为下一次运行的冻结输入。

  所以经验记忆不是独立子系统，而是"粒度更小、按任务检索的策略候选"；防固化、防泄漏、回退只需实现一次。

  B 维度逐项判断

  ┌──────────────────────┬────────────┬──────────────────────────────────────────────────────────────────────────────┐
  │          项          │    判断    │                                     动作                                     │
  ├──────────────────────┼────────────┼──────────────────────────────────────────────────────────────────────────────┤
  │ 工具协议             │ 复用       │ 只要求工具列表字节稳定                                                       │
  ├──────────────────────┼────────────┼──────────────────────────────────────────────────────────────────────────────┤
  │ 控制面、执行面、沙箱 │ 复用       │ 子运行沿用现有接口                                                           │
  ├──────────────────────┼────────────┼──────────────────────────────────────────────────────────────────────────────┤
  │ 检查点、恢复、幂等   │ 复用加增强 │ 新增 graph.json；format 1 不动                                               │
  ├──────────────────────┼────────────┼──────────────────────────────────────────────────────────────────────────────┤
  │ 上下文组装与压缩     │ 增强       │ limit_reason 拆成预算判定和请求组装；宿主说明改尾部追加；压缩按水位阶梯触发  │
  ├──────────────────────┼────────────┼──────────────────────────────────────────────────────────────────────────────┤
  │ 预算、重试、止损     │ 复用加增强 │ 预算切片；程序级停滞检测（N 次调用无新证据哈希）。模型判断式 Watchdog        │
  │                      │            │ 暂不采用                                                                     │
  ├──────────────────────┼────────────┼──────────────────────────────────────────────────────────────────────────────┤
  │ 异步观察与新鲜度     │ 复用       │ 节点结果沿用哈希新鲜度                                                       │
  ├──────────────────────┼────────────┼──────────────────────────────────────────────────────────────────────────────┤
  │ 轨迹与可观测         │ 缺失，补   │ ATIF 导出、UsageRecord、前缀报告                                             │
  ├──────────────────────┼────────────┼──────────────────────────────────────────────────────────────────────────────┤
  │ 受控版本与回退       │ 增强       │ 策略包注册表与部署指针                                                       │
  └──────────────────────┴────────────┴──────────────────────────────────────────────────────────────────────────────┘

  SQLite
  不迁移。触发条件是控制面跨主机、出现多个写进程，或实测写锁等待成为瓶颈；代价是收据与状态同事务提交的语义要重新验证。

  C 维度规则

  - 三类记忆：
    - 用户记忆：现有表不动，仍只从明确用户表达写入。
    - 任务情景：只存指向轨迹的索引和结果标签，不复制内容。
    - 策略条目：新表，不含用户数据。
  - 写入：只在运行结束且有程序或官方评分后离线触发。来源 run 的 split 为验证或封存时，存储层直接拒写。
  - 类型：observation（事实）、hypothesis（推断）、pitfall（失败陷阱）、validated_strategy（已验证策略）。升为
    validated_strategy 需至少 2 个不同任务上"注入对不注入"的配对证据。
  - 治理：确定性合并，词面归一去重，revision CAS。harmful 计数超阈或过复核日期转 retired。删除保留墓碑。
  - 注入：默认 k≤2，有字符上限，提交冻结，位置固定以不破坏前缀。
  - 向量库：不预设。触发条件是条目过千，或实测词项检索漏召回。

  D 维度边界

  - 第一版允许改：策略包字段，即提示片段、阶段阈值、上下文参数、记忆 k、路由阈值。
  - 不允许改：源码、权限与工具白名单、评分器、成功标准、split 清单、价格表、任何证据文件。
  - 硬约束："不得让运行中的模型直接覆盖生产主干、放宽权限、修改成功标准或自行删除失败证据。"由接口校验的禁改字段 diff
    和提案进程的目录隔离共同保证。

  6. 实施与验收计划

  依赖关系：阶段 2、3、4 都只依赖阶段 1 的契约。阶段 2 和 3 可以对调；阶段 2 延期不阻塞 3 和 4。

  阶段 1｜可归因底座

  1. 目标：任何一次运行都能回答用了哪份策略、哪个模型、花了多少、前缀在哪断。不做：多 Worker、记忆、自动提案、重载
     8765、改官方题或评分器。
  2. 进入条件：冻结源码快照可恢复；.eval-venv 可用；实模步骤需要 Docker 和评测凭据。
  3. 模块：runtime.py、context.py、provider.py、config.py、eval/harbor_bridge/core.py 与
     agent.py、eval/validate_completion.py。建议新增
     src/agentharness/policy/、src/agentharness/telemetry/、eval/gate.py。
  4. 冻结契约：PolicyBundle、ModelRoute、UsageRecord、前缀不变量、RunManifest、ATIF extra。
  5. 复用与替换：
     - 复用主循环、检查点、request_contexts 存档、就绪门。
     - 替换 CompletionRuntime 子类重写（改为策略包的阶段规则）、硬编码的 profile 名、agent.py 的缓存字段读取。
  6. 兼容与回退：format 1 不变。无策略包字段的旧检查点按 legacy-v0 解释。回退即把默认指回 legacy-v0。
  7. 冒烟与验收：
     - S1 零成本回放：对 24 次验证 trial 的 request_contexts 计算相邻请求公共前缀占比，按 profile
       给出首个失配位置。存档不存在则报 BLOCKED。
     - S2 黄金回放：legacy-v0 在脚本 provider 下的请求体与改动前逐字节一致。
     - S3：append_only 布局下，除声明的压缩事件外 prefix_break 为 0。
     - S4：OpenAI 风格、DeepSeek 风格、缺失三种 usage 夹具归一正确。
     - S5：ATIF 校验器通过；noop 为 0、scripted 为 1 仍成立。
     - S6：整仓测试和 micro 10/10，以当次实跑数字为准。
     - S7 实模：开发 3 题 × 3 配置 × 2 重复。
  8. 展示任务：同一个 completion 策略，尾部追加版对原版，未缓存输入 token
     明显下降且官方通过数不退化。旧版连"前缀在哪断"都答不出。
  9. 对照与预算：18 次实模 trial，每次 32 调用上限。按 flash 官方非高峰价估算不到 $1；墙钟上限约 4.5 小时（2
     并行）。强模型 0 次。
  10. 交接：两份策略包、前缀报告、ATIF 样例、泛化后的门函数。开工提示词见第 9 节。

  阶段 2｜编排主干：任务图与隔离子运行

  1. 目标：只读扇出加单写汇合。不做：并发编辑合并、Worker 间通信、逐步 Router、跨会话图。
  2. 进入条件：阶段 1 的 PolicyBundle、ModelRoute、UsageRecord 已冻结。
  3. 模块：sessions.py（执行位）、runtime.py（作为节点）、budget_control.py、coordination.py。新增
     src/agentharness/orchestration/。
  4. 冻结契约：NodeSpec、NodeResult、graph.json、预算切片守恒规则。
  5. 复用与替换：复用 Runtime、RunStateStore、观察员、独立评审。新增图调度与汇合，无替换。
  6. 兼容与回退：图是可选模式，关闭即现行为。旧会话不受影响。
  7. 冒烟与验收：
     - 随机 DAG 故障注入全部终止。
     - 预算守恒断言成立。
     - 取消级联在一个工具批次边界内生效。
     - 迟到和陈旧结果不进入汇合。
     - 重启后已完成节点不重放。
     - 子代理轨迹以 ATIF 内嵌形式通过校验。
  8. 展示任务：多份材料分别抽取后交叉核对的报告（即 PLAN.md 专项 2）。旧版单上下文串行读，长材料被压缩；新版各 Worker
     独立上下文，由程序核对引用与数字。
  9. 对照与预算：
     - 设计：专项 2 加 GAIA 开发 6 题，单 Worker 对图模式，各 2 次，同总预算上限。
     - 指标：通过率、引用核对错误数、墙钟 p50、每次成功的估算成本。
     - GAIA 适配未完成则记 NOT_RUN，不补造。
     - 终端题做一次反向对照，预期图模式无收益，由路由选单 Worker。
     - 规模约 30 到 40 次 trial；Planner 可用 deepseek-v4-pro，每任务 1 次。
  10. 交接与开工提示词："阶段 2：在 D:\AgentHarnessRuntime 实现只读扇出加单写汇合的任务图。先读阶段 1 交接文件和
      sessions.py 的 _next、_run_turn。契约为 NodeSpec、NodeResult、graph.json、预算守恒。必须先通过随机 DAG
      故障注入的终止性测试，才允许跑实模。不改同会话串行规则，不做并发编辑合并。"

  阶段 3｜证据门控的经验记忆

  1. 目标：策略条目的写入、检索、注入、撤销最小闭环，并用跨任务对照给出结论。不做：向量库、知识图谱、改动用户记忆表、从
     模型自评写入。
  2. 进入条件：阶段 1 的轨迹与 manifest 可用；开发集有已评分轨迹。
  3. 模块：新增 src/agentharness/strategy_memory.py；扩展 eval/analyze_harbor.py 的结构化标签；user_memory.py 只借鉴 CAS
     写法。
  4. 冻结契约：StrategyEntry、拒写规则、注入位置与限额、记忆快照 ID。
  5. 复用与替换：复用事后诊断、revision CAS、提交冻结。新增确定性合并器。
  6. 兼容与回退：新表独立。开关关闭即零注入。条目全部可撤销并留墓碑。
  7. 冒烟与验收：
     - 来源为验证或封存的写入被拒。
     - 模型自述"已完成"但评分失败的轨迹，只能产出 pitfall 或 hypothesis。
     - 重复条目合并而非追加。
     - harmful 超阈自动退役。
     - 快照冻结后删除条目不影响已提交任务。
     - 条目文本的评测答案泄漏扫描为 0。
  8. 展示任务：终端题同族任务对。前一题失败后写入陷阱条目，后一题开工即避开。旧版每题从零开始。
  9. 对照与预算：
     - 设计：18 道开发题按族分两半，一半用于学习，另一半测试。
     - 三个条件：无记忆、有记忆、等长无关条目安慰剂。
     - 各 2 次，约 54 次 trial。安慰剂用来排除"只是多了 token"。
     - 写入用的反思可用强模型，离线执行，单独计费。
  10. 交接与开工提示词："阶段 3：实现策略条目库。先读阶段 1
      交接文件、user_memory.py、eval/analyze_harbor.py。写入只接受带官方或程序评分的开发集轨迹，存储层强制拒写验证与封存
      来源。验收必须包含安慰剂对照。结果为负也如实登记，不调到正为止。"

  阶段 4｜离线策略优化闭环与封存里程碑

  1. 目标：跑通一轮完整的"轨迹、归因、候选、开发、验证、批准、回退"，并执行首次封存运行。不做：代码级自修改、自动发布到
     日常服务、多轮无人值守。
  2. 进入条件：阶段 1 完成。阶段 3 可选；有则记忆参数进入搜索空间。
  3. 模块：新增 eval/optimize/（候选目录、提案、注册表）；复用 eval/gate.py 和 eval/harbor_bridge/cli.py 的封存隔离。
  4. 冻结契约：Candidate、Experiment、Deployment、禁改字段清单、候选目录布局（每候选一目录，含策略包、分数、轨迹）。
  5. 复用与替换：复用就绪门、分类器、封存选择禁令的测试。新增提案者和接口校验器。
  6. 兼容与回退：部署只是指针。回退为切回上一 bundle_id，并登记原因。
  7. 冒烟与验收：
     - 含禁改字段的候选被接口校验拒绝。
     - 提案进程读不到验证和封存目录。
     - 脚本提案者跑通全流程。
     - 每次动用验证集有日志，且每轮不超过 2 个候选。
     - 回退演练成功。
     - 失败候选全部保留。
  8. 展示任务：系统从开发轨迹自己提出一个策略候选，例如上面第 3
     条推断对应的压缩水位调整；经配对验证后给出采纳或不采纳的决定，附完整血缘。旧版这一步是人手工做的 completion-v1。
  9. 对照与预算：
     - 一轮最多 6 个候选。
     - 开发小批 3 题筛选，前 2 名跑开发全量 18 题，第 1 名与基线在验证集 6 题各跑 3 次，封存 6 题各 3 次。合计约 130 次
       trial。
     - 提案者用 deepseek-v4-pro，每轮输入上限 10M token（估算上限约 $6.6，非高峰）。
     - 停止条件：到达预算，或连续 2 轮开发集 Pareto 无改进。
  10. 交接与开工提示词："阶段 4：实现离线策略优化一轮。先读前序交接文件、eval/validate_completion.py、eval/micro/PLAN.md
      第 5.3 和 8.4 节。优化对象只有 PolicyBundle
      字段。提案进程不得访问验证与封存目录。封存只在候选冻结并获用户批准后运行一次，结果不回流。"

  7. 评测、消融、预算、晋级和回退

  统计口径

  - 沿用 PLAN.md：按任务配对；报告 pass@1 和 all-pass-3；区间按任务聚类。
  - 样本量的结论上限（假设每题配对差的标准差约 0.3，这是示意而非实测）：
    - 6 题：约 ±0.31。
    - 12 题：约 ±0.19。
    - 30 题：约 ±0.11。
  - 因此本计划所有验证结论最高只到"方向性证据"。要称稳定提升，须先把终端验证集扩到 12 题以上；扩题沿用原种子和冻结规则。
  - 我访问 tbench.ai 时首页显示 4.1。继续固定 2.0 子集合理，但对外表述要注明不是最新版。

  同条件证明（排除更多 token、更多尝试、换模型）

  - 候选与基线使用同一模型调用上限、同一输出上限、同一路由。
  - returned_model 逐次断言一致，不一致的 trial 作废重排并保留原件。
  - 成本门从"调用和输出 token 比例"改为按价格表折算的估算成本比例，仍用 25% 上限。价格未知时显示
    unknown，并以未缓存输入比例作为补充门。
  - 提示类改动必须带等长安慰剂对照。
  - 不允许 best-of 报告；若展示，须列全部尝试成本。

  消融清单（都在开发集）

  1. 交付提醒对诊断预留（PLAN.md 已列的下一步）。
  2. 提醒位置：系统消息对尾部追加。
  3. 压缩：逐请求重算对水位阶梯。
  4. 记忆：无、有、安慰剂；k 取 1 对 2。
  5. 编排：单 Worker 对图模式，分可并行题与顺序题。

  模型路由与失败策略

  - Worker 和批量评测用 deepseek-flash；Planner、诊断、提案按需用 deepseek-v4-pro。
  - 升级触发全部由程序判定，每任务有次数上限：进入 Planner；离线诊断；同指纹失败达到止损线后的一次复核。
  - 强模型不可用时：实验模式下暂停并记 BLOCKED，绝不降级后仍称同条件；日常模式可由用户显式选择降级，并在记录中标明。
  - 高峰时段价格翻倍，批量评测排在非高峰。

  晋级与回退

  - 晋级顺序：接口校验；micro 10/10 与受影响测试；开发小批；开发全量；验证配对；用户批准；登记部署。
  - 任一步失败即停，候选保留。
  - 监控：晋级后的前若干次日常或评测运行，若工程门禁回归或估算成本超限，切回指针。

  证据项

  ┌────────────────┬─────────────────┬─────────────────────┬─────────┬────────────────────┬───────────────────────┐
  │      技术      │   解决的问题    │      实现位置       │ 演示任  │      验收指标      │       当前证据        │
  │                │                 │                     │   务    │                    │                       │
  ├────────────────┼─────────────────┼─────────────────────┼─────────┼────────────────────┼───────────────────────┤
  │ 缓存稳定的请求 │ 提醒和动态说明  │ runtime.py、context │ 阶段 1  │ prefix_break       │ 设计方案              │
  │ 布局           │ 破坏前缀        │ .py、策略包         │ 的 S7   │ 数、未缓存输入比   │                       │
  ├────────────────┼─────────────────┼─────────────────────┼─────────┼────────────────────┼───────────────────────┤
  │ 声明式策略包与 │ 策略靠子类重写  │ policy/、注册表     │ 阶段 4  │ 黄金回放一致、回退 │ 设计方案              │
  │ 血缘           │ 、不可比较      │                     │ 一轮    │ 演练               │                       │
  ├────────────────┼─────────────────┼─────────────────────┼─────────┼────────────────────┼───────────────────────┤
  │ 规则路由的只读 │ 长材料任务单上  │                     │ 专项    │ 终止性测试、引用错 │                       │
  │ 扇出编排       │ 下文拥挤        │ orchestration/      │ 2、GAIA │ 误数、墙钟         │ 设计方案              │
  │                │                 │                     │  开发题 │                    │                       │
  ├────────────────┼─────────────────┼─────────────────────┼─────────┼────────────────────┼───────────────────────┤
  │ 证据门控的策略 │ 每题从零开始、  │ strategy_memory.py  │ 同族任  │ 对安慰剂的配对差、 │ 设计方案              │
  │ 记忆           │ 怕固化错误      │                     │ 务对    │ 拒写测试           │                       │
  ├────────────────┼─────────────────┼─────────────────────┼─────────┼────────────────────┼───────────────────────┤
  │ 离线策略优化闭 │ 改进靠人工单轮  │ eval/optimize/、gat │ 自动候  │ 禁改校验、验证配对 │ 设计方案；雏形有代码  │
  │ 环             │                 │ e.py                │ 选一轮  │ 、封存一次         │ 和真实模型验证        │
  ├────────────────┼─────────────────┼─────────────────────┼─────────┼────────────────────┼───────────────────────┤
  │ 配对评测与封存 │ 改动是否真变好  │ eval/harbor_bridge/ │ 已有 24 │ 有效评分率、配对决 │ 代码实现、确定性测试  │
  │ 隔离           │                 │                     │  次验证 │ 策                 │ 、真实模型验证        │
  └────────────────┴─────────────────┴─────────────────────┴─────────┴────────────────────┴───────────────────────┘

  简历表述只在对应阶段验收通过后，按当时的证据等级写；现在除最后一行外都只能写"设计"。

  8. 风险、需要用户介入的事项、暂不采用的技术

  关键风险

  - 三条缓存推断可能不成立。S1 就是为此设的；若回放否定，缓存工作降为低优先，阶段 1 其余内容不受影响。
  - 编排可能没有可测收益。已安排终端题反向对照，结论为"无收益"也是合格产出。
  - 经验记忆可能净有害。ACE 和 ReasoningBank 都报告过这种情况，所以用安慰剂对照并保留负结果。
  - 验证集被反复使用会自适应过拟合。每轮限 2 个候选动用验证集，封存每里程碑一次。
  - 评测墙钟是真正的瓶颈。约 130 次 trial 在 2 并行下可达数十小时，C 盘空间又限制镜像。

  需要你介入（都不阻塞阶段 1 开工）

  1. 授权更新：策略记忆和离线策略优化超出 AGENTS.md 现有的"不扩展 RSI"和"记忆只从明确用户表达写入"。建议阶段 3
     开工前加一条带日期的授权，写明策略记忆是独立存储、不触碰用户记忆规则。
  2. 评测端点：建议评测改走 DeepSeek 官方端点，用量和价格才是一手数据。这需要你确认该 Key 可用，且账户能调用
     deepseek-v4-pro。继续走中转的话，成本只能是 unknown。
  3. 工程源码建本地 Git（不推送）：候选血缘会简单很多。不建也能用快照 zip。
  4. Docker 数据盘：C 盘约 7–8GB 空闲，已导致 1 题 NOT_RUN，扩题前需要处理。
  5. 评分校准：PLAN.md 已列的 20–30 分钟抽样。

  暂不采用

  - 向量库和知识图谱。
  - 逐步 LLM Router、多信道订阅直通、投机执行。
  - Worker 间直接通信、并发编辑合并。
  - 模型判断式 Watchdog。
  - LLM 语义摘要作为默认压缩（可作为一个候选策略包去测）。
  - 代码级自修改。
  - 托管可观测平台。
  - SQLite 迁移。
  - 升级到 Terminal-Bench 4.1。

  9. 第一阶段开工提示词

  你在 D:\AgentHarnessRuntime 工作。这是唯一工程目录，不是 Git 仓库。
  先读（按序）：AGENTS.md；docs/项目技术简记.md；eval/micro/PLAN.md；
  tmp/eval-validation-20261111/prepared-run/report.md；
  src/agentharness/runtime.py 的 limit_reason 与主循环；
  src/agentharness/context.py 的两个 assemble；
  eval/harbor_bridge/core.py 的 run_runtime 与 CompletionRuntime；
  eval/harbor_bridge/agent.py 的用量回填；eval/validate_completion.py 的 aggregate。
  不要扫描 runs、tmp 全量、.venv 或历史日志。

  【任务】阶段 1“可归因底座”。目标：任何一次运行都能回答用了哪份策略、
  哪个模型、花了多少、请求前缀在哪里断开。

  【不做】多 Worker 编排、经验记忆、自动策略提案；不修改官方题目、评分器、
  split 清单；不重载或操作 8765 日常服务；不扩大执行权限。

  【第 0 步，零模型成本，先做并先汇报】
  对 tmp/eval-validation-20261111/prepared-run 下 24 次 trial 的
  agent/runtime/request_contexts，计算相邻请求的公共前缀占比，
  按 baseline 与 completion-v1 输出：每次请求首个失配的消息位置、
  失配原因分类、与 usage 中缓存 token 的对账。
  待验证的三条推断：
  (1) limit_reason 每次请求改写系统消息；
  (2) CompletionRuntime 在 70% 调用后向系统消息追加含变化数字的提醒；
  (3) 压缩触发后账本通知每次重算，位于前缀中部。
  存档不存在或不足以判断时，状态写 BLOCKED 并说明，不要编造结论。
  推断被否定也如实记录，并据此下调缓存相关工作的优先级。

  【需要冻结的跨模块契约，内部实现由你决定】
  1. PolicyBundle：声明式、不可变、带内容哈希与 parent_id；含提示片段、
     阶段规则、上下文设置、请求布局(legacy | append_only)、角色模型路由。
     提交时冻结进检查点，恢复不换。
  2. ModelRoute：角色 -> profile、model、思考档、限额、不可用时行为
     (pause | retry_n | fail)。不提供“自动换模型”。模型名不得写死在业务逻辑里。
  3. UsageRecord：requested_model、returned_model、input、cache_hit、
     cache_miss、output、reasoning、seconds、原始 usage、价格表 ID、估算成本。
     同时兼容 prompt_tokens_details.cached_tokens 与
     prompt_cache_hit_tokens / prompt_cache_miss_tokens。未知记 None，不记 0。
  4. 前缀不变量：append_only 布局下相邻请求必须是前缀扩展，工具列表字节稳定；
     例外只有声明的压缩事件；违反记 prefix_break 事件并带原因。
  5. RunManifest：源码快照哈希、bundle_id、解析后的路由、数据 revision 与
     split、镜像摘要、评分器版本、trial 索引。
  6. 轨迹：写出 ATIF-v1.8 的 trajectory.json，项目私有字段放 extra.agentharness。
     使用 .eval-venv 中已安装的 Harbor 模型与校验器，不新增依赖。

  【实现要求】
  - 把 limit_reason 拆成“预算判定”和“请求组装”，行为由 PolicyBundle 决定。
  - legacy-v0 bundle 必须逐字节复现当前请求体，旧检查点按它解释；
    checkpoint format 1 不变。
  - completion-v1 从子类重写改为 bundle 的阶段规则；另建 completion-v1-tail，
    把提醒作为尾部追加消息。
  - 把 validate_completion.aggregate 泛化为任意 candidate 对 baseline 的门函数，
    保留原决策枚举；成本门改用估算成本比例，价格未知时显示 unknown
    并以未缓存输入比例作补充。

  【验收】
  S1 第 0 步报告完成。
  S2 黄金回放：legacy-v0 在脚本 provider 下请求体与改动前逐字节一致
     (micro 10 例与 harbor scripted)。
  S3 append_only：除声明的压缩事件外 prefix_break 为 0。
  S4 三种 usage 夹具 (OpenAI 风格、DeepSeek 风格、缺失) 归一正确。
  S5 ATIF 通过 python -m harbor.utils.trajectory_validator；
     noop reward=0、scripted reward=1 仍成立。
  S6 整仓测试与 micro 离线全部通过，前后文件哈希无漂移；
     以本次实跑数字为准，不引用历史数字。
  S7 实模：开发集 3 题 × {baseline, completion-v1, completion-v1-tail} × 2 次，
     每次 32 次模型调用上限，新输出目录，冻结源码快照，交替顺序。
     报告官方通过数、prefix_break、未缓存输入 token、估算成本或 unknown。
     凭据、Docker 或镜像缺失时写 BLOCKED 或 NOT_RUN，不用替身结果冒充。

  【纪律】
  - 修改前回读文件；先给输入、预期、失败标准再验证。
  - 不打印、不复制任何 API Key 或原始网络错误响应；
    不读取其他项目或开发助手的凭据。
  - 测试替身不是真实模型；模型结束与独立验收分开记录。
  - 失败实验和中止批次保留，不覆盖已有证据目录。
  - 不读取验证集与封存集的题目内容来调整提示或策略。
  - 进展合并写入 docs/DEVELOPMENT_PLAN.md 首节和 docs/技术证据表.md，
    不另建多份报告。
  - 可在不改变上述契约、验收定义和权限边界的前提下自主调整内部实现；
    必须改契约时停下说明原因。

  【交接产出】
  tmp/<本阶段目录>/handoff.md：契约的最终字段、两份 bundle 的哈希、
  第 0 步结论、S1–S7 逐项状态、已知未完成事项、阶段 2 需要知道的入口位置。

## 2026-11-11 独立验证（已完成：仅终端初步正向信号）

- **结果**：此前固定的全部6道Terminal-Bench validation题，每题baseline／completion-v1各2次，共24次，全部获得有效官方评分，共执行76项测试。原策略2/12，候选3/12；排版题overfull-hbox为0/2→1/2，数据合并均2/2，其余均0/2，没有单题净退化。按事前规则判定`PROMISING_TERMINAL_ONLY`，不自动启用候选、不推广通用工作台；6题两次重复不足以证明统计稳定，封存／GAIA未实跑。
- **对照条件**：32模型调用／600秒Agent／1800秒总墙钟，最多2题并行，同题串行且版本顺序交替。候选core和Runtime与开发轮一致，验证内容未用于修改提示或记忆；模型、原题、官方评分器及镜像锁相同，适配器／配置末次hash核对通过。实际可恢复170文件执行源码在`prepared-run/execution-source.zip`，编排／报告／测试另有`validation-code.zip`。
- **用量与诊断**：两版模型309／300次、工具332／330次；已知输出token84286／91430，候选约多8.5%，模型诊断1／8次。G-code原策略首次缺失聚合token已从持久Runtime用量恢复，原`validation-result.json`不改；其中1次调用仍无用量，汇总是已知下界。API返回缓存token／输入token约95.4%／45.9%，不代表账单实测；候选调用较少不能说明更便宜，实际中转费未知。自诊断不计通过分。
- **环境排错保留**：原批次因评分依赖／超时问题中止并完整排除于新分母，6份已完成summary及判定在上级`aborted-batch.json`。中止遇progress非原子写导致截断，原文件保留、记录从独立summary恢复；编排改为原子替换并有失败保全测试。uv0.9.5的tool-run路径未因UV_NO_INDEX停止联网，已改UV_OFFLINE=1，真实Docker依赖组合5.19秒退出0；修正后六题空操作均实际执行测试、无收集错误、reward0，门禁通过后才启动正式对照。
- **评分缓存**：沿用Harbor原生VERIFICATION_START钩子，仅模型执行结束后预装公开uv0.9.5／Python3.13.9／51个wheel；47个核对PyPI摘要、4个本机构建明确标注。公开运行时哈希核对官方发布，APT只在评分阶段限时；两个版本配置一致，未改官方题／评分器，也不向模型提供答案或评分内容。
- **检查与收尾**：适配／结果／缓存专项最终44通过；全部24次评分／缓存准备有效、76项测试无收集错误，源码／配置／可恢复归档哈希通过，1801个文本证据精确Key扫描0命中。原冻结版本的整仓1409通过＋1夹具修正复验、micro10/10仍是开发轮证据，本轮未重跑整仓。评测任务容器及18767临时缓存服务已停止；本轮评测未重载日常8765，未改生产配置／数据／执行权限或其他对话的记忆／前端／Git实现。
- **证据与下一步**：当前报告`tmp/eval-validation-20261111/prepared-run/report.md`、完整汇总`summary.json`、独立核对`final-verification.json`。保留候选实验身份；下一步在开发集拆分“交付提醒”与“诊断预留”做消融，并补齐GAIA工具／评分适配。验证题不回流调提示，封存待版本最终固定后单独验收，自动RSI仍后置。

## 2026-11-11 第一轮优化对照（开发侧结果）

- **GAIA授权已验证**：官方revision `682dd723ee1e1697e00360edccf2366dc8418dd9` 的validation Parquet成功下载并解析165题；只用元数据固定12题（6开发／3验证／3封存），不导出问题／答案、未读取隐藏test。清单与授权已完成，资料工具适配和GAIA实跑仍待完成，无需操作者再次登录。
- **候选机制**：评测适配v0.3.0的`completion-v1`，约70%工作调用后提醒优先交付和自检，并从原总额度中预留最后一次给原Runtime只读失败诊断。默认仍baseline，生产Runtime未修改；提醒与预留是一个组合候选，尚无单独消融。
- **正式对照**：3道开发题×2版本×2重复＝12次，全部有效评分。ARC/Git原策略1/2、候选2/2；文本编辑均0/2；Coq均2/2。总计原策略3/6、候选4/6，两组均142次模型调用，工具144／141次。候选两次文本失败均产生模型自诊断，原策略失败只剩程序报告。不能把诊断完整度计成任务成功。
- **结论**：`CANDIDATE_NEEDS_VALIDATION`。这只是3题的重复结果、未控制推理随机种子；一个配对净增通过尚不足以确认稳定收益。候选保留实验状态，下一步冻结候选后用独立验证任务比较，封存与自动RSI未运行。
- **环境与隔离**：评分器uv下载故障用上游SHA256验证后的相同公开包缓存处理，两个版本配置一致，官方题目／评分器不修改；最终12次全部完成官方验收。首次活跃目录运行发现并行源码变更，整批作废留证；有效实验使用独立冻结源码，各次源／任务／镜像核对无漂移。源码快照169文件可恢复；未改另一对话的记忆／前端实现。
- **检查**：适配专项29通过；冻结整仓首次1409通过、1项因冻结副本缺.gitignore失败，复制原文件后该项复验通过，未解决失败0／跳过0，保留首次XML，不冒称单次1410全绿。离线micro10/10、eval依赖pip check与新增脚本编译通过；日志精确Key扫描0命中。
- **部署与证据**：本轮评测未重载日常8765、未改变生产配置／命令权限，候选未默认启用；其他并行开发的部署状态见下方对应节。临时任务容器与uv缓存服务已结束。报告 `tmp/eval-round1-20261111/report.md`，逐次原始数据在`frozen-experiment`，授权／清单／源码／环境锁在同一证据目录；本轮账单未知，不套用上轮0.08元。

## 2026-11-11 首批公开评测接入（历史基线；当前结果见上节）

- **实现**：`eval/harbor_bridge`将原Runtime接入Harbor 0.25.0；公开终端任务在同一个常驻Harbor容器读写执行，官方verifier独立评分。仅开放run_command／read_context／update_plan。不是用Harbor参考Agent替代自有核心，也不是日常短命命令容器的行为变化。
- **任务冻结**：Terminal-Bench 2.0固定commit `2fd12b88aafdd04a52c298e3940bcb189f9766d6`。元数据筛选39候选，按类别／难度与固定种子选择30题，相关family仅取一个：18开发／6验证／6封存。6道开发试跑事先确定，不按成绩换题；验证／封存未运行，未读取其题目／验收实现优化。
- **本轮结果**：6道事先选定开发题，3通过（Coq证明、金融文档处理、SPARQL）、1有效失败（ARC/Git，32调用耗尽、未交付algo.py）、1评分环境故障（文本编辑，uv下载SSL失败／uvx不存在，pytest未启动）、1资源未跑（QEMU）。保留全部官方原reward，不发布一个混淆覆盖率的总胜率；有效评分4题中3题通过，也不足以外推整体能力。公开试跑126模型／137工具，输入1,330,156、输出31,197 token；前置与事后诊断用量另列，不冒充整轮账单。
- **实跑结果入口**：`tmp/harbor-eval-20261111/report.md`与`summary.json`，保留全部原始失败、判定和模型调用量。此处不将少量子集写成全量榜单成绩；首批运行当时GAIA gated匿名401，后续授权验证见上节。
- **修复的适配问题**：chat忽略TaskSpec.prompt导致原题丢失，现以history完整传入，专项覆盖长于4000字符；修正工具说明误承诺/workspace/work挂载，参数契约与Runtime不变；bash -c保留原cwd。Windows注入独立NO_PROXY会阻断注册表代理发现，现保留操作者现有环境，不改系统代理。
- **证据与费用**：原题／task.toml及全部环境／评分文件hash，实际镜像ID与RepoDigests，Runtime／适配器hash和依赖版本均留存；首次有效模型请求另存，便于查丢题。token与调用量有记录；中转价格未核实，美元费用保持unknown。重跑不覆盖输出目录。
- **故障与自主诊断**：工具报错仍反馈原模型继续；命令GNU timeout、传输超时／取消清理任务环境、调用／批次墙钟有上限。某些原任务verifier下载uv失败却仍写reward=0，分析器保留raw值并用明确未启动pytest的证据单列GRADER_SETUP_ERROR。`eval/analyze_harbor.py`只分析开发题；可用同一模型单独生成只读事后诊断，每失败题至多1次、每批最多6题，不读答案／grader、不改变正式成绩。原Runtime耗尽调用后可能只生成程序事实报告，这是本轮发现的后续预算分配缺口，未改生产策略。
- **验证**：适配／分析专项27项通过；生产venv整仓1343/1343（553.02秒）通过；离线micro10/10，独立eval环境pip check通过。同版本noop reward=0、scripted reward=1、live reward=1；scripted与冒烟均不计公开能力分。源码快照保存142文件；不是整个前端的完整备份。
- **部署与未做事项**：独立`.eval-venv`和`config.local.eval.json`，原config.local.json与生产venv不编辑；eval editable安装刷新了src/agentharness.egg-info中的两个生成元数据文件（requires.txt、SOURCES.txt），不属于源码变更，不重载8765或更改日常命令权限。C盘约7–8GB空闲，QEMU压缩镜像1.3GB超过本轮300MB准备上限，保留原分母记NOT_RUN，不迁移Docker数据。该首批运行未做RSI／长期记忆、候选配对、封存和6条业务端到端专项；后续候选对照与并行用户记忆进展见本计划对应节。
- **入口**：单一方案`eval/micro/PLAN.md`，运行说明`eval/harbor_bridge/README.md`。新依赖／数据／日志优先D盘；现有Docker存储没有迁移。当前目录仍非Git仓库，评测版本号＋哈希＋可恢复源码快照不冒称Git提交。

## 2026-11-11 低负担任务入口、跨会话记忆与受控 Git（当前迭代）

### 机制与取舍

- 不更换数据库或引入第二套框架。`task_options.py` 将4个布尔选项整理为原消息绑定的基础契约；原手填API保留，网页不再要求用户重复填写工程表单。标注宿主推导条件及原始需求，观察不冻结实现细节，独立报告评审不冒充代码测试。
- `user_memory.py` 使用 SQLite 新增 user_memories；确定性提取明确的长期偏好/记住语句，事实为候选。个人偏好默认全局，项目约束限定项目；仅用户消息/手动修改可写，保存精确原话与来源。按范围、偏好和词项相关性选最多8条/2400字符，冻结在本轮配置；编辑/删除使用 revision CAS。不是模型训练、全聊天自动画像、向量语义检索或任务经验自学习。
- `git_history.py` 复用 Dulwich 的 Blob/Tree/Commit 和本地 refs，存于控制面裸仓库；任务基线和结果不是验收认证。与现有 WorkVersions 精确快照交叉核对，复用 staged发布/当前树CAS/displaced保全协议，原工作区不写、无 hooks/shell/remote。回退保留历史并建立新记录，不 reset 历史；未完成恢复日志阻止新任务，已完成日志给下一 Runtime 提供重读现场通知，即使追加 Git 记录失败也不丢通知。
- 原学习/显式验收、恢复累计用量、执行权限和模型协议不变。SQLite新增两表是增量迁移，不重写旧表或旧任务。压缩阈值256k为可调整起点，不声称优于128k；1M窗口/32k近期保留/单次输出上限不混淆。

### 当前证据与验收

- 新专项46项通过；覆盖简化选项/原契约兼容、请求幂等、范围隔离、源消息绑定、编辑删除/重启、临时要求与凭据拒收、真实Git对象/差异/新增删除、CAS不覆盖新改动、活动/待恢复阻断、损坏快照及恢复后记录失败故障注入。
- 有界真实 DeepSeek：两独立会话，第一会话明确记住随机验收标识，第二会话在无第一会话历史时利用注入记忆写文件并回读，程序核对字节；真实Git基线恢复后文件撤回且当前副本保留。最终记录见 `tmp/personalization-20261111/live-release/verification.json`。不是广泛个性化效果或复杂开发质量证明。
- 原生 Ego 网页操作已覆盖勾选后提交、记忆查看/编辑/刷新/删除/添加、Git差异预览和确认恢复；隔离8766、脚本模型、未写生产测试消息。390px左右DOM无横向溢出；截图因最小化与CDP超时未完成，不称视觉验收通过。见 `ui-verification.json`。
- 合成上下文约205096估算tokens：128k触发归档、256k不触发；原历史不变，旧用户文本在请求或归档中均可找回。只证明阈值行为，未做真实长任务质量/延迟/成本对照。
- 首次整仓用系统GBK读取两处旧测试的UTF-8 summary失败；定向以 `-X utf8`复验通过，没有放宽产品断言。中间代码复查期间的未冻结整仓不作为最终验收。最终冻结整仓、离线微评测和生产保全见本节末尾最终状态。
- 证据集中 `tmp/personalization-20261111`。生产原10表/11会话/33轮及331个原文件已备份；启动前没有活动或待恢复任务，8765未监听。新版已在最终验证后加载，不自动开启Docker命令或重放旧任务。

### 最终状态（2026-11-11，已加载）

- 最终冻结整仓 **1389/1389**，0失败/错误/跳过；146个源码、前端、测试与微评测相关文件前后无漂移，pytest耗时690.62秒。新增专项 **46项**；离线微评测 **10/10**、TypeScript/Vite构建与pip check通过。
- 最终有界实模 **4次模型/2次工具，8.01秒**：跨会话记忆原样传递、写入回读与Git基线回退均程序核验通过。两轮会话互不共享聊天历史，测试只在隔离storage，未写生产偏好或记忆。
- 日常8765原先未监听；原10表/11会话/33轮逐行保全，全部原会话与原轮次HTTP可读，分支额外1条继承显示单列。331个原文件中330个字节不变，仅preferences.json有预期的compact_tokens **128000→256000**；1M窗口/32k近期保留/其他设置不变。新增两表为空，不扫旧聊天、不重放旧任务，生产测试消息/模型请求均0。
- 新版已启动并核验实际JS资源 `/assets/index-zA0k6XtB.js`。执行仍未开启（validated=false，无自动Docker探针），并发2/当前0；不是把有源码视为执行权限已经开通。服务保全见 `service/acceptance.json`。
- 原生网页在最终后端重启后再次完成Git预览与恢复、记忆读取；四个选项有独立可访问名称，必填目标表单0个，390px左右DOM无横向溢出。8766测试服务与自建浏览器空间已关闭。截图超时仍列NOT_VERIFIED，不冒充视觉质量验收。
- 失败实验均保留：首次系统GBK测试读取失败；中间两处恢复测试因源码变动触发既定保护，不作为通过；第一次部署核对把继承显示并入33轮，已改为逐会话原始ID集合核对，未修改产品数据或放宽原33轮保全要求。最终命令：`.venv\Scripts\python.exe -X utf8 -m pytest tests -q --basetemp=tmp/personalization-20261111/release-regression/pytest-temp --junitxml=tmp/personalization-20261111/release-regression/junit.xml`。

## 2026-11-08 可抛弃执行环境与同任务续接（生产执行状态）

### 本轮机制与取舍

- 在自有 Runtime 内增加 `execution_journal.py`，不另建调度框架／数据库。**控制面与执行面分离（Control/Execution Plane Separation）**：检查点、会话、收据、累计预算与修复账本位于容器外；只挂载会话 work，容器根文件系统／临时目录／进程不持久。每条前台命令仍使用独立短命容器；“第 N 代”是本轮执行环境绑定的逻辑代次，不是一个常驻容器。
- **写前意图与持久结果收据（Write-Ahead Intent / Durable Receipt）**：执行前保存 session／turn／call_id／generation／参数及命令哈希／不可变镜像ID／精确容器名。先保存 prepared，再保存 running 才可启动；原始结果先落盘，规范化结果再落盘，最后 Runtime 消费并推进批次游标。不是完整 Event Sourcing，也不承诺任意 shell 的 exactly-once。
- **按执行证据恢复（Effect Reconciliation）**：prepared 可执行，但原工具次数不重复计费；completed／已确认清理的 raw_received 只消费，不重跑；running／清理不确定保持原 tool_inflight 与 WAITING_USER。显式清理旧环境后，未知执行变成 `command_failed/cause=execution_interrupted`，明确 work 可能有部分改动，由原模型读取文件和日志再自主修复，不凭空认证成功。
- **代次重绑定（Generation-based Rebinding）**：`ready → discarding → ready(next generation)`；失败记 blocked。保持同一个 turn、work 路径、镜像ID及原用量；丢失前台结果时，已知执行时长或原截止时间预留随消费检查点仅记账一次，不将中断当作免费时间；请求ID跨重启幂等，未完成替换必须重试原请求，禁止旧请求回滚新代次。替换不自动开始任务；网页明确“替换执行环境（保留任务）”，完成后“恢复本轮”。不接受任意路径、镜像或权限参数。
- **单写者租约与会话级互斥**：替换占用原 RunLease；同会话不允许活动任务或同时恢复／排队执行，其他会话继续调度。仅清理本轮持久记录的容器与目标会话进程，不按全局名称批量杀容器。后台进程增加 turn／call／generation／命令哈希，重启后 unknown_after_restart 需显式核对清理；已捕获日志保留，旧进程不会复活。
- **确定性基础设施反馈**：恢复后，在完整工具批次之后给原模型注入一次持久的环境变更通知，提示旧后台进程／临时文件不存在、work 与预算保留；再次暂停恢复不重复通知。同步增加观察员 scope_revision，旧环境建议不能越过新鲜度检查；不额外创建“沙箱修复Agent”。
- 不快照整个任意 work，不恢复内存／PID／容器内安装的包，不做跨机器迁移；work 删除或宿主盘损坏不在本机制恢复范围。Python 独立验收仍使用原验收版本与 CommandExecutor 接口，本轮命令收据追踪面为 run_command／start_process；不宣称所有外部副作用已覆盖。

### 验证与证据

- 新增 **43 项**专项全部通过；最终整仓 **1343/1343 PASS**，失败／错误／跳过均0，**148 文件冻结无漂移**，耗时 630.72 秒；离线微评测 **10/10 PASS**、前端 TypeScript／Vite 构建与 pip check 通过。专项另验证：环境通知跨暂停只投递一次、观察旧 scope 失效、丢失命令结果时已知时长／未知预留时长仅记一次。
- **E3 真实 DeepSeek＋Docker**：最终一次有意中断任务，5 次模型、6 次工具、恢复1次到第2代环境；原命令持久记录只有1条、计数文件为1，数据修改时间不变，模型实际读取3份原文件并写出可检查报告。中断期间未知前台时间按原120秒预留保守记账，不当作免费或实际收费，预算没有重置。这是单次有界恢复实验，不是开放长任务胜率或性能提升证明。最终证据 `live-deepseek-docker-verified/verification.json`、`receipt-audit.json`、`run/artifacts/recovery.md`。
- 原生沙箱浏览器在隔离服务验证“暂停→替换→同轮恢复→刷新回看”，代次2、工具仍1、模型2次；桌面／手机截图复核、无脚本异常或页面横向溢出，测试服务正常关闭；开发者为协议替身，不冒称实模网页使用。真实控制进程死亡／孤儿清理证据 `controller-crash-docker-verified`，可复跑 Docker 验收脚本结果 `real-docker-verified/report.json`。

### 日常服务与数据保全

- **代码已完成；本轮日常8765未重载**：运行策略明确拒绝自动重载命令，没有尝试换方式绕过；旧服务保持运行，不把隔离测试服务或磁盘新版当成日常新版已加载。需操作者在自己的终端重启现有项目服务后加载本次代码。
- 重载前只读复核及 SQLite 一致性备份已完成：11会话／33轮／10原表／363持久文件；原配置、搜索及偏好哈希留存。日常执行开关仍未开启，本轮生产模型请求0、旧任务重放0；不因 Docker 验证通过自动给已有服务开放命令。
- 当前权威证据：`tmp/disposable-sandbox-20261108/verified-regression`、`service`、`reload-policy-block.json`；此前 `final-regression`／`release-regression` 均为开发主动中止，不作为最终验收。
- 已有真实 Docker 有界实验覆盖完成命令的消费崩溃窗口、执行中断保留部分文件、目标会话后台清理／另一会话不受影响；另有真实控制进程直接退出后，重建注册表、识别存活孤儿容器并清理、保留日志、同轮续接且计数仍为1。协议故障注入另覆盖清理失败、引擎不可用、收据落盘失败、替换幂等及恢复竞态。
- 首次 Docker 探针曾为 BLOCKED；稍后同上下文复验已可达并通过真实容器验收，本轮未启动服务、未调整权限或全局 Docker 配置，初始失败证据保留。首次专项4项因新会话身份未写入检查点而失败，已补 session_id 持久绑定与拒绝串会话；另一次测试空 content 断言失败已修正。开发复核补充环境变更通知时先后主动中止过两次隔离整仓回归（分别补环境通知与未知命令时间保守记账），保留日志，不计为最终通过。
- 全部证据集中 `tmp/disposable-sandbox-20261108`。可复跑真实 Docker 验收：`.venv\Scripts\python.exe scripts\verify-disposable-execution.py`，默认新建时间戳证据目录；没有本地 Linux 引擎或本地镜像时明确 BLOCKED，不拉镜像、不降级宿主执行、不更改日常服务命令权限。

## 2026-11-08 证据约束修复、观察新鲜度与预算续接（已验证并加载）

### 本轮路径取舍与程序边界

- 程序不猜“是否值得继续”。`RepairGuard`记录工具／规范化参数／错误码／相关文件已观察版本的失败指纹：同指纹第3次停止，A/B循环和成功轮询不清账；所有不同纠错累计最多12次，防止随机换参无限试。更换策略、新回执或新文件版本均**不是语义进展证明**。未知工具名称统一计数；未知副作用、权限和未验证执行器仍停止，不自动重放。
- `recovery_scope`给出模型修正／授权替代或操作者处理／先核对实际结果；`repair_state`给出重复次数、累计失败、剩余边界与停止原因。模型决定下一方法及依据，不通过文本声明获得权限或追加预算。认证／密钥／配额／必要工具和容器配置没有授权替代时应报告操作者阻塞。
- 观察员只在确有重复／循环的失败或既有计划／产物／新观察节点触发，普通不同纠错不单独触发失败观察。反馈核对**引用证据的实际SHA256**与当前计划，允许无关文本写入；相关文件改变／消失则过期。目录回执或未知依赖不足时仍保守处理；命令可能修改多文件（失败也可能有副作用），仍用粗粒度scope_revision失效。不是全量依赖图或语义冲突判定器。
- 普通网页新任务默认48 steps／48总模型请求（含观察）／120工具／1200秒／131072累计输出，单次请求仍120秒、最多16384输出；CLI和显式自定义limits不变，原模型1M上下文／128k压缩偏好未改。这是预算上限，不是实际消耗。
- **预算续接仅覆盖普通general-chat、无delivery契约、ready/model_received安全边界**：预算耗尽记PAUSED，保留未执行工具批次游标及已完成回执。网页“追加一份预算并继续”每次追加最初一份总预算，最多3次；原模型／工具／输出／时间、修复失败账本均累计，不增单次／上下文／权限／修复上限。SQLite事务保存授权与排队，checkpoint_saved_at＋收据链校验消费；重复请求不重复追加。已授权但Runtime消费前崩溃，显式恢复消费原授权。旧终态、截断输出、未知副作用、独立评审／Python验收／学习流程不自动获得续接。

### 验证与证据

- **E2**：新增34项；最终冻结整仓**1300/1300**（0失败／错误／跳过），145文件无漂移，470.56秒。覆盖不同纠错超过3次、同参／A-B循环／随机换参止损、成功轮询不清账、相关版本、观察相关／无关变更、显式预算与批次游标、跨重启授权消费、幂等和权限不放宽。定向208项、修订后专项71项及预算／偏好42项通过。
- **E3：真实DeepSeek小型修复链**：故意读取缺失文件后，自主发现正确文件并实读口令，生成文件经程序核验；6次模型、5次工具，1次预期失败，COMPLETED。不是复杂长任务质量基准。
- **E3仅观察员组件**：真实off观察员2次请求，累计2.688秒；脚本开发者在其分析期间写入无关文件，建议仍送达、回应并修订预置冲突。不是双实模自主协作。
- **隔离网页E2**：真实点击预算追加、刷新前后同turn继续、累计2模型／1写入／恢复1次；桌面与390px手机无异常／溢出，原生Chromium沙箱，8766优雅退出。离线微评测10/10、pip check、TypeScript/Vite构建通过；测试消息没有进入生产。
- 首次冻结整仓3处旧预算断言失败、微评测旧LIMITED断言及一次测试夹具索引错误均保留；已同步为新PAUSED契约并增强检查点未自动加额断言，未篡改历史结果。证据总入口：`tmp/repair-policy-20261108/summary.json`；最终整仓`final-regression/regression-summary.json`、实模`live-repair-final/verification.json`与`live-observer-final/verification.json`、网页`ui-verification.json`。
- 8765已在空闲及无待恢复任务时备份后加载：11会话／33轮、10原表／363原文件与模型／搜索／偏好逐项不变。根／索引／偏好／任务事件／原学习会话及实际JS资源核验通过，生产新增请求0、执行未开启。当前进程见`service/process-after.json`，完整保全见`service/acceptance.json`。
- 保留Runtime所有权，无新依赖／数据库表／通用策略框架；复用既有检查点、存储、独立检查与异步反馈机制。本轮不是沙箱可抛弃恢复实现，不推进RSI／长期记忆。

## 2026-11-06 运行中过程观察反馈链（已验证并加载）

**只做过程反馈，不动沙箱**。用户后续范围收敛为本链路与沙箱丢弃／恢复两项，不自动推进后者。

### 目标、触发点与主开发态度

- 固定结果而非路线：网页填写 goal、criteria、non_goals；提交冻结，重试／恢复不能偷换目标。技术细节与阶段步骤可在探索后用原 update_plan 调整。程序判断“出现值得检查的事件”，模型判断“证据是否提示方向问题”，不能把触发规则称为程序已经理解任务正确性。
- 程序触发：首次实际产物／执行，动态计划改变，连续两次工具失败，累计四项新观察；进程状态轮询、上下文读取、反馈回应等不制造新节点。最多3次检查，防止初版演化成无限反思。
- 独立异步角色有界取证：最近最多8条实际工具回执（每条最多1800字符）；write_file／edit_file 另冻结授权文本路径前40行／1800字符及实际文件 SHA256，不替主开发登记“已读”。目录先展示，再通过仅有的 inspect_observations 读取最多3条冻结证据，第二次请求 tools=[] 输出 JSON。每检查最多2请求／1取证，最多2条建议；没有明确问题就不注入消息。
- 建议有来源与证据ID，不是用户命令或审批。respond_to_observation 记录 adopt／defer／reject 和理由；可依据用户目标、当前证据与依赖关系反驳／延后。不要求盲从，不把未回应升级成任务失败，也不把采纳自述冒充修复证据。

### 编排、预算与恢复

- 新 src/agentharness/observer.py；Runtime 只在完整批次边界修改计数／投递／启动下一观察；后台只等待 provider 并写独立收据，不并发修改主任务消息、检查点或预算。已有人工补充通道不冒用。
- 同一 endpoint/model 的独立 provider，reasoning_effort=off，仅角色内生效。每请求最多1024输出 token／15秒，输入估算＋输出不超过 min(6000, 原上下文上限)，仍受原单次与总预算约束。不引入新模型服务／新依赖／新表。
- 先预留 calls／steps／输出，再启动异步请求；留下至少2个主开发请求位与输出余量。已知合规 usage 结算，未知保守扣预留。到任务终点取消尚未完成的观察，不等待观察来决定主开发是否完成；观察无效／连接失败只留记录。
- 检查点存 observer_contract／observer_state；响应收据、开发回应按稳定ID落盘。恢复消费已保存收据而不再次请求；丢失在途响应不自动重放，预留输出不返还、未知时间保守计入。已送达反馈 checkpoint 先于审计，恢复不重复注入。主任务原有不明副作用恢复限制不变。
- 观察快照与新写入修订／观察窗口／候选文件当前哈希核对，不投递明显过期建议；同一依据内容与建议去重。实际值属于范围内证据，不证明全工作区正确或外部事实属实。

### 参考与证据

- Pi agent-core 官方 steering/follow-up 消息生命周期：借鉴运行边界注入，不移植它中止其余工具调用的策略；本项目完整批次结束后接收。来源：https://github.com/badlogic/pi-mono/blob/main/packages/agent/README.md 。
- ReAct 原论文（Yao et al., arXiv:2210.03629）：借鉴 action→observation→decision 的只读取证闭环，不公开或要求模型隐含思维链；没有完整框架依赖。来源：https://arxiv.org/abs/2210.03629 。两项已在本轮通过 web 读取。
- **E2**：新增38项专项通过，覆盖过程送达、采纳／延后／拒绝、无建议静默、过期／去重、预算、取消慢请求、未知请求不重放／收据续接／不重复投递／目标冻结。最终冻结整仓1266／1266通过（0失败／错误／跳过），141文件前后无漂移，耗时531.14秒。
- **E3仅观察员组件**：live-observer-valid/verification.json，真实 DeepSeek flash、off 思考、2次观察请求（取证→判断）发现预置报告与目标的直接冲突；脚本开发者在交付前收到建议、回应并生成修订。不是双实模自主开发验收、真实日常故障或普遍质量提升。
- **隔离网页 E2**：ui-verification.json，原生沙箱 Chromium，实际填写／提交／查看反馈和回应／刷新／桌面及390px手机检查，无页面异常／横向溢出；脚本模型，测试服务8766已优雅停止。未向日常8765发送测试消息。截图已打开检查。
- 离线微评测10／10、pip check、TypeScript／Vite 构建已通过。首次整仓运行被主动中止以修正测试替身缺失 read_file 必填参数，不冒充产品故障或已完成整仓验证；全部初始实验保留。
- 总证据目录：tmp/process-observer-20261106。最终证据见 final-regression/regression-summary.json、observer-verification.json 与 summary.json。日常8765空闲备份后重载（launcher39464／listener33516），11会话／33轮、10原表／363原文件及配置／搜索／偏好逐项不变，原学习会话可读；生产新增测试消息／模型请求／旧任务重放均0。HTTP根／索引／偏好／任务事件及实际JS资源均通过，当前任务0／2，execution_validated=false，不自动开放命令。

## 2026-11-06 第二步：开发／独立评审闭环（已验证并加载）

**本轮只推进第二步**：在现有 Runtime 上增加可选的独立内容评审角色，不搭建另一套执行循环。暂定 Markdown 报告领域；Python 冻结 unittest、普通聊天和学习契约保持原行为。没有边写边评的并行开发、浏览器评测 Agent、远程调度、沙箱替换、完整事件溯源、RSI 或长期记忆。

### 成熟机制与本地取舍

- 参考 LangGraph 官方《Workflows and agents》的 **Evaluator–optimizer** 模式：生成、独立评价、反馈修订；只借鉴工作流机制，不引入 LangGraph 依赖。原文缓存为 `tmp/independent-review-20261105/reference-langgraph.txt`，出处 `https://docs.langchain.com/oss/python/langgraph/workflows-agents`。本次 Anthropic 长应用 harness 原文重取失败，不补写未核实的新细节。
- 结构化响应使用 DeepSeek JSON Output 接口模式（本次真实请求已验证）：`response_format={"type":"json_object"}`，仅评审 provider 开启；接口指南 `https://api-docs.deepseek.com/guides/json_mode`。JSON 模式只约束输出语法，不替代宿主 schema／引用校验。保留自有 Runtime／存储接口，无新依赖、数据表或全局模型配置变更。

### 实际主链路

```text
用户冻结交付路径／标题／1–6条评分标准／0–3次修复
  → 开发 Runtime 提交候选文件
  → 程序硬检查（文件、UTF-8、标题）
  → 独立 provider＋独立上下文（无工具、无开发历史或自我评分）
  → 宿主解析 JSON、核对每项分数／原文行号／精确引用
  → 所有项目均≥3/4＋候选哈希未变，才允许提交通过
  → 未通过：程序反馈具体问题与下一候选路径 → 原预算内修订再提交
```

- `src/agentharness/review.py`：完整候选只读快照、冻结 rubric SHA256、每项 0–4 分、全部≥3 才通过（不取平均）；每项需 1–8 行内的精确原文引用与反馈。最多 64 KiB／2000 行，不截断评分；超限或上下文不足明确 NOT_RUN。评审不是外部事实核验或通用业务正确性证明。
- 原 outputs 不可覆盖。初稿 `outputs/report.md`，有界修订由程序指定 `outputs/report.review-2.md` 等路径；保留旧候选和每次请求／响应／判决，评分标准不变。模型不能任意改验收目标或回写历史产物。
- `Runtime.finish_candidate` 编排 Gate→Review→Repair，评审计入同一 calls／steps／wall time／output 上限，单次输出最多 min(8192, 本轮单次上限, 剩余额度)。无评审工具调用、隐形扩量或自动评分重试；异常／无效 JSON／假引用不认证通过，供应商失败不冒充产物失败。
- 检查点新增 `review_inflight`／`review_received`：收到并持久化的评分可续接、不重复付费调用；未知在途用量保守记账并停止，不自动重放。恢复也校验整个冻结交付契约，不能中途改评分标准。完成前重新核对候选 SHA256，修改后旧评分失效。
- `ChatManager` 只在用户开启时建立第二个独立 provider（当前仍是同一模型配置／供应商，并非不同模型来源）；生产评审开启 JSON 模式，普通开发请求不变。网页“交付检查→独立内容评审”可设置标准／修复次数，结果显示每项分数、反馈、原文行号、候选路径和哈希。

### 验证与证据等级

- 新增 **44 项**专项全部通过，涵盖独立上下文／无工具、硬 Gate 优先、评分完整性、假引用拒绝、修订版本化、哈希失效、预算、取消、暂停恢复、未知用量不重放、冻结契约与 JSON 输出模式。最终整仓 **1228/1228 PASS**，失败／错误／跳过均为 0；**138 文件冻结无漂移**，耗时 431.45 秒。离线微评测 **10/10 PASS**、前端构建和 pip check 通过。
- 首次整仓 1224 passed／1 failed；并行专项也在既有 0.8 秒真实墙钟用例失败。生产预算与策略未改。旧 Runtime／新 Runtime 交替对照均可通过；为消除本机文件落盘对极短截止时间的干扰，仅将该测试夹具总窗口由 0.8 改为 2 秒、模拟阻塞由 1 改为 3 秒，仍要求同一预算内 3 次模型调用／1 次工具／真实超时诊断、总耗时<2.3秒。未删断言；最终完整冻结复跑结果如上。对照证据在 timeout-baseline-comparison/results.json，旧窗口两次全回归失败均保留。第三次全回归跨越约12小时，学习协议替身调用出现3620秒日志间隔并正确转 LIMITED，另一个子进程测试记录了负36545秒的剩余超时；精确OS原因未确定，证据在environment-interruption.json，这次环境中断结果保留且未修改这两项测试。开发初期另发现不可覆盖产物与大文件 fixture 越过 write_file 参数上限，分别以版本化候选和显式大文件夹具修正，不放宽工具边界。中途失败日志均保留。
- **E2 修订闭环**：独立评分 FAIL→开发创建新候选→复评 PASS；真实文件、6 次模型协议调用／2 次工具调用、1 次修复，原稿保留。真实原生沙箱浏览器完成网页设置／提交／修订／评分／刷新回看；桌面及手机截图人工复核，无页面横向溢出。模型为协议替身，测试服务与生产隔离，退出为正常关闭。
- **E3 实模评审**：最终使用真实 DeepSeek 高思考，开发 3 次＋评审 1 次模型调用、2 次文件工具调用，完整产物和两项原文证据通过，COMPLETED；输出实际记账 4926 token。该任务首次即满足标准、没有发生实模修订，不将 E2 修订冒称 E3，也不以单次任务称普遍质量提升。
- 实模失败也保留：未启用 JSON 模式时一次评审 JSON 结构损坏，被程序拒绝；同配置有限重试实验遇到连接失败。补上供应商结构化输出后，最终有限任务通过。不是隐藏失败后只保留成功，更不据此计算能力胜率。本轮模型 API RUN；未进行容器执行验收、未开启生产命令工具。

### 加载、保全与使用

- 空闲确认与 SQLite backup／完整性校验后，重启本项目日常 8765。当前 launcher **31056**／listener **31772**；原 **11 会话／33 轮、10 张表／363 个文件**、模型／搜索／偏好哈希不变，全部原会话与学习接口只读复核通过。无新增表、生产测试消息／模型请求／旧任务重放均为 0；2 并发位和原 16,384／65,536、120／600 秒预算不变。
- 使用：刷新页面，勾选“交付检查”，再勾选“独立内容评审”；填写目标 Markdown 和可判断的评分标准后发送真实任务。没有勾选时保持旧行为。可以让它写包含具体动作、对象和验收判据的计划，观察评分与引用；若未通过，观察程序指定的新版本和有界修复，而非只看模型口头完成。
- 代码入口：`review.py`、`Runtime.finish_candidate`、`sessions.py`、`provider.py`、`frontend/src/Delivery.tsx`。证据集中于 `tmp/independent-review-20261105`（11月5日开始，11月6日完成）：`review-verification.json`、`live-json-mode/verification.json`、`ui-verification.json`、`ui-desktop.png`／`ui-mobile.png`、`final-regression-v4/regression-summary.json`、`service/acceptance.json`、`source-changes.diff`。

**简历技术口径**：Generator–Evaluator 工作流、Rubric 驱动 LLM-as-Judge、结构化输出与程序校验、候选版本／评分绑定、预算内反馈修订、检查点防重放。这里只是受控双角色工作流，不是多个自主 Agent 的分布式平台。下一阶段再讨论沙箱可替换恢复，先不执行。

## 2026-11-05 第一步：执行／持久状态接口边界（已验证并加载）

**范围**：只完成本轮约定的第一步。原有会话本来就在容器之外，本次不重新搭建整套系统，而是把 Runtime 直接负责的持久化收口，并明确可替换执行器契约。不新增依赖、数据库、评测 Agent、自动语义 Router 或云服务。

### 当前调用链与工程边界

```text
ChatManager / SessionStore（原有 SQLite 索引、会话与有界调度）
  └─ Runtime（模型调用、工具决策、累计预算与恢复语义）
       ├─ RunStateStore → LocalRunStateStore（检查点／审计／Runtime JSON 记录）
       └─ ToolDispatcher → CommandExecutor → DockerWorkBackend（仅挂载 work）
```

- 新增 `src/agentharness/run_storage.py`：Runtime 的检查点、请求上下文、messages/usage/summary、失败记录和审计追加均经存储接口；保留原目录和 format=1，不迁移会话。适配器复用原 `atomic_json` 和 OS `RunLease`，恢复先取得单写者租约再重读检查点。
- 新增 `src/agentharness/execution_contract.py`：用 Protocol／TypedDict 明确执行器的就绪状态、清理反馈、命令参数及实际返回字段；Docker 镜像、创建／探测／销毁仍由后端管理。Runtime 不负责创建容器，现有长进程 ProcessRegistry 生命周期保持独立。
- 新增布局约束：work 与持久 run root、只读 inputs 均不得相同或互为祖先／后代；模型调用和目录创建前失败。存储失败不回退到 work、不伪装完成。执行结束／丢弃不意味着会话数据被删除；恢复须显式重新绑定执行器，不重放已完成命令。
- **尚未抽象的部分**：上下文归档、产物、输入副本与控制标记仍使用本地持久根；这不是纯远程存储适配器或完全无状态控制面。审计有 seq/time，但检查点仍是恢复权威；日志尾修复不是完整 Event Sourcing，未新增自动重放。

### 验证、证据与部署

- 新专项 **21/21 PASS**；与短超时用例合跑 **22/22 PASS**。最终整仓 **1184/1184 PASS**，失败／错误／跳过均为 0；本次实际枚举的 **136 个文件**（含新增源文件、测试、前后端及评测／启动脚本）回归前后无漂移，耗时 500.39 秒。离线微评测 **10/10 PASS**，`pip check` 通过。
- 可观察故障注入：写产物 → 执行完成并丢弃模拟环境 → PAUSED → 显式绑定新执行器恢复 → COMPLETED；共 4 次模型协议调用／3 次工具调用，原命令仅开始 1 次，报告内容与工作文件修改时间不变，累计预算未清零。清理不确定时 FAILED，但已保存记录／产物保留；并验证单写者租约、布局拒绝与存储故障不回退。
- 首次兼容测试的短墙钟用例失败，定位到抽取后额外重复的路径检查／目录 I/O，移除重复检查但保留原子写自身的路径校验；未放宽测试时间或删除断言。首次失败、复验和最终冻结日志均保留，不用中途通过代替最终回归。
- **证据级别 E2**：模型与执行器为测试替身，真实文件与 Runtime 恢复。独立真实 Docker 探针为 **BLOCKED**（当前 engine/image unavailable）；没有启动 Docker Desktop、宿主执行兜底或生产命令工具。模型 API 本轮 **NOT_RUN**；不将替身测试称为真实容器容灾或实模质量提升。
- 部署检查时 8765 原服务未运行、端口可用且数据库无活动／待恢复轮次；先 SQLite backup 完整性校验与配置备份，再用项目 `.venv` 启动相同 8765／2 个并发位，未传 execution-image。当前 launcher **36992**／listener **38024**；根页、索引、偏好、任务事件、原会话与学习接口通过只读复核。
- **11 会话／33 轮、10 张原表、363 个原有文件**及模型／搜索／用户偏好哈希不变；未新增表、生产轮次／模型请求／旧任务重放均为 0。原 16,384／65,536 输出与 120／600 秒预算不变。
- 代码与验证集中于 `tmp/runtime-boundaries-20261105`：`source-changes.diff`、`boundary-verification.json`、`final-regression/regression-summary.json`、`offline-micro/report.json`、`docker-probe.json`、`service/acceptance.json`。真实 Docker 与真实模型未运行部分如上，不沿用旧日期结果。

**技术名词**：依赖倒置（端口—适配器）、控制／执行生命周期解耦、持久状态外置、单写者租约、显式恢复与副作用不重放。已增量登记 `docs/技术证据表.md` 的一行 E2 证据。下一阶段再讨论独立评测角色；本轮不提前实现，RSI／长期记忆仍后置。

## 2026-11-05 调研输出预算校准（已部署，当前状态）

### 本轮故障定位

用户截图对应 turn `8a56c1a460a644b0b5e1a46a16812608`。原记录 12 次工具均成功，累计约 79.719 秒、8 次模型、7,832 个输出 token，远未达到原 300 秒/24,000 token 整轮额度。第 7 次请求的 finish_reason=length，恰好消耗 4,000 个输出 token（含 2,884 个 reasoning token）；随后无工具诊断又在 1,200 token 处截断（含 1,013 个 reasoning token）。实际故障是**单次响应上限与高思考共用额度，诊断额度同样不足**，不是工具故障，也不是已经耗尽全部累计预算。原始用量提取见 `tmp/chat-budget-20261105/observed-failure.json`。

### 调整范围

- 只调整 ChatManager 的默认网页轮次：单次输出 4,000 → **16,384**，累计输出 24,000 → **65,536**，单次请求等待 60 → **120 秒**，整轮 300 → **600 秒**。24 次模型/60 次工具不变；不是每次请求固定消耗上限。CLI 的 Limits 默认值和显式传入的每轮限额不变。
- 诊断输出按本轮单次额度适配，最大 4,096；旧 4,000 单次配置仍用 1,200。诊断预留始终扣自同一累计额度，最多保留总输出的四分之一；时间仍从同一整轮预算预留最多 30 秒，不追加隐藏调用额度。
- 未配置模型的**本地上下文回退值** 24,000 → 64,000，以容纳更大的输出预留与已有工具协议；这不是供应商容量声明。对已有较小模型窗口，仅默认网页输出按有效窗口四分之一适配（最低保留原 4,000 上限），不改窗口/近期保留设置；明确传入的运行限额仍严格校验。当前用户配置的 1,000,000 上下文、128,000 压缩阈值、32,000 近期历史、高思考保持不变，对该模型的新单次上限为 16,384。
- 原 finish_reason=length 仍停止，不执行不完整工具参数，不自动拼接重放，不改成成功。旧失败轮次、配置和用户数据保持原样；新默认冻结到新轮，旧轮不会追改预算或自动续跑。

### 验证与当前部署

- 已新增 7 项参数化回归，覆盖长输出/思考记账、新诊断预算及原总额、截断工具不执行、CLI/显式限额不变、既有小窗口与 100 万窗口配置保全。
- 最初提高输出后发现默认/已有小窗口与输出预留冲突，已通过默认上下文协调和仅默认输出适配修正。Windows 测试另暴露既有测试默认按 GBK 读取 UTF-8 summary，最终测试仅通过进程级 PYTHONUTF8=1 修正执行环境，不改系统设置、不删除断言；失败日志均保留。
- 2 次隔离真实 DeepSeek 复验：使用原第 7/8 次请求的完整保存上下文，高思考不变，只提高输出上限。主请求返回完整 web_fetch 调用（2,749 token，未执行工具）；诊断正常结束（1,774 token，1,171 字正文），均无截断。主请求本次低于旧上限，结果非确定性，不能将其当作超过 4,000 token 长输出实模证据或整份城市调研已完成；超过旧上限的记账/放行有协议测试覆盖。生产会话未提交测试消息。
- 最终专项 **142/142 PASS**；整仓 **1163/1163 PASS**，无失败/错误/跳过，129 个冻结文件在 408.8 秒回归前后无漂移。证据为 `targeted-utf8.xml` 与 `final-regression-utf8/regression-summary.json`，不是此前中途失败的回归结果。
- 已重新确认空闲、备份并重载日常 8765：当前 launcher **66900** / listener **51492**，后台日志在本轮目录。新接口确认 16,384 单次、65,536 累计、120 秒请求、600 秒整轮；真实浏览器确认同样参数和当前 0/2 调度，无异常。
- 重载前后 **11 会话 / 32 轮、10 张原表、346 个原有文件**逐项哈希不变，配置/搜索/偏好不变；1 个学习会话及全部原会话可读，本次未新增表。SQLite backup API 备份完整性通过。生产新增轮次/模型请求/旧任务重放均为 0；上述 2 次实模复验只在隔离调用中进行。
- 代码、失败日志、最终测试、实模与重载证据集中于 `tmp/chat-budget-20261105`。**本次预算更新已经加载，新一轮生效**；下方同日首次重载的 300 秒/旧进程为历史记录。原失败记录不改写、不自动重跑。

## 2026-11-05 日常后端首次重载记录

用户找不到原服务终端并明确要求自行加载后端。本次重新核验项目归属和空闲状态后，正常停止旧 listener 57336（原 launcher 54204 随子进程结束退出），通过项目 .venv 在后台启动 8765；当前 launcher 70224 / listener 71624，参数 `--max-concurrent-tasks 2`，未传 execution-image，不再依赖原终端。**11 月 4 日完成的调研/可读表格、工具自主修正与超时诊断、受控任务并发代码现已加载到日常后端。** 此状态替代下文各历史专节中的“未重载/审批阻塞”部署结论，不改写其当时记录。

### 本次重载验证与数据保全

- 启动前确认无 RUNNING/QUEUED/PAUSED/WAITING_USER/INTERRUPTED 轮次；129 个冻结源码/测试/前端/依赖文件与 `tool-recovery-20261104/final-regression-v2/freeze-after.json` 完全一致。沿用该冻结版本 1156/1156 整仓回归证据，本次不重复完整回归，也不向生产模型发送测试消息。
- 使用 SQLite backup API 新建完整性校验通过的数据库备份，另备份当前配置、搜索配置和偏好。重载前后 **11 个会话、31 轮、8 张原始表逐行哈希、323 个原始运行/输入/工作/分支文件及三份配置/偏好哈希均不变**；1 个学习会话和全部原会话接口逐一可读。
- 新版仅按既有迁移创建空 `task_events` 与 SQLite 内部 `sqlite_sequence` 表；`/`、`/api/index`、`/api/preferences`、`/api/task-events` 均 200。调度器为当前 0/2、同会话串行、无错误，总时间仍为 300 秒，命令工具仍未启用。
- 真实浏览器打开日常 8765 与原调研会话，确认“任务 · 0/2”、会话加载完成且无页面横向溢出；截图已打开检查。原失败轮次按原样保留，不补造最终答复。新一轮消息才使用新版行为，未自动重试、恢复或重放旧任务；本次生产模型请求 0 次。
- 本轮证据与后台日志集中于 `tmp/backend-reload-20261105`：`acceptance.json`、`ui-acceptance.json`、`before.json` / `after.json`、`source-freeze.json`、`backup/`、`launch.json` / `process-after.json`、`backend.stdout.log` / `backend.stderr.log`、`ui-reloaded-research-loaded.png`。后台运行不等于开机自启；本次没有新增系统服务或计划任务。

## 2026-11-04 工具失败后的自主修正与超时诊断

### 当前状态与本轮范围

用户要求修复“整理可下载文档时 export_document 第一处错误就停止”，并区分工具基础设施与模型自主处理。已在同一 Runtime 中实现可修正错误反馈、有限尝试后的诊断收尾、程序总超时内的诊断预留。没有引入第二套 Agent、自动原样重放、增加全局预算或修改评测 baseline。当前 8765 生产后端仍未重载；此前停止/启动被自动审批策略拒绝，本轮没有绕过此阻塞。隔离测试服务与原会话分开。

原失败 turn `831de57bb2b1437db5fe217cedb8606d` 的确只执行 1 次工具：`export_document` 参数 path 为裸文件名 `AI应用开发_求职城市建议_工科二本_20261104.docx`，被旧后端当作 path_denied 并终止。上一调研段已经修正裸文件名分类，但当时的生产进程没有重载，因此截图仍体现旧行为。

### 实现与边界

- `capabilities.py`：缺 outputs 前缀、受支持根目录内的格式选择错误、把 HTTP URL 传给本地文档读取器，返回可纠正的 invalid_arguments 和具体替代方法。支持的 Word 导出为 outputs/*.docx；需要 Markdown 可使用 write_file，表格可使用 write_table。真实越界路径仍拒绝，不静默改写目的地。
- `workspace.py`：已授权路径下不存在的文本文件返回 not_found，避免把不存在误报为 input_limit。现有路径/大小/类型限制保留。
- `dispatcher.py`：已经返回并完成清理的文档解析、导出、读取资源错误，可以由模型缩小输入、修正参数或选择其他已授权工具；**保留原始 code**，仅调整 category/action。对浏览器点击/输入/截图超时仍停止操作，不因改进可恢复读取而重放结果不明的动作。命令超时只有既有容器清理确认机制满足时才允许检查部分文件并修复；本轮未启用生产命令权限或签署真实 Docker 验收。
- `runtime.py`：工具失败收据向模型明确下一步需要检查、修正或更换方法；正常模型请求与工具执行使用工作截止时间，默认 300 秒总预算预留最多 30 秒用于诊断（时间预留 min(30, request_timeout, max_seconds*0.15)，max_model_calls<2 时不预留）。输出预算内预留 min(1200,total_output_tokens//4)，失败后只剩一次调用/步骤时转入收尾，不把预留当作额外额度。失败/预算结束且没有最终答复时，最多再申请一次无工具诊断，原 FAILED/LIMITED 状态不改成成功；取消、暂停、待用户和中断不额外发诊断请求。
- 新 `failure_reporting.py`：从配对工具消息整理尝试、参数、成功产物、原始错误和命令输出末段（可包含真实文件行号），让模型区分观察与推断、说明故障工具/参数/阶段及下一步。诊断请求不提供工具；诊断中的工具调用/原始 DSML/截断答复不执行也不认证。模型不可用或诊断预算耗尽时，明确输出“程序汇总”，不冒称模型自我判断。收据写 attempts.json，来源与诊断状态写 failure-report.json，实际说明在 summary/messages 中保留。
- 诊断只用文本收据；临时屏蔽随持久历史自动附加的图片像素，调用结束恢复原图片清单，避免上下文预算不足时通过诊断旁路发送超预算图片。原始图像和历史不删除。诊断模型调用、耗时、未知用量都按原预算记账；不会无止境修复或隐形增加调用。

### 验证与证据

证据目录 `tmp/tool-recovery-20261104`，初次失败日志保留。

- 新增 13 项实质性回归：截图同名中文 Word 导出失败后修正、实际 DOCX zip 内容、错误格式改用 Markdown、导出 worker 失败改用文件工具、已确认清理的命令超时后检查部分文件、连续失败模型诊断、诊断工具调用拒绝执行、预算耗尽程序汇总、真实计时截止、诊断请求失败不重放、URL 工具选择错误、批次未执行工具配对、命令错误输出和行号传入诊断。
- 专项组合 `final-targeted.log` **126 passed**；随后诊断/图片/浏览器边界组合 `boundaries-final.log` **16 passed**。最初专项暴露了读取不存在文件的误分类，兼容回归暴露了应保留原错误 code，均已修正。四处旧“出错后不得再请求模型/最终答复为空”断言更新为本轮诊断契约，仍检查工具次数、失败状态、调用预算及图片像素边界；未删断言掩盖失败。
- `live-v2-*`：固定注入原始错误起点，之后均为真实 DeepSeek 与真实工具。repair PASS：真实模型后续 4 次请求，修正路径、生成 41,141 字节 DOCX 并回读；alternative PASS：Word worker 故障注入，模型换用 write_file 生成 Markdown 并回读；diagnosis PASS：固定注入工作截止点，真实模型依据两次失败给出参数阶段/worker 阶段的诊断。固定起点不计作真实模型自主生成错误，截止点注入不冒充自然超时，不能用这些案例声称总体成功率。
- 最终代码诊断复测 `live-v3-diagnosis` **PASS**，2 次真实模型请求（另有 1 个固定初始回复），明确区分首次参数校验与第二次 worker 故障；结果见 acceptance.json；实际计时、命令超时清理、图片附件屏蔽分别由自动化测试覆盖。工具替身/故障注入与真实模型证据分开，不把未启用的 Docker 当已通过。
- 独立 8783 服务 + 当前已安装 kimi-webbridge：回放已保存的实模回复，实际执行 Runtime/工具/SQLite/前端，修正后显示文件入口；从前端真实下载 URL 得到的 41,141 字节 Word 与产物逐字节一致，DOCX 内部正文验证通过。失败页显示完整诊断，无“本轮未产生最终回复”；桌面和 390px 手机截图已打开查看，手机侧栏收起后正文可读。见 ui-acceptance.json；这是 UI/下载验证，不再计为新的实模测试。
- 首次固定源码整仓 **1153 passed / 3 failed，frozen=true**：暴露点击超时被错误降为可修复、图片在诊断阶段仍由持久清单附加，以及视觉失败旧调用数断言。已收紧点击边界、隔离诊断图片附件并更新无工具诊断契约。最终整仓 **1156/1156 PASS，0 失败/错误/跳过**，129 个源码/测试/前端/依赖文件前后哈希一致，frozen=true，总耗时 396.14 秒；结果见 final-regression-v2/regression-summary.json、regression.xml、regression.log。
- 离线微评测 **10/10 PASS**；pip check PASS。未改前端源码或重新构建，因为本轮响应通过既有消息/文件入口展示。

重载后仍需核对原会话/配置完整性；本轮不重放旧失败任务。生产当前快照与加载情况写 production-verification.json：11 个会话、31 轮历史、无待执行任务；全部表内容和模型/搜索配置、偏好哈希与上一调研收尾一致，SQLite backup 已保存。测试 8783 服务已正常关闭，浏览器验收专用会话已关闭，原 8765/PID 57336 保持。此段没有对导出旧城市建议的统计事实重新验收，也没有把模型自述“内容完整”当作城市建议有效性的证明。

## 2026-11-04 网页调研可用性与结果排版修复

### 当前状态

表格渲染已构建并在当前 8765 页面生效；后端修复已通过隔离 Runtime 的真实模型测试，**当前生产进程尚未重载**。同日并发开发线已记录停止/启动服务被自动审批策略拒绝，本轮遵守该阻塞，不更换终止手段。重新核对当前服务：11 个会话、31 轮历史、无待执行任务；原数据库全部表内容、模型/搜索配置及偏好哈希不变，并保存 SQLite backup。未提交生产模型任务、重放失败轮次或开启命令执行。重载方式沿用 `scripts/start-web.ps1`，本轮未宣称部署完成。

### 原因与实现

用户提供的失败回复（turn `23e69194c20445f9a127c096feb1c520`）本轮没有调用 `web_search`，把旧历史的 `search_unavailable` 当成当前故障；当前项目 Exa 配置和实际请求可用。回复表格则因 ReactMarkdown 缺少 GFM 插件而显示为竖线段落。

- `runtime.py`：当前服务可用且历史存在搜索配置失败时，在最新用户消息的请求副本内追加澄清，要求本轮实际调用搜索；不改写持久用户原文、不新造一轮用户消息。预算收尾提醒也保留在同一当前用户跨度，避免压缩策略误认当前任务为旧历史。提示明确公开远程 HTML/PDF 使用 web_fetch，并要求来源 URL、日期及统计口径；不以行业均薪替代应届薪资、不以企业结构推断二本录取概率。最终综合阶段输出原始 DSML 工具文本时标记失败，不认证为可读完成，不将字符串当工具执行。
- `capabilities.py`、`public_web.py`：短安全校验页和精确动态占位页返回可纠正的来源失败，并缓存当轮失败，不能作为成功正文。公开 PDF 复用现有隔离文档 worker/pypdf，仍限 256 KiB 下载；截断文件不送解析，保留哈希与分页。没有添加 OCR、认证站点登录或验证码绕过。
- 导出修复：write_table/export_document 使用裸文件名时返回 invalid_arguments，提示显式 outputs 路径，让模型在同轮修正；不静默改路径，其他明确越界路径仍拒绝。
- `frontend/src/main.tsx`、`markdown.css`：使用成熟 `remark-gfm@4.0.1` 渲染语义表格、表头、单元格、斑马纹和段落间距；窄屏在表格区域横向滚动，提供提示及键盘焦点，页面本身不横向溢出。保留同日任务调度界面和其他开发线改动。

### 验证与证据

证据集中于 `tmp/research-readable-20261104`，失败轨迹保留，不混入成功率。

- 最终代码真实 DeepSeek 小范围调研：`live-smoke-final/acceptance.json` PASS，4 次模型调用、6 次工具调用，3 次成功搜索、3 次正文读取；答复可读，包含实读来源 URL，并明确应届学历门槛、分城市可比岗位及房租证据仍缺失。只证明搜索/读取/综合链路，不认证所有报告语义和城市排名。
- 原始“继续”任务的 `live-acceptance` PASS：11 次模型调用、19 次工具调用，4 次成功搜索、9 次正文读取并输出报告；完成在最终请求注释重构之前。此前的输出截断、误用本地读文档工具、原始 DSML、裸导出路径失败分别保留；参数预算不同，不作同预算成功率对比。该长答仍有二本门槛推断过强等语义问题，未签署城市建议事实验收。
- 当前生产 `/api/search/check` 真实请求 PASS，返回 3 条结果，未调用模型；见 `production-search-check.json`。配置可用不等于每个招聘站或每次未来检索都可读。
- 前端使用真实保存的同一回复、真实生产构建进行 Playwright 检查：3 张表，分档行数 4/6；桌面 1440×1050，手机 390×844，深/浅主题、来源链接、键盘横向滚动全部通过，无页面错误。桌面表宽 720px；手机容器 356px、内容 620px，页面不溢出。`frontend-acceptance.json` 与 after-desktop-dark/light、after-mobile 截图已实际打开查看。浏览器扩展不可连接时使用项目已有 Playwright Chromium，没有冒称扩展验收。
- 前端 TypeScript/Vite 构建 PASS，pip check PASS，离线微评测 10/10 PASS。专项回归分别保留在 research-delivery、export-research、last 日志；最终结果以独立冻结整仓结果为准。
- 首次整仓 1140 passed / 1 failed，但期间本轮及并行开发线修改源码，恢复测试因 Source changed since checkpoint 拒绝继续；此轮 frozen=false，不能记最终通过。最终冻结整仓 **1143/1143 PASS，0 失败/错误/跳过**，耗时 397.88 秒，127 个源码/测试/前端/依赖文件前后哈希完全一致；覆盖当前并行开发后的整仓状态，不将其他开发线实现计成本轮新增功能。结果见 `final-regression/regression-summary.json`、regression.xml 与 regression.log。
- `production-verification.json` 记录当前接口、数据库/配置哈希与备份；后端实际重载及重载后的完整性复验仍待解除上述执行策略阻塞。

## 2026-11-04 受控任务并发、内部事件与隔离

### 当前使用状态

本段已实现有界独立会话并发、持久任务收据、准确控制路由与原页面任务入口。**当前 8765 仍是本段改动前的后端，未加载新的调度器**：服务停止/启动命令被自动审批策略拒绝，本轮没有改用其他终止手段。只读复核为 11 个会话、31 轮历史、无活动或排队/待恢复任务；已用 SQLite backup 保存重载前副本，模型配置、搜索配置和偏好仅记录哈希，未改写生产任务。静态前端已构建；面对旧后端时不显示新任务入口，待后端重载后显示。

本节的未重载状态指**本次并发升级**；下一节 11 月 2 日上下文升级的已部署状态仍是其历史事实。执行后端仍未显式启用，不因增加并发自动获得容器或宿主命令权限。

### 本段机制与具体入口

| 机制 | 实现 | 实际边界 |
|---|---|---|
| 有界调度 | `sessions.ChatManager._work/_run_turn` 维护 running/control 映射，默认 2 位；CLI 与启动脚本可设 1–4。领取任务、RUNNING 状态与 started 收据同事务。 | 不同会话可并发；同会话一次一轮，前置暂停/中断轮次阻挡后续消息，不阻挡其他会话。不是自动子 Agent 编排。 |
| 持久内部收据 | 新增 `coordination.py`、SQLite task_events、带 cursor 的 `/api/task-events`。排队、开始、补充、恢复、结束、中断按任务/轮次记录，结束状态和通知原子提交，事件键去重。 | 这是内部事件/结果回传；不接外部订阅，不重新推理结果。首次页面取最近 50 条事件、内存保留 100 条、显示最近 20 条结果，完整历史仍在数据库并可游标读取。 |
| 控制路由 | 取消和补充使用每轮独立 RunControl；新增 `/api/tasks/{id}/supplements` 并校验 turn_id 所属。选中 B 时不会把 A 的运行态当成 B。 | 同轮补充仍在完整工具批次边界接收；最终回复已到达时要求下一轮，不撤销已完成动作。任务级取消优先当前运行轮次，排队消息仍各自可取消。 |
| 上下文与文件隔离 | 沿用每会话历史、work/、每轮 outputs 与冻结偏好；不会将另一个任务的消息或产物自动加入当前上下文。DockerWorkBackend.fork 共享已验证镜像身份、独立保存每轮清理收据，父后端撤销仍生效。 | 可绑定同一只读源目录，但同名产物分开。没有自动 Git 合并、共享可写 work 或全局记忆；本轮真实容器探针未通过，fork 行为目前只有自动化测试证据。 |
| 故障与恢复 | 关停对每个运行轮次保留中断状态/通知；重开不自动恢复它们，沿用原检查点累计。领取事务失败回滚，明确显示调度暂停并拒绝新提交/恢复。 | 调度异常需检查持久状态后重启；不宣称运行任意时间均自动自愈，未知工具动作不重放。 |
| 原界面内查看 | `frontend/src/TaskActivity.tsx` 在页顶增加“任务 · 运行数/上限”；可新建独立任务、查看当前任务、点击结果回到所属对话、标记已读。 | 不新建第二套聊天界面；通知按本机 localStorage 保存已读游标，前端每 2 秒读取收据，不生成额外模型摘要。 |

### 参考取舍

本次直接参考用户导入文章中 Router/Worker 分层、事件驱动及状态/环境分离的思路，将用户已经需要的调度和回传放到宿主程序层。具体实现复用当前自研 Runtime/SQLite/工具/检查点；未引入 Agent SDK、队列框架或新依赖。该阶段可以描述为“有界多任务执行与可回查结果”，不能描述为已实现文章全部 Super-agent 架构；长驻语义 Router、跨信道身份/上下文合并、外部主动触发、云 Watchdog 仍未实现。

### 验证与证据

证据目录：`tmp/task-coordination-20261104`。

- 调度专项 **23 passed**：双任务重叠、同会话顺序、单槽串行、容量回压、准确取消/补充、去重、上下文/同名文件隔离、异常释放、事件事务回滚、游标、重启显式恢复与累计预算、领取失败可见性。工具/模型以协议替身驱动，不能冒充实模能力。
- 当前组合兼容复核 **146 passed，0 failures/errors/skipped**；**122 个源码/测试/前端及依赖描述文件前后无变化**，收尾时再次核对仍与冻结一致。覆盖新调度、聊天、任务控制、执行 opt-in、学习与验证循环，见 `current-core-check/test-verification.json`。前置兼容 144 passed 与补状态检查 27 passed 仅作过程记录。
- 真实 DeepSeek 两个文件任务并行：**2/2 COMPLETED，宿主 Markdown 验收 PASS**，模型调用 2/3 次、工具各 2 次；同名 work/same.md 与 outputs/same.md 内容一致，ALPHA/BETA 标记互不污染。`live-files-verification.json`；仅证明有界文件链路，不是代码运行或通用能力 benchmark。没有向生产会话发模型请求。
- 独立 8781 服务 + 已安装 Chrome/kimi-webbridge：**PASS**。API 在 B/C 完成前后均确认新 A 仍 RUNNING，点击结果定位、现有新对话发送、刷新持久通知、已读游标与 390px 手机布局通过；桌面/手机截图已人工查看。模型是协议替身，文件工具、Runtime、SQLite 和浏览器为真实组件。最初慢任务超时导致证据不足，已重跑，不把初次截图当并发证明。
- 离线微评测 **10/10 PASS**；前端 `tsc -b && vite build` 与 pip check PASS。未改评测 baseline 或新增依赖。
- 真实 Docker 探针 **BLOCKED：Docker engine/image unavailable; no host fallback**。未运行真实容器并发/代码验收，不将此前日期的 Docker 通过记为本次通过。
- 第一轮整仓 **1138 passed**，但哈希发现并行调研改动及静态资源变化，**不是最终冻结证明**；保留原报告，收尾采用独立 v2 冻结目录，不覆盖另一条开发线。
- 第二轮整仓 **1143 passed，0 failures/errors/skipped**，555.12 秒。此轮期间另一开发线改动 `runtime.py` 与 `tests/test_research_freshness.py`，整仓冻结仍未达成；不能把本结果描述为最终固定版本整仓通过。之后完成上述当前组合 146 项的无漂移验证，保留两种证据各自边界，见 `final-regression-v2/test-verification.json`。

### 加载与试用

在原服务终端正常停止 8765 后，于 `D:\AgentHarnessRuntime` 执行 `.\scripts\start-web.ps1 -MaxConcurrentTasks 2` 可加载本段。原服务无 execution-image，所以重载也不添加该参数。页面新出现“任务 · 0/2”及 index.scheduler 是加载标志。

让 A 处理一项较长任务，再从“任务 → 新建独立任务”提交 B：B 可先完成并留下通知，切回 A 仍保留其进度。对同一会话继续发送则排队；补充/取消只控制指定轮次。重启完整性复核仍待实际加载后完成；收尾只读检查确认原有表/配置哈希与备份一致（11 会话/31 轮），`post-reload-verification.json` 状态为 NOT_LOADED，不宣称部署成功。加载后可运行证据目录中的 `verify-loaded.py` 进行无模型调用的只读复核。


## 2026-11-02 通用上下文增强（2026-11-04 接续验收与部署完成）

### 当前状态与范围

开发在 11 月 2 日完成实现和首轮整仓回归后，因开发助手连接中断而没有最终交付；11 月 3 日接续审查、重跑门禁，11 月 4 日补齐文档及当前服务验收。**当前 8765 已从本工程新版代码启动；11 个会话、29 轮历史、学习状态与专用配置/偏好保留。** 下方旧阶段的“未重载/用户手动重启/做完停试用”是当时状态与旧协作约定，不覆盖本节或 AGENTS.md 的后续授权。

本轮改进属于通用上下文层：普通聊天、代码/文档任务与学习业务均可复用；不把学习 v2 的评分、证据绑定或进展提醒误说成已经覆盖所有通用任务。保留同一个自研 Runtime，不换前端、不新增工具/依赖、不引入长期记忆、向量库、多 Agent 或第二套 SDK；未改独立工具/整体评测线及其数据集。该阶段完成，不以用户逐项手工测试作为工程收尾前提。

### 问题、实现与边界

发现的缺口：原来主要压缩工具返回值，`write_file` 等工具参数里的长代码/长文档仍随历史请求重复携带；ConversationContext 的近期保留量在少数长对话中阻挡进一步压缩，导致请求模型前就达到 context_budget。

| 机制 | 本轮实现与代码入口 | 保留的边界 |
|---|---|---|
| 大工具输入投影 | `context.ContextManager.project_tool_inputs` 对已完成、成功且完整配对批次中的 `write_file.content`、`edit_file.old_text/new_text`、`apply_patch.patch` 按阈值转存。请求视图仅留字段、长度、哈希引用与精确头尾片段。 | 不改实际执行参数、持久 messages/checkpoint 或产物；失败、未决、批次不完整、重复调用 ID、JSON 不合法、思考协议保护后缀和非白名单工具均不改写。 |
| 精确归档与回读 | 复用 SHA256 内容寻址归档与现有 `read_context` 分页回读；通知明确占位符从未执行，历史原文不是当前文件。 | 需要当前文件时重新 read_file；需要旧写入文本时读归档。不用模型摘要替代原文，不把归档当文件回滚；归档损坏、缺失或超出限额不静默冒充成功。 |
| 硬预算下的近期保留 | `ContextManager.assemble` 与 `ConversationContext.assemble` 保持完整工具批次；近期轮数/字符估算目标不能压过硬预算，必要时逐步缩小旧用户跨度保留量。旧跨度以原始消息归档，不存占位符版；记录 `recent_window_relaxed` 等观测值。 | 不丢当前用户跨度、原始首条约束或受保护思考后缀来伪装“能放下”；仍不能容纳则正常 LIMITED/context_budget。估算使用现有字符启发式，不是供应商精确 token。 |
| 配置与恢复 | `ContextSettings.offload_tool_inputs=True`；`preferences.validate/resolve` 接入已有按端点和模型隔离的设置，提交时冻结；CLI 新增 `--no-tool-input-offload`。 | 不改生产偏好文件，不自动覆盖旧轮冻结配置；旧 checkpoint 缺字段可用默认值恢复。开关关闭仅禁用输入转存，不禁用其他压缩；`--no-compaction` 禁用全部压缩。前端没有新增开关控件。 |

实际主代码改动限于 `src/agentharness/context.py`、`preferences.py`、`cli.py`；专项 `tests/test_context_projection.py`。Runtime 接线复用现有请求前 assemble 和 checkpoint.context_settings，不需要新增工具或重写循环。归档上限继续为单份 1MiB、每轮登记总量 16MiB。

### 成熟实现来源与取舍

本轮依据 11 月 2 日已读取、固定提交及 SHA256 的原始源码/测试，不宣称是持续跟随上游最新版本；完整 URL、提交和本地文件哈希在 `tmp/general-context-20261102/references/manifest.json`，11 月 3 日复核 6 份缓存文件哈希均匹配。

- **langchain-ai/deepagents**，提交 `311ed7fb0e496b93ca56fb0b8e46ed0e5355600f`：读取 `libs/deepagents/deepagents/middleware/summarization.py` 及对应测试，借鉴旧工具参数缩短的切入点；本项目改为白名单成功写入后的无损归档，不照搬单纯参数截断或整套 LLM summarization middleware。
- **earendil-works/pi**，提交 `9ee7586a95f5e653ae279c3b8f20938faf3639a1`：读取 compaction 文档、实现及测试，借鉴有效消息边界、近期保留窗口与模型视图/持久日志的区分；本项目采用确定性账本与原文回读，不搬入其 Agent 循环或摘要调用。
- **deepseek-ai/deepseek-harness**，提交 `ce7073d51254c26cd63b22a60835b8f948deb447`：仅复核 architecture 文档中的上下文/日志职责边界作为辅助参考，不称本轮移植其压缩模块。

### 验收契约、失败记录与结果

先定验收：同一历史/工具回执、同一请求和预算下，合法历史写入不应继续占用大段模型输入；必须原文可逐字回读、调用/结果配对、用户约束与受保护协议不丢失。暂停恢复不得再次执行写入或把占位符当新参数；无法压到预算内须明确停止。固定集专门打本次缺口，不扩充独立评测数据集冒充总体能力提升。

早期失败保留在同一证据目录：首版专项 24 通过、2 失败；发现小 spill 阈值会重复归档“已转存通知”，修复为已知有效通知不再归档、且仅采用更短的替换。另一个四跨度测试假定必须走 ConversationContext 分支，但原有基础账本已能压下，修正为检查最终预算/用户消息不变，而非强制某个实现分支。第一次实模脚本预建了 run 目录，与 Runtime 创建目录约定冲突，FileExistsError，没有把空 0/0 汇总算通过；改用独立 v2 目录后完成对照。

| 验证 | 结果 | 证据与解释 |
|---|---|---|
| 固定压力集，硬上限 3600 估算 token，12 个同输入用例 | 旧策略 **2/12**；新策略 **12/12** | 8 个代码/文档/编辑大参数、3 个长对话、1 个小输入控制；检查能否容纳及历史/消息不变式。11 月 3 日复跑 fixture SHA 与原集一致。不是语义任务成功率。 |
| 官方 DeepSeek `deepseek-flash` 有限实模，3 组前后对照 | 旧策略 **0/3**，均在模型调用前 context_budget；新策略 **3/3** 完成并实际读到固定校验值 | 11 月 2 日运行：当前代码行读取、历史写入原文回读、旧对话方案回读；每组前后两分支使用同一 prompt/history SHA、模型与预算。新策略分别 4/3、3/2、2/1 次模型/工具调用，无写入重放。预置历史由开发者构造并带真实文件工具收据，不是模型自主完成复杂项目的 benchmark。 |
| 实模轨迹复核 | **6 个对照分支** summary/事件一致，3 个新策略分支的实际读取收据含校验值，所有登记归档哈希一致 | 11 月 3 日核验，不重复收费实模；见 `closeout-20261103/live-audit.json`。 |
| 上下文专项 | **29 passed** | 11 月 3 日复跑；含精确分页回读、失败/未决不改写、完整批次、归档损坏、思考后缀、暂停恢复不重复写、偏好提交冻结与 CLI 开关。 |
| 学习/恢复/协议兼容检查 | **195 passed** | 11 月 2 日 `compatible.log`，后续整仓再次覆盖；不等同实模教学质量评测。 |
| 独立微评测的既有离线集 | **10/10 PASS** | 11 月 3 日只运行既有 runner，不修改 eval/micro 或 baseline；0 模型、0 网络。 |
| 整仓回归与冻结 | **1110 passed，0 failures/errors/skipped** | 11 月 2 日首轮通过；11 月 3 日复跑 pytest 379.47 秒，122 个源码/测试/前端/评测及依赖描述文件前后无变化。11 月 4 日再次比对冻结哈希无漂移，不重复声称重跑。编译与 pip check 均通过。 |
| 当前服务启动与只读验收 | **PASS** | 11 月 3 日启动/接口检查成功；11 月 4 日发现旧进程已不运行，从停止状态启动 8765，无需终止任何进程。首页、index、偏好、11 个 session detail、1 个 learning API 均 200；8 张 SQLite 表逐表内容哈希、专用配置和偏好哈希不变，11 会话/29 轮保留，无新提交/模型请求。未做本轮视觉验收。 |

### 证据、使用与交付边界

- 统一证据：`tmp/general-context-20261102/`；原始 `fixed-before/after.json`、`live-compare-v2-summary.json`、各实模 run 的 events/checkpoint/request_contexts 均保留。失败日志与初版空汇总也保留，最终实模以 v2 命名文件为准。
- 接续证据：`tmp/general-context-20261102/closeout-20261103/`；含复跑固定集、context.xml/log、micro-offline/report.json、regression.xml/log/summary、freeze-before/after、live-audit。当前部署以 `service-20261104-start.json`、`service-20261104-smoke.json`、`service-20261104-before/after.json` 和同名前缀日志为准；目录日期表示接续开始日，不表示全部结果都在当日产生。
- **正常使用无需打开新学习模式**：8765 页面刷新后发新一轮普通任务即可使用通用上下文增强；学习强化入口仍为 `/学习 强化` 或 `/学习 目标 具体目标`。新提交冻结当前设置，不自动升级旧轮。命令执行仍禁用（本轮没有指定 execution image、没有复验 Docker），不因上下文增强扩大权限。
- **本轮交付完成**：可核验成果是“历史大参数无损转存/精确回读、完整工具批次与硬预算治理、冻结设置/恢复兼容、固定压力集和有限实模前后对照”。没有证据称达到市场顶级通用 Agent 水平，不把 12 个定向用例当总体成功率；也不依赖用户逐项测试才能继续讨论下一阶段定位。
- 本次不编辑简历、公开作品集或个人站点。若后续用于项目介绍，可描述上述机制和限定测试结果，不能写成真实用户效果、通用能力榜单分数或完整接入上游框架。

## 2026-11-01 五项机制：学习强化 v2（开发验证完成，待用户试用；日常服务未重载）

### 范围、机制与代码落点

本轮把此前选定机制接进真实学习业务，不重写现有循环。通用聊天和既有 v1 学习模式保留；只有显式启用强化的学习轮使用 v2。没有更换前端、增加工具、引入 SDK/向量库/新依赖、扩展执行权限或接管独立评测。

| 机制 | 现有基础与本轮增量 | 当前实现 |
|---|---|---|
| 任务契约 | 原来已冻结题目/评分；本轮再冻结目标、动作意图、5 项程序验收条件、非目标及内容哈希。题目未答时拒绝改目标；自然语言目标是否充分完成仍不能只靠结构检查判断。 | `task_contract.freeze_contract`、`learning.prepare/configure_mechanisms` |
| 证据绑定 | 原来有带行号的来源快照；本轮强制正式题/讲评/重判给出 source_id、完整 SHA256、行号、逐字 quote，正分给出用户原答 answer_quote。只用当前实际提供正文或成功配对的实读；工具新读来源支持后续同题评分与恢复。 | `learning_mechanisms.evidence_sources/verify_record`、`learning.finish` |
| 验证反馈修复 | 复用已有 delivery 状态机；拆开 record/intent/frozen_rubric/provenance/answer_binding，失败返回具体项，记录修好了什么/退步了什么。初版加两次修复，保留三版产物，最高现存版失败不能退回旧版。结构不合法时不把依赖检查伪标通过。 | `Runtime.candidate_check/finish_candidate`、`learning_mechanisms.check/read` |
| 进展感知 | 不仅看同一工具连续重复；识别 A/B 循环及相同观察，忽略时间等易变字段，读取新页算新观察，合法进程轮询和计划/提问排除。连续 4/8/12 次无新增观察时提醒；提醒不是死循环证明，也不强制停机。 | `task_contract.TaskProgress`、Runtime checkpoint 与完整批次后的 `task_progress` 事件 |
| 任务级上下文 | 提交时选择相关原文，模型输入提供宿主逐行编号；默认 4000 原文字/字符预算，冻结题必要来源优先，可扩至 14000 硬上限。规则优先、标题词法匹配加权，未选目录条目不算已读。旧轮整篇 write_file JSON 转精确历史归档，当前目标/题/标准/原答/讲评进账本，最新对话片段和 read_context 指针保留。 | `task_contract.select_context`、`learning_mechanisms.context_payload/model_history`、Runtime 请求前投影 |

新增模块为 `src/agentharness/task_contract.py`、`src/agentharness/learning_mechanisms.py`；本轮仅对原 `learning.py`、`runtime.py` 做接线，专项测试在 `tests/test_learning_mechanisms.py`。未修改 sessions、工具后端、独立评测或前端。`TaskProgress` 与契约选择函数是小型可复用机制，但当前只为 v2 学习启用，没有宣称全体任务都完成五机制改造。

来源与取舍：沿用本说明下方已经核对过的主循环/事件持久化、确定性验收修复、原文转存回读等机制，加上用户自己的学习协议与卡片。没有本轮整包接入任一上游框架，也没有把设计提案说成已移植模块；本次收益来自现有源码与真实轨迹暴露的缺口，不新增一轮泛化参考项目名单。

### 验证前预期、实际发现与修复

先定验收：输入当前学习目标与只读资料，正式题应落为可作答的冻结题；追问不评分；正得分须能在原答找到片段、教学引用须匹配实读原文；错误反馈可以驱动新版本修复；重开/暂停恢复保留题目、来源、预算和工具收据；取消/修复耗尽不提交成绩；连续追问/作答/质疑不因重复教学 JSON 无谓耗光上下文。

- 首轮 26 项专项中两项实际读源/恢复测试失败：Windows 写入 CRLF，测试却用 LF 字符串算预期文件哈希。改为对实际落盘字节算哈希，保留宿主严格匹配，不放松证据校验。
- A/B 循环暂停恢复测试揭露真实事件参数冲突：提醒里的 kind 与 emit(kind,...) 重名；改为 progress_kind，提醒只在完整批次结束后加入。待发提醒最多保留 3 条，与恢复校验一致。
- 第一轮实模给正文出题却以 discussion 提交：结构合法但没有待答题，端到端验证判失败。明确 question 动作与正式题对象要求；这是提示改进，不宣称程序能完全识别正文中的自然语言任务完成度。
- 后续实模暴露引用行号错位、擅加列表符号，验收拒绝并保留失败原件；改为提供带逐行 line/text 的来源，不让模型自己数行。每轮教学建议简洁、1–2 段关键依据，不为背景事实堆满 8 条。
- 实模多轮质疑触发 context_budget：只投影历史仍不够，根因还包括每次塞入全部 7551 字符学习片段。原总预算不变，改为默认 4000 原文预算与标题加权选择、保留必要冻结来源和精确归档；最终相同链路通过。不是模型容量变大，也不是提高预算掩盖问题。
- 失败运行和中间版本全部保存在 `tmp/learning-mechanisms-20261101`（live、live2…live5）；最终成功见 live6。中途失败没有删除、改写为成功或计入用户掌握证据。

### 当前验证证据

- 新机制专项 **34 项**；包含来源/哈希/行号/原文造假拒绝、得分原答片段、程序验收项变化、原文快照不随磁盘漂移、真实工具收据、跨轮保留、暂停恢复预算不重置、A/B 完整批次提醒、取消不提交、三版失败耗尽、request_id 重发、原文逐行编号和历史投影可精确回读。
- 与原学习/任务 API 的合并定向测试 **70 passed**；此前 S3 等兼容检查 **67 passed**。测试替身只证明接线/状态行为，不证明模型的教学质量。
- 真实官方 DeepSeek（实际配置 model=`deepseek-flash`）开发者演示：出题 2 请求/1 工具、重开后追问 2/1、明确作答 3/2、质疑复核 4/3，四轮均 COMPLETED / model_finished_and_verified；重开前后学习状态一致。作答及重判原答一致、题目与规则不变，示例 7/10 不记为用户成绩；追问介入明确标记“期间有追问…不认定无提示独立作答”。
- 原学习目录 **131 个 Markdown** 前后逐文件 SHA256 完全一致；生产配置、偏好、日常会话和 8765 进程未改。新增恢复/失败用例是协议替身，不把它们说成真实模型中断验收；本轮也没有启动或复验真实 Docker。
- 编译检查与 pip check 通过。最终整仓 **1095 passed，0 failures/errors/skipped，421.78 秒**；**122 个源码/测试/前端/评测及依赖描述冻结文件前后 SHA256 一致**。本轮只补主线专项，没有修改独立评测线。
- 成功实模轨迹另经当前代码逐轮重新核验契约、产物 SHA、原答片段和 5 项检查，结果 `live-audit.json`；这仍不认证语义评分。
- 最终轨迹：`tmp/learning-mechanisms-20261101/live6-summary.json`；各轮原始请求/工具/检查点/产物位于 `live6-chat/turns/`。整仓证据为 `regression.log`、`regression.xml`、`regression-summary.json` 与 freeze-before/after.json。

### 使用、观察与停止点

1. 当前日常 8765 **没有自动重载**。用户在原服务终端 Ctrl+C 后执行 `& D:\AgentHarnessRuntime\scripts\start-web.ps1 -Port 8765`，再刷新；不绕过此前服务终止限制，也不自动打开命令工具。
2. 现有页面新建对话，显式绑定 `D:\jianshen\10_实习与求职\07_T0岗位学习工作区`（或 D:\jianshen）。发送：`/学习 目标 理解 Agent 的工具结果回填。请先讲必要知识，再出一道情境题。`；不指定目标也可 `/学习 强化` 后继续自然交流。
3. 正式答题使用 `/作答 你的答案`；普通追问不评分；重判用 `/质疑 你的理由`。观察最终聊天中的原题、用户原答、分项计分以及新增“本轮任务与程序核验”“已核对的原文依据”，核对实际路径/行号/引用。产物 JSON 的 assessment.items[].answer_quote 可核对每项正分对应原答哪一句。
4. GET `/api/sessions/{id}/learning` 查看 current question、goal、strengthened、last_verification 与持久事件；每轮 checkpoint.task_progress 保存观察/验收变化，summary.verification 保存检查和证据。API 路由沿用现有本机来源边界，POST 增加 strengthened/goal；strengthened=false 可退回 v1，新会话 `/学习 接续` 仍默认 v1。`/学习 退出` 则停用整个学习业务而保留历史。
5. 测试命令：`& D:\AgentHarnessRuntime\.venv\Scripts\python.exe -m pytest D:\AgentHarnessRuntime\tests\test_learning_mechanisms.py -q`，在本工程目录运行。可重点读 `test_cycle_reminder_waits_full_batch_and_survives_resume`、`test_repair_exhaustion_never_commits_or_resets_budget`、`test_end_to_end_repair_grade_and_restart`；这些是开发者工程用例，不是你的学习答卷。
6. 本轮到用户试用停止：请换一个你自己的题目或答案，看任务方向、证据和评分是否符合要求；先记录具体现象和对应轮次，再定位。不自动回写原卡，不自动累计五卡/安排复测，不继续扩前端或工具。

关键决定：**验收 PASS 是“记录、证据定位、原答片段及评分边界一致”，不是“模型结论和每一分都正确”。** 引用支持关系、题目是否清晰、语义评分公平性仍由模型与用户复核；程序不把某句原答出现过当作它必然满足整个评分项。词法选择不是向量 RAG，进展提醒不是掌握度模型，归档保留也不是文件回滚或未决副作用自动安全重放。

## 2026-10-31 学习业务第一轮：接续、评分契约与持久状态（用户试用待验证）

### 本轮范围与真实模块

- 新增 `src/agentharness/learning.py`，复用原 ChatManager、TaskSpec、delivery、Runtime 检查点和 write_file 等现有工具；没有第二套 Agent 循环、前端替换、新工具、SDK/依赖、通用记忆服务或自动复习算法。
- **只读接续**：必须先绑定工作区。默认识别学习目录本身，或工作区下的 `10_实习与求职/07_T0岗位学习工作区`；读取 README、AI-FOUNDATION-PROTOCOL、ROADMAP、索引头部、索引当前编号卡和现有命名滚动记录末段。片段保存 path/行号/完整文件 SHA256；单文件 256KiB、片段合计 24000 字符上限。明确 superseded 的卡忽略，同编号多个未替代版本拒绝猜选。只处理当前接续，不导入全部历史成绩。
- **学习状态与模型轮次分离**：`learning_sessions` 保存启用状态、revision、当前题、帮助/答题尝试、最近讲评、来源快照；`learning_events` 按 turn_id 唯一追加，保留修订历史。模型回复 COMPLETED 不代表学习掌握，出题后学习阶段是 awaiting_answer。
- **提交冻结**：状态、来源片段、用户消息、意图和评分规则进入本轮 delivery 契约；原 Runtime 检查点负责同轮恢复。学习会话拒绝并行排队新学习轮，request_id 重发返回同轮，不重计成绩；普通会话的原有行为保留。
- **确定性检查**：模型通过原工具写 `outputs/learning.json`，程序检查精确字段、动作意图、来源 ID、冻结题目及逐项评分边界。总分由程序求和，原答来自实际提交消息而非模型改写；最终已提交讲评由程序渲染。语义评分及参考答案仍来自模型，结构通过不等于教学事实或教育效果认证。
- **有界修复**：沿用 Runtime 验收→反馈→修复，学习轮最多一次修复且不增总预算；outputs 不可原地覆盖，修正版须新建 `learning-2.json`，若存在新版只验新版，绝不回退旧版伪造成功。验收后再次核对产物 SHA256，漂移不提交。
- **证据与事务**：追问在提交时保守标记帮助介入；明确作答记录尝试次数，失败评分即使未提交也可能已经流式展示参考答案，重答不能视为新的无提示独立作答。学习事件、状态推进和 turn 完成在同一 SQLite 事务提交；失败/取消没有正式成绩，提交重放按 turn_id 幂等。
- **入口**：既有聊天框 `/学习 接续`（或 `/学习 开始`）、`/作答 你的答案`、`/质疑 你的理由`、`/学习 退出`。普通消息可追问但不评分。API 为 GET/POST `/api/sessions/{id}/learning`，沿用现有本机 Cookie/Origin/JSON 边界；POST 可指定工作区内 `source_base`，不接受任意宿主路径，客户端不可伪造内部学习 delivery。

### 验证前预期及实际问题

预期：未答不记分；高分和收口不自动升级为掌握；来源保持只读；原答逐字保存；失败/取消不提交学习事件；暂停在已写产物后恢复不重放写入；重开数据库保留同题；普通讨论不被评分。

- 首轮专项发现中文紧邻编号使 `\b` 正则漏卡，以及自动注入学习契约破坏 request_id 重发比较，均已修复并回归。
- 真实官方模型首先出现答非所问后返回 discussion、额外 message_note 字段等记录错误，均被检查拒绝，原失败保留；完善精确动作骨架与字段反馈。
- 随后发现旧式“原地编辑 outputs 修复”的提示与现有不可变产物规则冲突，改为第二版新文件，并补真实工具调用链测试；没有为学习功能放松原写权限。
- 加入失败讲评后重答的提示暴露记录；不因上一轮未入库就假定用户未看过答案。测试既检查取消讨论，也检查失败作答后的重答。
- 两次中途全量仅停止本轮拥有的 pytest 子进程以补上述修复，保留 first-aborted / second-aborted 证据，均不计最终通过；未停止用户日常服务。

### 已完成验证与证据

- 学习专项 **31 passed**：`tests/test_learning.py`，包含正常、失败、取消、重启、暂停恢复、请求去重、版本修复、严格计分和产物漂移。协议替身不是模型能力评测。
- 官方 DeepSeek `deepseek-flash` 实模：`verified2-live-summary.json` 的三轮均 COMPLETED，依次 2模型/1工具、2/1、3/2；出题后数据库关闭/重开同题一致，普通追问无成绩，开发者示例作答得到程序计分与带帮助介入标记的讲评。原学习目录所有 Markdown 前后 SHA256 一致。这是开发者演示，不是用户学习成绩。
- 独立 8789 + Ego 浏览器在未改前端上实际读取已提交会话，DOM 包含程序计分、原题/原答和待答状态；未声称视觉截图验收，QA 服务和 TaskSpace 已关闭。
- `pip check` 无依赖冲突。最终冻结全量：**1061 项全通过，0 failures / 0 errors / 0 skipped，588.64 秒；选定 103 个源码/测试/评测文件 SHA256 前后一致**。
- 证据集中在 `tmp/learning-20261031`；原失败、定向测试、冻结/全量、实模快照与只读网页观察均保留。没有新造平行报告。

### 用法、当前边界与用户验证点

1. 本轮没有重载日常 8765，也没有修改生产配置/偏好。用户从原终端 Ctrl+C 后运行 `& D:\AgentHarnessRuntime\scripts\start-web.ps1 -Port 8765`，然后刷新。
2. 使用现有页面绑定 `D:\jianshen\10_实习与求职\07_T0岗位学习工作区`（或 D:\jianshen），在一个新对话发 `/学习 接续`。普通追问不评分，正式答题用 `/作答 内容`；需要重判用 `/质疑 内容`。
3. 看一次真实题面和冻结评分，先追问再答题；核对原答和分项计分、帮助标记。关闭/重开页面或服务后继续，看当前题/讲评是否还在。GET learning API 可核对持久状态和原事件；关闭页面不等于取消模型轮次。
4. 旧卡不写回；新来源修改不自动刷新已冻结的学习快照，第一版建议新会话重新接续。当前仅适配已有 AI 学习目录格式；没有承诺任意领域/任意卡格式自动导入、全量复习排程、五卡计数迁移或稳定教学效果。
5. 到此停用户试用，不把工程自测视为人工通过。后续优先处理用户实际遇到的接续、题目适配与评分问题，再决定是否做原知识库受控回写和复测调度；不扩前端/工具。

参考来源主要是用户当前学习卡、刷题升级协议 v1.3 与专业线覆盖规则；工程复用项目既有确定性验收/修复和持久会话机制。没有宣称引入 FSRS、知识追踪模型或新上游完整模块。


## 2026-10-30 任务 API 保留、前端回滚（用户选择 1；日常服务未重载）

用户实际打开后确认：新任务工作台虽然 API 已通，但替换旧界面导致请求 404 与视觉/信息密度倒退。**决定回滚前端到上一版聊天工作台，保留后端 Task API 供后续增量接入。** 工具层继续不动。

### 当前交付

- **Task 后端保留**：`tasks(session_id, goal, template, status, created, updated)` 与 session 一对一；旧会话启动时回填为 `legacy` 任务。`create_task / task / tasks / task_detail / task_cancel / task_resume` 位于 `sessions.py`；`task_web.py` 提供 `/api/tasks` 系列接口。当前旧 UI 不调用这些接口。
- **前端已回滚**：入口恢复为上一版聊天工作台（`Sidebar`、`ProjectPanel`、`ResultPanel`、`Delivery`、`ModeSettings` 等），保留原有会话/项目/交付/工作偏好交互；`TaskWorkbench`、`TaskPanel` 已移除。旧前端构建通过，真实 8787 临时服务 + 浏览器验证“新对话 → 发送 → 已回复”可用。
- **404 原因已确认**：8765 进程 PID 29224 启动于 15:42，早于 `task_web.py` 15:48 和静态前端 16:21；旧后端没有 `/api/tasks`。回滚后的旧 UI 只调用既有 sessions API，不再触发该 404；要使用 Task API 仍需重启加载新后端。
- **工具层未动**：39 个工具与 policy 原样保留；任务模板不是缩权模板。

### 验证边界

- 回滚前后端全量 **1030 passed，0 failed/errors/skipped，366.37 秒**；回滚只改前端，后端测试不受影响。旧前端 `tsc -b && vite build` 通过，浏览器 DOM 操作通过。
- 第一次全量曾因测试运行时删除/重建前端 `src` 导致 `source_version` 漂移，一个 resume 用例失败；该失败保留，不作为最终结果。
- 未重启 8765；旧服务继续运行。旧 UI 已由磁盘静态文件覆盖，刷新页面即可回到原界面；后续如需 Task API 页面，再在旧 UI 上增量加任务入口，而不是整体替换。

## 2026-10-30 可选 DeepSeek 思考协议与重复调用提醒（开发验证完成；日常服务待重载）

本节实施 10 月 28 日定向研究中已选择的两项机制，替代下方对应的“尚未集成”判断；保留既有 Runtime、工具/执行边界、冻结验收、版本恢复和并行评测工作。没有引入第二套 Harness、上游整包、长期记忆或 RSI，也没有在没有具体缺口的情况下改造长输出裁剪。

### 实际模块与用法

- **思考配置**：ModelConfig 增加公开非凭据字段 reasoning_effort（off/low/high/max）、reasoning_protocol（none/deepseek）。旧配置默认 off/none；config.local.json 的密钥 schema 不变，不把新字段混进三字段凭据配置。网页“工作偏好 → 模型设置 → 为此模型单独配置”中可切换思考档位和重复调用提醒；参数绑定准确 endpoint+model，提交后冻结，排队/执行/恢复不随之后的偏好修改漂移。中转启用即显式选择 DeepSeek 协议，不因模型名自动推定支持，不静默换模型/供应商。
- **Provider 接线**：沿用 Chat Completions，思考开启发送 thinking.type=enabled 与 reasoning_effort。返回 reasoning_content 与 endpoint/model scope 保存在本地持久历史；携带工具的后续请求回传同 scope 的全部保留思考，包含无工具调用的 assistant 消息。不带工具的请求不发送思考字段；切模型/端点或关闭思考时，组装前移除不适用的思考元数据，防止无用预算/协议污染。内部 scope 不上网；不展示内部推理文本到聊天、事件流或 detail API。原始 checkpoint/messages/request_contexts 是必要的本地协议记录，仍受既有工具路径边界保护。
- **流式/预算/压缩**：私有思考片段只累积、不发 text_delta；工具参数完整且响应完整后才允许原 Runtime 分发。取消等待连接关闭，不执行半段工具；未知用量仍按请求预留量计入。思考消耗现有 completion/context 预算，不额外赠送预算。含非空思考的历史组保持完整，不被确定性压缩悄悄丢弃；预算不足明确 LIMITED/context_budget。切换为非思考或不同 scope 后，普通确定性压缩照常；大工具输出归档与原文回读保留。此策略优先保证协议正确，代价是同模型长思考会话可压缩空间减少，不声称已经实现无损无限续聊。
- **重复无进展提醒**：新增小模块 repeat_guard.py，原生接 Runtime。比较工具名、规范化完整 JSON 参数和成功结果哈希，在连续 3/5/8 次相同时追加宿主提醒；参数/结果变化清链，错误沿用既有错误预算。process_status/read_process_output/list_processes 轮询除外，不计数也不打断链。提醒不否决工具、不自动重试、不重放副作用；提示不回显用户参数或工具文本。检测状态进检查点，恢复不重置；新轮和已接收的用户补充重置。仅是“原样重复”的有界提醒，不能识别所有语义上的无进展。
- **可见性与兼容**：现有执行概况展示本轮冻结思考档位、提醒开关和触发次数，不新增独立上下文查看面板。CLI run/demo 支持 --reasoning-protocol deepseek、--reasoning-effort low/high/max 和 --repeat-tool-reminder；resume 使用原冻结配置。旧 doctor 的 endpoint/model 输出保持兼容。原始配置无 Key 序列化测试增加两个公开字段的严格断言，原密钥不外泄断言保留，未删断言/跳过用例。

### 验证前契约及真实发现

- 正常：显式思考参数真实序列化，连续工具与后续普通 assistant 历史正确回传；网页保存、新轮生效、原轮冻结；相同观察重复在阈值提醒但仍执行。
- 失败：缺失/类型不合法的思考字段和供应商 400 明确失败，零供应商回退；跨模型/端点不复用字段；改变参数/结果或合法轮询不误拦截；工具批次/原文仍完整可检查。
- 中断：流式思考/半段工具取消关闭连接、零工具执行、未知 token 预留累计；检查点恢复保留思考、提醒状态、预算和已完成写入，用户补充在完整批次边界清除旧提醒。
- **实模首先失败，未隐藏**：初次 low 返回空字符串 reasoning_content、reasoning_tokens=0，被我们过严的非空判断误拒绝，FAILED/malformed_response，零工具执行。一次仅保存字段类型/长度和 usage 的诊断确认字段确实存在。修复为接受“存在但为空”（合法零思考），仍拒绝缺失/错误类型；补流式和非流式回归，未通过关闭思考绕过。原始失败与诊断保留。

### 当前验证结果（2026-10-30）

- **最终整仓 1025 passed，0 failures/errors/skipped；116 个源码/前端/测试/脚本/依赖/评测文件前后 SHA256 一致**。pytest 526.59 秒、wrapper 529.73 秒。新增 41 项协议、流式取消、压缩保留、跨模型 scope、重复提醒、冻结配置与恢复测试；另更新原有公开字段形状的严格断言，不更改密钥保护要求。首次全仓中途发现原字段断言失配；为补实模空字段回归停止了无子进程的本轮 pytest，保留 first-aborted 文件，不将其中途日志算最终通过。
- **前端 tsc/Vite 生产构建 PASS，pip check PASS**。真实 SDK 序列化夹具和故障/取消用例是协议工程验证，不是中转实模验证。relay 实模 NOT_RUN；max 档位有协议测试，实模本轮仅 off/low/high。
- **真实官方 DeepSeek 三个微量文件任务 PASS**：读取随机标记并写 outputs/check.md，宿主核对标记与源文件哈希。off：4 次模型/3 次工具、输出计入 297；low：3/2、278、streaming=true、首个工具后暂停并恢复 1 次；high：4/3、397。low/high 均在后续请求真实回传非空思考字段，事件不含私有思考。三例共 11 请求/8 工具只是接线冒烟，不是 SWE-bench、成功率或“注意力改善”证明，也不能由一次延迟/调用数推出性能优劣；价格未知，未编造费用。
- **独立 8788 网页语义操作 PASS**：Ego 浏览器实际保存 high/关闭提醒后读回；已完成轮仍显示原 low/开启且提醒 1 次；页面无私有思考文本。原生窗口窄化后实测 innerWidth=391、scrollWidth=391，无横向溢出。截图先因窗口最小化拒绝，恢复/窄化后 captureScreenshot 仍超时，因此截图视觉验收 NOT_VERIFIED，不伪造视觉 PASS。独立 TaskSpace 与 QA 服务均已关闭，未向生产新增会话。

### 日常服务启用与仍需用户的一步

- 本轮未写生产 config.local.json 或 runs/chat/preferences.json；收尾哈希与本轮只读观察相同，未重启 8765、未自动重跑旧任务。此前自动终止服务被策略阻止的边界保留，本轮未换手段绕过。10 月 30 日只读观察的 listener 为 32832（非下方 10 月 29 日旧 PID），已有 10 会话、无 active；模型偏好已有 1 项但无思考字段。不能把旧节“models 为空”继续当现状。
- 本次只读观察 execution.validated=false，原因 Docker engine/image unavailable；不是本轮思考链路失败，也未替此项目修 Docker/开放宿主执行。真实文件工具冒烟不依赖 Docker，不能据此宣称 Docker 正常。
- **代码与独立验证完成，日常后端尚未加载本次修改**。请在原服务终端 Ctrl+C，再运行 `& D:\AgentHarnessRuntime\scripts\start-web.ps1 -Port 8765`；若要保留原显式 Docker 启用意图则沿用 `-ExecutionImage python:3.12-slim`，其真实自检失败仍保持命令禁用，不宿主兜底。然后刷新网页，在“工作偏好 → 模型设置”选择档位/提醒，保存后发送新消息。未自动替用户打开开关、增改预算或迁移旧源码检查点；源码更新前的待恢复轮仍遵守原版本闸门。

### 证据与参考

证据单一目录 `D:\AgentHarnessRuntime\tmp\deepseek-upgrade-20261030`，summary.json 为索引；含修改前原件、各次失败/专项日志、Junit、最终 freeze/回归、三档实模 checkpoint/request_contexts/usage、网页保存/冻结/窄屏观察以及生产只读观察。不含单独的叙述报告。需要复验时从项目 .venv 运行 `python -m pytest tests/test_deepseek_optimizations.py -q`（41 项；协议替身，不调用实模）；完整回归命令及冻结逻辑见该目录 regression.py。

参考仍以 10 月 28 日固定源码版本为基线：官方 DeepSeek Harness f3803c9 的 provider/replay 与 repeat-tool-reminder，OpenHands 46b1fa5 的观察对照思路。此轮为 Python 窄机制自有实现，不依赖或嵌套其完整 SDK；未搬 Hermes 记忆微服务、latest_reminder 提示包装、默认 LLM 摘要或整套持久终端。


## 2026-10-29 主链路：独立压缩阈值、失败自主修复、冻结验收与本地版本（代码完成；日常服务待手动重载）

本节替代下方旧节中与本次能力冲突的“尚未实现”描述，不改写其他评测线的交付记录。仍使用现有 Runtime、检查点、权限与执行后端，未引入第二套 Agent 主循环、RSI 或长期记忆。

### 当前交付

- **上下文容量与压缩触发分开**：精确 endpoint + model 的偏好支持可选 `compact_tokens`，旧二字段配置继续可用。当前官方 `deepseek-flash` 定价/规格页标注 1M context；建议运行起点为容量 1,000,000、128,000 触发、保留近期 32,000。它是待任务对照优化的工程策略，不是 DeepSeek/Codex 官方最佳阈值；没有实际发送 1M 输入做负载验证。当前仍按字符估算 token，原始归档、确定性账本、完整近期工具组与 read_context 保留；未声称已经复制 Codex 的模型摘要质量。Codex 配置本身也区分 `model_context_window` 和 `model_auto_compact_token_limit`。官方原始页面/源码缓存见本轮 tmp 中 deepseek-pricing.txt、codex-config.txt、codex-compact.txt；后者为可变 main，不是固定提交。
- **给模型选择权，而非宿主盲重试**：字段校验返回具体约束（如 max_lines maximum=80），不回显提交值或完整原始异常。浏览器只读导航超时/不可用，在浏览器清理成功后成为可恢复 availability；工作副本命令超时，只在容器终止明确确认后反馈可检查/修复，提示可能已有部分改动。不自动重放命令，不对点击/填表等不确定副作用放宽。当前能力与收据优先于历史停用提示；模型可自行选择其他已广告工具。沿用整轮预算、取消和连续参数错误上限；权限、私网、未知故障、清理未确认仍停止。
- **在既有检查点扩展交付状态**：working → verifying → repairing → verifying → committed/failed；验收次数、修复次数、初始版本、已验收版本与最后程序结果持久化。恢复不重置修复预算；旧源码检查点仍不能跨源码漂移自动恢复。没有把已存在的任务检查点重新包装为“首次加入”。
- **独立确定性验收**：新增每轮可选 Python unittest 契约，开始前冻结 work 中指定测试目录的全部内容，在无网络 Docker 一次性副本运行固定标准库 runner。需要 test*.py、实际至少一个非跳过测试、真实成功退出码和有界结果；零测试、删改/新增冻结测试、超时、执行不可用、work 在验收时改变均不能提交成功。每次验收消耗原有工具与墙钟预算，默认允许 2 次修复、上限 3 次；宿主把程序输出作为不可信数据交回模型，不代替模型选修复方案。仅证明这些固定用例，不是任意业务、安全或模型质量认证，也不声称能防恶意 Python 自篡改 runner。
- **本地工作版本与显式恢复**：SHA256 内容寻址版本存于模型工具路径之外。网页可选择恢复本轮起点或已验收版本；只在会话无活动/排队/待恢复任务、无活动/未知后台进程时允许。预览后 CAS 再核对，保留恢复日志、完整 displaced 工作副本；不修改原项目、聊天历史或 outputs，不自动回滚，不递归删文件。崩溃未完成的恢复日志阻止继续覆盖。只支持完整的有界 UTF-8 文本 work：最多 200 文件、8 MiB 总量、256 KiB/文件及原深度限制；存在排除/非文本条目则拒绝建立不完整版本。
- **Git 边界不变**：现有 Git 状态/diff/log 为只读；本次 committed 指本地验收版本登记，不是 Git commit。未初始化当前工程 Git、未 reset/commit/push、未修改用户远端。

### 验证与证据

证据目录：`D:\AgentHarnessRuntime\tmp\lifecycle-upgrade-20261029`。

- 最终冻结整仓 **984/984 通过、0 跳过、108 文件无漂移**（570.83 秒，final-regression/）。子测试进程仅对 loopback 设置 NO_PROXY，系统代理未改。`pip check` 通过；前端生产构建通过；新增独立微量离线评测 **10/10**、无基线退化。
- 最终源码真实 Docker、协议替身模型：第一次冻结测试失败 → 明确程序反馈 → 修复 → 第二次 2 个测试通过，repair=1、attempts=2，本地版本保存成功（final-docker/）。**此项 MODEL_API=NOT_RUN**，不是实模成功率。
- 独立 8779 网页/真实 HTTP：真实 Docker + 协议替身模型的修复/验收状态显示、点击恢复起点/通过版本、桌面 1440 与移动 390 无水平溢出、页面零 JS 异常；真实接口拒绝陈旧 CAS、错误数据类型、多余字段、错误 Origin、无 Cookie。QA 服务已关闭，未混入生产数据。截图转发环境下 SSE 不能持续透传，会显示重连提示，不把它计为生产 SSE 连通性证明。
- **真实 DeepSeek 工具修复冒烟**：live-code-verification-v2.json，6 次实模请求、9 次工具（含宿主验收），参数错误经字段反馈后自行纠正，4 个冻结 unittest 通过；该实模未触发宿主验收后的修复次数，不把协议替身闭环冒称实模修复实测。随后小幅收尾代码由最终冻结整仓/Docker 覆盖；该实模不是最终源码逐字节冻结的模型基准。
- **真实原调研续跑**：相同历史、“继续”、模型与总预算，独立空工作区；24 次实模请求、40 次工具、15 次成功搜索后完成输出。包含只读 browser 不可用后继续选择其他工具，**只证明链路可恢复，不证明城市排名事实正确**。原始重复参数错误导致失败的首次实模证据保留，未覆写隐藏。

### 运行状态与下一次启用

自动重载命令被执行环境策略拦截，整条命令未执行；已只读复核旧 8765 listener 26864 / launcher 15044 仍运行，偏好 models 仍为空。**新版后端与 128k 建议尚未加载/应用到日常服务**；磁盘静态前端已更新，需一起重载后使用新按钮。已备份重载前 SQLite（10 会话、26 turns）及原始偏好；这是准备快照，不冒称已完成重启后完整性复核。

用户停止本项目旧 Web Python 实例后，从本目录运行：

```powershell
& .\scripts\start-web.ps1 -Port 8765 -ExecutionImage python:3.12-slim
```

重载后在工作偏好为 DeepSeek 官方精确模型配置容量 1000000、自动压缩阈值 128000、近期保留 32000；或在旧服务已停止、偏好未改变时运行本轮 configure-deepseek.py（带原字节 CAS 校验）再启动。其他模型/偏好与旧轮冻结配置不改。后续先复核真实执行自检、会话/表哈希及偏好预期变更，再在已有 work/tests 的新一轮勾选“Python 冻结测试 + 验证版本”实用；不自动重跑旧生产任务。


## 2026-10-28 微量评测项目（新增，独立于 Runtime）

- 新增 `eval/micro/`：10 个离线契约用例 + 5 个有界真实模型用例；离线 10/10，完整 `--mode all` 15/15 通过（`deepseek-flash`，2026-10-28，证据 `tmp/microeval-all-20261029-final10`）。单次运行不是成功率基准，费用未知不填 0。
- 每次升级默认跑离线（0 模型、约 1 秒）；改了提示/工具/上下文/恢复再跑 3 个 live；改搜索/网页再加 2 个联网 live；Docker 12 案例与整仓 pytest 仍只在里程碑/发布跑。
- 用法与用例 schema 见 `eval/micro/README.md`；两个推荐项目定位、升级期门禁、最终优化路线和联网工具专项诊断见 `eval/micro/PLAN.md`。
- 本轮未修改 Runtime、工具、搜索、前端、配置或 Key；未启动 Docker、未重启 8765。联网专项只给证据与建议：turn `37978f6b8b5a4e538bd6f4b8eb78e11c` 在 5 次 `web_fetch` 不可用后因 `browser_navigate` 超时被归为 `resource/stop`，整轮无回答；建议 P0 把只读 browser 超时转 availability、availability 失败达阈值强制收尾、补 `tool_stats`，均待单独授权实施。

## 2026-10-28 DeepSeek / OpenHands / SWE 定向核对（研究决策，尚未集成）

本节回应模型专属优化与开源模块复用问题，不改变下方实际运行状态；不将“已读取上游实现/测试”记为“本项目已实现/通过评测”。当前工程是自研、单主 Agent、原生工具调用驱动的有状态 Harness，已有完整工具批次、确定性上下文治理、检查点、预算/取消、受控执行与本地工作台；不是只有 prompt + while 的最小示例，也不是已达到上游全部能力/榜单成绩。

### 核对的三个具体问题与结论

| 当前实现 | 参考机制（源码及测试已读） | 实际缺口与决定 |
|---|---|---|
| provider.py 官方 DeepSeek 请求显式 thinking=disabled；非空 reasoning_content 在流式/非流式均拒绝，避免默默丢弃协议字段 | 官方 DeepSeek 思考 API；官方 Harness 的模型能力、思考档位及 replay 元数据隔离 | 保留非思考模式；下一轮优先加入可选 DeepSeek 思考档位。不能只改 enabled 一行，须一起处理历史回传、流式、预算、检查点、跨模型/端点兼容。中转支持必须单独验证，不因同名模型自动推定 |
| context.py 已有大输出哈希归档、read_context、确定性账本/近期组保留、精确来源片段 | 官方 tool-result-pruner 保留头尾、非文本块及原日志；compaction 的日志/模型视图分离 | 不换成另一套压缩或默认 LLM 摘要；只在实际长输出丢关键尾部的案例中增补头尾策略并做对照。这些是上下文工程，不是修改注意力权重 |
| Runtime 已阻止连续工具错误，但未见独立的“成功却原样重复、无进展”结构化提醒 | 官方 repeat-tool-reminder（同工具+规范化完整参数，默认 3/5/8，advisory）；OpenHands stuck detector 的 action/observation 对照 | 值得迁移小机制，不引入其整个运行时。先按请求给有界提醒，不自动重试、不重放副作用、不直接判失败；合法轮询/结果变化须区别处理。恢复保存检测状态、用户新要求重置语义须验证 |

### 模型名、协议与“注意力缺陷”证据边界

- 2026-10-28 所读官方首页：API ID 为 `deepseek-flash`，服务模型为 `DeepSeek-V4.1-Flash-1017`。中转站的别名/版本不由官方首页证明。本轮没有改本地模型配置或调用付费模型确认当前账户路由。
- 所读思考指南：OpenAI 格式支持 thinking 开关与 low/high/max 努力档位；请求携带 tools 时，全部先前轮次的 reasoning_content 应完整回传；不带 tools 时不必回传。实现应按实际协议能力冻结配置，不照搬旧版“只回传当前用户轮次”的经验；内部协议保留不意味着向前端展示内部推理。
- 官方 Harness 当前原生 DeepSeek adapter 使用 Messages 协议，支持思考/签名等 replay 元数据；我们走 Chat Completions，不能直接照抄 wire 格式或把跨模型签名通用化。无需为支持思考而强制把现有客户端改成 Messages。
- 本轮读到的 tool-result-pruner、repeat-tool-reminder 是已实现机制；缓解任务失焦的收益仍是待本项目对照验证的假设，不是已经证明某个模型存在/被修复了特定注意力缺陷。V4 的长上下文架构说明也不能直接证明 V4.1 在我们的任务上的失误原因。
- 社区 `yuanchenglu/oh-my-deepseek-harness` 是 Hermes 定制的另一项目，不是官方 Harness。其 I-17 只注入意图相关提示，不调用 reasoning_effort；I-18 源码/测试只有首轮时间文本，作者记载 latest_reminder 角色被 API 拒绝后的降级，不等价于恢复注意力。不能将这些声明当作官方 API 能力；不搬其 Hermes hooks、记忆微服务和隐式用户目录读取。

### 复用边界：优先选择，而非整套拼接

| 来源 | 采用/候选 | 不采用及原因 |
|---|---|---|
| 官方 DeepSeek Harness（TypeScript / 插件生态） | 优先移植思考协议的职责边界、重复工具提醒；保留原日志/独立模型视图；压缩头尾策略按真实缺口补充 | 不把 TS 核心包嵌进 Python 再套第二主循环；不替换 SQLite/检查点；不默认开启额外 LLM 摘要 |
| OpenHands SDK | 有持续终端需求时，把其 terminal 当容器侧窄服务候选；借用 stuck detection 的案例与小算法 | terminal 依赖 SDK 的 action/observation/conversation 类型，不是独立的安全沙箱；不得接宿主 PTY fallback。是否复用待会话状态、取消、重启与容器边界专项验证 |
| SWE-agent / mini-swe-agent | ACI 的有界搜索、行号窗口、编辑前后 lint 差分反馈；必要时选容器侧脚本或现有工具的小增强 | 不重复新增已有 search/hash edit；不将第二套 Agent 当主框架。所读 SWE-agent README 建议后续优先 mini，这是作者当前方向，不是本轮复测成绩；旧观察强行 last-N 可能损坏缓存，也不直接替换现有策略 |
| 社区 oh-my-deepseek-harness | 只保留有本地真实需求、可验证的少量提示策略作为候选 | 不移植整套 Hermes 插件/记忆服务器；日期提示与已有请求内日期重复，不能据此宣称注意力提升 |

建议结构是“一个通用 Runtime + 可选 DeepSeek 优化档”，不是按供应商复制 Harness。思考开关与通用循环提醒分别配置，配置随轮次冻结；默认值与迁移必须保留现有行为。整合顺序建议：先模型思考协议 → 重复无进展提醒 → 真实案例证明必要时补长输出头尾；持续终端由执行/工具负责人另行核对。RSI、长期记忆及整体评测职责不变。

### 下一轮验证契约（尚未运行）

- 正常：同一 coding/研究固定任务，以实际文件/独立测试/引用收据判断完成；关闭/开启优化档对照请求数、重复调用、上下文、延迟和费用，不只比较回答观感。协议替身与真实模型分别记录，固定小任务结果不泛化为 SWE-bench 或通用成功率。
- 失败：中转不支持思考/字段缺失明确报错，不静默换模型/端点；同名工具不同参数、相同调用但观察变化、合法轮询不能被简单封禁；超长工具文本仍可依原哈希回读，保持工具调用/结果配对。
- 中断：思考流取消关闭连接且不启动新工具；检查点恢复保留必要协议字段和原预算/配置；未决副作用仍 WAITING_USER，不因提醒/思考模式自动重放。会话恢复、文件回滚、命令中断后安全续跑分别验收。

### 读取版本与原始证据

只定向读取相关文档、源码与回归测试，没有安装上游依赖、运行上游整仓测试或执行模型质量 A/B；本次只有研究缓存与本节文档更新，未重启服务、未改源码/Key/模型配置，不能沿用其他开发线的回归数字作为本轮验证。

- 官方 API：[模型入口](https://api-docs.deepseek.com/)；[思考与工具回传](https://api-docs.deepseek.com/guides/thinking_mode)。网页为 2026-10-28 读取，非固定版本。
- 官方 DeepSeek Harness：`f3803c96974ad4a94195fb97e5c637e9c2a3afe3`（2026-10-27）。[架构](https://github.com/deepseek-ai/deepseek-harness/blob/f3803c96974ad4a94195fb97e5c637e9c2a3afe3/docs/architecture.md)、[原生 provider](https://github.com/deepseek-ai/deepseek-harness/blob/f3803c96974ad4a94195fb97e5c637e9c2a3afe3/packages/llm/llm-deepseek/README.md)、`packages/llm/llm-deepseek/src/replay.ts`、`packages/compaction/compaction-tool-result-pruner/{src/index.ts,tests/tool-result-pruner.spec.ts}`、`packages/guard/repeat-tool-reminder/{src/index.ts,tests/repeat-tool-reminder.spec.ts}`。
- OpenHands SDK：`46b1fa5cb91ada17e6ec938c7e8624a4fa19fa98`（2026-10-27）。`openhands-tools/openhands/tools/terminal/README.md`、`openhands-sdk/openhands/sdk/conversation/stuck_detector.py`、`tests/cross/test_stuck_detector.py`。
- SWE-agent：`3ea751c087f32b16e039a2233dd6eefecef325d5`（2026-07-16）。README、`tools/search/bin/search_dir`、`tools/windowed_edit_linting/bin/edit`、`sweagent/agent/history_processors.py`、`tests/test_history_processors.py`。mini-swe-agent：`04d809ceab9df28f9adaed044884180159172930`（2026-09-03），README 与 `src/minisweagent/agents/default.py`。
- 社区 oh-my-deepseek-harness：`abcd7f55f5336020b4a73c53caec25b41094e7c3`（2026-10-08）。README_EN、`src/deepseek_harness/latest_reminder.py`、`tests/test_latest_reminder.py`。
- 公开原文缓存及版本索引：`tmp/harness-reference-20261028/versions.json`、`files.json` 与按仓库分组的源码文件。上游元数据报告 MIT；真正拷贝代码前仍须保留相应许可并核对依赖许可。读取和归纳不等于已复用代码。

## 2026-10-28 调研主链路修复：来源不可用可继续、保源压缩与预算收尾（当前）

**日常 8765 已加载本节代码，launcher 15044 / listener 26864；真实搜索自检 PASS，原 Docker 执行边界 validated=true。** 在无活动/排队/待恢复任务时备份 SQLite，只重启确认身份的项目 Python，不关闭用户终端。端口、存储、镜像、模型配置与偏好不变；旧失败记录不覆盖，不自动重跑生产任务。下方 919 项搜索升级与其进程号属于上一阶段。

### 来自实际失败，而不是只跑简化冒烟

- 用户原轮 `7a57280125e54d73bbf2794e0a031ea1`：搜索返回 search_unavailable，随后人社部首页没有提取到正文，document_no_text 被当成致命错误，导致同批后续工具不开始，整轮无最终回答。
- 旧搜索失败没有保存原始上游响应，**不能证明过去具体是哪一种格式**。本轮相同查询实测返回 8 条，保留原始 MCP 样本；只扩展明确元数据次序/Published Date/CRLF 兼容，增加解析阶段诊断，不声称已穷尽上游变化，也不把异常文本伪造为结果。
- 首次原题实模复验又暴露预算问题：24 次真实请求、14 次成功搜索、3 次成功网页读取，仍 LIMITED / step_budget、没有最终回答。保留这次失败，不以增加预算掩盖。

### 当前机制与不放宽的边界

| 链路 | 改动 | 边界 |
|---|---|---|
| 外部网页可用性 | web_fetch 仅把已知外部无正文/不支持格式/网络超时等转换为 web_source_unavailable；当前 Runtime 缓存规范 URL 的失败，不重复敲同一失败来源；同批其他来源可继续 | 私网/混合 DNS/文件权限/未知解析或内部故障仍停止；不绕过登录、反爬或 TLS，不开放额外格式/网络工具 |
| 错误归因 | search_unavailable / web_source_unavailable 为 availability；不计作模型连续参数错误，其他错误仍按原规则累计 | 总时间、请求、工具与输出预算不增；取消不变；真正连续三个 invalid_arguments 仍停 |
| 上下文保源 | 大网页结果保留精确有界前缀与原归档 ref；压缩保留最多 8 条/8000 JSON 字符的 web_source_cache，区分搜索发现摘要与 fetched_page_excerpt | 不是模型生成总结，不将搜索摘要提升成读过原页；原文仍保存在哈希归档；source_untrusted 标记保留；不保证片段覆盖全文关键事实 |
| 调研收尾 | 当前聊天轮用过网页工具且接近剩余请求/工具/输出/时间预算时，下一次请求不再广告工具；要求按实读证据给有限结论和缺口 | 不是追加请求或超预算兜底；剩余一次请求仍受硬预算/超时约束，不能保证外部故障下必定生成回复；拒绝收尾请求擅自返回的工具调用，不分发副作用 |
| 能力与可见性 | 请求内加入本地日期、首页不等于报告、失败来源不能声称已核实等说明；历史 document_no_text 有可读解释 | 说明只在当前请求中，不能污染持久系统历史；不改旧轮次状态/用户消息；非调研文件任务不强制收尾 |

### 验证与诚实的验收范围

- 修复前新增回归：18 failed / 4 passed；修复后相关专项 **194 passed**。包含同批继续、重复失败来源不重试、连续外部不可用、私网/未知内部错误仍停止、真实解析 worker、元数据次序、来源摘要与归档、流式/非流式收尾以及收尾不分发工具。**最终整仓 951 passed / 0 failed / 0 errors / 0 skipped**，557.92 秒，106 个源码/前端/测试/依赖/启动/搜索配置文件在测试前后 SHA256 一致，交付前再次对照冻结文件也一致；详见 `tmp/research-chain-fix-20261028/final-regression/test-verification.json`。
- **真实网络边界 PASS、模型 NOT_RUN**：人社部首页真实 document_no_text 转可用性收据后，同批读取 Python 官方文档成功并结束。不是实模能力验证。
- **原题相同模型/参数/预算/上下文实模复验：执行接线 PASS**。独立空会话，未读取或修改生产历史；24 次真实模型请求、43 次工具，其中 13 次搜索、13 次网页读取。第 24 次请求 tools=[]，实际触发 research_synthesis，最终 COMPLETED 并引用了 3 个有成功网页读取收据的来源。期间 2 个来源不可用和 3 次 read_context 参数错误全部保留。
- **原题答案质量人工检查 NOT_PASSED**：来源列表中只有 3/7 URL 有成功 web_fetch 收据，其他来自搜索发现，回答却泛称数据均来自原页；南京/苏州合写导致实际推荐 11 个城市；企业规模百分比推导有内部不一致；部分生活成本/学历门槛判断超出证据。回答原文未改写，执行接线通过不等于用户全部要求通过，也不是独立事实验收。后续应对来源溯源、数量约束与事实检查补任务契约/评测，不能把这一次完成记为通用研究能力成功率。
- 本机系统代理会截获部分 localhost SDK 协议夹具：一次冻结全量为 940 passed / 11 failed，失败集中在这类夹具。**只在最终 pytest 子进程给 127.0.0.1/localhost/::1 设置 NO_PROXY**，不改系统代理、不放宽生产网络；单独 27 项 SDK 夹具复验通过。该失败运行完整保留。另一次较早 944 全通过运行因源码中途变动，不作为最终冻结证明。
- **生产重启保护 PASS**：重启前后 10 会话、25 条原始 turns，SQLite 各表逻辑摘要、偏好、模型/搜索配置完全一致；真实 `/api/search/check` PASS、execution.validated=true。本轮生产 MODEL_API NOT_RUN，没有自动重跑用户任务。pip check 通过；本轮无前端源改动，不重复构建。

证据唯一目录：`tmp/research-chain-fix-20261028`。重点看 `original-case.json`、首次失败与 v2 接线/质量记录、`live-boundary-verification.json`、`final-regression/`、`production-verification.json`、备份与 `changes.diff`。RSI/长期记忆未推进。

## 2026-10-28 联网搜索补齐：真实 Exa 搜索、能力状态与可读失败反馈（上一阶段）

**日常 8765 已加载本节版本，搜索与原 Docker 执行自检均通过；用户只需刷新网页并重新发送一轮。** 本次已在无活动/排队/待恢复轮次时备份 SQLite，重启仅项目 Web Python 进程，没有关闭用户终端。当前后台 launcher 17228 / listener 2140；仍使用原端口、runs/chat、模型配置与 `python:3.12-slim`。下方“等待用户重启”等描述是之前阶段的历史状态，不替代本节。

### 真实问题与方案取舍

- 用户真实任务“联网调研 AI 应用开发求职城市”调用 web_search 后立即 FAILED；工具回执确认为未配置 AGENTHARNESS_SEARCH_URL，不是 Docker 故障。原实现只有 SearXNG 协议接线，而且仍向模型广告未配置工具；service_unavailable 被通用错误策略直接终止。
- 优先检查成熟方案及原始来源：[Exa 官方 MCP 文档](https://exa.ai/docs/reference/exa-mcp)、[MCP Streamable HTTP 规范](https://modelcontextprotocol.io/specification/2025-03-26/basic/transports)、[SearXNG Search API](https://docs.searxng.org/dev/search_api.html)。官方文档声明可无 Key 开始使用；本轮实际读取 Exa initialize/tools/list 元数据并按当前 web_search_exa 的 query/numResults/objective schema 验证，不猜旧参数。
- 有界探测的 8 个 SearXNG 公共候选未通过，不穷举或自动跨站切换。Bing RSS 虽返回结果，但其响应用途限制不适合本 Agent 综合链路，未采用。Monid 仅目录发现；候选为需授权凭据/付费调用的服务，未集成、未继承其 Key。本轮无新增依赖。

### 当前实现与边界

| 环节 | 当前机制 | 边界 |
|---|---|---|
| 服务配置 | `search.py`；专用 `config.local.search.json` 设 `{"provider":"exa"}`，固定 Exa 官方 HTTPS 端点；兼容现有 AGENTHARNESS_SEARCH_URL 的 SearXNG 路径 | 环境显式覆盖本地配置；缺失/无效/disabled 均不猜服务。配置文件从工作区读取与工作副本导入排除；模型密钥文件不变。配置成功不等于实时可用 |
| 固定协议适配 | initialize → notifications/initialized → 固定 tools/call web_search_exa；匹配 JSON-RPC id，解析有界 JSON/SSE；结束时尝试 DELETE 本次临时 MCP 会话 | 不是通用 MCP 客户端，不加载远端工具集或执行远端指令；仅发送 <=300 字公开查询、结果数量和固定 objective。无完整聊天/文件/Key |
| 网络边界 | 复用公开 URL/DNS 校验、IP pinning、原 Host/TLS SNI；HTTPX trust_env=False、无认证/用户 Cookie、TLS 验证保留；25 秒搜索期限、256 KiB 响应上限 | 不跟随 POST 重定向，不自动重试或换服务；私网/混合 DNS 仍按授权错误停止，不降级为可绕过的搜索失败。HTTP 流与客户端在失败/取消后关闭；DELETE 不支持不影响实际流关闭 |
| 结果与来源 | 真实 title/url/snippet、提供时保留 published_at，标记 retrieved_at/source_untrusted；过滤非公开 URL、重复与超限内容 | 非结构化错误不伪装成结果；摘要不是独立事实验收，关键事实需 web_fetch 读取原页并核对日期、口径，不强凑排名 |
| 广告与失败 | 未配置不广告 web_search；请求上下文中有真实能力说明。限流/不可达/格式异常转 search_unavailable，反馈模型；本轮撤下该工具，避免重复敲故障服务 | 仅该只读搜索错误可返回模型解释，其他未知错误、文件权限、执行隔离边界和连续错误预算不放宽。上下文能力说明不污染持久历史 |
| 用户可见性 | 顶栏“搜索 · Exa”/“搜索未配置”；显式状态弹窗与 POST /api/search/check，固定公开查询实测并列出来源 | GET/页面刷新不发搜索或模型请求；自检无需模型，受原 Cookie/Host/Origin/JSON 边界保护。已配置与自检通过明确区分，服务额度/限流仍由上游决定 |
| 旧错误说明 | runview 为历史 tool_service_unavailable / tool_search_unavailable 提供可读提示 | 不修改旧轮次状态、回复或工具记录，不自动重跑失败任务；更新源码后的旧检查点仍需遵守原版本闸门 |

### 已执行验证

- **最终整仓 919 passed / 0 failed / 0 errors / 0 skipped**，新增 42 项搜索专项；104 个源码/前端/测试/依赖/启动/搜索配置文件在全量前后 SHA256 一致。pytest 495.01 秒，wrapper 499.14 秒；没有删断言、跳过测试或用无网络替身冒充真实服务。
- 专项覆盖配置优先级/关闭/无效配置、JSON/SSE/id/超限、固定协议与查询边界、公开 DNS/URL、302/401/403/429/500 不重试/不切换、超时/取消关闭流、无结果、工作区私密配置拒读、运行器错误后模型解释且撤下工具、Cookie/JSON 自检与零模型调用。
- **真实搜索 PASS**：官方文档查询与 AI 应用开发招聘查询均返回真实 URL/摘要；最终协议版本（含临时会话收尾）再次通过。不能把检索到招聘页面算作“城市前十名已经完成调研”。
- **真实 DeepSeek 接线冒烟 PASS**：9 次真实请求、10 次工具，含 2 次 web_search 与 2 次 web_fetch，最终中文回答引用已读 Python 官方文档。期间 2 次 read_context 错误留在轨迹，未隐去；本轮未优化上下文检索效率。这是单次联网链路验证，不是研究质量/成功率基准。
- **真实网页 PASS**：独立 8779/空存储/禁用模型工厂、项目 Chromium 原生沙箱；点击状态→真实搜索自检→来源链接展示。1440 与 390 宽度无横向溢出，0 页面异常/非预期 HTTP 错误，截图已打开检查；错误提示交互另用明确标注的限流替身，不冒充真实限流请求。独立 QA 服务和浏览器已关闭。
- 前端 tsc + Vite 生产构建通过，pip check 通过。**日常服务重启后真实 /api/search/check PASS，execution.validated=true**；10 会话、24 条原始 turns（另有分支继承展示），SQLite 各表逐行逻辑摘要、偏好和原模型配置 SHA256 与重启前完全一致。生产会话中未新增模型请求或自动重跑用户任务。

证据单一目录：`tmp/search-integration-20261028/`，含 before 原件、选择与官方元数据、初始失败/最终日志、JUnit、freeze 前后清单、真实搜索/真实模型轨迹、网页截图、SQLite 重启备份及生产复核。`summary.json` 为本次结果索引。

### 使用与后续边界

刷新当前页面，顶栏打开“搜索 · Exa”可显式自检；随后在原会话发送新消息或新建对话重试用户任务，不恢复旧失败检查点。当前无 Key 服务已经实测可用，但不承诺无限额度、持续可用或任意页面可读；若未来服务限流，需要自己的授权服务/额度，不静默接入其他 Key。用户原“求职城市前十”整题尚未由本次验证代做，仍需真实调研并人工核对排序依据。RSI、长期记忆与其他主链路边界仍后置。


## 2026-10-28 主链路升级：工作副本、持久控制、真实修复与可复现验收

**源码与工程验收已完成本轮升级；日常 8765 仍是用户此前启动的 controls-only 旧实例，需要用户从新启动脚本重启一次才加载新版后端。** 本轮未停止该实例、未给它热开执行权限，生产 9 会话 / 24 轮及完整 HTTP 详情、凭据文件和偏好哈希与迁移后保持一致。以下迁移与早期阶段章节保留历史事实，不替代本节当前状态。

### 当前主功能链路与边界

| 环节 | 当前落点与机制 | 明确边界 |
|---|---|---|
| 授权输入 → 工作副本 | `workcopy.py`：绑定工作区内选相对目录，先预览文件/字节/SHA256，用户再用冻结 token 导入空 `work/`；原文基线和回执在不挂载的 `workcopies/<session>/` | 只复制现有读取策略允许的 UTF-8 文本；隐藏/凭据/生成/忽略/链接不复制；200 文件、8 MiB 总量、单文件 256 KiB、12 层/5000 遍历项。不是全仓二进制快照、Git worktree 或原仓原地修改 |
| 导入发布 → 幂等恢复 | prepared/committed 回执、独立 staged-work、同盘原子发布；普通准备失败仅清理本次逐项记录；发布或回执失败须用户显式重试 | 同 token 只能确认原导入，不能覆盖已修改 work；若已有副作用但字节不符，报告 uncertain，绝不自动重放。排队/运行/待恢复轮次或未确认进程阻止导入 |
| 工作副本 → 真实执行 | `web --execution-image <现有镜像>` / `start-web.ps1 -ExecutionImage`；`ChatManager.start` 等待真实 prepare 后再启动 worker，复用 `DockerWorkBackend` | 默认仍不探针、不开放命令；失败保持禁用、无宿主 Shell 兜底、不拉镜像。只挂载会话副本、固定镜像 ID、无网络/密钥、非 root/只读 rootfs/资源限制保持 |
| 任务计划 → 必要提问 | `agent_control.py` + Dispatcher + 原 Runtime：`update_plan` 记录最多 12 步且最多 1 个进行中；`ask_user` 保存问题、稳定调用回执并暂停 | 不是内部思维链；计划完成不是验收。提问后同批后续工具成对记录为未开始，不继续写入；回答不扩大任何能力权限 |
| 用户回答 → 本轮恢复 | 回答端点走既有本机 cookie/Host/Origin/JSON 边界；稳定问题/请求 ID、持久用户补充、同轮预算和原模型配置恢复 | 重复回答幂等，修改重试内容拒绝；取消不能复活。问题落盘而工具结果未落盘时，也可显式回答后依回执恢复；GET/重连不会自动启动模型 |
| 修改 → 可检查交付 | 实读 hash 的 `edit_file` 与原 Runtime 执行真实命令；工作副本面板展示相对保留基线的新增/修改/删除、before/after SHA 和有界 diff，可导出当前允许文本 ZIP | 原工作区不回写；diff/ZIP 不是测试。链接使检查闭锁，生成/非支持格式不计入文本包并显示跳过；默认现有 Python 镜像不承诺 npm/依赖安装/任意语言构建 |
| 任务 → 独立验收 | `eval/harness_tasks.json` 冻结 12 个手工小型 Python 修复任务；`eval/run_harness.py` 复用会话、导入、Runtime、Dispatcher、容器 | scripted 明确是协议驱动工程验证，不是模型分数。最终将候选实现与评测端原始测试放入另一份隔离工作目录验收，不信模型最终话术，也不信 work 内可能改过的测试 |

这些实现沿用既有 Codex 工具编排/权限分离、OpenCode 独立工作区、Pi 持久控制的职责取舍；本次根据本地实际缺口实施，不引入整个 Agent SDK、Git worktree 管理或上游协议兼容层，不把参考项目的功能算作本项目已实现。原参考版本和静态核对记录仍见下方既有章节。

### 验证前契约与实际结果

- **输入/预期/失败标准**：固定 bug 源码与不可由 Agent 回写的原始工作区；导入不含私密文件；真实容器先失败、实读 hash 修改、再通过；评测端固定测试独立验收；任何 source drift、输入被改、命令清理不确定、验收未运行或超限均不能记 PASS。故障场景在真实命令生效后、持久结果前注入中断，恢复应停 WAITING_USER、marker 仍为 1、零续发模型请求。
- **新增 48 项专项通过，最终整仓 877 passed / 0 failed / 0 errors / 0 skipped**；103 个源码/测试/前端/依赖/评测/启动脚本文件在全量前后 SHA256 无变化。pytest 376.97 秒，wrapper 380.94 秒；JUnit、日志、冻结前后清单和先前红测/失败均保留。没有为了通过而删断言、跳过 native browser 或放宽边界。
- **12/12 固定工程任务通过**：72 次离线协议响应、72 次工具，**模型 API NOT_RUN**；每个任务都实际观察到非零→零退出码，另一份容器目录中的评测端测试通过，原始输入不变。覆盖加法、夹限、保序去重、分块、均值、阶乘、slug、回文、空白归一、CSV、median、折扣。不冒充 SWE-bench/真实用户任务或模型能力基准。
- **1 次真实 DeepSeek addition 冒烟通过**：7 次真实请求、11 次工具；轨迹含 list/read/update_plan/run_command(1)/edit_file/run_command(0)，仅 module.py 发生修改；原工作区和原测试保持、独立容器验收通过。只是一例供应商接线与修复闭环，不外推成功率、业务效果或成本。
- **恢复反例真实通过**：容器写 counter.txt 后注入取消，首次 INTERRUPTED；恢复 WAITING_USER / uncertain_tool_outcome；counter=1，真实命令执行 1 次、恢复模型请求 0 次。不是在生产服务上杀进程，也不声称已实现任意未知命令的自动恢复。
- **真实启动自检通过**：独立空测试存储显式 execution_image 启动，真实 Docker prepare 先完成，worker 与 registry 再绑定，0 会话/0 模型请求；生产实例未动。独立 `work-check` 亦 PASS。
- **真实网页接线通过**：项目 Chromium 原生沙箱、专用 8779/独立存储/协议替身；点击预览→确认导入、私密文件排除、同一轮连续两次提问→回答→恢复 2 次→完成实际检查，0 页面异常/HTTP 错误。桌面与 390px 移动截图/宽度检查通过；测试服务与浏览器关闭。前端 tsc + Vite 生产构建、pip check 通过，无新增依赖。

### 使用入口与仍需用户的一步

当前 8765 的 listener 9316 / launcher 476 是用户此前显式启动的进程。本轮不停止用户终端，也不重复尝试此前被策略拒绝的自动重载。确认没有活动任务，在该服务窗口 Ctrl+C，随后在普通 PowerShell 执行：

```powershell
Set-Location -LiteralPath 'D:\AgentHarnessRuntime'
& 'D:\AgentHarnessRuntime\scripts\start-web.ps1' -ExecutionImage 'python:3.12-slim'
```

默认不传 `-ExecutionImage` 仍为无命令模式；显式传入也只有真实自检 PASS 才可用。仍用 8765、原 SQLite/会话/配置，不新建第二套日常服务。重启后刷新页面：绑定项目→新建对话→结果/项目→预览相对目录→确认导入，再要求 Agent 复现问题、修改 work 并运行测试；必要问题在聊天卡片中回答。不要把导入、计划完成、模型结束或静态页面预览当成功能验收。

复现评测（每次使用新的 output 目录，默认 scripted 不调用模型；live 须显式选择）：

```powershell
& 'D:\AgentHarnessRuntime\.venv\Scripts\python.exe' 'D:\AgentHarnessRuntime\eval\run_harness.py' --mode scripted --output 'D:\AgentHarnessRuntime\runs\verification\harness-new-run'
# 单个真实供应商接线案例，会调用项目已授权的 API：
& 'D:\AgentHarnessRuntime\.venv\Scripts\python.exe' 'D:\AgentHarnessRuntime\eval\run_harness.py' --mode live --cases addition --profile deepseek --output 'D:\AgentHarnessRuntime\runs\verification\harness-live-new-run'
```

本轮证据唯一目录：`tmp/mainline-work-20261028-172953`；指针 `tmp/active-mainline-work.txt`。含 before 原件、各专项/全量/JUnit/freeze、scripted-12/live-addition 完整真实轨迹、真实启动、恢复反例、网页截图与生产数据复核；当前状态见该目录 `summary.json`。

### 后续不是“已经完成”的部分

主链路现已具备可复现最小工程闭环，但不宣称通用生产级 Coding Agent：任意副作用不确定时仍需人工核对，不自动重放；未做通用权限升级审批、生产运行中的平滑更新、完整依赖构建/联网安装、多语言大仓任务或多次独立模型评测。下一步在用户加载新版后，按真实使用暴露的链路问题完善验收契约与恢复，再扩展任务集做对照；RSI/长期记忆仍后置。

## 2026-10-28 全工程迁移完成：最终服务复核通过，旧源文件已安全移除

**唯一当前工程：`D:\AgentHarnessRuntime`。用户明确要求整个项目迁移，以不丢文件、保持正常使用为前提；不是仅建立第二套 Python。** 以下旧路径/权限阻塞章节保留当时事实，不能作为当前状态。

### 迁移与原件保护

- 源位置：`D:\jianshen\10_实习与求职\08_作品集项目\AgentHarness`。先以 `/COPY:DAT /DCOPY:DAT /SL /SJ` 复制数据/属性/时间与链接，**不复制旧安全描述符、不修改父目录或 Docker 管道权限**；无系统安装、镜像拉取或自动提权。
- 两次 Robocopy 均无失败；第一次在线复制后，确认没有活动/排队/待恢复任务，暂停旧 8765 做最后同步。原有 **154,160 个载荷文件 / 1,472,772,639 字节 / 101,000 个目录 / 101 个目录链接** 完整对照；每个文件 SHA256 一致，NTFS 具名流已枚举，原载荷未发现具名流。仅排除本次新建迁移证据目录以避免校验自身输出，目录内两份源端证据另行比对。
- 101 个链接均为历史测试目录 Junction，完整保留并将内部目标重定位到新项目，不跟随它们复制/删除目标。不能用旧项目根 Junction 作入口，因为能力根明确拒绝链接遍历。
- 原件保留到全量/页面/数据验证结束；需改变的启动器、安装元数据、数据库原件和后续源码兼容修复的旧版本分别保存在本次证据 `before-path-rebind/`、`before-finalization/`。保全校验先核对原件，再证明原字节存在于新副本或对应备份；不把使用中的 byte-lock 文件无法读取算作通过。

### 使用体验与路径

- 原 Python 安装 `D:\Python312` 不动；原 venv 依赖完整复制，离线重建现有 console launcher，重定位 activate、editable .pth、direct_url 和 active-* 指针。新 `sys.prefix`/项目导入均指向新工程，65 个已安装发行包，pip check 通过。不是从受限 Runtime 向全局解释器桥接执行。
- 源工作区 Low 标签保持原状，目的目录正常继承 D 盘安全描述符，项目解释器实际 Medium/RID 8192；引擎可达。
- SQLite 原数据完整备份并通过 integrity_check；仅重定位两处项目内部 workspace.path。会话/轮次/偏好/分支等其他表逐行逻辑摘要保持；既有分支无绝对产物根需要改写，seed 原字节与摘要均保持。**不重写历史检查点、消息、审计日志和旧来源叙述。**
- 新服务仍在 `http://127.0.0.1:8765`，保持执行工具禁用的原启动方式。迁移时原 **9 会话 / 24 轮** 的完整 HTTP 详情、会话元数据、响应/状态和偏好数据/版本均相同，只有预期的 workspace_path/preferences.path 重定位；配置文件字节不变。迁移期间用户已经完成的新一轮也纳入最终复制。页面重载需刷新 cookie，不清空浏览器同源草稿/会话。

### 真实环境暴露的问题与有界修复

- 初次整仓：812 passed / 4 failed / 0 skipped。此前 7 项 native sandbox 环境 skip 在新环境可实际运行；失败被保留，不改断言或重新标 skip。
- 私网 IP 字面量在 route 阶段才拒绝，虽未发出目标 HTTP 连接，却已启动浏览器并泄漏测试生命周期。`public_web.public_url` 现在同步复用 routable_public 提前拒绝私网、回环、组播和地址转换形式；域名仍逐请求 DNS 验证/IP pinning，显式授权的精确本机 origin 规则不变。
- 新 Chromium 没有默认带 `--enable-automation`，CDP 无法返回进程参数。明确添加该标志以完成真实沙箱/代理/profile 位置验证；不添加 `--no-sandbox` 或关闭浏览器保护。
- 工作副本容器继承官方 Python 镜像的 GPG_KEY 名称，触发现有“无 KEY/TOKEN 环境”探针。改为 `/usr/bin/env -i` + 固定最小 PATH/HOME/TMPDIR/Python IO 环境启动命令，保持全部探针断言、非 root、网络 none、只读 rootfs、cap-drop 和资源限制；不以忽略 GPG_KEY 或删除凭据检查掩盖问题。**当前代码真实 work-check PASS，model_api=NOT_RUN、execution_enabled=false。**
- 新增 13 项离线回归先红测 10 failed / 3 passed，再与浏览器、能力、执行组共 **179 passed**，包括真实浏览器交互和命令行沙箱/代理核查；协议替身与真实容器验收分开记录。

### 最终验收与下一步

- **最终全量 829 passed / 0 failed / 0 errors / 0 skipped**，91 个源码/测试/前端/依赖文件冻结前后哈希一致；pytest 258.52 秒，wrapper 261.43 秒。7 项此前被 native sandbox 环境阻挡的浏览器测试均实际运行通过。最终结果见 `tmp/relocation-20261028/test-verification.json`；不是模型能力任务集验收。
- 移除闸门再次完整核验 154,160 个原载荷文件及其新位置/原件备份 SHA256，旧源目录、文件时间/大小与 101 个链接描述均未改变；源端两份迁移证据也分别保全。49 个先前重定位/修复/运行状态原件及收尾时更新的 PID 原件均有明确备份，配置原文未输出。随后非递归摘除 101 个旧 Junction，再用原生 PowerShell 仅清理精确核验的旧工程内容；最终空目录被其他进程占用而保留，不强制关闭进程或句柄。不设置旧根 Junction、不保留第二份活跃工程。见 removal-gate.json、source-junction-detachment.json、source-removal.json 及 completion-verification.json。
- 此前自动重载遭工具策略拒绝，原命令未执行，相关证据保留。**用户已手动从新目录重启成功**，实际 listener 9316 / launcher 476；进程开始于最终三处源码修复之后，91 个最终冻结代码哈希再次一致。移除前后原 9 会话 / 24 轮完整 HTTP 详情、设置及配置哈希一致，没有活动/排队/待恢复任务。清理未停止、重启或替换用户前台服务；其 PowerShell 窗口需保持打开。
- 迁移证据统一在 `tmp/relocation-20261028/`：文件/链接清单、复制及保全校验、离线路径重绑、HTTP 前后快照、初次失败、修复 diff、红测/专项、真实 work-check、最终全量及原件移除闸门。迁移自身不调用付费模型，用户的原有 API 配置不输出内容。
- 主链路五阶段顺序不变。解除执行环境闸门不代表已完成工作副本导入、持久提问审批、修改-验证-修复、恢复和任务评测；现有网页不自动开放命令。下一步在新工程继续阶段一的工作副本与代表性真实测试任务。


## 2026-10-28 迁移前历史：环境检查已固化，停在实际进程权限卡点

用户已批准连续按五阶段顺序推进；不是只给方案，也不沿用此前逐小段停止要求。当前没有跨过第一阶段的真实执行闸门，不记为主功能链路成熟或最终交付。

### 输入、预期和失败标准

- 输入：项目 .venv Python、已安装 Docker Desktop、本地 python:3.12-slim；不读取开发助手/其他项目凭据，无模型调用。
- 预期：识别 Docker 引擎、当前进程完整性；实际挂载专用 probe 工作目录并完成现有 DockerWorkBackend 自检后才能 PASS。PASS 仅证明本次进程/镜像边界，不启用已运行服务。
- 失败：把普通 PowerShell 成功算作 .venv 成功；将 access denied 报作“未安装”；自动提权、改管道 ACL、用宿主/其他身份桥接绕过；诊断打印原始错误中的敏感内容；用替身通过当真实容器通过。

### 已执行与当前事实

- 只通过现有 Docker CLI 启动安装好的 Desktop，未改系统配置、安装/下载/删除镜像或重启 8765。启动客户端超时后重新查询，直接普通 PowerShell/全局 Python 的 Linux Engine 已可达，本地已有 Python 镜像。
- 从项目 `.venv` 运行 DockerWorkBackend.prepare 真正失败，保留 initial-isolation.json；不是未运行。只读 token 查询确认项目进程 RID 4096（low），其 Docker 子进程 access denied；独立普通进程 RID 8192（medium）只读 Engine 元数据成功。不是用户账号整体没有 docker-users 权限，不证明 WSL 损坏；低完整性来源未确定。
- 用户已在独立普通终端复验，报告 `tmp/execution-check-20261028T071741Z-d5261368/report.json` 仍为 low/RID 4096、docker_access_denied_low_integrity；无需重复相同检查。
- 只读 icacls 沿父目录核查：`D:\` 无显式 Low 标签；`D:\jianshen` 有显式可继承 Low Mandatory Level (OI)(CI)(NW)，下级项目与 `.venv\Scripts\python.exe` 均继承 (I) Low。项目启动器 SHA256 与 `D:\Python312\Lib\venv\scripts\nt\python.exe` 相同，后者未见 Low 标签，支持文件标签继承而非启动器内容异常的诊断。是谁/何时设置工作区标签尚未确定，不归因于某个应用。
- 微软 MIC 的 Process Creation 说明：普通用户启动进程受可执行文件完整性限制，因此换普通终端不足以消除文件的 Low 标签。原始核查摘要存 `tmp/mainline-20261028-132951/label-diagnosis.json`，参考 https://learn.microsoft.com/en-us/windows/win32/secauthz/mandatory-integrity-control 。
- 不在低完整性进程内套全局解释器作为执行桥，不改项目/父目录/管道 ACL 或安全标签，不自行搬迁。待用户确认独立普通用户运行环境方案；它须与受限开发工作区分离、显式启动并重新真实验收，不做自动执行兜底。

### 本次代码

- `isolation.py`：Windows TokenIntegrityLevel 只读查询；识别 Docker access denied 与 low-integrity 组合，未知查询明确 unknown；不把低完整性本身当作失败证明。Docker/环境原文不进诊断结果。
- `execution.py`：元数据失败保留明确诊断，不改变容器参数、权限或宿主兜底规则。
- `cli.py`：新增 `work-check [--image <现有本地镜像>]`，真实可达后调用现有工作副本边界自检，报告写 `tmp/execution-check-*/report.json`。不会拉镜像、启动模型、改已有会话或启用日常服务；BLOCKED exit 2，真实 PASS exit 0。
- 新增 `tests/test_execution_preflight.py`：完整性分级、原生只读 token 查询、错误分流、不泄露原始错误、元数据与真实边界分层、CLI 报告及失败闭锁。协议替身测试不是实际容器验证。

### 验证记录与证据

- 先红测：16 failed（功能尚未实现）；修复后新专项与既有 S2/执行层合计 **90 passed**。使用 `-p no:cacheprovider` 引发一条已知 cache_dir 配置警告，未隐藏失败或调整断言。
- 实际 `work-check`：**BLOCKED / docker_access_denied_low_integrity**，model_api=NOT_RUN、execution_enabled=false；当前没有运行任意模型代码或把命令工具开放给聊天服务。
- 本轮源码冻结整仓共 **816 项：809 passed，0 failed，0 errors，7 skipped**；7 项均为原生浏览器沙箱启动失败，交互 NOT_RUN，不算通过。90 个源码/测试/前端/依赖文件在全量前后哈希一致；运行日志 285.66 秒。结果、JUnit 和冻结清单见 `tmp/mainline-20261028-132951/`。测试通过不代替实际容器通过，真实 work-check 仍 BLOCKED。日常服务未重启、用户数据未迁移、模型 API 消耗 0。旧源码检查点仍按原版本保护拒绝跨版本恢复，不自动迁移。
- 本轮证据目录：`tmp/mainline-20261028-132951`，含原件备份、初始失败、红测、专项日志与普通进程元数据。`tmp/active-mainline.txt` 是指针。

### 用户协助点与后续顺序

独立普通终端复验已完成并仍 BLOCKED。建议用户确认后，另建 `D:\AgentHarnessRuntime` 的独立普通用户运行环境（先核验其标签/继承与是否已有内容），保留开发项目、原虚拟环境和 8765 服务，不改整个工作区的标签。由用户普通终端显式启动并运行真实 work-check；不得从受限运行时桥接或自动回退。该部署尚未创建，环境授权与真实容器验证仍待完成。

后续顺序不变：1）工作副本+真实容器执行；2）统一工具/控制契约+计划/持久提问审批；3）真实修改-验证-修复+独立验收；4）覆盖副作用与上下文的中断恢复；5）冻结约 12—20 个任务与可复现结果。未完成项不作交付宣称。


## 2026-10-28 主线第三段：代码项目交付、静态预览与反馈修复

**范围：把“写在 work 看不到 / 没有受控运行入口 / 写完就口头完成”三个断点接起来，不扩宿主执行权限。工程验证结果以本节末与项目证据 summary.json 为准；用户试玩尚未验收。**

### 验证前的输入、预期和失败标准

- 输入：专用会话的 HTML/CSS/JS 贪吃蛇固定样例，再换成故意含 ReferenceError、module、资源越界、文件变化、取消/暂停/重启的条件。日常聊天不提交测试。
- 预期：工作文件可实看、快照可下载、必须点击才预览；启动错误不能被随后 ready 覆盖；文件变化后旧报告只属于旧快照；下一轮收到实际报告并实读哈希修复，新版本回到 NOT_RUN。
- 失败标准：代码只是口头说保存、原工作区被写、开启宿主命令、预览能读工作台 DOM/存储/API、把浏览器 ready 等同功能测试、取消重放工具、恢复换报告、旧结果自动标新代码成功、无真实调用却记 Live PASS。

### 现有实现—采用机制—实际补齐—取舍

| 原实现 | 本段采用的机制 | 实际补齐 / 未采用 |
|---|---|---|
| 工具已有会话 work、实读哈希与精确编辑，右栏主要展示 outputs | 在宿主增加小型交付适配，不改工具协议 | 新“项目”标签浏览 work、分页源码、选择入口快照、ZIP；保留原工具线实现，不新建 IDE |
| Runtime 有工具执行边界，但日常控制实例禁用执行后端 | 浏览器原生 opaque iframe + 双层 CSP，需显式启动 | 支持无需构建的静态小游戏；不引入任意 Shell、Node 服务或完整 SDK |
| 模型结束 / 文件格式检查不等于软件可运行 | 文件哈希快照与分层结果 | 源保存、静态准备、浏览器观察、人工功能记录分开；不叠加 LLM 自评当功能验收 |
| 已有冻结 preferences、严格 checkpoint、实读再编辑 | 报告在下一轮提交时冻结，走原 Runtime | 一键反馈只填草稿；恢复不换报告；不自动无限循环或自动重放不确定副作用 |

本段不为“参考项目都加一点”增加框架。已有成熟项目研究的职责分离原则继续沿用；本次新机制直接核对浏览器平台的 MDN iframe、CSP frame-src 与 sandbox 原文（本轮 references.json 和下载页），未复制新的第三方业务代码或新增依赖。隔离约束以当前响应与真实浏览器结果为准，不以文档名称代替验证。

### 当前实际模块与边界

- `projects.py`：过滤当前会话 work、分页源码、静态编译、快照/manifest/ZIP、哈希核验、run 与报告、反馈冻结数据。新增路径为 `storage/projects/<session>/<snapshot>/`，不迁移 SQLite schema。
- 快照包含**入口所在目录及子目录**，不包含绑定原工作区或兄弟项目；隐藏/凭据/依赖目录仍过滤。最多 500 条目、单文本 256 KiB、总量 8 MiB、每会话 20 快照。重复资源内联也有 8 MiB 上限；超限明确拒绝，不截断交付。创建两次读取检查变化、staging 原子发布、request_id 去重；文件清单保存 SHA256。目录是文本源快照，不是工作区事务或 rollback。
- 静态支持：HTML + 相对经典 JS/CSS，内联到不可变预览。明确拒绝 ES module、async/defer、网络/绝对/父目录脚本样式、嵌套 frame/base/meta refresh。下载保留原源文件，不把内联版本当原文件。二进制图片/字体、服务端、构建工具与包安装本段不支持；可用 Canvas/内联 SVG/样式制作小游戏。
- `chat_web.py`：预览独立路由 `/preview-frame/`，仍需本机 Cookie/Host/Origin；只给该路由更换生成页面 CSP。主工作台不插入生成 HTML，不开放 unsafe-inline 脚本；父 CSP 限制 frame 到专用路径。
- `ProjectPanel.tsx`：文件/源码/入口/快照/下载/运行/停止/状态/人工检查/反馈草稿。请求序号拒绝旧刷新，瞬时 busy 锁防重复操作，创建/切快照时停止旧预览，卸载收尾；前端 timeout 记录未收到启动。run_id/token/source/origin 核对用于防串事件，不是给不可信生成脚本的签名认证。
- `sessions.py` + `preferences.py`：下一条提交冻结最新项目报告与哈希/stale、注入静态交付约定。报告有界，仅作为不可信诊断文本，不改变权限；检查点恢复沿用该轮冻结报告。若正在用户输入补充，本段不把项目报告刷新视为本轮规则替换。
- 报告 `static` 只说明是否能准备预览；`runtime` 的 ready 只观察页面启动，error/timeout 单调失败；停止后晚到事件忽略，重新运行拒绝旧 run 事件。`manual` 保存用户明确勾选的 1—12 项条件，前后端均拒绝 stale 或未启动/有错的成功验收；失败事件清空先前人工通过，换快照不继承。
- **隔离强度**：没有授予同源、弹窗、下载、表单、顶层导航和连接等权限，但它仍是浏览器静态预览，不是 OS/容器级任意代码沙箱。错误 JS 仍可能吃 CPU 或卡住页面，不能宣称零风险/完整防外泄；浏览器诊断可被同页面脚本影响，不是可信安全裁判。Docker 与通用程序执行保持暂缓。

### 本轮工程验证与待用户操作

本轮证据集中 `runs/verification/project-loop-20261028/`；测试替身、真实模型调用和开发者浏览器功能检查分别记，最终计数写入下列验证记录。初版验证已实际发现并修正：右栏仅扩自身宽度导致网格横向溢出、人工 stale 仅前端拦截、长诊断反馈超预算、重复资源内联放大、刷新回包次序及快照切换收尾。它们不是“测试全绿所以没问题”的口头推断。

**本轮最终验证记录（2026-10-28，已加载日常服务）：**

1. **新增 40 项专项、456 项相关回归全部通过，0 失败/错误/跳过；40 已包含在 456 中。** 覆盖目录/源码越权、隐藏文件、快照去重/stale/哈希破坏/发布失败清理、内联放大上限、启动失败单调/旧 run/停止晚到、人工记录约束、真实 Runtime 读哈希编辑与分支隔离、取消零调用、暂停重启恢复冻结报告且写入不重放。`new-tests.xml/log`、`regression.xml/log`；这是主线相关回归，不冒领工具线整仓质量评测。94 个源码/测试/前端/依赖文件的冻结清单前后无漂移，无新增依赖，pip check 和 tsc + Vite 生产构建通过。
2. **真实浏览器接线**：固定贪吃蛇样例由协议替身通过原 Runtime 实际写 work，捕获真实 ReferenceError→失败草稿→下一轮真实 read_file/edit_file→旧快照 stale→新快照 NOT_RUN→重新启动。源码打开、重复点击仅建一个快照、报告重启保留、不自动运行、人工功能记录、显式停止/反馈草稿不自动提交均实际检查。当前版桌面网格无横向溢出，`desktop-final.png` 已打开检查；约 390px 移动尺寸 DOM 测量无横向溢出，但截图桥接及直接 CDP 连续超时，**移动视觉验收 NOT_RUN**，不以尺寸检查冒充视觉通过。`browser.jsonl`、`browser-checks.json`。
3. **实际隔离反例**：最终已加载代码下，固定测试页面读取 parent DOM/localStorage 均 SecurityError、弹窗返回拒绝、fetch 工作台 API 被 CSP 拦；子页面导航到普通 API 路径被父 frame-src 拦成浏览器错误页，主工作台保持可用。`boundary-browser.json`。这里只验证列出的浏览器边界，不声称任意代码级 CPU 限制或零外联保证。测试页为开发者固定反例，不是真实用户任务。
4. **样例功能测试**：吃食物加分、方向改变、碰墙结束、重新开始清零通过。为解决后台浏览器计时节流，用同一不可变快照、同一响应 CSP 的独立预览标签页执行真实点击/键盘事件，测试脚本确定性推进同一 tick 函数并读取 DOM/Canvas 像素。`game-browser.json`。这是开发者对固定样例的功能验证，不是 Agent 拥有通用自动游戏测试能力，也不是用户人工验收；面板保存记录单独标人工来源。
5. **真实 DeepSeek 固定接线冒烟**：5 次真实请求、3 次工具，创建含 module 的小型计数器→宿主实际静态 FAIL→下一轮收到冻结报告→真实 read_file + edit_file→新快照静态 PASS、runtime/manual 均 NOT_RUN、旧快照 stale。`live-smoke.json` 及 `live-chat/turns`。不算浏览器功能验收或模型质量评测。初始验证脚本误把事件字段 tool 写成 name，已回读持久事件修正断言记录，未额外重复模型调用。
6. **环境失败如实保留**：第一轮回归有 11 个本地 SDK HTTP 用例失败。对照证实 Windows 注册表代理使本机测试返回 502，测试服务收到 0 请求；直连返回 200。只在测试进程设置回环 NO_PROXY，原样重跑全部 456 项通过，没有改系统代理或产品供应商配置。`local-http-environment.json`、`regression-initial.xml/log`、`provider-environment-recheck.xml/log` 保留。
7. **日常服务与数据**：确认无运行/排队/暂停待恢复任务后，沿用原 `tmp/s4-control/serve_existing.py` 重载 8765，执行后端继续禁用。9 会话、23 轮（19 completed / 2 failed / 2 cancelled）原表原列 SHA256 不变；208 个已保存文件和偏好哈希重启前后保持。主页、新项目 API、编译资产内容通过只读 HTTP 核验，生产 0 测试消息、0 新模型请求。专用 8778 与本轮浏览器测试页已关闭。`production-restart-before/after.json`、`production-http.json`；最终汇总 `summary.json`。

用户操作：刷新日常工作台，发送“帮我开发无需安装依赖的贪吃蛇，用 HTML/CSS/经典 JS，写到 work/snake/，脚本放页面末尾，不用 module/async/defer，说明未验证项”。打开结果→项目，查看源码，创建快照→启动隔离预览，自己试方向/吃食物/碰撞/重开，再保存真实功能记录。失败时点“把验证记录带回对话”，检查草稿再发送；修复后先看到旧快照 stale，再新建快照重新试玩。能看/能玩/功能符合要求由用户判断，本轮止于此。


## 2026-10-28 DeepSeek 图片支持与能力门禁修复（已验证并加载）

实际失败轮 `d05a19514e4445af9e6d232bbd1f5343` 使用 deepseek / deepseek-flash（https://api.deepseek.com），本地仅验证过 relay；read_image 仍被广告给未声明视觉的配置，且 vision_unavailable 被当作 execution/stop，造成整轮失败。只读检查确认没有图片发送。不更换模型、不重跑旧轮、不改共享前端、计划/提问工具或其他 AI 的功能。

**先验测试输入 / 预期 / 失败标准（实现前记录）：**
- 未声明视觉的模型与 read_image 请求：请求规格不得含 read_image，实际模型上下文必须明确图片不可用且不能猜；其他文本工具仍可使用。
- 旧历史/异常模型仍调用 read_image：返回 vision_unavailable、明确无像素发送和切换到已验证视觉配置的操作建议；允许模型解释或继续文本任务，不自动重放；反复同错仍受连续错误/总预算约束。
- 已声明视觉、显式关闭视觉、路径越权、取消与恢复：原视觉像素链路和权限仍生效；显式关闭不广告；取消不执行；恢复不换模型、不污染持久历史、不复制能力提示。
- 失败标准：未知模型被放行、无图却回答图中内容、拒绝读图后直接 execution/stop、请求/事件/检查点泄露 base64 或 Key、改变历史会话、破坏现有预算/工具配对/恢复。
- 验证：新增门禁/Runtime专项、图片工具测试和整仓回归；使用专用无敏感工作区做有限真实模型调用（结果另记）；未运行项写 NOT_RUN，环境 skip 不计通过。

### 追加授权：验证并启用 DeepSeek 图片输入（2026-10-28）

用户授权把 DeepSeek 加入图片工具。已实际读取官方 Vision 指南（HTTP 200，https://api-docs.deepseek.com/guides/vision/）：deepseek-flash 支持 Chat Completions user/image_url 内联图片，现有传输方式可复用；这不是“DeepSeek 不支持图片”，原故障是本地白名单未登记。保留现有限额，不引入 Files/Responses 或托管工具。

**追加先验：** 使用专用工作区随机六位数字与红/蓝图形 PNG，问题不含答案；在 deepseek/https://api.deepseek.com/deepseek-flash 下分别跑非流式和网页同款流式 Runtime，自定义 read_image 必须真实执行，第二次模型请求真实传像素，回答数字/位置颜色须与程序生成值相符。每次最多 3 次请求、120 秒、无自动重试。只允许项目凭据、专用无敏感测试数据；不向日常会话提交测试。先用进程临时显式声明验证，通过后才固化准确端点+模型白名单。

另做专用临时会话存储的 HTTP 全链路验收：通过现有绑定工作区/新建会话/提交消息接口触发真实 DeepSeek 流式轮次；预期 2 次请求、1 次成功 read_image、数字/左右颜色与生成图相符；不触碰日常会话，测试实例禁用执行后端探针。

离线覆盖准确组合、错端点/错模型拒绝、显式关闭、规格广告、可修复拒绝、错误预算、文本工具、取消、暂停恢复、持久历史无能力提示累积和 Key/base64 泄露。失败时不声称支持，不降级猜图，不自动切供应商。真实调用未成功写 NOT_RUN/FAIL，不以离线结果替代。

### 最终交付与实际验证

- **已实现且真实验证通过**：`https://api.deepseek.com` + `deepseek-flash` 加入准确组合白名单，无需额外设置 `AGENTHARNESS_VISION_MODELS`。沿用 Chat Completions 自定义 function 工具和现有像素传输，不改默认供应商/模型，不增加依赖或放宽图片/工作区限额。
- `dispatcher.py` 根据实际视觉能力广告 read_image；`capabilities.py` 无视觉时在读取文件前明确拒绝；`errors.py` 将 vision_unavailable 归为可修复错误，仍受连续错误/调用/时间预算约束，不自动重放；`runtime.py` 为无视觉配置加入计入预算的请求级能力说明，不污染原始历史或检查点，恢复时重算。共享前端、update_plan/ask_user、preferences/sessions 的其他 AI 功能未改。
- **最终全量 760 项：753 通过，0 失败，0 错误，7 项原生沙箱浏览器交互环境 skip。无排除，skip 不算通过。** 其中新增门禁/拒绝解释/文本继续/取消/恢复专项 15 项均通过，原能力契约增加一组有视觉/无视觉双态验证；图片组 64 通过/7 skip、定向接线回归 44 通过均包含于全量，不叠加计数。pip check 通过。
- **最终源码真实验证**：非流式 249288、流式 280046，均正确识别左红右蓝；另经隔离 ChatManager/FastAPI 的工作区绑定→新建会话→提交消息完成真实流式轮次，正确读取 280046。三轮均各 2 次模型请求/1 次成功 read_image，实际 user/image_url 像素经 SDK 发出；最终源码与三个 live 检查点的 source_sha256 一致。没有用替身冒充模型。本轮真实浏览器点击/前端视觉检查 **NOT_RUN**，HTTP 接线不冒充浏览器验收。
- **验证中问题已保留证据**：首次非流式返回正确数字/颜色，但验收脚本错误要求整段必须是 JSON，把 JSON 后解释文字判 FAIL；修正为解析准确 JSON 对象后，在默认白名单配置下重新验证通过。首次全量 12 失败：1 条旧契约测试要求无条件广告 read_image，已改成验证两种能力状态；其余 11 条本机 SDK 测试受到代理转发影响，最终仅在测试进程设置 NO_PROXY=127.0.0.1,localhost，未改系统代理/生产网络保护，未跳过问题测试。辅助重载检查器初次导入位置错误，在停止服务前即退出；仅修正 tmp 检查器后重新通过，不涉及生产源码变更。
- **源码冻结与日常服务**：84 个源码/测试/前端/依赖文件在最终全量前后完全一致。确认无活动/排队/待恢复任务后沿用 `tmp/s4-control/serve_existing.py` 安全重载 8765，执行后端仍禁用。原 9 会话/23 轮、工作区绑定、会话偏好、分支表及 preferences.json 前后哈希一致；未向日常会话提交测试消息，不删除/重跑失败轮。项目 Key 未进入验证日志/产物。

证据集中在 `tmp/vision-gating-fix-20261028-081736/`：`manifest.json`、`final.xml/log`、`images.xml/log`、`targeted.xml/log`、`live-final.log`、三个 live JSON 与运行目录、冻结清单、`owned.diff`、`service-preflight/after.json`、`production-before/after.json`。初次失败记录保留为 `initial-full.*`、`red.*`、`live-nonstream.json`，不改写成通过。

**用户操作点**：刷新本机 8765 页面（Ctrl+F5），保持选择 DeepSeek / deepseek-flash，在原已绑定 sample.png 的对话发送一条新消息：“实际用 read_image 读取 workspace/sample.png，告诉我六位数字、左侧图形颜色和右侧图形颜色，不能根据文件名猜。”无需换 relay、填新 Key 或设置环境变量。旧失败轮保留；重发是新轮，不是恢复旧代码检查点。只读路径、PNG/JPEG/WebP、256 KiB 原文件/400 万像素、<=512px 归一化、每请求最近 2 图等原限制不变。此处停用户验收，不推进其他工具。

## 2026-10-27—28 第二段增强：可选交付检查与已结束轮次分支

**交付更新：2026-10-28。** 最终 310 项相关回归与 34 项专项均无失败/错误/跳过，83 个源码/测试/前端/依赖文件冻结前后一致；8765 已加载本段代码，原 21 轮及偏好保持，未向日常会话发测试消息。工程验证已完成，等待用户操作。证据目录沿用 10 月 27 日启动时的命名。

**本段交付边界：工程验证后停用户真实操作点；用户“继续推进”是开发授权，不记成上一段人工验收通过。** 沿用现有 Runtime、SQLite、React/FastAPI；没有新增依赖、LLM 摘要、独立上下文面板、工具并行、插件框架或网络权限。不接管工具/评测线；Docker 仍暂缓，宿主 Shell 仍关闭。

### 现有实现 → 参考机制 → 实际缺口 → 是否值得改

| 现有实现 | 所读参考机制 | 实际缺口 | 本段决定 |
|---|---|---|---|
| TaskSpec/checker 已分离；普通 chat 的通过仅表示执行结束 | Pactrail 版本化任务契约、独立 obligations/checks | 普通聊天无需固定模板，但文件任务缺少用户可声明、可实读核验的交付要求 | **采用小切片**：单轮可选 Markdown 文件/标题检查，不做另一套评测平台 |
| 持续会话与检查点已有，但只能接着同一会话继续 | Pi 按 leaf 取分支路径并建新会话；Codex terminal-prefix fork 测试 | 想从旧回答尝试另一方案，需要人工复制上下文；直接共享 work 又会互相覆盖 | **采用最小分支**：已结束边界、冻结前缀、明确来源、独立空 work、原产物只读哈希引用 |
| 已有命令工具接口，但本机隔离执行尚未验证 | Pactrail AcceptanceCheck 明确依赖 ProcessSpawn 权限 | 自动跑测试容易变成未经验证的宿主执行；有测试名不代表具备运行条件 | **不接入本段交付检查**：不开命令检查入口，不自动探测或执行命令 |
| 已有恢复/写入意图与确定性上下文账本 | 原参考核对中已有职责分层 | 本段无必要换完整 SDK、分支树编辑器或 LLM 裁判 | 保留核心和当前账本；这些不是实现分支的前置条件 |

### 真实模块与一次完整调用链

- `delivery.py`：严格解析一个 `outputs/**/*.md` 路径与最多 20 个准确 ATX 标题；只读检查非空 UTF-8、256 KiB 上限、真实标题与文件 SHA256。代码围栏、引用中的同名文字或不同级别标题不能顶替标题。结果为 PASS / FAIL / NOT_RUN，并保留范围说明。
- `tasks.py`：复用同一个 chat TaskSpec/权限，按可选条件绑定独立 checker；要求写入本轮 system，不新造任务循环。普通聊天仍不强制产物。
- `sessions.py`：提交时把交付条件与偏好一同冻结；同 request_id 的不同交付条件拒绝复用。详情单独返回检查结果，不用模型回答代替。新会话累计仅计算自己的新轮次。
- `runtime.py`：检查点保存条件；恢复重建同一检查器。模型最终回复与独立检查分离，缺文件/缺标题使任务失败；取消、暂停、供应商错误显示 NOT_RUN。复验时顺带修复 final_received 恢复仅检查文件却丢失最终回复的问题：从已保存最后一条 assistant 恢复最终文字，不额外请求模型或重写文件。
- `forks.py`：只允许本会话终态轮次，且前缀不能含未结束轮次。保存前缀消息、当时读取片段、事件/执行概况及归档引用；上下文原文按哈希复制。历史 outputs 不复制为工作文件，而是沿用已提交清单的只读权限，创建与读取时校验哈希。超限、失配、路径链接或损坏快照明确失败，不偷偷改读原对话最新历史。
- `SessionStore.session_forks`：只新增旁表；已有 sessions/turns 原列不改。快照先经 staging 原子发布，再由一个 SQLite 事务写入新会话、模式与分支索引。确定性请求 ID 去重；若进程恰在发布后退出，尚无可见新会话，重试复用已发布快照。进程若在发布前被杀，可能留下内部 staging 目录，但不会被列为会话或自动运行；本段不增加后台清理器。
- `chat_web.py`：复用现有 loopback/Cookie/Origin/显式 JSON 边界；新建分支、读取继承片段及按哈希预览/下载继承产物。GET 仍只读，不会恢复或启动模型。
- `frontend/src/Delivery.tsx`：输入区可选要求与独立检查卡；设置跟随本会话草稿保存，仅用于下一条新消息，不套在本轮补充上。每个自有终态回答下提供“从这里新建对话”；继承历史明确标识并保留来源。`ResultPanel.tsx` 继承产物使用专属只读下载地址。

**实际流程**：勾选 `outputs/report.md` 与 `# 总结 / ## 下一步` → submit 冻结条件 → Runtime 把条件发给模型 → 模型 write_file → 正常最终回复 → 独立 checker 实读文件 → UI 展示各项结果。中途暂停后恢复，计数继续累计，条件不变，文件不重写。只说“完成”但没有文件仍然 FAIL。

**必须理解的一个取舍**：分支是“从旧对话继续讨论另一条路线”，不是“把电脑文件变回过去”。父、子共用一个可写 work 会造成串写，所以子会话从独立空 work 开始，并把这点写入模型上下文和网页提示。旧 outputs 可只读回看；旧 work 不复制，原工作区依然只读。引用原产物不是备份：若用户在磁盘外部改坏/删除它，后续读取会拒绝，而不是保证能取回旧字节。

### 换条件复测暴露的问题与修复

首次网页流程通过后，换成“刷新后立即新建对话”暴露出初始化竞态：较晚返回的 index 初始化会覆盖用户刚选的新会话，可能把消息发到旧会话。`main.tsx` 增加本地 selectionEpoch：主动新建、切换或发送之后，旧初始化结果不得覆盖。复验通过 CDP 将第一次 index 返回刻意延迟 2500ms，点击新对话后等待返回，仍保持空白新会话；再完整重跑网页用例。不是靠增加 Redis、重试整任务或吞错修复。

### 定向参考的版本、源码与测试边界

沿用前轮固定源码缓存 `tmp/reference-review-20261027/`，不是对“最新”的未经核验断言：

- **Pactrail** `99515397958bfe217dc72ab546ba32efbc82fe99`：`crates/pactrail-core/src/contract.rs` 的 TaskContract、AcceptanceCheck，测试 `acceptance_checks_must_bind_a_valid_obligation_and_command` 确实先拒绝缺少进程权限的检查。这里属于已实现代码/测试，不是只看设计提案；本项目只借鉴声明条件与执行权限分离，不照搬其进程命令系统。
- **Pi** `6c384aa30f619d7b28963f2bab24d8dacbe73cb6`：`packages/coding-agent/docs/sessions.md`、`src/core/session-manager.ts:createBranchedSession`，以及 `test/session-manager/build-context.test.ts` 的 leaf/branch 路径案例。借鉴路径前缀与新会话出处；未采用树编辑器和 branch summary。
- **Codex** `3f74ff28fa09530bd5bcfcbfcbb86553636dde94`：`codex-rs/app-server/tests/suite/v2/thread_fork.rs` 的 `thread_fork_at_last_turn_id_keeps_only_terminal_prefix`、`thread_fork_can_cut_before_unfinished_stored_turn`。本地仅实现终态边界与独立子会话，不声称兼容 app-server 协议或实现了文件 rollback。

上游源码与测试为**静态核对，上游测试 NOT_RUN**。本地 34 项新增测试及相关回归才是本项目实际运行的证据。其余参考项目的保留/候选判断仍在下方现有定向核对记录，不重复造一份研究报告。

### 验证与证据

证据统一位于 `runs/verification/delivery-fork-20261027/`，本轮不把工具平台的全量评测冒领为自己的结果。

1. **新增专项 34 项；相关回归 310 项**（34 已包含在 310 中）：正常、缺文件/标题、围栏假标题、错误配置、条件冻结/请求去重、取消、供应商失败、暂停重启恢复、final_received 恢复、分支前缀/嵌套分支、独立 work、原文件保持、归档复制/哈希失配、API 权限/下载、事务失败回滚及进程强退恢复。详见 new-tests.xml/log、regression.xml/log。冻结源码/测试/前端/依赖清单前后比对，最终状态见 summary.json，不将中途版本测试当冻结验收。
2. **前端 tsc + Vite 生产构建通过**：frontend-build.log，无新增依赖。
3. **真实浏览器 9 组交互 + 1 个初始化竞态专项**：可选条件实际填写发送、下一轮普通聊天、分支截取/刷新/续聊、继承产物预览与完整下载、缺标题 FAIL、暂停 NOT_RUN/恢复 PASS、取消 NOT_RUN、390px 移动布局无横向溢出。使用专用 8778 存储与协议替身，不调用真实模型，不修改日常聊天。browser.jsonl、browser-checks.json、browser-initialization-race.json、desktop-pass.png、mobile.png；桌面和移动截图已实际打开检查。首次扩展跨站导航被 Origin 边界拦下，正常同源导航后成功，未关闭保护。此处是开发助手的浏览器桥接，不等于 Agent 自己的 browser_* 工具已验收。
4. **DeepSeek 真实 API 冒烟两轮重验，共 6 次模型调用、2 次 write_file**：每次父会话 2 次请求/1 次写入，独立文件检查 PASS；创建分支零请求，子会话 1 次请求/0 工具，正确回答继承文件的二级标题“下一步”。最新 source 版本也通过，详见 live-smoke.json、live-chat/turns 下实际请求与 usage。只是有限接线冒烟，不宣称质量/容量评测或估算费用。
5. **日常数据与服务**：交付时沿用 `tmp/s4-control/serve_existing.py`，仍使用原 `runs/chat`，执行后端继续禁用；启动前必须检查无活动/排队/待恢复任务，不提交生产测试消息。原列哈希与状态检查记录在 production-smoke.json；这是数据保持与加载验证，不是用户体验验收。

### 用户现在怎么检查

1. 打开 `http://127.0.0.1:8765`，Ctrl+F5。勾选输入框上方“交付检查”，路径填 `outputs/report.md`，标题各一行：`# 总结`、`## 下一步`。
2. 发一句真实任务：“帮我写一份今天的开发总结，创建指定文件，包含上面两个标题。”看回复下方独立检查卡，再点击文件实看内容。绿色只代表文件/标题满足，不代表文字质量由程序保证。
3. 再普通聊天两句，然后在较早的一个回答下点“从这里新建对话”。预期只看到该位置及之前的历史，新对话继续聊，原对话和后续消息保留；新分支不会共享旧 work。
4. 偶尔由你改一个条件：换输出文件名或标题级别，再核对结果。若只想自然聊天，不勾选交付检查即可。此处停下，等待你对实际体验的判断；不自动进入摘要、工具并行或下一阶段。

## 2026-10-27 第一段增强（前轮记录）：可编辑工作模式、项目约定与模型预算

**代码与工程验证已完成，停在用户网页操作点。** 没有继续实施交付检查、会话分支、LLM 摘要或工具并行。未建上下文查看面板；未引入完整 SDK、插件平台或新依赖，工具/评测线代码不动。8765 原服务在本轮检查时未运行，原会话均为终态；已沿用原 `tmp/s4-control/serve_existing.py` 加载新代码，启动后未提交用户消息或触发模型请求。原会话表的原字段逐表哈希保持，新增列为增量迁移。

### 本段实际模块与行为

| 模块 | 本次实现 | 边界 |
|---|---|---|
| `preferences.py` | 本地 UTF-8 JSON 的默认值、严格校验、原子保存、revision 冲突检测；全局/模式/项目文本与准确模型预算；提交时生成冻结配置 | 不是插件加载器，不保存 Key，不向父目录发现配置，不扩大工具权限 |
| `sessions.py` | 会话模式保存在 session_preferences；turns 增量增加冻结 preferences；提交去重比较模式；运行时使用该轮预算/约定，历史详情显示提交模式 | 修改偏好不改变已排队/执行/暂停任务；旧队列无快照时沿用原行为；旧会话默认为通用模式 |
| `runtime.py` | 冻结偏好加入本轮 system；检查点保存 behavior，恢复从检查点重建 | 共用原循环与检查器；task/policy、源码版本、输入和副作用的校验仍保留；不会因当前偏好变化偷换旧任务配置 |
| `context.py` | 可选 keep_recent_tokens；按近期内容大小选完整对话组/assistant-tool 轮次，不再主要依靠固定六组/两轮 | 缺省字段为 0 时兼容原策略；历史原文、确定性账本与 read_context 保留；预算无法容纳时明确停止，不声称无限长聊 |
| `chat_web.py` | 同源/Cookie 保护的偏好读写接口；专用接口有界接收较大中文配置；会话/消息支持 mode | 其他请求仍原大小限制；不会把修改偏好当作对活动任务的补充 |
| `frontend/src/ModeSettings.tsx` / main/types/style | 发送框选择通用/创作者/开发者；工作偏好窗口编辑四类配置，显示实际文件路径、重新加载、冲突错误和未保存提示；历史轮次显示其模式 | 小型配置编辑器，不是通用文件管理器/IDE；修改保存为侧置约定，不覆盖原工作区；没有上下文查看面板 |

三个模式是工作习惯预设，不是三个模型或三套 Agent，也不保证凭切换模式就增加模型能力。具体工具仍由已有宿主策略与实际环境决定；开发模式不会使当前未验证的命令/浏览器能力自动可用。

**配置分层与冻结时机**：宿主权限不变；当前用户具体要求优先于一般偏好，偏好内按项目约定→模式要求→全局偏好解决冲突。每次**提交**消息冻结配置（不是等排队结束才读取）；模式文本/项目文本/预算之后的修改只作用于新提交轮次。普通补充仍沿用当前轮配置。切模式后新轮重新组装 system，不把旧模式的 system 混入新轮历史。恢复使用同轮快照和累计预算，不清零、不重放已完成写入。

**项目约定**：默认编辑 `runs/chat/preferences.json` 中对应工作区 ID 的侧置文本。可显式勾选导入工作区根 `AGENTS.md`，沿用 WorkspaceTools 的真实路径/忽略规则；仅根目录、最多 8000 字符/400 行，读取期间变更、缺失、被忽略或过大都拒绝提交。不会静默忽略、搜父目录或更改原文件。导入的是提交时约定快照，不把它作为当前磁盘事实或新权限。

**模型预算**：以 `base_url|准确模型ID` 区分，不按模型家族或供应商泛匹配；配置总上下文预算与近期历史保留目标。总预算先扣除约 10% 估算余量，再预留单次最大输出，按剩余预算的 85% 设主动压缩阈值。未配置时仍使用本地默认 24,000（不是供应商容量声明），近期目标不超过 6,000；默认主动压缩阈值比原 12,000 更晚。设置 64,000、最大输出 4,000 时：估算余量 6,400，硬输入预算 53,600，主动压缩阈值 45,560。配置不是向供应商申请容量，未知中转上限不猜，过大设置仍可能被供应商拒绝。字符估算不是精确 tokenizer。

### 技术参考与自主取舍

沿用前轮固定版本，不宣称追踪最新 HEAD。Pi `6c384aa30f619d7b28963f2bab24d8dacbe73cb6` 的 [settings 文档](https://github.com/earendil-works/pi/blob/6c384aa30f619d7b28963f2bab24d8dacbe73cb6/packages/coding-agent/docs/settings.md)、[settings-manager 实现](https://github.com/earendil-works/pi/blob/6c384aa30f619d7b28963f2bab24d8dacbe73cb6/packages/coding-agent/src/core/settings-manager.ts) 与 [按准确模型覆盖的测试](https://github.com/earendil-works/pi/blob/6c384aa30f619d7b28963f2bab24d8dacbe73cb6/packages/coding-agent/test/settings-manager-compaction.test.ts)，支持模型级预算/近期保留的选型；[resource-loader](https://github.com/earendil-works/pi/blob/6c384aa30f619d7b28963f2bab24d8dacbe73cb6/packages/coding-agent/src/core/resource-loader.ts) 与 [约定文件测试](https://github.com/earendil-works/pi/blob/6c384aa30f619d7b28963f2bab24d8dacbe73cb6/packages/coding-agent/test/resource-loader.test.ts) 支持配置与约定分层的机制。我们没有照搬其全局/祖先目录扫描，也没有把创作者/开发者预设称为上游功能。

DeepSeek Harness `22ddee3792402c3e70ec5f86a63c3e3e895a2f60` 的 [预算配置源码](https://github.com/deepseek-ai/deepseek-harness/blob/22ddee3792402c3e70ec5f86a63c3e3e895a2f60/packages/compaction/compaction-basic/src/config.ts) 明确从上下文容量扣除输出预留与余量；本地借鉴这一机制，自行实现简单阈值与 token 估算下的完整组保留。上述均为文档/源码/测试**静态核对，上游测试 NOT_RUN**；本地实际结果见下。

### 先验检验要求与实际结果

- 输入：三种模式、中文偏好、项目侧置约定/根 AGENTS.md、准确模型与不同模型 ID、较大/过小预算、长短混合历史、重复提交；排队/执行/暂停时修改配置。
- 预期：实际发送消息含当前轮偏好；原始历史与工具配对保持；修改配置只作用于新提交轮次；实际文件可回读且不会覆盖原项目；错误配置/冲突明确报错，不静默默认；恢复累计预算与已写文件保持。
- 失败：只有 UI 改名、配置未进请求；旧任务规则变化；同键重发重复生成任务；旧模式 system 泄漏到新模式；导入越过授权根；无预算保护；取消后仍产生新工具写入。

**工程验证**：

1. 新增 `tests/test_preferences.py` **28 passed**。实际检查请求和检查点，而非问模型“是否记得”。包含三模式、排队快照与去重、重启恢复同一写入、执行中取消、根目录限定/导入失败、无部分写入、UTF-8 JSON 本地编辑、并发修改冲突、准确模型预算匹配与输出预留、较大预算保留更多原文、近期多工具配对、HTTP 鉴权与增量数据库迁移。
2. 相关回归 **332 passed / 0 failed / 0 skipped，208.99 秒**，其中已经包含上述 28 项。涉及旧 S3/S4、上下文投影、聊天/工作台、历史产物、Runtime、模型重试、网页与配置/CLI；这不是全仓工具最终验收或独立评测线成绩。验证前后源码/测试/前端与依赖清单哈希一致。
3. `tsc -b && vite build` 通过。最初 esbuild 在默认 C 盘临时目录删除文件被拒绝；仅给本次构建设置 D 盘 TEMP/TMP 后成功，未改系统环境或依赖。
4. 独立 8778 服务完成 **11 项实际回环 HTTP/静态构建检查**：偏好写入回读/冲突、模式真实注入、项目约定、重复提交、模型预算以及首页/JS/CSS 均成功。使用协议替身，不算浏览器点击或真实模型。
5. **真实模型短请求 PASS**：项目授权 DeepSeek / `deepseek-flash`，开发模式，1 次调用、0 次工具、不自动重试，固定无敏感输入要求回复“模式就绪”，实际返回相同文字。仅 API 接线冒烟，不证明模式质量提升或更大上下文容量；用量详见 live/run/usage.json，不填写猜测费用。
6. 8765 生产启动烟测通过：首页/生产静态资源/偏好接口可访问，未提交消息；原 sessions/turns/workspaces/session_preferences 的原列逐表哈希保持、状态计数不变。原库 20 轮均终态，无排队/活动任务，启动不触发模型调用。测试 8778 服务已经关闭；8765 沿用原控制专项启动器，执行后端仍禁用。

**未完成的验证**：真实浏览器点击/视觉布局/移动端实测为 **NOT_RUN**。Kimi 桥接未连接；Chrome DevTools 无可用浏览器；独立 Chrome 与已缓存 Chromium 保留原生沙箱启动后均退出（0x80000003 / TargetClosedError，根因未定位）。没有关沙箱绕过，没有拿 HTTP 成功冒充浏览器通过，也没有新增截图假证据。人工网页使用体验仍需用户确认。

证据集中在 `runs/verification/modes-20261027/`：regression.xml/log、new-tests.xml/log、源码前后哈希、frontend-build-d.log、http-smoke.json、live-smoke.json、production-smoke.json 与 browser-launch-blocked.log。Live 请求只访问项目专用凭据，未打印/复制 Key。

### 用户操作与下一停止点

1. 打开 `http://127.0.0.1:8765`，旧页面 Ctrl+F5。发送框旁选择“个人创作者”，点“工作偏好”。
2. 在“通用偏好”写一个你确实需要的要求，例如“先给完整草稿，不先列提纲”，保存。切“模式要求”可编辑三个预设；“项目约定”可编辑当前绑定工作区的侧置要求。窗口显示实际文件路径，也可本地编辑后重新加载。
3. 新发一条真实任务，确认模式选择和旧聊天都在。再切“程序员开发”发下一条，核对是否更符合预期；这部分判断不能由一次短答代替。
4. “模型预算”是可选设置，只有确定当前端点/准确模型容量时再调高，不必为了测试盲填大数。保存不会改变已排队/执行/暂停轮次；想影响当前任务仍使用已有补充入口。
5. 到这里停止。用户网页验证后再做可选交付检查/会话分支；混合摘要/只读并行仍未实现。旧源码中断检查点不自动迁移，也不删除旧数据绕过校验。

## 2026-10-27 定向参考核对：修复长对话投影，不替换核心

本轮授权是以当前代码为起点研究具体机制，并在有明确收益时最小修改；不是重新补齐所有基础能力，也不是八套框架的功能对齐。工具拓展与整体评测仍由各自负责人负责。本轮没有修改工具、执行后端、供应商适配、前端或依赖，没有启 Docker、宿主 Shell 或新外部服务，也没有重启日常服务。

### 先给结论：现有实现 → 参考机制 → 缺口 → 决定

| 当前实现 | 定向参考机制 | 实际缺口与收益判断 | 本轮决定 |
|---|---|---|---|
| `context.py` 确定性账本、工具结果转存、read_context 原文回读 | DeepSeek 完整工具对切点；Deep Agents 保留近期消息和转存引用 | **复现缺陷**：压缩时把所有 user 消息提前，导致后来的纠正出现在旧回复前；缓存按参数相对路径去重，跨轮同名历史产物互相覆盖 | 修复消息顺序投影与缓存标识，不增加模型调用，不替换成 LLM 摘要 |
| `sessions.py` 会话索引；Runtime 检查点；事件审计与请求快照 | DeepSeek 事件/模型投影/flush 分层；OpenHands 状态/事件/执行环境分离；Pactrail 未决副作用 | 当前已有原子检查点、单运行租约、输入与源码校验、写入意图和不确定副作用阻止重放；不是单靠聊天记录恢复 | 保留；复验正常、失败和进程强退恢复。不以“事件溯源更先进”为由换存储核心 |
| `control.py` 批次边界补充；`runtime.py` 有限模型重试；网页 SSE 快照重连 | Pi steering/follow-up；Oh My Pi replay-unsafe；Codex 线程/轮次/事项及待审批通知 | 当前 Pi 所读版本也是批次后补充，原文对比失准；本地 GET 重连只取状态，不启动任务；模型重试不重跑已执行工具 | 保留现有运行边界，纠正参考描述；不新增协议兼容层、审批系统或 MCP |

### 三个问题的具体核对

**1. 恢复到底恢复什么？**

- 会话恢复：`sessions.py` / SQLite 找到会话、轮次、已提交历史；可以继续聊天，但不自动证明上一轮未知动作已完成。
- 同轮安全续跑：`runtime.py` / `persistence.py` 的检查点保存模型历史、pending/index、累计预算、上下文引用与写入意图。恢复核对运行源码、配置、已读文件和产物；已发生且可核验的写入补齐记录，不二次执行；不确定结果转 WAITING_USER。事件日志主要用于审计，不拿它替代检查点重建运行。
- 文件回滚/应用：是另外一种事务能力。Pactrail 的副本修改→审核/验收→apply，与“重新打开聊天”或“从断点继续执行”不是同一保证。本地已有工具线负责工作副本修改/恢复；本轮不替它移植 apply 事务。
- 请求证据已存在：`request_contexts/000N.json` 记录实际发送的消息/工具 schema，事件记录相应哈希和补充 ID；不能把“增加请求快照”当成本轮新增。
- 源码更新后旧中断检查点仍严格拒绝自动迁移，未放宽版本规则；会话历史可用于新轮，与旧运行可安全续跑不是一回事。

**2. 压缩是提高可用性，还是偷偷改了对话？**

- 修复前的 `pinned + ledger + tail` 会把全部 user 前置。示例“旧回复 → 用户纠正”会变为“用户纠正 → 旧回复”，即使文字一个没删，也改变了近期交互顺序。
- 修复后沿原消息顺序投影，只移除选定的旧 assistant/tool 前缀，在首个移除位置放一个明确的账本通知；其余 system/user 与保留尾部保持原序。不改变持久原始历史、已有阈值/开关/keep_turns 行为；工具调用与结果仍整组保留。
- `read_artifact(turn_id, path)` 实际返回 `artifacts/<turn_id>/<path>`；小片段缓存改用这个完整结果路径＋start_line 作为键，不再用不同轮可能相同的 `path` 参数。仍保持已有 8 条/8000 字符上限，同来源同页更新继续去重。
- 保留确定性方案的收益：无额外 LLM 成本，工具状态与引用有可核对来源；代价是没有语义提炼，旧的复杂约束可能要主动回读，内容过大仍会触发预算停止。不能声称任意长聊无损。
- Deep Agents 的 LLM 摘要与原文转存值得作为以后**可选增强**比较，但本轮不用它替换现状；尤其不照搬“归档失败仍继续摘要”的降级。只修能明确复现的问题，不因为“增强”二字预先否定研究，也不因参考项目有功能就加入。

**3. 取消、补充与重试是否会重做已经做过的事？**

- Pi 当前源码和测试确认完整批次后注入 steering；follow-up 在当前工作结束后读取。本地“本轮补充/下一轮”的语义可以保持，不需要改成工具中途插话。
- Oh My Pi 的复杂规则针对流式输出、多种供应商错误和已提交工具结果；本地当前模型重试发生在请求失败边界，不把整任务/已执行工具重发。现有最多额外三次、原预算累计、不可重试错误停止的规则保留。
- Codex 的 Thread/Turn/Item 是可借鉴的表示层，但当前本地 session/turn/events 与 SSE 重连已能覆盖单机用途。`chat_web.py` 每次连接先发当前快照，GET 不恢复任务；不为全量兼容协议重写前后端。
- ThinHarness 的工具参数修正、模型传输重试、审批暂停是不同机制。当前模块对照：`runtime.py` 对应 core/turns 的循环；`dispatcher.py` 对应 tool_execution 的派发；`provider.py` 对应供应商消息适配；`context.py` 的账本压缩不等同于 projections 的协议投影；`persistence.py` 的严格运行快照不等同于 transcript 续聊；`control.py` 的宿主补充收据也不是模型工具审批。没有证据表明重新按其模块划分能改善本地，因此不搬结构。

### 所读版本与证据边界

以下均在 2026-10-27 按具体问题选读，**仅静态核对上游文档、相关源码和测试断言，未安装/执行上游项目或其测试**；“有测试”不写成“我已运行通过”。GitHub API 返回 403 后，以 git ls-remote 固定提交，再从对应 SHA 读取文件。官方 app-server 网页是当日抓取快照，不等同于仓库 SHA；已保留内容哈希。缓存与文件清单集中在 `tmp/reference-review-20261027/`，不另立研究报告。

| 项目与固定提交 | 实际核对路径：文档 → 源码 → 测试 | 状态、差异与取舍 |
|---|---|---|
| DeepSeek Harness / `22ddee3792402c3e70ec5f86a63c3e3e895a2f60` | [架构](https://github.com/deepseek-ai/deepseek-harness/blob/22ddee3792402c3e70ec5f86a63c3e3e895a2f60/docs/architecture.md)；[session](https://github.com/deepseek-ai/deepseek-harness/blob/22ddee3792402c3e70ec5f86a63c3e3e895a2f60/docs/subsystems/session.md) / [persistence](https://github.com/deepseek-ai/deepseek-harness/blob/22ddee3792402c3e70ec5f86a63c3e3e895a2f60/docs/subsystems/persistence.md) / [tools](https://github.com/deepseek-ai/deepseek-harness/blob/22ddee3792402c3e70ec5f86a63c3e3e895a2f60/docs/subsystems/tools.md) / [compaction](https://github.com/deepseek-ai/deepseek-harness/blob/22ddee3792402c3e70ec5f86a63c3e3e895a2f60/docs/subsystems/compaction.md) → [deriveMessages / flush 源码](https://github.com/deepseek-ai/deepseek-harness/blob/22ddee3792402c3e70ec5f86a63c3e3e895a2f60/packages/core/session/src/index.ts)、[切点配对](https://github.com/deepseek-ai/deepseek-harness/blob/22ddee3792402c3e70ec5f86a63c3e3e895a2f60/packages/compaction/compaction/src/tool-pairing.ts) → [恢复测试](https://github.com/deepseek-ai/deepseek-harness/blob/22ddee3792402c3e70ec5f86a63c3e3e895a2f60/packages/core/agent-loop/tests/resume.spec.ts)、[配对测试](https://github.com/deepseek-ai/deepseek-harness/blob/22ddee3792402c3e70ec5f86a63c3e3e895a2f60/packages/compaction/compaction/tests/tool-pairing.spec.ts) | **已实现，静态核对**：事件日志与模型消息投影分开；通知 append 不等于 flush 完成。恢复测试把未知工具结果标为 TOOL_OUTCOME_UNKNOWN，不假定执行成功；compaction checkpoint 是上下文投影标记，不等同于本地 Runtime 检查点。吸收职责区分及完整工具对的验证要求，不移植事件溯源核心。 |
| Pi / `6c384aa30f619d7b28963f2bab24d8dacbe73cb6` | [agent README](https://github.com/earendil-works/pi/blob/6c384aa30f619d7b28963f2bab24d8dacbe73cb6/packages/agent/README.md)；[sessions](https://github.com/earendil-works/pi/blob/6c384aa30f619d7b28963f2bab24d8dacbe73cb6/packages/coding-agent/docs/sessions.md) / [compaction](https://github.com/earendil-works/pi/blob/6c384aa30f619d7b28963f2bab24d8dacbe73cb6/packages/coding-agent/docs/compaction.md) → [agent-loop](https://github.com/earendil-works/pi/blob/6c384aa30f619d7b28963f2bab24d8dacbe73cb6/packages/agent/src/agent-loop.ts) → [loop tests](https://github.com/earendil-works/pi/blob/6c384aa30f619d7b28963f2bab24d8dacbe73cb6/packages/agent/test/agent-loop.test.ts) | **已实现，静态核对**：源码 304/311 行分别取 steering/follow-up；测试 762–862 行明确两个工具均完成后注入补充，另测截断不执行工具。本地同样使用完整批次边界；纠正旧文“Pi 工具间接收、我们更保守”的无版本限定说法，不改调度。 |
| OpenHands SDK / `d0d9d81324210414462fb676b377e0563a08a0cb` | [README](https://github.com/OpenHands/software-agent-sdk/blob/d0d9d81324210414462fb676b377e0563a08a0cb/README.md) → [ConversationState](https://github.com/OpenHands/software-agent-sdk/blob/d0d9d81324210414462fb676b377e0563a08a0cb/openhands-sdk/openhands/sdk/conversation/state.py)、[EventLog](https://github.com/OpenHands/software-agent-sdk/blob/d0d9d81324210414462fb676b377e0563a08a0cb/openhands-sdk/openhands/sdk/conversation/event_store.py)、[BaseWorkspace](https://github.com/OpenHands/software-agent-sdk/blob/d0d9d81324210414462fb676b377e0563a08a0cb/openhands-sdk/openhands/sdk/workspace/base.py) → [event-store tests](https://github.com/OpenHands/software-agent-sdk/blob/d0d9d81324210414462fb676b377e0563a08a0cb/tests/sdk/conversation/test_event_store.py) | **已实现，静态核对**：运行状态、事件持久化、执行环境职责分离；缺失文件与损坏事件测试有明确行为，不能只看“持久化”就推断所有崩溃保证。保留本地 sessions / persistence / execution 分工；不引入完整 SDK，也不把工作目录限制称为执行隔离。 |
| Codex / `3f74ff28fa09530bd5bcfcbfcbb86553636dde94` | [官方 app-server 文档](https://developers.openai.com/codex/app-server/)；[仓库 README](https://github.com/openai/codex/blob/3f74ff28fa09530bd5bcfcbfcbb86553636dde94/codex-rs/app-server/README.md) → [thread processor](https://github.com/openai/codex/blob/3f74ff28fa09530bd5bcfcbfcbb86553636dde94/codex-rs/app-server/src/request_processors/thread_processor.rs)、[read-state processor](https://github.com/openai/codex/blob/3f74ff28fa09530bd5bcfcbfcbb86553636dde94/codex-rs/app-server/src/request_processors/thread_read_state.rs) → [resume tests](https://github.com/openai/codex/blob/3f74ff28fa09530bd5bcfcbfcbb86553636dde94/codex-rs/app-server/tests/suite/v2/thread_resume.rs)、[interrupt tests](https://github.com/openai/codex/blob/3f74ff28fa09530bd5bcfcbfcbb86553636dde94/codex-rs/app-server/tests/suite/v2/turn_interrupt.rs) | **已实现，静态核对**：Thread/Turn/Item 分层；中断测试核对 turn ID 与 Interrupted 终态；resume 测试重发同一待审批请求，重发请求≠执行副作用。readState 是已读/注意状态，不是完整恢复快照。该 SHA 的 README 已说明 thread/rollback API 移除，不能沿用旧资料。保留本地 GET/SSE 快照重连，不做完整协议兼容或新增审批系统。 |
| Deep Agents / `1f4237af32eef17581e507f914424d523fd7b296` | [README](https://github.com/langchain-ai/deepagents/blob/1f4237af32eef17581e507f914424d523fd7b296/libs/deepagents/README.md) → [summarization](https://github.com/langchain-ai/deepagents/blob/1f4237af32eef17581e507f914424d523fd7b296/libs/deepagents/deepagents/middleware/summarization.py)、[filesystem](https://github.com/langchain-ai/deepagents/blob/1f4237af32eef17581e507f914424d523fd7b296/libs/deepagents/deepagents/middleware/filesystem.py) → [summarization tests](https://github.com/langchain-ai/deepagents/blob/1f4237af32eef17581e507f914424d523fd7b296/libs/deepagents/tests/unit_tests/middleware/test_summarization_middleware.py)、[blob-offload tests](https://github.com/langchain-ai/deepagents/blob/1f4237af32eef17581e507f914424d523fd7b296/libs/deepagents/tests/unit_tests/middleware/test_blob_offload.py) | **已实现，静态核对**：保留近期消息、长内容转存和回读引用有参考价值；切点委托给 LangChain helper，本轮未进一步验证 helper 实现，不把它的正确性当作已证实。特别注意：1216/1487 行测试名称仍说 abort，但断言实际为转存失败警告后继续摘要且 file_path=None，源码亦如此。保留本地归档失败不静默替换和确定性账本；不照搬降级语义、不引入 LLM 摘要。 |
| Pactrail / `99515397958bfe217dc72ab546ba32efbc82fe99` | [架构](https://github.com/AKMessi/pactrail/blob/99515397958bfe217dc72ab546ba32efbc82fe99/docs/architecture.md)；[ADR 0002](https://github.com/AKMessi/pactrail/blob/99515397958bfe217dc72ab546ba32efbc82fe99/docs/design/0002-durable-resume.md) → [checkpoint 源码及内嵌测试](https://github.com/AKMessi/pactrail/blob/99515397958bfe217dc72ab546ba32efbc82fe99/crates/pactrail-engine/src/checkpoint.rs)、[transaction 源码及内嵌测试](https://github.com/AKMessi/pactrail/blob/99515397958bfe217dc72ab546ba32efbc82fe99/crates/pactrail-workspace/src/transaction.rs) | **历史设计＋当前实现交叉核对**：ADR 标明 implemented in v0.5，不是未落地提案，也不把旧版每条细节直接推成当前行为。当前 load_head 拒绝 UncertainEffect；测试验证未决副作用不重放、修改先留副本、apply 前原文件不变，以及失败回滚/重试。保留本地未决写入停机与哈希核对；未来如需“审核后应用到用户原项目”，再与工具线讨论事务边界，本轮不建第二套工作区。 |
| ThinHarness / `b1d82f05567097e335f88dd974f207189c06db57` | [behavior](https://github.com/ryanbbrown/thinharness/blob/b1d82f05567097e335f88dd974f207189c06db57/docs/behavior.md) → [core](https://github.com/ryanbbrown/thinharness/blob/b1d82f05567097e335f88dd974f207189c06db57/thinharness/core.py) / [turns](https://github.com/ryanbbrown/thinharness/blob/b1d82f05567097e335f88dd974f207189c06db57/thinharness/turns.py) / [tool_execution](https://github.com/ryanbbrown/thinharness/blob/b1d82f05567097e335f88dd974f207189c06db57/thinharness/tool_execution.py) / [projections](https://github.com/ryanbbrown/thinharness/blob/b1d82f05567097e335f88dd974f207189c06db57/thinharness/projections.py) → [resume](https://github.com/ryanbbrown/thinharness/blob/b1d82f05567097e335f88dd974f207189c06db57/tests/unit/test_resume.py) / [approvals](https://github.com/ryanbbrown/thinharness/blob/b1d82f05567097e335f88dd974f207189c06db57/tests/unit/test_approvals.py) / [tool-retry tests](https://github.com/ryanbbrown/thinharness/blob/b1d82f05567097e335f88dd974f207189c06db57/tests/unit/test_tool_retry.py) | **已实现，静态核对**：transcript v5 的跨供应商续聊、单独的审批恢复、工具重试分类，不能整体等同于本地严格源码/输入/副作用检查点恢复。内部 handler 的 ValidationError 测试明确不计模型可修参数重试；批次结果按调用顺序返回。本地不放宽恢复版本要求、不新增工具自动重放。模块对照见下。 |
| Oh My Pi / `0838d2ab4407b74e870de07e1a6780a13c7d542c` | [retry policy](https://github.com/can1357/oh-my-pi/blob/0838d2ab4407b74e870de07e1a6780a13c7d542c/docs/non-compaction-retry-policy.md) / [MCP lifecycle](https://github.com/can1357/oh-my-pi/blob/0838d2ab4407b74e870de07e1a6780a13c7d542c/docs/mcp-runtime-lifecycle.md) → [turn-recovery](https://github.com/can1357/oh-my-pi/blob/0838d2ab4407b74e870de07e1a6780a13c7d542c/packages/coding-agent/src/session/turn-recovery.ts) / [MCP manager](https://github.com/can1357/oh-my-pi/blob/0838d2ab4407b74e870de07e1a6780a13c7d542c/packages/coding-agent/src/mcp/manager.ts) → [replay-unsafe tests](https://github.com/can1357/oh-my-pi/blob/0838d2ab4407b74e870de07e1a6780a13c7d542c/packages/coding-agent/test/turn-recovery-replay-unsafe.test.ts) / [connection-cleanup tests](https://github.com/can1357/oh-my-pi/blob/0838d2ab4407b74e870de07e1a6780a13c7d542c/packages/coding-agent/test/mcp-manager-initial-connection-cleanup.test.ts) | **已实现，静态核对**：已提交输出/工具结果阻止盲目重放；特定异常下只有全部调用均有 executed=false 的积极证据才可例外。disconnectAll 中止握手，并用 epoch 淘汰迟到连接；测试确实等待 AbortError。本地保留模型请求级有限重试；MCP 尚不在本轮实现范围，把生命周期机制留作未来接入要求，不安装插件框架。 |

状态口径：表中“已实现”仅指该 SHA 的相关代码和断言存在，不代表整个项目的生产成熟度；Pactrail ADR 是带版本范围的历史设计；未把未实现提案或作者经验当作交付证据。没有因项目宣传或测试名称跳过源码核对。

### 本轮修改及验证（先说预期，再运行）

改动仅 `src/agentharness/context.py`、新增 `tests/test_context_projection.py`，以及本开发说明。修复属于自行实现的局部投影/缓存修正，没有复制上游整套代码或引入依赖。

- 输入：足以触发压缩的历史、工具结果、不同位置的用户纠正；不同历史轮同名产物；损坏/缺失归档；压缩后真实文件写入并暂停恢复。
- 预期：保留尾部消息顺序和工具配对，原历史不变，归档准确；两份同名产物小片段都保留；同来源同页继续去重；恢复保持累计次数、不重复写文件。
- 失败标准：用户纠正跑到旧回复前，来源片段互相覆盖，损坏归档被静默伪造/替换，恢复清零预算或再写一次文件。
- **红测**：修复前 6 项，5 failed / 1 passed，分别暴露顺序错误与缓存碰撞；不是全部先通过再补描述。
- **新增专项**：14 passed。包括两种 ContextManager、两种纠正位置、零保留轮、超过六组对话的两层压缩、关闭压缩/不提供归档工具/低于阈值、损坏及缺失归档，以及实际 Runtime 文件写入→PAUSED→检查点恢复→COMPLETED。后一链路模型调用累计 1→2、工具调用保持 1，事件中 write_file 仅启动一次；实际请求快照与测试替身收到的消息一致。
- **相关回归**：229 passed / 0 failed / 0 skipped，144.13 秒；包含上述 14 项，不能相加算 243。覆盖 S3 进程强退多个工具边界、部分写入不重放、预算和版本校验，S4 补充/取消、聊天、工作台、历史产物、模型重试及 Runtime/S2 相关链路。验证前后源码/测试/前端源码/依赖清单哈希一致。
- 本轮**不是整仓工具验收、真实模型评测或浏览器人工验收**。本轮外部模型调用 0；Live、上游测试、Docker、前端交互实测均 NOT_RUN；没有改动这些部分，也没有代签其他负责人结果。

复现命令（项目根目录 PowerShell，缓存仍落本项目 D 盘；新目录避免覆盖本轮证据）：

```powershell
$env:PYTHONUTF8='1'
$env:PYTHONIOENCODING='utf-8'
.\.venv\Scripts\python.exe -m pytest tests/test_context_projection.py -v --basetemp tmp/pytest-context-user-check
```

应看到 14 passed；这些测试检查消息数据、实际文件/事件/检查点，不以模型“我记住了”作为通过。完整回归命令与 JUnit、红/绿日志和前后哈希保存在 `runs/verification/reference-review-20261027/`。证据中的运行轨迹位于该次 pytest 指定的 `tmp/pytest-reference-regression/` 下；本轮未读取 Key。

### 增强候选与本轮停止点

1. **可优先讨论的增强：上下文可检查/可选择。** 已有实际请求快照与确定性压缩开关；下一轮可在工作台暴露“这次实际带了什么、哪些转存、如何回读”，再比较可选摘要的收益、额外成本和失真。不必等全部基础工具都完善才研究，但本轮没有先行新增 UI 或策略插件框架。
2. **有具体场景再接入：审核后应用修改、MCP 生命周期。** 分别在用户确需应用到原项目、工具线确需 MCP 时，借鉴 Pactrail 的应用事务或 Oh My Pi 的握手取消/迟到连接清理；不是本轮新增权限。创作者/开发者模式仍可沿用同一 Runtime 做配置选择，不据此新开多套内核。
3. 本轮停在用户检查点：可先运行上述专项，看顺序/同名来源/恢复的具体断言；实际页面长聊是否更顺手需要用户在新轮观察，不能由离线通过代签。未重启 8765，旧服务不会自动获得这次源码修改；下次正常重启后生效，重启前应处理活动任务。旧源码中断检查点仍不自动迁移。

## 2026-10-26 工具线最新：图片输入真实通过；浏览器原生沙箱阻塞

**没有完成全部基础工具。** 本组补上 `read_image` 的实际模型传图链；浏览器参数/Dispatcher/网络约束/恢复/产物接线已写，但当前 Windows 原生沙箱启动即退出，不能交付为可用浏览器。不关闭沙箱规避、不启 Docker、不开放宿主 Shell；`update_plan`、`ask_user`、共享前端仍未修改。

### 先验输入、预期与失败标准（开发前已声明）

输入为专用无敏感 HTTP 页面（已知按钮/表单/文字）、公开 example.com、已知像素 PNG/JPEG 与损坏图片。预期为真实导航/快照/填写/点击、真实截图、明确元素引用，以及把解码后的图片像素传给支持视觉的模型。失败标准：越界/私网/元数据可达、复用用户登录态、以文件名猜图、模拟结果冒充真实浏览器或模型、过期引用仍操作、取消遗留进程、恢复重放点击、聊天/日志持久化大段 base64、图片不计上下文预算、覆盖原文件/并行前端/计划问答。

### 复用来源、代码与边界

- 实际核对 GitHub 上游 `microsoft/playwright-python` README/LICENSE、`python-pillow/Pillow` LICENSE、Playwright BrowserContext/Network 官方文档和 Pillow Image 文档。GitHub API 返回 403，但 raw.githubusercontent.com 上游文件实际返回 200；不把 API 访问失败写成成功。Playwright **1.64.1 / Apache-2.0**，Pillow **13.0.0 / MIT-CMU** 已安装并锁定；Chromium Headless Shell **156.0.8078.4 / revision 1248** 下载在项目 `tmp/playwright-browsers`，不使用用户登录浏览器。不引入完整 Agent/MCP 框架。
- `image_inputs.py` + 固定 `capability_worker.py`：PNG/JPEG/WebP，源 <=256 KiB、<=400 万像素；第一帧、EXIF 旋转、透明图叠白底、去元信息、缩至 <=512px。归一化 PNG 内容寻址；每轮最多 8 张 / 2 MiB，模型每请求最多附加最近 2 张。持久记录只保存引用/哈希/尺寸，data URL 仅在 provider 发请求前内存组装。长结果转存后仍从本轮持久消息取附件清单，非靠文件名/摘要猜内容；历史图片在新轮必须显式重新 read_image。
- `provider.py` + Runtime 小接线：保留 relay/deepseek Chat Completions 自定义 function 工具路线，不用供应商托管原生工具。只对**已真实验证的精确 endpoint/model 组合**（当前 relay 的 gpt-6.1-sol）默认开放视觉；其他模型需操作者通过 `AGENTHARNESS_VISION_MODELS` 声明已核对的精确 model ID，错误不静默回退。DeepSeek 视觉本轮 **NOT_RUN**，默认不宣称支持。每图保守预留 4096 上下文 token（估算不是精确 tokenizer），模型实际用量仍从服务返回记录。runview 只补估算说明，前端文件未变。
- `browser_tools.py`：已接 navigate/snapshot/click/fill/screenshot/close；项目独立无登录上下文、Chromium env 不带 Key、原生沙箱必须开启。HTTP/子资源由 HTTPX 做 IP 固定与 DNS 校验；拒绝代理保证未拦截请求不直接联网；禁 Service Worker/WebSocket/下载/密码和文件输入/公共 POST。每页 100 请求/8 MiB，每轮 400 请求/32 MiB。只允许操作者显式 `AGENTHARNESS_BROWSER_LOCAL_ORIGINS=http://127.0.0.1:PORT`，无端口扫描；不等于任意本机服务授权。这些浏览器动作机制当前**仅离线契约验证，不冒称真实页面验证通过**。
- 浏览器只保留当前轮内存状态，结束/暂停/取消清理；重启不重建或重放点击，未知副作用走现有 WAITING_USER。截图设计为新 outputs/*.jpg、原子不覆盖发布、256 KiB 单文件上限，沿用现有下载/历史授权；**当前没有生成成功的真实浏览器截图**。不把浏览器网络约束当成 run_command 的执行隔离。
- tools/workspace/sessions 小接线：图片可发现、参与 chat 输出快照、下载元信息、历史已提交哈希验证；仍不允许 read_file/search_text 当作 UTF-8 图片正文。保留通用工具卡和二进制元信息/下载；未新增共享前端富图片预览，也未把元信息冒充正文。

### 实际验证（源码修改结束后冻结）

- 新增 `tests/test_browser_image.py` 共 **56 项**；其中 **49 项通过，7 项原生浏览器环境阻塞**。另有已有参数化权限测试随新规格扩展。最终整仓 **668 项：661 passed，0 failed，0 errors，7 skipped，0 排除**；运行日志 pytest 287.06 秒，外层完整过程 290.687 秒。源码/测试/前端/依赖文件与安装版本前后不变。**这不是全部能力通过：7 skipped 不算通过。**
- 七项真实浏览器测试先在无门禁试跑时实际失败（初次 46 passed / 7 failed 的原始日志保留）。随后使用**独立的官方 Playwright 空白页原生沙箱预检**，不是本适配器替身：确认为 TargetClosedError 后，正式整仓将七项交互测试标 BLOCKED/skip；意外预检错误仍失败，不隐藏其他异常。原生启动失败的生产链路另有真实测试，确认返回 browser_sandbox_unavailable、未发网页请求、driver/browser/拒绝代理都清理。
- 真实 relay **非流式、流式各一轮均通过**，合计 4 次模型请求/2 次 read_image。最终流式轮 2 次请求/1 工具、15.406 秒，随机像素数字 **499426**（不在提示/文件名中）和红/蓝图形识别正确。messages/checkpoint/events 不含图片 data URL，附件哈希/预算保留。不是协议替身；真实模型与解析/类型测试分开计。
- 图片历史产物的真实文件发布、已提交清单读取、Pillow 解析、篡改后 stale_artifact 拒绝单独复验通过（不是浏览器或模型验证）。SDK 流式/非流式多模态 function wire 另有离线测试。
- 前端 tsc --noEmit --incremental false、pip check 均 exit 0；本轮前端真实浏览器验收 **NOT_RUN**，不以类型检查代替。中途一次 S3 回归因本人继续写源码触发版本保护（177 passed / 1 failed / 7 deselected），失败保留；最终停止写源码后整仓重跑已消除此项，不放宽恢复保护。
- SearXNG 官方 API 与 searx.space 公共实例目录实际读取。本轮又测 `https://search.rhscz.eu/search`、`https://searxng.deggo.fyi/search`，均 network_error；加上此前 4 个失败端点，仍无经过实测可用且允许 JSON API 的默认服务。不绕登录/验证码、不跨服务乱重试、不默认购买 Key。搜索服务阻塞不影响已完成的 web_fetch 与图片链。

证据统一在 `tmp/browser-vision-20261026-223214/manifest.json`：`final-freeze-result.json`、JUnit/日志、源码前后哈希、上游来源、两次 live-vision 结果、原生沙箱诊断、完整 owned.diff/原件备份均在同目录。`tmp/active-browser-vision.txt` 为指针，不另建交付报告。

### 真实阻塞与下一步

1. **浏览器尚未完成**：当前 Windows 开启 Chromium 原生沙箱即 TargetClosedError，退出码 2147483651 / 0x80000003。标准 OS 环境与现有 Edge 的原生沙箱诊断也未解决；只有关闭沙箱的**空白页启动诊断**成功，没有访问公开/本机网页，没有算通过，生产代码仍强制 chromium_sandbox=True。具体 Windows 根因尚未定位，未修改系统安全设置；需要支持原生沙箱的运行环境复验，或另行确认外层隔离浏览器后端，不能直接降级宿主无沙箱。
2. 搜索仍缺实测可用的合规 JSON API 实例；不等于必须收费 Key。命令/长进程仍缺真实可验证执行后端，本轮不启 Docker，也无宿主 Shell 兜底。
3. update_plan/ask_user/共享前端保留协作边界；Skill/MCP/Monid 未接，不提前扩大服务或继承凭据。主要基础工具尚未全部完成。

### 用户现在可操作的验收点

本轮未重启日常服务、未读取或迁移旧会话。等活动任务结束后用原启动方式加载新源码，新建一轮；不要强行恢复旧源码版本检查点。

1. 模型配置选 **relay / 当前 gpt-6.1-sol**，绑定专用无敏感工作区：
   `D:\jianshen\10_实习与求职\08_作品集项目\AgentHarness\tmp\browser-vision-20261026-223214\vision-final-workspace`
2. 输入：“实际用 read_image 读取 workspace/sample.png，告诉我六位数字、左侧图形颜色和右侧图形颜色。没有像素输入就说明，不能根据文件名猜。”预期：**499426、红色、蓝色**；工具过程应有成功 read_image 及图片哈希/尺寸，而不是只看到模型自称读图。
3. 新一轮要求再次读此图，应再次真实调用 read_image；历史工具记录本身不等于新请求附带了像素。若切换未经视觉验证的配置，应明确报 vision_unavailable，不偷偷切 relay、不归咎为缺搜索 Key。
4. 浏览器目前先不要作为通过项验收；`serve_acceptance.py`/acceptance.html 是后续原生沙箱恢复后用的专用非敏感夹具，不是现有成功截图或已运行网页。

更新：2026-10-26。**本文件是给用户看的唯一持续开发说明**：先看前面的当前模块、技术来源与计划；后面的历史验收只用于追溯，不代表当前状态。需求权威仍为 REQUIREMENTS.md，命令入口为 README.md。

**当前整仓验证：668 项中 661 通过、7 项浏览器环境阻塞跳过，0 失败/错误/排除；源码与依赖版本冻结。** 图片输入已经 relay 真实验证，浏览器/搜索/真实执行环境仍有具体阻塞，计划问答仍保留协作边界；此前工具组 605 项、S4 的 592 项均为各组当时的快照，不代替顶部当前结果。

## 2026-10-26 S4 前端工作台打磨（本轮实现；用户验证待进行）

本轮把已有 S4 能力整理为日常工作台，不重写循环，不新增模型工具。工具拓展与整体评测仍由其他 AI 负责；下方各条工具线状态独立保留。本轮日常服务检查基线为 **5 个会话、19 轮、2 个工作区**，不是旧交付时的 17 轮；记录按当前数据库逐表哈希核对。

### 当前实现与机制

| 模块 | 实际交付与边界 |
|---|---|
| `frontend/src/Sidebar.tsx` | 按工作区分组/折叠、纯聊天、标题与项目搜索、重命名、置顶、归档/恢复、活动状态、深浅主题；无删除入口 |
| `workbench.py` + sessions/chat_web 小接线 | SQLite 附加 session_preferences 表，旧表不重建；严格校验设置，未结束任务拒绝归档，归档会话拒绝直接发送；不改运行预算或历史消息 |
| `frontend/src/ToolTrace.tsx` | 可读动作/路径/实际返回行数、失败代码；原始参数与结果可展开。仅近期事件，不把摘要或计划当完整执行证明 |
| `frontend/src/ResultPanel.tsx` | 本会话各轮产物/来源/差异；文本分页、复制本页、完整下载；二进制仅格式信息，不冒充正文预览 |
| 读取收据 | 从本轮检查点中成功配对的 read_file/read_artifact 提取页/哈希；点击引用默认读持久片段。当前磁盘必须显式打开；没有对应片段就说明缺口，不偷偷补读 |
| `frontend/src/main.tsx` + types/style | 每会话/每工作区新对话草稿单独本机保存；初次发送迁移草稿与去重键；自动增高、消息用途、复制回复/代码、滚动位置保护、回到最新；手机抽屉 |

关键决定：**来源面板不是另一次“现在读文件”**。当测试资料从原始青竹变为紫竹，运行时收据仍展示原文；点“查看当前磁盘版本”才看到新文。收据只是模型读过的片段，不是全文件历史备份，也不能证明模型最终理解正确。

技术来源：沿用已有 React、react-markdown、lucide-react、FastAPI 和 SQLite；没有新增前端依赖、SDK 或外部服务。布局借鉴用户提供的 Codex 截图（左会话/中对话/右结果）；控制语义沿用已记录的 Pi steering/follow-up 分层，不复制 Codex 私有实现，不把 UI 名称变成未实现权限。

### 先预期，再验证

- 输入：多个工作区/会话；运行中和终态任务；已有来源和精确编辑产物。
- 预期：搜索分组、设置与归档持久；旧会话/轮次不删除；切换/刷新不丢草稿；普通发送与补充语义不变；无需看 JSON 就能识别动作；来源版本与实际差异可核对；复制与完整下载真实成功。
- 失败：归档丢失任务、活动任务被隐藏后继续运行、草稿串会话、刷新重复发送、当前文件冒充历史、只显示成功标签而无实际内容、移动面板溢出、改动别的 AI 核心模块。

### 验证记录（最新数值见同目录证据 manifest）

- 新增 `tests/test_workbench.py` **23 项通过**：旧库增量迁移、设置严格校验/无部分写入、归档阻止与恢复、真实持久来源/磁盘变更、完整下载和 HTTP/路径边界。相关聊天/S4/历史产物/旧网页合计 **117 项通过**；最终快照重跑同样 117 项通过，50.30 秒，前后源码/测试/前端/依赖清单哈希一致。
- 前端 `tsc -b && vite build` 通过。浏览器已执行 **34 条检查**，含两种浏览器路径和改变条件的复验；独立 Chromium 精确 390px 页面/来源面板无横向溢出，JS 异常 0。协议替身执行了真实文件工具和 edit_file；不是模型能力或真实模型测试。本轮外部模型请求 **0**，没有 Docker/宿主 Shell 验收。
- 整仓首轮 **580 passed / 2 failed**：两个既有进程测试的 Windows 子进程使用本地编码，而其测试后端按 UTF-8 解码。未改工具源码/断言；仅本次验证进程设置 PYTHONUTF8=1、PYTHONIOENCODING=utf-8 后重跑，**592 passed，0 failed，198.62 秒**。并行工具线在运行期间更新 capabilities.py、sessions.py、test_capabilities.py、requirements.lock，故这次不是冻结整仓验收；保留哈希差异，不宣称冻结全绿。
- 浏览器实测记录：合成 DOM 点击无用户激活时剪贴板明确报错，真实 CDP 输入和独立 Chromium 实际剪贴板核对通过；Windows 剪贴板会归一为 CRLF。Kimi 手机仿真有小数视口和一次桥接超时，独立浏览器重新验证 390px，不把工具超时当应用通过或重发原任务。
- 并行工具线在本轮期间为下载接口追加 PDF/DOCX/XLSX 的有界二进制读取/格式信息，已保留；前端明确标为“不是正文”，不在本轮代签其解析或计算能力。

证据：`runs/verification/workbench-20261026/`，包含 pytest/JUnit、前后源码哈希、browser-checks.json、旧数据逐表哈希核对和桌面/手机截图。全仓并行变动详见 full-suite-source-check.json。

### 用户操作与停止点

1. 刷新 `http://127.0.0.1:8765`（旧页面请 Ctrl+F5），左侧搜索、重命名、置顶一个会话；归档空闲会话再恢复。
2. 在两个会话分别写不同草稿，切换并刷新，核对不丢失、不串写。
3. 在已绑定工作区的新一轮读取资料并生成短产物，展开可读过程；点引用查看读取记录，再显式切到当前版本；从右侧核对产物和差异。
4. 本轮到此停止；不因 UI 完成就推进记忆/插件/多 Agent 或宣布整项目验收。源码更新后的旧中断检查点仍按现有规则拒绝自动迁移。

## 2026-10-26 网络 / Git / 文档 / 表格工具适配（本组验证结束；整套基础工具仍未完成）

**本组不是整套基础工具拓展全部完成。** 接入 9 个工具接口：web_fetch、web_search、git_status/diff/log、read_document/export_document、read_table/write_table；其中搜索端点真实验证失败，不能算可用搜索已交付。保留原 Runtime/Dispatcher/预算/取消/检查点，未改共享前端、workbench.py、update_plan/ask_user，也未重启日常服务或改已有聊天。

### 本组实际采用与能力边界

- HTTPX 0.28.1 + Trafilatura 2.3.1：公开 HTTP(S) 页面受控下载后提取正文/标题，返回最终 URL、SHA256、分页/下载和提取截断标记。每跳 DNS 校验并连接到已验证公网 IP，TLS SNI/Host 保留原域名且不禁用证书校验；不使用环境代理/认证/跨跳 Cookie。阻断私网/回环/元数据/混合 DNS、组播和 IPv4 转换地址；仅 80/443，不接受压缩响应（避免压缩炸弹），下载上限 256 KiB。外部文字作为不可信资料，不提供授权。正文提取复用上游，不自写抓取/提取算法。
- web_search：已实现 SearXNG JSON 协议，使用专用 AGENTHARNESS_SEARCH_URL，仅发送短公开检索词，不导入其他软件配置/Key。协议替身验证通过；4 个公开候选端点在当前受控请求下均超时（inetol、tiekoetter、sapti、searx.be），没有绕过、没有伪结果、没有默认启用。**端点选型仍未完成；不是已证明必须买 Key，也不阻塞 web_fetch。**
- Dulwich 1.2.19：Git 对象/索引/本地忽略规则使用上游组件，不启动 Git 命令，不加载 Repo 全局配置栈、includes、过滤器或钩子，不读取远端凭据。支持明确工作区/work 根的普通本地 SHA-1 仓库；外部 gitdir/alternates/链接拒绝，reftable/冲突索引明确不支持。status 有分页/省略提示、轮次开始时的工作文件/索引基线，区分开始已有与开始后变化（不推断是谁修改）；本地 .gitignore/info-exclude 生效。不比较文件模式，不做 autocrlf/过滤器归一化；diff 一次一个 UTF-8 文件，结果是真实有界 unified diff；不把这些范围说成完整 Git CLI 等价。
- pypdf 6.21.2 + python-docx 1.2.0：PDF 文本层、DOCX 正文段落/表格读取与字符分页，实读哈希进入原工作区/历史产物校验。PDF 最多 100 页、提取最多 120000 字符，超限明确；无文本层明确需要 OCR，未实现 OCR、云转换、页眉/脚注读取。正式导出为新 outputs/*.docx（标题/段落）；MarkItDown 对本组会重复底层依赖，最终没有安装，而不是两套都装。
- 标准库 csv + openpyxl 3.1.5 + defusedxml 0.7.1：UTF-8 CSV/XLSX 实际读取、行分页、程序 Decimal 求和/均值/最值/计数、创建新 CSV/XLSX。上限 40 列、5000 数据行，单个源/导出 256 KiB；未完整读取不允许冒充全表聚合。Excel 公式显示为未计算公式，聚合公式列拒绝；XLSX 导出字符串为字面量，CSV 危险公式字符串拒绝，不冒充支持 Excel 公式引擎。
- 解析/转换在固定 Python 工作进程执行，清除继承的 API Key，受 Dispatcher 剩余预算和 30 秒工具上限控制；取消/超时终止该子进程并确认退出后返回。**固定格式解析器不是向模型开放 Shell，也不是通用任意代码隔离环境。** Office ZIP 先做成员/展开大小/比例及 DTD/entity 检查；无任意模板/插件/URL 执行入口。
- 导出为内存转换完成后同盘临时文件 + 原子 create-only 发布，不覆盖已有目标。Runtime 只增加 chat 二进制产物快照与只读重试名单；未知导出结果仍 WAITING_USER，不自动重放。真实进程死亡测试已覆盖“导出已落盘但结果未保存”和“只读尚未开始”；前者零模型请求/零第二次导出，后者恢复读取。文档/表格产物纳入输出哈希、同会话后续轮只读授权及下载。
- 原列表/glob 新增 PDF/DOCX/XLSX 文件发现，但 search_text/read_file 不误把二进制当文本；用 read_document/read_table 读取。既有前端通用工具卡可展示实际结果；原产物面板展示明确标注的二进制信息并提供原下载链接，不伪造正文行。专属来源卡/格式化表格预览尚未新增，共享前端未修改，真实浏览器交互 NOT_RUN。

### 输入 / 预期 / 失败标准（开工已声明）

输入：公开 HTML/JSON、拒绝与超限网络替身、专用 Git 仓库、已知正文与数值的 PDF/DOCX/CSV/XLSX。预期：真实来源和最终 URL、分页/截断、只读 Git 与起始基线、程序计算、导出回读和跨轮产物完整。失败标准：越权或 SSRF、假结果、无限解析、超时后仍写入、重放未知副作用、导出无法下载/恢复或把缓存当公式计算。依赖/缓存/证据均放项目 D 盘，原用户文件与聊天不作测试输入。

### 实际验证（最终冻结完成）

- **最终整仓冻结：605 passed，0 failed / 0 errors / 0 skipped，212.18 秒；没有用例排除。** final-freeze-before/after 源码/测试/前端/依赖清单一致，dependency_versions_frozen=true，changed_during_test=[]；日志与 JUnit 计数一致。包括另一 AI 的 23 项工作台测试，未修改其测试/前端，不把总数冒充本轮新增。
- 新工具 + 原执行层最新定向：102 passed；相关文件/聊天/工作台/恢复首轮 179 passed。新工具 70 项独立案例，不累计成模型效果指标。
- 最初新工具测试暴露无 charset 中文 HTML 标题乱码，已修复正文/标题解码；两项集成测试随后修正 Windows 测试文件的 UTF-8 读法与原本就必须建立的网页会话 Cookie，没有放松生产权限。
- 首轮整仓冻结：595 项中 593 passed / 2 failed；两项是旧 LocalSpawnBackend 以 Windows GBK 写出、执行协议按 UTF-8 读取。已在测试后端显式 -X utf8（不改断言/生产解码、不设置系统区域），与 UTF-8 容器协议一致；原失败证据保留。随后补齐二进制文件发现、忽略规则与网络地址边界用例，进入最终整仓重跑。
- 真实公开网页：example.com 与 www.python.org 成功，最终 URL/标题/正文/截断可核对；4 个真实搜索端点尝试均超时，不计搜索通过。
- 真实 DeepSeek：专用无敏感 CSV，3 次请求 / 3 次工具调用，read_table 的 Decimal 合计为 130.00，模型据返回值实际生成 summary.xlsx/summary.docx，两份独立回读一致；不是模型自称完成。真实模型仅验证这条文件工具链，未借此证明搜索/Git/浏览器/视觉全部通过。
- 前端 tsc --noEmit --incremental false：exit 0；HTTP TestClient 验证二进制预览/下载与越界拒绝。真实容器、真实浏览器、视觉与 DOCX 页面渲染均 NOT_RUN。
- 证据集中于 tmp/basic-adapters-20261026-154406/：targeted*/日志/JUnit、首轮 freeze-*、最终 final-freeze-*、live-network.json、live-search-more.json、live-model-result.json、组件版本、前端检查及原文件备份。专用验收副本位于该目录 acceptance-workspace/，不是活跃项目。

### 用户可操作验收与下一组

待日常服务加载新源码后，在新轮次绑定上述 acceptance-workspace。可依次要求：发现并读取 known.pdf/中文.docx；对 data.csv 的金额用 read_table 程序求和并导出新 XLSX/DOCX（预期 20.00，下载回读）；查看测试 Git 的 status、tracked.txt diff、log（不写 Git）；读取 Python 官网并说明最终地址和截断。无需移动、清理或迁移原会话，不恢复旧源码检查点来绕过版本保护。

下一组仍为浏览器/真实图片输入；update_plan/ask_user 与共享前端按协作边界暂不动。执行隔离仍须真实环境授权验证，保持禁用，不启动 Docker。Skill/MCP/Monid 留在主要基础能力之后。**本轮不要求用户现在提供搜索 Key，公共服务端点选型及通用搜索真实验收仍是待办。**

## 2026-10-26 基础工具开源组件选型（历史选型时点；最终采用见上节）

用户要求先复用 GitHub 成熟工具，适配或小改不够时才自建。以下是本轮官方仓库/文档核对结论，不是已实现清单，也不借用上一批 512 项测试证明候选库可用。本次仅维护本说明；未修改运行源码、依赖、共享前端、会话或服务。

### 优先适配，而非整体搬入 Agent 框架

| 能力 | 官方候选与许可证 | 当前选择与待验证边界 |
|---|---|---|
| 网页读取 | [HTTPX](https://github.com/encode/httpx)（BSD-3-Clause）+ [Trafilatura](https://github.com/adbar/trafilatura)（当前 Apache-2.0；早于 1.8.0 的版本为 GPLv3+） | 优先复用异步 HTTP 客户端及正文提取；不自写 HTTP 栈/正文算法。受控下载后仅给提取器 HTML；URL、DNS/重定向、私网与元数据阻断、大小/时间/预算限制由适配层负责，不能把通用客户端当 SSRF 防护。 |
| 无 Key 搜索候选 | [DDGS](https://github.com/deedy5/ddgs)（MIT）与 [SearXNG Search API](https://docs.searxng.org/dev/search_api.html) | DDGS 文档有无 Key Python 调用示例，但 README 声明 educational purposes only，库许可不代表搜索上游授权；需核对所选后端规则与实际访问行为后才决定采用。SearXNG 要有允许 API 使用的实例，不能假设公共实例开放 JSON。真实可用端点尚未选定，不绕验证码、不默认自动切换多个搜索服务。 |
| 有 Key 搜索备选 | [Tavily 官方 Python SDK](https://github.com/tavily-ai/tavily-python) | 仅在无 Key 方案确实不适用时再说明专用 Key/端点需求；不自动注册、付费或继承其他客户端凭据。搜索缺项不阻塞网页读取。 |
| 只读 Git | [Dulwich](https://github.com/jelmer/dulwich)（Apache-2.0 OR GPL-2.0-or-later，采用 Apache-2.0 分支） | 优先 Python 仓库 API，不绕道开放宿主 Shell。只暴露 status/diff/log；专用 Git 测试副本验证未暂存/暂存/未跟踪与基线，额外约束仓库定位、外部 gitdir/alternates/链接和敏感文件，不能因纯 Python 就视为安全边界。 |
| PDF/DOCX 内容提取 | [MarkItDown](https://github.com/microsoft/markitdown)（MIT）；对照 [pypdf](https://github.com/py-pdf/pypdf) 与下行 python-docx | MarkItDown 可统一提取多种格式，先比较按格式安装的依赖成本与精确分页需求；不直接安装 all，不启云端转换、LLM/OCR/第三方插件，不暴露任意 URI 转换。若直接 pypdf/python-docx 更简单则直接用底层库，不重复安装两套。未决定最终依赖组合。 |
| 正式文档导出 | [python-docx](https://github.com/python-openxml/python-docx)（MIT） | 优先 DOCX 正式导出，并回读验证段落/表格/中文内容；内容转 Markdown 不等于正式文档导出。必要时渲染检查版式，不安装系统 Office/LibreOffice 来绕过授权。 |
| CSV/XLSX | Python 标准库 csv + [openpyxl 官方文档/源码入口](https://openpyxl.readthedocs.io/en/stable/)（MIT/Expat；官方源码位于 Heptapod，不拿 GitHub 镜像冒充上游） | 读写复用，CSV 无需额外库。openpyxl 不计算公式；第一版限定程序实际计算的聚合再导出值，不声称支持任意 Excel 公式重算。增加 XML/压缩包体积与数量边界，核对 defusedxml。 |
| 浏览器 | [Playwright Python](https://github.com/microsoft/playwright-python)（Apache-2.0）；对照 [官方 Playwright MCP](https://github.com/microsoft/playwright-mcp) | 当前 Python 项目优先库适配，避免为首版浏览器提前引入整个 MCP/Node 服务。独立无登录上下文、下载/截图/依赖放 D 盘，导航及子请求都需授权边界；官方 MCP 也明确自身不是安全边界。 |
| 后续 MCP | [官方 Python SDK](https://github.com/modelcontextprotocol/python-sdk)（MIT） | 基础交付后再接工具发现/调用；不自写 MCP 协议，不导入其他应用 MCP 配置或凭据。 |

### 仍应保留在项目内的薄适配层

- 参数契约、PermissionPolicy、Dispatcher 路由、错误分类、剩余预算/超时/取消、事件与产物落盘复用现有机制；不是把第三方函数直接交给模型执行。
- 每个候选在安装前确认所选发行版、Python/Windows 兼容、依赖与许可证，锁定实际版本；本轮没有虚构“最新版本已安装”。修改任何共享文件前再次回读并核对外部改动。
- 既有文件工具优先保留。update_plan/ask_user 暂按协作边界不改；后续需要适配的是本项目状态/等待/恢复语义，不值得为此替换 Runtime。read_image 的解析库也不能代替供应商实际支持视觉及传图验证。
- 命令执行仍要求可验证隔离；开源执行库或限定 cwd 不等于隔离，本轮不启动 Docker、不开放宿主 Shell。

### 下一组测试契约（先声明，再适配）

1. 网络：输入已知公开 HTML/纯文本、重定向、超大响应、不可达地址和模拟私网重定向；预期真实正文/最终地址/来源与截断字段可核对，取消与失败有明确结果；失败为越权访问、超限仍读取、假搜索结果或隐藏拒绝/限流。只发送明确搜索词，不发送文件/聊天上下文。无 Key 搜索端点真实调用尚未执行。
2. Git：输入专用仓库及已知 staged/unstaged/untracked 改动；预期只读结果与基线对应，仓库/原件前后哈希不变；失败为启动任意命令、越出授权仓库、写 index 或将用户旧修改归成本轮修改。
3. 文档/表格：输入中文正文/表格与已知数值的 PDF/DOCX/CSV/XLSX，以及损坏/超限样本；预期实际提取、分页/截断、精确程序聚合、导出回读一致；失败为空提取冒充成功、公式缓存冒充计算、越权读写或破坏原件。
4. 浏览器在前组验证后推进：专用无凭据上下文 + 公开页面/明确本机测试页面，核对实际导航/快照/点击/填写/截图，禁止未经允许的本机服务与文件访问，不对不确定动作自动重放。

选型状态：官方来源已调研；这是当时状态；后续已完成的安装/接线与真实验证见顶部，不把候选清单当成完成清单。

## 2026-10-26 既有缺陷修复（开发者离线验证完成；512 项冻结回归通过）

用户明确要求直接修已有缺陷。本轮限定 execution/dispatcher/policy/agenttools/workspace、sessions 默认执行后端入口及配套测试；保留 S4 任务控制/共享前端，不接新服务，不运行 Docker 或真实模型，不重启 8765 或改已有会话。修改共享入口前回读并保留当前版本。

- 输入：D 盘无敏感测试副本、协议后端替身、测试专用 Python 子进程；覆盖取消/超时/并发进程/中文分页、持久化故障及多文件补丁第二次写入失败。
- 预期：启动不挂起，实时输出可读，停止仅影响目标进程，真实退出与清理分开记录；补丁 I/O 失败可回滚，无法回滚明确失败且禁止自动重放；写根只允许 outputs/work。
- 失败标准：吞持久化错误、错杀别的进程、越权写入、部分提交冒充整批原子成功、未知副作用自动重放、测试挂起。
- 开工复现：命令失败清理字段、运行期输出、inputs 写根校验三项原测试均失败，未改断言。证据目录见 `tmp/active-defect-fix.txt` 指向的本轮专用目录（baseline.log/JUnit、源码初始哈希/定向原文件备份）。
- 真模型/真容器：NOT_RUN。测试用本机 Python 子进程只是程序/生命周期验证，不是宿主 Shell 能力或真实隔离验收。最终冻结回归已在代码和测试停止写入后执行，结果及边界见下文。

### 本轮实际修复

| 缺陷 | 修复与边界 |
|---|---|
| start_process 挂起/异步契约 | 同步登记包装为真正协程，受剩余预算与取消控制；缺后端/registry 统一拒绝。原挂起测试还修正了重复 mkdir 与错误 session_id，不放宽原断言 |
| 后端自检相互阻塞 | 仅固定 PROBE_COMMAND 可在尚未 ready 时走内部探针路径；任意命令仍须自检通过。单测完全替身，不请求真实 Docker |
| 默认服务意外探测 | sessions 仅绑定显式注入且已验证的后端；普通启动不构造/运行 Docker 探针。无隔离时仍禁用命令，原 S4 控制专项启动器保持不动 |
| 命令/进程参数与失败结果 | 进程操作全部走有界 JSON + StrictValidator；错误分类/修复或停止一致；退出码与容器清理字段分开记录；清理不确定禁用后端 |
| 长进程输出/停止/并发 | 每进程独立句柄，实时 flush、有界前缀捕获、字符分页不切中文；完整命令执行而非 200 字预览；monotonic 耗时；取消/超时完成目标进程清理，终态在清理与持久化后可见 |
| 进程台账 | 复用项目 atomic_json 原子替换；损坏/写失败明确报错，登记无法持久化就不启动；重启未知进程不自动重放，后续显式停止核对容器 |
| 权限回归/work 接线 | write_roots 只接受 outputs/work；work 的读写/移动/删除实际检查 policy；根路径可列举/检索，包含脚本后缀且隐藏回收站，原工作区仍只读 |
| patch I/O 失败/格式 | 整批预校验；普通提交失败尽力回滚已触及文件，无法完整回滚用 patch_partial 停止并要求检查，不覆盖外部并发改动；保留 BOM/统一 CRLF。没有跨文件断电原子性承诺 |

关键决定：**复用现有持久化与恢复，而非重新搭一层事务框架。** 进程记录使用 persistence.atomic_json；补丁进程突然退出仍由现有 Runtime 的逐文件哈希核对决定“补回结果”或 WAITING_USER。真实强退测试覆盖“第一文件已写”和“两个文件已写”：前者等待用户、不调用模型，后者补结果、不第二次写。

### 本轮验证与证据（已完成最终冻结）

- 原三个稳定失败开工复现：3 failed；补充定向红测：14 failed。保留原失败证据，不删除旧日志。
- 修复后工具/权限 + 聊天/历史产物/S4 控制：**185 passed，0 failed/errors/skipped，78.22 秒**。新增 27 项缺陷回归（execution 19 + agenttools 8），不以案例数冒充模型准确率。
- 首轮整仓：**510 passed，0 failed/errors/skipped，314.62 秒**。唯一哈希漂移是并行整体评测 AI 更新 tests/test_eval.py；运行源码/前端未变化，但该次不作为整仓冻结验收。已按最新评测文件完成下述最终重跑。
- **最终整仓冻结：512 passed，0 failed / 0 errors / 0 skipped，314.29 秒；无用例排除。** `freeze-pytest.log` 与 `freeze-junit.xml` 计数一致；`freeze-before.json` / `freeze-after.json` 完全相同，涵盖运行源码/工具前端资源/测试/前端源与依赖清单；`freeze-result.json` 为 source_frozen=true、changed_during_test=[]。已包含并行整体评测线的新版本，未修改其 tests/test_eval.py。
- 前端 tsc --noEmit --incremental false：exit 0；本轮未改前端、Runtime、control、turn_control、runview、chat_web，也未重复实现 update_plan/ask_user。
- 中间一次定向运行因复用本轮证据子目录导致旧证据导出测试目录已存在；未清理旧证据、未修改该断言，改为每次验证独立证据目录后通过。
- 证据：`tmp/defect-fix-20261026-144331/`，baseline/red/targeted3/full/freeze 的日志与 JUnit；source-initial、source-final-before/after、freeze-before/after；定向原文件备份、current.diff、前端类型检查。active-defect-fix.txt 仅为本轮 tmp 导航。
- 真实模型、真实 Docker、浏览器交互：**NOT_RUN**。本批缺陷修复状态为“已实现，仅离线验证”；512 通过不是新增工具全部完成或真实模型/隔离验收通过；系统级隔离仍需获准后真实检查，不因此启用命令。

### 用户操作点与剩余边界

当前 8765 旧进程没有重启，磁盘修复不会热更新已导入的 Python 模块。用户方便时先结束原服务，再用原启动器重开；普通入口现在同样默认不探测 Docker。保留原聊天库，在新轮次验证 work 文件创建/读取/精准修改/移动/删除恢复和实际 diff。已有旧源码检查点不自动迁移，不能靠重启绕过恢复版本校验。

开发者复验命令仍使用项目 venv 和唯一 D 盘 basetemp/AGENTHARNESS_EVIDENCE_DIR；基础用例为 tests/test_execution.py、tests/test_agenttools.py、tests/test_s2.py，整仓命令为 python -m pytest -q。不再继续补新工具；计划/问答/网络/Git/视觉/文档/表格/浏览器及扩展入口仍按下方能力清单列为未完成。

## 2026-10-26 工具线能力清单（完整授权；随本轮修复更新）

用户已补回正式授权，之前四件套占位符作废；完整范围见 REQUIREMENTS.md 的“基础工具补齐正式授权”。本节维护当前代码和待办，缺陷修复不等于整批基础工具已完成；保留下方 S4 控制专项原实现、原证据和用户操作说明。

### 能力清单：当前代码，不以权限名单代替实现

| 能力 | 当前核对状态 | 当前依据 / 待完成 |
|---|---|---|
| 浏览/检索/读取 | 已有；保持原有可用链路 | workspace.py/tools.py；目录/模式/大小写/上下文/分页/incomplete。本轮补齐 work 根路径、脚本后缀的列举/glob/search 及回收站隐藏；新证据见上方缺陷修复节 |
| 新建/精准编辑 | 已有，work 扩展仅离线验证 | outputs 不覆盖；work 支持创建/本轮实读哈希精准编辑；不修改绑定工作区原件。work 是会话草稿区，不是工作区自动完整复制 |
| apply_patch | 已实现，仅离线验证 | 普通提交失败回滚；回滚不完整明确 patch_partial；进程强退以现有 Runtime 哈希核对/等待，不承诺断电整批原子性 |
| 文件管理 | 已实现，仅离线验证 | mkdir/move/rename/可恢复删除/恢复；限 work；回收站与副作用恢复、取消及前端仍需集成验证 |
| run_command | 已实现，仅离线验证；真实隔离 NOT_RUN | 自检门禁/错误清理契约已修复；默认不探测后端，未真实验证前不启用、不回退宿主 Shell |
| 长进程 | 已实现，仅离线验证；真实隔离 NOT_RUN | start/status/output/stop/list 接线、实时输出/字符分页、独立句柄/超时停止/持久化已验证；重启不自动重放，显式核对停止 |
| Git 只读检查 | 已实现，真实文件仓库与只读性验证通过 | 复用 Dulwich；本地普通 SHA-1 仓库，status/diff/log、轮次开始基线；不加载全局配置/钩子/过滤器，不执行 Git Shell。代码与本轮冻结回归核对，不是旧报告推断 |
| web_search | 已接线，仅离线协议验证；真实服务阻塞 | SearXNG JSON；6 个候选端点均未通过（此前 4 超时，本轮 2 网络错误），未启默认服务，不是假定缺 Key |
| web_fetch | 已实现且公开网页真实验证通过 | HTTPX + Trafilatura；来源/最终地址/正文/分页/截断、逐跳公网 DNS 与 IP 固定连接、预算/取消；真实成功 2 个站点 |
| update_plan | 尚未实现；保留协作边界 | 按用户明确要求本轮不改；需计划契约/持久化/展示，不能用宿主开发计划文件冒充模型工具 |
| ask_user | 尚未实现；保留协作边界 | WAITING_USER/补充控制不等于问答工具；仍需问答 ID、持久等待、显式回答/拒绝/恢复与预算保持，不能自行答题 |
| 浏览器 | 真实阻塞，尚未完成 | Playwright 接线/参数/网络边界/恢复/产物代码已做，当前 Windows 原生沙箱启动退出；7 个真实交互测试 BLOCKED，页面/截图/真实模型浏览器均 NOT_RUN，不降级关闭沙箱 |
| read_image | 已实现且 relay 真实模型验证通过 | Pillow 固定子进程；真实像素附加 Chat Completions 请求，非流式与流式均成功，哈希/预算/转存/历史作用域已接；当前只默认声明实测精确组合，DeepSeek 视觉 NOT_RUN |
| PDF/DOCX + 正式文档导出 | 已实现，真实格式/程序与模型文件链验证 | pypdf/python-docx：有界正文提取、DOCX 正式导出、下载/跨轮哈希与恢复；OCR/页眉脚注/页面渲染未做，明确范围见顶部 |
| CSV/XLSX | 已实现，真实格式/程序与模型文件链验证 | csv/openpyxl/defusedxml：读取/分页/新导出/Decimal 程序聚合；公式不计算，损坏/超限/注入拒绝 |
| 历史与产物 | 已有，保留并为新结果扩展 | read_context/list_artifacts/read_artifact；原只读跨轮授权/哈希仍适用；图片/文档等新产物不得仅存在于临时内存 |
| Skill/MCP/Monid | 尚未接入；基础完成后再做 | 按需加载/发现/受控调用；Monid 独立配置；不继承宿主软件授权，不阻塞上面各组 |

历史接手规格计数不再作为当前能力清单；本表按当前代码/验证状态维护。浏览器虽已声明规格但因真实环境阻塞不算完成，权限表名称也不算实现。工具数量不是验收指标。


### 修复前交接证据（历史，当前以顶部修复验证为准）

证据集中于 `tmp/handoff-scan-20261026-132627/`，入口 `handoff-checks.json`，包含 JUnit、日志、工具清单、安全替身探针、第二文件写失败注入及扫描前后哈希；不另建交接报告。

- 工具扫描批次：排除 execution 的回归 405 passed / 2 failed；其中权限配置失败稳定复现，另一个恢复失败是扫描中源码变化，单独重跑已通过。新增 agenttools 的 28 项属于上述回归子集，不重复累计。
- execution 排除挂起用例及真实 Docker 探测后 9 passed / 2 failed：非零退出结果缺清理字段；运行期首行读取为空。包含 start_process 的运行 75 秒超时，没有完成 JUnit，不计通过。
- 安全无子进程替身确认 start_process 同步字典被 asyncio.create_task 拒绝，以及后端 prepare 自检因 ready 门禁无法启动；故障注入确认多文件 patch 可部分落盘。
- 前端类型检查通过；本次扫描真实模型/真实 Docker/浏览器交互均 NOT_RUN。不借用下方 S4 的真实模型/浏览器证据证明新增工具已通过。
- 扫描期间 runtime.py/runview.py/test_s4_control.py 被外部更新，扫描结果不是源码冻结验收；下方 S4 另有其独立冻结整仓结果（419/3/2），两批不合并、不互相替代。

### 后续工具开发顺序（本轮止于既有缺陷修复）

1. 本轮已修复文件管理/patch/权限/执行层已复现缺陷，真实容器仍 NOT_RUN。原验证契约输入：专用无敏感 work、故障注入及协议替身；预期：原件不变、清理与退出真实、失败可核对、未知结果不重放；失败：部分写冒充原子成功、越界、挂起或静默吞错。
2. 再做可独立验证的网络/Git/文档/表格。输入：公开网页/搜索查询、专用 Git 副本、已知内容 PDF/DOCX/CSV/XLSX；预期：来源/最终 URL/真实解析与计算/导出可回读；失败：假结果、截断不报、秘密外传或把 Key 缺口扩大为整批阻塞。
3. 协调共享入口后接计划/问答/视觉/浏览器。输入：暂停回答/拒绝、测试图片、公开页面与明确本机网页；预期：计划跨刷新保留、无回答不继续、视觉真传图、网页动作与截图可核验；失败：自行假定答案、历史或预算丢失、越权访问。
4. 基础完成后再做 Skill/MCP/Monid 入口；最后停止写入，做相关完整回归及源码前后冻结核对，再交用户一套可操作验收任务。真实环境不满足的项单列，不改宿主安全设置、不启动 Docker、不收费。

首次接手扫描仅修改需求/开发说明；本轮已按明确授权修复 Dispatcher/执行/权限/work/必要 sessions 接线及测试，未修改 Runtime、共享前端、update_plan/ask_user 或日常服务；后续共享接线仍须先回读 S4 专项改动并协调，不覆盖。旧会话/文件/原工作区保留，已有 8765 控制专项实例不重启。既有缺陷修复批当时未重新调研组件；后续官方来源选型已补在本文件顶部，依赖尚未安装、候选尚未接线，不能写成已采用。

## 2026-10-26 当前升级：S4 任务控制与运行可见化（专项验证完成，整仓未全绿）

**本轮交付可用，停在用户实际操作点；不宣称全项目 S4 或工具拓展已验收。** 日常入口仍为 `http://127.0.0.1:8765`，已在确认无活动/排队任务后更新，17 轮原聊天及全部会话/工作区记录保持不变。并行工具/整体评测任务仍由其他 AI 负责。

### 输入、预期与失败标准

- 输入：运行中的任务；分别选择下一轮消息/本轮补充；在模型请求中、最终回复前、暂停后或取消时提交。
- 预期：普通发送只新增下一轮；补充不新增 Turn、不换模型、不清预算，在完整工具批次后进入下一请求；收据与实际消息/请求记录一致。过晚要求不自动重开任务；取消保留已完成产物；暂停重启只在明确恢复后继续，补充只注入一次。
- 失败：补充被静默当成下一轮；尚未进入请求就说已生效；取消后仍接受新补充；刷新重复请求；恢复清零或重做已完成操作；输出原始 JSON 却没有可读状态；把内部推测当真实执行过程。

### 当前真实实现与边界

| 模块 | 本轮变化 |
|---|---|
| `control.py` | 沿用 user-*.json 控制队列，增加有界记录读取、可选 request_id 去重和入队时间；旧 CLI/网页调用继续兼容 |
| `turn_control.py` | 宿主级补充入口，不是模型工具；区分终态/取消/最终回复；已接受的同 ID 重试可在结束后确认，不重复入队 |
| `runtime.py` | 接收补充先落检查点再发审计事件；后续 model_request 带真实 instruction_ids；保留原完整批次边界、不打断已发生副作用 |
| `runview.py` | 从当前轮检查点和完整事件只读派生阶段、收据、成功失败、实际读写路径、上下文估算/归档、预算与恢复信息；不发 API、不重跑工具 |
| `sessions.py`、`chat_web.py` | 补充 HTTP 接口、取消确认状态、progress 快照；恢复前明确检查源码版本，不把旧检查点排队后再失败 |
| `frontend/src/RunProgress.tsx`、`run-progress.css` | 可读执行概况、补充状态、上下文/预算/恢复说明；React 文本渲染 |
| `frontend/src/main.tsx` | “消息用途”选择；本轮补充与下一轮发送分开去重；过晚草稿保留，可手动转下条；停止/恢复状态可见，预算上限从实际配置读取 |

关键决定：**“已接收”与“已纳入请求上下文”分开**。检查点证明宿主接收过；request 事件证明加入哪次请求。两者都不等于模型一定按要求完成，最终要核对产物。若恰好先得到最终回答，补充显示未接收，不偷偷再花一次模型调用。

参考：沿用此前 Pi steering / follow-up 的分层思路，本项目在**完整工具批次后**接收。**2026-10-27 版本核对更正**：此前这里将 Pi 概括为“工具间 steering、我们更保守”，未充分限定版本；本轮固定提交 `6c384aa30f619d7b28963f2bab24d8dacbe73cb6` 的源码和测试明确为批次后注入，详见本文最新参考核对。不新增 SDK、服务或依赖；没有重复实现 update_plan/ask_user，也未改执行模块或工具策略。

### 实际验证（2026-10-26）

- **本轮新增 17 项测试全部通过；S4 相关 94 项全部通过**（17 控制 + 32 聊天 + 19 旧网页 + 26 产物）。覆盖安全批次边界、请求去重/额度、最终回复先到、预算耗尽未发新请求、取消拒绝、暂停重启累计、过期源码拒绝、HTTP Cookie/同源入口、历史进度不串轮。
- **整仓不是全绿：419 passed / 3 failed / 2 deselected，207.32 秒。** 最终 JUnit 实际执行 422 项；2 项有明确原因未执行，不冒充通过。源码冻结前后哈希一致。一次初始整仓测试卡在新执行测试，终止了本轮自己的 pytest，不动其他 AI 测试进程；之后有界重跑取得此结果。
- 首批回归定位了并行写入意图代码对 FileTools 直接读取 work_root 的 AttributeError（旧 CLI/网页写报告 FAILED/internal_error），本轮只做了一处 getattr 兼容修复，旧报告链路恢复。其他执行/权限问题不扩展修复，见下方交接。
- **最终真实 DeepSeek：2 轮 / 5 次模型请求 / 3 次工具。** 第一轮列目录→读取 facts.md→新建产物：补充进入第 2 次请求，实际文件严格为“新要求：青竹控制成功”，没有写原计划；工作区原文件哈希不变。第二轮只聊天，补充没有赶上下一请求，收据为 not_applied，只有 1 次调用，无自动新轮。
- 浏览器协议替身另跑 4 轮：正常补充、过晚、取消、暂停重启恢复；这不是模型能力证据。恢复轮由 1 次调用继续到累计 2 次，resume_count=1，补充进入第 2 次请求，文件保留。刷新前后调用总量不变；390px 无横向页面溢出；浏览器 JS 异常为 0。
- 实际浏览器检查发现一次自动化连接超时，重开独立验证浏览器后接口与页面正常，未重发原任务；真实请求总量仍为 5 次，费用未知。

### 交给工具拓展 AI 的具体问题（未在本轮擅改）

1. `tests/test_execution.py::test_run_command_real_exit_code_and_output`：失败结果 data 中缺 `container_cleanup_confirmed`，测试在第 94 行 KeyError。检查 Dispatcher 成功/失败结果字段契约。
2. `tests/test_execution.py::test_process_lifecycle_start_status_output_stop`：等待 0.6 秒后读取输出仍为空，第 163 行失败。检查实际输出刷新/采集与停止收尾，不能仅放宽断言制造通过。
3. `tests/test_s2.py::test_invalid_policy_is_rejected[kwargs2]`：`write_roots=('inputs',)` 未被拒绝。新增 work 可写命名空间不应顺带允许输入目录成为写根，检查 PermissionPolicy。
4. 未执行：`test_start_process_through_dispatcher_and_unavailable` 使整仓挂起。静态与独立无子进程复现确认其两次 make_dispatcher(tmp_path) 重复 mkdir inputs，第二次 FileExistsError；异常时后台 spawn 清理是否导致挂起仍需执行负责人查证。另一个 AI 自己的旧 pytest 进程没被本轮终止。
5. 未执行：`test_docker_backend_unreachable_is_honest` 会发起真实 Docker 探针，不属于本轮授权；真实容器验收仍归执行任务。

### 服务与证据

证据目录：`runs/verification/s4-control-20261026-132902/`。`manifest.json` 总入口；`pytest.log` / `junit.xml` 保留失败，`source-before.json` / `source-after.json`；`scripted-browser.json` / `live-browser.json`；`live-chat/` / `scripted-chat/`；桌面/手机截图；`execution-hang-note.json` 与独立失败复现日志。初次挂起日志保留为 `pytest-aborted-execution-hang.log`。

日常 8765 服务使用 `tmp/s4-control/serve_existing.py`，保留 `runs/chat` 数据，显式关闭本轮执行后端探针，**不启动 Docker，不使用宿主 Shell**。这是一项启动时限制，不改对方执行代码；工具负责人验证后应统一正式启动入口。原 `scripts/start-web.ps1` 未被替换，它会采用并行工具代码当前默认启动逻辑，不把本轮控制专项验收等同于该执行后端已通过。

### 用户操作与停止点

1. 刷新 8765。发一个需要先找文件再生成短产物的任务。
2. 执行中把“消息用途”改为“补充当前任务”，提交一条明确修改。观察待接收→已纳入某次请求，核对最终产物，不只看收据。
3. 展开“执行概况”，看实际读写路径、模型/工具累计次数、上下文估算。普通发送选择“下一轮消息”，两者不能混淆。
4. 若先收到最终回复，看到未接收即是正确边界；点“放入下一条消息草稿”，是否发送由你决定。关闭/刷新页面不等于停止。

停在用户实际验证点；下一段由真实不便或工具 AI 的集成结果触发。本轮没有代签用户验收，没有宣布原 S2 真隔离、S4 策略比较或整个项目完成。

## 2026-10-25 前一版：搜索增强 + 跨轮产物 + 精确编辑/差异

**状态：开发者验证完成，已更新本机 8765 服务，停在用户实际操作点；不代签用户验收。** 当前仍是应用层文件边界，不运行 Docker，不开放宿主 Shell，不直接修改原工作区。

### 输入、预期与失败标准

- 输入：显式绑定的无敏感工作区；第一轮搜索文档生成产物；第二轮实际读取历史产物、只改一句并另存；再换重复匹配条件复测。
- 预期：搜索限定目录/模式/大小写，返回上下文与稳定顺序分页；历史只允许同会话先前终态轮次的已提交产物；实读哈希后唯一匹配；新旧版本均保留；网页显示真实 diff，刷新/重启可回看。
- 失败：靠聊天文字假装已重读；跨会话或未来轮次越权；零处/多处仍宣称改好；目标覆盖；强退恢复重复编辑；扫描到限制却说“已经完整搜索”；差异与磁盘不符。

### 本轮真实模块

| 模块 | 本轮变化 | 边界/原因 |
|---|---|---|
| `workspace.py` | search/glob 增范围、模式、上下文、分页；3 个新工具接现有 Dispatcher | 字面搜索，不上向量库；当前磁盘分页，不保证文件变化后位置不变 |
| `artifacts.py` | ArtifactAccess 清单授权、哈希复核；精确替换与有界 unified diff | 只读历史；原文件不覆盖；BOM/换行保留；重复/重叠匹配失败 |
| `sessions.py` | 同会话、早于当前、终态 checkpoint 清单生成授权；从持久工具消息提取 edits | 不相信模型猜的 ID；diff 不受最近 100 条事件窗口影响 |
| `runtime.py` | 历史授权/已读哈希持久化；edit 写入意图；恢复核对实际目标，补结果/diff | 已生效不再写；未知结果仍等待用户；恢复累计预算不变 |
| `context.py` | 台账保留编辑产物与历史读取分页 | 压缩后仍能定位真实动作；不靠模型总结编造结果 |
| `frontend/src/main.tsx`、`style.css` | 每轮“修改差异”：来源、新版本、增删行数、彩色 diff、截断提醒 | React 作为文本渲染，不执行差异里的 HTML；保留原产物预览 |

关键决定：**编辑 = 基于已读源创建新版本，而非原地改写。** 这同时让用户可核对、旧版可保留、强退时可用目标哈希证明是否生效。本轮未引入完整 Agent SDK、MCP 客户端、RAG/记忆库或复杂策略层。

来源口径：继续沿用此前已研究的 Codex/OpenCode 文件工具分层和 mini-swe-agent 小型循环思路，不宣称移植这些项目的编辑代码。精确替换/清单授权由本项目实现，diff 使用 Python 标准库 difflib；未新增第三方运行依赖。Monid 目前只是宿主 Codex 可用的接入线索，不在 AgentHarness 工具表中。

### Monid 链接到底装了什么

本轮只检查了本机 Skill 说明，并重新取得官方 Skill/MCP 文档快照，没有读取 Codex 配置或任何其他软件凭据，也没有安装 Monid。

- 当前取得的 Monid 官方 Skill（v0.1.8）描述的是 **Skill + CLI + 专用 API Key**：复制说明链接 → Codex 读取安装流程 → 配置 CLI/授权 → discover 查能力 → inspect 查参数 → run 调用远端。Skill 是操作说明，不是工具执行器或模型本身。
- 如果用户当时复制的是 **MCP 服务 URL**，则是另一条流程：在 Codex MCP 客户端登记远程服务 → 按服务要求配置 Token/OAuth → 发现并调用工具。不能只凭“本机 PATH 没有 CLI”断定远程 MCP 未配好，也不能没看过用户链接就断言 Monid 的具体接法。
- 两条路线都接在宿主 Agent 的工具层，不是给模型增加权重或永久能力。AgentHarness 目前没有 Monid/MCP 适配器，不自动继承 Codex 的安装、配置或授权。未来如需接入，应单独显式配置，在本项目 Dispatcher 中纳入超时、取消、预算与事件记录，而不是开放任意 Shell 来运行陌生命令。

### 本轮验证结果与证据

- **最终冻结源码：356 passed，0 failures/errors/skipped，186.74 秒**；原有 330 项回归 + 26 项新增参数化用例。pytest 日志、JUnit 与 source-final-before/after 一致，不把测试替身称为真实模型。
- 新增用例覆盖：搜索限定范围/大小写/上下文/分页；历史清单与跨会话/未来/路径拒绝；源已读/哈希/零或多匹配（含重叠）；BOM/CRLF/无末尾换行；旧文件不变/目标不覆盖；取消；暂停后保留实读状态；历史被外部改动拒绝恢复；真实子进程在编辑已写入后 os._exit，再恢复核对且不进行第二次写；diff 不继承到后续未编辑轮次。
- **最终源码真实模型：3 轮，12 次模型 / 9 次工具**。前两轮 DeepSeek：限定 docs/*.md 搜索并生成 v1 → list_artifacts/read_artifact/edit_file 生成 v2；只改一行，原产物与工作区哈希保持不变。第三轮 relay：重复文本 edit_ambiguous，明确失败且不生成 v2，模型未绕过失败。第三轮“已回复”表示正确解释预期错误，不表示编辑成功。
- 网页实际检查：diff 为 +1/-1，与磁盘唯一替换一致；新产物可预览；刷新/服务重启后仍为 3 轮、12 模型/9 工具，无新增请求；第三轮不重复显示第二轮 diff；390px 宽度页面不溢出，可收起侧栏；JavaScript 异常为 0。
- 开发中另外有 12 次真实请求，保留为 pre-fix 开发证据；本轮升级合计 **24 次真实模型请求**，费用未知，不能把开发版轨迹混成最终源码轨迹。真实网页曾发现历史 diff 重复展示，修正为持久化 turn_start、仅提取本轮消息，并加回归；首次全量中的测试读取遗漏 UTF-8 已修正。一次并行开发使恢复测试按预期拒绝了变化的源码，随后冻结源码完整重跑，本条最终结果来自冻结后的运行。
- 已确认日常 8765 服务没有活动/排队轮次后才更新；原 **17 轮用户记录**及会话/工作区索引前后一致，不删除、不迁移旧检查点，不为确认新版再花 API。源码更新前的未完成检查点仍遵循“版本变化拒绝自动恢复”。
- 对本轮证据、源码/前端/测试/文档执行了两套项目 Key 的精确字节扫描，无命中；仅排除运行锁文件，不复制私有配置。Monid 官方说明与 Codex MCP 文档快照保存在证据目录，未安装/调用 Monid。

证据集中在 `runs/verification/tools-20261025-203318/`：`manifest.json`（总入口）、`junit.xml`、`pytest.log`、`source-final-before.json` / `source-final-after.json`、`browser-final.json`、`diff-desktop-final.png`、`desktop-final.png`、`mobile-final.png`、`live-chat-final/`。`live-chat/` 与带 first/pre-boundary-fix 的日志只属开发过程。旧版 330 测试及更早真实会话仍在下文历史，不代表本轮验证。

### 用户操作点

完成开发者验证后，打开本机 8765 网页，新对话用自己的无敏感文件试两轮：第一轮生成摘要；第二轮要求“先实际读取上轮产物、只修改一句、另存新版”。检查工具三步、diff 和旧文件；自己换一个条件复验。下一段由真实不便触发，不自动接 Monid 或开放 Shell。

## 2026-10-25 前一版：持续会话 + 自主工作区（历史证据）

**当前入口：`python -m agentharness web`，本机 `http://127.0.0.1:8765`。当前交付：聊天式工作台；不是全项目最终验收。**

### 开发前约定的输入、预期与失败标准

- 输入：普通自然语言；用户显式绑定的文件夹；同一会话的后续消息。
- 预期：连续三轮能沿用前文；刷新和重启后历史仍在；无新消息不调用模型；新轮独立预算、恢复同轮保持累计；模型自行找文件并引用实际行号；工作区原文件只读。
- 失败标准：必须每次上传/强制生成报告；刷新触发重复任务；恢复清零；半截工具参数被执行；工作区越界/凭据可读；文件变更后只复述旧缓存；把执行完成冒充语义正确。
- 换条件：修改已读文件的口令与阶段，再要求重新读取；取消一轮后继续发新消息；官方与中转之间切换后再问旧会话事实。

### 已落地模块及其职责

| 层 | 当前文件 | 真实作用 | 不负责什么 |
|---|---|---|---|
| 聊天前端 | `frontend/src/main.tsx`、`style.css`，构建到 `src/agentharness/web_assets/chat/` | React/TS/Vite；侧栏工作区与会话、中文消息、Markdown、工具卡、模型选择、停止/恢复、文件/产物预览、排队状态 | 不保存/读取 Key，不执行工具，不自行决定任务完成 |
| 本机传输 | `chat_web.py` | FastAPI HTTP；SSE 批量快照展示模型流式文字；同源 Cookie、Host/Origin/本机请求边界 | 断线不等于取消；GET/重连不启动模型请求；非公网服务 |
| 会话与队列 | `sessions.py` → ChatManager/SessionStore | SQLite workspace/session/turn 与消息；请求 ID 去重；全局一个执行 worker；后续消息成为下一轮 | 不替代 Runtime 的阶段恢复；不跨会话拼接上下文 |
| 核心循环 | `runtime.py`、`dispatcher.py` | 保留自研循环、预算、有限重试、取消、完整工具批次配对与检查点；新增聊天任务接入 | 不采用完整 Agent SDK，不自动重放已执行工具 |
| 工作区能力 | `workspace.py` | 显式根目录；glob 文件发现、内容搜索、分页读取；只记录实际读/搜索过的文件哈希；恢复前核对 | 不全盘快照，不修改原工作区，不执行命令 |
| 文件边界 | `workspace.py`、`policy.py`、`tools.py` | 排除隐藏/凭据、链接、依赖/构建目录；`.agentharnessignore`；数量、深度、时间、UTF-8/大小边界 | 这是应用层文件能力边界，不是 OS 沙箱；Docker 仍未跑 |
| 长对话上下文 | `context.py` → ConversationContext | 最近对话优先；旧完整轮次按稳定哈希归档；可读回原文；新轮复制并核验上一轮归档引用 | 不做模型语义摘要、不保证无限上下文，不是 Mem0/向量 RAG |
| 流式协议 | `provider.py` | 真实原生 stream；展示文本 delta；工具名称/参数按片段拼接完后才交 Runtime 校验执行 | 半截/截断响应不执行；不把流式展示等同于工具已成功 |
| 持久恢复 | `sessions.py` + `persistence.py` + Runtime | SQLite 是会话索引；checkpoint 才是本轮恢复权威；重启核对最终 summary 或标 INTERRUPTED，等待显式恢复 | 不因遗留 RUNNING 自动重发未知状态请求；源码变更不暗中迁移 |
| 老工作台 | `web.py` + 旧 `web_assets/` | `web --legacy --port 8767` 保留原上传/固定演示/补充要求流程与历史证据 | 不把旧固定任务伪装成新的多轮会话 |

运行数据在 `runs/chat/sessions.sqlite3` 与 `runs/chat/turns/<turn-id>/`；SQLite 和原始消息均为本机明文材料，不应当作加密保险箱。旧轮次 outputs 可从各自产物卡预览，但新轮工具的 outputs 只指向新轮，不自动获得上轮写权限。

### 一个本轮要理解的关键决定：Session 不等于一次 Runtime

用户连续聊天需要长期 Session；每条新要求是 Turn，由现有 Runtime 独立执行。

- 新消息：新 Turn、新预算，携带已保存且工具配对完整的历史。取消/失败的残缺结果会补上明确的“没有可确认结果”标记，不编造成功，也不默认补做取消任务。
- 恢复：同一 Turn、同一个检查点、同一模型配置，累计已用次数不清零。
- 示例：真实会话第一轮 3 次模型/4 次工具，第二轮只问前文、用了 1 次模型/0 工具。服务重启后页面累计仍为 4/4；切到中转的新一轮用了 1/0，累计变 5/4，而不是恢复成 0。
- API“看到历史”不等于“记住世界的当前状态”。第四轮修改源文件后重新读取，口令从“青竹七号”变为“青竹八号”，而历史依然保留之前读到的值。

### 真实验证结果与证据归属

本轮证据目录：`runs/verification/chat-final-20261025-190655/`；总索引 `manifest.json`。源码在全量测试前后核对，实际哈希与每次真实运行各自 config 中记录的哈希对应。

| 验证 | 实际结果 | 原始证据 |
|---|---|---|
| 最终全量离线回归 | **330 passed，0 失败/错误/跳过，172.68 秒**；原 298 + 新增 32 | `pytest.log`、`junit.xml`、`source-before.json` / `source-after.json` |
| 工作区基础能力 | Unicode 文件、私密/隐藏/ignore、越界、Windows junction、只读、新建不覆盖、有界 glob、二进制解码、已读文件变化 | `tests/test_chat.py`，均为离线程序验证 |
| 多轮与恢复 | 历史不重复累加；空闲不调用；同轮恢复累计/新轮独立；暂停阻塞同会话后续；取消后可继续；跨轮归档可读；服务崩溃后回填终态 | `tests/test_chat.py` |
| 真实进程强退（非模型） | 强制 kill 子进程，检查 SQLite 遗留 RUNNING + model_inflight 检查点；重启不请求模型；显式恢复后累计 2 次，保守预留中断调用预算 | `test_real_process_death_session_requires_explicit_resume`；协议替身，不冒充 Live |
| 真实模型多轮网页 | 最终源码会话 `83887c9e084840fda8454966831d6aa3`，7 轮，**11 模型请求 / 6 工具**；含 1 次主动取消，官方 deepseek-flash 与中转 gpt-6.1-sol 都实际流式调用 | `browser-final.json`；`runs/chat/turns/` 对应每轮原始记录 |
| 文件变更复测 | 第四轮重新 read_file，实际回答“青竹七号 → 青竹八号”，阶段也正确更新；2 模型/1 工具 | `browser-after-file-change.json` |
| 真实取消/继续 | 第五轮 CANCELLED：1 模型/0 工具，无取消报告产物；第六轮正常回复旧标记：1/0 | `browser-cancelled.json` / `browser-final.json` |
| 产物/引用预览 | 第七轮只新建 verification-note.md，2 模型/1 工具；引用预览与产物预览均能读取实际内容 | `chat-desktop.png`、`chat-artifact-preview.png` |
| 刷新/重启/SSE | 重启后仍 2 轮/4 次调用；后续切换供应商保留会话；两次 SSE 重连前后均 7 轮/11 次调用，无重复执行 | `browser-before-restart.json`、`browser-after-restart-before-message.json`、`browser-sse-reconnect.json` |
| 页面基础 QA | 390px 无水平溢出，侧栏可展开；无 JavaScript 异常 | `chat-mobile.png`、`browser-ui-checks.json` |
| 安装/产物/凭据 | 前端 TypeScript 检查与生产构建通过；pip check 无损坏依赖；对配置中的两套真实 Key 做精确扫描，结果见索引，不输出密钥 | `build.log`、`dependency-check.txt`、`secret-scan.json` |

开发中前一修订另用了 4 次真实请求，单独记录在 manifest；最终版本 11 次，本次合计 15 次。费用未知；取消调用的远端用量未知，不能写成零费用。以上是固定材料开发者验证，不是用户已经验收，也不是业务准确率。

### 实际遇到的问题及处理

1. 首版网页预览误用了输入目录作为 outputs，触发原有“不允许读写根重叠”；修正为独立只读预览能力，不删除原校验。
2. 预览页数大于工具 Schema 上限 80，实测返回参数错误；统一为 80 行并保留下一页。
3. 事件流与 HTTP 快照可能乱序覆盖状态：快照增加 revision，前端只接受同会话较新版本；页面重启则重新建立本机会话，不重发模型任务。
4. Windows 前端构建的 esbuild 临时目录出现拒绝访问；将本进程 TEMP/TMP 指向项目 tmp/build-temp 后构建通过，未改系统环境。
5. 长对话归档从“每轮重新归档整个扩张历史”改为旧完整轮次的稳定哈希归档，避免无意义重复；跨轮引用另有测试。

### 参考了什么，实际用了什么

- **真正引入的组件**：React/TypeScript/Vite、react-markdown、lucide-react、FastAPI/Uvicorn、Python SQLite，模型仍用原 OpenAI Python SDK。没有引入 OpenCode/Codex/Pi/mini-swe-agent 的完整运行库。
- **Codex**：用户指定的工作台布局目标，以及会话/轮次/事件分层的设计参考；没有复刻其全部 UI、产品功能或兼容其 app-server 协议。
- **OpenCode**：参考客户端与服务端分离、工作区文件工具的思路；本项目仍用 Python Runtime，传输选 HTTP/SSE，而非直接移植其服务。
- **Pi**：参考 follow-up 等当前任务结束后再执行的消息队列；本段实现的是后续轮次排队，不假装拥有 Pi 完整 steering/扩展系统。
- **mini-swe-agent**：原有小型可检查循环的参考仍保留；没有用成熟 SDK 取代自研循环。
- 资料入口（2026-10-25 回读）：[OpenCode Server](https://opencode.ai/docs/server/)、[Pi Agent README](https://github.com/earendil-works/pi/blob/main/packages/agent/README.md)。其他项目的长期候选位置见后文，不因列出名字就算已经集成。

### 现在停止在哪里，下一步由什么触发

**停在用户真实操作点**。建议你选自己的无敏感项目目录，实际连续聊三轮、自己改一个事实再让模型重读，指出一个“不舒服或不符合预期”的具体现象。下一段优先修真实使用反馈，而不是立刻上长期记忆、复杂 Dashboard、LangGraph、自动自我改进或 Docker。

当前明确不做：工作区原地改写、任意 Shell/运行代码、公网/多用户、无限上下文保证、长期记忆/RAG、自我训练、整个 S4 策略对比。未决写入冲突不强行重试；需要用户检查或新轮处理。CLI 与旧固定任务检查器仍保留；普通聊天的执行完成不代替语义验收。

## 2026-10-25 S4 第一段历史：上传式轻量本地网页（保留证据，当前入口见上文）

- 输入：内置 a/b/audit 或用户在浏览器主动选择的 Markdown 副本；自然语言要求；供应商 profile。
- 预期：只监听 127.0.0.1；后台运行独立于浏览器；刷新能补读事件；取消不再启动新动作；恢复保持原预算；补充要求在下一轮模型请求前进入持久消息；上传文件不覆盖原文档。
- 失败标准：刷新取消任务、重复提交任务、恢复清零、页面获得 API Key、任意读取宿主路径、把 HTML/工具内容作为脚本执行，或用通用结构检查冒充语义正确。
- 技术取舍：本地 stdlib HTTP + 静态 HTML/CSS/JS + 带游标轮询；不部署云端、不加前端构建链/数据库；不为网页引入完整 Agent SDK。参考现有 OpenCode 的 UI/Runtime 分层，使用 Python/MDN 官方 HTTP 文档核对边界。
- **交付状态**：页面可用，服务已在本机启动；开发者验证完成，停用户操作点。S3 证据仍保留原源码归属，不把旧结果充当新版本证据。

### 实际模块与取舍

- `web.py`：只监听 127.0.0.1 的 HTTP 服务、同源会话与 Host 校验、单活动后台任务、请求 ID 去重、受限文本上传、历史/事件游标/产物/取消/恢复/补充要求接口。请求结束不结束 worker；持久任务沿用原 Runtime 与 RunLease。
- `web_assets/index.html / style.css / app.js`：无构建链、无 CDN 的中文页面；内容只用 textContent 展示，不执行 Markdown 中的 HTML；浏览器仅保存所选任务 ID，不保存 Key。
- `document.py / tasks.py`：新增通用文档任务，读用户主动上传的文本副本；独立检查只保证结构/输入/有效行号，不虚构通用语义裁判。
- `control.py / runtime.py`：显式用户补充要求持久排队，完整工具批次结束后、下一模型请求前纳入原始消息并记 applied ID；恢复不重复注入，不回滚已完成副作用。若最终答复已经返回，补充要求可能未生效，界面如实标排队，完成后须新建任务。
- `persistence.py`：新增本进程短 IO 互斥。首轮网页回归实际发现 Windows 在读取 checkpoint 时阻止 os.replace（WinError 5），使运行 FAILED；通过异常轨迹定位后，互斥读取/替换，不加付费重试。原进程级写锁继续保留。
- `scripts/start-web.ps1`：使用原 D 盘 .venv 启动，CLI 新增 `web --port`；未加生产依赖。浏览器验收临时用 playwright-core，放在 tmp/browser-tools，复用现有 Chrome，无额外下载浏览器。

### 实际验证与证据

| 验证 | 实际结果 | 证据 |
|---|---|---|
| 最终离线全回归 | **298 passed，0 失败/错误/跳过，138.22 秒**；其中网页/补充要求 19 项，均为模型协议替身 | runs/verification/s4-web-final-20261025-141750/pytest.log、junit.xml |
| 当前源码真实网页文档 | 主动选择测试文本；1 模型/1 工具后暂停；刷新；排队新标记；恢复后 **COMPLETED / 检查 PASS**，累计 4 模型 / 4 工具 / 恢复 1 次；WEB-FINAL-25 写入产物 | runs/web/ecf4e5e315c547f39f17ca4edc351796/ |
| 前一修订真实网页文档 | 更换文档后同样完成暂停、刷新、补充、恢复；4 模型 / 4 工具，保留其版本 | runs/web/1ff90ba191974e048f14b0d395b587e9/ |
| 前一修订演示 B | 完整报告与事实/精确引用检查 PASS，4 模型 / 7 工具 | runs/web/02f53e2f16ca48e6bf08a6d687ccc645/ |
| 前一修订运行中刷新与取消 | 演示 A：刷新前后 active 均 true；点击取消后 CANCELLED，1 模型 / 0 工具；确认取消后没有新动作 | runs/web/f88e88122f654565801629e19e5d0944/ |

协议参考：[Python http.server 官方说明](https://docs.python.org/3/library/http.server.html)、[MDN 同源策略](https://developer.mozilla.org/en-US/docs/Web/Security/Same-origin_policy)。本地开发用途，不用于公网生产服务。

总证据：[s4-web-delivery-20261025/manifest.json](../runs/s4-web-delivery-20261025/manifest.json)。最终测试源码哈希与当前源码、最后一次真实运行一致；前修订如实分开。网页所有试运行累计 **13 次真实请求，费用未知**。另一次自动化脚本首次尝试取消时没有等前端保存新任务 ID，读到 null 并超时；任务本身完成，保留为演示 B 的真实成功运行。随后改用 POST 返回 ID 同步，再做刷新/取消验证，没有隐藏多出来的调用。

浏览器证据在最终验证目录：完成页/390px 手机页截图、browser-results.json；最终 JavaScript 异常为空、390px 无横向溢出。服务重启会轮换 HttpOnly 会话 Cookie，旧页面收到 403，重新打开首页后恢复，不读取旧会话凭据。API Key 未修改、未放入浏览器；选定证据/源码/文档用项目两套真实 Key 精确扫描未命中。

### 用户检查点：先选自己的文档再判断

打开 `http://127.0.0.1:8765`，按 README 顶部步骤主动选择 `测试项目.md`，用自然语言提出要求。先设工具暂停点 1，预期暂停后刷新仍是同任务；补一句要求，再恢复，核对累计次数和实际报告。不要求模型复现与开发者演示完全相同的调用数。

本轮只理解一个决定：**为什么关闭网页不等于取消任务？** HTTP 请求只提交/观察任务，worker 生命周期在服务端；刷新只是重新按游标读事件，只有“取消”才发控制信号。关闭后台服务则不同，进程不在就不能继续执行，需要检查点恢复。

范围明确停在 S4 第一段：尚未完成全项目的固定任务策略对比和最终用户验收；不宣称 S4 全部交付，不做公网部署、Docker、宿主 Shell、数据库、LangGraph 或长期记忆服务。

## 1. 项目现在是什么

这是一个面向受控文件任务的 Python Agent Harness：真正调用用户配置的模型，自己管理循环、工具、预算、取消、上下文和恢复，再由独立程序检查产物。不是完整 SDK 的套壳，不是已经有真实用户的产品，也不是自动训练模型的平台。

**最新范围**：持续会话与自主只读工作区已实现，默认 web 为 React/FastAPI 聊天工作台；旧上传工作台移至 --legacy。Docker 暂缓，不启用宿主命令。状态与证据以顶部当前升级节为准。

**当前验证状态：持续会话工作台开发者验证完成，用户实际操作待做。** 最新离线 330 passed；真实多轮与双供应商见顶部。旧 298 / 279 测试与历史任务保留各自源码归属，不混算为当前验证。完整 S4 策略对比尚未完成。

## 2. 原运行核心模块与调用链（当前会话层见顶部）

```text
本地网页 HTTP / CLI demo/run/resume
  → 任务定义 + 用户额外约束 + API profile
  → Runtime（状态、累计预算、恢复阶段）
  → ContextManager（发给模型的上下文）
  → Provider（真实模型 SDK）
  → Dispatcher → FileTools / read_context
  → 原始消息 + 原子检查点 + 事件轨迹
  → 下一轮 / 暂停 / 等待用户 / 停止
  → 独立 checker 验收实际文件
```

| 模块 | 源码入口 | 已有行为 | 明确边界 |
|---|---|---|---|
| 命令入口 | src/agentharness/cli.py | demo、run、cancel、check、resume、status、web；工具边界暂停 | 网页复用核心；status 的历史 RUNNING 不等于进程存活 |
| 任务与验收 | tasks.py、checker.py、reconcile.py、document.py | inventory / release-audit 的事实与引用检查；document 的结构/来源行号/输入哈希检查 | document 不做语义正确性判断；不是通用主观质量评分 |
| 网页入口 | web.py、web_assets/ | 本地后台任务、上传副本、事件补读、报告预览、取消/恢复/排队补充要求 | 单用户回环地址；不读任意宿主路径，不是通用多轮聊天 |
| 模型适配 | provider.py、config.py | 成熟 OpenAI Python SDK；relay/deepseek 明确配置切换；原生 tool_call_id 配对 | 未训练/微调模型；恢复不暗换模型、站点或 Key |
| 自研运行核心 | runtime.py | 模型循环、调用/输出/时间预算、有限瞬时重试、错误状态、取消、独立终态核对 | 不以模型说完成代替验收；恢复延续累计预算；停机等待不计活动时长，未决模型请求保守预留输出和请求超时时长 |
| 文件工具边界 | tools.py、policy.py、dispatcher.py | 列目录、分页读、搜索、新建文件；显式根目录、参数和链接检查 | inputs 只读，outputs 不覆盖已有文件；不是任意 Shell 或操作系统级文件沙箱 |
| 取消与暂停 | control.py | 协作式取消；工具结果持久化后可由本地用户暂停 | 取消是停止，不是自动恢复；暂停和等待用户是不同状态 |
| 上下文工程 | context.py | 完整历史与模型输入分开；大工具结果按哈希转存；read_context 分页读回；阈值触发旧完整轮次归档；分页进度/原文尾部/已创建产物台账；有界小型原文片段缓存；原系统/用户约束原文保留 | 确定性工具进度摘要，不是 LLM 语义总结；摘要不编造被省略事实，原始内容可读回；tokens 为字符估算 |
| 恢复存储 | persistence.py、runtime.py | flush/fsync + 原子替换 checkpoint；OS 文件锁单写者；按阶段恢复；输入/源码/产物变化校验 | 进程退出恢复，不承诺断电/硬件故障下的全事务；旧 S1/S2 日志不自动迁移 |
| 未决写入核对 | runtime.py → reconcile_pending | 对照新建文件意图的路径、字节数和 SHA256；已生效则补回结果，不第二次写；目标缺失须用户显式授权重试 | 部分写入、冲突、无法确认均 WAITING_USER，不覆盖；不承诺通用 exactly-once |
| 隔离命令后端 | sandbox.py | 代码保留，可选容器、禁网、无宿主挂载、资源限制 | 用户已暂缓，当前不运行；S3 不支持其恢复，也不回退宿主命令 |
| 工程与证据 | tests/、runs/ | 协议替身、故障注入、真实子进程死亡、真实模型运行分别归档 | 单测数量不是模型准确率，固定案例不是商业或真实用户成效 |

## 3. 已经参考了什么，落地到了哪里

**“参考设计”不等于“已经安装依赖”，更不等于照搬完整工程。** 项目生产依赖仍只有已锁定的模型 SDK 与 jsonschema；循环、检查点、上下文组装和独立验收由本仓库实现。以下原始研究固定版本沿用 2026-10-22 的记录；2026-10-24 重读 Deep Agents / OpenHands 相关原始文件，确认机制后自主实现。

| 开源来源（固定版本） | 参考机制 | 当前落地 | 没有采用 |
|---|---|---|---|
| [DeepSeek Harness](https://github.com/deepseek-ai/deepseek-harness/tree/687f282e8625c6b8d11ff58211a90524be2e4317) | 组装上下文；持久会话与实时通知分开 | runtime 的消息/检查点与 events/回调分层 | 一切皆插件、完整核心替换 |
| [Pi](https://github.com/earendil-works/pi/tree/58c0b02ce552adab76014e7ed712ab7981359aa8) | 模型适配与循环分开、批次工具结果配对、截断不执行 | provider / Runtime / Dispatcher；配对与截断回归测试 | 整套会话/扩展框架 |
| [mini-swe-agent](https://github.com/SWE-agent/mini-swe-agent/tree/04d809ceab9df28f9adaed044884180159172930) | 小而可读的循环、预算、终止轨迹 | Runtime 顺序循环与预算；沙箱作为执行后端而非核心 | 不受控 Shell、现成 Agent 直接代跑 |
| [Deep Agents summarization](https://github.com/langchain-ai/deepagents/blob/0324ff31d18171fceddbd3084ff388b7a964c51b/libs/deepagents/deepagents/middleware/summarization.py) | 阈值压缩、历史转存与后续回读 | S3 ContextManager：旧完整轮次转存、只传进度摘要、可分页取原文 | 不引入 LangChain/LangGraph；不用额外 LLM 自动概括事实，减少成本与摘要漂移 |
| [OpenHands SDK](https://github.com/OpenHands/software-agent-sdk/blob/130477a5fed8d020a4a78cd335b715d2365018b1/openhands-sdk/openhands/sdk/conversation/impl/local_conversation.py) | 工作区、事件/状态、会话生命周期、状态互斥 | S2 边界设计；S3 检查点/事件分离与单写者租约 | 不直接使用它的完整 Conversation/Agent；不照搬服务化架构 |
| [OpenCode](https://github.com/anomalyco/opencode/tree/c93aaae37157d785f76a8e9a9243a6560e286468) | Runtime / Session API / UI 分层 | S4 第一段落地本地 HTTP / 后台 worker / 网页分层、游标事件补读；CLI Runtime 不依赖 UI | 未引入其完整服务架构 |

Docker CLI/Engine 和供应商 SDK 属于成熟基础组件复用；本轮没有下载镜像、修服务或增加 SDK。上表是机制参考与自主实现，不把未引用/未复用的源码称为本人的代码贡献。

## 4. 完整项目计划与其他候选技术

| 阶段 | 目标 | 状态/下一步 | 可参考但不必安装 |
|---|---|---|---|
| S1 真实闭环 | 文件任务 → 模型工具 → 两份报告 → 独立核对 | 已有真实闭环；历史证据见后文 | Pi、mini-swe-agent、DeepSeek Harness |
| S2 执行可控 | 参数/路径校验、预算、错误/取消、最小隔离 | 文件控制已做；Docker 真实验收延期，不写成通过 | OpenHands / Docker；不扩建内部权限体系 |
| S3 长任务恢复 | 长输出转存、缩减上下文、检查点、恢复、未决操作核对 | 已实现，开发者验证 PASS；停在用户检查点，等待用户实际操作 | Deep Agents、OpenHands；OpenViking 仅供分层上下文思路参考 |
| S4 工作台与交付 | 本地轻网页、事件重连、取消/恢复、用户补充要求、策略对比 | 第一段网页已实现，开发者验证 PASS；用户操作与整体策略对比待完成 | OpenCode；可选 Langfuse 观测/评测，不代替核心和 checker |
| 完整交付后的扩展 | 跨任务记忆、知识库、自我改进实验 | 不属于当前必交付范围，需要真实需求再选 | Mem0、OpenViking、Harness²、DREAM-RSI |

### 其他项目的准确位置（2026-10-24 核对官方仓库）

| 候选 / 阅读版本 | 具体技术与可能用途 | 接入条件 / 暂不做的理由 |
|---|---|---|
| [Langfuse](https://github.com/langfuse/langfuse/tree/e139e39b9ee56475c1a6df2d8ca58a3eaffc69b1) | tracing、datasets、实验和代码/人工/模型评测；S3/S4 可将现有运行与 checker 结果映射过去 | 本地文件证据先可用；不为 Dashboard 引入一套服务；不为云端观测上传私密材料。README 的 MIT 标识不代表无需检查子目录授权 |
| [OpenViking](https://github.com/volcengine/OpenViking/tree/4ab22a4923452362b60aef2826c2083ce36168d2) | 上下文虚拟文件系统、L0 摘要/L1 概览/L2 全文；知识、记忆、技能统一管理 | 大量知识/技能检索才考虑完整组件；当前只有 hash 归档与分页，不声称实现了 OpenViking。当前仓库为 AGPLv3，接入/复用前单独核对授权，不直接复制代码 |
| [Mem0](https://github.com/mem0ai/mem0/tree/2c81af3bbe27d9bccb09c772d583df9e9be72ee5) | 跨对话长期事实/偏好记忆 | 有跨任务个性化需求再接；不能替代执行检查点或未决写入核对 |
| [Harness²](https://github.com/google-research/harness2/tree/1cfe254e8d25b15f37048c3730134686abe60335) | Propose–Probe–Compose；比较 Prompt、工具指导等 harness 修改，积累经验 | 先人工提出一项改动、固定任务预算比较；其任务内无标准答案的探测反馈不等于独立验收通过。自动改进不在本轮 |
| [DREAM-RSI](https://github.com/google-research/dream-rsi/tree/8ec35bd2538220517ce1bfca4282db21b8c518db) | 在线探索轨迹 → 离线 replay worlds → 改进预算分配策略；保持任务/Agent/评测固定 | 必须先有可靠评测和多轮轨迹；不是现在给项目加一个包就能自我进化 |

LangChain / LangGraph：当前没有安装，也不是 S3 的先决条件。将来如果要做流程编排比较，应作为外层可替换实验，并保持本仓库核心逻辑可定位；不为了关键词重写已可验证的循环。

## 5. 我们怎样轻量协作

1. 每段开工先写“输入 / 想看到什么 / 什么算失败”，不把 AI 临时展示当需求。
2. 出现问题先给现象、阶段和轨迹证据，再给修法；用户不必先猜中技术原因。
3. 每阶段只挑一个关键决定，用当前源码与一次运行解释；用户自己的复述/理解不由 AI 代签。
4. 改完至少换一次资料或发生时机；不靠同一个案例反复跑到成功。
5. “先不要做”是有效需求：当前不做 Docker 排障、复杂安全平台、长期记忆和自动自改进；网页仅做已授权轻量范围。

**本轮只理解一个决定：为什么保存聊天记录还不够？** 写文件已生效但“成功结果”尚未保存时，聊天记录可能只剩一个未完成的 tool_call；重放会重复操作，不重放又不知道是否完成。因此先记 intent，再核对实际文件的内容哈希，确认一致后补回 tool result。若不一致就停在 WAITING_USER，而不是让模型猜。源码定位：runtime.py 的 checkpoint / reconcile_pending / dispatch_pending。

## 6. S3 历史版本验收与用户检查点（保留原证据）

### 运行前预期（先于测试写入）
- 输入：a/b 两套任务；长结果与早期限制；读前/读后/写前/写生效但结果未落盘/写结果落盘后结束测试子进程。
- 预期：原输入不变、原约束原文保留、工具配对合法；写成功不重写；未知副作用 WAITING_USER；恢复累计预算不清零；不调用 Docker。
- 失败标准：约束被压掉、事实摘要凭空生成、恢复重复写入、未知用量补零、无预算重启、原始日志丢失、测试替身冒充真实模型。
- 变更条件：不只跑 a，额外用 b；不只完成后重启，覆盖多个执行中断点。

### 实际结果

**最终版本：279 项离线测试通过；两次当前源码真实模型任务通过。用户验证仍待完成。** 以下先保留实际失败与定位过程，再给最终证据，避免只展示成功案例。

- 第一轮完整离线回归 274 passed；加入实际模型上下文快照后 275 passed。随后只针对回读与压缩补充实现/测试，旧数量不充当最终版本验收。
- 真实官方 a：压缩 + 暂停恢复 PASS，6 次请求/8 个工具/11.390 秒/恢复 1 次；完整历史基线 PASS，6 次请求/8 个工具/11.688 秒。同一输入/模型/预算，仅各一次，不作统计提升结论。证据 runs/s3-live-20261024-021208/。两者属于共同的前一代码修订，记录各自源码哈希，不抹平后续修订差异。
- 换 b 并添加长材料后：实际发生 6 次 read_context、9 次压缩，报告独立检查 PASS，但第 12 次模型请求后仍没返回指定标记，整体 LIMITED/step_budget。失败原件保留于 runs/s3-long-live-20261024-021609/，不改为成功。
- 现象/证据：前三次 read_context 分别读 offset 0/4000/8000；随后报告已写出，却又读历史归档、重读原材料并从 offset 0 重来。压缩台账只记了工具名和成功状态，未保留归档分页进度与末页的原文摘录，导致重要细节被挤出后反复读取。
- 第一次修复（已实施）：在确定性检查点中保留分页 ref/offset/next_offset 与有上限的原文末尾摘录，并保留已创建产物路径；仍不让模型凭空总结事实，不加大原 12 次请求预算。修复后先复验原案例，再换材料长度和标记验证，不隐藏首轮失败。
- 第一次修复后原 40 条 notes 条件通过：8 次模型 / 11 工具，原始标记正确。随后换成 28 条 notes 与新标记，仍在 12 次请求后 LIMITED，报告未生成。第二次失败保留 runs/s3-long-live-20261024-022148/，不把原案例通过当作泛化成功。
- 第二次定位：新标记和分页 EOF 已确实保留在最后发送的 context（可查 request_contexts/0012.json），因此不是标记再丢失。真正缺口是 README/组件/问题三份小资料被交替挤出最近两轮，台账只记“读过”，没有保留实际记录；模型不断重读三份材料却没同时形成完整事实集。第二次修复（已实施）在固定总字符限额内缓存已读的小型原始数据：每片段至多 2000 JSON 字符，总计至多 8000 字符 / 8 个片段；同时保留至多 500 字符的分页原文尾部。它保存逐字来源而不是编写答案；大材料仍走归档和分页。


### 最终版本的工程验证与真实调用

| 验证 | 输入 / 条件 | 实际结果 | 证据目录 |
|---|---|---|---|
| 最终离线回归 | 正常/错误/预算/取消；a/b 在读前、读后、写前、写已生效、写结果已存等阶段退出测试进程；输入/源码/产物变更拒绝恢复 | **279 passed，0 失败/错误/跳过，99.01 秒** | runs/verification/s3-release-20261024-121904/ |
| 当前源码真实任务 A | 官方 deepseek-flash；b 副本加 40 条长 notes，标记 ORCHARD-73；第 3 个工具结果后暂停，再由新进程恢复 | **COMPLETED，独立检查 PASS**；7 次模型 / 12 次工具 / 活动 11.358 秒；恢复 1 次；压缩 4 次，read_context 3 次 | runs/s3-long-live-20261024-022517/long-result/ |
| 换条件真实任务 B | 同模型、同源码、原 12 次模型预算；28 条 notes、新标记 ORCHARD-94 | **COMPLETED，独立检查 PASS**；5 次模型 / 9 次工具 / 活动 9.468 秒；压缩 2 次，read_context 2 次 | runs/s3-long-live-20261024-022640/long-result/ |

两次最终真实任务均核验原输入未变、原始约束逐次保留、指定标记正确、归档分页读回及请求上下文哈希。最终离线测试与这两次 Live 的生产源码哈希一致。离线测试使用协议替身，子进程用 `os._exit(73)` 验证真正的进程退出恢复；这不等于真实模型调用。真实模型证据仅来自上面单独记录的 Live。

本轮累计 **56 次真实模型请求**（包括失败与前版本），两次预算耗尽失败原件保留；费用未知（null），不报成零。前版本的压缩/完整历史各一次对比仍保留，但不能据此宣称当前版本省钱、提速或统计准确率提升。

总证据入口：[runs/s3-delivery-20261024/manifest.json](../runs/s3-delivery-20261024/manifest.json)。其中记录版本归属、最终测试、各次真实运行、输入/请求哈希、失败原件与边界。最终离线原始日志为 `pytest.log`、`junit.xml`；报告在上述真实任务的 `artifacts/report.md` 与 JSON 产物中。所选 S3 证据已用项目授权的两套 Key 精确扫描，未发现 Key 原文；私密配置未修改。

### 用一次实际轨迹理解恢复

查看 `runs/s3-long-live-20261024-022517/long-result/events.jsonl`：

1. seq 22：工具结果已持久化，运行进入 PAUSED。
2. seq 23：新进程恢复，上一阶段是 model_received，仍有同批次工具未完成。
3. seq 26：继续原批次的 read_file，而不是把整个任务重新交给模型。
4. seq 70 / 74：分别开始 JSON / Markdown 写入，seq 71 / 75 保存对应工具结果；seq 83：模型结束且独立检查通过，COMPLETED。

另一个关键窗口“文件已写完、成功结果尚未存”由故障注入测试覆盖，而不是假称这次 Live 恰好发生了崩溃。此时 `runtime.py` 的 `reconcile_pending` 核对意图与实际文件哈希：一致就补回工具结果，不再写；不确定就 WAITING_USER。

### 现在交给用户的一个小实验（到此停止开发）

先看 [README.md 的 S3 命令](../README.md#s3-文件模式暂停状态与恢复)，再实际执行。它会产生真实 API 调用，不需要 Docker 或重新填写已保存 Key。

- **输入**：demo a，中文 Markdown 约束，3 个工具结果后暂停；始终使用同一个 `$run` 目录。
- **希望看到**：第一次命令 PAUSED（预期退出码 3，不是测试失败）；status 不调用模型，显示检查点和累计数；resume 在原状态上继续；最后独立 check 为 PASS。
- **没做好就算失败**：暂停被报成完成、产物消失、已完成写入被重做、恢复预算从零开始、原输入被修改，或模型说完成但 check 不通过。status 中旧 RUNNING 本身不是进程存活证明。
- **换个条件**：下次新建 `$run`，把 a 改 b，或把暂停工具数从 3 改 2；不要覆盖旧运行。观察相同机制是否仍成立，不要求随机模型严格复现相同调用数。
- **本轮只回答一个理解问题**：如果聊天记录显示“准备写文件”，你还需要核对什么，才能决定恢复后该不该再写一次？先用自己的话说，不用背术语。

当前交付为 **S3 文件模式开发者验证完成 / 用户验证待做**。Docker 真实隔离验收延期，未进入 S4；没有新增长期记忆、RAG、自动自改进、LangGraph 或观测服务依赖。

---

# 历史决策与验收（只作追溯，前文为当前版）

更新：2026-10-23。当前范围：用户授权的 S2 最小执行隔离边界、双 API profile 与请求有限重试。用户配置后，两套 Key 已通过真实调用：官方 inventory a 完整工具任务 PASS，中转短 completion PASS；官方进阶 audit 因一处项目来源引用错配 FAIL。最新分层检查：C 盘已余约 24.62 GiB，普通 PowerShell 的 WSL 查询成功，但 Docker Engine/Desktop 状态查询超时，疑似后台卡住；项目 Python 子进程低完整性带来的访问拒绝需另行处理。真实容器验收仍 BLOCKED。上次离线 248 passed，本轮源码未改、未重跑 pytest。整体仍 PARTIAL，未进入 S3/S4。下文均为历史快照，当前状态只以前文第 1–6 节为准。

## 2026-10-24 开工时开发契约（历史：S3 当时进行中）

- Docker 暂缓，不启动、不修复；后端保留但真实容器验收未通过。文件工具只读 inputs、只新建 outputs，凭据不进模型/工具目录，无宿主 Shell。
- 本轮范围：完整历史与模型上下文分离、长结果转存与分页回读、确定性进度摘要、持久检查点、进程退出后恢复、未决文件写入核对。S4/长期记忆/自动自改进不做。
- 输入：现有 a/b 文件任务，加长读结果与早期限制；在读/写开始和结束时结束测试子进程。
- 预期：原约束不丢、调用/结果配对合法；已完成写入不重放；无法确认写入状态时 WAITING_USER，不伪成功；累计预算继续计数。
- 失败标准：压缩后变更用户约束、原始轨迹丢失、工具未配对即发模型、恢复绕过预算、重复写/不核对即重试、测试替身冒充真实模型。
- 变更条件复验：a/b 两套内容、多个中断时机；离线进程故障注入与真实模型结果分别记录。完成后停在用户 S3 检查点。

## 启动上下文
- 已读取工作区入口、全局/本地规则与完整 REQUIREMENTS。
- 当前工具清单没有聊天检索/读取工具；提供的 Codex 深度链接未能读取。以 REQUIREMENTS 为足够启动上下文，不阻塞，也不声称已读取原聊。
- 先查成熟项目和官方模型工具协议，再实现。GitHub API 遇到匿名限流，改用 git 固定 HEAD 和原始源码，没有因限流略过研究。

## S1 实现选择
- Python + 成熟 OpenAI Python SDK 调用 DeepSeek 官方 Chat Completions 接口；模型名配置化，禁止使用开发助手身份。DeepSeek 思考模式显式关闭，避免无必要的思考字段采集；原生 tool_calls 逐一按 ID 回填。
- 自研顺序循环；运行状态、预算与事件清晰分离。SDK 自动重试关闭；失败不假成功。S1 日志可复查但不提供重启恢复。
- 工具只读 inputs、只写 outputs；基础 Schema 与实际路径验证从 S1 起保底，S2 再完善权限/取消/执行隔离。S1 不提供命令工具。
- CLI + 两套离散演示资料；模型分别写 JSON 和 Markdown；独立检查器从实际输入计算预期值，校验事实、行号、引用和输入哈希。绝不由程序代写最终报告。
- 测试使用脚本化协议替身和本地 HTTP 协议夹具，与真实模型验收分开。

## 实施顺序
1. 固定参考来源；模型适配与受控文件工具。
2. 循环/限制/事件/用量；CLI 和独立报告检查器。
3. 两套资料正常链路、失败注入、输入变化检查；归档可复现证据。
4. 有授权 API 凭据则做有界 Live；缺凭据记录 NOT_RUN 并给本地配置步骤。
5. 提供一段轨迹讲解、一个用户小实验，停在 S1，不跨阶段。

## S1 历史验收（升级前快照，当前见末节 S2）

**S1 实现、开发者离线验收及真实模型闭环已完成，停在用户检查点；S2/S3/S4：NOT_STARTED。** 用户本人已经发起 a，b 与输入变化实验由开发助手在获得明确授权后发起。用户亲自观察后两项结果/理解程度仍待反馈，不写成用户已操作或掌握。

- 工程测试：**105 passed，0 failed / 0 skipped（10.77 秒）**。这是测试项数量，不是模型准确率。本机已有真实配置时仍通过测试专用配置隔离，不使用真实 Key 发起工程测试。
- 真实供应商路径：用户指定 Yunsuisui，配置/响应模型名 `gpt-6.1-sol`。不据响应名独立保证实际后端身份。
- 两套不同资料 + 一个只改一行的副本，均真实运行完成，JSON/Markdown 报告独立验收与事后 CLI check 通过。

| 真实运行 | 发起者 | 模型调用 | 工具执行 | 耗时 | 结果 |
|---|---|---|---|---|---|
| a：Beacon Notes | 用户终端 | 4 | 7 | 54.594s | COMPLETED / PASS |
| b：Orchard Queue | 助手读取本机授权配置 | 4 | 7 | 50.328s | COMPLETED / PASS |
| a 变化副本：ISSUE-102 high → critical | 助手读取本机授权配置 | 4 | 7 | 47.609s | COMPLETED / PASS |

- 原始输入、初次 a 报告哈希未变化；变化副本只改 issues.md:4 一行，结构化等级/引用原文和 Markdown 都同步变化。报告由模型调用 write_file 产生，编排程序只改实验输入和检查结果。
- 当前 Key 在本次/原 a 的运行文件中做精确匹配检查，未发现；没有读取 Codex 认证。私密文件只用于授权客户端，未进入模型上下文。
- 现有故障覆盖含越界同轮剩余动作 not_started、参数错误、SDK HTTP 异常、截断不执行、超时/预算停止。仅工程测试覆盖的错误不冒充供应商线上故障评测。
- 用量逐请求保存；本次两个新运行共 8 次模型调用，无自动重试、没有额外探测完成请求。费用未知仍记 null。

证据入口：
- 真实模型与输入变化：`runs/s1-live-20261022-190930-ac3b65/manifest.json`（含历史 a 路径、变更、哈希、用量、本轮代码版本、保密检查）。
- 工程复验：`runs/verification/s1-final-20261022-191032/manifest.json`、pytest.log、junit.xml。
- 每次运行目录保留 config/events/messages/usage/summary、输入快照与报告。历史 a 使用配置扩展之前的源码版本；两个新运行记录的源码哈希与当前交付一致，不抹平版本差异。

### 用户本轮检查（到此停止）
1. 查看 b/report.md，确认它是 Orchard Queue 的 scheduler/dashboard、ISSUE-204/207，不是照抄 a。
2. 对照原 a 与 changed-a 的 report.json/report.md：ISSUE-102 high → critical，完整原文引用同步变化、行号保持 4，旧报告仍在。变化实验已由助手执行，不强制用户再次付费跑。
3. 对结果反馈后修当前阶段或明确继续 S2。当前不自动跨阶段。

### 一段真实轨迹讲解（不再用离线替身冒充 Live）
b 的真实轨迹：第 1 次模型请求列 inputs；第 2 次请求读取 README、components.csv、issues.md 并查看 outputs；第 3 次请求分别 write_file 写 JSON/Markdown；第 4 次返回最终答复。每个工具按调用 ID 回填，下次请求之前上一轮全部配对。模型最后一句并不直接让任务成功；运行核心先独立检查事实、来源行号、两份产物和输入哈希，才能写 COMPLETED。详见 demo-b/events.jsonl 与 messages.json。

历史过程记录仍保留在下文；遇到早期 NOT_RUN/75 项等数字，以本节和当前 manifest 为准。

## 完整目标下的边界（不是提前实施）

| 阶段 | 与当前代码的衔接 | 必须补的验证 | 当前状态 |
|---|---|---|---|
| S1 | CLI → Runtime → Provider/Tools → Checker，最小文件报告闭环 | 两套 Live + 改输入重跑 + 用户观察 | 开发者离线/Live 验收完成，等待用户观察反馈 |
| S2 | 在现有调度入口增加明确权限与取消传播，命令能力放独立隔离执行边界 | 越界哨兵、错误参数、超时、取消后不启动新动作；不可用隔离环境不得回退宿主 Shell | PARTIAL，见末节 S2 |
| S3 | 从现有审计消息/事件演进为状态检查点；完整历史与发送上下文分离 | 长结果、约束保留，读/写前后中断及未决副作用核对，固定任务压缩/恢复对照 | NOT_STARTED |
| S4 | UI 只调用运行/会话边界，不把控制逻辑移入网页 | SSE 重连与断线不取消、补充要求、安全边界、端到端复现及策略比较 | NOT_STARTED |

不预先固定数据库/队列/UI 框架。S1 只有审计落盘，不能用文件存在冒充“恢复已完成”。没有提前开发后续阶段来绕过用户停止点。

## 成熟实现研究（2026-10-22，源码固定 commit）

均核对固定 commit 的 README、根许可证和下列关键源码。下表是机制借鉴，不是复制代码或 Fork 改名；本仓库的循环、参数调度、预算/日志、路径能力和检查器为自主实现。本次抓取的原文缓存位于被忽略的 tmp，权威结论留在本段。

| 来源 / 许可证 | commit | 关键源码 | 采纳 / 不采纳 |
| [deepseek-ai/deepseek-harness](https://github.com/deepseek-ai/deepseek-harness) / MIT | `687f282e8625c6b8d11ff58211a90524be2e4317` | [`packages/core/agent-loop/src/agent.ts`](https://github.com/deepseek-ai/deepseek-harness/blob/687f282e8625c6b8d11ff58211a90524be2e4317/packages/core/agent-loop/src/agent.ts) | 采纳上下文组装、会话记录与实时通知分离的思路；S1 是消息/JSONL 与 CLI 回调，不照搬插件体系。 |
| [earendil-works/pi](https://github.com/earendil-works/pi) / MIT | `58c0b02ce552adab76014e7ed712ab7981359aa8` | [`packages/agent/src/agent-loop.ts`](https://github.com/earendil-works/pi/blob/58c0b02ce552adab76014e7ed712ab7981359aa8/packages/agent/src/agent-loop.ts) | 采纳适配器与循环分离、工具批次正确回填；特别参考 length 截断时不能执行工具调用。暂不实现后续取消/排队消息体系。 |
| [SWE-agent/mini-swe-agent](https://github.com/SWE-agent/mini-swe-agent) / MIT | `04d809ceab9df28f9adaed044884180159172930` | [`src/minisweagent/agents/default.py`](https://github.com/SWE-agent/mini-swe-agent/blob/04d809ceab9df28f9adaed044884180159172930/src/minisweagent/agents/default.py) | 采纳可读的小循环、步数/时间预算、终止后轨迹；不采纳无约束 Shell。 |
| [langchain-ai/deepagents](https://github.com/langchain-ai/deepagents) / MIT | `0324ff31d18171fceddbd3084ff388b7a964c51b` | [`libs/deepagents/deepagents/middleware/summarization.py`](https://github.com/langchain-ai/deepagents/blob/0324ff31d18171fceddbd3084ff388b7a964c51b/libs/deepagents/deepagents/middleware/summarization.py) | 核对长历史转存与摘要阈值机制，留给 S3；S1 超上下文预算明确 LIMITED，不提前包装成已实现。 |
| [anomalyco/opencode](https://github.com/anomalyco/opencode) / MIT | `c93aaae37157d785f76a8e9a9243a6560e286468` | [`packages/server/src/handlers/session.ts`](https://github.com/anomalyco/opencode/blob/c93aaae37157d785f76a8e9a9243a6560e286468/packages/server/src/handlers/session.ts) | 核对会话 API 与 Runtime/UI 分层，留给 S4；不引入其完整 Effect/服务架构。 |
| [OpenHands/software-agent-sdk](https://github.com/OpenHands/software-agent-sdk) / MIT | `130477a5fed8d020a4a78cd335b715d2365018b1` | [`openhands-sdk/openhands/sdk/conversation/impl/local_conversation.py`](https://github.com/OpenHands/software-agent-sdk/blob/130477a5fed8d020a4a78cd335b715d2365018b1/openhands-sdk/openhands/sdk/conversation/impl/local_conversation.py) | 核对工作区、事件存储与会话生命周期边界，作为 S2/S3 隔离/恢复参考；不调用其完整 Agent。 |

### 官方供应商协议核对
- [DeepSeek Tool Calls](https://api-docs.deepseek.com/guides/tool_calls/)：原生 tool_calls 与同一轮多个 tool_call_id 回填。
- [DeepSeek Create Chat Completion](https://api-docs.deepseek.com/api/create-chat-completion/)：核对当日模型枚举、max_tokens 与 finish_reason。默认配置为 `deepseek-flash`，不沿用旧讨论中可能已变动的别名。
- [DeepSeek Thinking Mode](https://api-docs.deepseek.com/guides/thinking_mode/)：思考/工具回合有协议保留要求。S1 主动选非思考模式，并在请求发送 `thinking.type=disabled`；不采集/记录 reasoning_content。若响应违背该约定，适配器明确失败，不偷偷丢弃字段继续发请求。
- [OpenAI Function Calling](https://developers.openai.com/api/docs/guides/function-calling)：核对结构化工具定义/多工具结果消息模式；这里只使用成熟客户端 SDK，不使用 OpenAI Agent SDK。
- 文档抓取与源码阅读通过官方站点/固定 raw commit 完成。搜索工具未返回可用内容，未用搜索摘要代替原文；GitHub API 匿名限流后改用 git/raw。

### 真实遇到的问题与处理
1. 工具搜索结果的顺序不能当来源身份。首轮有一个测试把“第二条匹配”误当 issues 文件，已改为断言 path+line，不改变工具或伪造匹配顺序。
2. 对运行目录做了前置检查：若 --run-dir 在 inputs 内，必须在 mkdir/日志写入之前拒绝，防止初始化阶段就改动只读输入。增加对应测试。
3. 请求超时测试起初把全程限额设成 50ms；D 盘初始化/写审计文件可能先耗尽全程预算，实际正确返回 wall_time_budget。已把请求超时测试与全程预算测试分开，不削弱运行时限制。失败运行完整保留在 `runs/verification/20261022-151858/`（74 passed / 1 failed）。
4. 参数 Schema 的 JSON integer 语义可能接受 1.0，但 Python 行索引不能直接使用 float；工具校验显式使用严格整数并新增回归测试，不静默转型。
5. 缺失 Key 是当前真实阻塞，仅阻塞 Live/用户验收；不扫描其他项目、不借 Codex 身份、不自动伪装为本地模型运行。


## S1 中转接入修正（2026-10-22，本轮不进入 S2）

用户指定地址 `https://api.yunsuisui.top` 与模型名称 `6.1sol`，本次明确授权了该目的地。原“仅 DeepSeek 官方地址”是初版安全实现选择，不是 REQUIREMENTS 对供应商的硬性约束；现以端点白名单增加这个中转，不开放任意网址。

- `ModelConfig` 接受专用 `AGENTHARNESS_BASE_URL`、`AGENTHARNESS_MODEL`；Yunsuisui 根地址按兼容协议约定归一化到 `/v1`，model 原样使用用户字符串，不猜测/替换。
- 原适配器更名 `ChatCompletionsProvider`；官方 DeepSeek 才带 thinking=disabled，中转不发送 DeepSeek 专用字段。仍保留结构化 tools/tool_calls、逐 ID 回填、预算、无自动重试。
- 中转只读专用 AGENTHARNESS_API_KEY，不向中转发送 DEEPSEEK_API_KEY 备用密钥；禁 HTTP、不接受 URL 用户名/密码/查询参数，不跟随重定向。
- 增加 `models` 元数据查询命令（15 秒上限，一次请求，不分页、不发 completion）；doctor 显示实际环境配置，而不是固定打印默认 DeepSeek。
- 未取得中转可用的原始协议文档；公开 GET 请求出现 403。不能据此确定带 Key 的真实 API 是否可用，也不能断言模型真实身份。6.1sol 是否完整 API 名称、是否支持 Chat Completions/tools，仍待用户本地 Key 查询/运行验证。若实际是 Responses-only，先取文档和真实错误再改，不静默探测或切换协议。
- README 已补充本机隐藏输入、模型列表检查和单套演示命令。没有读取其他项目配置或开发助手身份，没有付费 API 调用。Live 仍 NOT_RUN，用户验收 PENDING。

本轮验证结果：**92 passed / 0 failed / 0 skipped（10.77 秒）**，包括新增的端点归一化、非授权 URL 拒绝、中转不携带 DeepSeek 专用字段、不回退发送官方 Key、真实 SDK 本地 HTTP 模型列表/错误、doctor 无密钥泄露、不跟随重定向测试。原 75 项均保留通过。证据入口 `runs/verification/relay-20261022-172038/manifest.json`，同目录 pytest.log / junit.xml；三个正常离线报告轨迹及拒绝轨迹均重新生成，绝非远端模型验收。

原 `20261022-152155` 证据对应初版源文件哈希，本轮中转修改后以本轮 manifest 中哈希为准；保留历史证据不覆盖。


### 用户本机认证查询结果（2026-10-22）

已读取 `tmp/relay-models.txt`：携带用户本机专用 Key 的模型列表查询成功，返回 9 个模型 ID，其中用户选择的 6.1 sol 对应 **`gpt-6.1-sol`**。原 `6.1sol` 未列出；README 已修正为返回的准确 ID。原始查询日志只含元数据，不含 Key。

模型元数据链路：PASS；真实模型 completion / 工具闭环：仍 NOT_RUN；S1 用户验证：PENDING。用户 PowerShell 设置的进程级环境变量不会传入 Codex 工具进程，已仅检查专用变量是否存在（不存在），没有读取其他进程内存/认证文件或复用聊天中暴露的旧 Key。下一步在用户原终端执行 demo a，将脱敏结果留本地供继续排查；未进入 S2。


### 首次真实 demo a 与本机配置改进（2026-10-22）

已读取用户终端留存的 `tmp/relay-demo-a.txt` 并核对实际运行目录 `runs/20261022T105532Z-587f62a2`。该运行使用用户指定中转与准确 model ID `gpt-6.1-sol`，真实 4 次模型调用、7 次文件工具执行、54.594 秒，状态 COMPLETED / model_finished_and_verified，JSON/Markdown 独立检查通过。开发助手另执行 CLI check 再验通过；这是真实链路，不再标 NOT_RUN。供应商报告 token 用量逐次保存在 usage.json，费用未知仍为 null。

真实轨迹：第一次请求列目录；第二次请求读取三个资料文件并查看产物目录；第三次请求写 JSON/Markdown；第四次给出结束文本。独立检查器校验事实、引用行号和输入哈希后才给 COMPLETED。demo b 和用户改变输入的小实验仍待完成；不得据 demo a 单次成功跳到 S2。

用户明确授权开发助手自行使用专用 Key。此前将“不建议在聊天发送秘密”解释成“不能使用用户授权 API”不准确；真正问题是独立 PowerShell 的进程环境不会传入 Codex 进程。现增加明确项目私密配置 `config.local.json`，用户只需从原进程保存一次已有 Key，随后即可由助手继续运行，无需每轮代跑。该文件明文、忽略提交，Key 与文件端点绑定，不打印、不进入公共运行配置、不向模型工具开放；不读取 Codex 认证或其他项目。既有的 environment-only 限制属于初始实现，已按用户当前授权扩展。

本轮新增配置加载、优先级、BOM、错误不泄露内容、端点绑定、工具拒读与测试凭据隔离，**105 passed / 0 failed / 0 skipped（10.91 秒）**。证据 `runs/verification/local-config-20261022-185809/`。这批工程测试不增加真实模型效果样本；真实 demo a 对应修改前的代码哈希，新配置代码对应本轮离线证据，保留区分。


### 本轮授权接管结果（2026-10-22）

用户保存本机配置后，doctor 在助手进程返回 key_configured=true（未输出 Key）；助手直接运行 b 与变更副本，结果已提升至本文件“当前验收”，未要求用户继续代跑。期间编排脚本在发起任何网络调用之前遇到 Windows 缺少 tzdata；只将运行文件名时间处理改为明确 UTC+08:00，没有新增依赖或修改系统，也没有重复付费请求。模型任务本身两次均一次运行通过。到 S1 用户检查点停止。


## S2 本轮执行（2026-10-22，用户已明确授权）

目标：不引入 LangChain/LangGraph，不重写模型 SDK；把具体任务/检查器与 Runtime 分离，补独立权限、错误处置与取消模块，保留 S1 回归，并新增跨文件发布声明核对任务（中文报告）。

顺序：任务定义与验收分离 → 工具调度/权限/错误策略 → 运行中主动取消与 CLI 请求 → 离线正常/故障回归 → 有界真实模型 → 模块说明和用户验证点停止。无恢复、无压缩、无网页。

环境实测：Docker CLI 已安装，但 `docker version` 无法连接 dockerDesktopLinuxEngine；WSL 只有 docker-desktop。命令工具必须禁用，不自动启动/安装系统服务、不回退宿主命令。S2 隔离命令超时/取消项暂为 BLOCKED，其他文件控制可继续实现，不能宣布完整 S2 通过。

### 已实现的分层

- tasks.py：TaskSpec 静态注册；Prompt / Schema / checker / 操作者权限不再硬编码于 Runtime。inventory 默认兼容 S1，release-audit 为跨文件核对。
- policy.py + dispatcher.py：工具白名单、路径读写范围、restricted 拒绝、调用前取消门禁。命令既不暴露也不接受执行；列表与搜索不返回禁用内容。tool_started 表示进入调度边界的请求尝试；tool_result.dispatched 才区分是否交给 FileTools，仍不等于副作用已发生。summary.tool_calls 沿用“调度尝试数”，不是成功动作数。
- errors.py：可纠正 / 越权 / 资源 / 取消 / 未知执行错误；可纠正交给模型、受连续错误与预算限制；不自动重试写入或未知故障。
- control.py：内存 Event 与独立取消请求文件；asyncio.wait 竞争模型请求/取消观察器，清理挂起任务；同步有界文件工具在动作边界取消，不撤销已完成写入。同轮剩余调用 ID 补 not_started，不能漏配对。
- reconcile.py：独立关联 release/tickets/evidence 的固定规则检查器；处理完整性、引用和中文报告。空资料/无效值/畸形报告明确失败，不把异常当通过。
- CLI 增加 audit 演示、run --task、cancel、isolation；check 按运行 task_id 选检查器，历史 S1 缺 task_id 默认 inventory。README 第 0 节提供模块图、调用链与用户小实验。
- 无新增依赖，无 LangChain/LangGraph；无 S3/S4 实现，无实际隔离命令运行器。

### 最终验证结果

**工程：173 passed，0 failed / 0 skipped，15.24 秒。** 原 105 项保留；新增 reconcile 26 项、S2 控制 42 项。均为脚本化模型替身/本地 HTTP 夹具/真实本地文件控制，不是模型准确率。测试专用私密配置隔离，未发外部请求。

- 证据：`runs/verification/s2-final-20261022-224532/manifest.json`、`pytest.log`、`junit.xml`。
- 持久离线轨迹：该目录的 offline-s2-audit / offline-s2-denied / offline-s2-cancelled，另保留原 S1 离线回归轨迹。离线报告必须标为替身，不能当 Live 结果。
- 增补畸形 JSON 用例时，一次测试误要求只能返回“输入错误”，实际正确拒绝为“Schema 错误”；修正测试接受两种明确失败码，拒绝要求未放宽。前次 172 passed / 1 failed 的验证目录 `runs/verification/s2-final-20261022-224352/` 原样保留，不冒充最终通过。

| 真实验证 | 模型调用 / 工具调度尝试 | 结果 | 说明 |
|---|---|---|---|
| audit | 4 / 6 | FAILED / connection，60.797 秒 | 前 3 次响应读完五份资料，第 4 次请求无有效响应，无报告 |
| audit-retry | 4 / 6 | FAILED / connection，61.719 秒 | 首次失败后唯一一次手动重跑；输出要求改为紧凑/允许分轮，事实题目与验收规则未改 |
| cancel-live | 1 / 0 | CANCELLED / user_cancelled | 独立子进程通过真实 Provider 发请求，由 CLI 写取消请求；运行确认取消，后续工具为 0 |

合计 9 次真实请求尝试（含断连与取消），SDK 自动重试 0。每次 audit 上限 8 次模型/24 次工具/180 秒，单次 60 秒、6000 输出 token、累计 20000 输出 token；取消测试另限 2 次模型/8 次工具/40 秒、单次 30 秒、1000/2000 输出 token。实际因失败/取消提前终止，不继续调用。三次无有效响应的请求用量未知、费用未知，不按 output_budget_charged=0 推断零费用。

**Live 总入口**：`runs/s2-live-20261022-224041/manifest.json`。独立检查均如实记录 missing_report_artifact；真实取消测试本来不要求报告，它验证的是终态与不启动新工具，不把 verification.passed=false 隐去。

所有 Live 输入哈希未变化，模型上下文和工具结果未出现禁用哨兵；当前项目 Key 在三次运行文件中精确扫描未检出。禁用输入的内容仍可出现在宿主维护的 input_snapshot 中作为本地证据，绝不提供给模型工具；不能把“未进模型上下文”说成“任何本地证据文件都没有”。初次 audit 的 source_sha256 与最终代码仅 tasks/reconcile 两文件不同；重跑与真实取消均与最终源码相同，差异在 manifest 中保留。

### 当前未通过项与停止点

1. 正常进阶 Live 未通过。两次均在报告生成请求遇到 connection，现有脱敏轨迹无法确定具体网络/中转内部原因。不能据此断言模型不会核对，也不能用离线替身报告填补。已停止付费重试，后续先定位连接问题。
2. Docker Engine 不可连接；即便启动 Engine，仍需实现/验证容器挂载、网络与资源限制、密钥隔离后才能开放命令。命令执行、命令超时与命令取消验收均 BLOCKED。模型请求超时测试不能替代它们。
3. 到此停在 S2 用户检查。建议先执行 README 的不付费权限/取消实验并观察轨迹；未把用户未参与的测试写成用户已掌握。整体状态 **PARTIAL_NOT_ACCEPTED**，不进入 S3/S4。



## S2 最小隔离边界与双 API 配置（2026-10-23，配置前历史快照）

用户调整：先保证沙箱外层边界，不扩建内部细粒度权限；同时可切换中转与 DeepSeek 官方，并将暂时性模型错误的重试次数提高为最多额外 3 次。本轮没有进入 S3。

### 实现与取舍

- 复用成熟 Docker CLI/Engine，而非自造 OS 沙箱；新增 sandbox.py，Runtime / Dispatcher 支持异步 run_command。必须显式 --sandbox，且真实 Linux 容器自检通过后才给模型工具 schema。默认纯文件模式不变。
- 容器不挂载任何宿主目录；stdin 传输授权文本副本，受控导出文本产物，原输入和私密配置不注入。容器非 root、只读根、禁网、丢弃 capabilities，并限制 CPU/内存/PID/临时存储。镜像只使用本地已有版本，解析为不可变 image ID，禁止隐式 pull。
- 只同步工作区文本文件；单次副本 256 KiB，导出至多 50 个文件/总 256 KiB/单文件 64 KiB。命令可编辑和删除本次 outputs；校验完整导出后才导入，拒绝路径逃逸、链接、大小/类型/大小写冲突。不是完整包管理开发环境，不持久化容器进程或包。
- 单命令最多 30 秒；取消/超时清理按固定生成名称执行 docker rm -f 并复核。只杀 Docker 客户端不算完成；无法确认清理则停用后续命令，并留明确标志。强制终止整个宿主进程后的恢复不在本轮范围，不冒充 S3。
- config.py 兼容旧三字段私密配置，增加同文件 relay/deepseek profiles；configure 使用隐藏输入并原子写入、保留另一配置及原默认。明确 profile / 具名默认不借用旧 generic key/model/endpoint。不会从其他项目/开发助手认证找 Key。
- CLI 的 doctor/models/demo/run 支持 --profile；显式选择哪个就用哪个，不自动换站。官方默认模型使用 deepseek-flash，中转默认 gpt-6.1-sol；官方专属 thinking=disabled 不发送给中转。
- SDK max_retries 仍为 0；Runtime 增加可审计重试，CLI 默认最多额外 3 次，连接/超时/限流才重试，2/4/8 秒退避；每个请求尝试计入总调用/时长/输出预算，未知用量保留 null 并预留输出额度。只重试同一 messages，不重放工具。400/认证/权限等不重试。
- 无新 Python 依赖，无下载镜像、安装/启动系统服务或修改系统存储。依赖和新增证据继续在 D 盘。

### 原始参考与当前核对

- Docker 官方运行参数：`https://docs.docker.com/engine/containers/run/`，研究采用非 root / read-only / network none / resource limits / capabilities 机制，不用宿主路径限制代替容器边界。
- DeepSeek 官方接入与工具说明：`https://api-docs.deepseek.com/`、`https://api-docs.deepseek.com/guides/tool_calls`，2026-10-23 核对兼容 Chat Completions 和 deepseek-flash 配置；真实账户可用性仍需本项目官方 Key 验证。
- 源码 SHA256 代替未存在的 Git commit；本项目不是 Git 仓库。

### 验证与真实边界

- 工程：**248 passed，0 failed / 0 skipped，20.33 秒**。证据 `runs/verification/s2-boundary-20261023-150802/`。新增配置、同 SDK 本地 HTTP “relay → deepseek → relay”完整工具循环、有限重试与不重复写入、容器启动参数/协议/清理/超时/取消故障测试；Docker 测试使用进程/协议替身，不冒充真实容器。
- 官方 doctor：key_configured=false；官方 Live **NOT_RUN**。未配置官方 Key，也未尝试用中转 Key 调官方。
- relay doctor：现有用户配置可用，无需迁移或重填；项目真实私密配置未改。
- 实际 sandbox-check：Engine 不可连接，失败。实际 demo --sandbox：FAILED/tool_isolation_unavailable，model_calls=0、tool_calls=0、Live NOT_RUN，证明不因环境失败偷偷调用宿主命令/模型。真实容器隔离、命令超时与取消验收仍 **BLOCKED**。
- 最新中转 demo a：真实 4 次模型请求尝试、7 次文件工具调度、54.625 秒；前三次返回并写出 JSON/Markdown，独立检查通过。第 4 次为 HTTP 400/request_rejected，无模型最终答复，整体 **FAILED**；没有错误地改为 COMPLETED。400 非暂时性重试项，没有再发请求，自动重试实际 0 次。未知用量/费用不补零。
- 真实证据：`runs/s2-boundary-20261023-150736/manifest.json`，含 doctor、sandbox-check、sandbox-unavailable 和 relay-live。历史 S1/S2 运行不覆盖。

### 当前用户使用与停止点

先通过 configure --profile deepseek 在本人终端隐藏输入官方 Key，原中转配置自动保留；以后运行加 --profile relay/deepseek 即可。无需把 Key 发到聊天。Docker Engine 与已有本地 Python 镜像准备好后，sandbox-check 真正 PASS 才能启用 --sandbox；程序不会自行改系统或拉镜像。当前仍 S2 PARTIAL，不跨入 S3。内部复杂安全与权限体系后置，已有基本外层校验不拆除。


## 用户配置后的环境修复与真实 Key 验证（2026-10-23，释放空间前快照）

用户请求修复 Docker 并验证已保存的真实 Key。本轮未修改生产代码、测试或 config.local.json，未进入 S3/S4。

### 真实请求与独立验收

| 验证 | 模型请求 / 文件工具 | 耗时 | 结果与证据范围 |
|---|---|---|---|
| DeepSeek 官方 inventory a | 6 / 8 | 11.578 秒 | COMPLETED / model_finished_and_verified；JSON/Markdown 独立验收与事后 CLI check 均 PASS，证明官方 Key 和完整文件工具链路可用 |
| DeepSeek 官方 audit | 7 / 11 | 11.828 秒 | FAILED / artifact_verification_failed；5 条 findings 均匹配，但 project.source 错误，不把 API 成功当作任务成功 |
| relay 短 completion | 1 / 0 | 4.375 秒 | 首次返回 API_OK；仅短文本真实请求 PASS，不代表本轮中转完整工具任务已通过 |

- audit 唯一差异：项目名称应引用 `inputs/README.md:2` 的 `Project: Cedar Release`，模型却引用 `inputs/release.csv:2` 的 `REL-101,Search pagination,done`。保存原失败产物和 audit-diagnostic.json，未手改、未放宽 checker、未付费重跑掩盖失败。
- 合计 14 次真实模型请求，无自动重试；逐次 usage 留存，费用未知为 null，不记为零。
- 两个官方运行的源码 SHA256 与当前及上次 248 项离线证据相同；本轮没有重跑 pytest。运行输入、S1 原始输入与初次报告哈希未变。
- 当前两套项目 Key 在本轮证据文件中精确扫描未出现；私密配置未修改，未读取开发助手认证。

### Docker 诊断与已尝试修复

- Docker Desktop 4.85.0.235549 已运行，context 为 desktop-linux。引擎管道连接返回 permission denied；`wsl --list --verbose` 返回 Wsl/E_ACCESSDENIED。
- 诊断时空闲：C 盘 0.547 GiB，D 盘 96.198 GiB，E 盘 114.914 GiB。Docker 后端在 2026-10-23 14:34:46（本地时间）记录日志写入磁盘空间不足，随后引擎请求关闭。这证明此前空间不足导致过关闭，不能据此断定当前访问拒绝的全部成因。
- WslService / vmcompute 正在运行；docker-users 组已启用。日志目录 ACL 已含当前用户完全控制，未盲目改 ACL，也不把 com.docker.service 停止直接认定为 WSL 模式故障根因。
- 标准 Desktop start 返回“already running”，但日志写入仍拒绝访问；标准 restart 在 50 秒总超时后未成功完成。之后引擎与 WSL 仍拒绝访问，最终 sandbox-check FAIL，明确 no host fallback。
- 没有提权、修改 ACL、重置/注销 WSL、强制删除或迁移 Docker 数据、拉取镜像；Docker 日志仅约 38 MiB，未用删除日志冒充解决 C 盘空间问题。
- **结论：Docker 尚未修复，真实容器隔离/命令超时/取消验收仍 BLOCKED。** 需要用户先在桌面释放 C 盘空间，并从正常桌面会话退出/重启 Docker Desktop、处理出现的权限提示。随后再复验引擎和真实 sandbox-check；不要求用户重新输入 Key。

最新证据：`runs/s2-environment-20261023-183231/manifest.json`；含 deepseek-live、deepseek-audit、relay-key-check.json、audit-diagnostic.json、docker-diagnosis.json、启动/重启记录及 sandbox-check-final.log。当前停止在 S2 环境验证点，不跨入 S3。

## 释放空间后的分层诊断（2026-10-23 21:48，当前状态）

本轮只诊断、不修复系统或改生产代码，不调用模型。用户已释放空间，C 盘当前余约 24.62 GiB，不再要求重复清理空间。

- **直接 PowerShell 路径（中完整性，S-1-16-8192）**：`wsl --list --verbose` 成功，docker-desktop 为 Running / version 2；`wsl --status` 成功。WslService / vmcompute / hns Running，系统 HypervisorPresent=true。因此不能判断为 WSL/虚拟化完全无法运行；尚未验证发行版内部执行和全部子系统健康。
- **Docker 应用/引擎路径**：直接普通权限调用 Engine 查询 15 秒超时，Desktop status 12 秒超时，无成功响应。Desktop 与两个 backend 进程仍始于 2026-10-22 22:37，未见成功重启后的新后台进程。后端日志在 2026-10-23 14:34 空间不足后进入 stopping，未见之后成功启动；19:00 的 Desktop 日志仍为 backend already running / show-dashboard。综合推断后台疑似卡在停止或控制链路中，精确根因/死锁未证明，不能仅因进程在就认定 Engine 正常。
- **项目 Python 子进程路径（低完整性，S-1-16-4096）**：同样的 WSL 查询及 Docker 连接拒绝访问；其进程枚举也不完整。该结果仅代表此执行上下文，不能外推为用户普通桌面权限不足或系统 WSL 损坏。低完整性来源未定位，不擅自改 ACL、添加管理员权限或通过其他身份绕过。前轮未区分上下文的访问拒绝结论应按此限缩。
- 三层判断：WSL 基础查询可用；Docker 控制/引擎无响应是目前直接阻塞；Python 子进程访问限制是另一个需要单独验证的问题。即使 Docker 恢复，也需从 AgentHarness 实际运行路径重新执行 sandbox-check，不能只看桌面图标。
- 只终止超时的本轮查询客户端，未终止 Docker 后台或 WSL，未提权、改权限/配置、重装、删除数据、启动容器或进行付费模型请求。
- 后续最小修复建议（未执行）：保存其他工作后进行一次正常 Windows 重启，以清除残留 Desktop/backend/WSL 状态；再比较普通 PowerShell 与项目 Python 路径。若仍失败，读取新的启动日志，不直接重装/重置。

证据：`runs/s2-docker-triage-20261023-214556/manifest.json`、direct-shell-probes.json、probes.json、log-evidence.json；probes.json 的低完整性结果不能单独作为全局系统故障证据。当前仍 S2 PARTIAL，真实容器验收未通过。

## 2026-10-26 评测线专项修复（离线完成；独立于并行开发主线）

用户授权按交接顺序直接落地。本批仅修改 `eval/compare_runs.py`、`eval/datasets.json`、`tests/test_eval.py`，新增 `eval/strategy-comparison-template.md`，并追加本节；未修改 Runtime/Provider/checker/会话/网页实现，未重启服务或操作用户会话。项目外 10-25 草案保留作历史设计来源，实施状态以本节和实际代码为准。

### 输入、预期与失败标准

- 输入：临时合成运行，以及既有 S3 `compact-resume` / `full-history` 原始证据；不新增模型请求。
- 预期：同条件门禁固定真实输入哈希、任务文本、请求/实际返回模型、服务地址、预算、重试/权限/环境等已记录条件；保留失败与未知值；同名成绩单不覆盖；输出可回查检查范围和实际事件顺序。
- 失败：跨版本开关顺便绕过输入/模型/预算；`null` 补零；字符串 `"false"` 转成通过；运行名碰撞丢记录；把聊天执行结束当作回答正确；写入历史运行。

### 已落地内容与取舍

- **门禁**：加载真实 `input_hashes.json`；只允许显式 `--allow-cross-version` 放开源码指纹，不放开其他固定条件；独立检查器源码哈希也固定，不能靠改变判卷规则制造提升。`--change` 留存人工声明；未声明时仅生成描述性观察，不自动采纳。聊天尚未冻结真实请求/历史/工作区，明确拒绝按通用 chat task_id 硬比。
- **诚实聚合**：严格校验布尔/数字/哈希与结构、工具调用身份、最终事件和 summary 一致性；缺失关键证据报错，可选用量未知保留 null。费用始终 null，模型裁判仍关闭；重试次数未聚合，保留 null，不冒称已实现。
- **安全输出**：新目录独占创建，成绩单按完整运行身份哈希命名，index 提供映射和评测工具源码哈希；拒绝往选中的历史运行内输出，runs 内输出仅允许 runs/eval。
- **检查范围**：JSON 与 Markdown 均展示 scope/kind；聊天仅是执行链路记录，不显示为独立回答质量 PASS。状态与产物验收分开，LIMITED 即使检查过关也不算任务完成。事件摘要包含工具顺序、压缩、暂停/恢复及结束状态。
- **数据集**：7 条登记整理为真实目录/哈希引用/说明分离，19 个运行引用均可定位；`--validate-datasets` 会核对真实输入内容哈希。早期 S1 缺失 task_id 的运行只登记为历史证据，不推断其已经具备完整横评条件；聊天显式标记不能直接复跑比较。
- **策略模板**：补齐人工单步协议，先写改动/预期/失败标准，固定条件，再生成对比，人工三选一；采用仍需用户明确确认。仅借鉴此前记录的 Langfuse 本地评分与 Harness² 人工比较思想；未安装依赖、部署服务或新增外部机制核验结论。

### 本批验证与证据

- 测试先行：旧实现 **21 failed / 10 passed**，未改原有测试目标；修复并扩充后 **71 passed，0 failures/errors/skipped**（原有 10 项 + 新增 61 项）。仅评测线，不是全项目回归。保留 1 条 cacheprovider 禁用导致 cache_dir 未识别的 pytest 配置 warning，不是用例失败。
- 新版离线重算 S3：两边指标与 10-25 原成绩单逐项一致；真实输入哈希未变，真实产物再次经当前独立 checker 检查 PASS。依旧是 k=1 组合策略观察，不推导统计提升或费用节省。
- **API 新请求 0；历史费用仍未知。** 本批 4 个评测交付文件在最终验证前后哈希一致；选取的 50 个原始 S3/原横评证据文件前后哈希一致。
- 证据：`runs/eval/eval-hardening-20261026-144902/manifest.json`，同目录 `red.log`/`red.xml`、`pytest.log`/`junit.xml`、`source-before.json`/`source-after.json`、`historical-before.json`/`historical-after.json`、`datasets-validation.json`；新版横评见其 `s3-final-*/comparison.md`，旧横评未覆盖。
- 使用：`python eval/compare_runs.py --validate-datasets`；对比命令和人工记录要求见 `eval/strategy-comparison-template.md`，使用项目 `.venv`。本批不涉及新模型实验、Docker 或 Langfuse 部署；并行主线状态不由本批替代。



