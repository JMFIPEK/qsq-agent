"""Check a finished run of the validation case against the ground truth in expected.json.

Run this only after the agent workflow is complete (the agent must not see this folder).

    python validation/check_run.py runs/<run>
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]


def main(run: str) -> int:
    run_dir = Path(run)
    exp = json.loads((ROOT / "validation" / "expected.json").read_text(encoding="utf-8"))
    plan = json.loads((run_dir / "plan.json").read_text(encoding="utf-8"))
    man = json.loads((run_dir / "prepared" / "manifest.json").read_text(encoding="utf-8"))
    ops = json.loads((run_dir / "prepared" / "operations.json").read_text(encoding="utf-8"))
    res = json.loads((run_dir / "results.json").read_text(encoding="utf-8"))
    tol = exp["tolerances"]
    checks: list[tuple[str, bool, str]] = []

    for sig, roles in exp["mapping"].items():
        for role, col in roles.items():
            got = (plan["signals"][sig].get(role) or {}).get("column")
            checks.append((f"mapping {sig} {role}", got == col, f"expected {col}, got {got}"))
    for sig, roles in exp["units"].items():
        for role, unit in roles.items():
            got = plan["time"][role]["unit"] if sig == "time" else (plan["signals"][sig].get(role) or {}).get("unit")
            checks.append((f"unit {sig} {role}", got == unit, f"expected {unit}, got {got}"))

    offsets = {c["case"]: c["offset_s"] for c in man["cases"]}
    rows = {r["case"]: r for r in res["rows"] if r["signal"] == "accel_long_mps2"}
    for case, e in exp["cases"].items():
        ref_file = ROOT / exp["original_source"] / f"{case}.csv"
        got = offsets.get(case)
        checks.append((f"{case} offset", got is not None and abs(got - e["offset_s"]) <= tol["offset_s"],
                       f"expected {e['offset_s']:+.2f} s, got {got}"))
        raw_hash = next(c["raw_sha256"]["REFERENCE"] for c in man["cases"] if c["case"] == case)
        checks.append((f"{case} reference file is the original", raw_hash == e["original_sha256"], raw_hash[:12]))
        orig = pd.read_csv(ref_file)
        prep = pd.read_csv(run_dir / "prepared" / "reference" / f"{case}.csv")
        dev = float(np.max(np.abs(prep["accel_long_mps2"] - np.interp(prep["t_s"], orig["t_s"], orig["a_real"]))))
        checks.append((f"{case} prepared reference untouched", dev <= tol["reference_untouched_m_s2"], f"max dev {dev:.1e}"))
        bound = e["resampling_rmse_m_s2"] * tol["rmse_factor"] + tol["rmse_abs_m_s2"]
        r = rows.get(case, {})
        checks.append((f"{case} rmse within resampling error", r.get("rmse", np.inf) <= bound,
                       f"rmse {r.get('rmse')} <= {bound:.4f} (pure resampling {e['resampling_rmse_m_s2']:.4f})"))
        checks.append((f"{case} bias close to zero", abs(r.get("bias", np.inf)) <= bound, f"bias {r.get('bias')}"))

    for needle in ("convert time unit", "convert unit", "shift time (alignment)", "resample"):
        checks.append((f"operations log contains '{needle}'", any(o["operation"] == needle for o in ops), ""))

    width = max(len(c[0]) for c in checks)
    for name, ok, detail in checks:
        print(f"{'PASS' if ok else 'FAIL'}  {name:{width}}  {detail}")
    n_fail = sum(not ok for _, ok, _ in checks)
    print(f"\n{len(checks) - n_fail}/{len(checks)} checks passed")
    return 1 if n_fail else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
