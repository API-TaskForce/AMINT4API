import json
from types import SimpleNamespace as NS

from amint4api import routing
from amint4api.config import Settings
from amint4api.runlog import Run

PAGE = "# Limits\n\n| Plan | Requests/day |\n| --- | --- |\n| Free | 100 |\n"


def test_quote_in_page_ignores_table_bars_and_case():
    assert routing.quote_in_page("Free 100", PAGE)
    assert routing.quote_in_page("plan requests/day", PAGE)
    assert not routing.quote_in_page("Pro 500", PAGE)


def test_route_keeps_and_drops(tmp_path, monkeypatch):
    snap = tmp_path / "snap"
    snap.mkdir()
    (snap / "S01.md").write_text(PAGE)
    (snap / "S02.md").write_text("Our company story.")
    (snap / "index.json").write_text(json.dumps({"pages": [
        {"id": "S01", "url": "https://x.com/limits", "approx_tokens": 20},
        {"id": "S02", "url": "https://x.com/about", "approx_tokens": 5},
        {"id": "S03", "url": "https://x.com/gone", "error": "HTTP 404"}]}))
    answers = {
        "https://x.com/limits": '{"blocks": ["quotas"], "evidence": [{"block": "quotas", "quote": "Free | 100"}], "confidence": 0.9}',
        "https://x.com/about": '{"blocks": [], "evidence": [], "confidence": 0.95}',
    }
    rec = NS(as_dict=lambda: {"requests": 1, "input_tokens": 1, "output_tokens": 1, "web_search_requests": 0,
                              "long_tier_requests": 0, "cost_usd": 0.0})

    class FakeLLM:
        def __init__(self, s):
            pass

        def call(self, prompt, **k):
            url = next(u for u in answers if f"URL: {u}" in prompt)
            return NS(text=answers[url], record=rec)

    monkeypatch.setattr(routing, "LLMClient", FakeLLM)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    run = Run("x", Settings(), runs_dir=tmp_path / "runs")
    r = routing.route(snap, Settings(), run, workers=2)
    assert r["extractors"]["quotas"] == ["S01"]
    assert r["stats"]["kept"] == 1 and r["stats"]["pages"] == 2
    assert r["pages"][0]["evidence"][0]["verified"] is True
    assert (run.dir / "routing.json").exists()
