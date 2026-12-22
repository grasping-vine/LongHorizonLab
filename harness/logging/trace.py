"""JSONL events and atomically published final JSON traces."""

from dataclasses import asdict
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any

from harness.models import Trace


class TraceWriter:
    """Persist metadata on every event so partial runs remain attributable."""

    def __init__(self, directory: Path, trace: Trace) -> None:
        directory.mkdir(parents=True, exist_ok=True)
        self.trace = trace
        self.events_path = directory / (trace.trace_id + ".jsonl")
        self.trace_path = directory / (trace.trace_id + ".json")

    def event(self, event: str, **payload: Any) -> None:
        """Append one independently parseable event."""
        record = {"timestamp": datetime.now(timezone.utc).isoformat(),
                  "event": event, "trace_id": self.trace.trace_id,
                  "task_id": self.trace.task_id,
                  "model_source": self.trace.model_source,
                  "config_version": self.trace.config_version,
                  "memory_snapshot_id": self.trace.memory_snapshot_id,
                  "top_k": self.trace.top_k, "budget": self.trace.budget,
                  "scope": self.trace.scope, "redaction_count": self.trace.redaction_count,
                  "token_counter": self.trace.token_counter,
                  **payload}
        with self.events_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")

    def save(self) -> None:
        """Publish a complete JSON record through an atomic rename."""
        temporary = self.trace_path.with_suffix(".json.tmp")
        temporary.write_text(json.dumps(asdict(self.trace), ensure_ascii=False, indent=2)
                             + "\n", encoding="utf-8")
        temporary.replace(self.trace_path)
