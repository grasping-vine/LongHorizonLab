# Long-Horizon RSI / Agent harness 阶段 2 结构化复盘、技能与迁移

## 问题

阶段 1 只按上下文失败写固定 lesson，无法分别记录工具顺序、解析和验证问题，也没有可调用的成功轨迹技能。阶段 2 加入结构化复盘、技能抽象和迁移任务。真实模型运行仍待凭据配置。

本阶段所有已完成任务运行均为 Mock `mock/scripted-v2`。开发集基线均分为 `0.8095238095238095`，带记忆和 skill 后为 `1.0`。来源命令为两条 dev batch 命令，逐任务 trace 见运行结果表。

## 设计

任务结束时从 trace 分类 failure mode。Mock 使用预置 lesson 并标记 `generated_by=mock`。真实模型会收到 trace 摘要并实际生成结构化 lesson，原始输出将存入 `reflection_raw_output`。

成功且步数不超过阈值的轨迹会抽象成带占位符的 skill 模板。检索先按 category 过滤，再按关键词重合排序。模型在动作 JSON 中给出匹配的 `skill_name` 时，trace 记录 skill call。

Mock 对 a2、t1、t2 的无 skill 路径和 c2 的无 skill 输出使用预置失败分支。这些数据验证经验检索链路和执行记录，不能单独证明真实模型学会迁移。

## 代码/命令

测试命令为 `.venv/bin/pytest`。原始 stdout 为 `20 passed in 1.00s`。

开发集两轮命令如下。

```bash
.venv/bin/python -m harness.eval.batch --mode baseline --split dev --memory-db runs/stage2-final-evidence.sqlite3 --report-json runs/stage2-final-round1.json
.venv/bin/python -m harness.eval.batch --mode memory --split dev --memory-db runs/stage2-final-evidence.sqlite3 --report-json runs/stage2-final-round2.json
```

迁移对照命令如下。

```bash
.venv/bin/python -m harness.eval.batch --mode baseline --tasks t1,t2 --memory-db runs/stage2-final-transfer-baseline.sqlite3 --report-json runs/stage2-final-transfer-baseline.json
.venv/bin/python -m harness.eval.batch --mode memory --tasks t1,t2 --memory-db runs/stage2-final-evidence.sqlite3 --report-json runs/stage2-final-transfer-memory.json
```

误检探针命令为 `.venv/bin/python -m harness.eval.batch --mode mismatch --tasks c1 --memory-db runs/stage2-final-evidence.sqlite3 --report-json runs/stage2-final-mismatch.json`。真实模型汇总入口为 `python -m harness.eval.real_pair`。

## 运行结果

表内每项按得分 / steps / token 排列。每一行的两条 trace 分别来自表头所列的基线和 memory 命令。

| 任务 | 基线 | 带记忆和 skill | 基线 trace | 第二轮 trace |
|---|---:|---:|---|---|
| a1 | 1.0 / 3 / 892 | 1.0 / 3 / 2230 | `runs/stage2/e2019446f7c3426daa1dbc988b4339dd.json` | `runs/stage2/51953a3d68cb4043ab15e303a483284b.json` |
| a2 | 0.0 / 1 / 149 | 1.0 / 3 / 2124 | `runs/stage2/d7e2d8b49a3f42208dbfd4ee313cf436.json` | `runs/stage2/b8c7f93e8d7f48d0ae2b97c1d5ff51eb.json` |
| a3 | 1.0 / 3 / 834 | 1.0 / 3 / 2547 | `runs/stage2/975e4c193ce448f1bfb79ed5e2becbd6.json` | `runs/stage2/8d460cf0b4a54f1aac40883b45728fd0.json` |
| b1 | 1.0 / 3 / 676 | 1.0 / 3 / 1807 | `runs/stage2/67c98e7bd58847f6846cb0f169c50ddd.json` | `runs/stage2/97e298ee22de4ebe865bf274b0f0d255.json` |
| b2 | 1.0 / 3 / 648 | 1.0 / 3 / 1956 | `runs/stage2/5ee2d98b12344cbe96fdeb44fdbf690c.json` | `runs/stage2/66ae2ede4af14346a4501d4b45cbaa4b.json` |
| c1 | 1.0 / 4 / 941 | 1.0 / 4 / 2054 | `runs/stage2/93c64861dffa4afabc49f71f5bfa4068.json` | `runs/stage2/67083f2320714d92919d6937949c61f3.json` |
| c2 | 0.6666666666666666 / 4 / 939 | 1.0 / 4 / 2286 | `runs/stage2/2e235e69c8854c498fa164c237237231.json` | `runs/stage2/cba19b0abc5a4586a852c1eceead32f9.json` |

汇总来源是对应 batch 命令、report JSON 和表内 trace。基线平均步数为 `3.0`，平均 token 为 `725.5714285714286`，总 token 为 `5079`。第二轮平均步数为 `3.2857142857142856`，平均 token 为 `2143.4285714285716`，总 token 为 `15004`。

基线结构化复盘分布为 none `4`、wrong_tool_order `1`、parse_error `1`、verifier_failed `1`。对应 trace 是 `runs/stage2/e2019446f7c3426daa1dbc988b4339dd.json`、`runs/stage2/d7e2d8b49a3f42208dbfd4ee313cf436.json`、`runs/stage2/975e4c193ce448f1bfb79ed5e2becbd6.json`、`runs/stage2/67c98e7bd58847f6846cb0f169c50ddd.json`、`runs/stage2/5ee2d98b12344cbe96fdeb44fdbf690c.json`、`runs/stage2/93c64861dffa4afabc49f71f5bfa4068.json`、`runs/stage2/2e235e69c8854c498fa164c237237231.json`。第二轮分布为 none `6`、parse_error `1`，对应第二轮表中 trace。

迁移对照数据为以下结果。

| 任务 | 基线得分 / steps / token | 带记忆得分 / steps / token | trace |
|---|---:|---:|---|
| t1 | 0.0 / 1 / 154 | 1.0 / 3 / 2541 | `runs/stage2/9747c33e69234751a558b2da272f4fe3.json`；`runs/stage2/839d27b6bb3a438eafd8f0a4ef034fa5.json` |
| t2 | 0.6666666666666666 / 2 / 340 | 1.0 / 3 / 1947 | `runs/stage2/801fb57e59394f56aa610dfc9230f136.json`；`runs/stage2/eaa4792aeba945ad8575a18f41704a24.json` |

t1 的带记忆 trace `runs/stage2/839d27b6bb3a438eafd8f0a4ef034fa5.json` 记录了 lesson 和 skill 命中。lesson 来自 a2 trace `runs/stage2/d7e2d8b49a3f42208dbfd4ee313cf436.json`，原文如下。

> Read the relevant source before changing files, write the result, and verify it before calling finish.

t1 trace 还记录调用 `a2-verified-workflow`。trace 中保存的 skill 为以下原文。

```json
{
  "name": "a2-verified-workflow",
  "category": "file",
  "description": "Read source data, apply the requested transformation, and verify the output.",
  "steps_template": [
    {"action": "read_file", "arguments": {"path": "{{source_file_1}}"}},
    {"action": "python", "arguments": {"code": "{{transform the source data according to the task goal and write the requested output}}"}}
  ],
  "preconditions": "Task category is file and source and output files are declared.",
  "success_count": 1
}
```

来源命令 `.venv/bin/python -m harness.eval.batch --mode memory --tasks t1,t2 --memory-db runs/stage2-final-evidence.sqlite3 --report-json runs/stage2-final-transfer-memory.json`；trace `runs/stage2/839d27b6bb3a438eafd8f0a4ef034fa5.json`。

t2 的带记忆 trace `runs/stage2/eaa4792aeba945ad8575a18f41704a24.json` 命中 b1 生成的 parse_error lesson，来源 trace `runs/stage2/97e298ee22de4ebe865bf274b0f0d255.json`。lesson 原文是 `Return each tool action as one valid JSON object with action and arguments.`。trace 记录调用 `b2-verified-workflow`，skill 原文为以下内容。

```json
{
  "name": "b2-verified-workflow",
  "category": "codefix",
  "description": "Read the faulty source, repair the implementation, and verify behavior.",
  "steps_template": [
    {"action": "read_file", "arguments": {"path": "{{source_file_1}}"}},
    {"action": "python", "arguments": {"code": "{{repair the named function in place and preserve its public interface}}"}}
  ],
  "preconditions": "Task category is codefix and behavior cases define the required repair.",
  "success_count": 2
}
```

来源命令 `.venv/bin/python -m harness.eval.batch --mode memory --tasks t1,t2 --memory-db runs/stage2-final-evidence.sqlite3 --report-json runs/stage2-final-transfer-memory.json`；trace `runs/stage2/eaa4792aeba945ad8575a18f41704a24.json`。

误检探针 trace `runs/stage2/3df55d3cea154201a26b9c0bbd634035.json` 的 `retrieval_probe` 为 `category_mismatch`，lesson 与 skill 命中列表都为空。该命令输出 false positive lesson `0`、false positive skill `0`，得分 `1.0`。

a1 的基线和第二轮得分都是 `1.0`，steps 都是 `3`；第二轮 skill call 记录 `a1-verified-workflow`。token 从 `892` 增到 `2230`。来源为 a1 trace `runs/stage2/e2019446f7c3426daa1dbc988b4339dd.json` 和 `runs/stage2/51953a3d68cb4043ab15e303a483284b.json`。

当前真实模型运行结果为空。`OPENAI_BASE_URL`、`OPENAI_API_KEY`、`OPENAI_MODEL` 尚未设置，所以没有真实模型 a1/b1 得分、token 或 lesson 原始输出。真实模型表项待设置环境变量后用 `python -m harness.eval.real_pair` 生成。

## 反思

Mock 迁移任务的得分从 t1 `0.0`、t2 `0.6666666666666666` 变为两项 `1.0`。两条 memory trace 分别记录调用 a2 与 b2 skill，并命中与此前 wrong_tool_order 和 parse_error 轨迹对应的 lesson。

该结果受 Mock 的预置行为控制。无 skill 时特定任务返回失败动作，检索到 skill 后返回成功动作。因此“经验迁移”在 Mock harness 的检索与调用链路中有记录，真实模型是否会采用这些经验仍未验证。

a1 加入并调用 skill 后得分没有上升，仍为 `1.0`，steps 仍为 `3`，token 从 `892` 增至 `2230`。这里的 token 是 Mock 文本长度估算值。

[待用户确认：配置真实模型凭据并运行 a1、b1 后，真实模型生成的 lesson 原文、原始输出、token 和得分差异是否支持经验迁移。]

## 下一步

配置 `OPENAI_BASE_URL`、`OPENAI_API_KEY`、`OPENAI_MODEL` 后运行 `python -m harness.eval.real_pair`。检查 trace 中的 `api_usage`、`reflection_raw_output`、lesson 与 skill 调用记录，再补充真实模型对照结果。
