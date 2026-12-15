"""QSQ file: the .qsq.json the agent writes, valid against the QSQ schema (schemas/qsq_schema.json).

The QSQ file says what is compared with which metrics. It points to the *prepared* data of a run
(`preprocessing: NOOP`, the data at `path` already fits the metric implementation). The agent's
own preparation steps are not part of the file; `customProperties.qsqAgent` only points to the
raw data and to the log of the run.

Every write is validated. An invalid file is never kept: the write raises QsqFileError.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

import dirhash
from jsonschema import Draft7Validator

from .audit import log_event
from .runner_bridge import AGGREGATION, runner_tool, runner_values
from .toolbox import load_contract

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_PATH = ROOT / "schemas" / "qsq_schema.json"
QSQ_VERSION = "1.0.0"
TOOL = "qsq-agent 0.6.0"


class QsqFileError(RuntimeError):
    pass


def _json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _rel(target: Path, base: Path) -> str:
    return Path(os.path.relpath(target.resolve(), base.resolve())).as_posix()


def validate(doc: dict) -> list[str]:
    """Schema errors of a QSQ file as readable lines (empty list = valid)."""
    v = Draft7Validator(_json(SCHEMA_PATH))
    return [f"{'/'.join(str(p) for p in e.absolute_path) or '(root)'}: {e.message}"
            for e in sorted(v.iter_errors(doc), key=lambda e: list(e.absolute_path))]


HASH_ALGORITHM = "sha256"


def folder_hash(folder: str | Path) -> str:
    """Hash of a data folder as the QSQ runner computes it (dirhash, all files in the folder)."""
    return dirhash.dirhash(str(folder), HASH_ALGORITHM)


def _data_source(folder: Path, base: Path) -> dict:
    return {"preprocessing": "NOOP", "path": _rel(folder, base), "hash": folder_hash(folder), "hashAlgorithm": HASH_ALGORITHM}


def _metric_entries(run_dir: Path, plan: dict, contract: dict, with_result: bool) -> list[dict]:
    """Metric entries of the QSQ file. The result values come from the QSQ runner (runner.json),
    never from the agent's own calculation."""
    values = runner_values(run_dir) if with_result else []
    rated = [s["name"] for s in contract["inputs"]["signals"] if s.get("role", "metric") == "metric"]
    out = []
    for i, m in enumerate(contract["qsq"]["metrics"]):
        params = {"columnNames": rated if m["signal"] == "all" else [m["signal"]], **plan["parameters"]}
        if plan.get("key"):
            params["keyColumn"] = plan["key"]["name"]
        e = {"ucn": m["ucn"], "implementation": m["implementation"], "params": params, "aggregation": AGGREGATION}
        if (acc := plan.get("acceptance", {}).get(m["ucn"])):
            e["acceptance"] = acc if isinstance(acc, list) else [acc]
        if with_result:
            v = values[i]
            if v["implementation"] != m["implementation"] or v["columnNames"] != params["columnNames"]:
                raise QsqFileError(f"{run_dir}: runner.json does not match the metric entries of the contract; run 'run' again")
            e["result"] = {"reportedQuantification": v["value"]}
        out.append(e)
    return out


def _comparison(run_dir: Path, base: Path, with_result: bool) -> tuple[dict, dict]:
    plan = _json(run_dir / "plan.json")
    contract = load_contract(plan["contract"])
    prep = run_dir / "prepared"
    comp = {"reference": _data_source(prep / "reference", base),
            "simulation": _data_source(prep / "simulation", base),
            "metrics": _metric_entries(run_dir, plan, contract, with_result)}
    custom = {"run": _rel(run_dir, base),
              "rawReference": {"path": _rel(Path(plan["sources"]["REFERENCE"]), base),
                               "hash": folder_hash(plan["sources"]["REFERENCE"])},
              "rawSimulation": {"path": _rel(Path(plan["sources"]["SIMULATION"]), base),
                                "hash": folder_hash(plan["sources"]["SIMULATION"])},
              "preparation": _rel(prep / "operations.json", base), "log": _rel(run_dir / "audit.jsonl", base)}
    return comp, custom


def _document(name: str, author: str, comps: list[tuple[dict, dict]], with_result: bool) -> dict:
    tool = f"{TOOL}, results computed by {runner_tool()}" if with_result else TOOL
    return {"metadata": {"name": name, "qsqVersion": QSQ_VERSION, "authors": [author],
                         "creationDate": time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()), "creationTool": tool},
            "comparisons": [c for c, _ in comps],
            "customProperties": {"qsqAgent": {"comparisons": [x for _, x in comps]}}}


def _write(doc: dict, path: Path, log_dir: Path) -> Path:
    errors = validate(doc)
    log_event(log_dir, "tool", "validate_qsq_file", file=path.as_posix(), valid=not errors, errors=errors)
    if errors:
        raise QsqFileError("QSQ file not valid against the schema:\n  " + "\n  ".join(errors))
    path.write_text(json.dumps(doc, indent=2), encoding="utf-8")
    return path


def qsq_path(run_dir: str | Path) -> Path:
    run_dir = Path(run_dir)
    return run_dir / f"{run_dir.name}.qsq.json"


def write_run_file(run_dir: str | Path, author: str, with_result: bool) -> Path:
    """QSQ file of one run: without result after preparation, with result after the calculation."""
    run_dir = Path(run_dir)
    plan = _json(run_dir / "plan.json")
    name = plan.get("qsq_name") or f"{load_contract(plan['contract'])['name']}: {Path(plan['sources']['REFERENCE']).parent.name}"
    return _write(_document(name, author, [_comparison(run_dir, run_dir, with_result)], with_result), qsq_path(run_dir), run_dir)


def write_report_file(run_dirs: list[Path], out_dir: Path, name: str, author: str) -> Path:
    """One QSQ file over several runs (skill qsq-report), paths relative to the report folder."""
    comps = [_comparison(Path(r), out_dir, with_result=True) for r in run_dirs]
    return _write(_document(name, author, comps, True), out_dir / f"{out_dir.name}.qsq.json", out_dir)
