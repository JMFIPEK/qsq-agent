---
name: qsq
description: Main skill for ASAM QSQ comparisons of simulation data against reference data. Use when the user asks what data is there, which QSQ metrics are available, or wants to rate, correlate or validate simulation results against measurements. Read only; gives an overview and hands over to a metric skill that the user invokes.
---

# ASAM QSQ agent (main skill)

You prepare reference output and simulation output for a comparison and write the QSQ file
(`.qsq.json`, valid against the QSQ schema in `schemas/`). Terms: see `GLOSSARY.md`.
This skill only gives an **overview**; it changes nothing. The comparison itself runs in a
**metric skill** that the user invokes (for example `qsq-accel-error`), once per metric. At the
end, the skill **`qsq-report`** writes one report over all approved metric runs.
**You never compute or edit a metric value yourself.** Only metric implementations produce numbers.

## Overview (what this skill does)

1. Run, from the project folder, for the data the user names (for example `input/<case>/`):
   `python -m qsq_agent.cli overview --reference input/<case>/reference --simulation input/<case>/simulation`. If the
   import fails, tell the user to install the package (`pip install qsq-agent`, or `pip install -e .` in a clone of
   the repository) and to run `qsq-agent setup` in the project folder.
2. Summarize for the user in a few lines:
   - the files per role (reference, simulation), their time axis or key, rate, duration and columns
   - which cases are paired and which are not
   - the metric skills and whether each one is applicable to this data (and what is missing if not)
3. End with the question which metric skill to run. Do not start one on your own.

Do not read `validation/` and do not run its scripts (it holds the ground truth of the validation
case). After the report is written you may tell the user they can check the run with
`python validation/check_run.py runs/<run>`.

## Layout

Package files (inside the installed package, or the repository folders in a clone):

- `schemas/qsq_schema.json`: copy of the QSQ schema (ASAM MR !48)
- `skills/qsq/`: this skill
- `skills/<metric skill>/`: one folder per metric: `SKILL.md` (metric skill), `contract.json`
  (inputs, preconditions, parameters, outputs, and the `presentation` of what the user sees),
  `calculator.py` (metric implementation)
- `qsq_agent/`: shared tools used by every metric skill: toolbox (inspect, plan, check, prepare),
  approval gates, views, audit log, report, CLI
- `skills/qsq-report/`: final skill, one QSQ report over all approved metric runs

In the project folder:

- `input/<case>/reference/`, `input/<case>/simulation/` (or any other folders the user names): one CSV per case and role, paired by file name
- `runs/<run>/`: everything of one metric run: plan, quality findings, prepared data, operations,
  QSQ file `<run>.qsq.json`, approvals, results, views, `audit.jsonl`
- `reports/<name>/`: one QSQ file over all runs (`<name>.qsq.json`), `qsq_report.pdf`, `audit.jsonl`

| Metric skill (= folder in `skills/`) | Use for |
|---|---|
| `qsq-accel-error` | longitudinal acceleration time series: RMSE, bias, max abs error |
| `qsq-iso18571` | time series rated with ISO/TS 18571 (aligns on a simulation command log; without one, on the pedals of both roles) |
| `qsq-rmse` | point lists (e.g. lidar x, y, z), rows paired by a key column: RMSE |

## Workflow of every metric skill

All tools are subcommands of `python -m qsq_agent.cli`, run from the project folder. Every
call is logged to `runs/<run>/audit.jsonl`. Use a new run folder per comparison, e.g.
`runs/<date>_<metric>`.

Who answered and who approved is recorded from `$QSQ_USER`, else the OS login name. Do not pass
`--by` or `--approver` yourself unless the user tells you a name to use; never write a placeholder
such as "user".

1. **Inspect**: `inspect --run <run> --metric <metric skill> --reference <dir> --simulation <dir>`
2. **Plan**: `plan --run <run>`: baseline for pairing, time axis, signal mapping, units,
   alignment, grid, plus open questions. You may refine `plan.json` when the inspection justifies
   it; set `decided_by` to `agent` and write the reason into the decision's `rationale`. A plan
   value that has an open question is provisional: it is the toolbox's recommendation (the
   question's `default`) until the user answers.
3. **Quality check**: `check --run <run>`
   - `question`: ask the user **all** open questions in one message, with the options and your
     recommendation. Record each answer with `answer --run <run> --id <id> --value <v>` and run
     `check` again.
   - `error`: stop, explain in plain words which data would fix it.
   - `warn`, `deviation`: tell the user briefly; they are shown again at gate 1.
4. **Prepare and write the QSQ file**: `prepare --run <run> --name "<name>"`. Propose a short
   name for the QSQ file (`metadata.name`); the user confirms it at gate 1. The command writes
   `runs/<run>/<run>.qsq.json` without result and validates it against the schema. If it
   reports schema errors, stop: fix the cause (plan, name) and run `prepare` again. Never show
   an invalid QSQ file at a gate. Only if the user names an acceptance criterion, record it with
   `answer --run <run> --id acceptance:<metric UCN> --value "<operator> <threshold> [absolute]"`
   before `prepare`; never propose a threshold yourself.
5. **Gate 1**: run `present --run <run> --view gate_preparation` and show the user the content
   of `runs/<run>/views/gate_preparation.md` **as it is** (tables and figures; the contract defines
   them), then ask its question. Only if the user answers with approve / yes / ok, run
   `gate --run <run> --gate preparation --yes`. Any other answer: go back
   to step 2 with the user's change.
6. **Calculate**: `run --run <run>` (deterministic; refuses without gate 1). The metric
   implementation writes the per-case details (`results.json`, for gate 2 and the PDF). Then the
   **QSQ runner** (Jens Ziehn, package `qsqrunner`) computes the result of the QSQ file from the
   file written at gate 1, the result goes into the QSQ file, and the runner checks the finished
   file (data hashes, result, acceptance). If the runner fails or disagrees with the details, the
   command stops: tell the user and do not continue to gate 2.
7. **Results (gate 2)**: run `present --run <run> --view results` and show the user
   `runs/<run>/views/results.md` as it is. If the user approves, run
   `gate --run <run> --gate report --yes`. The metric skill ends here. Tell the user they can
   run another metric skill on the same data, or invoke `qsq-report` to write one report over all
   approved runs. Do not write a report or a summary yourself.

**Figures at the gates:** copy the tables into the chat and give the path of every figure (or
point the user to `runs/<run>/views/<view>.md` in a Markdown preview). If you cannot view images,
say so and do not describe what a figure shows.

## Must not

- Compute, round or restate metric values differently from what the calculator wrote.
- Edit files in `prepared/`, `results.json`, `approvals.json` or the QSQ file by hand.
- Skip a gate or approve on behalf of the user (`--yes` only after the user approved in chat).
- Change calculator parameters away from the contract defaults unless the user asks; any change
  must be visible in `plan.json`.
- Read `validation/` or run its scripts.

## Adding a metric

Create `skills/qsq-<new>/` (folder name = `name` in its `SKILL.md`) with `contract.json`
(skeleton in `skills/_template/`, complete example `skills/qsq-accel-error/`),
`calculator.py` exposing the function named in `execution.python_function`, a `qsq` block that
maps the results to QSQ metrics (UCN, implementation UCN), and a `SKILL.md` (metric skill). Add a row to the table above.
