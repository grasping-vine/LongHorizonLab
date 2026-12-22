"""Structured trace reflection with scripted and model-generated lessons."""

import json
import math
from typing import Any, Dict, Mapping

from harness.llm.base import LLM
from harness.memory.store import MemoryStore
from harness.models import Task, Trace
from harness.tokenizer import count_messages, count_text


FAILURE_MODES = {
    "context_budget_exceeded", "wrong_tool_order", "parse_error",
    "verifier_failed", "timeout", "none",
}

_PRESET_ADVICE = {
    "context_budget_exceeded": (
        "Keep the task goal and lesson. Remove oldest history before the next call."
    ),
    "wrong_tool_order": (
        "Read the relevant source before changing files, write the result, and "
        "verify it before calling finish."
    ),
    "parse_error": (
        "Return each tool action as one valid JSON object with action and arguments."
    ),
    "verifier_failed": (
        "Read the verifier requirements and compare the produced output with them "
        "before calling finish."
    ),
    "timeout": (
        "Use bounded, targeted tool operations and inspect partial output before retrying."
    ),
    "none": (
        "Keep the verified tool order and inspect the verifier result before finishing."
    ),
}


def classify_failure(task: Task, trace: Trace) -> str:
    """Classify observed trace evidence using a stable priority order."""
    if any(step.observation.get("timed_out") for step in trace.steps):
        return "timeout"
    if any(step.parse_error for step in trace.steps):
        return "parse_error"
    if trace.failure_reason == "context_budget_exceeded":
        return "context_budget_exceeded"
    actions = [step.action.get("action") for step in trace.steps if step.action]
    if actions and actions[0] == "finish" and not any(
            action in {"read_file", "python", "write_file"} for action in actions[:-1]):
        return "wrong_tool_order"
    if trace.score < 1.0:
        return "verifier_failed"
    return "none"


def _lesson_prompt(task: Task, trace: Trace, failure_mode: str) -> str:
    """Build a compact reflection request from serialized trace evidence."""
    compact_steps = [{"action": step.action, "observation": step.observation,
                      "parse_error": step.parse_error} for step in trace.steps]
    evidence = {"task_id": task.id, "category": task.category,
                "goal": task.goal, "score": trace.score,
                "failure_mode": failure_mode, "steps": compact_steps}
    return (
        "Read this task trace and return only a JSON object with fields "
        "failure_mode, category, advice, confidence. failure_mode must be one of "
        + ", ".join(sorted(FAILURE_MODES)) + ". Advice must be reusable for related tasks.\n"
        + json.dumps(evidence, ensure_ascii=False)
    )


def _parse_lesson(raw: str, task: Task, trace: Trace,
                  fallback_mode: str) -> Dict[str, Any]:
    """Parse a model response and bind it to the current trace evidence."""
    decoder = json.JSONDecoder()
    value = None
    for position, character in enumerate(raw):
        if character != "{":
            continue
        try:
            candidate, _ = decoder.raw_decode(raw[position:])
        except json.JSONDecodeError:
            continue
        if isinstance(candidate, dict):
            value = candidate
            break
    if not isinstance(value, dict):
        raise ValueError("Model reflection returned invalid JSON")
    mode = value.get("failure_mode", fallback_mode)
    category = value.get("category", task.category)
    advice = value.get("advice")
    confidence = value.get("confidence", 0.5)
    if mode not in FAILURE_MODES or category != task.category or not isinstance(advice, str):
        raise ValueError("Model reflection did not satisfy the structured lesson schema")
    if (isinstance(confidence, bool) or not isinstance(confidence, (int, float))
            or not math.isfinite(confidence)):
        raise ValueError("Lesson confidence must be finite and numeric")
    return {"failure_mode": mode, "category": category, "advice": advice,
            "evidence_trace_id": trace.trace_id,
            "confidence": max(0.0, min(1.0, float(confidence))),
            "generated_by": "model", "task_id": task.id}


def reflect_task(task: Task, trace: Trace, store: MemoryStore,
                 model: LLM) -> Dict[str, Any]:
    """Create and persist a structured lesson using Mock presets or a real call."""
    failure_mode = classify_failure(task, trace)
    if model.model_source.startswith("mock/"):
        lesson = {"failure_mode": failure_mode, "category": task.category,
                  "advice": _PRESET_ADVICE[failure_mode],
                  "evidence_trace_id": trace.trace_id, "confidence": 1.0,
                  "generated_by": "mock", "task_id": task.id}
        trace.reflection_raw_output = json.dumps(lesson, ensure_ascii=False)
    else:
        messages = [
            {"role": "system", "content": "You produce concise, evidence-based reusable lessons."},
            {"role": "user", "content": _lesson_prompt(task, trace, failure_mode)},
        ]
        raw = model.generate(messages)
        trace.reflection_raw_output = raw
        lesson = _parse_lesson(raw, task, trace, failure_mode)
        usage = getattr(model, "last_usage", None)
        if isinstance(usage, dict):
            trace.api_usage.append({"call_type": "reflection", **usage})
        total = usage.get("total_tokens") if isinstance(usage, dict) else None
        if isinstance(total, int) and total >= 0:
            trace.token_used += total
            if trace.token_accounting in {"local", "utf8_div4", "tiktoken"}:
                trace.token_accounting = "api_total_tokens"
            elif trace.token_accounting != "api_total_tokens":
                trace.token_accounting = "mixed_api_and_estimated"
        else:
            prompt_tokens, counter = count_messages(messages, getattr(model, "model", None))
            output_tokens, _ = count_text(raw, getattr(model, "model", None))
            trace.token_counter = counter
            trace.token_used += prompt_tokens + output_tokens
            trace.token_accounting = (
                counter if not trace.api_usage
                else "mixed_api_and_estimated"
            )
    persisted = store.add_reflection({**lesson, "scope": trace.scope})
    trace.redaction_count = persisted["redaction_count"]
    trace.reflection = persisted
    return persisted
