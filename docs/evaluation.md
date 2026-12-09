# Evaluation protocol

## RQ1: quality of the generated Datasheet

`python -m amint4api.cli score <api>` compares the latest generated Datasheet with
`evaluation/references/<api>/datasheet.yaml` and writes
`evaluation/scores/<pipeline-version>/<api>/<run-id>.json`.

Both documents are flattened into sets of elements and compared block by block (precision,
recall, F1, and a micro average over all blocks). Key names are not compared: an element is
what the Datasheet says, not how it names it. Blocks, normalisation rules and what is not
scored are defined in `src/amint4api/score.py`; the same rules apply to every API.

| Block | Element |
|---|---|
| plans | (plan, price) |
| capacity | (plan, unit, value, period), for every quota a plan reaches at any level |
| overage | (plan, unit, price, units covered) |
| window | (plan, unit, value, window type), only quotas that state one |
| max_power | (plan, endpoint, value, period); a plan rate counts for `*`, an alias rate for its endpoint |
| endpoints | (plan, endpoint), every path but `*` |
| workload | (plan, endpoint, unit, max), only workloads with a maximum |

Not scored: `type` (decision D11) and `extensions`. The `conflicts` blocks are only counted.

Notes for the paper:

- Elements are expanded per plan, so a limit shared by every plan counts once per plan.
- False positives are adjudicated against the snapshot (pooling, as for the source list). Only
  factual errors of the reference are corrected (a value a page states that the reference
  missed or got wrong), with a dated note in its header; modelling choices made blind are not
  changed. Every score is then recomputed. Record: `references/<api>/adjudication_<date>.md`.
- Elements that the reference's own `conflicts` leave open are listed in `scoring.exclude` and
  count as neither hit nor miss.

## Development log (MailerSend only)

| Iteration | Commit | Generate run | P | R | F1 | Change |
|---|---|---|---|---|---|---|
| 1 | e30e0f3 | 20261209T181732Z-generate | 0.66 | 0.23 | 0.34 | first valid Datasheet |
| 2 | ff3a78c | 20261209T184400Z-generate | 0.54 | 0.75 | 0.63 | S4 re-run (parameters, purchasable volume, UTC midnight); S5 vote and no window conflicts; S6 plan-wide facts. `git_dirty` is true only because `evaluation/scores/` was untracked (excluded since) |

Scores in this table are against the reference as it was when each run was scored; after an
adjudication every run is re-scored with `score <api> --all`.

Re-scored on 9 Dec against the revised reference (adjudication 1 + convention C1) and with
unit alignment in the scorer:

| Iteration | P | R | F1 | Note |
|---|---|---|---|---|
| 1 | 0.70 | 0.19 | 0.29 | |
| 2 | 0.75 | 0.81 | 0.78 | 15 of the 114 hits come from convention C1, which was fixed after seeing this run's output (D13): report it |
| 3 (commit 19fb91e, 20261209T191244Z-generate) | 0.89 | 0.94 | 0.92 | S6 only: units name their channel; channel endpoints only in plans that include the channel. Remaining: 9 deduced WhatsApp windows, workloads in items instead of units, 70 and 35,000 not produced |

Iteration 4 (last one, D14): S4 does not deduce a reset from "monthly"; S6 writes workload `max`
only in consumed units and never computes a total. The `scoring.exclude` of the reference was
completed with the Free bulk workload (same conflict as the two patterns already there; omitted
by mistake), so iterations 1–3 are re-scored too.
