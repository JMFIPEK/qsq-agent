"""Deterministic metric calculator: longitudinal acceleration error (RMSE, bias, max abs error).

Lives in its metric folder next to contract.json and SKILL.md; the core loads it via the contract.
It reads only the approved prepared folder, checks the contract preconditions and computes the
error quantities, nothing else. Same prepared input + same parameters = same result hash.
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


def check_preconditions(ref: pd.DataFrame, sim: pd.DataFrame, signal: str, pre: dict) -> str | None:
    if signal not in ref or signal not in sim:
        return "INVALID_INPUT"
    if len(ref) != len(sim) or not np.array_equal(ref["t_s"].to_numpy(), sim["t_s"].to_numpy()):
        return "PRECONDITION_FAILED"
    if not (np.isfinite(ref[signal]).all() and np.isfinite(sim[signal]).all()):
        return "PRECONDITION_FAILED"
    if ref["t_s"].iloc[-1] - ref["t_s"].iloc[0] < pre.get("min_overlap_s", 0.0):
        return "PRECONDITION_FAILED"
    return None


def error_quantities(t: np.ndarray, r: np.ndarray, s: np.ndarray) -> dict:
    e = s - r
    i = int(np.argmax(np.abs(e)))
    return {"rmse": round(float(np.sqrt(np.mean(e ** 2))), 6), "bias": round(float(np.mean(e)), 6) + 0.0,
            "max_abs_error": round(float(abs(e[i])), 6), "t_max_abs_error_s": round(float(t[i]), 3),
            "reference_std": round(float(np.std(r)), 6), "samples": int(len(e))}


MEAN_DIGITS = 6     # rounding of the mean over cases (summary and QSQ runner value)


def quantify(ref: pd.DataFrame, sim: pd.DataFrame, signal: str, quantity: str, params: dict, contract: dict) -> tuple[float | None, str]:
    """One value of one case pair, as the QSQ runner calls it (qsq_agent/runner_bridge.py)."""
    status = check_preconditions(ref, sim, signal, contract["inputs"]["preconditions"])
    if status is not None:
        return None, status
    q = error_quantities(ref["t_s"].to_numpy(float), ref[signal].to_numpy(float), sim[signal].to_numpy(float))
    return q[quantity], "OK"


def run_calculator(run_dir: str | Path) -> dict:
    run_dir = Path(run_dir)
    gate = require(run_dir, "preparation")              # refuses to run on unapproved data
    plan = json.loads((run_dir / "plan.json").read_text(encoding="utf-8"))
    contract = load_contract(plan["contract"])
    pre = contract["inputs"]["preconditions"]
    quantities = contract["outputs"]["quantities"]
    rated = [s for s in contract["inputs"]["signals"] if s.get("role", "metric") == "metric"]

    rows = []
    prep = run_dir / "prepared"
    for c in json.loads((prep / "manifest.json").read_text(encoding="utf-8"))["cases"]:
        ref = pd.read_csv(prep / "reference" / f"{c['case']}.csv")
        sim = pd.read_csv(prep / "simulation" / f"{c['case']}.csv")
        for sig in rated:
            name = sig["name"]
            status = check_preconditions(ref, sim, name, pre)
            row = {"case": c["case"], "signal": name, "status": status or "OK"}
            if status is None:
                row |= error_quantities(ref["t_s"].to_numpy(float), ref[name].to_numpy(float), sim[name].to_numpy(float))
            rows.append(row)
            log_event(run_dir, "tool", "accel_error_compute", case=c["case"], signal=name, result=row)

    summary = []
    for sig in rated:
        ok = [r for r in rows if r["signal"] == sig["name"] and r["status"] == "OK"]
        for q in quantities:
            v = [r[q["id"]] for r in ok]
            if v:
                summary.append({"signal": sig["name"], "quantity": q["id"], "unit": q["unit"],
                                "mean": round(float(np.mean(v)), MEAN_DIGITS), "min": min(v), "max": max(v), "n": len(v)})

    result_core = {"rows": rows, "summary": summary}
    results = {
        "metric": contract["id"], "contract_version": contract["version"], "goal": contract["goal"],
        **result_core,
        "result_sha256": hashlib.sha256(json.dumps(result_core, sort_keys=True).encode()).hexdigest(),
        "reproducibility": {
            "prepared_sha256": gate["bound_sha256"], "parameters": plan["parameters"],
            "calculator_sha256": sha256_file(__file__), "numpy": np.__version__, "pandas": pd.__version__,
            "python": sys.version.split()[0], "platform": platform.platform()},
        "interpretation_notes": interpretation_notes(rows),
    }
    (run_dir / "results.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    log_event(run_dir, "tool", "run_calculator", result={"result_sha256": results["result_sha256"][:12], "summary": summary})
    return results


def interpretation_notes(rows: list[dict]) -> list[str]:
    """Plausibility hints the wrapper attaches for the report gate. They never change a value."""
    notes = []
    for r in rows:
        if r["status"] != "OK":
            notes.append(f"{r['case']} / {r['signal']}: {r['status']}, no value computed.")
            continue
        notes.append(f"{r['case']}: RMSE {r['rmse']:.2g} m/s^2 is {100 * r['rmse'] / r['reference_std']:.2g} % of the "
                     f"reference standard deviation {r['reference_std']:.2f} m/s^2 (scale only, no pass/fail).")
        if r["max_abs_error"] > 4 * r["rmse"]:
            notes.append(f"{r['case']}: max abs error {r['max_abs_error']:.2f} m/s^2 at t = {r['t_max_abs_error_s']:.2f} s "
                         f"is {r['max_abs_error'] / r['rmse']:.1f}x the RMSE, a local deviation dominates.")
        if abs(r["bias"]) > 0.5 * r["rmse"]:
            side = "more" if r["bias"] > 0 else "less"
            notes.append(f"{r['case']}: bias {r['bias']:+.3f} m/s^2 is a large part of the RMSE; the simulation "
                         f"accelerates {side} than the reference on average.")
    return notes
