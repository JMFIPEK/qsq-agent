# Data used in this example

This describes only how the worked example stores its data. It is **not** a proposal for a common
QSQ data format; that is still open for discussion in the group (see #45).

- `raw/reference/<case>.csv`: real-world data (comma.ai commaCarSegments, MIT), original column names
- `raw/simulation/`: simulation runs, not included (see `raw/simulation/README.md`)
- `raw/sources.json`: short description of each source
- `runs/<run>/prepared/`: what the calculator reads, written by the agent (`manifest.json` plus one
  CSV per case and role on a common time grid)

## Questions for the discussion

- What should a common format fix, and what can stay source-specific?
- Time series vs. point clouds: what works for both?
- Which metadata per source is needed (sensor setup, frames, units, sample rate)?
