---
name: qsq-iso18571
description: Metric skill for ISO/TS 18571 (objective rating of non-ambiguous time-series signals). Loaded from the asam-qsq entry skill when reference and simulation data are time series of one signal, e.g. vehicle acceleration or speed.
---

# Metric: ISO/TS 18571 objective rating

Follow the workflow of the entry skill (`/SKILL.md`). This file adds what is specific to this
metric. Contract: `metrics/iso18571/contract.json`. Calculator: `metrics/iso18571/calculator.py`
(TU Graz implementation `objective-rating-metrics==1.3`, module hash pinned in the contract).

## What it rates

R = 0.4 Z (corridor) + 0.2 E_P (phase) + 0.2 E_M (magnitude, DTW) + 0.2 E_S (slope), between 0
and 1, higher is better. Classes: excellent > 0.94, good > 0.80, fair > 0.58, poor.
Signals in the contract: longitudinal acceleration (primary) and speed.

## Domain rules

- **Align on the inputs, never on the outputs.** If a command log exists, the time offset comes
  from matching what the simulation applied against what was sent (`alignment_candidates` in the
  contract). Aligning by cross-correlating the output signals would remove exactly the lag the
  phase score should see.
- **Acceleration reference:** prefer a grade-compensated, flat-road equivalent signal when the
  simulation runs on a flat road; raw IMU acceleration contains gravity on slopes, a wheel-speed
  derivative is noisy. Ask the user if several candidates exist.
- **Sampling:** ISO/TS 18571 is specified for 10 kHz crash signals. Do not upsample vehicle data
  to 10 kHz; use the native common rate (typically 100 Hz) and keep the domain deviation in the
  report.
- **Speed vs acceleration:** speed accumulates offsets, so its corridor score drops with drift;
  on slowly varying signals the phase score can collapse to 0 because the cross-correlation
  maximum is ill-defined. Report it, do not hide it.
- **One run per case** means no repeatability statement about the simulation.

## Typical questions to the user

- Which reference column is the longitudinal acceleration?
- No command log: are both time axes referenced to the same event (e.g. first command)?
- Only one simulation run per case: accept without a repeatability statement?
