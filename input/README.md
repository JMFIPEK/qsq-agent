# Case studies

One folder per case study, each with `reference/` (reference output), `simulation/` (simulation output)
and `sources.json`.

- `vd-ioniq5/`: two real Hyundai Ioniq 5 drives (comma.ai, MIT). The simulation output is the same
  drives, manipulated on purpose by `validation/make_case.py` (offset, 50 Hz, other units and column names).
- `lidar-iosb/`: lidar points from Jens Ziehn's qsq-runner example. Same points in both roles, but
  the simulated file has another name and its rows are in a different order. The data belongs to
  Fraunhofer IOSB and is not part of this repository. To run the case, copy the files from the
  qsq-runner repository (`reference/` and `simulation/`) into `lidar-iosb/reference/` and
  `lidar-iosb/simulation/`.
