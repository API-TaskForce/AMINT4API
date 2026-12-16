# SerpApi - adjudication of 16 Dec 2026 (D30 applied)

Not a factual error: a modelling convention, changed because SerpApi is a development API since D27 (D13 lets a
convention be fixed on development APIs). D30 (15 Dec) fixed one convention for SearchApi.io and Geoapify: an offer
with its own name, price and buy button is a plan; a size is a value chosen inside one offer (slider, dropdown,
quantity). The "All plans" table of the pricing page [S01] shows Cloud 1M to Cloud 54M as 54 rows, each with its
price, searches per month, throughput per hour and its own "Get started" button, like the Searcher, Volume and
Infrastructure rows the reference already keeps as plans. So Cloud 2M..54M move from `extensions.billing.cloud_sizes`
to `plans`, each with its quota (searches per month, fixed_billing_cycle as every plan [S04]) and its hourly rate,
values checked row by row against the snapshot (no difference with the former `cloud_sizes`). Endpoint and workload
as Cloud 1M. Every run of SerpApi is re-scored with this reference.

Effect to report: 54 of the 63 plans are Cloud rows, so the plans, capacity and max_power blocks of SerpApi weigh the
Cloud table heavily.
