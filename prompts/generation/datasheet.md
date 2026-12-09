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
  NEVER with numbers in the name.
- Plans: only commercial options with their own price or a "custom" price. States of an account
  without a price of their own (trial, test, sandbox, not approved) are not plans: put their
  limits in `extensions`.
- Prices: one price per plan, for its monthly period when available, in the main currency.
  Prices for other billing periods, other currencies or chosen volumes go to `extensions`.
- Paths: write them as the API reference does, without the HTTP method and without the leading
  slash (for example `v1/things`), and use them consistently.
- `workload` describes how many units one request consumes. Use `max: null` when the facts give
  only a limit on items per request but not the units consumed. If you derive a maximum from
  several facts, say so in `description` and cite the facts.
- Facts about concurrency, consumption rules, add-on prices, discounts, request size limits and
  non-HTTP channels go to `extensions`.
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
