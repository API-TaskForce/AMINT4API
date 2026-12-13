## HOW TO EXTRACT

- Extract only facts that this page states. Do not compute, infer or complete values from
  your own knowledge, and do not use other pages.
- One fact per value. If a value differs by plan, write one fact per plan. If it applies to
  every plan, leave `plan` empty.
- Use the plan names of the vocabulary below when the page refers to one of them, even with a
  different spelling. If the page names a plan that is not in the vocabulary, write its name
  as the page does.
- `context` describes any condition under which the fact holds (for example a state of the
  account, a type of credential, an access channel or protocol, a trial or test mode). Leave it
  empty when there is none.
- `quote` must be copied literally from the page (at most 300 characters) and must contain
  the value.
- Extract only facts about the API whose plans are in the vocabulary below. A page may also
  describe another service of the provider (a status or monitoring service, a separate tool with
  its own API): a limit or price that the page states for that other service is not a fact of
  this API, so leave it out.
- If the page has no fact of your kind, return an empty list.

## PLAN VOCABULARY

{plans}

## PAGE

URL: {url}

{content}

## OUTPUT FORMAT

Return ONLY one JSON object, with no text before or after it:

```json
{
  "facts": [
    {
      "kind": "<one of: {kinds}>",
      "plan": "<plan name, or null>",
      "endpoint": "<operation or path, or null>",
      "context": "<condition, or null>",
      "metric": "<unit being counted, priced or limited, or null>",
      "value": <number, or "custom", or "unlimited">,
      "min": <number or null>,
      "max": <number or null>,
      "period": {"value": <number>, "unit": "<SECOND, MINUTE, HOUR, DAY, WEEK, MONTH, YEAR or BILLING_CYCLE>"} or null,
      "window_type": "<rolling, fixed_utc_midnight, fixed_calendar, fixed_billing_cycle, or null>",
      "currency": "<ISO code, or null>",
      "per": <number of units a price applies to, or null>,
      "quote": "<literal quote from the page>",
      "confidence": <number between 0 and 1>
    }
  ]
}
```
