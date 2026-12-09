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
