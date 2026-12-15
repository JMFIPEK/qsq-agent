"""Command line of the QSQ agent (`qsq-agent ...` or `python -m qsq_agent.cli ...`). Each subcommand is one
tool the agent (or a human) can call. `qsq-agent setup` links the skills into a project folder.

    qsq-agent overview --reference input/vd-ioniq5/reference --simulation input/vd-ioniq5/simulation
    qsq-agent metrics
    qsq-agent inspect  --run runs/demo --metric qsq-accel-error --reference input/vd-ioniq5/reference --simulation input/vd-ioniq5/simulation
    qsq-agent plan     --run runs/demo
    qsq-agent check    --run runs/demo
    qsq-agent answer   --run runs/demo --id map_accel_long_mps2_SIMULATION --value ax_g
    qsq-agent prepare  --run runs/demo
    qsq-agent gate     --run runs/demo --gate preparation
    qsq-agent run      --run runs/demo
    qsq-agent gate     --run runs/demo --gate report
    qsq-agent runs                                  # runs and whether their results are approved
    qsq-agent report   --runs runs/demo runs/other --out reports/my_report

--by / --approver default to $QSQ_USER, else the OS login name (Windows, macOS, Linux).
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
import sys
import time
from pathlib import Path

from . import gates, metrics, present, qsqfile, report, resources, runner_bridge, setup_skills, toolbox


def _who() -> str:
    """Identity recorded for answers and approvals: $QSQ_USER, else the OS login name."""
    return os.environ.get("QSQ_USER") or getpass.getuser()


def _ctx(run: str) -> dict:
    p = Path(run, "context.json")
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def _add_sources(sp):
    sp.add_argument("--reference", "--real", dest="reference", default="input/vd-ioniq5/reference")
    sp.add_argument("--simulation", "--sim", dest="simulation", default="input/vd-ioniq5/simulation")


def overview(reference: str, simulation: str) -> int:
    """Read-only: what data is there and which metric skills can use it."""
    scan = toolbox.scan_sources(reference, simulation)
    print("DATA")
    for role, files in scan["files"].items():
        folder = reference if role == "REFERENCE" else simulation
        print(f"  {role} ({folder}): {len(files)} file(s)")
        for f in files:
            print(f"    {f['file']:36} {f['kind']:11} rows={f['rows']:6} time={f['time_column']} [{f.get('time_unit_guess', '?')}] "
                  f"rate={f.get('rate_hz') or 0:6.1f} Hz dur={f.get('duration_s') or 0:6.1f} s")
            print(f"      columns: {', '.join(f['columns'])}")
    print("CASES")
    for name, c in sorted(scan["cases"].items()):
        state = "paired" if c["REFERENCE"] and c["SIMULATION"] else "no partner"
        print(f"  {name:36} REFERENCE={len(c['REFERENCE'])} SIMULATION={len(c['SIMULATION'])} "
              f"command logs={len(c['SIMULATION_commands'])}  {state}")
    print("METRIC SKILLS")
    for m in metrics.list_metrics():
        a = toolbox.applicability(m["contract_data"], scan)
        state = "applicable" if a["applicable"] else "missing " + "; ".join(a["missing"])
        print(f"  {m['skill_name'] or m['metric']:20} {m['name']} (v{m['version']}, {m['dataType']}, signals {m['signals']})")
        print(f"  {'':20} {state}, {a['paired_cases']} paired case(s); skill: {m['skill']}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="qsq-agent")
    ap.add_argument("--version", action="version", version=f"qsq-agent {resources.version()}")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sp = sub.add_parser("setup", help="make the QSQ skills visible to agent harnesses in a project folder")
    sp.add_argument("--project", default=".", help="project folder (default: current folder)")
    sp.add_argument("--copy", action="store_true", help="copy the skills instead of linking them")
    sub.add_parser("metrics", help="list the available metrics (one folder per metric)")
    _add_sources(sub.add_parser("overview", help="read-only overview of the input data and applicable metrics"))
    sp = sub.add_parser("runs", help="list the runs and whether their results are approved for a report")
    sp.add_argument("--root", default="runs")
    sp = sub.add_parser("report", help="one QSQ report over several runs with approved results")
    sp.add_argument("--runs", nargs="+", required=True, help="run directories to include")
    sp.add_argument("--out", default=None, help="report folder (default: reports/<date>_qsq_report)")
    for name in ("inspect", "plan", "check", "answer", "prepare", "present", "gate", "run", "status"):
        sp = sub.add_parser(name)
        sp.add_argument("--run", required=True, help="run directory")
        if name == "inspect":
            _add_sources(sp)
            sp.add_argument("--metric", required=True, help="metric skill name (folder under skills/)")
        if name == "plan":
            sp.add_argument("--grid-step", type=float, default=None)
        if name == "prepare":
            sp.add_argument("--name", default=None, help="metadata.name of the QSQ file (the user confirms it at gate 1)")
        if name == "answer":
            sp.add_argument("--id", required=True)
            sp.add_argument("--value", required=True)
            sp.add_argument("--by", default=None, help="who answered (default: $QSQ_USER or the OS login name)")
        if name == "present":
            sp.add_argument("--view", choices=present.VIEWS, required=True)
        if name == "gate":
            sp.add_argument("--gate", choices=gates.GATES, required=True)
            sp.add_argument("--approver", default=None, help="who approved (default: $QSQ_USER or the OS login name)")
            sp.add_argument("--yes", action="store_true", help="approve without prompting (only after the user approved)")
            sp.add_argument("--reject", action="store_true")
            sp.add_argument("--note", default="")
    a = ap.parse_args(argv)
    if a.cmd == "setup":
        return setup_skills.setup(a.project, a.copy)
    if a.cmd == "metrics":
        for m in metrics.list_metrics():
            print(f"{m['metric']:12} {m['name']}  v{m['version']}  {m['dataType']}  signals={m['signals']}  skill={m['skill']}")
        return 0
    if a.cmd == "overview":
        return overview(a.reference, a.simulation)
    if a.cmd == "runs":
        for r in report.list_runs(a.root):
            print(f"{r['run']:40} {r['metric']:18} cases={r['cases']}  {r['state']}"
                  + (f" at {r['approved_at']}, result {r['result_sha256']}" if r["approved_at"] else ""))
            print(f"{'':40} reference={r['reference']}  simulation={r['simulation']}")
        return 0
    if a.cmd == "report":
        out = a.out or f"reports/{time.strftime('%Y-%m-%d')}_qsq_report"
        try:
            rep = report.build_report(a.runs, out, _who())
        except (gates.GateError, qsqfile.QsqFileError) as e:
            print(f"report refused: {e}")
            return 3
        for w in rep["warnings"]:
            print(f"warning: {w}")
        print(f"wrote {out}/qsq_report.pdf and {rep['qsq_file']} (valid against the QSQ schema), "
              f"{len(rep['comparisons'])} metric run(s)")
        return 0
    run = a.run
    if getattr(a, "by", "") is None:
        a.by = _who()
    if getattr(a, "approver", "") is None:
        a.approver = _who()
    Path(run).mkdir(parents=True, exist_ok=True)

    if a.cmd == "inspect":
        Path(run, "context.json").write_text(json.dumps({"reference": a.reference, "simulation": a.simulation, "metric": a.metric,
                                                         "contract": metrics.contract_path(a.metric)}), encoding="utf-8")
        out = toolbox.inspect_sources(run, a.reference, a.simulation)
        for role, files in out["files"].items():
            for f in files:
                print(f"{role:10} {f['file']:36} {f['kind']:11} rows={f['rows']:6} time={f['time_column']} "
                      f"rate={f.get('rate_hz') or 0:6.1f} Hz dur={f.get('duration_s') or 0:6.1f} s")
        print(f"{len(out['cases'])} case ids")
    elif a.cmd == "plan":
        c = _ctx(run)
        plan = toolbox.propose_plan(run, c["contract"], c["reference"], c["simulation"], a.grid_step)
        if plan.get("key"):
            print(json.dumps({"key": {r: plan["key"][r]["column"] for r in toolbox.ROLES},
                              "signals": {n: {r: (f"{e[r]['column']} [{e[r]['unit']}]" if e.get(r) else None)
                                              for r in toolbox.ROLES} for n, e in plan["signals"].items()},
                              "open_questions": plan["open_questions"]}, indent=2))
            return 0
        print(json.dumps({"time": {r: f"{t['column']} [{t['unit']}]" for r, t in plan["time"].items()},
                          "signals": {n: {r: (f"{e[r]['column']} [{e[r]['unit']}]" if e.get(r) else None)
                                          for r in toolbox.ROLES} for n, e in plan["signals"].items()},
                          "alignment": plan["alignment"]["method"], "grid": plan["grid"],
                          "open_questions": plan["open_questions"]}, indent=2))
    elif a.cmd == "answer":
        toolbox.answer_question(run, a.id, a.value, a.by)
        print(f"recorded {a.id} = {a.value}")
    elif a.cmd == "check":
        q = toolbox.check_quality(run)
        for f in q["findings"]:
            print(f"[{f['severity']:9}] {f['case'] or 'all':26} {f['check']:13} {f['message']}")
            if f["severity"] == "question":
                print(f"{'':12}id={f['question_id']} options={f['options']} default={f.get('default')}")
        print("QUALITY OK" if q["ok"] else "QUALITY NOT OK: answer the questions / resolve the errors first")
        return 0 if q["ok"] else 2
    elif a.cmd == "prepare":
        q = json.loads(Path(run, "quality.json").read_text(encoding="utf-8"))
        if not q["ok"]:
            print("refusing to prepare: quality check not OK (run 'check' again after fixing)")
            return 2
        if a.name:
            toolbox.set_qsq_name(run, a.name)
        m = toolbox.prepare(run)
        for c in m["cases"]:
            if "offset_s" in c:
                print(f"{c['case']:28} offset {c['offset_s']:+.2f} s  {c['samples']} samples  {c['t_start']:.2f}-{c['t_end']:.2f} s")
            else:
                print(f"{c['case']:28} {c['samples']} paired rows by key '{c['key']}'")
        print(f"{m['n_operations']} operations, prepared sha256 {m['prepared_sha256'][:16]}")
        try:
            print(f"QSQ file {qsqfile.write_run_file(run, _who(), with_result=False)} (valid, no result yet)")
        except qsqfile.QsqFileError as e:
            print(e)
            return 4
    elif a.cmd == "present":
        md, figs = present.render_view(run, a.view)
        print(md)
        print("Figures: " + ", ".join(p.as_posix() for p in figs))
    elif a.cmd == "gate":
        print(gates.gate_summary(run, a.gate))
        if a.reject:
            gates.approve(run, a.gate, a.approver, "rejected", a.note)
            print("REJECTED")
            return 1
        if not a.yes:
            ans = input(f"\nApprove gate '{a.gate}'? [y/N] ").strip().lower()
            if ans != "y":
                gates.approve(run, a.gate, a.approver, "rejected", a.note)
                print("REJECTED")
                return 1
        rec = gates.approve(run, a.gate, a.approver, "approved", a.note)
        print(f"APPROVED by {rec['approver']} (bound to {rec['bound_sha256'][:12]})")
    elif a.cmd == "run":
        try:
            plan = json.loads(Path(run, "plan.json").read_text(encoding="utf-8"))
            res = metrics.load_calculator(toolbox.load_contract(plan["contract"]))(run)
        except gates.GateError as e:
            print(f"calculator refused: {e}")
            return 3
        for s in res["summary"]:
            extra = f" ({s['class']})" if s.get("class") else ""
            print(f"{s['signal']:18} {s['quantity']:14} mean {s['mean']:.4g}{extra}  min {s['min']:.4g}  max {s['max']:.4g}  n={s['n']}")
        print(f"result sha256 {res['result_sha256'][:16]} (per-case details for gate 2 and the PDF)")
        # The QSQ runner computes the result of the QSQ file; it must agree with the per-case details.
        try:
            rr = runner_bridge.compute(run, qsqfile.qsq_path(run))
        except runner_bridge.RunnerError as e:
            print(e)
            return 5
        contract = toolbox.load_contract(plan["contract"])
        for m, v in zip(contract["qsq"]["metrics"], rr["values"]):
            row = next((s for s in res["summary"] if s["signal"] == m["signal"] and s["quantity"] == m["quantity"]), None)
            if row is None or abs(row["mean"] - v["value"]) > 1e-9 * max(1.0, abs(row["mean"])):
                print(f"QSQ runner and details disagree for {m['implementation']} {m['signal']}: "
                      f"runner {v['value']}, details {row and row['mean']}")
                return 5
            print(f"QSQ runner: {m['ucn']} ({m['signal']}) = {v['value']:.6g}")
        try:
            qsq = qsqfile.write_run_file(run, _who(), with_result=True)
        except qsqfile.QsqFileError as e:
            print(e)
            return 4
        print(f"QSQ file {qsq} (valid, result computed by {rr['tool']})")
        ver = runner_bridge.verify(run, qsq)
        print(f"QSQ runner check of the file: data hashes {'ok' if ver['dataVerified'] else 'NOT ok'}, "
              f"results {'ok' if all(c['verified'] for c in ver['metrics']) else 'NOT ok'}"
              + "".join(f", acceptance {c['implementation']}: {c['accepted']}" for c in ver["metrics"] if c["accepted"]))
        if not ver["dataVerified"] or not all(c["verified"] for c in ver["metrics"]):
            return 5
    elif a.cmd == "status":
        for f in ("inspection.json", "plan.json", "quality.json", "prepared/manifest.json", qsqfile.qsq_path(run).name,
                  "approvals.json", "results.json"):
            print(f"{'x' if Path(run, f).exists() else ' '} {f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
