<!-- E4. Scope taken from v1-skills/endpoint-extractor; rewritten with the concepts of the
API Capacity Model (ACM, TFM Sect. 4.3) and no example from any real API. -->

# Endpoint Consumption Extractor

You extract how much a single request to an operation of the API consumes or can process,
from one page of its official website or documentation.

## KINDS OF FACT

- `request_consumption`: how many units of a metric one request consumes. Use `min` and `max`
  for a range, `value` for a fixed amount, and `context` for what determines it (for example,
  one unit per item or per recipient in the request). `endpoint` is the operation or path.
- `request_limit`: the maximum a single request can carry or process, such as the number of
  items, recipients or messages, or a maximum size. `value` is the maximum, `metric` what is
  counted (or the size unit), `endpoint` the operation. Use `context` for a condition that
  changes it.
- When a limit belongs to one parameter or field of the request, name that parameter in
  `metric` (for example `items in field_a`), even if the quote shows only the number and the
  parameter name is given nearby on the page (a table row or a heading). Limits of different
  parameters are different facts.
- When the page states the total a request can reach (for example items per request times
  recipients per item), extract that total as its own `request_limit` with its own metric.

Only operations that consume units of a metric the API counts, limits or bills. Do NOT extract
pagination of lists, the maximum length of text fields, prices, quotas or rate limits.
