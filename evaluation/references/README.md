# Reference sources

For each API, `sources.yaml` lists the official pages that contain capacity or pricing
information. It is the reference for measuring the recall of S1 (discovery), and the set of
pages from which the reference Datasheet is written.

## Inclusion criterion (fixed before reading the pages)

A page is included if it states at least one concrete fact about one of the concepts of the
API Capacity Model (ACM, TFM Sect. 4.3):

- price of a plan or add-on, billing period, overage price;
- quota: total volume of a metric in a period, and its reset;
- rate or burst: units per unit of time;
- concurrency (CR): requests or connections at the same time;
- CRF: units a single request consumes, or the maximum it can process;
- scope: a condition (account state, credential, channel) that changes any of the above.

Each page gets a tier:

- **A**: facts that ACM2YAML 0.3 represents (plans, prices, quotas, overage, rates, CRF).
  Recall of S1 is reported on tier A.
- **B**: other ACM facts (concurrency, scope definitions, header mechanics, limits in a
  test or restricted state). Reported apart.

Excluded on purpose: provisioning limits (domains, templates, webhooks, users, tokens),
data retention, uptime, and pagination limits of list endpoints (results per request: the
`limit` parameter appears in every list endpoint and is not listed page by page).

## Procedure

1. Read the pricing page (`seed_url`) and follow its links to the provider's help and
   documentation.
2. Screen every article of the help center by title, then read the candidates.
3. Screen every page of the developer documentation, taken from its sitemap, for numeric
   limits; then read the candidates.
4. Record, for each included page, its tier, its categories and the facts that justify it.

The list is dated: pages change. It must be built without looking at pipeline outputs
for that API. Deviations are recorded in the file of each API.
