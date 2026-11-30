# QSQ agent

Proof of concept for the agentic workflow of ASAM QSQ (described in ASAM MR !50). The agent prepares
reference output and simulation output, writes the QSQ file and lets deterministic metric
implementations compute the values. The user approves the prepared data and the results.
Work in progress, details will change.

## Workflow

```mermaid
flowchart TD
    raw["Raw data<br/>reference output + simulation output"] --> ov["overview, inspect<br/>columns, units, time base"]
    ov --> plan["plan<br/>mapping, overlap, offset, resampling"]
    plan -->|open questions| user1(["User answers"])
    user1 --> plan
    plan --> check["check<br/>data quality"]
    check --> prep["prepare<br/>prepared data + operations log"]
    prep --> q1["QSQ file without result<br/>validated against !48 schema"]
    q1 --> g1{"Gate 1<br/>user approves prepared data"}
    g1 -->|approved| run["run<br/>deterministic metric implementation"]
    run --> q2["QSQ file with result<br/>validated against !48 schema"]
    q2 --> g2{"Gate 2<br/>user approves results"}
    g2 -->|approved| rep["report<br/>one QSQ file over all runs + PDF"]

    log[("audit.jsonl<br/>every step, who and when")]
    prep -.-> log
    g1 -.-> log
    run -.-> log
    g2 -.-> log
```

The agent (LLM) only leads the user and calls the tools. Preparation and calculation are
deterministic Python in `qsq_core/` and `skills/<metric>/calculator.py`. Jens Ziehn's QSQ runner
is not called yet: it still reads the old file format. Target picture: the agent writes the
QSQ file, the runner computes.

## Setup

```
python setup_agent.py      # installs requirements.txt, links the skills for the agent harness
```

Then start the agent harness in this folder and invoke the skill `qsq`.

## Layout

- `skills/`: main skill `qsq`, one skill per metric (`qsq-accel-error`, `qsq-iso18571`, `qsq-rmse`), `qsq-report`
- `qsq_core/`: shared tools (inspect, plan, check, prepare, gates, QSQ file, report)
- `schemas/qsq_schema.json`: copy of the QSQ schema (ASAM MR !48); every QSQ file is validated against it
- `input/`: two case studies, `vd-ioniq5` (vehicle dynamics) and `lidar-iosb` (lidar points from Jens Ziehn's runner example)
- `validation/`: regression test with a known answer (`python validation/run_scripted.py`)
- `GLOSSARY.md`: terms, following the QSQ working group
- `docs/agent-eval/`: agent tests with transcripts (2026-11-30: Haiku, Sonnet, Opus)

## Related

- ASAM QSQ concept: https://code.asam.net/simulation/quantifyingsimulationquality/asam-qsq-concept (!48 schema, !50 workflow)
- QSQ runner (Jens Ziehn): https://github.com/jrziehn/qsq-runner
