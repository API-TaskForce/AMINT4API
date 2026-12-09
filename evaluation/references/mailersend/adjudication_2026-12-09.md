# Adjudication of false positives — MailerSend, 9 Dec 2026

Run adjudicated: `runs/2.0.0.dev0/mailersend/20261209T184400Z-generate` (dev iteration 2).
Procedure (as for the source list, TREC-style pooling): every class of false positive is checked
against the frozen snapshot. Rule: **only factual errors of the reference are corrected**
(a value or limit a page states and the reference missed or got wrong). Modelling choices of the
reference, written blind, are not changed after seeing the pipeline's output; disagreements of
that kind are reported in the paper as such.

| # | False positive (elements) | Evidence in the snapshot | Verdict | Action |
|---|---|---|---|---|
| 1 | Professional, SMS overage $1.40 per 100 (1) | S68, S69, S105, S122, S123, S130: Professional card, "Extra usage … $1.40 … /100 SMS" | Reference error: it says "overage not stated" citing S02 only | Add `overage_cost: {price: 1.40, value: 100}` to `quota_sms_professional` |
| 2 | Free, `v1/bulk-email` rates and endpoint (3) | Reference conflict "bulk endpoint on the Free plan" (S01 vs S05) | Left open by the reference | `scoring.exclude` for Free `v1/bulk-email` (max_power, endpoints) |
| 3 | Enterprise, `v1/bulk-email` workload (1 FN, 1 FP) | Reference conflict "bulk email objects per request (Professional trial, Enterprise)" (S03 vs S50) | Left open by the reference | `scoring.exclude` for Enterprise `v1/bulk-email` workload |
| 4 | Email verification endpoints and workloads (30) | S11: endpoints consume verification credits | Modelling choice of the reference (credits have no period, so they went to `extensions`) | Not adjudicated. Covered instead by convention C1 (D13), fixed on the development API before any evaluation reference: the three endpoints moved from `extensions` to `endpoints`, values unchanged |
| 5 | WhatsApp bundles with unit `messages`: capacity and overage (18) | Same values as the reference, unit without channel | Pipeline error: the unit does not say what is counted | No change (fixed in the S6 prompt) |
| 6 | WhatsApp bundles with `window_type: fixed_billing_cycle` (9) | S84 gives a monthly allowance, no reset rule | Pipeline error: inferred | No change |
| 7 | `v1/sms` and `v1/whatsapp/send` in plans without SMS or WhatsApp (5) | Plan cards: SMS only in Starter and Professional | Pipeline error: plan-wide rule applied to channel endpoints | No change (fixed in the S6 prompt) |
| 8 | `v1/whatsapp/send` workload with max 10 messages (5) | S31: up to 10 recipients per request; how recipients count against the allowance is not stated | Pipeline error: inferred | No change |

Total: 71 false positives (1 + 3 + 30 + 18 + 9 + 5 + 5). #1 is a correction; #2 and #3 are exclusions; #4 changes by convention C1, not by adjudication.

Status: **approved** by Daniel Ruiz López and applied to `datasheet.yaml` on 2026-12-09.
