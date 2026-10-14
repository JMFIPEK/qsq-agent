"""Human approval gates.

Gate 'preparation': after data preparation, before the calculator runs. Binds the approval to
the hash of the prepared folder, so any later change to the prepared data invalidates it.
Gate 'report': after the calculator, before the QSQ report is finalized. Binds to results.json.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from .audit import log_event, sha256_dir, sha256_file

GATES = ("preparation", "report")


class GateError(RuntimeError):
    pass


def _target_hash(run_dir: Path, gate: str) -> str:
    if gate == "preparation":
        return sha256_dir(run_dir / "prepared")
    return sha256_file(run_dir / "results.json")


def gate_summary(run_dir: str | Path, gate: str) -> str:
    """What the human is asked to approve (printed by the CLI before asking)."""
    run_dir = Path(run_dir)
    lines = []
    if gate == "preparation":
        plan = json.loads((run_dir / "plan.json").read_text(encoding="utf-8"))
        q = json.loads((run_dir / "quality.json").read_text(encoding="utf-8"))
        man = json.loads((run_dir / "prepared" / "manifest.json").read_text(encoding="utf-8"))
        lines.append("Decisions taken during preparation:")
        for d in plan["decisions"]:
            flag = "  [confirm]" if d.get("needs_confirmation") else ""
            lines.append(f"  - {d['topic']}: {d['choice']}{flag}\n      why: {d['rationale']}")
        for qid, a in plan["answers"].items():
            lines.append(f"  - answer {qid}: {a['answer']} (by {a['by']})")
        lines.append("Data-quality findings (warnings and deviations):")
        for f in q["findings"]:
            if f["severity"] in ("warn", "deviation", "error"):
                lines.append(f"  - [{f['severity']}] {f['case'] or 'all'}: {f['message']}")
        lines.append(f"Prepared: {len(man['cases'])} cases, grid {man['grid_step_s']} s, "
                     f"sha256 {man['prepared_sha256'][:12]}")
    else:
        res = json.loads((run_dir / "results.json").read_text(encoding="utf-8"))
        lines.append("Results to be published in the QSQ report:")
        for s, agg in res["aggregate"].items():
            lines.append(f"  - {s}: mean R = {agg['mean']:.3f} ({agg['class']}), min {agg['min']:.3f}, max {agg['max']:.3f}")
        for n in res.get("interpretation_notes", []):
            lines.append(f"  - note: {n}")
    return "\n".join(lines)


def approve(run_dir: str | Path, gate: str, approver: str, decision: str = "approved", note: str = "") -> dict:
    if gate not in GATES:
        raise ValueError(f"unknown gate {gate}")
    run_dir = Path(run_dir)
    p = run_dir / "approvals.json"
    approvals = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    rec = {"decision": decision, "approver": approver, "note": note,
           "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "bound_sha256": _target_hash(run_dir, gate)}
    approvals[gate] = rec
    p.write_text(json.dumps(approvals, indent=2), encoding="utf-8")
    log_event(run_dir, "human", f"gate_{gate}", **rec)
    return rec


def require(run_dir: str | Path, gate: str) -> dict:
    run_dir = Path(run_dir)
    p = run_dir / "approvals.json"
    rec = (json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}).get(gate)
    if not rec or rec["decision"] != "approved":
        raise GateError(f"gate '{gate}' not approved")
    if rec["bound_sha256"] != _target_hash(run_dir, gate):
        raise GateError(f"gate '{gate}' was approved for different data (hash mismatch), approve again")
    return rec
