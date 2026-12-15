"""QSQ report (skill qsq-report): one report over all metric runs the user includes.

Every included run must have its results approved (gate 'report', bound to results.json). The
report is written to reports/<name>/: the QSQ file and qsq_report.pdf (for people: an overview table of all metrics, then per run the views of
`presentation.report.sections` of its contract, its preparation decisions, approvals and hashes).
The views are the same blocks the user saw at the gates. The machine-readable output is one
QSQ file (<name>.qsq.json, one comparison per run), validated against the QSQ schema.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.platypus import (CondPageBreak, Image, KeepTogether, ListFlowable, ListItem, PageBreak, Paragraph,
                                SimpleDocTemplate, Spacer, Table, TableStyle)

from .audit import log_event
from .gates import GateError, require
from .qsqfile import write_report_file
from . import runner_bridge
from .present import build_view
from .toolbox import load_contract

DEFAULT_SOURCES = {"REFERENCE": {"type": "DatasetReference", "name": "Reference data"},
                   "SIMULATION": {"type": "Simulation", "name": "Simulation"}}
DEFAULT_SECTIONS = ["results", "gate_preparation"]
INK, MUTED, GRID, HEAD = "#1f2328", "#6e7781", "#d8dee4", "#f3f5f7"


def _json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def load_sources(plan: dict) -> dict:
    """Descriptions of the data sources live next to the data (<input>/sources.json), not in the core."""
    p = Path(plan["sources"]["REFERENCE"]).parent / "sources.json"
    return _json(p) if p.exists() else DEFAULT_SOURCES


# --------------------------------------------------------------------------------------------
# which runs can go into a report
# --------------------------------------------------------------------------------------------

def list_runs(root: str | Path = "runs") -> list[dict]:
    """Every run folder with a plan, its metric, input data and whether its results are approved."""
    out = []
    for plan_file in sorted(Path(root).glob("*/plan.json")):
        run = plan_file.parent
        plan = _json(plan_file)
        res = _json(run / "results.json") if (run / "results.json").exists() else None
        try:
            gate = require(run, "report")
            state, approved_at = "results approved", gate["ts"]
        except GateError as e:
            state, approved_at = ("not calculated" if res is None else f"not approved ({e})"), None
        out.append({"run": run.as_posix(), "metric": Path(plan["contract"]).parent.name,
                    "reference": plan["sources"]["REFERENCE"], "simulation": plan["sources"]["SIMULATION"],
                    "cases": len(plan["cases"]), "state": state, "approved_at": approved_at,
                    "result_sha256": res["result_sha256"][:12] if res else None})
    return out


# --------------------------------------------------------------------------------------------
# one comparison (= one approved metric run)
# --------------------------------------------------------------------------------------------

def comparison(run_dir: Path) -> tuple[dict, list[tuple[str, list[dict]]]]:
    gate = require(run_dir, "report")
    res = _json(run_dir / "results.json")
    plan = _json(run_dir / "plan.json")
    contract = load_contract(plan["contract"])
    man = _json(run_dir / "prepared" / "manifest.json")
    ops = _json(run_dir / "prepared" / "operations.json")
    sources = load_sources(plan)
    data_type = contract["inputs"]["dataType"]

    def files(role):
        return [{"case": c["case"], "hash": c["raw_sha256"][role], "hashAlgorithm": "sha256"} for c in man["cases"]]

    comp = {
        "run": run_dir.as_posix(),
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
                        "offsets_s": {c["case"]: c.get("offset_s") for c in man["cases"]},
                        "deviations": [f["message"] for f in _json(run_dir / "quality.json")["findings"]
                                       if f["severity"] == "deviation"]},
        "interpretation_notes": res.get("interpretation_notes", []),
        "approvals": _json(run_dir / "approvals.json"),
        "reproducibility": res["reproducibility"] | {"result_sha256": res["result_sha256"]},
    }
    sections = contract.get("presentation", {}).get("report", {}).get("sections", DEFAULT_SECTIONS)
    comp["_approved_by"] = gate["approver"]
    return comp, [build_view(run_dir, v) for v in sections]


def build_report(run_dirs: list[str | Path], out_dir: str | Path, author: str, name: str | None = None) -> dict:
    """One QSQ report over the given runs; refuses if any run's results are not approved."""
    run_dirs = [Path(r) for r in run_dirs]
    if not run_dirs:
        raise GateError("no runs given")
    out_dir = Path(out_dir)
    built = [comparison(r) for r in run_dirs]           # raises GateError before anything is written
    out_dir.mkdir(parents=True, exist_ok=True)

    warnings = []
    ref_hashes = {tuple(sorted(f["hash"] for f in c["QsqComparison"]["IMeasurement"]["files"])) for c, _ in built}
    if len(ref_hashes) > 1:
        warnings.append("the runs do not use the same reference files; compare the metrics with care")
    metrics = [c["QsqComparison"]["metricRef"] for c, _ in built]
    if len(set(metrics)) < len(metrics):
        warnings.append("the same metric appears in more than one run")

    qsq = write_report_file(run_dirs, out_dir, name or f"QSQ report {out_dir.name}", author)   # validated
    ver = runner_bridge.verify(out_dir, qsq)                     # the QSQ runner checks the shipped file
    if not ver["dataVerified"] or not all(c["verified"] for c in ver["metrics"]):
        warnings.append("the QSQ runner could not verify the QSQ file (see runner.json in the report folder)")
    report = {"generated": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "warnings": warnings, "qsq_file": qsq.as_posix(),
              "comparisons": [{k: v for k, v in c.items() if not k.startswith("_")} for c, _ in built]}
    pdf = write_pdf(out_dir, report, built)
    summary = {"report": out_dir.as_posix(), "files": [qsq.name, pdf.name], "runs": [r.as_posix() for r in run_dirs],
               "warnings": warnings}
    log_event(out_dir, "tool", "build_report", result=summary)
    for r in run_dirs:
        log_event(r, "tool", "included_in_report", result={"report": out_dir.as_posix()})
    return report


# --------------------------------------------------------------------------------------------
# PDF
# --------------------------------------------------------------------------------------------

def _styles() -> dict:
    base = getSampleStyleSheet()
    body = ParagraphStyle("body", parent=base["BodyText"], fontName="Helvetica", fontSize=9, leading=12,
                          textColor=colors.HexColor(INK))
    return {
        "title": ParagraphStyle("title", parent=body, fontName="Helvetica-Bold", fontSize=16, leading=20, spaceAfter=6),
        "h1": ParagraphStyle("h1", parent=body, fontName="Helvetica-Bold", fontSize=13.5, leading=17,
                             spaceBefore=4, spaceAfter=4),
        "h2": ParagraphStyle("h2", parent=body, fontName="Helvetica-Bold", fontSize=11, leading=14,
                             spaceBefore=10, spaceAfter=4),
        "h3": ParagraphStyle("h3", parent=body, fontName="Helvetica-Bold", fontSize=9.5, leading=12,
                             spaceBefore=7, spaceAfter=3),
        "body": body,
        "muted": ParagraphStyle("muted", parent=body, fontSize=8, leading=10, textColor=colors.HexColor(MUTED)),
        "cell": ParagraphStyle("cell", parent=body, fontSize=7, leading=8.6),
        "head": ParagraphStyle("head", parent=body, fontName="Helvetica-Bold", fontSize=7, leading=8.6),
    }


def _p(text, style) -> Paragraph:
    return Paragraph(escape(str(text)), style)


def _col_widths(columns: list[str], rows: list[list[str]], width: float) -> list[float]:
    """Every column gets at least the measured width of its longest word (words never break, up to
    a cap); the remaining width is shared by the typical text length of the columns."""
    pad = 7
    minimum, weights = [], []
    for i, c in enumerate(columns):
        cells = [r[i] for r in rows]
        words = [w for v in cells for w in v.split()] + c.split()
        longest = max([stringWidth(w, "Helvetica", 7) for w in words] + [stringWidth(c, "Helvetica-Bold", 7)])
        minimum.append(min(longest, 0.25 * width) + pad)
        weights.append(sorted(len(v) for v in cells)[len(cells) // 2] if cells else 1)
    rest = max(width - sum(minimum), 0)
    total = sum(weights) or 1
    widths = [m + rest * w / total for m, w in zip(minimum, weights)]
    scale = width / sum(widths)
    return [w * scale for w in widths]


def _table(block: dict, st: dict, width: float) -> list:
    out = [CondPageBreak(30 * mm), _p(block["title"], st["h3"])]
    if not block["rows"]:
        return out + [_p("(none)", st["muted"])]
    data = [[_p(c, st["head"]) for c in block["columns"]]] + [[_p(v, st["cell"]) for v in r] for r in block["rows"]]
    t = Table(data, colWidths=_col_widths(block["columns"], block["rows"], width), repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(HEAD)),
        ("LINEBELOW", (0, 0), (-1, 0), 0.6, colors.HexColor(MUTED)),
        ("LINEBELOW", (0, 1), (-1, -1), 0.3, colors.HexColor(GRID)),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
        ("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 3),
    ]))
    return out + [t]


def _figure(block: dict, st: dict, width: float) -> list:
    iw, ih = ImageReader(str(block["path"])).getSize()
    h = width * ih / iw
    if h > 210 * mm:                          # keep very tall figures on one page
        width, h = width * 210 * mm / h, 210 * mm
    return [KeepTogether([Image(str(block["path"]), width=width, height=h), Spacer(1, 6)])]   # title is in the figure


def _kv_table(rows: list[tuple[str, str]], st: dict, width: float) -> Table:
    t = Table([[_p(k, st["head"]), _p(v, st["cell"])] for k, v in rows], colWidths=[0.22 * width, 0.78 * width])
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -1), 0.3, colors.HexColor(GRID)),
                           ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]))
    return t


def _fmt(v) -> str:
    return f"{v:.4g}" if isinstance(v, float) else str(v)


def _overview_rows(built) -> list[list[str]]:
    rows = []
    for k, (c, _) in enumerate(built, 1):
        q = c["QsqComparison"]
        for s in q["reportedQuantification"]:
            rows.append([str(k), q["IQuantifier"]["name"], s["signal"], s["quantity"], s.get("unit", "-"),
                         _fmt(s["mean"]) + (f" ({s['class']})" if s.get("class") else ""), _fmt(s["min"]), _fmt(s["max"]),
                         str(s["n"]), c["_approved_by"]])
    return rows


def _comparison_story(k: int, comp: dict, views, st: dict, width: float) -> list:
    q = comp["QsqComparison"]
    repro = comp["reproducibility"]
    story = [PageBreak(), _p(f"{k}  {q['IQuantifier']['name']}", st["h1"]),
             _kv_table([("Metric", f"{q['metricRef']} ({q['IQuantifier']['goal']})"), ("Run", comp["run"]),
                        ("Reference", q["IMeasurement"]["name"]), ("Simulation", q["ISimulation"]["name"]),
                        ("Cases", ", ".join(f["case"] for f in q["IMeasurement"]["files"])),
                        ("Result sha256", repro["result_sha256"]), ("Prepared data sha256", repro["prepared_sha256"])],
                       st, width)]
    for title, blocks in views:
        story += [CondPageBreak(60 * mm), _p(title, st["h2"])]
        for b in blocks:
            if b["kind"] == "text":
                story.append(_p(b["text"], st["muted"]))
            elif b["kind"] == "figure":
                story += _figure(b, st, width)
            elif b["kind"] == "table":
                story += _table(b, st, width)
            elif b["kind"] == "bullets":
                story += [_p(b["title"], st["h3"]),
                          ListFlowable([ListItem(_p(i, st["body"]), leftIndent=10) for i in b["items"]],
                                       bulletType="bullet", start="-", leftIndent=10)]
            # "question" blocks are for the chat at the gates, not for the report

    prep = comp["preparation"]
    story += [CondPageBreak(60 * mm), _p("Preparation decisions", st["h2"])]
    story.append(_table({"title": "Decisions (reviewed at gate 1)", "columns": ["topic", "choice", "rationale", "decided_by"],
                         "rows": [[d["topic"], _flat(d["choice"]), d["rationale"], d["decided_by"]] for d in prep["decisions"]]
                         + [["answer", f"{key}: {a['answer']}", "", a["by"]] for key, a in prep["answers"].items()]},
                        st, width)[2])
    for d in prep["deviations"]:
        story.append(_p(f"Deviation: {d}", st["body"]))

    story += [CondPageBreak(50 * mm), _p("Approvals and reproducibility", st["h2"])]
    story.append(_kv_table(
        [(f"Gate {g}", f"{a['decision']} by {a['approver']} at {a['ts']}, bound to sha256 {a['bound_sha256'][:16]}")
         for g, a in comp["approvals"].items()]
        + [(key, _flat(v)) for key, v in repro.items() if key not in ("result_sha256", "prepared_sha256")], st, width))
    return story


def write_pdf(out_dir: Path, rep: dict, built) -> Path:
    st = _styles()
    out = out_dir / "qsq_report.pdf"
    doc = SimpleDocTemplate(str(out), pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=15 * mm,
                            bottomMargin=15 * mm, title="QSQ report", author="QSQ agent MVP")
    width = doc.width
    first = built[0][0]["QsqComparison"]
    story = [_p("QSQ report", st["title"]),
             _p(f"Generated {time.strftime('%Y-%m-%d %H:%M')}, {len(built)} metric run(s), QSQ file "
                f"{Path(rep['qsq_file']).name}", st["muted"]), Spacer(1, 6),
             _kv_table([("Reference", first["IMeasurement"]["name"]), ("Simulation", first["ISimulation"]["name"]),
                        ("Runs", ", ".join(c["run"] for c, _ in built))], st, width)]
    for w in rep["warnings"]:
        story.append(_p(f"Warning: {w}", st["body"]))
    story += _table({"title": "Metrics in this report (values and rating classes as written by the calculators)",
                     "columns": ["#", "metric", "signal", "quantity", "unit", "mean", "min", "max", "n", "approved by"],
                     "rows": _overview_rows(built)}, st, width)
    for k, (comp, views) in enumerate(built, 1):
        story += _comparison_story(k, comp, views, st, width)

    def footer(canvas, d):
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(colors.HexColor(MUTED))
        canvas.drawString(15 * mm, 9 * mm, f"QSQ agent MVP, QSQ report, {len(built)} metric run(s)")
        canvas.drawRightString(A4[0] - 15 * mm, 9 * mm, f"page {d.page}")
        canvas.restoreState()

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return out


def _flat(v) -> str:
    if isinstance(v, dict):
        return ", ".join(f"{k}: {x}" for k, x in v.items())
    return str(v)
