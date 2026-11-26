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

同级 `D:\EvalHarness` 不安装或导入 Runtime 源码。已验证的跨仓评测入口在 Runtime 的 `rsi/benchmark-base` 分支：`agentharness.benchmark_worker` 由评测方在指定工作区中作为独立进程启动，用标准输入/输出上的 JSONL 交换 `start`、`model`、`tool`、`done`。评测方拥有模型网关和沙盒命令端口；Worker 不直连模型、不执行宿主 Shell。这个评测入口不属于 Runtime `main` 的日常 CLI。

需求、部署范围与历史验收分别见 [项目要求](docs/REQUIREMENTS.md) 和 [开发计划](docs/DEVELOPMENT_PLAN.md)。
