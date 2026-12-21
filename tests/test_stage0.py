"""Stage 0 integration and safety checks using the offline scripted model."""

import json
from pathlib import Path
import tempfile

import pytest

from harness.eval.runner import run_task
from harness.eval.snapshot import isolated_memory, snapshot_id
from harness.llm.mock import MockLLM
from harness.loop import parse_action
from harness.models import Budget, RunConfig
from harness.tools.files import read_file, write_file


ROOT = Path(__file__).resolve().parents[1]


def test_parse_action_recovers_wrapped_json_and_preserves_error() -> None:
    action, error = parse_action('Here is the action: ```json\n{"action":"finish","arguments":{}}\n```')
    assert action == {"action": "finish", "arguments": {}}
    assert error and "Recovered wrapped JSON" in error


def test_parse_action_reports_invalid_response() -> None:
    action, error = parse_action("I cannot produce an action")
    assert action is None
    assert error and "Invalid JSON" in error


def test_a1_passes_and_trace_contains_reproducibility_metadata(tmp_path: Path) -> None:
    result = run_task("a1", MockLLM(), output_dir=tmp_path)
    trace = json.loads(Path(result["trace_path"]).read_text(encoding="utf-8"))
    events = [json.loads(line) for line in Path(result["events_path"]).read_text(encoding="utf-8").splitlines()]

    assert result["status"] == "passed"
    assert result["score"] == 1.0
    assert result["failure_reason"] is None
    assert trace["failure_reason"] is None
    assert result["verification"]["passed"] is True
    assert set(result["verification"]["checks"]) == {
        "valid_array", "unique_ids", "sorted_ids", "retained_records"
    }
    for record in (result, trace, events[0]):
        assert record["model_source"].startswith("mock/")
        assert record["config_version"] == 1
        assert record["memory_snapshot_id"].startswith("sha256-")
        assert record["top_k"] == 3
        assert record["budget"]["context_tokens"] == 8192


def test_error_injection_returns_failed_verification(tmp_path: Path) -> None:
    result = run_task("a1", MockLLM(inject_error=True), output_dir=tmp_path)
    assert result["status"] == "failed"
    assert result["score"] < 1.0
    assert result["failure_mode"] == "verification_failed"
    assert result["failure_reason"] == "verification_failed"


def test_memory_snapshot_copy_is_disposable_and_identified(tmp_path: Path) -> None:
    source = tmp_path / "memory-source"
    source.mkdir()
    (source / "memory.json").write_text('{"lessons": []}\n', encoding="utf-8")
    expected_id = snapshot_id(source)
    with isolated_memory(source) as (actual_id, copied):
        assert actual_id == expected_id
        (copied / "memory.json").write_text('{"lessons": ["temporary"]}\n', encoding="utf-8")
        assert (source / "memory.json").read_text(encoding="utf-8") == '{"lessons": []}\n'
        copied_path = copied
    assert not copied_path.exists()


def test_file_tool_rejects_workspace_escape(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="escapes task workspace"):
        write_file(tmp_path, "../outside.txt", "blocked")


def test_file_tool_bounds_output(tmp_path: Path) -> None:
    write_file(tmp_path, "input.txt", "abcdef")
    result = read_file(tmp_path, "input.txt", 3)
    assert result == {"ok": True, "content": "abc", "truncated": True}


def test_invalid_config_is_rejected() -> None:
    with pytest.raises(ValueError):
        RunConfig(top_k=-1)
    with pytest.raises(ValueError):
        RunConfig(mean_drop_threshold=1.1)
    with pytest.raises(ValueError):
        Budget(context_tokens=0)


def test_sqlite_memory_layers_retrieve_matching_lessons(tmp_path: Path) -> None:
    from harness.memory.retrieval import retrieve
    from harness.memory.store import MemoryStore

    store = MemoryStore(tmp_path / "memory.sqlite3")
    store.add_working("a1", "file", "current task state")
    lesson = store.add_lesson(
        "file", "context_budget_exceeded",
        "For file tasks that read input.json, write output.json, and deduplicate records, "
        "remove oldest history before the next model call.", "trace-a1"
    )
    assert store.version() == 1
    assert store.working("a1")[0]["content"] == "current task state"
    found = retrieve(store, "file", "read input.json and deduplicate records", 3)
    assert [item["lesson_id"] for item in found] == [lesson["lesson_id"]]
    assert retrieve(store, "codefix", "read input.json", 3) == []


def test_full_context_reports_overflow_and_compact_drops_history() -> None:
    from harness.context import assemble_context
    from harness.loop import SYSTEM_PROMPT

    goal = "Read input.json, deduplicate records, and write output.json."
    lesson = {"lesson_id": "l1", "category": "file",
              "failure_mode": "context_budget_exceeded",
              "advice": "Preserve task goal and lesson, then remove oldest history.",
              "evidence_trace_id": "trace-a1", "version": 1}
    history = [{"role": "assistant", "content": "a" * 500},
               {"role": "user", "content": "b" * 500}]
    _, full = assemble_context(SYSTEM_PROMPT, goal, [lesson], history, 220, False)
    compact_messages, compact = assemble_context(SYSTEM_PROMPT, goal, [lesson], history, 220, True)
    assert full["context_exceeds_budget"] is True
    assert compact["tokens_before"] > compact["tokens_after"]
    assert compact["tokens_after"] <= 220
    assert compact["history_messages_dropped"] > 0
    assert "Preserve task goal" in compact_messages[0]["content"]


def test_a1_full_context_failure_creates_retrievable_lesson(tmp_path: Path) -> None:
    from harness.memory.store import MemoryStore

    database = tmp_path / "memory.sqlite3"
    no_memory = run_task(
        "a1", MockLLM(), RunConfig(version=2, top_k=3,
                                    budget=Budget(context_tokens=220),
                                    context_policy="compact"),
        output_dir=tmp_path / "runs",
    )
    full = run_task(
        "a1", MockLLM(), RunConfig(version=2, top_k=3,
                                    budget=Budget(context_tokens=220),
                                    context_policy="full"),
        output_dir=tmp_path / "runs", memory_database=database,
    )
    compact = run_task(
        "a1", MockLLM(), RunConfig(version=2, top_k=3,
                                    budget=Budget(context_tokens=220),
                                    context_policy="compact"),
        output_dir=tmp_path / "runs", memory_database=database,
    )
    trace = json.loads(Path(compact["trace_path"]).read_text(encoding="utf-8"))
    assert no_memory["status"] == "passed"
    assert no_memory["score"] == compact["score"] == 1.0
    assert full["failure_reason"] == "context_budget_exceeded"
    assert full["score"] == 0.0
    assert compact["status"] == "passed"
    assert compact["score"] == 1.0
    assert len(trace["retrieved_lessons"]) == 1
    assert trace["retrieved_lessons"][0]["evidence_trace_id"] == full["trace_id"]
    assert trace["context_events"][1]["tokens_before"] > trace["context_events"][1]["tokens_after"]
    assert "Remove oldest history" in trace["context_events"][1]["prompt"]
    assert MemoryStore(database).working("a1") == []
