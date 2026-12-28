import json
from types import SimpleNamespace as NS

from amint4api import merge, verification
from amint4api.config import Settings
from amint4api.runlog import Run

MONTH = {"value": 1, "unit": "MONTH"}


def fact(kind, plan, value, **k):
    return {"kind": kind, "plan": plan, "value": value, "quote": "q", "page_id": "S01", "url": "u",
            "extractor": "pricing", "verified": True, "kind_ok": True, "currency": "USD", **k}


def ladder(kind, per_unit):
    out = []
    for plan, price, quota, unit in per_unit:
        out += [fact("plan_price", plan, price, period=MONTH), fact("quota", plan, quota, period=MONTH),
                fact(kind, plan, unit, per=1000)]
    return out


def test_price_that_restates_the_plan_is_marked_in_the_whole_ladder():
    for kind in ("usage_price", "overage_price"):
        facts = ladder(kind, [("A", 40, 10_000, 4), ("B", 100, 35_000, 3), ("C", 250, 100_000, 2.5)])
        assert verification.mark_derived_prices(facts) == 3      # 100 / 35 = 2.86, shown as 3
        assert [f["kind"] for f in facts if f.get("derived_price")] == [kind] * 3


def test_a_match_by_chance_in_one_plan_is_not_marked():
    facts = ladder("overage_price", [("A", 20, 10_000, 2), ("B", 50, 10_000, 1.5), ("C", 80, 10_000, 1)])
    assert verification.mark_derived_prices(facts) == 0
    two = ladder("overage_price", [("A", 20, 10_000, 2), ("B", 30, 10_000, 3)])
    assert verification.mark_derived_prices(two) == 0            # too few plans to tell
    other_period = ladder("usage_price", [("A", 40, 10_000, 4), ("B", 30, 10_000, 3), ("C", 20, 10_000, 2)])
    for f in other_period:
        if f["kind"] == "quota":
            f["period"] = {"value": 1, "unit": "DAY"}
    assert verification.mark_derived_prices(other_period) == 0


class FakeLLM:
    answer = staticmethod(lambda prompt: "{}")

    def __init__(self, s):
        pass

    def call(self, prompt, **k):
        return NS(text=self.answer(prompt), record=NS(as_dict=lambda: {}))


def run_verify(tmp_path, monkeypatch, facts, answer):
    monkeypatch.setattr(FakeLLM, "answer", staticmethod(answer))
    monkeypatch.setattr(verification, "LLMClient", FakeLLM)
    run = Run("x", Settings(), runs_dir=tmp_path)
    return verification.verify({"pricing": facts}, {"S01": {"url": "u"}}, lambda pid: "text", Settings(), run)


def test_rejected_facts_are_marked_and_the_rest_kept(tmp_path, monkeypatch):
    facts = [fact("plan_price", "A", 10), fact("plan_price", "B", 10), fact("operation", None, None),
             {"error": "x", "page_id": "S01"}]
    seen = []

    def answer(prompt):
        seen.append(prompt)
        return json.dumps({"checks": [{"id": 1, "supported": True, "field": None, "reason": "ok"},
                                      {"id": 2, "supported": False, "field": "plan", "reason": "it is A"},
                                      {"id": 9, "supported": False}]})

    stats = run_verify(tmp_path, monkeypatch, facts, answer)
    assert stats["checked"] == 2 and stats["rejected"] == 1 and stats["calls"] == 1
    assert facts[0]["supported"] is True and facts[1]["check"]["field"] == "plan"
    assert "supported" not in facts[2] and "operation\"" not in seen[0].split("## FACTS")[1]


def test_facts_are_kept_when_the_check_fails(tmp_path, monkeypatch):
    facts = [fact("plan_price", "A", 10)]
    stats = run_verify(tmp_path, monkeypatch, facts, lambda p: "no json")
    assert stats["calls_failed"] == 1 and stats["without_answer"] == 1 and "supported" not in facts[0]


def test_long_pages_are_checked_in_batches(tmp_path, monkeypatch):
    facts = [fact("plan_price", "A", i + 1) for i in range(verification.BATCH + 5)]
    stats = run_verify(tmp_path, monkeypatch, facts,
                       lambda p: json.dumps({"checks": [{"id": 1, "supported": False}]}))
    assert stats["calls"] == 2 and facts[0]["supported"] is False and facts[verification.BATCH]["supported"] is False


def test_merge_leaves_out_and_counts_rejected_facts(tmp_path):
    (tmp_path / "facts").mkdir()
    pricing = [fact("plan_price", "A", 10), fact("plan_price", "B", 10, supported=False),
               fact("usage_price", "A", 1, supported=True, derived_price=True)]
    for name in merge.EXTRACTORS:
        (tmp_path / "facts" / f"{name}.json").write_text(json.dumps(pricing if name == "pricing" else []))
    facts, dropped = merge.load_facts(tmp_path)
    assert [f["plan"] for f in facts] == ["A"] and dropped["unsupported"] == 1 and dropped["derived_price"] == 1
