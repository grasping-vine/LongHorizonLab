"""Bounded observe, act, and record loop with recoverable parse failures."""

from dataclasses import asdict
import json
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Tuple

from harness.llm.base import LLM
from harness.logging.trace import TraceWriter
from harness.context import assemble_context, render_prompt
from harness.memory.retrieval import retrieve
from harness.memory.skills import retrieve_skills
from harness.memory.store import MemoryStore
from harness.models import RunConfig, Step, Task, Trace
from harness.tokenizer import count_text
from harness.tools.files import read_file, write_file
from harness.tools.python import execute_python


SYSTEM_PROMPT = (
    'Return one JSON object with "action" and "arguments". '
    'Available actions are read_file(path), write_file(path, content), '
    'python(code), and finish(message). Include skill_name only when applying a retrieved skill. '
    'Tool paths are relative to the task directory. '
    'After completing the goal, call finish. The verifier assigns the final score.'
)


def parse_action(response: str) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    """Accept fenced or prefixed JSON and report any recovery in parse_error."""
    error = None
    try:
        value = json.loads(response)
    except json.JSONDecodeError as exc:
        error = "Recovered wrapped JSON: " + str(exc)
        value = None
        decoder = json.JSONDecoder()
        for position, character in enumerate(response):
            if character == "{":
                try:
                    candidate, _ = decoder.raw_decode(response[position:])
                except json.JSONDecodeError:
                    continue
                if isinstance(candidate, dict) and "action" in candidate:
                    value = candidate
                    break
        if value is None:
            return None, "Invalid JSON action: " + str(exc)
    if not isinstance(value, dict):
        return None, "Action must be a JSON object"
    if not isinstance(value.get("action"), str):
        return None, "action must be a string"
    if not isinstance(value.get("arguments"), dict):
        return None, "arguments must be an object"
    return value, error


def dispatch(action: Dict[str, Any], workspace: Path, config: RunConfig) -> Dict[str, Any]:
    """Execute a validated action and turn tool errors into observations."""
    name, arguments = action["action"], action["arguments"]
    budget = config.budget
    try:
        if name == "read_file":
            return read_file(workspace, arguments["path"], budget.max_output_chars)
        if name == "write_file":
            return write_file(workspace, arguments["path"], arguments["content"])
        if name == "python":
            return execute_python(workspace, arguments["code"],
                                  budget.tool_timeout_seconds, budget.max_output_chars)
        if name == "finish":
            return {"ok": True, "message": arguments.get("message", "")}
        return {"ok": False, "error": "Unknown action: " + name}
    except (OSError, TypeError, KeyError, ValueError) as exc:
        return {"ok": False, "error": type(exc).__name__ + ": " + str(exc)}


def run_loop(task: Task, model: LLM, workspace: Path, config: RunConfig,
             trace: Trace, writer: TraceWriter, memory: MemoryStore) -> Trace:
    """Run with retrieved episodic context and bounded interaction history."""
    history: List[Mapping[str, str]] = []
    lessons = retrieve(memory, task.category, task.goal, config.top_k, trace.scope)
    skills = (retrieve_skills(memory, task.category, task.goal, config.top_k)
              if config.skills_enabled else [])
    trace.retrieved_lessons = lessons
    trace.retrieved_skills = skills
    writer.event("loop_started", config=asdict(config))
    for index in range(1, task.max_steps + 1):
        messages, context_info = assemble_context(
            SYSTEM_PROMPT, task.goal, lessons, history, config.budget.context_tokens,
            compress_history=config.context_policy == "compact", skills=skills,
            model=getattr(model, "model", None))
        prompt_text = render_prompt(messages)
        trace.prompt_messages = [dict(message) for message in messages]
        trace.token_counter = context_info["token_counter"]
        trace.context_events.append({"step": index, "prompt": prompt_text,
                                     **context_info})
        writer.event("context_assembled", step=index, prompt=prompt_text, **context_info)
        input_tokens = context_info["tokens_after"]
        if context_info.get("context_exceeds_budget") or input_tokens > config.budget.context_tokens:
            trace.status, trace.failure_mode = "failed", "context_budget_exceeded"
            writer.event("context_budget_exceeded", step=index, tokens_before=context_info["tokens_before"],
                         tokens_after=input_tokens, budget=config.budget.context_tokens)
            break
        if trace.token_used + input_tokens >= config.budget.run_tokens:
            trace.status, trace.failure_mode = "failed", "token_budget_exceeded"
            break
        try:
            response = model.generate(messages)
            if not isinstance(response, str):
                raise TypeError("Model response must be text")
        except Exception as exc:
            trace.status, trace.failure_mode = "failed", "model_error"
            writer.event("model_error", error=type(exc).__name__ + ": " + str(exc))
            break
        usage = getattr(model, "last_usage", None)
        if isinstance(usage, dict):
            trace.api_usage.append({"call_type": "action", **usage})
        api_tokens = usage.get("total_tokens") if isinstance(usage, dict) else None
        if isinstance(api_tokens, int) and api_tokens >= 0:
            tokens = api_tokens
            trace.token_accounting = (
                "api_total_tokens" if not trace.token_used
                or trace.token_accounting == "api_total_tokens"
                else "mixed_api_and_estimated"
            )
        else:
            response_tokens, response_counter = count_text(response, getattr(model, "model", None))
            trace.token_counter = response_counter
            tokens = input_tokens + response_tokens
            trace.token_accounting = response_counter
            if trace.api_usage:
                trace.token_accounting = "mixed_api_and_estimated"
        trace.token_used += tokens
        action, parse_error = parse_action(response)
        if action and isinstance(action.get("skill_name"), str):
            matched = next((skill for skill in skills
                            if skill["name"] == action["skill_name"]), None)
            if matched:
                if not any(call["skill_id"] == matched["skill_id"]
                           for call in trace.skill_calls):
                    call = {"skill_id": matched["skill_id"],
                            "skill_name": matched["name"], "step": index,
                            "activation": "model_declared"}
                    trace.skill_calls.append(call)
                    writer.event("skill_called", **call)
        if trace.token_used > config.budget.run_tokens:
            observation = {"ok": False, "error": "Token budget exhausted before action"}
            trace.status, trace.failure_mode = "failed", "token_budget_exceeded"
        elif action is None:
            observation = {"ok": False, "error": parse_error,
                           "instruction": "Return a JSON object with action and arguments"}
        else:
            observation = dispatch(action, workspace, config)
        step = Step(index, response, action, observation, tokens, parse_error)
        trace.steps.append(step)
        writer.event("step", **asdict(step))
        if trace.status == "failed":
            break
        history.extend([{"role": "assistant", "content": response},
                        {"role": "user", "content": json.dumps(observation)}])
        memory.add_working(task.id, task.category,
                           json.dumps({"response": response, "observation": observation},
                                      ensure_ascii=False))
        if action is not None and action["action"] == "finish":
            trace.status = "finished"
            break
    else:
        trace.status, trace.failure_mode = "failed", "max_steps_exceeded"
    trace.failure_reason = trace.failure_mode
    writer.event("loop_ended", status=trace.status, failure_mode=trace.failure_mode,
                 failure_reason=trace.failure_reason, token_used=trace.token_used)
    return trace
