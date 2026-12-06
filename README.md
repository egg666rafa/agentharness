# AgentHarnessRuntime

可恢复的文件任务 Agent Runtime。它把模型、工具执行和交付验收分开，在任务中断后沿持久检查点续跑。恢复时按执行回执判断下一步，已完成的动作直接复用结果，副作用未知时等待处理。

Runtime 生成候选文件和运行证据，EvalHarness 负责独立评分与版本准入。[**前往 EvalHarness →**](https://github.com/egg666rafa/eval-harness)

## 快速体验

在仓库根目录使用 Python 3.12。安装完成后，演示无需 API Key、网络或 Docker。

```bash
python -m venv .venv
# macOS / Linux
source .venv/bin/activate
# Windows PowerShell 使用 .\.venv\Scripts\Activate.ps1
python -m pip install -e ".[test]"
python examples/quickstart_mock.py
python -m pytest -q
```

```text
state=PAUSED model_calls=2
state=COMPLETED model_calls=3
write_dispatches=1 artifact_unchanged=true verification=PASS
```

[演示脚本](examples/quickstart_mock.py)只替换模型回答。文件读取、写入、落盘暂停、恢复和验收均调用 Runtime。脚本打印本轮目录，其中包含检查点、工具事件和产物。

## 架构

```mermaid
flowchart LR
    A["任务与固定预算"] --> B["Runtime 模型与工具循环"]
    B --> C["持久化检查点与执行意图"]
    C --> D["工具派发与结果回执"]
    D --> B
    C --> E["同任务恢复"]
    E -->|"未启动或已有确认回执"| B
    E -->|"副作用未知"| F["等待显式处理"]
    B --> G["程序验收与交付"]
    G --> I["交付产物、运行摘要与轨迹"]
    I -.->|"经受信执行方整理"| H["EvalHarness：独立评分与发布门"]
    H --> J["逐题判定与拦截原因，供开发者复盘"]
```

文件交付校准时，EvalHarness 通过独立子进程向 [`file_delivery_cli`](src/agentharness/file_delivery_cli.py) 发送开发夹具，并读取返回的验收回执。[校准与收据契约](https://github.com/egg666rafa/eval-harness/blob/main/eval_harness/v2/RELEASE_GATE.md)

| 机制 | 实现与证据 |
| --- | --- |
| 检查点和单写者租约 | 保存阶段、工具游标和原预算。检查点以原子替换写入，进程退出释放租约。恢复读取检查点，JSONL 供审计。[持久化](src/agentharness/persistence.py) · [硬中断测试](tests/test_s3.py) |
| 调用身份和执行回执 | 将调用 ID、参数摘要、执行环境和结果关联。恢复时消费已完成回执，只有确认未启动的动作才能继续派发。[执行日志](src/agentharness/execution_journal.py) · [回执测试](tests/test_disposable_execution.py) |
| 交付验收 | 演示检查文件、输入指纹和引文行号。独立文件门禁还能校验补丁写集，在首次落盘前拒绝越界变更。[确定性检查](src/agentharness/document.py) · [文件门禁](src/agentharness/file_delivery_gate.py) · [门禁测试](tests/test_file_delivery_gate.py) |

## 验证范围

- 本仓覆盖进程硬中断、并发恢复拒绝、未知模型用量保守计入预算、执行回执去重和交付范围拒绝。演示使用合成任务。
- 运行目录保留候选文件、`summary.json` 和 `trajectory.json`。图中虚线表示受信执行方核验这些证据，并按评测契约整理评分收据。
- 当前是单机运行时。文件检查点与租约依赖本地文件系统，运行中的进程和未知外部副作用需要显式处理。交付检查覆盖已声明断言。

[快照范围与验证记录](docs/snapshot.md)
