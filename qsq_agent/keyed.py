"""Keyed tables: data without a time axis whose rows are paired by a key column (e.g. lidar points
with a measurement ID). Plan, quality check and preparation for contracts with `inputs.key`.

The rows of both roles are paired by the key, never by row order: two files with the same points
in a different order would otherwise give a large error that is not in the data.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from . import toolbox as tb
from .audit import sha256_dir, sha256_file

MIN_MATCHED_RATIO = 0.5          # below this share of matched keys the comparison is refused


def _propose_keyed_plan(run_dir, contract_path: str, contract: dict, reference_dir: str, simulation_dir: str) -> dict:
    insp = tb._read_json(run_dir, "inspection.json")
    recs = {r: [f for f in insp["files"][r] if f["kind"] in ("recording", "table")] for r in tb.ROLES}
    stats = {r: tb._role_stats(recs[r]) for r in tb.ROLES}
    decisions, questions = [], []

    def decide(id_, topic, choice, rationale, confirm=False, by="toolbox rule"):
        decisions.append({"id": id_, "topic": topic, "choice": choice, "rationale": rationale,
                          "decided_by": by, "needs_confirmation": confirm})

    cases = []
    for name, c in sorted(insp["cases"].items()):
        if not c["REFERENCE"] or not c["SIMULATION"]:
            decide(f"skip_{name}", "pairing", "skip case", "no partner file in the other role")
            continue
        cases.append({"case": name, "REFERENCE": c["REFERENCE"][0]["file"], "SIMULATION": c["SIMULATION"][0]["file"],
                      "runs_available": len(c["SIMULATION"])})
    decide("pairing", "pairing", "pair files by case id (file name without _runN / _simulated)",
           f"{len(cases)} case ids found in both folders")

    kspec = contract["inputs"]["key"]
    key = {"name": kspec["name"]}
    for role in tb.ROLES:
        cols = recs[role][0]["columns"] if recs[role] else []
        present = [c for c in kspec["candidate_columns"] if c in cols]
        key[role] = {"column": present[0] if present else None, "decided_by": "toolbox rule",
                     "reason": "contract key candidate present" if present else "no key candidate in the columns"}
        if len(present) != 1:
            questions.append({"id": f"key_{role}", "question": f"Which {role} column identifies the same point in both "
                              f"roles ({kspec.get('description', kspec['name'])})?", "options": present or cols,
                              "default": present[0] if present else None})
    decide("key", "row pairing", {r: key[r]["column"] for r in tb.ROLES},
           "rows are paired by the key, never by row order", confirm=True)

    signals = {}
    for sig in contract["inputs"]["signals"]:
        entry = {"role": sig.get("role", "metric")}
        for role in tb.ROLES:
            cols = recs[role][0]["columns"] if recs[role] else []
            present = [c for c in tb._candidates(sig, role) if c in cols]
            if not present:
                entry[role] = None
                continue
            entry[role] = {"column": present[0], "decided_by": "toolbox rule", "reason": "contract candidate present"}
            entry[role] |= tb._map_unit(sig, present[0], stats[role])
            if len(present) > 1:
                questions.append({"id": f"map_{sig['name']}_{role}", "options": present, "default": present[0],
                                  "question": f"Several {role} columns could be '{sig['name']}' [{sig['unit']}]: {present}. Which one?"})
        signals[sig["name"]] = entry
        decide(f"map_{sig['name']}", "signal mapping",
               {r: (f"{entry[r]['column']} [{entry[r]['unit']}]" if entry[r] else None) for r in tb.ROLES},
               "; ".join(f"{r}: {entry[r]['reason']}, unit: {entry[r]['unit_reason']}" for r in tb.ROLES if entry[r])
               or "no candidate column in either role")

    params = {k: v["default"] for k, v in tb.contract_parameters(contract).items()}
    plan = {"contract": Path(contract_path).as_posix(), "metric": contract["id"],
            "sources": {"REFERENCE": reference_dir, "SIMULATION": simulation_dir},
            "cases": cases, "key": key, "signals": signals, "parameters": params,
            "decisions": decisions, "open_questions": questions, "answers": {}}
    Path(run_dir, "plan.json").write_text(json.dumps(plan, indent=2), encoding="utf-8")
    return plan


def _load_keyed(plan: dict, role: str, file: str) -> tuple[pd.DataFrame, list[dict]]:
    df = pd.read_csv(Path(plan["sources"][role]) / file)
    k = plan["key"][role]
    out = {plan["key"]["name"]: df[k["column"]].to_numpy()}
    ops = [{"operation": "map key", "parameters": f"{k['column']} -> {plan['key']['name']}", "reason": k["reason"],
            "decided_by": k["decided_by"]}]
    for name, m in plan["signals"].items():
        e = m.get(role)
        if not e or e["column"] not in df:
            continue
        out[name] = df[e["column"]].astype(float).to_numpy() * e["factor"]
        ops.append({"operation": "map signal", "parameters": f"{e['column']} -> {name}", "reason": e["reason"],
                    "decided_by": e["decided_by"]})
        if e["factor"] != 1.0:
            ops.append({"operation": "convert unit", "parameters": f"{name}: {e['unit']} x {e['factor']:g}",
                        "reason": e["unit_reason"], "decided_by": e.get("unit_decided_by", e["decided_by"])})
    return pd.DataFrame(out), ops


def _keyed_findings(plan: dict, contract: dict) -> list[dict]:
    spec = {s["name"]: s for s in contract["inputs"]["signals"]}
    key = plan["key"]["name"]
    findings = []

    def add(sev, case, check, msg, **kw):
        findings.append({"severity": sev, "case": case, "check": check, "message": msg, **kw})

    for q in plan["open_questions"]:
        if q["id"] not in plan["answers"]:
            add("question", None, "open_question", q["question"], question_id=q["id"], options=q["options"],
                default=q.get("default"))
    if any(plan["key"][r]["column"] is None for r in tb.ROLES):
        return findings
    for name, m in plan["signals"].items():
        for role in tb.ROLES:
            if m.get(role) is None and spec[name].get("required", True):
                add("error", None, "signal_missing", f"{role}: no column for required signal '{name}'")
    if any(f["severity"] == "error" for f in findings):
        return findings

    for c in plan["cases"]:
        frames = {r: _load_keyed(plan, r, c[r])[0] for r in tb.ROLES}
        for role, df in frames.items():
            if df[key].duplicated().any():
                add("error", c["case"], "key", f"{role}: key '{plan['key'][role]['column']}' is not unique")
            nan = float(df.drop(columns=key).isna().mean().max())
            if nan > 0:
                add("error" if nan > 0.05 else "warn", c["case"], "nan", f"{role}: {nan:.1%} missing values")
        ref, sim = frames["REFERENCE"], frames["SIMULATION"]
        common = set(ref[key]) & set(sim[key])
        ratio = len(common) / max(len(ref), 1)
        if ratio < MIN_MATCHED_RATIO:
            add("error", c["case"], "key", f"only {len(common)} of {len(ref)} reference keys found in the simulation")
        elif len(common) < max(len(ref), len(sim)):
            add("warn", c["case"], "key", f"{len(common)} keys in both roles; {len(ref) - len(common)} reference and "
                f"{len(sim) - len(common)} simulation rows without partner are dropped")
        else:
            add("info", c["case"], "key", f"all {len(common)} keys found in both roles")
        if len(ref) == len(sim) and not np.array_equal(ref[key].to_numpy(), sim[key].to_numpy()):
            add("warn", c["case"], "order", "the rows are in a different order in both files; pairing by row order "
                "would compare different points, they are paired by the key instead")
        if c["runs_available"] < 2:
            add("warn", c["case"], "runs", "one simulation run only, repeatability not checked")
    return findings


def _prepare_keyed(run_dir, plan_path: Path, plan: dict) -> dict:
    prep = Path(run_dir, "prepared")
    for d in ("reference", "simulation"):
        (prep / d).mkdir(parents=True, exist_ok=True)
    key = plan["key"]["name"]
    manifest = {"plan_sha256": sha256_file(plan_path), "grid_step_s": None, "key": key, "signals": list(plan["signals"]),
                "cases": []}
    operations = []
    for c in plan["cases"]:
        ref, ops_r = _load_keyed(plan, "REFERENCE", c["REFERENCE"])
        sim, ops_s = _load_keyed(plan, "SIMULATION", c["SIMULATION"])
        operations += [{"case": c["case"], "role": "REFERENCE", **o} for o in ops_r]
        operations += [{"case": c["case"], "role": "SIMULATION", **o} for o in ops_s]
        names = [n for n in plan["signals"] if n in ref and n in sim]
        both = ref[[key, *names]].merge(sim[[key, *names]], on=key, suffixes=("_r", "_s")).sort_values(key)
        operations.append({"case": c["case"], "role": "both", "operation": "pair rows by key",
                           "parameters": f"{len(both)} rows with the same '{key}' in both roles, sorted by '{key}'",
                           "reason": "rows are paired by the key, never by row order",
                           "decided_by": plan["key"]["REFERENCE"]["decided_by"]})
        pd.DataFrame({key: both[key], **{n: both[f"{n}_r"] for n in names}}).to_csv(
            prep / "reference" / f"{c['case']}.csv", index=False, float_format="%.9g")
        pd.DataFrame({key: both[key], **{n: both[f"{n}_s"] for n in names}}).to_csv(
            prep / "simulation" / f"{c['case']}.csv", index=False, float_format="%.9g")
        manifest["cases"].append({"case": c["case"], "key": key, "samples": int(len(both)), "signals": names,
                                  "raw_sha256": {r: sha256_file(Path(plan["sources"][r]) / c[r]) for r in tb.ROLES}})
    for i, o in enumerate(operations, 1):
        o["step"] = i
    (prep / "operations.json").write_text(json.dumps(operations, indent=2), encoding="utf-8")
    manifest["n_operations"] = len(operations)
    manifest["prepared_sha256"] = sha256_dir(prep)
    (prep / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest
