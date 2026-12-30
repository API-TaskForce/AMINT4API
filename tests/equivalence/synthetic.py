"""The synthetic case (T005): invented pages and an invented model, free to record.

It goes through what a real case may not contain: a paused web search, a JSON answer to repair, a
failed call, a quote that is not in the page, a contradiction between two pages, a Datasheet to
correct, a page that only answers under www, a missing page and a browser that fails.

    python tests/equivalence/record.py synthetic
"""
from __future__ import annotations

import json
import re
import threading
from collections import Counter

from anthropic.types import Message

API = {"slug": "acme", "name": "Acme Things API", "seed_url": "https://acme.test/pricing", "domains": ["acme.test"]}
DATE = "2026-01-15"

FILLER = "<p>" + "Acme stores things and gives them back when they are needed. " * 8 + "</p>"
PRICING = f"""<html><head><title>Pricing</title></head><body><nav><a href="/docs/api">API</a>
<a href="/docs/limits">Limits</a><a href="/docs/gone">Old</a></nav><main><h1>Pricing</h1>
<table><tr><th>Plan</th><th>Price</th><th>Requests</th></tr>
<tr><td>Free</td><td>$0 per month</td><td>1,000 requests per month</td></tr>
<tr><td>Pro</td><td>$20 per month</td><td>50,000 requests per month</td></tr></table>{FILLER}</main></body></html>"""
LIMITS = f"""<html><body><main><h1>Limits</h1><p>The Pro plan includes 60,000 requests per month.</p>
<p>Every plan can send 10 requests per second.</p>{FILLER}</main></body></html>"""
REFERENCE = f"""<html><body><main><h1>Reference</h1><h2>POST /v1/things</h2>
<p>Creating a thing consumes 2 requests of the quota.</p>{FILLER}</main></body></html>"""
SITEMAP = """<urlset><url><loc>https://acme.test/pricing</loc></url><url><loc>https://acme.test/docs/limits</loc></url>
<url><loc>https://other.test/page</loc></url></urlset>"""

PAGES = {
    "https://acme.test/pricing": (200, PRICING),
    "https://acme.test/robots.txt": (404, ""),
    "https://acme.test/sitemap.xml": (200, SITEMAP),
    "https://acme.test/docs/limits": (403, ""),
    "https://www.acme.test/docs/limits": (200, LIMITS),
    "https://acme.test/docs/api": (200, REFERENCE),
    "https://acme.test/docs/gone": (404, ""),
    "https://www.acme.test/docs/gone": (404, ""),
}


def fetch(url: str, timeout: float = 20.0) -> tuple[int, str]:
    return PAGES[url]


def render_pages(pages: list[dict], out_dir) -> None:
    from amint4api import snapshot
    for p in pages:
        if p["url"].endswith("/docs/api"):
            p.update(rendered=False, render_error="TargetClosedError")
            continue
        p.update(clipped_removed=0, frames_inlined=0)
        if p["url"].endswith("/pricing"):
            snapshot.apply_render(p, PRICING.replace("<h1>Pricing</h1>", "<h1>Pricing</h1><p>Prices in USD.</p>"), 200, out_dir)
        elif p["url"].endswith("/docs/limits"):       # much shorter than the plain download: rejected
            snapshot.apply_render(p, "<html><body><main>Loading</main></body></html>", 200, out_dir)
        else:
            snapshot.apply_render(p, "<html><body>Not found</body></html>", 404, out_dir)


class OverloadedError(Exception):
    pass


def _fact(kind, value, quote, **fields):
    base = dict.fromkeys(("plan", "endpoint", "context", "metric", "min", "max", "period", "window_type", "currency", "per"))
    return {**base, "kind": kind, "value": value, "quote": quote, "confidence": 0.9, **fields}


MONTH, SECOND = {"value": 1, "unit": "MONTH"}, {"value": 1, "unit": "SECOND"}
FACTS = {
    ("Pricing", "pricing"): [
        _fact("plan_price", 0, "$0 per month", plan="Free", period=MONTH, currency="USD"),
        _fact("plan_price", 20, "$20 per month", plan="Pro", period=MONTH, currency="USD"),
        _fact("plan_price", 99, "$99 per month", plan="Team", period=MONTH, currency="USD")],      # not in the page
    ("Quota", "pricing"): [
        _fact("quota", 1000, "1,000 requests per month", plan="Free", metric="requests", period=MONTH),
        _fact("quota", 50000, "50,000 requests per month", plan="Pro", metric="requests", period=MONTH)],
    ("Quota", "limits"): [
        _fact("quota", 60000, "60,000 requests per month", plan="Pro", metric="API requests", period=MONTH)],
    ("Rate Limit", "limits"): [
        _fact("rate", 10, "10 requests per second", endpoint="every endpoint", metric="requests", period=SECOND)],
    ("Endpoint Consumption", "api"): [
        _fact("operation", None, "POST /v1/things", endpoint="POST /v1/things"),
        _fact("request_consumption", 2, "consumes 2 requests", endpoint="POST /v1/things", metric="requests")],
}
BLOCKS = {"pricing": {"pricing": "$20 per month", "quotas": "50,000 requests per month"},
          "limits": {"quotas": "60,000 requests per month", "rate_limits": "10 requests per second"},
          "api": {"endpoints": "POST /v1/things", "rate_limits": "2 requests of the quota"}}

DATASHEET = """associated_saas: Acme Things API
type: api_first
url: https://acme.test/pricing
syntax_version: 0.3
date: {date}
currency: USD
consumption_units: [requests]
capacity:
  quota_requests_free:
    value: 1000  # {quota_free}
    unit: requests
    period: {{value: 1, unit: MONTH}}
  quota_requests_pro:
    value: {pro_value}  # {quota_pro}
    unit: requests
    period: {{value: 1, unit: MONTH}}
max_power:
  rate_requests:
    value: 10  # {rate}
    unit: requests
    period: {{value: 1, unit: SECOND}}
plans:
{plans}{conflicts}"""
PLAN = """  {name}:
    price: {price}  # {fact}
    period: {{value: 1, unit: MONTH}}
    quota: quota_requests_{key}
    rate: rate_requests
    endpoints:
      /v1/things:
        workload: {{unit: requests, min: 2, max: 2}}
"""
CONFLICTS = """conflicts:
  - field: monthly requests of the Pro plan
    values:
      - {{value: 50000, facts: [{quota_pro}]}}
      - {{value: 60000, facts: [{quota_pro}]}}
"""


def _datasheet(prompt: str, conflicts: bool, pro_value: int = 50000) -> str:
    facts = [json.loads(line) for line in prompt.splitlines() if line.startswith('{"id": "F')]
    fid = {(f["kind"], f.get("plan")): f["id"] for f in facts}
    ids = {"quota_free": fid["quota", "Free"], "quota_pro": fid["quota", "Pro"], "rate": fid["rate", None]}
    plans = "".join(PLAN.format(name=n, price=p, fact=fid["plan_price", n], key=n.lower()) for n, p in (("Free", 0), ("Pro", 20)))
    text = DATASHEET.format(date=DATE, plans=plans, pro_value=pro_value, conflicts=CONFLICTS.format(**ids) if conflicts else "", **ids)
    return f"```yaml\n{text}```"


def _sources(*pages: tuple[str, str]) -> str:
    return json.dumps({"api_name": API["name"], "sources": [
        {"url": f"https://acme.test/{path}", "categories": [c], "reason": f"{c} of the API", "confidence": 0.9}
        for path, c in pages]})


class Model:
    """Answers each request by its prompt. The same request can get another answer the next time."""

    def __init__(self, **kwargs):
        self.messages, self.lock, self.seen = self, threading.Lock(), Counter()

    def create(self, **params) -> Message:
        prompt = params["messages"][0]["content"]
        with self.lock:
            self.seen[prompt] += 1
            turn = self.seen[prompt]
        paused = len(params["messages"]) > 1
        content = self._search(paused) if "# API Core Discovery" in prompt else None
        text = None if content else self._answer(prompt, turn)
        return Message.construct(
            id="msg_synthetic", type="message", role="assistant", model=params["model"],
            content=content or [{"type": "text", "text": text}],
            stop_reason="pause_turn" if content and not paused else "end_turn", stop_sequence=None,
            usage={"input_tokens": len(prompt) // 4, "output_tokens": 200,
                   "server_tool_use": {"web_search_requests": 1 if content and not paused else 0}})

    def _search(self, paused: bool) -> list[dict]:
        if paused:
            return [{"type": "text", "text": _sources(("pricing", "pricing"), ("docs/limits", "quotas"))}]
        return [{"type": "server_tool_use", "id": "srvtoolu_1", "name": "web_search", "input": {"query": "acme things api pricing"}},
                {"type": "web_search_tool_result", "tool_use_id": "srvtoolu_1", "content": [
                    {"type": "web_search_result", "url": "https://acme.test/pricing", "title": "Pricing",
                     "encrypted_content": "synthetic", "page_age": None}]}]

    def _answer(self, prompt: str, turn: int) -> str:
        if prompt.startswith("The following answer must be one JSON object"):
            return json.dumps(self._routing("limits"))
        if "# API Rate Limit Discovery" in prompt:
            return _sources(("docs/limits", "rate_limits"), ("docs/gone", "rate_limits"))
        if "# API Endpoint Discovery" in prompt:
            return _sources(("docs/api", "endpoints"))
        if "# API Source Selection" in prompt:
            return _sources(("pricing", "pricing"), ("docs/api", "api_docs"))
        if "# Datasheet Generator" in prompt:
            if "## YOUR PREVIOUS ANSWER" in prompt:
                return _datasheet(prompt, conflicts=True)
            # First candidate: it hides the contradiction and must be corrected. The third differs.
            return _datasheet(prompt, conflicts=turn > 1, pro_value=60000 if turn == 3 else 50000)
        if "# Canonical Names" in prompt:
            return json.dumps({"endpoints": {"every endpoint": "ALL", "POST /v1/things": "POST /v1/things"},
                               "metrics": {"requests": "requests", "API requests": "requests"}, "contexts": {}})
        page = re.search(r"^URL: \S*/(\w+)$", prompt, re.M).group(1)
        if "# Page Classification" in prompt:
            return '{"blocks": "quotas"}' if page == "limits" else json.dumps(self._routing(page))
        extractor = re.search(r"^# (.+) Extractor$", prompt, re.M).group(1)
        if (extractor, page) == ("Rate Limit", "api"):
            raise OverloadedError("the model is overloaded")
        return "```json\n" + json.dumps({"facts": FACTS.get((extractor, page), [])}) + "\n```"

    @staticmethod
    def _routing(page: str) -> dict:
        blocks = BLOCKS[page]
        return {"blocks": list(blocks), "evidence": [{"block": b, "quote": q} for b, q in blocks.items()], "confidence": 0.9}


def replacements() -> list[tuple]:
    from amint4api import crawl, llm, snapshot
    return [(llm, "Anthropic", Model), (llm, "api_key", lambda: "synthetic"), (crawl, "fetch", fetch),
            (snapshot, "render_pages", render_pages)]
