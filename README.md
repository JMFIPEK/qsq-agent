# QSQ agent MVP: skill-based wrapper around deterministic metric calculators

Worked example for the agentic / skill-based wrapper proposed in issue #46. Next steps: see
[docs/roadmap.md](docs/roadmap.md).
Layout: all skills in `skills/`: a **main skill** (overview) and **one folder per metric**
(metric skill + contract + calculator), plus a **shared core**. Two metrics so far: a simple **acceleration error** (RMSE,
bias, max abs error) and the **ISO/TS 18571** objective rating, both on longitudinal vehicle
dynamics.

![Architecture](figures/qsq_agent_mvp_architecture.png)

## Idea in one paragraph

The agent guides every step, but it never computes a metric value. Calculators are deterministic
scripts: they read prepared files and return numbers. Everything before them (which columns,
which units, which time axis, how to align, how to resample) involves judgment calls. The agent
does this part with a small toolbox, **asks the user** when something is ambiguous or the data is
not good enough, **logs every operation**, and stops at a **human approval gate** before the
calculator runs. What the user sees at that gate and with the results is **defined in the metric
contract**, not chosen by the agent. Determinism is claimed only for the calculation (same
prepared data + parameters give the same result hash), not for the preparation, which is made
traceable instead.

## Flow

1. **Data**: two input folders, `input/reference/` and `input/simulation/`, one CSV per case and
   role, paired by file name.
2. **Main skill `qsq`** (read only): overview of the data (files, time axis, rate, columns,
   pairing) and of the metric skills, including whether each one is applicable to this data.
3. **Metric skill**, invoked by the user (e.g. `qsq-accel-error`): steps 1 to 4 (inspect, plan,
   quality check, prepare), asking or warning the user where needed.
4. **Gate 1**: the user sees the prepared data and **all operations** applied to it (signal
   mapping, unit conversions, time shift, resampling, cropping; each with reason and who decided
   it). Only "approve" lets the calculator run.
5. **Results (gate 2)**: tables, figure and interpretation notes as defined in the contract; on
   approval the QSQ report is written.

## What is in here

```
Development/qsq-agent/
├ skills/                     single source of all skills
│  ├ qsq/                     main skill: overview, shared workflow of the metric skills, must-nots
│  ├ qsq-accel-error/         simple error metric: SKILL.md, DESCRIPTION.md, contract.json, calculator.py
│  ├ qsq-iso18571/            ISO/TS 18571 rating: SKILL.md, contract.json, calculator.py
│  └ _template/               DESCRIPTION.md + contract skeleton for a new metric (no SKILL.md, not a skill)
├ .opencode/commands/         /qsq, /qsq-accel-error, /qsq-iso18571 for opencode
├ setup_skills.py             links .agents, .claude, .opencode and .hermes skill folders to skills/
├ input/                      reference/ and simulation/ (validation case), sources.json
├ qsq_core/                   shared by all metrics
│  ├ toolbox.py               inspect, plan, quality check, units, alignment, prepare (+ operations log)
│  ├ units.py                 unit families and unit inference
│  ├ present.py               views for gate 1 and results, driven by the contract's presentation block
│  ├ gates.py                 human approval gates, bound to data hashes
│  ├ metrics.py               metric registry, loads calculators via their contract
│  ├ report.py                QSQ report (JSON, Markdown)
│  ├ audit.py                 audit.jsonl
│  └ cli.py                   one command per tool
├ validation/                 ground truth of the validation case + check_run.py (the agent must not read it)
├ data/                       raw/reference (original comma.ai drives), make_validation_case.py
├ runs/2026-10-14_comma_vs_sim/   ISO 18571 example run from the kickoff, all artifacts except prepared data
├ docs/roadmap.md
├ demo.py                     validation case end to end, plus the check against the ground truth
└ figures/
```

| Part | Role in issue #46 |
|---|---|
| `skills/qsq/` (main skill) | Entry point for any harness: overview of data and metric skills, the shared workflow, gates and what the agent must not do. |
| `skills/<metric skill>/` | **One self-contained unit per metric**, owned by its subgroup: the **contract** (signals with units, plausible ranges and candidate columns, alignment method, preconditions, parameters, outputs, **presentation**), the **metric skill** (domain rules, typical questions) and the **calculator**. |
| `qsq_core/` | **Shared core**, written once. It contains no metric- or dataset-specific names; those live in the contract and in `input/sources.json`. |

## The contract's presentation block

`presentation.gate_preparation` and `presentation.results` list tables and figures. Each table
names a data source (`operations`, `signal_mapping`, `findings`, `decisions`, `results.rows`,
`results.summary`), the columns and an optional filter. Each figure names a kind the core can draw
(`overlay`, `error_over_time`, `rating_subscores`) and its signals. The results view also carries
fixed interpretation rules, and both views carry the question the agent asks. `present` writes
`runs/<run>/views/<view>.md` plus PNGs; the agent shows them as they are.

## Validation case: is the agent doing it right?

Built by `data/make_validation_case.py` from two real comma.ai drives (commaCarSegments, MIT, real
Hyundai Ioniq 5, 100 Hz):

- `input/reference/`: the two drives, unchanged.
- `input/simulation/`: **the same drives, manipulated on purpose**: log starts 0.86 s / 0.40 s
  earlier, resampled to 50 Hz, time in ms with a logger base offset, acceleration in g, pedals in
  %, speed in km/h, columns renamed, and a second acceleration candidate (`a_imu`) kept.
- `validation/expected.json`: every manipulation, the offsets, the expected mapping and units, and
  the error that remains even with a perfect preparation (50 Hz back to 100 Hz).

Because the "simulation" is the reference in disguise, the correct answer is known. After the
workflow, `python validation/check_run.py runs/<run>` checks mapping, units, offsets, that the
reference was not touched, and that RMSE and bias stay at the resampling error. Current state:
**28/28 checks pass**, offsets recovered exactly, RMSE 0.0024 and 0.0035 m/s^2 (pure resampling
error), bias 0.

What the agent has to do on its way there: answer two questions with the user (which column is
the acceleration, on both sides), report four unit conversions and the 50 Hz resampling as
warnings, find the offsets from the pedal commands, and show all 28 operations at gate 1.

## Run it

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt
.venv/Scripts/python demo.py
```

**With an agent harness:** the skills live in `skills/`. Run the setup once after cloning; it
creates the folders the harnesses scan and links them to `skills/` (junction on Windows, symlink
elsewhere; not tracked by git), so there is only one copy to maintain:

```bash
python setup_skills.py
```

| Link | Read by |
|---|---|
| `.agents/skills` | harness-neutral location (e.g. opencode) |
| `.claude/skills` | Claude Code |
| `.opencode/skills` | opencode (lists every skill once, even with several links) |
| `<git root>/.hermes/skills` | Hermes; its project root is the git root, run `hermes skills trust` once |

Start the harness in `Development/qsq-agent/` with the venv active, so its `python` has the
requirements. In opencode, skills are loaded by the agent, not typed as `/` commands;
`.opencode/commands/` adds `/qsq`, `/qsq-accel-error` and `/qsq-iso18571`, which load the matching
skill. Hermes offers every skill as a slash command by itself.

Step by step, as an agent (any harness with a shell, pointed at `skills/qsq/SKILL.md`) or a human does it:

```bash
.venv/Scripts/python -m qsq_core.cli overview
.venv/Scripts/python -m qsq_core.cli inspect --run runs/my_run --metric qsq-accel-error
.venv/Scripts/python -m qsq_core.cli plan    --run runs/my_run
.venv/Scripts/python -m qsq_core.cli check   --run runs/my_run      # questions / errors / warnings
.venv/Scripts/python -m qsq_core.cli answer  --run runs/my_run --id map_accel_long_mps2_SIMULATION --value ax_g
.venv/Scripts/python -m qsq_core.cli prepare --run runs/my_run
.venv/Scripts/python -m qsq_core.cli present --run runs/my_run --view gate_preparation
.venv/Scripts/python -m qsq_core.cli gate    --run runs/my_run --gate preparation --approver "Your Name"
.venv/Scripts/python -m qsq_core.cli run     --run runs/my_run
.venv/Scripts/python -m qsq_core.cli present --run runs/my_run --view results
.venv/Scripts/python -m qsq_core.cli gate    --run runs/my_run --gate report --approver "Your Name"
.venv/Scripts/python -m qsq_core.cli report  --run runs/my_run
.venv/Scripts/python validation/check_run.py runs/my_run
```

## ISO/TS 18571 example (kickoff, 14.10.2026)

ISO/TS 18571:2024 objective rating, implementation
[openvt.eu/validation-metrics/ISO18571](https://openvt.eu/validation-metrics/ISO18571)
(PyPI `objective-rating-metrics==1.3`, MIT, Vehicle Safety Institute TU Graz), 4 urban comma.ai
drives vs an Ioniq 5 vehicle model replaying the recorded pedal and steering trace. Result:
longitudinal acceleration mean R = 0.71 (fair), speed 0.50 (poor); see
`runs/2026-10-14_comma_vs_sim/`. The simulation data is not part of this repository, so the
example cannot be re-run from here. After the restructuring to the current contract schema, a
re-run on the original simulation data gave identical ratings for all 8 case/signal pairs.

This metric aligns with a **command log** next to the simulation (`command_log_match`), because
the closed-loop pedal wrapper changes the pedal values. On the validation case the overview
reports it as not applicable (no command log, simulation columns not among its candidates).

## Mapping to the open questions of issue #46

1. *Who prepares the data?* The agent, as a logged, non-deterministic step with a gate. The
   calculator only checks preconditions (same grid, finite, minimum overlap) and fails with a
   status code otherwise.
2. *Is `DataType` enough?* No. The agent needs signal names, units, plausible ranges, minimum
   sample rates, candidate column names and the alignment method, which the contract adds on top
   of `SEQUENCE_1D`.
3. *Mandatory vs optional:* only `grid_step_s` is mandatory in both contracts.
4. *Per domain:* this covers vehicle dynamics only; other domains add their own
   metric skill folders with the same contract skeleton.
5. *Invocation:* the contract names the calculator function; the core loads it, the CLI wraps it.
6. *What does the user see?* Defined per metric in the contract (`presentation`), so a subgroup
   decides it together with the metric.

## Limits of the MVP

- Rule-based plan proposal; an LLM agent refines it through the skill, there is no built-in LLM call.
- Unit inference relies on the column name suffix (`_g`, `_kph`, `_ms`, `_pct`, ...). Without a
  suffix it falls back to the plausible range, which cannot tell g from m/s^2 for moderate
  accelerations. Units as mandatory metadata are an argument for the common format (#45).
- One simulation run per case (no repeatability statement); the validation case has two cases.
- The QSQ report schema is a sketch following the concept's class names, not the agreed format.
