"""Project version, read from the VERSION file (single source of truth)."""

from __future__ import annotations

from importlib import metadata
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
VERSION_FILE = ROOT_DIR / "VERSION"
DISTRIBUTION_NAME = "nimbus"


def read_version() -> str:
    """Return the version from VERSION, falling back to the installed metadata."""
    try:
        value = VERSION_FILE.read_text(encoding="utf-8").strip()
        if value:
            return value
    except OSError:
        pass
    try:
        return metadata.version(DISTRIBUTION_NAME)
    except metadata.PackageNotFoundError:
        return "0.0.0+unknown"


__version__ = read_version()
