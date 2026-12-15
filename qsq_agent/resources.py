"""Where the skills and the schema live.

Installed from PyPI, `skills/` and `schemas/` are package data inside `qsq_agent/`. In a clone of
the repository (also with `pip install -e .`) they are the top-level folders next to `qsq_agent/`.
BASE is the folder that contains both, so paths such as "skills/qsq-rmse/contract.json" (stored
in run folders) resolve the same way in both cases.
"""

from __future__ import annotations

import importlib.metadata
from pathlib import Path

_PACKAGE = Path(__file__).resolve().parent
BASE = _PACKAGE if (_PACKAGE / "skills").is_dir() else _PACKAGE.parent
SKILLS_DIR = BASE / "skills"
SCHEMA_PATH = BASE / "schemas" / "qsq_schema.json"


def version() -> str:
    try:
        return importlib.metadata.version("qsq-agent")
    except importlib.metadata.PackageNotFoundError:
        return "dev"


def resolve(path: str | Path) -> Path:
    """A path from a contract or run folder: absolute as given, else relative to BASE if it exists
    there (skills, schema), else relative to the working folder."""
    p = Path(path)
    if p.is_absolute():
        return p
    return BASE / p if (BASE / p).exists() else p
