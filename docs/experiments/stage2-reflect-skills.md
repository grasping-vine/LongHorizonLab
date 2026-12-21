# 阶段 2 实验记录：结构化复盘、技能库与迁移

## 任务与运行条件

任务清单为 a1、a2、a3（file），b1、b2（codefix），c1、c2（research），t1（file 迁移）和 t2（codefix 迁移）。前 7 个 task.json 的 split 为 dev，两个迁移任务为 val。来源命令为下方两轮 batch 命令，完整 trace 路径列在对比表。

模型来源均为 `mock/scripted-v2`。所有 token 计数都使用 UTF-8 字节估算。

pytest 命令 `.venv/bin/pytest` 的 stdout 为 `20 passed in 1.00s`。

## 两轮 dev 对比

基线命令：`.venv/bin/python -m harness.eval.batch --mode baseline --split dev --memory-db runs/stage2-final-evidence.sqlite3 --report-json runs/stage2-final-round1.json`

带记忆和 skill 命令：`.venv/bin/python -m harness.eval.batch --mode memory --split dev --memory-db runs/stage2-final-evidence.sqlite3 --report-json runs/stage2-final-round2.json`

| 任务 | 基线得分 / 步数 / token | 带记忆和 skill 得分 / 步数 / token | 基线 trace | 第二轮 trace |
|---|---:|---:|---|---|
| a1 | 1.0 / 3 / 892 | 1.0 / 3 / 2230 | `runs/stage2/e2019446f7c3426daa1dbc988b4339dd.json` | `runs/stage2/51953a3d68cb4043ab15e303a483284b.json` |
| a2 | 0.0 / 1 / 149 | 1.0 / 3 / 2124 | `runs/stage2/d7e2d8b49a3f42208dbfd4ee313cf436.json` | `runs/stage2/b8c7f93e8d7f48d0ae2b97c1d5ff51eb.json` |
| a3 | 1.0 / 3 / 834 | 1.0 / 3 / 2547 | `runs/stage2/975e4c193ce448f1bfb79ed5e2becbd6.json` | `runs/stage2/8d460cf0b4a54f1aac40883b45728fd0.json` |
| b1 | 1.0 / 3 / 676 | 1.0 / 3 / 1807 | `runs/stage2/67c98e7bd58847f6846cb0f169c50ddd.json` | `runs/stage2/97e298ee22de4ebe865bf274b0f0d255.json` |
| b2 | 1.0 / 3 / 648 | 1.0 / 3 / 1956 | `runs/stage2/5ee2d98b12344cbe96fdeb44fdbf690c.json` | `runs/stage2/66ae2ede4af14346a4501d4b45cbaa4b.json` |
| c1 | 1.0 / 4 / 941 | 1.0 / 4 / 2054 | `runs/stage2/93c64861dffa4afabc49f71f5bfa4068.json` | `runs/stage2/67083f2320714d92919d6937949c61f3.json` |
| c2 | 0.6666666666666666 / 4 / 939 | 1.0 / 4 / 2286 | `runs/stage2/2e235e69c8854c498fa164c237237231.json` | `runs/stage2/cba19b0abc5a4586a852c1eceead32f9.json` |

基线均分为 `0.8095238095238095`，平均步数为 `3.0`，平均 token 为 `725.5714285714286`，总 token 为 `5079`。第二轮均分为 `1.0`，平均步数为 `3.2857142857142856`，平均 token 为 `2143.4285714285716`，总 token 为 `15004`。汇总来自两条命令、两个 report JSON 和表中的 14 个 trace。

## 结构化复盘分布

| 轮次 | none | wrong_tool_order | parse_error | verifier_failed | context_budget_exceeded | timeout |
|---|---:|---:|---:|---:|---:|---:|
| 基线 dev | 4 | 1 | 1 | 1 | 0 | 0 |
| 第二轮 dev | 6 | 0 | 1 | 0 | 0 | 0 |

基线 wrong_tool_order 来自 a2 trace `runs/stage2/d7e2d8b49a3f42208dbfd4ee313cf436.json`；parse_error 来自 b1 trace `runs/stage2/67c98e7bd58847f6846cb0f169c50ddd.json`；verifier_failed 来自 c2 trace `runs/stage2/2e235e69c8854c498fa164c237237231.json`。四个 none trace 为 a1、a3、b2、c1，路径见两轮对比表。第二轮的 parse_error 来自 b1 trace `runs/stage2/97e298ee22de4ebe865bf274b0f0d255.json`，另外 6 个 trace 的 reflection failure_mode 为 none。

所有 Mock lesson 都写入 `generated_by=mock`。b1 trace 保存 parser fallback 记录和 `reflection_raw_output`。

## 迁移任务结果

基线命令：`.venv/bin/python -m harness.eval.batch --mode baseline --tasks t1,t2 --memory-db runs/stage2-final-transfer-baseline.sqlite3 --report-json runs/stage2-final-transfer-baseline.json`

带记忆命令：`.venv/bin/python -m harness.eval.batch --mode memory --tasks t1,t2 --memory-db runs/stage2-final-evidence.sqlite3 --report-json runs/stage2-final-transfer-memory.json`

| 任务 | 基线得分 / 步数 / token | 带记忆得分 / 步数 / token | 基线 trace | 带记忆 trace |
|---|---:|---:|---|---|
| t1 | 0.0 / 1 / 154 | 1.0 / 3 / 2541 | `runs/stage2/9747c33e69234751a558b2da272f4fe3.json` | `runs/stage2/839d27b6bb3a438eafd8f0a4ef034fa5.json` |
| t2 | 0.6666666666666666 / 2 / 340 | 1.0 / 3 / 1947 | `runs/stage2/801fb57e59394f56aa610dfc9230f136.json` | `runs/stage2/eaa4792aeba945ad8575a18f41704a24.json` |

t1 带记忆 trace `runs/stage2/839d27b6bb3a438eafd8f0a4ef034fa5.json` 命中 a2 trace `runs/stage2/d7e2d8b49a3f42208dbfd4ee313cf436.json` 的 wrong_tool_order lesson，原文为 `Read the relevant source before changing files, write the result, and verify it before calling finish.`。t1 trace 记录调用的 skill 原文如下。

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

t2 带记忆 trace `runs/stage2/eaa4792aeba945ad8575a18f41704a24.json` 命中 b1 trace `runs/stage2/97e298ee22de4ebe865bf274b0f0d255.json` 的 codefix parse_error lesson，原文为 `Return each tool action as one valid JSON object with action and arguments.`。trace 记录调用的 skill 原文如下。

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

## 类别不匹配探针

命令：`.venv/bin/python -m harness.eval.batch --mode mismatch --tasks c1 --memory-db runs/stage2-final-evidence.sqlite3 --report-json runs/stage2-final-mismatch.json`

探针 trace 为 `runs/stage2/3df55d3cea154201a26b9c0bbd634035.json`。其中 `retrieval_probe=category_mismatch`，lesson 和 skill 命中列表均为空。命令 stdout 记录 false positive lesson 为 `0`、false positive skill 为 `0`，c1 得分为 `1.0`。

## skill 未提升得分的记录

a1 基线与第二轮得分都是 `1.0`，步数都是 `3`；第二轮记录调用 `a1-verified-workflow`。token 从 `892` 增至 `2230`。来源是两轮 batch 命令和 a1 trace `runs/stage2/e2019446f7c3426daa1dbc988b4339dd.json`、`runs/stage2/51953a3d68cb4043ab15e303a483284b.json`。

## 真实模型状态

当前环境中的 `OPENAI_BASE_URL`、`OPENAI_API_KEY`、`OPENAI_MODEL` 均未设置，没有真实模型 a1/b1 trace，也没有真实模型生成的 lesson 原文或原始输出。真实模型入口为 `python -m harness.eval.real_pair`，凭据配置后才会生成这些证据。

Mock 失败路径由脚本预置，Mock 成功动作读取 prompt 中是否含有 skill。表中迁移得分用于验证检索、注入、调用和 verifier 链路，不代表真实模型经验迁移结论。
