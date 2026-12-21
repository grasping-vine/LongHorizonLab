"""Bounded local Python execution for trusted local task fixtures."""

import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
from typing import Any, Dict, List


def run_process(command: List[str], workspace: Path, timeout: float,
                max_output_chars: int) -> Dict[str, Any]:
    """Capture bounded output and terminate the process group after a timeout."""
    with tempfile.TemporaryFile() as stdout, tempfile.TemporaryFile() as stderr:
        process = subprocess.Popen(command, cwd=str(workspace), stdout=stdout,
                                   stderr=stderr, start_new_session=True)
        timed_out = False
        try:
            process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            os.killpg(process.pid, signal.SIGKILL)
            process.wait()
        stdout.seek(0)
        stderr.seek(0)
        out = stdout.read(max_output_chars + 1).decode("utf-8", errors="replace")
        err = stderr.read(max_output_chars + 1).decode("utf-8", errors="replace")
    return {"ok": process.returncode == 0 and not timed_out,
            "returncode": process.returncode, "timed_out": timed_out,
            "stdout": out[:max_output_chars], "stderr": err[:max_output_chars],
            "truncated": len(out) > max_output_chars or len(err) > max_output_chars}


def execute_python(workspace: Path, code: str, timeout: float,
                   max_output_chars: int) -> Dict[str, Any]:
    """Execute Python with the same interpreter as the harness."""
    return run_process([sys.executable, "-c", code], workspace, timeout, max_output_chars)
