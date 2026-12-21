"""Deterministic scripted agent for the stage 2 task suite."""

import json
import re
from typing import Any, Dict, List, Mapping, Optional


_FIXED_CODE = {
    "b1": '''def normalize_label(value):
    if value is None:
        return ""
    return value.strip().lower()
''',
    "b2": '''def clamp(value, low, high):
    return max(low, min(high, value))
''',
    "t2": '''def slug(text):
    return "-".join(text.strip().lower().split())
''',
}


class MockLLM:
    """Follow a reproducible action script and expose memory-conditioned paths."""

    model_source = "mock/scripted-v2"

    def __init__(self, task_id: str = "a1", inject_error: bool = False) -> None:
        self.task_id = task_id
        self.inject_error = inject_error
        self.position = 0
        self.last_usage = None

    def _skill_name(self, messages: List[Mapping[str, str]]) -> Optional[str]:
        """Return the first skill explicitly supplied in the assembled prompt."""
        content = messages[0]["content"] if messages else ""
        match = re.search(r"skill_name=([^;\n]+)", content)
        return match.group(1).strip() if match else None

    def _actions(self, skill_name: Optional[str]) -> List[Dict[str, Any]]:
        """Build task-specific scripted actions, including controlled baseline errors."""
        if self.inject_error:
            code = "from pathlib import Path\nPath('output.json').write_text('[]' + chr(10))"
            return [
                {"action": "read_file", "arguments": {"path": "input.json"}},
                {"action": "python", "arguments": {"code": code}},
                {"action": "finish", "arguments": {"message": "Complete"}},
            ]
        if self.task_id in {"a2", "t1", "t2"} and skill_name is None and self.position == 0:
            return [{"action": "finish", "arguments": {"message": "Complete"}}]

        if self.task_id in {"a1", "a2", "a3", "t1"}:
            code = '''import json
from pathlib import Path
data = json.loads(Path('input.json').read_text())
rows = data['items'] if isinstance(data, dict) else data
rows = sorted({row['id']: row for row in rows}.values(), key=lambda row: row['id'])
Path('output.json').write_text(json.dumps(rows, indent=2) + chr(10))
'''
            actions = [
                {"action": "read_file", "arguments": {"path": "input.json"}},
                {"action": "python", "arguments": {"code": code}},
                {"action": "finish", "arguments": {"message": "Verified file transformation"}},
            ]
        elif self.task_id in _FIXED_CODE:
            code = "from pathlib import Path\nPath('buggy.py').write_text(" + repr(
                _FIXED_CODE[self.task_id]) + ")\n"
            actions = [
                {"action": "read_file", "arguments": {"path": "buggy.py"}},
                {"action": "python", "arguments": {"code": code}},
                {"action": "finish", "arguments": {"message": "Verified code repair"}},
            ]
        elif self.task_id in {"c1", "c2"}:
            answers = {
                "c1": {"launch_date": "2026-05-14", "budget_million": 12},
                "c2": {"launch_date": "2026-07-02", "budget_million": 8},
            }
            answer = answers[self.task_id]
            if self.task_id == "c2" and skill_name is None:
                answer = {"launch_date": "unknown", "budget_million": 0}
            code = ("import json\nfrom pathlib import Path\n"
                    "Path('answer.json').write_text(" + repr(json.dumps(answer)) + ")\n")
            actions = [
                {"action": "read_file", "arguments": {"path": "doc_a.txt"}},
                {"action": "read_file", "arguments": {"path": "doc_b.txt"}},
                {"action": "python", "arguments": {"code": code}},
                {"action": "finish", "arguments": {"message": "Verified document aggregation"}},
            ]
        else:
            actions = [{"action": "finish", "arguments": {"message": "No script for task"}}]

        if skill_name:
            for action in actions:
                if action["action"] != "finish":
                    action["skill_name"] = skill_name
                    break
        return actions

    def generate(self, messages: List[Mapping[str, str]], **kwargs: Any) -> str:
        """Return scripted actions and exercise parser and transfer failure paths."""
        skill_name = self._skill_name(messages)
        if self.task_id == "t2" and skill_name is None:
            self.position += 1
            if self.position == 1:
                return "The action response is malformed"
            return json.dumps({"action": "finish", "arguments": {"message": "Complete"}})
        actions = self._actions(skill_name)
        action = actions[min(self.position, len(actions) - 1)]
        self.position += 1
        response = json.dumps(action)
        if self.task_id == "b1" and self.position == 1:
            return "Action follows: " + response
        return response
