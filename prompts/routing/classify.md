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
- endpoints: operations of the API (the path or method of an operation, in a reference page of
  one operation or in a list of operations) and how much a single request consumes or can
  process (number of items per request, maximum sizes), including batch variants

## RULES

- A page belongs to a block only if it states at least one concrete fact for it: a number, a
  price, or an explicit rule. For endpoints, the path of an operation of the API is such a fact.
  A page that only mentions the topic, or links to it, does not.
- A page may belong to several blocks, or to none.
- These are NOT capacity facts, and do not make a page belong to any block:
  - pagination and list parameters (how many results a list or search returns per page);
  - validation of fields (maximum length of a name, a subject or a description);
  - which features or options each plan includes, when no amount or price is given;
  - how many objects an account can create or keep (users, domains, templates, webhooks,
    keys), and how long data is retained;
  - generic error messages that give no number or rule.
- Return no blocks for a page that is a translation of the site into another language, a
  dated announcement (blog post, news item, release note, roadmap item) or a sign-up or
  account form: these pages repeat or predate the current documentation.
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
