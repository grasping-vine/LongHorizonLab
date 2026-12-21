"""Stage 2 reflection, skill, API accounting, and category-filter checks."""

import json
from pathlib import Path
from typing import Any, List, Mapping
from unittest.mock import patch

from harness.eval.batch import run_round
from harness.llm.openai_compat import OpenAICompatLLM
from harness.memory.retrieval import retrieve
from harness.memory.skills import extract_skill, retrieve_skills
from harness.memory.store import MemoryStore
from harness.models import Budget, RunConfig, Step, Task, Trace
from harness.reflect import classify_failure, reflect_task


ROOT = Path(__file__).resolve().parents[1]


def make_trace(task_id: str = "a1", category: str = "file") -> Trace:
    return Trace("trace-test", task_id, "mock/test", 3, "snapshot-test", 3,
                 {"context_tokens": 8192}, asdict_config())


def asdict_config() -> dict:
    return {"version": 3, "context_policy": "compact"}


def test_reflection_classifies_and_persists_mock_provenance(tmp_path: Path) -> None:
    task = Task("a2", "file", "read input.json and write output.json", "s.py", "v.py")
    trace = make_trace("a2", "file")
    trace.score = 0.0
    trace.steps = [Step(1, '{"action":"finish","arguments":{}}',
                        {"action": "finish", "arguments": {}}, {"ok": True}, 12)]
    store = MemoryStore(tmp_path / "memory.sqlite3")
    from harness.llm.mock import MockLLM

    lesson = reflect_task(task, trace, store, MockLLM("a2"))
    assert lesson["failure_mode"] == "wrong_tool_order"
    assert lesson["generated_by"] == "mock"
    assert lesson["evidence_trace_id"] == trace.trace_id
    assert json.loads(trace.reflection_raw_output)["generated_by"] == "mock"
    assert store.lessons("file")[0]["generated_by"] == "mock"


def test_failure_classifier_covers_required_modes() -> None:
    task = Task("a1", "file", "goal", "s.py", "v.py")
    cases = []
    context = make_trace()
    context.failure_reason = "context_budget_exceeded"
    cases.append((context, "context_budget_exceeded"))
    wrong_order = make_trace()
    wrong_order.score = 0.0
    wrong_order.steps = [Step(1, "", {"action": "finish", "arguments": {}}, {}, 1)]
    cases.append((wrong_order, "wrong_tool_order"))
    parse_error = make_trace()
    parse_error.steps = [Step(1, "bad", None, {"ok": False}, 1, "Invalid JSON")]
    cases.append((parse_error, "parse_error"))
    verifier_failure = make_trace()
    verifier_failure.score = 0.5
    cases.append((verifier_failure, "verifier_failed"))
    timeout = make_trace()
    timeout.steps = [Step(1, "", {"action": "python", "arguments": {}},
                          {"timed_out": True}, 1)]
    cases.append((timeout, "timeout"))
    for trace, expected in cases:
        assert classify_failure(task, trace) == expected


def test_successful_trace_creates_and_retrieves_skill(tmp_path: Path) -> None:
    task = Task("a1", "file", "read input.json deduplicate records and write output.json",
                "s.py", "v.py")
    trace = make_trace()
    trace.score = 1.0
    trace.steps = [Step(1, "", {"action": "read_file", "arguments": {"path": "input.json"}}, {}, 1),
                   Step(2, "", {"action": "python", "arguments": {"code": "pass"}}, {}, 1)]
    store = MemoryStore(tmp_path / "memory.sqlite3")
    skill = extract_skill(task, trace, store, max_steps=6)
    assert skill is not None
    assert skill["success_count"] == 1
    assert [step["action"] for step in skill["steps_template"]] == ["read_file", "python"]
    assert skill["steps_template"][0]["arguments"]["path"] == "{{source_file_1}}"
    assert "{{transform the source data" in skill["steps_template"][1]["arguments"]["code"]
    assert retrieve_skills(store, "file", "deduplicate input.json records", 3)[0]["name"] == skill["name"]
    assert retrieve_skills(store, "research", task.goal, 3) == []
    assert retrieve(store, "file", task.goal, 3) == []


def test_real_reflection_calls_model_and_saves_raw_output(tmp_path: Path) -> None:
    class ReflectionModel:
        model_source = "real:test-model"
        last_usage = {"prompt_tokens": 20, "completion_tokens": 9, "total_tokens": 29}

        def __init__(self) -> None:
            self.calls = 0

        def generate(self, messages: List[Mapping[str, str]], **kwargs: Any) -> str:
            self.calls += 1
            return '{"failure_mode":"none","category":"file",' \
                   '"advice":"Read then verify.","confidence":0.8}'

    model = ReflectionModel()
    task = Task("a1", "file", "goal", "s.py", "v.py")
    trace = make_trace()
    trace.score = 1.0
    store = MemoryStore(tmp_path / "memory.sqlite3")
    lesson = reflect_task(task, trace, store, model)
    assert model.calls == 1
    assert lesson["generated_by"] == "model"
    assert trace.reflection_raw_output.startswith('{"failure_mode"')
    assert trace.token_used == 29
    assert trace.api_usage[0]["call_type"] == "reflection"


def test_openai_compat_uses_api_usage_when_present() -> None:
    class Response:
        def __enter__(self) -> "Response":
            return self

        def __exit__(self, *args: Any) -> None:
            return None

        def read(self) -> bytes:
            return json.dumps({
                "choices": [{"message": {"content": "{\\\"action\\\":\\\"finish\\\",\\\"arguments\\\":{}}"}}],
                "usage": {"prompt_tokens": 17, "completion_tokens": 5, "total_tokens": 22},
            }).encode("utf-8")

    model = OpenAICompatLLM("https://example.invalid/v1", "test-key", "test-model")
    with patch("harness.llm.openai_compat.urlopen", return_value=Response()):
        response = model.generate([{"role": "user", "content": "finish"}])
    assert "finish" in response
    assert model.model_source == "real:test-model"
    assert model.last_usage["total_tokens"] == 22


def test_task_set_has_nine_classified_tasks() -> None:
    definitions = [json.loads(path.read_text(encoding="utf-8"))
                   for path in sorted((ROOT / "tasks").glob("*/task.json"))]
    assert len(definitions) == 9
    assert all(item["split"] in {"dev", "val"} for item in definitions)
    assert sum(item["split"] == "dev" for item in definitions) == 7
    assert sum(item["split"] == "val" for item in definitions) == 2


def test_category_mismatch_probe_records_no_false_hits(tmp_path: Path) -> None:
    result = run_round("mismatch", ["c1"], tmp_path / "probe.sqlite3",
                       tmp_path / "runs", mismatch_probe=True)
    assert result["false_positive_lessons"] == 0
    assert result["false_positive_skills"] == 0
    assert result["rows"][0]["score"] == 1.0
    trace = json.loads(Path(result["rows"][0]["trace_path"]).read_text(encoding="utf-8"))
    assert trace["retrieval_probe"] == "category_mismatch"
    assert trace["retrieved_lessons"] == []
    assert trace["retrieved_skills"] == []


def test_openai_compat_reads_endpoint_settings_from_environment() -> None:
    import os

    values = {"OPENAI_BASE_URL": "https://example.invalid/v1",
              "OPENAI_API_KEY": "test-key", "OPENAI_MODEL": "test-model"}
    with patch.dict(os.environ, values):
        model = OpenAICompatLLM.from_env()
    assert model.base_url == values["OPENAI_BASE_URL"]
    assert model.model_source == "real:test-model"


def test_task_trace_keeps_structured_mock_reflection_and_raw_output(tmp_path: Path) -> None:
    from harness.eval.runner import run_task
    from harness.llm.mock import MockLLM

    result = run_task(
        "a2", MockLLM("a2"), RunConfig(version=3, top_k=0, skills_enabled=False),
        output_dir=tmp_path / "runs", memory_database=tmp_path / "memory.sqlite3",
    )
    trace = json.loads(Path(result["trace_path"]).read_text(encoding="utf-8"))
    assert result["score"] == 0.0
    assert trace["reflection"]["failure_mode"] == "wrong_tool_order"
    assert trace["reflection"]["generated_by"] == "mock"
    assert trace["reflection_raw_output"]
    assert json.loads(trace["reflection_raw_output"])["evidence_trace_id"] == trace["trace_id"]
