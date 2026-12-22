"""Regression tests for stage 2.1 reviewer-requested boundaries."""

from harness.context import assemble_context, validate_openai_messages
from harness.memory.retrieval import retrieve
from harness.memory.store import MemoryStore
from harness.tokenizer import count_text


def _tool_round(number):
    call_id = "call-" + str(number)
    return [
        {"role": "assistant", "tool_calls": [{"id": call_id, "type": "function",
          "function": {"name": "read_file", "arguments": "{}"}}]},
        {"role": "tool", "tool_call_id": call_id, "content": "result-" + str(number)},
    ]


def test_compaction_keeps_tool_call_result_groups_valid():
    lessons = [{"lesson_id": "l", "category": "file", "failure_mode": "parse_error",
                "advice": "Keep this lesson", "evidence_trace_id": "trace", "version": 1}]
    history = []
    for i in range(5):
        history.extend(_tool_round(i))
    messages, meta = assemble_context("system", "preserve goal", lessons, history, 190, True)
    assert meta["compressed"]
    assert meta["history_messages_dropped"] >= 2
    assert validate_openai_messages(messages[2:])
    assert "preserve goal" in messages[1]["content"]
    assert "Keep this lesson" in messages[0]["content"]
    assert all(m.get("role") != "tool" or "tool_call_id" in m for m in messages)


def test_scope_isolates_lessons_and_redacts_sensitive_fields(tmp_path):
    store = MemoryStore(tmp_path / "mem.sqlite3")
    lesson = store.add_reflection({
        "category": "file", "failure_mode": "verifier_failed", "advice":
        "Contact alice@example.com with sk-abcdefghijklmnop and Bearer abc.def; avoid /Users/alice/private/key.txt",
        "evidence_trace_id": "trace-x", "confidence": 0.8, "generated_by": "mock",
        "scope": "team-a",
    })
    stored = store.lessons(scope="team-a")[0]
    serialized = str(stored)
    for secret in ("alice@example.com", "sk-abcdefghijklmnop", "Bearer abc.def", "/Users/alice/private/key.txt"):
        assert secret not in serialized
    assert "[REDACTED]" in stored["advice"]
    assert lesson["redaction_count"] == 4
    assert retrieve(store, "file", "Contact alice private key", 5, "team-a")
    assert retrieve(store, "file", "Contact alice private key", 5, "default") == []


def test_token_counter_reports_tiktoken_or_explicit_fallback():
    count, source = count_text("count this", "gpt-4o")
    assert count > 0
    assert source in {"tiktoken", "utf8_div4"}


def test_existing_episodic_table_gets_default_scope(tmp_path):
    import sqlite3
    path = tmp_path / "legacy.sqlite3"
    with sqlite3.connect(str(path)) as connection:
        connection.execute("CREATE TABLE episodic_memory (id TEXT PRIMARY KEY, task_id TEXT NOT NULL, category TEXT NOT NULL, failure_mode TEXT NOT NULL, advice TEXT NOT NULL, evidence_trace_id TEXT NOT NULL, confidence REAL NOT NULL, version INTEGER NOT NULL)")
        connection.execute("INSERT INTO episodic_memory VALUES ('old', '', 'file', 'none', 'legacy lesson', 'trace-old', 1.0, 1)")
    store = MemoryStore(path)
    assert store.lessons("file")[0]["scope"] == "default"
    assert retrieve(store, "file", "legacy lesson", 1, "default")
    assert retrieve(store, "file", "legacy lesson", 1, "team-a") == []
