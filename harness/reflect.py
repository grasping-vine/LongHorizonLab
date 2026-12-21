"""Deterministic lesson creation from observed failed traces."""

from typing import Any, Dict

from harness.memory.store import MemoryStore
from harness.models import Task, Trace


def reflect_context_failure(task: Task, trace: Trace, store: MemoryStore) -> Dict[str, Any]:
    """Record a reusable history-compression lesson after a real budget failure."""
    if trace.failure_mode != "context_budget_exceeded":
        raise ValueError("Trace did not fail because of the context budget")
    advice = (
        "For file tasks using input.json and output.json, deduplicate and sort records. "
        "Keep the task goal and lesson, then remove oldest assistant and tool-result "
        "history before the next model call."
    )
    return store.add_lesson(
        category=task.category,
        failure_mode=trace.failure_mode,
        advice=advice,
        evidence_trace_id=trace.trace_id,
        confidence=1.0,
        task_id=task.id,
    )
