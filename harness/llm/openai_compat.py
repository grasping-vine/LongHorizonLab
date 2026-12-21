"""Small OpenAI-compatible Chat Completions client using the standard library."""

import json
import os
from typing import Any, Dict, List, Mapping, Optional
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


class OpenAICompatLLM:
    """Call an OpenAI-compatible chat endpoint configured through environment."""

    def __init__(self, base_url: str, api_key: str, model: str,
                 timeout_seconds: float = 60.0) -> None:
        if not base_url or not api_key or not model:
            raise ValueError("base_url, api_key, and model are required")
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.timeout_seconds = timeout_seconds
        self.model_source = "real:" + model
        self.last_usage: Optional[Dict[str, Any]] = None

    @classmethod
    def from_env(cls) -> "OpenAICompatLLM":
        """Load endpoint credentials without printing or storing the API key."""
        missing = [name for name in
                   ("OPENAI_BASE_URL", "OPENAI_API_KEY", "OPENAI_MODEL")
                   if not os.environ.get(name)]
        if missing:
            raise ValueError("Missing required environment variables: " + ", ".join(missing))
        return cls(os.environ["OPENAI_BASE_URL"], os.environ["OPENAI_API_KEY"],
                   os.environ["OPENAI_MODEL"])

    def generate(self, messages: List[Mapping[str, str]], **kwargs: Any) -> str:
        """Return assistant text and retain the provider usage object if present."""
        payload: Dict[str, Any] = {
            "model": self.model,
            "messages": [dict(message) for message in messages],
            "temperature": kwargs.pop("temperature", 0.0),
        }
        payload.update(kwargs)
        request = Request(
            self.base_url + "/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Authorization": "Bearer " + self.api_key,
                     "Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urlopen(request, timeout=self.timeout_seconds) as response:
                result = json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            self.last_usage = None
            raise RuntimeError("OpenAI-compatible endpoint returned HTTP " + str(exc.code)) from None
        except (URLError, TimeoutError, OSError) as exc:
            self.last_usage = None
            raise RuntimeError("OpenAI-compatible request failed: " + type(exc).__name__) from None
        try:
            content = result["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise RuntimeError("Endpoint response did not contain assistant message content") from exc
        if not isinstance(content, str):
            raise RuntimeError("Endpoint assistant message content must be text")
        usage = result.get("usage")
        self.last_usage = usage if isinstance(usage, dict) else None
        return content
