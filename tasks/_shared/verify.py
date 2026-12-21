"""Verify JSON tasks or behavior-oriented Python repair tasks."""

import json
from pathlib import Path
import runpy
import sys
from typing import Any, Dict


def evaluate(workspace: Path, task_directory: Path) -> Dict[str, Any]:
    """Return three independently inspectable checks and a normalized score."""
    specification = json.loads((task_directory / "expected.json").read_text(encoding="utf-8"))
    output = workspace / specification["output_file"]
    checks = {"output_exists": output.is_file(), "output_valid": False,
              "expected_result": False}
    details = "Output file is missing"
    try:
        if checks["output_exists"] and specification["kind"] == "json":
            result = json.loads(output.read_text(encoding="utf-8"))
            checks["output_valid"] = isinstance(result, (dict, list))
            checks["expected_result"] = result == specification["expected"]
            details = "Compared JSON output with the task fixture"
        elif checks["output_exists"] and specification["kind"] == "python":
            namespace = runpy.run_path(str(output))
            function = namespace[specification["function"]]
            checks["output_valid"] = callable(function)
            checks["expected_result"] = all(
                function(*case["args"]) == case["expected"]
                for case in specification["cases"]
            )
            details = "Ran behavior cases against the repaired Python file"
    except Exception as exc:
        details = type(exc).__name__ + ": " + str(exc)
    score = sum(checks.values()) / len(checks)
    return {"score": score, "passed": all(checks.values()),
            "checks": checks, "details": details}


if __name__ == "__main__":
    print(json.dumps(evaluate(Path(sys.argv[1]), Path(sys.argv[2]))))
