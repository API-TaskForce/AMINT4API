# Evaluation protocol

## RQ1: quality of the generated Datasheet

`python -m amint4api.cli score <api>` compares the latest generated Datasheet with
`evaluation/references/<api>/datasheet.yaml` and writes
`evaluation/scores/<pipeline-version>/<api>/<run-id>.json`.

Both documents are flattened into sets of elements and compared block by block (precision,
recall, F1, and a micro average over all blocks). Key names are not compared: an element is
what the Datasheet says, not how it names it. Blocks, normalisation rules and what is not
scored are defined in `src/amint4api/score.py`; the same rules apply to every API.

| Block | Element |
|---|---|
| plans | (plan, price) |
| capacity | (plan, unit, value, period), for every quota a plan reaches at any level |
| overage | (plan, unit, price, units covered) |
| window | (plan, unit, value, window type), only quotas that state one |
| max_power | (plan, endpoint, value, period); a plan rate counts for `*`, an alias rate for its endpoint |
| endpoints | (plan, endpoint), every path but `*` |
| workload | (plan, endpoint, unit, max), only workloads with a maximum |

Not scored: `type` (decision D11) and `extensions`. The `conflicts` blocks are only counted.

Notes for the paper:

- Elements are expanded per plan, so a limit shared by every plan counts once per plan.
- False positives are adjudicated against the snapshot (pooling, as for the source list). Only
  factual errors of the reference are corrected (a value a page states that the reference
  missed or got wrong), with a dated note in its header; modelling choices made blind are not
  changed. Every score is then recomputed. Record: `references/<api>/adjudication_<date>.md`.
- Elements that the reference's own `conflicts` leave open are listed in `scoring.exclude` and
  count as neither hit nor miss.

## Development log (MailerSend only)

| Iteration | Commit | Generate run | P | R | F1 | Change |
|---|---|---|---|---|---|---|
| 1 | e30e0f3 | 20261209T181732Z-generate | 0.66 | 0.23 | 0.34 | first valid Datasheet |
| 2 | ff3a78c | 20261209T184400Z-generate | 0.54 | 0.75 | 0.63 | S4 re-run (parameters, purchasable volume, UTC midnight); S5 vote and no window conflicts; S6 plan-wide facts. `git_dirty` is true only because `evaluation/scores/` was untracked (excluded since) |

Scores in this table are against the reference as it was when each run was scored; after an
adjudication every run is re-scored with `score <api> --all`.

Re-scored on 9 Dec (evening) against the final development reference (adjudication 1,
conventions C1 and C2, completed `scoring.exclude`) and the final scorer (unit and alias
alignment; the endpoint level matches the same rate in any alias of that endpoint):

| Iteration | Commit | Generate run | P | R | F1 | Change |
|---|---|---|---|---|---|---|
| 1 | e30e0f3 | 20261209T181732Z | 0.70 | 0.20 | 0.31 | first valid Datasheet |
| 2 | ff3a78c | 20261209T184400Z | 0.66 | 0.77 | 0.71 | S4 re-run; S5 vote, no window conflicts; S6 plan-wide facts |
| 3 | 19fb91e | 20261209T191244Z | 0.80 | 0.91 | 0.85 | S6: units with channel; channel endpoints only where the plan has the channel |
| 4 | 91425c4 | 20261209T192332Z | 0.95 | 0.84 | 0.89 | S4: no deduced reset; S6: workload max only in consumed units, no computed totals |

Caveats for the paper:
- One run per iteration: part of each difference is run-to-run variance. Example: the WhatsApp
  bundles are quotas in iteration 3 and are missing from `capacity` in iteration 4 (18 elements)
  with no change that explains it.
- The reference and the scorer were also settled during these iterations (C1, C2, alias
  matching), always on the development API and before any evaluation reference.
- Remaining errors of iteration 4: WhatsApp bundles not in `capacity` (18 FN); `max: 500`
  email objects written as emails (3 FP); the stated total of 35,000 not produced (3 FN);
  `max: 10` WhatsApp messages deduced from recipients (3 FP).

Iteration 5 (exception to D14, decided by the author on 9 Dec): the error "500 objects as
500 emails" is generic (any batch endpoint has containers holding units of another metric).
Cause: S4 extracted 500 `email objects` and 35,000 `emails per request` correctly, but S5's
canonical names joined both into `emails`, and the page vote chose 500. Fix: canonical names
keep containers and recipients apart from the unit; a conflict whose values never share an
original metric (`metric_split`) is not voted and S6 picks by unit. S4 unchanged, so only
merge and generate are re-run.

Result of iteration 5 (4220eeb, 20261209T194755Z-generate): P 1.00, R 0.67, F1 0.80. The fix
works (bulk `max: 35000` emails; no `500 emails`; no WhatsApp `max: 10`), but S6 put the
verification endpoints and the WhatsApp add-on allowances in `extensions` (43 FN), which it had
modelled as endpoints and quotas in earlier runs from the same kind of facts. The S6 prompt
never stated conventions C1 and C3, so each run chose. Iteration 6 states them in the prompt
(generate only).

Iteration 6 (6ed2e36, three `generate` runs on the same registry 20261209T194558Z-merge):
F1 0.87, 0.94, 0.95 (mean 0.92 ± 0.04). C1 and C3 hold in the three runs, but each run
misplaces different facts: they are cited, yet only in a description or in `extensions`
(only 4–15 of 367 facts are not cited at all, none of them behind an error).

Iteration 7, attempt 1 of at most 2 (decided by the author): placement checks in code in the
S6 validator, sent back through the correction loop: (a) a rate with no condition and an HTTP
endpoint must be modelled at that endpoint in `max_power`; (b) a total stated in the consumed
unit must be the workload `max` (a fact of the plan wins over one without plan); (c) a
workload `max` may not come from a count of containers or recipients. Canonical contexts: a
remark on how a limit is shared is not a condition. Checked on the three Datasheets of
iteration 6: every message points at a real error, and none is a false alarm. Not caught:
endpoints missing in one plan when their facts are tied to a reputation state.

Result of attempt 1 (e67b682, merge 20261209T202354Z, three `generate`): F1 0.96, 0.95, 0.97
(old scorer), with 1–2 correction rounds each. Workload 13/0/0 in the three runs. Remaining:
Starter and Professional priced at 28 and 88 in two runs (the price per month of yearly
billing, shown on plan cards next to "billed yearly" and extracted with no context), and a
global under-review alias that repeats the global rate (60/min).

Attempt 2 (last): S5 relabels a price per month with no context that is exactly a twelfth of a
yearly price on the same page as `billed_yearly_per_month`, when the plan has another price per
month (on this registry: Starter 28 and Professional 88). Scorer: an alias whose only rate
repeats the rate of its endpoint or of `*` is ignored on both sides (an alias exists to state a
different limit). With this scorer, attempt 1 scores 0.98, 0.96, 0.98.

Result of attempt 2 (2063b21, merge 20261209T204641Z, three `generate`): F1 0.92, 0.95, 0.98
(0.95 ± 0.03). The price relabelling works (plans 5/0/0 in the three runs). Two new errors:
(1) a bug in placement check (a): a rate stated for "email endpoints" (F240, 120/min, two
paths, no plan) was demanded on the bulk endpoint, which has its own rates per plan; one run
never converged (invalid after 5 rounds) and two added a 120/min alias to bulk (5 FP each);
(2) an endpoint whose requests are not counted (`v1/api-quota`, workload 0) was added as a
consuming endpoint (10 FP in two runs). Fixed without a new development run: the check now
lets a fact about one endpoint, or about one plan, win over a fact naming several endpoints or
no plan (as check (b) already did); the C1 sentence of the prompt says that an endpoint that
consumes nothing is not added for that reason. On the three Datasheets of attempt 1 the
corrected check raises no message.

End of development on MailerSend. Across attempts 1 and 2 the six runs score between 0.92 and
0.98; what is left is run-to-run variance, not a systematic error. The pipeline is frozen as
v2.0.0 with these two fixes; the three full runs of v2.0.0 on MailerSend are its measurement.

## Measurement of v2.0.0 on MailerSend

Three runs of `python -m amint4api.cli run mailersend --pool 2026-12-09`. The pool is the
snapshot of 9 Dec; pages found by a run and missing from it are added on the same date.
Caveat: the reference was written from the pages of the reference source list; facts on a
page added to the pool later are not in it (pooling limitation).

| Run | P | R | F1 | Cost | Time | Discovery recall (essential) | Pages added to pool |
|---|---|---|---|---|---|---|---|
| 20261209T211514Z-run | 0.84 | 1.00 | 0.92 | $0.41 | 551 s | 17/19 | 15 |
| 20261209T212433Z-run | 0.96 | 1.00 | 0.98 | $0.44 | 569 s | 18/19 | 16 |
| 20261209T213408Z-run | 0.92 | 0.95 | 0.94 | $0.34 | 415 s | 16/19 | 0 |
| Mean ± sd | | | 0.94 ± 0.03 | $0.40 | 512 s | | |

Scored with the scorer of v2.0.1 (fix of the redundant-alias rule). Runs 2 and 3 are marked
`git_dirty` only because run 1 appended pages to the snapshot; their code is the tagged v2.0.0.
Errors left: WhatsApp allowances given to plans without WhatsApp and account-level WhatsApp
limits (250/day, unlimited) written as quotas (run 1: 22 FP; run 2: 6 FP); in run 3 the
120/min email rate as a global rate, the verification list endpoint missing, a `max: 1` email
workload, and no Starter/Professional price (S1 did not find the page with the yearly price, so
the yearly-per-month relabelling had nothing to compare with).

## Evaluation APIs (v2.1.0)

### Mailgun (2026-12-10)

Protocol D15: exploration (352c4b4) → `discover --crawl` ×3 → `pool` (442 URLs, 5 only from the
exploration; 33 help-centre pages answered HTTP 403, 28 recovered with
`evaluation/tools/retry_failed.py`) → judgement and reference (draft ed535c8, independent review
`references/mailgun/review_2026-12-10.md`, f36291c) → `run --pool 2026-12-10 --reuse-discovery`
×3 → `evaluation/tools/score_all.py mailgun 2.1.0` → adjudication (no change).

Discovery recall (RQ1a), each S1 run against the judged pool: essential 9/11, tier A 12/15,
tier B 8–10/14. The two essential pages missed by every run (S438 billing period, S439 forwards
rate) come only from the exploration.

| Run | Valid | P | R | F1 | Cost (S1 + run) | Time |
|---|---|---|---|---|---|---|
| 20261210T100109Z | no | 0.30 | 0.31 | 0.30 | $0.41 | 10.5 min |
| 20261210T100913Z | no | 0.21 | 0.08 | 0.11 | $0.46 | 12.7 min |
| 20261210T101853Z | no | 0.15 | 0.14 | 0.14 | $0.43 | 11.4 min |

F1 0.19 ± 0.10. Notes for the paper:
- Validity 0/3: a validator bug (family path required for a family-level rate) invalidates every
  run; the YAML is scored anyway and validity is reported apart. Not fixed in this evaluation.
- Main causes: plans of other Mailgun products (Inspect, Optimize) merged into the Datasheet,
  including a plan name shared across products (Basic); path granularity (family vs operation);
  unit `messages` vs `emails`; no `fixed_billing_cycle` (its page was never discovered); run-to-run
  variance (run 2 lost Foundation and Scale).
- Sensitivity (declared, not the official score): with `messages` read as `emails` and `<x>` as
  `{x}`, F1 0.33, 0.17, 0.24 (0.25 ± 0.08).

### Postmark (2026-12-10)

Monoproduct control (recorded in `exploration.yaml` before the S1 runs). Protocol as Mailgun,
with one deviation: the three S1 runs (7680c5d) ran while the exploration was being done and the
exploration was committed after them (9d994ca); the S1 outputs were not opened before. Pool: 172
URLs, 6 only from the exploration; 71 pages answered HTTP 429, 70 recovered. Reference reviewed
by ChatGPT (`references/postmark/review_2026-12-10.md`, 37 findings), committed in 9f63bfc.

Discovery recall (RQ1a): essential 14/16, 14/16, 15/16; tier A 20–21/26.

| Run | Valid | P | R | F1 | Cost (S1 + run) | Time |
|---|---|---|---|---|---|---|
| 20261210T111619Z | yes | 0.76 | 1.00 | 0.86 | $0.25 | 5.1 min |
| 20261210T112035Z | yes | 0.38 | 0.47 | 0.42 | $0.27 | 5.1 min |
| 20261210T112451Z | yes | 0.55 | 0.35 | 0.43 | $0.26 | 5.0 min |

F1 0.57 ± 0.25 (sensitivity `messages`≡`emails`: 0.60 ± 0.23). Adjudication: no change.
Notes: run 1 is close to the development level; runs 2 and 3 lose single-send endpoints (`email`,
`email/withTemplate`; run 3 keeps only `email/bulk`), and run 2 writes `messages` as the unit.
No product mixing; the remaining false positives are modelling choices (daily `unlimited`,
5-million tier as a plan) and the status-page rate.

## Second development phase (D16, from 2026-12-13)

Development APIs: MailerSend, Postmark (evaluation until 2026-12-13; its v2.1.0 runs are seen)
and SMTP2GO. Evaluation APIs: AhaSend, Lettermint, Emailit, not run until v2.2.0 is frozen.
One run per development API and iteration; every change is generic (D14, D16).

### SMTP2GO reference (2026-12-13)

Exploration 8523aff (before the S1 runs) → `discover --crawl` ×3 + `pool` (27a6d64; 93 URLs, 4
HTTP 403 recovered) → judgement and reference, reviewed by ChatGPT (41 findings,
`references/smtp2go/review_2026-12-13.md`) → bb434ec. First reference under the README rule of
2026-12-13 (the rendered page wins); `sources.yaml` marks `in_snapshot` so that S2 losses can be
told apart. Adjudication after iteration 0 (2df8b7c): subaccount/add rate, 50 per hour (S28).

| Iteration | Version | API | Run | P | R | F1 | Cost (S1 + run) | Change |
|---|---|---|---|---|---|---|---|---|
| 0 | 2.2.0.dev0 | SMTP2GO | 20261213T133710Z-run | 0.39 | 0.19 | 0.26 | $0.20 | none (code of v2.1.0) |
| 1 | 2.2.0.dev1 | SMTP2GO | 20261213T152516Z-run | 0.39 | 0.18 | 0.25 | $0.10 (S1 reused) | iteration 1 |
| 1 | 2.2.0.dev1 | Postmark | 20261213T152822Z-run | 0.37 | 0.71 | 0.48 | $0.16 (S1 reused) | iteration 1 |
| 1 | 2.2.0.dev1 | MailerSend | 20261213T142858Z-run | 0.81 | 0.93 | 0.87 | $0.46 (full S1) | iteration 1 |
| 2 | 2.2.0.dev2 | SMTP2GO | 20261213T154227Z-run | 0.50 | 0.43 | 0.46 | $0.11 (S1 reused) | iteration 2 |
| 2 | 2.2.0.dev2 | Postmark | 20261213T154647Z-run | 0.20 | 0.65 | 0.30 | $0.19 (S1 reused) | iteration 2 |
| 2 | 2.2.0.dev2 | MailerSend | 20261213T155320Z-run | 0.93 | 0.93 | 0.93 | $0.40 (full S1) | iteration 2 |
| 3 | 2.2.0.dev3 | SMTP2GO | 20261213T173852Z-run | 0.58 | 0.47 | 0.52 | $0.10 (S1 reused) | iteration 3 (0.36 before D18) |
| 3 | 2.2.0.dev3 | Postmark | 20261213T174241Z-run | 0.62 | 1.00 | 0.76 | $0.16 (S1 reused) | iteration 3 |
| 3 | 2.2.0.dev3 | MailerSend | 20261213T174645Z-run | 0.99 | 0.92 | 0.95 | $0.35 (full S1) | iteration 3 |

Iteration 0, causes (from `registry.json`):
- S2 without JavaScript: Starter $10 and Premier $75 (template values of the raw HTML); no Free
  plan (its card exists only in the rendered page, so no price fact and S6 drops the plan,
  although its quotas F032–F034 were extracted); endpoint paths lost in the Markdown of the
  JavaScript reference pages (named by title: "add a new api key", "send-email-batch").
- S5: the sizes of a plan (Starter 10K, 10K–50K, 50K) merged as a tied conflict, so the Starter
  quota left `capacity`.
- S6: SMS quotas (F027, F029, context account state, no plan) and `sms/send` sent to
  `extensions` ("no plan allowance for SMS units"), applying the exception of the scope rule.

Iteration 1 (2.2.0.dev1), generic changes:
- S5 `mark_plan_sizes`: a quota of one plan whose values lie in a stated range of sizes is not a
  contradiction; its smallest size is `chosen` and the sizes go to `plan_sizes`.
- S6 prompt: `plan_sizes` rule; the scope rule covers every unit the API sells, and a quota with
  no plan is itself an allowance of its unit; a context that only states the normal state of the
  account (approved, fully activated, verified) is not a condition.
- S6 validation `coverage_errors`: every price, overage, quota and rate fact must be cited
  somewhere in the Datasheet (blocks, `conflicts` or `extensions`).

Iteration 1, results. Mean F1 0.53 (SMTP2GO 0.25, Postmark 0.48, MailerSend 0.87); stopping rule
not met. The first SMTP2GO and Postmark attempts failed at once: `--reuse-discovery` looked for the
S1 runs under the current version only (cdd0c0f fixes it). The MailerSend run did not reuse S1
(no `--pool`), so it added pages S182+ to its 2026-12-09 snapshot.
- The iteration 1 changes did not act on SMTP2GO: `mark_plan_sizes` fired 0 times in the three
  APIs (the Starter values 10K and 50K carry no range in the fact; the range 10K–5M is stated in
  another fact, F026), and `coverage_errors` passed because S6 cites the stranded facts in
  `extensions`. It fired only in MailerSend (12 facts placed in the next round).
- SMTP2GO, 63 false negatives: about 30 come from facts that exist but S6 left in `extensions`
  (Free plan: F032, F033 with no price fact, 18 FN; SMS F023/F028, 9 FN; daily 1,000 before
  activation F027/F029, 3 FN); about 25 from S2 without JavaScript (endpoint paths, the
  email/search rate, Starter $15, Premier custom); the rest from plan sizes.
- Postmark: volume tiers became plans (`fifty_thousand_plan`, `five_million_plan`, 22 FP); the
  unit is written `messages` while the reference uses `emails`, and `align_units` does not join
  them (no common token), so the Free quota and the batch workloads count twice; Basic, Pro and
  Platform get "unlimited per day" instead of 10,000 per month.

Iteration 2 (2.2.0.dev2), generic changes, each tried offline on the three iteration-1 outputs:
- S5 `mark_plan_sizes`: the range of sizes may come from another quota fact of the same metric and
  period (same plan or no plan), and values written with different words may be sizes. Offline it
  fires on SMTP2GO only (F042 Starter → 10K; on iteration 0, F041 and F038), none on MailerSend or
  Postmark.
- S6 validation `free_plan_errors`: a plan that the facts call free and give an allowance to (no
  context) must be in `plans` (price 0). Offline it fires on SMTP2GO only.
- Tried and discarded: forcing every quota or rate of a consumption unit out of `extensions`.
  Offline it would have pushed MailerSend trial and sandbox quotas, verification credits and
  Postmark's volume-named "plans" into the blocks (more FP), so it did not generalise.

Iteration 2, results. Mean F1 0.56 (SMTP2GO 0.46, Postmark 0.30, MailerSend 0.93); stopping rule
not met. MailerSend has no pool (built before D15), so each run repeats S1; this one wrote a new
snapshot, `snapshots/mailersend/2026-12-13`.
- SMTP2GO: capacity 13 of 15 (was 1); the Free plan is in `plans` (the validator fired once).
  `mark_plan_sizes` fired 0 times in this run (S4 gave no conflicting Starter values), and the
  Starter price is still the raw-template $10. Almost every remaining false negative is an
  endpoint path or a rate of a JavaScript reference page (S2).
- Postmark (the changes did not act on it): three causes, measured offline on the iteration-2
  output. (1) The canonicalizer named the unit `messages` (the example word of its own prompt)
  while the pricing and quota facts say "emails"; the scorer does not align them. Renaming alone:
  F1 0.30 → 0.40. (2) A rate of 10 requests per second from the status page API (S131,
  status.postmarkapp.com), another service, already excluded in the 2026-12-10 adjudication, is
  put on every endpoint of every plan (42 FP). Removing it as well: 0.56. (3) Volume tiers named
  as plans (`ten_thousand_email`, `fifty_thousand_email`, `five_million`) take the prices and
  quotas, and Pro and Platform lose theirs.

Iteration 3 (2.2.0.dev3), the last one allowed by D16, generic changes:
- S5 `prefer_written_units`: the canonical name of a unit is the one-word noun that the quota and
  price facts use most often for it. Offline: Postmark `messages` → `emails`; MailerSend
  `sms messages` → `sms` (the reference also uses `sms`); SMTP2GO unchanged.
- S4 prompt (`_common.md`): a limit or price that a page states for another service of the
  provider (a status or monitoring service, a separate tool with its own API) is not a fact of
  this API.
- S6 validation `volume_plan_errors`: a plan named only by a volume (number words or digits and at
  most one other word) is a size, not a plan. Offline it fires only on Postmark runs (2.1.0,
  dev1, dev2), on no reference and on no other API.
- S2 (D17): every page is rendered in a headless browser and the Markdown comes from the rendered
  DOM; the raw HTML is kept. New pools from the same S1 runs: `smtp2go/2026-12-13-js`,
  `postmark/2026-12-13-js` (`pool --from`). MailerSend has no pool; its runs repeat S1 and S2
  renders. Before the runs, the MailerSend and Postmark references are checked against the
  rendered pages (built under the earlier "snapshot only" rule).

Rendered pools (D17), 13 Dec:
- First attempt discarded (not committed): support.smtp2go.com answers the headless browser with a
  Cloudflare check, which replaced good raw pages; the clip filter removed everything below the
  first screen of the scrolling documentation pages; a reCAPTCHA script in the head was taken for
  a bot check. Fixed in 4d23851 and b841b22 (bot check on visible text only, raw kept when the
  render is poorer, clip filter only on boxes up to 200 px and on the clipping axis), checked in
  Chrome on the pricing page and a documentation page.
- `smtp2go/2026-12-13-js`: 93 pages, 0 failed (5 recovered by `retry_failed.py`); 44 rendered, 44
  kept raw (HTTP 403 from the Cloudflare check on support pages). The pricing page now shows the
  Free plan, Starter $15 / 10,000 / $1.20 and Professional $75 / 100,000 / $0.85 (some noise of an
  animated counter remains, e.g. "75170$15"); the reference pages S14, S23, S29, S34 and S35 now
  carry their paths. Premier appears only after moving the slider, which S2 does not do.
- `postmark/2026-12-13-js`: 172 pages, 171 rendered, S167 HTTP 404 as before. The rendered pages
  carried a cookie banner (about 8,400 characters each); `clean_html` now drops cookie and consent
  banners and `evaluation/tools/reclean.py` rebuilt the Markdown of both pools from the stored HTML
  (tokens 290K, against 283K in the 2026-12-10 pool).
- Postmark reference under the rendered rule: of its 32 sources, 30 differ by less than 5% from the
  2026-12-10 snapshot; the pricing page adds only the labels of the volume slider and a banner,
  S170 adds response-time figures. No fact of the reference changes, so it is kept as it is.
  MailerSend has no pool; its reference is checked against the rendered snapshot of its run.

All scores above are after D18 (scorer: plan names without a trailing "plan", endpoint paths
without the version segment), applied to every run of every version on 13 Dec; it changed only
SMTP2GO 2.2.0.dev3 (0.36 → 0.52). D18 was decided after seeing that run and is declared as such.

Iteration 3, results. Mean F1 0.74 (SMTP2GO 0.52, Postmark 0.76, MailerSend 0.95); the stopping
threshold (0.80) is not met and the three iterations allowed by D16 are used.
- Postmark: recall 1.00; the status-page rate and the volume-named plans are gone; the remaining
  false positives are extra quotas and windows.
- SMTP2GO: the rendered pages give Starter $15, the Free plan and the paths of the reference pages;
  still lost: several endpoints named by their page title ("add a new api key") although the page
  carries the path, the SMS quotas (not in `capacity`), and Premier (shown only after moving the
  slider, which S2 does not do).
- MailerSend: the run wrote the rendered snapshot `mailersend/2026-12-13-2` (107 pages, 52 rendered,
  55 kept raw). Reference check: 23 of its 32 sources are in that snapshot (the other 9 were not
  found by this run's S1), none differs by more than 10% from the 2026-12-09 snapshot, so the
  reference is kept. Remaining false negatives: the SMS overage, the email-verification endpoints
  and two Enterprise rates.

Variance measurement (13 Dec, after iteration 3, by the author's decision). Single runs vary too
much to judge a change (Postmark v2.1.0: 0.86, 0.42, 0.43 with the same code). Before any further
change, three more runs per API with the iteration-3 code (version label 2.2.0.dev3; only the CLI
gained `--discovery-from`, which does not change the pipeline) on the same S1 run and the same
snapshot as the iteration-3 run, so that only S3-S6 vary: SMTP2GO S1 20261213T131521Z on
`2026-12-13-js`; Postmark S1 20261210T103847Z on `2026-12-13-js`; MailerSend S1 of its iteration-3
run (20261213T174645Z-run) on the snapshot it wrote, `2026-12-13-2`. Note: the LLM calls send no
temperature (default), as in A-MINT. The work in progress of a fourth iteration (endpoint named by
its page title → the page's path; a context stating the normal state of an account is no
condition) is kept aside in `patches/2026-12-13-wip-endpoint-titles-normal-state.patch`.

Variance, results (2.2.0.dev3, same S1 and snapshot, 4 runs per API, F1 mean ± sd): SMTP2GO
0.53 ± 0.03 (0.50–0.57); MailerSend 0.95 ± 0.02 (0.93–0.97); Postmark 0.69 ± 0.18 (0.53–0.91).
The upstream stages vary with the same input (S3 keeps 42–47 pages of Postmark; S4 extracts 337–417
MailerSend facts) but that barely moves F1 in SMTP2GO and MailerSend. Postmark's spread comes from
two S6 decisions: (1) in 2 of 4 runs only `/email/bulk` (the endpoint with a consumption fact) is
listed instead of the five sending endpoints, 16 elements; (2) in 3 of 4 runs extra plans made from
the old volume plans, with a new name each time (`email_plan_small`, `legacy_small`,
`emails_plan_small`), which the volume-name validator does not catch: the plan vocabulary of S4
already holds "10k", "10,000 email plan", "50,000 emails plan", "Basic 10k". Temperature is not a
lever: the model thinks by default and the call sends none.

Stability changes (2.2.0.dev4), generic:
- S5: a plan name made of a volume and at most one other word (`is_volume_name`) is a size, not a
  plan: its facts lose the plan and get the context `volume_tier_<name>`, and the name leaves the
  plan vocabulary given to S6. Offline on the 12 dev3 runs: it acts only on Postmark (4–5 names per
  run), never on SMTP2GO or MailerSend.
- S6 prompt: a `volume_tier_` fact goes to `extensions`; every endpoint that sends the unit a plan
  counts is listed in that plan, also when its only facts are request limits.
Measurement: Postmark ×3 on the same S1 (20261210T103847Z) to compare with sd 0.18; one run with
each of the other two S1 runs of the pool for Postmark and SMTP2GO, plus SMTP2GO on its first S1,
to see what S1 adds.

Stability, results (2.2.0.dev4, F1):
- Postmark, same S1 (103847Z) ×3: 0.91, 0.94, 0.90 → 0.92 ± 0.02 (dev3: 0.69 ± 0.18). The five
  sending endpoints are listed in every run and no volume-named plan appears.
- Postmark, other S1 runs: 103948Z 0.70, 104045Z 0.75. All five runs: 0.84 ± 0.11. The two S1 runs
  find the same reference pages (24–25 of 31 in each), so the drop is not missing pages: S4
  labels the 10,000 emails a month of Basic, Pro and Platform with the context
  `maximum_purchasable_volume` (min 10,000, "10K+" of the slider), which S6 sends to `extensions`
  (3 capacity, 3 overage and 3 window elements), and the batch workload (500) is added.
- SMTP2GO, S1 131521Z / 131600Z / 131637Z: 0.51 / 0.65 / 0.54 → 0.57 ± 0.07 (dev3, same S1:
  0.53 ± 0.03).
- MailerSend (not re-run): 0.95 ± 0.02 on one S1.
- A stable error, not variance: Postmark's "no daily sending limit" becomes a quota `unlimited`
  per day on every paid plan in every run (3 FP).

SMTP2GO, causes of the low score (the three dev4 runs, errors present in all of them unless said):
1. S2 bug, present since the first version: `clean_html` dropped every `<header>`, also the one
   inside the main content where readme.io puts the title and the summary of a reference page,
   including "This endpoint is rate-limited to N requests per minute". Lost: the rates of
   email/search (20/min), api_keys/add (5/min) and subaccount/add (50/h) and the page titles,
   about 24 elements; only the S1 run that found `llms.txt` got two of them, which is also part of
   the spread between S1 runs. Fixed in 2.2.0.dev5 (a header or footer inside main or article is
   kept); the three pools were re-cleaned from their stored HTML with `reclean.py` (SMTP2GO: S14,
   S34 and S35 now carry title and limit; Postmark: page titles added on 65 pages; MailerSend: no
   change).
2. email/mime: no S1 run, nor the pool, found its page (about 5 elements).
3. The Free alias of 25 per hour without a verified domain is extracted in every run but named
   differently each time (`no_verified_sender_domains`, `sender_not_verified`, ...), so it does not
   align with `unverified_sender_domain` (3 FN).
4. SMS quotas (6 elements) lost in 2 of 3 runs (in `extensions`, or with unit `message`).
5. Reference convention: workload max 400 / 1000 against `null` (C2), 8 FP in 2 of 3 runs.
6. Not extracted: testing credits (2) and the billing-cycle window (2).

Results of 2.2.0.dev5 (header fix in S2), F1:
- SMTP2GO, S1 131521Z / 131600Z / 131637Z: 0.79 / 0.72 / 0.71 → 0.74 ± 0.04 (dev4: 0.57 ± 0.07).
  The rates of email/search, api_keys/add and subaccount/add are now found in every run (max_power
  16–20 TP, was 6–8). Still lost in every run: SMS quotas and `sms/send` (9), email/mime (no S1
  finds its page, 5), the Free alias of 25 per hour (named differently, 3), the billing-cycle
  window (2) and the testing credits (2).
- Postmark, S1 103847Z: 0.84 (dev4 on the same S1: 0.91, 0.94, 0.90). The drop is a duplicate plan:
  "Developer" (the documentation's "free Developer plan", the Free plan of the pricing page) is
  written as a plan next to Free, 9 FP. "Developer" is in the plan vocabulary since dev3; S6 merged
  it in the earlier runs, so this is S6 variance, not an effect of the header fix (probable).

Stability changes (2.2.0.dev6), in code, tried offline on every dev3–dev5 registry and Datasheet:
- S5 `mark_plan_minimums`: when a priced plan's only allowance of a unit and period is stated as a
  purchasable range (context `maximum_purchasable_volume` with a `min`, the "10K+" of a slider),
  the minimum is its quota. Offline: Basic, Pro and Platform get 10,000 in the two Postmark runs
  that lost them (dev4, other S1 runs); SMTP2GO Professional gets 100,000 in two runs where it had
  no plain quota (the reference value); plans sold on request (Premier) are left alone; nothing in
  MailerSend.
- S6 validation `duplicate_free_plan_errors`: two plans with price 0 and the same allowances are one
  plan; the name that comes first in the plan vocabulary (the pricing page) is kept. Offline it
  fires only on the dev5 Postmark run (Developer and Free; keeps Free).
Final measurement before freezing: one run per S1 of the pool for SMTP2GO and Postmark, and two
MailerSend runs on the S1 and snapshot of its dev3 run.

Results of 2.2.0.dev6 (F1, one run per S1; MailerSend two runs on one S1):
- SMTP2GO 0.86 / 0.71 / 0.70 → 0.75 ± 0.09. MailerSend 0.90 / 0.92 → 0.91 ± 0.02 (dev3 0.95 ± 0.02).
- Postmark 0.94 / 0.70 / 0.84 → 0.83 ± 0.12. `mark_plan_minimums` fired in no run: S4 wrote the
  "10K+" of Basic, Pro and Platform in two other forms (a quota `custom` with `min: 10000` and no
  context; `maximum_purchasable_volume` with the value 10,000 and no `min`), so the plans got
  `custom` or no monthly quota again.
2.2.0.dev7: `mark_plan_minimums` covers the three forms seen (range context with a min, range
context with a single number, `custom` with a min). Offline it fires on every Postmark run that lost
the 10,000 (dev3–dev6) and on SMTP2GO Professional (100,000, the reference value) when it had no
plain quota; nothing else. Hard stop agreed: after this measurement the version is frozen whatever
the result, and what remains is reported as a limitation.

Results of 2.2.0.dev7 (Postmark, one run per S1): 0.82 (103847Z); 103948Z ended not valid after
five correction rounds (the last round left two facts uncited; scored for information only:
0.88, P 0.79, R 1.00); 0.77 (104045Z). `mark_plan_minimums` gave Basic, Pro and Platform their
10,000 where S4 had written it as a range (104045Z), but S6 still varies: an extra `legacy` plan in
one run, the billing-cycle window and the batch workload (500, against `null` in the reference)
in others; the "no daily limit" quota `unlimited` stays in every run.

Freeze (hard stop agreed before this measurement): the code of 2.2.0.dev7 becomes v2.2.0. Final
picture of the stability phase, F1 mean ± sd over one run per S1 (MailerSend: one S1):
SMTP2GO 0.75 ± 0.09 (dev6), Postmark 0.79 ± 0.04 over the two valid dev7 runs (0.82 ± 0.06 with
the invalid one scored), MailerSend 0.91 ± 0.02 (dev6). The development figures for the paper are
the runs of the frozen v2.2.0 below, not these.
Limitations carried to the paper: S1 coverage differs between runs (SMTP2GO llms.txt and the
email/mime page); S2 does not move sliders (SMTP2GO Premier); S6 still names some things
differently from run to run (extra plans, alias names) and can end without a valid Datasheet
after five rounds; the reference conventions on batch workloads (C2) are not always followed.

## Development results of the frozen v2.2.0 (13–14 Dec)

Nine runs with the tagged code, every Datasheet valid (1–2 correction rounds); S1 reused
(`--discovery-from`), rendered pools of D17, scorer of D18.

| API | Runs | F1 per run | P (mean) | R (mean) | F1 mean ± sd | Cost per run |
|---|---|---|---|---|---|---|
| SMTP2GO | one per S1 of the pool | 0.78, 0.77, 0.70 | 0.86 | 0.67 | 0.75 ± 0.05 | ~$0.10 |
| Postmark | one per S1 of the pool | 0.75, 0.85, 0.82 | 0.75 | 0.88 | 0.80 ± 0.05 | ~$0.17 |
| MailerSend | three on one S1 | 0.90, 0.88, 0.81 | 0.88 | 0.86 | 0.87 ± 0.05 | ~$0.26 |

Macro mean F1 0.81; every standard deviation at or below 0.05 (at the start of the stability phase,
Postmark had 0.18 on a fixed S1). MailerSend is lower than at 2.2.0.dev3 (0.95 ± 0.02); in the worst
run the WhatsApp add-on allowances and prices are missing and Starter and Professional take the
yearly-billing monthly equivalents (28 and 88 instead of 35 and 110). Which later change caused the
drop, if any, was not isolated.

### Diagnosis of v2.2.0 (9 runs), errors grouped by cause

Counts are elements summed over the three runs of each API.
1. Alias names (the same limit under another name: `account_under_review` vs
   `under_review_reputation`, `sender_not_verified` vs `unverified_sender_domain`): MailerSend about
   28, SMTP2GO about 16. The scorer aligns alias names only when one name's words contain the
   other's.
2. Batch workloads against C2 (max 500 or 1,000 "messages per call" written as a maximum in emails,
   while each recipient counts as one email): Postmark 20 FP, SMTP2GO 10 FP. The S6 prompt states
   C2; the pipeline does not follow it.
3. Secondary units: SMTP2GO SMS quotas and `sms/send` (18, in 2 of 3 runs); MailerSend WhatsApp
   add-on (17 FN in one run; 24 FP of windows and `unlimited` quotas in the others).
4. Discovery coverage (S1): SMTP2GO email/mime (12, every run) and subaccount/add with its rate
   (16, 2 of 3 runs); MailerSend email-verification (10, 2 of 3).
5. `unlimited` written as a quota ("no daily limit"): Postmark 10 FP, MailerSend 6 FP.
6. Billing-cycle windows not found: SMTP2GO 6, Postmark 6. Testing credits (SMTP2GO 6), yearly
   equivalents taken as prices (MailerSend 4, one run).
Offline upper bound, removing the FP of causes 2 and 5 and aligning aliases by content (same plan,
endpoint, value and period): SMTP2GO 0.75 → 0.80, Postmark 0.80 → 0.93, MailerSend 0.87 → 0.90.

## Second improvement phase, v2.3.0 (D20)

Changes in 2.3.0.dev0:
- S1 (`discover_union`): three independent passes, union of their sources (`passes` in
  `DiscoverySettings`); with `--discovery-from A,B,C` the union of three existing S1 runs, which is
  how it is measured here (the three S1 runs of each pool; MailerSend: the S1 of its dev1, dev2
  and dev3 runs, on its rendered snapshot `2026-12-13-2`).
- S6 validation `unlimited_errors`: `unlimited` is not a limit and does not go in capacity or
  max_power. Offline: fires on the three v2.2.0 Postmark runs (3–4 entries) and on two MailerSend
  runs (1 entry); not on SMTP2GO.
- Dropped: a C2 check in code. In the registries S4 writes "emails" for "500 messages per API
  call" (Postmark) and SMTP2GO's batch fact says "1,000 emails", so the facts cannot tell a count
  of messages from a total of the consumed unit.
- Scorer D19 (aliases by content): v2.2.0 becomes SMTP2GO 0.77 ± 0.06, Postmark 0.80 ± 0.05,
  MailerSend 0.87 ± 0.05; these are the baseline of the phase.

Results of 2.3.0.dev0 (three runs per API, S1 = union of the three S1 runs; F1 mean ± sd):

| API | Runs (F1) | P | R | F1 | v2.2.0 (D19) | D20 rule |
|---|---|---|---|---|---|---|
| SMTP2GO | 0.77, 0.73, 0.81 | 0.81 | 0.73 | 0.77 ± 0.04 | 0.77 ± 0.06 | no gain |
| Postmark | 0.74, 0.95, 0.99 | 0.93 | 0.86 | 0.89 ± 0.13 | 0.80 ± 0.05 | mean +0.09, sd up: not met |
| MailerSend | 0.90, 0.98, 0.97 | 0.96 | 0.94 | 0.95 ± 0.04 | 0.87 ± 0.05 | met (+0.08, sd down) |

Macro F1 0.87 (v2.2.0: 0.81); no API is worse on average. The two changes were measured together,
so the gain cannot be split between them: MailerSend recovers the WhatsApp add-on and the
email-verification endpoints (pages found by only one of its S1 runs), probably the union of S1;
Postmark loses its `unlimited` quotas (validator) in every run. Postmark's low run (0.74) is S6
again: the two template endpoints left out of every plan and an extra `high_volume_plans` plan.
SMTP2GO does not gain: email/mime is in none of the three S1 runs, so the union does not add it.
Cost per run: SMTP2GO ~$0.12, Postmark ~$0.19, MailerSend ~$0.37 (S1 not included; three passes
of S1 add about $0.30 per run in production).

Decision (14 Dec, by the author): both changes kept; the code of 2.3.0.dev0 is frozen as v2.3.0 without
re-running (only the version string changes), so these nine runs are the development results of
v2.3.0. Postmark's spread is reported as it is.


## Evaluation with the frozen v2.3.0 (from 14 Dec)

Evaluation APIs: AhaSend, Lettermint, Emailit, in this order, with the code of the tag v2.3.0 and no
change. Protocol per API (D12, D15): independent exploration with the browser, committed before any
S1 → `discover --crawl` ×3 → `pool` (rendered, then `retry_failed.py`) → judgement (`sources.yaml`) →
reference (rendered-page rule) → independent review (ChatGPT) → commit → three runs with
`run <api> --pool <date> --discovery-from <S1a>,<S1b>,<S1c>` (S1 = union of the three S1 runs of the
pool, as in the development of v2.3.0) → score → adjudication (facts only). RQ2 per run = run + the
three S1 runs.

### AhaSend (2026-12-14)

Exploration 1bcea8d (before the S1 runs) → S1 ×3 and pool 7fba0c9 (87 URLs, 10 only from the
exploration; all downloaded and rendered, nothing to retry) → judgement and reference, reviewed by
ChatGPT (36 findings, `references/ahasend/review_2026-12-14.md`) → fddadc1 → three runs.

S2 findings: four marketing pages were rendered in Dutch (`<html lang="nl">`) although their HTML is
English; the operation paths of the API reference pages are in the rendered HTML but not in the
snapshot Markdown; the volume tiers of the pricing page are only behind the calculator slider.

Discovery recall (RQ1a), each S1 run against the judged pool: essential 11/13, tier A 22, 23 and 23
of 30. The two essential pages missed by every S1 run (test-campaign and test-and-send) came only from
the exploration.

| Run | Valid | P | R | F1 | Cost (S1 ×3 + run) | Time |
|---|---|---|---|---|---|---|
| 20261214T023502Z-run | no | 0.62 | 0.90 | 0.73 | $0.47 | 6.8 min |
| 20261214T024043Z-run | yes | 0.69 | 0.80 | 0.74 | $0.45 | 6.0 min |
| 20261214T024542Z-run | no | 0.84 | 0.90 | 0.87 | $0.46 | 7.6 min |

F1 0.78 ± 0.08 (P 0.72, R 0.86); validity 1/3. Plans, capacity, overage (but one Free overage in run
3) and windows are right in every run; the errors are in max_power (rates repeated per endpoint, a
wildcard for the three statistics paths, `ping`), endpoints (the two campaign endpoints, whose paths S2
lost, in every run) and workloads (runs 1 and 2 write `max` 100, 50, 5 or 3 against C2). The two
invalid runs fail on the placement of the account rate, whose scope S4 copied as prose (adjudication:
`references/ahasend/adjudication_2026-12-14.md`; no factual error of the reference). The score files of
the three runs come from `evaluation/tools/score_all.py ahasend 2.3.0`; the tool was fixed after the
runs to add the cost and time of the reused S1 runs (`discovery_reused_from`), which it read as
`discovery_cost_usd`, null with `--discovery-from` (evaluation tooling, not pipeline; scores unchanged).


## Multi-domain phase: baseline v2.4.0.dev0 and package D23 (14 Dec)

Baseline: v2.4.0.dev0 (commit 73fba2c) on the nine development APIs, three runs each, S1 = union of the
three S1 runs of each pool (email pools 2026-12-13-2 and 2026-12-13-js, the others 2026-12-14b/c/d);
the three domains ran in parallel, so the times of these runs are not comparable with serial runs (RQ2
uses their cost only). 27 runs, no call errors, none dirty (commit 7e692a7). F1 mean +- sd with the D23
scorer (before it, Linkup 0.19; every other API unchanged):

| Domain | API | F1 | P | R | Valid |
|---|---|---|---|---|---|
| email | MailerSend | 0.93 +- 0.05 | 0.96 | 0.89 | 3/3 |
| email | Postmark | 0.85 +- 0.10 | 0.81 | 0.91 | 3/3 |
| email | SMTP2GO | 0.77 +- 0.02 | 0.83 | 0.72 | 2/3 |
| web search | Tavily | 0.73 +- 0.13 | 0.71 | 0.75 | 0/3 |
| web search | Linkup | 0.28 +- 0.07 | 0.49 | 0.21 | 3/3 |
| web search | Parallel | 0.26 +- 0.07 | 0.42 | 0.20 | 3/3 |
| weather | WeatherAPI.com | 0.46 +- 0.02 | 0.70 | 0.34 | 3/3 |
| weather | Stormglass | 0.08 +- 0.05 | 0.87 | 0.04 | 3/3 |
| weather | World Weather Online | 0.18 +- 0.01 | 0.63 | 0.10 | 3/3 |

Domain means: email 0.85, web search 0.42, weather 0.24; mean of the domain means 0.50.

Diagnosis (before any change): outside email the loss is recall, in endpoints and workload. S4 extracted
only what a request consumes or limits, never which operations exist, and S3 did not send a reference page
of an operation without a number to the endpoints extractor (Stormglass: its ten operation pages routed
to quotas only; World Weather Online: 0 of 24 endpoints). The email references list few paths, all with
limits, so this did not show on email. Stormglass also lost 10 of its 15 plans to the D16 volume-name rule
(SG-100 ... SG-1000). Tavily's three runs were invalid: twice a free plan named otherwise (Researcher)
and once a rate scope written in prose and read as a path. Linkup and Parallel: no pay-as-you-go plan and
units in queries or requests instead of the money credits the plans sell.

Package D23 (architecture.md) answers these causes with generic rules, declared before its runs.

Results of 2.4.0.dev1 (commit 2e51792; three runs per API, no failures, no call errors):

| Domain | API | Baseline (dev0) | dev1 |
|---|---|---|---|
| email | MailerSend | 0.93 | 0.87 +- 0.11 |
| email | Postmark | 0.85 | 0.31 +- 0.21 |
| email | SMTP2GO | 0.77 | 0.38 +- 0.01 |
| web search | Tavily | 0.73 | 0.69 +- 0.14 |
| web search | Linkup | 0.28 | 0.48 +- 0.09 |
| web search | Parallel | 0.26 | 0.52 +- 0.18 |
| weather | WeatherAPI.com | 0.46 | 0.88 +- 0.07 |
| weather | Stormglass | 0.08 | 0.26 +- 0.00 |
| weather | World Weather Online | 0.18 | 0.85 +- 0.13 |

Domain means: email 0.85 -> 0.52, web search 0.42 -> 0.56, weather 0.24 -> 0.66; mean of the domain means
0.50 -> 0.58. The rule is not met (email falls by more than its standard deviation). Validity 26/27 (Tavily
3/3, from 0/3). Causes and corrections: D24.

Results of 2.4.0.dev2 (commit 1f92747; D23 scorer; a Datasheet that does not parse scores 0):

| Domain | API | dev0 | dev1 | dev2 | dev2 valid |
|---|---|---|---|---|---|
| email | MailerSend | 0.93 | 0.87 | 0.58 +- 0.50 | 2/3 |
| email | Postmark | 0.85 | 0.31 | 0.75 +- 0.16 | 3/3 |
| email | SMTP2GO | 0.77 | 0.38 | 0.81 +- 0.04 | 0/3 |
| web search | Tavily | 0.73 | 0.69 | 0.75 +- 0.17 | 3/3 |
| web search | Linkup | 0.28 | 0.48 | 0.27 +- 0.01 | 3/3 |
| web search | Parallel | 0.26 | 0.52 | 0.45 +- 0.07 | 2/3 |
| weather | WeatherAPI.com | 0.46 | 0.88 | 0.82 +- 0.02 | 3/3 |
| weather | Stormglass | 0.08 | 0.26 | 0.26 +- 0.00 | 3/3 |
| weather | World Weather Online | 0.18 | 0.85 | 0.79 +- 0.02 | 3/3 |

Domain means: email 0.71, web search 0.49, weather 0.62; mean of the domain means 0.61 (dev0 0.50,
dev1 0.58). MailerSend run 20261214T182659Z-run was cut at the S6 output limit and does not parse (F1 0;
the other two 0.84 and 0.90). The rule is not met with the baseline deviation of email (0.09). D25.

Results of 2.4.0.dev3 (commit d04882e; every version re-scored with the D25 scorer, so the columns compare):

| Domain | API | dev0 | dev1 | dev2 | dev3 | dev3 valid |
|---|---|---|---|---|---|---|
| email | MailerSend | 0.93 | 0.87 | 0.58 | 0.89 +- 0.03 | 3/3 |
| email | Postmark | 0.85 | 0.31 | 0.75 | 0.77 +- 0.19 | 3/3 |
| email | SMTP2GO | 0.77 | 0.38 | 0.81 | 0.74 +- 0.05 | 3/3 |
| web search | Tavily | 0.73 | 0.69 | 0.78 | 0.85 +- 0.03 | 3/3 |
| web search | Linkup | 0.28 | 0.48 | 0.27 | 0.39 +- 0.06 | 3/3 |
| web search | Parallel | 0.26 | 0.52 | 0.45 | 0.32 +- 0.16 | 3/3 |
| weather | WeatherAPI.com | 0.46 | 0.88 | 0.82 | 0.80 +- 0.03 | 3/3 |
| weather | Stormglass | 0.08 | 0.47 | 0.90 | 0.90 +- 0.01 | 3/3 |
| weather | World Weather Online | 0.18 | 0.85 | 0.79 | 0.88 +- 0.07 | 3/3 |

Domain means (dev0 -> dev3): email 0.85 -> 0.80 (within the baseline deviation 0.09), web search 0.42 -> 0.52,
weather 0.24 -> 0.86; mean of the domain means 0.50 -> 0.73. dev1 (0.60) and dev2 (0.68) did not meet the
rule. Stormglass's rise comes partly from the scorer (plan names "SG-100" against "sg_100", D25), applied to
every version. Cost per run 0.10-0.43 USD (S1 not included).

Decision (14 Dec, by the author): the code of 2.4.0.dev3 is frozen as v2.4.0 without re-running (only the
version string changes); these 27 runs are the development results of v2.4.0. Limitation reported: web
search APIs without a plan ladder and priced per operation in credits (Linkup, Parallel).


## Evaluation of the frozen v2.6.0 (D40, 18-20 Dec)

Note: the sections of the v2.4.0 held-out evaluation (8 APIs, 15 Dec), of the v2.5.0 rounds (dev0-dev3) and of the
v2.6.0 rounds (targeted S6 test, 2.6.0.dev1) are not written here yet; their numbers are in decisions D27-D39 of
`docs/architecture.md` and in `evaluation/scores/`.

Evaluation APIs (D40): one per domain, never run by any version - SendLayer (email), WebSearchAPI.ai (web search;
SERPHouse failed criterion 6), Xweather (weather), Geocodify (geocoding; reserve of the seeded draw after Maps.co
failed criterion 3). Code of the tag v2.6.0 (467ca81), no change. Protocol D12/D15: explorations 8c04f72 (before any
S1) -> S1 x3 and pools 2026-12-18 (a31839d; 17 min for the four, about 0.08 USD per S1 run) -> judgement and
references, each reviewed by ChatGPT and triaged (`references/<api>/review_2026-12-20.md`) -> ea9f160 -> three runs
per API in series with `--discovery-from` the three S1 runs of the pool (57bf092) -> score -> adjudication
(9fa18a6; no factual error of any reference, no change). Cost and time below are the run plus its three reused S1
runs (the score files); the runs ran in series, so their times are comparable.

| API | Run | Valid | P | R | F1 | Cost | Time |
|---|---|---|---|---|---|---|---|
| SendLayer | 20261220T194756Z | yes | 0.67 | 0.67 | 0.67 | $0.33 | 4.4 min |
| SendLayer | 20261220T195143Z | yes | 0.72 | 0.75 | 0.73 | $0.33 | 4.9 min |
| SendLayer | 20261220T195559Z | yes | 0.70 | 0.96 | 0.81 | $0.33 | 4.7 min |
| WebSearchAPI.ai | 20261220T200002Z | yes | 1.00 | 0.33 | 0.50 | $0.36 | 1.8 min |
| WebSearchAPI.ai | 20261220T200115Z | yes | 1.00 | 0.33 | 0.50 | $0.36 | 1.9 min |
| WebSearchAPI.ai | 20261220T200232Z | yes | 1.00 | 0.33 | 0.50 | $0.36 | 1.8 min |
| Xweather | 20261220T200346Z | yes | 0.26 | 0.99 | 0.42 | $0.49 | 9.8 min |
| Xweather | 20261220T201152Z | yes | 0.38 | 0.96 | 0.54 | $0.49 | 9.6 min |
| Xweather | 20261220T201943Z | yes | 0.13 | 0.46 | 0.21 | $0.48 | 9.0 min |
| Geocodify | 20261220T202659Z | yes | 0.88 | 1.00 | 0.94 | $0.25 | 3.2 min |
| Geocodify | 20261220T202948Z | yes | 0.88 | 1.00 | 0.94 | $0.24 | 3.0 min |
| Geocodify | 20261220T203220Z | yes | 0.88 | 1.00 | 0.94 | $0.24 | 2.5 min |

Per API (F1 mean +- sd): SendLayer 0.74 +- 0.06, WebSearchAPI.ai 0.50 +- 0.00, Xweather 0.39 +- 0.14, Geocodify
0.94 +- 0.00; mean of the API means 0.64 (development of v2.6.0: 0.74; held-out v2.4.0: 0.53). One API per domain,
so no domain mean (D40). Validity 12/12. Cost of a whole API (S1 x3 + one run) 0.24-0.49 USD.

Discovery recall (RQ1a, essential pages per S1 run): SendLayer 2/2 in each run; Geocodify 2/2; Xweather 10/12, 9/12,
9/12; WebSearchAPI.ai 1/3 in each run (the two API reference pages came only from the exploration).

Causes, from the adjudication (`references/<api>/adjudication_2026-12-20.md`):
- WebSearchAPI.ai - every plan and credit right (precision 1.00); every endpoint and workload missed, because no S1 run
  found the API reference pages (S1 loss). S2 also kept only the Free card of the pricing page (no `<main>`, one
  `<article>` per card), seen before any S1 and not fixed; the plans came from the home page.
- Xweather - recall high, precision low: every run writes a workload max (the endpoint multiplier) where the reference
  has max null (C2: temporal and spatial multipliers raise the cost and no page states a total), so 166-237 generated
  workloads per run count as false positives; actions written as separate endpoints (observations/closest, /route,
  /search, /within, /{id}); the "Enterprise & high-volume solutions" banner made a plan in runs 1 and 3; in run 3 the
  subscription took the name of S11 ("Weather API and Maps subscription") and did not align, and alerts, conditions
  and forecasts took the Phrases API multiplier (the Phrases host reuses those paths). No run wrote the billing-cycle
  window. Diagnosis only (not a result, the scorer is not changed after the runs): without the workload block the
  Xweather F1 would be 0.61.
- SendLayer - values right, modelled differently in some runs: hourly limits as quotas, rates on the send endpoint
  instead of the plan; Scale (20,000 emails) missed in two runs.
- Geocodify - /status added to every plan (the reference leaves it out: no page says it counts as a call).
