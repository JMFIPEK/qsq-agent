"""Bridge to the QSQ runner (Jens Ziehn, Fraunhofer IOSB, PyPI package `qsqrunner`).

The QSQ runner computes the result of the QSQ file, not the agent. The metric implementations of
the metric skills are registered with the runner as one IMetricImplementation, so the runner
calls them through its standard interface (implementation UCN, reference path, simulation path,
params), exactly as it calls its own CSV implementations.

    compute(run_dir)        runner in 'prepare' mode on the QSQ file without result (gate 1)
    verify(qsq_file)        runner in 'verify' mode on the finished QSQ file (claim + acceptance)

Per-file values are combined with 'mean' (the QSQ file says so with `aggregation: mean`).
"""

from __future__ import annotations

import contextlib
import importlib.metadata
import io
import json
from pathlib import Path
from typing import Callable

import numpy as np
import pandas as pd
import qsqrunner
from qsqrunner.imetric import IMetricImplementation

from . import metrics
from .audit import log_event

AGGREGATION = "mean"


def runner_tool() -> str:
    try:
        return "qsqrunner " + importlib.metadata.version("qsqrunner")
    except importlib.metadata.PackageNotFoundError:
        return "qsqrunner"


def _registry() -> dict[str, list[dict]]:
    """implementation UCN -> entries {ucn, signal, quantity, contract, calculator module path}."""
    reg: dict[str, list[dict]] = {}
    for m in metrics.list_metrics():
        con = m["contract_data"]
        for e in con.get("qsq", {}).get("metrics", []):
            reg.setdefault(e["implementation"], []).append(e | {"contract": con})
    return reg


_QUANTIFY: dict[str, Callable] = {}


def _quantify_function(contract: dict) -> Callable:
    """The calculator module's `quantify` (same module as execution.python_function)."""
    key = contract["execution"]["python_function"]
    if key not in _QUANTIFY:
        _QUANTIFY[key] = metrics.load_calculator(contract).__globals__["quantify"]
    return _QUANTIFY[key]


class AgentMetricImplementation(IMetricImplementation):
    """All metric implementations of the agent's metric skills, as seen by the QSQ runner."""

    def __init__(self):
        self.warn = print
        self.err = print

    def setMessageFunctions(self, funWarn, funErr):
        self.warn, self.err = funWarn, funErr

    @classmethod
    def getImplementationUcns(cls) -> list:
        return sorted(_registry())

    @classmethod
    def getMetricUcns(cls) -> list:
        return sorted({e["ucn"] for es in _registry().values() for e in es})

    @classmethod
    def getMetricUcnForImplementation(cls, implementationUcn: str) -> str | None:
        es = _registry().get(implementationUcn)
        return es[0]["ucn"] if es else None

    def _entry(self, implementationUcn: str, params: dict) -> dict | None:
        cols = params.get("columnNames") or []
        signal = cols[0] if len(cols) == 1 else "all"
        for e in _registry().get(implementationUcn, []):
            if e["signal"] == signal:
                return e
        self.err(f"{implementationUcn}: no metric skill rates signal '{signal}'")
        return None

    def process(self, implementationUcn: str, rootPath: str, referencePath: str, simulationPath: str,
                params: dict, onlyCheck: bool) -> float | None:
        entry = self._entry(implementationUcn, params)
        if entry is None:
            return None
        ref_dir = Path(rootPath, referencePath)
        sim_dir = Path(rootPath, simulationPath)
        files = sorted(p.name for p in ref_dir.glob("*.csv"))
        missing = [f for f in files if not (sim_dir / f).exists()]
        if not files or missing:
            self.err(f"{implementationUcn}: reference and simulation files do not pair by name (missing {missing or 'all'})")
            return None
        if onlyCheck:
            return None
        quantify = _quantify_function(entry["contract"])
        values = []
        for f in files:
            v, status = quantify(pd.read_csv(ref_dir / f), pd.read_csv(sim_dir / f), entry["signal"],
                                 entry["quantity"], params, entry["contract"])
            if v is None:
                self.warn(f"{implementationUcn} {f}: {status}, file skipped")
            else:
                values.append(v)
        if not values:
            self.err(f"{implementationUcn}: no file pair gave a value")
            return None
        digits = _quantify_function(entry["contract"]).__globals__.get("MEAN_DIGITS", 9)
        return round(float(np.mean(values)), digits)


def _runner(path: Path) -> qsqrunner.Runner:
    r = qsqrunner.Runner(verbose=True)
    r.registerImplementation(metricImplementationClass=AgentMetricImplementation)
    r.load(str(path))
    for comp in r.data["comparisons"]:          # runner 0.1.4 needs these keys, the schema does not
        for m in comp["metrics"]:
            m.setdefault("params", {})
            m.setdefault("acceptance", [])
    return r


class RunnerError(RuntimeError):
    pass


def compute(run_dir: str | Path, qsq_file: str | Path) -> dict:
    """Let the QSQ runner compute the results of the QSQ file without result. Writes runner.json."""
    run_dir, qsq_file = Path(run_dir), Path(qsq_file)
    before = json.loads(qsq_file.read_text(encoding="utf-8"))
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        r = _runner(qsq_file)
        r.run(verify=False, report=True, prepare=True, calculateHashes=True)
    console = out.getvalue()
    values, errors = [], []
    for cb, ca in zip(before["comparisons"], r.data["comparisons"]):
        for role in ("reference", "simulation"):
            if cb[role].get("hash", "").lower() != ca[role].get("hash", "").lower():
                errors.append(f"{role} data changed after gate 1 (hash {cb[role].get('hash')} -> {ca[role].get('hash')})")
        for m in ca["metrics"]:
            v = (m.get("result") or {}).get("reportedQuantification")
            values.append({"ucn": m["ucn"], "implementation": m["implementation"],
                           "columnNames": m.get("params", {}).get("columnNames"), "value": v})
            if v is None:
                errors.append(f"{m['implementation']}: the runner computed no value")
    rec = {"tool": runner_tool(), "mode": "prepare", "aggregation": AGGREGATION, "values": values, "console": console}
    (run_dir / "runner.json").write_text(json.dumps(rec, indent=2), encoding="utf-8")
    log_event(run_dir, "tool", "qsq_runner_compute", tool=rec["tool"], values=[v["value"] for v in values], errors=errors)
    if errors:
        raise RunnerError("QSQ runner: " + "; ".join(errors) + "\n" + console)
    return rec


def verify(run_dir: str | Path, qsq_file: str | Path) -> dict:
    """Let the QSQ runner verify the finished QSQ file: hashes, claim (reportedQuantification) and acceptance."""
    run_dir, qsq_file = Path(run_dir), Path(qsq_file)
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        r = _runner(qsq_file)
        r.run(verify=True, report=True, prepare=False, calculateHashes=True)
    checks = []
    for comp in r.data["comparisons"]:
        for m in comp["metrics"]:
            checks.append({"implementation": m["implementation"], "columnNames": m.get("params", {}).get("columnNames"),
                           "runnerValue": m.get("runnerValue"), "verified": m.get("runnerVerified"),
                           "accepted": [a.get("runnerVerified") for a in m.get("acceptance", [])]})
    rec = {"tool": runner_tool(), "mode": "verify",
           "dataVerified": all(c[role].get("runnerVerified") for c in r.data["comparisons"] for role in ("reference", "simulation")),
           "metrics": checks, "console": out.getvalue()}
    p = run_dir / "runner.json"
    base = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    p.write_text(json.dumps(base | {"verification": rec}, indent=2), encoding="utf-8")
    log_event(run_dir, "tool", "qsq_runner_verify", tool=rec["tool"], data_verified=rec["dataVerified"],
              verified=[c["verified"] for c in checks], accepted=[c["accepted"] for c in checks])
    return rec


def runner_values(run_dir: str | Path) -> list[dict]:
    p = Path(run_dir) / "runner.json"
    if not p.exists():
        raise RunnerError(f"{run_dir}: no QSQ runner result (runner.json); run 'run' again")
    return json.loads(p.read_text(encoding="utf-8"))["values"]
