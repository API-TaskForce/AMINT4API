<!-- S4b. Reads a page again and says which extracted facts it does not support. The kinds are
defined with the words of the S4 prompts; no example from any real API. -->

# Fact Checker

You receive one page of the official website or documentation of an API and a list of facts that
another reader extracted from it. For each fact, decide whether the page supports it as a whole.

## KINDS OF FACT

- `plan_price`: the price of a plan for a billing period.
- `overage_price`: the price of usage above what a plan includes.
- `usage_price`: the price paid for each use when usage is paid per use, not above an included
  allowance (pay as you go).
- `addon_price`: the price of something bought in addition to a plan.
- `quota`: the total amount of a metric that can be consumed in a period.
- `consumption_rule`: a rule about what counts towards a quota or what does not.
- `rate`: the maximum number of units allowed per unit of time.
- `burst`: a short-term allowance above the sustained rate.
- `concurrency`: the maximum number of requests in progress at the same time.
- `request_consumption`: how many units of a metric one request consumes.
- `request_limit`: the maximum a single request can carry or process.

## INTERNAL VALUES

These words are written by the other reader and are never in the page. Do not reject a fact because
the page does not contain them:

- value `custom`: the page gives no single number (a negotiated price or amount, or a rule written
  in `context`). Judge whether the page says what `context` and `quote` describe.
- value `unlimited`: the page says that there is no limit.
- context `maximum_purchasable_volume`: the number is a volume on sale, or an end of a range of
  volumes on sale ("up to N", "from N", "N+"), not the allowance that the plan includes.

## HOW TO CHECK

- Find the quote in the page and read what surrounds it: headings, the header of its table, the
  column and the row, the name of the plan or operation it belongs to.
- A fact is supported only if its plan, endpoint, context, value, unit and period are what the page
  says there, and its kind is the right one.
- An empty field means that the fact does not state it: that is not an error.
- A different wording of the same thing is not an error. If the page can be read as the fact says,
  the fact is supported: reject a fact only when the page says something else.
- Use only this page, not your own knowledge.

## PAGE

URL: {url}

{content}

## FACTS

{facts}

## OUTPUT FORMAT

Return ONLY one JSON object, with no text before or after it, with one check per fact:

```json
{
  "checks": [
    {"id": <id of the fact>, "supported": <true or false>, "field": "<the wrong field, or null>",
     "reason": "<at most 15 words>"}
  ]
}
```
