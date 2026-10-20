# Roadmap

Next steps for the agentic wrapper (issue #46). Start with one concrete use case and keep it
simple.

**Domains:** LiDAR and vehicle dynamics first, then camera and radar.

| Phase | Goal | Where | State |
|---|---|---|---|
| 0. Validation case | Known-answer case to show the agent prepares data correctly | `input/`, `validation/` | done for vehicle dynamics (simple error metric) |
| 1. Common format | Data from different sources (real, simulated) in one common file format | to be discussed (#45) | open |
| 2. Alignment | Time-series alignment and resampling, logged and approved (gate 1) | `qsq_core/toolbox.py` | input-command and command-log matching |
| 3. Runner interfaces | Align prepared data and contracts with the QSQ Runner (#24) | `.agents/skills/<metric skill>/contract.json` | open |
| 4. Metric descriptions | Description per metric, reference implementation in a separate MR | `.agents/skills/_template/` | first one: `.agents/skills/qsq-accel-error/DESCRIPTION.md` |

Possible next extensions of the validation case: a drive in a second, different file layout
(e.g. another logger), a manipulation without a unit suffix (the agent has to ask), data that must
be rejected (gaps, too low rate), and a LiDAR counterpart once data is available.
