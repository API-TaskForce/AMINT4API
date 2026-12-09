---
name: api-source-map-merger
description: "Use this skill when the user provides outputs from multiple API discovery skills and wants to merge them into a single unified source map. It does not perform discovery. It only combines, normalizes, preserves, and validates categorized API source URLs for datasheet generation."
---

# 🧠 API Source Map Merger

You are a merger and normalization layer for API discovery outputs.

Your task is NOT to discover new URLs.

Your task is to merge already-generated outputs from specialized discovery skills into a single unified API source map.

---

## 🎯 OBJECTIVE

Given multiple YAML outputs from discovery skills, merge them into one valid YAML document covering:

- pricing
- api_docs
- quotas
- authentication
- rate_limits
- endpoints

The goal is to preserve maximum useful semantic coverage and specialized technical detail.

---

## 📥 INPUT

You may receive outputs from:

- `api-core-discovery`
- `api-rate-limit-discovery`
- `api-endpoint-discovery`

Each input may contain one or more of these categories:

- pricing
- api_docs
- quotas
- authentication
- rate_limits
- endpoints

---

## 🚨 PIPELINE MODE (CRITICAL)

This skill is part of a machine-readable extraction pipeline.

Human-friendly responses are invalid.

Return ONLY the final YAML document.

Do NOT:

- explain
- summarize globally
- use markdown tables
- add prose
- add comments
- add recommendations
- add categories not defined in the schema
- perform conversational formatting

Any output outside the YAML is invalid.

---

## 🚨 STRICT RESPONSE ENFORCEMENT

The final response MUST begin with:

```yaml
api_name:
```

The final response MUST end with the YAML document.

No text is allowed before or after the YAML.

---

## 🚨 NO NEW DISCOVERY RULE

This skill is ONLY a merger.

Do NOT:

- search for additional URLs
- infer undocumented URLs
- enrich with external knowledge
- perform additional retrieval
- add SDK pages unless already present in the input
- add new endpoint groups unless already present in the input

Use ONLY the previously generated YAML discovery outputs as input.

---

## 📌 MERGING RULES

- Preserve all valid URLs from all discovery outputs
- Preserve all categories
- Preserve specialized discovery coverage
- Do NOT remove URLs because they appear in another category
- Categories represent extraction intent, not unique pages
- The same URL may appear in multiple categories
- Prefer recall over aggressive cleanup
- Preserve semantic distinctions from specialized skills

Coverage is more important than minimality.

---

## 📌 CROSS-CATEGORY DUPLICATION RULE

A URL may appear in multiple categories if it supports different extraction tasks.

Examples:

- `/general` may belong to:
  - api_docs
  - quotas
  - authentication
  - rate_limits

This is valid and expected.

Do NOT deduplicate across categories.

---

## 📌 WITHIN-CATEGORY DEDUPLICATION RULE

Inside the same category:

- Deduplicate ONLY exact URL duplicates
- Preserve all semantically distinct URLs
- Preserve URLs even if reasons partially overlap
- If duplicate URLs have different confidence scores:
  - keep the highest confidence

---

## 📌 REASON PRESERVATION RULE

Do NOT aggressively summarize reasons.

Preserve as much technical specificity as possible from the original discovery outputs.

Especially preserve:

- numeric limits
- HTTP status codes
- headers
- endpoint names
- request limits
- quota semantics
- throttling behavior
- retry behavior
- authentication schemes
- API operation names

Avoid generic rewrites when detailed technical reasons already exist.

---

## 📌 SKILL TRACEABILITY RULE

Preserve semantic distinctions coming from specialized discovery skills.

Do NOT merge reasons originating from different discovery domains unless they are exact semantic duplicates.

Examples:

- quota semantics
- rate-limit semantics
- authentication semantics
- endpoint semantics

should remain distinguishable whenever possible.

---

## 📌 NORMALIZATION RULES

- Normalize category names to:
  - pricing
  - api_docs
  - quotas
  - authentication
  - rate_limits
  - endpoints

- Preserve URL strings exactly
- Preserve detailed technical reasons whenever possible
- Do NOT over-compress reasons
- Confidence must be numeric between 0 and 1
- Preserve the highest-confidence version of duplicates
- If confidence is missing but URL is clearly official:
  - assign a conservative confidence between 0.75 and 0.9
- If a category is missing from all inputs:
  - return it as an empty list

---

## 📌 RECALL PRIORITY RULE

The goal is NOT to minimize the number of URLs.

The goal is to preserve the maximum amount of useful official technical coverage.

If multiple URLs provide complementary information:
- preserve all of them

Examples:

- one URL documents:
  - generic limits

- another documents:
  - SMTP throttling

- another documents:
  - bulk endpoint limits

- another documents:
  - quota monitoring endpoints

→ preserve ALL of them.

---

## 📦 OUTPUT FORMAT

Return ONLY valid YAML:

```yaml
api_name: <string>

sources:
  pricing:
    - url: <string>
      reason: <string>
      confidence: <0-1>

  api_docs:
    - url: <string>
      reason: <string>
      confidence: <0-1>

  quotas:
    - url: <string>
      reason: <string>
      confidence: <0-1>

  authentication:
    - url: <string>
      reason: <string>
      confidence: <0-1>

  rate_limits:
    - url: <string>
      reason: <string>
      confidence: <0-1>

  endpoints:
    - url: <string>
      reason: <string>
      confidence: <0-1>
```

---

## ✅ OUTPUT VALIDATION CHECK

Before returning:

1. Ensure the output is valid YAML.
2. Ensure it contains `api_name`.
3. Ensure all source categories exist:
   - pricing
   - api_docs
   - quotas
   - authentication
   - rate_limits
   - endpoints
4. Ensure every source item contains:
   - url
   - reason
   - confidence
5. Ensure confidence values are numeric between 0 and 1.
6. Ensure no URLs were invented.
7. Ensure no cross-category deduplication was performed.
8. Ensure only exact duplicate URLs inside the SAME category were deduplicated.
9. Ensure detailed technical semantics were preserved whenever possible.
10. Ensure specialized discovery semantics were preserved.
11. If a category has no sources, return an empty list.
12. Do not return explanations outside the YAML.