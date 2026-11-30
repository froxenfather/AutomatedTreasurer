"""Load settings from the project's .env file before other modules read them."""
import os
from pathlib import Path


def load_env(path: Path = Path(__file__).resolve().parent.parent / ".env") -> None:
    """Set KEY=value lines as environment variables.

    Variables already set in the terminal win, and blank values are ignored.
    """
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip().strip("\"'")
        if value and not os.environ.get(key.strip()):
            os.environ[key.strip()] = value


load_env()
