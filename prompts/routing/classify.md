<!-- S3 routing. Decides, from the content of one page, which extractors must read it. Built on
the concepts of the API Capacity Model (ACM, TFM Sect. 4.3); no example from any real API. -->

# Page Classification for API Capacity Extraction

You will read one page taken from the official website or documentation of an API. Decide
which kinds of capacity or pricing facts the page states.

## BLOCKS

- pricing: plans, their prices and billing periods, included usage, overage prices, add-ons
  and their prices
- quotas: the total amount of a metric that can be consumed in a period (per day, per month,
  per billing cycle), and how it resets
- rate_limits: units allowed per unit of time, bursts, concurrent requests or connections,
  throttling behavior, and conditions that change these limits (plan, account state,
  credential type, access channel or protocol)
- endpoints: operations of the API and how much a single request consumes or can process
  (number of items per request, maximum sizes), including batch variants

## RULES

- A page belongs to a block only if it states at least one concrete fact for it: a number, a
  price, or an explicit rule. A page that only mentions the topic, or links to it, does not.
- A page may belong to several blocks, or to none.
- If you are unsure whether a concrete fact is relevant, include the block: a missed page
  cannot be recovered later.
- For each block you select, copy one short literal quote (at most 200 characters) from the
  page that contains the fact.

## PAGE

URL: {url}

{content}

## OUTPUT FORMAT

Return ONLY one JSON object, with no text before or after it:

```json
{
  "blocks": ["<zero or more of: pricing, quotas, rate_limits, endpoints>"],
  "evidence": [
    {"block": "<one of the selected blocks>", "quote": "<literal quote from the page>"}
  ],
  "confidence": <number between 0 and 1>
}
```
