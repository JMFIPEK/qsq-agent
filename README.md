# QSQ agent MVP: skill-based wrapper around deterministic metric calculators

Worked example for the agentic / skill-based wrapper proposed in issue #46. Next steps: see
[docs/roadmap.md](docs/roadmap.md).
Layout: an **entry skill**, **one folder per metric** (skill + contract + calculator) and a
**shared core**. Scope of the MVP on purpose: **one metric** (ISO/TS 18571 objective rating),
**one signal family** (longitudinal vehicle dynamics), **one comparison** (real vehicle vs
simulation).

![Architecture](figures/qsq_agent_mvp_architecture.png)

## Idea in one paragraph

The agent guides every step, but it never computes a metric value. Calculators are deterministic
scripts: they read prepared files and return a number. Everything before them (which columns,
which time axis, how to align, how to resample) involves judgment calls. The agent does this part
with a small toolbox, **asks the user** when something is
ambiguous or the data is not good enough, **logs every call**, and stops at a **human approval
gate** before the calculator runs. A second gate sits before the report. Determinism is claimed
only for the calculation (same prepared data + parameters give the same result hash), not for the
preparation, which is made traceable instead.

## What is in here

```
Development/qsq-agent/
├ SKILL.md                    entry skill: what exists, routing, shared workflow
├ metrics/
│  ├ iso18571/
│  │  ├ SKILL.md              metric skill: domain rules, typical questions
│  │  ├ contract.json         contract: signals, preconditions, parameters, outputs
│  │  └ calculator.py         deterministic calculator (TU Graz implementation)
│  └ _template/               DESCRIPTION.md + contract skeleton for a new metric
├ qsq_core/                   shared by all metrics
│  ├ toolbox.py               inspect, plan, quality check, alignment, prepare
│  ├ gates.py                 human approval gates, bound to data hashes
│  ├ metrics.py               metric registry, loads calculators via their contract
│  ├ report.py                QSQ report (JSON, Markdown, figure)
│  ├ audit.py                 audit.jsonl
│  └ cli.py                   one command per tool
├ data/                       README.md (data of this example), raw/reference, raw/sources.json
│                             (simulation data not included, see raw/simulation/README.md)
├ runs/2026-10-14_comma_vs_sim/   example run, all artifacts except the prepared data
├ docs/roadmap.md             next phases and domains
├ demo.py                     whole flow in one go, plus a degraded-data example
└ figures/
```

| Part | Role in issue #46 |
|---|---|
| Entry `SKILL.md` | Entry point for any harness: lists the metrics (`qsq_core.cli metrics`), routes to the metric skill, defines the shared workflow, gates and what the agent must not do. |
| `metrics/<metric>/` | **One self-contained unit per metric**, owned by its subgroup: the **contract** (machine-readable inputs, preconditions, parameters with defaults and ranges, outputs, rating classes, status codes, invocation, alignment candidates), the **metric skill** (domain rules) and the **calculator**. |
| `qsq_core/` | **Shared core**, written once: toolbox, gates, registry, report, audit log, CLI. It contains no metric- or dataset-specific names; those live in the contract and in `data/raw/sources.json`. |

**Adding a metric:** write the description first (`metrics/_template/DESCRIPTION.md`), then create `metrics/<new>/` with `contract.json` (skeleton in `metrics/_template/contract.template.json`),
`calculator.py` exposing the function named in `execution.python_function`, and a `SKILL.md`;
add a row to the table in the entry skill. The core picks it up automatically.

## Data

- **Reference:** comma.ai [commaCarSegments](https://huggingface.co/datasets/commaai/commaCarSegments)
  (MIT), real Hyundai Ioniq 5 customer drives, raw CAN decoded with opendbc, 4 urban snippets
  from standstill, 100 Hz.
- **Simulation:** Ioniq 5 vehicle model replaying the recorded pedal and steering trace
  (closed-loop pedal replay), own CSV layout, plus the log of the commands sent.

The two sides differ the way real data usually does: different column names (`t_s` vs
`sim_time_s`, `a_real` vs `local_acceleration.x`), three candidate acceleration columns on the
reference side, and a simulation log that starts about 0.72 s before the first command.

## Metric

ISO/TS 18571:2024 objective rating, implementation
[openvt.eu/validation-metrics/ISO18571](https://openvt.eu/validation-metrics/ISO18571)
(PyPI `objective-rating-metrics==1.3`, MIT, Vehicle Safety Institute TU Graz). The contract pins
the module's sha256; the calculator checks it before running.

R = 0.4 Z (corridor) + 0.2 E_P (phase) + 0.2 E_M (magnitude, DTW) + 0.2 E_S (slope).
Classes: excellent > 0.94, good > 0.80, fair > 0.58, poor.

**Domain deviation, made explicit:** the library expects 10 kHz crash signals of equal length.
The agent resamples both sides to a common 100 Hz grid instead (shift window and DTW window are
relative to signal length and the slope error is a ratio, so the rating is defined; upsampling to
10 kHz adds no information and makes the DTW step intractable for 30 to 40 s signals). This is
shown as a `deviation` at gate 1 and written into the report.

## Example result

| Signal | mean R | class | range | n |
|---|---|---|---|---|
| longitudinal acceleration (primary) | 0.71 | fair | 0.60 to 0.76 | 4 |
| speed | 0.50 | poor | 0.44 to 0.58 | 4 |

![Results](figures/example_results_iso18571.png)

Phase scores for acceleration are 0.95 to 1.00 (residual shifts 0.01 to 0.29 s after input-side
alignment), magnitude is the weak part (peak accelerations from standstill are lower in the
simulation). The interpretation notes at gate 2 flag two ISO 18571 pitfalls on speed: a phase
score of 0.00 caused by a 7.5 s cross-correlation shift on a slowly varying signal, and low
corridor scores with good slope scores, which points to accumulated drift.

## Run it

**Note:** the simulation data of the example is not part of this repository yet
(see `data/raw/simulation/README.md`), so `demo.py` needs your own simulation runs there. The
results of the original run are in `runs/2026-10-14_comma_vs_sim/`.

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt
.venv/Scripts/python demo.py
```

Step by step, as an agent (any harness with a shell, pointed at the entry `SKILL.md`) or a human does it:

```bash
.venv/Scripts/python -m qsq_core.cli metrics
.venv/Scripts/python -m qsq_core.cli inspect --run runs/my_run --metric iso18571 --real data/raw/reference --sim data/raw/simulation
.venv/Scripts/python -m qsq_core.cli plan    --run runs/my_run
.venv/Scripts/python -m qsq_core.cli check   --run runs/my_run      # questions / errors / warnings
.venv/Scripts/python -m qsq_core.cli answer  --run runs/my_run --id map_accel_long_mps2_REAL --value a_real
.venv/Scripts/python -m qsq_core.cli prepare --run runs/my_run
.venv/Scripts/python -m qsq_core.cli gate    --run runs/my_run --gate preparation --approver "Your Name"
.venv/Scripts/python -m qsq_core.cli run     --run runs/my_run
.venv/Scripts/python -m qsq_core.cli gate    --run runs/my_run --gate report --approver "Your Name"
.venv/Scripts/python -m qsq_core.cli report  --run runs/my_run
```

The degraded example (`data/make_degraded_example.py`: reference at 10 Hz with a 2 s gap, no
command log) is blocked at the quality check with three concrete messages instead of producing a
meaningless number.

## Mapping to the open questions of issue #46

1. *Who prepares the data?* Here: the agent, as a logged, non-deterministic step with a gate.
   The calculator only checks preconditions (same grid, finite, minimum length) and fails with a
   status code otherwise.
2. *Is `DataType` enough?* No. The agent needed signal names, units, minimum sample rates and
   candidate column names per role, which the contract adds on top of `SEQUENCE_1D`.
3. *Mandatory vs optional:* in this example only `grid_step_s` is mandatory, all ISO parameters
   have contract defaults.
4. *Per domain:* this covers vehicle dynamics only; camera, lidar and radar add their own
   `metrics/<metric>/` folders with the same contract skeleton.
5. *Invocation:* the contract names the calculator function; the core loads it from the metric
   folder, the CLI wraps it.

## Limits of the MVP

- Rule-based plan proposal; an LLM agent refines it through the skill, there is no built-in LLM call.
- One metric, one simulation run per case (no repeatability statement), four cases.
- The results figure in the core is tailored to rating-type metrics (overall R plus sub-scores
  named in the contract); other metric types may need their own figure.
- The QSQ report schema is a sketch following the concept's class names, not the agreed format.
