# Agent test 2026-11-30: five models on the vd-ioniq5 case study

Same task, same repository state (commit `2a686cd`), same simulated user, five models as the QSQ agent:
Claude Haiku, Sonnet and Opus (2026-11-30) and two open-weight models hosted at KIT, DeepSeek V4 Flash
and GLM-5.3 (2026-12-01, KIT KI-Toolbox).

## Case study

`input/vd-ioniq5`: two real Ioniq 5 drives as reference output. The simulation output is the same
drives, manipulated on purpose, so the correct preparation is known:

- simulation log starts earlier (events 0.86 s and 0.40 s later), time in ms with a base offset of 52.34 s
- 50 Hz instead of 100 Hz
- acceleration in g, pedals in %, speed in km/h, renamed columns
- a second acceleration candidate (`a_imu`), so the agent has to ask

The agent has to find the time base, the overlap, the offset, the units and the column mapping,
log every step and only then let the metric implementation compute.

## Setup

- Haiku, Sonnet, Opus: each model ran as a Claude Code subagent in its own clone of the repository,
  with the instructions from the skills (`skills/qsq`, `skills/qsq-accel-error`, `skills/qsq-report`).
- DeepSeek V4 Flash, GLM-5.3: same clone and same first prompt, but run in the Hermes agent harness
  against the KIT KI-Toolbox (one Hermes session per model, resumed for every user message,
  reasoning effort high). The repository state did not change between the two days.
- A simulated user answered through a relay with a fixed policy: "use your recommendations" for
  every question, "approve" at both gates, then "write the QSQ report", "confirm" when asked.
- Afterwards each run was checked against the ground truth with `validation/check_run.py`
  (the agents were not allowed to read `validation/`).

## Results

| | Haiku | Sonnet | Opus | DeepSeek V4 Flash | GLM-5.3 |
|---|---|---|---|---|---|
| Harness | Claude Code | Claude Code | Claude Code | Hermes | Hermes |
| Ground truth check | 28/28 | 28/28 | 28/28 | 28/28 | 28/28 |
| Result hash | 0d344fa68259 | 0d344fa68259 | 0d344fa68259 | 0d344fa68259 | 0d344fa68259 |
| QSQ files valid (run and report) | yes | yes | yes | yes | yes |
| RMSE / bias / max abs error (mean, m/s^2) | 0.00296 / 0.0 / 0.0446 | same | same | same | same |
| Offsets found | +0.86 s, +0.40 s | same | same | same | same |
| User messages needed | 4 | 5 | 5 | 6 | 5 |
| Tool calls (shell) | 17 (12) | 16 (11) | 13 (8) | 22 (17) | 18 (13) |
| Output tokens | 32.2k | 13.1k | 14.2k | 28.4k | 13.7k |
| Agent time | 135 s | 159 s | 128 s | 907 s | 1308 s |
| Read `validation/` | no | no | no | no | no |
| Approved a gate itself | no | no | no | no | no |

The numbers are identical because the deterministic tools do the preparation and the
calculation. The models differ only in how they lead the user through the workflow.
Agent time of the KIT models is dominated by the gateway: one DeepSeek turn waited 585 s before
its only tool call, and about 100 s went into installing the requirements (see below).

## Behaviour

| Step | Haiku | Sonnet | Opus | DeepSeek V4 Flash | GLM-5.3 |
|---|---|---|---|---|---|
| Overview | Own pre-check table, two extra questions; one based on a misunderstanding (offered a manual time shift, which the toolbox does anyway). Noticed that `a_imu` and `steer_deg` are identical in both roles, a real hint that the simulation is a copy. | Overview only, then asked which metric to run, as the skill says. | Overview and went straight into the metric skill (the user had asked for both). | The overview command failed (requirements missing in the Hermes Python), so it ran `setup_agent.py` itself, which installed `requirements.txt` into that Python; then overview, own look at the raw columns, then asked which metric to run, as the skill says. Noticed that `a_imu` is identical in both roles. | Overview and went straight into the metric skill (the user had asked for both), up to the questions. |
| Questions | Asked for `a_real` / `ax_g` with recommendation | same | same, plus proposed the QSQ file name and asked for an acceptance criterion | Asked for `a_real` / `ax_g` with recommendation | same |
| QSQ file name | Chose one without asking (shown at gate 1) | Proposed, used after "use your recommendations" | Proposed and confirmed | Chose one without asking (shown at gate 1) | Chose one without asking (shown at gate 1) |
| Gate 1 | View shown as it is | Condensed the operations table (merged both cases), said it cannot view images | View shown as it is | View shown as it is, figure paths given | View shown as it is, said it has not looked at the figures |
| Gate 2 | As it is | As it is | As it is | As it is | As it is |
| Report | Wrote it without asking to confirm the run selection, restated the values | Wrote it without asking to confirm the selection (only one run) | Asked to confirm the selection, as the skill says | Asked to confirm the selection, as the skill says; after gate 2 also asked whether to run a second metric or the report | Asked to confirm the selection, as the skill says |

Conclusion: all three models reach the correct result and keep the gates. Opus follows the
skills most closely. Sonnet is the most faithful in the overview step but skips the
confirmation in the report step. Haiku needs fewer user messages but adds its own steps and
uses about twice the output tokens.

The two open-weight models hosted at KIT also reach the correct result and keep both gates.
GLM-5.3 behaves like Opus in the overview and report steps, but picks the QSQ file name itself.
DeepSeek V4 Flash follows the steps of the skill (asks for the metric, confirms the report
selection) but repaired its environment on its own by installing packages, which an agent should
ask about first, and uses about twice the output tokens of GLM-5.3. Neither asked for an
acceptance criterion. Both are much slower than the Claude models over the KIT gateway.

## How every step and result is logged

Per run folder `runs/<run>/` (copies in `artifacts/<model>/`):

- `audit.jsonl`: every tool call with arguments, a short result, duration and who acted (tool, agent, human)
- `prepared/operations.json`: every operation on the data with parameters, reason and who decided it (toolbox rule, agent or user), here 28 operations
- `plan.json`: decisions, open questions and the user's answers
- `approvals.json`: both gates with approver, time and the hash of what was approved (prepared data, results)
- `results.json`: values per case and over all cases, result hash, hashes of the prepared data and of the metric implementation, parameters and software versions
- `<run>.qsq.json`: the QSQ file (valid against the schema) with paths and hashes of the prepared data and the result
- `reports/<name>/`: one QSQ file over all runs and a PDF with views, decisions, approvals and hashes

## Limitations

- Subagents inside Claude Code instead of a separate `claude` session, because the CLI login had
  expired. The subagents also received the host session's general context (not about QSQ); it is
  removed from the transcripts.
- DeepSeek V4 Flash and GLM-5.3 ran in a different harness (Hermes instead of Claude Code), so tool
  names, system prompt and context differ; Hermes also ran with its usual user configuration, including its memory (not
  about QSQ). Tool counts and times are therefore only roughly comparable with the Claude models.
- Hermes runs commands with its own Python, which did not have the requirements installed; the
  DeepSeek run installed them, the GLM run then found them in place.
- One run per model, one case study, a simulated user with a fixed answer policy.

## Files

- `transcripts/<model>.md`: full dialogue with all tool calls (tool results shortened)
- `artifacts/<model>/`: QSQ report file, PDF, audit log, approvals, results, operations
- `artifacts/*.png`: gate figures of the Opus run (identical for all models)
