# Xweather - adjudication of the 2.6.0 runs (D13, 2026-12-20)
Runs 20261220T200346Z, T201152Z, T201943Z (F1 0.42, 0.54, 0.21). Every class of false positive and negative checked against
the pool pages. No factual error of the reference found; no change.
- workload FP (166-237 per run) - the runs write a max (the multiplier) on every endpoint; the reference has max null (C2:
  temporal and spatial multipliers raise the cost, no page states a total), so no reference workload is scored and every
  generated one counts as FP. Convention written before the runs (as Open-Meteo).
- endpoints FP - actions written as separate paths (observations/closest, /route, /search, /within, /{id}), while the
  reference takes the endpoint of the index (S12) - modelling choice; in run 1 and 3 also the endpoints of a plan
  "Enterprise & high-volume solutions" (a banner, not a plan - rule of the reference).
- endpoints FN (run 3) - the subscription written "Weather API and Maps subscription" (the name S11 uses) does not align
  with "API and Maps subscription" (S02, the pricing card); the reference keeps the card's name. Phrases API endpoints
  missing from the developer plan in run 3; alerts, conditions and forecasts got the Phrases API multiplier (50x) in run 3
  (the Phrases host reuses those paths).
- window FN - no run wrote fixed_billing_cycle (S02 "Usage resets monthly on your account creation date").
