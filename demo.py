"""One-shot demo of the full workflow (for presenting; normally an agent drives the CLI step by step).

Answers the open questions with the values a user gave in the example session and approves both
gates as 'demo approver'. Then re-runs the calculator to show the result hash is identical, and
runs the quality check on the degraded example to show the guidance path.

    .venv/Scripts/python demo.py
"""

import json
import shutil
import subprocess
import sys
from pathlib import Path

PY = sys.executable
RUN = "runs/demo"
DEG = "runs/demo_degraded"
ANSWERS = {"map_accel_long_mps2_REAL": "a_real", "map_speed_mps_SIM": "speed_mps", "runs": "accept"}


def cli(*args, check=True):
    print(f"\n$ qsq {' '.join(args)}", flush=True)
    r = subprocess.run([PY, "-m", "qsq_core.cli", *args], text=True)
    if check and r.returncode not in (0, 2):
        sys.exit(r.returncode)
    return r.returncode


def main():
    for d in (RUN, DEG):
        shutil.rmtree(d, ignore_errors=True)

    cli("metrics")
    cli("inspect", "--run", RUN, "--metric", "iso18571", "--real", "data/raw/reference", "--sim", "data/raw/simulation")
    cli("plan", "--run", RUN)
    cli("check", "--run", RUN)
    for qid, val in ANSWERS.items():
        cli("answer", "--run", RUN, "--id", qid, "--value", val, "--by", "demo user")
    if cli("check", "--run", RUN) != 0:
        sys.exit("quality still not OK")
    cli("run", "--run", RUN, check=False)          # refused: gate 1 missing
    cli("prepare", "--run", RUN)
    cli("gate", "--run", RUN, "--gate", "preparation", "--approver", "demo approver", "--yes")
    cli("run", "--run", RUN)
    first = json.loads(Path(RUN, "results.json").read_text())["result_sha256"]
    cli("run", "--run", RUN)
    second = json.loads(Path(RUN, "results.json").read_text())["result_sha256"]
    print(f"\ndeterminism: {'identical' if first == second else 'DIFFERENT'} result hash ({first[:16]})")
    cli("gate", "--run", RUN, "--gate", "report", "--approver", "demo approver", "--yes")
    cli("report", "--run", RUN)

    print("\n================ degraded data example ================")
    subprocess.run([PY, "data/make_degraded_example.py"])
    cli("inspect", "--run", DEG, "--metric", "iso18571", "--real", "data/raw_degraded/reference", "--sim", "data/raw_degraded/simulation")
    cli("plan", "--run", DEG)
    cli("check", "--run", DEG)
    cli("prepare", "--run", DEG)


if __name__ == "__main__":
    main()
