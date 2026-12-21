"""Run the real model on a1 and b1 and compare with the Mock round report."""

import argparse
import json
from pathlib import Path
from typing import Any, Dict

from harness.eval.runner import ROOT, run_task
from harness.llm.openai_compat import OpenAICompatLLM
from harness.models import Budget, RunConfig


def main() -> int:
    """Print real-versus-Mock results without combining model populations."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--memory-db", type=Path,
                        default=ROOT / "runs" / "stage2-evidence.sqlite3")
    parser.add_argument("--mock-report", type=Path,
                        default=ROOT / "runs" / "stage2-evidence-round2.json")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "runs" / "stage2-real")
    arguments = parser.parse_args()
    try:
        model = OpenAICompatLLM.from_env()
        mock_report = json.loads(arguments.mock_report.read_text(encoding="utf-8"))
        mock_rows = {row["task_id"]: row for row in mock_report["rows"]}
        config = RunConfig(version=3, top_k=3,
                           budget=Budget(context_tokens=8192, run_tokens=32768),
                           skills_enabled=True)
        results = []
        for task_id in ("a1", "b1"):
            result = run_task(task_id, model, config, arguments.output_dir,
                              memory_database=arguments.memory_db)
            mock = mock_rows[task_id]
            results.append({
                "task_id": task_id,
                "real_model_source": result["model_source"],
                "real_score": result["score"],
                "real_token_used": result["token_used"],
                "real_token_accounting": result["token_accounting"],
                "real_steps": result["steps"],
                "real_trace_path": result["trace_path"],
                "real_reflection": result["reflection"],
                "real_reflection_raw_output": result["reflection_raw_output"],
                "mock_model_source": mock["model_source"],
                "mock_score": mock["score"],
                "mock_token_used": mock["token_used"],
                "score_delta_real_minus_mock": result["score"] - mock["score"],
                "token_delta_real_minus_mock": result["token_used"] - mock["token_used"],
            })
    except (OSError, ValueError, TypeError, RuntimeError, KeyError) as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, ensure_ascii=False))
        return 2
    print(json.dumps({"status": "completed", "rows": results},
                     ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
