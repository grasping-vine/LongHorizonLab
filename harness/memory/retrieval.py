"""Category and keyword retrieval over episodic lessons."""

import re
from typing import Any, Dict, List

from harness.memory.store import MemoryStore


def keywords(text: str) -> set:
    """Return normalized words long enough to carry retrieval meaning."""
    return {word.lower() for word in re.findall(r"[\w-]+", text) if len(word) > 1}


def retrieve(store: MemoryStore, category: str, query: str,
             top_k: int, scope: str = "default") -> List[Dict[str, Any]]:
    """Filter by exact category, rank by keyword overlap, then recency."""
    if top_k < 0:
        raise ValueError("top_k cannot be negative")
    query_words = keywords(query)
    ranked = []
    for lesson in store.lessons(category, scope):
        text = " ".join((lesson["failure_mode"], lesson["advice"]))
        overlap = len(query_words.intersection(keywords(text)))
        if overlap > 0:
            ranked.append((overlap, lesson["version"], lesson))
    ranked.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return [lesson for _, _, lesson in ranked[:top_k]]
