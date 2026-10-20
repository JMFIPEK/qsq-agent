"""Build the validation case: input/reference, input/simulation and validation/expected.json.

Two real comma.ai drives are used twice. input/reference holds them unchanged. input/simulation
holds a copy of the same drives that was manipulated on purpose, the way data from another tool
or logger typically differs. Because the "simulation" is the reference in disguise, the correct
preparation is known: after the agent undid the manipulations, the prepared simulation must
match the original reference up to the resampling error, and the error metric must be close to
zero. validation/expected.json records every manipulation; the agent must never read it.

Manipulations of the simulation copy:
  1. log starts earlier: OFFSETS_S of idle samples prepended (events appear later on its axis)
  2. resampled from 100 Hz to 50 Hz (every second sample)
  3. units: time in ms with a logger base offset, acceleration in g, pedals in %, speed in km/h
  4. column names changed; a second acceleration candidate (a_imu, m/s^2) is kept, so the agent
     has to ask which one is the longitudinal acceleration

    python data/make_validation_case.py
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "data" / "raw" / "reference"
OFFSETS_S = {"0a7f2b1e_a2fd543d25_5_0": 0.86, "ed5922e0_721b6e4d43_4_0": 0.40}
G = 9.80665
TIME_BASE_MS = 52_340
DECIMATE = 2
RENAME = {"t_s": "time_ms", "throttle": "gas_pct", "brake": "brake_pct", "a_real": "ax_g", "a_imu": "a_imu",
          "speed_mps": "v_kph", "steer_deg": "steer_deg"}


def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def manipulate(ref: pd.DataFrame, offset_s: float) -> pd.DataFrame:
    n = int(round(offset_s / 0.01))
    first = ref.iloc[0]
    idle = pd.DataFrame({c: np.full(n, first[c]) for c in ref.columns})
    idle["t_s"] = np.round(np.arange(n) * 0.01, 6)
    idle[["throttle", "brake", "a_real", "a_imu"]] = 0.0
    shifted = ref.assign(t_s=np.round(ref["t_s"] + offset_s, 6))
    sim = pd.concat([idle, shifted], ignore_index=True).iloc[::DECIMATE].reset_index(drop=True)
    sim = sim[list(RENAME)].copy()
    sim["t_s"] = np.round(sim["t_s"] * 1000).astype(int) + TIME_BASE_MS
    sim["throttle"] = sim["throttle"] * 100
    sim["brake"] = sim["brake"] * 100
    sim["a_real"] = sim["a_real"] / G
    sim["speed_mps"] = sim["speed_mps"] * 3.6
    return sim.rename(columns=RENAME)


def resampling_rmse(ref: pd.DataFrame) -> float:
    """RMSE that remains even with a perfect preparation: 50 Hz samples interpolated back to 100 Hz."""
    t, a = ref["t_s"].to_numpy(float), ref["a_real"].to_numpy(float)
    back = np.interp(t, t[::DECIMATE], a[::DECIMATE])
    return float(np.sqrt(np.mean((back - a) ** 2)))


def main() -> None:
    inp, val = ROOT / "input", ROOT / "validation"
    for d in (inp / "reference", inp / "simulation", val):
        d.mkdir(parents=True, exist_ok=True)
    expected = {
        "$comment": "Ground truth of the validation case. The agent must not read this folder.",
        "original_source": "data/raw/reference",
        "cases": {},
        "mapping": {"accel_long_mps2": {"REFERENCE": "a_real", "SIMULATION": "ax_g"},
                    "throttle": {"REFERENCE": "throttle", "SIMULATION": "gas_pct"},
                    "brake": {"REFERENCE": "brake", "SIMULATION": "brake_pct"}},
        "units": {"time": {"REFERENCE": "s", "SIMULATION": "ms"},
                  "accel_long_mps2": {"REFERENCE": "m/s^2", "SIMULATION": "g"},
                  "throttle": {"REFERENCE": "-", "SIMULATION": "%"},
                  "brake": {"REFERENCE": "-", "SIMULATION": "%"}},
        "manipulations": [
            "simulation log starts earlier (idle samples prepended), offset per case below",
            f"simulation resampled from 100 Hz to {100 // DECIMATE} Hz",
            f"time in ms with a logger base offset of {TIME_BASE_MS} ms",
            "acceleration in g, pedals in %, speed in km/h",
            "columns renamed; a_imu (m/s^2) kept as a second acceleration candidate",
        ],
        "tolerances": {"offset_s": 0.011, "rmse_factor": 1.2, "rmse_abs_m_s2": 0.001, "reference_untouched_m_s2": 1e-5},
    }
    for case, off in OFFSETS_S.items():
        src = SRC / f"{case}.csv"
        ref = pd.read_csv(src)
        (inp / "reference" / src.name).write_bytes(src.read_bytes())
        manipulate(ref, off).to_csv(inp / "simulation" / src.name, index=False, float_format="%.6f")
        expected["cases"][case] = {"offset_s": off, "original_sha256": sha256(src),
                                   "resampling_rmse_m_s2": round(resampling_rmse(ref), 6)}
    (inp / "sources.json").write_text(json.dumps({
        "REFERENCE": {"type": "DatasetReference", "name": "comma.ai commaCarSegments, real Hyundai Ioniq 5 drives (MIT)",
                      "url": "https://huggingface.co/datasets/commaai/commaCarSegments", "license": "MIT"},
        "SIMULATION": {"type": "Simulation", "name": "Validation case: the same drives, manipulated on purpose "
                       "(see data/make_validation_case.py)"}}, indent=2), encoding="utf-8")
    (val / "expected.json").write_text(json.dumps(expected, indent=2), encoding="utf-8")
    print(f"wrote {inp} and {val / 'expected.json'}")


if __name__ == "__main__":
    main()
