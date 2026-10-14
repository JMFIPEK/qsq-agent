"""Metric registry: every folder metrics/<name>/ with a contract.json is one metric.

The core never imports a calculator directly. It reads the contract and loads the function named
in execution.python_function ("<file>:<function>", relative to the repository root).
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from typing import Callable

ROOT = Path(__file__).resolve().parents[1]
METRICS_DIR = ROOT / "metrics"


def list_metrics() -> list[dict]:
    out = []
    for c in sorted(METRICS_DIR.glob("*/contract.json")):
        con = json.loads(c.read_text(encoding="utf-8"))
        out.append({"metric": c.parent.name, "id": con["id"], "name": con["name"], "version": con["version"],
                    "dataType": con["inputs"]["dataType"], "signals": [s["name"] for s in con["inputs"]["signals"]],
                    "contract": c.relative_to(ROOT).as_posix(),
                    "skill": (c.parent / "SKILL.md").relative_to(ROOT).as_posix()})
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
