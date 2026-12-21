"""Run task rounds and report per-task metrics and reflection provenance."""

import argparse
from collections import Counter
import json
from pathlib import Path
import statistics
import tempfile
from typing import Any, Dict, List, Optional

from harness.eval.runner import ROOT, run_task
from harness.llm.mock import MockLLM
from harness.memory.retrieval import keywords
from harness.memory.store import MemoryStore
from harness.models import Budget, RunConfig


def task_ids(split: Optional[str], requested: Optional[List[str]]) -> List[str]:
    """Read task definitions and return a deterministic list of task IDs."""
    if requested:
        return requested
    result = []
    for definition in sorted((ROOT / "tasks").glob("*/task.json")):
        data = json.loads(definition.read_text(encoding="utf-8"))
        if split is None or data.get("split") == split:
            result.append(data["id"])
    return result


def mismatch_snapshot(directory: Path, task_id: str) -> None:
    """Create overlapping decoys under a category that cannot match the task."""
    task = json.loads((ROOT / "tasks" / task_id / "task.json").read_text(encoding="utf-8"))
    store = MemoryStore(directory / "memory.sqlite3")
    other = "codefix" if task["category"] != "codefix" else "research"
    query = task["goal"]
    store.add_lesson(other, "wrong_tool_order", query, "mismatch-decoy-trace", 1.0, "decoy")
    store.add_skill({"name": "category-mismatch-decoy", "category": other,
                     "description": query, "steps_template": [
                         {"action": "read_file", "arguments": {"path": "input.json"}}],
                     "preconditions": "Deliberately mismatched category"},
                    sorted(keywords(query).union({other})))
    store.export_snapshot(directory / "snapshot")


def run_round(mode: str, ids: List[str], memory_database: Path,
              output_dir: Path, mismatch_probe: bool = False) -> Dict[str, Any]:
    """Run one baseline/memory round, or one category-mismatch probe."""
    rows = []
    with tempfile.TemporaryDirectory(prefix="lhl-mismatch-") as temporary:
        memory_snapshot = None
        mismatch_database = None
        if mismatch_probe:
            probe_root = Path(temporary)
            mismatch_snapshot(probe_root, ids[0])
            memory_snapshot = probe_root / "snapshot"
            mismatch_database = probe_root / "probe-results.sqlite3"
        config = RunConfig(
            version=3,
            top_k=0 if mode == "baseline" else 3,
            budget=Budget(context_tokens=8192, run_tokens=32768),
            context_policy="compact",
            skills_enabled=mode == "memory" or mismatch_probe,
        )
        for task_id in ids:
            result = run_task(
                task_id, MockLLM(task_id), config, output_dir,
                memory_snapshot=memory_snapshot if mismatch_probe else None,
                memory_database=mismatch_database or memory_database,
                retrieval_probe="category_mismatch" if mismatch_probe else None,
            )
            rows.append({
                "task_id": task_id,
                "score": result["score"],
                "steps": result["steps"],
                "token_used": result["token_used"],
                "failure_mode": result["reflection"]["failure_mode"]
                if result["reflection"] else result["failure_mode"],
                "model_source": result["model_source"],
                "retrieved_lessons": [
                    {"failure_mode": lesson["failure_mode"],
                     "evidence_trace_id": lesson["evidence_trace_id"]}
                    for lesson in result["retrieved_lessons"]
                ],
                "retrieved_skills": [
                    skill["name"]
                    for skill in result["retrieved_skills"]
                ],
                "skill_calls": [call["skill_name"] for call in result["skill_calls"]],
                "trace_path": result["trace_path"],
            })
    scores = [row["score"] for row in rows]
    steps = [row["steps"] for row in rows]
    total_tokens = sum(row["token_used"] for row in rows)
    distribution = dict(sorted(Counter(
        row["failure_mode"] for row in rows if row["failure_mode"]
    ).items()))
    return {
        "mode": "category_mismatch_probe" if mismatch_probe else mode,
        "model_source": "mock/scripted-v2",
        "rows": rows,
        "mean_score": statistics.fmean(scores) if scores else 0.0,
        "average_steps": statistics.fmean(steps) if steps else 0.0,
        "total_tokens": total_tokens,
        "average_tokens": statistics.fmean(row["token_used"] for row in rows) if rows else 0.0,
        "failure_mode_distribution": distribution,
        "false_positive_lessons": sum(bool(row["retrieved_lessons"]) for row in rows)
        if mismatch_probe else None,
        "false_positive_skills": sum(bool(row["retrieved_skills"]) for row in rows)
        if mismatch_probe else None,
    }


def main() -> int:
    """Print a machine-readable per-task result table for one evaluation round."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["baseline", "memory", "mismatch"], required=True)
    parser.add_argument("--split", choices=["dev", "val"])
    parser.add_argument("--tasks", help="Comma-separated explicit task IDs")
    parser.add_argument("--memory-db", type=Path, default=ROOT / "runs" / "stage2-memory.sqlite3")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "runs" / "stage2")
    parser.add_argument("--report-json", type=Path)
    arguments = parser.parse_args()
    ids = task_ids(arguments.split, arguments.tasks.split(",") if arguments.tasks else None)
    if arguments.mode == "mismatch" and len(ids) != 1:
        parser.error("mismatch mode requires exactly one task")
    result = run_round(arguments.mode, ids, arguments.memory_db,
                       arguments.output_dir, arguments.mode == "mismatch")
    if arguments.report_json:
        arguments.report_json.parent.mkdir(parents=True, exist_ok=True)
        arguments.report_json.write_text(
            json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
