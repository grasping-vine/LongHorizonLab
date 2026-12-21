"""Copy declared public fixtures into an isolated task workspace."""

from pathlib import Path
import shutil
import sys


def main() -> None:
    """Copy only the files declared as task inputs."""
    workspace = Path(sys.argv[1])
    task_directory = Path(sys.argv[2])
    task = __import__("json").loads((task_directory / "task.json").read_text(encoding="utf-8"))
    for relative in task.get("inputs", []):
        source = (task_directory / relative).resolve()
        if task_directory.resolve() not in source.parents or not source.is_file():
            raise ValueError("Task input must be a regular file in its task directory")
        target = workspace / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)


if __name__ == "__main__":
    main()
