---
name: ground-truth
description: Build the ground truth (reference sources and reference Datasheet) of one API for the A-MINT4API evaluation, following decisions D12-D15 - independent browser exploration before any S1 run, pooling, judgement, reference, independent review, adjudication. Use for any new API of any domain.
---

# Ground truth of one API (D12-D15)

Domain-agnostic: the same procedure for any API. Worked example: `evaluation/references/ahasend/`.
Criterion: `evaluation/references/README.md`. Conventions C1-C3: `docs/architecture.md` (D13).

## 0. Before starting
- The API is in `evaluation/apis.yaml` (slug, seed_url, domains, split) and no S1 run, pool or
  pipeline output exists for it. If one exists, stop and tell Daniel.
- Check single product: one plan ladder bought per account. Several ladders bought separately =
  multi-product (out of scope, recorded as a finding).

## 1. Independent exploration (before any S1), with Claude in Chrome
Output: `evaluation/references/<api>/exploration.yaml` (format of `ahasend/exploration.yaml`),
committed by itself (`docs(eval): add independent exploration of <Name> (D12)`) before any S1.
- Pricing page rendered: move every control (volume sliders through every position, currency and
  billing switches), read collapsed FAQ answers, tooltips (hidden elements referenced by
  `aria-describedby`), comparison tables with icons. Animated numbers: wait ~2 s after each move.
  Also fetch the HTML without JavaScript and record in `pricing_page_variants` what differs (that is
  what S2 may miss).
- List every URL of the sitemaps (and `llms.txt`); exclude by path blog, changelog, release notes,
  roadmap, comparison pages and translations; fetch the rest from the page context
  (`fetch` with `credentials:'omit'`) and screen with a numeric/limit pattern after dropping lines
  repeated on many pages; read candidates.
- Read facts as the **rendered page** shows them. Markdown copies for agents (`.md`, `llms.txt`) are
  pages of their own, never a substitute: a fact only in the source code or in a hidden OpenAPI
  block does not count.
- Check whether the operation paths appear in the text of the HTML served without JavaScript (if
  not, S2 loses them; record it).
- Record `product_structure`, `scope`, `not_included_on_purpose`, `conflicts_seen`, and per URL its
  tier (A/B), essential (A only) and facts.

## 2. S1 x3 and pool (Daniel runs, or you run if he asks)
    .venv\Scripts\python.exe -m amint4api.cli discover <api> --crawl     (x3)
    .venv\Scripts\python.exe -m amint4api.cli pool <api> --name <YYYY-MM-DD>
    .venv\Scripts\python.exe evaluation/tools/retry_failed.py <api> <YYYY-MM-DD>
Commit runs and pool (`docs(eval): add <Name> S1 runs and pool (D12)`). Do not open S1 outputs
except the URL lists needed to judge the pool.

## 3. Judgement: `evaluation/references/<api>/sources.yaml`
Every URL of the pool is either a source (tier, essential, in_snapshot true/partial/false,
categories, facts) or in `excluded_after_reading` with its reason. Compare the snapshot Markdown with
the rendered page for pages where they may differ (`in_snapshot: partial`; S2 losses in `s2_losses`:
slider-only values, pages rendered in another language, paths only in rendered HTML). Essential is
judged on tier-A kind facts. Report RQ1a: per S1 run, essential and tier-A pages found.

## 4. Reference Datasheet: `evaluation/references/<api>/datasheet.yaml`
Format and header of `ahasend/datasheet.yaml`. Rendered-page rule; one locale and currency (the
page default as rendered for the browser used, Spain); plans at their smallest size, other sizes in
`extensions`; D26 - monthly price on the plan when sold (yearly to `extensions`, whatever the switch
default), base speed/priority tier on the plan (other tiers to `extensions`), quantity 1 of a plan sold
by quantity (tiers to `extensions`), endpoint = method + path (parameter values are one endpoint, cost
differences as a workload range); facts missing from the HTML without JavaScript are S2 losses; C1 (every endpoint that
consumes a sold metric listed), C2 (`max` only when a page states the total in the consumed unit),
C3 (add-on allowances as quotas); `window_type` only where a page states the reset (0.3 allows
rolling, fixed_utc_midnight, fixed_billing_cycle). Validate with the pipeline's own validator and
count the scored elements with `amint4api.score.flatten`.

## 5. Independent review
Build `..\revision_<api>\` and its zip like `..\revision_ahasend\` (00_PROMPT.txt adapted, datasheet,
sources, `paginas/` with every source's snapshot text plus rendered or translated versions where they
differ, `reglas/`). Daniel gives it to another model (ChatGPT). Triage every finding in
`references/<api>/review_<date>.md` (accepted / rejected, with the page that decides). Commit
datasheet, sources and review together before any run.

## 6. Runs, score, adjudication
    .venv\Scripts\python.exe -m amint4api.cli run <api> --pool <YYYY-MM-DD> --discovery-from <S1a>,<S1b>,<S1c>     (x3)
    .venv\Scripts\python.exe evaluation/tools/score_all.py <api> <version>
Check every false positive and negative against the pages; only factual errors of the reference are
corrected (D13), in `adjudication_<date>.md`. Report validity apart from RQ1. Add the API's section to
`docs/evaluation.md`.
