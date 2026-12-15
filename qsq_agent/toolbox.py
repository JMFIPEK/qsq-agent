"""Helper toolbox the agent uses before the metric calculator runs.

All functions are plain, deterministic Python. The non-deterministic part of the workflow is
the *choice* of how to call them (which column is the time axis, which unit a column has, how to
align, which files belong together). Those choices live in plan.json with the reason and who
decided them, are logged, and are reviewed at the preparation gate. The functions never guess
silently: anything not backed by the data or the contract is returned as an open question.

Roles are REFERENCE and SIMULATION, read from two input folders. Two kinds of data:
time series (recordings with a time axis: map, convert, align, resample) and keyed tables
(contract with inputs.key, e.g. lidar points: pair the rows of both roles by a key column).
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np
import pandas as pd

from . import units
from .resources import resolve
from .audit import audited, log_event, sha256_dir, sha256_file

ROLES = ("REFERENCE", "SIMULATION")
TIME_CANDIDATES = ["t_s", "sim_time_s", "time_s", "time_ms", "time_us", "timestamp_ms", "time", "timestamp", "t"]
EPOCH_THRESHOLD_S = 1e5          # a "relative" time axis above this (in s) is really epoch time
GAP_FACTOR = 5.0                 # dt > 5x median dt counts as a gap
HARD_GAP_S = 0.5                 # any gap above this blocks the comparison
RATE_TOLERANCE = 0.01            # relative rate difference that counts as resampling


def load_contract(path: str | Path) -> dict:
    return json.loads(resolve(path).read_text(encoding="utf-8"))


def contract_parameters(contract: dict) -> dict:
    return contract.get("parameters") or contract["inputs"].get("parameters", {})


def _candidates(spec: dict, role: str) -> list[str]:
    c = spec["candidate_columns"]
    return c.get(role, []) if isinstance(c, dict) else c


def _read_json(run_dir, name: str) -> dict:
    return json.loads(Path(run_dir, name).read_text(encoding="utf-8"))


# --------------------------------------------------------------------------------------------
# 1. inspect
# --------------------------------------------------------------------------------------------

def _guess_time_column(df: pd.DataFrame, extra: list[str] = ()) -> str | None:
    for c in [*extra, *TIME_CANDIDATES]:
        if c in df.columns and pd.api.types.is_numeric_dtype(df[c]):
            return c
    return None


def describe_file(path: Path) -> dict:
    df = pd.read_csv(path)
    tcol = _guess_time_column(df)
    num = df.select_dtypes("number")
    info: dict = {"file": path.name, "rows": len(df), "columns": list(df.columns), "time_column": tcol,
                  "nan_cells": int(df.isna().sum().sum()),
                  "stats": {c: [float(num[c].min()), float(num[c].max())] for c in num.columns if num[c].notna().any()}}
    if tcol is not None and len(df) > 2:
        t = df[tcol].to_numpy(float)
        dt = np.diff(t)
        info.update({"t_start": float(t[0]), "t_end": float(t[-1]), "dt_median": float(np.median(dt)),
                     "dt_max": float(dt.max()), "monotonic": bool((dt > 0).all())})
        tu, _, _ = units.infer_time_unit(tcol, info["dt_median"])
        f = units.factor("s", tu)
        info["time_unit_guess"] = tu
        info["duration_s"] = float((t[-1] - t[0]) * f)
        info["rate_hz"] = float(1.0 / (info["dt_median"] * f)) if info["dt_median"] > 0 else None
    if any(c.endswith("_sent") for c in df.columns):
        info["kind"] = "command_log"
    elif tcol is not None:
        info["kind"] = "recording"
    else:
        info["kind"] = "table"
    return info


def _case_key(name: str) -> str:
    stem = Path(name).stem
    return re.sub(r"(_run\d+|_sent|_cmd|_commands|_simulated)$", "", stem, flags=re.I)


def scan_sources(reference_dir: str, simulation_dir: str) -> dict:
    """Describe every CSV in both folders and group them into cases (read only, no run folder)."""
    out: dict = {"files": {}, "cases": {}}
    for role, d in (("REFERENCE", reference_dir), ("SIMULATION", simulation_dir)):
        descs = [describe_file(p) for p in sorted(Path(d).glob("*.csv"))]
        out["files"][role] = descs
        for desc in descs:
            run = re.search(r"_run(\d+)$", Path(desc["file"]).stem)
            case = out["cases"].setdefault(_case_key(desc["file"]), {r: [] for r in ROLES} | {"SIMULATION_commands": []})
            key = "SIMULATION_commands" if (role == "SIMULATION" and desc["kind"] == "command_log") else role
            case[key].append({"file": desc["file"], "run": int(run.group(1)) if run else None})
    return out


@audited(summary=lambda out: {r: len(v) for r, v in out["files"].items()})
def inspect_sources(run_dir, reference_dir: str, simulation_dir: str) -> dict:
    out = scan_sources(reference_dir, simulation_dir)
    Path(run_dir, "inspection.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    return out


def applicability(contract: dict, scan: dict) -> dict:
    """Which required contract signals have a candidate column in each role (for the overview)."""
    missing = []
    keyed = "key" in contract["inputs"]
    kinds = ("recording", "table") if keyed else ("recording",)
    for role in ROLES:
        cols = set().union(*[set(f["columns"]) for f in scan["files"].get(role, []) if f["kind"] in kinds] or [set()])
        if not cols:
            missing.append(f"{role}: no recordings")
            continue
        if keyed:
            if not cols & set(contract["inputs"]["key"]["candidate_columns"]):
                missing.append(f"{role}: key column")
        elif not cols & set(contract["inputs"].get("time", {}).get("candidate_columns", []) + TIME_CANDIDATES):
            missing.append(f"{role}: time axis")
        for s in contract["inputs"]["signals"]:
            if s.get("required", True) and not cols & set(_candidates(s, role)):
                missing.append(f"{role}: {s['name']}")
    paired = sum(1 for c in scan["cases"].values() if c["REFERENCE"] and c["SIMULATION"])
    return {"applicable": not missing and paired > 0, "missing": missing, "paired_cases": paired}


# --------------------------------------------------------------------------------------------
# 2. propose plan (baseline proposal; the agent refines it, the user answers questions)
# --------------------------------------------------------------------------------------------

def _role_stats(files: list[dict]) -> dict:
    """min/max per column over all recordings of one role."""
    out: dict = {}
    for f in files:
        for c, (lo, hi) in f["stats"].items():
            a, b = out.get(c, (lo, hi))
            out[c] = (min(a, lo), max(b, hi))
    return out


def _map_unit(sig: dict, column: str, stats: dict) -> dict:
    lo, hi = stats.get(column, (np.nan, np.nan))
    raw, reason, confirm = units.infer_unit(column, sig["unit"], lo, hi, sig.get("plausible_range"))
    return {"unit": raw, "factor": units.factor(sig["unit"], raw) if sig["unit"] in units.FAMILIES else 1.0,
            "unit_reason": reason, "unit_needs_confirmation": confirm, "unit_decided_by": "toolbox rule"}


@audited(summary=lambda p: {"cases": len(p["cases"]), "open_questions": [q["id"] for q in p["open_questions"]]})
def propose_plan(run_dir, contract_path: str, reference_dir: str, simulation_dir: str,
                 grid_step_s: float | None = None) -> dict:
    contract = load_contract(contract_path)
    if "key" in contract["inputs"]:
        return _propose_keyed_plan(run_dir, contract_path, contract, reference_dir, simulation_dir)
    insp = _read_json(run_dir, "inspection.json")
    recs = {r: [f for f in insp["files"][r] if f["kind"] == "recording"] for r in ROLES}
    stats = {r: _role_stats(recs[r]) for r in ROLES}
    decisions, questions = [], []

    def decide(id_, topic, choice, rationale, confirm=False, by="toolbox rule"):
        decisions.append({"id": id_, "topic": topic, "choice": choice, "rationale": rationale,
                          "decided_by": by, "needs_confirmation": confirm})

    # pairing
    cases = []
    for name, c in sorted(insp["cases"].items()):
        if not c["REFERENCE"] or not c["SIMULATION"]:
            decide(f"skip_{name}", "pairing", "skip case", "no partner file in the other role")
            continue
        sim_run = sorted(c["SIMULATION"], key=lambda r: r["run"] or 0)[0]
        cases.append({"case": name, "REFERENCE": c["REFERENCE"][0]["file"], "SIMULATION": sim_run["file"],
                      "SIMULATION_commands": c["SIMULATION_commands"][0]["file"] if c["SIMULATION_commands"] else None,
                      "runs_available": len(c["SIMULATION"])})
    decide("pairing", "pairing", "pair files by identical case id (file name without _runN / _sent)",
           f"{len(cases)} case ids found in both folders")

    # time axis
    tspec = contract["inputs"].get("time", {"name": "t_s", "unit": "s", "candidate_columns": []})
    time_cfg = {}
    for role in ROLES:
        cols = recs[role][0]["columns"] if recs[role] else []
        col = next((c for c in [*tspec.get("candidate_columns", []), *TIME_CANDIDATES] if c in cols), None)
        raw, reason, confirm = units.infer_time_unit(col or "", recs[role][0].get("dt_median") if recs[role] else None)
        time_cfg[role] = {"column": col, "unit": raw, "factor": units.factor("s", raw), "origin": "first sample",
                          "decided_by": "toolbox rule", "reason": reason}
        if confirm:
            questions.append({"id": f"unit_time_{role}", "question": f"{role} time column '{col}': {reason}. Unit?",
                              "options": list(units.FAMILIES["s"]), "default": raw})
    decide("time_axis", "time axis", {r: f"{time_cfg[r]['column']} [{time_cfg[r]['unit']}]" for r in ROLES},
           "; ".join(f"{r}: {time_cfg[r]['reason']}" for r in ROLES),
           confirm=any(q["id"].startswith("unit_time") for q in questions))

    # signal mapping and units
    signals = {}
    for sig in contract["inputs"]["signals"]:
        entry = {"role": sig.get("role", "metric")}
        for role in ROLES:
            cols = recs[role][0]["columns"] if recs[role] else []
            present = [c for c in _candidates(sig, role) if c in cols]
            if not present:
                entry[role] = None
                continue
            entry[role] = {"column": present[0], "decided_by": "toolbox rule",
                           "reason": "only contract candidate present" if len(present) == 1
                           else "first contract candidate present (contract order = preference)"}
            entry[role] |= _map_unit(sig, present[0], stats[role])
            if len(present) > 1:
                questions.append({"id": f"map_{sig['name']}_{role}",
                                  "question": f"Several {role} columns could be '{sig['name']}' [{sig['unit']}]: {present}. Which one?",
                                  "options": present, "default": present[0]})
            elif entry[role]["unit_needs_confirmation"]:
                questions.append({"id": f"unit_{sig['name']}_{role}",
                                  "question": f"{role} column '{present[0]}' for '{sig['name']}': {entry[role]['unit_reason']}. Unit?",
                                  "options": list(units.FAMILIES.get(sig["unit"], {sig["unit"]: 1})), "default": entry[role]["unit"]})
        signals[sig["name"]] = entry
        decide(f"map_{sig['name']}", "signal mapping",
               {r: (f"{entry[r]['column']} [{entry[r]['unit']}]" if entry[r] else None) for r in ROLES},
               "; ".join(f"{r}: {entry[r]['reason']}, unit: {entry[r]['unit_reason']}" for r in ROLES if entry[r])
               or "no candidate column in either role",
               confirm=any(q["id"].endswith(f"{sig['name']}_{r}") for r in ROLES for q in questions))

    # alignment
    align = dict(contract["inputs"].get("alignment") or {"method": "none"})
    if align["method"] == "reference_command_match":
        common = [s for s in align["signals"] if signals.get(s) and signals[s]["REFERENCE"] and signals[s]["SIMULATION"]]
        align["signals"] = common
        if common:
            rationale = (f"time offset from matching the input commands {common} of both roles; the outputs are not "
                         "used, so a dynamic lag of the model stays visible to the metric")
        else:
            align = {"method": "none"}
            rationale = "no input command present in both roles"
    elif align["method"] == "command_log_match":
        if any(c["SIMULATION_commands"] for c in cases):
            rationale = ("simulation log starts before the first command; the offset comes from matching the input the "
                         "simulation applied against the command log (input side)")
        else:
            pedals = [s for s in align["applied"] if signals.get(s) and signals[s]["REFERENCE"] and signals[s]["SIMULATION"]]
            if pedals:
                align = {"method": "reference_command_match", "signals": pedals, "max_offset_s": align["max_offset_s"],
                         "fallback_from": "command_log_match"}
                rationale = (f"no command log next to the simulation recordings; fallback: offset from matching the input "
                             f"commands {pedals} of both roles. A closed-loop pedal wrapper can change the applied pedal "
                             "values, check the alignment figure")
            else:
                align = {"method": "none"}
                rationale = "no command log next to the simulation recordings and no input command in both roles"
    else:
        rationale = "the contract defines no alignment"
    if align["method"] == "none":
        questions.append({"id": "alignment", "question": "Nothing to align on. Are both time axes already referenced "
                          "to the same event (e.g. first command)?", "options": ["yes", "no"], "default": "no"})
    decide("alignment", "time alignment", align["method"], rationale, confirm=True)

    # grid
    params = {k: v["default"] for k, v in contract_parameters(contract).items()}
    ref_rate = recs["REFERENCE"][0].get("rate_hz") if recs["REFERENCE"] else None
    step = grid_step_s or (1.0 / ref_rate if ref_rate else None) or params.get("grid_step_s", 0.01)
    step = float(round(step, 6))
    decide("grid", "resampling", {"step_s": step, "window": "common overlap after alignment", "interpolation": "linear"},
           "native reference rate; signals of the other role are interpolated onto it", confirm=True)
    params["grid_step_s"] = step

    plan = {"contract": Path(contract_path).as_posix(), "metric": contract["id"],
            "sources": {"REFERENCE": reference_dir, "SIMULATION": simulation_dir},
            "cases": cases, "time": time_cfg, "signals": signals, "alignment": align,
            "grid": {"step_s": step, "window": "common_overlap"}, "parameters": params,
            "decisions": decisions, "open_questions": questions, "answers": {}}
    Path(run_dir, "plan.json").write_text(json.dumps(plan, indent=2), encoding="utf-8")
    return plan


def answer_question(run_dir, qid: str, answer: str, by: str = "user") -> dict:
    """Record a user answer and apply it to the plan."""
    p = Path(run_dir, "plan.json")
    plan = json.loads(p.read_text(encoding="utf-8"))
    contract = load_contract(plan["contract"])
    plan["answers"][qid] = {"answer": answer, "by": by}
    note = f"answered by {by}"
    if m := re.match(r"map_(.+)_(REFERENCE|SIMULATION)$", qid):
        sig, role = m.group(1), m.group(2)
        spec = next(s for s in contract["inputs"]["signals"] if s["name"] == sig)
        insp = _read_json(run_dir, "inspection.json")
        stats = _role_stats([f for f in insp["files"][role] if f["kind"] == "recording"])
        plan["signals"][sig][role] = {"column": answer, "decided_by": "user", "reason": note} | _map_unit(spec, answer, stats)
        e = plan["signals"][sig][role]
        if e["unit_needs_confirmation"] and f"unit_{sig}_{role}" not in plan["answers"]:
            plan["open_questions"].append({"id": f"unit_{sig}_{role}",
                                           "question": f"{role} column '{answer}' for '{sig}': {e['unit_reason']}. Unit?",
                                           "options": list(units.FAMILIES.get(spec["unit"], {spec["unit"]: 1})),
                                           "default": e["unit"]})
    elif m := re.match(r"unit_time_(REFERENCE|SIMULATION)$", qid):
        plan["time"][m.group(1)] |= {"unit": answer, "factor": units.factor("s", answer), "decided_by": "user", "reason": note}
    elif m := re.match(r"unit_(.+)_(REFERENCE|SIMULATION)$", qid):
        sig, role = m.group(1), m.group(2)
        canonical = next(s["unit"] for s in contract["inputs"]["signals"] if s["name"] == sig)
        plan["signals"][sig][role] |= {"unit": answer, "factor": units.factor(canonical, answer),
                                       "unit_reason": note, "unit_needs_confirmation": False, "unit_decided_by": "user"}
    elif qid == "alignment" and answer == "yes":
        plan["alignment"] = {"method": "none", "decided_by": "user"}
    elif m := re.match(r"key_(REFERENCE|SIMULATION)$", qid):
        plan["key"][m.group(1)] = {"column": answer, "decided_by": "user", "reason": note}
    elif qid.startswith("acceptance:"):
        # value "<operator> <threshold> [absolute]", only ever from the user, e.g. "less_equal 0.1 absolute"
        op, thr, *flag = answer.split()
        plan.setdefault("acceptance", {})[qid.split(":", 1)[1]] = {"threshold": float(thr), "operator": op,
                                                                    "absolute": flag == ["absolute"]}
    p.write_text(json.dumps(plan, indent=2), encoding="utf-8")
    log_event(run_dir, "human", "answer", question=qid, answer=answer, by=by)
    return plan


# --------------------------------------------------------------------------------------------
# 3. loading and alignment helpers
# --------------------------------------------------------------------------------------------

def load_role(plan: dict, role: str, file: str) -> tuple[pd.DataFrame, list[dict]]:
    """Read one raw file and return canonical columns (t_s in s from the first sample, signals in
    contract units) plus the list of operations applied."""
    df = pd.read_csv(Path(plan["sources"][role]) / file)
    ops = []
    tc = plan["time"][role]
    t = df[tc["column"]].to_numpy(float) * tc["factor"]
    if tc["factor"] != 1.0:
        ops.append({"operation": "convert time unit", "parameters": f"{tc['column']} [{tc['unit']}] x {tc['factor']:g} -> s",
                    "reason": tc["reason"], "decided_by": tc["decided_by"]})
    bad = t > EPOCH_THRESHOLD_S
    if bad.any() and not bad.all():
        df, t = df[~bad].reset_index(drop=True), t[~bad]
        ops.append({"operation": "drop rows", "parameters": f"{int(bad.sum())} row(s) with an absolute (epoch) timestamp",
                    "reason": "logger quirk: relative time axis interrupted by epoch values", "decided_by": "toolbox rule"})
    if t[0] != 0.0:
        ops.append({"operation": "set time origin", "parameters": f"t_s = t - {t[0]:.6g} s",
                    "reason": "time axes start at the first sample of each file", "decided_by": "toolbox rule"})
    out = {"t_s": t - t[0]}
    for name, m in plan["signals"].items():
        e = m.get(role)
        if not e or e["column"] not in df:
            continue
        v = df[e["column"]].astype(float)
        if v.isna().any():
            ops.append({"operation": "fill missing values", "parameters": f"{e['column']}: {int(v.isna().sum())} NaN, linear",
                        "reason": "isolated gaps, below the error threshold of the quality check", "decided_by": "toolbox rule"})
            v = v.interpolate(limit_direction="both")
        out[name] = v.to_numpy(float) * e["factor"]
        ops.append({"operation": "map signal", "parameters": f"{e['column']} -> {name}", "reason": e["reason"],
                    "decided_by": e["decided_by"]})
        if e["factor"] != 1.0:
            ops.append({"operation": "convert unit", "parameters": f"{name}: {e['unit']} x {e['factor']:g}",
                        "reason": e["unit_reason"], "decided_by": e.get("unit_decided_by", e["decided_by"])})
    return pd.DataFrame(out), ops


def _command(df: pd.DataFrame, names: list[str]) -> np.ndarray:
    """One command trace: first signal minus second (e.g. throttle - brake)."""
    u = df[names[0]].to_numpy(float)
    return u - df[names[1]].to_numpy(float) if len(names) > 1 else u


def estimate_offset(plan: dict, case: dict, ref: pd.DataFrame, sim: pd.DataFrame, step: float = 0.01) -> dict:
    """Seconds by which events appear later on the simulation axis than on the reference axis."""
    a = plan["alignment"]
    if a["method"] == "reference_command_match":
        n = a["signals"]
        r = np.interp(np.arange(0, ref["t_s"].iloc[-1], step), ref["t_s"], _command(ref, n))
        s = np.interp(np.arange(0, sim["t_s"].iloc[-1], step), sim["t_s"], _command(sim, n))
        kmax = int(round(a["max_offset_s"] / step))
        best = (np.inf, 0)
        for k in range(-kmax, kmax + 1):
            i0, i1 = max(0, -k), min(len(r), len(s) - k)
            if i1 - i0 < 0.5 * min(len(r), len(s)):
                continue
            mse = float(np.mean((s[i0 + k:i1 + k] - r[i0:i1]) ** 2))
            best = min(best, (mse, k))
        return {"offset_s": round(best[1] * step, 6), "residual_mse": best[0], "at_limit": abs(best[1]) >= kmax - 1,
                "signal_std": float(np.std(r))}
    if a["method"] == "command_log_match" and case.get("SIMULATION_commands"):
        cmd = pd.read_csv(Path(plan["sources"]["SIMULATION"]) / case["SIMULATION_commands"])
        t_cmd = cmd[a["log_time"]].to_numpy(float)
        g = np.arange(0.0, min(sim["t_s"].iloc[-1], t_cmd[-1]), step)
        applied = np.interp(g, sim["t_s"], _command(sim, a["applied"]))
        sent = np.interp(g, t_cmd, _command(cmd, a["log_columns"]))
        kmax = int(a["max_offset_s"] / step)
        err = np.array([np.mean((applied[k:] - sent[:len(sent) - k]) ** 2) for k in range(kmax)])
        k = int(np.argmin(err))
        return {"offset_s": round(k * step, 6), "residual_mse": float(err[k]), "at_limit": k >= kmax - 2,
                "signal_std": float(np.std(sent))}
    return {"offset_s": 0.0, "residual_mse": None, "at_limit": False, "signal_std": None}


# --------------------------------------------------------------------------------------------
# 4. data quality check (raw data + plan, before preparation)
# --------------------------------------------------------------------------------------------

@audited(summary=lambda r: {"errors": r["n_error"], "warnings": r["n_warn"], "questions": r["n_question"]})
def check_quality(run_dir) -> dict:
    plan = _read_json(run_dir, "plan.json")
    contract = load_contract(plan["contract"])
    if plan.get("key"):
        return _write_quality(run_dir, _keyed_findings(plan, contract))
    pre = contract["inputs"].get("preconditions", {})
    spec = {s["name"]: s for s in contract["inputs"]["signals"]}
    step = plan["grid"]["step_s"]
    findings = []

    def add(sev, case, check, msg, **kw):
        findings.append({"severity": sev, "case": case, "check": check, "message": msg, **kw})

    for q in plan["open_questions"]:
        if q["id"] not in plan["answers"]:
            add("question", None, "open_question", q["question"], question_id=q["id"], options=q["options"],
                default=q.get("default"))
    if plan["answers"].get("alignment", {}).get("answer") == "no":
        add("error", None, "alignment", "the time axes are not referenced to the same event and there is nothing to align "
            "on: provide a command log next to the simulation recordings or the input commands in both roles")
    if plan["alignment"].get("fallback_from"):
        add("warn", None, "alignment", f"contract asks for {plan['alignment']['fallback_from']}, but no command log was "
            "found; offset taken from the input commands of both roles instead")
    for role in ROLES:
        t = plan["time"][role]
        if t["factor"] != 1.0:
            add("warn", None, "unit", f"{role}: time column '{t['column']}' is in {t['unit']}, converted to s ({t['reason']})")
    for name, m in plan["signals"].items():
        for role in ROLES:
            if m.get(role) and m[role]["factor"] != 1.0:
                add("warn", None, "unit", f"{role}: '{m[role]['column']}' is in {m[role]['unit']}, converted to "
                    f"{spec[name]['unit']} (x {m[role]['factor']:g}; {m[role]['unit_reason']})")
            if m.get(role) is None and spec[name].get("required", True):
                add("error", None, "signal_missing", f"{role}: no column for required signal '{name}' "
                    f"(candidates {_candidates(spec[name], role)})")

    for c in plan["cases"]:
        name = c["case"]
        frames = {}
        for role in ROLES:
            df, _ = load_role(plan, role, c[role])
            raw = pd.read_csv(Path(plan["sources"][role]) / c[role])
            frames[role] = df
            t = df["t_s"].to_numpy(float)
            dt = np.diff(t)
            if (dt <= 0).any():
                add("error", name, "time", f"{role}: time axis not strictly increasing")
                continue
            med, dtmax = float(np.median(dt)), float(dt.max())
            rate = 1.0 / med
            if dtmax > HARD_GAP_S:
                add("error", name, "gap", f"{role}: gap of {dtmax:.2f} s in the time axis (limit {HARD_GAP_S} s)")
            elif dtmax > GAP_FACTOR * med:
                add("warn", name, "gap", f"{role}: irregular sampling, max step {dtmax*1000:.0f} ms vs median {med*1000:.0f} ms")
            if abs(rate * step - 1.0) > RATE_TOLERANCE:
                add("warn", name, "resampling", f"{role}: sampled at {rate:.0f} Hz, will be interpolated onto the "
                    f"{1/step:.0f} Hz grid (linear)")
            if "min_duration_s" in pre and t[-1] < pre["min_duration_s"]:
                add("error", name, "duration", f"{role}: only {t[-1]:.1f} s (min {pre['min_duration_s']} s)")
            for sname in plan["signals"]:
                if sname not in df:
                    continue
                s = spec[sname]
                if rate < s.get("min_sample_rate_hz", 0):
                    add("error", name, "sample_rate", f"{role}: '{sname}' at {rate:.1f} Hz, needs >= {s['min_sample_rate_hz']} Hz")
                if (pr := s.get("plausible_range")):
                    v = df[sname].to_numpy(float)
                    out = float(np.mean((v < pr[0]) | (v > pr[1])))
                    if out > 0.01:
                        add("error", name, "plausibility", f"{role}: {out:.0%} of '{sname}' outside {pr} {s['unit']} "
                            "after conversion; check the column and its unit")
                nan = float(raw[plan["signals"][sname][role]["column"]].isna().mean())
                if nan > 0.05:
                    add("error", name, "nan", f"{role}: {nan:.0%} missing values in '{sname}'")
                elif nan > 0:
                    add("warn", name, "nan", f"{role}: {nan:.1%} missing values in '{sname}' (will be interpolated)")
        if len(frames) < 2:
            continue

        al = estimate_offset(plan, c, frames["REFERENCE"], frames["SIMULATION"])
        off = al["offset_s"]
        if plan["alignment"]["method"] != "none":
            if al["signal_std"] is not None and al["signal_std"] < 1e-3:
                add("error", name, "alignment", "input commands are almost constant, the offset cannot be estimated")
            elif al["at_limit"]:
                add("error", name, "alignment", f"offset hit the search limit ({off:+.2f} s), alignment unreliable")
            elif al["residual_mse"] > 1e-3:
                add("warn", name, "alignment", f"offset {off:+.2f} s but residual MSE {al['residual_mse']:.2g} of the "
                    "commands is high")
            else:
                add("info", name, "alignment", f"events appear {off:+.2f} s later on the simulation axis "
                    f"(residual MSE {al['residual_mse']:.1e})")
        t_r, t_s = frames["REFERENCE"]["t_s"], frames["SIMULATION"]["t_s"] - off
        overlap = float(min(t_r.iloc[-1], t_s.iloc[-1]) - max(0.0, t_s.iloc[0]))
        if "min_overlap_s" in pre and overlap < pre["min_overlap_s"]:
            add("error", name, "overlap", f"common window only {overlap:.1f} s (min {pre['min_overlap_s']} s)")
        if "min_overlap_ratio" in pre and overlap / t_r.iloc[-1] < pre["min_overlap_ratio"]:
            add("error", name, "overlap", f"common window covers only {overlap / t_r.iloc[-1]:.0%} of the reference")
        if c["runs_available"] < 2:
            add("warn", name, "runs", "one simulation run only, repeatability not checked")

    if pre.get("native_domain_note"):
        add("deviation", None, "domain", pre["native_domain_note"])
    return _write_quality(run_dir, findings)


def _write_quality(run_dir, findings: list[dict]) -> dict:
    n_err = sum(f["severity"] == "error" for f in findings)
    n_warn = sum(f["severity"] in ("warn", "deviation") for f in findings)
    n_q = sum(f["severity"] == "question" for f in findings)
    result = {"ok": n_err == 0 and n_q == 0, "n_error": n_err, "n_warn": n_warn, "n_question": n_q, "findings": findings}
    Path(run_dir, "quality.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


# --------------------------------------------------------------------------------------------
# 5. preparation into the fixed prepared/ folder structure
# --------------------------------------------------------------------------------------------

@audited(summary=lambda m: {"cases": len(m["cases"]), "operations": m["n_operations"], "prepared_sha256": m["prepared_sha256"][:12]})
def prepare(run_dir) -> dict:
    """Write prepared/reference/<case>.csv and prepared/simulation/<case>.csv on one shared grid,
    plus prepared/operations.json (every operation applied, with reason and who decided it)."""
    plan_path = Path(run_dir, "plan.json")
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    if plan.get("key"):
        return _prepare_keyed(run_dir, plan_path, plan)
    prep = Path(run_dir, "prepared")
    for d in ("reference", "simulation"):
        (prep / d).mkdir(parents=True, exist_ok=True)
    step = plan["grid"]["step_s"]
    decision = {d["id"]: d for d in plan["decisions"]}
    align_by = plan["alignment"].get("decided_by", decision["alignment"]["decided_by"])
    manifest = {"plan_sha256": sha256_file(plan_path), "grid_step_s": step, "signals": list(plan["signals"]), "cases": []}
    operations = []

    for c in plan["cases"]:
        ref, ops_r = load_role(plan, "REFERENCE", c["REFERENCE"])
        sim, ops_s = load_role(plan, "SIMULATION", c["SIMULATION"])
        operations += [{"case": c["case"], "role": "REFERENCE", **o} for o in ops_r]
        operations += [{"case": c["case"], "role": "SIMULATION", **o} for o in ops_s]
        al = estimate_offset(plan, c, ref, sim)
        off = al["offset_s"]
        if plan["alignment"]["method"] != "none":
            operations.append({"case": c["case"], "role": "SIMULATION", "operation": "shift time (alignment)",
                               "parameters": f"t_s - ({off:+.3f} s), {plan['alignment']['method']}, residual MSE "
                                             f"{al['residual_mse']:.1e}",
                               "reason": decision["alignment"]["rationale"], "decided_by": align_by})
        t_r = ref["t_s"].to_numpy(float)
        t_s = sim["t_s"].to_numpy(float) - off
        t0, t1 = max(t_r[0], t_s[0], 0.0), min(t_r[-1], t_s[-1])
        grid = np.round(np.arange(t0, t1 + 1e-9, step), 6)
        operations.append({"case": c["case"], "role": "both", "operation": "crop to common window",
                           "parameters": f"{grid[0]:.2f} s to {grid[-1]:.2f} s",
                           "reason": "only the overlap of both roles is compared", "decided_by": "toolbox rule"})
        operations.append({"case": c["case"], "role": "both", "operation": "resample",
                           "parameters": f"linear interpolation onto a {step:g} s grid ({len(grid)} samples)",
                           "reason": decision["grid"]["rationale"], "decided_by": decision["grid"]["decided_by"]})
        names = [n for n in plan["signals"] if n in ref and n in sim]
        pr, ps = {"t_s": grid}, {"t_s": grid}
        for n in names:
            pr[n] = np.interp(grid, t_r, ref[n].to_numpy(float))
            ps[n] = np.interp(grid, t_s, sim[n].to_numpy(float))
        pd.DataFrame(pr).to_csv(prep / "reference" / f"{c['case']}.csv", index=False, float_format="%.6f")
        pd.DataFrame(ps).to_csv(prep / "simulation" / f"{c['case']}.csv", index=False, float_format="%.6f")
        manifest["cases"].append({
            "case": c["case"], "offset_s": off, "t_start": float(grid[0]), "t_end": float(grid[-1]),
            "samples": int(len(grid)), "signals": names,
            "raw_sha256": {r: sha256_file(Path(plan["sources"][r]) / c[r]) for r in ROLES}})
    for i, o in enumerate(operations, 1):
        o["step"] = i
    (prep / "operations.json").write_text(json.dumps(operations, indent=2), encoding="utf-8")
    manifest["n_operations"] = len(operations)
    manifest["prepared_sha256"] = sha256_dir(prep)
    (prep / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def set_qsq_name(run_dir, name: str) -> None:
    """metadata.name of the QSQ file, proposed by the agent and confirmed by the user at gate 1."""
    p = Path(run_dir, "plan.json")
    plan = json.loads(p.read_text(encoding="utf-8"))
    plan["qsq_name"] = name
    p.write_text(json.dumps(plan, indent=2), encoding="utf-8")
    log_event(run_dir, "agent", "set_qsq_name", name=name)


from .keyed import _keyed_findings, _prepare_keyed, _propose_keyed_plan  # noqa: E402  (keyed tables)
