# Long-Horizon RSI / Agent harness：阶段 1 记忆分层与上下文管理

## 问题

a1 的 full-history 运行在第 2 步遇到上下文预算失败。trace 中 `tokens_before` 和 `tokens_after` 都是 224，预算是 220，失败原因是 `context_budget_exceeded`，得分是 0.0。失败前只执行了读取输入文件的动作，verifier 没有找到 `output.json`。

来源：命令 `.venv/bin/python -m harness.eval.runner --task a1 --model mock --context-policy full --context-budget 220 --memory-db runs/stage1-memory.sqlite3`；trace `runs/3e367108629c4aa2ab2dd43ca2fc7951.json`。

## 设计

实现采用 SQLite 保存 working 与 episodic 两层记忆。working 记录当前任务交互，任务结束时清除隔离副本中的记录。上下文预算失败会生成带 evidence trace ID 的 episodic lesson。新任务按类别过滤 lesson，再按目标文本与 lesson 文本的关键词重合排序。

上下文管理保留任务目标和检索到的 lesson，优先删除最早的 assistant 与工具结果历史。实验保留 full-history 模式以复现失败，并用 compact 模式测试压缩后的执行。

阶段 1 使用类别加关键词检索，没有引入轻量向量检索。此阶段的实现范围是 SQLite、关键词匹配和预算内上下文组装，向量依赖没有进入运行路径。

## 代码/命令

上下文压缩循环摘自仓库代码。

```python
while compress_history and message_tokens(messages) > budget and retained:
    retained.pop(0)
    dropped += 1
    messages = build(retained)
```

来源文件：`harness/context.py`；代码 commit：`6e3935439f383f0db6b68cda8d1a5f1972418b88`。

完整运行命令如下。

```bash
.venv/bin/python -m pytest
.venv/bin/python -m harness.eval.runner --task a1 --model mock --no-memory --context-policy compact --context-budget 220
.venv/bin/python -m harness.eval.runner --task a1 --model mock --context-policy full --context-budget 220 --memory-db runs/stage1-memory.sqlite3
.venv/bin/python -m harness.eval.runner --task a1 --model mock --context-policy compact --context-budget 220 --memory-db runs/stage1-memory.sqlite3
```

## 运行结果

pytest 输出 `11 passed in 0.69s`，来源命令 `.venv/bin/python -m pytest`。

无记忆 compact 运行得分为 1.0，模型来源为 `mock/scripted-v1`，trace 路径为 `runs/4fa60b918bfd4632986bb4037273b14c.json`。来源命令 `.venv/bin/python -m harness.eval.runner --task a1 --model mock --no-memory --context-policy compact --context-budget 220`。

full-history 失败运行得分为 0.0，失败原因为 `context_budget_exceeded`，trace 路径为 `runs/3e367108629c4aa2ab2dd43ca2fc7951.json`。来源命令 `.venv/bin/python -m harness.eval.runner --task a1 --model mock --context-policy full --context-budget 220 --memory-db runs/stage1-memory.sqlite3`。

有记忆 compact 运行检索到 lesson `21483af207d346468bcc710ef7232082`，得分为 1.0，trace 路径为 `runs/2bc447a7110a4327908c604127494656.json`。来源命令 `.venv/bin/python -m harness.eval.runner --task a1 --model mock --context-policy compact --context-budget 220 --memory-db runs/stage1-memory.sqlite3`。

lesson 原文如下，来自有记忆 trace 的检索结果及第 2 步 prompt。

> For file tasks using input.json and output.json, deduplicate and sort records. Keep the task goal and lesson, then remove oldest assistant and tool-result history before the next model call.

同一次运行第 2 步的上下文记录从 307 压到 218，预算为 220，删除 2 条历史消息。数据均来自 `runs/2bc447a7110a4327908c604127494656.json`，命令为 `.venv/bin/python -m harness.eval.runner --task a1 --model mock --context-policy compact --context-budget 220 --memory-db runs/stage1-memory.sqlite3`。

| a1 运行 | 记忆 | 策略 | 得分 | 来源 trace |
|---|---|---|---:|---|
| 无记忆 | 空 | compact | 1.0 | `runs/4fa60b918bfd4632986bb4037273b14c.json` |
| 有记忆 | 检索到 1 条 lesson | compact | 1.0 | `runs/2bc447a7110a4327908c604127494656.json` |

以上运行全部来自 Mock，`model_source` 为 `mock/scripted-v1`。本阶段没有真实模型结果。

## 反思

在 full-history trace 中，超预算事件发生在第 2 步，输入计数为 224，预算为 220。compact 有记忆运行把该步上下文计数从 307 降至 218，并完成任务。无记忆 compact 运行也得分 1.0，因此这组 a1 数据支持“lesson 被检索且历史被压缩”，没有显示分数提升。

token 数由 UTF-8 字节数除以 4 估算，不是模型 tokenizer 的实测 token 数。该差异限制了这些数字对真实模型上下文长度的解释。

## 下一步

增加同类别迁移任务和类别不匹配任务，记录 lesson 的命中与误检。使用真实模型重复当前任务设置，并将真实模型结果与 Mock 结果分开展示。
