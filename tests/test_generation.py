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


def test_placement_checks():
    from amint4api.generation import placement_errors
    reg = {"facts": [
        {"id": "F1", "kind": "rate", "plan": None, "endpoint": "GET /v1/list", "context": None, "metric": "requests",
         "period": {"value": 1, "unit": "MINUTE"}, "conflict": False, "values": [{"value": 10.0}]},
        {"id": "F2", "kind": "request_limit", "plan": "Pro", "endpoint": "POST /v1/batch", "context": None,
         "metric": "widgets per request", "period": None, "conflict": False, "values": [{"value": 900.0}]},
        {"id": "F3", "kind": "request_limit", "plan": None, "endpoint": "POST /v1/batch", "context": None,
         "metric": "widget objects", "period": None, "conflict": False, "values": [{"value": 30.0}]},
    ]}
    ds = {"max_power": {}, "plans": {"pro": {"endpoints": {
        "v1/batch": {"workload": {"unit": "widgets", "min": 1, "max": 30}}}}}}
    text = " | ".join(placement_errors(ds, reg))
    assert "rate F1" in text                       # rate only cited elsewhere
    assert "must have `max: 900`" in text          # stated total of the consumed unit
    assert "comes from F3" in text                 # max taken from a count of containers


def test_specific_rate_facts_win_over_general_ones():
    from amint4api.generation import placement_errors
    rate = lambda i, ep, v, plan=None: {"id": i, "kind": "rate", "plan": plan, "endpoint": ep, "context": None,
                                        "metric": "requests", "period": {"value": 1, "unit": "MINUTE"},
                                        "conflict": False, "values": [{"value": v}]}
    reg = {"facts": [rate("F1", "POST /v1/a + POST /v1/b", 120.0), rate("F2", "POST /v1/b", 15.0, "Pro"),
                     rate("F3", "POST /v1/a", 120.0)]}
    r15 = {"value": 15, "unit": "requests", "period": {"value": 1, "unit": "MIN"}}
    r120 = {"value": 120, "unit": "requests", "period": {"value": 1, "unit": "MIN"}}
    ds = {"max_power": {"b": r15, "a": r120},
          "plans": {"pro": {"endpoints": {"v1/a": {"rate": "a"}, "v1/b": {"rate": "b"}}}}}
    assert placement_errors(ds, reg) == []


def test_every_quota_and_rate_fact_is_used():
    reg = {"facts": REG["facts"] + [
        {"id": "F003", "kind": "quota", "conflict": False, "values": [{"value": 50.0}], "per": None,
         "period": {"value": 1, "unit": "MONTH"}}]}
    _, errors, _ = validate(GOOD, reg)
    assert any("F003" in e and "not used anywhere" in e for e in errors)
    _, errors, _ = validate(GOOD + "extensions:\n  other: {value: 50, facts: [F003]}\n", reg)
    assert not any("not used anywhere" in e for e in errors)


def test_a_free_plan_with_allowances_must_be_a_plan():
    from amint4api.generation import free_plan_errors
    reg = {"facts": [{"id": "F1", "kind": "quota", "plan": "free", "context": None},
                     {"id": "F2", "kind": "quota", "plan": "trial", "context": None},
                     {"id": "F3", "kind": "rate", "plan": "Free", "context": "unverified"}]}
    errs = free_plan_errors({"plans": {"Starter": {}}}, reg)
    assert len(errs) == 1 and "F1" in errs[0] and "F3" not in errs[0]
    assert free_plan_errors({"plans": {"Free": {}}}, reg) == []


def test_a_plan_named_by_a_volume_is_not_a_plan():
    from amint4api.generation import volume_plan_errors
    errs = volume_plan_errors({"plans": {"free": {}, "pro": {}, "fifty_thousand_email": {}, "5_million_plan": {},
                                         "business_plus": {}}})
    assert len(errs) == 2 and "fifty_thousand_email" in errs[0] and "5_million_plan" in errs[1]


def test_two_free_plans_with_the_same_allowances_are_one():
    from amint4api.generation import duplicate_free_plan_errors
    ds = {"capacity": {"quota_a": {"value": 100, "unit": "emails", "period": {"value": 1, "unit": "MONTH"}},
                       "quota_b": {"value": 100, "unit": "emails", "period": {"value": 1, "unit": "MONTH"}}},
          "plans": {"developer": {"price": 0, "quota": "quota_b"}, "free": {"price": 0, "quota": "quota_a"},
                    "basic": {"price": 15, "quota": "quota_a"}}}
    errs = duplicate_free_plan_errors(ds, {"plans": ["Free", "Basic", "Developer"]})
    assert len(errs) == 1 and "keep only `free`" in errs[0]


def test_unlimited_is_not_a_limit():
    from amint4api.generation import unlimited_errors
    ds = {"capacity": {"quota_a": {"value": "unlimited"}, "quota_b": {"value": 10}}, "max_power": {}}
    errs = unlimited_errors(ds)
    assert len(errs) == 1 and "quota_a" in errs[0]


def test_a_cut_answer_is_written_again_in_compact_form(tmp_path, monkeypatch):
    """D34: an answer cut at the output limit gets one fresh attempt in the compact form."""
    import json
    from types import SimpleNamespace as NS

    from amint4api import generation as gen

    prompts = []

    class FakeLLM:
        def __init__(self, *_):
            pass

        def call(self, prompt, **_):
            prompts.append(prompt)
            cut = len(prompts) == 1
            text = "```yaml\nassociated_saas: X\nplans:\n  a:\n" if cut else "```yaml\n" + GOOD + "\n```"
            return NS(text=text, record=NS(stop_reason="max_tokens" if cut else "end_turn"))

    class FakeRun:
        dir = tmp_path

        def add_call(self, _):
            pass

        def write_json(self, name, obj):
            (tmp_path / name).write_text(json.dumps(obj, default=str))

        def stage(self, *_, **__):
            pass

    monkeypatch.setattr(gen, "LLMClient", FakeLLM)
    monkeypatch.setattr(gen, "compact_facts", lambda reg: "(facts)")
    res = gen.generate(REG, {"name": "X", "seed_url": "https://x.com"}, "2026-12-09",
                       NS(llm=None), FakeRun())
    assert len(prompts) >= 2 and gen.COMPACT in prompts[1]
    assert res["compact_retry"] is True
    assert "answer cut at max_tokens" not in res["errors"]



def test_limits_of_endpoints_not_generally_available_are_left_out():
    from amint4api.generation import restricted_facts
    reg = {"facts": [
        {"id": "F1", "kind": "rate", "endpoint": "/agent/jobs", "context": "private_beta"},
        {"id": "F2", "kind": "rate", "endpoint": "/search", "context": None},
        {"id": "F3", "kind": "rate", "endpoint": "ALL", "context": "beta"},
        {"id": "F4", "kind": "quota", "endpoint": "/x", "context": "available on request"},
        {"id": "F5", "kind": "rate", "endpoint": "/y", "context": "betaine_units"},
    ]}
    assert restricted_facts(reg) == ["F1", "F4"]


def test_endpoints_that_only_spend_requests_are_pruned_when_the_plan_sells_another_unit():
    from amint4api.generation import prune_endpoints
    reg = {"facts": [{"id": "F1", "kind": "overage_price", "endpoint": "/v1/send", "context": None},
                     {"id": "F2", "kind": "operation", "endpoint": "/v1/domains", "context": None}]}
    ds = {"plans": {"pro": {"quota": "q_items", "endpoints": {
        "/*": {"quota": "q_requests"},
        "v1/send": {"quota": "q_items", "workload": {"unit": "items", "min": 1, "max": 1}},
        "v1/domains": {"workload": {"unit": "requests", "min": 1, "max": 1}},
        "v1/stats": {"rate": "rate_stats", "workload": {"unit": "requests", "min": 1, "max": 1}}}}}}
    assert prune_endpoints(ds, reg) == ["pro: v1/domains"]
    assert set(ds["plans"]["pro"]["endpoints"]) == {"/*", "v1/send", "v1/stats"}
    only_requests = {"plans": {"free": {"endpoints": {
        "v1/a": {"workload": {"unit": "requests", "min": 1, "max": 1}},
        "v1/b": {"workload": {"unit": "calls", "min": 1, "max": 1}}}}}}
    assert prune_endpoints(only_requests, {"facts": []}) == []


def test_the_central_candidate_is_kept(tmp_path, monkeypatch):
    import json
    from types import SimpleNamespace as NS

    import yaml

    from amint4api import generation as gen

    plan = lambda name: {name: {"price": 1}}  # noqa: E731
    texts = iter([yaml.safe_dump({"plans": {**plan("a"), **plan("b")}}),
                  yaml.safe_dump({"plans": {**plan("x"), **plan("y"), **plan("z")}}),
                  yaml.safe_dump({"plans": {**plan("a"), **plan("b"), **plan("c")}})])

    def one(*_, tag="", **__):
        return {"valid": True, "errors": [], "warnings": [], "history": [], "fix_attempts": 0, "text": next(texts)}

    class FakeRun:
        dir = tmp_path

        def write_json(self, name, obj):
            (tmp_path / name).write_text(json.dumps(obj, default=str))

        def stage(self, *_, **__):
            pass

    monkeypatch.setattr(gen, "_generate_one", one)
    res = gen.generate({"facts": []}, {"name": "X"}, "d", NS(generation=NS(candidates=3)), FakeRun())
    assert res["chosen"] in (1, 3) and [c["k"] for c in res["candidates"]] == [1, 2, 3]


def test_one_plan_with_a_negotiated_price_is_kept():
    from amint4api.generation import one_negotiated_plan
    reg = {"facts": [
        {"plan": "Contract", "evidence": [{"url": "https://x.com/pricing"}]},
        {"plan": "Custom", "evidence": [{"url": "https://x.com/docs/plans"}]},
        {"plan": "Custom", "evidence": [{"url": "https://x.com/docs/limits"}]}]}
    ds = {"plans": {"Pro": {"price": 25}, "Contract": {"price": "custom"}, "Custom": {"price": "custom"}}}
    assert one_negotiated_plan(ds, reg, "https://www.x.com/pricing/") == ["Custom"]
    assert set(ds["plans"]) == {"Pro", "Contract"}
    assert one_negotiated_plan({"plans": {"Ent": {"price": "custom"}}}, reg, None) == []
