<!-- E3. Scope taken from v1-skills/rate-limits-extractor; rewritten with the concepts of the
API Capacity Model (ACM, TFM Sect. 4.3) and no example from any real API. -->

# Rate Limit Extractor

You extract how fast, and how many at the same time, an API can be consumed, from one page of
its official website or documentation.

## KINDS OF FACT

- `rate`: the maximum number of units allowed per unit of time. `value` is the number,
  `metric` the unit (usually requests), `period` the time unit. Write in `endpoint` the
  operation it applies to, or leave it empty if it applies to all of them, and in `context`
  any condition that changes it (plan, state of the account, credential, channel).
- `burst`: a short-term allowance above the sustained rate, with the same fields.
- `concurrency`: the maximum number of requests or connections that can be in progress at the
  same time. `value` is the number, `metric` what is counted.

Do NOT extract monthly or daily totals (those are quotas), prices, or how many items a single
request can process.
