"""Emit independent, normalized checks for the a1 transformation."""

import json
from pathlib import Path
import sys
from typing import Any, Dict


def evaluate(workspace: Path) -> Dict[str, Any]:
    """Assign equal weight to parseability, unique ids, ordering, and content."""
    checks = {"valid_array": False, "unique_ids": False,
              "sorted_ids": False, "retained_records": False}
    expected = [
        {"id": 1, "name": "alpha", "active": True},
        {"id": 2, "name": "beta"},
        {"id": 3, "name": "gamma", "active": False},
    ]
    try:
        rows = json.loads((workspace / "output.json").read_text(encoding="utf-8"))
        checks["valid_array"] = isinstance(rows, list)
        if checks["valid_array"] and rows:
            ids = [row["id"] for row in rows]
            integer_ids = all(type(value) is int for value in ids)
            checks["unique_ids"] = integer_ids and len(set(ids)) == len(ids)
            checks["sorted_ids"] = integer_ids and ids == sorted(ids)
            checks["retained_records"] = rows == expected
        details = "Checked output.json against a1 requirements"
    except (OSError, ValueError, TypeError, KeyError) as exc:
        details = type(exc).__name__ + ": " + str(exc)
    score = sum(checks.values()) / len(checks)
    return {"score": score, "passed": all(checks.values()),
            "checks": checks, "details": details}


if __name__ == "__main__":
    print(json.dumps(evaluate(Path(sys.argv[1]))))
