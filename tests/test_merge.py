from amint4api import merge as mg


def fact(**k):
    base = {"kind": "quota", "plan": None, "endpoint": None, "context": None, "metric": "emails",
            "value": 100, "min": None, "max": None, "period": {"value": 1, "unit": "MONTH"},
            "window_type": None, "currency": None, "per": None, "quote": "q", "page_id": "S01",
            "url": "https://x.com/a", "extractor": "quotas", "verified": True, "kind_ok": True}
    base.update(k)
    return base


MAPPING = {"endpoints": {"POST /v1/send": "POST /v1/send", "send operation": "POST /v1/send"},
           "metrics": {"emails": "emails", "email": "emails", "api calls": "requests"},
           "contexts": {"shown in euros": "informational", "billed yearly": "billed_yearly"}}


def test_duplicates_join_and_conflicts_are_kept():
    facts = [fact(plan="Basic plan", page_id="S01"), fact(plan="basic", metric="email", page_id="S02"),
             fact(plan="Pro", value=1000, page_id="S01"), fact(plan="Pro", value="1,500", page_id="S03")]
    reg = mg.merge(facts, MAPPING, ["Basic plan", "Pro"])
    by_plan = {r["plan"]: r for r in reg["facts"]}
    assert len(reg["facts"]) == 2
    assert by_plan["Basic plan"]["values"][0]["pages"] == ["S01", "S02"] and not by_plan["Basic plan"]["conflict"]
    assert by_plan["Pro"]["conflict"] and {v["value"] for v in by_plan["Pro"]["values"]} == {1000.0, 1500.0}


def test_endpoint_synonyms_and_informational_context():
    facts = [fact(kind="rate", endpoint="send operation", metric="api calls", period={"value": 1, "unit": "MIN"}),
             fact(kind="rate", endpoint="POST /v1/send", metric="api calls", period={"value": 1, "unit": "MINUTE"}),
             fact(kind="plan_price", context="shown in euros", value=5)]
    reg = mg.merge(facts, MAPPING, [])
    assert len(reg["facts"]) == 1
    r = reg["facts"][0]
    assert r["endpoint"] == "POST /v1/send" and r["metric"] == "requests" and r["period"]["unit"] == "MINUTE"
    assert len(r["evidence"]) == 2


def test_window_is_not_a_conflict_and_vote_picks_the_most_pages():
    facts = [fact(plan="Pro", page_id="S01"), fact(plan="Pro", page_id="S02", window_type="rolling"),
             fact(plan="Pro", page_id="S03"), fact(plan="Pro", value=900, page_id="S04"),
             fact(plan="Basic plan", value=1, page_id="S01"), fact(plan="Basic plan", value=2, page_id="S02")]
    reg = mg.merge(facts, MAPPING, ["Basic plan", "Pro"])
    by_plan = {r["plan"]: r for r in reg["facts"]}
    pro = by_plan["Pro"]
    assert pro["window_type"] == "rolling" and pro["window_conflict"] is None
    assert pro["conflict"] and pro["chosen"]["value"] == 100.0
    assert by_plan["Basic plan"]["conflict"] and by_plan["Basic plan"]["chosen"] is None
    assert reg["stats"]["chosen_by_vote"] == 1 and reg["stats"]["conflicts_tied"] == 1


def test_container_and_units_joined_by_names_are_not_voted():
    m = {"endpoints": {}, "metrics": {"widget objects": "widgets", "widgets per request": "widgets"}, "contexts": {}}
    facts = [fact(kind="request_limit", metric="widget objects", value=500, period=None, page_id="S01"),
             fact(kind="request_limit", metric="widget objects", value=500, period=None, page_id="S02"),
             fact(kind="request_limit", metric="widgets per request", value=35000, period=None, page_id="S02")]
    reg = mg.merge(facts, m, [])
    r = reg["facts"][0]
    assert r["conflict"] and r["metric_split"] and r["chosen"] is None
    assert {v["value"]: v["metric_as_written"] for v in r["values"]} == {500.0: ["widget objects"],
                                                                         35000.0: ["widgets per request"]}
    assert reg["stats"]["metric_splits"] == 1 and reg["stats"]["conflicts_tied"] == 0


def test_monthly_equivalent_of_a_yearly_price_is_relabelled():
    facts = [fact(kind="plan_price", plan="Pro", metric=None, value=88, period={"value": 1, "unit": "MONTH"}, page_id="S01"),
             fact(kind="plan_price", plan="Pro", metric=None, value=1056, period={"value": 1, "unit": "YEAR"}, page_id="S01"),
             fact(kind="plan_price", plan="Pro", metric=None, value=110, period={"value": 1, "unit": "MONTH"},
                  context="monthly billing", page_id="S02")]
    reg = mg.merge(facts, {"endpoints": {}, "metrics": {}, "contexts": {"monthly billing": "monthly_billing"}}, ["Pro"])
    by_value = {r["values"][0]["value"]: r for r in reg["facts"]}
    assert by_value[88.0]["context"] == "billed_yearly_per_month" and by_value[110.0]["context"] == "monthly_billing"
    assert reg["stats"]["yearly_equivalents_relabelled"] == 1


def test_plan_sold_in_sizes_is_not_a_contradiction():
    facts = [fact(plan="Small", value=10000, page_id="S01"),
             fact(plan="Small", value="custom", min=10000, max=50000, page_id="S02"),
             fact(plan="Small", value=50000, page_id="S03"),
             fact(plan="Big", value=3000000, min=3000000, page_id="S01"),
             fact(plan="Big", value="custom", min=3000000, page_id="S02")]
    reg = mg.merge(facts, MAPPING, ["Small", "Big"])
    by_plan = {r["plan"]: r for r in reg["facts"]}
    small, big = by_plan["Small"], by_plan["Big"]
    assert small["plan_sizes"] == [10000.0, 50000.0] and small["chosen"]["value"] == 10000.0
    assert "plan_sizes" not in big            # an open range ("over N") is not a set of sizes
    assert reg["stats"]["plan_sizes"] == 1


def test_plan_sizes_from_a_range_stated_in_another_fact():
    def q(fid, plan, values):
        return {"id": fid, "kind": "quota", "plan": plan, "context": None, "metric": "emails",
                "period": {"value": 1, "unit": "MONTH"}, "conflict": len(values) > 1, "metric_split": True,
                "chosen": None, "values": values}
    sized = q("F1", "Starter", [{"value": 10000.0}, {"value": 50000.0}])
    rng = q("F2", None, [{"value": 5000000.0, "min": 10000, "max": 5000000}])
    other = q("F3", "Pro", [{"value": 10.0}, {"value": 20.0}])
    assert mg.mark_plan_sizes([sized, rng, other]) == 1
    assert sized["plan_sizes"] == [10000.0, 50000.0] and sized["chosen"]["value"] == 10000.0
    assert "plan_sizes" not in other


def test_unit_takes_the_word_the_quota_and_price_facts_use():
    facts = [{"kind": "quota", "metric": "emails"}, {"kind": "overage_price", "metric": "emails"},
             {"kind": "request_limit", "metric": "messages"}, {"kind": "quota", "metric": "message"}]
    mapping = {"metrics": {"emails": "messages", "messages": "messages", "message": "messages"}}
    assert mg.prefer_written_units(facts, mapping) == 1
    assert set(mapping["metrics"].values()) == {"emails"}


def test_volume_named_plans_become_volume_tiers():
    from amint4api.extraction import is_volume_name
    assert all(is_volume_name(n, ["Basic"]) for n in ("10k", "50,000 emails plan", "Basic 10k", "5 million plan"))
    assert not any(is_volume_name(n) for n in ("Pro", "Free Plan", "base plan", "100 emails per month for testing"))
    facts = [{"kind": "plan_price", "plan": "10,000 emails plan", "endpoint": None, "context": None, "metric": None,
              "value": 15, "min": None, "max": None, "period": None, "per": None, "currency": "USD",
              "page_id": "S01", "url": "u", "quote": "q", "extractor": "pricing"}]
    reg = mg.merge(facts, {"endpoints": {}, "metrics": {}, "contexts": {}}, ["Basic", "10,000 emails plan"])
    f = reg["facts"][0]
    assert f["plan"] is None and f["context"] == "volume_tier_10_000_emails_plan"


def test_a_purchasable_range_gives_the_plan_its_smallest_size():
    def q(fid, plan, ctx, values, kind="quota"):
        return {"id": fid, "kind": kind, "plan": plan, "context": ctx, "metric": "emails",
                "period": {"value": 1, "unit": "MONTH"}, "conflict": len(values) > 1, "chosen": None, "values": values}
    reg = [q("F1", "Basic", "maximum_purchasable_volume", [{"value": "custom", "min": 10000, "max": None}]),
           q("F2", "Basic", None, [{"value": 15.0}], kind="plan_price"),
           q("F3", "Top", "maximum_purchasable_volume", [{"value": "custom", "min": 3000000, "max": None}]),
           q("F4", "Top", None, [{"value": "custom"}], kind="plan_price")]
    assert mg.mark_plan_minimums(reg) == 1
    assert reg[0]["context"] is None and reg[0]["chosen"]["value"] == 10000.0
    assert reg[2]["context"] == "maximum_purchasable_volume"   # a plan sold on request keeps it


def test_a_plus_volume_written_as_custom_gives_the_plan_its_smallest_size():
    def q(fid, plan, ctx, values, kind="quota"):
        return {"id": fid, "kind": kind, "plan": plan, "context": ctx, "metric": "emails",
                "period": {"value": 1, "unit": "MONTH"}, "conflict": False, "chosen": None, "values": values}
    reg = [q("F1", "Basic", None, [{"value": "custom", "min": 10000, "max": None}]),
           q("F2", "Basic", None, [{"value": 15.0}], kind="plan_price"),
           q("F3", "Pro", "maximum_purchasable_volume", [{"value": 10000.0, "min": None, "max": None}]),
           q("F4", "Pro", None, [{"value": 16.5}], kind="plan_price")]
    assert mg.mark_plan_minimums(reg) == 2
    assert reg[0]["chosen"]["value"] == 10000.0 and reg[2]["chosen"]["value"] == 10000.0 and reg[2]["context"] is None


def test_a_query_string_or_a_format_suffix_is_not_an_endpoint():
    from amint4api.merge import bare_path
    assert bare_path("/search.json?engine=a") == bare_path("/search?engine=b") == "/search"
    assert bare_path("GET /v1/items/{id}.xml") == "GET /v1/items/{id}"
