"""Draws figures/qsq_agent_flow.png: who does what in a QSQ run, and which file each step writes.

    python figures/make_flow_figure.py
"""

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

OUT = Path(__file__).with_name("qsq_agent_flow.png")
W, H = 24.0, 13.5

STYLE = {
    "user": ("#e3f2ea", "#3a9a5b"),
    "agent": ("#fdf0e3", "#d97b29"),
    "tool": ("#f6f7f9", "#8a929c"),
    "calc": ("#e6eef8", "#2f6db5"),
    "file": ("#ffffff", "#b4bac2"),
    "loop": ("#fbe7e6", "#c8402f"),
}
INK, MUTED = "#1f2328", "#4b535c"

# lanes: name, y bottom, y top
LANES = [
    ("User", 10.45, 11.85),
    ("Agent\n(LLM, follows\nthe skill)", 8.55, 10.25),
    ("Tools\nqsq_core CLI", 6.45, 8.35),
    ("Calculator", 5.05, 6.25),
    ("Run folder\nruns/<run>/", 2.85, 4.85),
]
X0, X1 = 2.5, 23.7
STEPS = ["Overview", "Inspect", "Plan", "Check", "Prepare", "Gate 1", "Calculate", "Gate 2", "Report"]
COLW = (X1 - X0) / len(STEPS)
BOXW = COLW - 0.28


def cx(i: float) -> float:
    return X0 + COLW * (i + 0.5)


def lane(name: str) -> tuple[float, float]:
    return next((b, t) for n, b, t in LANES if n.startswith(name))


def box(ax, i, lane_name, title, body="", kind="tool", span=1, pad=0.12, fs=10):
    b, t = lane(lane_name)
    x = cx(i) - BOXW / 2
    w = BOXW + COLW * (span - 1)
    fill, edge = STYLE[kind]
    ax.add_patch(FancyBboxPatch((x, b + pad), w, t - b - 2 * pad, boxstyle="round,pad=0,rounding_size=0.12",
                                fc=fill, ec=edge, lw=1.8))
    xm = x + w / 2
    if body:
        ax.text(xm, t - pad - 0.22, title, ha="center", va="top", fontsize=fs + 1, weight="bold", color=INK)
        ax.text(xm, t - pad - 0.58, body, ha="center", va="top", fontsize=fs - 1, color=MUTED, linespacing=1.35)
    else:
        ax.text(xm, (b + t) / 2, title, ha="center", va="center", fontsize=fs, color=INK, linespacing=1.35)
    return x, b + pad, w, t - b - 2 * pad


def arrow(ax, p, q, color=INK, style="-|>", ls="-", rad=0.0, lw=1.6, label=None, lpos=0.5, loff=(0, 0.12)):
    ax.add_patch(FancyArrowPatch(p, q, arrowstyle=style, mutation_scale=14, color=color, lw=lw, ls=ls,
                                 connectionstyle=f"arc3,rad={rad}", shrinkA=2, shrinkB=2))
    if label:
        x = p[0] + (q[0] - p[0]) * lpos + loff[0]
        y = p[1] + (q[1] - p[1]) * lpos + loff[1]
        ax.text(x, y, label, ha="center", va="bottom", fontsize=9, style="italic", color=color)


def main():
    fig = plt.figure(figsize=(W, H), dpi=100)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, W)
    ax.set_ylim(0, H)
    ax.axis("off")
    fig.patch.set_facecolor("white")

    ax.text(0.4, 13.1, "QSQ agent MVP: what happens in one comparison", fontsize=21, weight="bold", color=INK)
    ax.text(0.4, 12.72, "The agent sets the order and calls each tool; the tools never call each other, they only "
            "share the files in the run folder. Only the calculator produces numbers.", fontsize=12.5, color=MUTED)

    # skill brackets
    for i0, i1, text, color in [(0, 0, "main skill qsq (read only)", "#5b6470"),
                                (1, 8, "metric skill invoked by the user, e.g. qsq-accel-error or qsq-iso18571", STYLE["agent"][1])]:
        xa, xb, y = cx(i0) - BOXW / 2, cx(i1) + BOXW / 2, 12.3
        ax.plot([xa, xa, xb, xb], [y - 0.12, y, y, y - 0.12], color=color, lw=1.6)
        ax.text((xa + xb) / 2, y + 0.06, text, ha="center", va="bottom", fontsize=11, weight="bold", color=color)

    # lane backgrounds and labels
    for k, (name, b, t) in enumerate(LANES):
        ax.add_patch(FancyBboxPatch((0.35, b), W - 0.6, t - b, boxstyle="round,pad=0,rounding_size=0.1",
                                    fc="#fafbfc" if k % 2 else "#f3f5f7", ec="none"))
        ax.text(1.4, (b + t) / 2, name, ha="center", va="center", fontsize=11.5, weight="bold", color=INK, linespacing=1.3)
    for i, s in enumerate(STEPS):
        ax.text(cx(i), 11.98, f"{i}  {s}" if i else s, ha="center", va="bottom", fontsize=10, color=MUTED, weight="bold")

    # user lane
    box(ax, 0, "User", "asks what data there is\n/qsq", kind="user")
    box(ax, 1, "User", "invokes the metric skill\n/qsq-accel-error", kind="user")
    box(ax, 3, "User", "answers all questions\nin one reply", kind="user")
    box(ax, 5, "User", "approve, or ask\nfor a change", kind="user")
    box(ax, 7, "User", "approve or reject\nthe results", kind="user")
    box(ax, 8, "User", "gets the report\n(PDF, JSON)", kind="user")

    # agent lane
    agent_boxes = {}
    agent_boxes[0] = box(ax, 0, "Agent", "Summarize", "files, rates, pairing,\napplicable metric skills;\nasks which one to run", kind="agent")
    agent_boxes[1] = box(ax, 1, "Agent", "Drive the toolbox", "calls the tools in order,\nmay refine plan.json\n(decided_by: agent + rationale)",
        kind="agent", span=2)
    agent_boxes[3] = box(ax, 3, "Agent", "Ask, don't guess", "collects open questions,\noptions + recommendation;\nrecords each answer", kind="agent")
    agent_boxes[4] = box(ax, 4, "Agent", "Prepare", "calls prepare only\nwhen the check\nis OK", kind="agent")
    agent_boxes[6] = box(ax, 6, "Agent", "Calculate", "calls run only\nafter gate 1;\nnever computes itself", kind="agent")
    agent_boxes[5] = box(ax, 5, "Agent", "Show gate view", "tables and figures as the\ncontract defines; gate --yes\nonly after the user approved",
        kind="agent")
    agent_boxes[7] = box(ax, 7, "Agent", "Show results", "results view as it is;\nno own rounding,\nno pass/fail", kind="agent")
    agent_boxes[8] = box(ax, 8, "Agent", "Hand over", "the PDF and JSON,\nno own summary", kind="agent")
    # the agent drives the sequence (the tools never call each other)
    order = [1, 3, 4, 5, 6, 7, 8]
    for a, b in zip(order, order[1:]):
        x, y, w, h = agent_boxes[a]
        arrow(ax, (x + w, y + h / 2), (agent_boxes[b][0], y + h / 2))

    # tools lane
    tools = [
        ("overview", "scan both input\nfolders, check each\ncontract (read only)"),
        ("inspect", "columns, time axis,\nrate, duration,\nfile pairs"),
        ("plan", "mapping, units, time,\nalignment, grid from\nthe contract + questions"),
        ("check / answer", "question, error,\nwarn, deviation;\nexit 2 until resolved"),
        ("prepare", "convert units, align on\ninput commands, crop,\nresample; sha256"),
        ("present + gate", "gate_preparation view;\napproval bound to the\nprepared-data sha256"),
        ("run", "loads the calculator\nnamed in the contract"),
        ("present + gate", "results view;\napproval bound to\nthe results"),
        ("report", "PDF from the same\nview blocks + JSON"),
    ]
    for i, (t, b) in enumerate(tools):
        box(ax, i, "Tools", t, b, kind="tool")

    # calculator lane
    box(ax, 6, "Calculator", "deterministic; refuses\nwithout gate 1, checks\npreconditions; values\n+ result sha256",
        kind="calc", fs=9)
    for i, t in [(3, "error: stop, say\nwhich data\nwould fix it"), (7, "reject:\nno report")]:
        b, top = lane("Calculator")
        ax.add_patch(FancyBboxPatch((cx(i) - BOXW / 2, b + 0.2), BOXW - 0.75, top - b - 0.4,
                                    boxstyle="round,pad=0,rounding_size=0.1", fc=STYLE["loop"][0], ec=STYLE["loop"][1], lw=1.6))
        ax.text(cx(i) - 0.375, (b + top) / 2, t, ha="center", va="center", fontsize=9, color=INK, linespacing=1.3)

    # run folder lane
    files = [
        (0, "nothing written"),
        (1, "context.json\ninspection.json"),
        (2, "plan.json\n(decisions,\nopen questions)"),
        (3, "quality.json\nplan.json answers"),
        (4, "prepared/*.csv\nmanifest.json\n(operations, sha256)"),
        (5, "views/gate_\npreparation.md + PNG\napprovals.json"),
        (6, "results.json"),
        (7, "views/results.md + PNG\napprovals.json"),
        (8, "qsq_report.pdf\nqsq_report.json"),
    ]
    for i, t in files:
        box(ax, i, "Run folder", t, kind="file", fs=9.5)

    # audit bar
    ax.add_patch(FancyBboxPatch((X0 + 0.14, 2.05), X1 - X0 - 0.28, 0.55, boxstyle="round,pad=0,rounding_size=0.1",
                                fc=STYLE["tool"][0], ec=STYLE["tool"][1], lw=1.4))
    ax.text((X0 + X1) / 2, 2.325, "audit.jsonl: every tool call with inputs and result, every answer and approval with "
            "who and when (who = $QSQ_USER, else the OS login name)", ha="center", va="center", fontsize=10.5, color=MUTED)
    ax.text(1.4, 2.325, "Trace", ha="center", va="center", fontsize=11.5, weight="bold", color=INK)

    # vertical interaction arrows (user <-> agent <-> tools)
    ub, ut = lane("User")
    ab, at = lane("Agent")
    tb, tt = lane("Tools")
    cb, ct = lane("Calculator")
    fb, ft = lane("Run folder")
    for i in range(9):
        if i in (0, 1, 3, 5, 7):
            arrow(ax, (cx(i) - 0.3, ub + 0.12), (cx(i) - 0.3, at - 0.12), color=STYLE["user"][1])
        if i in (0, 3, 5, 7, 8):
            arrow(ax, (cx(i) + 0.3, at - 0.12), (cx(i) + 0.3, ub + 0.12), color=STYLE["agent"][1])
        arrow(ax, (cx(i) - 0.22, ab + 0.12), (cx(i) - 0.22, tt - 0.12), color=STYLE["agent"][1])
        arrow(ax, (cx(i) + 0.22, tt - 0.12), (cx(i) + 0.22, ab + 0.12), color=STYLE["tool"][1])
        if i != 6:
            arrow(ax, (cx(i) + 0.6, tb + 0.12), (cx(i) + 0.6, ft - 0.12), color=STYLE["file"][1], lw=1.3)
    arrow(ax, (cx(6) - 0.3, tb + 0.12), (cx(6) - 0.3, ct - 0.12), color=STYLE["calc"][1])
    arrow(ax, (cx(6) + 0.3, cb + 0.12), (cx(6) + 0.3, ft - 0.12), color=STYLE["calc"][1])

    # loops
    red = STYLE["loop"][1]
    for i in (3, 7):
        arrow(ax, (cx(i) - 0.375, tb + 0.12), (cx(i) - 0.375, lane("Calculator")[1] - 0.2), color=red)
    ax.text(cx(0) - 0.3, (ab + tt) / 2, "call", ha="right", va="center", fontsize=8.5, style="italic",
            color=STYLE["agent"][1])
    ax.text(cx(0) + 0.3, (ab + tt) / 2, "output,\nexit code", ha="left", va="center", fontsize=8.5, style="italic",
            color=MUTED, linespacing=1.1)
    ym = (ab + tt) / 2
    xa, xb = cx(5) - 0.6, cx(2) + 0.6
    ax.plot([xa, xa, xb], [ab + 0.12, ym, ym], color=red, lw=1.6, ls="--")
    arrow(ax, (xb, ym), (xb, ab + 0.12), color=red, ls="--")
    ax.text((xa + xb) / 2 + 0.6, ym, "change: back to plan", ha="center", va="center", fontsize=9, style="italic",
            color=red, bbox=dict(fc="white", ec="none", pad=1.5))
    ax.text(cx(3) + 0.65, (ub + at) / 2, "question\nloop", ha="left", va="center", fontsize=9, style="italic", color=red)

    # contract note
    ax.text(X0 + 0.14, 1.55, "contract.json of the metric skill drives the tools: candidate columns, units and plausible "
            "ranges (plan), alignment method (prepare), preconditions (check, calculator), presentation (gate views, "
            "results, report).", fontsize=10.5, color=MUTED, va="center")

    # legend
    lx = X0 + 0.14
    for k, (kind, text) in enumerate([("user", "human decision"), ("agent", "agent (judgment, logged)"),
                                      ("tool", "toolbox call (rule-based)"), ("calc", "deterministic calculator"),
                                      ("file", "file in the run folder"), ("loop", "loop / stop")]):
        x = lx + k * 3.5
        fill, edge = STYLE[kind]
        ax.add_patch(FancyBboxPatch((x, 0.62), 0.42, 0.32, boxstyle="round,pad=0,rounding_size=0.06", fc=fill, ec=edge, lw=1.5))
        ax.text(x + 0.6, 0.78, text, va="center", fontsize=10.5, color=MUTED)

    fig.savefig(OUT, dpi=100, facecolor="white")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
