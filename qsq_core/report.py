"""QSQ report assembly (after the 'report' gate): qsq_report.json (machine-readable) and
qsq_report.pdf (for people, with the figures and tables embedded).

Which views go into the PDF, and in which order, is set by `presentation.report.sections` of the
metric contract; the views themselves are the same blocks the user saw at the gates.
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
from reportlab.platypus import (CondPageBreak, Image, KeepTogether, ListFlowable, ListItem, Paragraph, SimpleDocTemplate,
                                Spacer, Table, TableStyle)

from .audit import log_event
from .gates import require
from .present import build_view
from .toolbox import load_contract

DEFAULT_SOURCES = {"REFERENCE": {"type": "DatasetReference", "name": "Reference data"},
                   "SIMULATION": {"type": "Simulation", "name": "Simulation"}}
DEFAULT_SECTIONS = ["results", "gate_preparation"]
INK, MUTED, GRID, HEAD = "#1f2328", "#6e7781", "#d8dee4", "#f3f5f7"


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
        "qsqReportVersion": "0.3-mvp",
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
    sections = contract.get("presentation", {}).get("report", {}).get("sections", DEFAULT_SECTIONS)
    pdf = write_pdf(run_dir, report, [build_view(run_dir, v) for v in sections])
    log_event(run_dir, "tool", "build_report", result={"files": ["qsq_report.json", pdf.name], "sections": sections,
                                                       "approved_by": gate["approver"]})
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
        "h1": ParagraphStyle("h1", parent=body, fontName="Helvetica-Bold", fontSize=12.5, leading=16,
                             spaceBefore=10, spaceAfter=4),
        "h2": ParagraphStyle("h2", parent=body, fontName="Helvetica-Bold", fontSize=10, leading=13,
                             spaceBefore=8, spaceAfter=3),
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
    out = [CondPageBreak(30 * mm), _p(block["title"], st["h2"])]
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


def write_pdf(run_dir: Path, rep: dict, views: list[tuple[str, list[dict]]]) -> Path:
    st = _styles()
    out = run_dir / "qsq_report.pdf"
    doc = SimpleDocTemplate(str(out), pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=15 * mm,
                            bottomMargin=15 * mm, title=f"QSQ report: {rep['QsqComparison']['IQuantifier']['name']}",
                            author="QSQ agent MVP")
    width = doc.width
    q = rep["QsqComparison"]
    repro = rep["reproducibility"]
    story = [_p(f"QSQ report: {q['IQuantifier']['name']}", st["title"]),
             _p(f"Generated {time.strftime('%Y-%m-%d %H:%M')} from {run_dir.as_posix()}", st["muted"]), Spacer(1, 6),
             _kv_table([("Reference", q["IMeasurement"]["name"]), ("Simulation", q["ISimulation"]["name"]),
                        ("Metric", f"{q['metricRef']} ({q['IQuantifier']['goal']})"),
                        ("Cases", ", ".join(f["case"] for f in q["IMeasurement"]["files"])),
                        ("Result sha256", repro["result_sha256"]), ("Prepared data sha256", repro["prepared_sha256"])],
                       st, width)]

    for title, blocks in views:
        story += [CondPageBreak(60 * mm), _p(title, st["h1"])]
        for b in blocks:
            if b["kind"] == "text":
                story.append(_p(b["text"], st["muted"]))
            elif b["kind"] == "figure":
                story += _figure(b, st, width)
            elif b["kind"] == "table":
                story += _table(b, st, width)
            elif b["kind"] == "bullets":
                story += [_p(b["title"], st["h2"]),
                          ListFlowable([ListItem(_p(i, st["body"]), leftIndent=10) for i in b["items"]],
                                       bulletType="bullet", start="-", leftIndent=10)]
            # "question" blocks are for the chat at the gates, not for the report

    prep = rep["preparation"]
    story += [CondPageBreak(60 * mm), _p("Preparation decisions", st["h1"])]
    story.append(_table({"title": "Decisions (reviewed at gate 1)", "columns": ["topic", "choice", "rationale", "decided_by"],
                         "rows": [[d["topic"], _flat(d["choice"]), d["rationale"], d["decided_by"]] for d in prep["decisions"]]
                         + [["answer", f"{k}: {a['answer']}", "", a["by"]] for k, a in prep["answers"].items()]},
                        st, width)[2])
    for d in prep["deviations"]:
        story.append(_p(f"Deviation: {d}", st["body"]))

    story += [CondPageBreak(50 * mm), _p("Approvals and reproducibility", st["h1"])]
    story.append(_kv_table(
        [(f"Gate {g}", f"{a['decision']} by {a['approver']} at {a['ts']}, bound to sha256 {a['bound_sha256'][:16]}")
         for g, a in rep["approvals"].items()]
        + [(k, _flat(v)) for k, v in repro.items() if k not in ("result_sha256", "prepared_sha256")], st, width))

    def footer(canvas, d):
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(colors.HexColor(MUTED))
        canvas.drawString(15 * mm, 9 * mm, f"QSQ agent MVP, {q['metricRef']}, result {repro['result_sha256'][:12]}")
        canvas.drawRightString(A4[0] - 15 * mm, 9 * mm, f"page {d.page}")
        canvas.restoreState()

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return out


def _flat(v) -> str:
    if isinstance(v, dict):
        return ", ".join(f"{k}: {x}" for k, x in v.items())
    return str(v)
