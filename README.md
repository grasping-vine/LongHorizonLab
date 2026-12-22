# LongHorizonLab

LongHorizonLab 是一个用于可复现实验的本地长程 Agent harness。阶段 0 提供有步数和预算限制的工具循环、离线脚本化模型、结构化验证结果和可追溯运行记录。每次运行都会隔离记忆快照副本，并在结束后清理临时副本。

## 阶段 0 快速运行

支持 Python 3.9 及以上版本。在仓库根目录执行：

```bash
uv venv --python python3 .venv
uv pip install --python .venv/bin/python 'pytest>=7,<9'
.venv/bin/python -m pytest
.venv/bin/python -m harness.eval.runner --task a1 --model mock
.venv/bin/python -m harness.eval.runner --task a1 --model mock --inject-error
```

最后一条命令会故意生成错误结果，因此预期退出码为 1。每次运行都会打印 JSON 摘要，并在 `runs/` 下保存 JSON 轨迹和 JSONL 事件记录。

任务定义、输入数据、初始化脚本和验证脚本都放在仓库根目录的 `tasks/` 下。验证器输出一个 JSON 对象，其中 `score` 位于 `[0, 1]`，`passed` 是布尔值，`checks` 保存逐项布尔检查结果，`details` 提供说明。验证器输出无效时，运行结果会记录为 0 分并带有结构化错误信息。

当前模型来源标记为 `mock/scripted-v1`。真实模型接入后，评测报告应按 `model_source` 分组，明确区分 Mock 与真实模型结果。token 用量优先使用 tiktoken 对应模型编码器（Mock 使用 gpt-4o 编码，真实模型使用配置模型名）；trace 记录 `token_counter=tiktoken`。编码表无法取得时才回退到 UTF-8 字节数除以 4，并记录 `token_counter=utf8_div4`。真实模型响应带 `usage.total_tokens` 时优先采用 API 用量，否则回退到本地计数。`top_k` 与 `config_version` 已写入轨迹，为后续记忆检索和回归实验提供复现信息。

回归运行可以通过 `--memory-snapshot PATH` 指定记忆快照。运行器计算快照 ID，将快照复制到临时目录，在运行结束后删除副本，并在结果中记录 `memory_snapshot_id`。回归门控默认阈值为均分下降超过 0.05，或退化任务数达到 2。两个阈值均可通过运行器参数配置。


## 阶段 1：记忆分层与上下文管理

SQLite 数据库包含 `working_memory` 和 `episodic_memory` 两张表。每轮工具交互写入工作记忆，任务结束时清理工作记忆；真实上下文预算失败会生成带证据 trace ID 的 episodic lesson。运行时从持久库导出快照，再复制到一次性目录中检索，避免验证过程修改正式快照。

检索先按任务类别过滤，再按 lesson 与任务目标的关键词重合度排序，使用 `--top-k` 控制条数。`--context-policy compact` 保留任务目标和检索到的 lesson/skill，并按完整交互单元删除旧历史。OpenAI 格式的 assistant `tool_calls` 与匹配的 `tool` 结果作为一个原子组保留或淘汰；孤立 tool 消息会被过滤。`--context-policy full` 保留完整历史，可用于复现预算失败。上下文 token 数使用 tiktoken 的模型编码器；若编码器或本地编码表不可用则使用 UTF-8/4 fallback，来源写入 trace。

运行两次记忆对比时，使用相同预算、top_k 和 compact 策略。空记忆运行可加 `--no-memory`。要让一次真实失败生成 lesson 并在下一次运行中检索，使用同一个 `--memory-db` 路径，先以 `--context-policy full` 运行，再以 `--context-policy compact` 运行。每个 trace 保存 config、快照 ID、检索 lesson 和逐步 prompt 压缩统计。

## 阶段 2：复盘、技能与迁移

阶段 2 任务定义共 9 个：`a1`–`a3` 是文件处理，`b1`–`b2` 是代码修复，`c1`–`c2` 是本地文档聚合，`t1`–`t2` 是保持同类失败模式的迁移任务。每份 `task.json` 都包含 `split`。

结构化复盘按 trace 中的工具顺序、解析错误、超时和 verifier 结果分类。Mock 复盘使用预置 lesson 并记录 `generated_by: mock`。真实模型复盘会把 trace 摘要发给模型，并将原始输出保存在 trace 的 `reflection_raw_output` 字段。

得分为 1.0 且步数不超过阈值的短轨迹会写成 skill。检索按类别与关键词匹配，skill 的动作模板、前置条件、成功次数以及显式调用记录都会进入 trace。类别不匹配探针可通过 `harness.eval.batch --mode mismatch --tasks c1` 运行。

OpenAI 兼容 Chat Completions 接口从 `OPENAI_BASE_URL`、`OPENAI_API_KEY` 和 `OPENAI_MODEL` 读取配置。API 返回 `usage.total_tokens` 时 trace 按该值累计，缺失时对请求和回复按 UTF-8 字节数除以 4 估算。真实模型示例命令如下：

```bash
python -m harness.eval.runner --task a1 --model real
python -m harness.eval.runner --task b1 --model real
```

Mock 与真实模型结果按 `model_source` 分开记录。真实模型调用需要在运行环境设置上述变量。


## 阶段 2.1：外部评审反馈修补

本阶段仅修补三项工程边界：工具调用历史按 assistant `tool_calls` 与对应 `tool_call_id` 结果成组裁剪；tiktoken 成为本地计数主路径，API usage 优先；episodic lesson 增加默认 `scope` 并在写回时过滤常见 key、Bearer token、邮箱与明显用户目录路径。trace 保存 `token_counter`、`scope` 和 `redaction_count`。这不是完整 ACL。

SQLite 初始化会给旧 `episodic_memory` 表添加 `scope TEXT NOT NULL DEFAULT 'default'`，已有阶段 1 行数据自动归入 `default`，lesson 内容、旧得分和旧 trace 不会被重写。阶段 1 token 数据仍是 UTF-8/4 估算，与本阶段 tiktoken 数值不可直接比较。

阶段 2.1 的回归测试：`.venv/bin/pytest`。评测命令与新 trace/report 位于 `runs/stage21-20261222/`；报告与结果以本目录的 JSON 文件为准。
