"""Deterministic metric implementation: RMSE of paired points (x, y, z and all coordinates together).

Reads only the approved prepared folder (rows already paired by the key). Same prepared input =
same result hash.
"""

from __future__ import annotations

import hashlib
import json
import platform
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from qsq_agent.audit import log_event, sha256_file
from qsq_agent.gates import require
from qsq_agent.toolbox import load_contract


def _status(ref: pd.DataFrame, sim: pd.DataFrame, key: str, names: list[str]) -> str | None:
    if any(n not in ref or n not in sim for n in names):
        return "INVALID_INPUT"
    if not np.array_equal(ref[key].to_numpy(), sim[key].to_numpy()):
        return "PRECONDITION_FAILED"
    if not all(np.isfinite(df[n]).all() for df in (ref, sim) for n in names):
        return "PRECONDITION_FAILED"
    return None


MEAN_DIGITS = 9     # rounding of the mean over cases (summary and QSQ runner value)


def rmse_values(ref: pd.DataFrame, sim: pd.DataFrame, names: list[str]) -> dict:
    """RMSE per coordinate and over all coordinates together ("all") of rows already paired by the key."""
    sq = {n: (sim[n].to_numpy(float) - ref[n].to_numpy(float)) ** 2 for n in names}
    out = {n: round(float(np.sqrt(np.mean(sq[n]))), 9) for n in names}
    out["all"] = round(float(np.sqrt(np.mean(np.concatenate(list(sq.values()))))), 9)
    return out


def quantify(ref: pd.DataFrame, sim: pd.DataFrame, signal: str, quantity: str, params: dict, contract: dict) -> tuple[float | None, str]:
    """One value of one case pair, as the QSQ runner calls it (qsq_agent/runner_bridge.py).
    params["columnNames"] are the rated coordinates, params["keyColumn"] the pairing key."""
    names = params["columnNames"]
    status = _status(ref, sim, params["keyColumn"], names)
    if status is not None:
        return None, status
    return rmse_values(ref, sim, names)["all" if signal == "all" else signal], "OK"


def run_calculator(run_dir: str | Path) -> dict:
    run_dir = Path(run_dir)
    gate = require(run_dir, "preparation")
    plan = json.loads((run_dir / "plan.json").read_text(encoding="utf-8"))
    contract = load_contract(plan["contract"])
    names = [s["name"] for s in contract["inputs"]["signals"] if s.get("role", "metric") == "metric"]
    key = plan["key"]["name"]
    prep = run_dir / "prepared"

    rows = []
    for c in json.loads((prep / "manifest.json").read_text(encoding="utf-8"))["cases"]:
        ref = pd.read_csv(prep / "reference" / f"{c['case']}.csv")
        sim = pd.read_csv(prep / "simulation" / f"{c['case']}.csv")
        status = _status(ref, sim, key, names)
        values = rmse_values(ref, sim, names) if status is None else {}
        for n in [*names, "all"]:
            row = {"case": c["case"], "signal": n, "status": status or "OK", "points": int(len(ref))}
            if status is None:
                row["rmse"] = values[n]
            rows.append(row)
        log_event(run_dir, "tool", "rmse_compute", case=c["case"], result=rows[-1])

    summary = []
    for n in [*names, "all"]:
        v = [r["rmse"] for r in rows if r["signal"] == n and r["status"] == "OK"]
        if v:
            summary.append({"signal": n, "quantity": "rmse", "unit": "m", "mean": round(float(np.mean(v)), MEAN_DIGITS),
                            "min": min(v), "max": max(v), "n": len(v)})

    result_core = {"rows": rows, "summary": summary}
    results = {
        "metric": contract["id"], "contract_version": contract["version"], "goal": contract["goal"], **result_core,
        "result_sha256": hashlib.sha256(json.dumps(result_core, sort_keys=True).encode()).hexdigest(),
        "reproducibility": {"prepared_sha256": gate["bound_sha256"], "parameters": plan["parameters"],
                            "calculator_sha256": sha256_file(__file__), "numpy": np.__version__,
                            "pandas": pd.__version__, "python": sys.version.split()[0], "platform": platform.platform()},
        "interpretation_notes": [f"{r['case']}: {r['status']}, no value computed." for r in rows if r["status"] != "OK"],
    }
    (run_dir / "results.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    log_event(run_dir, "tool", "run_calculator", result={"result_sha256": results["result_sha256"][:12], "summary": summary})
    return results
