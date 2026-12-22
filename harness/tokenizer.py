"""Model-aware token counting with an explicit, deterministic offline fallback."""

from typing import Any, Mapping, Optional, Tuple


def count_text(text: str, model: Optional[str] = None) -> Tuple[int, str]:
    """Return token count and the counter source for a model's text."""
    try:
        import tiktoken
        try:
            encoding = tiktoken.encoding_for_model(model or "gpt-4o")
        except (KeyError, ValueError):
            encoding = tiktoken.get_encoding("cl100k_base")
        return max(1, len(encoding.encode(text))), "tiktoken"
    except Exception:
        return max(1, (len(text.encode("utf-8")) + 3) // 4), "utf8_div4"


def count_messages(messages: Any, model: Optional[str] = None) -> Tuple[int, str]:
    """Count serialized chat messages using the selected text tokenizer."""
    import json
    total = 0
    source = "tiktoken"
    for message in messages:
        role = str(message.get("role", ""))
        content = message.get("content", "")
        text = role + ": " + (content if isinstance(content, str) else json.dumps(content, ensure_ascii=False))
        structured = {key: value for key, value in message.items()
                      if key not in {"role", "content"}}
        if structured:
            text += " " + json.dumps(structured, ensure_ascii=False, sort_keys=True)
        count, used = count_text(text, model)
        total += count
        if used == "utf8_div4":
            source = used
    return total, source


def estimate_tokens(text: str, model: Optional[str] = None) -> int:
    """Compatibility wrapper returning only the count."""
    return count_text(text, model)[0]
