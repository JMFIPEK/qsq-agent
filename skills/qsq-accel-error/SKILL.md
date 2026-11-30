---
name: qsq-accel-error
description: Metric skill for the simple vehicle-dynamics error metric (RMSE, bias, max abs error of the longitudinal acceleration, simulation vs reference). Invoked by the user after the qsq overview; runs the full workflow with questions, approval gate and results.
---

# Metric skill: longitudinal acceleration error

Load the main skill `qsq` and follow its section "Workflow of every metric skill" with
`--metric qsq-accel-error`. Contract (`contract.json`), calculator (`calculator.py`) and description lie
next to this file in `skills/qsq-accel-error/`. This file adds what is specific to this metric.

## What it computes

Per case, on the prepared common grid, with e = a_sim - a_ref:
RMSE = sqrt(mean(e^2)), bias = mean(e), max abs error = max |e| (and when it occurs).
Lower is better. No rating classes and no pass/fail: thresholds depend on the use case.

## Domain rules

- **Align on the inputs, never on the outputs.** The offset comes from the pedal commands
  (throttle - brake) of both roles. Aligning on the acceleration itself would remove the lag of
  the model, which is part of the error this metric should see.
- **Acceleration column:** prefer a grade-compensated, flat-road equivalent signal (e.g. `a_real`)
  when the simulation runs on a flat road; raw IMU acceleration contains gravity on slopes, a
  wheel-speed derivative is noisy. Ask the user if several candidates exist.
- **Units:** the toolbox converts g, km/h, ms and % when the column name says so and asks when it
  only infers the unit from the value range. Mention every conversion at gate 1.
- **Resampling:** both roles end up on the native reference grid (typically 100 Hz). A coarser
  role is interpolated linearly; say so at gate 1.

## Typical questions to the user

- Which reference / simulation column is the longitudinal acceleration?
- A column has no unit in its name and its values fit another unit: which unit is it? (the toolbox
  raises this as a `unit_<signal>_<role>` question whenever the unit is not in the column name)
- No pedal commands in one role: are both time axes referenced to the same event?

## Validation case

`input/vd-ioniq5/` holds a validation case (built by `validation/make_case.py`): the "simulation" is a
manipulated copy of the reference. A correct run recovers the offsets, units and mapping, and the
RMSE stays at the resampling error. The ground truth is in `validation/`, which you must not
read or run; after the report, the user checks the run with `python validation/check_run.py runs/<run>`.
