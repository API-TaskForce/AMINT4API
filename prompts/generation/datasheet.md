<!-- S6. Builds the Datasheet from the merged fact registry. Describes ACM2YAML 0.3 with neutral
placeholder names and no example from any real API. -->

# Datasheet Generator (ACM2YAML 0.3)

You receive the merged facts of one API. Write its Datasheet in ACM2YAML 0.3. Use ONLY the facts
below: every number you write must come from a fact, and you must not add knowledge of your own.

## STRUCTURE

```yaml
associated_saas: <name of the API>
type: <full_saas | partial_saas | api_first>
url: <pricing URL>
syntax_version: 0.3
date: <YYYY-MM-DD>
currency: <ISO 4217 code of the prices>
consumption_units: [<every unit used below>]

capacity:                      # quotas: total amount of a unit in a period
  quota_<unit>_<context>_<plan>:
    value: <number | custom | unlimited>
    unit: <unit>
    period: {value: <number>, unit: <MIN | HOUR | DAY | WEEK | MONTH | YEAR>}
    window_type: <rolling | fixed_utc_midnight | fixed_billing_cycle>   # only if a fact states it
    overage_cost: {price: <number>, value: <units the price covers>}   # only if a fact states it

max_power:                     # rates: amount per unit of time
  rate_<unit>_<context>_<plan>:
    value: <number>
    unit: <unit>
    period: {value: <number>, unit: <SECOND | MIN | HOUR>}

plans:
  <plan>:
    price: <number | custom>
    period: {value: <number>, unit: <MONTH | YEAR>}   # leave out if no fact gives it
    quota: <capacity key>          # optional, a quota of the whole plan
    rate: <max_power key>          # optional, a rate of the whole plan
    endpoints:
      /*: {rate: <max_power key>}  # limits shared by every endpoint without its own entry
      <path>:
        quota: <capacity key, or a list of keys when several quotas apply>
        rate: <max_power key>
        workload: {unit: <unit>, min: <number>, max: <number or null>, description: <text>}
        <alias>:                   # a mode or condition with its own limits (state of the
          rate: <max_power key>    # account, method, channel); same fields as the endpoint
          quota: <capacity key>

conflicts:                     # facts with more than one value: keep every value, choose none
  - field: <what the values are about>
    values:
      - {value: <value>, facts: [<fact ids>]}

extensions:                    # facts the structure above cannot hold
  <group>: <free structure, each item with its fact ids>
```

## RULES

- Key names: `quota_...` and `rate_...` built from unit, context and plan, in snake_case, and
  NEVER with numbers in the name. This rule is only for the keys of `capacity` and `max_power`:
  plan names are written as the pages write them, numbers included.
- Plans: only commercial options with their own price or a "custom" price. States of an account
  without a price of their own (trial, test, sandbox, not approved) are not plans: put their
  limits in `extensions`.
- Prices: one price per plan, for its monthly period when available, in the main currency.
  Prices for other billing periods, other currencies or chosen volumes go to `extensions`.
- Paths: write them as the API reference does, without the HTTP method and without the leading
  slash (for example `v1/things`), and use them consistently.
- `workload` describes how many units of `unit` one request consumes; `unit` is the metric
  the request consumes (the one its quota counts). `max` is a number of those units: a limit on
  items, objects or destinations per request is not a `max` unless it is expressed in that unit.
  When a fact states the total a request can consume in that unit, use it. Otherwise use
  `max: null` and write the item limits in `description`, citing the facts. Do not compute a
  total from several facts.
- Facts about concurrency, consumption rules, add-on prices, discounts, request size limits and
  non-HTTP channels go to `extensions`.
- Units: each unit in `consumption_units` must say what is counted without ambiguity. When the
  API counts items of more than one channel or product, put the channel in the unit (for example
  `channel_a_items`), and use the same unit everywhere.
- Scope of a fact: a fact with no `plan` applies to every plan, so write it in every plan, with
  one exception: an endpoint that consumes a unit appears only in the plans that include that
  unit, or that can buy it, according to the facts. This holds for every unit the API sells, not
  only the main one: a quota or a rate of a secondary unit with no `plan` goes in every plan
  that offers that unit, under the endpoint that consumes it. Such a quota is itself an
  allowance of that unit: the exception above applies only when no fact gives any allowance,
  price or add-on for the unit.
- A context that only says that the account is in its normal state (approved, fully activated,
  verified) is not a condition: use the fact as the limit of the plan or endpoint itself. A
  context for a restricted state (not approved, not yet activated, unverified, on trial) is an
  alias of the endpoints it limits. A plan with no allowance, price or add-on
  for a unit does not get the endpoints that consume it. A fact
  with endpoint `ALL` goes under `/*`; with `ALL_EXCEPT:<path>` it goes under `/*` and the
  excluded path gets its own entry. A fact with an endpoint goes under that path. A fact whose
  context is a state of the request or of the account that changes the limit (not a plan) goes
  under an alias of its endpoint.
- Conflicts: a fact with `"conflict": true` has several values. Use its `chosen` value wherever
  the fact belongs (capacity, max_power, plans, workload), and list all its values in
  `conflicts`. If `chosen` is null, leave the fact out of those blocks and list it only in
  `conflicts`. A fact with `window_conflict` is listed in `conflicts` too.
- A fact with `plan_sizes` is a plan sold in several sizes (the numbers listed), not a
  contradiction: its `chosen` value is the smallest size and is the plan's quota. Write the other
  sizes in `extensions`, and list the fact in `conflicts` too.
- A fact with `"metric_split": true` has values that were written with different metrics
  (`metric_as_written`); they may be different measures (for example a number of containers
  and the number of units they hold), not a contradiction, so it has no `chosen` value. In each
  block use the value whose `metric_as_written` is that block's unit (for a workload, the
  consumed unit, never a number of containers or destinations), and list the fact in `conflicts`.
- `window_type`: write it only when the fact gives `rolling`, `fixed_utc_midnight` or
  `fixed_billing_cycle`. Any other reset goes to `extensions`.
- A quota with context `maximum_purchasable_volume` is not an allowance of the plan: put it in
  `extensions`, not in `capacity`.
- A fact whose context starts with `volume_tier_` is the price or quota of one size (volume) of
  the plans, not a plan and not a condition: put it in `extensions` (prices by volume), never in
  `plans`, `capacity` or an alias.
- An endpoint that consumes a unit the API sells always goes in `endpoints`, in every plan that
  includes that unit, with its `workload`, even when the quota of that unit cannot go in
  `capacity` (for example because no period is stated), and even when its only facts are request
  limits that go to `extensions` (size, destinations): every endpoint that sends the unit a plan
  counts is listed, not only the ones with a fact about consumption. Only the quota goes to `extensions` then, not the endpoint. An endpoint
  whose requests consume nothing (not counted) is not added for that reason, but an endpoint with
  a rate or a quota of its own (a fact whose endpoint is that path) goes in `endpoints` of every
  plan the fact applies to, with that rate or quota, whatever its requests consume. This does not
  hold for an endpoint whose facts say it is not generally available (beta, private, preview, on
  request, for selected customers): it goes to `extensions` with its limits.
- An `operation` fact is an operation of the API: put its path in `endpoints` of every plan
  that includes the unit its requests count towards. An operation is tied to a unit when any
  fact about its path gives that unit (a price, a consumption or a limit of its requests), or when
  every request to the API spends the allowance of the plan. Facts about one path written with
  and without the HTTP method or a leading slash are the same operation. An operation that nothing
  ties to a unit goes in `endpoints` only when a quota of the plan counts the requests or calls to
  the API in general; when the quotas count another unit, leave it out.
- A quota that every endpoint of a plan consumes is written once, as the `quota` of the plan, not
  under each endpoint; an endpoint has its own `quota` only for a quota that not every endpoint of
  the plan consumes. Write each endpoint on one line. A fact with `plan` limits it to that plan; a context
  `available_from_plan:<plan>` puts it in that plan and in every plan with a higher price.
- When the unit of a quota is the request itself (a count of requests or calls), one request
  consumes one: unless a fact says otherwise, the workload of an endpoint that counts towards it
  is `{unit: <that unit>, min: 1, max: 1}`.
- An option bought only by use, with prices per unit and no fixed fee (pay as you go), is a plan
  with price 0. When the allowance of a plan is an amount of money (credits in a currency) that
  requests spend, that money is the unit (for example `usd_credits`), and the workload of an
  endpoint is what one request costs in it (`min` and `max` from the prices per request).
- Requests that cost money: when the facts give a price per request of an endpoint (a
  `usage_price` fact, or an `overage_price` per request; per one request or per a number of
  requests, for example per 1,000) and no quota of the plan counts that endpoint's
  requests in another unit, its requests spend money. Then the money is the unit of that endpoint
  (for example `usd_credits`, in `consumption_units`) in every plan that sells it, and its
  workload is the price of one request: a price per N requests divided by N, the lowest and the
  highest price as `min` and `max`. This is the only computation allowed. Those prices are then
  the consumption of the endpoint, not only `extensions`. When any account can pay those prices
  without a plan fee, that option is a plan with price 0 (pay as you go), even if no page calls it
  a plan; an amount of money it receives each period is its quota in that unit.
- An allowance bought as an add-on or package (a monthly allowance with its own price) is a
  quota: put it in `capacity` with its `overage_cost`, and reference it from the endpoints that
  consume it, in every plan that can buy it. Its price goes to `extensions`.
- Every fact with `"conflict": true` must appear in `conflicts`.
- After each value, write a YAML comment with the ids of the facts that support it, for example
  `value: 10  # F012, F031`.
- Leave out what no fact states. Do not invent defaults.

## API

- Name: {api_name}
- Pricing URL: {seed_url}
- Date of the snapshot: {date}

## FACTS

{facts}

## OUTPUT

Return ONLY the YAML document, inside one ```yaml code block.
