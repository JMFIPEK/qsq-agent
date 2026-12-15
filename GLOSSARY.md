# QSQ agent

Agent that prepares reference and simulation output for a comparison and writes the QSQ file. Terms follow the ASAM QSQ working group (terms and definitions chapter, schema in ASAM MR !48).

## Language

**Reference output**:
Data the simulation output is compared with: a measurement with the reference system or the simulation output of another simulation tool.
_Avoid_: measurement (as a role), ground truth, REFERENCE, IMeasurement

**Simulation output**:
Data produced by the simulation model whose quality is quantified.
_Avoid_: simulation data, SIMULATION, ISimulation

**Reference system**:
The system the simulation model represents, a real system or another simulation tool.
_Avoid_: device under test, system under test, real system

**Metric**:
Mathematical function that quantifies the difference between simulation output and reference output, identified by a UCN.
_Avoid_: KPI, quantifier

**Metric implementation**:
Concrete code that computes a metric for a given data format, identified by its own UCN.
_Avoid_: calculator, metric provider

**Acceptance criterion**:
Condition on a metric value, for example a threshold, that decides whether the simulation is accurate enough. Set by the user, never by the agent.
_Avoid_: pass/fail rule

**QSQ file**:
The `.qsq.json` file that states what is compared with which metrics, valid against the QSQ schema.
_Avoid_: QSQ report (for this file), QsqComparison

**Preparation**:
Everything the agent does to the data before the QSQ file is written (pairing, units, alignment). Logged by the agent, not part of the QSQ file.
_Avoid_: preprocessing (for this)

**Preprocessing**:
The processing step named in the QSQ file that the QSQ runner applies before the metric implementation. `NOOP` means the data at `path` already fits the metric implementation.
_Avoid_: preparation, data cleaning

**QSQ runner**:
Software that reads a QSQ file and computes the metrics deterministically. Here: Jens Ziehn's `qsqrunner` (PyPI); the agent registers its metric implementations with it and lets it compute and verify every QSQ file.
_Avoid_: calculator

**Case study**:
One set of reference output and simulation output that the agent is demonstrated on.
_Avoid_: validation case (reserved for the regression test with a known answer)
