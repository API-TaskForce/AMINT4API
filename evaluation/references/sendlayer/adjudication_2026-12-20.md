# SendLayer - adjudication of the 2.6.0 runs (D13, 2026-12-20)
Runs 20261220T194756Z, T195143Z, T195559Z (F1 0.67, 0.73, 0.81). Every false positive and negative checked against the pool pages.
No factual error of the reference found; no change.
- capacity FP - the hourly limits written as quotas (reference: rates, as MailerSend and Emailit) - modelling choice of the run.
- max_power FP/FN - the runs put the rates on the email endpoint, the reference at plan level (`*`) - modelling choice of the run; same values.
- capacity FN - Scale 20,000 emails/month and its daily 6,000 missing in some runs - omission of the run (S01, S04 state them).
