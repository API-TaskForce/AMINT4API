# Adjudication of the Mailgun runs (2026-12-10)

Runs: the three `run mailgun --pool 2026-12-10 --reuse-discovery` of v2.1.0 (f36291c).
Every false positive of the three Datasheets was checked against the snapshot (decision D13:
only factual errors of the reference are corrected). Result: **no change to the reference**.

| False positives | Why they are not errors of the reference |
|---|---|
| Plans Starter $99, Pilot $49, Premium $199, Contract, and Basic at $99 | Plans of Mailgun Inspect and Optimize, out of scope; Basic at $99 mixes the Send Basic plan with a plan of another product of the same name |
| Quotas, overage, workloads in `message`/`messages` | Same facts as the reference with the unit `messages` instead of `emails`; the scorer does not align units with no shared token (scoring rule fixed before the evaluation) |
| Rates and endpoints at `logs`, `domains`, `messages`; `<list_id>` | Family paths and placeholder syntax; the reference writes operation paths (modelling choice frozen before the runs, header of datasheet.yaml) |
| Account-flagged rate of 100 messages per hour (alias) | S20 gives it as an example ("e.g."), not as a stated limit; kept in `extensions.account_states` |
| `capacity` "custom" per plan | The account custom message limit is set by the user; not a plan allowance |
| `basic` daily `unlimited` | "No daily email limit" (S07) is kept as a rule in `extensions`, not as a quota |
| `max: 1` on v4/address/validate, `max: 1000` messages on send | Convention C2: no page states the total a request consumes in that unit |
| 500 requests per 10 s at `*` | The Metrics API rate (S19) placed on every endpoint |
| SLA figures (20,000/s, 1.5 million/hour, 1.2 million/min) in `max_power` | Contractual guarantees (S413, S85), not API limits; in `extensions.sla` |

Validity: the three Datasheets failed the S6 validator after five correction rounds. The error
common to all three is a validator bug (the placement check wants the literal family path
`messages` for the /messages rate of S04, and rejects the operation path, which is correct).
Run 3 also has a missing `type` and workload `max: 1000` from recipients (true C2 errors).
