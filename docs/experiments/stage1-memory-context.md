# 阶段 1 实验记录：记忆分层与上下文管理

## 问题

a1 的全量交互历史在上下文预算内无法继续发送。full-history 运行在第 2 步记录 `tokens_before=224`、`tokens_after=224`，预算为 220，运行失败，verifier 得分为 0.0。

来源：命令 `.venv/bin/python -m harness.eval.runner --task a1 --model mock --context-policy full --context-budget 220 --memory-db runs/stage1-memory.sqlite3`；trace `runs/3e367108629c4aa2ab2dd43ca2fc7951.json`。

## 设计

SQLite 使用 `working_memory` 和 `episodic_memory` 两张表。工具交互写入 working 层，任务结束时从本次隔离副本清除。发生上下文预算失败时，复盘写入带证据 trace ID 的 episodic lesson。新运行复制同一持久库导出的快照，按类别过滤、关键词重合排序，再按 `top_k` 取 lesson。

上下文压缩从最早历史消息开始删除，保留任务目标和检索 lesson。另保留 full-history 策略，以复现压缩前的超预算失败。token 计数使用 UTF-8 字节数除以 4 的近似值。

## 对比表

| 运行 | 模型来源 | 记忆 | 上下文策略 | 得分 | trace |
|---|---|---|---|---:|---|
| a1 无记忆 | `mock/scripted-v1` | 检索结果为空 | compact | 1.0 | `runs/4fa60b918bfd4632986bb4037273b14c.json` |
| a1 full-history 失败 | `mock/scripted-v1` | 检索结果为空 | full | 0.0 | `runs/3e367108629c4aa2ab2dd43ca2fc7951.json` |
| a1 有记忆 | `mock/scripted-v1` | 检索到 lesson 21483af207d346468bcc710ef7232082 | compact | 1.0 | `runs/2bc447a7110a4327908c604127494656.json` |

无记忆与有记忆的得分对比为 1.0 与 1.0。两条 compact 运行使用相同的 config version 2、top_k 3 和上下文预算 220。

来源：无记忆命令 `.venv/bin/python -m harness.eval.runner --task a1 --model mock --no-memory --context-policy compact --context-budget 220`，trace `runs/4fa60b918bfd4632986bb4037273b14c.json`；有记忆命令 `.venv/bin/python -m harness.eval.runner --task a1 --model mock --context-policy compact --context-budget 220 --memory-db runs/stage1-memory.sqlite3`，trace `runs/2bc447a7110a4327908c604127494656.json`。

## 失败归因

full-history trace 在第 2 步超过预算，事件字段为 `tokens_before=224`、`tokens_after=224`、`budget=220`，失败原因是 `context_budget_exceeded`。当时没有生成 `output.json`，四项 verifier 检查均为 false。

有记忆 compact trace 的第 2 步从 307 个近似 token 压到 218，删除 2 条历史消息并保留检索 lesson。该次得分为 1.0。无记忆 compact 得分也为 1.0，当前 a1 数据没有显示加记忆提高分数。所有运行都使用 Mock，不能据此推断真实模型表现。

## 下一步

增加同类别迁移任务和不同类别负例，检查 lesson 检索是否准确。接入真实模型后重复相同快照、预算和任务设置，并单独记录真实模型结果。

测试命令 `.venv/bin/python -m pytest` 输出 `11 passed in 0.69s`。这次运行只验证本地测试，不生成任务 trace。
