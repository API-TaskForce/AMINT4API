from amint4api.generation import extract_yaml, validate

REG = {"facts": [
    {"id": "F001", "conflict": False, "values": [{"value": 100.0}], "per": None, "period": {"value": 1, "unit": "DAY"}},
    {"id": "F002", "conflict": True, "values": [{"value": 10.0}, {"value": 15.0}], "per": None, "period": None},
]}

GOOD = """
associated_saas: X
type: api_first
url: https://x.com/pricing
syntax_version: 0.3
date: 2026-12-09
currency: USD
consumption_units: [requests]
capacity:
  quota_requests_basic: {value: 100, unit: requests, period: {value: 1, unit: DAY}}  # F001
max_power:
  rate_requests_global: {value: 10, unit: requests, period: {value: 1, unit: MIN}}  # F002
plans:
  basic:
    price: 0
    quota: quota_requests_basic
    endpoints:
      /*: {rate: rate_requests_global}
conflicts:
  - field: rate
    values: [{value: 10, facts: [F002]}, {value: 15, facts: [F002]}]
"""


def test_valid_document():
    ds, errors, warnings = validate(extract_yaml("```yaml\n" + GOOD + "```"), REG)
    assert errors == [] and warnings == []


def test_errors_are_found():
    bad = GOOD.replace("quota_requests_basic:", "quota_requests_100:").split("conflicts:")[0]
    bad = bad.replace("unit: requests, period: {value: 1, unit: MIN}", "unit: calls, period: {value: 1, unit: MIN}")
    bad = bad.replace("value: 10, unit", "value: 12, unit")
    _, errors, warnings = validate(bad, REG)
    text = " | ".join(errors)
    assert "numbers in its name" in text and "not defined in capacity" in text
    assert "calls" in text and "F002" in text
    assert "= 12" in warnings[0]


def test_cut_answer_without_closing_fence():
    assert extract_yaml("Here it is:\n```yaml\na: 1\nb: [2") == "a: 1\nb: [2"
