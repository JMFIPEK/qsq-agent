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
from .present import render_view

GATES = ("preparation", "report")


class GateError(RuntimeError):
    pass


def _target_hash(run_dir: Path, gate: str) -> str:
    if gate == "preparation":
        return sha256_dir(run_dir / "prepared")
    return sha256_file(run_dir / "results.json")


VIEW_OF_GATE = {"preparation": "gate_preparation", "report": "results"}


def gate_summary(run_dir: str | Path, gate: str) -> str:
    """What the human is asked to approve: the view the metric contract defines for this gate."""
    md, figures = render_view(run_dir, VIEW_OF_GATE[gate])
    files = ", ".join(p.as_posix() for p in figures)
    return md + (f"\nFigures: {files}\n" if figures else "")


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
