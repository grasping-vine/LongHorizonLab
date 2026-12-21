"""Content-addressed memory snapshots copied into disposable run directories."""

from contextlib import contextmanager
import hashlib
from pathlib import Path
import shutil
import tempfile
from typing import Iterator, Optional, Tuple


EMPTY_MEMORY = '{"schema_version": 1, "lessons": [], "skills": []}\n'


def snapshot_id(directory: Optional[Path] = None) -> str:
    """Hash filenames and file contents, rejecting links and special files."""
    digest = hashlib.sha256()
    if directory is None:
        entries = [("memory.json", EMPTY_MEMORY.encode("utf-8"))]
    else:
        entries = []
        for path in sorted(directory.rglob("*")):
            if path.is_symlink():
                raise ValueError("Memory snapshots cannot contain symlinks")
            if path.is_file():
                entries.append((path.relative_to(directory).as_posix(), path.read_bytes()))
            elif not path.is_dir():
                raise ValueError("Memory snapshots must contain regular files")
    for name, content in entries:
        encoded = name.encode("utf-8")
        digest.update(len(encoded).to_bytes(8, "big"))
        digest.update(encoded)
        digest.update(len(content).to_bytes(8, "big"))
        digest.update(content)
    return "sha256-" + digest.hexdigest()


@contextmanager
def isolated_memory(source: Optional[Path] = None) -> Iterator[Tuple[str, Path]]:
    """Copy a snapshot for one run and delete the copy on success or failure."""
    if source is not None and (source.is_symlink() or not source.is_dir()):
        raise ValueError("Memory snapshot must be a real directory")
    expected_id = snapshot_id(source)
    with tempfile.TemporaryDirectory(prefix="lhl-memory-") as temporary:
        copied = Path(temporary) / "memory"
        if source is None:
            copied.mkdir()
            (copied / "memory.json").write_text(EMPTY_MEMORY, encoding="utf-8")
        else:
            shutil.copytree(source, copied)
        if snapshot_id(copied) != expected_id:
            raise ValueError("Memory snapshot changed while being copied")
        yield expected_id, copied
