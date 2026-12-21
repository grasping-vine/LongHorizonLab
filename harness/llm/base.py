"""Minimal model protocol, independent of a remote API."""

from typing import Any, List, Mapping, Protocol


class LLM(Protocol):
    """Models return text and expose an explicit origin label."""

    model_source: str

    def generate(self, messages: List[Mapping[str, str]], **kwargs: Any) -> str:
        """Generate a response to the supplied conversation."""
        ...
