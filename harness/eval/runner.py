"""Run root-level task fixtures and emit normalized evaluation records."""

import argparse
from dataclasses import asdict
import json
import math
from pathlib import Path
import sys
import tempfile
from typing import Any, Dict, Optional
from uuid import uuid4

from harness.eval.snapshot import isolated_memory
from harness.llm.base import LLM
from harness.llm.mock import MockLLM
from harness.logging.trace import TraceWriter
from harness.loop import run_loop
from harness.memory.store import MemoryStore
from harness.models import Budget, RunConfig, Task, Trace, VerificationResult
from harness.reflect import reflect_context_failure
from harness.tools.python import run_process


ROOT = Path(__file__).resolve().parents[2]


def verify(script: Path, workspace: Path, config: RunConfig) -> VerificationResult:
    """Validate the verifier protocol, rejecting invalid or unbounded scores."""
    result = run_process([sys.executable, str(script), str(workspace)], workspace,
                         config.budget.tool_timeout_seconds, config.budget.max_output_chars)
    try:
        if not result["ok"] or result["truncated"]:
            raise ValueError("Verifier process failed: " + json.dumps(result))
        payload = json.loads(result["stdout"])
        score = payload["score"]
        if isinstance(score, bool) or not isinstance(score, (int, float)):
            raise ValueError("Verifier score must be numeric")
        if not math.isfinite(score) or not 0 <= score <= 1:
            raise ValueError("Verifier score must be finite and in [0, 1]")
        passed, checks, details = payload["passed"], payload["checks"], payload["details"]
        if type(passed) is not bool or not isinstance(checks, dict) or not checks:
            raise ValueError("Verifier requires passed and nonempty checks")
        if any(type(value) is not bool for value in checks.values()):
            raise ValueError("Verifier checks must be booleans")
        if not isinstance(details, str):
            raise ValueError("Verifier details must be text")
        if passed != (score == 1.0 and all(checks.values())):
            raise ValueError("Verifier passed flag conflicts with score or checks")
        return VerificationResult(float(score), passed, checks, details)
    except (ValueError, TypeError, KeyError) as exc:
        return VerificationResult(0.0, False, {"verifier_protocol": False},
                                  "Verification could not be completed", str(exc))


def run_task(task_id: str = "a1", model: Optional[LLM] = None,
             config: Optional[RunConfig] = None, output_dir: Optional[Path] = None,
             tasks_dir: Optional[Path] = None,
             memory_snapshot: Optional[Path] = None,
             memory_database: Optional[Path] = None) -> Dict[str, Any]:
    """Execute a task against a disposable copy of a persistent memory snapshot."""
    config = config or RunConfig()
    model = model or MockLLM()
    tasks_root = (tasks_dir or ROOT / "tasks").resolve()
    definition = (tasks_root / task_id / "task.json").resolve()
    if tasks_root not in definition.parents:
        raise ValueError("Task id escapes tasks directory")
    task = Task(**json.loads(definition.read_text(encoding="utf-8")))
    if task.id != task_id:
        raise ValueError("Task id differs from task definition")
    task_directory = definition.parent
    scripts = []
    for name in (task.setup, task.verifier):
        script = (task_directory / name).resolve()
        if task_directory not in script.parents or not script.is_file():
            raise ValueError("Task scripts must exist inside their task directory")
        scripts.append(script)
    setup_script, verifier_script = scripts

    temporary_owner = None
    if memory_database is None:
        temporary_owner = tempfile.TemporaryDirectory(prefix="lhl-memory-source-")
        database_path = Path(temporary_owner.name) / "memory.sqlite3"
    else:
        database_path = memory_database.resolve()
    persistent_store = MemoryStore(database_path)
    snapshot_owner = tempfile.TemporaryDirectory(prefix="lhl-snapshot-")
    snapshot_directory = Path(snapshot_owner.name) / "snapshot"
    if memory_snapshot is not None:
        snapshot_directory = memory_snapshot.resolve()
    else:
        persistent_store.export_snapshot(snapshot_directory)

    writer = None
    trace = None
    try:
        with isolated_memory(snapshot_directory) as (memory_id, memory_copy):
            copied_store = MemoryStore(memory_copy / "memory.sqlite3")
            trace = Trace(uuid4().hex, task.id, model.model_source, config.version,
                          memory_id, config.top_k, asdict(config.budget), asdict(config))
            writer = TraceWriter(output_dir or ROOT / "runs", trace)
            writer.event("run_started", memory_isolation="temporary_copy",
                         config=asdict(config))
            try:
                with tempfile.TemporaryDirectory(prefix="lhl-task-") as temporary:
                    workspace = Path(temporary)
                    setup = run_process([sys.executable, str(setup_script), str(workspace)],
                                        workspace, config.budget.tool_timeout_seconds,
                                        config.budget.max_output_chars)
                    writer.event("setup", result=setup)
                    if setup["ok"]:
                        run_loop(task, model, workspace, config, trace, writer, copied_store)
                        trace.verification = verify(verifier_script, workspace, config)
                        trace.score = trace.verification.score
                        if trace.verification.error:
                            trace.status, trace.failure_mode = "failed", "verifier_error"
                        elif trace.status == "finished":
                            trace.status = "passed" if trace.verification.passed else "failed"
                            if not trace.verification.passed:
                                trace.failure_mode = "verification_failed"
                        writer.event("verification", **asdict(trace.verification))
                    else:
                        trace.status, trace.failure_mode = "failed", "setup_error"
                        trace.verification = VerificationResult(
                            0.0, False, {"setup": False}, "Task setup failed", setup["stderr"])
                    copied_store.clear_working(task.id)
            except Exception as exc:
                trace.status, trace.failure_mode = "failed", "runner_error"
                writer.event("runner_error", error=type(exc).__name__ + ": " + str(exc))
            finally:
                trace.failure_reason = trace.failure_mode
                writer.event("run_ended", status=trace.status, score=trace.score,
                             failure_mode=trace.failure_mode,
                             failure_reason=trace.failure_reason)
                writer.save()
        if trace.failure_mode == "context_budget_exceeded" and memory_snapshot is None:
            lesson = reflect_context_failure(task, trace, persistent_store)
            writer.event("lesson_created", lesson=lesson)
    finally:
        snapshot_owner.cleanup()
        if temporary_owner is not None:
            temporary_owner.cleanup()

    return {"task_id": task.id, "trace_id": trace.trace_id,
            "model_source": trace.model_source, "config_version": trace.config_version,
            "memory_snapshot_id": trace.memory_snapshot_id, "top_k": trace.top_k,
            "budget": trace.budget, "config": trace.config, "status": trace.status,
            "score": trace.score, "steps": len(trace.steps),
            "token_used": trace.token_used, "token_accounting": trace.token_accounting,
            "failure_mode": trace.failure_mode, "failure_reason": trace.failure_reason,
            "verification": asdict(trace.verification) if trace.verification else None,
            "retrieved_lessons": trace.retrieved_lessons,
            "context_compression": [
                {key: event[key] for key in ("step", "tokens_before", "tokens_after",
                                             "history_messages_dropped", "compressed", "budget",
                                             "context_exceeds_budget") if key in event}
                for event in trace.context_events
            ],
            "trace_path": str(writer.trace_path.resolve()),
            "events_path": str(writer.events_path.resolve())}


def main() -> int:
    """Expose task evaluation with memory and context-policy controls."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task", default="a1")
    parser.add_argument("--model", choices=["mock"], default="mock")
    parser.add_argument("--inject-error", action="store_true")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "runs")
    parser.add_argument("--memory-snapshot", type=Path)
    parser.add_argument("--memory-db", type=Path, default=ROOT / "runs" / "memory.sqlite3")
    parser.add_argument("--no-memory", action="store_true")
    parser.add_argument("--config-version", type=int, default=2)
    parser.add_argument("--top-k", type=int, default=3)
    parser.add_argument("--context-budget", type=int, default=220)
    parser.add_argument("--run-budget", type=int, default=32768)
    parser.add_argument("--context-policy", choices=["full", "compact"], default="compact")
    parser.add_argument("--mean-drop-threshold", type=float, default=0.05)
    parser.add_argument("--degraded-task-threshold", type=int, default=2)
    arguments = parser.parse_args()
    try:
        config = RunConfig(
            version=arguments.config_version, top_k=arguments.top_k,
            budget=Budget(arguments.context_budget, arguments.run_budget),
            mean_drop_threshold=arguments.mean_drop_threshold,
            degraded_task_threshold=arguments.degraded_task_threshold,
            context_policy=arguments.context_policy,
        )
        summary = run_task(
            arguments.task, MockLLM(arguments.inject_error), config,
            arguments.output_dir, memory_snapshot=arguments.memory_snapshot,
            memory_database=None if arguments.no_memory else arguments.memory_db,
        )
    except (OSError, ValueError, TypeError) as exc:
        print(json.dumps({"status": "error", "error": str(exc)}))
        return 2
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if summary["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
