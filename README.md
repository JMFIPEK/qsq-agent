# QSQ agent

Proof of concept for the agentic workflow of ASAM QSQ (described in ASAM MR !50). The agent prepares
reference output and simulation output, writes the QSQ file and lets deterministic metric
implementations compute the values. The user approves the prepared data and the results.
Work in progress, details will change.

> **Agent test:** the same task was run with five models as the agent (Claude Haiku, Sonnet, Opus
> and the KIT-hosted open-weight models DeepSeek V4 Flash and GLM-5.3) against a case study with
> known ground truth (all five 28/28 correct, identical results, gates kept).
> Setup, results, behaviour per step and transcripts:
> [`docs/agent-eval/2026-11-30`](docs/agent-eval/2026-11-30/README.md).

## Workflow

```mermaid
flowchart LR
    raw[("Reference output<br/>+ simulation output")] --> prep["<b>1 Prepare</b><br/>overview, plan, check<br/>mapping, offset, resampling"]
    prep <-.->|open questions| user(["User"])
    prep -->|QSQ file<br/>without result| g1{"Gate 1<br/>approve data"}
    g1 --> run["<b>2 Compute</b><br/>deterministic<br/>metric implementation"]
    run -->|QSQ file<br/>with result| g2{"Gate 2<br/>approve results"}
    g2 --> rep["<b>3 Report</b><br/>QSQ file over<br/>all runs + PDF"]
```

Every step (tool, agent or user, with time) is logged in `audit.jsonl`, every data operation in
`operations.json`. All QSQ files are validated against the !48 schema.

The agent (LLM) only leads the user and calls the tools. Preparation and calculation are
deterministic Python in `qsq_core/` and `skills/<metric>/calculator.py`. Jens Ziehn's QSQ runner
is not called by the agent yet. Since its update of 2026-12-06 it reads the files written here
(tested by hand, folder hashes match), but it still needs a reported result in the file and
cannot compute a file without one. Target picture: the agent writes the QSQ file, the runner
computes.

## Setup

```
python setup_agent.py      # installs requirements.txt, links the skills for the agent harness
```

Then start the agent harness in this folder and invoke the skill `qsq`.

## Layout

- `skills/`: main skill `qsq`, one skill per metric (`qsq-accel-error`, `qsq-iso18571`, `qsq-rmse`), `qsq-report`
- `qsq_core/`: shared tools (inspect, plan, check, prepare, gates, QSQ file, report)
- `schemas/qsq_schema.json`: copy of the QSQ schema (ASAM MR !48); every QSQ file is validated against it
- `input/`: two case studies, `vd-ioniq5` (vehicle dynamics) and `lidar-iosb` (lidar points from Jens Ziehn's runner example, data not included, see `input/README.md`)
- `validation/`: regression test with a known answer (`python validation/run_scripted.py`)
- `GLOSSARY.md`: terms, following the QSQ working group
- `docs/agent-eval/`: agent tests with transcripts and artifacts, see [2026-11-30: Haiku, Sonnet, Opus, DeepSeek V4 Flash, GLM-5.3](docs/agent-eval/2026-11-30/README.md)

## Related

- ASAM QSQ concept: https://code.asam.net/simulation/quantifyingsimulationquality/asam-qsq-concept (!48 schema, !50 workflow)
- QSQ runner (Jens Ziehn): https://github.com/jrziehn/qsq-runner
