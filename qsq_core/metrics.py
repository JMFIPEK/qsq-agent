"""Metric registry: every skill folder .agents/skills/<name>/ with a contract.json is one metric.

The core never imports a calculator directly. It reads the contract and loads the function named
in execution.python_function ("<file>:<function>", relative to the repository root).
"""

from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path
from typing import Callable

ROOT = Path(__file__).resolve().parents[1]
METRICS_DIR = ROOT / ".agents" / "skills"


def _skill_name(skill: Path) -> str | None:
    if not skill.exists():
        return None
    m = re.search(r"^name:\s*(\S+)", skill.read_text(encoding="utf-8"), re.M)
    return m.group(1) if m else None


def list_metrics() -> list[dict]:
    out = []
    for c in sorted(METRICS_DIR.glob("*/contract.json")):
        con = json.loads(c.read_text(encoding="utf-8"))
        skill = c.parent / "SKILL.md"
        out.append({"metric": c.parent.name, "id": con["id"], "name": con["name"], "version": con["version"],
                    "dataType": con["inputs"]["dataType"],
                    "signals": [s["name"] for s in con["inputs"]["signals"] if s.get("role", "metric") == "metric"],
                    "contract": c.relative_to(ROOT).as_posix(), "contract_data": con,
                    "skill": skill.relative_to(ROOT).as_posix(), "skill_name": _skill_name(skill)})
    return out


def contract_path(metric: str) -> str:
    p = METRICS_DIR / metric / "contract.json"
    if not p.exists():
        known = ", ".join(m["metric"] for m in list_metrics())
        raise SystemExit(f"unknown metric '{metric}'; available: {known}")
    return p.relative_to(ROOT).as_posix()


def load_calculator(contract: dict) -> Callable:
    file, func = contract["execution"]["python_function"].split(":")
    path = ROOT / file
    spec = importlib.util.spec_from_file_location(f"qsq_metric_{path.parent.name}", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return getattr(mod, func)
