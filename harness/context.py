"""Assemble prompts under an explicit token budget with history compression."""

import json
from typing import Any, Dict, List, Mapping, Optional, Tuple

from harness.tokenizer import estimate_tokens


def lesson_message(lessons: List[Mapping[str, Any]]) -> str:
    """Render retrieved lesson text in a stable, auditable form."""
    if not lessons:
        return "No matching episodic lessons were retrieved."
    lines = ["Retrieved lessons"]
    for lesson in lessons:
        lines.append(
            "- lesson_id={lesson_id}; category={category}; failure_mode={failure_mode}; "
            "advice={advice}; evidence_trace_id={evidence_trace_id}; "
            "version={version}".format(**lesson)
        )
    return "\n".join(lines)


def skill_message(skills: List[Mapping[str, Any]]) -> str:
    """Render retrieved skills and their reusable action templates."""
    if not skills:
        return "No matching skills were retrieved."
    lines = ["Retrieved skills. If you apply one, include its exact skill_name in the action JSON."]
    for skill in skills:
        template = json.dumps(skill["steps_template"], ensure_ascii=False)
        values = dict(skill)
        values["steps_template"] = template
        lines.append(
            "- skill_id={skill_id}; skill_name={name}; category={category}; "
            "description={description}; preconditions={preconditions}; "
            "steps_template={steps_template}; success_count={success_count}".format(**values)
        )
    return "\n".join(lines)


def message_tokens(messages: List[Mapping[str, str]]) -> int:
    """Count approximate tokens for roles and content in a prompt."""
    return sum(estimate_tokens(message["role"] + ": " + message["content"])
               for message in messages)


def assemble_context(system_prompt: str, goal: str, lessons: List[Mapping[str, Any]],
                     history: List[Mapping[str, str]], budget: int,
                     compress_history: bool = True,
                     skills: Optional[List[Mapping[str, Any]]] = None
                     ) -> Tuple[List[Dict[str, str]], Dict[str, Any]]:
    """Drop oldest interaction messages first while retaining core instructions."""
    if budget < 1:
        raise ValueError("Context budget must be positive")
    lesson_text = lesson_message(lessons)
    base_system = system_prompt + "\n\n" + lesson_text + "\n\n" + skill_message(skills or [])
    retained = [dict(message) for message in history]
    original = [{"role": "system", "content": base_system},
                {"role": "user", "content": goal}] + retained
    before = message_tokens(original)
    dropped = 0

    def build(items: List[Dict[str, str]]) -> List[Dict[str, str]]:
        messages = [{"role": "system", "content": base_system},
                    {"role": "user", "content": goal}] + items
        return messages

    messages = build(retained)
    while compress_history and message_tokens(messages) > budget and retained:
        retained.pop(0)
        dropped += 1
        messages = build(retained)

    if message_tokens(messages) > budget and not compress_history:
        return messages, {"tokens_before": before,
                          "tokens_after": message_tokens(messages),
                          "history_messages_dropped": 0, "compressed": False,
                          "budget": budget, "context_exceeds_budget": True}

    if message_tokens(messages) > budget:
        fixed = [{"role": "system", "content": system_prompt + "\n\n" + skill_message(skills or [])},
                 {"role": "user", "content": goal}]
        if message_tokens(fixed) > budget:
            metadata = {"tokens_before": before, "tokens_after": message_tokens(fixed),
                        "history_messages_dropped": dropped, "compressed": True,
                        "budget": budget, "context_exceeds_budget": True}
            return fixed, metadata
        available = max(0, budget * 4 - len(system_prompt.encode("utf-8"))
                        - len(goal.encode("utf-8")) - 32)
        compact_lessons = lesson_text.encode("utf-8")[:available].decode("utf-8", errors="ignore")
        messages = [{"role": "system", "content": system_prompt + "\n\n" + compact_lessons},
                    {"role": "user", "content": goal}]
        while message_tokens(messages) > budget and compact_lessons:
            compact_lessons = compact_lessons[:max(0, len(compact_lessons) - 8)]
            messages[0]["content"] = system_prompt + "\n\n" + compact_lessons
        if message_tokens(messages) > budget:
            messages = fixed
    after = message_tokens(messages)
    metadata = {"tokens_before": before, "tokens_after": after,
                "history_messages_dropped": dropped,
                "compressed": before > after, "budget": budget,
                "context_exceeds_budget": after > budget}
    return messages, metadata


def render_prompt(messages: List[Mapping[str, str]]) -> str:
    """Render message bodies for trace evidence and model input comparison."""
    return json.dumps(messages, ensure_ascii=False, indent=2)
