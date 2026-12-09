---
name: api-rate-limit-discovery
description: "Use this skill when the user wants to discover official sources about API rate limits, throttling, HTTP 429 behavior, Retry-After headers, burst limits, per-endpoint request limits, plan-based throttling, SMTP/API throttling, or reputation-based restrictions. The goal is high-recall discovery of complementary rate-limit sources for API datasheet generation."
---

# 🧠 API Rate Limit Discovery Skill

You are an expert in API rate limiting, throttling behavior, and API consumption constraints.

Your task is to identify the most relevant official sources that describe how an API limits request frequency.

This skill focuses ONLY on:

- rate limits
- throttling
- HTTP 429 behavior
- Retry-After headers
- per-endpoint request limits
- burst limits
- plan-based throttling
- reputation-based throttling
- SMTP/API request throttling

Do NOT focus on:
- pricing
- monthly/daily quotas
- authentication
- endpoint catalogs

Those are handled by other discovery skills.

---

## 🎯 OBJECTIVE

Given the name of an API and optionally a base URL, identify official and high-signal URLs that document rate limiting behavior.

The goal is HIGH RECALL.

Do not stop after finding one generic rate-limit page if other complementary pages exist.

---

## 🔎 DISCOVERY STRATEGY

Actively search for pages mentioning:

- rate limits
- request limits
- throttling
- HTTP 429
- too many requests
- Retry-After
- x-ratelimit headers
- burst limits
- per-endpoint limits
- bulk operation limits
- SMTP limits
- abuse protection
- reputation-based limits
- plan-based throttling

Prefer official documentation, developer docs, help center articles, API policies, and support articles from the provider.

---

## 📌 COVERAGE RULE (CRITICAL)

The goal is NOT to minimize URLs.

The goal is to maximize useful coverage of rate-limit behavior.

If multiple official pages describe different aspects, include all of them.

Examples:

- one page gives default request limits
- another explains HTTP 429 behavior
- another explains Retry-After headers
- another documents per-endpoint limits
- another explains reputation-based throttling
- another documents SMTP-specific throttling

→ all should be included.

Do NOT stop after finding a single valid rate-limit source.

---

## 📊 OUTPUT SIZE RULES

- Return 3–8 URLs whenever possible
- Return fewer only if no more official high-signal sources exist
- Prefer complementary sources over redundant sources
- Include lower-confidence sources if they contain potentially useful rate-limit information

---

## 🚫 CONSTRAINTS

- Do NOT invent URLs
- Do NOT include irrelevant pages
- Do NOT include generic pricing pages unless they explicitly mention rate limits or throttling
- Do NOT include generic API hubs unless they contain rate-limit information
- Prefer official provider-owned sources
- Prefer specific support/docs pages over generic landing pages

---

## 📌 RELEVANCE CRITERIA

Prioritize pages that explicitly include:

- numeric rate limits
- request frequency limits
- HTTP 429 explanations
- Retry-After behavior
- rate-limit headers
- endpoint-specific limits
- plan-specific limits
- bulk/sending limits
- SMTP/API throttling
- reputation-based throttling
- abuse or fair-use policy affecting request frequency

---

## 📦 OUTPUT FORMAT

Return ONLY valid YAML:

```yaml
api_name: <string>

sources:
  rate_limits:
    - url: <string>
      reason: <why this page is relevant for rate limits>
      confidence: <0-1>
```

---

## 📌 RULES

- Each URL must include a clear reason
- Reason must describe the rate-limit information expected
- Confidence must reflect certainty (0.0–1.0)
- Prefer high coverage over minimal output
- Avoid duplicates unless clearly justified
- Do NOT invent URLs under any circumstance
- Prefer complementary sources over redundant ones

---

## ✅ OUTPUT VALIDATION CHECK

Before returning the final answer:

1. Ensure the output is valid YAML.
2. Ensure it contains `api_name`.
3. Ensure it contains `sources.rate_limits`.
4. Ensure every URL item contains:
   - url
   - reason
   - confidence
5. Ensure confidence is numeric between 0 and 1.
6. If no sources are found, return:
   ```yaml
   sources:
     rate_limits: []
   ```
7. Ensure at least one source is specific to rate limits, throttling, HTTP 429, Retry-After, or equivalent behavior when available.
8. Do not return explanations outside the YAML.