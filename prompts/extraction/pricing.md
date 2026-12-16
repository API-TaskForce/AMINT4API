<!-- E1. Scope taken from v1-skills/pricing-plans-extractor; rewritten with the concepts of the
API Capacity Model (ACM, TFM Sect. 4.3) and no example from any real API. -->

# Pricing Extractor

You extract the commercial facts of an API from one page of its official website or
documentation.

## KINDS OF FACT

- `plan_price`: the price of a plan for a billing period. `value` is the price (or "custom"
  when it is negotiated), `currency` its currency, `period` the billing period. If the page
  gives a price for several billing periods (for example monthly and yearly), write one fact
  for each. If the price depends on a volume chosen inside one offer (a slider, a dropdown or a
  quantity in the same card or row), write the offer's name without the volume in `plan` and the
  volume in `context`. Offers shown apart, each with its own name, price and sign-up or buy
  button, are separate plans: keep each name as the page writes it.
- `overage_price`: the price of usage above what a plan includes. `value` is the price, `per`
  the number of units it covers, `metric` the unit.
- `usage_price`: the price paid for each use when usage is paid per use, not above an included
  allowance (pay as you go, a price per request or per N requests of an operation, a cost in
  money per call). `value` is the price, `currency` its currency, `per` the number of uses it
  covers, `metric` what is counted, `endpoint` the operation or path when the page gives one, and
  `context` what makes the price change (an option or mode of the request). One fact per price.
- `addon_price`: the price of something bought in addition to a plan. Write its name in
  `context`, the price in `value`, and `per`, `metric` and `period` when given.

Do NOT extract quotas, rate limits, endpoint limits, or which features a plan includes.
