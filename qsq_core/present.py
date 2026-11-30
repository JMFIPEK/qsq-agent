"""Views shown to the user, defined by the `presentation` block of the metric contract.

The contract picks tables (by data source and columns) and figures (by kind and parameters) for
two views: `gate_preparation` (what the user approves before the calculator runs) and `results`
(what the user sees afterwards, approved at the report gate). This module only knows a small set
of table sources and figure kinds; the contract decides which ones are shown and with which
signals, so the agent does not choose what the user gets to see.

Each view is written to <run>/views/<view>.md plus PNG figures next to it.
"""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

from .toolbox import ROLES, load_contract

VIEWS = ("gate_preparation", "results")
INK, MUTED, GRID = "#1f2328", "#6e7781", "#d8dee4"
ROLE_COLORS = {"REFERENCE": "#2f6fb0", "SIMULATION": "#d9822b"}
ROLE_LABELS = {"REFERENCE": "Reference", "SIMULATION": "Simulation"}
SCORE_COLORS = {"Z": "#2f6fb0", "E_P": "#7a5cb8", "E_M": "#3a9a6a", "E_S": "#d9822b"}


def _json(run_dir: Path, name: str):
    p = run_dir / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


# --------------------------------------------------------------------------------------------
# tables
# --------------------------------------------------------------------------------------------

def _table_rows(run_dir: Path, spec: dict) -> list[dict]:
    src = spec["source"]
    plan = _json(run_dir, "plan.json")
    if src == "operations":
        rows = _json(run_dir, "prepared/operations.json") or []
    elif src == "decisions":
        rows = plan["decisions"] + [{"id": q, "topic": "answer", "choice": a["answer"], "rationale": "",
                                     "decided_by": a["by"]} for q, a in plan["answers"].items()]
    elif src == "signal_mapping":
        rows = []
        for role in ROLES:
            if plan.get("key"):
                k = plan["key"][role]
                rows.append({"role": role, "signal": plan["key"]["name"] + " (key)", "column": k["column"],
                             "raw_unit": "", "factor": "", "decided_by": k["decided_by"]})
            else:
                t = plan["time"][role]
                rows.append({"role": role, "signal": "t_s", "column": t["column"], "raw_unit": t["unit"],
                             "factor": t["factor"], "decided_by": t["decided_by"]})
            for name, m in plan["signals"].items():
                e = m.get(role)
                rows.append({"role": role, "signal": name, "column": e["column"] if e else "(missing)",
                             "raw_unit": e["unit"] if e else "", "factor": e["factor"] if e else "",
                             "decided_by": e["decided_by"] if e else ""})
    elif src == "findings":
        q = _json(run_dir, "quality.json")
        rows = [f | {"case": f["case"] or "all"} for f in q["findings"]]
    elif src in ("results.rows", "results.summary"):
        rows = (_json(run_dir, "results.json") or {}).get(src.split(".")[1], [])
    else:
        raise ValueError(f"unknown table source '{src}'")
    flt = spec.get("filter", {})
    return [r for r in rows if all((r.get(k) in v) if isinstance(v, list) else r.get(k) == v for k, v in flt.items())]


def _fmt(v) -> str:
    if isinstance(v, float):
        return f"{v:.4g}"
    if isinstance(v, dict):
        return ", ".join(f"{k}: {x}" for k, x in v.items())
    return "" if v is None else str(v).replace("|", "/").replace("\n", " ")


def table_block(run_dir: Path, spec: dict) -> dict:
    rows = _table_rows(run_dir, spec)
    return {"kind": "table", "title": spec.get("title", spec["id"]), "columns": spec["columns"],
            "rows": [[_fmt(r.get(c)) for c in spec["columns"]] for r in rows]}


# --------------------------------------------------------------------------------------------
# figures
# --------------------------------------------------------------------------------------------

def _style(ax):
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color(GRID)
    ax.tick_params(colors=MUTED, labelsize=8)
    ax.grid(True, color=GRID, lw=0.6, alpha=0.7)
    ax.set_axisbelow(True)


def _cases(run_dir: Path) -> list[str]:
    return [c["case"] for c in _json(run_dir, "prepared/manifest.json")["cases"]]


def _load(run_dir: Path, case: str) -> dict[str, pd.DataFrame]:
    return {r: pd.read_csv(run_dir / "prepared" / r.lower() / f"{case}.csv") for r in ROLES}


def _x(df: pd.DataFrame) -> tuple[pd.Series, str]:
    """x axis of a prepared file: time for time series, else the key column (first column)."""
    return (df["t_s"], "Time [s]") if "t_s" in df else (df.iloc[:, 0], df.columns[0])


def fig_overlay(run_dir: Path, spec: dict, contract: dict) -> plt.Figure:
    units = {s["name"]: s["unit"] for s in contract["inputs"]["signals"]}
    cases, sigs = _cases(run_dir), spec["signals"]
    fig, axes = plt.subplots(len(cases), len(sigs), figsize=(5.5 * len(sigs), 2.2 * len(cases) + 0.6), squeeze=False)
    for i, case in enumerate(cases):
        data = _load(run_dir, case)
        for j, s in enumerate(sigs):
            ax = axes[i, j]
            for role in spec.get("roles", ROLES):
                if s in data[role]:
                    ax.plot(_x(data[role])[0], data[role][s], color=ROLE_COLORS[role], lw=1.0, label=ROLE_LABELS[role])
            ax.set_title(f"{case}: {s}", loc="left", fontsize=9, color=INK)
            ax.set_ylabel(f"[{units.get(s, '-')}]", color=MUTED, fontsize=8)
            _style(ax)
            if i == 0 and j == 0:
                ax.legend(frameon=False, fontsize=8, ncol=2)
            if i == len(cases) - 1:
                ax.set_xlabel(_x(data[role])[1], color=MUTED, fontsize=8)
    return fig


def fig_error_over_time(run_dir: Path, spec: dict, contract: dict) -> plt.Figure:
    unit = next(s["unit"] for s in contract["inputs"]["signals"] if s["name"] == spec["signal"])
    rows = {r["case"]: r for r in _json(run_dir, "results.json")["rows"] if r["signal"] == spec["signal"]}
    cases = _cases(run_dir)
    fig, axes = plt.subplots(len(cases), 1, figsize=(10, 2.0 * len(cases) + 0.6), squeeze=False)
    for i, case in enumerate(cases):
        d = _load(run_dir, case)
        e = d["SIMULATION"][spec["signal"]] - d["REFERENCE"][spec["signal"]]
        ax = axes[i, 0]
        ax.plot(_x(d["REFERENCE"])[0], e, color=INK, lw=0.9, label="simulation - reference")
        r = rows.get(case, {})
        for b in spec.get("bands", []):
            if b in r:
                ax.axhspan(-r[b], r[b], color=ROLE_COLORS["REFERENCE"], alpha=0.12, label=f"+/- {b}")
        if "bias" in r:
            ax.axhline(r["bias"], color=ROLE_COLORS["SIMULATION"], lw=1.0, ls="--", label="bias")
        ax.axhline(0, color=MUTED, lw=0.6)
        title = ", ".join(f"{q} = {r[q]:.3g}" for q in spec.get("annotate", []) if q in r)
        ax.set_title(f"{case}   {title}", loc="left", fontsize=9, color=INK)
        ax.set_ylabel(f"error [{unit}]", color=MUTED, fontsize=8)
        _style(ax)
        if i == 0:
            ax.legend(frameon=False, fontsize=8, ncol=3, loc="upper right")
        if i == len(cases) - 1:
            ax.set_xlabel(_x(d["REFERENCE"])[1], color=MUTED, fontsize=8)
    return fig


def fig_rating_subscores(run_dir: Path, spec: dict, contract: dict) -> plt.Figure:
    """Rating-type metrics (e.g. ISO/TS 18571): overlay plus a bar per sub-score."""
    res = _json(run_dir, "results.json")
    units = {x["name"]: x["unit"] for x in contract["inputs"]["signals"]}
    keys = contract["outputs"].get("sub_scores", [])
    sig = spec["signal"]
    cases = _cases(run_dir)
    fig, axes = plt.subplots(len(cases), 2, figsize=(11, 2.1 * len(cases) + 0.6),
                             gridspec_kw={"width_ratios": [3.2, 1]}, squeeze=False)
    for i, case in enumerate(cases):
        d = _load(run_dir, case)
        row = next(r for r in res["rows"] if r["case"] == case and r["signal"] == sig)
        ax = axes[i, 0]
        for role in ROLES:
            ax.plot(d[role]["t_s"], d[role][sig], color=ROLE_COLORS[role], lw=1.1, label=ROLE_LABELS[role])
        ax.set_ylabel(f"{sig} [{units.get(sig, '-')}]", color=MUTED, fontsize=8)
        ax.set_title(f"{case}   R = {row.get('R', float('nan')):.2f} ({row.get('class', row['status'])})",
                     loc="left", fontsize=9, color=INK)
        _style(ax)
        if i == 0:
            ax.legend(frameon=False, fontsize=8, loc="upper right", ncol=2)
        if i == len(cases) - 1:
            ax.set_xlabel("Time [s]", color=MUTED, fontsize=8)
        bx = axes[i, 1]
        if row["status"] == "OK":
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
    if contract["outputs"].get("formula"):
        fig.text(0.01, 0.005, contract["outputs"]["formula"], fontsize=7.5, color=MUTED)
    return fig


FIGURES = {"overlay": fig_overlay, "error_over_time": fig_error_over_time, "rating_subscores": fig_rating_subscores}


def render_figure(run_dir: Path, spec: dict, contract: dict, out_dir: Path) -> Path:
    fig = FIGURES[spec["kind"]](run_dir, spec, contract)
    fig.suptitle(spec.get("title", spec["id"]), x=0.01, ha="left", fontsize=11, color=INK)
    fig.tight_layout(rect=(0, 0.02, 1, 0.97))
    out = out_dir / f"{spec['id']}.png"
    fig.savefig(out, dpi=150)
    plt.close(fig)
    return out


# --------------------------------------------------------------------------------------------
# views: structured blocks, rendered as Markdown (gates, in chat) and into the PDF report
# --------------------------------------------------------------------------------------------

VIEW_TITLES = {"gate_preparation": "Prepared data (gate 1)", "results": "Results"}


def build_view(run_dir: str | Path, view: str) -> tuple[str, list[dict]]:
    """Title and blocks of one view of the contract's presentation block. Renders the figures."""
    run_dir = Path(run_dir)
    plan = _json(run_dir, "plan.json")
    contract = load_contract(plan["contract"])
    spec = contract.get("presentation", {}).get(view)
    if spec is None:
        raise ValueError(f"contract {contract['id']} defines no presentation for '{view}'")
    out_dir = run_dir / "views"
    out_dir.mkdir(exist_ok=True)
    blocks: list[dict] = []
    if view == "gate_preparation":
        man = _json(run_dir, "prepared/manifest.json")
        how = f"rows paired by key '{man['key']}'" if man.get("key") else f"grid {man['grid_step_s']} s"
        blocks.append({"kind": "text", "text": f"{len(man['cases'])} case(s), {how}, "
                       f"{man['n_operations']} operations, prepared data sha256 {man['prepared_sha256'][:12]}"})
        qsq = run_dir / f"{run_dir.name}.qsq.json"
        if qsq.exists():
            doc = json.loads(qsq.read_text(encoding="utf-8"))
            metrics = ", ".join(m["ucn"] for c in doc["comparisons"] for m in c["metrics"])
            blocks.append({"kind": "text", "text": f"QSQ file {qsq.as_posix()} (valid against the QSQ schema): name "
                           f"'{doc['metadata']['name']}', metrics {metrics}, data paths point to the prepared folders"})
    else:
        res = _json(run_dir, "results.json")
        blocks.append({"kind": "text", "text": f"Calculator {contract['execution']['python_function']}, "
                       f"result sha256 {res['result_sha256'][:12]}, goal {contract['goal']}"})
    for f in spec.get("figures", []):
        blocks.append({"kind": "figure", "title": f.get("title", f["id"]), "path": render_figure(run_dir, f, contract, out_dir)})
    for t in spec.get("tables", []):
        blocks.append(table_block(run_dir, t))
    if view == "results":
        notes = (_json(run_dir, "results.json") or {}).get("interpretation_notes", [])
        rules = spec.get("interpretation_rules", [])
        if notes:
            blocks.append({"kind": "bullets", "title": "Notes on these results", "items": notes})
        if rules:
            blocks.append({"kind": "bullets", "title": "How to read (contract rules)", "items": rules})
    if spec.get("question"):
        blocks.append({"kind": "question", "text": spec["question"]})
    return f"{VIEW_TITLES[view]}: {contract['name']}", blocks


def to_markdown(title: str, blocks: list[dict]) -> str:
    parts = [f"# {title}", ""]
    for b in blocks:
        if b["kind"] == "text":
            parts += [b["text"], ""]
        elif b["kind"] == "figure":
            parts += [f"![{b['title']}]({b['path'].name})", ""]
        elif b["kind"] == "table":
            parts += [f"**{b['title']}**", ""]
            if not b["rows"]:
                parts += ["(none)", ""]
                continue
            parts += ["| " + " | ".join(b["columns"]) + " |", "|" + "---|" * len(b["columns"])]
            parts += ["| " + " | ".join(r) + " |" for r in b["rows"]] + [""]
        elif b["kind"] == "bullets":
            parts += [f"**{b['title']}**", ""] + [f"- {i}" for i in b["items"]] + [""]
        elif b["kind"] == "question":
            parts += [f"> {b['text']}", ""]
    return "\n".join(parts)


def render_view(run_dir: str | Path, view: str) -> tuple[str, list[Path]]:
    """Write <run>/views/<view>.md (shown to the user at a gate); returns (markdown, figure paths)."""
    title, blocks = build_view(run_dir, view)
    md = to_markdown(title, blocks)
    (Path(run_dir) / "views" / f"{view}.md").write_text(md, encoding="utf-8")
    return md, [b["path"] for b in blocks if b["kind"] == "figure"]
