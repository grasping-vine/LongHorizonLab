"""Serializable contracts shared by execution and evaluation."""

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class Budget:
    """Limits used for one run, with approximate text token accounting."""

    context_tokens: int = 8192
    run_tokens: int = 32768
    tool_timeout_seconds: float = 5.0
    max_output_chars: int = 16000

    def __post_init__(self) -> None:
        for value in asdict(self).values():
            if isinstance(value, bool) or value <= 0:
                raise ValueError("All budget limits must be positive")


@dataclass
class RunConfig:
    """Versioned execution settings and future regression gate thresholds."""

    version: int = 1
    top_k: int = 3
    budget: Budget = field(default_factory=Budget)
    mean_drop_threshold: float = 0.05
    degraded_task_threshold: int = 2
    context_policy: str = "compact"

    def __post_init__(self) -> None:
        if self.version < 1 or self.top_k < 0:
            raise ValueError("Invalid config version or top_k")
        if not 0 <= self.mean_drop_threshold <= 1:
            raise ValueError("Mean drop threshold must be in [0, 1]")
        if self.degraded_task_threshold < 1:
            raise ValueError("Degraded task threshold must be positive")
        if self.context_policy not in {"full", "compact"}:
            raise ValueError("context_policy must be full or compact")


@dataclass
class Task:
    """A local task with scripts resolved relative to its definition."""

    id: str
    category: str
    goal: str
    setup: str
    verifier: str
    max_steps: int = 15

    def __post_init__(self) -> None:
        if not self.id or self.max_steps < 1:
            raise ValueError("Task requires an id and positive max_steps")


@dataclass
class Step:
    """One model response, parsed action, and resulting observation."""

    index: int
    response: str
    action: Optional[Dict[str, Any]]
    observation: Dict[str, Any]
    tokens: int
    parse_error: Optional[str] = None


@dataclass
class VerificationResult:
    """A verifier score normalized to [0, 1] with auditable checks."""

    score: float
    passed: bool
    checks: Dict[str, bool]
    details: str
    error: Optional[str] = None


@dataclass
class Trace:
    """A complete task record, including reproducibility metadata."""

    trace_id: str
    task_id: str
    model_source: str
    config_version: int
    memory_snapshot_id: str
    top_k: int
    budget: Dict[str, Any]
    config: Dict[str, Any]
    steps: List[Step] = field(default_factory=list)
    status: str = "running"
    failure_mode: Optional[str] = None
    failure_reason: Optional[str] = None
    prompt_messages: List[Dict[str, str]] = field(default_factory=list)
    retrieved_lessons: List[Dict[str, Any]] = field(default_factory=list)
    context_events: List[Dict[str, Any]] = field(default_factory=list)
    score: float = 0.0
    token_used: int = 0
    token_accounting: str = "estimated_utf8_bytes_div_4"
    verification: Optional[VerificationResult] = None
