# Adjudication of AhaSend, evaluation runs of v2.3.0 (2026-12-14)

Runs: evaluation/runs/2.3.0/ahasend/20261214T023502Z-run, 20261214T024043Z-run, 20261214T024542Z-run
(commit fddadc1, clean; S1 = union of the three S1 runs of the pool 2026-12-14; no page added to the pool).
Rule D13: only factual errors of the reference are corrected; modelling choices are not changed.

## Pooling review (README, step 5)

Every page of the pool was already judged before the reference was written. The registries cite
these excluded pages: S59 and S61 (Markdown copies for agents; their rate facts are the ones of S05),
S51 and S62 (Dutch translations of pages in the list), S52 (IP allow list entries, provisioning),
S54 (query range and domains per page of the statistics endpoint), S09 (tags filter), S65 (CLI). No
page is added; every fact they carry is either in S05 or excluded by the README rules.

## False positives and false negatives checked against the pages

| Element (generated or missed) | Runs | Decision | Reason |
|---|---|---|---|
| `ping` with 100 requests per second | 1 | Modelling, no change | S05 names /v2/ping among the standard endpoints; the reference states the account rate at plan level (`*`) |
| plan rate repeated on each send endpoint | 2 | Modelling, no change | Same rate as the plan rate; written per endpoint by the run |
| `statistics/transactional/*` (one wildcard endpoint) | 1, 2, 3 | Modelling, no change | S05 lists three paths; the reference keeps the three |
| `campaign test send` / `test campaign` (name, not a path) and missing `campaigns/{campaign_id}/send` and `/test` | 1, 2, 3 | Not a reference error | The paths are only in the rendered HTML (S13, S82, `in_snapshot: partial`); the snapshot Markdown that S3-S6 read does not hold them (S2 loss) |
| workload `max` 100, 50, 5, 3 | 1, 2 | Convention C2, no change | The pages give recipients or addresses per request, not a total in the consumed unit |
| overage 0.45 on Free | 3 | Run error | S06: no extra usage on Free |
| conversation and template endpoints missing | 2 | Run error (S6) | Present in the facts; left out of the plans |

No factual error of the reference was found. The reference is not changed.

## Validity

Runs 1 and 3 end without a valid Datasheet after 5 correction rounds. In both, the only error left is
the placement of the account rate: S4 wrote the scope of the 100 requests per second as the prose of
S05 ("all other v2 endpoints, including /v2/ping, account members, sub-accounts and sub-account usage")
in the endpoint field, and the validator requires an endpoint with that literal name. Same kind of
fault as Mailgun under v2.1.0 (a family scope that the validator reads as a path). Reported apart from
RQ1, as decided on 2026-12-10; the code is not changed.
