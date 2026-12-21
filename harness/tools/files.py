"""Bounded file operations inside a task directory."""

from pathlib import Path
from typing import Any, Dict


def workspace_path(workspace: Path, relative: str) -> Path:
    """Resolve a path and reject traversal or symlinks outside the workspace."""
    root = workspace.resolve()
    path = (root / relative).resolve()
    if path != root and root not in path.parents:
        raise ValueError("Path escapes task workspace")
    return path


def read_file(workspace: Path, path: str, max_output_chars: int) -> Dict[str, Any]:
    """Read at most the configured number of characters plus a truncation probe."""
    with workspace_path(workspace, path).open(encoding="utf-8") as handle:
        text = handle.read(max_output_chars + 1)
    return {"ok": True, "content": text[:max_output_chars],
            "truncated": len(text) > max_output_chars}


def write_file(workspace: Path, path: str, content: str) -> Dict[str, Any]:
    """Write UTF-8 content beneath the workspace."""
    target = workspace_path(workspace, path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return {"ok": True, "bytes_written": len(content.encode("utf-8"))}
