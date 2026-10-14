"""Helper toolbox the agent uses before the metric calculator runs.

All functions are plain, deterministic Python. The non-deterministic part of the workflow is
the *choice* of how to call them (which column is the time axis, how to align, which files
belong together). Those choices live in plan.json, are logged, and are reviewed at the
preparation gate. The functions themselves never guess silently: anything ambiguous is
returned as an open question.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np
import pandas as pd

from .audit import audited, log_event, sha256_dir, sha256_file

TIME_CANDIDATES = ["t_s", "sim_time_s", "time_s", "time", "t"]
EPOCH_THRESHOLD_S = 1e5          # a "relative" time axis above this is really epoch time
GAP_FACTOR = 5.0                 # dt > 5x median dt counts as a gap
HARD_GAP_S = 0.5                 # any gap above this blocks the comparison


def load_contract(path: str | Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


# --------------------------------------------------------------------------------------------
# 1. inspect
# --------------------------------------------------------------------------------------------

def _guess_time_column(df: pd.DataFrame) -> str | None:
    for c in TIME_CANDIDATES:
        if c in df.columns and pd.api.types.is_numeric_dtype(df[c]):
            return c
    return None


def describe_file(path: Path) -> dict:
    df = pd.read_csv(path)
    tcol = _guess_time_column(df)
    info: dict = {"file": path.name, "rows": len(df), "columns": list(df.columns), "time_column": tcol,
                  "nan_cells": int(df.isna().sum().sum())}
    if tcol is not None and len(df) > 2:
        t = df[tcol].to_numpy(float)
        epoch_rows = int((t > EPOCH_THRESHOLD_S).sum())
        tv = t[t <= EPOCH_THRESHOLD_S] if epoch_rows < len(t) else t
        dt = np.diff(tv)
        info.update({
            "t_start": float(tv[0]), "t_end": float(tv[-1]), "duration_s": float(tv[-1] - tv[0]),
            "dt_median": float(np.median(dt)), "dt_max": float(dt.max()),
            "rate_hz": float(1.0 / np.median(dt)) if np.median(dt) > 0 else None,
            "monotonic": bool((dt > 0).all()), "epoch_rows": epoch_rows,
        })
    if any(c.endswith("_sent") for c in df.columns):
        info["kind"] = "command_log"
    elif tcol is not None:
        info["kind"] = "recording"
    else:
        info["kind"] = "unknown"
    return info


def _case_key(name: str) -> str:
    stem = Path(name).stem
    return re.sub(r"(_run\d+|_sent|_cmd|_commands)$", "", stem)


@audited(summary=lambda out: {r: len(v) for r, v in out["files"].items()})
def inspect_sources(run_dir, real_dir: str, sim_dir: str) -> dict:
    """Describe every CSV in the reference and simulation folders and group them into cases."""
    out: dict = {"files": {}, "cases": {}}
    for role, d in (("REAL", real_dir), ("SIM", sim_dir)):
        descs = [describe_file(p) for p in sorted(Path(d).glob("*.csv"))]
        out["files"][role] = descs
        for desc in descs:
            run = re.search(r"_run(\d+)$", Path(desc["file"]).stem)
            case = out["cases"].setdefault(_case_key(desc["file"]), {"REAL": [], "SIM": [], "SIM_commands": []})
            key = "SIM_commands" if (role == "SIM" and desc["kind"] == "command_log") else role
            case[key].append({"file": desc["file"], "run": int(run.group(1)) if run else None})
    Path(run_dir, "inspection.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    return out


# --------------------------------------------------------------------------------------------
# 2. propose plan (baseline proposal; an LLM agent or the user refines it)
# --------------------------------------------------------------------------------------------

@audited(summary=lambda p: {"cases": len(p["cases"]), "open_questions": [q["id"] for q in p["open_questions"]]})
def propose_plan(run_dir, contract_path: str, real_dir: str, sim_dir: str, grid_step_s: float | None = None) -> dict:
    contract = load_contract(contract_path)
    insp = json.loads(Path(run_dir, "inspection.json").read_text(encoding="utf-8"))
    real0 = insp["files"]["REAL"][0]
    sim0 = next(f for f in insp["files"]["SIM"] if f["kind"] == "recording")
    cmd0 = next((f for f in insp["files"]["SIM"] if f["kind"] == "command_log"), None)

    decisions, questions = [], []

    cases = []
    for name, c in sorted(insp["cases"].items()):
        if not c["REAL"] or not c["SIM"]:
            decisions.append({"id": f"skip_{name}", "topic": "pairing", "choice": "skip case",
                              "rationale": "no partner file in the other role", "needs_confirmation": False})
            continue
        sim_run = sorted(c["SIM"], key=lambda r: r["run"] or 0)[0]
        cases.append({"case": name, "REAL": c["REAL"][0]["file"], "SIM": sim_run["file"],
                      "SIM_commands": c["SIM_commands"][0]["file"] if c["SIM_commands"] else None,
                      "runs_available": len(c["SIM"])})
    decisions.append({"id": "pairing", "topic": "pairing", "choice": "pair files by identical case id (file name without _runN / _sent)",
                      "rationale": f"{len(cases)} case ids found in both folders", "needs_confirmation": False})

    signals = {}
    for sig in contract["inputs"]["signals"]:
        entry = {"filter": None}
        for role, cols in (("REAL", real0["columns"]), ("SIM", sim0["columns"])):
            present = [c for c in sig["candidate_columns"][role] if c in cols]
            entry[role] = present[0] if present else None
            if len(present) > 1:
                questions.append({
                    "id": f"map_{sig['name']}_{role}",
                    "question": f"Several {role} columns could be '{sig['name']}' [{sig['unit']}]: {present}. Which one?",
                    "options": present, "default": present[0]})
        signals[sig["name"]] = entry
        decisions.append({"id": f"map_{sig['name']}", "topic": "signal mapping",
                          "choice": {"REAL": entry["REAL"], "SIM": entry["SIM"]},
                          "rationale": "first contract candidate present in the file",
                          "needs_confirmation": any(q["id"].startswith(f"map_{sig['name']}") for q in questions)})

    time_cfg = {"REAL": {"column": real0["time_column"]}, "SIM": {"column": sim0["time_column"]}}
    decisions.append({"id": "time_axis", "topic": "time axis", "choice": time_cfg,
                      "rationale": "first column matching a known time-axis name", "needs_confirmation": False})

    cand = next((a for a in contract["inputs"].get("alignment_candidates", [])
                 if cmd0 and all(c in sim0["columns"] for c in a["SIM_applied"])
                 and all(c in cmd0["columns"] for c in a["SIM_commanded"])), None)
    if cand:
        alignment = {"method": "input_command_match", **{k: v for k, v in cand.items() if not k.startswith("$")}}
        rationale = ("simulation log starts before the first command; the offset is recovered by matching the "
                     "input the simulation applied against the input that was sent (input side), so the phase "
                     "score still measures the dynamic lag of the model")
    else:
        alignment = {"method": "none"}
        rationale = "no command log found, both time axes are taken as they are"
        questions.append({"id": "alignment", "question": "No command log to align on. Are both time axes already "
                          "referenced to the same event (e.g. first command)?", "options": ["yes", "no"], "default": "yes"})
    decisions.append({"id": "alignment", "topic": "time alignment", "choice": alignment["method"],
                      "alternatives": ["none", "input_command_match", "output_cross_correlation (rejected: hides phase error)"],
                      "rationale": rationale, "needs_confirmation": True})

    step = grid_step_s or real0.get("dt_median") or contract["inputs"]["parameters"]["grid_step_s"]["default"]
    step = float(round(step, 6))
    decisions.append({"id": "grid", "topic": "resampling",
                      "choice": {"step_s": step, "window": "common overlap after alignment", "interpolation": "linear"},
                      "rationale": "native reference rate; ISO/TS 18571 is specified for 10 kHz crash signals, "
                                   "upsampling 100 Hz data to 10 kHz adds no information and makes DTW O(N^2) intractable",
                      "needs_confirmation": True})

    if any(c["runs_available"] < 2 for c in cases):
        questions.append({"id": "runs", "question": "Only one simulation run per case: run-to-run repeatability of the "
                          "simulation cannot be checked. Accept for this comparison?", "options": ["accept", "provide more runs"],
                          "default": "accept"})

    plan = {"contract": Path(contract_path).as_posix(), "sources": {"REAL": real_dir, "SIM": sim_dir},
            "cases": cases, "time": time_cfg, "signals": signals, "alignment": alignment,
            "grid": {"step_s": step, "window": "common_overlap"},
            "parameters": {k: v["default"] for k, v in contract["inputs"]["parameters"].items()} | {"grid_step_s": step},
            "decisions": decisions, "open_questions": questions, "answers": {}}
    Path(run_dir, "plan.json").write_text(json.dumps(plan, indent=2), encoding="utf-8")
    return plan


def answer_question(run_dir, qid: str, answer: str, by: str = "user") -> dict:
    """Record a user answer and apply it to the plan (signal mapping questions change the mapping)."""
    p = Path(run_dir, "plan.json")
    plan = json.loads(p.read_text(encoding="utf-8"))
    plan["answers"][qid] = {"answer": answer, "by": by}
    m = re.match(r"map_(.+)_(REAL|SIM)$", qid)
    if m:
        plan["signals"][m.group(1)][m.group(2)] = answer
    p.write_text(json.dumps(plan, indent=2), encoding="utf-8")
    log_event(run_dir, "human", "answer", question=qid, answer=answer, by=by)
    return plan


# --------------------------------------------------------------------------------------------
# 3. alignment helper
# --------------------------------------------------------------------------------------------

def clean_time(df: pd.DataFrame, tcol: str) -> tuple[pd.DataFrame, int]:
    """Drop rows whose relative time is really epoch time (a known logger quirk)."""
    bad = df[tcol].to_numpy(float) > EPOCH_THRESHOLD_S
    if bad.all() or not bad.any():
        return df, 0
    return df[~bad].reset_index(drop=True), int(bad.sum())


def estimate_input_offset(sim: pd.DataFrame, t_sim: np.ndarray, cmd: pd.DataFrame, align: dict,
                          step: float = 0.01) -> tuple[float, float]:
    """Seconds by which the simulation log leads the command axis, and the residual MSE."""
    t_cmd = cmd[align["SIM_commanded_time"]].to_numpy(float)
    g = np.arange(0.0, min(t_sim[-1], t_cmd[-1]), step)
    applied = np.interp(g, t_sim, (sim[align["SIM_applied"][0]] - sim[align["SIM_applied"][1]]).to_numpy(float))
    sent = np.interp(g, t_cmd, (cmd[align["SIM_commanded"][0]] - cmd[align["SIM_commanded"][1]]).to_numpy(float))
    lags = range(0, int(align["max_offset_s"] / step))
    err = np.array([np.mean((applied[k:] - sent[:len(sent) - k]) ** 2) for k in lags])
    k = int(np.argmin(err))
    return k * step, float(err[k])


# --------------------------------------------------------------------------------------------
# 4. data quality check (runs on raw data + plan, before preparation)
# --------------------------------------------------------------------------------------------

def _rate_and_gaps(t: np.ndarray) -> tuple[float, float, float]:
    dt = np.diff(t)
    med = float(np.median(dt))
    return 1.0 / med, med, float(dt.max())


@audited(summary=lambda r: {"errors": r["n_error"], "warnings": r["n_warn"], "ok": r["ok"]})
def check_quality(run_dir) -> dict:
    plan = json.loads(Path(run_dir, "plan.json").read_text(encoding="utf-8"))
    contract = load_contract(plan["contract"])
    pre = contract["inputs"]["preconditions"]
    sig_spec = {s["name"]: s for s in contract["inputs"]["signals"]}
    findings = []

    def add(sev, case, check, msg, **kw):
        findings.append({"severity": sev, "case": case, "check": check, "message": msg, **kw})

    for q in plan["open_questions"]:
        if q["id"] not in plan["answers"]:
            add("question", None, "open_question", q["question"], question_id=q["id"], options=q["options"])

    for c in plan["cases"]:
        name = c["case"]
        real = pd.read_csv(Path(plan["sources"]["REAL"]) / c["REAL"])
        sim = pd.read_csv(Path(plan["sources"]["SIM"]) / c["SIM"])
        sim, n_epoch = clean_time(sim, plan["time"]["SIM"]["column"])
        if n_epoch:
            add("warn", name, "timestamp", f"{n_epoch} simulation row(s) with an absolute (epoch) timestamp dropped")
        t_r = real[plan["time"]["REAL"]["column"]].to_numpy(float)
        t_s = sim[plan["time"]["SIM"]["column"]].to_numpy(float)

        for role, df, t in (("REAL", real, t_r), ("SIM", sim, t_s)):
            rate, med, dtmax = _rate_and_gaps(t)
            if dtmax > HARD_GAP_S:
                add("error", name, "gap", f"{role}: gap of {dtmax:.2f} s in the time axis (limit {HARD_GAP_S} s)")
            elif dtmax > GAP_FACTOR * med:
                add("warn", name, "gap", f"{role}: irregular sampling, max step {dtmax*1000:.0f} ms vs median {med*1000:.0f} ms")
            dur = t[-1] - t[0]
            if dur < pre["min_duration_s"]:
                add("error", name, "duration", f"{role}: only {dur:.1f} s (min {pre['min_duration_s']} s)")
            for sname, m in plan["signals"].items():
                col = m.get(role)
                if col is None or col not in df:
                    add("error", name, "signal_missing", f"{role}: no column for '{sname}'")
                    continue
                if rate < sig_spec[sname]["min_sample_rate_hz"]:
                    add("error", name, "sample_rate",
                        f"{role}: '{col}' at {rate:.1f} Hz, '{sname}' needs >= {sig_spec[sname]['min_sample_rate_hz']} Hz")
                nan = float(df[col].isna().mean())
                if nan > 0.05:
                    add("error", name, "nan", f"{role}: {nan:.0%} missing values in '{col}'")
                elif nan > 0:
                    add("warn", name, "nan", f"{role}: {nan:.1%} missing values in '{col}' (will be interpolated)")

        offset, resid = 0.0, None
        if plan["alignment"]["method"] == "input_command_match" and c.get("SIM_commands"):
            cmd = pd.read_csv(Path(plan["sources"]["SIM"]) / c["SIM_commands"])
            offset, resid = estimate_input_offset(sim, t_s, cmd, plan["alignment"])
            if offset >= plan["alignment"]["max_offset_s"] - 0.02:
                add("error", name, "alignment", f"offset hit the search limit ({offset:.2f} s), alignment unreliable")
            elif resid > 1e-2:
                add("warn", name, "alignment", f"offset {offset:.2f} s but residual MSE {resid:.3g} is high")
            else:
                add("info", name, "alignment", f"simulation log leads the commands by {offset:.2f} s (residual MSE {resid:.1e})")
        overlap = (min(t_r[-1], t_s[-1] - offset) - max(t_r[0], t_s[0] - offset)) / (t_r[-1] - t_r[0])
        if overlap < pre["min_overlap_ratio"]:
            add("error", name, "overlap", f"common window covers only {overlap:.0%} of the reference")
        if c["runs_available"] < 2:
            add("warn", name, "runs", "one simulation run only, repeatability not checked")

    step = plan["grid"]["step_s"]
    add("deviation", None, "domain", f"ISO/TS 18571 native domain is 10 kHz crash signals; this comparison runs on a "
        f"{1/step:.0f} Hz grid. Ratings are defined (relative windows, ratio-based errors) but not calibrated for this domain.")

    n_err = sum(f["severity"] == "error" for f in findings)
    n_warn = sum(f["severity"] in ("warn", "deviation") for f in findings)
    n_q = sum(f["severity"] == "question" for f in findings)
    result = {"ok": n_err == 0 and n_q == 0, "n_error": n_err, "n_warn": n_warn, "n_question": n_q, "findings": findings}
    Path(run_dir, "quality.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


# --------------------------------------------------------------------------------------------
# 5. preparation into the Runner's fixed folder structure
# --------------------------------------------------------------------------------------------

@audited(summary=lambda m: {"cases": len(m["cases"]), "prepared_sha256": m["prepared_sha256"][:12]})
def prepare(run_dir) -> dict:
    """Write prepared/reference/<case>.csv and prepared/simulation/<case>.csv on one shared grid."""
    plan_path = Path(run_dir, "plan.json")
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    out_real = Path(run_dir, "prepared", "reference")
    out_sim = Path(run_dir, "prepared", "simulation")
    out_real.mkdir(parents=True, exist_ok=True)
    out_sim.mkdir(parents=True, exist_ok=True)
    step = plan["grid"]["step_s"]
    manifest = {"plan_sha256": sha256_file(plan_path), "grid_step_s": step, "signals": list(plan["signals"]), "cases": []}

    for c in plan["cases"]:
        real = pd.read_csv(Path(plan["sources"]["REAL"]) / c["REAL"])
        sim, _ = clean_time(pd.read_csv(Path(plan["sources"]["SIM"]) / c["SIM"]), plan["time"]["SIM"]["column"])
        t_r = real[plan["time"]["REAL"]["column"]].to_numpy(float)
        t_s = sim[plan["time"]["SIM"]["column"]].to_numpy(float)
        offset = 0.0
        if plan["alignment"]["method"] == "input_command_match" and c.get("SIM_commands"):
            cmd = pd.read_csv(Path(plan["sources"]["SIM"]) / c["SIM_commands"])
            offset, _ = estimate_input_offset(sim, t_s, cmd, plan["alignment"])
        t_s = t_s - offset
        t0, t1 = max(t_r[0], t_s[0], 0.0), min(t_r[-1], t_s[-1])
        grid = np.round(np.arange(t0, t1 + 1e-9, step), 6)
        pr, ps = {"t_s": grid}, {"t_s": grid}
        for sname, m in plan["signals"].items():
            r = real[m["REAL"]].interpolate(limit_direction="both").to_numpy(float)
            s = sim[m["SIM"]].interpolate(limit_direction="both").to_numpy(float)
            pr[sname] = np.interp(grid, t_r, r)
            ps[sname] = np.interp(grid, t_s, s)
        pd.DataFrame(pr).to_csv(out_real / f"{c['case']}.csv", index=False, float_format="%.6f")
        pd.DataFrame(ps).to_csv(out_sim / f"{c['case']}.csv", index=False, float_format="%.6f")
        manifest["cases"].append({
            "case": c["case"], "offset_s": round(offset, 4), "t_start": float(grid[0]), "t_end": float(grid[-1]),
            "samples": int(len(grid)),
            "raw_sha256": {"REAL": sha256_file(Path(plan["sources"]["REAL"]) / c["REAL"]),
                           "SIM": sha256_file(Path(plan["sources"]["SIM"]) / c["SIM"])}})
    manifest["prepared_sha256"] = sha256_dir(Path(run_dir, "prepared"))
    Path(run_dir, "prepared", "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest
