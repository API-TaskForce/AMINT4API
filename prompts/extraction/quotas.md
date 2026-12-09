<!-- E2. Scope taken from v1-skills/quota-capacity-extractor; rewritten with the concepts of the
API Capacity Model (ACM, TFM Sect. 4.3) and no example from any real API. -->

# Quota Extractor

You extract the quotas of an API from one page of its official website or documentation.

## KINDS OF FACT

- `quota`: the total amount of a metric that can be consumed in a period. `value` is the
  amount (or "unlimited" or "custom"), `metric` the unit, `period` the period, and
  `window_type` how it resets when the page says so: `rolling` (a sliding window),
  `fixed_calendar` (at a fixed time, such as midnight or the first day of the month) or
  `fixed_billing_cycle` (with the billing period). A usage allowance included in a plan is a
  quota of that plan.
- `consumption_rule`: an explicit rule about what counts towards a quota or what does not.
  Write the rule in `context` and the affected metric in `metric`.

Do NOT extract prices, rate limits (units per second or minute), endpoint limits, or how many
objects an account can create (users, domains, templates, keys).
