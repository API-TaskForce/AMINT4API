import json
from types import SimpleNamespace as NS

from amint4api import extraction, verification
from amint4api.config import Settings
from amint4api.runlog import Run

PRICING = "# Plans\n\n| Plan | Price |\n| --- | --- |\n| Basic plan | $10 / month |\n| Pro | $50 / month |\n"
LIMITS = "Basic: 1,000 requests per day. Pro: 10,000 requests per day. Enterprise: 60 requests per minute."


def test_plan_key_and_vocabulary():
    assert extraction.plan_key("Basic plan") == extraction.plan_key("basic") == "basic"
    facts = [{"plan": "Basic plan"}, {"plan": "basic"}, {"plan": "Pro"}, {"plan": None}]
    assert extraction.build_vocabulary(facts) == ["Basic plan", "Pro"]


def test_extract_runs_e1_first_and_checks_facts(tmp_path, monkeypatch):
    snap = tmp_path / "snap"
    snap.mkdir()
    (snap / "S01.md").write_text(PRICING)
    (snap / "S02.md").write_text(LIMITS)
    routing = {"pages": [{"id": "S01", "url": "https://x.com/pricing"}, {"id": "S02", "url": "https://x.com/limits"}],
               "extractors": {"pricing": ["S01"], "quotas": ["S02"], "rate_limits": ["S02"], "endpoints": []}}
    seen_prompts = []

    def answer(prompt):
        seen_prompts.append(prompt)
        if "# Fact Checker" in prompt:
            return {"checks": []}
        if "# Pricing Extractor" in prompt:
            return {"facts": [
                {"kind": "plan_price", "plan": "Basic plan", "value": 10, "currency": "USD",
                 "period": {"value": 1, "unit": "MONTH"}, "quote": "| Basic plan | $10 / month |", "confidence": 0.9},
                {"kind": "plan_price", "plan": "Pro", "value": 50, "quote": "Pro | $50 / month", "confidence": 0.9}]}
        if "# Quota Extractor" in prompt:
            return {"facts": [
                {"kind": "quota", "plan": "basic", "metric": "requests", "value": 1000,
                 "period": {"value": 1, "unit": "DAY"}, "quote": "Basic: 1,000 requests per day", "confidence": 0.9},
                {"kind": "quota", "plan": "Pro", "metric": "requests", "value": 20000,
                 "quote": "Pro: 20,000 requests per day", "confidence": 0.5}]}
        return {"facts": [{"kind": "quota", "plan": "Enterprise", "value": 60,
                           "quote": "Enterprise: 60 requests per minute", "confidence": 0.8}]}

    rec = NS(as_dict=lambda: {})

    class FakeLLM:
        def __init__(self, s):
            pass

        def call(self, prompt, **k):
            return NS(text=json.dumps(answer(prompt)), record=rec)

    monkeypatch.setattr(extraction, "LLMClient", FakeLLM)
    monkeypatch.setattr(verification, "LLMClient", FakeLLM)
    run = Run("x", Settings(), runs_dir=tmp_path / "runs")
    summary = extraction.extract(routing, snap, Settings(), run, workers=2)
    assert summary["plans"] == ["Basic plan", "Pro"]
    assert "- Basic plan" in [p for p in seen_prompts if "# Quota Extractor" in p][0]
    q = json.loads((run.dir / "facts" / "quotas.json").read_text())
    assert [f["verified"] for f in q] == [True, False]          # 20,000 is not in the page
    assert q[0]["plan_known"] is True
    r = json.loads((run.dir / "facts" / "rate_limits.json").read_text())
    assert r[0]["kind_ok"] is False and r[0]["plan_known"] is False
    assert summary["stats"]["quotas"]["unverified"] == 1
