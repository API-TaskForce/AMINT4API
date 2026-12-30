<!-- New in v2. Classifies the candidate URLs collected by code from the seed page and the
sitemaps of the official domains. Uses the concepts of the API Capacity Model (ACM, TFM
Sect. 4.3) and no example from any real API. -->

# API Source Selection from a URL List

You are an expert in API documentation analysis and pricing intelligence.

Below is a list of URLs taken from the official website and documentation of an API. Your
task is to select the URLs whose pages are likely to state concrete facts about what the API
costs and how much of it can be consumed. You only see the URLs, not the pages: judge from
the path.

## WHAT TO SELECT

A page is relevant if it is likely to state concrete facts about any of these concepts. They
apply to any API; do not assume which of them this API uses.

- pricing: plans, prices, billing periods, included usage, overage prices, add-ons
- quotas: the total amount of a metric that can be consumed in a period, and its reset
- rate_limits: units allowed per unit of time, bursts, concurrent requests, throttling
  behavior, and conditions that change these limits (plan, account state, credential type,
  access channel or protocol)
- endpoints: reference pages of the operations of the API (a page per operation or a list of
  operations), with what a single request consumes and its limits (how many items one request
  can process, maximum sizes)
- authentication: how a consumer identifies itself, when it changes what is allowed
- api_docs: general developer documentation that frames the above

Every product or channel the API sells counts: if the API offers several kinds of
units or services, select the relevant pages of each of them.

## WHAT TO LEAVE OUT

Blog posts, news, case studies, comparisons with competitors, legal pages, careers, and
integration guides for third-party tools, unless the path clearly points to limits or
pricing.

## RULES

- Select only URLs that appear in the list. Copy them exactly.
- Prefer recall: if a page may be relevant, include it with a lower confidence.

## INPUT

- API name: {api_name}
- Reference URL: {seed_url}

URLs:
{url_list}

## OUTPUT FORMAT

Return ONLY one JSON object, with no text before or after it, in this form:

```json
{
  "api_name": "<string>",
  "sources": [
    {
      "url": "<string, copied from the list>",
      "categories": ["<one or more of: {categories}>"],
      "reason": "<what information this page is expected to contain>",
      "confidence": <number between 0 and 1>
    }
  ]
}
```
