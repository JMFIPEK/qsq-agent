"""QSQ report assembly (after the 'report' gate) and the results figure."""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

from .audit import log_event
from .gates import require
from .toolbox import load_contract

DEFAULT_SOURCES = {"REAL": {"type": "DatasetReference", "name": "Reference data"},
                   "SIM": {"type": "Simulation", "name": "Simulation"}}


def load_sources(plan: dict) -> dict:
    """Descriptions of the data sources live next to the data (data/raw/sources.json), not in the core."""
    p = Path(plan["sources"]["REAL"]).parent / "sources.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else DEFAULT_SOURCES


INK, MUTED, GRID = "#1f2328", "#6e7781", "#d8dee4"
C_REF, C_SIM = "#2f6fb0", "#d9822b"
SCORE_COLORS = {"Z": "#2f6fb0", "E_P": "#7a5cb8", "E_M": "#3a9a6a", "E_S": "#d9822b"}


def build_report(run_dir: str | Path) -> dict:
    run_dir = Path(run_dir)
    gate = require(run_dir, "report")
    res = json.loads((run_dir / "results.json").read_text(encoding="utf-8"))
    plan = json.loads((run_dir / "plan.json").read_text(encoding="utf-8"))
    contract = load_contract(plan["contract"])
    man = json.loads((run_dir / "prepared" / "manifest.json").read_text(encoding="utf-8"))
    sources = load_sources(plan)
    report = {
        "qsqReportVersion": "0.1-mvp",
        "QsqComparison": {
            "metricRef": f"{contract['id']}@{contract['version']}",
            "IMeasurement": sources["REAL"] | {"dataType": contract["inputs"]["dataType"],
                                                "files": [{"case": c["case"], "hash": c["raw_sha256"]["REAL"], "hashAlgorithm": "sha256"} for c in man["cases"]]},
            "ISimulation": sources["SIM"] | {"dataType": contract["inputs"]["dataType"],
                                                "files": [{"case": c["case"], "hash": c["raw_sha256"]["SIM"], "hashAlgorithm": "sha256"} for c in man["cases"]]},
            "IQuantifier": {"name": contract["name"], "goal": contract["goal"], "dataType": contract["inputs"]["dataType"],
                            "implementation": contract["implementation"], "parameters": plan["parameters"]},
            "reportedQuantification": {s: [r["R"] for r in res["rows"] if r["signal"] == s and r["status"] == "OK"]
                                       for s in res["aggregate"]},
        },
        "subScores": contract["outputs"].get("sub_scores", []),
        "aggregate": res["aggregate"],
        "perCase": res["rows"],
        "preparation": {"decisions": plan["decisions"], "answers": plan["answers"],
                        "offsets_s": {c["case"]: c["offset_s"] for c in man["cases"]},
                        "deviations": [f["message"] for f in json.loads((run_dir / "quality.json").read_text(encoding="utf-8"))["findings"]
                                       if f["severity"] == "deviation"]},
        "interpretation_notes": res["interpretation_notes"],
        "approvals": json.loads((run_dir / "approvals.json").read_text(encoding="utf-8")),
        "reproducibility": res["reproducibility"] | {"result_sha256": res["result_sha256"]},
    }
    (run_dir / "qsq_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    (run_dir / "qsq_report.md").write_text(_markdown(report), encoding="utf-8")
    fig = results_figure(run_dir, res, contract, Path(plan["contract"]).parent.name)
    log_event(run_dir, "tool", "build_report", result={"files": ["qsq_report.json", "qsq_report.md", fig.name],
                                                       "approved_by": gate["approver"]})
    return report


def _markdown(rep: dict) -> str:
    q = rep["QsqComparison"]
    lines = [f"# QSQ report (MVP): {q['IQuantifier']['name']}", "",
             f"- Reference: {q['IMeasurement']['name']}", f"- Comparison: {q['ISimulation']['name']}",
             f"- Metric: `{q['metricRef']}`, implementation `{rep['reproducibility']['package']}`", "",
             "## Aggregate", "", "| Signal | mean R | class | min | max | n |", "|---|---|---|---|---|---|"]
    for s, a in rep["aggregate"].items():
        lines.append(f"| {s}{' (primary)' if a['primary'] else ''} | {a['mean']:.3f} | {a['class']} | {a['min']:.3f} | {a['max']:.3f} | {a['n']} |")
    keys = rep["subScores"]
    lines += ["", "## Per case", "", "| Case | Signal | R | " + " | ".join(keys) + " | class |",
              "|---|---|---|" + "---|" * len(keys) + "---|"]
    for r in rep["perCase"]:
        if r["status"] == "OK":
            subs = " | ".join(f"{r[k]:.3f}" for k in keys)
            lines.append(f"| {r['case']} | {r['signal']} | {r['R']:.3f} | {subs} | {r['class']} |")
        else:
            lines.append(f"| {r['case']} | {r['signal']} | {r['status']} |" + " |" * (len(keys) + 1))
    lines += ["", "## Preparation decisions (reviewed at gate 1)", ""]
    lines += [f"- **{d['topic']}**: {d['choice']}. {d['rationale']}" for d in rep["preparation"]["decisions"]]
    lines += [f"- **deviation**: {d}" for d in rep["preparation"]["deviations"]]
    if rep["interpretation_notes"]:
        lines += ["", "## Interpretation notes (reviewed at gate 2)", ""] + [f"- {n}" for n in rep["interpretation_notes"]]
    lines += ["", "## Approvals", ""]
    lines += [f"- {g}: {a['decision']} by {a['approver']} at {a['ts']} (bound to sha256 {a['bound_sha256'][:12]})"
              for g, a in rep["approvals"].items()]
    lines += ["", f"Result hash: `{rep['reproducibility']['result_sha256'][:16]}`, prepared data hash: "
                  f"`{rep['reproducibility']['prepared_sha256'][:16]}`", ""]
    return "\n".join(lines)


def _style(ax):
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color(GRID)
    ax.tick_params(colors=MUTED, labelsize=8)
    ax.grid(True, color=GRID, lw=0.6, alpha=0.7)
    ax.set_axisbelow(True)


def results_figure(run_dir: Path, res: dict, contract: dict, metric: str) -> Path:
    units = {x["name"]: x["unit"] for x in contract["inputs"]["signals"]}
    keys = contract["outputs"].get("sub_scores", [])
    prep = run_dir / "prepared"
    cases = sorted({r["case"] for r in res["rows"]})
    sig = next(s for s, a in res["aggregate"].items() if a["primary"])
    fig, axes = plt.subplots(len(cases), 2, figsize=(11, 2.1 * len(cases) + 0.6),
                             gridspec_kw={"width_ratios": [3.2, 1]}, squeeze=False)
    for i, case in enumerate(cases):
        ref = pd.read_csv(prep / "reference" / f"{case}.csv")
        sim = pd.read_csv(prep / "simulation" / f"{case}.csv")
        row = next(r for r in res["rows"] if r["case"] == case and r["signal"] == sig)
        ax = axes[i, 0]
        ax.plot(ref["t_s"], ref[sig], color=C_REF, lw=1.1, label="Reference")
        ax.plot(sim["t_s"], sim[sig], color=C_SIM, lw=1.1, label="Simulation")
        ax.set_ylabel(f"{sig} [{units.get(sig, '-')}]", color=MUTED, fontsize=8)
        ax.set_title(f"{case}   R = {row['R']:.2f} ({row['class']})", loc="left", fontsize=9, color=INK)
        _style(ax)
        if i == 0:
            ax.legend(frameon=False, fontsize=8, loc="upper right", ncol=2)
        if i == len(cases) - 1:
            ax.set_xlabel("Time [s]", color=MUTED, fontsize=8)
        bx = axes[i, 1]
        bx.barh(keys[::-1], [row[k] for k in keys[::-1]], color=[SCORE_COLORS.get(k, "#8c959f") for k in keys[::-1]], height=0.6)
        for y, k in enumerate(keys[::-1]):
            inside = row[k] > 0.8
            bx.text(row[k] - 0.02 if inside else row[k] + 0.02, y, f"{row[k]:.2f}", va="center", fontsize=8,
                    ha="right" if inside else "left", color="white" if inside else INK)
        bx.set_xlim(0, 1)
        _style(bx)
        bx.grid(axis="y", visible=False)
        if i == 0:
            bx.set_title("Sub-scores", loc="left", fontsize=9, color=INK)
    agg = res["aggregate"][sig]
    fig.suptitle(f"{contract['name']}, {sig}: reference vs simulation "
                 f"(mean R = {agg['mean']:.2f}, {agg['class']}, n = {agg['n']})", x=0.01, ha="left", fontsize=11, color=INK)
    classes = ", ".join(f"{c['label']} > {c['lower_exclusive']:.2f}" for c in contract["outputs"]["rating_classes"][:-1])
    fig.text(0.01, 0.005, f"{contract['outputs'].get('formula', '')}. Classes: {classes}, otherwise "
             f"{contract['outputs']['rating_classes'][-1]['label']}.", fontsize=7.5, color=MUTED)
    fig.tight_layout(rect=(0, 0.02, 1, 0.97))
    out = run_dir / f"results_{metric}.png"
    fig.savefig(out, dpi=160)
    plt.close(fig)
    return out
