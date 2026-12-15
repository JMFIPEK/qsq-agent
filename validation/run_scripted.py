"""Regression check without an agent: replays the validation case with scripted answers.

Use it after changes to qsq_agent or a calculator. Rebuilds input/vd-ioniq5/simulation from input/vd-ioniq5/reference, shows the overview, runs the qsq-accel-error metric skill
workflow with the answers a user would give, approves both gates as 'demo approver', re-runs the
calculator to show the result hash is identical, writes the QSQ report (skill qsq-report) to
reports/scripted_validation, and finally checks the run against the ground truth in
validation/expected.json.

    python validation/run_scripted.py
"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

PY = sys.executable
RUN = "runs/scripted_validation"
ANSWERS = {"map_accel_long_mps2_REFERENCE": "a_real", "map_accel_long_mps2_SIMULATION": "ax_g"}


def cli(*args, check=True):
    print(f"\n$ qsq {' '.join(args)}", flush=True)
    r = subprocess.run([PY, "-m", "qsq_agent.cli", *args], text=True)
    if check and r.returncode not in (0, 2):
        sys.exit(r.returncode)
    return r.returncode


def main():
    os.chdir(Path(__file__).resolve().parents[1])
    shutil.rmtree(RUN, ignore_errors=True)
    subprocess.run([PY, "validation/make_case.py"], check=True)

    cli("overview")
    cli("inspect", "--run", RUN, "--metric", "qsq-accel-error")
    cli("plan", "--run", RUN)
    cli("check", "--run", RUN)
    for qid, val in ANSWERS.items():
        cli("answer", "--run", RUN, "--id", qid, "--value", val, "--by", "demo user")
    if cli("check", "--run", RUN) != 0:
        sys.exit("quality still not OK")
    cli("prepare", "--run", RUN)
    cli("run", "--run", RUN, check=False)          # refused: gate 1 missing
    cli("gate", "--run", RUN, "--gate", "preparation", "--approver", "demo approver", "--yes")
    cli("run", "--run", RUN)
    first = json.loads(Path(RUN, "results.json").read_text())["result_sha256"]
    cli("run", "--run", RUN)
    second = json.loads(Path(RUN, "results.json").read_text())["result_sha256"]
    print(f"\ndeterminism: {'identical' if first == second else 'DIFFERENT'} result hash ({first[:16]})")
    cli("gate", "--run", RUN, "--gate", "report", "--approver", "demo approver", "--yes")
    cli("report", "--runs", RUN, "--out", "reports/scripted_validation")     # skill qsq-report

    print("\n================ check against the ground truth ================")
    sys.exit(subprocess.run([PY, "validation/check_run.py", RUN]).returncode)


if __name__ == "__main__":
    main()
