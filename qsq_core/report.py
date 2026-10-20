"""QSQ report assembly (after the 'report' gate)."""

from __future__ import annotations

import json
from pathlib import Path

from .audit import log_event
from .gates import require
from .present import render_view
from .toolbox import load_contract

DEFAULT_SOURCES = {"REFERENCE": {"type": "DatasetReference", "name": "Reference data"},
                   "SIMULATION": {"type": "Simulation", "name": "Simulation"}}


def load_sources(plan: dict) -> dict:
    """Descriptions of the data sources live next to the data (<input>/sources.json), not in the core."""
    p = Path(plan["sources"]["REFERENCE"]).parent / "sources.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else DEFAULT_SOURCES


def build_report(run_dir: str | Path) -> dict:
    run_dir = Path(run_dir)
    gate = require(run_dir, "report")
    res = json.loads((run_dir / "results.json").read_text(encoding="utf-8"))
    plan = json.loads((run_dir / "plan.json").read_text(encoding="utf-8"))
    contract = load_contract(plan["contract"])
    man = json.loads((run_dir / "prepared" / "manifest.json").read_text(encoding="utf-8"))
    ops = json.loads((run_dir / "prepared" / "operations.json").read_text(encoding="utf-8"))
    sources = load_sources(plan)
    data_type = contract["inputs"]["dataType"]

    def files(role):
        return [{"case": c["case"], "hash": c["raw_sha256"][role], "hashAlgorithm": "sha256"} for c in man["cases"]]

    report = {
        "qsqReportVersion": "0.2-mvp",
        "QsqComparison": {
            "metricRef": f"{contract['id']}@{contract['version']}",
            "IMeasurement": sources["REFERENCE"] | {"dataType": data_type, "files": files("REFERENCE")},
            "ISimulation": sources["SIMULATION"] | {"dataType": data_type, "files": files("SIMULATION")},
            "IQuantifier": {"name": contract["name"], "goal": contract["goal"], "dataType": data_type,
                            "implementation": contract.get("implementation", {}), "parameters": plan["parameters"]},
            "reportedQuantification": res["summary"],
        },
        "perCase": res["rows"],
        "preparation": {"decisions": plan["decisions"], "answers": plan["answers"], "operations": ops,
                        "offsets_s": {c["case"]: c["offset_s"] for c in man["cases"]},
                        "deviations": [f["message"] for f in json.loads((run_dir / "quality.json").read_text(encoding="utf-8"))["findings"]
                                       if f["severity"] == "deviation"]},
        "interpretation_notes": res.get("interpretation_notes", []),
        "approvals": json.loads((run_dir / "approvals.json").read_text(encoding="utf-8")),
        "reproducibility": res["reproducibility"] | {"result_sha256": res["result_sha256"]},
    }
    (run_dir / "qsq_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    view_md, figures = render_view(run_dir, "results")
    (run_dir / "qsq_report.md").write_text(_markdown(report, view_md), encoding="utf-8")
    log_event(run_dir, "tool", "build_report", result={"files": ["qsq_report.json", "qsq_report.md"] + [f.name for f in figures],
                                                       "approved_by": gate["approver"]})
    return report


def _markdown(rep: dict, view_md: str) -> str:
    q = rep["QsqComparison"]
    body = "\n".join(ln for ln in view_md.split("\n")[1:] if not ln.startswith("> ")).replace("](", "](views/")
    lines = [f"# QSQ report (MVP): {q['IQuantifier']['name']}", "",
             f"- Reference: {q['IMeasurement']['name']}", f"- Simulation: {q['ISimulation']['name']}",
             f"- Metric: `{q['metricRef']}`", body,
             "## Preparation (reviewed at gate 1)", ""]
    lines += [f"- **{d['topic']}**: {d['choice']}. {d['rationale']} (decided by {d['decided_by']})"
              for d in rep["preparation"]["decisions"]]
    lines += [f"- **answer** {k}: {a['answer']} (by {a['by']})" for k, a in rep["preparation"]["answers"].items()]
    lines += [f"- **deviation**: {d}" for d in rep["preparation"]["deviations"]]
    lines += [f"- {len(rep['preparation']['operations'])} operations, listed in `prepared/operations.json`", "",
              "## Approvals", ""]
    lines += [f"- {g}: {a['decision']} by {a['approver']} at {a['ts']} (bound to sha256 {a['bound_sha256'][:12]})"
              for g, a in rep["approvals"].items()]
    lines += ["", f"Result hash: `{rep['reproducibility']['result_sha256'][:16]}`, prepared data hash: "
                  f"`{rep['reproducibility']['prepared_sha256'][:16]}`", ""]
    return "\n".join(lines)
