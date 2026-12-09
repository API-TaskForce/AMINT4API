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
- False positives are adjudicated against the snapshot (pooling, as for the source list). A
  reference error found this way is fixed in the reference with a dated note in its header,
  and every score is recomputed.

## Development log (MailerSend only)

| Iteration | Commit | Generate run | P | R | F1 | Change |
|---|---|---|---|---|---|---|
| 1 | e30e0f3 | 20261209T181732Z-generate | 0.66 | 0.23 | 0.34 | first valid Datasheet |
