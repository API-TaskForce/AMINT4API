from amint4api.score import flatten, norm_endpoint, norm_unit, score

REF = {
    "capacity": {"quota_a": {"value": 100, "unit": "sms", "period": {"value": 1, "unit": "MONTH"},
                             "window_type": "rolling", "overage_cost": {"price": 1.4, "value": 100}}},
    "max_power": {"rate_a": {"value": 60, "unit": "requests", "period": {"value": 1, "unit": "MIN"}},
                  "rate_b": {"value": 10, "unit": "requests", "period": {"value": 60, "unit": "SECOND"}}},
    "plans": {"Basic": {"price": 7, "quota": "quota_a", "endpoints": {
        "/*": {"rate": "rate_a"},
        "v1/send": {"workload": {"unit": "sms", "min": 1, "max": 50}, "slow": {"rate": "rate_b"}}}}},
}


def test_normalisation():
    assert norm_unit("sms_messages") == "sms_message" and norm_unit("Emails") == "email"
    assert norm_endpoint("GET /v1/items/:id") == norm_endpoint("v1/items/{item_id}") == "items/{}"
    assert norm_endpoint("POST /v1/send/") == "send" and norm_endpoint("/*") == "*"  # version segment dropped (D18)


def test_flatten_reaches_every_level():
    f = flatten(REF)
    assert f["plans"] == {("basic", 7.0)}
    assert ("basic", "*", "", 60.0, ("s", 60.0)) in f["max_power"]
    assert ("basic", "send", "slow", 10.0, ("s", 60.0)) in f["max_power"]  # alias rate, 60 SECOND == 1 MIN; v1/ dropped (D18)
    assert f["workload"] == {("basic", "send", "sms", 50.0)}
    assert f["window"] and f["overage"] and f["endpoints"] == {("basic", "send")}


def test_names_do_not_matter_values_do():
    gen = {"capacity": {"quota_other_name": {"value": 100, "unit": "sms", "period": {"value": 1, "unit": "MONTH"}}},
           "max_power": {}, "plans": {"basic": {"price": 7.0, "quota": ["quota_other_name"]}}}
    r = score(gen, REF)
    assert r["blocks"]["capacity"]["tp"] == 1 and r["blocks"]["plans"]["tp"] == 1
    assert r["blocks"]["max_power"]["recall"] == 0.0 and r["blocks"]["max_power"]["precision"] is None


def test_disputed_elements_are_neither_hit_nor_miss():
    ref = dict(REF, scoring={"exclude": [{"block": "max_power", "plan": "Basic", "endpoint": "/v1/send"}]})
    gen = {"max_power": {"r": {"value": 99, "unit": "requests", "period": {"value": 1, "unit": "MIN"}}},
           "plans": {"basic": {"endpoints": {"v1/send": {"rate": "r"}}}}}
    r = score(gen, ref)
    assert r["blocks"]["max_power"]["fp"] == 0 and r["excluded_as_disputed"] == 2


def test_unit_alignment_only_when_unambiguous():
    ref = {"capacity": {"a": {"value": 1, "unit": "verification_credits", "period": {"value": 1, "unit": "MONTH"}},
                        "b": {"value": 2, "unit": "whatsapp_messages", "period": {"value": 1, "unit": "MONTH"}}},
           "plans": {"p": {"quota": ["a", "b"]}}}
    gen = {"capacity": {"a": {"value": 1, "unit": "email verification credits", "period": {"value": 1, "unit": "MONTH"}},
                        "b": {"value": 2, "unit": "messages", "period": {"value": 1, "unit": "MONTH"}}},
           "plans": {"p": {"quota": ["a", "b"]}}}
    r = score(gen, ref)
    # a generic unit takes the name of the only reference unit that contains it (known limitation)
    assert r["units_aligned"] == {"email_verification_credit": "verification_credit", "message": "whatsapp_message"}
    assert r["blocks"]["capacity"]["tp"] == 2


def test_a_rate_in_the_wrong_alias_is_an_error():
    ref = {"max_power": {"fast": {"value": 120, "unit": "requests", "period": {"value": 1, "unit": "MIN"}},
                         "slow": {"value": 10, "unit": "requests", "period": {"value": 1, "unit": "MIN"}}},
           "plans": {"p": {"endpoints": {"v1/x": {"healthy_state": {"rate": "fast"}, "review_state": {"rate": "slow"}}}}}}
    gen = {"max_power": ref["max_power"],
           "plans": {"p": {"endpoints": {"v1/x": {"rate": "fast", "review": {"rate": ["slow", "fast"]}}}}}}
    r = score(gen, ref)
    assert r["aliases_aligned"] == {"review": "review_state"}
    mp = r["blocks"]["max_power"]
    # 120 at the endpoint level matches the healthy alias; 10 in review matches; 120 in review is wrong
    assert (mp["tp"], mp["fp"], mp["fn"]) == (2, 1, 0)


def test_alias_equal_to_the_endpoint_rate_is_ignored():
    mp = {"r": {"value": 60, "unit": "requests", "period": {"value": 1, "unit": "MIN"}}}
    ref = {"max_power": mp, "plans": {"p": {"endpoints": {"/*": {"rate": "r"}}}}}
    gen = {"max_power": mp, "plans": {"p": {"endpoints": {"/*": {"rate": "r", "review": {"rate": "r"}}}}}}
    assert score(gen, ref)["blocks"]["max_power"]["fp"] == 0


def test_an_endpoint_rate_equal_to_the_global_one_is_not_redundant():
    r60 = {"value": 60, "unit": "requests", "period": {"value": 1, "unit": "MIN"}}
    ref = {"max_power": {"g": r60, "b": r60},
           "plans": {"p": {"endpoints": {"/*": {"rate": "g"}, "v1/bulk": {"healthy": {"rate": "b"}}}}}}
    gen = {"max_power": {"g": r60, "b": r60},
           "plans": {"p": {"endpoints": {"/*": {"rate": "g"}, "v1/bulk": {"rate": "b"}}}}}
    mp = score(gen, ref)["blocks"]["max_power"]
    assert (mp["tp"], mp["fp"], mp["fn"]) == (2, 0, 0)


def test_plan_suffix_and_version_segment_do_not_count():
    from amint4api.score import norm_endpoint, norm_plan
    assert norm_plan("Free Plan") == norm_plan("free") == "free"
    assert norm_plan("plan") == "plan"
    assert norm_endpoint("POST /v3/email/send") == norm_endpoint("email/send") == "email/send"
    assert norm_endpoint("v1/bulk-email") == "bulk-email" and norm_endpoint("/*") == "*"


def test_aliases_align_by_content_not_by_name():
    from amint4api.score import align_aliases_by_content
    g = {"max_power": {("pro", "send", "account_under_review", 10.0, ("s", 60.0)),
                       ("free", "send", "account_under_review", 10.0, ("s", 60.0)),
                       ("pro", "send", "other", 99.0, ("s", 60.0))}}
    r = {"max_power": {("pro", "send", "under_review_reputation", 10.0, ("s", 60.0)),
                       ("free", "send", "under_review_reputation", 10.0, ("s", 60.0))}}
    m = align_aliases_by_content(g, r)
    assert m == {"account_under_review": "under_review_reputation"}
    assert ("pro", "send", "under_review_reputation", 10.0, ("s", 60.0)) in g["max_power"]


def test_an_api_segment_before_the_version_is_part_of_the_base_url():
    from amint4api.score import norm_endpoint
    assert norm_endpoint("GET /api/v1/search") == norm_endpoint("search") == "search"
    assert norm_endpoint("api/items") == "api/items"


def test_query_and_format_are_not_part_of_the_endpoint():
    from amint4api.score import norm_endpoint
    assert norm_endpoint("search.json?engine=autozone") == norm_endpoint("/search") == "search"


def test_rates_with_a_number_and_a_text_value_do_not_crash_the_scorer():
    from amint4api.score import match_rates
    g = {("pro", "send", "", 10.0, ("s", 60.0)), ("pro", "send", "", "custom", ("s", 60.0))}
    r = {("pro", "send", "x", 10.0, ("s", 60.0))}
    fps, fns = match_rates(g, r)
    assert ("pro", "send", "", "custom", ("s", 60.0)) in fps


def test_a_describing_parenthesis_is_not_part_of_the_plan_name():
    from amint4api.score import align_plan_names
    ref = {"plans": {"api_pro": {}, "api_pro_10_million_calls": {}, "api_enterprise": {}}}
    gen = {"plans": {"API Pro": {}, "API Pro (10 million calls)": {}, "API Enterprise (50 million API calls)": {}}}
    renamed, out = align_plan_names(gen, ref)
    assert renamed == {"API Enterprise (50 million API calls)": "API Enterprise"}
    assert "API Pro (10 million calls)" in out["plans"]
