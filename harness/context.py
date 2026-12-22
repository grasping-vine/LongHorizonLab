"""Assemble prompts under an explicit token budget with atomic tool history."""

import json
from typing import Any, Dict, List, Mapping, Optional, Tuple

from harness.tokenizer import count_messages


def lesson_message(lessons: List[Mapping[str, Any]]) -> str:
    """Render retrieved lesson text in a stable, auditable form."""
    if not lessons:
        return "No matching episodic lessons were retrieved."
    lines = ["Retrieved lessons"]
    for lesson in lessons:
        lines.append("- lesson_id={lesson_id}; category={category}; failure_mode={failure_mode}; advice={advice}; evidence_trace_id={evidence_trace_id}; version={version}".format(**lesson))
    return "\n".join(lines)


def skill_message(skills: List[Mapping[str, Any]]) -> str:
    """Render retrieved skills and their reusable action templates."""
    if not skills:
        return "No matching skills were retrieved."
    lines = ["Retrieved skills. If you apply one, include its exact skill_name in the action JSON."]
    for skill in skills:
        values = dict(skill)
        values["steps_template"] = json.dumps(skill["steps_template"], ensure_ascii=False)
        lines.append("- skill_id={skill_id}; skill_name={name}; category={category}; description={description}; preconditions={preconditions}; steps_template={steps_template}; success_count={success_count}".format(**values))
    return "\n".join(lines)


def _valid_tool_history(history: List[Mapping[str, Any]]) -> List[Dict[str, Any]]:
    """Drop malformed/orphan tool messages and preserve only complete call groups."""
    result: List[Dict[str, Any]] = []
    index = 0
    while index < len(history):
        message = dict(history[index])
        if message.get("role") == "tool":
            index += 1
            continue
        calls = message.get("tool_calls") if message.get("role") == "assistant" else None
        if not calls:
            result.append(message)
            index += 1
            continue
        ids = {call.get("id") for call in calls if isinstance(call, dict) and call.get("id")}
        replies: List[Dict[str, Any]] = []
        seen = set()
        cursor = index + 1
        while cursor < len(history) and history[cursor].get("role") == "tool":
            reply = dict(history[cursor])
            call_id = reply.get("tool_call_id")
            if call_id not in ids or call_id in seen:
                break
            replies.append(reply)
            seen.add(call_id)
            cursor += 1
        if ids and seen == ids:
            result.extend([message] + replies)
            index = cursor
        else:
            index += 1
    return result


def _units(history: List[Dict[str, Any]]) -> List[List[Dict[str, Any]]]:
    units: List[List[Dict[str, Any]]] = []
    index = 0
    while index < len(history):
        item = history[index]
        if item.get("role") == "assistant" and item.get("tool_calls"):
            ids = {call["id"] for call in item["tool_calls"]}
            group = [item]
            index += 1
            while index < len(history) and history[index].get("role") == "tool" and history[index].get("tool_call_id") in ids:
                group.append(history[index]); index += 1
            units.append(group)
        else:
            units.append([item]); index += 1
    return units


def validate_openai_messages(messages: List[Mapping[str, Any]]) -> bool:
    """Check OpenAI-compatible tool call/result pairing in chat messages."""
    outstanding = set()
    for message in messages:
        role = message.get("role")
        if role == "tool":
            call_id = message.get("tool_call_id")
            if not call_id or call_id not in outstanding:
                return False
            outstanding.remove(call_id)
        elif role == "assistant" and message.get("tool_calls"):
            if outstanding:
                return False
            for call in message["tool_calls"]:
                call_id = call.get("id") if isinstance(call, dict) else None
                if not call_id or call_id in outstanding:
                    return False
                outstanding.add(call_id)
            if not outstanding:
                return False
        elif outstanding:
            return False
    return not outstanding


def _tokens(messages: List[Mapping[str, Any]], model: Optional[str]) -> Tuple[int, str]:
    return count_messages(messages, model)


def assemble_context(system_prompt: str, goal: str, lessons: List[Mapping[str, Any]],
                     history: List[Mapping[str, Any]], budget: int,
                     compress_history: bool = True,
                     skills: Optional[List[Mapping[str, Any]]] = None,
                     model: Optional[str] = None
                     ) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Trim complete oldest history units, retaining goal and retrieved memory."""
    if budget < 1:
        raise ValueError("Context budget must be positive")
    lesson_text = lesson_message(lessons)
    base_system = system_prompt + "\n\n" + lesson_text + "\n\n" + skill_message(skills or [])
    retained = _valid_tool_history([dict(m) for m in history])
    original = [{"role": "system", "content": base_system}, {"role": "user", "content": goal}] + retained
    before, counter = _tokens(original, model)
    dropped = 0
    def build(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        return [{"role": "system", "content": base_system}, {"role": "user", "content": goal}] + items
    messages = build(retained)
    while compress_history and _tokens(messages, model)[0] > budget and retained:
        groups = _units(retained)
        removed = groups.pop(0)
        dropped += len(removed)
        retained = [item for group in groups for item in group]
        messages = build(retained)
    after, counter = _tokens(messages, model)
    meta = {"tokens_before": before, "tokens_after": after, "history_messages_dropped": dropped,
            "compressed": before > after, "budget": budget, "context_exceeds_budget": after > budget,
            "token_counter": counter, "tool_history_valid": validate_openai_messages(messages[2:])}
    return messages, meta


def render_prompt(messages: List[Mapping[str, Any]]) -> str:
    """Render message bodies for trace evidence and model input comparison."""
    return json.dumps(messages, ensure_ascii=False, indent=2)
