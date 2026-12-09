# Changelog

## [Unreleased]

- S6 Generation: `generate <api>` writes the Datasheet from the latest registry with the LLM,
  validates it in code (header, key names, units, periods, references, conflicts, numbers
  without a fact) and sends the errors back up to 5 times.

- S5 Merge: `merge <api>` drops unverified facts, maps endpoint, metric and context strings to
  canonical names in one LLM call, and merges facts by key; different values are kept as
  conflicts.

- S4 Extraction: `extract <api>` runs E1 (pricing) and then E2–E4 page by page on the routed
  pages, with plan vocabulary from E1 and checks of quote, kind and plan per fact.

- Routing prompt aligned with the reference criterion (no pagination, field validation, plan
  features, account objects, translations or dated announcements); MailerSend reference
  completed by pooling review; recall reported on essential pages.

- S3 Routing: `route <api>` classifies each snapshot page by its content and reports the
  reference pages kept. URLs ending in .html are now merged with the same URL without it.

- S2 Snapshot: `snapshot <api>` downloads and cleans the sources of the latest discovery run.

- Optional crawl in discovery (`--crawl`): links of the seed page and sitemaps of the official
  domains, selected by the LLM from their paths; reference source list for MailerSend.

- Discovery prompts rewritten without domain-specific examples; they now use the ACM
  concepts (metric, quota, rate, concurrency, results per request, CRF, scope).

- v2, S1 Discovery: three agents with web search (prompts derived from the v1
  discovery skills), JSON output checked against a schema, merge in code, and a run
  log with tokens, searches and cost.
- `--search-tool` to choose basic web search or dynamic filtering, `--label` to tag a
  run folder, and `python -m amint4api.compare` to compare the source maps of two runs.

## [1.0.0]

- First version of A-MINT4API as ten Claude Skills (`v1-skills/`).
- Pipeline: three discovery skills, source map merger, four extractors,
  facts merge and datasheet generator.
