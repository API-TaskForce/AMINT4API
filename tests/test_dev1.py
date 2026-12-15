"""Domain-agnostic changes of 2.4.0.dev1."""
from amint4api.extraction import EXTRACTORS, is_volume_name
from amint4api.generation import _fact_paths, free_plan_errors
from amint4api.score import norm_endpoint, norm_unit


def test_code_names_are_plans_not_volumes():
    assert not any(is_volume_name(n) for n in ("AB-200", "AB-1000 plan", "x100"))
    assert all(is_volume_name(n, ["Basic"]) for n in ("10k", "Basic 10k", "5 million plan", "50,000 units plan"))
    # D30: a word that is not a plan, followed by a volume, names a plan
    assert not any(is_volume_name(n, ["Free", "Custom"]) for n in ("AB 10", "Name 500k", "Cloud 1M"))


def test_operations_are_extracted_by_the_endpoint_extractor():
    assert "operation" in EXTRACTORS["endpoints"]


def test_a_scope_in_prose_is_not_a_path():
    assert _fact_paths({"endpoint": "the status and list routes under /jobs"}) == []
    assert _fact_paths({"endpoint": "GET /v1/list + POST /v1/a"}) == ["list", "a"]


def test_a_free_plan_under_another_name_is_enough():
    reg = {"facts": [{"id": "F1", "kind": "quota", "plan": "free", "context": None}]}
    assert free_plan_errors({"plans": {"Starter": {"price": 0}}}, reg) == []
    assert free_plan_errors({"plans": {"Starter": {"price": 9}}}, reg)


def test_no_domain_word_is_dropped_from_units_and_path_parameters_compare_by_position():
    assert norm_unit("kind_a_messages") == "kind_a_message"
    assert norm_endpoint("v1/items/:id") == norm_endpoint("items/<item_id>") == "items/{}"


def test_plan_names_ignore_separators():
    from amint4api.score import norm_plan
    assert norm_plan("AB-100") == norm_plan("ab_100") == norm_plan("Ab 100 Plan") == "ab_100"
