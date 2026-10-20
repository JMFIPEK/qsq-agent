# Longitudinal acceleration error: description

## What it measures

How far the longitudinal acceleration of a simulation deviates from a reference (measurement or
another simulation) over the same manoeuvre, as three numbers per case: RMSE (overall size of the
error), bias (systematic offset) and max abs error (largest single deviation, with its time).

## Inputs (signals, data type, units, minimum sample rate)

`SEQUENCE_1D` time series per case and role. Rated signal: `accel_long_mps2` in m/s^2, vehicle x,
at least 20 Hz. Alignment signals (optional): `throttle` and `brake`, 0..1, at least 10 Hz.

## Computation (formula, parameters and defaults)

On the prepared common grid (parameter `grid_step_s`, default 0.01 s), with e = a_sim - a_ref:
RMSE = sqrt(mean(e^2)), bias = mean(e), max abs error = max |e|. Over cases: mean, min, max.

## Interpretation (value range, rating classes, what good and bad look like)

All values in m/s^2, lower is better, 0 means identical signals. No rating classes: what is good
enough depends on the use case. A bias close to the RMSE means a systematic offset; a max abs
error much larger than the RMSE means a local deviation (look at the error over time).

## Preconditions and pitfalls

Both roles on the identical time grid, finite values, at least 5 s overlap. The time offset must
come from the inputs (pedal commands), not from the acceleration itself, otherwise a lag of the
model disappears from the error. Resampling a coarser role adds a small error of its own (in the
validation case about 0.003 m/s^2 for 50 Hz data on a 100 Hz grid).

## Domain (which sensor or signal family it was designed for, known deviations)

Vehicle dynamics, longitudinal. Same computation applies to other scalar time series once a
contract with their signals exists.

## References (standard, paper, implementation, license)

Standard error measures, no specific standard. Implementation: `calculator.py` in this folder.
