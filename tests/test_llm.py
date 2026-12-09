"""LLMClient without network: a fake Messages API with one pause_turn."""
from types import SimpleNamespace as NS

import pytest

from amint4api import llm as llm_mod
from amint4api.config import LLMSettings


def usage(inp, out, searches=0):
    return NS(input_tokens=inp, output_tokens=out, cache_read_input_tokens=0,
              cache_creation_input_tokens=0, server_tool_use=NS(web_search_requests=searches))


class FakeMessages:
    def __init__(self):
        self.calls = []
        self.responses = [
            NS(stop_reason="pause_turn", usage=usage(50_000, 100, 2), content=[
                NS(type="server_tool_use", name="web_search", input={"query": "mailersend rate limits"}),
                NS(type="web_search_tool_result", content=[NS(url="https://developers.mailersend.com/a")]),
            ]),
            NS(stop_reason="end_turn", usage=usage(120_000, 2_000, 1), content=[
                NS(type="text", text='{"api_name": "M", "sources": []}'),
            ]),
        ]

    def create(self, **params):
        self.calls.append(params)
        return self.responses[len(self.calls) - 1]


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    fake = FakeMessages()
    monkeypatch.setattr(llm_mod, "Anthropic", lambda **kw: NS(messages=fake))
    c = llm_mod.LLMClient(LLMSettings())
    return c, fake


def test_pause_turn_loop_usage_and_cost(client):
    c, fake = client
    res = c.call("p", stage="S1", agent="core", prompt_version="v", tools=[{"type": "x"}])
    assert len(fake.calls) == 2
    assert fake.calls[0]["output_config"] == {"effort": "medium"}
    assert "temperature" not in fake.calls[0]
    assert fake.calls[1]["messages"][-1]["role"] == "assistant"   # paused content sent back
    assert res.text == '{"api_name": "M", "sources": []}'
    assert res.searched_urls == ["https://developers.mailersend.com/a"]
    assert res.search_queries == ["mailersend rate limits"]
    r = res.record
    assert (r.requests, r.input_tokens, r.web_search_requests, r.long_tier_requests) == (2, 170_000, 3, 1)
    # 50K*0.10 + 100*0.50 + 120K*0.50 + 2K*2.50 (per MTok) + 3 searches * $0.01
    expected = (50_000 * 0.10 + 100 * 0.50 + 120_000 * 0.50 + 2_000 * 2.50) / 1e6 + 0.03
    assert r.cost_usd == pytest.approx(expected, abs=1e-6)


def test_server_tool_counters_are_kept(client):
    c, fake = client
    res = c.call("p", stage="S1", agent="core", prompt_version="v", tools=[{"type": "x"}])
    assert res.record.server_tool_use == {"web_search_requests": 3}
