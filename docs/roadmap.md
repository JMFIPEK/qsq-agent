# Roadmap

Next steps for the agentic wrapper (issue #46). Start with one concrete use case and keep it
simple.

**Domains:** LiDAR and vehicle dynamics first, then camera and radar.

| Phase | Goal | Where |
|---|---|---|
| 1. Common format | Data from different sources (real, simulated) in one common file format | `data/README.md` (draft) |
| 2. Alignment | Time-series alignment and resampling, logged and approved (gate 1) | `qsq_core/toolbox.py` |
| 3. Runner interfaces | Align prepared data and contracts with the QSQ Runner (#24) | `metrics/<metric>/contract.json` |
| 4. Metric descriptions | Description per metric, reference implementation in a separate MR | `metrics/_template/` |
