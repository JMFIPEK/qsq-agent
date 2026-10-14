# Data: common file format (draft for phase 1)

**Status: draft for discussion.** It is derived from what the ISO/TS 18571 example needed and
still has to be checked against LiDAR point clouds.

## Raw data (as delivered by a partner)

```
data/raw/
├ sources.json           one entry per role: dataset reference or simulation description
├ reference/<case>.csv   real-world data, any column names
└ simulation/<case>_runN.csv (+ optional <case>_sent.csv with the commands sent)
```

- Files of the same case share the same case id (file name without `_runN` / `_sent`).
- Column names, units and time bases may differ between partners. The agent maps them to the
  contract signals using `candidate_columns` and asks the user when the mapping is ambiguous.
- `sources.json` describes each source (`DatasetReference` with name, url, license, subset; or
  `Simulation` with model and setup).

## Prepared data (what a calculator reads)

```
runs/<run>/prepared/
├ manifest.json                    grid step, signals, per case: offset, time range, sha256 of raw files
├ reference/<case>.csv             t_s + contract signal names (SI units)
└ simulation/<case>.csv            identical t_s vector
```

## Open points

- Time series vs. point clouds: one file per frame, or one container per case (e.g. for LiDAR)?
- Mandatory metadata per source (sensor setup, coordinate frame, units, sample rate).
- Which existing format proposals in `Development/` (`file_structure_proposal_*.md`) this should
  converge with.
