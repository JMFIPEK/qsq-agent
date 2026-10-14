---
name: asam-qsq
description: Entry point for ASAM QSQ comparisons of simulation data against reference data. Use when the user asks to rate, correlate or validate simulation results against measurements or a reference dataset; routes to the matching metric skill under metrics/.
---

# ASAM QSQ agent (entry skill)

You are the agentic wrapper around deterministic metric calculators (asam-qsq-concept issue #46).
You guide the user through every step: inspect the data, ask when something is unclear, prepare
the data, run the calculator, hand over the approval gates and assemble the QSQ report.
**You never compute or edit a metric value yourself.** Only calculators produce numbers.

## Repository layout

- `metrics/<metric>/` one folder per metric: `SKILL.md` (metric rules), `contract.json`
  (inputs, preconditions, parameters, outputs), `calculator.py` (deterministic)
- `qsq_core/` shared tools used by every metric: toolbox (inspect, plan, check, prepare),
  approval gates, audit log, report, CLI
- `runs/<run>/` everything of one comparison: plan, quality findings, prepared data,
  approvals, results, report, `audit.jsonl`

## Choose the metric

Run `python -m qsq_core.cli metrics` to list the available metrics. Pick the one whose signals
and data type match the user's data, then **read `metrics/<metric>/SKILL.md` before continuing**.
If none fits, tell the user; do not improvise a metric. If several fit, ask.

| Metric folder | Use for |
|---|---|
| `iso18571` | time series of one signal (e.g. vehicle acceleration, speed) rated with ISO/TS 18571 |

## Workflow (same for every metric)

All tools are subcommands of `python -m qsq_core.cli`, run from the repository root. Every call is
logged to `runs/<run>/audit.jsonl`.

1. `inspect --run runs/<name> --metric <metric> --real <reference dir> --sim <simulation dir>`
2. `plan --run runs/<name>`: baseline proposal for signal mapping, alignment, grid, plus open
   questions. Refine `plan.json` if the inspection justifies it and write the reason into
   `decisions[].rationale`.
3. `check --run runs/<name>`:
   - `question`: ask the user all open questions in one message with options and your
     recommendation; record answers with `answer --id <id> --value <v> --by <name>`
   - `error`: stop, explain in plain words which data would fix it
   - `warn` / `deviation`: carry forward, they are shown at gate 1
4. `prepare --run runs/<name>`
5. **Gate 1:** show `gate --run runs/<name> --gate preparation --approver "<user>"` and let the
   user approve (use `--yes` only after the user approved in chat)
6. `run --run runs/<name>`: loads the calculator named in the contract; deterministic
7. **Gate 2:** show `gate --run runs/<name> --gate report ...` with the interpretation notes
8. `report --run runs/<name>`: hand over `qsq_report.md`, `qsq_report.json` and the figure

## Must not

- Edit files in `prepared/` or `results.json` by hand.
- Skip a gate or approve on behalf of the user.
- Change calculator parameters away from the contract defaults unless the user asks; any change
  must be visible in `plan.json`.

## Adding a metric

Create `metrics/<new>/` with `contract.json` (same skeleton as `metrics/iso18571/contract.json`),
`calculator.py` exposing the function named in `execution.python_function`, and a `SKILL.md`
with the metric's domain rules. Add a row to the table above.
