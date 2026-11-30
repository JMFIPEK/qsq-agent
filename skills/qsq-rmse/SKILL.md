---
name: qsq-rmse
description: Metric skill for the RMSE of paired points (x, y, z), e.g. lidar points of reference and simulation output. Rows are paired by a key column. Invoked by the user after the qsq overview.
---

# Metric skill: RMSE of paired points

Load the main skill `qsq` and follow its section "Workflow of every metric skill" with
`--metric qsq-rmse`. Contract and metric implementation lie next to this file.

## What it computes

Per case: RMSE of x, y, z and of all coordinates together (`all`, goes into the QSQ file).
Lower is better. No pass/fail unless the user gives an acceptance criterion.

## Domain rules

- **Pair rows by the key, never by row order.** Ask the user to confirm the key column (e.g.
  `Measurement ID`). If both files hold the same points in a different order, say so at gate 1.
- No time axis, no alignment, no resampling.
