"""Command line for the QSQ agent MVP. Each subcommand is one tool the agent (or a human) can call.

    python -m qsq_core.cli metrics
    python -m qsq_core.cli inspect  --run runs/demo --metric iso18571 --real data/raw/reference --sim data/raw/simulation
    python -m qsq_core.cli plan     --run runs/demo
    python -m qsq_core.cli check    --run runs/demo
    python -m qsq_core.cli answer   --run runs/demo --id map_accel_long_mps2_REAL --value a_real
    python -m qsq_core.cli prepare  --run runs/demo
    python -m qsq_core.cli gate     --run runs/demo --gate preparation --approver "Jane Doe"
    python -m qsq_core.cli run      --run runs/demo
    python -m qsq_core.cli gate     --run runs/demo --gate report --approver "Jane Doe"
    python -m qsq_core.cli report   --run runs/demo
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import gates, metrics, report, toolbox


def _ctx(run: str) -> dict:
    p = Path(run, "context.json")
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="qsq")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("metrics", help="list the available metrics (one folder per metric)")
    for name in ("inspect", "plan", "check", "answer", "prepare", "gate", "run", "report", "status"):
        sp = sub.add_parser(name)
        sp.add_argument("--run", required=True, help="run directory")
        if name == "inspect":
            sp.add_argument("--real", required=True)
            sp.add_argument("--sim", required=True)
            sp.add_argument("--metric", default="iso18571", help="folder name under metrics/")
        if name == "plan":
            sp.add_argument("--grid-step", type=float, default=None)
        if name == "answer":
            sp.add_argument("--id", required=True)
            sp.add_argument("--value", required=True)
            sp.add_argument("--by", default="user")
        if name == "gate":
            sp.add_argument("--gate", choices=gates.GATES, required=True)
            sp.add_argument("--approver", required=True)
            sp.add_argument("--yes", action="store_true", help="approve without prompting")
            sp.add_argument("--reject", action="store_true")
            sp.add_argument("--note", default="")
    a = ap.parse_args(argv)
    if a.cmd == "metrics":
        for m in metrics.list_metrics():
            print(f"{m['metric']:12} {m['name']}  v{m['version']}  {m['dataType']}  signals={m['signals']}  skill={m['skill']}")
        return 0
    run = a.run
    Path(run).mkdir(parents=True, exist_ok=True)

    if a.cmd == "inspect":
        Path(run, "context.json").write_text(json.dumps({"real": a.real, "sim": a.sim, "metric": a.metric,
                                                         "contract": metrics.contract_path(a.metric)}), encoding="utf-8")
        out = toolbox.inspect_sources(run, a.real, a.sim)
        for role, files in out["files"].items():
            for f in files:
                print(f"{role:4} {f['file']:40} {f['kind']:12} rows={f['rows']:6} time={f['time_column']} "
                      f"rate={f.get('rate_hz') or 0:6.1f} Hz dur={f.get('duration_s') or 0:6.1f} s")
        print(f"{len(out['cases'])} case ids")
    elif a.cmd == "plan":
        c = _ctx(run)
        plan = toolbox.propose_plan(run, c["contract"], c["real"], c["sim"], a.grid_step)
        print(json.dumps({"signals": plan["signals"], "alignment": plan["alignment"]["method"], "grid": plan["grid"],
                          "open_questions": plan["open_questions"]}, indent=2))
    elif a.cmd == "answer":
        toolbox.answer_question(run, a.id, a.value, a.by)
        print(f"recorded {a.id} = {a.value}")
    elif a.cmd == "check":
        q = toolbox.check_quality(run)
        for f in q["findings"]:
            print(f"[{f['severity']:9}] {f['case'] or 'all':28} {f['check']:15} {f['message']}")
        print("QUALITY OK" if q["ok"] else "QUALITY NOT OK: resolve errors / answer questions first")
        return 0 if q["ok"] else 2
    elif a.cmd == "prepare":
        q = json.loads(Path(run, "quality.json").read_text(encoding="utf-8"))
        if not q["ok"]:
            print("refusing to prepare: quality check not OK (run 'check' again after fixing)")
            return 2
        m = toolbox.prepare(run)
        for c in m["cases"]:
            print(f"{c['case']:28} offset {c['offset_s']:.2f} s  {c['samples']} samples  {c['t_start']:.2f}-{c['t_end']:.2f} s")
        print(f"prepared sha256 {m['prepared_sha256'][:16]}")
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
        for s, g in res["aggregate"].items():
            print(f"{s:18} mean R {g['mean']:.3f} ({g['class']})  min {g['min']:.3f}  max {g['max']:.3f}  n={g['n']}")
        print(f"result sha256 {res['result_sha256'][:16]}")
    elif a.cmd == "report":
        try:
            report.build_report(run)
        except gates.GateError as e:
            print(f"report refused: {e}")
            return 3
        print(f"wrote {run}/qsq_report.json, qsq_report.md and the results figure")
    elif a.cmd == "status":
        for f in ("inspection.json", "plan.json", "quality.json", "prepared/manifest.json", "approvals.json",
                  "results.json", "qsq_report.json"):
            print(f"{'x' if Path(run, f).exists() else ' '} {f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
