"""Thin client for the Claude Messages API.

Follows the conventions of the improved A-MINT (src/amint/ai/anthropic_api.py):
native Anthropic client, temperature omitted, effort sent as output_config.effort,
explicit HTTP timeout and retries, and one usage record per call with the model.

Adds what discovery needs: server tools (web search), the pause_turn loop, the
list of URLs returned by the search tool, and the cost of each call.
"""
from __future__ import annotations

import time
from dataclasses import asdict, dataclass, field
from typing import Any

from anthropic import Anthropic

from .config import PRICES, WEB_SEARCH_PRICE_PER_SEARCH, LLMSettings, api_key


@dataclass
class CallRecord:
    """One logical call (it may span several requests because of pause_turn)."""

    stage: str
    agent: str
    prompt_version: str
    model: str
    effort: str | None
    requests: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_input_tokens: int = 0
    cache_creation_input_tokens: int = 0
    web_search_requests: int = 0
    server_tool_use: dict = field(default_factory=dict)   # every counter the API reports
    max_request_input_tokens: int = 0     # largest single request, to see the 100K price tier
    long_tier_requests: int = 0
    cost_usd: float = 0.0
    latency_s: float = 0.0
    stop_reason: str | None = None
    error: str | None = None

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass
class LLMResult:
    text: str
    searched_urls: list[str] = field(default_factory=list)
    search_queries: list[str] = field(default_factory=list)
    record: CallRecord | None = None


def _request_cost(model: str, usage: Any) -> tuple[float, int, bool]:
    """Cost of one request, its prompt size, and whether the long-prompt rate applies."""
    p = PRICES[model]
    prompt_tokens = (
        (usage.input_tokens or 0)
        + (getattr(usage, "cache_read_input_tokens", 0) or 0)
        + (getattr(usage, "cache_creation_input_tokens", 0) or 0)
    )
    long_tier = prompt_tokens > p["tier_limit_tokens"]
    rate_in = p["input_long"] if long_tier else p["input"]
    rate_out = p["output_long"] if long_tier else p["output"]
    # Cache reads and writes are billed at the input rate here; no caching is used yet.
    cost = prompt_tokens * rate_in / 1e6 + (usage.output_tokens or 0) * rate_out / 1e6
    stu = getattr(usage, "server_tool_use", None)
    searches = (getattr(stu, "web_search_requests", 0) or 0) if stu else 0
    cost += searches * WEB_SEARCH_PRICE_PER_SEARCH
    return cost, prompt_tokens, long_tier


class LLMClient:
    def __init__(self, settings: LLMSettings):
        self.s = settings
        self.client = Anthropic(
            api_key=settings.control.api_key if settings.control else api_key(), timeout=settings.http_timeout_s, max_retries=settings.http_max_retries
        )

    def check_access(self) -> None:
        """Ask the provider for the model (free): it raises if the key or the model are not valid."""
        self.client.models.retrieve(self.s.model)

    def _params(self, messages: list, system: str | None, tools: list | None) -> dict:
        params: dict[str, Any] = {
            "model": self.s.model,
            "max_tokens": self.s.max_tokens,
            "messages": messages,
        }
        if system:
            params["system"] = system
        if tools:
            params["tools"] = tools
        if self.s.effort:
            params["output_config"] = {"effort": self.s.effort}
        return params

    def call(
        self,
        prompt: str,
        *,
        stage: str,
        agent: str,
        prompt_version: str,
        system: str | None = None,
        tools: list | None = None,
        max_pause_turns: int = 5,
    ) -> LLMResult:
        rec = CallRecord(stage=stage, agent=agent, prompt_version=prompt_version,
                         model=self.s.model, effort=self.s.effort)
        messages: list = [{"role": "user", "content": prompt}]
        searched: list[str] = []
        queries: list[str] = []
        texts: list[str] = []
        start = time.time()
        try:
            for _ in range(max_pause_turns + 1):
                if self.s.control:
                    self.s.control.check()
                resp = self.client.messages.create(**self._params(messages, system, tools))
                rec.requests += 1
                u = resp.usage
                rec.input_tokens += u.input_tokens or 0
                rec.output_tokens += u.output_tokens or 0
                rec.cache_read_input_tokens += getattr(u, "cache_read_input_tokens", 0) or 0
                rec.cache_creation_input_tokens += getattr(u, "cache_creation_input_tokens", 0) or 0
                stu = getattr(u, "server_tool_use", None)
                rec.web_search_requests += (getattr(stu, "web_search_requests", 0) or 0) if stu else 0
                if stu is not None:
                    counters = stu.model_dump() if hasattr(stu, "model_dump") else vars(stu)
                    for k, v in counters.items():
                        if isinstance(v, (int, float)):
                            rec.server_tool_use[k] = rec.server_tool_use.get(k, 0) + v
                cost, prompt_tokens, long_tier = _request_cost(self.s.model, u)
                rec.cost_usd += cost
                if self.s.control:
                    self.s.control.spend(cost)
                rec.max_request_input_tokens = max(rec.max_request_input_tokens, prompt_tokens)
                rec.long_tier_requests += int(long_tier)
                rec.stop_reason = resp.stop_reason

                for block in resp.content or []:
                    btype = getattr(block, "type", None)
                    if btype == "text":
                        texts.append(block.text)
                    elif btype == "server_tool_use" and getattr(block, "name", "") == "web_search":
                        q = (getattr(block, "input", None) or {}).get("query")
                        if q:
                            queries.append(q)
                    elif btype == "web_search_tool_result":
                        content = getattr(block, "content", None)
                        if isinstance(content, list):
                            searched.extend(r.url for r in content if getattr(r, "url", None))

                if resp.stop_reason != "pause_turn":
                    break
                # Continue the paused turn: send the assistant content back unchanged.
                messages = messages + [{"role": "assistant", "content": resp.content}]
        except Exception as exc:  # recorded, then raised to the caller
            rec.error = f"{type(exc).__name__}: {exc}"
            rec.latency_s = round(time.time() - start, 3)
            exc.call_record = rec  # type: ignore[attr-defined]  # so the run log keeps the failed call
            raise
        rec.latency_s = round(time.time() - start, 3)
        rec.cost_usd = round(rec.cost_usd, 6)
        return LLMResult(text="\n".join(texts), searched_urls=searched, search_queries=queries, record=rec)
