"""Small, deterministic token estimate used by context and run budgets."""


def estimate_tokens(text: str) -> int:
    """Estimate tokens from UTF-8 bytes when no model tokenizer is configured."""
    return max(1, (len(text.encode("utf-8")) + 3) // 4)
