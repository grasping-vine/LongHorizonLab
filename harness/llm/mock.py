"""Scripted offline model for exercising execution and failure paths."""

import json
from typing import Any, List, Mapping


class MockLLM:
    """Read input, execute a deterministic transformation, then finish."""

    model_source = "mock/scripted-v1"

    def __init__(self, inject_error: bool = False) -> None:
        self.inject_error = inject_error
        self.position = 0

    def generate(self, messages: List[Mapping[str, str]], **kwargs: Any) -> str:
        """Emit the next action without accessing verifier expectations."""
        program = (
            "import json\n"
            "from pathlib import Path\n"
            "rows = json.loads(Path('input.json').read_text())\n"
            "rows = sorted({row['id']: row for row in rows}.values(), "
            "key=lambda row: row['id'])\n"
            "Path('output.json').write_text(json.dumps(rows, indent=2) + '\\n')\n"
        )
        if self.inject_error:
            program = "from pathlib import Path\nPath('output.json').write_text('[]\\n')\n"
        actions = [
            {"action": "read_file", "arguments": {"path": "input.json"}},
            {"action": "python", "arguments": {"code": program}},
            {"action": "finish", "arguments": {"message": "Transformation complete"}},
        ]
        action = actions[min(self.position, len(actions) - 1)]
        self.position += 1
        return json.dumps(action)
