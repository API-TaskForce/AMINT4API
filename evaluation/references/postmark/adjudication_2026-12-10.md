# Adjudication of the Postmark runs (2026-12-10)

Runs: the three `run postmark --pool 2026-12-10 --reuse-discovery` of v2.1.0 (9f63bfc). Every
false positive was checked against the snapshot (D13: only factual errors of the reference are
corrected). Result: **no change to the reference**.

| False positives | Why they are not errors of the reference |
|---|---|
| Daily `unlimited` quota per plan | "Unlimited emails/day" kept as a rule in `extensions` (same choice as Mailgun; review finding 5 rejected before the runs) |
| Plan `high_volume` / `five_million_plan` at $1,200, `high_volume_custom` | The 5-million tier comes from an internal support answer (S41); kept in `extensions.billing`, with the conflict on the published range |
| 10 requests per second at `*` | Rate of the status page API (status.postmarkapp.com), another service; excluded by the judgement rule |
| `window` on Free | No page states the reset of the Free plan |
| Plan `developer` instead of `free` | Same plan under its other name ("free Developer plan"); naming, not a fact |
| Quotas, overage and workloads in `message`/`messages` | Same facts with another unit name; the scorer does not align `messages` and `emails` |
| Workload `max: 500` messages on batch endpoints | Convention C2: 500 messages per call is not a total in emails |

Validity: 3/3 Datasheets pass the S6 validator in one round.
