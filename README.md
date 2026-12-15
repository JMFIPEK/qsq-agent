# QSQ agent

Proof of concept for the agentic workflow of the [ASAM QSQ Concept Paper](https://www.asam.net/project-detail/p-2025-04-asam-qsq-quantifying-simulation-quality/). The agent
prepares reference output and simulation output, writes the QSQ file and lets the QSQ runner compute
the values with deterministic metric implementations. The user approves the prepared data and the results.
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
    g1 --> run["<b>2 Compute</b><br/>QSQ runner with<br/>deterministic<br/>metric implementations"]
    run -->|QSQ file<br/>with result| g2{"Gate 2<br/>approve results"}
    g2 --> rep["<b>3 Report</b><br/>QSQ file over<br/>all runs + PDF"]
```

Every step (tool, agent or user, with time) is logged in `audit.jsonl`, every data operation in
`operations.json`. All QSQ files are validated against the JSON schema of the concept paper.

The agent (LLM) only leads the user and calls the tools. Preparation is deterministic Python in
`qsq_agent/`. The result of every QSQ file is computed by Jens Ziehn's QSQ runner
([`qsqrunner`](https://pypi.org/project/qsqrunner/)): the agent writes the QSQ file without
result at gate 1, the runner computes it (`prepare` mode) with the metric implementations in
`skills/<metric>/calculator.py`, which are registered with the runner through its
`IMetricImplementation` interface (`qsq_agent/runner_bridge.py`), and then verifies the finished
file (data hashes, result, acceptance). The per-case details for gate 2 and the PDF come from
the same implementations and must agree with the runner. Per-file values are combined with
`aggregation: mean`.

## Setup

```
pip install qsq-agent      # also installs the QSQ runner (qsqrunner) and the other dependencies
cd my_project
qsq-agent setup            # links the skills into .claude/, .agents/, .opencode/, .hermes/ of this folder
```

Then start the agent harness in the project folder and invoke the skill `qsq`. Runs and reports
are written to `runs/` and `reports/` there. For development, clone the repository and use
`pip install -e .` followed by `qsq-agent setup` in the clone.

Since the metric implementations are registered as entry point `qsqrunner.implementations`, a
QSQ runner that loads entry points can check QSQ files written by the agent without the agent
([qsq-runner#3](https://github.com/jrziehn/qsq-runner/issues/3)).

## Layout

- `skills/`: main skill `qsq`, one skill per metric (`qsq-accel-error`, `qsq-iso18571`, `qsq-rmse`), `qsq-report`
- `qsq_agent/`: the Python package (inspect, plan, check, prepare, gates, QSQ file, report, runner bridge, `qsq-agent` command)
- `schemas/qsq_schema.json`: copy of the JSON schema of the concept paper; every QSQ file is validated against it
- `input/`: two case studies, `vd-ioniq5` (vehicle dynamics) and `lidar-iosb` (lidar points from Jens Ziehn's runner example, data not included, see `input/README.md`)
- `validation/`: regression test with a known answer (`python validation/run_scripted.py`, in a clone)
- `.github/workflows/publish.yml`: publishes to PyPI on a GitHub release (TestPyPI when run by hand)
- `GLOSSARY.md`: terms, following the QSQ working group
- `docs/agent-eval/`: agent tests with transcripts and artifacts, see [2026-11-30: Haiku, Sonnet, Opus, DeepSeek V4 Flash, GLM-5.3](docs/agent-eval/2026-11-30/README.md)

## Related

- ASAM QSQ Concept Paper: https://www.asam.net/project-detail/p-2025-04-asam-qsq-quantifying-simulation-quality/
- QSQ runner (Jens Ziehn): https://github.com/jrziehn/qsq-runner
