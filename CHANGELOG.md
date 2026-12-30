# Changelog

## [2.6.1] - unreleased

The pipeline of v2.6.0 as a package, for the A-MINT4API service. Same prompts, settings, requests to the
model and Datasheets (D44).

- `extract_datasheet()` and the command `amint4api datasheet`: any API, from its name and URL.
- The prompts and schemas are inside the package (`src/amint4api/`), byte for byte the same.
- Each extraction has its own folder, key, spending limit, progress and cancellation.
- The result lists the calls and pages that failed. v2.6.0 went on without saying so.
- The extraction cannot reach private or internal addresses.
- `tests/equivalence`: recorded extractions of v2.6.0, replayed without network or cost.
- Exact dependency versions in `constraints.txt`, and tests in GitHub Actions.

## [2.4.0] - 2026-12-14

Frozen with the code of 2.4.0.dev3 (only the version string changes): the multi-domain, domain-agnostic
version used on the test APIs (D25).

## [2.4.0.dev3] - 2026-12-14

Last development round of the multi-domain phase (D25).

- S6: a quota that every endpoint of a plan consumes is written once at plan level (output length).
- S6: an operation is tied to a unit by any fact about its path; paths with and without the method
  are one operation.
- Scorer: plan names compare with any non-alphanumeric run as one separator (all runs re-scored).

## [2.4.0.dev2] - unreleased

Two corrections of D23 after its runs (D24).

- S6: an operation with no known unit is listed only when a quota counts every request to the API.
- S6: plan names keep their numbers; the no-number rule is only for quota and rate keys.

## [2.4.0.dev1] - unreleased

Domain-agnostic package (D23), measured together on the nine development APIs.

- Prompts and code without email words (recipients, messages, contacts, addresses).
- S3/S4/S6: operations inventory (`operation` facts; every documented path in the plans that include
  its unit; min 1 max 1 when the unit is the request itself).
- S6: pay-as-you-go option as a plan of price 0; money credits as a unit.
- D16: code names ("AB-200") are plans, not volumes.
- Validator: scopes in prose are not paths; a price-0 plan under another name is the free plan.
- Scorer: no domain token dropped from units; path parameters compare by position (all runs re-scored).

## [2.4.0.dev0] - unreleased

Development of the multi-domain version (email, web search, weather; geocoding held out).

- S2: a page whose bare host (example.com) fails is fetched and rendered again on www.example.com;
  the page records `fetched_url` (D21).
- S2: a `<form>` that wraps the main content (ASP.NET pages) is unwrapped instead of removed (D22).

## [2.1.0] - 2026-12-10

Orchestration only: S1 to S6 extract and write exactly as in 2.0.1. Used for the evaluation APIs.

- `pool <api>`: one dated snapshot with the sources of every S1-only run of this version
  (`discover <api> --crawl`) and the URLs of `evaluation/references/<api>/exploration.yaml`.
  `pool.json` records which run or the exploration found each URL (D12).
- `run <api> --pool DATE --reuse-discovery`: S1 is taken from the next S1 run of the pool not
  yet reused, so S3–S6 run on exactly the judged pool and nothing is added to it (D15). The S1
  cost and time are recorded in `run.json` (`discovery_cost_usd`, `discovery_seconds`) and
  are not in the run totals: RQ2 per run = both.

## [2.0.1] - 2026-12-09

No change to what the pipeline extracts or writes.

- Run log: snapshots no longer mark a run as dirty (pool runs append pages to the snapshot).
- Scoring: an alias rate is redundant only when it repeats the rate of its own endpoint, not the
  global one (an endpoint's own rate can equal the global rate).

## [2.0.0] - 2026-12-09

Frozen for the evaluation. Developed on MailerSend only (`docs/evaluation.md`, iterations 1–7).

- `run <api> [--pool DATE]`: S1 (search + crawl) to S6 in one run folder, then the score. In
  pool mode S3 reads only the pages the run discovered; pages missing from the pool are added
  to it (append-only, recorded). An evaluation API cannot be run with a development version.

- S6 placement check: a rate fact about one endpoint or one plan wins over a fact naming several
  endpoints or no plan. C1 in the prompt: an endpoint that consumes nothing is not added.

- S5: a price per month that is a twelfth of a yearly price on the same page is relabelled
  `billed_yearly_per_month` when the plan has another monthly price. Scoring: an alias whose
  only rate repeats its endpoint's rate is ignored.

- S6 validator: placement checks (rates at their endpoint in `max_power`; stated totals as
  workload `max`; no `max` from containers or recipients). Canonical contexts: remarks on how a
  limit is shared map to `none`.

- S6 prompt states conventions C1 (consuming endpoints always in `endpoints`) and C3 (add-on
  allowances are quotas referenced from the consuming endpoints).

- S5: canonical names keep containers (objects, items, records) and recipients apart from the
  unit; each value keeps the metric as written, and a conflict whose values never share it
  (`metric_split`) is not voted. S6 picks such values by unit.

- Scoring: `max_power` elements carry their alias; alias names are aligned like units, and the
  endpoint level matches the same rate in any alias of that endpoint. MailerSend reference:
  convention C2 (workload `max` only when stated; `70` and `10000` became null).

- S4: no reset deduced from "monthly" wording. S6: workload `max` only in the consumed unit, no
  computed totals. MailerSend reference: Free bulk workload added to `scoring.exclude`.

- Scoring: unit alignment (a generated unit is renamed to the reference unit that shares most
  tokens, only when unambiguous). MailerSend reference revised: Professional SMS overage
  (factual error), `scoring.exclude` for its open conflicts, convention C1 for consuming endpoints.
  Decisions D12–D15 (pooling, changes to references, stopping rule, evaluation protocol).

- Scoring: `scoring.exclude` in a reference removes disputed elements from both sides;
  `score <api> --all` re-scores every valid generate run. Adjudication record for MailerSend.
- S6: units must name the channel when several channels count the same item; endpoints of a
  unit only in plans that include or can buy it. `evaluation/scores/` no longer marks runs dirty.

- RQ1 scoring: `score <api>` flattens the generated and the reference Datasheet into elements
  per block and reports precision, recall and F1 (`docs/evaluation.md`).
- S5: the window type is no longer part of the value (no false conflicts), and the value stated
  by more pages is marked `chosen` (decision D10). S6 uses it and applies facts without plan to
  every plan.
- S4: reset `fixed_utc_midnight`; "available for up to N" is extracted as
  `maximum_purchasable_volume`; limits of different request parameters are kept apart.

- `max_tokens` raised from 16 000 to 64 000: Haiku 5.5 thinks by default and its thinking counts
  toward the limit, so S5 and S6 answers were cut. Runs now count calls cut at `max_tokens`
  (`truncated_calls`) and warn; S6 stops the correction loop on a cut answer. Repair calls are
  logged with the stage of their caller (they were all logged as S1).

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
