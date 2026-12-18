# A-MINT4API v2 — Architecture

Status: draft, 9 December 2026. Target format: ACM2YAML 0.3 (`docs/acm2yaml-0.3.md`).

## 1. Overview

A-MINT4API takes the name of a Product API and returns its Datasheet in
ACM2YAML 0.3. The LLM is used only where text must be understood. Everything that
can be checked or computed is done in code.

```
API name (+ optional seed URLs)
  │
  S1 Discovery ........ 3 LLM calls in parallel + merge in code  → sourcemap.json
  S2 Snapshot ......... code                                      → snapshots/<api>/<date>/
  S3 Routing .......... code or 1 LLM call per page               → routing.json
  S4 Extraction ....... E1 first, then E2–E4 in parallel          → facts/<extractor>.json
  S5 Fact merge ....... code + one LLM call (canonical names)     → registry.json
  S6 Generation ....... LLM (decision D1-a) + validation in code  → datasheet.yaml
  S7 Run log .......... code, during the whole run                → run.json
```

Fixed settings (declared in the paper):

| Setting | Value |
|---|---|
| Model | `claude-haiku-5-5` |
| Effort (`output_config.effort`) | `medium` (as in A-MINT R2b); temperature is not sent |
| Max output tokens (`max_tokens`) | 64 000 (thinking + text; a cap, not a target) |
| Max correction iterations | 5 |
| Runs per API in the evaluation | 3 |

## 2. Stages

### S1 Discovery

- **Purpose.** Find every official page that may hold pricing or consumption information.
- **Input.** API name and, optionally, seed URLs.
- **LLM calls.** Three independent calls, run in parallel, each with the basic web
  search tool (`web_search_20250305`, at most 8 searches per call, restricted to the
  official domains of the API; subdomains are included).
  Prompts derived from the v1 skills `api-core-discovery`, `api-rate-limit-discovery`
  and `api-endpoint-discovery`.
- **Output of each call.** A list of `{url, categories[], justification, confidence}`.
  `categories` takes one or more of `plans`, `quotas`, `rate_limits`, `endpoints`,
  `auth`, `general`.
- **Crawl (optional, `--crawl`, decision D9).** Code collects the links of the seed page and
  the URLs of the sitemaps (from robots.txt, or /sitemap.xml) of every official host linked
  from it. One LLM call per batch of URLs selects the relevant ones by their path only, with a
  prompt built on the ACM concepts (`prompts/discovery/crawl.md`). Selected URLs must be in the
  candidate list. The crawl result is merged like a fourth agent.
- **Merge (code).** Normalise each URL (lower-case host, drop fragment, tracking
  parameters and trailing slash), remove duplicates and join their categories.
- **Prompts.** Derived from the v1 skills, keeping their structure. Every domain-specific
  example (protocols, resource families, provider-specific account states) was removed and
  replaced by the concepts of the ACM (TFM Sect. 4.3): metric, quota, rate, concurrency,
  results per request, CRF and scope. Prompts must not contain examples from real APIs,
  so that results on the development API are not inflated and the evaluation APIs get no hints.
- **Rules.** Official domains only. High recall: a missing page cannot be recovered later.
- **Output.** `sourcemap.json`.
- **Checks in code.** Schema of each answer (one repair call if it fails); each URL
  is flagged `seen_in_search` (it appeared in the search results or in the crawl candidates of the run) and
  `on_official_domain`.
- **Known behaviour.** Not reproducible: web search results change. For this reason
  discovery is evaluated apart (recall of URLs against the reference source list).

### S2 Snapshot

- **Purpose.** Freeze the input, so that the reference and the pipeline read the same text.
- **Process (code).** `python -m amint4api.cli snapshot <api>` takes the latest discovery run
  of the API. For each source: HTTP GET, store the raw HTML gzipped, clean it (remove scripts,
  styles, navigation, headers, footers and hidden elements; keep the main content and its
  tables) and convert it to Markdown. A snapshot is never overwritten.
- **Output.** `snapshots/<api>/<date>/<page-id>.{html.gz,md}` and `index.json` with
  `url`, `fetched_at`, HTTP status and SHA-256 of the raw HTML.
- **Modes.** `live` fetches and saves. `frozen` reads an existing snapshot and makes
  no request. The evaluation always runs in `frozen` mode.
- **Failure cases.** A 4xx or 5xx status is recorded and the page is skipped.
  Pages rendered by JavaScript may come out empty; these are listed for a manual
  check, and a headless browser is added only if this happens often.

### S3 Routing

- **Purpose.** Decide which pages each extractor reads. One page may go to several
  extractors (a pricing page also holds quotas).
- **Mode A, `all`.** Every page goes to every extractor. No page can be misrouted,
  but the cost is about four times higher and only fits if all pages fit in the context.
- **Mode B, `content`.** One cheap LLM call per page reads the cleaned text and returns
  the blocks it contains. Rule: if in doubt, include the block.
- **Implemented:** mode B, `python -m amint4api.cli route <api>` on the latest snapshot. One
  call per page (`prompts/routing/classify.md`, ACM concepts, no real examples), 8 in parallel.
  A block counts only with a concrete fact, and each block brings a literal quote that code
  checks against the page. A page that cannot be classified is kept for every extractor.
- **Output.** `routing.json`: for each extractor, the list of page ids; per page, its blocks and
  quotes; tokens per extractor. With a reference list, the command also reports which
  reference pages were kept.
- **Decision.** Both modes are tried on MailerSend; the one with better recall at a
  reasonable cost is kept for the evaluation.

### S4 Extraction

Four extractors, with prompts derived from the v1 skills:

| Id | Extractor | ACM2YAML target |
|---|---|---|
| E1 | `pricing-plans` | header (`currency`, `type`), `plans.<plan>.price/period`, `overage_cost` |
| E2 | `quota-capacity` | `capacity`, `plans.<plan>.quota`, endpoint quotas |
| E3 | `rate-limits` | `max_power`, `plans.<plan>.rate`, endpoint rates, aliases by account state |
| E4 | `endpoint` | `endpoints`, `workload`, aliases by method or mode |

- **Order.** E1 runs first. Its list of plans is passed to E2, E3 and E4 as a fixed
  vocabulary, so that all of them name the plans in the same way. E2, E3 and E4 run
  in parallel.
- **Output.** Structured output that follows `schemas/facts.schema.json`. Each fact has:
  `id`, `field`, `scope` (`global`, `plan:<name>`, `endpoint:<path>`, optionally
  `alias:<name>`), `value`, `unit`, `period`, `evidence` (a literal quote),
  `source_url` and `confidence`.
- **Checks in code, after each call.**
  1. The output follows the schema. If not, the call is repeated once with the error.
  2. `source_url` is one of the pages the extractor received.
  3. `evidence` appears in the cleaned text of that page (after normalising spaces).
     A fact that fails this check is kept with `verified: false` and does not reach
     the Datasheet. This is the main protection against invented values.
- **Implemented:** `python -m amint4api.cli extract <api>` on the latest routing run. One
  call per page and extractor (only the extractors of the page's blocks), 8 in parallel, so no
  call gets near the 100K price tier. Prompts in `prompts/extraction/` take the scope of the v1
  extractor skills, rewritten with the ACM concepts and no real examples. Fact kinds: E1
  `plan_price`, `overage_price`, `addon_price`; E2 `quota`, `consumption_rule`; E3 `rate`,
  `burst`, `concurrency`; E4 `request_consumption`, `request_limit`. Results per pagination
  are not extracted (D8). Each fact is flagged `verified` (quote in the page), `kind_ok` and
  `plan_known`; nothing is dropped at this stage.

### S5 Fact merge (code + one LLM call)

- **Input.** The facts of the latest extraction run. Unverified facts (quote not found in
  the page), facts of the wrong kind and facts with errors are dropped.
- **Canonical names (LLM, one call).** S4 writes endpoints, metrics and contexts in free
  text. One call (`prompts/merge/canonicalize.md`) maps every distinct string to a
  canonical name: `METHOD /path`, `ALL`, `ALL_EXCEPT:`, `CHANNEL:` for endpoints; plural
  lower-case metrics; snake_case contexts, `none` or `informational`. A string the model
  leaves unmapped keeps its own name in lower case. Output: `canonical_names.json`.
- **Key.** `(kind, plan, endpoint, context, metric, period, per, currency)`. Facts with
  context `informational` are not merged.
- **Same key, same value.** One fact, with all its evidences.
- **Same key, different value.** A conflict. All values are kept with their pages, and the
  value stated by more distinct pages is marked `chosen` (decision D10); on a tie `chosen` is
  null. Example: the annual price of a plan given as two different numbers on two pages.
- **Window type.** It is not part of the value: a page that does not state the reset does
  not contradict one that does. Two different stated windows are a `window_conflict`.
- **Output.** `registry.json`: facts with ids `F001…`, values, evidences and a conflict flag.

### S6 Generation and validation (decision D1-a)

- **Purpose.** Build the Datasheet from the registry, and nothing else.
- **Scope.** A fact without plan applies to every plan; `ALL` goes under `/*`; a state of the
  request or account that changes a limit is an alias. Facts in conflict use their `chosen`
  value. Quotas marked `maximum_purchasable_volume` go to `extensions`.
- **Generation (LLM).** Haiku receives the registry (one JSON line per fact) and the
  ACM2YAML 0.3 structure written without examples from real APIs
  (`prompts/generation/datasheet.md`). It writes the YAML with a `# Fxxx` comment after
  every value, so each value can be traced to its facts.
- **Validation (code).**
  1. The YAML parses and has the header fields; `type` is a valid value.
  2. `capacity` keys start with `quota_`, `max_power` keys with `rate_`, and no key has
     numbers in its name.
  3. Every quota and rate has a value, a unit declared in `consumption_units`, a period
     with a valid unit and, if present, a valid `window_type`.
  4. Every plan has a price; every `quota` and `rate` reference (plan, endpoint, alias)
     exists in `capacity` or `max_power`; workload units are declared.
  5. Every fact with a conflict appears in the `conflicts` block.
  6. Warning only: numbers of `capacity`, `max_power` and `plans` not found in any fact
     (derived or invented).
- **Correction loop.** The errors (not the warnings) are sent back with the previous
  answer, up to 5 times (as in A-MINT). A Datasheet that is still invalid after the last
  round is reported as invalid.
- **Output.** `datasheet.yaml` and `validation.json` (validity, rounds, errors and
  warnings of every round).
- **Not implemented.** A JSON Schema of ACM2YAML 0.3 (the checks above are in code) and
  option D1-b (deterministic assembler).

### S7 Run log

`run.json` records the git commit, the configuration and, for each LLM call, the
stage, the prompt version, input and output tokens, cost and latency. It also
records the time of each stage and the totals per API. RQ2 is computed from this file.

## 3. Run layout

```
evaluation/runs/<pipeline-version>/<api>/<run-id>/
  sourcemap.json  routing.json  facts/  registry.json
  datasheet.yaml  validation.json  run.json
evaluation/scores/<pipeline-version>/<api>/<run-id>.json     RQ1 score of a generate run
A `run` folder (command `run`) holds every file above for S1–S6 of one run.
```

## 4. Open decisions (to settle on MailerSend only)

| Id | Decision | Options |
|---|---|---|
| D1 | How the Datasheet is generated | LLM with validation loop, or code |
| D2 | Routing mode | `all` or `content` |
| D3 | Effort | `low`, `medium` or `high` |
| D5 | Discovery reads pages | Web search only, or web search plus the web fetch tool (more recall, more tokens) |
| D6 | Max searches per discovery agent | First run (MailerSend, 9 Dec): agents used 3, 2 and 5 of 8, so the limit is not binding |
| D7 | Search tool | Basic (`web_search_20250305`) or dynamic filtering (`web_search_20260209`). First run: each basic search adds about 25K input tokens; the endpoints agent reached 130K and paid the long-prompt rate |
| D8 | Concurrency (CR) and results per request (RPR) | Not in ACM2YAML 0.3. Discovery already looks for them; decide whether extraction captures them (extend the syntax) or reports them apart |
| D9 | Crawl in discovery | Search only, or search plus crawl of seed links and sitemaps. Motivation: on MailerSend, search alone never found the SMS, WhatsApp and add-on pages (recall of tier A: 5–7 of 13 in four runs). Note: the crawl resembles the procedure used to build the reference list; the pipeline only sees URL paths |
| D10 | Value used when pages disagree | **Settled (9 Dec): vote by pages.** The value stated by more distinct pages goes to `capacity`, `max_power`, `plans` and `workload`; a tie leaves the fact out of them. Every value stays in `conflicts` with its pages. Same rule as the reference Datasheet. Risk: an old value copied on several pages can win; the number of values chosen by vote is reported (`chosen_by_vote`) |
| D11 | `type` of the Datasheet | **Settled (9 Dec): not scored.** ACM2YAML 0.3 groups "API-First / Partial SaaS" in one case and does not define the three values; the field is still written and validated |
| D12 | Ground truth of an evaluation API | **Settled (9 Dec): pooling.** Pool = URLs of the S1 runs ∪ an independent exploration (pricing page, rate-limit docs, sitemap filtered by keywords, browser). Only the pool is judged (A/B/essential). One dated snapshot of the pool; the reference is written from it and committed before S3–S6 run; the pipeline runs the same day. RQ1a: discovery recall against the pool; RQ1b: P/R/F1 of the Datasheet. Limitation: a page outside the pool is not in the ground truth |
| D13 | Changes to a reference after seeing the pipeline's output | **Settled (9 Dec).** Only factual errors (a value a page states, missed or wrong) are corrected, with a dated note and an adjudication record. Modelling choices are not changed. A modelling convention that the spec leaves open may be fixed only on MailerSend (development), before any evaluation reference is written, and is then applied to every reference. C1: every endpoint that consumes a metric the API sells is listed in `endpoints` with its workload, even if its quota cannot be expressed in `capacity`. C2: a workload `max` is written only when a page states the total a request can consume in that unit; a total derived from several facts is not written (same rule as the S6 prompt). C3 (already followed by the blind reference): an allowance bought as an add-on is a quota in `capacity`, referenced from the endpoints that consume it in every plan that can buy it. The S6 prompt states C1, C2 and C3, so the pipeline and the reference follow the same conventions |
| D14 | Stopping rule on MailerSend | **Settled (9 Dec).** At most two more iterations after iteration 2. A change is allowed only if it is generic (it would help any API); a change that teaches the pipeline something specific to MailerSend is not made. Then the version is frozen (tag v2.0.0). Exception: iteration 5, for containers versus units (generic; see docs/evaluation.md) |
| D15 | Protocol per evaluation API | **Settled (9 Dec).** Same day: S1 ×3 → pool (D12) → judgement → snapshot → reference (draft, independent review, review by the author) committed → S3–S6 ×3 on the snapshot → score → adjudication (D13, facts only). Implemented in 2.1.0 (10 Dec): `discover --crawl` ×3 → `pool` → `run --pool DATE --reuse-discovery` ×3, each run reusing one of the three S1 runs, so no page enters the pool after the reference is written. MailerSend (2.0.0) re-ran S1 inside each `run`; the evaluation APIs do not |
| D16 | Second development phase (MailerSend, Postmark, SMTP2GO) | **Proposed (13 Dec), to be confirmed by the author before the first change.** Starts from v2.1.0 (Postmark v2.1.0 runs are the baseline). Version 2.2.0.devN while it lasts, so the CLI refuses the evaluation APIs. At most three iterations; each one is one run per development API, recorded in docs/evaluation.md with commit, change, and the API that motivated it. A change is allowed only if it is generic (it would help any API, as in D14); prompts keep no examples from real APIs. Stop early if the mean F1 over the three APIs reaches 0.80 in an iteration. Then three runs per development API with the final code, and freeze as v2.2.0. Candidate changes known before starting: the S6 validator bug seen on Mailgun (path of the family versus the operation), and whether S2 renders JavaScript (SMTP2GO pricing page) |
| D17 | S2 renders every page in a headless browser | Decided 13 Dec (D16 iteration 3). The reference states what a user sees (README, 13 Dec), and the plain GET lost template values, JavaScript reference pages and HTTP 403 pages. S2 still downloads the raw HTML (`S##.html.gz`), then loads each page in Chromium (Playwright; network idle, 1.5 s to settle) and builds the Markdown from the rendered DOM (`S##.rendered.html.gz`); `index.json` keeps `rendered`, `md_chars_raw` and `render_error` per page. Pools are rebuilt from the same S1 runs (`pool --from`); MailerSend and Postmark references are checked against the rendered pages. Hidden tabs and sliders are not operated: the page as it first appears. Text that its container clips out of view (animated counters, other slider positions) is removed before taking the DOM; content hidden with display or visibility stays, as in the raw HTML. The raw Markdown is kept when the browser gets an error, a bot check (never worked around; support.smtp2go.com serves one to the headless browser) or less than half the text of the plain GET. |
| D18 | Scorer: plan names without the word "plan", endpoints without the version segment | Decided 13 Dec, after the iteration-3 SMTP2GO run, so declared as a change made after seeing a result. Plan names compare without a trailing "plan" ("Free Plan" = "free"), and endpoint paths without a leading version segment (`v3/email/send` = `email/send`): both are generic words of the name, not facts, and the references disagree on the version segment (MailerSend and Mailgun keep it, SMTP2GO drops it). Applied to every run of every version (re-scored); it changes only one score, SMTP2GO 2.2.0.dev3 (F1 0.36 → 0.52). |
| D19 | Scorer: aliases aligned by content | Decided 14 Dec by the author, after the v2.2.0 diagnosis, so declared as a change made after seeing results. An alias name is a label of a condition, not a fact: a generated alias whose limits (plan, endpoint, value, period) overlap those of exactly one reference alias with Jaccard >= 0.5 takes that alias's name; otherwise it keeps its own. Applied to every run of every version (re-scored): 7 of 73 scores change, all upwards (v2.2.0 SMTP2GO 0.75 -> 0.77; MailerSend and Postmark unchanged). |
| D20 | Second improvement phase (v2.3.0) | Decided 14 Dec by the author, after the frozen v2.2.0: at most three generic changes chosen from the diagnosis of its 9 runs, measured with three runs per API, and a change is kept only if it raises an API's mean F1 by more than 0.05 without raising its standard deviation. Then v2.3.0 is frozen and the evaluation APIs are run. **Closed 14 Dec:** both kept changes measured together; MailerSend met the rule (+0.08, sd down), Postmark raised its mean by 0.09 with a higher sd (0.13, one run with S6 dropping two endpoints), SMTP2GO did not change; the author froze v2.3.0 with the code of 2.3.0.dev0, whose nine runs are its development results. Changes: S1 as the union of three passes; `unlimited` rejected in capacity and max_power; C2 was to be checked in code but S4 writes "emails" for "messages per call", so it cannot be checked from the facts and was dropped. |
| D21 | S2 retries a bare host with www (v2.4.0.dev0) | Decided 14 Dec, the first change of the multi-domain phase, found on two development APIs of the weather domain (WeatherAPI.com: 52 of 64 pool pages 404; World Weather Online: 74 of 87 without connection). `normalize_url` drops "www." to compare URLs, and S1 hands S2 the normalised URL, so a site that serves its pages only under www fails. S2 keeps the URL as found and, when a bare two-label host (example.com) fails, fetches and renders it once more with "www."; the page keeps its URL and records `fetched_url`. Generic (no domain knowledge); no email API was affected, so no v2.3.0 result changes. |
| D22 | S2 keeps a form that wraps the page (v2.4.0.dev0) | Decided 14 Dec, found on World Weather Online (development, weather): after D21 its pages downloaded but their Markdown held only the title, because `clean_html` removes every `<form>` and ASP.NET wraps the whole page, `<main>` included, in one form. A form that contains `<main>` or `<article>`, or more than half of the page text, is now unwrapped (its content kept); other forms are still removed. The second condition was added the same day for World Weather Online pages without `<main>`. WeatherAPI.com is also ASP.NET: its pool 2026-12-14b (commit b137a73, made before D22) has empty Markdown and is superseded by 2026-12-14c. Generic (no domain knowledge); 70 tests pass. |
| D23 | Domain-agnostic pipeline and scorer (v2.4.0.dev1) | Decided 14 Dec by the author, after the v2.4.0.dev0 baseline on the nine development APIs (email 0.85, web search 0.42, weather 0.24 with the D23 scorer). Measured as one package with three runs per development API, so the gain of each change cannot be split; the acceptance rule of the multi-domain phase (mean of the domain means up, no domain down by more than its standard deviation) applies to the package. Removing domain words is a requirement, not tuning, and stays whatever the result. Pipeline: (1) no email word in prompts or code (recipients, messages, contacts, addresses as examples or container words; the unit normalisation no longer drops the token `message`); (2) operations inventory: S3 sends a reference page of an operation to the endpoints block, S4 extracts a new kind `operation` (path, unit it counts towards, plans or `available_from_plan`), S6 lists each operation in the plans that include its unit, with min 1 max 1 when the unit is the request itself; found on the weather and web search APIs, whose references list every documented path and whose pages state no limit for most of them; (3) S6: an option bought only by use is a plan with price 0, and money credits are a unit whose workload is the price of a request; (4) D16 refined: a code name (letters joined to a number, "AB-200") is a plan, not a volume (Stormglass); (5) validator: a scope in prose is not a path, and a plan of price 0 under another name satisfies the free-plan check (Tavily). Scorer, applied to every run of every version (re-scored): the token `message` is no longer dropped from units, and path parameters compare by position (`{id}`, `:id`, `<id>`); on the baseline only Linkup changes (0.19 -> 0.28). Known limitation kept: unit alignment works both ways, so a generic unit takes the name of the only reference unit that contains it. S1 prompt (crawl) reworded too; it has no effect on these runs, which reuse the S1 runs of each pool. |
| D24 | Two corrections of D23 (v2.4.0.dev2) | Decided 14 Dec by the author after the 2.4.0.dev1 runs, which did not meet the acceptance rule: weather 0.24 -> 0.66 and web search 0.42 -> 0.56, but email 0.85 -> 0.52. Causes found in the runs: (1) S6 put every operation with no known unit in every plan, so the management operations of the email APIs (bounces, domains, streams), which consume nothing sold, became endpoints (SMTP2GO 56 paths against 8); now such an operation is listed only when a quota counts every request to the API; (2) S6 applied the no-number rule of quota and rate keys to plan names (Stormglass SG-100 written `sg_a`). Measured with three runs per development API against the same baseline (v2.4.0.dev0, D23 scorer). |
| D25 | Last development round (v2.4.0.dev3) | Decided 14 Dec by the author after the 2.4.0.dev2 runs (domain means email 0.71, web search 0.49, weather 0.62; mean 0.61). This is the last round before freezing: whatever its result, the version frozen is the best of dev0 to dev3 by the acceptance rule, which is read with the standard deviation of each domain in the baseline (the stricter reading, stated here because the rule did not say which). Causes found in dev2 and changes: (1) a MailerSend run was cut at the 64,000 output tokens of S6 (about 100 operations in 5 plans, each repeating its quota key), so a quota that every endpoint consumes is written once at plan level; (2) Linkup lost its operations: they had no unit and their paths were written with and without the method, so an operation is tied to a unit by any fact about its path, and both spellings are one operation; (3) scorer: Stormglass plans written "SG-100" did not match "sg_100", so plan names compare with any non-alphanumeric run as one separator (every run re-scored).  **Closed 14 Dec:** dev3 is the only version that meets the rule (email 0.85 -> 0.80 within 0.09, web search 0.42 -> 0.52, weather 0.24 -> 0.86; mean of the domain means 0.50 -> 0.73; 27/27 valid). The author froze it as v2.4.0 without re-running (only the version string changes), so its 27 runs are the development results of v2.4.0. Web search APIs without a plan ladder and with prices per operation in credits (Linkup 0.39, Parallel 0.32) stay as a limitation; no further round was opened. |
| D26 | Test set and modelling rules for the test references (v2.4.0 evaluation) | Decided 15 Dec by the author, after the independent explorations (D12) and the S1 runs and pools of the test APIs, before judging any pool or writing any test reference; no pipeline output beyond the S1 URL lists had been opened. (1) **Geocodio leaves the test set** (`split: excluded`): self-serve (Pay-as-you-go, Flex, Unlimited on dash.geocod.io / api.geocod.io) and Enterprise (Enterprise Flex, Enterprise Unlimited, On-Premises on dash.enterprise.geocod.io / api.enterprise.geocod.io) are two plan ladders bought separately, each with its own capacity, on the seed domain: multi-product under criterion 2 of `evaluation/apis.yaml`. Reported as a finding, like Mailgun; geocoding keeps two test APIs (Geoapify, Geocode Earth), the cut foreseen in the calendar. No S1 run was made for it. (2) **Endpoint = method + path (scope of C1).** Values of a parameter of one path (`engine` in SearchApi.io and SerpApi, a search depth, a model, an output format) are one endpoint; when the pages give them different costs, the endpoint's workload is the range (as Tavily search and Parallel processors in the development references). An operation on another path (SearchApi.io /api/v1/scrape) is another endpoint. Endpoints that consume no sold metric are not required by C1. (3) **Variants of one offer, extending the development conventions:** billing period - the plan carries the monthly price when one is sold, the yearly price goes to `extensions` whatever the default of the switch (MailerSend, SMTP2GO); currency - the one the rendered page shows by default to the browser used for the reference (Spain), others to `extensions` (AhaSend, Mailgun); speed or priority tiers sold with the same allowance (SearchApi.io Standard/Enhanced, SerpApi Best Effort/Ludicrous/Max) - the base tier is the plan, the others go to `extensions` like plan sizes; quantity tiers of one plan (Open-Meteo Professional 10M) - quantity 1 is the plan, the tiers go to `extensions`; plan sizes - smallest size (unchanged). Facts the HTML served without JavaScript does not hold (prices inside the Stripe iframe of Open-Meteo, the USD/EUR difference of Geoapify, switch-only values) stay in the reference by the rendered-page rule and are reported as S2 limitations in `sources.yaml` (`s2_losses`) and in the paper. |
| D27 | Third development phase (v2.5.0): the v2.4.0 test set becomes development | Decided 15 Dec by the author, after scoring and adjudicating the 24 test runs of v2.4.0 (8 APIs x 3, in series). The development/evaluation split of 14 Dec (9/9, then 9/8 after D26) left too few APIs to tune a domain-agnostic pipeline; the author judges it a design error of the study and it is reported as such in the paper. (1) **The 8 evaluation APIs of v2.4.0 become development APIs of v2.5.0** (`evaluation/apis.yaml`): Lettermint, Emailit, SearchApi.io, SerpApi, Open-Meteo, Weatherbit, Geoapify, Geocode Earth. Their v2.4.0 results stay in the paper as the held-out evaluation of v2.4.0 (the only one made before seeing them); they are never reported as evaluation of v2.5.0. Geocoding is no longer an unseen domain. (2) **Baseline of v2.5.0 = the v2.4.0 runs, not re-run**: 17 APIs x 3 runs (the 9 former development APIs from `runs/2.4.0.dev3`, frozen as v2.4.0 without re-running, D25; the 8 others from `runs/2.4.0`, scores after the D13 adjudication of commit 071f2af). Domain means (mean of API means): email 0.77 (sd 0.11, 5 APIs), web search 0.39 (sd 0.30, 5; with the D30 SearchApi.io and SerpApi references and the D31 and D33 scorer: SearchApi.io 0.38, SerpApi 0.02), weather 0.75 (sd 0.19, 5), geocoding 0.63 (sd 0.35, 2); mean of the domain means 0.63 (every baseline run re-scored with the D31 and D33 scorer); 50/51 valid (Emailit 2/3). (3) **Acceptance rule**: a round is kept if the mean of the domain means goes up, no domain drops more than its baseline standard deviation and (added 16 Dec, before any 2.5.0.dev1 run, because the domain deviations of 0.11-0.35 let one API fall by 0.25 unnoticed) no API drops more than 0.10 from its baseline mean. **At most three rounds** (2.5.0.dev0 to dev2); then the best round by this rule is frozen as v2.5.0, whatever its result. (Added 16 Dec, before any 2.5.0.dev2 run, because neither dev0 nor dev1 met the rule:) if no round meets it, v2.4.0 stays the frozen version and v2.5.0 is reported as a tuning attempt that did not meet its own rule, with its numbers. Every change is generic (no domain or provider words, D23); the version is 2.5.0.devN while it lasts. (4) **New evaluation set**: chosen after v2.5.0 is frozen (decision of the author), from APIs never run by any version, with the criteria 1-6 of `apis.yaml`, the seeded draw of 14 Dec and the D12/D15 protocol. Risk declared: choosing the set after tuning allows selection bias; the draw and criteria are written in `apis.yaml` before any of its S1 runs. |
| D28 | S2 drops `<template>` (v2.5.0.dev0) | Decided 15 Dec, first change of the v2.5.0 phase, found on SerpApi (development since D27): its pages hold seven `<main>` elements, six of them inside `<template>` (inert markup a browser never shows), so `clean_html` took the first, empty one and 77 of 188 pool pages kept a stub of 76 characters (pricing page included). `template` joins the removed tags. Checked on the 17 pools from the stored HTML before any run: only SerpApi gains text (77 pages); Stormglass S39 and S50 and Geocode Earth S15 lose 560-570 characters each, all of it inert (a GitHub notice and client-side templates). Applied to the pools with `evaluation/tools/reclean.py` (no download). |
| D29 | S2 copies visible frames into the rendered page (v2.5.0.dev0) | Decided 15 Dec, found on Open-Meteo (development since D27): every price is in a `<stripe-pricing-table>` whose iframe lives in its shadow root, and `page.content()` serialises neither, so the pipeline saw no price (plans 0.41, capacity 0.17 in v2.4.0). After rendering, the body of every visible child frame that lives in a shadow root, of at least 100 x 100 px and with at least 40 characters of text, is copied into the page after its outermost host element (`data-amint-frame`). Frames in the page itself stay out: a first version that copied them too (15 Dec, never committed to a pool) brought example pages of other sites (SearchApi.io, SerpApi), reCAPTCHA challenges and video players into 132 pages and was withdrawn. The reference already holds what a reader sees (rendered-page rule), so no reference changes. Applied to the existing pools with `evaluation/tools/rerender_frames.py`, which renders again only the pages that may hold such a frame (an empty custom element) and replaces a page only if a frame was copied into it, so the other pages keep the date they were judged on. Risk: a replaced page is fetched on a later date than its reference; each replacement is recorded in `index.json` (`frames_rerender`). |
| D30 | A word that is not a plan, followed by a volume, names a plan (v2.5.0.dev0) | Decided 15 Dec, found on Geoapify (development since D27): `is_volume_name` (D16) took any name of one word and a number for a size of the plans, so its plans API 10 to API 250 (separate cards, each with its own name, price and sign-up button) went to `extensions` and the run kept only Free and Custom (plans F1 0.21). Now a name is a size only when it is a volume alone ("10k", "5 million plan"), a volume followed by a word ("50,000 emails plan") or the name of another plan of the same API followed by a volume ("Basic 10k" when Basic is a plan). Checked on the plan names of the 51 v2.4.0 runs: only Geoapify (API 10-250) and SearchApi.io (Octo 500K, 1M, 2M, 5M) change; the Postmark volume names stay sizes. **Settled 15 Dec:** the SearchApi.io reference keeps Octo 500K as the plan and the other Octo cards as sizes (D26), while the Geoapify reference keeps each API card as a plan; both pages show separate cards, so the author chose one convention (a card with its own name, price and buy button is a plan; a size is chosen inside one card) and the SearchApi.io reference moved Octo 1M, 2M and 5M to plans (adjudication of 15 Dec, runs re-scored). |
| D31 | Scorer: an `api` segment before the version is part of the base URL | Decided 15 Dec, after the v2.4.0 runs of SearchApi.io, so declared as a change made after seeing results: generated `search` and reference `api/v1/search` are the same endpoint, as `v3/items/send` and `items/send` (D18). Endpoints compare without a leading `api/` followed by a version segment; `api/items` keeps its segment. Every baseline run re-scored: only SearchApi.io changes (0.26 -> 0.38). |
| D32 | Requests that cost money (v2.5.0.dev0, prompt of S6) | Decided 15 Dec from the v2.4.0 runs of Linkup and Parallel (workload 0.00 and 0.03): the facts held the price of each request of each endpoint, but S6 wrote `requests` 1-1 as the workload and the prices in `extensions`, and Linkup lost its pay-as-you-go plan. When a price per request (or per N requests) is given and no plan quota counts that endpoint in another unit, the money is the unit of the endpoint and the workload is the price of one request (per N divided by N: the only computation allowed, the same convention as the references); an option any account pays without a fee is a pay-as-you-go plan of price 0 and the money it receives each period its quota. Not changed: Weatherbit monthly prices, which the snapshot does not hold (switch only, an S2 loss declared in its `sources.yaml`). |
| D33 | Second round (v2.5.0.dev1) | Decided 16 Dec by the author after the 2.5.0.dev0 runs (17 APIs x 3, no failure). With the D33 scorer, domain means baseline -> dev0: email 0.77 -> 0.73, web search 0.41 -> 0.48, weather 0.75 -> 0.71, geocoding 0.63 -> 0.90; mean 0.64 -> 0.70. Not kept by the rule of D27: Emailit 0.86 -> 0.61 (two of its three runs kept 8 endpoints per plan instead of 14-16 and dropped the endpoints that have only a rate of their own). Causes found and changes: (1) **D32 had no effect**: the pricing extractor had no kind for a price paid per use, so Linkup's run held no price at all; new kind `usage_price` (price per use or per N uses of an operation), covered by the S6 citation check and named in the D32 rule; (2) Emailit: an endpoint with a rate or quota of its own goes in every plan the fact applies to; (3) SerpApi wrote one endpoint per value of `engine` (`search.json?engine=...`): S5 drops the query string and a response-format suffix of every endpoint, and the scorer does the same (as D26 for the references; every run re-scored: SerpApi baseline 0.05 -> 0.11, dev0 0.01 -> 0.19); (4) SerpApi's Cloud slider came out as plans Cloud 10M, 11M...: the extractor writes a volume chosen inside one offer (slider, dropdown, quantity) in `context`, with the offer's name without it, and keeps separate cards as separate plans (D30); (5) Open-Meteo's unit: the page writes "API calls" and `prefer_written_units` only took one-word names, so `requests` won; a name of several words gives its last word. |
| D34 | Third and last round (v2.5.0.dev2) | Decided 16 Dec by the author after the 2.5.0.dev1 runs (17 APIs x 3, no failure). With the D33 scorer and the D30 SerpApi reference, domain means baseline -> dev0 -> dev1: email 0.77 -> 0.73 -> 0.72, web search 0.39 -> 0.59 -> 0.56, weather 0.75 -> 0.71 -> 0.73, geocoding 0.63 -> 0.90 -> 0.88; mean 0.63 -> 0.73 -> 0.72. Neither round meets the per-API condition: dev0 Emailit 0.86 -> 0.61; dev1 MailerSend 0.89 -> 0.61 and Tavily 0.85 -> 0.72. Causes and changes: (1) one MailerSend run was cut at the 64,000 output tokens of S6 (its YAML does not parse, F1 0; the other two 0.93 and 0.89): a cut answer now gets one fresh attempt with an instruction to write the same Datasheet in compact form (no descriptions, fact ids only), recorded as `compact_retry` in `validation.json`; (2) the dev1 rule for endpoints with a rate of their own added Tavily's private-beta `agent/jobs` endpoints, which the reference leaves out: the rule does not hold for an endpoint that its facts say is not generally available (beta, private, preview, on request), which goes to `extensions`; (3) SerpApi reference: its pricing table shows Cloud 1M..54M as rows with their own price and "Get started" button, so by D30 they are 54 plans, not sizes (adjudication of 16 Dec; SerpApi re-scored: baseline 0.11 -> 0.02, dev0 0.19 -> 0.77, dev1 0.16 -> 0.70). Risk declared: 54 of the 63 SerpApi plans are Cloud rows, so that table weighs heavily on its F1. |
| D35 | Fourth round (v2.5.0.dev3): the three-round cap of D27 is extended by one, the last | Decided 16 Dec by the author after the 2.5.0.dev2 runs, so declared as a change of the protocol made after seeing results. Rounds baseline -> dev0 -> dev1 -> dev2 (mean of domain means / mean of API means): 0.63/0.64 -> 0.73/0.70 -> 0.72/0.70 -> 0.72/0.69; APIs that drop more than 0.10: none, 1 (Emailit), 3 (MailerSend, Emailit, Tavily), 4 (MailerSend, Postmark, Emailit, World Weather Online). No round met the rule. Diagnosis: dev1 fixed what it aimed at (Emailit 0.61 -> 0.76, SearchApi.io, Open-Meteo, WeatherAPI.com) and lost on two APIs for causes that were found: one MailerSend run cut at the output limit (the other two 0.93 and 0.89) and Tavily's private-beta endpoints; dev2 fixed both but its new sentence in the S6 prompt coincided with MailerSend writing 86-92 endpoints per plan in all three runs (0.23). dev3 = the code and prompts of dev1 plus: (1) the compact retry of a cut Datasheet (D34); (2) the private-beta rule moved from the prompt to code: rate and quota facts of one endpoint whose context says it is not generally available (beta, private, preview, waitlist, on request) are left out of the facts S6 models (`restricted_left_out` in `validation.json`); the S6 prompt is the one of dev1. Same acceptance rule (D27). This is the last round: if dev3 does not meet the rule, the author chooses between v2.4.0 (the rule) and the round with the highest mean (dev0), and the paper states which and why. |
| D36 | Phase v2.6.0: structural decisions of S6 moved to code (v2.6.0.dev0, from 2.5.0.dev3) | Decided 16 Dec by the author after the 2.5.0.dev3 runs (17 APIs x 3, no failure; means 0.72/0.70; MailerSend 0.89 -> 0.64 and Lettermint 0.60 -> 0.49 fail the per-API condition). Four rounds of prompt changes stayed at 0.72-0.73: what is left is the variance of S6 (MailerSend lists its ~90 management operations in about one run of three, with any of the prompts of dev1 to dev3; so the dev2 sentence was not its cause, as first thought), and a prompt change moves APIs it was not meant for. Two changes in code, checked offline on the 204 runs of 2.5.0.dev0-dev3 before any API call: (1) **convention C1 in code** (`prune_endpoints`): in a plan that sells a unit other than requests, an endpoint that only spends requests (no fact gives it a price, a consumption, a quota or a rate; the Datasheet gives it no workload in a sold unit and no limit of its own) is removed, the general quota and rate staying under `/*`; offline it changes only the runs where S6 listed every operation (MailerSend dev2 0.23 -> 0.80, dev3 0.64 -> 0.85) and nothing else in dev0 and dev1; (2) **central candidate**: S6 writes 3 Datasheets from the same registry, prunes each and keeps the one with the highest mean agreement with the others (F1 of the scorer between candidates; valid candidates first); offline, taking the 3 runs of each API as stand-ins for 3 candidates, the central one beats the mean of the runs by 0.015-0.023 in dev0, dev2 and dev3 (a proxy: real candidates share S1-S5, so the gain may be smaller). Cost: S6 three times per run. Protocol, fixed before any run of this phase: targeted test first, S6 only, on the registries of the 2.5.0.dev3 runs of the APIs these changes are for (`evaluation/tools/regenerate.py`, outputs in `evaluation/runs_s6/`, apart from the study); then one full round on the 17 APIs with the same acceptance rule (D27) against the v2.4.0 baseline; at most two full rounds in this phase. |
| D37 | One plan with a negotiated price (v2.6.0.dev1, code) | Decided 17 Dec after the targeted S6 test of D36 (9 APIs, S6 only on the 2.5.0.dev3 registries, `evaluation/runs_s6/2.6.0.dev0/`: MailerSend 0.64 -> 0.86, Linkup 0.51 -> 0.61, SerpApi 0.62 -> 0.70, Parallel 0.48 -> 0.56; Postmark, World Weather Online, Emailit, Lettermint, Open-Meteo within 0.04). Emailit writes its negotiated plan twice (Contract on the pricing page, Custom in the documentation), Lettermint as Custom and Enterprise; no reference has more than one plan with a `custom` price. After pruning, if several plans have price `custom`, the one named on the seed page is kept (then the one with more facts) and the others are removed (`pruned` in `validation.json`). Checked offline on the real candidates of the targeted test: Emailit 0.77 -> 0.83, Lettermint 0.47 -> 0.50, others unchanged; on 2.5.0.dev2-dev3 it costs Geoapify 0.01-0.02 (its Custom plan and its dedicated server are two offers). Three other plan rules (names only cited, names joined with \"and\", names only on translated pages) were tried offline and dropped: they changed no final Datasheet. Lettermint stays weak: S6 leaves its ~40 Team API endpoints, each with a rate of its own, out of the self-serve plans; fixing it would mean adding endpoints in code, not done in this phase. |
| D38 | Scorer: a describing parenthesis is not part of a plan name | Decided 17 Dec, after seeing results, so declared as such: Open-Meteo's page names its negotiated plan \"API Enterprise (50 million API calls)\" on the Stripe card and \"API Enterprise\" in the table; the reference uses the second, S6 often the first, and every endpoint and workload of that plan was then counted twice wrong. A generated plan whose name without a final parenthesis is a reference plan that no generated plan already names takes that name; a parenthesis that tells two plans apart (API Professional and API Professional (10 million calls)) is kept. Every baseline and 2.5.0 run re-scored offline: only Open-Meteo changes (2.5.0.dev3: two runs 0.28 -> 0.43 and 0.42 -> 0.55). |
| D39 | v2.6.0 frozen | Decided 17 Dec by the author after the 2.6.0.dev1 runs (17 APIs x 3, no failure, 51/51 valid), the first round that meets the whole rule of D27 against the v2.4.0 baseline: domain means email 0.77 -> 0.77, web search 0.39 -> 0.63, weather 0.75 -> 0.77, geocoding 0.63 -> 0.87; mean of the domain means 0.63 -> 0.76 (mean of API means 0.64 -> 0.74); no domain drops more than its baseline standard deviation; no API drops more than 0.10 (largest: Lettermint 0.60 -> 0.52, MailerSend 0.89 -> 0.83, Geocode Earth 0.87 -> 0.84). Frozen as v2.6.0 without re-running, as v2.4.0 in D25: only the version string changes, so the 51 runs of 2.6.0.dev1 are its development results. The phase used two full rounds of the five allowed by D27, D35 and D36 together (2.5.0 dev0-dev3 and 2.6.0.dev1) plus a targeted S6-only test; the rounds and their numbers are reported in docs/evaluation.md. Weakest APIs and known causes, for the paper: Linkup 0.50 and Parallel 0.60 (workload in money, extraction variance), Open-Meteo 0.50 (plans and prices inside the Stripe frame partly missed by extraction), Lettermint 0.52 (rates stated for groups of operations described in words), SearchApi.io 0.58 and SerpApi 0.61 (endpoint parameters, plan tables). Next: the new evaluation set (APIs never run by any version, at least one new domain), fixed in `evaluation/apis.yaml` before any run. |
| D40 | Evaluation set of v2.6.0 | Decided 18 Dec by the author, after freezing v2.6.0 (D39) and before any exploration, S1 run or pipeline output of these APIs. The 0.76 of v2.6.0 comes from the 17 APIs it was tuned on (D27-D38, many changes motivated by one API), and the only held-out result so far is v2.4.0 (0.53), so v2.6.0 needs APIs it has never seen. (1) **Set: one API per domain**, never run by any version: SendLayer (email), WebSearchAPI.ai (web search), Xweather (weather) and one geocoding API (below). Criteria 1-6 of `evaluation/apis.yaml` unchanged; candidates screened on 18 Dec on each provider's pricing page and one documentation page; those left out and why are written in `apis.yaml`. Only geocoding had two passing candidates; Maps.co was drawn with `random.Random(20261218)` and Geocodify was the reserve. The exploration of Maps.co found no limit figure outside its plans and home pages (criterion 3), so **Geocodify replaced it** the same evening, before any S1 run; the evaluation set is SendLayer, WebSearchAPI.ai, Xweather and Geocodify. SERPHouse, first chosen for web search, failed criterion 6 when its pricing page was read (\"60 Concurrency\" on every plan) and was replaced before any exploration. A new image domain (Unsplash, Pexels) was considered and dropped: both are free APIs with no price (criterion 1). (2) **Protocol**: D12/D15 as in the v2.4.0 evaluation - independent exploration committed before S1, S1 x3, pool, judgement, reference, independent review, three runs in series with v2.6.0, score, adjudication (D13). No change to `src/` or `prompts/` until the four are scored; a fault found here is reported, not fixed (as SerpApi's S2 fault in v2.4.0). (3) **Reporting**: results per API, descriptive; with one API per domain no domain mean is computed, and the acceptance rule of D27 does not apply (this is not tuning). Risk declared: four APIs is a small held-out set, chosen after tuning. Xweather's offer depends on the visitor's region (D26: the reference follows the page as rendered from Spain). |
| D4 | Extra blocks of the v1 generator (`shared_limits`, `cooling_period`, `segmentation`, `extra_fields`) | Drop them (not in the 0.3 spec), or add them to the spec |
