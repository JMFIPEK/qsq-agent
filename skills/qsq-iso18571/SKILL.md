---
name: qsq-iso18571
description: Metric skill for ISO/TS 18571 (objective rating of non-ambiguous time-series signals, e.g. vehicle acceleration or speed). Invoked by the user after the qsq overview; runs the full workflow with questions, approval gate and results.
---

# Metric: ISO/TS 18571 objective rating

Load the main skill `qsq` and follow its section "Workflow of every metric skill" with
`--metric qsq-iso18571`. Contract (`contract.json`), calculator (`calculator.py`) and description lie
next to this file in `skills/qsq-iso18571/`. This file adds what is specific to this metric.

## What it rates

R = 0.4 Z (corridor) + 0.2 E_P (phase) + 0.2 E_M (magnitude, DTW) + 0.2 E_S (slope), between 0
and 1, higher is better. Classes: excellent > 0.94, good > 0.80, fair > 0.58, poor.
Signals in the contract: longitudinal acceleration (primary) and speed.

## Domain rules

- **Align on the inputs, never on the outputs.** If a command log exists, the time offset comes
  from matching what the simulation applied against what was sent (`alignment_candidates` in the
  contract). Aligning by cross-correlating the output signals would remove exactly the lag the
  phase score should see. This metric uses the command log `<case>_sent.csv` next to the
  simulation recording (`command_log_match`), because a closed-loop pedal wrapper changes the
  pedal values, so the reference pedals cannot be matched directly. Without a command log the
  toolbox falls back to the pedals of both roles (`reference_command_match`) and warns; tell the
  user, and ask them to check the alignment figure at gate 1.
- **Acceleration reference:** prefer a grade-compensated, flat-road equivalent signal when the
  simulation runs on a flat road; raw IMU acceleration contains gravity on slopes, a wheel-speed
  derivative is noisy. Ask the user if several candidates exist.
- **Sampling:** ISO/TS 18571 is specified for 10 kHz crash signals. Do not upsample vehicle data
  to 10 kHz; use the native common rate (typically 100 Hz) and keep the domain deviation in the
  report.
- **Speed vs acceleration:** speed accumulates offsets, so its corridor score drops with drift;
  on slowly varying signals the phase score can collapse to 0 because the cross-correlation
  maximum is ill-defined. Report it, do not hide it.
- **One run per case** means no repeatability statement about the simulation (warning at gate 1).

## Typical questions to the user

- Which reference column is the longitudinal acceleration?
- No command log and no pedals in both roles: are both time axes referenced to the same event
  (e.g. first command)? The default is "no", which stops the run; only the user can say "yes".
