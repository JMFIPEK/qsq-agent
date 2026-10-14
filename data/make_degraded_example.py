"""Build data/raw_degraded/: one case with typical data problems, to show the quality guidance.

Reference: downsampled to 10 Hz and a 2 s logging gap cut out. Simulation: the command log is
left out, so the agent cannot align on the input side and has to ask.
"""

from pathlib import Path

import pandas as pd

CASE = "22901377_1755344842_2_0"
here = Path(__file__).parent
src, dst = here / "raw", here / "raw_degraded"
(dst / "reference").mkdir(parents=True, exist_ok=True)
(dst / "simulation").mkdir(parents=True, exist_ok=True)

ref = pd.read_csv(src / "reference" / f"{CASE}.csv").iloc[::10]          # 100 Hz -> 10 Hz
ref = ref[(ref["t_s"] < 12.0) | (ref["t_s"] > 14.0)]                      # 2 s gap
ref.to_csv(dst / "reference" / f"{CASE}.csv", index=False)
(dst / "simulation" / f"{CASE}_run1.csv").write_bytes((src / "simulation" / f"{CASE}_run1.csv").read_bytes())
print(f"wrote {dst}")
