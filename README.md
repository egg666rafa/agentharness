# AgentHarnessRuntime · L3 运行时确定性内核

面向长程编码、文件交付与终端排障。模型负责规划和提出动作；Runtime 负责权限、预算、状态、执行回执和交付检查。**确定性指控制规则与持久化契约，不是模型输出可复现。** Runtime 不选评测题、不持有基准评分器，也不决定 RSI 晋升。

## 四层核心架构

| 层 | Runtime 负责什么 |
| --- | --- |
| **控制与执行解耦** | [Runtime 循环](src/agentharness/runtime.py)负责模型调用、工具派发、预算和检查点；[执行端口](src/agentharness/execution_contract.py)把命令交给经授权的后端。工具回执与任务终态分别记录，未确认的外部副作用不能在恢复时自动重放。 |
| **上下文投影与前缀缓存** | [ContextManager](src/agentharness/context.py)从完整历史构建有界请求；长工具结果外置，保留可回读引用。稳定投影尽可能延长相同请求前缀，压缩时记录投影变化；实际缓存命中以供应商用量回执为准，不承诺固定命中率。 |
| **工具治理与软拒绝** | [ToolDispatcher](src/agentharness/dispatcher.py)按能力、参数、路径和执行预算派发。可修正错误返回结构化拒绝原因与下一步提示，不执行原非法动作；硬权限与停止边界不因提示而放宽。 |
| **旁路记忆与隔离审查** | [项目经验记忆](src/agentharness/project_memory.py)按显式授权提供带来源的冻结快照，不替代当前文件或验收。可选[交付审查](src/agentharness/pre_delivery.py)使用单独上下文，只看授权证据，并可要求一次隔离修订；原交付与审查结果分别留证。 |

## CLI 与评测边界

从本仓库的 Python 3.12 环境启动；下列命令只查看帮助，不连接模型：

```powershell
& .\.venv\Scripts\python.exe -X utf8 -m agentharness --help
```

日常入口 `agentharness run` 使用显式输入目录、任务、运行目录与预算；`status` / `check` 可读取运行状态或复核交付。运行目录的 `summary.json`、工具/用量记录和 [ATIF-v1.8 `trajectory.json`](src/agentharness/trajectory.py)是执行证据，不替代外部评分。

独立仓库 `EvalHarness` 不安装或导入 Runtime 源码。已验证的跨仓评测入口在 Runtime 的 `rsi/benchmark-base` 分支：`agentharness.benchmark_worker` 由评测方在指定工作区中作为独立进程启动，用标准输入/输出上的 JSONL 交换 `start`、`model`、`tool`、`done`。评测方拥有模型网关和沙盒命令端口；Worker 不直连模型、不执行宿主 Shell。这个评测入口不属于 Runtime `main` 的日常 CLI。

## 隔离工作台与开发集反馈

| 边界 | 机制 |
| --- | --- |
| **浏览器与通道** | 可选 [Vue 工作台](frontend/workbench) 通过同源 Web API 访问 Runtime；[LiteLLM Sidecar](deploy/workbench-sidecar) 仅绑定回环地址，独立配置，不替换 `run`。Runtime 的 SQLite 钱包在请求前事务预留；缺失上游实报用量即拒收，已预留额度不释放。 |
| **共享主线、私有执行** | 主时间线只回写最终卡片；节点工具循环与候选变更留在节点私有目录。默认对话只读；明确授权的写入进入独立 Worktree，并接受宿主 Diff 和配置的交付门禁。只读卡片可保留纯文本回复，不用纯文本授权写入。 |
| **按需外部资料** | `/research` 只发受控的公开 GET；`/repo-fetch` 只取用户指定 GitHub SHA 的有界文本快照，不运行 Git 或 Shell。普通对话不触发检索。 |
| **失败信号旁路** | [采集器](src/agentharness/incident_traces.py)异步写入 `tmp/incident-traces/<UTC 日期>/<incident_id>.jsonl`。正常回复、HTTP 502 和建立 SSE 流前的超时不入能力样本；流协议中断、工具拒绝、交付拒收和三级纯文本降级才采集。用户可在节点结束后点「收录坏案例」，或以 `/纠偏 `（`/correct `）开头发送明确修正；不猜测普通文本情绪。 |

失败轨迹使用 `evalharness-trace-v1`，只导出宿主枚举和固定模板：不收集聊天、代码、请求头、密钥或实际路径，涉及路径只写 `<WORKSPACE>`。队列有界、满则丢弃，采集失败不拦截原始任务；源终态、SQLite 与 ATIF 协议不变。此处的 `AGENT_FAIL` 指轨迹标记的局部契约失效，不回改成功交付或基准成绩。供应商故障及仅有人工标记的样本不直接生成变异。

在 EvalHarness 侧把选中的 JSONL **字节**和独立开发输出目录交给 `triage_and_mutate`；离线验证时注入确定性的归因替身。产出的夹具仍为 `pending_admission`，不自动进正式题库，不读封存集，不触发模型优化或晋升。Runtime 不引用 EvalHarness 源码。

需求、部署范围与历史验收分别见 [项目要求](docs/REQUIREMENTS.md) 和 [开发计划](docs/DEVELOPMENT_PLAN.md)。
