# QSQ agent

Proof of concept for the agentic workflow of ASAM QSQ (described in ASAM MR !50). The agent prepares
reference output and simulation output, writes the QSQ file and lets deterministic metric
implementations compute the values. The user approves the prepared data and the results.
Work in progress, details will change.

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
