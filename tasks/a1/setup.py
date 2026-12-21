"""Copy the input fixture into a fresh task workspace."""

from pathlib import Path
import shutil
import sys


def main() -> None:
    """Initialize a1 without exposing its verifier to the model context."""
    shutil.copyfile(Path(__file__).with_name("input.json"), Path(sys.argv[1]) / "input.json")


if __name__ == "__main__":
    main()
