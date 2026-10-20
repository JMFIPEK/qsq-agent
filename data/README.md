# Data used in this example

This describes only how the worked example stores its data. It is **not** a proposal for a common
QSQ data format; that is still open for discussion in the group (see #45).

- `raw/reference/<case>.csv`: real-world data (comma.ai commaCarSegments, MIT), original column
  names, 100 Hz. These are the originals the validation case is built from.
- `raw/simulation/`: simulation runs of the ISO 18571 example, not included (see
  `raw/simulation/README.md`)
- `raw/sources.json`: short description of the sources of the ISO 18571 example
- `make_validation_case.py`: writes `../input/reference/`, `../input/simulation/` (the same drives,
  manipulated on purpose) and `../validation/expected.json` (the ground truth)
- `runs/<run>/prepared/`: what the calculator reads, written by the agent (`manifest.json`,
  `operations.json` and one CSV per case and role on a common time grid)

## Questions for the discussion

- What should a common format fix, and what can stay source-specific?
- Units: mandatory metadata per column, or inferred by the agent (works only with naming conventions)?
- Time series vs. point clouds: what works for both?
- Which metadata per source is needed (sensor setup, frames, units, sample rate)?
