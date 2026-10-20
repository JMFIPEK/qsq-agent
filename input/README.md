# Input data

Two folders, one CSV per case and role, paired by file name:

- `reference/`: reference data. Here two real drives from comma.ai commaCarSegments (MIT, real
  Hyundai Ioniq 5, CAN decoded, 100 Hz), unchanged.
- `simulation/`: data to be compared. Here the validation case: the same drives, manipulated on
  purpose by `../validation/make_case.py`.
- `sources.json`: short description of both sources, used in the QSQ report.

To compare your own data, put it into these folders (or pass other folders to the skills). This
describes only how the example stores its data. It is **not** a proposal for a common QSQ data
format; that is open for discussion in the group (see #45).

## Questions for the discussion

- What should a common format fix, and what can stay source-specific?
- Units: mandatory metadata per column, or inferred by the agent (works only with naming conventions)?
- Time series vs. point clouds: what works for both?
- Which metadata per source is needed (sensor setup, frames, units, sample rate)?
