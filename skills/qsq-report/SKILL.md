---
name: qsq-report
description: Final skill of an ASAM QSQ comparison. Collects the metric runs whose results the user approved and writes one QSQ report (PDF for people, JSON machine-readable) that summarizes all calculated metrics. Invoked by the user after one or more metric skills (e.g. qsq-accel-error, qsq-iso18571).
---

# QSQ report

Writes **one** report over all metric runs the user includes. It computes nothing and changes no
run; it only collects what the calculators wrote and the user approved.
Run every command from `Development/qsq-agent/`.

## Steps

1. `python -m qsq_core.cli runs` lists every run folder with its metric, input folders, number
   of cases and whether its results are approved (gate 2 of the metric skill).
2. Propose to the user which runs to include: by default the latest run with approved results of
   each metric on the same input folders. Mention runs that are calculated but not approved, and
   runs on other input data. Ask the user to confirm or change the selection. Do not include a
   run whose results are not approved; tell the user to finish its metric skill first.
3. `python -m qsq_core.cli report --runs <run> [<run> ...] --out reports/<date>_qsq_report`
   (refuses if a run's approval does not match its current results). Pass on any warning it
   prints, e.g. runs on different reference files or the same metric twice.
4. Hand over `reports/<name>/qsq_report.pdf` (for people: an overview table of all metrics, then
   per run its result and preparation views, decisions, approvals and hashes) and
   `reports/<name>/qsq_report.json` (machine-readable, one `QsqComparison` per run). Do not write
   your own summary and do not restate the values; the overview table in the PDF is the summary.

After the report is written you may tell the user they can check a run of the validation case
with `python validation/check_run.py runs/<run>`.

## Must not

- Include runs without approved results, or approve a gate on the user's behalf.
- Compute, round, compare or rank metric values yourself, or add a pass/fail verdict.
- Edit anything in `runs/` or the report files by hand.
