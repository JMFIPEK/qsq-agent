"""Deterministic metric calculator: ISO/TS 18571 via the TU Graz implementation.

Lives in its metric folder next to contract.json and SKILL.md; the core loads it via the contract. It reads only the prepared folder, checks the
contract preconditions, computes the rating and nothing else. Same prepared input + same
parameters = same output.
"""

from __future__ import annotations

import hashlib
import json
import platform
import sys
from importlib.metadata import version
from pathlib import Path

import numpy as np
import pandas as pd
from objective_rating_metrics import rating as iso_module
from objective_rating_metrics.rating import ISO18571

from qsq_agent.audit import log_event, sha256_file
from qsq_agent.gates import require
from qsq_agent.toolbox import load_contract

ISO_KWARGS = ("k_z", "k_p", "k_m", "eps_m", "e_s", "init_min", "a_0", "b_0", "w_z", "w_p", "w_m", "w_s")


def rating_class(r: float, classes: list[dict]) -> str:
    for c in classes:
        if r > c["lower_exclusive"]:
            return c["label"]
    return classes[-1]["label"]


def check_preconditions(ref: pd.DataFrame, sim: pd.DataFrame, signal: str, pre: dict) -> str | None:
    if signal not in ref or signal not in sim:
        return "INVALID_INPUT"
    if len(ref) != len(sim) or not np.array_equal(ref["t_s"].to_numpy(), sim["t_s"].to_numpy()):
        return "PRECONDITION_FAILED"
    dt = np.diff(ref["t_s"].to_numpy(float))
    if dt.max() - dt.min() > 1e-6:
        return "PRECONDITION_FAILED"
    if not (np.isfinite(ref[signal]).all() and np.isfinite(sim[signal]).all()):
        return "PRECONDITION_FAILED"
    if ref["t_s"].iloc[-1] - ref["t_s"].iloc[0] < pre["min_duration_s"]:
        return "PRECONDITION_FAILED"
    return None


def rate_pair(t: np.ndarray, r: np.ndarray, s: np.ndarray, params: dict) -> dict:
    iso = ISO18571(reference_curve=np.c_[t, r], comparison_curve=np.c_[t, s], dt=params["grid_step_s"],
                   **{k: params[k] for k in ISO_KWARGS})
    return {"R": iso.overall_rating(ndigits=4), "Z": iso.corridor_rating(ndigits=4), "E_P": iso.phase_rating(ndigits=4),
            "E_M": iso.magnitude_rating(ndigits=4), "E_S": iso.slope_rating(ndigits=4),
            "phase_shift_s": round(iso._n_eps * params["grid_step_s"], 4)}


MEAN_DIGITS = 4     # rounding of the mean over cases (summary and QSQ runner value)


def quantify(ref: pd.DataFrame, sim: pd.DataFrame, signal: str, quantity: str, params: dict, contract: dict) -> tuple[float | None, str]:
    """One value of one case pair, as the QSQ runner calls it (qsq_agent/runner_bridge.py)."""
    if sha256_file(iso_module.__file__) != contract["implementation"]["module_sha256"]:
        raise RuntimeError("ISO 18571 implementation differs from the one named in the contract")
    status = check_preconditions(ref, sim, signal, contract["inputs"]["preconditions"])
    if status is not None:
        return None, status
    q = rate_pair(ref["t_s"].to_numpy(float), ref[signal].to_numpy(float), sim[signal].to_numpy(float), params)
    return q[quantity], "OK"


def run_calculator(run_dir: str | Path) -> dict:
    run_dir = Path(run_dir)
    gate = require(run_dir, "preparation")              # refuses to run on unapproved data
    plan = json.loads((run_dir / "plan.json").read_text(encoding="utf-8"))
    contract = load_contract(plan["contract"])
    pre = contract["inputs"]["preconditions"]
    classes = contract["outputs"]["rating_classes"]
    params = plan["parameters"]

    module_sha = sha256_file(iso_module.__file__)
    if module_sha != contract["implementation"]["module_sha256"]:
        raise RuntimeError("ISO 18571 implementation differs from the one named in the contract")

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
                row |= rate_pair(ref["t_s"].to_numpy(float), ref[name].to_numpy(float), sim[name].to_numpy(float), params)
                row["class"] = rating_class(row["R"], classes)
            rows.append(row)
            log_event(run_dir, "tool", "iso18571_rate", case=c["case"], signal=name, result=row)

    aggregate = {}
    for sig in rated:
        rs = [r["R"] for r in rows if r["signal"] == sig["name"] and r["status"] == "OK"]
        if rs:
            m = float(np.mean(rs))
            aggregate[sig["name"]] = {"mean": round(m, MEAN_DIGITS), "min": min(rs), "max": max(rs), "std": round(float(np.std(rs)), 4),
                                      "n": len(rs), "class": rating_class(m, classes), "primary": sig["primary"]}

    summary = [{"signal": s, "quantity": "R", "mean": a["mean"], "min": a["min"], "max": a["max"], "n": a["n"],
                "class": a["class"]} for s, a in aggregate.items()]
    result_core = {"rows": rows, "aggregate": aggregate, "summary": summary}
    results = {
        "metric": contract["id"], "contract_version": contract["version"], "goal": contract["goal"],
        **result_core,
        "result_sha256": hashlib.sha256(json.dumps(result_core, sort_keys=True).encode()).hexdigest(),
        "reproducibility": {
            "prepared_sha256": gate["bound_sha256"], "parameters": params,
            "package": f"objective-rating-metrics=={version('objective-rating-metrics')}",
            "module_sha256": module_sha, "numpy": np.__version__, "python": sys.version.split()[0],
            "platform": platform.platform()},
        "interpretation_notes": interpretation_notes(rows),
    }
    (run_dir / "results.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    log_event(run_dir, "tool", "run_calculator", result={"result_sha256": results["result_sha256"][:12], "aggregate": aggregate})
    return results


def interpretation_notes(rows: list[dict]) -> list[str]:
    """Plausibility hints the wrapper attaches for the report gate. They never change a value."""
    notes = []
    for r in rows:
        if r["status"] != "OK":
            continue
        if r["E_P"] < 0.1 and abs(r["phase_shift_s"]) > 1.0:
            notes.append(f"{r['case']} / {r['signal']}: phase score {r['E_P']:.2f} from a {r['phase_shift_s']:+.1f} s shift. "
                         "On slowly varying signals (e.g. speed) the cross-correlation maximum is ill-defined; "
                         "read E_P with care and look at the other sub-scores.")
        if r["Z"] < 0.4 and r["E_S"] > 0.6:
            notes.append(f"{r['case']} / {r['signal']}: low corridor score but good slope score, typical for an "
                         "accumulating offset (drift) rather than wrong dynamics.")
    return notes
