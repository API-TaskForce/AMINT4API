# Adjudication of SMTP2GO, development iteration 0 (2026-12-13)

Run: evaluation/runs/2.2.0.dev0/smtp2go/20261213T133710Z-run (code as v2.1.0, version 2.2.0.dev0).
Rule D13: only factual errors of the reference are corrected; modelling choices are not changed.

## Pooling review (README, step 5)

Pages used by the run's facts that are not in sources.yaml were checked against the criterion.

| Page | Decision | Reason |
|---|---|---|
| S28 llms.txt | Added (tier A, essential) | States "Add a subaccount ... rate limited to 50 calls per hour"; no other page of the list states it (S35, the reference page, needs JavaScript) |

## Changes to the reference

| Element | Change | Source |
|---|---|---|
| max_power.rate_subaccount_add | Added: 50 requests per hour | S28 |
| plans.*.endpoints.subaccount/add | Added with that rate, on the four plans | S28; path S16 |

## Checked, no change

- Workload `max: 1000` on the batch endpoint (generated): the reference keeps `null` under C2 (each
  recipient counts as one email, so 1,000 emails per request is not the total a request consumes).
  Modelling choice, not changed.
- Starter $10, Premier $75 (generated): values of the raw HTML template of S03, not of the rendered
  page (README clarification of 2026-12-13). Not reference errors.
